"""Flask server with SSE for real-time pipeline progress."""

import sys as _sys

import asyncio
import json
import logging
import multiprocessing as mp
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import quote
from queue import Queue, Empty, Full
from threading import Thread, Lock

from flask import Flask, request, jsonify, Response, send_file, send_from_directory
from flask_cors import CORS

os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"

if _sys.platform == "win32":
    # See worker.py for why this is needed: huggingface_hub's symlink-support
    # detection can misfire on Windows and crash a real download later with
    # WinError 1314. Force "always copy" so it never depends on that detection.
    try:
        import huggingface_hub.file_download as _hf_fd
        _hf_fd.are_symlinks_supported = lambda *a, **kw: False
    except ImportError:
        pass

# Ensure spawned worker subprocesses can import project modules from this directory.
# mp.get_context("spawn") starts a fresh Python interpreter that does NOT inherit
# sys.path from the parent — it only sees site-packages unless PYTHONPATH is set.
_APP_DIR = str(Path(__file__).parent.resolve())
if _APP_DIR not in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    os.environ["PYTHONPATH"] = _APP_DIR + os.pathsep + os.environ.get("PYTHONPATH", "")

if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("server")

app = Flask(__name__, static_folder="static", static_url_path="/static")
from remote_auth import configure_remote
configure_remote(app, os.environ)
if os.environ.get("DUB_DESKTOP") == "1":
    _DESKTOP_ORIGIN = "http://127.0.0.1:" + os.environ.get("DUB_PORT", "5000")
    CORS(app, origins=[_DESKTOP_ORIGIN])

    @app.before_request
    def _desktop_origin_check():
        if request.host != _DESKTOP_ORIGIN.removeprefix("http://"):
            return jsonify({"error": "Invalid host"}), 403
        if request.headers.get("Origin") not in (None, _DESKTOP_ORIGIN):
            return jsonify({"error": "Invalid origin"}), 403
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return jsonify({"error": "Cross-site access is disabled"}), 403
elif os.environ.get("DUB_REMOTE") != "1":
    CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024 * 1024  # 10GB upload limit

CONFIG = Config()
CONFIG.ensure_dirs()

from playback import PlaybackStore
import watch_library
from library_folders import FolderStore
PLAYBACK = PlaybackStore(CONFIG.BASE_DIR / "data" / "playback.json")
# Pastas da Biblioteca (agrupar cursos): dados no ambiente, não no navegador.
LIBRARY_FOLDERS = FolderStore(CONFIG.BASE_DIR / "data" / "library_folders.json")
from pronunciations import PronunciationStore
# Dicionário de pronúncia aplicado na hora de gerar a voz.
PRONUNCIATIONS = PronunciationStore(CONFIG.BASE_DIR / "data" / "pronunciations.json")

# Modo misto: o app passa a URL e o token do Pod; a fila e a biblioteca ficam
# aqui e só a dublagem roda na GPU do RunPod (veja remote_gpu.py).
import remote_gpu
REMOTE = remote_gpu.from_env(os.environ) if os.environ.get("DUB_REMOTE") != "1" else None
# Nome que o Pod mostra em cada etapa (worker._STAGE_NAMES) -> chave do painel, em ordem.
REMOTE_STAGES = {"Extrair Audio": "extract", "Separar Vocais": "separate", "Transcrever": "transcribe",
                 "Traduzir": "translate", "Sintetizar Voz": "synthesize", "Sincronizar": "sync",
                 "Mesclar Video": "merge"}
if REMOTE is not None:
    logger.info(f"[RUNPOD] Dublagem na GPU do Pod {REMOTE.origin}; fila e biblioteca neste PC")


@app.route("/api/playback")
def playback_state():
    return jsonify({"lessons": PLAYBACK.all()})


@app.route("/api/playback/<project_id>", methods=["PUT"])
def save_playback(project_id):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        return jsonify({"error": "Invalid project"}), 400
    if not (CONFIG.PROJECTS_DIR / project_id).is_dir():
        return jsonify({"error": "Project not found"}), 404
    try:
        return jsonify(PLAYBACK.update(project_id, request.get_json(silent=True)))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

# The persistent worker is started with mp "spawn", which re-imports this file
# as __mp_main__ inside the child process — so every module-level call below
# also runs again in each new worker (every MAX_JOBS_PER_WORKER jobs). Startup
# housekeeping must only happen in the real server process, otherwise a worker
# recycle wipes the chunks of any upload still in flight.
# (mp.parent_process() is NOT usable here — it's still None while spawn is
# re-importing the main module; the process name is already set by then.)
_IS_MAIN_PROCESS = mp.current_process().name == "MainProcess"

# Clean up any stale chunk directories left by interrupted uploads
def _cleanup_stale_chunks():
    import shutil
    try:
        for chunks_dir in CONFIG.PROJECTS_DIR.glob("*/chunks"):
            shutil.rmtree(str(chunks_dir), ignore_errors=True)
            logger.info(f"[STARTUP] Removed stale chunks: {chunks_dir}")
    except Exception:
        pass
if _IS_MAIN_PROCESS:
    _cleanup_stale_chunks()

# Events that end a job (and its SSE stream).
TERMINAL_EVENTS = ("done", "error", "stage_error", "cancelled")


# ── Organização por pastas ──────────────────────────────────────────────────
# Quando o site manda a pasta do curso inteira, cada vídeo vem com o caminho
# dentro dela ("NK101/1. Intro/2. Aula.mp4"). Terminada a dublagem, o vídeo
# vai pra data/dublados/<mesmo caminho>, com as legendas ao lado.
LIBRARY_DIR = Path(os.environ.get("DUB_LIBRARY_DIR", str(CONFIG.BASE_DIR / "data" / "dublados")))
_BAD_CHARS = '<>:"|?*'


def _safe_rel_path(raw: str | None) -> str:
    """'Curso/Modulo/aula.mp4' sem '..', sem drive, sem caracteres invalidos."""
    if not raw:
        return ""
    parts = []
    for part in str(raw).replace("\\", "/").split("/"):
        part = "".join(c for c in part if c not in _BAD_CHARS and ord(c) >= 32).strip().rstrip(".")
        if part and part not in (".", ".."):
            parts.append(part)
    return "/".join(parts)


_meta_cache: dict[str, tuple] = {}


def _project_meta(project_id: str) -> dict:
    """meta.json com cache por data de modificação: /api/downloads é chamado
    a cada poucos segundos e centenas de leituras no HD pesavam."""
    path = CONFIG.PROJECTS_DIR / project_id / "meta.json"
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return {}
    cached = _meta_cache.get(project_id)
    if cached and cached[0] == stamp:
        return dict(cached[1])
    try:
        with open(path, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    if len(_meta_cache) > 5000:
        _meta_cache.clear()
    _meta_cache[project_id] = (stamp, meta)
    return dict(meta)


def _save_rel_path(project_id: str, raw: str | None) -> None:
    rel = _safe_rel_path(raw)
    if not rel or "/" in project_id or "\\" in project_id or ".." in project_id:
        return
    meta_path = CONFIG.PROJECTS_DIR / project_id / "meta.json"
    if meta_path.exists():
        return
    try:
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({"rel_path": rel}, f, ensure_ascii=False)
    except OSError as e:
        logger.warning(f"[LIBRARY] Couldn't save folder path for {project_id}: {e}")


def _mark_library(project_id: str, flag) -> None:
    """Upload sent with "Só assistir" or "Dublar e assistir": the lesson shows up
    in the Library with its original audio until (or without) a dub."""
    if flag != "1" or not watch_library.valid_pid(project_id):
        return
    if not watch_library.read_meta(CONFIG.PROJECTS_DIR, project_id).get("library"):
        watch_library.update_meta(CONFIG.PROJECTS_DIR, project_id, library=True)


def _library_name(project_id: str, video: Path) -> str:
    """Caminho do dublado dentro da biblioteca/zip: o mesmo da pasta original,
    ou só o nome do arquivo quando o vídeo veio solto."""
    rel = _project_meta(project_id).get("rel_path")
    if rel:
        return str(Path(rel).with_suffix(".mp4")).replace("\\", "/")
    return video.name.replace("_dublado_pt", "")


def _link_or_copy(src: Path, dst: Path) -> None:
    import shutil
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)  # mesmo disco: instantâneo e não ocupa espaço extra
    except OSError:
        shutil.copy2(src, dst)


def _publish_to_library(project_id: str) -> None:
    video = _dubbed_video(project_id)
    if video is None:
        return
    try:
        target = LIBRARY_DIR / _library_name(project_id, video)
        _link_or_copy(video, target)
        out = video.parent
        for lang in ("pt", "en"):
            srt = out / f"{lang}.srt"
            if srt.exists():
                _link_or_copy(srt, target.with_suffix(f".{lang}.srt"))
        logger.info(f"[LIBRARY] {target}")
    except Exception as e:
        logger.warning(f"[LIBRARY] Couldn't organize {project_id}: {e}")
    if CONFIG.CLEAN_WORK_AFTER_DONE:
        _clean_work(project_id)
    # Disco quase cheio: libera temporários regeneráveis sem ninguém pedir.
    Thread(target=_auto_clean_storage, daemon=True).start()


def _auto_clean_storage():
    try:
        from storage_tools import auto_clean
        with job_queue._lock:
            busy = {j["project_id"] for j in ([job_queue._active] if job_queue._active else []) + job_queue._queue}
        result = auto_clean(CONFIG.PROJECTS_DIR, busy)
        if result and result.get("removed_bytes"):
            logger.info(f"[CLEAN] Disco com {result['free_gb']} GB livres: "
                        f"{result['removed_bytes'] / 1024 ** 2:.0f} MB liberados automaticamente")
    except Exception:
        logger.exception("[CLEAN] Limpeza automática falhou")


