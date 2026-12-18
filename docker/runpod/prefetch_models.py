"""Baixa os modelos para dentro da imagem durante o build (sem GPU).
Os nomes seguem backend/config.py."""
import os
import sys
from pathlib import Path

HOME = Path(os.environ.get("LUMINADUB_HOME", "/opt/luminadub"))

QWEN = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
QWEN_EXTRA = ["Qwen/Qwen3-TTS-Tokenizer-12Hz"]  # baixado junto se existir
WHISPER = "large-v3-turbo"
TRANSLATION = "Helsinki-NLP/opus-mt-tc-big-en-pt"
DEMUCS = "htdemucs"
SPEAKER = "microsoft/wavlm-base-plus-sv"


def qwen():
    from huggingface_hub import snapshot_download
    print(snapshot_download(QWEN))
    for repo in QWEN_EXTRA:
        try:
            print(snapshot_download(repo))
        except Exception as error:  # repositório opcional
            print(f"(pulando {repo}: {error})")


def whisper():
    from faster_whisper.utils import download_model
    print(download_model(WHISPER, cache_dir=str(HOME / "models" / "whisper")))


def translation():
    from huggingface_hub import snapshot_download
    print(snapshot_download(TRANSLATION))


def demucs():
    from demucs import pretrained
    pretrained.get_model(DEMUCS)


def deepfilter():
    from df.enhance import init_df
    init_df()


def speaker():
    from huggingface_hub import snapshot_download
    print(snapshot_download(SPEAKER))


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(f"== {name}", flush=True)
        globals()[name]()
