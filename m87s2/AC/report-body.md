
---

# Check report, slice A (candidate-1.diff on base 35e8367c)

Test file: `../AC/tests/test_m87s2_check_a.py` (45 tests). Run once: `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../AC/tests/test_m87s2_check_a.py` -> **3 failed, 42 passed in ~8 s**. `mlx_vlm` resolved to the copy (asserted in the file). I did not repeat the implementer's or the designer's regression runs (credited: 742 passed, 1 xfailed; 9 in `test_native_retention_capacity.py`).

## Tests added

| test | class | outcome |
|---|---|---|
| `test_an_optional_capture_never_evicts_another_chats_record[interval]` | reproduces a defect | **FAIL** (X dropped, `evicted`) |
| `test_an_optional_capture_never_evicts_another_chats_record[divergence]` | reproduces a defect | **FAIL** (same) |
| `test_a_request_without_an_id_continues_the_hot_record_stored_under_an_id` | new behaviour (one reading of the spec, see F2) | **FAIL** (`copy`, two records for one chat) |
| `test_random_schedule_ample_memory_state_is_cold_and_reuse_is_longest` (hybrid and KV-only, seeds 0-11: 24) | preserves an invariant | pass |
| `test_random_schedule_tight_memory_and_faults_never_serve_wrong_state` (seeds 0-11: 12) | preserves an invariant | pass |
| `test_control_a_cut_that_keeps_a_later_recurrent_state_is_caught` | negative control of the harness | pass (harness raises) |
| `test_control_a_match_that_ignores_the_tokens_is_caught` | negative control | pass (harness raises) |
| `test_a_superseded_record_is_still_served_with_its_points_until_room_is_needed` | invariant (scope 2) | pass |
| `test_the_restore_source_is_never_dropped_for_the_requests_own_capture` | invariant (scope 4; stage 1's protection tests were retired) | pass |
| `test_a_failed_request_for_a_longer_foreign_match_keeps_both_chats_next_turns` | invariant (scope 6) | pass |
| `test_the_chat_id_reaches_the_pool_and_no_request_is_served_from_other_tokens` | new behaviour: `serial_chat_id` -> dispatch -> `select(chat_id=)` on the tiny real hybrid CPU model, 7 requests (alternating ids, edit, wrong id, no id); every output equals a cold run | pass |

The randomised schedule (fixed seeds; token-dependent synthetic caches: KV row = f(token, position), recurrent state = hash chain of the prefix, so state computed from other tokens is detectable) checks after every request: every restored cache, every reachable record and every rewind point equals a cold computation of its tokens; no two records share a leaf; `kv_backings == record_count`; at most one non-superseded record per chat id; every vanished record has a recorded loss; under a tight limit, resident <= limit after the request; under ample memory the route boundary equals an independently computed longest usable boundary (records, points, any cut on a KV-only layout). Mix: 3 chat ids, a shared id, a missing id, 12 % wrong ids, edits, branches, shared system prompt, done/cancel/unwritten/error endings, random captures, injected conversion faults at layers 0-2 of `restore`/`compact`, limits 0.2 to 1.4 floors above current residency; about 1,700 requests per full run.

## Findings

**F1 (major): an optional capture can drop another chat's record.** `mlx_vlm/apc_serial.py:2151` (`SerialSlotPool.capture`) calls `make_room(...)` with drops for every kind; `dispatch.py`'s `exact_checkpoint` maps interval and divergence boundaries to it. Scenario: chats X (oldest) and Y both compact, a third request's interval or divergence point needs more room than is free but less than dropping X gives: X is dropped (`evicted`). Reproduced for both kinds. Scope 1 says interval points fill "what is left"; stage 1 skipped such a capture, and its two tests (`test_a_fresh_chats_interval_capture_never_evicts_another_chats_prompt_end`, `test_a_threshold_bound_interval_capture_is_skipped_not_paid_for_with_a_parked_entry`) were retired with the classes, so nothing asserts it now. Effect: another chat's reuse is lost (T5) to pay for a point that is optional by definition; the loss is recorded, so not T3. Fix: for `interval` and `divergence` use `make_room(..., drops=False)` and skip when it does not fit. Prompt end and the retained point are always-kept; dropping for them is defensible.

**F2 (minor, spec ambiguity): a request without an id never continues a record stored under an id.** `apc_serial.py:2415` (`owns`): with `chat_id None` only a record with `chat_id None` can be "own". A client that sends the id on some turns only gets a prefix copy (a second KV backing) and no supersede, so one chat holds two live-looking records until room is needed. Scope 6 says "for a request without an id, when stage 1's lineage rule says so", which does not mention the stored id. Cost is memory and a copy, never wrong state. The designer decides; my test encodes the other reading.

**Observations, no test, not claimed as defects:**
- O1: `kept_points` keeps every root point whatever `RECORD_POINTS`; points accumulate unbounded inside one request (each capture is charged; trimming happens only in `_store`).
- O2: `dispatch.py`'s `point_kinds` is a plain dict: when divergence, anchor and prompt end share a boundary the later assignment wins and one kind is lost for it (the boundary itself is kept).
- O3: a layout with a wrapped sliding-window leaf is cut only at its retained boundary (the implementer says so); legacy rewinds rotating caches with snapshots. Outside criterion 2's models (all recurrent) and A1's listed layouts, but a reuse loss against legacy for such models (T5).
- O4: `dispatch.py`'s `elif write_limit is not None and replay_end > write_limit` is unreachable under the pool now (`admit_replay` refuses first); harmless.

## Defects I could not reproduce
- T1 (state of other tokens or chats): none in 36 randomised runs. Both harness controls (a cut that keeps the later recurrent state; a match that ignores the tokens) are caught, so the harness can see this class. The tiny-model run: all 7 outputs equal cold runs.
- T3 (chat lost without a reason): every vanished record had a recorded loss in all runs, faults at each conversion layer included.
- T4 (limit): resident <= limit after every request once the floor is known. (An early failure was my harness starting with `floor_bytes == 0`; the worker measures it at load, so it is not a candidate defect.)
- Reuse below the longest usable boundary under ample memory (T5): none, hybrid and KV-only.
- Restore source dropped for the request's own capture: not reproduced.

## Faults in the implementer's tests and retirement review
- Wrongly retired: the two stage 1 tests named in F1, and the `round8` twins as far as they concern an interval point costing another chat's record (`test_a_fresh_chats_interval_capture_does_not_take_another_chats_prompt_end`, `test_the_manager_capture_victim_loop_takes_an_interval_interior_before_a_prompt_end`). Stage 1's source-protection tests (`test_a_restore_source_stays_protected_under_the_class_order`, `test_negative_control_a_source_protected_for_the_whole_request_fails`) were retired though scope 4 still states the rule; the new tests do not assert it (mine does, and passes).
- Correctly retired against their spec line: the interior-checkpoint and class-order tests (scopes 1 and 4), `test_a_count_driven_compaction_whose_staging_cannot_fit_drops_no_warm_entry` (scope 4's slot rule), `round9`'s lineage and class tests, the `after_first_write` cancel change (scope 1). I checked these against the spec text, not by running the old versions.
- `test_m87s2_records.py` writes KV rows from the position only (`_advance`), so its traces cannot detect state computed from other tokens; my token-dependent harness can.
- The implementer's named gaps: I covered `GenerationArguments.serial_chat_id` downwards; the `openai.py:2970` assignment from `_resolve_chat_id` is still not exercised (no HTTP in my run). The dispatch side is covered only by the tiny-model run and the existing `test_canonical_replay_respects_served_context`; the refused-replay branch has no test of its own.

## Deviations from the specification
- F1 (scope 1, "what is left").
- F2 (scope 6, lineage rule for a request without an id): ambiguous, see above.
- The implementer edited `m87s1_checker/` (five files changed, `round9` deleted); the brief allows this only for retirement reasons, and I reviewed the retirement list against the spec lines.

## Verdict
**Fix then merge.**
1. F1: optional captures (interval, divergence) must not drop another record: skip when there is no room without drops. Turn my two failing tests green and restore stage 1's two tests in their new form.
2. Decide F2: extend `owns`, or state in the spec that a record with an id is continued only under that id.
3. Restore an assertion for the restore source's protection for the whole request (mine can serve).

Everything else I probed held. Not covered by my run: media (slice B), penalties, the batch route and the HTTP header path, real weights, TQ4 or nested layouts at the randomised level (the candidate's A1 tests cover those layouts).
