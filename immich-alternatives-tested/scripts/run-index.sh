#!/usr/bin/env bash
# PhotoPrism full-library index: timed, with concurrent RAM/CPU sampler.
set -u
BENCH=./results
RAM="$BENCH/photoprism-index-ram.log"
IDXLOG=./logs/photoprism-index.log
: > "$RAM"; : > "$IDXLOG"

# RAM/CPU sampler every 2s for up to ~30 min
(
  for i in $(seq 1 900); do
    line=$(docker stats --no-stream --format '{{.MemUsage}}|{{.MemPerc}}|{{.CPUPerc}}' photoprism 2>/dev/null)
    [ -n "$line" ] && echo "$(date -u +%H:%M:%S) $line" >> "$RAM"
    sleep 2
  done
) &
SAMPLER=$!

T0=$(date +%s)
echo "INDEX_START $(date -u +%Y-%m-%dT%H:%M:%SZ) epoch=$T0" | tee -a "$IDXLOG"
docker exec photoprism photoprism index 2>&1 | tee -a "$IDXLOG"
RC=${PIPESTATUS[0]}
T1=$(date +%s)
echo "INDEX_END $(date -u +%Y-%m-%dT%H:%M:%SZ) epoch=$T1 rc=$RC wall_s=$((T1-T0))" | tee -a "$IDXLOG"

kill $SAMPLER 2>/dev/null
echo "SAMPLER_STOPPED" | tee -a "$IDXLOG"