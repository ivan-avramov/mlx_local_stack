# M87 stage 3, part A 4: with APC off, every served model answers as before

Released `mlx-vlm` `c978de9a` (`today-*.json`) against the candidate `229a6ea9` (`r1-*.json`), the shipped configuration, both with `mlx-serve` `370edb48`, 2026-12-27 to 28. Instrument: `bench.r1_identity` (reasoning, code, judging, tools, pictures, long context, as each model supports).

**All six are identical** (`verdict.json`): `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, `Qwen3.8-27B-mlx-uniform-4bit`, `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`, `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` and the task model `Qwen2.5-1.5B-Instruct-4bit`. The tool's own sensitivity check passes on both arms.

- The library changed afterwards in APC's memory estimate only (L91, `334da343`). That code runs when APC is on, so this result stands for it; the fork's full test gate runs on the final commit.
- While the second arm of `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` ran, the fork's tests ran beside it. The answers do not depend on it; its times are not used. The path of those tests is shortened in the record (`<scratch>`).
- **One request alone on `/v1/completions`, APC off: PASS** (`completions/`, 2026-12-28): on the five chat models, prompts of about 2,000 and 30,000 tokens give the same 300 tokens on `c978de9a` and on `334da343`. The task model is not in this check.
