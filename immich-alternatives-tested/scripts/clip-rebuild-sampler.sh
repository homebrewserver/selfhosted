#!/usr/bin/env bash
# Samples the CLIP (smartSearch) rebuild: smart_search row count + container RAM.
# Stops when the row count is stable for 4 consecutive samples (20s) or a 30-min cap.
set -u
LOG="$HOME/Code/immich/research/bench/immich-clip-rebuild.log"
T0=$(date +%s)
CAP=1800
i=0
last=-1
stable=0
while true; do
  i=$((i+1))
  NOW=$(date -Is)
  ROWS=$(docker exec immich_postgres psql -U postgres -d immich -t -A -c 'select count(*) from smart_search;' 2>/dev/null | tr -dc '0-9')
  ROWS=${ROWS:-0}
  echo "[$NOW] smart_search_rows=$ROWS" >> "$LOG"
  docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.MemPerc}} {{.CPUPerc}}' immich_machine_learning immich_server >> "$LOG" 2>/dev/null
  awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{printf "[%s] host_mem_used_mb %.0f host_mem_avail_mb %.0f\n", strftime("%Y-%m-%dT%H:%M:%S"), (t-a)/1024, a/1024}' /proc/meminfo >> "$LOG"
  if [ "$ROWS" = "$last" ]; then stable=$((stable+1)); else stable=0; fi
  last=$ROWS
  if [ "$stable" -ge 4 ] && [ "$i" -gt 4 ]; then
    echo "[$NOW] CLIP REBUILD STABLE at $ROWS rows — done in $(( $(date +%s) - T0 ))s" >> "$LOG"
    break
  fi
  if [ $(( $(date +%s) - T0 )) -gt $CAP ]; then
    echo "[$NOW] CLIP REBUILD CAP reached ($CAP s) at $ROWS rows" >> "$LOG"
    break
  fi
  sleep 5
done