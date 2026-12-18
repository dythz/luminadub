"""Aquecimento dos modelos interrompido quando já existe aula na fila."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import worker  # noqa: E402


class WarmupHold(unittest.TestCase):
    def test_job_waiting_skips_loading_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            class FakeConfig:
                BASE_DIR = Path(tmp)
                ALWAYS_WARM_MODELS = ["qwen3-tts"]
                EVICT_IDLE_MODELS = False
                TRANSLATION_ENGINE = "opus-mt"
                tts_engine = "qwen"

            hold = threading.Event()
            hold.set()
            with mock.patch("config.Config", FakeConfig):
                worker.warmup_models(hold)
            status = json.loads((Path(tmp) / "data" / "warmup.json").read_text(encoding="utf-8"))
            self.assertEqual(status["state"], "ready")
            self.assertTrue(status["steps"])
            self.assertTrue(all(step["status"] == "skipped" for step in status["steps"]))


if __name__ == "__main__":
    unittest.main()
