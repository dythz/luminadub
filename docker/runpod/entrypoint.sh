#!/usr/bin/env bash
# Início da imagem do LuminaDub no RunPod. Tudo já está instalado; aqui só
# preparamos as pastas no volume, a chave de conexão e subimos o servidor.
set -euo pipefail
umask 077

home="${LUMINADUB_HOME:-/opt/luminadub}"
if [[ -d /workspace ]]; then default_root=/workspace/luminadub; else default_root=/root/luminadub; fi
work_root="${LUMINADUB_ROOT:-$default_root}"
mkdir -p "$work_root/logs" "$work_root/temp" "$work_root/data/models" "$work_root/cache"

echo "[luminadub] Imagem pronta; dados em $work_root"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | sed 's/^/[luminadub] GPU: /' \
  || echo '[luminadub] Aviso: nenhuma GPU NVIDIA visível neste Pod.'

# O Whisper procura o modelo dentro da pasta de dados; aponta para o que já
# vem na imagem (se o volume ainda não tiver um próprio).
if [[ ! -e "$work_root/data/models/whisper" ]]; then
  ln -s "$home/models/whisper" "$work_root/data/models/whisper"
fi

# Chave: a do template (LUMINADUB_TOKEN, de preferência um Secret do RunPod)
# ou a já salva no volume; se não houver nenhuma, gera e mostra nos Logs.
token_file="$work_root/connection-token.txt"
if [[ -n "${LUMINADUB_TOKEN:-}" ]]; then
  if [[ ! "$LUMINADUB_TOKEN" =~ ^[A-Za-z0-9_-]+$ || ${#LUMINADUB_TOKEN} -lt 32 || ${#LUMINADUB_TOKEN} -gt 256 ]]; then
    echo '[luminadub] ERRO: LUMINADUB_TOKEN precisa ter de 32 a 256 caracteres, só letras, números, - e _ (confira o Secret no template).' >&2
    exit 1
  fi
  printf '%s' "$LUMINADUB_TOKEN" > "$token_file"
  echo '[luminadub] Chave de conexão: a definida em LUMINADUB_TOKEN no template.'
  unset LUMINADUB_TOKEN
else
  # Sem chave no template: usa a salva no volume (ou cria uma) e sempre
  # mostra nos Logs do Pod, que só o dono da conta vê.
  [[ -s "$token_file" ]] || python -c 'import secrets,sys; open(sys.argv[1],"w").write(secrets.token_urlsafe(32))' "$token_file"
  echo '=================================================================='
  echo " CHAVE DO LUMINADUB: $(cat "$token_file")"
  echo ' Cole no app junto com a URL da porta 5000. Ela continua a mesma'
  echo ' enquanto você usar este volume.'
  echo '=================================================================='
fi
chmod 600 "$token_file"

export APP_BASE_DIR="$work_root"
export TMPDIR="$work_root/temp"
export NUMBA_CACHE_DIR="$work_root/cache/numba"
export CUDA_CACHE_PATH="$work_root/cache/cuda"
export DUB_PROFILE="${DUB_PROFILE:-auto}"
export DUB_REMOTE=1
export DUB_HOST=0.0.0.0
export DUB_PORT="${DUB_PORT:-5000}"
export DUB_API_TOKEN="$(cat "$token_file")"
unset DUB_DESKTOP

echo "[luminadub] Subindo o servidor na porta $DUB_PORT. No app, use https://<ID-DO-POD>-$DUB_PORT.proxy.runpod.net"
cd "$home/server"
exec python server.py
