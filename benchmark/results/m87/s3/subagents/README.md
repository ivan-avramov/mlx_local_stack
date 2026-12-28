# M87 stage 3, part C 4: one parent and three subagents at the same time

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, `mlx-vlm` `229a6ea9` in both arms, 2026-12-27. A parent chat of 102K tokens (1K more each turn) and three subagents growing from 16K to 41K, eight turns, all four requests of a turn sent together, 64 tokens decoded each; three subagents share a system prompt and tools of 12K tokens.
The history's answers are fixed, so both arms do the same work. Shipped: two sessions (the daily setting). APC: 45 GB, one hot slot. Instrument: `benchmark/bench/m87_s3_speed.py run --part agents`. Descriptive, one run per arm.

| | shipped | APC |
|---|---|---|
| all eight turns, wall time | 3,177 s | 538 s |
| the seven turns after the first | 2,865 s | 269 s |
| prompt tokens read (of 1,536,000) | 1,404,933 | 207,842 |
| follow-up requests that reused their history (of 28) | 5 | 28 |
| first token of the parent, turns 2 to 8: median (range) | 343 s (256 to 502) | 23 s (14 to 35) |
| first token of a subagent, all turns: median (max) | 73 s (427) | 23 s (38) |

- On APC two of the three subagents took the shared 12,283 tokens in the first turn; the one served first had to read them. The shipped cache shares nothing.
- Requests are still answered one after another on both arms: the wait that is left on APC is the queue.
- Turn times are the last token of the turn's four requests. Rejected by the instrument, because the answer ended before its fixed 64 tokens: 3 rows on the shipped arm, 4 on APC. Their times are in the table; such an answer makes its turn slightly shorter, on both arms alike.
- Nothing a chat needed was dropped on APC. Highest active peak 45.4 GB; with the 2 GiB the allocator may keep, at most 47.6 GB of 48.3 GB.

## Again at the default of 42 (45.1 GB), `mlx-vlm` `334da343`, 2026-12-28 (C511)

`agents-apc-at42.json`: the eight turns take 489 s (538 s at 45; one run each, so the difference is not a finding). 28 of 28 follow-ups reuse their history, the same 207,842 tokens are read, and nothing a chat needed was dropped. Highest active peak 42.2 GB (at most 44.3 GB with what the allocator may keep); macOS charged the process at most 43.6 GB.
