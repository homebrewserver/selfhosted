#!/usr/bin/env python3
"""Replay recorded agent requests, in their original order, on the engine at URL. Every
setup gets exactly the same inputs, so time to first token (prefill, with whatever prefix
cache the engine keeps) and decode speed can be compared request by request.
Sampling is set to greedy and the output capped, so the decode part is the same length
budget everywhere; the inputs are the recorded ones, unchanged.

usage: replay.py URL BODIES_DIR OUT.jsonl [--max-tokens 512] [--first N]
"""
import glob, gzip, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_bench import run

if __name__ == "__main__":
    url, bdir, out = sys.argv[1:4]
    mt = int(sys.argv[sys.argv.index("--max-tokens") + 1]) if "--max-tokens" in sys.argv else 512
    first = int(sys.argv[sys.argv.index("--first") + 1]) if "--first" in sys.argv else None
    files = sorted(glob.glob(os.path.join(bdir, "*.json.gz")))[:first]
    for f in files:
        b = json.load(gzip.open(f, "rt"))
        b["model"] = "qwen4"
        b["max_tokens"] = mt
        b.pop("max_completion_tokens", None)
        b["temperature"] = 0
        b.pop("top_p", None)
        r = run(url, b)
        r.update(file=os.path.basename(f), n_messages=len(b.get("messages", [])), n_tools=len(b.get("tools") or []))
        r.pop("text_head", None)
        print(json.dumps(r)[:200], flush=True)
        with open(out, "a") as fo:
            fo.write(json.dumps(r) + "\n")
