# Check report: M87 stage 3 measuring tools, candidate-1

Checker's copy: the candidate staged (`m87_s3_speed.py`, `r1_identity.py`, `m87_s2_served.py` and 3 test files). Nothing was started: no router, server, model, Docker or port. Two tokenizers were loaded from the local cache for freeze probes; no model.
Checker tests: `../C-served/tests/test_m87s3_check_served.py`, 23 tests, 4.6 s: **8 failed (the defects), 15 passed**. Probe scripts: `../C-served/work/`.
The implementer's runs (192 + 502 passed, one fork-dependent failure) are credited and not repeated.

## 1. The list as first written (before opening the candidate)

Spec: s46 parts B, C 1/2/4, D 1/2/4, Instruments.

**Part B driver (speed)**
1. Timing: first-generated-token time = first event with non-empty content OR reasoning text (not role-only/empty first chunk); decode time from there to last. Probe: first event empty / reasoning only.
2. Arms: same inputs, seeds, lengths; alternating blocks; >=5 runs per cell/arm; paired ratio per run; median + interval; interval touching 1.05 -> +5 runs, still -> operator (not PASS). Probe an interval exactly at 1.05.
3. Cells: 16K and 240K cold prefill + decode, warm turn 2K new on 100K history. Warm turn must start from the intended boundary (reuse count checked), else row void.
4. Rows record: tokens reused/read, allocator limit, kernel+predictor route, power/GPU/memory; refuses busy GPU (>5 %), not 140 W, battery, <10 min idle between arms; macOS version recorded.
5. Wrong route (not mlx-serve router owner / config sha mismatch) refuses; transport errors abort; warm cache in "cold" cell (cold must be cold: reuse 0, pool emptied) must not pass.
6. Slower-cell follow-up: repeat with equal allocator limits.

**Part C 1 (switch cost)**
7. A row counts only if it went the intended way (hot or parked) from the intended boundary; hot vs parked distinguished from the worker's real log lines (compare with committed s2 capacity records); rows that went another way are listed, not counted.
8. Recorded apart: compact other, expand this, anything dropped, first token; memory of each; allocator state at cell start; pause between cells. Same frozen schedule for both arms (1 vs 2 hot slots).
9. Chat sizes 32K, 128K, 255K; 128K fixture vs served context limit and client timeouts.

**Part C 2 capacity**
10. Stage-2 roster of four 255K chats, 45 GB, at the setting 1 favours; reuse of stage 2 helpers.

**Part C 4 subagents**
11. Parent ~100K + three subagents sharing ~12K prefix, growing 16K -> 40K over eight turns, sent concurrently; answers fixed in history so both arms same work. Shipped arm = 2 sessions, four chats (parent+3). Pool reset must also reset what shipped arm needs reset (session cache / MLX_VLM_CACHE_SESSION_MAX). Reports total time, tokens reread, per-subagent shared-prefix tokens, TTFT per request. Descriptive, no pass.
12. Cuts of long prompt vs worker's real `store=` lines.

**Part D 1 (identity)**
13. Axis carries over only if: answers equal, worker shows APC served (not passed by), same prefill cuts, same seed/kernel/predictor. Missing evidence -> not carried (never PASS). Fixtures must reach certified lengths, long-context 128K fixture added. Seedless request -> stated. Pool emptied before each request. Candidate arm differs in APC alone (two registry keys + env), else refuse.
14. Changed answer must fail; warm cache (pool not empty) must not pass.

**Part D 2 (s2 instrument, 5 models)**
15. Three more models, text-only schedule for Nemotron-3.5-Lightning (media cases and swapped-picture control N/A, written before run). Verdict counts apart: compared warm / compared cold only / listed. Listed answer must pass its own check. VOID/FAIL is not pass. Stage-2 two models keep committed frozen schedule sha256 with real tokenizers.
16. Witness "how written" in committed verdict; D 4: any restore with row written by predictor verify path flagged and not PASS silently.

**tg1 runner APC arm (Instruments)**
17. APC arm recorded in identity; only APC environment accepted; nothing else changed (other env still refused).

**General**
18. No false-provenance rows; transport errors abort not grade; PII/paths; deterministic tests.

## 2. Tests added, class and outcome

