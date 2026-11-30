"""Escolha do perfil e do modelo de voz por placa (sem tocar na GPU)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import config  # noqa: E402


def profile_for(vram_mb, cc=(7, 5)):
    config._detected = None
    props = mock.Mock(total_memory=vram_mb * 1024 * 1024)
    props.name = "GPU"
    fake = mock.Mock()
    fake.cuda.is_available.return_value = True
    fake.cuda.get_device_properties.return_value = props
    fake.cuda.get_device_capability.return_value = cc
    with mock.patch.dict(sys.modules, {"torch": fake}):
        return config.detect_profile()[0]


class GpuProfiles(unittest.TestCase):
    def tearDown(self):
        config._detected = None

    def test_vram_buckets(self):
        self.assertEqual(profile_for(6144), "gpu8")    # RTX 2060
        self.assertEqual(profile_for(8192), "gpu8")    # RTX 2060 Super / 3070
        self.assertEqual(profile_for(12288), "rtx3060")
        self.assertEqual(profile_for(24564), "gpu24")
        self.assertEqual(profile_for(49140), "gpu48")

    def test_gpu8_uses_small_voice_model(self):
        with mock.patch.dict(os.environ, {"DUB_PROFILE": "gpu8"}):
            cfg = config.Config()
        self.assertEqual(cfg.QWEN_MODEL_SIZE, "0.6B")
        self.assertIn("0.6B", cfg.QWEN_TTS_MODEL)

    def test_env_forces_big_model(self):
        with mock.patch.dict(os.environ, {"DUB_PROFILE": "gpu8", "DUB_QWEN_MODEL": "1.7b"}):
            cfg = config.Config()
        self.assertIn("1.7B", cfg.QWEN_TTS_MODEL)

    @unittest.skipUnless(__import__("importlib").util.find_spec("torch"), "sem PyTorch")
    def test_never_fp16(self):
        import torch
        # fp16 estoura no Qwen3-TTS (testado numa RTX 3060): só bf16 ou fp32.
        self.assertIs(config.qwen_torch_dtype(mock.Mock(QWEN_DTYPE="auto")), torch.bfloat16)
        self.assertIs(config.qwen_torch_dtype(mock.Mock(QWEN_DTYPE="fp16")), torch.bfloat16)
        self.assertIs(config.qwen_torch_dtype(mock.Mock(QWEN_DTYPE="fp32")), torch.float32)


if __name__ == "__main__":
    unittest.main()