def _library_files(project_id: str) -> list[Path]:
    """The video + subtitle copies of a project currently in the library folder."""
    video = _dubbed_video(project_id)
    if video is None:
        return []
    target = LIBRARY_DIR / _library_name(project_id, video)
    return [p for p in (target, target.with_suffix(".pt.srt"), target.with_suffix(".en.srt")) if p.exists()]


@app.route("/api/library/folders", methods=["GET", "POST"])
def library_folders():
    """Pastas que agrupam cursos na Biblioteca (não apagam nenhum vídeo)."""
    if request.method == "GET":
        return jsonify(LIBRARY_FOLDERS.state())
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(LIBRARY_FOLDERS.create(data.get("name"), data.get("color")))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/library/folders/assign", methods=["POST"])
def library_folders_assign():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(LIBRARY_FOLDERS.assign(data.get("course"), data.get("folder")))
    except KeyError as error:
        return jsonify({"error": str(error).strip("'")}), 404
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/library/folders/<folder_id>", methods=["PATCH", "DELETE"])
def library_folder(folder_id):
    import re
    if not re.fullmatch(r"[a-f0-9]{8}", folder_id):
        return jsonify({"error": "Pasta inválida"}), 404
    try:
        if request.method == "DELETE":
            return jsonify({"deleted": True, "courses": LIBRARY_FOLDERS.delete(folder_id)})
        data = request.get_json(silent=True) or {}
        return jsonify(LIBRARY_FOLDERS.update(folder_id, data.get("name"), data.get("color")))
    except KeyError as error:
        return jsonify({"error": str(error).strip("'")}), 404
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/pronunciations", methods=["GET", "POST", "DELETE"])
def pronunciations():
    """Dicionário de pronúncia (só afeta a voz gerada, não as legendas)."""
    if request.method == "GET":
        return jsonify({"entries": PRONUNCIATIONS.entries()})
    data = request.get_json(silent=True) or {}
    if request.method == "DELETE":
        if not PRONUNCIATIONS.remove(data.get("from")):
            return jsonify({"error": "Entrada não encontrada"}), 404
        return jsonify({"deleted": True})
    try:
        return jsonify(PRONUNCIATIONS.add(data.get("from"), data.get("to")))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/library/group", methods=["POST"])
