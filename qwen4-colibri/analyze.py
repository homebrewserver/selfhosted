#!/usr/bin/env python3
"""Summarise the agent runs per setup: tasks passed, agent time, and per-request speeds
from the proxy logs (input, cached and output tokens; time to first token; decode speed).

usage: analyze.py [A B C D]
"""
import glob, json, os, statistics as st, sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"A": "colibri, UD-Q4_K_XL", "B": "colibri, IQ3_XXS", "C": "llama.cpp, UD-Q4_K_XL", "D": "llama.cpp, IQ3_XXS"}


def secs(a, b):
    f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (f(b) - f(a)).total_seconds()


def trial_rows(s):
    """Harbor's result.json files, or the export of them in runs/trials.jsonl."""
    if os.path.isdir(os.path.join(HERE, "jobs")):
        for job in (f"setup-{s}", f"setup-{s}-retry"):
            for f in sorted(glob.glob(os.path.join(HERE, "jobs", job, "*", "result.json"))):
                r = json.load(open(f))
                ae = r.get("agent_execution") or {}
                yield {"task_name": r["task_name"],
                       "reward": ((r.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
                       "exception_type": (r.get("exception_info") or {}).get("exception_type", ""),
                       "agent_started_at": ae.get("started_at"), "agent_finished_at": ae.get("finished_at"),
                       "n_input_tokens": (r.get("agent_result") or {}).get("n_input_tokens"),
                       "n_output_tokens": (r.get("agent_result") or {}).get("n_output_tokens")}
    else:
        for l in open(os.path.join(HERE, "runs", "trials.jsonl")):
            r = json.loads(l)
            if r["setup"] == s:
                yield r


def trials(s):
    out = {}
    for r in trial_rows(s):  # first attempts, then the retry, which replaces a setup timeout
        exc = r["exception_type"]
        if exc in ("AgentSetupTimeoutError",) and r["task_name"] in out:
            continue
        out[r["task_name"]] = {
            "reward": r["reward"],
            "exc": exc,
            "agent_s": secs(r["agent_started_at"], r["agent_finished_at"]) if r.get("agent_finished_at") else None,
            "in": r["n_input_tokens"],
            "out": r["n_output_tokens"],
        }
    return out


def requests(s):
    rs = []
    for f in (os.path.join(HERE, "runs", s, "requests.jsonl"), os.path.join(HERE, "runs", s, "retry", "requests.jsonl")):
        if os.path.exists(f):
            rs += [json.loads(l) for l in open(f)]
    return [r for r in rs if r.get("status") == 200 and r.get("usage")]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * len(xs)))] if xs else None


def summary(s):
    T = trials(s)
    R = requests(s)
    agent = [r for r in R if (r.get("n_tools") or 0) > 0]  # skip opencode's title requests
    dec = [(r["usage"]["completion_tokens"] - 1) / r["gen_s"] for r in agent
           if r.get("gen_s") and r["usage"]["completion_tokens"] >= 64]
    ptoks = [r["usage"]["prompt_tokens"] for r in agent]
    ttft = [r["ttft_s"] for r in agent if r.get("ttft_s")]
    big_ttft = [r["ttft_s"] for r in agent if r.get("ttft_s") and r["usage"]["prompt_tokens"] >= 20000]
    cached = [((r["usage"].get("prompt_tokens_details") or {}).get("cached_tokens")) for r in agent]
    ran = {k: v for k, v in T.items() if v["exc"] not in ("AgentSetupTimeoutError",)}
    passed = sum(1 for v in ran.values() if v["reward"] == 1.0)
    return {
        "setup": s, "name": NAMES[s],
        "tasks_ran": len(ran), "tasks_passed": passed,
        "agent_time_s_total": round(sum(v["agent_s"] or 0 for v in ran.values())),
        "timeouts": [k for k, v in ran.items() if v["exc"] == "AgentTimeoutError"],
        "requests": len(agent),
        "input_tokens_median": st.median(ptoks) if ptoks else None,
        "input_tokens_max": max(ptoks) if ptoks else None,
        "output_tokens_total": sum(r["usage"]["completion_tokens"] for r in agent),
        "decode_tps_median": round(st.median(dec), 1) if dec else None,
        "decode_tps_p10_p90": (round(pct(dec, 10), 1), round(pct(dec, 90), 1)) if dec else None,
        "ttft_s_median": round(st.median(ttft), 2) if ttft else None,
        "ttft_s_median_over_20k": round(st.median(big_ttft), 2) if big_ttft else None,
        "cached_reported": sum(1 for c in cached if c is not None),
        "per_task": {k: (v["reward"], v["exc"], round(v["agent_s"] or 0)) for k, v in sorted(T.items())},
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or ["A", "B", "C", "D"]:
        if os.path.isdir(os.path.join(HERE, "runs", s)):
            print(json.dumps(summary(s), indent=1))
