#!/usr/bin/env python3
"""Agent-style long prefix, cold vs warm prefix cache, one request at a time (follow-up to the HyperQwen article).

The prefix is what a coding agent sends: a system prompt, tool definitions and project files it has read
(files from the HyperQwen repo at 3d6c954), followed by the user's first message. The answer is new prose,
not a copy of the prompt. Each round sends three requests back to back on one fresh session id:

  cold    system(id + prefix) + user Q1                     new id, so nothing can be reused from the cache
  repeat  the same request again, right after               the whole prompt is in the cache
  turn2   system + user Q1 + assistant (cold answer) + Q2   a real second agent turn: same prefix, new end

Every reply starts with the same assistant text (START, sent with continue_final_message) so the model answers in
prose instead of calling a tool; the timing counts every streamed chunk. Records client-side time to first token, decode speed ((tokens-1)/(last-first chunk)), prompt tokens and the
server's cached prompt tokens (usage.prompt_tokens_details.cached_tokens).
"""
import argparse, json, statistics, subprocess, time, urllib.request, uuid
from tokenizers import Tokenizer

REPO = "repo"
FILES = ["README.md", "docker-compose.yml", "launcher_common.sh", "resolve_config.sh", "batch/start_qwen.sh",
         "docs/docker.md", "docs/install.md", "single-user/start_qwen.sh", "docs/optimizations.md", "docs/long-context.md"]
TOK = Tokenizer.from_file(__import__("os").environ.get("MODELS_DIR", __import__("os").path.expanduser("~/hyperqwen-models")) + "/Qwen3.8-27B-W4A16-AutoRound/tokenizer.json")

SYSTEM_HEAD = """You are a coding agent working in the user's repository on their own machine. You help them run, \
understand and change the project. Work carefully and explain what you find in plain language.

Rules:
- The files you have already read are listed below under "Files read". Answer from them. Call a tool only when the answer needs a file that is not listed there.
- Answer from those files. If they do not say something, say that you do not know instead of guessing.
- Do not change files unless the user asks for a change. When you do change files, explain each change.
- Prefer small, reversible changes. Never delete data, models or caches without asking.
- When the user asks a question, answer it directly first, then give the reasons.
- Keep answers in prose unless the user asks for code. Use short paragraphs.
- If a command could take a long time or download large files, say so before suggesting it.
- Treat the GPU as shared with the user's desktop unless they say otherwise.

Tools (only when a needed file is not under "Files read"; call them with a JSON object in a <tool_call> block; you will get the result in the next message):
"""
TOOLS = [
    {"name": "read_file", "description": "Read a text file from the repository. Returns the file's content with line numbers.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Path relative to the repository root."},
                    "offset": {"type": "integer", "description": "First line to return, counted from 1."},
                    "limit": {"type": "integer", "description": "Most lines to return."}}, "required": ["path"]}},
    {"name": "list_dir", "description": "List the files and folders in a directory of the repository.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "recursive": {"type": "boolean"}}, "required": ["path"]}},
    {"name": "search", "description": "Search the repository for a regular expression. Returns matching lines with file and line number.",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"},
                    "glob": {"type": "string", "description": "Only search files whose path matches this glob."},
                    "max_results": {"type": "integer"}}, "required": ["pattern"]}},
    {"name": "edit_file", "description": "Replace one exact piece of text in a file. The old text must occur exactly once.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
                    "required": ["path", "old_text", "new_text"]}},
    {"name": "write_file", "description": "Create a file or replace its whole content.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
    {"name": "run_command", "description": "Run a shell command in the repository root and return its output. Commands time out after 10 minutes.",
     "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "timeout_s": {"type": "integer"},
                    "background": {"type": "boolean", "description": "Start the command and return at once."}}, "required": ["command"]}},
    {"name": "docker_logs", "description": "Return the last lines of a Docker container's log.",
     "parameters": {"type": "object", "properties": {"container": {"type": "string"}, "lines": {"type": "integer"}}, "required": ["container"]}},
    {"name": "gpu_status", "description": "Return nvidia-smi output: memory used, power, temperature and processes on each GPU.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "http_request", "description": "Send an HTTP request to a local server and return the status and body.",
     "parameters": {"type": "object", "properties": {"method": {"type": "string"}, "url": {"type": "string"}, "body": {"type": "string"},
                    "headers": {"type": "object"}}, "required": ["method", "url"]}},
    {"name": "ask_user", "description": "Ask the user a question when a decision is theirs to make.",
     "parameters": {"type": "object", "properties": {"question": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}}},
                    "required": ["question"]}},
]
NOTOOLS = " You have already read the files you need, so do not call any tools: answer now from the files above."
Q1 = ("I want to run this on my RTX 3090 as the backend for a coding agent, and the same card also drives my desktop. "
      "In plain prose, without code blocks, explain how the single-user setup decides its context length and how many "
      "requests it serves at once, and what I should change so it does not run out of GPU memory." + NOTOOLS)
Q2 = ("Thanks. Now, again in plain prose without code blocks, explain what the batch profile does differently from the "
      "single-user profile, and tell me which one I should pick if three agents send requests at the same time." + NOTOOLS)


START = "From the files I've already read:"  # assistant reply starts here (vLLM continue_final_message)


def ntok(s):
    return len(TOK.encode(s, add_special_tokens=False).ids)


