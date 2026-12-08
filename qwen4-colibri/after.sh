#!/bin/bash
# Runs once run-all.sh has finished: re-run tasks whose agent setup timed out, then phase 2b.
cd "$(dirname "$0")"
while pgrep -f "[r]un-all.sh" >/dev/null; do sleep 60; done
for S in D C B A; do
  mkdir -p runs/$S/retry
  for f in jobs/setup-$S/*/result.json; do
    /usr/bin/python3 -c "import json,sys;r=json.load(open(sys.argv[1]));e=(r.get('exception_info') or {}).get('exception_type','');print(r['task_name']) if e in ('AgentSetupTimeoutError','EnvironmentStartTimeoutError') else None" $f
  done > runs/$S/retry/tasks.txt
  echo "$(date) retry $S: $(cat runs/$S/retry/tasks.txt | tr '\n' ' ')"
  ./rerun-setup.sh $S
done
echo "$(date) phase2b start"
./phase2b.sh D C B A
echo "$(date) phase2b done"
