#!/bin/bash
# After the agent runs: per setup, a context sweep (4k/32k/128k, cold, twice) and a replay of
# the same recorded agent requests; then greedy correctness runs for the cross-engine check.
cd "$(dirname "$0")"
TRACE=${TRACE:-runs/D/bodies}
start() {
  docker rm -f coli llq4 >/dev/null 2>&1
  case $1 in
    A) CTX=131072 ./serve-coli.sh q4 ;;
    B) CTX=131072 ./serve-coli.sh iq3 ;;
    C) CTX=131072 NGL=' ' ./serve-llama.sh q4 --spec-type draft-mtp --spec-draft-n-max 3 ;;
    D) CTX=131072 ./serve-llama.sh iq3 --spec-type draft-mtp --spec-draft-n-max 2 ;;
  esac
}
U=http://127.0.0.1:8080/v1/chat/completions
for S in "$@"; do
  mkdir -p runs/$S
  start $S > runs/$S/engine-start-128k.log 2>&1 || { echo "$S engine failed"; continue; }
  nvidia-smi --query-gpu=memory.used --format=csv,noheader > runs/$S/vram-128k.txt
  /usr/bin/python3 sweep.py $U runs/$S/sweep.jsonl 4000 32000 128000 --repeat 2 > runs/$S/sweep.log 2>&1
  /usr/bin/python3 replay.py $U $TRACE runs/$S/replay.jsonl --max-tokens 512 > runs/$S/replay.log 2>&1
  /usr/bin/python3 correctness.py run http://127.0.0.1:8080/v1/completions runs/$S/greedy.json > runs/$S/greedy.log 2>&1
  docker logs $( [ $S = A -o $S = B ] && echo coli || echo llq4 ) > runs/$S/engine-128k.log 2>&1
done
docker rm -f coli llq4 >/dev/null 2>&1
