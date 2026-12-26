# Check report 2: M87 stage 2, Part S (the witness), candidate-2

Scope as briefed: re-check findings 1 to 5, look for defects the fix introduced. The implementer's runs were not repeated.
Files read: `../S/fix1-witness.diff`, `../S/fix1-served.diff`, the hook, `../S/fix1-report.md`. Mine: only `../SC/`.

## Verdict: MERGE

Findings 1 to 5 hold. I found no defect introduced by the fix that reproduces on the tiny model. Three residual risks need the first served run to settle (section 4).

## 1. Per finding

| # | Holds? | Test (first-round test unchanged) and reading |
|---|---|---|
| 1 | **Holds** | `test_a_row_damaged_while_the_pool_stores_the_turn_is_seen` and `test_a_later_recurrent_state_kept_by_the_retire_cut_is_seen` failed on candidate-1 and pass now. The retire-cut test keeps its control (the seeded fault changes the stored state). |
| 2 | **Holds** | `test_a_restore_equal_to_a_damaged_second_copy_still_fails` passes now. |
| 3 | **Holds** | `test_a_warm_cancelled_request_without_a_witness_row_fails` passes now. |
| 4 | **Holds** | `test_position_and_random_state_are_put_back` passes now. |
| 5 | **Holds** | `test_the_hook_recognises_the_worker_command_line` passes, 6 of 6 cases. |
| 6 | Declined | I accept it: all copies of a key must now agree, so the credited way is that of an equal state. |

Reading, for the three questions of the brief:

- **Does the decode-end copy come before anything the pool touches the cache?** Yes. `_end_pre` (`m87_s2_witness.py`, the `end_request` wrapper) calls `take_end` before `real end_request`, which is where `_store`, `_capture_retained`, `evict_for_count` and the unfinished-path `cut_layers` run. `on_end` copies nothing. The copy is guarded by the lease's `written`, `uncached` and `unfinished` fields and by `completed`. If the pool then stores something else, no record holds the copy's key: it is swept and the restore reports `missing`, which is a FAIL.
- **Is the replay's flaw carried to the restore?** Yes. The `canonical_prefill` argument is wrapped. When it is called, the cut cache is compared bit for bit with every copy of the prompt-end key. The differences ride on the replay-end copy as `flaw`, and a restore from a flawed copy is never equal. `retire_turn` also compares the stored prompt end when no replay runs (`out == boundary`). The verdict fails on any unequal `cut` entry. The first-round retire test, run against this, fails the cut and the restore as intended.
- **Can a restore still pass on a state that differs from what its writing run held?** Not through the paths I could reach:
  - A capture point is copied from the live cache at capture.
  - A decode end is copied before `end_request`.
  - A replay end is copied as the replay returns, and the cut before it is checked.
  - The unfinished-turn cut in `end_request` is caught at the next restore against the capture copy.
  - Several copies of one key must be equal to each other.
  - What stays outside the witness: anything the pool or the generator does to the cache between the end of generation and `end_request`, such as the retire shrink (`_SESSION_SHRINK_ON_RETIRE`). That is in the code under test and in no copy. I did not trace it.

## 2. Defects the fix could have introduced

All of these use the tiny worker and compare a witnessed run with the same run without the witness.

