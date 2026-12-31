# Memory and speed of the upstream sync (C484, C489)

`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, shipped configuration, MTP on. `today` = mlx-vlm `8432dd56` / mlx-serve `1b1c4fe`;
`r1` = `b96f5430` / `3fb53230`. 140 W, battery 100 %, ten idle minutes before every run, no test process beside.

## Capacity ladder, two order-balanced pairs (`capacity_ladder.c484-*` today first, `c484b-*` r1 first)

| context | arm | MLX peak GB | prefill s | decode tok/s |
|---|---|---|---|---|
| 16K | today | 26.76 / 26.76 | 22.4 / 21.1 | 38.9 / 39.4 |
| 16K | r1 | 26.76 / 26.76 | 21.0 / 21.1 | 39.8 / 38.7 |
| 240K | today | 26.79 / 26.79 | 879 / 868 | 16.5 / 17.3 |
| 240K | r1 | 26.79 / 26.79 | 863 / 877 | 15.8 / 16.2 |

Memory and prefill: no difference. Decode at 240K was lower on `r1` in both pairs, hence the next check.

## Repeated decode on a cached prompt (`decode.<n>-<arm>.jsonl`, `decode_repeat.py`), order r1, today, today, r1

One prefill per context and run, then the identical request again in the same session (same seed). Every decode of a
context has the same text in all four runs.

| run | 16K median (n = 7) | 240K median (n = 13) | 240K best | 240K repeats below 17.3 |
|---|---|---|---|---|
| 1 r1 | 40.77 | 18.09 | 18.37 | 3 |
| 2 today | 40.75 | 18.27 | 18.53 | 3 |
| 3 today | 39.87 | 18.05 | 18.31 | 1 |
| 4 r1 | 40.57 | 16.80 | 18.09 | 8 |

Pooled 240K median: today 18.22, r1 17.66 (-3.1 %). 16K: 40.27 and 40.75 (+1.2 %).

**Reading.** The threshold of C489 (pooled median more than 2 % lower AND both `r1` medians below both `today` medians) is not
met: run 1 is above run 3. The margin is narrow, so the repeats were read against the clock (after the fact): slow spells
of about a minute or more hit both arms (end of runs 1, 2 and 3; first half of run 4). Outside them the arms differ by about 1 %
(best repeat 18.37 vs 18.53, 18.09 vs 18.31). The cause of the spells is not known; macOS recorded no thermal warning. Two
loads per arm do not exclude a difference of a few percent.
