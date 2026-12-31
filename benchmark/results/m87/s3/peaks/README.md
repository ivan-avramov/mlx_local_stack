# The real memory peak of one 255K chat per model at the limit of 42 (2026-12-28 UTC, diagnostic, one run each)

Question: does `apc_memory_limit_gb: 42` (45.1 GB) hold at the peak as macOS charges it, not only in MLX's counter (C511)? And do the three models that APC refused before L91 load and work?
Library: `mlx-vlm` `334da343` (local), `mlx-serve` `370edb48`, `apc_max_hot: 1`, each model as it ships otherwise. Driver: `peak255.py`. Three requests, one after the other: a chat of about 254,000 tokens read from nothing, another chat of about 2,000 tokens, then the first chat again.

GB (10^9). "MLX" is the highest active memory of any phase. "Bound" adds the 2 GiB the allocator may keep. "macOS" is the highest physical footprint of the worker process since its start (`peak_gb` in each row). "Asked at load" is the memory APC counts for the model and one full-length chat before it accepts the model.

| model | asked at load | macOS, long chat alone | MLX, all three | bound | macOS, all three | long chat read | its return |
|---|---|---|---|---|---|---|---|
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | 35.4 | 32.7 | 32.2 | 34.4 | **33.6** | 2,227 s | 54 s |
| `Qwen3.8-27B-mlx-uniform-4bit` | 32.3 | 29.6 | 32.2 | 34.4 | **34.1** | 2,217 s | 44 s |
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | 31.4 | 24.3 | 23.2 | 25.3 | **24.9** | 200 s | 11 s |
| `Ornith-1.0-35B-mlx-uniform-4bit` | - | 34.7 | 33.9 | 36.1 | **35.3** | 470 s | 18 s |
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | - | 29.6 | 33.2 | 35.4 | **35.3** | 829 s | 33 s |

- **The limit holds at the peak.** macOS's figure stays under 45.1 GB by 9.8 GB or more. Over the three requests it is below MLX's bound on every model; with the long chat alone it is 0.2 GB above it on the two plain TurboQuant models (29.6 against 29.4, 32.7 against 32.5), because the process also holds memory that MLX does not count. In the fullest runs of the first pick (four subagents, four chats of 255K) macOS charged at most 43.6 GB (`../subagents/`, `../capacity/`).
- **The corrected estimate covers the real peak here:** for the three models that were refused, what is asked at load exceeds macOS's peak with the long chat alone, by 2.7, 2.7 and 7.1 GB.
- **All three formerly refused models load and work.** Every return reused the stored chat: all but 19 or 20 tokens of its prompt.
- The highest point comes with the second chat, not with the long prompt: the small chat gets a full-length cache of its own while the long one stays packed in memory.

## The two plain TurboQuant models again on `9df0f493` (L94, 2026-12-28 UTC)

| model | MLX, all three | macOS, all three | long chat read | its return |
|---|---|---|---|---|
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | 32.2 | **33.5** | 2,470 s | 58 s |
| `Qwen3.8-27B-mlx-uniform-4bit` | 32.2 | **34.1** | 2,395 s | 45 s |

The same memory as before, as expected: only the estimate changed. Files: `peak-*-on-9df0f493.json`.

**The slow reading is the machine, not the cache (L95):** these two models read the long prompt at 116 and 118 tokens/s in the first runs and 103 and 106 in the second, against 128 to 130 in October and November (P415, P475), and the first pick's shipped cache was slower than before as well (`../speed/`). A GPU under full load for minutes is held to a fraction of its power, and more so with other work on the machine. Compare speeds only between runs taken in turn under the same conditions.

Not covered: the title model, the router, OpenWebUI and the container runtime, which the limit does not count.
