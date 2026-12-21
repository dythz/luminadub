"""Modo misto: a fila e a biblioteca ficam no PC; só a dublagem roda na GPU do
RunPod. Para cada aula, o vídeo é enviado ao servidor do Pod, o Pod dubla e o
resultado (vídeo dublado e legendas) volta para a pasta do projeto no PC, no
mesmo formato de uma dublagem local. Depois o projeto é apagado do Pod.

O progresso do envio para o Pod fica em <projeto>/remote.json, então uma aula
interrompida (app fechado, internet caiu) continua de onde parou."""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger("remote_gpu")

CHUNK_BYTES = 48 * 1024 * 1024
# Quantas partes do vídeo sobem ao Pod ao mesmo tempo (uma conexão só enche
# menos a internet do que várias).
UPLOAD_THREADS = 4
VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv", ".webm")
RUNPOD_HOST = re.compile(r"^[a-z0-9]+-([1-9][0-9]{0,4})\.proxy\.runpod\.net$")
PRIVATE_SUFFIXES = (".local", ".internal", ".lan", ".localhost", ".home.arpa")
DNS_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,256}$")


def valid_origin(origin: str) -> bool:
    """HTTPS público, sem caminho/porta/parâmetros. Aceita RunPod e qualquer
    provedor de GPU que exponha o servidor por um túnel HTTPS."""
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or not parts.hostname:
        return False
    if parts.username or parts.password or parts.path not in ("", "/") or parts.query or parts.fragment:
        return False
    if port not in (None, 443):
        return False
    host = parts.hostname.lower()
    if len(host) > 253:
        return False
    if "proxy.runpod.net" in host:
        match = RUNPOD_HOST.fullmatch(host)
        return bool(match) and int(match.group(1)) <= 65535
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    if host == "localhost" or host.endswith(PRIVATE_SUFFIXES):
        return False
    return bool(DNS_NAME.fullmatch(host))
STAGES = ["extract", "separate", "transcribe", "translate", "synthesize", "sync", "merge"]
# config_overrides do job local -> campos de /api/start do servidor do Pod.
START_FIELDS = {
    "enable_vocal_separation": "vocal_separation",
    "tts_engine": "tts_engine",
    "TRANSLATION_ENGINE": "translation_engine",
    "OLLAMA_MODEL": "ollama_model",
    "EDGE_TTS_VOICE": "edge_voice",
    "ENHANCE_REFERENCE_AUDIO": "enhance_reference_audio",
    "BACKGROUND_VOLUME": "bg_volume",
    "DUB_VOLUME": "dub_volume",
    "MAX_SPEED_RATIO": "max_speed",
    "STRETCH_METHOD": "stretch_method",
    "WORDS_PER_CUE": "words_per_cue",
    "MAX_WORDS_PER_CUE": "max_words_per_cue",
    "MAX_CHARS_PER_CUE": "max_chars_per_cue",
    "MIN_CUE_DURATION": "min_cue_duration",
    "MIN_CUE_GAP": "min_cue_gap",
    "MAX_CUE_DURATION": "max_cue_duration",
}


class RemoteError(Exception):
    """Falha que deve aparecer para o usuário (mensagem em português)."""


class Cancelled(Exception):
    pass


class Lost(RemoteError):
    """O Pod não conhece mais a aula (foi reiniciado ou trocado)."""


def from_env(environ) -> "RemoteGPU | None":
    origin = (environ.get("DUB_REMOTE_GPU_URL") or "").strip().rstrip("/")
    token = environ.get("DUB_REMOTE_GPU_TOKEN") or ""
    if not origin:
        return None
    if not valid_origin(origin) or not TOKEN_RE.match(token):
        log.error("[GPU] URL ou token do servidor remoto inválidos; dublando neste PC")
        return None
    return RemoteGPU(origin, token)


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, value) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


