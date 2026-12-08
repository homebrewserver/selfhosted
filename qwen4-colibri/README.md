# Qwen4-35B-A3B on one RTX 3090: colibri vs llama.cpp, IQ3_XXS vs UD-Q4_K_XL

Scripts and raw results for the homebrewserver.club article "Qwen4-35B-A3B on an RTX 3090:
168.6 tok/s in agent tasks, colibri vs llama.cpp" (7 and 8 December 2026).

- **Hardware:** RTX 3090 24 GB, Ryzen 9 5900X, 64 GB RAM, Fedora 44, Docker. The desktop held about 1.1 GiB of the GPU.
- **llama.cpp:** `ghcr.io/ggml-org/llama.cpp:server-cuda-b13043` (build 13043, digest `sha256:6bbf1bd33f7f5e12bbeb6d6f08c1df30367bb03727521bc222e286ee083eb5e3`).
- **colibri:** https://github.com/JustVugg/colibri at commit `34321d36d7576fc1671522c0258d079704bef235` (v2.4.0, `dev` branch), built with `docker/Dockerfile.colibri` (clone it into `colibri/` next to the Dockerfile's build context first). Tagged `colibri:34321d3-cuda`.
- **Agent:** opencode 1.19.6, run by Harbor 0.28 on 12 Terminal-Bench 2.0 tasks (`tasks.txt`; the task folders are from the terminal-bench-2 repository at commit `69671fbaac6d`, copied into `tb2-subset/`, not included).

## Models

Files under `~/models/qwen4/` (mounted at `/m` in the containers). Both carry the MTP layer released on 7 December 2026.

| File | Source | Size | SHA-256 |
|---|---|---|---|
| `ista/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf` | `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF` | 15,537,914,144 | `6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033` |
| `ista/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf` | symlink to `ngram/Qwen4-35B-A3B-ngram-BF16.gguf` from the same repo | 40,960,917,696 | `7acac59cc1bc60d702b85cb99bee81f9912a011b91e6051f836af5d45f70ad49` |
| `unsloth/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` | `unsloth/Qwen4-35B-A3B-GGUF` | 24,719,106,144 | `df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6` |
| `unsloth/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` | `unsloth/Qwen4-35B-A3B-GGUF` | 11,520,258,240 | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` |

`download.sh` fetches them. A first file downloaded before 7 December can be brought up to date with
`update_mtp.py REPO PATH_IN_REPO LOCAL_FILE`: it downloads only the MTP layer's byte range (0.49 GB for
IQ3_XXS, 0.59 GB for UD-Q4_K_XL) after checking that the header matches, and compares the whole file's
SHA-256 with the Hub's afterwards.

colibri reads them after `coli import <first file> --out /m/coli/iq3` (or `q4`), which links the files.

## The four setups

| Setup | Engine | File | Start |
|---|---|---|---|
| A | colibri | UD-Q4_K_XL | `./serve-coli.sh q4` |
| B | colibri | IQ3_XXS | `./serve-coli.sh iq3` |
| C | llama.cpp | UD-Q4_K_XL | `NGL=' ' ./serve-llama.sh q4 --spec-type draft-mtp --spec-draft-n-max 3` (no `-ngl`, so `--fit` places the model) |
| D | llama.cpp | IQ3_XXS | `./serve-llama.sh iq3 --spec-type draft-mtp --spec-draft-n-max 2` |

Context 65,536 for the agent runs, 131,072 (`CTX=131072`) for the sweep and the replay.
colibri listens on 127.0.0.1 only; the proxy is what the task containers reach.

## Files

| File | What it is |
|---|---|
| `run-setup.sh A\|B\|C\|D` | start the engine, the logging proxy (port 8800) and a memory sampler, run Harbor with opencode on the 12 tasks, save the logs |
| `run-all.sh` | run several setups in a row (run as `./run-all.sh D C B A`) |
| `after.sh`, `rerun-setup.sh` | after the runs: rerun tasks whose agent install timed out (`AgentSetupTimeoutError`) with a 3× setup time limit, then `phase2b.sh` |
| `phase2b.sh` | per setup at 131,072 context: `sweep.py`, `replay.py` of setup D's recorded requests, `correctness.py` |
| `proxy.py` | streaming proxy between opencode and the engine; logs tokens, time to first token and writing time per request, and saves request bodies |
| `opencode-local.json` | opencode provider config; replace `HOST_IP` with the address the task containers can reach |
| `stream_bench.py` | one streamed request, timed from the client |
| `sweep.py` | cold prompts of about 3.9k, 28.8k and 120.4k tokens (colibri's own C source), 256 tokens out |
| `replay.py` | replays recorded requests in order at temperature 0, up to 512 tokens out |
| `samplecheck.py` | the first 30 recorded requests with the engine's default sampling or at temperature 0 |
| `correctness.py` | 20 prompts at temperature 0 through `/v1/completions`; colibri returns no logprobs for Qwen4, so the comparison falls back to words |
| `short.sh`, `short-prompt.json` | 55-token prompt, 600 tokens out, with and without MTP |
| `analyze.py`, `summarize.py` | every figure in the article, from `runs/` (`python3 summarize.py` reproduces `summary.txt`) |
| `export_trials.py` | one line per task from Harbor's `jobs/` folder to `runs/trials.jsonl`, without local paths |

## Results

`summary.txt` has every number the article uses. Raw data in `runs/<setup>/`:

- `requests.jsonl` (and `retry/requests.jsonl`): one line per request the agent sent; `trials.jsonl`: pass or fail per task
- `mem.csv`: GPU memory, server container memory and host memory every 10 s; `vram-128k.txt`: GPU memory at 131,072 context
- `sweep.jsonl`, `replay.jsonl`, `greedy.json`, `samplecheck/*.jsonl`, `../short.jsonl`
- `engine*.log`, `harbor.log`; `C/load-verbose.log` shows llama.cpp's `--fit` decisions
- `D/bodies/`: the 145 request bodies setup D sent, the input of the replay

## Before the MTP update

On 7 December, before the files were updated, colibri wrote 140.9 / 145.5 / 143.4 tok/s with IQ3_XXS
and 125.1 / 134.9 / 133.8 with UD-Q4_K_XL on `short-prompt.json` (medians 143.4 and 133.8). Those runs
were printed, not saved to a file. A first llama.cpp IQ3_XXS agent run with the old MTP layer was
stopped and is not included.
