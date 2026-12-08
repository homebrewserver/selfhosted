#!/usr/bin/env python3
"""Export one line per task and setup from Harbor's jobs/ folder to runs/trials.jsonl
(reward, error type, agent time and token counts), without Harbor's local paths."""
import glob, json, os
HERE = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(HERE, "runs", "trials.jsonl")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as f:
    for s in "ABCD":
        for job in (f"setup-{s}", f"setup-{s}-retry"):
            for p in sorted(glob.glob(os.path.join(HERE, "jobs", job, "*", "result.json"))):
                r = json.load(open(p))
                ae = r.get("agent_execution") or {}
                f.write(json.dumps({
                    "setup": s, "job": job, "task_name": r["task_name"],
                    "reward": ((r.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
                    "exception_type": (r.get("exception_info") or {}).get("exception_type", ""),
                    "agent_started_at": ae.get("started_at"), "agent_finished_at": ae.get("finished_at"),
                    "n_input_tokens": (r.get("agent_result") or {}).get("n_input_tokens"),
                    "n_output_tokens": (r.get("agent_result") or {}).get("n_output_tokens"),
                    "agent": r.get("agent_info"),
                }) + "\n")
print("wrote", out)
