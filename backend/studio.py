"""Isolated per-cue synthesis; existing lesson is only replaced after validation."""
import json
import os
import re
import shutil
from pathlib import Path


def project_path(root, pid):
    if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", pid):
        raise ValueError("Projeto inválido")
    root = Path(root).resolve()
    folder = (root / pid).resolve()
    if not folder.is_relative_to(root) or folder == root or not folder.is_dir():
        raise ValueError("Projeto não encontrado")
    return folder


def validate_task(data):
    if not isinstance(data, dict) or data.get("kind") not in ("preview", "replace", "preview_initial"):
        raise ValueError("Operação inválida")
    if data["kind"] != "preview_initial":
        if type(data.get("cue")) is not int or data["cue"] < 1:
            raise ValueError("Fala inválida")
        if not isinstance(data.get("text"), str):
            raise ValueError("Informe o texto da fala")
        text = data["text"].strip()
        if not text or len(text) > 600 or any(c in text for c in ("\n", "\r", "\x00")):
            raise ValueError("Use uma fala de até 600 caracteres, em uma linha")
    if not re.fullmatch(r"[a-f0-9]{32}", data.get("id", "")):
        raise ValueError("Identificação inválida")
    return data


def save_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(path)


def _copy_or_link(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def render_task(project, config, task, progress):
    from utils import read_srt, write_srt, get_audio_duration
    from stages.synthesize import _synthesize_qwen, _synthesize_edge
    validate_task(task)
    cues = read_srt(project / "work/pt.srt")
    if not cues:
        raise ValueError("Não há falas traduzidas")
    cue = cues[0] if task["kind"] == "preview_initial" else next((c for c in cues if c.index == task["cue"]), None)
    if cue is None:
        raise ValueError("Fala não encontrada")
    if task["kind"] != "preview_initial":
        cue.text = task["text"].strip()
    stage = project / "work/studio" / task["id"]
    if stage.exists():
        # A retried task must never reuse a partial synthesis from a crashed worker.
        if not stage.resolve().is_relative_to((project / "work/studio").resolve()):
            raise ValueError("Caminho inválido")
        shutil.rmtree(stage)
    work = stage / "work"
    work.mkdir(parents=True)
    for name in ("audio_full.wav", "vocals.wav", "background.wav", "en.srt", "en_words.json"):
        src = project / "work" / name
        if src.is_file():
            _copy_or_link(src, work / name)
    for src in (project / "input").iterdir():
        if src.is_file():
            _copy_or_link(src, stage / "input" / src.name)
    write_srt(cues, work / "pt.srt")
    segments = work / "pt_segments"
    segments.mkdir()
    if task["kind"] == "replace":
        for other in cues:
            src = project / "work/pt_segments" / f"{other.index:03d}.wav"
            if other.index != cue.index:
                if not src.is_file():
                    raise ValueError("Faltam segmentos originais para remontar esta aula")
                _copy_or_link(src, segments / src.name)
    if config.tts_engine == "qwen" and not (work / "audio_full.wav").exists() and not (work / "vocals.wav").exists() and not getattr(config, "reference_audio_path", None):
        from stages.extract_audio import extract_audio
        extracted = extract_audio(stage, config, progress=progress)
        if not extracted.success:
            raise RuntimeError(extracted.error)
    fn = _synthesize_qwen if config.tts_engine == "qwen" else None
    result = fn(stage, config, [cue], segments, progress) if fn else _synthesize_edge(config, [cue], segments, progress)
    audio = segments / f"{cue.index:03d}.wav"
    if not result.success or not audio.exists() or get_audio_duration(audio) < 0.1:
        raise RuntimeError(result.error or "A fala gerada ficou vazia")
    if task["kind"] == "replace":
        from stages.time_sync import time_sync
        from stages.merge import merge
        for operation in (time_sync, merge):
            result = operation(stage, config, progress=progress)
            if not result.success:
                raise RuntimeError(result.error)
    return {"studio_task": task["kind"], "studio_id": task["id"], "cue": cue.index,
            "preview_url": f"/api/file/{project.name}/work/studio/{task['id']}/work/pt_segments/{cue.index:03d}.wav"}


def commit_replacement(project, task, data):
    """Prepare every replacement before atomically replacing files, rollback on errors."""
    validate_task(task)
    if data.get("studio_id") != task["id"] or data.get("cue") != task["cue"]:
        raise ValueError("Resultado incompatível")
    stage = project / "work/studio" / task["id"]
    pairs = [(stage / "work/pt.srt", project / "work/pt.srt"),
             (stage / "work/pt_segments" / f"{task['cue']:03d}.wav", project / "work/pt_segments" / f"{task['cue']:03d}.wav")]
    pairs += [(src, project / "output" / src.name) for src in (stage / "output").iterdir() if src.is_file()]
    if not any(dst.suffix == ".mp4" for _, dst in pairs):
        raise ValueError("Vídeo remontado não encontrado")
    backup = stage / "backup"
    backup.mkdir(exist_ok=True)
    prepared, changed = [], []
    for number, (src, dst) in enumerate(pairs):
        if not src.is_file() or not dst.resolve().is_relative_to(project.resolve()):
            raise ValueError("Arquivo de correção inválido")
        dst.parent.mkdir(parents=True, exist_ok=True)
        old = backup / str(number)
        if dst.exists():
            _copy_or_link(dst, old)
        temp = dst.with_name(dst.name + ".studio-" + task["id"])
        _copy_or_link(src, temp)
        prepared.append((temp, dst, old))
    journal = stage / "commit.json"
    save_json(journal, {"state": "applying", "files": [{"dst": str(dst.relative_to(project)), "backup": str(old.relative_to(stage)), "existed": old.exists()} for _, dst, old in prepared]})
    try:
        for temp, dst, old in prepared:
            os.replace(temp, dst)
            changed.append((dst, old))
        save_json(journal, {"state": "committed"})
    except Exception:
        for dst, old in reversed(changed):
            if old.exists():
                shutil.copy2(old, dst.with_name(dst.name + ".rollback"))
                os.replace(dst.with_name(dst.name + ".rollback"), dst)
            else:
                dst.unlink(missing_ok=True)
        save_json(journal, {"state": "recovered"})
        raise
    finally:
        for temp, _, _ in prepared:
            temp.unlink(missing_ok=True)


def recover_commits(root):
    """Rollback an interrupted multi-file commit before any job is restored."""
    root = Path(root).resolve()
    for journal in root.glob("*/work/studio/*/commit.json"):
        if journal.is_symlink() or not journal.resolve().is_relative_to(root):
            continue
        data = json.loads(journal.read_text(encoding="utf-8"))
        if data.get("state") != "applying":
            continue
        project = journal.parents[3]
        for entry in data["files"]:
            dst = (project / entry["dst"]).resolve()
            backup = (journal.parent / entry["backup"]).resolve()
            if not dst.is_relative_to(project.resolve()) or not backup.is_relative_to(journal.parent.resolve()):
                raise ValueError("Registro de correção inválido")
            if entry["existed"]:
                if not backup.is_file():
                    raise ValueError("Cópia de recuperação não encontrada")
                shutil.copy2(backup, dst.with_name(dst.name + ".recover"))
                os.replace(dst.with_name(dst.name + ".recover"), dst)
            else:
                dst.unlink(missing_ok=True)
        save_json(journal, {"state": "recovered"})
