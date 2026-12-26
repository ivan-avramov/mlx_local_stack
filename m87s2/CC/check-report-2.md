# Check report 2: M87 stage 2, slice C (fix round) and scope 4's drop order (`867bde7f`)

Copy at `867bde7f` with `joined-2.diff` staged (`apc_admission.py`, 11 lines of `generation.py`, `test_m87s2_admission.py`). I read the fix's brief and report, the new `apc_admission.py` in full, the generation hook points, spec v0.8 scope 4 and `git show 867bde7f`. I did not run the implementer's regression set or the dev audits. No server, model with real weights or Docker was started, and I touched no port.

**Run:** `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../CC/tests/test_m87s2_check_c.py ../CC/tests/test_m87s2_check_d.py` gives **237 passed** in 28 s.

## 1. My bound is refuted on the real allocator

I suggested in round 1 that held plus outstanding must reach 2(N+1)F. `test_a_real_join_peaks_above_my_round_one_bound_and_within_the_charges` reuses the implementer's `_Meter`, `_Client` and `_long_worker`. It joins two rows (8192-token floor; A runs 7672 tokens, B joins at A's token 7600) on the real engine and allocator. The worst interval peak is above 4F, so 2(N+1)F is not an upper bound for N=1. At every ledger interval the true peak is within the charges in force (and held checkpoints and lingering KV). The test passes. The implementer is right and my bound was too small: the step after a join holds the old buffers, the incoming one, the padded copy, the merged cache, its growth and the step's copy at once.

## 2. Per fix: the test that fails before and passes now