| Probe | Test | Result |
|---|---|---|
| `canonical_prefill` arguments, return value, exception | `test_canonical_prefill_passes_arguments_result_and_exception_through` | Same ids, same return value, same keyword names seen from the pool. A replay that raises reaches the pool, which cuts back. Answers and starts are equal to the unwitnessed run. No fault entry, no bad row. A `cut` entry `the stored prompt end` is emitted and equal. **Holds.** |
| Turn whose retention failed | the same test (the seeded replay failure) | No false FAIL. The later restore is equal. |
| Uncached request | `test_an_uncached_request_is_served_and_leaves_no_fault_or_bad_row` | Same starts and answers as without the witness. No fault, no bad row. |
| Cancel before the route line (select returns `(None, 0)`) | `test_a_cancel_before_the_route_line_is_not_a_fault_and_changes_nothing` | Same observations as without the witness. No fault, no bad row. I did not assert that the select entry for that request carries no check; the test shows only that nothing breaks. |
| Two writes of one key by different prefill chunks | `test_two_writes_of_one_key_that_differ_in_the_last_bit_fail_by_design` (class N, documents the rule) | A stand-in for a one-ulp difference FAILs the row, as fix 2 specifies. **Not shown with real chunking:** I could not make a second independent write of a key on the tiny server, because the pool restores instead of writing again, and copies are swept when no record holds them. Whether two real writes are bit-equal at size is unknown (open item 1 of the implementer, which I share). |
| Verdict: a cancelled request with no recorded start | `test_a_cancelled_request_whose_start_is_missing_is_void_not_pass` | VOID or FAIL, named. |
| Verdict: an unequal `cut` entry | `test_a_cut_entry_that_differs_fails_the_verdict` | FAIL. |
| Verdict: clean run still PASS | `test_a_missing_cut_entry_is_not_required_when_no_retire_ran` | PASS. |

## 3. Tests added, amended, withdrawn

`../SC/tests/test_m87_s2_witness_check.py`: fork interpreter **25 passed, 1 skipped** (the withdrawn test); stack interpreter (`.venv-bench`) **13 passed, 13 skipped** (the skips are the worker-side tests). Each file run was repeated once after the last edit with the same result.

- **Added (7):** the seven in section 2 (two of them verdict-side, class N or I). One further verdict-side test, `test_a_witnessed_record_is_refused_as_its_own_twin`, is unchanged from round 1.
- **Amended:** the `summary` helper (it hid missing rows with a `KeyError`; it now reports `reason`).
- **Withdrawn as evidence:** `test_the_check_leaves_the_pools_memory_readings_as_found` is now skipped. The tiny worker harness replaces `mx.get_active_memory` and `mx.get_cache_memory` with constants (`test_native_retention_capacity._worker`), so the test compared nothing. **My round-1 statement that the memory readings "passed on the tiny model" was therefore empty; question d on memory is unchecked, not clean.**
- **A mistake of mine, found and fixed:** my first version of the new tests left the witness's `select` wrapper installed on the pool class after they ended (my patch undid after the witness uninstalled). That made a later test fail order-dependently. The cause was in my test, not in the candidate. The patch now undoes at the end of the plan, and the full file is stable.

## 4. New findings

None reproduced. Risks, in order:

1. **minor, unproven. All copies of a key must be bit-equal** (`Witness.check`, `Witness.check_cut`). If two independent writes of one key (other prefill chunking) differ in the last bit on the real GPU, a good pool FAILs, and so does the cut check. The `reason` names it. The first served run will show it. If it fires, the decision is the operator's: the instrument cannot tell which write is the source's.
2. **minor. Cancelled requests on any apc arm now need their route line** (`m87_s2_served.py`, `serve`). A cancel that lands before select would give a harness fault where it did not before. The cancel is sent after `CANCEL_AFTER_CHUNKS` chunks, so the line should exist. Older unwitnessed twins lack `routes` on cancelled rows and give VOID, as the implementer notes.
3. **minor. Memory at size.** `check` now holds the device copy of each copy of a key one after another and still never calls `clear_cache`. I could not measure it (the harness stubs the readings).

## 5. What I could not check

- Real size: memory effects, bit-equality of two real writes of one key, timing.
- The code between the end of generation and `end_request` (shrink on retire and similar).
- Video, audio and nested caches.
- That the cancelled-before-route test truly exercised a select that returned early; it shows no fault and no change, not which branch ran.
- The lane fingerprint and approvals the implementer refreshed.
- The implementer's own runs, as briefed.
