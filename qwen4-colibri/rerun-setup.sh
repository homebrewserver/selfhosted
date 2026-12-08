#!/bin/bash
# usage: run-setup.sh A|B|C|D   -- start the engine, the logging proxy and a memory sampler,
# run opencode on the 12 Terminal-Bench 2.0 tasks through Harbor, then stop everything.
set -u
cd "$(dirname "$0")"
S=$1
case $S in
  A) START="./serve-coli.sh q4";  ENG=coli ;;
  B) START="./serve-coli.sh iq3"; ENG=coli ;;
  C) START="env NGL=' ' ./serve-llama.sh q4 --spec-type draft-mtp --spec-draft-n-max 3";  ENG=llq4 ;;
  D) START="./serve-llama.sh iq3 --spec-type draft-mtp --spec-draft-n-max 2"; ENG=llq4 ;;
esac
R=runs/$S/retry; mkdir -p $R; [ -s $R/tasks.txt ] || exit 0
docker rm -f coli llq4 >/dev/null 2>&1
pkill -f "[p]roxy.py --listen" ; sleep 2
eval $START > $R/engine-start.log 2>&1 || { echo "engine failed"; exit 1; }
docker logs $ENG > $R/engine-load.log 2>&1
nohup /usr/bin/python3 proxy.py --listen 0.0.0.0:8800 --upstream http://127.0.0.1:8080 \
  --log $R/requests.jsonl --bodies $R/bodies > $R/proxy.log 2>&1 &
PX=$!
( echo "t,vram_mib,engine_mem,host_used_mib"
  while kill -0 $PX 2>/dev/null; do
    echo "$(date +%s),$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits),$(docker stats --no-stream --format '{{.MemUsage}}' $ENG 2>/dev/null | cut -d/ -f1 | tr -d ' '),$(free -m | awk '/Mem:/{print $3}')"
    sleep 10
  done ) > $R/mem.csv &
OC=$(/usr/bin/python3 -c "import json;d=json.load(open('opencode-local.json'));d.pop('\$schema');print(json.dumps(d,separators=(',',':')))")
INC=""; for t in $(cat $R/tasks.txt); do INC="$INC -i $t"; done
harbor run -p tb2-subset $INC -a opencode -m local/qwen4 --ak version=1.19.6 --ak "opencode_config=$OC" \
  -n 1 -o jobs --job-name setup-$S-retry --agent-setup-timeout-multiplier 3 -y > $R/harbor.log 2>&1
echo "harbor exit $?" >> $R/harbor.log
docker logs $ENG > $R/engine.log 2>&1
kill $PX; docker rm -f $ENG >/dev/null 2>&1
