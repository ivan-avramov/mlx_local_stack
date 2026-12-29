# Checker's list (written from the specification alone, before opening the candidate)

Spec: s46 parts B, C 1/2/4, D 1/2/4, Instruments.

## Part B driver (speed)
1. Timing: first-generated-token time = first event with non-empty content OR reasoning text (not role-only/empty first chunk); decode time from there to last. Probe: first event empty / reasoning only.
2. Arms: same inputs, seeds, lengths; alternating blocks; >=5 runs per cell/arm; paired ratio per run; median + interval; interval touching 1.05 -> +5 runs, still -> operator (not PASS). Probe an interval exactly at 1.05.
3. Cells: 16K and 240K cold prefill + decode, warm turn 2K new on 100K history. Warm turn must start from the intended boundary (reuse count checked), else row void.
4. Rows record: tokens reused/read, allocator limit, kernel+predictor route, power/GPU/memory; refuses busy GPU (>5 %), not 140 W, battery, <10 min idle between arms; macOS version recorded.
5. Wrong route (not mlx-serve router owner / config sha mismatch) refuses; transport errors abort; warm cache in "cold" cell (cold must be cold: reuse 0, pool emptied) must not pass.
6. Slower-cell follow-up: repeat with equal allocator limits.

## Part C 1 (switch cost)
7. A row counts only if it went the intended way (hot or parked) from the intended boundary; hot vs parked distinguished from the worker's real log lines (compare with committed s2 capacity records); rows that went another way are listed, not counted.
8. Recorded apart: compact other, expand this, anything dropped, first token; memory of each; allocator state at cell start; pause between cells. Same frozen schedule for both arms (1 vs 2 hot slots).
9. Chat sizes 32K, 128K, 255K; 128K fixture vs served context limit and client timeouts.

## Part C 2 capacity
10. Stage-2 roster of four 255K chats, 45 GB, at the setting 1 favours; reuse of stage 2 helpers.

## Part C 4 subagents
11. Parent ~100K + three subagents sharing ~12K prefix, growing 16K -> 40K over eight turns, sent concurrently; answers fixed in history so both arms same work. Shipped arm = 2 sessions, four chats (parent+3). Pool reset must also reset what shipped arm needs reset (session cache / MLX_VLM_CACHE_SESSION_MAX). Reports total time, tokens reread, per-subagent shared-prefix tokens, TTFT per request. Descriptive, no pass.
12. Cuts of long prompt vs worker's real `store=` lines.

## Part D 1 (identity)
13. Axis carries over only if: answers equal, worker shows APC served (not passed by), same prefill cuts, same seed/kernel/predictor. Missing evidence -> not carried (never PASS). Fixtures must reach certified lengths, long-context 128K fixture added. Seedless request -> stated. Pool emptied before each request. Candidate arm differs in APC alone (two registry keys + env), else refuse.
14. Changed answer must fail; warm cache (pool not empty) must not pass.

## Part D 2 (s2 instrument, 5 models)
15. Three more models, text-only schedule for Nemotron-3.5-Lightning (media cases and swapped-picture control N/A, written before run). Verdict counts apart: compared warm / compared cold only / listed. Listed answer must pass its own check. VOID/FAIL is not pass. Stage-2 two models keep committed frozen schedule sha256 with real tokenizers.
16. Witness "how written" in committed verdict; D 4: any restore with row written by predictor verify path flagged and not PASS silently.

## tg1 runner APC arm (Instruments)
17. APC arm recorded in identity; only APC environment accepted; nothing else changed (other env still refused).

## General
18. No false-provenance rows; transport errors abort not grade; PII/paths; deterministic tests.
