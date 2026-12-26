# Check report 3: the whole M87 stage 2 change at `ece0a94f`

Verdict: **merge**. I found no blocker or major defect under the supported conditions. Residuals are listed below.

## What ran

- `mlx_vlm/tests/m87s2_checker` (my earlier tests, committed): 337 passed, 40 s. None needed amendment. `../CC/tests/test_m87s2_dbg_c.py` is an emptied scratch file.
- `../CC/tests/test_m87s2_check_e.py` (new) on `ece0a94f`, `-n 4`: 314 passed, 0 failed, 15 s.
- Parent runs used `../CC/run_parent.py p1|p2` with `-n 0`. It execs the parent's `apc_serial.py`, `apc_admission.py` and `server/generation.py` over the live modules. p1 is `0ccda400` and p2 is `e9684c3d`. A first run under `-n 4` silently used the live code (xdist workers do not get the override), so I discarded it and reran with `-n 0`.
- I did not re-run the implementer's full regression set at HEAD. I ran only the named fork tests against the parents.
- No server, router, real-weights model or Docker was started. Ports 8000, 8091 and 8092 were untouched.
- Nothing was measured on GPU.

## Per fix: verified by which test (fails on the parent, passes now)

| # | Fix | Test (fork's own unless marked) | Parent result |
|---|---|---|---|
| a | A chat that waited is served from its record | `test_a_chat_that_waited_for_a_row_is_served_from_its_record` | p1: FAILED |
| b | The allocator cache is held in every window | `test_the_allocator_cache_is_held_down_in_every_window_of_a_request` | p1: FAILED (cache limit 0 in the prefill window) |
| 1 | The pinned (TurboQuant) charge, plus the host-fallback lone row | `test_rows_of_either_layout_stay_within_their_charges` (16 params) | p2: all 16 failed. The `-False` params fail on the missing `pinned_floor_bytes` layout. A `-True` sample failed on the real peak, `('settle', 13719022, 9959282, 2)` against the floor 4719904. |
| 2 | A paused continuation is charged like new work | `test_a_continuation_paused_before_its_first_token_is_charged_like_new_work` | p2: FAILED (`224 == 0`) |
| 3 | A dropped record's points are freed before the next victim, and `reclaimable` promises no shared points | `test_a_dropped_records_points_are_gone_before_the_next_victim`, `test_reclaimable_promises_no_point_a_staying_record_shares` | p2: both FAILED (three chats evicted; promised 4456640, freed 2359488) |
| 4 | Roots are kept under pressure | `test_a_root_is_left_when_memory_is_short_and_it_fits_in_its_owners_place`, `test_a_root_is_not_left_where_the_request_would_then_not_fit`, `test_a_cut_leaves_no_root_the_admitted_charge_would_not_fit_beside`, `test_an_edit_below_a_root_passes_the_admitted_charge` | p2: all FAILED |
| 5 | `end_request` fails at a cut with any exception | `test_a_failed_cut_at_the_end_of_a_turn_leaves_no_record_to_match` | p2: FAILED (RuntimeError escapes) |
| 6 | `_Route.copy` renews its source's recency when the copy fails | `test_a_copy_that_fails_renews_its_source` | p2: FAILED |

Notes:
- On p2 the 9 fork tests for fixes 2 to 6 failed and the guard `test_a_root_whose_conversion_does_not_fit_is_not_left` passed, as a guard should.
- `test_a_chat_cancelled_while_it_waits_leaves_nothing_behind` passed on p1, so it is a guard only.
- Sensitivity of my own file against p2: 66 failed, 248 passed. The failures are the pinned unit tests (p2 has no pinned layout), 52 of the 80 `reclaimable` seeds, and `test_a_cut_that_fails_in_any_way_leaves_nothing_reachable[live-*]`. Not every seed bites. The pinned randomised schedule and the `_leave_root` property test passed on p2 as well. They hold at HEAD, but they are not proof of fixes 1 and 4 on their own. The fork's directed tests above are the fail-before evidence for those.

## Tests added (`../CC/tests/test_m87s2_check_e.py`, 314 tests)

- Randomised schedule with a pinned part: `test_a_pinned_layout_never_passes_the_limit_after_an_admission`, 120 cases (limit fraction 1.0 and 0.5, seeds 0 to 59). The engine is modelled as measured: a join adds scratch of the new group's pinned floors, and a filter leaving m rows adds (2m+1)P. The true size never exceeds the limit after an admission. It also checks:
  - no hang, and one terminal per request;
  - no charges or lingering entries left;
  - `pool.pending() == 0`, `_saved_cache_limit is None`, `pool.outside` empty and no open windows.
- `test_the_pinned_model_is_not_vacuous`: a charge cut by one floor does cross the limit in some seed.
- Ledger unit tests: pinned conservation as a group shrinks and takes new rows; a third row that fits alone waits and is then served; a layout without a pinned part is charged as before.
- `reclaimable` never exceeds what dropping everything frees (80 random pools, with roots, superseded records and shared points).
- A root never costs a chat or a request (60 seeds, with and without `_leave_root`).
- A failed cut leaves nothing reachable (mode before, after or after-corrupted, on the live route and on the copy route).
- A shared point survives a dropped victim.
- `outside` state machine: the cache limit is held while any window is open and restored after (40 seeds).
- A waited request that the pool refuses leaves the limit restored.
- The batch engine gets no APC manager under the serial policy (scope 7).
- A tower that cannot fit is refused and drops no chat (`dispatch._charge_towers`).

## Findings

None at blocker or major severity. Two minor items and the residuals:

1. **Minor, not reproduced:** `_end_inline` (`mlx_vlm/server/generation.py`) returns without `retire` when `held.charge is None`. If a pool-served waited chat's `_serial_text_apc` becomes None before that point, its `_Admitted` stays in `pool.outside` and the cache limit stays held. It needs a configuration change in the middle of a request, which is outside the supported conditions. I did not turn it into a test.
2. **Minor, over-charge only:** the continuation's checkpoint tuple `kw` may carry `pixel_values`. `charge_for(inputs=kw)` then charges the towers again on resume. This costs capacity (waits), not safety. I checked it by reading the code only.

## Residuals

- The pinned price reserves the filter's peak for the group's whole life, so a 3-row group is charged 7P. The implementer disclosed this. It costs capacity (waits, not refusals).
- The host-fallback term (16 B/element) was measured only on the CPU tiny model, and nothing was measured on GPU.
- The pinned randomised model is my reading of the measured engine. A real-GPU run could differ.

## Spec behaviour with no fork test, now covered

- Scope 7: no APC manager on the batch engine under the serial policy.
- A refused tower charge drops no chat.
- The `outside` lifecycle: the limit is held while any window is open and restored after, including when a waited request is refused.

## Verdict

**Merge.** Every one of the eight fixes has a test that fails on its parent and passes now. The new randomised and property tests (314) pass at `ece0a94f`. The two minor items above need no change before merge.