| test | class | outcome |
|---|---|---|
| `test_defect_the_timed_stream_asks_for_the_usage_chunk` | reproduces a defect | **FAIL** (Transport: no final usage) |
| `test_defect_every_frozen_body_asks_for_usage` | reproduces a defect (same cause) | **FAIL** |
| `test_invariant_first_generated_token_is_the_first_event_with_text` (3 cases: empty then `reasoning_content`, `reasoning` alias, tool call first) | preserves an invariant | pass |
| `test_new_a_stream_without_done_or_cut_short_aborts_the_run` | new behaviour | pass |
| `test_defect_an_interval_that_touches_five_percent_is_not_a_pass` | reproduces a defect | **FAIL** (`rule([1.05]*5)` gives PASS) |
| `test_defect_rounding_the_bound_must_not_turn_a_slower_interval_into_a_pass` | reproduces a defect | **FAIL** (`rule([1.05004]*5)` gives PASS) |
| `test_new_the_rule_hands_over_to_the_operator_after_ten_blocks` | new behaviour | pass |
| `test_new_one_slower_cell_makes_the_whole_part_slower` | new behaviour | pass |
| `test_defect_a_row_without_any_power_sample_is_not_evidence_of_140_w` | reproduces a defect | **FAIL** (block not excluded) |
| `test_new_a_history_write_that_is_not_cold_voids_the_warm_row` | new behaviour | pass |
| `test_new_an_unreadable_or_busy_gpu_refuses_the_leg` (None, 6 %) | new behaviour | pass |
| `test_defect_a_chat_in_a_hot_slot_counts_as_hot` | reproduces a defect | **FAIL** (S255 t2 and S128 t3 rejected: took `parked`, intended `hot`) |
| `test_defect_a_capture_at_a_chunk_stop_is_no_other_cut` | reproduces a defect | **FAIL** (`cuts_equal` False, long context does not carry) |
| `test_invariant_a_cut_off_every_chunk_stop_still_fails_the_axis` | preserves an invariant | pass |
| `test_defect_every_model_has_a_deployed_sampling_the_instrument_can_freeze` (5 models) | reproduces a defect | **FAIL for Nemotron only** (4 pass) |
| `test_invariant_the_stage_2_models_freeze_unchanged_on_the_fake_renderer` | preserves an invariant | pass |

## 3. Findings