def group_into_course():
    """Put module folders that were sent on their own ("1-Intro/aula.mp4") under one
    course ("Curso/1-Intro/aula.mp4"): rewrites each project's rel_path and moves its
    copy in the library folder to match."""
    data = request.json or {}
    course = _safe_rel_path(data.get("course", "")).split("/")[0][:120]
    ids = [i for i in (data.get("project_ids") or []) if isinstance(i, str)]
    if not course:
        return jsonify({"error": "Dê um nome para o curso"}), 400
    moved, old_dirs = 0, set()
    for pid in ids:
        if "/" in pid or "\\" in pid or ".." in pid:
            continue
        meta = _project_meta(pid)
        rel = meta.get("rel_path")
        if not rel or rel.split("/")[0] == course:
            continue
        for f in _library_files(pid):
            old_dirs.add(f.parent)
            f.unlink(missing_ok=True)
        meta["rel_path"] = f"{course}/{rel}"
        try:
            with open(CONFIG.PROJECTS_DIR / pid / "meta.json", "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False)
        except OSError as e:
            logger.warning(f"[LIBRARY] Couldn't regroup {pid}: {e}")
            continue
        video = _dubbed_video(pid)
        if video is not None:
            target = LIBRARY_DIR / _library_name(pid, video)
            try:
                _link_or_copy(video, target)
                for lang in ("pt", "en"):
                    srt = video.parent / f"{lang}.srt"
                    if srt.exists():
                        _link_or_copy(srt, target.with_suffix(f".{lang}.srt"))
            except OSError as e:
                logger.warning(f"[LIBRARY] Couldn't move {pid} into {course}: {e}")
        moved += 1
    # Old module folders left empty in the library: tidy them up.
    for d in sorted(old_dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            if d.is_dir() and d != LIBRARY_DIR and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    logger.info(f"[LIBRARY] Grouped {moved} lessons into '{course}'")
    return jsonify({"moved": moved, "course": course})


def _clean_work(project_id: str) -> None:
    """Remove regeneráveis, mantendo referências e falas para futuras correções."""
    import shutil
    work = CONFIG.PROJECTS_DIR / project_id / "work"
    if not work.is_dir():
        return
    freed = 0
    for name in ("audio_whisper.wav", "vocals_enhanced.wav", "final_audio.wav"):
        f = work / name
        if f.is_file():
            freed += f.stat().st_size
            f.unlink()
    p = work / "pt_synced"
    if p.is_dir():
        from library_cleanup import contained
        p = contained(CONFIG.PROJECTS_DIR, p)
        freed += sum(x.stat().st_size for x in p.rglob("*") if x.is_file())
        shutil.rmtree(p)
    if freed:
        logger.info(f"[CLEAN] {project_id}: {freed / 1024 / 1024:.0f} MB de arquivos de trabalho apagados")

# Active SSE queues keyed by session_id
sse_queues: dict[str, Queue] = {}

# Per-project locks guarding chunk-upload assembly — with several videos
# uploading in parallel (each sending its own chunks in parallel batches),
# two requests can both see "all chunks present" and race to assemble +
# delete the same chunks dir at once, crashing the second one.
_upload_locks: dict[str, Lock] = {}
_upload_locks_guard = Lock()


def _get_upload_lock(project_id: str) -> Lock:
    with _upload_locks_guard:
        if project_id not in _upload_locks:
            _upload_locks[project_id] = Lock()
        return _upload_locks[project_id]


# ── Job Queue ─────────────────────────────────────────────────────────

from queue_cancel import CancellationSupport
from library_cleanup import folder_parts, matches_folder, remove_outputs


from queue_pause import PauseSupport
from gpu_rest import RestSupport
from queue_store import QueueStore


class JobQueue(RestSupport, CancellationSupport, PauseSupport):
    """FIFO queue that runs video pipelines in a single persistent worker
    process — kept alive across jobs so loaded models (Demucs/Whisper/Qwen3-TTS,
    see models/model_cache.py) stay warm in VRAM instead of reloading from
    scratch every video. If the worker process dies (hard GPU/driver crash),
    it's detected and a fresh one is spawned for the next job — that one job
    is lost, same as before, but the server itself keeps running."""

    MAX_JOB_SECONDS = 7200  # 2 hour hard limit per job

    def __init__(self):
        self._lock = Lock()
        self._queue: list[dict] = []
        self._active: dict | None = None
        self._done: list[dict] = []
        self._counter = 0
        self._cancel_root = CONFIG.PROJECTS_DIR
        self._emit_cancel = lambda *args: sse_send(*args)
        self._worker_stop_failed = False
        self._init_pause()
        self._init_rest()
        # Várias instâncias (uma por placa) podem compartilhar os projetos:
        # cada uma tem o próprio diário de fila. DUB_LANE=0 é a principal.
        import os as _os
        self._lane = int(_os.environ.get("DUB_LANE", "0") or 0)
        self._store = QueueStore(self._cancel_root, f".queue-{self._lane}.json" if self._lane else ".queue.json")
        self._mp_ctx = mp.get_context("spawn")
        self._job_input_queue = self._mp_ctx.Queue()
        self._event_queue = self._mp_ctx.Queue()
        # Dicas "o próximo da fila é X" pro worker adiantar as primeiras etapas
        # dele enquanto o atual gera a voz (config.PIPELINE_OVERLAP).
        self._prefetch_queue = self._mp_ctx.Queue()
        # Seta quando já existe aula esperando: o worker para de aquecer os
        # modelos entre uma etapa e outra e começa o vídeo na hora.
        self._warmup_hold = self._mp_ctx.Event()
        self._worker_process = None
        self._worker_lock = Lock()
        # Mirrors worker.MAX_JOBS_PER_WORKER — see _retire_worker_if_due below.
        self._jobs_sent_to_worker = 0

    def _ensure_worker_alive(self):
        with self._worker_lock:
            if self._worker_process is not None and self._worker_process.is_alive():
                return
            import worker as _worker_module
            # Com aula na fila, o aquecimento não pode atrasar o vídeo.
            if self._active is not None or self._queue:
                self._warmup_hold.set()
            else:
                self._warmup_hold.clear()
            self._worker_process = self._mp_ctx.Process(
                target=_worker_module.run_persistent,
                args=(self._job_input_queue, self._event_queue, self._prefetch_queue, self._warmup_hold),
                daemon=False,
            )
            self._worker_process.start()
            self._jobs_sent_to_worker = 0
            logger.info(f"[WORKER] Persistent worker started, PID {self._worker_process.pid}")

    # Depois de muitos vídeos a VRAM pode estar fragmentada e vale reciclar o
    # worker. Mas reciclar no meio de um curso recarrega todos os modelos (num
    # HD, minutos): normalmente espera a fila esvaziar. Este limite duro evita
    # ficar para sempre com um processo que só cresce.
    HARD_MAX_JOBS_PER_WORKER = 40

    def _retire_worker_if_due(self):
        """Recicla o worker depois de muitos vídeos, de preferência com a fila
        vazia. Segura o lock da fila durante a troca para nenhum job novo ser
        entregue ao processo que está saindo."""
        import worker as _worker_module
        if self._jobs_sent_to_worker < _worker_module.MAX_JOBS_PER_WORKER:
            return
        with self._lock:
            busy = bool(self._queue) or bool(self._active and not self._active.get("result"))
            if busy and self._jobs_sent_to_worker < self.HARD_MAX_JOBS_PER_WORKER:
                return
            logger.info("[WORKER] Reciclando o worker para limpar a VRAM")
            try:
                self._stop_cancelled_worker()
            except Exception:
                logger.exception("[WORKER] Não foi possível reciclar o worker")

    def _hint_next_job(self):
        """Tell the worker which video comes next (caller holds self._lock)."""
        if self._queue and not self._paused:
            nxt = self._queue[0]
            try:
                self._prefetch_queue.put_nowait((nxt["project_id"], nxt["config_overrides"]))
            except Exception:
                pass

    def enqueue(self, session_id: str, project_id: str, filename: str, config_overrides: dict) -> int:
        with self._lock:
            if self._worker_stop_failed:
                raise ValueError("Reinicie o aplicativo para liberar o worker antes de continuar.")
            if any(j["project_id"] == project_id for j in ([self._active] if self._active else []) + self._queue):
                raise ValueError("Este vídeo já está na fila.")
            (CONFIG.PROJECTS_DIR / project_id / "cancelled.json").unlink(missing_ok=True)
            self._counter += 1
            job = {
                "id": self._counter,
                "session_id": session_id,
                "project_id": project_id,
                "filename": filename,
                "config_overrides": config_overrides,
                "status": "queued",
                # Caminho dentro da pasta do curso: o site agrupa a fila por pasta.
                "rel_path": _project_meta(project_id).get("rel_path", ""),
                "progress": 0.0,
                "stage": "",
                "started_at": None,
            }
            if config_overrides.get("_studio_task"):
                job["rel_path"] = ""
                if config_overrides["_studio_task"]["kind"].startswith("preview"):
                    job["filename"] = "Prévia: " + filename
            self._queue.append(job)
            try:
                self._persist_queue_locked()
            except Exception:
                self._queue.remove(job)
                raise
            self._start_next_locked()
            if self._active is job:
                return 0
            if len(self._queue) == 1:
                self._hint_next_job()
            return self._queue.index(job) + 1

    def _persist_queue_locked(self):
        pending = ([self._active] if self._active and not self._active.get("result") else []) + self._queue
        self._store.save(pending)

    def restore_queue(self):
        saved = self._store.load()
        # Enqueue all restored items before any worker may consume and rewrite the journal.
        with self._lock:
            for item in saved:
                self._counter += 1
                item.update(id=self._counter, status="queued", started_at=None)
                for key in ("paused", "pause_requested", "cancel_requested", "finished_at", "result", "error"):
                    item.pop(key, None)
                self._queue.append(item)
            self._persist_queue_locked()
            self._start_next_locked()
        return len(saved)

    def update_job(self, session_id: str, progress: float, stage: str):
        with self._lock:
            if self._active and self._active["session_id"] == session_id:
                self._active["progress"] = progress
                self._active["stage"] = stage

    def _remote_eligible(self, job: dict) -> bool:
        # globals().get: os testes carregam só esta classe, sem o REMOTE do módulo.
        return globals().get("REMOTE") is not None and not job["config_overrides"].get("_studio_task")

    def _prefetch_remote(self):
        """Envia as próximas aulas da fila ao Pod enquanto a atual dubla, para
        a GPU de lá emendar uma na outra sem esperar upload."""
        with self._lock:
            upcoming = [j for j in self._queue[:2] if self._remote_eligible(j)]
        for nxt in upcoming:
            if nxt.get("cancel_requested") or self._paused:
                return
            try:
                REMOTE.submit(CONFIG.PROJECTS_DIR / nxt["project_id"], nxt["session_id"], nxt.get("filename", "video"),
                              nxt.get("rel_path", ""), nxt["config_overrides"], lambda *a: None,
                              lambda nxt=nxt: bool(nxt.get("cancel_requested")) or nxt.get("status") == "done")
            except Exception as error:
                logger.warning(f"[RUNPOD] Envio antecipado de {nxt.get('filename')} falhou: {error}")
                return

    def _execute_remote(self, job: dict):
        sid, project_id = job["session_id"], job["project_id"]
        logger.info(f"[RUNPOD] Job {job['id']} ({job['filename']}) vai para a GPU do Pod")

        started = time.time()
        # O Pod só informa "Sintetizar Voz: ..." e o percentual geral; o painel
        # de etapas precisa da chave da etapa e de quando ela começou.
        order = list(REMOTE_STAGES.values())
        shown = {"stage": None}

        def show_stage(desc):
            stage = REMOTE_STAGES.get((desc or "").split(":")[0].strip())
            if stage and stage != shown["stage"]:
                for earlier in order[:order.index(stage)]:
                    sse_send(sid, "stage_done", {"stage": earlier})
                sse_send(sid, "stage_start", {"stage": stage, "display": desc.split(":")[0].strip()})
                shown["stage"] = stage

        def on_progress(frac, desc=""):
            self.update_job(sid, frac, desc)
            try:
                show_stage(desc)  # só enfeita o painel: nunca pode derrubar a aula
            except Exception:
                logger.exception("[RUNPOD] Falha ao mostrar a etapa no painel")
            elapsed = time.time() - started
            eta = elapsed / frac * (1 - frac) if frac > 0.05 else 0
            sse_send(sid, "progress", {"frac": round(frac, 4), "desc": desc,
                                       "elapsed": round(elapsed, 1), "eta": round(eta, 1)})

        prefetch = Thread(target=self._prefetch_remote, daemon=True, name="runpod-prefetch")
        prefetch_started = False
        def progress_and_prefetch(frac, desc=""):
            nonlocal prefetch_started
            on_progress(frac, desc)
            if frac >= 0.02 and not prefetch_started:  # vídeo atual já está no Pod
                prefetch_started = True
                prefetch.start()
        try:
            REMOTE.run(CONFIG.PROJECTS_DIR / project_id, job, progress_and_prefetch,
                       lambda: bool(job.get("cancel_requested")), lambda: self._paused)
        except remote_gpu.Cancelled:
            self._finish_cancel(job)
            return
        except remote_gpu.RemoteError as error:
            job["result"], job["error"] = "error", str(error)
            sse_send(sid, "error", {"message": str(error)})
            return
        output_dir = CONFIG.PROJECTS_DIR / project_id / "output"
        files = {f.name: f"/api/file/{project_id}/output/{quote(f.name)}" for f in output_dir.iterdir() if f.is_file()}
        with self._lock:
            job["result"] = "ok"
        _publish_to_library(project_id)
        sse_send(sid, "done", {"project_id": project_id, "total_time": round(time.time() - started, 1), "files": files})

    def _execute(self, job: dict):
        try:
            # Tem trabalho de verdade: o aquecimento em andamento deve parar
            # entre uma etapa e outra em vez de segurar o vídeo.
            self._warmup_hold.set()
            if job.get("cancel_requested"):
                self._finish_cancel(job)
                return
            if self._remote_eligible(job):
                self._execute_remote(job)
                return
            self._ensure_worker_alive()
            if job.get("cancel_requested"):
                self._finish_cancel(job)
                return
            self._job_input_queue.put((job["project_id"], job["session_id"], job["config_overrides"]))
            with self._worker_lock:
                self._jobs_sent_to_worker += 1
            logger.info(f"[WORKER] Job {job['id']} ({job['filename']}) sent to persistent worker")
            with self._lock:
                self._hint_next_job()
            job_start = time.time()
            pause_started = None

            while True:
                if job.get("cancel_requested"):
                    self._stop_cancelled_worker()
                    self._finish_cancel(job)
                    break
                # Hard timeout — kill and replace the persistent worker, losing its warm cache
                if (pause_started if pause_started is not None else time.time()) - job_start > self.MAX_JOB_SECONDS:
                    logger.error(f"[WORKER] Job {job['id']} timed out, killing worker")
                    if self._worker_process is not None and self._worker_process.is_alive():
                        self._worker_process.terminate()
                        self._worker_process.join(timeout=10)
                        if self._worker_process.is_alive():
                            self._worker_process.kill()
                    job["result"], job["error"] = "error", "Limite de 2 horas atingido"
                    sse_send(job["session_id"], "error", {"message": "Job atingiu limite de 2 horas e foi cancelado."})
                    break

                if self._worker_process is None or not self._worker_process.is_alive():
                    logger.error(f"[WORKER] Persistent worker died while running job {job['id']}")
                    while not self._event_queue.empty():
                        try:
                            sid, event, data = self._event_queue.get_nowait()
                            if sid == job["session_id"]:
                                self.update_job(sid, data.get("frac", 0), data.get("desc", ""))
                                sse_send(sid, event, data)
                        except Exception:
                            pass
                    job["result"], job["error"] = "error", "GPU travou"
                    sse_send(job["session_id"], "error", {
                        "message": "GPU travou. Tente reenviar o video."
                    })
                    break

                try:
                    sid, event, data = self._event_queue.get(timeout=0.5)
                except Exception:
                    continue

                # Jobs run strictly sequentially in the persistent worker, so events
                # should always belong to this job — forward stragglers just in case.
                if sid != job["session_id"]:
                    sse_send(sid, event, data)
                    continue

                if event == "paused":
                    with self._lock:
                        job["paused"] = True
                    if pause_started is None:
                        pause_started = time.time()
                    sse_send(sid, event, data)
                    continue
                if event == "resumed":
                    with self._lock:
                        job["paused"] = False
                    if pause_started is not None:
                        job_start += time.time() - pause_started
                        pause_started = None
                    sse_send(sid, event, data)
                    continue
                self.update_job(sid, data.get("frac", 0), data.get("desc", ""))
                if event in TERMINAL_EVENTS:
                    with self._lock:
                        if job.get("cancel_requested"):
                            continue
                        task = job["config_overrides"].get("_studio_task", {})
                        if event == "done" and task.get("kind") == "replace":
                            from studio import commit_replacement
                            commit_replacement(CONFIG.PROJECTS_DIR / job["project_id"], task, data)
                        if event == "done" and data.get("preview_url"):
                            job["preview_url"] = data["preview_url"]
                        job["result"] = "ok" if event == "done" else "error"
                        if event != "done":
                            job["error"] = data.get("error") or data.get("message") or "Erro"
                    if event == "done" and task.get("kind") not in ("preview", "preview_initial"):
                        _publish_to_library(job["project_id"])
                    sse_send(sid, event, data)
                    self._retire_worker_if_due()
                    break
                sse_send(sid, event, data)

        except Exception as e:
            logger.exception(f"[WORKER] Job {job['id']} failed: {e}")
            job["result"], job["error"] = "error", str(e)
            sse_send(job["session_id"], "error", {"message": f"Erro ao processar video: {e}"})
        finally:
            with self._lock:
                job["status"] = "done"
                job.setdefault("result", "error")
                job["finished_at"] = time.time()
                self._done.append(job)
                if len(self._done) > 1000:  # cursos inteiros na fila: guarda bastante
                    self._done = self._done[-1000:]
                self._active = None
                self._persist_queue_locked()
                sse_queues.pop(job["session_id"], None)
                self._start_next_locked()

    def get_position(self, session_id: str) -> dict:
        with self._lock:
            if self._active and self._active["session_id"] == session_id:
                return {"status": "running", "position": 0}
            for i, job in enumerate(self._queue):
                if job["session_id"] == session_id:
                    return {"status": "queued", "position": i + 1}
            return {"status": "unknown", "position": -1}

    def get_all_jobs(self) -> list[dict]:
        with self._lock:
            jobs = []
            if self._active:
                a = dict(self._active)
                a.pop("run_fn", None)
                jobs.append(a)
            for position, j in enumerate(self._queue, start=1):
                s = dict(j)
                s.pop("run_fn", None)
                s["position"] = position  # 1 = o próximo a dublar
                jobs.append(s)
            # Vídeos soltos: só os 10 últimos. Vídeos de pastas: todos (o site
            # mostra o progresso da pasta inteira, ex. "12/42 prontas").
            loose = [j for j in self._done if not j.get("rel_path")][-10:]
            for j in [j for j in self._done if j.get("rel_path") or j in loose]:
                s = dict(j)
                s.pop("run_fn", None)
                jobs.append(s)
            return jobs

    def move_job(self, session_id: str, action: str) -> list[str]:
        """Muda a ordem de espera: 'top' (prioridade), 'up' ou 'down'."""
        with self._lock:
            ids = [job["session_id"] for job in self._queue]
            if session_id not in ids:
                raise ValueError("A aula não está esperando na fila")
            index = ids.index(session_id)
            if action == "top":
                self._queue.insert(0, self._queue.pop(index))
            elif action == "up" and index > 0:
                self._queue[index - 1], self._queue[index] = self._queue[index], self._queue[index - 1]
            elif action == "down" and index < len(self._queue) - 1:
                self._queue[index + 1], self._queue[index] = self._queue[index], self._queue[index + 1]
            elif action not in ("top", "up", "down"):
                raise ValueError("Ação inválida")
            self._persist_queue_locked()
            return [job["session_id"] for job in self._queue]

    @property
    def queue_length(self) -> int:
        with self._lock:
            return len(self._queue)


job_queue = JobQueue()



def _read_state(project_dir: Path) -> dict:
    state_file = project_dir / "state.json"
    if not state_file.exists():
        return {}
    try:
        with open(state_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _read_completed_stages(project_dir: Path) -> list:
    return _read_state(project_dir).get("completed_stages", [])


def _video_key(video: Path) -> tuple:
    # Name + size: different courses often reuse names like "Lesson 1.mp4".
    try:
        return (video.name, video.stat().st_size)
    except OSError:
        return (video.name, -1)


def _resume_unfinished_projects():
    """Self-healing on boot: if the server died mid-batch (crash, power loss,
    manual kill), the in-memory job queue is gone but each project's progress
    is still on disk (state.json + whatever work/ files it got through). Scan
    every project and re-enqueue anything genuinely interrupted mid-pipeline.

    Deliberately conservative about what counts as "interrupted":
    - No state.json at all means this project's pipeline never actually
      started (e.g. a video was uploaded but "Iniciar Dublagem" was never
      clicked, or a stale duplicate from re-uploading the same file) — do
      NOT auto-start those; only resume work that was demonstrably underway.
    - If a project has completed_stages but none reached "merge", it was
      cut off mid-run — that's the real crash-recovery case, resume it.
    - Skip a video whose filename already has a finished output under a
      DIFFERENT project_id — with the same file uploaded multiple times
      across test runs, only the video actually needs producing once.
    """
    if not CONFIG.PROJECTS_DIR.exists():
        return
    all_projects = sorted(
        (p for p in CONFIG.PROJECTS_DIR.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
    )

    already_done_filenames = set()
    for project_dir in all_projects:
        video_files = list((project_dir / "input").glob("*")) if (project_dir / "input").exists() else []
        if not video_files:
            continue
        if (project_dir / "cancelled.json").exists():
            continue
        if "merge" in _read_completed_stages(project_dir):
            already_done_filenames.add(_video_key(video_files[0]))

    resumed = 0
    for project_dir in all_projects:
        project_id = project_dir.name
        if any(j["project_id"] == project_id and j["status"] in ("queued", "running") for j in job_queue.get_all_jobs()):
            continue
        video_files = list((project_dir / "input").glob("*")) if (project_dir / "input").exists() else []
        if not video_files:
            continue  # upload never completed — nothing to resume

        state_file = project_dir / "state.json"
        if not state_file.exists():
            continue  # never actually started — don't assume it should run

        state = _read_state(project_dir)
        completed_stages = state.get("completed_stages", [])
        if "merge" in completed_stages:
            continue  # already finished
        if (project_dir / "cancelled.json").exists():
            continue  # cancelled by the user, never auto-resume after restarting
        if state.get("error"):
            continue  # failed with an error, not a crash: rerunning would just fail again

        filename = video_files[0].name
        if _video_key(video_files[0]) in already_done_filenames:
            continue  # a different attempt at this same video already finished

        overrides = {}
        job_file = project_dir / "job.json"
        if job_file.exists():
            try:
                with open(job_file, "r", encoding="utf-8") as f:
                    overrides = json.load(f)
            except Exception:
                pass

        if overrides.get("_studio_task", {}).get("kind") == "preview_initial":
            continue  # previews are not requests to dub the whole lesson

        session_id = f"{project_id}-resume-{int(time.time())}"
        job_queue.enqueue(session_id, project_id, filename, overrides)
        resumed += 1
        logger.info(f"[STARTUP] Resuming interrupted project {project_id} ({filename}) — had: {completed_stages}")

    if resumed:
        logger.info(f"[STARTUP] Re-queued {resumed} unfinished project(s) from a previous run")


WARMUP_PATH = CONFIG.BASE_DIR / "data" / "warmup.json"



# ── SSE helpers ──────────────────────────────────────────────────────

def sse_send(session_id: str, event: str, data: dict):
    """Push an event to all listeners for a session (non-blocking — drops if client disconnected)."""
    q = sse_queues.get(session_id)
    if q is None:
        return
    try:
        q.put_nowait((event, data))
    except Full:
        if event == "progress":
            return  # a newer progress event will follow
        try:
            q.get_nowait()  # make room by dropping the oldest event
            q.put_nowait((event, data))
        except (Empty, Full):
            pass  # never block the job thread


def progress_callback_factory(session_id: str):
    """Return a progress callback that pushes SSE events."""
    def cb(frac: float, desc: str = ""):
        sse_send(session_id, "progress", {"frac": round(frac, 4), "desc": desc})
    return cb


# ── Routes ───────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/test")
def test_page():
    return send_from_directory("static", "test.html")


@app.route("/api/upload", methods=["POST"])
def upload():
    """Upload a video file and return a project_id."""
    logger.info(f"[UPLOAD] Request files: {list(request.files.keys())}")
    logger.info(f"[UPLOAD] Content-Length: {request.content_length}")
    if "video" not in request.files:
        logger.error(f"[UPLOAD] No 'video' in request. Keys: {list(request.files.keys())}")
        return jsonify({"error": "No video file provided"}), 400
    f = request.files["video"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400

    ext = Path(f.filename).suffix.lower()
    if ext not in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        return jsonify({"error": f"Unsupported format: {ext}"}), 400

    project_id = uuid.uuid4().hex[:12]
    project_dir = CONFIG.PROJECTS_DIR / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "input").mkdir(exist_ok=True)
    (project_dir / "output").mkdir(exist_ok=True)

    dest = project_dir / "input" / f.filename
    f.save(str(dest))
    _save_rel_path(project_id, request.form.get("rel_path"))
    _mark_library(project_id, request.form.get("library"))

    return jsonify({"project_id": project_id, "filename": f.filename})


@app.route("/api/upload/chunk", methods=["POST"])
def upload_chunk():
    """Receive one 48 MB chunk of a large file upload and reassemble when complete."""
    import shutil
    project_id = request.form.get("project_id", "")
    try:
        chunk_index = int(request.form.get("chunk_index", 0))
        total_chunks = int(request.form.get("total_chunks", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "Partes inválidas"}), 400
    # Nome e projeto vêm do cliente: sem barras, sem "..", sem sair da pasta.
    filename = Path(str(request.form.get("filename", "video.mp4")).replace("\\", "/")).name
    chunk = request.files.get("chunk")

    if not chunk:
        return jsonify({"error": "No chunk data"}), 400
    if not filename or ".." in filename or len(filename) > 200:
        return jsonify({"error": "Nome de arquivo inválido"}), 400
    if not 0 <= chunk_index < total_chunks <= 10000:
        return jsonify({"error": "Partes inválidas"}), 400
    if project_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        return jsonify({"error": "Projeto inválido"}), 400

    ext = Path(filename).suffix.lower()
    if ext not in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        return jsonify({"error": f"Unsupported format: {ext}"}), 400

    if not project_id:
        project_id = uuid.uuid4().hex[:12]

    project_dir = CONFIG.PROJECTS_DIR / project_id
    chunks_dir = project_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "input").mkdir(exist_ok=True)
    (project_dir / "output").mkdir(exist_ok=True)

    _save_rel_path(project_id, request.form.get("rel_path"))
    _mark_library(project_id, request.form.get("library"))
    chunk_path = chunks_dir / f"chunk_{chunk_index:05d}"
    chunk.save(str(chunk_path))
    logger.info(f"[UPLOAD] Chunk {chunk_index+1}/{total_chunks} for {filename} (project {project_id})")

    received = len(list(chunks_dir.glob("chunk_*")))
    all_present = received >= total_chunks and all(
        (chunks_dir / f"chunk_{i:05d}").exists() for i in range(total_chunks)
    )
    if all_present:
        dest = project_dir / "input" / filename
        # Multiple chunk-upload requests for this project can arrive concurrently
        # (parallel batches) — only one should assemble the file and clean up.
        with _get_upload_lock(project_id):
            if not dest.exists():
                with open(str(dest), "wb") as out:
                    for i in range(total_chunks):
                        cp = chunks_dir / f"chunk_{i:05d}"
                        with open(str(cp), "rb") as cf:
                            out.write(cf.read())
                shutil.rmtree(str(chunks_dir), ignore_errors=True)
                logger.info(f"[UPLOAD] Assembled {filename} ({dest.stat().st_size // 1024 // 1024} MB)")
        with _upload_locks_guard:
            _upload_locks.pop(project_id, None)
        return jsonify({"project_id": project_id, "filename": filename, "complete": True})

    return jsonify({"project_id": project_id, "chunk_index": chunk_index, "received": received, "complete": False})


@app.route("/api/jobs")
def list_jobs():
    """List all queue jobs (active, queued, recent done)."""
    return jsonify({"jobs": job_queue.get_all_jobs(), "pause": job_queue.pause_state(), "rest": job_queue.rest_state()})


@app.route("/api/gpu/rest", methods=["GET", "POST"])
def gpu_rest():
    """Placa em descanso: a fila não começa aulas novas e os modelos saem da placa."""
    if request.method == "GET":
        return jsonify(job_queue.rest_state())
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or type(data.get("resting")) is not bool:
        return jsonify({"error": "Informe resting como true ou false"}), 400
    try:
        start = job_queue._ensure_worker_alive if REMOTE is None else None
        return jsonify(job_queue.set_resting(data["resting"], start_worker=start))
    except OSError:
        logger.exception("Não foi possível salvar o descanso da placa")
        return jsonify({"error": "Não foi possível salvar. Tente novamente."}), 500


@app.route("/api/warmup")
def warmup_status():
    """Progresso do carregamento dos modelos (tela de carregamento do site)."""
    if REMOTE is not None:
        # Modelos ficam na placa do Pod; aqui não há nada para aquecer.
        return jsonify({"state": "ready", "seconds": 0, "remote": True,
                        "steps": [{"label": "Placa de vídeo do RunPod", "status": "ready", "seconds": 0}]})
    if job_queue.resting and job_queue._active is None:
        # Só assistindo: nada de carregar modelos na placa.
        return jsonify({"state": "ready", "seconds": 0, "resting": True,
                        "steps": [{"label": "Placa de vídeo em descanso", "status": "ready", "seconds": 0}]})
    proc = job_queue._worker_process
    alive = proc is not None and proc.is_alive()
    try:
        with open(WARMUP_PATH, "r", encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, ValueError):
        status = None
    if not alive and job_queue._active is None:
        # Worker reciclado e ainda sem vídeo na fila: já liga outro pra aquecer.
        Thread(target=job_queue._ensure_worker_alive, daemon=True).start()
    if status is None or not alive or (proc is not None and status.get("pid") != proc.pid):
        # Worker ainda importando as bibliotecas (ou reiniciando).
        return jsonify({"state": "starting", "steps": []})
    return jsonify(status)


@app.route("/api/gpu")
def gpu_status():
    """Live GPU name / VRAM / temperature for the header widget."""
    import subprocess
    if REMOTE is not None:  # mostra a placa do Pod, que é a que está dublando
        try:
            data = REMOTE._json("GET", "/api/gpu", timeout=5)
            if data.get("name"):
                data["name"] = "RunPod · " + str(data["name"])
            return jsonify(data)
        except Exception:
            return jsonify({"ok": False})
    try:
        cmd = ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,utilization.gpu",
               "--format=csv,noheader,nounits"]
        visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",")[0].strip()
        if visible.isdigit():  # pod com várias placas: mostra a deste servidor
            cmd += ["-i", visible]
        out = subprocess.run(
            cmd,
            capture_output=True, text=True, errors="replace", timeout=5,
        ).stdout.strip().splitlines()[0]
        from gpu_status import parse_gpu_status
        return jsonify(parse_gpu_status(out))
    except Exception:
        return jsonify({"ok": False})


@app.route("/api/diagnostics")
def diagnostics():
    """Checagem do ambiente sob demanda (botão Diagnóstico do app)."""
    from diagnostics import run_diagnostics
    jobs = job_queue.get_all_jobs()
    queue_state = {
        "running": sum(1 for job in jobs if job.get("status") == "running"),
        "queued": sum(1 for job in jobs if job.get("status") == "queued"),
        "paused": job_queue._paused,
        "resting": job_queue.resting,
        "worker": bool(job_queue._worker_process and job_queue._worker_process.is_alive()),
    }
    origin = REMOTE.origin.split("//")[-1] if REMOTE is not None else None
    return jsonify(run_diagnostics(CONFIG, queue_state, origin))


_LAST_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")
_duration_cache: dict[str, tuple] = {}


def _lesson_seconds(project_dir: Path) -> float | None:
    """Duração aproximada da aula pelo fim da última legenda (não abre o vídeo)."""
    for name in ("output/pt.srt", "output/en.srt", "work/pt.srt", "work/en.srt"):
        path = project_dir / name
        try:
            stamp = path.stat().st_mtime
        except OSError:
            continue
        cached = _duration_cache.get(str(path))
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        spans = _LAST_TIME.findall(text)
        seconds = None
        if spans:
            h, m, s = spans[-1][4:7]
            seconds = int(h) * 3600 + int(m) * 60 + int(s)
        _duration_cache[str(path)] = (stamp, seconds)
        return seconds
    return None


@app.route("/api/downloads")
def list_downloads():
    """List every finished dubbed video across all projects, newest first."""
    videos = []
    if CONFIG.PROJECTS_DIR.exists():
        for project_dir in CONFIG.PROJECTS_DIR.iterdir():
            if not project_dir.is_dir():
                continue
            output_dir = project_dir / "output"
            if not output_dir.exists():
                continue
            for f in output_dir.iterdir():
                if (project_dir / "cancelled.json").exists():
                    continue
                if f.is_file() and f.suffix.lower() == ".mp4" and "_dublado_pt" in f.name:
                    stat = f.stat()
                    url = f"/api/file/{project_dir.name}/output/{quote(f.name)}"
                    videos.append({
                        "project_id": project_dir.name,
                        "filename": f.name,
                        "rel_path": _project_meta(project_dir.name).get("rel_path", ""),
                        "size_mb": round(stat.st_size / 1024 / 1024, 1),
                        "modified": stat.st_mtime,
                        "duration": _lesson_seconds(project_dir),
                        "url": url,
                        "download_url": url + "?download=1",
                    })
    videos.extend(watch_library.originals(
        CONFIG.PROJECTS_DIR,
        has_dub=lambda pid: _dubbed_video(pid) is not None
                and not (CONFIG.PROJECTS_DIR / pid / "cancelled.json").exists(),
    ))
    videos.sort(key=lambda v: v["modified"], reverse=True)
    return jsonify({"videos": videos})


def _is_local_request() -> bool:
    """Only the desktop app on this PC may point the Library at files on disk."""
    host = os.environ.get("DUB_HOST", "127.0.0.1")
    return host in ("127.0.0.1", "localhost", "::1") and request.remote_addr in ("127.0.0.1", "::1")


@app.route("/api/library/add-local", methods=["POST"])
def library_add_local():
    """"Só assistir" no app: registra as aulas pelo caminho no PC, sem copiar."""
    if not _is_local_request():
        return jsonify({"error": "Disponível só no app do PC"}), 403
    items = (request.get_json(silent=True) or {}).get("files")
    if not isinstance(items, list) or not items or len(items) > 5000:
        return jsonify({"error": "Nenhum vídeo enviado"}), 400
    added, errors = watch_library.add_local(CONFIG.PROJECTS_DIR, items, _safe_rel_path)
    return jsonify({"added": added, "errors": errors[:20]})


@app.route("/api/original/<project_id>")
def serve_original(project_id):
    """The original video of a Library lesson (with byte ranges, for seeking)."""
    video = watch_library.source_video(CONFIG.PROJECTS_DIR, project_id)
    if video is None or not watch_library.read_meta(CONFIG.PROJECTS_DIR, project_id).get("library"):
        return jsonify({"error": "Not found"}), 404
    mime = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
            ".mkv": "video/x-matroska", ".avi": "video/x-msvideo"}.get(video.suffix.lower())
    if request.args.get("download"):
        return send_file(str(video), mimetype=mime, as_attachment=True, download_name=video.name)
    return send_file(str(video), mimetype=mime, conditional=True)


