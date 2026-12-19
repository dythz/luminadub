"""Checagem rápida do ambiente, usada pelo botão Diagnóstico do app.

Nada aqui roda na abertura: só quando a pessoa pede. Por isso pode importar o
PyTorch e olhar os modelos à vontade. Cada item tem um estado:

- ok: tudo certo
- warn: funciona, mas pode ficar lento ou baixar algo depois
- error: é provável que a dublagem falhe
"""
import importlib.metadata
import os
import shutil
import subprocess
import time
from pathlib import Path


def _check(check_id, label, status, detail):
    return {"id": check_id, "label": label, "status": status, "detail": detail}


def _size_gb(folder: Path) -> float:
    try:
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 1024 ** 3
    except OSError:
        return 0.0


def _package(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "não instalado"


def _hf_cached(cache: Path, repo: str) -> bool:
    """Modelo do Hugging Face já baixado neste cache?"""
    folder = "models--" + repo.replace("/", "--")
    return any((Path(cache) / "hub").glob(folder + "*"))


def run_diagnostics(config, queue_state=None, remote: str | None = None) -> dict:
    checks = []

    # ── Placa ──
    gpu_name = ""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, errors="replace", timeout=15,
        )
        if out.returncode == 0 and out.stdout.strip():
            name, total, used, driver = [v.strip() for v in out.stdout.strip().splitlines()[0].split(",")]
            gpu_name = name
            checks.append(_check("gpu", "Placa de vídeo", "ok",
                                 f"{name} · {used}/{total} MB em uso · driver {driver}"))
        else:
            checks.append(_check("gpu", "Placa de vídeo", "error", "nvidia-smi não respondeu"))
    except Exception as error:
        checks.append(_check("gpu", "Placa de vídeo", "error", f"não encontrada ({error})"))

    from config import detect_profile
    profile, vram, _name = detect_profile()
    checks.append(_check(
        "profile", "Perfil de processamento", "ok" if profile != "cpu" else "warn",
        f"'{profile}' · {vram / 1024:.0f} GB detectados · limite {config.MAX_VRAM_MB} MB",
    ))

    # ── PyTorch ──
    try:
        import torch
        cuda = torch.cuda.is_available()
        checks.append(_check(
            "torch", "PyTorch/CUDA", "ok" if cuda else "warn",
            f"torch {torch.__version__} · CUDA {torch.version.cuda or 'sem build CUDA'}"
            + (f" · enxerga {torch.cuda.get_device_name(0)}" if cuda else " · não enxerga a placa"),
        ))
    except Exception as error:
        checks.append(_check("torch", "PyTorch/CUDA", "error", str(error)[:200]))

    # ── FFmpeg ──
    try:
        out = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, errors="replace", timeout=15)
        first = out.stdout.splitlines()[0] if out.stdout else ""
        checks.append(_check("ffmpeg", "FFmpeg", "ok" if out.returncode == 0 else "error", first[:120] or "sem resposta"))
    except Exception as error:
        checks.append(_check("ffmpeg", "FFmpeg", "error", f"não encontrado ({error})"))

    # ── Modelos ──
    qwen = Path(config.QWEN_TTS_MODEL)
    if qwen.is_dir() and (qwen / "model.safetensors").exists():
        checks.append(_check("voice", "Modelo de voz (Qwen3-TTS)", "ok", f"{_size_gb(qwen):.1f} GB em {qwen.name}"))
    elif qwen.is_dir():
        checks.append(_check("voice", "Modelo de voz (Qwen3-TTS)", "warn", f"pasta {qwen.name} incompleta"))
    else:
        checks.append(_check("voice", "Modelo de voz (Qwen3-TTS)", "warn",
                             "não está na pasta local; baixa do Hugging Face na 1ª vez"))

    whisper = Path(config.MODEL_CACHE_DIR) / "whisper"
    whisper_size = _size_gb(whisper) if whisper.is_dir() else 0
    checks.append(_check(
        "whisper", "Whisper", "ok" if whisper_size > 0.1 else "warn",
        f"{whisper_size:.1f} GB em cache" if whisper_size > 0.1 else "baixa na 1ª transcrição",
    ))

    hf = Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface"))
    speaker = _hf_cached(hf, "microsoft/wavlm-base-plus-sv")
    checks.append(_check(
        "speaker", "Detecção de vozes", "ok" if speaker else "warn",
        "modelo em cache" if speaker else "baixa na 1ª vez que separar vozes",
    ))
    translation = _hf_cached(hf, config.TRANSLATION_MODEL)
    checks.append(_check(
        "translation", "Tradutor (Opus-MT)", "ok" if translation else "warn",
        "modelo em cache" if translation else "baixa na 1ª tradução",
    ))

    # ── Disco ──
    try:
        usage = shutil.disk_usage(config.BASE_DIR)
        free_gb = usage.free / 1024 ** 3
        checks.append(_check("disk", "Disco do ambiente", "ok" if free_gb >= 10 else "warn",
                             f"{free_gb:.1f} GB livres em {config.BASE_DIR}"))
    except OSError as error:
        checks.append(_check("disk", "Disco do ambiente", "error", str(error)))
    try:
        probe = Path(config.BASE_DIR) / "data" / ".diagnostico.tmp"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(_check("write", "Escrita na pasta do ambiente", "ok", "grava e apaga arquivos"))
    except OSError as error:
        checks.append(_check("write", "Escrita na pasta do ambiente", "error", str(error)))

    # ── Fila e conexão ──
    if queue_state:
        checks.append(_check(
            "queue", "Fila", "ok",
            f"{queue_state.get('running', 0)} dublando · {queue_state.get('queued', 0)} esperando · "
            f"{'pausada' if queue_state.get('paused') else 'andando'} · "
            f"{'placa em descanso' if queue_state.get('resting') else 'placa ligada'} · "
            f"worker {'vivo' if queue_state.get('worker') else 'parado'}",
        ))
    checks.append(_check(
        "remote", "Processamento", "ok",
        f"GPU alugada conectada ({remote})" if remote else "neste PC",
    ))
    checks.append(_check(
        "versions", "Bibliotecas principais", "ok",
        f"torch {_package('torch')} · transformers {_package('transformers')} · "
        f"faster-whisper {_package('faster-whisper')} · faster-qwen3-tts {_package('faster-qwen3-tts')}",
    ))

    return {
        "ok": all(c["status"] != "error" for c in checks),
        "checks": checks,
        "generated": time.time(),
    }
