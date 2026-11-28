"""Parse nvidia-smi telemetry without rejecting fractional driver values."""
import csv


def parse_gpu_status(line: str) -> dict:
    name, used, total, temperature, utilization = next(csv.reader([line], skipinitialspace=True))

    def number(value):
        try:
            return float(value.strip())
        except ValueError:
            return None

    used_mb, total_mb = number(used), number(total)
    if used_mb is None or total_mb is None or total_mb <= 0:
        raise ValueError("GPU memory telemetry unavailable")
    return {
        "ok": True,
        "name": name.strip().removeprefix("NVIDIA GeForce "),
        "used_mb": int(used_mb),
        "total_mb": int(total_mb),
        "temp_c": number(temperature),
        "util": number(utilization),
    }