@app.route("/api/original/<project_id>/subtitles.vtt")
def serve_original_subtitles(project_id):
    """The course's own .srt (next to the video), as WebVTT for the player."""
    video = watch_library.source_video(CONFIG.PROJECTS_DIR, project_id)
    srt = watch_library.source_subtitles(video) if video else None
    if srt is None:
        return jsonify({"error": "Not found"}), 404
    with open(srt, "r", encoding="utf-8-sig", errors="replace") as f:
        return Response(watch_library.srt_to_vtt(f.read()), mimetype="text/vtt")


def _dubbed_video(project_id: str) -> Path | None:
    output_dir = CONFIG.PROJECTS_DIR / project_id / "output"
    if "/" in project_id or ".." in project_id or not output_dir.is_dir():
        return None
    for f in output_dir.iterdir():
        if f.is_file() and f.suffix.lower() == ".mp4" and "_dublado_pt" in f.name:
            return f
    return None


THUMBS_DIR = CONFIG.BASE_DIR / "data" / "thumbs"
_thumb_lock = Lock()


@app.route("/api/thumb/<project_id>")
def video_thumb(project_id):
    """One small frame of a dubbed video, used as the blurred course cover in the
    library. Extracted once with ffmpeg and cached in data/thumbs."""
    import subprocess
    video = _dubbed_video(project_id)
    if video is None and watch_library.read_meta(CONFIG.PROJECTS_DIR, project_id).get("library"):
        video = watch_library.source_video(CONFIG.PROJECTS_DIR, project_id)
    if video is None:
        return jsonify({"error": "Not found"}), 404
    thumb = THUMBS_DIR / f"{project_id}.jpg"
    with _thumb_lock:
        if not thumb.exists() or thumb.stat().st_mtime < video.stat().st_mtime:
            THUMBS_DIR.mkdir(parents=True, exist_ok=True)
            try:
                dur = float(subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                    capture_output=True, text=True, timeout=20).stdout.strip() or 0)
            except Exception:
                dur = 0
            # ~20% in skips intro cards/logos; capped so long lessons don't seek far.
            at = max(1.0, min(dur * 0.2, 90.0)) if dur > 2 else 0
            try:
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video),
                     "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "6", str(thumb)],
                    capture_output=True, timeout=30, check=True)
            except Exception as e:
                logger.warning(f"[THUMB] {project_id}: {e}")
                return jsonify({"error": "thumb failed"}), 500
    resp = send_file(str(thumb), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


class _ZipStream:
    """Write-only sink for zipfile that hands written bytes to a generator.
    Not seekable, so zipfile streams entries with data descriptors."""

    def __init__(self):
        self._chunks = []

    def write(self, b):
        self._chunks.append(bytes(b))
        return len(b)

    def flush(self):
        pass

    def pop(self) -> bytes:
        data, self._chunks = b"".join(self._chunks), []
        return data


@app.route("/api/downloads/zip")
def download_zip():
    import zipfile
    ids = [i for i in (request.args.get("ids") or "").split(",") if i]
    if not ids:
        ids = [d.name for d in CONFIG.PROJECTS_DIR.iterdir() if d.is_dir()] if CONFIG.PROJECTS_DIR.exists() else []
    files = [(i, f) for i, f in ((i, _dubbed_video(i)) for i in ids) if f]
    if not files:
        return jsonify({"error": "Nenhum video pronto para baixar"}), 404

    def generate():
        sink = _ZipStream()
        used = set()
        # Videos are already compressed: store them as-is (fast, no CPU).
        with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            # Mesma estrutura de pastas do curso (quando veio de uma pasta),
            # em ordem: NK101/1. Intro/2. Aula.mp4 ...
            import re as _re
            def _natural(pf):
                return [int(t) if t.isdigit() else t for t in _re.split(r"(\d+)", _library_name(*pf).lower())]
            files.sort(key=_natural)
            for pid, f in files:
                name = _library_name(pid, f)
                base, n = name[:-4], 2
                while name in used:  # same lesson name twice
                    name = f"{base} ({n}).mp4"; n += 1
                used.add(name)
                with zf.open(name, "w", force_zip64=True) as dest, open(f, "rb") as src:
                    while True:
                        chunk = src.read(1024 * 1024)
                        if not chunk:
                            break
                        dest.write(chunk)
                        yield sink.pop()
                yield sink.pop()
        yield sink.pop()

    stamp = time.strftime("%Y-%m-%d")
    # Zip de uma pasta/módulo: leva o nome dela ("NK101 (dublado).zip").
    label = _safe_rel_path(request.args.get("name", "")).replace("/", " - ")[:120]
    zip_name = f"{label} (dublado).zip" if label else f"videos_dublados_{stamp}.zip"
    return Response(generate(), mimetype="application/zip", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(zip_name)}",
    })


