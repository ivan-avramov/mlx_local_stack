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

## The four models whose charge changed, at the limit of 42, after the estimate was corrected (2026-12-28 UTC)

`mlx-vlm` `334da343` (C510, L91), otherwise as above. The shipped and old reference runs of the first three are new, taken on 2026-12-27; `Ornith-1.0-35B-mlx-uniform-4bit` repeats its PASS at 45 (`*-at42.json`).

| model | continued chats | restored states | equal, warm / cold only | listed | differing |
|---|---|---|---|---|---|
| `Qwen3.8-27B-mlx-uniform-4bit` | PASS | PASS | 14 / 20 | 13 | 0 |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | **VOID**, no FAIL | PASS | 15 / 20 | 12 | 0 |
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` (text only) | **VOID**, no FAIL | PASS | 13 / 13 | 8 | 0 |
| `Ornith-1.0-35B-mlx-uniform-4bit` | PASS | PASS | 15 / 20 | 12 | 0 |

Each VOID is one request that the model does not answer usefully with any cache, so its own check shows nothing (L93):

- `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, third turn after a swapped picture: it repeats the scripted reply "Noted." with the shipped cache, the old one, APC and APC cold.
- `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit`, first turn of the second chat under a shared system prompt: it stops inside its thinking after 33 tokens with the shipped cache, APC and APC cold. The next turn of the same chat gives the right planted key.

A supplement for each asks the same thing in other words or with other seeds, by a rule written before its run.

### Two of them once more on `9df0f493`, after the second repair of the estimate (2026-12-28 UTC, L94)

The repair changed the charges of these two models only. The reference runs are the ones above; the APC runs are new (`*-on-9df0f493.json`).

| model | continued chats | restored states | equal, warm / cold only | listed | differing |
|---|---|---|---|---|---|
| `Qwen3.8-27B-mlx-uniform-4bit` | PASS | PASS | 14 / 20 | 13 | 0 |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | **VOID** on the same request as before, no FAIL | PASS | 15 / 20 | 12 | 0 |

The VOID is the turn after the swapped picture that its supplement below fills. The released commit `edd858cf` differs from `9df0f493` in test and tool files alone.

### The supplements (2026-12-28, 20:21 to 20:31 UTC, same pins and limit): both rows are filled

| model | what was asked | result |
|---|---|---|
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | the two chats under one system prompt with five other seeds | **PASS**: the second chat gives its own code in five of five, warm and cold; never the other chat's; its warm start is token 4,612 |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, first attempt | the question about the swapped picture in three other wordings | **VOID**: the right picture in one of three, "Noted." or the like in the others, with every cache |
| the same, second attempt | five wordings that tell the model not to repeat its reply | **PASS**: the right picture in four of five on the shipped cache and in the same four on APC, warm and cold; the fifth is "Noted." everywhere |

The second attempt was chosen after the first one's result was known: its wordings follow the one that had worked. Its pass rule (at least three of five, the same ones on both caches) was written before it ran, and it was the last attempt allowed. In both attempts every answer is the same on the shipped cache and on APC, and none names the picture that was replaced.
The reference side of the supplement for `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` is APC cold, not the shipped cache.
