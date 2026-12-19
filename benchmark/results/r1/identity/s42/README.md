# R1 served identity — certifying run (session 42)

Generated from `verdict.json` (instrument `bench.r1_identity`, spec `docs/specs/s42-r1-served-identity.md` v0.4.2). Arms: `today` = mlx-vlm `4cd6fd40` / mlx-serve `19159d1` (as shipped); `r1` = mlx-vlm `91c32f4b` / mlx-serve `1b1c4fe` (fork `main` with upstream MLX-VLM 0.8.4, M87 stage 1, quoted special tokens delivery 1); APC off. Level: served response identity under the fixture caps (4096; full-length pair at deployed max_tokens; long ≈ 72K at 512).

Overall: **DIFFERENT**; sensitivity control: **PASS**; missing models: none; non-certifying: no.

| model | verdict | carry-over | axes carried | to recertify | quoted fixture | tool axis |
|---|---|---|---|---|---|---|
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool | — | PASS | covered |
| `Ornith-1.0-35B-mlx-uniform-4bit` | DIFFERENT | False | — | visionqa | PASS | covered |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `Qwen3.8-27B-mlx-uniform-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `mlx-community/Qwen2.5-1.5B-Instruct-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool | — | PASS | covered |

Differences:
- `Ornith-1.0-35B-mlx-uniform-4bit` `visionqa` (attributed: True): completion tokens 372 → 375; first differing offsets {'reasoning': 69, 'reasoning_content': 69, 'content': 41, 'tool_calls': None}.

Mechanism and the operator's decision: `docs/open-questions.md` L58 (and the call raised in session 42).
