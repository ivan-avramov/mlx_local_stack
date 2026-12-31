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

## Candidate 3, the repair as it stands after its last fix round (2026-12-27 UTC)

Local fork commit `75c0769f` on `c978de9a` (measured as `6d503ae0`, same code). **In-process** (`engine-compare-candidate-3.txt`, `engine-candidate-3.json`, `engine-released-2.json`): A2 PASS. Token ids equal; memory beside the group at a join 2.1 GB
for two requests and 3.2 GB for three (released 3.5 and 6.3); the charge covers the raw peak in every phase, by 0.7 GB at the least.

**Served, 45 GB limit** (`served-45gb-*.json`, `served-45gb-status.txt`), seconds from the first request of the group:

| case | fork | first token of the third | all done | together? | peak, GB |
|---|---|---|---|---|---|
| 9K, 2K, 35K tokens | released | 195 | 198 | the third waits | 32.5 |
| | candidate 3 | 125 | 238 | all three, 39 s | 39.2 |
| 88K, 88K, 84K tokens | released | 1,982 | 1,995 | one at a time | 27.1 |
| | candidate 3 | never | - | all three in the engine | 39.4 |

- **The wide case fails on candidate 3.** The third request is stopped after 600 s by the server's own limit on silence (`MLX_VLM_TOKEN_QUEUE_TIMEOUT`), while its prompt is being read. The worker sends a sign of life for a prompt only in steps in which no other request
  gets a token (`server/generation.py`, `_step`). The released fork has the same gap; there the third request waited, and a waiting request does get signs of life.
- Decoding beside a long prompt is slow: 0.46 tokens per second for each of the two running requests at 88K tokens of width, against 15.0 for one alone. Three together at 35K: 1.5 each.
- Answers equal the released fork's in the two-request case. In the three-request case the groups differ, and so do the texts from the point where they do; they equal candidate 2's at the 90 GB limit, where the group is the same.

## With the sign of life (C508), local fork commit `3a547429` (`served-45gb-final.json`)

A3 PASS: every request ends without an error, and no window crosses the limit. Three small requests: all three together, done after 220 s, peak 39.2 GB, texts equal candidate 3's. Three of 88K, 88K and 84K tokens: all three stream together for 374 s, peak 40.0 GB, the third's first token after 1,481 s
(released: 1,982). Decoding together at this width is very slow: 0.53 tokens per second and request, 1.6 in all, against 15 for one request alone; in 1,857 s the three made 1,628 tokens, where the released fork, one after another, made 14,200 in 1,995 s.

## With 2 GiB of allocator allowance (L89), local fork commit `229a6ea9` (`served-45gb-2gib.json`)

A3 PASS again: no errors, every text equal to the run on `3a547429`. Highest upper bound of resident memory (active peak plus what the allocator may keep) 43.8 GB of 48.3 GB.

| case | peak, GB | upper bound, GB | first token of the third | all three stream for | all done |
|---|---|---|---|---|---|
| 9K, 2K, 35K tokens | 39.2 (39.2) | 42.2 | 109 s (115) | 25 s (37) | 202 s (220) |
| 88K, 88K, 84K tokens | 40.2 (40.0) | 43.8 | 1,370 s (1,481) | 298 s (374) | 1,669 s (1,857) |

In brackets: with 1 GiB. Joined decoding took about a fifth to a third less time; one run each, so a direction, not a measured gain.

Limits: one model, one run per cell; the padded rows have the memory of long rows, not their content.
