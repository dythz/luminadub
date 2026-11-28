#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
work_root="${LUMINADUB_ROOT:-/workspace/luminadub}"
mkdir -p "$work_root" "$work_root/logs" "$work_root/cache" "$work_root/temp"
command -v nvidia-smi >/dev/null || { echo 'Use um Pod com GPU NVIDIA e driver preparado pelo RunPod.' >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo 'Instale ffmpeg e libsndfile1 no template antes de continuar (veja GUIA.md).' >&2; exit 1; }
python3 -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12), "Use Python 3.10, 3.11 ou 3.12"'

server_dir="$(python3 "$script_dir/prepare.py" "$work_root")"
if [[ ! -x "$work_root/runtime/bin/python" ]]; then
  python3 -m venv "$work_root/runtime"
fi
python_bin="$work_root/runtime/bin/python"
export APP_BASE_DIR="$work_root"
export HF_HOME="$work_root/cache/huggingface"
export TORCH_HOME="$work_root/cache/torch"
export NUMBA_CACHE_DIR="$work_root/cache/numba"
export CUDA_CACHE_PATH="$work_root/cache/cuda"
export PIP_CACHE_DIR="$work_root/cache/pip"
export XDG_CACHE_HOME="$work_root/cache"
export TMPDIR="$work_root/temp"
export PYTHONUNBUFFERED=1
export DUB_PROFILE=auto
export DUB_REMOTE=1
export DUB_HOST=0.0.0.0
export DUB_PORT="${DUB_PORT:-5000}"
unset DUB_DESKTOP PYTHONHOME PYTHONPATH PIP_TARGET PIP_PREFIX

requirements_hash="$(sha256sum "$server_dir/requirements.txt" | cut -d' ' -f1)"
if [[ ! -f "$work_root/runtime/.requirements-hash" ]] || [[ "$(cat "$work_root/runtime/.requirements-hash")" != "$requirements_hash" ]]; then
  "$python_bin" -m pip install --upgrade pip
  "$python_bin" -m pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
  "$python_bin" -m pip install -r "$server_dir/requirements.txt"
  "$python_bin" -c 'import torch; assert torch.cuda.is_available(), "CUDA indisponível neste Pod"'
  printf '%s' "$requirements_hash" > "$work_root/runtime/.requirements-hash"
fi
if [[ ! -s "$work_root/connection-token.txt" ]]; then
  "$python_bin" -c 'import secrets,sys; from pathlib import Path; Path(sys.argv[1]).write_text(secrets.token_urlsafe(32))' "$work_root/connection-token.txt"
fi
chmod 600 "$work_root/connection-token.txt"
export DUB_API_TOKEN="$(cat "$work_root/connection-token.txt")"
echo "Token de conexão salvo em: $work_root/connection-token.txt"
echo "No LuminaDub, escolha RunPod e use a URL HTTPS da porta $DUB_PORT."
echo 'Esta janela mantém o servidor ativo. Fechar o aplicativo no PC não desliga o Pod.'
cd "$server_dir"
exec "$python_bin" server.py
