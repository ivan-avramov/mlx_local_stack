# Check report 2, slice A, after fix round 1 (candidate-1.diff + fix1.diff, spec v0.7)

Test file: `../AC/tests/test_m87s2_check_a.py` (61 tests). Run: `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 ../AC/tests/test_m87s2_check_a.py` -> **1 failed, 60 passed in ~5 s**. The one failure is a defect I report (F3, minor). I also ran the implementer's `mlx_vlm/tests/test_m87s2_fix1.py` in my copy: 18 passed. `mlx_vlm` resolved to my copy (asserted in the file). Credited and not repeated: the implementer's 760 / 2750 / 9 runs, style and audits; the designer's third-copy run.

An earlier attempt at this delivery was killed by the session ending before it produced a result; nothing from it is relied on.

## Per fix

| fix | holds? | test that fails on the candidate and passes now | basis |
|---|---|---|---|
| A-F1 anchor is a point on every turn | **holds** (asymmetric: exact; symmetric: see D1) | implementer's `test_reuse_starts_at_the_anchor_and_the_prefill_cuts_where_legacy_cuts[...]` (4 variants), credited: I read it, it runs HTTP -> worker -> `stream_generate` on the tiny hybrid model on both routes, and my control `test_control_the_implementers_anchor_test_fails_when_the_anchor_is_no_point` shows it fails when the anchor never becomes a point | candidate-failure: the implementer's proof run (20 failures on the candidate's production files), not repeated by me |
| A-F2 a capture adds no cut | **holds**, also at a prefill step that is not the harness's | implementer's width comparison (same test, credited), plus mine: `test_forward_widths_equal_legacy_at_a_non_default_prefill_step[asymmetric/symmetric x 40/97]` (legacy and pool with the same step: widths and tokens equal at an equal start, reuse never lower, cold chunks never end on an interval target) | candidate-failure for the widths: implementer's proof run; I could not re-create the candidate's cuts by a patch |
| A-F3 an optional point never costs a record | **holds** | my first-delivery `test_an_optional_capture_never_evicts_another_chats_record[interval/divergence]`: failed on the candidate, now passes; plus new `test_a_capture_of_several_kinds_with_short_room_follows_its_most_demanding_kind` ({interval, divergence}: skipped, nothing dropped; {interval, anchor}: may make room; unknown kind raises before anything is stored); implementer's four restored stage 1 tests credited (pool level, read) | measured |
| A-F4 report: `records`, `kv_backings`, loss `chat_id`, kind `branch` | **holds, one weak instrument** (F3) | the randomised schedule now checks after every request: `snapshot()["records"]` against the pool's own records (count, `chat_id`, `tokens`, kind), distinct KV buffers (`leaf.keys`/`values`) across records, every vanished record has a loss carrying the chat id it had; `test_control_a_loss_without_its_chat_id_is_caught`; `test_the_branch_kind_through_every_conversion` (edit -> branch, compaction, supersede, return to the superseded record, drop of a chat and of a branch name their ids); implementer's end-to-end memory line and `/metrics` test, credited | the candidate has no `records`/`chat_id` at all, so the new tests cannot pass on it |
| A-F5 one boundary, all kinds | **holds** | implementer's pool test and `test_one_boundary_scheduled_as_several_kinds_gets_them_all` (through dispatch), credited; my control `test_control_the_implementers_kinds_test_fails_when_only_one_kind_is_kept` shows it fails with one kind per boundary; mine: several kinds in one capture above | |
| A-F6 test gaps | **holds** | implementer's HTTP-to-`select(chat_id=)` test (header, body field, metadata, none), refused-replay dispatch test (both ways), restore-source protection test: credited after reading; my own `test_the_restore_source_is_never_dropped_for_the_requests_own_capture` (first delivery) still passes | the implementer's own sensitivity breaks (not repeated) |

## Defects the fixes could have introduced, checked

- **Boundary of an optional point is the state it holds.** `test_optional_points_hold_the_state_of_their_own_boundary[40/64/97/256]`: two turns of one chat, interval 64, anchor, targets inside one chunk (steps 97, 256), a target equal to a stop (steps 40, 64), warm turn with targets below the reused prefix; every stored rewind point's recurrent state equals a cold forward of its boundary (tolerance 2e-3). Control `test_control_a_point_taken_from_a_stale_state_is_caught` shows the oracle can fail. Both `capture` and `exact_checkpoint` also refuse a boundary that differs from the cache offset (read in code), so a wrong boundary can only be a missing point, never a wrong one.
- **A point moved down is never the state of its planned place:** the point is labelled with the kinds of the places it stands for but sits at its own, exact boundary (code and the test above). Effect on reuse only (see D1).
- **Cancel in between:** `test_a_cancel_between_stops_stores_no_point` (pool level).
- **`branch` flag, `records`, loss `chat_id`:** schedule and branch test above, 240 further seeds in a one-off sweep (60 seeds x hybrid/KV-only x ample/tight+faults, 40 requests each) with the same checks: 0 failures (the sweep script is not kept in the test file).
- **Reuse against the legacy cache:** the ample-memory schedule keeps a model of the legacy session cache per chat id (retained state and prompt end, cleared on cancel/error) and asserts APC's start is never below it, besides the existing "equals the longest usable boundary of all records" check. 24 + 12 seeds in the file, 0 failures.

## Findings

**F3 (minor) — `kv_backings` cannot see sharing.** `mlx_vlm/apc_serial.py` `snapshot()` (the `"kv_backings"` entry): `len({id(r.layers) for r in held})` counts distinct *list objects*. Scenario under supported conditions: any bug that leaves two records on the same leaf caches in different lists reports `kv_backings == record_count`, which is exactly the criterion 3 check ("distinct KV backings ... as many as its records") it is meant to fail. Reproduced: `test_kv_backings_counts_buffers_not_lists` fails (2 != 1). No real sharing exists today (my schedule checks the leaf buffers: none found); the defect is in the instrument. Fix: count distinct leaf cache objects or their key/value buffers.

**D1 (deviation, accepted by the designer's ruling) — symmetric templates.** The anchor is taken at the last stop at or before it or not at all (no stop before it: a short cold prompt in one chunk). Scope 1 says the anchor is captured on every turn; here it is not always captured, and a second chat with the same system prompt can start cold on a symmetric template (as legacy does). Not a finding under the ruling; reuse was never below legacy's in any run of mine.

**Observations, no test, not claimed as defects:**
- O5: the legacy cached path takes its prefill step from `get_prefill_step_size()` (the environment), the pool route from the worker's `prefill_step_size` (`server/generation.py` ~2804); a worker configured with a non-default step but without the environment variable chunks differently on the two routes. It predates this change (the line is in the base) and matters only when the two values differ; my width test sets both.
- O6: the `serial_prefix_limit` truncation and the `serial_prefill_admission` step cap, named by the implementer as possible width differences, were not exercised by me either.

## Tests added, amended, withdrawn

- **Inverted** (not just withdrawn): `test_a_request_without_an_id_does_not_continue_a_record_stored_under_one` replaces `..._continues_the_hot_record_stored_under_an_id`, per scope 6 v0.7 and the designer's disposition of F2. It asserts a copy and an untouched id'd record; passes.
- **Added** (all pass except F3's): `test_optional_points_hold_the_state_of_their_own_boundary[4]`, `test_a_cancel_between_stops_stores_no_point`, `test_forward_widths_equal_legacy_at_a_non_default_prefill_step[4]`, `test_the_branch_kind_through_every_conversion`, `test_a_capture_of_several_kinds_with_short_room_follows_its_most_demanding_kind`, four controls (`..._anchor_is_no_point`, `..._only_one_kind_is_kept`, `..._stale_state_is_caught`, `..._loss_without_its_chat_id_is_caught`), `test_kv_backings_counts_buffers_not_lists` (**fails: F3**).
- **Amended:** the randomised harness (report checks, loss chat ids, KV buffer identity, legacy model); an unused `or True` assertion removed.
- First-delivery tests unchanged: the two optional-capture defect tests now pass; the restore-source, superseded-record, id-path and control tests still pass.

## What I could not check

- Image spans that cannot be split, media, TQ4 and nested layouts at the end-to-end level (the tiny worker is a text-only hybrid fp16 model); real weights; MTP/speculative prefill paths in `generate_step`; the batch route and concurrency.
- That the fix's A-F2 width test fails on the candidate: I rely on the implementer's proof run; the other two end-to-end tests I showed to be sensitive by control patches.
- `serial_prefix_limit` and `serial_prefill_admission` (O6).
- With APC off: I checked the diff by reading (the non-pool branches of `dispatch.py` and `ar.py` are unchanged; `_serial_optional_checkpoints` is only set under the pool) and the legacy arm of the width tests; I did not rerun the 2750-test set (credited).

## Verdict

**Fix then merge**, one small fix: F3, make `kv_backings` count distinct leaf buffers (my test then passes). All six adopted fixes hold; no wrong state, no lost chat without a reason, no limit crossing and no reuse below the legacy model was found in about 11,000 randomised requests (about 1,600 in the file, 9,600 in the one-off sweep), and the designer's ruling on symmetric anchors is respected (D1). If the designer rules F3 out of scope for this round, the rest can merge as is.