def _delete_library_projects(ids):
    active = {j["project_id"] for j in job_queue.get_all_jobs() if j["status"] in ("running", "queued")}
    if active.intersection(ids):
        return jsonify({"error": "Conclua ou cancele a fila desta pasta antes de excluir."}), 409
    removed = []
    try:
        for pid in ids:
            remove_outputs(CONFIG.PROJECTS_DIR, LIBRARY_DIR, THUMBS_DIR, pid, _project_meta(pid).get("rel_path", ""))
            if _project_meta(pid).get("library"):  # tira da Biblioteca; o vídeo do PC fica
                watch_library.update_meta(CONFIG.PROJECTS_DIR, pid, library=False)
            PLAYBACK.remove_many([pid])
            removed.append(pid)
    except (OSError, ValueError):
        return jsonify({"error": "Não foi possível excluir todos os arquivos. Feche o player e tente novamente.", "deleted": removed}), 423
    return jsonify({"status": "deleted", "deleted": removed})


@app.route("/api/library/delete-folder", methods=["POST"])
def delete_library_folder():
    folder = (request.get_json(silent=True) or {}).get("path")
    try:
        folder_parts(folder)
    except ValueError:
        return jsonify({"error": "Pasta inválida"}), 400
    ids = [p.name for p in CONFIG.PROJECTS_DIR.iterdir() if p.is_dir() and matches_folder(_project_meta(p.name).get("rel_path", ""), folder)]
    if not ids:
        return jsonify({"error": "Pasta não encontrada"}), 404
    return _delete_library_projects(ids)