| fix | test | before (`68f451f3`) | now |
|---|---|---|---|
| 1 tower charge | `test_the_tower_charge_follows_the_served_towers_measured_peak[256..65536]` (7 cases, the designer's table, a bf16 fused tower of width 1152, depth 27, 16 heads) | Old `media_bytes` run from the old source: 0.42 GB at 1024 patches (**below** the 0.92 GB peak), 3.28 GB at 4096 (3.35×), 10.6 GB at 8160, 36.6 GB at 16000, 146 GB at 32640, 568 GB at 65536. It fails the lower bound at 256 and 1024 and the 3.5× bound from 4096 on. I ran it from `git show 68f451f3:...` in a scratch file, not through pytest. | pass (never below the peak, at most 3.5× from 1024 on) |
| 1 guards | `test_a_tower_that_holds_the_scores_is_still_charged_them` (scores charged when not fused); `test_tower_facts_of_the_real_served_towers_and_a_stale_cache` (the real qwen3_5 tower, which reuses qwen3_vl's `ensure_fused_sdpa` attention, reads as fused and 2 bytes in bf16; a dead module's cache entry under a reused `id` is not believed; a property tower is found) | These need `_fused_device` / `_tower_facts`, which do not exist on base. | pass |
| 2 lone row and join | `test_a_lone_row_is_charged_twice_what_it_peaks_at` (round 1, **unchanged**) | FAIL (524,672 against 262,336 plus a quarter) | pass |
| 2 join | `test_a_join_pays_for_itself_and_what_is_given_back_is_what_was_admitted` (all 6 orders of three rows' ends) | not a measured-before test | pass. Joiner charged above one floor. Charges in force sum to the admitted sum after every raise. None is negative. All released leaves no charge, no lingering and `outstanding() == 0`. |
| 2 real engine | `test_a_real_join_peaks_above...` (above) | cannot run on base (no `lingering`, charges a lone row 2F) | pass |
| 3 resume | `test_a_resume_is_not_charged_for_the_state_it_already_holds` (round 1, **unchanged**) | FAIL ("Insufficient memory for serial prefill", session disposed) | pass |

For items 2 and 3 on the real allocator I rely on the implementer's `test_rows_joined_at_different_times_stay_within_their_charges[4]` and `test_a_resumed_continuation_stays_within_what_it_is_charged[2]`, which I read but did not re-run. My test above is an independent check of the join; I wrote no independent real-allocator test for the resume.

## 3. Fake engine that models the measured transients

`_ModelRows` / `_ModelHost` (check_c) subclass the candidate's fake engine:
- Rows are real floor-sized arrays.
- The step after a join holds 2× the group plus 0.85× the padded copy.
- A merged group's every decode step holds a group-sized copy, and every 7th step a second one (a growth step).
- A row that leaves survivors leaves the removed row plus the group for one step (the lazy filter).
- These copies are real allocations, invisible to `engine_bytes`, as on the real engine.

The randomised schedule from round 1 runs on it: 160 seeds, cancels at each stage, start and engine failures, and a limit of 1.25 to 4.5 charges. The invariant is that the true size (pool, rows, copies) never passes the limit at a step, plus all the round-1 invariants.

All 160 seeds pass (`test_a_modelled_engine_never_passes_the_limit_after_an_admission[0..39]`, `test_a_modelled_engine_more_seeds[40..159]`).

The control `test_the_modelled_engine_does_hold_copies` shows the model bites: with every charge cut by two floors (and no other change) at least one of 12 seeds crosses the limit.

## 4. Looking for defects the fix introduced

| place | result |
|---|---|
| `lingering`: a leftover that never goes | Entries leave after 2 group steps or when the group has no row. `test_lingering_goes_after_two_steps_or_when_the_group_is_empty` shows a step that raised and cleared the group drops it, and that the version moves when it goes, so a waiter is retried. A group that returns under the same key counts the entry for at most 2 steps. `test_a_waiter_behind_lingering_kv_is_retried_and_served` (two waiters behind a leaving row) never waits for ever and is never refused with a row running. No defect. |
| `raises` | A peer that ends between `charge_for` and `decide`: the lift stays in the joiner's charge (conservative); nothing is applied to a gone charge (`test_a_raise_for_a_peer_that_ended...`). A raise is applied once (`charge.raises` cleared). The sums are conserved (§2). No negative charge. |
| `alone` against `nbytes` | `wait` uses what the request would carry alone. By construction a request that waits has `alone` fitting once the rows ended, and the retry builds a fresh charge with no peers, which equals `alone`. I found no wait-for-ever and no refusal with something running in any seed. |
| `holds` at bind | Counted once: before bind the checkpoint is in `resident()` and not in the charge; after bind it is in the engine bytes and in `holds`. No double count against the pool's own count. |
| A serial chat waiting on lingering KV | `serial_may_start` uses `charges or lingering`. Lingering exists only while survivors are in the group, so it never makes a chat wait with nothing running. Covered by the schedules (chats mixed in). |
| The version counter | Moves on admit, release and when lingering goes, so a waiter is retried. No case of a waiter that is not retried. |
| A second join while the first row is still prefilling | The first joiner is in `charges` and in the engine's prompt batch (`engine_bytes` counts both), so the second sees it as a peer. The modelled schedules include arrivals within one pass. Not exercised on the real engine beyond the implementer's 3-row cases. |
| `_tower_facts` cache by `id(module)` | Guarded by a weakref identity check (`cached[0]() is module`). Tested with a poisoned entry (§2). |
| A tower module reached through a property, or wrapped | A property is found (test). A tower in none of the five attribute names (`vision_tower`, `vision_model`, `visual`, `vision_encoder`, and for audio `audio_tower`, `audio_model`, `audio_encoder`, `audio`) has `module=None`: it reads as unfused with 4-byte activations, the safe side. |

**Observations, not defects:**
1. A fused/unfused call from a class whose source cannot be read falls to the safe side by design.
2. The fused-kernel head dimensions are `(64, 80, 128)` for a direct call, and `ensure_fused_sdpa` is accepted up to 128. A model with head dimension above 128 is charged scores.
3. Item 4 (`_serial_turn`'s bound) is left open by the implementer, with the reason given. I agree it is not a one-line bound.
4. The implementer's own residuals (the probe's first case 1.7% under, lone-row pause transient, three-row join about 1.7× over, workspace over-charge) stand. I did not chase them; the probe's first case is the only under-charge reported, and it is the tiny-workspace estimate rather than KV.

I found no defect introduced by the fix.

## 5. Scope 4's drop order (`867bde7f`) against v0.8

v0.8 says (d) drops "old branches kept after an edit first, however recent, then chats and roots alike, least recently used first". The slot rule says room for a compaction is never made "at the cost of a more recently used chat or root". The code is `_drop_order`: key `(own_old, not branch, last_used)`, and `older_than` lets a branch through whatever its recency. `evict_for_count` still uses `older_than=victim.last_used` for chats. That matches v0.8, and the own old record still comes last of all.

Tests in `test_m87s2_check_d.py` (6, all pass; none needed a change to the code). I did not run any on the pre-`867bde7f` tree, so none is a fails-before test:

| stated behaviour | test |
|---|---|
| two old branches | `test_two_old_branches_both_go_before_any_chat_then_least_recent_first`: both go first, the older first, then chats in recency |
| a branch the running request reads | `test_an_old_branch_the_running_request_reads_is_never_dropped`: the request's source is the branch (a copy at its point 50); it is never dropped, and no chat goes while another branch is left |
| a branch beside a root | `test_an_old_branch_goes_before_a_root_and_a_root_before_a_newer_chat_by_use`: a real root left by two dropped chats; the branch (newer than it) goes first, then root and chats in recency |
| the slot limit | `test_under_the_slot_limit_a_newer_branch_goes_before_the_chat_and_a_newer_chat_is_kept`: a newer branch is dropped before the LRU chat is compacted; with no branch left and no room, the LRU chat is dropped itself and the newer chat is kept |
| the memory limit | covered by the drop-sequence checks above (the implementer's own test covers a single branch) |
| a chat whose old branch became its current version again | `test_a_chat_whose_old_branch_is_its_current_version_again_is_not_dropped_first`: a request without an id continuing the branch at its boundary takes it in place and clears `branch`; the order is then plain recency. `test_with_an_id_the_old_branch_stays_a_branch_and_the_chat_gets_its_own_copy`: with the chat's id the branch is copied, stays `branch` and goes first, and the chat keeps its own current record |

**Observation (v0.8 is silent):** a branch that served as a copy source (a request below its boundary) has its recency renewed but stays a branch, and still goes before every chat. The chat that copied from it holds its own record, so nothing is lost, but the branch's later reuse by another request starts from "first to go". I read this as intended ("however recent"); I flag it only because the spec does not say.

## 6. Tests added, amended, withdrawn

- Added to `test_m87s2_check_c.py` (now 237 minus the 6 in check_d, so 231 in check_c): the modelled engine (`_ModelRows`, `_ModelHost`, 160 seeds plus the control), the 7 tower table cases, the scores guard, the real-tower facts and stale cache, the join conservation, the ended-peer raise, lingering (two tests), and the real-allocator join test.
- Added `test_m87s2_check_d.py` (6 tests).
- Amended or withdrawn: none. The 56 first-round tests still pass unchanged. The two round-1 defect tests now pass.
- `test_m87s2_dbg_c.py` is an emptied scratch file with nothing to collect.

## 7. Findings

None blocking. Minor and not new in kind:
1. (minor, residual) `_serial_turn`'s bound for a restore or copy: left open, reasoned not one-line.
2. (minor, residual) The probe's first case is 1.7% under-charged on the tiny model (workspace); the probe asserts only HTTP 200.
3. (minor, observation) The model's transients in my fake and the real engine agree only in order of magnitude (my 0.85 padded copy and 7-step growth are rounded from the implementer's measurement, not re-measured). The real-allocator join test is the authority.

## 8. Verdict

**Merge.** The three fixes do what they say: the tower charge follows the measured peak and keeps the score term where the tower holds it, a lone row costs one floor and a join pays its copy, and a resume is charged what it adds. 160 random schedules on an engine modelling the join, the step copy and the lazy filter never crossed the limit, and a thinned charge does. The drop order matches v0.8. I did not run the implementer's regression set, the dev audits, or anything with real weights.
