"""Cancellation state is durable and independent of worker pipeline state."""
import json
import re
import time
from pathlib import Path


class CancellationSupport:
    def _mark_cancelled(self, job):
        pid = job["project_id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", pid):
            raise ValueError("Invalid project")
        root = Path(self._cancel_root).resolve()
        folder = (root / pid).resolve()
        if folder == root or not folder.is_relative_to(root):
            raise ValueError("Invalid project path")
        folder.mkdir(parents=True, exist_ok=True)
        task = job.get("config_overrides", {}).get("_studio_task", {})
        task_id = task.get("id", "")
        filename = ".studio-cancel-" + task_id + ".json" if task.get("kind") in ("preview", "replace") and re.fullmatch(r"[a-f0-9]{32}", task_id) else "cancelled.json"
        marker = folder / filename
        temp = marker.with_suffix(".tmp")
        temp.write_text(json.dumps({"cancelled": True, "time": time.time()}), encoding="utf-8")
        temp.replace(marker)

    def cancel_many(self, sessions):
        if not isinstance(sessions, list) or not 1 <= len(sessions) <= 1000 or any(not isinstance(s, str) for s in sessions):
            raise ValueError("Invalid sessions")
        requested = set(sessions)
        results = []
        with self._lock:
            # Remove queued jobs first, so a stopped worker cannot advance to one.
            for job in list(self._queue):
                if job["session_id"] not in requested:
                    continue
                self._mark_cancelled(job)
                self._queue.remove(job)
                job.update(status="done", result="cancelled", stage="Cancelado", finished_at=time.time())
                self._done.append(job)
                self._emit_cancel(job["session_id"], "cancelled", {"project_id": job["project_id"]})
                results.append({"session_id": job["session_id"], "status": "cancelled"})
            job = self._active
            if job and job["session_id"] in requested and not job.get("result"):
                self._mark_cancelled(job)
                job.update(cancel_requested=True, stage="Cancelando…")
                results.append({"session_id": job["session_id"], "status": "cancelling"})
            if hasattr(self, "_persist_queue_locked"):
                self._persist_queue_locked()
            self._hint_next_job()
        return results

    def _finish_cancel(self, job):
        job.update(result="cancelled", stage="Cancelado")
        self._emit_cancel(job["session_id"], "cancelled", {"project_id": job["project_id"]})

    def _stop_cancelled_worker(self):
        with self._worker_lock:
            process = self._worker_process
            if process is not None and process.is_alive():
                # Kill only this app's worker tree, including an in-flight FFmpeg.
                import psutil
                try:
                    children = psutil.Process(process.pid).children(recursive=True)
                    for child in children:
                        try:
                            child.terminate()
                        except psutil.Error:
                            pass
                    _, alive = psutil.wait_procs(children, timeout=3)
                    for child in alive:
                        try:
                            child.kill()
                        except psutil.Error:
                            pass
                except psutil.Error:
                    pass
                process.terminate()
                process.join(timeout=5)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=5)
                if process.is_alive():
                    self._worker_stop_failed = True
                    raise RuntimeError("Não foi possível interromper o worker.")
            self._worker_process = None
            self._jobs_sent_to_worker = 0
            # Terminating a process can leave multiprocessing queues corrupt.
            for name in ("_job_input_queue", "_event_queue", "_prefetch_queue"):
                old = getattr(self, name)
                old.cancel_join_thread()
                old.close()
                setattr(self, name, self._mp_ctx.Queue())
