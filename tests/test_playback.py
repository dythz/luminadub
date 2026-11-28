import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from playback import PlaybackStore


class PlaybackTests(unittest.TestCase):
    def test_completion_survives_restart_and_position_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data" / "playback.json"
            store = PlaybackStore(path)
            store.update("lesson_1", {"position": 12, "duration": 25, "completed": True})
            state = PlaybackStore(path).update("lesson_1", {"position": 4})
            self.assertTrue(state["completed"])
            self.assertEqual(state["position"], 4)
            self.assertFalse(store.update("lesson_1", {"completed": False})["completed"])

    def test_invalid_values_do_not_overwrite_saved_state(self):
        with tempfile.TemporaryDirectory() as folder:
            store = PlaybackStore(Path(folder) / "playback.json")
            store.update("valid", {"position": 4})
            for pid, data in [("../bad", {}), ("valid", {"position": float("nan")}), ("valid", {"duration": -1}), ("valid", {"completed": "yes"})]:
                with self.assertRaises(ValueError):
                    store.update(pid, data)
            self.assertEqual(store.all()["valid"]["position"], 4)

    def test_lesson_updates_preserve_other_lessons(self):
        with tempfile.TemporaryDirectory() as folder:
            store = PlaybackStore(Path(folder) / "playback.json")
            store.update("first", {"position": 40, "duration": 25})
            store.update("second", {"position": 8})
            self.assertEqual(store.all()["first"]["position"], 25)
            self.assertEqual(store.all()["second"]["position"], 8)
            store.remove_many(["first"])
            self.assertNotIn("first", store.all())
            self.assertEqual(store.all()["second"]["position"], 8)