@app.route("/api/downloads/<project_id>", methods=["DELETE"])
def delete_download(project_id):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        return jsonify({"error": "Projeto inválido"}), 400
    if not (CONFIG.PROJECTS_DIR / project_id / "output").exists() and not _project_meta(project_id).get("library"):
        return jsonify({"error": "Not found"}), 404
    return _delete_library_projects([project_id])


@app.route("/api/studio/<pid>")
def studio_lesson(pid):
    from studio import project_path
    from utils import read_srt
    try:
        project = project_path(CONFIG.PROJECTS_DIR, pid)
        cues = read_srt(project / "work/pt.srt")
        if not cues:
            raise ValueError("Não há falas traduzidas")
        segments = project / "work/pt_segments"
        editable = all((segments / f"{c.index:03d}.wav").exists() for c in cues)
        return jsonify({"editable": editable, "cues": [{"index": c.index, "start": c.start, "end": c.end, "text": c.text} for c in cues]})
    except (ValueError, OSError):
        return jsonify({"error": "Esta aula não tem os materiais de edição. Gere-a novamente com esta versão para habilitar correções."}), 404


@app.route("/api/studio/<pid>", methods=["POST"])
def studio_generate(pid):
    from studio import project_path, validate_task
    try:
        project = project_path(CONFIG.PROJECTS_DIR, pid)
        data = request.get_json(silent=True) or {}
        task = validate_task({"id": uuid.uuid4().hex, "kind": data.get("kind"), "cue": data.get("cue"), "text": data.get("text")})
        if task["kind"] == "preview_initial":
            raise ValueError("Use Gerar prévia na seleção de vídeos")
        from utils import read_srt
        cues = read_srt(project / "work/pt.srt")
        if not any(c.index == task["cue"] for c in cues):
            raise ValueError("Fala não encontrada")
        if task["kind"] == "replace" and not all((project / "work/pt_segments" / f"{c.index:03d}.wav").is_file() for c in cues):
            raise ValueError("Faltam segmentos; gere esta aula novamente para habilitar correções")
        settings = json.loads((project / "job.json").read_text(encoding="utf-8"))
        settings["_studio_task"] = task
        sid = pid + "-studio-" + task["id"]
        sse_queues[sid] = Queue(maxsize=500)
        job_queue.enqueue(sid, pid, ("Prévia: " if task["kind"] == "preview" else "Corrigir fala: ") + _project_meta(pid).get("rel_path", pid), settings)
        return jsonify({"session_id": sid})
    except (ValueError, OSError, AttributeError) as error:
        return jsonify({"error": str(error)}), 409


@app.route("/api/storage", methods=["GET", "POST"])
def storage_status():
    from storage_tools import archive, clean, clean_inputs, summary
    with job_queue._lock:
        # Include every queued project: a prefetch may already be working on it.
        busy = {j["project_id"] for j in ([job_queue._active] if job_queue._active else []) + job_queue._queue}
    # Apagar fora do lock: um curso inteiro pode levar minutos e travaria a fila.
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if data.get("confirm") is not True:
            return jsonify({"error": "Confirme a limpeza"}), 400
        if data.get("archive") is True:
            # Cancelados/erros antigos, nunca com o único vídeo original.
            return jsonify(archive(CONFIG.PROJECTS_DIR, busy))
        if data.get("inputs") is True:
            # Só cópias cujo original ainda existe no disco (storage_tools).
            return jsonify(clean_inputs(CONFIG.PROJECTS_DIR, busy))
        return jsonify(clean(CONFIG.PROJECTS_DIR, busy))
    return jsonify(summary(CONFIG.PROJECTS_DIR, busy))


