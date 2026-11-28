import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from gpu_status import parse_gpu_status


class GpuStatusTests(unittest.TestCase):
    def test_fractional_temperature_from_real_driver(self):
        value = parse_gpu_status("NVIDIA GeForce RTX 3060, 6519, 12288, 51.94, 38")
        self.assertTrue(value["ok"])
        self.assertEqual(value["name"], "RTX 3060")
        self.assertEqual(value["temp_c"], 51.94)
        self.assertEqual(value["total_mb"], 12288)

    def test_unavailable_optional_sensor_keeps_gpu_online(self):
        value = parse_gpu_status("NVIDIA GeForce RTX 3060, 6519.0, 12288.0, [N/A], N/A")
        self.assertTrue(value["ok"])
        self.assertIsNone(value["temp_c"])

    def test_missing_memory_does_not_publish_invalid_percentage(self):
        with self.assertRaises(ValueError):
            parse_gpu_status("GPU, N/A, 0, 50, 0")


if __name__ == "__main__":
    unittest.main()
