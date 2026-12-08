#!/usr/bin/env python3
"""Context sweep: a prompt of about N tokens (real source code, a fresh random line at the
start so no cache can serve it), 256 tokens out. Prints prefill speed (input tokens / time
to first token, cold) and decode speed at that depth, measured from the client.

usage: sweep.py URL OUT.jsonl 4000 32000 128000 [--repeat 2]
"""
import glob, json, os, random, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_bench import run

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sorted(glob.glob(os.path.join(HERE, "colibri/c/*.c")) + glob.glob(os.path.join(HERE, "colibri/c/*.h")))
CORPUS = "".join(open(f, errors="replace").read() for f in SRC)


def body_for(n_tokens):
    text = CORPUS[: int(n_tokens * 3.3)]
    nonce = f"Session {random.getrandbits(64):016x}.\n"
    return {"model": "qwen4", "temperature": 0, "max_tokens": 256,
            "messages": [{"role": "user", "content": nonce + "Here is some C source code:\n\n" + text +
                          "\n\nDescribe what the code above does, file by file, in detail."}],
            "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "off"}


if __name__ == "__main__":
    url, out = sys.argv[1], sys.argv[2]
    rest = sys.argv[3:]
    repeat = 1
    if "--repeat" in rest:
        k = rest.index("--repeat"); repeat = int(rest[k + 1]); rest = rest[:k] + rest[k + 2:]
    for n in map(int, rest):
        for i in range(repeat):
            r = run(url, body_for(n))
            u = r.get("usage") or {}
            if u.get("prompt_tokens") and r.get("ttft_s"):
                r["prefill_tps"] = u["prompt_tokens"] / r["ttft_s"]
            r.update(target=n, run=i + 1)
            r.pop("text_head", None)
            print(json.dumps(r), flush=True)
            with open(out, "a") as f:
                f.write(json.dumps(r) + "\n")
