# M87 stage 2, slice A: implementation report

The copy is `m87s2/impl` on branch `m87/stage2`, based on `35e8367c`. Nothing is committed. This slice covers spec scopes 1, 2, 3, 4, 6 and 8, for text chats.

## Files

Production code (+1442 / −1297 lines):

- `mlx_vlm/apc_serial.py` (changed): stage 1's warm classes, `HotSlot`, interior checkpoints, parked ranks, `eviction_order`, `interior_rank` and `compact_slot` are gone. In their place:
  - rewind points: `capture_point`, `cut_layers`, `prefix_layers`, `kept_points`, and leaf walking with `cache_leaves`;
  - `ChatRecord`, one per chat;
  - the pool's record routing (`_Route.own/move/copy/cold`);
  - `make_room` (scope 4's order), `evict_for_count`, `_leave_root` (scope 3), `end_request`/`_store` (what a turn leaves), `retire_turn` and `admit_replay` (scope 8).
- `mlx_vlm/apc.py` (changed, removals only): `store_parked`, `_serial_loss`, the entry fields `parked/chat/prompt_end/used`, and the pool branches in `_store_serial_exact` and `_evict_idle_locked`. With no pool attached, the code is the same as before stage 1.
- `mlx_vlm/apc_coordinator.py` (changed): with a pool attached, `checkpoint_lengths` takes the divergence from `pool.divergence`.
- `mlx_vlm/generate/dispatch.py` (changed):
  - The chat id is passed to `select`.
  - Each scheduled capture becomes a point of its kind (divergence, anchor, prompt_end, interval).
  - `mark_unfinished` replaces `clear()` under the pool at the cancel, error and offset-mismatch sites.
  - Under the pool, `retire_turn` replaces `_retire_asymmetric_session`.
  - The replay goes through `admit_replay`; a refused replay retires the turn at its prompt end.
  - The legacy branches are unchanged.
- `mlx_vlm/generate/ar.py` (changed): the prompt-end state also becomes a point (`_serial_point_capture`) at the 3 prompt-end capture sites.
- `mlx_vlm/server/generation.py` (changed): `GenerationArguments.serial_chat_id` is passed to `_serial_chat_id`.
- `mlx_vlm/server/openai.py` (changed): the resolved chat id goes into `gen_args.serial_chat_id`.

Tests (+643 lines new, +483 / −2164 lines in stage 1 files):

- `mlx_vlm/tests/test_m87s2_records.py` (added, 34 tests): the two traces, the seven trap tests and one test per scope behaviour.
- `mlx_vlm/tests/test_m87s1_pool.py`, `test_m87s1_fix4.py`, `test_m87s1_fix5.py`, `test_m87s1_fix6.py`, `test_m87s1_conversions.py`, `test_m87s1_server.py` (changed): helpers moved to records; tests retired or changed as listed below.
- `mlx_vlm/tests/m87s1_checker/test_checker_config.py`, `test_checker_pool.py`, `test_checker_round4.py`, `test_checker_round5.py`, `test_checker_round8.py` (changed); `test_checker_round9.py` (deleted). **Please read the first item under "What could not be satisfied" about this.**
- `mlx_vlm/tests/test_m87s2_a1.py`: not changed.

## Data model in ten lines

1. `ChatRecord` = token ids + ONE KV backing (a hot `PromptCacheState` floor, or a compact copy) + `points` keyed by boundary.
2. `RewindPoint` = boundary + a copy of every non-trimmable recurrent leaf's `__dict__` (nested `CacheList` leaves included) + kinds + `used`. It holds no KV, is immutable, and records made from a prefix share it.
3. A cut trims each trimmable leaf with its own `trim` and restores each recurrent leaf from the point, leaf by leaf (A1). A layout with no recurrent leaf can be cut at any boundary.
4. `kept_points`: the last 3 retained points, the latest anchor, prompt end and divergence, any root points, then interval points newest first, up to `RECORD_POINTS = 8`.
5. A record also carries `chat_id` (the id it was stored under), `superseded`, `root`, `roots` (boundaries it shares with other records) and `last_used`.
6. Routing takes the longest usable boundary over all records, then breaks ties as stage 1 did: hot, then keeps its tail, then MRU. `owns()` decides between "own" and "other".
7. Own record: hot → cut in place; compact → moved and cut. Below the prompt end, the old record is kept as a compact branch if that drops nothing; otherwise the loss is recorded as `rewound`.
8. Other record: a new record is made from the prefix (layer by layer), with the points at or below the cut. The source is untouched and its recency is renewed.
9. `SerialLease` = what one request holds: its record, route, source, branch, the moved record's original boundary (`origin`) and the cache it writes (`cache`).
10. One threshold. `make_room` runs (a)–(d), `evict_for_count` enforces `apc_max_hot`, and `_store` supersedes the old record at the moment the new one is stored.

## Scope items: where they are implemented and which test covers them

**Scope 1: one KV copy per chat.**
- Code:
  - `apc_serial.capture` turns every capture into a rewind point on the record.
  - Points are copied through `capture_point` / `_copy_tree`.
  - `kept_points`; `_compacted` keeps the points; `move` and `_expanded` keep them.
  - `_Route._cut_to` drops the points above the cut; `copy` takes the points at or below it.
  - `_usable` allows any cut when there are no recurrent leaves.
- What a turn leaves:
  - `end_request` and `_store` (completed, unwritten, unfinished);
  - `retire_turn` (planned boundary, echo, echo that fails, no point);
  - `admit_replay` refused → prompt end.
- Tests in `test_m87s2_records.py`:
  - `test_the_success_trace` (one backing, no copy, points survive compaction and expansion);
  - `test_kept_points_follow_the_legacy_boundaries_then_newest`;
  - `test_a_nested_cache_list_is_captured_and_cut_leaf_by_leaf` (with a negative control);
  - `test_an_edit_between_points_on_a_kv_only_layout_is_any_cut`;
  - `test_a_cancel_after_the_first_write_leaves_the_latest_prompt_end[live|apc|copy|cold]`;
  - `test_what_a_retired_turn_leaves_for_the_next_request[echo|echo_fails|no_replay|no_point]` (including an echo that diverges earlier than planned).
  - Also `test_m87s1_pool.py::test_abnormal_exit_with_no_prompt_end_below_drops_the_chat`.

**Scope 2: routing.**
- Code:
  - `SerialSlotPool.select`, `_candidates` and `_Candidate.key`;
  - `_Route.own` (in place, kept branch, or `rewound`), `move` and `copy` (`prefix_layers`, layer by layer, charged first, never through a full-length floor);
  - `_store` supersedes the old record; `make_room` (b) drops superseded records.
- Tests:
  - `test_the_success_trace`, `test_the_failure_trace`;
  - `test_a_failed_request_leaves_the_chats_old_record_in_place[unwritten|error_before_any_point]`;
  - `test_a_failed_conversion_at_any_layer[move|copy × 0|1|2]`;
  - `test_superseded_records_are_dropped_first`.

**Scope 3: roots survive their owner.**
- Code: `_leave_root`, called from `_drop` and from `own`/`move` when a cut goes below a root.
- Tests: `test_a_root_is_served_after_the_chats_that_shared_it_are_dropped`, `test_dropping_compacting_or_leaving_a_root_renews_no_recency`.

**Scope 4: drop order.**
- Code:
  - `make_room` (a)–(d) with a feasibility check first;
  - `_drop_order` (LRU; the requesting chat's own old record last);
  - `evict_for_count`: room may only come from records older than the victim, otherwise the victim itself is dropped;
  - `_compacted` and `_leave_root` renew no recency.
- "Make room in scope 4's order" is one call: `pool.make_room(charge)`.
- Tests:
  - `test_slot_shortage_and_memory_shortage_at_once`;
  - `test_a_compaction_that_finds_no_room_drops_its_own_chat_only_as_scope_4d`;
  - `test_dropping_compacting_or_leaving_a_root_renews_no_recency`;
  - `test_the_requesting_chats_own_old_record_is_dropped_last`;
  - `test_a_hot_chat_whose_compaction_saves_nothing_is_dropped_directly`.

**Scope 6: chat-id hints.**
- Code:
  - The id travels `openai.py` → `GenerationArguments.serial_chat_id` → `_serial_chat_id` → `select(chat_id=)`.
  - `owns()` decides ownership only after the content match has been chosen.
  - Identity is asked per boundary in `identical_below`; scope 5 adds media there.
- Tests:
  - `test_a_longer_match_in_another_chats_record_is_copied_never_cut[Z|None]`;
  - `test_the_id_alone_never_makes_or_refuses_a_match`;
  - `test_one_id_for_two_conversations_rewinds_when_the_branch_cannot_be_kept`;
  - `test_a_chat_without_an_id_continues_its_own_record_by_moving_it`.

**Scope 8: order of checks.**
- Code:
  - `SerialSlotPool.admit_replay` checks the write limit before any room is made; `None` means no replay.
  - `dispatch.py` sets `canonical_ids = None` on refusal, so the turn retires at its prompt end.
  - `_canonical_replay_write_limit` returns None for nested layouts.
- Tests: `test_a_replay_checks_its_write_limit_before_it_makes_room`, `test_what_a_retired_turn_leaves_for_the_next_request[no_replay]`.

## Stage 1 tests retired or changed, with the spec line for each

**Retired by scope 1** ("Every capture becomes a rewind point on the chat's record, instead of a checkpoint with its own KV"). Interiors with their own KV no longer exist:
- `test_m87s1_pool.py::test_interior_expansion_stays_warm_and_an_edit_still_reuses_it`
- `test_m87s1_fix6.py`:
  - `test_the_run_shape_each_returning_chat_restores_its_own_prompt_end_interior`
  - `test_how_chat_and_prompt_end_are_recorded_on_an_entry`
  - `test_a_new_chat_restored_from_another_chats_interior_starts_its_own_lineage`
  - `test_an_edit_restored_from_an_interval_interior_is_a_branch`
  - `test_routes_from_the_latest_prompt_end_or_the_parked_entry_continue_the_lineage`
- `m87s1_checker/test_checker_round8.py`:
  - `test_two_full_chats_each_return_from_their_own_prompt_end`
  - `test_an_agentic_chat_rewinds_every_tool_turn_and_the_warm_chat_still_returns`
  - `test_a_canonical_continuation_restores_the_parked_entry`

What these covered is now covered by the success trace and the per-scope tests above.

**Retired by scope 4** ("This replaces stage 1's classes (C464) and L45's parked-entry priority"; "(d) drop whole records … least recently used first"; "Rewind points are not dropped to make room"):
- `test_m87s1_fix5.py`:
  - `test_a_third_long_chat_drops_interiors_before_the_returning_chats_parked_entry`
  - `test_eviction_order_is_by_class_then_age`
  - `test_the_managers_own_eviction_follows_the_class_order`
  - `test_a_restore_source_stays_protected_under_the_class_order`
- `test_m87s1_fix6.py`:
  - `test_negative_control_a_source_protected_for_the_whole_request_fails`
  - `test_negative_control_round5_class_order_loses_the_hot_chats_rewind_point`
  - `test_agentic_tool_turns_each_rewind_to_the_previous_prompt_end`
  - `test_the_active_chats_latest_prompt_end_is_dropped_after_the_other_chats`
  - `test_the_active_chats_latest_prompt_end_is_never_the_first_victim`
  - `test_negative_control_round5_order_drops_the_active_chats_rewind_point`
  - `test_a_canonical_continuation_restores_the_parked_entry_and_supersedes_its_prompt_end`
  - `test_negative_control_round5_order_keeps_the_superseded_prompt_end`
  - `test_a_fresh_chats_interval_capture_never_evicts_another_chats_prompt_end`
  - `test_a_threshold_bound_interval_capture_is_skipped_not_paid_for_with_a_parked_entry`
  - `test_negative_control_round5_order_lets_an_interval_capture_take_a_rewind_point`
  - `test_the_managers_idle_eviction_follows_the_value_order`
  - `test_branch_roots_are_the_last_of_class_1_on_every_path`
  - `test_two_agentic_chats_sharing_a_system_prefix_keep_their_rewind_points`
- `m87s1_checker/test_checker_round5.py`:
  - `test_the_pools_drop_takes_a_hot_chats_interior_before_an_older_parked_entry`
  - `test_the_managers_idle_eviction_takes_a_hot_chats_interior_first`
  - `test_the_capture_victim_loop_takes_a_hot_chats_interior_first`
  - `test_a_third_chat_does_not_cost_the_returning_chat_its_parked_entry_while_interiors_remain`
- `m87s1_checker/test_checker_round8.py`:
  - `test_a_fresh_chats_interval_capture_does_not_take_another_chats_prompt_end`
  - `test_the_managers_idle_eviction_takes_an_interval_interior_before_a_prompt_end`
  - `test_the_manager_capture_victim_loop_takes_an_interval_interior_before_a_prompt_end`
  - `test_a_new_chat_sharing_a_prefix_does_not_cost_the_sharing_chat_its_rewind_point`
- `m87s1_checker/test_checker_round9.py`: the whole file (10 functions, all C464 lineage and root class order).

**Retired by scope 4's slot rule** ("room for that is made as below, and if it would cost a more recently used record, that chat is dropped itself"). Stage 1 required that nothing be dropped:
- `test_m87s1_pool.py::test_a_count_driven_compaction_whose_staging_cannot_fit_drops_no_warm_entry`

**Changed because a spec line says otherwise:**
- `test_m87s1_server.py::test_a_cancel_on_either_side_of_the_first_write[after_first_write]`: the slot now ends at its prompt end and no `abnormal_exit` is recorded (scope 1: "after a cancel or an error past the first write, the latest prompt end").
- `test_m87s1_pool.py::test_abnormal_exit_after_first_write_invalidates_only_the_leased_slot` and `test_zero_token_path_after_first_write_is_an_abnormal_exit`: same line. A new test, `test_abnormal_exit_with_no_prompt_end_below_drops_the_chat`, keeps the reason code reachable ("Only when no such state exists is the record dropped, with a reason").
- `test_m87s1_pool.py::test_a_working_set_need_that_cannot_fit_leaves_the_slot_and_goes_cold`: now cold with `(20, "evicted")` (scope 4 (d)).
- `m87s1_checker/test_checker_config.py::test_duplicate_bytes_counts_interior_prefixes_of_hot_chats_not_parked_entries`: duplicate bytes are 0 and `kv_backings == record_count` (scope 1).
- `test_m87s1_fix4.py`: `…larger_than_the_warm_budget…` became `test_a_capture_larger_than_the_room_evicts_nothing`, and the two `…stays_within_budget` tests became `…stays_within_the_limit`. There is no separate warm budget any more: one threshold (scope 4).

**Changed only in their helpers** (records instead of entries; `_compacted` instead of `compact_slot`; no `probe`/`restore_live`), with the same assertions: the other tests in `test_m87s1_pool.py`, `fix4`, `fix5`, `conversions`, `checker_pool`, `checker_round4`, `checker_round5`, and the kept parts (b) and (c) of `checker_round8`.

One assertion is a test artefact rather than a behaviour change: in `checker_pool`'s threshold schedule, a floor that is also `st.cache` was counted twice; it is now counted once.

## Commands run, with results

1. Regression set, `-n 4`, `--maxfail=10` (`test_m87s1_*.py`, `m87s1_checker`, `test_m87s2_a1.py`, `test_m87s2_records.py`, `test_apc*.py`, `test_session*.py`, `test_serial*.py`, `test_native_apc*.py`, `test_mtp_session_cancel.py`): **742 passed, 1 xfailed**.
   - The base gave 737 passed and 2 xfailed. The difference comes from the retired and added tests above; the second xfail was in the deleted `test_checker_round9.py`.
2. `test_m87s2_a1.py` + `test_m87s2_records.py`, `-n 4`: **69 passed in 34.5 s**. The second file alone takes about 1.5 s.
3. Second test set (`test_server.py`, `test_generate.py`, `test_snapshot.py`, `test_prompt_cache_lifetime.py`, `test_prompt_end_retention.py`, `test_kv_prealloc.py`), `-n 4`: **2750 passed, 24 skipped**, run after the last production edit.
4. `test_native_retention_capacity.py` in its own process: **9 passed**.
   - Before the last fix, 2 failed with "There is no Stream(cpu, N) in current thread".
   - On a scratch copy with HEAD's production files, all 9 passed, so the failures were mine.
   - Fixed in `_store` (see below).
5. `.venv/bin/python dev/ci.py style audits`:
   - The first run's style stage reformatted `apc_serial.py` (black) and autoflake removed unused imports. I checked each removal: `dispatch` imports in ported tests are no longer used, and `dataclass` is still imported, together with `field` and `replace`.
   - Re-runs: **style ok; audits 9 ok, 0 failed**, the last audit run after the final edits.
6. Sensitivity check: I reverted the `lease.cache` fix in `end_request` and `test_a_cancel_after_the_first_write_leaves_the_latest_prompt_end[apc|copy|cold]` failed (3 failures). The fix is restored.

## Two defects the new tests found, both fixed

- **Unfinished turns lost their record.** A cancel or error after the first write, on a copy, move or cold route, forgot the record instead of ending it at its prompt end. Only a finished turn publishes its cache on the state. The lease now carries the cache the request writes (`SerialLease.cache`, set at routing and at each capture).
- **A lazy TurboQuant view was left behind.** Measuring a TurboQuant leaf (`cache_nbytes` → `.state`) left a lazy cached view on the worker's stream, which another thread then could not read. `_store` now evaluates the stored record's leaf states.

## Choices where the spec leaves one (simpler option taken)

- With no id, ownership follows stage 1's lineage rule: a record with no id that is hot, or used at or above its latest prompt end. So a no-id compact record cut below its prompt end is copied, not moved and cut.
- "Below its latest prompt end" means boundary < record boundary and boundary ≤ `prompt_end()`.
- "If that drops no other chat" is `make_room(..., drops=False)`.
- A root is left only if it fits with no drops and without the room being made at that moment. Only the longest unheld root is left.
- A record with a non-trimmable leaf that is not an `ArraysCache` (for example a wrapped sliding window) is usable only at its retained boundary: A1 does not cover it.
- The retained point is captured without drops. A capture during prefill may make room in scope 4's order.
- A copy that was never written is discarded. An unfinished copy or cold record is stored at its prompt end.
- The route name for a prefix copy is `copy`. In the snapshot, `warm_interior_bytes` now means point bytes and `duplicate_bytes` is always 0; I added `record_count` and `kv_backings`.
- There is no separate warm budget. `warm_budget` remains a derived number for the manager and for health reporting.

## What could not be satisfied, or needs a decision

1. **`m87s1_checker/` was edited.** The brief says "the checker's test directory … read-only to the implementer". I read that as the *stage 2* checker's directory and treated `m87s1_checker` as stage 1 tests, which are "mine to replace" and part of the regression set.
   - I changed five of its files and deleted `test_checker_round9.py`.
   - If `m87s1_checker` is meant to be read-only, these edits have to be reverted. The tests that assert stage 1's classes, interiors and parked ranks then fail against this build, because scope 4 removes that behaviour; every retired test there is listed above with its spec line.
2. Scope 6's id path has no test from the HTTP header to `select(chat_id=)`. Only the pool side is tested.
3. Neither the dispatch mapping of capture kinds (divergence, anchor, prompt end) nor the dispatch side of the scope 8 refusal has its own test. They are covered only indirectly by the server and retention suites listed above.
4. `test_m87s2_a1.py` was not changed to use the production `capture_point`/`cut_layers`. It is optional in the brief; its negative control and sensitivity checks are intact.
5. I found no spec lines that contradict each other.
