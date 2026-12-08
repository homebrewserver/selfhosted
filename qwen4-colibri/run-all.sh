#!/bin/bash
cd "$(dirname "$0")"
for s in "$@"; do echo "$(date) start $s"; ./run-setup.sh $s; echo "$(date) done $s"; done
