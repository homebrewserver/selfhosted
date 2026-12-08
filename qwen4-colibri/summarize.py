#!/usr/bin/env python3
"""Print every figure the article uses, from the raw files under runs/ and jobs/."""
import json, statistics as st, collections, csv
import analyze

def mean(x): return sum(x) / len(x)
print("## Agent runs (12 Terminal-Bench 2.0 tasks, opencode 1.19.6, 64k context)")
for s in "DCBA":
    d = analyze.summary(s); d.pop("per_task"); print(json.dumps(d))
print("\n## Per task: reward, agent seconds")
P = {s: analyze.summary(s)["per_task"] for s in "DCBA"}
for t in sorted(P["D"]):
    print(t, *[(P[s][t][0], P[s][t][2]) for s in "DCBA"])
print("\n## Context sweep (131,072 context, cold, two runs, 256 tokens out): prompt tokens, first token s, prefill tok/s, decode tok/s")
for s in "DCBA":
    R = [json.loads(l) for l in open(f"runs/{s}/sweep.jsonl")]
    for t in (4000, 32000, 128000):
        x = [r for r in R if r["target"] == t]
        print(s, x[0]["usage"]["prompt_tokens"], [round(r["ttft_s"], 2) for r in x], "mean", round(mean([r["ttft_s"] for r in x]), 1),
              [round(r["prefill_tps"]) for r in x], "mean", round(mean([r["prefill_tps"] for r in x])),
              [round(r["decode_tps"], 1) for r in x], "mean", round(mean([r["decode_tps"] for r in x]), 1))
print("\n## Replay of setup D's 145 recorded agent requests (greedy, up to 512 tokens out, 131,072 context)")
for s in "DCBA":
    R = [json.loads(l) for l in open(f"runs/{s}/replay.jsonl")]
    dec = [r["decode_tps"] for r in R if r.get("decode_tps") and r["usage"]["completion_tokens"] >= 64]
    tt = sorted(r["ttft_s"] for r in R)
    print(s, len(R), "input median", st.median(r["usage"]["prompt_tokens"] for r in R), "max", max(r["usage"]["prompt_tokens"] for r in R),
          "output total", sum(r["usage"]["completion_tokens"] for r in R), "decode median", round(st.median(dec), 1),
          "ttft median", round(st.median(tt), 2), "p90", round(tt[int(.9 * len(tt))], 2), "max", round(tt[-1], 1),
          "total s", round(sum(r["total_s"] for r in R)))
print("\n## Short prompt (55 tokens in, 600 out, temperature 0), three runs, median")
d = collections.defaultdict(list)
for l in open("runs/short.jsonl"):
    r = json.loads(l); d[r["label"]].append(r["decode_tps"])
for k, v in d.items():
    print(k, [round(x, 1) for x in v], "median", round(st.median(v), 1))
print("\n## Default sampling vs greedy, first 30 replayed requests twice each, up to 512 tokens out, 64k context")
for s in "DB":
    for m in ("default", "greedy"):
        R = [json.loads(l) for l in open(f"runs/{s}/samplecheck/{m}.jsonl")]
        dec = [r["decode_tps"] for r in R if r.get("decode_tps") and r["usage"]["completion_tokens"] >= 64]
        print(s, m, len(R), "decode median", round(st.median(dec), 1))
print("\n## Memory during the agent runs (median, max), MiB; GPU includes the desktop")
def g(x):
    for u, m in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("B", 1 / 1048576)):
        if x.endswith(u): return float(x[:-len(u)]) * m
    return float(x)
for s in "DCBA":
    r = list(csv.DictReader(open(f"runs/{s}/mem.csv")))
    print(s, {c: (round(st.median(g(x[c]) for x in r)), round(max(g(x[c]) for x in r))) for c in ("vram_mib", "engine_mem", "host_used_mib")},
          "GPU at 131,072 context:", open(f"runs/{s}/vram-128k.txt").read().strip())
