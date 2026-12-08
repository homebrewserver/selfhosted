#!/usr/bin/env python3
"""Logging proxy between an agent and an OpenAI-compatible engine.

Forwards every request unchanged (except that streaming chat requests ask for a
usage chunk), streams the answer back, and writes one JSON line per request:
input tokens, cached tokens, output tokens, time to first token, decode speed,
plus the engine's own timings when it sends them (llama.cpp does). The request
bodies are saved too, so the same agent traffic can be replayed on every setup.

usage: proxy.py --listen 0.0.0.0:8800 --upstream http://127.0.0.1:8080 \
                --log runs/A/requests.jsonl --bodies runs/A/bodies
"""
import argparse, gzip, http.client, json, os, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

A = None
LOCK = threading.Lock()
COUNTER = [0]


def log(rec):
    with LOCK:
        with open(A.log, "a") as f:
            f.write(json.dumps(rec) + "\n")


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _upstream(self):
        u = urllib.parse.urlparse(A.upstream)
        return http.client.HTTPConnection(u.hostname, u.port or 80, timeout=3600)

    def do_GET(self):
        c = self._upstream()
        c.request("GET", self.path, headers={"Accept": "application/json"})
        r = c.getresponse()
        data = r.read()
        self.send_response(r.status)
        self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        with LOCK:
            COUNTER[0] += 1
            rid = COUNTER[0]
        rec = {"id": rid, "path": self.path, "t0": time.time()}
        body = None
        try:
            body = json.loads(raw)
        except Exception:
            pass
        stream = bool(body and body.get("stream"))
        if body is not None and stream and "chat/completions" in self.path:
            so = body.setdefault("stream_options", {})
            so["include_usage"] = True
            raw = json.dumps(body).encode()
        if body is not None and A.bodies:
            os.makedirs(A.bodies, exist_ok=True)
            with gzip.open(os.path.join(A.bodies, f"{rid:05d}.json.gz"), "wt") as f:
                json.dump(body, f)
        if body is not None:
            rec["n_messages"] = len(body.get("messages", []))
            rec["n_tools"] = len(body.get("tools", []) or [])
            rec["max_tokens"] = body.get("max_tokens") or body.get("max_completion_tokens")
        c = self._upstream()
        hdrs = {"Content-Type": "application/json", "Content-Length": str(len(raw))}
        if self.headers.get("Authorization"):
            hdrs["Authorization"] = self.headers["Authorization"]
        t_send = time.time()
        try:
            c.request("POST", self.path, body=raw, headers=hdrs)
            r = c.getresponse()
        except Exception as e:
            rec["error"] = repr(e)
            log(rec)
            self.send_error(502)
            return
        self.send_response(r.status)
        ctype = r.getheader("Content-Type", "application/json")
        self.send_header("Content-Type", ctype)
        rec["status"] = r.status
        if not stream or r.status != 200:
            data = r.read()
            t_end = time.time()
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            rec["total_s"] = t_end - t_send
            try:
                j = json.loads(data)
                rec["usage"] = j.get("usage")
                rec["timings"] = j.get("timings")
                ch = (j.get("choices") or [{}])[0]
                rec["finish_reason"] = ch.get("finish_reason")
            except Exception:
                rec["body_head"] = data[:300].decode("utf-8", "replace")
            log(rec)
            return
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        t_first = t_last = None
        n_deltas = 0
        buf = b""
        usage = timings = finish = None
        try:
            while True:
                chunk = r.read1(65536) if hasattr(r, "read1") else r.read(4096)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line.startswith(b"data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == b"[DONE]":
                        continue
                    try:
                        j = json.loads(payload)
                    except Exception:
                        continue
                    if j.get("usage"):
                        usage = j["usage"]
                    if j.get("timings"):
                        timings = j["timings"]
                    for ch in j.get("choices") or []:
                        d = ch.get("delta") or {}
                        if ch.get("finish_reason"):
                            finish = ch["finish_reason"]
                        if d.get("content") or d.get("reasoning_content") or d.get("reasoning") or d.get("tool_calls"):
                            now = time.time()
                            if t_first is None:
                                t_first = now
                            t_last = now
                            n_deltas += 1
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError) as e:
            rec["client_gone"] = repr(e)
        t_end = time.time()
        rec.update(total_s=t_end - t_send, usage=usage, timings=timings, finish_reason=finish, n_deltas=n_deltas)
        if t_first:
            rec["ttft_s"] = t_first - t_send
            rec["gen_s"] = t_last - t_first
        log(rec)


def main():
    global A
    p = argparse.ArgumentParser()
    p.add_argument("--listen", default="0.0.0.0:8800")
    p.add_argument("--upstream", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--bodies", default=None)
    A = p.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(A.log)), exist_ok=True)
    host, port = A.listen.rsplit(":", 1)
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer((host, int(port)), H).serve_forever()


if __name__ == "__main__":
    main()
