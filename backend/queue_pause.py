"""Cooperative, durable queue pause shared by server and worker processes."""
import time
from pathlib import Path
from threading import Lock


def pause_path(projects):
    return Path(projects) / ".queue-paused"


class PauseGate:
    def __init__(self, projects, emit=None, cancelled=None):
        self.marker = pause_path(projects)
        self.emit = emit or (lambda *args: None)
        self.cancelled = cancelled
        self.paused_seconds = 0.0
        self._lock = Lock()
        self._waiters = 0
        self._started = None

    def wait(self):
        # Some TTS engines report progress from parallel synthesis threads.
        # Count the union of their waiting time and emit one pause/resume pair.
        with self._lock:
            if not self.marker.exists():
                return
            if self._waiters == 0:
                self._started = time.monotonic()
                self.emit("paused", {})
            self._waiters += 1
        try:
            while self.marker.exists():
                if self.cancelled is not None and self.cancelled.exists():
                    return
                time.sleep(0.2)
        finally:
            with self._lock:
                self._waiters -= 1
                if self._waiters == 0:
                    elapsed = time.monotonic() - self._started
                    self.paused_seconds += elapsed
                    self.emit("resumed", {"paused_seconds": elapsed})


class PauseSupport:
    def _init_pause(self):
        self._pause_marker = pause_path(self._cancel_root)
        self._paused = self._pause_marker.exists()

    def _pause_state_locked(self):
        return {"paused": self._paused, "active_paused": bool(self._active and self._active.get("paused"))}

    def pause_state(self):
        with self._lock:
            return self._pause_state_locked()

    def set_paused(self, paused):
        if type(paused) is not bool:
            raise ValueError("Estado de pausa inválido")
        with self._lock:
            if paused:
                self._pause_marker.parent.mkdir(parents=True, exist_ok=True)
                self._pause_marker.touch(exist_ok=True)
            else:
                self._pause_marker.unlink(missing_ok=True)
            self._paused = paused
            if self._active and not self._active.get("result"):
                self._active["pause_requested"] = paused
            if not paused:
                self._start_next_locked()
                self._hint_next_job()
            return self._pause_state_locked()

    def _start_next_locked(self):
        if self._paused or self._active is not None or not self._queue or self._worker_stop_failed:
            return
        import threading
        job = self._queue.pop(0)
        self._active = job
        job.update(status="running", started_at=time.time())
        self._emit_cancel(job["session_id"], "queue_start", {"position": 0, "message": "Seu vídeo está sendo processado"})
        threading.Thread(target=self._execute, args=(job,), daemon=True).start()
