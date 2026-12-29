# Check report: M87 stage 3, part A (candidate-1)

Copy at `c978de9a` plus the staged candidate. `import mlx_vlm` resolves to the copy (checked). Verdict at the end: **merge**, with minor notes and some items I could not exercise.

## 1. The list as first written (before opening the candidate)

Source: s46 Part A items 1-6, A1, T1, T2, plus the brief's strict-mode threats.

**Behaviour to test** (on the released class loaded as an old module = oracle, and on a plain-array model of rows):
1. Contents after join / leave equal the released code's: used storage, padding, offsets, position index, mask, codecs, next token; and after one decode step; token ids that follow.
2. Orderings: shorter joins longer, longer joins shorter, first/middle/last leaves, leave of the last row (batch without rows), padded survivor left alone, nearly-full row joins, leave then another join. Every TurboQuant state type, with and without a floor.
3. Capacity: group storage never exceeds the full-length floor per row while positions fit it; at floor-1, floor, floor+1 positions; short row left behind after a join of nearly full rows (2487/2560 under 2048 case) does not keep 1.25 floors.
4. Peak: during join/leave and first decode step, extra memory beside the group <= few copies of one layer; old layers released (incoming batch's cache list, the donor list, unevaluated `_next_tokens`, a resumed checkpoint, the finished prompt batch). Measured with mx peak memory on sizes where a whole cache is >> a layer.
5. Charge (apc_admission): >= measured peak at every window; every term re-derived (join, leave, step copy, just-left row), for N=1..4 rows, any ordering, including a row ending in the next step, join with unevaluated tokens, cancel in same pass as join, paused/resumed around join.
6. Failure injection at first and last layer of a join and of a leave: requests of that batch all get the error; engine dropped at once; no filter/evaluate of half-changed batch afterwards; charges and references released; idle chats in pool untouched; next request served; with a waiting request. Also rows failing via isolate_row_errors (not engine-led leave).
7. Join with a side that holds rows but no storage: refused before anything changes (state unchanged).
8. Not changed: serial/session chats, fp16 layout and charge, pause (copy first; charge unchanged), single request alone, APC off.
9. Mixed models: layers mixing packed KV and recurrent state (ArraysCache) join/leave.
10. T1: a joined row never reads another row's or shifted state. T2: charge not below real peak.
11. Randomised schedule with fixed seeds of joins/steps/leaves compared with old code and plain-array model; peak, capacity, charge checked after every change.
12. Old layers kept alive by a hidden reference (weakref / gc / mx memory) so that the peak returns on real sizes.

**Defects I expected to look for:** reference to old layers retained (donor list, closures, `_next_tokens` graph); capacity allocation over 1 floor after join/leave; a charge term missing in some ordering; a half-changed batch reused after failure; leaks into the fp16 layout / chats / APC off.

## 2. The implementer's runs credited (not repeated)

From `../A/impl-report.md`, credited as reported (I did not re-run them): `test_m87s3_join.py` 86 passed; m87s1/m87s2 admission suites 1154 passed, 1 xfailed; turboquant/batch/kv suites 1172 passed; apc/serial/session suites 411 passed, 1 skipped; the eight source audits and style OK; the GPU success trace (emulated command-buffer settings) with per-window peaks and charges; the A2 driver against base and repair on a tiny model.
Not credited, see 6: `check_upstream_test_copies.py` (reported FAIL, 229 cases; the claim that it is not the candidate's is not proven).

## 3. Tests added (`../AC/tests/test_m87s3_check_a.py`, 58 tests, 3.5 s, all pass on the candidate)

Run: `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../AC/tests/test_m87s3_check_a.py` → **58 passed**.

Known positive: `../AC/tests/AS_RELEASED` containing `on` patches in the released join and leave (`tiny.as_released`). With it, **20 of the tests fail** (capacity, peak, reference release, failure handling). That shows they can see the old behaviour. It now contains `off`. I could not delete it.

| Test | Class | Outcome |
|---|---|---|
| `test_random_schedule_contents_equal_the_released_code` (10 seeds × 3 codecs: 4 bits, 3.5 bits, key 4 / value 3) | invariant, T1 | pass. Random joins, steps and leaves, up to 4 rows, floors 0/48/64/96, used lengths at floor-1/floor/floor+1. Each change is compared with the real released module, loaded with `git show c978de9a:mlx_vlm/turboquant.py`: contents over the whole `[:idx]` region (so left padding and other rows' state too), offsets, padding, idx, eligibility, then a decode step. Capacity is exactly the floor whenever the positions fit it. |
| `test_positions_at_the_floor_and_one_past` [-1, 0, 1] | invariant | pass |
| `test_join_onto_nearly_full_rows_never_holds_more_than_a_floor_D` | reproduces the defect (released fails it) | pass on the candidate, fails on the released code |
| `test_one_layer_peak_within_layer_copies_in_a_random_ordering` (4 seeds) | new behaviour | pass. Real memory peak of one layer (4 heads × 128 × floor 1024 per row) across random joins and leaves is within `LAYER_COPIES × row-layer × rows`, and storage is exactly the floor. Fails on the released code. |
| `test_join_releases_old_layers_and_donor_arrays` | new behaviour | pass. Weakrefs to the group's old arrays and the donor's die; the incoming list entries are `None`. |
| `test_join_with_pending_next_tokens_graph_does_not_pin_old_layers` | new behaviour | pass |
| `test_leave_releases_old_layers_one_by_one_with_a_recurrent_layer` | new behaviour (mixed packed KV and recurrent state) | pass |
| `test_leave_of_the_last_row_empties_the_batch_and_is_not_broken` | new behaviour | pass |
| `test_failure_at_first_and_last_layer_breaks_the_batch` (join/leave × layer 0/2) | new behaviour | pass. Afterwards `filter`, `extend` and `next` all refuse. |
| `test_failure_inside_the_cache_extend_itself_breaks_the_batch` | new behaviour | pass |
| `test_isolated_row_error_leave_failing_breaks_the_batch` | new behaviour (`isolate_row_errors` leave inside `next()`) | pass |
| `test_fp16_layout_is_not_layer_by_layer_and_donor_is_kept` | invariant | pass |
| `test_admission_formula_is_unchanged_without_a_layer_size` | invariant | pass |
| `test_the_charge_never_below_the_layer_peak_for_n_rows` (2, 3, 4) | invariant | pass |
| `test_a_batch_shaped_checkpoint_resumed_into_a_group_joins_intact_and_is_released` | new behaviour (checkpoint resumed around a join) | pass |
| `test_worker_failure_first_and_last_layer_with_an_idle_chat_and_a_waiter` (join/leave × layer 1/6) | new behaviour. It uses the candidate's `_worker` and `_Fault` on the real worker loop, with an idle pool chat and a waiting request. | pass. Clients A and B get the error; the engine is dropped with nothing touching it afterwards; the charges are released; the idle chat is unchanged; the next request is served. The waiter hangs in none of the four. Its outcome (served or errored) is printed but not asserted, because that is racy. |

## 4. Findings

No defect reproduced. No blocker or major finding.

- **minor, `mlx_vlm/tests/_m87s3_tiny.py:119-185`.** The "released commit's `filter` and `extend` verbatim" are not literally verbatim. The upstream comment is dropped, `right = 0`/`lp` locals are inlined, and the calls get a `tq.` prefix. Against the real released module they behave the same (all 30 random schedules), so the known positive is valid. The docstring is inaccurate.
- **minor / note, `mlx_vlm/apc_admission.py:712`.** `lingering` is skipped for every by-layer pool, including a group that grew past the floor. Such a group is still priced by the old formula, and its leave takes the unrepaired fallback, `BatchTurboQuantKVCache.filter`. Each layer is evaluated, so the old layer should be freed, but I did not measure a past-floor leave against that old price. Not reproduced, not tested.
- **minor / note, `mlx_vlm/generate/ar.py:1523-1526`.** `_extend_cache` mutates the caller's incoming list and empties the donor objects. Anyone who keeps a checkpoint or prompt batch and reads it after a successful join sees `None` or empty caches. In the code I read, the prompt batch rebinds its list to `[]` after `generate`, and the continuation path resumes a checkpoint once. I did not find a later reader, but I did not exhaustively check `_checkpoint_bytes` and the session code after a resume.
- **note.** A non-batch `TurboQuantKVCache` donor (what `GenerationBatch.extract` returns for a TurboQuant row) cannot join a group: "does not yet support batching". The released code does the same, so this is not a regression. The resume paths of a paused TurboQuant row were not exercised end to end.

## 5. Defects I could not reproduce

- Old layers kept alive by a hidden reference. Checked with weakrefs on a join and on a leave, with the donor list, an unevaluated decode update, a recurrent layer and a batch-shaped checkpoint. All released. The real-engine peak (T2) rests on the implementer's GPU trace with command-buffer emulation, which I credit but did not rerun.
- A charge below the peak in an unexercised ordering. At cache level, random orderings of joins and leaves of 1 to 4 rows stayed within `LAYER_COPIES × layer × rows`. `_pinned_need` for 2 to 4 rows covers `N × (floor + 2 layers)`. A fuller check of the charge in every window needs the engine plus the worker; the candidate's trace and `test_m87s2_admission` cover it and I did not repeat them.
- A half-changed batch used again. Not reproduced at the engine level, in the `isolate_row_errors` leave, or through the worker (first and last layer, join and leave).
- Leaks into the fp16 layout, a request alone, or APC off: not reproduced (`_layer_by_layer` is False without a TurboQuant entry; the charge formula is unchanged without a layer size; the candidate's `mid-join-apc-off` trace).

## 6. Faults in the implementer's tests, and what I could not run

- The "verbatim" docstring above (minor).
- `test_the_failure_trace` injects at layer 2 only (a middle layer of 6). It never checks the first or last layer, and never has a waiting request. My tests add both and pass.
- Not run, by the brief's limits: A2 and A3 on real weights and a served model, a real-weight peak, cancel in the same pass as a join on the live server, and the speculative batches. The speculative batches' join and leave (`_batch_state`) are not repaired by the candidate, as it states; they keep stage 2's price.
- `dev/ci.py audits` was reported with `check_upstream_test_copies.py` failing (229 failures in the response-template, inkling and muse families). The implementer could not run it on the released tree, and neither could I (it reads the working tree and I may not switch trees). Whether those failures are the candidate's remains unproven. The affected tests are in areas the diff does not touch.
- I did not re-run the implementer's suites.

## 7. Deviations from the specification

- Spec item 1 says "on the real engine"; the speculative-draft batches (`dflash`/`eagle3`, and a speculative batch) are excluded and keep stage 2's price. The candidate states this openly.
- Spec A1 asks for "every ordering … peak, capacity, charge … in each ordering" on the real engine classes. My cache-level randomised schedule and the candidate's success trace together cover it; neither covers every ordering on the real engine under the allocator limit.
- The A2, A3 and A4 acceptance items are not part of this build (real weights or a server), so they are not judged here.

## 8. Verdict

**Merge.** Part A matches the specification, and no defect was found in the code I ran. The fixes I would ask for are all minor, none blocking:
1. Correct the "verbatim" docstring in `_m87s3_tiny.py`.
2. Before relying on the A2 and A3 runs, explain or re-run the `check_upstream_test_copies.py` failures against the released tree.
3. If a past-floor group leave is on a supported path, add a peak test for it, because the `lingering` skip was not measured there.
