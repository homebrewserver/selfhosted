#!/usr/bin/env bash
# Drain sampler: 5 s samples of docker stats + host mem + Immich job queues,
# until every job queue is empty (waiting=0, active=0) or 40 min cap.
# Logs to research/bench/immich-index-sampler.log. Post-process for:
#  - peak RAM while indexing (category 3)
#  - per-job-type completion times (thumbnail/metadata/facialRecognition/smartSearch)
set -u
LOG=./results/immich-index-sampler.log
CREDS=./credentials.txt
EMAIL=$(sed -n 's/^email: //p' "$CREDS")
PASS=$(sed -n 's/^password: //p' "$CREDS")
TOKEN=$(curl -s -X POST http://localhost:2283/api/auth/login -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["accessToken"])')

echo "[$(date -Is)] INDEX SAMPLER START (cap 40 min, 5 s interval)" >> "$LOG"
for i in $(seq 1 480); do
  {
    echo "[$(date -Is)]"
    docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.MemPerc}} {{.CPUPerc}}' \
      immich_server immich_machine_learning immich_postgres immich_redis 2>/dev/null
    free -m | awk '/^Mem:/ {print "host_mem_used_mb "$3" host_mem_avail_mb "$7}'
    curl -s --max-time 5 http://localhost:2283/api/jobs -H "Authorization: Bearer $TOKEN" \
      | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    parts = []
    busy = False
    for k, v in d.items():
        c = v.get("jobCounts", {})
        w, a, comp, f = c.get("waiting", 0), c.get("active", 0), c.get("completed", 0), c.get("failed", 0)
        parts.append(f"{k}:{w}w/{a}a/{comp}c/{f}f")
        if w or a:
            busy = True
    print("JOBS " + " ".join(parts))
    print("QUEUES_BUSY" if busy else "QUEUES_IDLE")
except Exception as e:
    print("JOBS_ERROR", e)
'
  } >> "$LOG"
  if tail -2 "$LOG" | grep -q QUEUES_IDLE; then
    echo "[$(date -Is)] ALL QUEUES IDLE — indexing drained" >> "$LOG"
    break
  fi
  sleep 5
done
echo "[$(date -Is)] INDEX SAMPLER STOPPED (iteration $i)" >> "$LOG"