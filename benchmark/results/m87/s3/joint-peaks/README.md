# What requests decoded together really take (2026-12-27 UTC, diagnostics, never graded)

`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, TurboQuant 4 bits, full-length floor (262,144 tokens; one request holds 5.32 GB). Released: `mlx-vlm` `c978de9a`; candidate 2: the first repair of M87 stage 3 part A (local commit
`6e0e020d`, not published; it was changed afterwards). Reading: L86 in `docs/open-questions.md`.

**In-process** (`engine-*.json`, `engine-compare.txt`; the driver is `dev/m87s3_join_check.py` of the candidate): three requests of 2K, 8K and 32K tokens join and leave one after the other. GB beside the model, workspace included:

| requests | caches | peak, released | peak, candidate 2 | 3N - 2 caches |
|---|---|---|---|---|
| 2 | 10.6 | 14.1 | 13.9 | 21.3 |
| 3 | 16.0 | 22.2 | 21.3 | 37.2 |

The token ids are equal. The line "A2: FAIL" in `engine-compare.txt` stands: the released engine does not show the peak that was expected, and that driver compared the larger peak of two phases with the smaller of their charges, so its "charge short" is not one.

**Served** (`served-*.json`: client, leg script, status and worker arguments beside them), APC on, limit 90 GB so that three run together on both; each next request starts at the fifth token of the one before. Peak of the process in GB (the model with its drafter is 19.7):

| requests | released | candidate 2 |
|---|---|---|
| 2 (9,066 and 2,178 tokens) | 32.5 | 33.6 |
| 3 (and 34,667 tokens) | 38.9 | 39.2 |

The answers are equal, character for character (kept here as length and sha256). All three stream at the same time, one token each per step.

**By width** (`width-probe.py`, `width-released.json`): short requests padded to a width stand for long ones. A decode step takes 20.5 KB per token of width and request beside the caches (three at 258K: 15.9 GB). **Correction 2026-12-27:** the row for one request holds only for a padded one, as this probe pads. A request that runs alone has no padding and takes the fast kernels: 0.28 GB beside its cache at 96K tokens of width (released fork, served, 45 GB limit).
Embeddings of a prompt: held 1.0, peak 1.5 times its size in bf16.

Limits: one model, one run per cell; the padded rows have the memory of long rows, not their content.
