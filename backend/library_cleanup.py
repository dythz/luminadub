"""Remove generated library outputs, keeping the user's source videos intact."""
import re
import shutil
from pathlib import Path, PurePosixPath


def folder_parts(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or "\x00" in value:
        raise ValueError("Pasta inválida")
    parts = PurePosixPath(value).parts
    if value.startswith("/") or any(p in (".", "..") for p in value.split("/")) or not parts:
        raise ValueError("Pasta inválida")
    return parts


def matches_folder(relative, folder):
    parts = PurePosixPath(relative).parts
    wanted = folder_parts(folder)
    return len(parts) > len(wanted) and parts[:len(wanted)] == wanted


def contained(root, candidate):
    root = Path(root).resolve()
    candidate = Path(candidate).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise ValueError("Caminho fora da biblioteca")
    return candidate


def remove_outputs(projects_root, library_root, thumbs_root, project_id, relative):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        raise ValueError("Projeto inválido")
    projects_root, library_root, thumbs_root = map(Path, (projects_root, library_root, thumbs_root))
    output = contained(projects_root, projects_root / project_id / "output")
    files = []
    if output.is_dir():
        for video in output.glob("*.mp4"):
            if "_dublado_pt" not in video.name:
                continue
            rel = str(PurePosixPath(relative).with_suffix(".mp4")) if relative else video.name.replace("_dublado_pt", "")
            folder_parts(rel)
            target = contained(library_root, library_root / rel)
            files.extend((target, target.with_suffix(".pt.srt"), target.with_suffix(".en.srt")))
    # Resolve and check every target before performing any deletion.
    files = [contained(library_root, f) for f in files]
    thumb = contained(thumbs_root, thumbs_root / (project_id + ".jpg"))
    for file in files:
        file.unlink(missing_ok=True)
    if output.exists():
        shutil.rmtree(output)
    thumb.unlink(missing_ok=True)
    for file in files:
        parent = file.parent
        while parent != library_root.resolve() and parent.is_relative_to(library_root.resolve()):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
