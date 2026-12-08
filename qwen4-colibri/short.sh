#!/bin/bash
# One short request (short-prompt.json: 55-token prompt, up to 600 tokens out, temperature 0),
# three times per setup, with and without MTP. Results in runs/short.jsonl.
cd "$(dirname "$0")"
U=http://127.0.0.1:8080/v1/chat/completions
O=runs/short.jsonl
b() { /usr/bin/python3 stream_bench.py $U short-prompt.json --repeat 3 --label "$1" >> $O; }
docker rm -f coli llq4 >/dev/null 2>&1
./serve-llama.sh iq3 >/dev/null 2>&1 && b llama-iq3-nomtp
./serve-llama.sh iq3 --spec-type draft-mtp --spec-draft-n-max 2 >/dev/null 2>&1 && b llama-iq3-mtp2
./serve-llama.sh iq3 --spec-type draft-mtp --spec-draft-n-max 3 >/dev/null 2>&1 && b llama-iq3-mtp3
NGL=' ' ./serve-llama.sh q4 >/dev/null 2>&1 && b llama-q4-nomtp
NGL=' ' ./serve-llama.sh q4 --spec-type draft-mtp --spec-draft-n-max 2 >/dev/null 2>&1 && b llama-q4-mtp2
NGL=' ' ./serve-llama.sh q4 --spec-type draft-mtp --spec-draft-n-max 3 >/dev/null 2>&1 && b llama-q4-mtp3
docker rm -f llq4 >/dev/null 2>&1
./serve-coli.sh iq3 >/dev/null 2>&1 && b coli-iq3
./serve-coli.sh q4 >/dev/null 2>&1 && b coli-q4
docker rm -f coli llq4 >/dev/null 2>&1
