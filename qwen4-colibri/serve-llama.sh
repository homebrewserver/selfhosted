#!/bin/bash
# usage: serve-llama.sh q4|iq3 [extra llama-server args]
set -e
case "$1" in
  q4)  M=/m/unsloth/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf ;;
  iq3) M=/m/ista/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf ;;
esac
shift
docker rm -f llq4 >/dev/null 2>&1 || true
docker run -d --name llq4 --gpus all -p 8080:8080 -v ~/models/qwen4:/m:ro ghcr.io/ggml-org/llama.cpp:server-cuda-b13043 \
  -m "$M" ${NGL:--ngl 99} -c ${CTX:-65536} -np 1 --jinja -fa on --host 0.0.0.0 --port 8080 --metrics "$@"
until curl -sf localhost:8080/health >/dev/null; do
  docker ps -q -f name=llq4 | grep -q . || { docker logs llq4 2>&1 | tail -20; exit 1; }
  sleep 2
done
echo ready
