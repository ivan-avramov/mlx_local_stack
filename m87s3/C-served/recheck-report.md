# Re-check report, round 3 of 3: M87 stage 3 measuring tools, candidate-2

Copy: candidate-2 staged. Nothing was started: no router, server, model, Docker or port. Real tokenizers were loaded from the local cache (freeze probes) and the fork's source was read, nothing more. My file `../C-served/tests/test_m87s3_check_served.py`: 26 tests, 17 s, **25 pass, 1 fails** (the open item below). Probes: `../C-served/work/`.

## 1. Resolved table

My findings:

| # | finding | status | by |
|---|---|---|---|
| F1 | no `include_usage` on the timed stream | **resolved** | run: both of my tests pass; body now holds `stream_options` (frozen); first-token and cut-short-stream tests pass against the new `stream_timed` |
| F2 | hot / parked rule | **settled by the designer** | my test replaced by `test_invariant_the_route_line_decides_hot_or_parked` (route `live` = hot, `apc` = parked; a row intended hot that the worker expanded stays in the table as parked, marked, never counted as intended): passes |
| F3 | captures read as cuts | **resolved in design, unproven on a real worker** | code: chunk lengths are now measured on both arms by the recorder. Read against the fork: `from_env` is called in one place, the chunk loop `generate/ar.py:935` (the MTP / speculative prefill goes through the same loop, there is no second one); the recorder has every public method of `PrefillProfiler` (checked from source by my invariant test); `models/qwen3_5/language.py` consults `prefill_profile.active()`, which stays `None` because the recorder never publishes a handle, so the model code is unchanged; the `_pp is not None` branches only call the recorder's no-op methods, no extra eval or cut. The hook arms on the real worker argv (`python <venv>/bin/mlx_vlm.server --model ...`, my test on the committed record). `PYTHONPATH` reaches the worker: stage 2's witness (`--witness`) already runs the same way through the router in committed records; I could not read `~/ws/mlx-serve` itself (permission), and a router that dropped it would abort at `worker_problems` before any fixture (fail-closed, cheap). First served smoke must show `SABLE_R1_PREFILL` lines on both arms. |
| F4 | Nemotron cannot be frozen | **NOT resolved** (moved) | sampling now passes (keys named), but freeze stops at `size_crossing`: see N1 |
| F5 | no power sample = fine | resolved | `box_problems` now refuses an empty list; my test passes |
| F6 | 1.05 / rounding | resolved | strict `<` on the unrounded bound; both tests pass; looks only at 5 and 10 pairs |
| F7 | `cache_reset` no-op on shipped | resolved | `flush`: two untimed requests on fresh sessions, then pool reset. With session max 1 a fresh session already evicts the predecessor; both arms then start from "one tiny session (shipped) / empty pool (APC)" every time. Allocator buffers are not equalised, only recorded (`allocator_start`, null on shipped, named) |
| F8 | shared prefix read at turn 1 only | resolved | reported for every turn |
| F9 | alternation and idle | resolved | `idle_problem` refuses before launch against the other arm's newest record in the output directory (planned order b1 S, b1 A, b2 A, b2 S: the back-to-back same-arm start is allowed, the arm change waits 600 s); report names non-alternating blocks and still excludes by gap |
| F10 | tg1 runner APC arm | out of scope (not in either brief) | still its own piece |
| F11 | stage 2 schedule shas | resolved | real tokenizers, both stage 2 models: HEAD and candidate give the same sha256 (`feac7ded...f3d6a0`, `a5b596f8...249f73`). The committed `791dbfd9...` / `27772c1d...` are still not reproduced by HEAD either |

The 14 items of the fix brief: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14 resolved by code reading plus the implementer's tests and my invariant checks (nothing run on a worker); 12 resolved for the sampling keys (stage 2 shas unchanged, Nemotron's missing `top_k` / `min_p` named) but Nemotron still cannot be frozen (N1).

Points you asked me to look at, answered:
- **Cuts recorder**: see F3 row. A prefill with start > 0 (replay) is excluded from the comparison; a cold APC prefill that is retried would add a second start-0 list and fail the axis (correct). No list = no evidence = axis does not carry.
- **Route-line classes**: the worker's routes are `cold`, `apc`, `live`, `copy` (`apc_serial.py:3248`), `rejected`, `bypass`; `WAY_OF_ROUTE` covers the first four, the others are not served rows. `records_before` comes from the previous memory line's `hot_count` / `record_count`. The 600 s patient wait loops over stage 2's wait and then aborts; the row is never sent twice.
- **Pairing, looks**: pairs by (block, cell, rep) before ratios; with 5 pairs the bootstrap bound is the largest ratio, so PASS needs all five below 1.05 (conservative); a cell with 0 pairs is "not a decision look", so overall PASS needs all six metrics read at 5 or 10.
- **Release of the subagents**: threads wait on a `Barrier` and then call `stream` with no lock in the harness; send spread is recorded; whether the router and worker admit them together is theirs and is recorded (`taken`).

## 2. New findings

| # | severity | where | scenario in the planned runs |
|---|---|---|---|
| N1 | major (not a blocker: no false pass, no GPU lost, it stops at freeze) | `m87_s2_served.py:566-580` (`size_crossing`) | `freeze --model NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` with the real tokenizer is refused: "crossing chat cannot be sized (57343 / 66611 tokens; need <= 59392 then >= 67584)". The loop settles at w1 = 49,377, w2 = 8,000: n1 is inside the window, `n2 - n1` = 9,268 is above the 9,216 that triggers widening w2, yet n2 is still below `CROSS_T2`, so every further round gives the same pair. Part D 2 cannot start for that model until the widening test uses `n2 < CROSS_T2` (or sizes w2 from the shortfall). The other two new models freeze; the stage 2 models are unchanged. |

No blocker found. Nothing in the fix lets a wrong route, a warm cache, a busy box or a changed answer pass that I could construct from the code or the tests.

## 3. Tests (all in `../C-served/tests/test_m87s3_check_served.py`)

| test | class | outcome |
|---|---|---|
| `test_invariant_the_route_line_decides_hot_or_parked` (replaces `test_defect_a_chat_in_a_hot_slot_counts_as_hot` and `realistic()`) | preserves an invariant | pass |
| `test_defect_the_text_only_model_freezes_with_its_real_tokenizer` | reproduces a defect (N1) | **FAIL** (skips if the tokenizer is not cached) |
| `test_invariant_the_recorder_has_every_method_of_the_forks_profiler` | preserves an invariant | pass |
| `test_invariant_the_hook_arms_in_the_real_workers_command_line` | preserves an invariant | pass |
| round-1 tests (usage, first token, stream cut, 1.05 edge, rounding, ten blocks, one slow cell, power, history write, GPU gate, chunk-stop cut, off-grid cut, sampling per model, stage 2 case table) | as in round 1 | all pass now |

## 4. Verdict

**Merge.** Every blocker and major finding of round 1 is resolved, or settled by the designer (F2); no new blocker. One item stays open and does not stop the merge: N1 (Nemotron freeze) must be fixed before part D 2 runs for that model; it fails at freeze, before any GPU time. Carry into the first served smoke: confirm `SABLE_R1_PREFILL` lines on both arms and the worker's `PYTHONPATH`, since the recorder and its router passage were checked against the fork's source and stage 2's precedent, not on a running worker.