@app.route("/api/queue/pause", methods=["POST"])
def pause_queue():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or type(data.get("paused")) is not bool:
        return jsonify({"error": "Informe paused como true ou false"}), 400
    try:
        return jsonify({"pause": job_queue.set_paused(data["paused"])})
    except OSError:
        logger.exception("Não foi possível salvar a pausa da fila")
        return jsonify({"error": "Não foi possível salvar a pausa. Tente novamente."}), 500


@app.route("/api/queue/move", methods=["POST"])
def move_queue_job():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"queue": job_queue.move_job(data.get("session_id"), data.get("action"))})
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/queue/cancel", methods=["POST"])
def cancel_queue_jobs():
    try:
        result = job_queue.cancel_many((request.get_json(silent=True) or {}).get("sessions"))
    except ValueError:
        return jsonify({"error": "Itens da fila inválidos"}), 400
    if REMOTE is not None:
        # Aulas da fila que já tinham sido enviadas ao Pod antes da vez delas.
        cancelled = {r["session_id"] for r in result if r.get("status") == "cancelled"}
        for job in job_queue.get_all_jobs():
            remote_file = CONFIG.PROJECTS_DIR / job["project_id"] / "remote.json"
            if job["session_id"] in cancelled and remote_file.exists():
                info = remote_gpu._read_json(remote_file)
                remote_file.unlink(missing_ok=True)
                Thread(target=REMOTE.cancel, args=(info,), daemon=True).start()
    return jsonify({"jobs": result})


@app.route("/api/start", methods=["POST"])
def start_pipeline():
    """Start the dubbing pipeline for a project (queued)."""
    data = request.json or {}
    project_id = data.get("project_id")
    import re
    if not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        return jsonify({"error": "project_id required"}), 400

    input_dir = CONFIG.PROJECTS_DIR / project_id / "input"
    try:  # aula adicionada só para assistir: o vídeo do PC entra agora
        watch_library.copy_source_to_input(CONFIG.PROJECTS_DIR, project_id, _link_or_copy)
    except OSError as e:
        logger.warning(f"[START] Couldn't copy the original of {project_id}: {e}")
    if not input_dir.exists() or not any(input_dir.iterdir()):
        return jsonify({"error": "Upload incompleto: video nao encontrado no servidor. Reenvie o arquivo."}), 400

    session_id = data.get("session_id", project_id)
    filename = data.get("filename", "video")
    _save_rel_path(project_id, data.get("rel_path"))

    tts_engine = data.get("tts_engine", "qwen")
    # Qwen speaks whole phrases far more naturally than 7-word fragments, so its
    # cues default longer; Edge keeps the short subtitle-sized defaults.
    long_cues = tts_engine == "qwen"
    words_per_cue = int(data.get("words_per_cue", 12 if long_cues else 7))
    config_overrides = {
        "enable_vocal_separation": data.get("vocal_separation", True),
        "tts_engine": tts_engine,
        "TRANSLATION_ENGINE": data.get("translation_engine", "opus-mt"),
        "OLLAMA_MODEL": data.get("ollama_model", "llama3.2"),
        "EDGE_TTS_VOICE": data.get("edge_voice", "pt-BR-ThalitaMultilingualNeural"),
        "ENHANCE_REFERENCE_AUDIO": data.get("enhance_reference_audio", True),
        "BACKGROUND_VOLUME": float(data.get("bg_volume", 0.7)),
        "DUB_VOLUME": float(data.get("dub_volume", 1.0)),
        "MAX_SPEED_RATIO": float(data.get("max_speed", 1.5)),
        "STRETCH_METHOD": data.get("stretch_method", "atempo"),
        "WORDS_PER_CUE": words_per_cue,
        "MAX_WORDS_PER_CUE": max(int(data.get("max_words_per_cue", 18 if long_cues else 10)), words_per_cue),
        "MAX_CHARS_PER_CUE": int(data.get("max_chars_per_cue", 100 if long_cues else 45)),
        "MIN_CUE_DURATION": float(data.get("min_cue_duration", 1.0)),
        "MIN_CUE_GAP": float(data.get("min_cue_gap", 0.08)),
        "MAX_CUE_DURATION": float(data.get("max_cue_duration", 10.0)),
    }
    if data.get("preview_only") is True:
        config_overrides["_studio_task"] = {"kind": "preview_initial", "id": uuid.uuid4().hex}
    if data.get("reference_audio"):
        config_overrides["reference_audio_path"] = data["reference_audio"]
    voice_id = data.get("voice_id")
    if voice_id and tts_engine == "qwen":
        meta = _voice_meta(VOICES_DIR / voice_id)
        if meta is None:
            return jsonify({"error": "Voz escolhida nao encontrada — escolha outra."}), 400
        config_overrides["reference_audio_path"] = str(VOICES_DIR / voice_id / "voice.wav")
        config_overrides["reference_text"] = meta.get("text", "")
        config_overrides["reference_language"] = meta.get("language", "")
    try:
        with open(CONFIG.PROJECTS_DIR / project_id / "job.json", "w", encoding="utf-8") as f:
            json.dump(config_overrides, f, ensure_ascii=False, indent=2)
    except OSError as e:
        logger.warning(f"[START] Couldn't save job settings for {project_id}: {e}")

    # Set up SSE queue
    q = Queue(maxsize=500)
    sse_queues[session_id] = q

    try:
        position = job_queue.enqueue(session_id, project_id, filename, config_overrides)
    except ValueError as error:
        sse_queues.pop(session_id, None)
        return jsonify({"error": str(error)}), 409

    result = {"status": "started", "project_id": project_id}
    if position > 0:
        result["queue_position"] = position
        sse_send(session_id, "queue", {"position": position, "message": f"Aguardando na fila - posicao {position}"})

    return jsonify(result)


@app.route("/api/queue/<session_id>")
def queue_status(session_id):
    return jsonify(job_queue.get_position(session_id))


@app.route("/api/events/<session_id>")
def sse_stream(session_id):
    """SSE endpoint for real-time progress."""
    # Don't overwrite the queue if start_pipeline already created one
    if session_id not in sse_queues:
        if job_queue.get_position(session_id)["status"] == "unknown":
            # Job already finished (or never existed): tell the page to stop
            # listening instead of holding a stream open on pings forever.
            return Response("event: gone\ndata: {}\n\n", mimetype="text/event-stream")
        sse_queues[session_id] = Queue(maxsize=500)

    q = sse_queues[session_id]

    def generate():
        while True:
            try:
                event, data = q.get(timeout=25)
            except Empty:
                if session_id not in sse_queues:
                    break  # job already finished and nothing left to send
                yield f"event: ping\ndata: {{}}\n\n"
                continue
            # "error" is reserved by EventSource for connection failures, so job
            # failures go out as "job_error".
            name = "job_error" if event == "error" else event
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
            if event in TERMINAL_EVENTS:
                break

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.route("/api/result/<project_id>")
def get_result(project_id):
    """Get pipeline results and file paths."""
    project_dir = CONFIG.PROJECTS_DIR / project_id
    if not project_dir.exists():
        return jsonify({"error": "Project not found"}), 404

    work_dir = project_dir / "work"
    output_dir = project_dir / "output"

    result = {"project_id": project_id}

    # Check which files exist — return URLs instead of absolute paths
    # Find the output video (name varies: *_dublado_pt.mp4)
    video_file = None
    if output_dir.exists():
        for f in output_dir.iterdir():
            if f.is_file() and f.suffix.lower() == ".mp4" and "_dublado_pt" in f.name:
                video_file = f
                break
        if not video_file:
            # Fallback to old naming
            fallback = output_dir / "dubbed_video.mp4"
            if fallback.exists():
                video_file = fallback

    file_map = {
        "vocals": work_dir / "vocals.wav",
        "background": work_dir / "background.wav",
        "dubbed_vocals": work_dir / "dubbed_vocals.wav",
        "final_audio": work_dir / "final_audio.wav",
        "en_srt": work_dir / "en.srt",
        "pt_srt": work_dir / "pt.srt",
        "video": video_file,
        "pt_vtt": output_dir / "pt.vtt",
        "en_vtt": output_dir / "en.vtt",
    }

    result["files"] = {}
    if video_file is None and _project_meta(project_id).get("library"):
        original = watch_library.source_video(CONFIG.PROJECTS_DIR, project_id)
        if original is not None:
            result["original"] = True
            result["original_video"] = f"/api/original/{project_id}"
            if watch_library.source_subtitles(original):
                result["original_vtt"] = f"/api/original/{project_id}/subtitles.vtt"
    for name, path in file_map.items():
        if path and path.exists():
            # Use relative URL instead of absolute filesystem path
            # Determine subdir (work/ or output/)
            if path.parent.name == "output":
                result["files"][name] = f"/api/file/{project_id}/output/{quote(path.name)}"
            elif path.parent.name == "work":
                result["files"][name] = f"/api/file/{project_id}/work/{quote(path.name)}"
            else:
                result["files"][name] = None
        else:
            result["files"][name] = None

    # Read SRT content
    for srt_name in ("en_srt", "pt_srt"):
        path = file_map[srt_name]
        if path and path.exists():
            with open(path, "r", encoding="utf-8") as f:
                result[srt_name + "_content"] = f.read()
        else:
            result[srt_name + "_content"] = ""

    # Pipeline state
    state_file = project_dir / "state.json"
    if state_file.exists():
        with open(state_file, "r", encoding="utf-8") as f:
            result["state"] = json.load(f)
    else:
        result["state"] = None

    return jsonify(result)


