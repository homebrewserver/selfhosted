# Fine-tuning Qwen3.5-4B with LoRA on an RTX 3090 (ABCD next-action task)

A notebook that fine-tunes `unsloth/Qwen3.5-4B` with LoRA to predict a
customer-support agent's next action, and scores the base model (zero-shot and
few-shot) and the fine-tuned model on the same 500 test examples.

The notebook is exactly as it was run, with its outputs removed. The prediction
files and `results.csv` are the outputs of that run.

## Task

Data: [ABCD](https://github.com/asappresearch/abcd) (Action-Based Conversations
Dataset, MIT licence), downloaded by the notebook. Every action turn in a
conversation becomes one example:

- input: the conversation so far, as `Agent:` / `Customer:` / `Action:` lines
- output: JSON with the customer's intent (55 labels), the agent's next action
  (30 labels) and the action's values, e.g.
  `{"intent": "return_size", "action": "validate-purchase", "values": ["cminh730", "cminh730@email.com", "3348917502"]}`

The system prompt lists the allowed intents with their usual action order (from
ABCD's `kb.json`) and the actions with their slots (from `ontology.json`).

Samples (seed 42): 4,000 of the 29,190 train examples, 200 of the dev examples
(dev loss only) and 500 of the 3,608 test examples. Set `N_TRAIN = None` and
`N_TEST = None` in the notebook to use all of them.

## Results (500 test examples, greedy decoding)

| Run | Valid JSON | Intent | Action | Values | All three correct |
|---|---|---|---|---|---|
| Base, zero-shot | 83.0% | 47.4% | 34.8% | 28.8% | 9.6% |
| Base, few-shot (4 examples) | 100.0% | 57.0% | 53.6% | 51.0% | 23.6% |
| Fine-tuned, LoRA r=16, 4,000 examples | 100.0% | 90.2% | 87.2% | 80.2% | 70.6% |

- Training: 1 epoch, 250 steps, 33.8 minutes, peak GPU memory 13.0 GB
  (`torch.cuda.max_memory_reserved`).
- Trainable parameters: 30.5M of 4.57B (0.67%). Adapter on disk: 142 MB.
- Zero-shot scoring of the 500 examples took 233 s (batches of 8).
- `loss-curve.png` is the training and dev loss plot from the run.

Files:

| File | What it is |
|---|---|
| `finetune_qwen35_abcd.ipynb` | The notebook, outputs removed |
| `test_set.json` | The 500 test examples |
| `pred_zero_shot.jsonl`, `pred_few_shot.jsonl`, `pred_finetuned.jsonl` | Raw model output and per-field scores for each test example |
| `results.csv` | The results table above |
| `loss-curve.png` | Training and dev loss |

## Setup

- GPU: NVIDIA RTX 3090 24 GB, driver 620.73.04; CPU: AMD Ryzen 9 5900X; 64 GB RAM
- OS: Fedora 44, Python 3.14
- PyTorch 2.14.1+cu130 (already in the environment), then
  `pip install unsloth unsloth_zoo trl peft datasets bitsandbytes ipykernel jupyterlab`,
  which installed unsloth 2026.12.5, unsloth-zoo 2026.12.4, transformers 5.17.0,
  trl 1.15.0, peft 0.22.0 and bitsandbytes 0.50.2
- Triton builds a small C module on first use and needs the Python headers:
  `sudo dnf install python3-devel` on Fedora (`python3-dev` on Debian and Ubuntu).
  Without them the first run stopped with a missing `Python.h` error.

Unsloth loaded the model in bf16 and, on the RTX 3090, ran the frozen base
weights in int8 during LoRA training (its log: "LoRA's frozen 16-bit base runs
in int8"). `UNSLOTH_LORA_BASE_INT8=0` keeps bf16.
