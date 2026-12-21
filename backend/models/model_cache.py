"""Process-wide cache for loaded model objects.

Only useful when the pipeline runs inside a persistent worker process (see
worker.run_persistent) — a fresh per-job subprocess would never see a hit here
since module state doesn't survive across separate `multiprocessing.Process`
spawns. Cache keys should include every config value that changes what gets
constructed (model name, compute type, device) so switching settings between
jobs correctly loads a new instance instead of reusing a stale one.
"""

import threading

_cache: dict = {}
# O worker usa modelos em várias threads (vídeo atual + próximo adiantado):
# sem o lock, a mesma peça podia ser carregada duas vezes na placa.
_lock = threading.Lock()


def get(key):
    with _lock:
        return _cache.get(key)


def put(key, value):
    with _lock:
        _cache[key] = value
    return value


def clear() -> None:
    with _lock:
        _cache.clear()


def keep_only(kinds: set[str]) -> list[str]:
    """Drop every cached model whose kind (key[0]) isn't in `kinds` and hand its
    VRAM back to the driver. Returns the kinds that were evicted."""
    with _lock:
        dropped = [k for k in _cache if k[0] not in kinds]
        for k in dropped:
            del _cache[k]
    if dropped:
        import gc
        gc.collect()
        try:
            import torch
            from gpu_manager import GPUManager
            if torch.cuda.is_available() and not GPUManager._capturing:
                torch.cuda.empty_cache()
        except Exception:
            pass
    return sorted({k[0] for k in dropped})
