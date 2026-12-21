"""Escolha da placa de cada cópia paralela da voz (precisa de torch)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
try:
    import torch
    from models import tts_qwen
except ImportError as error:  # CI leve não instala torch
    raise unittest.SkipTest(f"sem torch: {error}")


class SlotDevices(unittest.TestCase):
    def cfg(self):
        return SimpleNamespace(DEVICE="cuda")

    def test_one_gpu_keeps_every_copy_on_cuda0(self):
        with mock.patch.object(torch.cuda, "is_available", return_value=True), \
             mock.patch.object(torch.cuda, "device_count", return_value=1):
            self.assertEqual({tts_qwen._slot_device(self.cfg(), i) for i in range(4)}, {"cuda:0"})

    def test_two_gpus_split_the_copies(self):
        with mock.patch.object(torch.cuda, "is_available", return_value=True), \
             mock.patch.object(torch.cuda, "device_count", return_value=2):
            self.assertEqual([tts_qwen._slot_device(self.cfg(), i) for i in range(4)],
                             ["cuda:0", "cuda:1", "cuda:0", "cuda:1"])

    def test_without_cuda_falls_back_to_cpu(self):
        cfg = self.cfg()
        with mock.patch.object(torch.cuda, "is_available", return_value=False):
            self.assertEqual(tts_qwen._slot_device(cfg, 1), "cpu")
        self.assertEqual(tts_qwen._slot_device(SimpleNamespace(DEVICE="cpu"), 1), "cpu")


if __name__ == "__main__":
    unittest.main()
