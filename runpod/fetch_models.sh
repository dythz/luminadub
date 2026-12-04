#!/usr/bin/env bash
# Baixa os modelos (voz, Whisper, tradução, separação) da release do GitHub,
# que não tem o limite de velocidade do Hugging Face, e os coloca no cache que
# o servidor usa. Se algo falhar, o servidor baixa do Hugging Face como antes.
# Uso: fetch_models.sh <pasta de trabalho>   (HF_HOME já definido)
set -uo pipefail

work_root="$1"
tag="${LUMINADUB_MODELS_TAG:-runpod-models-v1}"
base="${LUMINADUB_MODELS_URL:-https://github.com/dythz/luminadub/releases/download/$tag}"
hf_hub="${HF_HOME:?HF_HOME não definido}/hub"
whisper_dir="$work_root/data/models/whisper"
marker="$work_root/cache/.models-$tag"
tmp="$work_root/temp/models-$tag"

say() { echo "[modelos] $*"; }

if [[ -f "$marker" ]]; then
  say "Já estão no volume."
  exit 0
fi
mkdir -p "$tmp" "$hf_hub" "$whisper_dir"
if ! curl -fsSL --retry 3 -o "$tmp/SHA256SUMS.txt" "$base/SHA256SUMS.txt"; then
  say "Lista de modelos do GitHub indisponível; o servidor vai baixar do Hugging Face."
  exit 0
fi
if grep -qvE '^[a-f0-9]{64} [ *](hf-hub|whisper)\.tar\.part-[0-9]{2}$' "$tmp/SHA256SUMS.txt"; then
  say "Lista de modelos inválida; o servidor vai baixar do Hugging Face."
  exit 0
fi

say "Baixando os modelos pelo GitHub (~6 GB)..."
started=$SECONDS
awk '{sub(/^[*]/, "", $2); print $2}' "$tmp/SHA256SUMS.txt" | xargs -P 4 -I{} \
  curl -fsSL --retry 5 --retry-delay 3 -C - -o "$tmp/{}" "$base/{}"
if ! (cd "$tmp" && sha256sum -c --quiet SHA256SUMS.txt); then
  say "Download incompleto ou corrompido; o servidor vai baixar do Hugging Face."
  rm -rf "$tmp"
  exit 0
fi
say "Download em $((SECONDS - started))s. Extraindo..."
if cat "$tmp"/hf-hub.tar.part-* | tar -x -C "$hf_hub" \
   && cat "$tmp"/whisper.tar.part-* | tar -x -C "$whisper_dir"; then
  touch "$marker"
  say "Modelos prontos."
else
  say "Falha ao extrair; o servidor vai baixar do Hugging Face."
fi
rm -rf "$tmp"
