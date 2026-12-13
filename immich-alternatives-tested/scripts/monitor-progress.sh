#!/usr/bin/env bash
# Log LibrePhotos processing-status + photo count every 20s until stages drain.
set -u
PASS=$(grep admin_password ./credentials.txt | cut -d' ' -f2)
OUT=./results/librephotos-progress.log
: > "$OUT"
for i in $(seq 1 90); do
  ts=$(date -u +%H:%M:%S)
  st=$(curl -s -u "admin:$PASS" --max-time 8 http://localhost:3001/api/library/processing-status/ 2>/dev/null)
  echo "$ts $st" >> "$OUT"
  # parse: total remaining + photo_count
  echo "$st" | python3 -c "
import sys,json
try:
    d=json.load(sys.stdin)
    tot=sum(s['remaining'] for s in d.get('stages',[]))
    running=[s['key'] for s in d.get('stages',[]) if s.get('running_job')]
    print('$ts photo_count=%s total_remaining=%d running=%s' % (d.get('photo_count'), tot, ','.join(running) or 'none'))
except Exception as e:
    print('$ts PARSE_ERR', e)
" >> "$OUT" 2>&1
  sleep 20
done
echo "MONITOR_DONE" >> "$OUT"