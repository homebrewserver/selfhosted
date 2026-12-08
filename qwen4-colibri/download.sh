#!/usr/bin/env bash
# Download the two Qwen4-35B-A3B builds for the colibri vs llama.cpp test, one after the other.
#
# Start in the background (keeps running if you close the terminal):
#   nohup bash <this folder>/download.sh > <this folder>/download.log 2>&1 &
# Watch progress:
#   tail -f <this folder>/download.log
# Stop it:
#   pkill -f qwen4-colibri/download.sh; pkill -f "hf download"
#
# Each pattern needs its own --include: hf treats extra values as filenames and then ignores --include.
# Re-running the script is safe: hf download skips finished files and resumes partial ones.

set -u
MODELS="${MODELS:-$HOME/models/qwen4}"
HF=hf

# Retry a download up to 5 times (network drops); hf resumes where it stopped.
fetch() {
  for try in 1 2 3 4 5; do
    "$HF" download "$@" && return 0
    echo "[$(date '+%F %T')] attempt $try failed, retrying in 30 s"
    sleep 30
  done
  return 1
}

echo "[$(date '+%F %T')] 1/2 unsloth UD-Q4_K_XL (about 37 GB) -> $MODELS/unsloth"
fetch unsloth/Qwen4-35B-A3B-GGUF \
  --include "UD-Q4_K_XL/*" --include "mmproj-F16.gguf" \
  --local-dir "$MODELS/unsloth" || { echo "[$(date '+%F %T')] 1/2 FAILED, stopping"; exit 1; }
echo "[$(date '+%F %T')] 1/2 done"

echo "[$(date '+%F %T')] 2/2 ISTA-DASLab GSQ-RCO IQ3_XXS + BF16 n-gram table (about 57 GB) -> $MODELS/ista"
fetch ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF \
  --include "*IQ3_XXS*.gguf" --include "ngram/*BF16*" --include "mmproj-Qwen4-35B-A3B-BF16.gguf" \
  --local-dir "$MODELS/ista" || { echo "[$(date '+%F %T')] 2/2 FAILED"; exit 1; }

# llama.cpp expects the n-gram table as the build's second file; colibri's import makes the same link.
ln -sf ngram/Qwen4-35B-A3B-ngram-BF16.gguf \
  "$MODELS/ista/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf"
echo "[$(date '+%F %T')] 2/2 done"

du -sh "$MODELS"/*
echo "[$(date '+%F %T')] all downloads finished"
