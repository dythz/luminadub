#!/usr/bin/env bash
set -euo pipefail
umask 077

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
work_root="${LUMINADUB_ROOT:-/workspace/luminadub}"
mkdir -p "$work_root" "$work_root/logs" "$work_root/cache" "$work_root/temp"
command -v nvidia-smi >/dev/null || { echo 'Use um Pod com GPU NVIDIA e driver preparado pelo RunPod.' >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo 'Instale ffmpeg e libsndfile1 no template antes de continuar (veja GUIA.md).' >&2; exit 1; }
# Em máquinas cujo "python3" é novo demais (Kaggle tem 3.13), dá para apontar
# um Python 3.11/3.12 com LUMINADUB_PYTHON=/caminho/python.
base_python="${LUMINADUB_PYTHON:-python3}"
"$base_python" -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12), "Use Python 3.10, 3.11 ou 3.12 (ou aponte LUMINADUB_PYTHON)"'

# Usa o código deste repositório. O prepare.py baixava um pacote de uma versão
# antiga (v0.4.0-beta.1), então o servidor rodava desatualizado - com gunicorn,
# que quebrava a fila com "can only test a child process".
server_dir="$(cd "$script_dir/.." && pwd)/backend"
if [[ ! -f "$server_dir/server.py" ]]; then
  server_dir="$("$base_python" "$script_dir/prepare.py" "$work_root")"
fi
# Em máquinas que já têm PyTorch CUDA (Kaggle), LUMINADUB_REUSE_SYSTEM=1 evita
# baixar vários GB de novo: o venv enxerga os pacotes do sistema.
venv_args=()
if [[ "${LUMINADUB_REUSE_SYSTEM:-0}" == "1" ]]; then
  venv_args+=(--system-site-packages)
fi
if [[ ! -x "$work_root/runtime/bin/python" ]]; then
  "$base_python" -m venv "${venv_args[@]}" "$work_root/runtime"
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

# Modelos pelo GitHub (sem o limite do Hugging Face), em paralelo com a
# instalação das bibliotecas.
bash "$script_dir/fetch_models.sh" "$work_root" &
models_pid=$!

requirements_hash="$(sha256sum "$server_dir/requirements.txt" | cut -d' ' -f1)"
if [[ ! -f "$work_root/runtime/.requirements-hash" ]] || [[ "$(cat "$work_root/runtime/.requirements-hash")" != "$requirements_hash" ]]; then
  "$python_bin" -m pip install --upgrade pip
  req_file="$server_dir/requirements.txt"
  if [[ "${LUMINADUB_REUSE_SYSTEM:-0}" == "1" ]]; then
    # O torch já vem na imagem: instala o resto sem tocar nele.
    req_file="$work_root/runtime/.requirements-notorch.txt"
    grep -vE '^torch(audio)?==' "$server_dir/requirements.txt" > "$req_file"
  else
    "$python_bin" -m pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
  fi
  # deepfilterlib não tem pacote pronto para Python 3.12 e compila com Rust.
  if ! command -v cargo >/dev/null && [[ -f "$HOME/.cargo/env" ]]; then . "$HOME/.cargo/env"; fi
  if ! command -v cargo >/dev/null; then
    command -v curl >/dev/null || { echo 'Instale curl para baixar o Rust (veja GUIA.md).' >&2; exit 1; }
    echo 'Instalando Rust para compilar dependências...'
    curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal
    . "$HOME/.cargo/env"
  fi
  "$python_bin" -m pip install -r "$req_file"
  "$python_bin" -c 'import torch; assert torch.cuda.is_available(), "CUDA indisponível neste Pod"'
  printf '%s' "$requirements_hash" > "$work_root/runtime/.requirements-hash"
fi
wait "$models_pid" || true

# Chave fixa do template (variável LUMINADUB_TOKEN, de preferência um Secret do
# RunPod): a mesma em todo Pod, então o app lembra dela e conecta direto.
token_from_template=0
if [[ -n "${LUMINADUB_TOKEN:-}" ]]; then
  if [[ ! "$LUMINADUB_TOKEN" =~ ^[A-Za-z0-9_-]+$ || ${#LUMINADUB_TOKEN} -lt 32 || ${#LUMINADUB_TOKEN} -gt 256 ]]; then
    echo 'LUMINADUB_TOKEN precisa ter de 32 a 256 caracteres, só letras, números, - e _ (confira o Secret no template).' >&2; exit 1
  fi
  printf '%s' "$LUMINADUB_TOKEN" > "$work_root/connection-token.txt"
  token_from_template=1
  unset LUMINADUB_TOKEN
fi
if [[ ! -s "$work_root/connection-token.txt" ]]; then
  "$python_bin" -c 'import secrets,sys; from pathlib import Path; Path(sys.argv[1]).write_text(secrets.token_urlsafe(32))' "$work_root/connection-token.txt"
fi
chmod 600 "$work_root/connection-token.txt"
export DUB_API_TOKEN="$(cat "$work_root/connection-token.txt")"
echo "Token de conexão salvo em: $work_root/connection-token.txt"
if [[ $token_from_template == 1 ]]; then
  echo 'Chave de conexão: a definida em LUMINADUB_TOKEN no template.'
else
  echo '=================================================================='
  echo " CHAVE DO LUMINADUB: $DUB_API_TOKEN"
  # (mostrada sempre, inclusive quando já estava salva no volume)
  echo ' Cole no app junto com a URL da porta 5000. Ela continua a mesma'
  echo ' enquanto você usar este volume.'
  echo '=================================================================='
fi
echo "No LuminaDub, escolha RunPod e use a URL HTTPS da porta $DUB_PORT."
echo 'Esta janela mantém o servidor ativo. Fechar o aplicativo no PC não desliga o Pod.'
cd "$server_dir"
exec "$python_bin" server.py
