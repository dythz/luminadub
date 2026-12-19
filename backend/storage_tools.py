"""Clean only regenerable intermediates from completed, idle lessons.

Nothing here touches a project that is queued or running, and nothing deletes
a file that is the only copy of something: the input copies are only released
when the original video (meta.json "source") still exists on the PC.
"""
import json
import shutil
import time
from pathlib import Path
from library_cleanup import contained

CLEAN_FILES = ("dubbed_vocals.wav", "final_audio.wav")
CLEAN_DIRS = ("pt_synced", "studio")
# Projetos abandonados (cancelado/erro) só são arquivados depois disso.
ARCHIVE_DAYS = 7


def _completed(project: Path) -> bool:
    try:
        state = json.loads((project / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return "merge" in state.get("completed_stages", [])


def _idle(project: Path, root: Path, busy) -> bool:
    return (project.is_dir() and project.name not in busy and not project.is_symlink())


def candidates(root, busy):
    root = Path(root)
    result = []
    for project in root.iterdir():
        if not _idle(project, root, busy) or not _completed(project):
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


def input_candidates(root, busy):
    """Cópias do vídeo de entrada que já não são a única cópia.

    Só entram aulas concluídas cujo meta.json aponta para um original que ainda
    existe no disco. Vídeo enviado pelo navegador (sem "source") fica.
    """
    root = Path(root)
    result = []
    for project in root.iterdir():
        if not _idle(project, root, busy) or not _completed(project):
            continue
        try:
            meta = json.loads((project / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        source = meta.get("source")
        if not isinstance(source, str) or not Path(source).is_file():
            continue
        folder = project / "input"
        if not folder.is_dir() or folder.is_symlink():
            continue
        files = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
        if not files:
            continue
        # Hard link com o original não libera espaço, mas também não custa nada
        # apagar: o original continua lá.
        freed = 0
        for file in files:
            try:
                stat = file.stat()
            except OSError:
                continue
            if stat.st_nlink == 1:
                freed += stat.st_size
        result.append({"path": folder, "bytes": freed, "project": project.name, "files": len(files)})
    return result


def clean_inputs(root, busy):
    items = input_candidates(root, busy)
    freed, errors = 0, []
    for item in items:
        path = contained(Path(root), item["path"])
        try:
            shutil.rmtree(path)
            freed += item["bytes"]
        except OSError:
            errors.append(item["project"])
    return {"removed_bytes": freed, "errors": sorted(set(errors)), "projects": len(items)}


def archive_candidates(root, busy, days: int = ARCHIVE_DAYS):
    """Projetos cancelados ou com erro, antigos, sem resultado e sem risco de
    perder o único vídeo original."""
    root = Path(root)
    now = time.time()
    result = []
    for project in root.iterdir():
        if not _idle(project, root, busy) or _completed(project):
            continue
        try:
            if now - project.stat().st_mtime < days * 86400:
                continue
            state = json.loads((project / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (project / "cancelled.json").exists() and not state.get("error"):
            continue
        if (project / "output").is_dir() and any((project / "output").iterdir()):
            continue
        try:
            meta = json.loads((project / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        if meta.get("library"):
            continue  # aparece na Biblioteca ("Só assistir"): nunca arquiva
        inputs = [p for p in (project / "input").rglob("*") if p.is_file()] if (project / "input").is_dir() else []
        if inputs:
            source = meta.get("source")
            if not isinstance(source, str) or not Path(source).is_file():
                continue  # o vídeo enviado é a única cópia: fica
        size = 0
        for file in project.rglob("*"):
            try:
                if file.is_file() and file.stat().st_nlink == 1:
                    size += file.stat().st_size
            except OSError:
                continue
        result.append({"path": project, "bytes": size, "project": project.name})
    return result


def archive(root, busy, days: int = ARCHIVE_DAYS):
    items = archive_candidates(root, busy, days)
    freed, errors = 0, []
    for item in items:
        path = contained(Path(root), item["path"])
        try:
            shutil.rmtree(path)
            freed += item["bytes"]
        except OSError:
            errors.append(item["project"])
    return {"removed_bytes": freed, "errors": sorted(set(errors)), "projects": len(items)}


def summary(root, busy):
    """Números curto para o diálogo de limpeza (varredura só de pastas de entrada)."""
    items = candidates(root, busy)
    inputs = input_candidates(root, busy)
    abandoned = archive_candidates(root, busy)
    return {
        "reclaimable_bytes": sum(i["bytes"] for i in items),
        "projects": len({i["project"] for i in items}),
        "input_reclaimable_bytes": sum(i["bytes"] for i in inputs),
        "input_projects": len(inputs),
        "archive_bytes": sum(i["bytes"] for i in abandoned),
        "archive_projects": len(abandoned),
        "busy_projects": len(busy),
    }


def auto_clean(root, busy, min_free_gb: float = 8.0):
    """Com o disco quase cheio, remove os temporários regeneráveis sozinho.

    Nunca apaga cópias de entrada: essa decisão é do usuário. Devolve None
    quando não havia necessidade (ou o disco nem pôde ser medido)."""
    try:
        free_gb = shutil.disk_usage(root).free / 1024 ** 3
    except OSError:
        return None
    if free_gb >= min_free_gb:
        return None
    result = clean(root, busy)
    return {"free_gb": round(free_gb, 1), **result}
