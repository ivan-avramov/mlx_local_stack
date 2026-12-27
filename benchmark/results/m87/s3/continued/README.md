# M87 stage 3, part D 2: continued chats on APC, five served chat models

`mlx-vlm` `229a6ea9`, APC at 45 GB with one hot slot, 2026-12-27. Instrument: `bench.m87_s2_served` (stage 2's parity and restore comparison, unchanged rules). The reference runs of the first two models are stage 2's (same frozen schedules, same pins); the others' are new.

| model | continued chats | restored states | |
|---|---|---|---|
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | PASS | PASS | no request reuses less, no comparable answer differs, every restored row bit-equal |
| `Ornith-1.0-35B-mlx-uniform-4bit` | PASS | PASS | the same |
| `Qwen3.8-27B-mlx-uniform-4bit` | not measured | not measured | the worker refuses to load at 45 (`refusals.txt`) |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | not measured | not measured | the same |
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | not measured | not measured | the same |

In each of the two: 15 answers compared warm, 20 compared cold only, 12 listed with another start; no restore reused a row written by decoding.

**The refusal rests on an estimate that is too high.** APC charges 8 bytes per attention score (two copies in fp32) for the prompt's largest step: 24 to 32 GiB at 256K tokens. The probe (`score-memory-probe.py`, one attention step at 32K keys, bf16 and fp16) shows about 2 bytes with 256-wide heads, and nothing with 128-wide heads, which MLX reads with its fused kernel.
The first pick is not concerned: its `fused_v1` policy caps this term. The probe is one layer on random numbers; the models themselves were not measured.
