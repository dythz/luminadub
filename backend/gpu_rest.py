"""Placa em descanso: assistir aos cursos sem a dublagem ocupar a placa de vídeo.

While resting, the queue starts nothing new (the lesson already dubbing is
allowed to finish, so no work is lost) and the persistent worker, which keeps
the models loaded in VRAM, is shut down as soon as it is idle. The state is a
marker file, so the app also opens resting and doesn't warm the models up.
Turning it off loads the models again and the queue carries on.
"""
import logging
import threading
from pathlib import Path

logger = logging.getLogger("server")


def rest_path(projects):
    return Path(projects) / ".gpu-rest"


class RestSupport:
    def _init_rest(self):
        self._rest_marker = rest_path(self._cancel_root)
        self._resting = self._rest_marker.exists()
        self._choice_hold = False

    def hold_for_choice(self, seconds: float):
        """App just opened: the start screen asks "Dublar" or "Só assistir".
        Lessons left in the queue wait for that answer instead of loading the
        models right away; if nobody answers (unattended restart), they go on."""
        with self._lock:
            self._choice_hold = True
        timer = threading.Timer(seconds, self._release_choice_hold)
        timer.daemon = True
        timer.start()

    def _release_choice_hold(self):
        with self._lock:
            if self._choice_hold:
                self._choice_hold = False
                self._start_next_locked()

    @property
    def resting(self) -> bool:
        return self._resting

    def rest_state(self) -> dict:
        with self._lock:
            return {"resting": self._resting, "finishing": bool(self._resting and self._active)}

    def set_resting(self, resting, start_worker=None):
        if type(resting) is not bool:
            raise ValueError("Estado inválido")
        with self._lock:
            if resting:
                self._rest_marker.parent.mkdir(parents=True, exist_ok=True)
                self._rest_marker.touch(exist_ok=True)
            else:
                self._rest_marker.unlink(missing_ok=True)
            self._resting = resting
            self._choice_hold = False
            idle = self._active is None
            if not resting:
                self._start_next_locked()
        if resting and idle:
            self._release_gpu_async()
        elif not resting and idle and start_worker is not None:
            threading.Thread(target=start_worker, daemon=True).start()
        return self.rest_state()

    def _release_gpu_async(self):
        def stop():
            try:
                self._stop_cancelled_worker()
                logger.info("[GPU] Placa em descanso: modelos descarregados")
            except Exception:
                logger.exception("[GPU] Não foi possível descarregar os modelos")
        threading.Thread(target=stop, daemon=True).start()

    def _start_next_locked(self):
        if self._choice_hold:
            return
        if self._resting:
            if self._active is None:
                self._release_gpu_async()
            return
        super()._start_next_locked()
