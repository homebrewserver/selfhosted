#!/usr/bin/env bash
# LibrePhotos full-library scan: timed, with concurrent RAM/CPU sampler + log tail.
set -u
BENCH=./results
RAM="$BENCH/librephotos-scan-ram.log"
IDXLOG=./logs/librephotos-scan.log
: > "$RAM"; : > "$IDXLOG"

# RAM/CPU sampler every 2s for up to ~40 min
(
  for i in $(seq 1 1200); do
    line=$(docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.MemPerc}} {{.CPUPerc}}' librephotos-backend 2>/dev/null)
    [ -n "$line" ] && echo "$(date -u +%H:%M:%S) $line" >> "$RAM"
    sleep 2
  done
) &
SAMPLER=$!

T0=$(date +%s)
echo "SCAN_START $(date -u +%Y-%m-%dT%H:%M:%SZ) epoch=$T0" | tee -a "$IDXLOG"
docker exec librephotos-backend python manage.py scan -f -v 2 2>&1 | tee -a "$IDXLOG"
RC=${PIPESTATUS[0]}
T1=$(date +%s)
echo "SCAN_CMD_END $(date -u +%Y-%m-%dT%H:%M:%SZ) epoch=$T1 rc=$RC cmd_wall_s=$((T1-T0))" | tee -a "$IDXLOG"

# keep sampler running a bit longer to catch post-scan background processing, then stop
sleep 5
kill $SAMPLER 2>/dev/null
echo "SAMPLER_STOPPED cmd_wall_s=$((T1-T0))" | tee -a "$IDXLOG"