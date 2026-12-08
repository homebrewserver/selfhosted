#!/usr/bin/env python3
"""Sampling check: replay the first 30 recorded agent requests, up to 512 tokens out, either
with the engine's default sampling (no temperature sent, as opencode does) or at temperature 0.

usage: samplecheck.py URL BODIES_DIR OUT.jsonl default|greedy
"""
import glob, gzip, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_bench import run
url, bdir, out, mode = sys.argv[1:5]
for f in sorted(glob.glob(os.path.join(bdir, "*.json.gz")))[:30]:
    b = json.load(gzip.open(f, "rt")); b["model"] = "qwen4"; b["max_tokens"] = 512
    b.pop("max_completion_tokens", None)
    if mode == "greedy": b["temperature"] = 0; b.pop("top_p", None)
    r = run(url, b); r.pop("text_head", None); r.update(file=os.path.basename(f), mode=mode)
    open(out, "a").write(json.dumps(r) + "\n")
