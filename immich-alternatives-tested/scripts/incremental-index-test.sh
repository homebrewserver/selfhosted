#!/usr/bin/env bash
# Incremental-index test: upload the 100 derived fixtures, then poll /api/jobs
# until every queue is idle, recording upload wall time and drain time.
# Output tee'd to research/bench/immich-incremental.log
set -u
LOG="$HOME/Code/immich/research/bench/immich-incremental.log"
CRED="$HOME/Code/immich/research/raw/immich/credentials.txt"
ts() { date -Is; }
PASS=$(grep '^password: ' "$CRED" | cut -d' ' -f2-)
TOKEN=$(curl -s -X POST http://localhost:2283/api/auth/login -H 'Content-Type: application/json' \
  -d "{\"email\":\"bench-admin@immich-test.local\",\"password\":\"$PASS\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["accessToken"])')
# sum of waiting+active+delayed across all queues from /api/jobs
pending() {
  curl -s http://localhost:2283/api/jobs -H "Authorization: Bearer $TOKEN" | python3 -c '
import json,sys
d=json.load(sys.stdin)
tot=0
for q in d.values():
    jc=q.get("jobCounts",{})
    tot+=jc.get("waiting",0)+jc.get("active",0)+jc.get("delayed",0)
print(tot)'
}
{
echo "=== INCREMENTAL INDEX TEST ==="
echo "[$(ts)] PRE-STATE"
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from asset;' | sed 's/^/  assets before: /'
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from smart_search;' | sed 's/^/  smart_search before: /'
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from asset_ocr;' | sed 's/^/  asset_ocr before: /'

echo "[$(ts)] UPLOAD START (100 fixtures, dataset/incremental)"
T_UP=$(date +%s)
python3 "$HOME/Code/immich/runs/immich/upload-library.py" --src "$HOME/Code/immich/dataset/incremental" --all 2>&1 | sed 's/^/  /'
T_UP_END=$(date +%s)
echo "[$(ts)] UPLOAD DONE in $((T_UP_END - T_UP))s"

echo "[$(ts)] DRAIN POLL via /api/jobs (cap 600s, 5s interval)"
T0=$(date +%s)
CAP=600
i=0
while true; do
  i=$((i+1))
  P=$(pending)
  echo "[$(ts)] pending=$P"
  if [ "${P:-1}" = "0" ] && [ "$i" -gt 2 ]; then
    echo "[$(ts)] ALL QUEUES IDLE — drain took $(( $(date +%s) - T0 ))s"
    break
  fi
  if [ $(( $(date +%s) - T0 )) -gt $CAP ]; then
    echo "[$(ts)] DRAIN CAP ($CAP s) reached, pending=$P"
    break
  fi
  sleep 5
done

echo "[$(ts)] POST-STATE"
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from asset;' | sed 's/^/  assets after: /'
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from smart_search;' | sed 's/^/  smart_search after: /'
docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from asset_ocr;' | sed 's/^/  asset_ocr after: /'
docker exec immich_postgres psql -U postgres -d immich -t -A -c "select count(*) from asset_file where type='thumbnail';" | sed 's/^/  thumbnails after: /'
} 2>&1 | tee -a "$LOG"