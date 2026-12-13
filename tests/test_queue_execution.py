"""Exercise the real queue loop with an isolated CPU worker, without loading models."""
import ast
import json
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


def cpu_worker(inputs, events, hints):
    while True:
        project, sid, overrides = inputs.get()
        events.put((sid, "progress", {"frac": 0.1, "desc": "working"}))
        if project == "one":
            while True:
                time.sleep(0.05)
        events.put((sid, "done", {"project_id": project}))


class QueueExecutionTests(unittest.TestCase):
    def test_running_and_queued_cancellation_keep_the_next_job_and_replace_worker_channels(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for pid in ["one", "two", "three"]:
                (root / pid).mkdir()
            published, events = [], []
            source = ast.parse((Path(__file__).resolve().parents[1] / "backend/server.py").read_text(encoding="utf-8"))
            queue_node = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == "JobQueue")
            namespace = dict(QueueStore=QueueStore, CancellationSupport=CancellationSupport, RestSupport=RestSupport, PauseSupport=PauseSupport, Lock=Lock, Thread=Thread, mp=mp, time=time,
                             logger=logging.getLogger("queue-test"), CONFIG=SimpleNamespace(PROJECTS_DIR=root),
                             _project_meta=lambda pid: {}, sse_send=lambda *event: events.append(event),
                             _publish_to_library=published.append, sse_queues={}, TERMINAL_EVENTS=("done", "error", "cancelled", "stage_error"))
            exec(compile(ast.Module(body=[queue_node], type_ignores=[]), "queue-under-test", "exec"), namespace)
            base = namespace["JobQueue"]

            class Queue(base):
                def _ensure_worker_alive(self):
                    with self._worker_lock:
                        if self._worker_process and self._worker_process.is_alive():
                            return
                        self._worker_process = self._mp_ctx.Process(target=cpu_worker, args=(self._job_input_queue, self._event_queue, self._prefetch_queue))
                        self._worker_process.start()
                def _retire_worker_if_due(self):
                    pass

            queue = Queue()
            def wait_for(predicate):
                deadline = time.monotonic() + 20
                while not predicate():
                    if time.monotonic() > deadline:
                        self.fail("Queue did not reach the expected state")
                    time.sleep(0.05)
            try:
                queue.enqueue("first", "one", "one.mp4", {})
                queue.enqueue("second", "two", "two.mp4", {})
                queue.enqueue("third", "three", "three.mp4", {})
                wait_for(lambda: any(e[0] == "first" and e[1] == "progress" for e in events))
                old_channel = queue._event_queue
                queue.cancel_many(["second"])
                queue.cancel_many(["first"])
                wait_for(lambda: queue._active is None and len(queue._done) == 3)
                results = {job["session_id"]: job["result"] for job in queue.get_all_jobs()}
                self.assertEqual(results, {"first": "cancelled", "second": "cancelled", "third": "ok"})
                self.assertEqual(published, ["three"])
                self.assertIsNot(old_channel, queue._event_queue)
                self.assertTrue(json.loads((root / "one/cancelled.json").read_text())["cancelled"])
            finally:
                if queue._worker_process and queue._worker_process.is_alive():
                    queue._worker_process.terminate()
                    queue._worker_process.join(5)
                for name in ["_job_input_queue", "_event_queue", "_prefetch_queue"]:
                    channel = getattr(queue, name)
                    channel.cancel_join_thread()
                    channel.close()
