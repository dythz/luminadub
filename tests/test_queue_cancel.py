import sys
import tempfile
import unittest
from pathlib import Path
from threading import Lock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from queue_cancel import CancellationSupport


class Queue(CancellationSupport):
    def __init__(self, root):
        self._cancel_root = root
        self._lock = Lock()
        self._active = {"session_id": "active", "project_id": "one", "status": "running"}
        self._queue = [{"session_id": "queued", "project_id": "two", "status": "queued"}, {"session_id": "keep", "project_id": "three", "status": "queued"}]
        self._done = []
        self.events = []
        self._emit_cancel = lambda *event: self.events.append(event)
        self._hint_next_job = lambda: None


class CancellationTests(unittest.TestCase):
    def test_cancel_all_removes_pending_before_stopping_active_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as root:
            queue = Queue(root)
            queue.cancel_many(["active", "queued"])
            self.assertEqual([j["session_id"] for j in queue._queue], ["keep"])
            self.assertTrue(queue._active["cancel_requested"])
            self.assertEqual(queue._done[0]["result"], "cancelled")
            self.assertTrue((Path(root) / "one/cancelled.json").exists())
            self.assertTrue((Path(root) / "two/cancelled.json").exists())
            self.assertEqual(queue.cancel_many(["queued"]), [])

    def test_completed_active_job_cannot_be_cancelled_after_its_terminal_event(self):
        with tempfile.TemporaryDirectory() as root:
            queue = Queue(root)
            queue._active["result"] = "ok"
            self.assertEqual(queue.cancel_many(["active"]), [])
            self.assertFalse((Path(root) / "one").exists())

    def test_cancelling_a_correction_does_not_hide_the_original_completed_lesson(self):
        with tempfile.TemporaryDirectory() as root:
            queue = Queue(root)
            queue._active["config_overrides"] = {"_studio_task": {"kind": "replace", "id": "a" * 32}}
            queue.cancel_many(["active"])
            self.assertFalse((Path(root) / "one/cancelled.json").exists())
            self.assertTrue((Path(root) / ("one/.studio-cancel-" + "a" * 32 + ".json")).exists())
