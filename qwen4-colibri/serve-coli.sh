#!/bin/bash
# usage: serve-coli.sh q4|iq3 [extra coli serve args]; env passes through with -e
set -e
N=$1; shift
docker rm -f coli >/dev/null 2>&1 || true
docker run -d --name coli --gpus all --network host -v ~/models/qwen4:/m:ro --shm-size 8g \
  -e COLI_CUDA=1 ${COLI_ENV} colibri:34321d3-cuda \
  ./coli serve --model /m/coli/$N --host 127.0.0.1 --port 8080 --ctx ${CTX:-65536} --model-id qwen4 "$@"
until curl -sf localhost:8080/v1/models >/dev/null; do
  docker ps -q -f name=coli | grep -q . || { docker logs coli 2>&1 | tail -30; exit 1; }
  sleep 3
done
echo ready
