"""Leitura sequencial dos pesos antes do carregamento.

Num HD, ler o arquivo inteiro em sequência é muito mais rápido do que os
acessos espalhados que o carregamento faz. Depois disso o arquivo está no
cache do sistema e o carregamento seguinte roda quase todo da memória. Num
SSD custa poucos segundos e também não atrapalha.
"""
import logging
import time
from pathlib import Path

logger = logging.getLogger("dubbing")


def prefetch_weights(folder, suffixes: tuple = (".safetensors",), label: str = "MODELO") -> None:
    """Passa uma vez por cada arquivo de peso da pasta (ignora pasta inexistente)."""
    folder = Path(folder)
    if not folder.is_dir():
        return
    files = sorted(
        file for file in folder.rglob("*")
        if file.is_file() and file.suffix.lower() in suffixes
    )
    if not files:
        return
    t0 = time.time()
    total = 0
    try:
        for file in files:
            with open(file, "rb") as fh:
                while chunk := fh.read(32 * 1024 * 1024):
                    total += len(chunk)
    except OSError:
        return
    logger.info(f"[{label}] {total / 1024**3:.1f} GB de pesos lidos em sequência em {time.time() - t0:.1f}s")
