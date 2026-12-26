# Checker list, slice A (written from the specification alone, before opening the candidate)

Scopes 1,2,3,4,6,8 for text chats; acceptance 1 (hermetic) part belonging to them. T1 first, T3 second.

## Scope 1 — one KV copy per chat
- L1.1 Every capture (prompt_end, before_user anchor, divergence, interval, retained states) becomes a rewind point on the record; no separate KV backing: count distinct KV backings == records after each request.
- L1.2 Always-kept set: last 3 retained states, latest before-user anchor, latest prompt end, then latest divergence; interval points fill the rest of a fixed total, newest first; same boundary = one point.
- L1.3 Compaction keeps points; expansion restores them; a cut drops points above; record made from another's prefix takes points <= cut.
- L1.4 Layouts without recurrent state (pure fp16/TQ4 KV): cut at ANY boundary, not only points.
- L1.5 What a turn leaves: normal turn -> planned boundary or earlier true echo divergence; refused-for-length replay -> best point below; cancel/error after first write -> latest prompt end, never part of the unfinished answer; no state -> dropped WITH a reason. Check by the exact boundary of the NEXT request.
- L1.6 Interval points are "what is left": an optional capture (interval, divergence) must never evict another chat's record (designer's lead; stage-1 tests retired). Also must not drop own-chat always-kept points.
- L1.7 A1: cut record at b == checkpoint the same run would store at b (fp16, TQ4, recurrent, nested CacheList); negative control that keeps a later recurrent state.

## Scope 2 — routing
- L2.1 Longest usable of retained boundary or any rewind point wins; stage-1 ties (hot beats warm on tie, etc.).
- L2.2 Source = chat's own record: moves and is cut. Below latest prompt end (edit/regenerate): whole old record kept as compact copy as its own chat if no other chat dropped, else loss recorded `rewound`.
- L2.3 Source = other record: new record from prefix; source unchanged (also on failure), recency renewed.
- L2.4 Supersede at store time, not before: failed request leaves old record; superseded record usable with points until room is needed.
- L2.5 Prefix conversion (compact/hot -> floor or compact) layer by layer, charged before, fenced, never reachable half done, never via full-length floor. Injected failure at each layer: source intact or dropped with reason.

## Scope 3 — roots
- L3.1 Last record holding a materialised root dropped or cut below it -> root left as compact record if fits without dropping another chat; ranked like a chat; used when a request starts from it (renews recency). No promise for uncaptured prefix.

## Scope 4 — drop order
- L4.1 Slot needed: LRU idle hot chat compacted; if room costs a more recently used record, drop that chat itself.
- L4.2 Memory needed order: (a) allocator cache, (b) superseded, (c) compact idle hot LRU where it saves, (d) drop whole records chats+roots LRU, hot or parked. Requesting chat's restore source and running request never dropped; own old record only last (recorded). Rewind points never dropped for room.
- L4.3 Compaction that finds no room drops own chat only if (d) names it. Compaction and leaving a root do not renew recency. Hot chat dropped directly when compaction saves nothing.
- L4.4 Every loss carries a reason code (evicted, rewound, conversion_failed, abnormal_exit, reset) — T3.

## Scope 6 — chat ids
- L6.1 id from header/body/metadata reaches pool.select(chat_id=). Content picks longest over ALL records regardless of id; id decides only whether chosen record is the chat's own (same stored id, or lineage rule when no id).
- L6.2 Longer match in other chat's record: copied, never cut. Next turn of BOTH chats keep their reuse, also when the request fails.
- L6.3 Wrong/reused/missing id never yields state of other tokens (T1). One id for two chats may cut the other's record, with `rewound` recorded.
- L6.4 HTTP header -> select(chat_id=) path (implementer says untested).

## Scope 8 — order of checks
- L8.1 Canonical replay checks write limit before making room: over-long replay drops no chat; limit undeterminable (nested layout) -> no replay; remainder per scope 1.

## Cross
- X1 APC off: nothing changes (legacy route, imports, outputs).
- X2 Limit respected at every request (T4) under tight limit; never crossed by conversions (charged before).
- X3 Reuse >= legacy session cache on same scripts where memory suffices (T5): edit two user turns back after enough turns to fill points, hot and parked; edit between points on non-recurrent layout; regenerate; branch & return; two chats shared system prompt; missing id; swap.
- X4 Dispatch side: kinds of captures, refused replay (implementer gaps).
- X5 Randomised schedule oracle (fixed seeds): records' state == cold computation of tokens; one backing per record; no lost chat without reason; limit; reuse >= legacy-model.
- X6 Boundaries: n==point, b==0, b==n, b beyond, empty chat, id empty string/None, ids shared; failure at each conversion layer index incl. first/last; cancel before/after first write.
- X7 Retired stage-1 tests: check each against the spec line it names.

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
