#!/usr/bin/env python3
"""Send one chat request with streaming and time it from the client side, the same way
for every engine: time to first token (any content, reasoning or tool-call delta) and
decode speed = (output tokens - 1) / (time of last delta - time of first delta).

usage: stream_bench.py URL BODY.json [--repeat N] [--label X] [--max-tokens N]
"""
import argparse, http.client, json, sys, time, urllib.parse


def run(url, body):
    u = urllib.parse.urlparse(url)
    body = dict(body)
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    raw = json.dumps(body).encode()
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=7200)
    t0 = time.time()
    c.request("POST", u.path, body=raw, headers={"Content-Type": "application/json"})
    r = c.getresponse()
    if r.status != 200:
        return {"error": r.status, "body": r.read()[:500].decode("utf-8", "replace")}
    t_first = t_last = None
    usage = timings = None
    text = []
    buf = b""
    while True:
        chunk = r.read1(65536)
        if not chunk:
            break
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = line.strip()
            if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                continue
            try:
                j = json.loads(line[5:])
            except Exception:
                continue
            usage = j.get("usage") or usage
            timings = j.get("timings") or timings
            for ch in j.get("choices") or []:
                d = ch.get("delta") or {}
                piece = (d.get("content") or "") + (d.get("reasoning_content") or d.get("reasoning") or "")
                if d.get("tool_calls"):
                    piece += json.dumps(d["tool_calls"])
                if piece:
                    now = time.time()
                    t_first = t_first or now
                    t_last = now
                    text.append(piece)
    t_end = time.time()
    out = {"total_s": t_end - t0, "usage": usage}
    if t_first:
        out["ttft_s"] = t_first - t0
        n = (usage or {}).get("completion_tokens") or 0
        if t_last > t_first and n > 1:
            out["decode_tps"] = (n - 1) / (t_last - t_first)
    if timings:
        out["engine_timings"] = {k: timings.get(k) for k in ("prompt_n", "prompt_per_second", "predicted_n", "predicted_per_second", "cache_n")}
    out["text_head"] = "".join(text)[:120]
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("body")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--label", default="")
    p.add_argument("--max-tokens", type=int)
    a = p.parse_args()
    body = json.load(open(a.body))
    if a.max_tokens:
        body["max_tokens"] = a.max_tokens
    for i in range(a.repeat):
        r = run(a.url, body)
        r["label"], r["run"] = a.label, i + 1
        print(json.dumps(r), flush=True)