@app.route("/api/file/<project_id>/<path:filepath>")
def serve_file(project_id, filepath):
    """Serve a file from a project directory (output/ or work/)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        return jsonify({"error": "Invalid project"}), 400
    project_dir = (CONFIG.PROJECTS_DIR / project_id).resolve()
    full_path = (project_dir / filepath).resolve()
    # Cobre "..", caminho absoluto (C:\...) e barras invertidas.
    if not full_path.is_relative_to(project_dir):
        return jsonify({"error": "Invalid path"}), 400
    if not full_path.exists() or not full_path.is_file():
        return jsonify({"error": "File not found"}), 404

    # Set correct MIME type for VTT subtitles
    mime_map = {
        ".vtt": "text/vtt",
        ".srt": "text/plain",
        ".mp4": "video/mp4",
        ".wav": "audio/wav",
        ".mkv": "video/x-matroska",
        ".avi": "video/x-msvideo",
        ".mov": "video/quicktime",
        ".webm": "video/webm",
    }
    ext = Path(filepath).suffix.lower()
    mimetype = mime_map.get(ext)
    if request.args.get("download"):
        # Some browsers ignore <a download> and just open the video in a tab;
        # Content-Disposition makes every browser save it, with its real name.
        return send_file(str(full_path), mimetype=mimetype, as_attachment=True, download_name=full_path.name)
    return send_file(str(full_path), mimetype=mimetype)


# ── Saved reference voices ───────────────────────────────────────────
# Each voice lives in data/voices/<id>/ as voice.wav (24kHz mono, <=20s) plus
# meta.json with its transcript — Qwen clones much better knowing what was said.

VOICES_DIR = CONFIG.BASE_DIR / "data" / "voices"
VOICE_MAX_SEC = 20
_voice_whisper = None
_voice_whisper_lock = Lock()


def _voice_meta(voice_dir: Path) -> dict | None:
    try:
        with open(voice_dir / "meta.json", "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["id"] = voice_dir.name
        meta["audio_url"] = f"/api/voices/{voice_dir.name}/audio"
        return meta
    except Exception:
        return None


def _transcribe_voice(wav_path: Path) -> tuple[str, str]:
    """Transcribe a short clip on CPU so it never competes with a running job for VRAM."""
    global _voice_whisper
    with _voice_whisper_lock:
        if _voice_whisper is None:
            from faster_whisper import WhisperModel
            _voice_whisper = WhisperModel(
                CONFIG.WHISPER_MODEL, device="cpu", compute_type="int8",
                download_root=str(CONFIG.MODEL_CACHE_DIR / "whisper"),
            )
        segments, info = _voice_whisper.transcribe(str(wav_path), beam_size=5, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
    return text, info.language


@app.route("/api/voices")
def list_voices():
    voices = []
    if VOICES_DIR.exists():
        for d in VOICES_DIR.iterdir():
            meta = _voice_meta(d) if d.is_dir() else None
            if meta:
                voices.append(meta)
    voices.sort(key=lambda v: v.get("created", 0), reverse=True)
    return jsonify({"voices": voices})


@app.route("/api/voices", methods=["POST"])
def add_voice():
    import shutil
    import subprocess
    f = request.files.get("audio")
    if not f:
        return jsonify({"error": "Nenhum audio enviado"}), 400
    name = (request.form.get("name") or "").strip()[:40] or "Minha voz"
    voice_id = uuid.uuid4().hex[:10]
    voice_dir = VOICES_DIR / voice_id
    voice_dir.mkdir(parents=True, exist_ok=True)
    raw = voice_dir / ("upload" + (Path(f.filename or "").suffix or ".webm"))
    f.save(str(raw))
    wav = voice_dir / "voice.wav"
    try:
        # Trim leading silence, cap the length, even out the volume.
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-i", str(raw),
            "-af", "silenceremove=start_periods=1:start_threshold=-45dB,loudnorm=I=-18",
            "-t", str(VOICE_MAX_SEC), "-ar", "24000", "-ac", "1", str(wav),
        ], check=True, capture_output=True, timeout=120)
        raw.unlink(missing_ok=True)
        import soundfile as _sf
        duration = _sf.info(str(wav)).duration
        if duration < 3:
            raise ValueError("Audio muito curto — grave pelo menos 5 segundos de fala")
        text, lang = _transcribe_voice(wav)
        if not text:
            raise ValueError("Nao deu para entender a fala no audio")
    except Exception as e:
        shutil.rmtree(str(voice_dir), ignore_errors=True)
        msg = str(e) if isinstance(e, ValueError) else f"Falha ao processar o audio: {e}"
        return jsonify({"error": msg}), 400

    meta = {"name": name, "text": text, "language": lang,
            "duration": round(duration, 1), "created": time.time()}
    with open(voice_dir / "meta.json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    logger.info(f"[VOICES] Saved voice '{name}' ({duration:.1f}s, {lang}): {text[:60]}")
    return jsonify(_voice_meta(voice_dir))


@app.route("/api/voices/<voice_id>/audio")
def voice_audio(voice_id):
    wav = VOICES_DIR / voice_id / "voice.wav"
    if "/" in voice_id or ".." in voice_id or not wav.exists():
        return jsonify({"error": "Not found"}), 404
    return send_file(str(wav), mimetype="audio/wav")


@app.route("/api/voices/<voice_id>", methods=["DELETE"])
def delete_voice(voice_id):
    import shutil
    voice_dir = VOICES_DIR / voice_id
    if "/" in voice_id or ".." in voice_id or not voice_dir.is_dir():
        return jsonify({"error": "Not found"}), 404
    shutil.rmtree(str(voice_dir), ignore_errors=True)
    return jsonify({"status": "deleted"})


@app.route("/api/config", methods=["GET"])
def get_config():
    """Return current configuration defaults."""
    return jsonify({
        "processing_mode": "runpod" if os.environ.get("DUB_REMOTE") == "1" else ("runpod-gpu" if REMOTE is not None else "local"),
        "words_per_cue": CONFIG.WORDS_PER_CUE,
        "max_words_per_cue": CONFIG.MAX_WORDS_PER_CUE,
        "max_chars_per_cue": CONFIG.MAX_CHARS_PER_CUE,
        "min_cue_duration": CONFIG.MIN_CUE_DURATION,
        "max_cue_duration": CONFIG.MAX_CUE_DURATION,
        "max_speed_ratio": CONFIG.MAX_SPEED_RATIO,
        "min_speed_ratio": CONFIG.MIN_SPEED_RATIO,
        "stretch_method": CONFIG.STRETCH_METHOD,
        "background_volume": CONFIG.BACKGROUND_VOLUME,
        "dub_volume": CONFIG.DUB_VOLUME,
        "tts_engine": CONFIG.tts_engine,
        "edge_voice": CONFIG.EDGE_TTS_VOICE,
        "vocal_separation": CONFIG.enable_vocal_separation,
    })


if _IS_MAIN_PROCESS:
    # Liga o worker JÁ, sem esperar o 1º upload: ele carrega os modelos na
    # placa enquanto você escolhe os vídeos (o site mostra o progresso).
    try:
        WARMUP_PATH.unlink(missing_ok=True)
    except OSError:
        pass
    # A placa só é usada depois da escolha na tela de abertura ("Dublar" liga o
    # aquecimento pelo /api/warmup; "Só assistir" deixa a placa em descanso).
    job_queue.hold_for_choice(45)
    try:
        from studio import recover_commits
        recover_commits(CONFIG.PROJECTS_DIR)
        job_queue.restore_queue()
    except (OSError, ValueError):
        import shutil
        journal = CONFIG.PROJECTS_DIR / ".queue.json"
        if journal.exists():
            shutil.copy2(journal, journal.with_name(".queue-recovery-" + str(int(time.time())) + ".json"))
        job_queue.set_paused(True)
        logger.exception("Fila salva inválida; cópia preservada e recuperação pausada")
    # Com várias instâncias na mesma pasta, só a principal cuida disso: senão
    # as duas retomariam os mesmos projetos e as duas mexeriam nos arquivos.
    if int(os.environ.get("DUB_LANE", "0") or 0) == 0:
        # Em segundo plano: a varredura de centenas de projetos não pode atrasar
        # a primeira resposta do site.
        Thread(target=_resume_unfinished_projects, daemon=True).start()
        # Em segundo plano: se o disco estiver quase cheio, libera temporários.
        Thread(target=_auto_clean_storage, daemon=True).start()


if __name__ == "__main__":
    # Vai aquecendo enquanto a pessoa lê a escolha da abertura: se ela escolher
    # "Assistir", set_resting descarrega o worker em seguida, então o desperdício
    # é pequeno e quem escolhe "Dublar" já encontra parte do caminho pronta.
    if not job_queue.resting:
        Thread(target=job_queue._ensure_worker_alive, daemon=True).start()
    # DUB_PORT: uma porta por placa quando o pod tem várias (runpod/iniciar.sh).
    PORT = int(os.environ.get("DUB_PORT", "5000"))
    print("\n  +======================================+")
    print("  |     LuminaDub AI - Server v2.1       |")
    print(f"  |     http://localhost:{PORT:<16}|")
    print("  +======================================+\n")
    # Waitress em todo lugar: o gunicorn faz fork do processo depois que a fila
    # já criou o motor de dublagem, e o processo novo não consegue mais
    # acompanhar esse motor ("can only test a child process").
    try:
        from waitress import serve as waitress_serve
        print("  Using waitress")
        # Each open /api/events/<sid> SSE stream blocks a waitress thread for as
        # long as that video sits in queue + processes — with a batch of 50
        # videos that's up to 50 threads tied up on top of normal upload/poll
        # traffic. 16 was nowhere near enough and stalled everything once the
        # pool filled up; these threads are I/O-bound (blocked on a queue.get),
        # not CPU-bound, so a much larger pool is cheap.
        waitress_serve(app, host=os.environ.get("DUB_HOST", "127.0.0.1"), port=PORT, threads=128, max_request_body_size=10*1024*1024*1024)
    except ImportError:
        print("  Using Flask dev server (install waitress)")
        app.run(host=os.environ.get("DUB_HOST", "127.0.0.1"), port=PORT, debug=False, threaded=True)