| # | severity | where | failure scenario in the planned runs |
|---|---|---|---|
| F1 | **blocker** | `m87_s3_speed.py:140-146` (`body_of`), `:390-424` (`stream_timed`) | The frozen bodies carry no `stream_options.include_usage`. The worker emits the `usage` chunk (prompt, cached, completion tokens, timings) only when asked (`mlx_vlm/server/openai.py:3207`, `:3492`, `:3647`). `stream_timed` then raises Transport ("ended without ... final usage") on the first request of every part B, C 1 and C 4 run: the run aborts after the model load, with no row. The candidate's fake always sends usage, so its tests cannot see it. Caveat: the router `mlx-serve` could not be read here; if it injects the option the defect does not bite, but stage 1's own streaming code sets it explicitly (`m87_s1_served.py:1132`). Fix: put `stream_options` into the frozen body (the body sha then covers it) or into `stream_timed`. |
| F2 | **major** | `m87_s3_speed.py:569-572` (`run_switch`), `:170-177` (`intended_ways`) | `hot` is read as "route `live` and no restore window". The real record (`capacity-hot2.json`, C/t2 and C/t3) shows a chat that is in a hot slot but not the last one served restoring through a `restore` window (no `compact`), route `apc`. In the frozen order (S32, S128, S255, three turns) the `live` route never happens, so at `--apc-max-hot 2` the intended `hot` rows (S255 t2, S128 t3) are always read as `parked` and rejected. Part C 1's hot-against-parked comparison never gets its hot rows, found only after the 255K GPU time. The implementer named this assumption (report, choice b); the real lines refute it. A discriminator exists in the record: a parked return has a `compact` window before its `restore`, a hot return has none (hot1: all have both; hot2 C/t2, C/t3: restore only). |
| F3 | **major** | `r1_identity.py` `extra_cuts` (about :2478) and `apc_axes` (about :2485) | Every prefill capture counts as a cut unless within 8 tokens of the last user turn or the prompt end. With the pool, `checkpoint_lengths` adds interval points (multiples of 8192) "at the last stop the prefill makes at or before its place", and the fork states that a capture adds no cut (`generate/dispatch.py`, comment above `exact_checkpoint_lengths`). The real log of a 254,958-token cold prompt (`benchmark/results/m87/s1/preview-s41/i3p-new2-worker.log`) holds `store=1 boundary=253952` beside `254957`. Under D 1 any fixture above about 8K tokens, `long` and the new `long-128k` included, gets `cuts_equal: false`, so long context can never carry over (the candidate's fake writes only the two known cuts). Stage 2's `compare` has the same definition but only lists. Fix: accept a boundary on the prefill chunk grid; the check stays useful for a boundary off the grid (invariant test). Cost if not fixed: one false "does not carry" after 0.4 h, then a manual explanation. |
| F4 | **major** | `m87_s2_served.py:553-559` (`deployed_sampling`), reached by `cmd_freeze` | `freeze --model NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` is refused on the real registry: "deployed generation_defaults ... lack ['top_k', 'min_p']" (run here with the real tokenizer cache; the other two new models freeze, 47 requests each). The text-only schedule the candidate built cannot be frozen, so part D 2 cannot start for one of the five models. Found at freeze, no GPU lost. Fix: the schedule's sampling takes the keys the registry deploys (and records which), or the registry gets the keys (a registry change: the operator's). |
| F5 | minor | `m87_s3_speed.py:698-704` (`box_problems`) | A row with no power sample in its window (a request shorter than the 30 s power period; power is sampled every 30 s) has `power_w == []`, read as fine. A short cell can be timed off 140 W without the block being excluded. Only the 140 W reading is checked, not the 28 V of AGENTS. |
| F6 | minor | `m87_s3_speed.py:681-695` (`bootstrap`, `rule`) | `ci[1] <= 1.05` reads an upper bound of exactly 1.05 as PASS; the spec says an interval that includes 5 % gets five more runs. The interval is rounded to 4 places before the comparison (1.05004 passes). Two tests above. |
| F7 | minor | `m87_s3_speed.py:540-556`; worker `server/app.py:1827-1836` | `cache_reset` on the shipped worker is a no-op (`runtime.apc_manager is None` returns `{"enabled": False}`). The apc arm starts every cold rep with an empty pool; the shipped arm starts it with the previous rep's session (up to 240K tokens) still resident and the allocator state of the earlier request. Rows are still proven cold by `cached_tokens == 0`, so no false PASS, but the two arms start from different memory states (T4). In the agents part the shipped worker is fresh at launch, so nothing is left over there. State it in the report, or give each shipped rep a fresh worker. |
| F8 | minor | `m87_s3_speed.py:767-776` (`agents_table`) | `shared_prefix_taken` is read from turn 1 of each subagent only. The four first turns are sent together, so on the shipped arm it is 0 by construction, and on APC only a serialised later sibling can restore the 12K prefix. It is the spec's number but does not show what a subagent takes in later turns (descriptive part, no rule). |
| F9 | minor | `m87_s3_speed.py:707-735` (`speed_report`) | The report never checks that blocks alternate their arm order (spec: "alternating blocks"), and the 10 minutes idle is enforced only after the fact: a block started too early is excluded at `report`, after its GPU hours. |
| F10 | observation | scope | The Instruments' second bullet (the tg1 runner gets an APC arm, recorded in its identity) is not in this candidate; it was not in the implementer's brief either. Needs its own piece. |
| F11 | observation | frozen schedules | With the real tokenizers (local cache, offline), HEAD's `m87_s2_served.cmd_freeze` and the candidate's give the **same** schedule sha256 for both stage 2 models: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` `feac7ded...f3d6a0`, `Ornith-1.0-35B-mlx-uniform-4bit` `a5b596f8...249f73`. The candidate changes nothing for them. Neither equals the committed `791dbfd9...` / `27772c1d...` (`slice-a/compare-*.json`), so the committed shas are not reproducible with today's registry, tokenizer or library, whatever the candidate does. Whoever needs "same as committed" must find which input moved. |

Points on my list that came out clean (read against the worker code): the first generated token (empty or role-only first chunk, `reasoning` and `reasoning_content` aliases, a tool call first: tests above); the warm turn's boundary (rows outside `[expect-8, expect]` are rejected; a non-cold history write voids the warm row); the pairing of blocks, the idle gap and mixed-record refusals; the busy-GPU / power / battery gate (an unreadable GPU also refuses); the 128K fixture (131,072 + 1,024 tokens, plus 512 generated, under the 262,144 cap; S255 turn 3 about 257K + 256 under it); the route names the candidate expects (`cold`, `apc`, `live`, `bypass`, `rejected`: `dispatch.py:1081-1311`); the shipped agents arm with session max 2 and four threads; the witness key `rows_below_written_by` and its `prefill` / `replay` / `decode` values (`m87_s2_witness.py:230-235`, `:487-491`).

## 4. Defects I could not reproduce

- Anchor cut tolerance: stage 2's committed compare tables hold no "extra cuts" entry, so I found no real row where the anchor lies more than 8 tokens from `last_user_at`. F3 rests on the real stage 1 log and the fork code, not on a stage 2 row.
- Whether a thinking model reaches exactly 256 decoded tokens (`finish_reason == length`) on the "In one sentence" prompts: not testable without a model. If a reply ends early, the row is rejected, never mis-timed (fail-closed, at the cost of GPU time).

## 5. Faults in the implementer's tests

- The fake worker always sends a usage chunk, whatever the request asks (hides F1).
- It treats every chat in the hot list as `live` with no restore window; the real worker restores a hot chat that is not the last one (hides F2).
- It writes route `live` for a cold request (real: `cold`) and only the two known cuts per request, never an interval capture (hides F3). Its route line lacks `prefill_tokens` and `layers`.
- `test_switch_rows_count_only_on_the_intended_way` asserts `hot` only against that fake.
- The `rule` tests use ratios 1.0, 1.1, 1.2; none sits at the 1.05 edge.
- The stage 2 schedule test pins shas computed on the fake renderer; it cannot show unchanged shas with real tokenizers (F11 shows they are unchanged against HEAD).

## 6. Verdict

**Fix, then merge.** Fixes: F1 (blocker); F2, F3, F4 (major); F5, F6 (minor, cheap). F7, F8, F9 may be stated in the report instead of fixed. F10 is a separate piece. After the fixes, the eight failing tests in `../C-served/tests/test_m87s3_check_served.py` must pass (they are the acceptance for F1 to F6); `realistic()` in that file is a drop-in worker fake with the real hot / parked window shapes.
