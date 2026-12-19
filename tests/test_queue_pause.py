"""Exercise pause/resume through the actual queue loop and spawned worker."""
import ast
import logging
import multiprocessing as mp
import sys
import tempfile
import time
import unittest
from pathlib import Path
from threading import Lock, Thread
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from queue_cancel import CancellationSupport
from queue_store import QueueStore
from gpu_rest import RestSupport
from queue_pause import PauseSupport, PauseGate


def pausable_worker(inputs, events, hints):
    while True:
        project, sid, overrides = inputs.get()
        gate = PauseGate(overrides["root"], emit=lambda event, data: events.put((sid, event, data)))
        for step in range(15):
            gate.wait()
            events.put((sid, "progress", {"frac": step / 15, "desc": "working"}))
            time.sleep(0.03)
        gate.wait()
        events.put((sid, "done", {"project_id": project}))


class QueuePauseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for pid in ["one", "two"]:
            (self.root / pid).mkdir()
        self.events, self.published = [], []
        source = ast.parse((Path(__file__).resolve().parents[1] / "backend/server.py").read_text(encoding="utf-8"))
        node = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == "JobQueue")
        namespace = dict(QueueStore=QueueStore, CancellationSupport=CancellationSupport, RestSupport=RestSupport, PauseSupport=PauseSupport, Lock=Lock, Thread=Thread, mp=mp, time=time,
                         logger=logging.getLogger("pause-test"), CONFIG=SimpleNamespace(PROJECTS_DIR=self.root),
                         _project_meta=lambda pid: {}, sse_send=lambda *event: self.events.append(event),
                         _publish_to_library=self.published.append, sse_queues={}, TERMINAL_EVENTS=("done", "error", "cancelled", "stage_error"))
        exec(compile(ast.Module(body=[node], type_ignores=[]), "queue-under-test", "exec"), namespace)
        base = namespace["JobQueue"]
        class Queue(base):
            def _ensure_worker_alive(self):
                with self._worker_lock:
                    if self._worker_process and self._worker_process.is_alive():
                        return
                    self._worker_process = self._mp_ctx.Process(target=pausable_worker, args=(self._job_input_queue, self._event_queue, self._prefetch_queue))
                    self._worker_process.start()
            def _retire_worker_if_due(self):
                pass
        self.queue_type = Queue
        self.queue = Queue()

    def tearDown(self):
        pending = [j["session_id"] for j in self.queue.get_all_jobs() if j["status"] in ("queued", "running")]
        if pending:
            self.queue.cancel_many(pending)
            self.wait_for(lambda: self.queue._active is None)
        self.queue.set_paused(False)
        if self.queue._worker_process and self.queue._worker_process.is_alive():
            self.queue._worker_process.terminate()
            self.queue._worker_process.join(5)
        for name in ["_job_input_queue", "_event_queue", "_prefetch_queue"]:
            channel = getattr(self.queue, name)
            channel.cancel_join_thread()
            channel.close()
        self.temp.cleanup()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 15
        while not predicate():
            if time.monotonic() > deadline:
                self.fail("Queue did not reach the expected state")
            time.sleep(0.02)

    def enqueue_pair(self):
        for sid, pid in [("first", "one"), ("second", "two")]:
            self.queue.enqueue(sid, pid, pid + ".mp4", {"root": str(self.root)})

    def test_pause_blocks_new_jobs_survives_recreation_and_resumes_active_without_timeout(self):
        self.queue.set_paused(True)
        self.enqueue_pair()
        self.assertIsNone(self.queue._active)
        self.assertEqual(len(self.queue._queue), 2)
        restored = self.queue_type()
        self.assertTrue(restored.pause_state()["paused"])
        for name in ["_job_input_queue", "_event_queue", "_prefetch_queue"]:
            channel = getattr(restored, name); channel.cancel_join_thread(); channel.close()
        self.queue.set_paused(False)
        self.wait_for(lambda: any(e[0] == "first" and e[1] == "progress" for e in self.events))
        self.queue.set_paused(True)
        self.wait_for(lambda: self.queue.pause_state()["active_paused"])
        worker = self.queue._worker_process
        progress = self.queue._active["progress"]
        self.queue.MAX_JOB_SECONDS = 2
        time.sleep(2.2)
        self.assertEqual(self.queue._active["progress"], progress)
        self.assertIs(self.queue._worker_process, worker)
        self.assertEqual(len(self.queue._queue), 1)
        self.assertFalse(self.published)
        self.queue.set_paused(False)
        self.wait_for(lambda: self.queue._active is None and len(self.queue._done) == 2)
        self.assertEqual([j["result"] for j in self.queue._done], ["ok", "ok"])
        self.assertEqual(self.published, ["one", "two"])
        self.assertIs(self.queue._worker_process, worker)

    def test_cancel_while_paused_keeps_next_waiting_until_resume(self):
        self.enqueue_pair()
        self.wait_for(lambda: any(e[0] == "first" and e[1] == "progress" for e in self.events))
        self.queue.set_paused(True)
        self.wait_for(lambda: self.queue.pause_state()["active_paused"])
        self.queue.cancel_many(["first"])
        self.wait_for(lambda: self.queue._active is None)
        self.assertEqual(self.queue._done[0]["result"], "cancelled")
        self.assertEqual(len(self.queue._queue), 1)
        self.assertTrue(self.queue.pause_state()["paused"])
        self.queue.set_paused(False)
        self.wait_for(lambda: self.queue._active is None and len(self.queue._done) == 2)
        self.assertEqual(self.published, ["two"])

    def test_pause_rejects_truthy_values_that_are_not_booleans(self):
        for value in [1, "false", None, [], {}]:
            with self.assertRaises(ValueError):
                self.queue.set_paused(value)

    def test_move_job_reorders_and_prioritizes(self):
        with self.queue._lock:
            self.queue._queue = [{"session_id": s, "project_id": s, "status": "queued", "config_overrides": {}} for s in ("a", "b", "c")]
        try:
            self.assertEqual(self.queue.move_job("c", "top"), ["c", "a", "b"])
            self.assertEqual(self.queue.move_job("a", "down"), ["c", "b", "a"])
            self.assertEqual(self.queue.move_job("a", "up"), ["c", "a", "b"])
            positions = {j["session_id"]: j.get("position") for j in self.queue.get_all_jobs()}
            self.assertEqual(positions, {"c": 1, "a": 2, "b": 3})
            with self.assertRaises(ValueError):
                self.queue.move_job("nada", "top")
        finally:
            with self.queue._lock:
                self.queue._queue = []

    def test_parallel_progress_callbacks_share_one_pause_interval(self):
        from queue_pause import pause_path
        pause_path(self.root).touch()
        events = []
        gate = PauseGate(self.root, emit=lambda event, data: events.append(event))
        threads = [Thread(target=gate.wait) for _ in range(3)]
        try:
            for thread in threads:
                thread.start()
            self.wait_for(lambda: gate._waiters == 3)
            time.sleep(0.1)
            self.assertEqual(events, ["paused"])
        finally:
            pause_path(self.root).unlink(missing_ok=True)
            for thread in threads:
                thread.join(5)
        self.assertEqual(events, ["paused", "resumed"])
        self.assertGreater(gate.paused_seconds, 0.09)

    def test_pending_queue_is_restored_in_order_even_if_no_stage_started(self):
        self.queue.set_paused(True)
        self.enqueue_pair()
        restored = self.queue_type()
        try:
            self.assertEqual(restored.restore_queue(), 2)
            self.assertIsNone(restored._active)
            self.assertEqual([j["project_id"] for j in restored._queue], ["one", "two"])
        finally:
            for name in ["_job_input_queue", "_event_queue", "_prefetch_queue"]:
                channel = getattr(restored, name); channel.cancel_join_thread(); channel.close()