def build_prefix(target):
    """System text with files added in order until it reaches `target` tokens; the last file is cut at a line."""
    head = SYSTEM_HEAD + "\n".join(json.dumps(t) for t in TOOLS) + "\n\nFiles read:\n"
    out, used = head, ntok(head) + ntok(Q1) + 40  # 40: chat template and session id
    for f in FILES:
        block = f"\n<file path=\"{f}\">\n{open(f'{REPO}/{f}').read()}</file>\n"
        n = ntok(block)
        if used + n <= target:
            out += block; used += n; continue
        lines, kept = block.split("\n"), []
        for ln in lines:
            if used + ntok("\n".join(kept + [ln])) > target - 10:
                break
            kept.append(ln)
        out += "\n".join(kept) + "\n[... file continues ...]\n</file>\n"
        break
    return out


def gpu_temp():
    return int(subprocess.check_output(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"]).decode())


def send(a, messages):
    messages = messages + [{"role": "assistant", "content": START}]
    body = {"model": a.model, "messages": messages, "continue_final_message": True, "add_generation_prompt": False, "max_tokens": a.n, "temperature": 0, "seed": 42, "stream": True,
            "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(a.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.perf_counter(); first = last = None; text = []; usage = {}; tool_calls = []
    for line in urllib.request.urlopen(req, timeout=1800):
        line = line.decode().strip()
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        d = json.loads(line[6:])
        ch = d.get("choices") or []
        dl = (ch[0].get("delta") or {}) if ch else {}
        if dl.get("content") or dl.get("tool_calls") or dl.get("reasoning_content") or dl.get("reasoning"):
            now = time.perf_counter(); first = first or now; last = now
        if dl.get("content"):
            text.append(dl["content"])
        if dl.get("tool_calls"):
            tool_calls.append(dl["tool_calls"])
        if d.get("usage"):
            usage = d["usage"]
    gen = usage.get("completion_tokens", 0)
    return {"ttft_s": round(first - t0, 3), "tg_tps": round((gen - 1) / (last - first), 1) if last > first else 0,
            "gen_tokens": gen, "prompt_tokens": usage.get("prompt_tokens"),
            "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "wall_s": round(time.perf_counter() - t0, 2), "tool_call_chunks": len(tool_calls), "text": "".join(text)}


ap = argparse.ArgumentParser()
ap.add_argument("--url", required=True)
ap.add_argument("--model", required=True)
ap.add_argument("--target", type=int, required=True, help="prompt size in tokens for the cold request")
ap.add_argument("-n", type=int, default=512)
ap.add_argument("--rounds", type=int, default=3)
ap.add_argument("--cool", type=int, default=50)
ap.add_argument("--label", required=True)
ap.add_argument("--results", default="results-prefix.jsonl")
ap.add_argument("--dry", action="store_true", help="print token counts and exit")
a = ap.parse_args()
PREFIX = build_prefix(a.target)
if a.dry:
    print(a.target, ntok(PREFIX) + ntok(Q1)); raise SystemExit

sysmsg = lambda sid: {"role": "system", "content": f"Session id {sid}.\n{PREFIX}"}
send(a, [sysmsg(uuid.uuid4().hex), {"role": "user", "content": Q1}])  # warm-up at full length, not recorded
rounds = []
for r in range(a.rounds):
    while gpu_temp() > a.cool:
        time.sleep(2)
    sid = uuid.uuid4().hex
    m1 = [sysmsg(sid), {"role": "user", "content": Q1}]
    cold = send(a, m1)
    repeat = send(a, m1)
    turn2 = send(a, m1 + [{"role": "assistant", "content": START + cold["text"]}, {"role": "user", "content": Q2}])
    rd = {"cold": cold, "repeat": repeat, "turn2": turn2, "same_answer_on_repeat": cold["text"] == repeat["text"]}
    rounds.append(rd)
    print(f"{a.label} round {r+1}: " + " | ".join(
        f"{k} ttft {v['ttft_s']:.2f} s, tg {v['tg_tps']}, prompt {v['prompt_tokens']}, cached {v['cached_tokens']}"
        for k, v in rd.items() if isinstance(v, dict)), flush=True)

summ = {"label": a.label, "target": a.target, "n": a.n, "rounds": a.rounds}
for k in ("cold", "repeat", "turn2"):
    xs = [rd[k] for rd in rounds]
    summ[k] = {"ttft_s_med": round(statistics.median(x["ttft_s"] for x in xs), 2),
               "tg_tps_med": round(statistics.median(x["tg_tps"] for x in xs), 1),
               "prompt_tokens": statistics.median(x["prompt_tokens"] or 0 for x in xs),
               "cached_tokens_med": statistics.median(x["cached_tokens"] or 0 for x in xs),
               "gen_tokens_med": statistics.median(x["gen_tokens"] for x in xs),
               "gen_tokens_min": min(x["gen_tokens"] for x in xs), "tool_call_chunks": sum(x["tool_call_chunks"] for x in xs)}
summ["sample_cold"] = rounds[0]["cold"]["text"][:500]
summ["sample_turn2"] = rounds[0]["turn2"]["text"][:500]
print(json.dumps(summ), flush=True)
summ["data"] = rounds
open(a.results, "a").write(json.dumps(summ) + "\n")
