import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from gpu_rest import RestSupport  # noqa: E402


class BaseQueue:
    def _start_next_locked(self):
        if self._active is None and self._queue:
            self._active = self._queue.pop(0)
            self.started.append(self._active)


class FakeQueue(RestSupport, BaseQueue):
    def __init__(self, root):
        self._lock = threading.Lock()
        self._cancel_root = root
        self._active = None
        self._queue = []
        self.started = []
        self.stops = 0
        self._init_rest()

    def _stop_cancelled_worker(self):
        self.stops += 1


def wait_for(cond):
    deadline = time.time() + 2
    while time.time() < deadline and not cond():
        time.sleep(0.01)
    return cond()


class GpuRestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = FakeQueue(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_resting_frees_the_gpu_and_holds_the_queue(self):
        self.q._queue = ["a", "b"]
        state = self.q.set_resting(True)
        self.assertEqual(state, {"resting": True, "finishing": False})
        self.assertTrue(wait_for(lambda: self.q.stops >= 1))
        with self.q._lock:
            self.q._start_next_locked()
        self.assertEqual(self.q.started, [])
        self.assertTrue(FakeQueue(Path(self.tmp.name)).resting)  # survives a restart

    def test_current_lesson_finishes_before_resting(self):
        self.q._active, self.q._queue = "a", ["b"]
        self.assertTrue(self.q.set_resting(True)["finishing"])
        self.assertEqual(self.q.stops, 0)
        with self.q._lock:  # the lesson ended
            self.q._active = None
            self.q._start_next_locked()
        self.assertTrue(wait_for(lambda: self.q.stops >= 1))
        self.assertEqual(self.q.started, [])

    def test_waking_starts_the_worker_and_the_queue(self):
        self.q._queue = ["a"]
        self.q.set_resting(True)
        woke = []
        state = self.q.set_resting(False, start_worker=lambda: woke.append(1))
        self.assertFalse(state["resting"])
        self.assertEqual(self.q.started, ["a"])
        self.assertFalse(FakeQueue(Path(self.tmp.name)).resting)

    def test_queue_waits_for_the_start_choice(self):
        self.q._queue = ["a"]
        self.q.hold_for_choice(60)
        with self.q._lock:
            self.q._start_next_locked()
        self.assertEqual(self.q.started, [])
        self.q.set_resting(False)  # "Dublar"
        self.assertEqual(self.q.started, ["a"])

    def test_unanswered_start_choice_lets_the_queue_go_on(self):
        self.q._queue = ["a"]
        self.q.hold_for_choice(0.05)
        self.assertTrue(wait_for(lambda: self.q.started == ["a"]))

    def test_rejects_non_boolean(self):
        with self.assertRaises(ValueError):
            self.q.set_resting("yes")


if __name__ == "__main__":
    unittest.main()
