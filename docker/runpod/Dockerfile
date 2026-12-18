# Imagem do LuminaDub para o RunPod: servidor, bibliotecas e modelos já dentro.
# O Pod liga e o servidor sobe em segundos, sem instalar nem baixar nada.
# Build (feito pelo GitHub Actions): docker build -f docker/runpod/Dockerfile .
FROM nvidia/cuda:12.8.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LUMINADUB_HOME=/opt/luminadub
ENV HF_HOME=$LUMINADUB_HOME/models/hf \
    TORCH_HOME=$LUMINADUB_HOME/models/torch \
    XDG_CACHE_HOME=$LUMINADUB_HOME/models/xdg

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-dev build-essential curl ca-certificates git \
        ffmpeg sox libsndfile1 tini \
    && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv $LUMINADUB_HOME/venv
ENV PATH=$LUMINADUB_HOME/venv/bin:$PATH

RUN pip install --upgrade pip \
    && pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128

# deepfilterlib pode precisar compilar com Rust; o Rust sai da imagem depois.
COPY backend/requirements.txt /tmp/requirements.txt
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal \
    && . "$HOME/.cargo/env" \
    && pip install -r /tmp/requirements.txt \
    && rm -rf "$HOME/.cargo" "$HOME/.rustup" /tmp/requirements.txt

# Modelos, um por camada (a maior, a voz, tem ~4 GB).
COPY docker/runpod/prefetch_models.py $LUMINADUB_HOME/prefetch_models.py
RUN python $LUMINADUB_HOME/prefetch_models.py qwen
RUN python $LUMINADUB_HOME/prefetch_models.py whisper
RUN python $LUMINADUB_HOME/prefetch_models.py translation
RUN python $LUMINADUB_HOME/prefetch_models.py demucs deepfilter
RUN python $LUMINADUB_HOME/prefetch_models.py speaker

COPY backend/ $LUMINADUB_HOME/server/
COPY docker/runpod/entrypoint.sh $LUMINADUB_HOME/entrypoint.sh
RUN chmod +x $LUMINADUB_HOME/entrypoint.sh \
    && python -c "import torch, faster_whisper, demucs, df, flask, waitress" \
    && (python -c "import faster_qwen3_tts" || echo "aviso: faster_qwen3_tts só importa com GPU")

EXPOSE 5000
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/luminadub/entrypoint.sh"]
