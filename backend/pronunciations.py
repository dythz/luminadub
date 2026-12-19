"""Dicionário de pronúncia: como a IA deve falar nomes e termos técnicos.

Cada entrada troca um texto escrito ("ComfyUI") pelo que deve ser falado
("cômfi you ai") só na hora de gerar a voz: as legendas continuam com o texto
original. Fica em data/pronunciations.json no ambiente de processamento.
"""
import json
import os
import re
import threading
from pathlib import Path

MAX_ENTRIES = 200
_CONTROL = re.compile(r"[\x00-\x1f]")


def _clean(value, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError("Preencha os dois campos")
    text = _CONTROL.sub("", value).strip()[:limit]
    if not text:
        raise ValueError("Preencha os dois campos")
    return text


class PronunciationStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._entries = self._load()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = []
        entries = []
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict) and isinstance(item.get("from"), str) and isinstance(item.get("to"), str):
                entries.append({"from": item["from"], "to": item["to"]})
        return entries[:MAX_ENTRIES]

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._entries, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def entries(self) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._entries]

    def mapping(self) -> dict:
        return {item["from"]: item["to"] for item in self.entries()}

    def add(self, source, spoken) -> dict:
        source, spoken = _clean(source, 80), _clean(spoken, 120)
        with self._lock:
            for item in self._entries:
                if item["from"].lower() == source.lower():
                    item.update({"from": source, "to": spoken})
                    self._save()
                    return dict(item)
            if len(self._entries) >= MAX_ENTRIES:
                raise ValueError(f"Máximo de {MAX_ENTRIES} entradas")
            item = {"from": source, "to": spoken}
            self._entries.append(item)
            self._save()
            return dict(item)

    def remove(self, source) -> bool:
        with self._lock:
            before = len(self._entries)
            self._entries = [item for item in self._entries if item["from"] != source]
            if len(self._entries) == before:
                return False
            self._save()
            return True


def read_pronunciations(path: Path) -> dict:
    """Mapa direto para o motor de voz (o worker lê o mesmo arquivo)."""
    return PronunciationStore(path).mapping()


def apply(text: str, mapping: dict) -> str:
    """Troca os termos inteiros do dicionário (sem mexer em pedaços de palavra)."""
    for source, spoken in (mapping or {}).items():
        text = re.sub(r"(?<!\w)" + re.escape(source) + r"(?!\w)", spoken, text, flags=re.IGNORECASE)
    return text
