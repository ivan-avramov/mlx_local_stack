# M86 W4 S1 — decode V / X by context (sizing T; descriptive)

Instrument `benchmark/spikes/m86_w4_sizing.py` (the worker's own `ar.generate_step`, MTP ON, deployed sampling, 512 tokens, prefill excluded; order X V V X per context, 600 s idle at every arm switch; fork `3b604471`; 140 W AC every run). Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`.

Pre-registered rule (in the script before data): ratio = mean(V) / mean(X); spread = max within-arm |run1 − run2| / mean; MATERIAL when ratio ≥ 1.05 and ratio − 1 > 2 × spread; T = the lowest context from which every grid context is material.

| context | prompt tokens | X tok/s | V tok/s | V / X | spread | material |
|---|---|---|---|---|---|---|
| 16384 | 16390 | 30.004, 32.511 | 33.42, 33.291 | 1.0671 | 0.0802 | False |
| 32768 | 32774 | 31.021, 33.376 | 30.309, 29.716 | 0.9321 | 0.0731 | False |
| 49152 | 49158 | 27.304, 29.314 | 30.748, 28.839 | 1.0524 | 0.071 | False |
| 65536 | 65542 | 23.806, 25.492 | 30.529, 28.502 | 1.1974 | 0.0687 | True |
| 98304 | 98310 | 20.671, 21.12 | 26.259, 25.571 | 1.2402 | 0.0265 | True |
| 131072 | 131077 | 19.961, 20.079 | 24.85, 24.332 | 1.2283 | 0.0211 | True |

Rule outcome: **T = 65536**, single threshold valid: True.
Below 64K V's gain is not shown (16K +6.7 % directional within an 8 % spread; 32K −6.8 %; 48K +5.2 % within 7.1 %); from 64K it is 1.20–1.24×. Short-context spreads are large (the first X run after each idle tends to be slower): descriptive, one session, one prompt per context.
