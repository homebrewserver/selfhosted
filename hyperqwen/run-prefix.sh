#!/bin/bash
# Follow-up to the HyperQwen article: agent-style 16k and 31k prefix, cold / repeat / second turn, one request at a time.
# Same setups as the article; stock vLLM at a 32,768 context (34,816 did not fit on 3 Dec); long prompt 31k so the second turn plus 512 out fits.
cd "$(dirname "$0")"
source ./common.sh
PY=${PY:-python3}   # needs the tokenizers package (pip install tokenizers)
P() { $PY prefix_bench.py --url $URL --model $MOD "$@" | tail -1 | cut -c1-900; echo "  after ${@: -1}: GPU apps [$(gpu_apps)]; GPU total $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)" >> setup-log.md; }
both() { P --target 16000 --label $1-prefix16k; P --target 31000 --label $1-prefix31k; }
echo "=== prefix run start $(date '+%F %T'); power limit $(nvidia-smi --query-gpu=power.limit --format=csv,noheader); desktop GPU $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)" | tee -a setup-log.md
for step in ${STEPS:-vllm batch single-b single-c}; do
  case $step in
    vllm)     URL=http://127.0.0.1:8000; MOD=qwen38-27b
              ./start-vllm.sh vllm "stock vllm 32768 seqs32" --max-model-len 32768 --gpu-memory-utilization 0.93 --max-num-seqs 32 --max-cudagraph-capture-size 32 --enable-prompt-tokens-details \
                && { docker logs bench-vllm 2>&1 | grep -o -E "enable_prefix_caching=[A-Za-z]+|Mamba cache mode[^.]*" | sort -u >> setup-log.md; both vllm; }
              docker rm -f bench-vllm >/dev/null 2>&1 ;;
    batch)    URL=http://127.0.0.1:18020; MOD=qwen3.8-27b; ./start-hq.sh batch hq-batch-p GPU_UTIL=${BATCH_UTIL:-0.92} && both hq-batch; docker logs repo-batch-1 > server-hq-batch-p-after.log 2>&1 ;;
    single-b) URL=http://127.0.0.1:18020; MOD=qwen3.8-27b; ./start-hq.sh single hq-single-b-p && both hq-single-b ;;
    single-c) URL=http://127.0.0.1:18020; MOD=qwen3.8-27b; ./start-hq.sh single hq-single-c-p DFLASH_TOKENS=15 KV_MEM=4800000000 MAX_LEN=45056 && both hq-single-c ;;
  esac
done
(cd repo && docker compose --profile batch --profile single down >/dev/null 2>&1)
echo "=== prefix run done $(date '+%F %T')" | tee -a setup-log.md
