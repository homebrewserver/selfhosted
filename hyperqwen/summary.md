# HyperQwen vs stock vLLM 0.33.0, Qwen3.8-27B on one RTX 3090

Scripts and raw results for the homebrewserver.club article "HyperQwen vs vLLM: Qwen3.8-27B on one RTX 3090" (22 November 2026).

- **Hardware:** RTX 3090 24 GB at the default 350 W limit, Ryzen 9 5900X, Fedora 44, Docker. The desktop held about 0.5-0.7 GiB of the GPU.
- **HyperQwen:** https://github.com/syv-ai/HyperQwen at commit `3d6c954`, image `ghcr.io/syv-ai/hyperqwen:sha-3d6c954` (vLLM 0.33.0). Clone it into `repo/` next to these scripts.
- **Stock vLLM:** `vllm/vllm-openai:v0.33.0` with `cyankiwi/Qwen3.8-27B-AWQ-INT4`, `--max-model-len 8192 --gpu-memory-utilization 0.93 --max-num-seqs 32 --max-cudagraph-capture-size 32` (32k for the 24k quote test), the settings of `../qwen38-four-engines`.

## Files

| File | What it is |
|---|---|
| `setup.sh`, `prepare.sh` | pull the image, run HyperQwen's one-time model preparation (the first `prepare` exited 137 and was resumed with `prepare.sh`) |
| `env.base` | the repo's `.env.example` with `MODELS_DIR` set; `start-hq.sh` copies it to `repo/.env` and appends the overrides |
| `start-hq.sh`, `start-vllm.sh` | start one server, log time to ready, cache size and GPU memory to `setup-log.md` |
| `run-hq.sh`, `run-vllm.sh` | the request matrix per setup, HyperQwen's own benchmark (`own`) and GSM8K (`gsm`), see `common.sh` |
| `bench.py` | the client: same prompts and timing as `../qwen38-four-engines/bench.py`, plus the quote, code-edit and 24k-quote prompts and the 40-character copy check |
| `long-context.txt`, `doc-24k.txt`, `code-source.py` | prompt sources |
| `results.jsonl` | one line per test: medians plus every round |
| `results-crashed-batch-094.jsonl` | batch mode at its default `GPU_UTIL=0.94` before it ran out of memory |
| `setup-log.md` | start-up times, cache sizes, GPU memory, failures and the setting changes |
| `own-*.log`, `gsm-*.log`, `server-*.log` | `vllm bench serve` output, GSM8K output, HyperQwen server logs |

## Setting changes from the defaults

- Batch mode: `GPU_UTIL=0.92` (0.94 ran out of GPU memory on the first 4,121-token prompt).
- Single-user with `DFLASH_TOKENS=15`: `KV_MEM=4800000000 MAX_LEN=45056` (the default 5.26 GB cache ran out of GPU memory after the first test; `GPU_UTIL` is ignored in single-user mode).
- Single-user mode: none.

Five stock vLLM results in the article (one long request; 4, 8 and 16 at once; 8 long at once) come from `../qwen38-four-engines/results.jsonl`.

## Follow-up, 3 December 2026: long agent prompts and the prefix cache

One request at a time with an agent-style prompt: a system prompt, 10 tool definitions and files from the HyperQwen repo, then a question, at about 16,000 and 31,000 tokens. Each round sends three requests back to back: **cold** (a new session id at the start, so nothing is cached), **repeat** (the same request again) and **turn2** (the same prefix plus the cold answer and a second question). Three rounds, medians. The answers are new prose, not copies of the prompt.

| File | What it is |
|---|---|
| `prefix_bench.py` | the client for this test; `--dry` prints the prompt size |
| `run-prefix.sh` | runs it on stock vLLM and the three HyperQwen modes |
| `results-prefix.jsonl` | one line per setup and size: medians plus every request (time to first token, decode speed, prompt and cached tokens) |
| `server-hq-*-p.log`, `server-hq-batch-p-after-run.log` | HyperQwen server logs for this run |
| `results-prefix-excluded-toolcall-*.jsonl` | two earlier attempts without the assistant prefill: the model answered with a tool call (about 30-80 tokens), so their decode speeds are not used |

Changes for this run:

- Every reply starts with the same assistant text, `From the files I've already read:`, sent with `continue_final_message` (a vLLM option), because with tool definitions in the system prompt the model otherwise called a tool. Timing counts every streamed chunk.
- The desktop held about 1.0 GiB of the GPU (0.5-0.7 GiB on 22 November). Batch mode at `GPU_UTIL=0.92` failed on the first 16k prompt (HTTP 500; its log was not kept), so it ran at `GPU_UTIL=0.90`, with a cache of 188,071 tokens.
- Stock vLLM ran at `--max-model-len 32768` with `--enable-prompt-tokens-details`; 34,816 did not fit (see `setup-log.md`), so the long prompt is 31k tokens, leaving room for the second turn and a 512-token answer.
