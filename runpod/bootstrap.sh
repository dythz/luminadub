#!/usr/bin/env bash
# Comando de início de um template do RunPod. Instala o que falta, atualiza o
# código no volume e sobe o servidor sozinho; o progresso e a chave de conexão
# aparecem na aba Logs do Pod. Depois devolve o controle ao /start.sh da
# imagem, que mantém o Jupyter e o SSH funcionando.
#
# Container Start Command do template:
#   bash -c "curl -fsSL https://raw.githubusercontent.com/dythz/luminadub/main/runpod/bootstrap.sh | bash"
set -uo pipefail

work_root="${LUMINADUB_ROOT:-/workspace/luminadub}"
source_dir="${LUMINADUB_SOURCE:-/workspace/luminadub-source}"
repo="${LUMINADUB_REPO:-https://github.com/dythz/luminadub.git}"
log_file="$work_root/logs/pod-start.log"
mkdir -p "$work_root/logs"

say() { echo "[luminadub] $*"; }

setup_and_run() {
  say "Preparando o Pod..."
  export DEBIAN_FRONTEND=noninteractive
  local missing=()
  for tool in git ffmpeg sox curl; do command -v "$tool" >/dev/null || missing+=("$tool"); done
  for pkg in libsndfile1 python3-venv build-essential; do dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg"); done
  if ((${#missing[@]})); then
    say "Instalando pacotes do sistema: ${missing[*]}"
    apt-get update -qq && apt-get install -y -qq "${missing[@]}" || { say "ERRO: apt-get falhou."; return 1; }
  fi

  if [[ -d "$source_dir/.git" ]]; then
    say "Atualizando o código em $source_dir"
    git -C "$source_dir" fetch -q --depth 1 origin main && git -C "$source_dir" reset -q --hard FETCH_HEAD \
      || say "Aviso: não consegui atualizar o código; usando a cópia do volume."
  else
    say "Baixando o código para $source_dir"
    git clone -q --depth 1 "$repo" "$source_dir" || { say "ERRO: git clone falhou."; return 1; }
  fi

  say "Iniciando o servidor (na primeira vez a instalação leva de 10 a 20 minutos)..."
  bash "$source_dir/runpod/start.sh"
  say "O servidor parou (código $?). Veja as linhas acima."
}

# Roda em segundo plano para o Jupyter/SSH do template subirem junto; a saída
# vai para a aba Logs do Pod e para o arquivo no volume.
( setup_and_run 2>&1 | tee -a "$log_file" ) &

if [[ -x /start.sh ]]; then
  exec /start.sh
fi
wait
