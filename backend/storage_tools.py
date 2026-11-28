"""Clean only regenerable intermediates from completed, idle lessons."""
import json
from pathlib import Path
from library_cleanup import contained

CLEAN_FILES = ("dubbed_vocals.wav", "final_audio.wav")
CLEAN_DIRS = ("pt_synced", "studio")


def candidates(root, busy):
    root = Path(root)
    result = []
    for project in root.iterdir():
        if not project.is_dir() or project.name in busy or project.is_symlink():
            continue
        try:
            state = json.loads((project / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "merge" not in state.get("completed_stages", []):
            continue
        for name in CLEAN_FILES + CLEAN_DIRS:
            target = project / "work" / name
            if not target.exists() or target.is_symlink():
                continue
            contained(root, target)
            paths = list(target.rglob("*")) if target.is_dir() else [target]
            if any(p.is_symlink() or not p.resolve().is_relative_to(root.resolve()) for p in paths):
                continue
            size = sum(p.stat().st_size for p in paths if p.is_file() and p.stat().st_nlink == 1)
            result.append({"path": target, "bytes": size, "project": project.name})
    return result


def clean(root, busy):
    import shutil
    items = candidates(root, busy)
    freed, errors = 0, []
    for item in items:
        path = contained(Path(root), item["path"])
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            freed += item["bytes"]
        except OSError:
            errors.append(item["project"])
    return {"removed_bytes": freed, "errors": sorted(set(errors))}
