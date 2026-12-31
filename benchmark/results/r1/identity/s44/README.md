# Upstream sync served identity (C484)

Generated from `verdict.json` (instrument `bench.r1_identity`, spec `docs/specs/s42-r1-served-identity.md` v0.4.3). Arms: `today` = mlx-vlm `8432dd56` / mlx-serve `1b1c4fe` (as shipped); `r1` = mlx-vlm `b96f5430` / mlx-serve `3fb5323` (upstream mlx-vlm 0.8.6 and mlx-serve 0.3.1 merged); APC off. Level: served response identity under the fixture caps (4096; full-length pair at deployed max_tokens; long ≈ 72K at 512).

Overall: **IDENTICAL**; sensitivity control: **PASS**; missing models: none; non-certifying: no.

| model | verdict | carry-over | axes carried | to recertify | quoted fixture | tool axis |
|---|---|---|---|---|---|---|
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool | — | PASS | covered |
| `Ornith-1.0-35B-mlx-uniform-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `Qwen3.8-27B-mlx-uniform-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool, visionqa | — | PASS | covered |
| `mlx-community/Qwen2.5-1.5B-Instruct-4bit` | IDENTICAL | True | cjudge, humanevalplus, long-context, math500, mbppplus, tool | — | PASS | covered |

Raw records (`.raw.json`) and logs: `$STACK_WORKDIR/r1id/cert3/`, to be archived on `evidence`. The arms’ router ran without APC; the smoke pair is `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` at `--limit 1`.
