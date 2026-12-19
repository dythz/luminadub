"""Pastas da Biblioteca: agrupam cursos por coleção (ex.: "NK", "2024").

O curso é identificado pela pasta raiz do caminho relativo (o mesmo
agrupamento que o site já usa nos cartões). Fica em
data/library_folders.json, no ambiente de processamento, então acompanha o
usuário mesmo trocando de porta local.
"""
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

MAX_FOLDERS = 100
_ID = re.compile(r"[a-f0-9]{8}")
_CONTROL = re.compile(r"[\x00-\x1f]")


def _clean_name(value) -> str:
    if not isinstance(value, str):
        raise ValueError("Informe um nome para a pasta")
    name = _CONTROL.sub("", value).strip()[:60]
    if not name:
        raise ValueError("Informe um nome para a pasta")
    return name


def _clean_course(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Curso inválido")
    return _CONTROL.sub("", value).strip()[:300]


def _clean_color(value):
    """Cor da pasta (#rrggbb) ou vazio para a cor padrão da interface."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value.strip()):
        raise ValueError("Cor inválida")
    return value.strip().lower()


class FolderStore:
    """Leitura e escrita do arquivo, com um lock para pedidos simultâneos."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        folders = [f for f in data.get("folders", []) if isinstance(f, dict) and _ID.fullmatch(str(f.get("id", "")))]
        courses = {str(k): v for k, v in (data.get("courses") or {}).items()
                   if isinstance(v, str) and any(f["id"] == v for f in folders)}
        return {"schema": 1, "folders": folders, "courses": courses}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def state(self) -> dict:
        with self._lock:
            return {"folders": [dict(f) for f in self._data["folders"]],
                    "courses": dict(self._data["courses"])}

    def create(self, name, color=None) -> dict:
        name = _clean_name(name)
        color = _clean_color(color)
        with self._lock:
            if len(self._data["folders"]) >= MAX_FOLDERS:
                raise ValueError(f"Máximo de {MAX_FOLDERS} pastas")
            folder = {"id": uuid.uuid4().hex[:8], "name": name, "color": color, "created": int(time.time())}
            self._data["folders"].append(folder)
            self._save()
            return dict(folder)

    def update(self, folder_id: str, name=None, color=None) -> dict:
        with self._lock:
            folder = next((f for f in self._data["folders"] if f["id"] == folder_id), None)
            if folder is None:
                raise KeyError("Pasta não encontrada")
            if name is not None:
                folder["name"] = _clean_name(name)
            if color is not None:
                folder["color"] = _clean_color(color)
            self._save()
            return dict(folder)

    def rename(self, folder_id: str, name) -> dict:
        return self.update(folder_id, name=name)

    def delete(self, folder_id: str) -> int:
        """Apaga só a pasta: os cursos voltam para "Todas"."""
        with self._lock:
            before = len(self._data["folders"])
            self._data["folders"] = [f for f in self._data["folders"] if f["id"] != folder_id]
            if len(self._data["folders"]) == before:
                raise KeyError("Pasta não encontrada")
            moved = [c for c, fid in self._data["courses"].items() if fid == folder_id]
            for course in moved:
                del self._data["courses"][course]
            self._save()
            return len(moved)

    def assign(self, course, folder_id) -> dict:
        course = _clean_course(course)
        with self._lock:
            if folder_id in (None, ""):
                self._data["courses"].pop(course, None)
            else:
                if not any(f["id"] == folder_id for f in self._data["folders"]):
                    raise KeyError("Pasta não encontrada")
                self._data["courses"][course] = folder_id
            self._save()
            return {"course": course, "folder": self._data["courses"].get(course)}
