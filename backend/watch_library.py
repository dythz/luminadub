"""Lessons kept in the Library to watch with their original audio.

"Só assistir" adds a course to the Library without dubbing it; "Dublar e
assistir" dubs it but lets the lessons be watched in English while they wait.
Either way the project's meta.json gets "library": true. In the desktop app the
video is not copied: meta.json keeps "source", the path of the file on the PC,
and the player reads it straight from there. The user's files are never moved,
changed or deleted.
"""
import json
import os
import re
import uuid
from pathlib import Path

VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm")
_PID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def valid_pid(project_id) -> bool:
    return isinstance(project_id, str) and bool(_PID.fullmatch(project_id))


def read_meta(projects_dir: Path, project_id: str) -> dict:
    try:
        with open(Path(projects_dir) / project_id / "meta.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def update_meta(projects_dir: Path, project_id: str, **fields) -> dict:
    if not valid_pid(project_id):
        raise ValueError("Projeto inválido")
    meta = read_meta(projects_dir, project_id)
    meta.update(fields)
    path = Path(projects_dir) / project_id / "meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    os.replace(tmp, path)
    return meta


def source_video(projects_dir: Path, project_id: str) -> Path | None:
    """The original video of a project: the user's own file when it was added by
    path, otherwise the copy that was uploaded to input/."""
    if not valid_pid(project_id):
        return None
    source = read_meta(projects_dir, project_id).get("source")
    if isinstance(source, str) and source:
        path = Path(source)
        if path.suffix.lower() in VIDEO_EXT and path.is_file():
            return path
    input_dir = Path(projects_dir) / project_id / "input"
    if input_dir.is_dir():
        for f in sorted(input_dir.iterdir()):
            if f.is_file() and f.suffix.lower() in VIDEO_EXT:
                return f
    return None


def source_subtitles(video: Path) -> Path | None:
    """An .srt that came with the course, next to the original video."""
    for candidate in (video.with_suffix(".srt"), video.with_suffix(".en.srt")):
        if candidate.is_file():
            return candidate
    return None


def srt_to_vtt(text: str) -> str:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for line in text.split("\n"):
        if "-->" in line:
            line = re.sub(r"(\d{1,2}:\d{2}:\d{2}),(\d{3})", r"\1.\2", line)
        lines.append(line)
    return "WEBVTT\n\n" + "\n".join(lines).strip() + "\n"


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def add_local(projects_dir: Path, items, safe_rel_path) -> tuple[list[dict], list[str]]:
    """Register videos already on this PC in the Library, without copying them.
    items: [{"path": "D:/Cursos/NK606/aula.mp4", "rel_path": "NK606/aula.mp4"}].
    A file added before reuses its project, so adding a folder twice is harmless."""
    projects_dir = Path(projects_dir)
    known = {}
    if projects_dir.is_dir():
        for d in projects_dir.iterdir():
            if d.is_dir() and valid_pid(d.name):
                src = read_meta(projects_dir, d.name).get("source")
                if isinstance(src, str) and src:
                    known[os.path.normcase(os.path.abspath(src))] = d.name
    added, errors = [], []
    for item in items if isinstance(items, list) else []:
        raw = item.get("path") if isinstance(item, dict) else None
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            errors.append("Caminho inválido")
            continue
        path = Path(raw)
        if not path.is_absolute() or path.suffix.lower() not in VIDEO_EXT or not path.is_file():
            errors.append(f"{path.name or raw}: arquivo não encontrado")
            continue
        rel = safe_rel_path(item.get("rel_path")) or path.name
        key = os.path.normcase(os.path.abspath(str(path)))
        pid = known.get(key) or uuid.uuid4().hex[:12]
        meta = update_meta(projects_dir, pid, rel_path=read_meta(projects_dir, pid).get("rel_path") or rel,
                           source=str(path), filename=path.name, library=True)
        known[key] = pid
        added.append({"project_id": pid, "filename": path.name, "rel_path": meta["rel_path"]})
    return added, errors


def originals(projects_dir: Path, has_dub) -> list[dict]:
    """Library lessons that have no dubbed video yet, to watch in English.
    Cancelling a dub keeps the lesson here: only its dub was cancelled."""
    projects_dir = Path(projects_dir)
    out = []
    if not projects_dir.is_dir():
        return out
    for d in projects_dir.iterdir():
        if not d.is_dir() or not valid_pid(d.name):
            continue
        meta = read_meta(projects_dir, d.name)
        if not meta.get("library") or has_dub(d.name):
            continue
        video = source_video(projects_dir, d.name)
        if video is None:
            continue
        stat = video.stat()
        url = f"/api/original/{d.name}"
        out.append({
            "project_id": d.name,
            "filename": video.name,
            "rel_path": meta.get("rel_path", ""),
            "size_mb": round(stat.st_size / 1024 / 1024, 1),
            "modified": stat.st_mtime,
            "url": url,
            "download_url": url + "?download=1",
            "original": True,
        })
    return out


def copy_source_to_input(projects_dir: Path, project_id: str, link_or_copy) -> bool:
    """Before dubbing a lesson that was only added to watch, put its video in
    input/ like an upload would (a hard link when it's on the same disk)."""
    input_dir = Path(projects_dir) / project_id / "input"
    if input_dir.is_dir() and any(f.is_file() for f in input_dir.iterdir()):
        return True
    video = source_video(projects_dir, project_id)
    if video is None:
        return False
    (Path(projects_dir) / project_id / "output").mkdir(parents=True, exist_ok=True)
    link_or_copy(video, input_dir / video.name)
    return True