class RemoteGPU:
    def __init__(self, origin: str, token: str, session=None, sleep=time.sleep,
                 poll_seconds: float = 3.0, offline_limit: float = 900.0):
        if session is None:
            import requests
            session = requests.Session()
        self.origin = origin
        self.session = session
        self.session.headers["Authorization"] = "Bearer " + token
        self.sleep = sleep
        self.poll_seconds = poll_seconds
        self.offline_limit = offline_limit
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    # ── HTTP ──────────────────────────────────────────────────────────
    def _call(self, method: str, path: str, *, timeout=60, ok=(200,), **kwargs):
        try:
            response = self.session.request(method, self.origin + path, timeout=timeout, **kwargs)
        except Exception as error:  # rede caiu, Pod desligado
            raise ConnectionError(str(error)) from error
        if response.status_code == 401:
            raise RemoteError("O Pod recusou o token. Confira a conexão do RunPod.")
        if response.status_code not in ok:
            raise ConnectionError(f"HTTP {response.status_code} em {path}")
        return response

    def _json(self, method: str, path: str, **kwargs):
        return self._call(method, path, **kwargs).json()

    def health(self) -> dict:
        return self._json("GET", "/api/remote/health", timeout=15)

    def _retrying(self, what: str, fn, should_stop=lambda: False):
        """Repete chamadas de rede por até offline_limit segundos (Pod
        reiniciando, internet oscilando) antes de desistir."""
        started = time.monotonic()
        while True:
            try:
                return fn()
            except ConnectionError as error:
                if should_stop():
                    raise Cancelled()
                if time.monotonic() - started > self.offline_limit:
                    raise RemoteError(f"Sem resposta do Pod ({what}). Confira se ele está ligado.") from error
                log.warning(f"[RUNPOD] {what}: {error}; tentando de novo")
                self.sleep(5)

    # ── Etapas ────────────────────────────────────────────────────────
    def submit(self, project_dir: Path, session_id: str, filename: str, rel_path: str,
               config_overrides: dict, on_progress, should_stop) -> dict:
        # O envio antecipado (próxima aula) e a aula ativa podem pedir o mesmo
        # projeto ao mesmo tempo: só um envia, o outro espera e reaproveita.
        with self._guard:
            lock = self._locks.setdefault(str(project_dir), threading.Lock())
        with lock:
            return self._submit(project_dir, filename, rel_path, config_overrides, on_progress, should_stop)

    def _submit(self, project_dir: Path, filename: str, rel_path: str,
                config_overrides: dict, on_progress, should_stop) -> dict:
        state_path = project_dir / "remote.json"
        info = _read_json(state_path) or {}
        if info.get("origin") != self.origin:
            info = {"origin": self.origin, "remote_pid": uuid.uuid4().hex[:12]}
        info.setdefault("session", "pc-" + info["remote_pid"])
        if info.get("submitted"):
            return info
        _write_json(state_path, info)

        videos = sorted(p for p in (project_dir / "input").iterdir() if p.suffix.lower() in VIDEO_EXTS) \
            if (project_dir / "input").is_dir() else []
        if not videos:
            raise RemoteError("Vídeo da aula não encontrado no PC. Reenvie o arquivo.")
        video = videos[0]
        size = video.stat().st_size
        total = max(1, -(-size // CHUNK_BYTES))
        done_chunks = set(info.get("chunks", []))
        pending = [index for index in range(total) if index not in done_chunks]
        if pending:
            from concurrent.futures import ThreadPoolExecutor
            upload_lock = threading.Lock()

            def send_chunk(index):
                if should_stop():
                    raise Cancelled()
                with open(video, "rb") as source:
                    source.seek(index * CHUNK_BYTES)
                    data = source.read(CHUNK_BYTES)

                def send():
                    return self._json("POST", "/api/upload/chunk", timeout=600, data={
                        "project_id": info["remote_pid"], "chunk_index": index,
                        "total_chunks": total, "filename": video.name, "rel_path": rel_path,
                    }, files={"chunk": ("chunk", data, "application/octet-stream")})
                self._retrying("envio do vídeo", send, should_stop)
                with upload_lock:
                    done_chunks.add(index)
                    info["chunks"] = sorted(done_chunks)
                    _write_json(state_path, info)
                    sent = len(done_chunks)
                    on_progress(0.02 * sent / total, f"Enviando para o RunPod ({sent}/{total})")

            # Várias partes ao mesmo tempo: uma conexão só não enche a internet.
            with ThreadPoolExecutor(max_workers=min(UPLOAD_THREADS, len(pending)),
                                    thread_name_prefix="pod-upload") as pool:
                for future in [pool.submit(send_chunk, index) for index in pending]:
                    future.result()

        body = {"project_id": info["remote_pid"], "session_id": info["session"],
                "filename": filename, "rel_path": rel_path}
        for key, field in START_FIELDS.items():
            if key in config_overrides:
                body[field] = config_overrides[key]
        if config_overrides.get("reference_audio_path"):
            log.warning("[RUNPOD] Voz escolhida no PC não vai para o Pod; ele clona a voz do próprio vídeo")

        def start():
            return self._call("POST", "/api/start", json=body, ok=(200, 409))
        self._retrying("início da dublagem", start, should_stop)
        info["submitted"] = True
        info.pop("chunks", None)
        _write_json(state_path, info)
        return info

    def _remote_job(self, info: dict) -> dict | None:
        data = self._json("GET", "/api/jobs", timeout=30)
        matches = [j for j in data.get("jobs", []) if j.get("session_id") == info["session"]]
        # A lista traz o ativo e a fila antes dos concluídos.
        return matches[0] if matches else None

    def wait(self, info: dict, on_progress, should_stop, paused) -> None:
        last_seen = time.monotonic()
        pod_paused = None
        while True:
            if should_stop():
                raise Cancelled()
            want_pause = bool(paused())
            try:
                if want_pause != pod_paused:
                    self._call("POST", "/api/queue/pause", json={"paused": want_pause}, timeout=30)
                    pod_paused = want_pause
                job = self._remote_job(info)
                last_seen = time.monotonic()
            except ConnectionError as error:
                if time.monotonic() - last_seen > self.offline_limit:
                    raise RemoteError("O Pod parou de responder durante a dublagem. Confira se ele está ligado.") from error
                self.sleep(5)
                continue
            if job is None:
                result = self._result(info)
                if self._finished(result):
                    return
                raise Lost("O Pod perdeu esta aula (ele foi reiniciado?). Coloque-a na fila de novo.")
            if job.get("status") == "done":
                if job.get("result") == "ok":
                    return
                if job.get("result") == "cancelled":
                    raise RemoteError("A dublagem foi cancelada no Pod.")
                raise RemoteError("Erro no Pod: " + str(job.get("error") or "falha na dublagem"))
            stage = job.get("stage") or ("Na fila do RunPod" if job.get("status") == "queued" else "Dublando no RunPod")
            on_progress(0.02 + 0.95 * float(job.get("progress") or 0), stage)
            self.sleep(self.poll_seconds)

    def _result(self, info: dict) -> dict:
        return self._json("GET", "/api/result/" + info["remote_pid"], timeout=60)

    @staticmethod
    def _finished(result: dict) -> bool:
        state = result.get("state") or {}
        return "merge" in (state.get("completed_stages") or []) and bool((result.get("files") or {}).get("video"))

    def _download(self, url_path: str, dest: Path) -> None:
        """Baixa em .part e continua de onde parou (Range) numa nova tentativa."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        offset = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={offset}-"} if offset else None
        with self._call("GET", url_path, timeout=600, stream=True, ok=(200, 206), headers=headers) as response:
            if offset and response.status_code == 206:
                mode = "ab"
            else:
                offset, mode = 0, "wb"
            with open(part, mode) as out:
                for block in response.iter_content(8 * 1024 * 1024):
                    out.write(block)
        part.replace(dest)

    def fetch(self, project_dir: Path, info: dict, on_progress) -> Path:
        result = self._retrying("resultado", lambda: self._result(info))
        if not self._finished(result):
            raise RemoteError("O Pod terminou sem gerar o vídeo dublado.")
        files = result["files"]
        output, work = project_dir / "output", project_dir / "work"
        on_progress(0.97, "Baixando a aula dublada do RunPod")
        video_name = Path(files["video"].split("?")[0]).name
        from urllib.parse import unquote
        video = output / unquote(video_name)
        self._retrying("download do vídeo", lambda: self._download(files["video"], video))
        for key, dest in (("pt_vtt", output / "pt.vtt"), ("en_vtt", output / "en.vtt"),
                          ("en_srt", work / "en.srt"), ("pt_srt", work / "pt.srt")):
            if files.get(key):
                self._retrying("legendas", lambda k=key, d=dest: self._download(files[k], d))
        for lang in ("en", "pt"):
            if (work / f"{lang}.srt").exists():
                (output / f"{lang}.srt").write_bytes((work / f"{lang}.srt").read_bytes())

        state = _read_json(project_dir / "state.json") or {}
        state.update(completed_stages=list(STAGES), current_stage=None, error=None)
        details = state.setdefault("stage_details", {})
        details["merge"] = {"output_video": str(video)}
        details["runpod"] = {"origin": self.origin, "remote_project": info["remote_pid"]}
        _write_json(project_dir / "state.json", state)
        return video

    def cleanup(self, info: dict) -> None:
        try:
            self._call("DELETE", "/api/downloads/" + info["remote_pid"], timeout=60, ok=(200, 404))
        except Exception as error:
            log.warning(f"[RUNPOD] Não consegui apagar a aula do Pod: {error}")

    def cancel(self, info: dict | None) -> None:
        if not info:
            return
        try:
            self._call("POST", "/api/queue/cancel", json={"sessions": [info["session"]]}, timeout=30)
        except Exception:
            pass
        self.cleanup(info)

    # ── Aula completa ─────────────────────────────────────────────────
    def run(self, project_dir: Path, job: dict, on_progress, should_stop, paused) -> Path:
        info = None
        try:
            for attempt in (1, 2):
                info = self.submit(project_dir, job["session_id"], job.get("filename", "video"),
                                   job.get("rel_path", ""), job.get("config_overrides") or {},
                                   on_progress, should_stop)
                try:
                    self.wait(info, on_progress, should_stop, paused)
                    break
                except Lost:
                    # Pod reiniciado (ou imagem trocada) depois que a aula foi
                    # enviada adiantada: manda de novo, do zero, uma vez.
                    if attempt == 2:
                        raise
                    log.warning(f"[RUNPOD] O Pod não tem mais {project_dir.name}; enviando de novo")
                    (project_dir / "remote.json").unlink(missing_ok=True)
            video = self.fetch(project_dir, info, on_progress)
        except Cancelled:
            self.cancel(info or _read_json(project_dir / "remote.json"))
            (project_dir / "remote.json").unlink(missing_ok=True)
            raise
        self.cleanup(info)
        (project_dir / "remote.json").unlink(missing_ok=True)
        return video
