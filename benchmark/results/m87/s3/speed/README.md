# M87 stage 3, part B: speed of APC against the shipped cache

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, one library in both arms, 45 GB, one hot slot, 2026-12-27. **Verdict: PASS, with an allocator allowance of 2 GiB (`2gib/`).** Instrument: `benchmark/bench/m87_s3_speed.py`. Diagnostic timing data; nothing here is graded.

## `1gib/`: five blocks on `mlx-vlm` `3a547429` (allocator allowance 1 GiB)

Median ratio APC / shipped with its interval, five pairs, none rejected:

| cell | first token | decoding |
|---|---|---|
| cold 16K | 1.055 [0.912, 1.224] more runs | 1.003 [0.999, 1.007] pass |
| cold 240K | 1.007 [0.965, 1.063] more runs | 0.990 [0.983, 1.019] pass |
| warm, 102K reused | 1.006 [0.974, 1.068] more runs | 1.000 [0.978, 1.029] pass |

**A fault of the run order (`run.sh`):** it idled only where the arm changed, so every second run started right after another one. At 16K those runs took about 3 s longer on both arms. Grouped by start state after the fact (a lead, not a verdict), APC was slower at 16K in both groups: 20.3 to 20.6 s against 19.2 to 19.5 s after idle, 23.0 to 23.5 s against 22.2 to 22.3 s without.

## `allowance/`: the cause

The cold 16K cell alone, six runs per setup, 640 s idle before each setup, two sweeps in different orders (`run.sh`, `run16k.py`). Ratio to the shipped cache of the same sweep, run by run:

| setup | sweep | first run after idle | median of six ratios |
|---|---|---|---|
| shipped | 1, 2 | 19.64 s, 19.16 s | 1 |
| shipped, allocator limit 1 GiB | 1 | 20.31 s | 1.048 |
| APC, 1 GiB (as it was) | 1, 2 | 20.74 s, 20.45 s | 1.078, 1.071 |
| APC, 2 GiB | 2 | 19.24 s | 1.020 |
| APC, 4 GiB | 2 | 19.26 s | 1.057 |
| APC, 8 GiB | 1 | 19.23 s | 0.984 |

The limit is the cause: the shipped cache with it is slowed too, and APC without it is not slowed on the first run. The 4 GiB setup starts as fast as 2 and 8 GiB and slows down over its six runs; why was not looked at. 2 GiB, 4 GiB and 8 GiB were measured in one sweep each.

**Taken:** 2 GiB (`mlx-vlm` local commit `229a6ea9`), the smallest value that starts as fast as the shipped cache. Admissions charge it, so 45 GB holds 1 GiB less than before. Part A's served memory check and part B start again on it, with idle time before every run.

## `2gib/`: five blocks on `mlx-vlm` `229a6ea9`, 640 s idle before every run: **PASS**

Rule: the upper bound of the median ratio is below 1.05 in every cell, read at five pairs. None rejected.

| cell | first token | decoding |
|---|---|---|
| cold 16K | 1.003 [0.971, 1.037] | 1.003 [0.989, 1.021] |
| cold 240K | 1.004 [0.950, 1.036] | 1.005 [0.971, 1.0497] |
| warm, 102K reused | 0.969 [0.868, 0.992] | 0.987 [0.919, 1.012] |

- The 240K decoding passes narrowly: with five pairs the upper bound is the largest single ratio (block 5, 256 tokens). Its median shows no slowdown.
- The warm cell is not a shown gain: the shipped arm's own runs spread from 6.8 to 8.1 s, APC's from 6.8 to 7.0 s, and the reason was not looked at.
- A 240K prompt takes 735 to 780 s on both arms, against 688 s on 2026-12-26 after a restart (L84); the reason is open.
- The report's text on R6 still names 1 GiB; the records hold the limit in force, 2 GiB.
