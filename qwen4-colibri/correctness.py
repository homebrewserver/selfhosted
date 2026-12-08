#!/usr/bin/env python3
"""Greedy output check: send the same 20 pre-rendered prompts to an engine through
/v1/completions (temperature 0, logprobs on so each answer comes back as its token list)
and save the tokens. compare mode lines up two saved runs token by token.

usage: correctness.py run URL OUT.json
       correctness.py compare A.json B.json
"""
import http.client, json, sys, urllib.parse

PROMPTS = [
    "Write a Python function that checks whether a string is a palindrome, ignoring case and spaces.",
    "What is the capital of Australia, and why is it not Sydney?",
    "Explain what a mixture-of-experts language model is in three sentences.",
    "Solve: a train leaves at 14:20 and arrives at 17:05. How long is the trip in minutes?",
    "Translate into French: The server restarts every night at two o'clock.",
    "Write a bash one-liner that counts the lines in every .py file under the current directory.",
    "Return a JSON object with the keys name, version and license for a fictional package called tinydb-lite.",
    "List five differences between TCP and UDP.",
    "Write a SQL query that returns the ten customers with the highest total order value.",
    "What does the Linux command `chmod 640 file.txt` do?",
    "Fix the bug in this code: def avg(xs): return sum(xs) / len(xs) if xs else None; print(avg([]) + 1)",
    "Write a haiku about a home server running at night.",
    "Is 221 a prime number? Show your check.",
    "Summarize the plot of Romeo and Juliet in two sentences.",
    "Write a Dockerfile for a small Flask app that listens on port 5000.",
    "Convert 72 degrees Fahrenheit to Celsius and show the formula.",
    "Write a regular expression that matches an IPv4 address and explain each part.",
    "What is the difference between a process and a thread?",
    "Write a short commit message for a change that adds retry logic to an HTTP client.",
    "Name three ways to reduce the VRAM a local LLM needs.",
]


def render(user):
    # Qwen4 chat format with thinking switched off, written out so both engines read
    # exactly the same text and no chat template can differ between them.
    return f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def post(url, body):
    u = urllib.parse.urlparse(url)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=600)
    c.request("POST", u.path, body=json.dumps(body), headers={"Content-Type": "application/json"})
    r = c.getresponse()
    return r.status, json.loads(r.read())


def tokens_of(resp):
    ch = resp["choices"][0]
    lp = ch.get("logprobs") or {}
    if lp.get("tokens"):
        return lp["tokens"]
    if lp.get("content"):
        return [t["token"] for t in lp["content"]]
    return None


def run(url, out):
    res = []
    for i, p in enumerate(PROMPTS):
        body = {"model": "qwen4", "prompt": render(p), "max_tokens": 200, "temperature": 0,
                "top_k": 1, "logprobs": 1, "seed": 0}
        st, j = post(url, body)
        if st == 400:
            # colibri serves no per-token logprobs for Qwen4: greedy (temperature 0) text only
            for k in ("logprobs", "top_k", "seed"):
                body.pop(k, None)
            st, j = post(url, body)
        toks = tokens_of(j) if st == 200 else None
        res.append({"i": i, "prompt": p, "status": st, "text": j["choices"][0]["text"] if st == 200 else j,
                    "tokens": toks, "usage": j.get("usage") if st == 200 else None})
        print(i, st, len(toks or []), repr((res[-1]["text"] or "")[:60]) if st == 200 else j, flush=True)
    json.dump(res, open(out, "w"), indent=1)


def compare(a, b):
    A, B = json.load(open(a)), json.load(open(b))
    tot_same = tot = full = 0
    for x, y in zip(A, B):
        ta, tb = x["tokens"], y["tokens"]
        if not ta or not tb:  # one engine gave no tokens: line up words instead
            ta, tb = x["text"].split(), y["text"].split()
        n = 0
        while n < min(len(ta), len(tb)) and ta[n] == tb[n]:
            n += 1
        m = min(len(ta), len(tb))
        same_text = x["text"] == y["text"]
        full += same_text
        tot_same += n
        tot += m
        print(f"{x['i']:2d} first diff at unit {n:3d} of {m:3d}  identical={same_text}")
    print(f"identical answers: {full}/{len(A)}; matching units (tokens, or words when one side has no tokens) before the first difference: {tot_same}/{tot} ({100*tot_same/max(tot,1):.1f}%)")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3])
    else:
        compare(sys.argv[2], sys.argv[3])
