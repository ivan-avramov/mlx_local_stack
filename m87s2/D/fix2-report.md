# M87 stage 2: fix round 2 report

The copy is `m87s2/implc`, based on HEAD `e9684c3d` (`m87/stage2-v-fix`). The changes are uncommitted, as the brief asks: nothing was committed, pushed or reset.

Files changed: `mlx_vlm/apc_admission.py`, `mlx_vlm/apc_serial.py`, `mlx_vlm/server/generation.py`, `mlx_vlm/tests/test_m87s2_admission.py` and `mlx_vlm/tests/test_m87s2_records.py`. In total, 581 lines were added and 62 removed. No checker test was changed, and none contradicts a fix.

## What failed before and passes now

To get "failed before", I ran every new test against HEAD in the same process. A scratch runner loaded HEAD's sources of the three library modules over the working ones; no git state was touched. All the tests below pass on the working tree.

| item | test (file) | on HEAD |
|---|---|---|
| 1 | `test_rows_of_either_layout_stay_within_their_charges[*-True]` (8 scenarios, admission) | all 8 fail: peak over the charges (e.g. three short rows at 131072: 32.4 MB peak against 14.9 MB) |
| 1 | the same, `[*-False]` (8 scenarios) | the peaks hold; they fail only on the closing layout assertion (`pinned_floor_bytes` is new). This shows fp16 was already covered. |
| 2 | `test_a_continuation_paused_before_its_first_token_is_charged_like_new_work` (admission) | fails: `holds=224`, kv 0.19 floors |
| 3 | `test_a_dropped_records_points_are_gone_before_the_next_victim` (records) | fails: a, b and c are all evicted |
| 3 | `test_reclaimable_promises_no_point_a_staying_record_shares` (records, the shared point) | fails: promised 4456640 B, freed 2359488 B |
| 4 | `test_a_root_is_left_when_memory_is_short_and_it_fits_in_its_owners_place` | fails: `make_room` returns False |
| 4 | `test_a_root_is_not_left_where_the_request_would_then_not_fit` | fails: `make_room` returns False |
| 4 | `test_a_root_whose_conversion_does_not_fit_is_not_left` | passes (a guard: the root must not stay) |
| 4 | `test_a_cut_leaves_no_root_the_admitted_charge_would_not_fit_beside` | fails: a root that fits beside the charge is refused (HEAD asks for the conversion plus the charge) |
| 4 | `test_an_edit_below_a_root_passes_the_admitted_charge` | fails: `own` passes no charge |
| 5 | `test_a_failed_cut_at_the_end_of_a_turn_leaves_no_record_to_match` | fails: the `RuntimeError` escapes and x stays half cut |
| 6 | `test_a_copy_that_fails_renews_its_source` | fails: `last_used` is unchanged |

The reproductions in `../V/repro` now pass: 11 passed. They were run in place, from `test_panel_memory.py` and `test_panel_pool.py`, and their content now lives in the two fork test files.

## Per item

**1. TurboQuant layout.**
- **Reading the layout.**
  - New `apc_serial.pinned_floor_bytes_from_cache` sums the floor bytes of the leaves that are `TurboQuantKVCache` or `BatchTurboQuantKVCache`, in the cache the model really makes.
  - New `measure_pinned_floor_bytes` measures that share on the model.
  - `_build_serial_pool` measures it whenever a KV-quant option is set and passes it to `SerialSlotPool(pinned_floor_bytes=)`.
  - The layout is read from the cache, never from a model name, and the per-leaf sum handles a model that mixes layouts. On the tiny packed model, the pinned share is 0.996 of the floor; the rest is its linear layer.
- **Pricing in `WorkerAdmission.charge_for`.** The unpinned part of the floor keeps round 1's rules unchanged (`_floor()` = floor minus pinned). The pinned part P is priced per group:
  - a group of N ≥ 2 rows needs `(3N − 2)·P` (`PINNED_COPIES = 3`, `_pinned_need`);
  - a lone row needs P, or 2P when it grows or is resumed;
  - a joiner pays `max(P, need(N+1) − Σ peers' pinned)`;
  - nothing is raised on the pinned part, so a group that loses a row keeps enough for its smaller size.
- **The step workspace of a pinned join.** It is priced at the batch's padded width, for the joiner and for its peers' growth. Every row of a batch attends over the padded width: a short row beside one near the floor was 2 MB over at a 4096 floor.
- **The lone-row excess** (1.99 against 1.84 floors at 8192; 1.06 against 1.05 at 131072) is TurboQuant's host fallback. Without Metal kernels (the CPU, as in these tests), decode attention unpacks the codes to uint32, casts them to int32 and multiplies by fp32 codebook values. In isolation that measured 9.5–13.3 bytes per K/V element, where the bound assumed 6.
  - `SerialStepWorkspace.packed_host` charges 16 bytes per element.
  - `serial_step_workspace(host_kernels=)` sets it. The pool builder passes `not turboquant._metal_available()`, the codec's own check.
  - With Metal (the served GPU path), nothing changes for a lone row.

**2. A continuation paused before its first token.** In `_schedule_continuations`, a checkpoint that is the queued sequence tuple is charged like new work: `charge_for(prompt_tokens=len(prompt), max_tokens=..., inputs=<its kwargs>, key=key)`, with no `holds`. The inputs it really holds stay counted once, in the continuation budget, as before. A checkpoint that holds KV keeps the existing `holds` charge.

**3. A drop frees what it held alone, and the promise matches.**
- `_forget` gives a dropped record a fresh empty `points` dict and empty `roots`. It replaces the dict rather than clearing it, because a branch or copy holds its own dict. So a dropped record's points are free before `make_room`'s next decision.
- `reclaimable` counts each droppable record's KV plus each of its points once, by identity. It leaves out any point that a staying record, or the lease's slot or source, also holds.

**4. Roots (scope 3).** `_leave_root` now asks two things:
- the conversion (`cost`) fits while the victim is still there;
- the root (`size`) plus `charge` fit once the victim is gone, where the victim gives up its KV and the points it alone holds above the root.

A cut (`below`) gives up nothing, so there the root must fit beside the charge. `_Route.own` now passes its admitted `need`, and `move` passes its admitted `charge`. A root therefore never takes room an admitted request needs, and never costs another chat, since `make_room` still drops only in its own order.

**5. `end_request`.** A cut to the prompt end that raises anything at all is caught and logged with its type. The record then goes down the existing path: `_forget`, and `abnormal_exit` recorded under the record's own boundary (`lease.origin`) and chat id. `lease.cache` and the local reference are dropped, and the allocator cache is cleared.

**6. `_Route.copy`.** The source's recency is renewed after the restore whether or not the copy was made. It still is not renewed when admission refuses or the request is cancelled before the conversion.

## Measured peaks and charges, per layout

These were measured on the real engine and allocator, with the tiny model on the CPU. F is the pool's floor in bytes. "Peak" is the largest true peak across the ledger's intervals. "Charge" is the sum of the rows' charges; the per-row charges are in brackets. Every interval stayed within its bound in every row below.

| layout | rows (budget@start) | floor tokens | F (bytes) | peak | charge after | charge on HEAD (peak over on HEAD) |
|---|---|---|---|---|---|---|
| fp16 | 1: 300 | 8192 | 1049888 | 1.006 F | 1.17 F | 1.17 F (0) |
| fp16 | 2: 400; 60@150 | 8192 | 1049888 | 2.011 F | 2.90 F [1.17, 1.73] | same (0) |
| fp16 | 3: 500; 300@100; 100@200 | 8192 | 1049888 | 2.010 F | 4.38 F [1.17, 1.73, 1.48] | same (0) |
| fp16 | 1: 300 | 131072 | 16778528 | 1.000 F | 1.01 F | same (0) |
| fp16 | 2: 200; 300@150 | 131072 | 16778528 | 2.001 F | 2.06 F [1.01, 1.05] | same (0) |
| fp16 | 3: 300; 400@100; 300@200 | 131072 | 16778528 | 2.001 F | 3.09 F [1.01, 1.05, 1.03] | same (0) |
| TQ4 | 1: 300 | 8192 | 296224 | 1.709 F | 2.11 F | 1.60 F (over 0.11 F) |
| TQ4 | 2: 400; 60@150 | 8192 | 296224 | 3.199 F | 6.90 F [2.46, 4.45] | 3.76 F (0) |
| TQ4 | 2: 200; 300@150 | 8192 | 296224 | 3.937 F | 6.21 F [1.76, 4.45] | 3.76 F (over 0.24 F) |
| TQ4 | 3: 300; 400@100; 300@200 | 8192 | 296224 | 6.032 F | 11.70 F [2.11, 4.8, 4.8] | 5.67 F (over 0.37 F) |
| TQ4 | 1: 300 | 131072 | 4719904 | 1.045 F | 1.07 F | 1.04 F (over 0.007 F) |
| TQ4 | 2: 400; 60@150 | 131072 | 4719904 | 2.907 F | 4.18 F [1.09, 3.09] | 2.11 F (over 0.83 F) |
| TQ4 | 2: 200; 300@150 | 131072 | 4719904 | 3.915 F | 4.14 F [1.05, 3.09] | 2.11 F (over 1.89 F) |
| TQ4 | 3: 500; 300@100; 100@200 | 131072 | 4719904 | 4.825 F | 7.34 F [1.11, 3.11, 3.11] | 3.17 F (over 1.50 F) |
| TQ4 | 3: 300; 400@100; 300@200 | 131072 | 4719904 | 7.000 F | 7.29 F [1.07, 3.11, 3.11] | 3.17 F (over 3.83 F) |

Every fp16 charge is identical to HEAD's in all 10 measured scenarios: the other layout's charges did not grow.

What the engine does on TQ4, at the 131072 floor:

| event | allocation |
|---|---|
| steady state | n·P |
| join 1→2 | peaks at 2.9 P (2n + 2 at n = 1) |
| join 2→3 | 4.4 P |
| filter of N rows to N − 1, survivor shorter (trim) | 3N − 2: 4.0 P at N = 2, 7.0 P at N = 3 |
| filter, survivor the longest | about 2N − 1 |
| decode step | in place, no extra |
| after a filter | back to (N − 1)·P within two steps |

At 131072, the 2- and 3-row TQ4 scenarios fall within a floor of their charges: slack is 0.23 F at 7.000 against 7.229 measured in the test, and 0.12 F at 3.915 against 4.14. A charge smaller by one floor fails there. The tests assert this for both layouts (`tight` scenarios). At 8192, TQ4's slack is larger because of the host decode workspace beside a small floor.

## The rule, in a few lines

- The unpinned layers (fp16 `BatchKVCache`) keep round 1's rules: one floor alone, `3 × tok(w + 256)` merged, and a joiner pays the join peak minus what its peers are charged once raised.
- The pinned layers (a batch cache that keeps every row's whole floor, read from the cache's own leaves) are priced per group:
  - N rows need (3N − 2) pinned floors, the filter's peak;
  - a lone row needs one, or two when it grows or is resumed;
  - a joiner pays what the group of N + 1 needs less its peers' pinned charges, at least one floor;
  - nothing is raised there.
- A pinned join's step workspace is priced at the batch's padded width.
- On a host without the codec's Metal kernels, packed decode attention costs 16 bytes per K/V element.

## Commands and results

All were run from the copy, with `.venv/bin/python`.

| command | result |
|---|---|
| `-m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s2_admission.py mlx_vlm/tests/test_m87s2_records.py mlx_vlm/tests/m87s2_checker` | **429 passed** (403 on HEAD's test files before the new tests) |
| regression set (the brief's list, `-n 4 --maxfail=10`) | **1248 passed, 1 xfailed** |
| `-m pytest -q -p no:cacheprovider --maxfail=10 mlx_vlm/tests/test_native_retention_capacity.py` (own process) | **9 passed** |
| `dev/ci.py style` | **ok**; black reformatted the touched files on the first run, and the second run was clean |
| `../V/repro/test_panel_memory.py ../V/repro/test_panel_pool.py` (`-n 4`) | **11 passed** (6 failed on HEAD) |

One intermediate regression run had 3 failures, and all three are fixed:
- The two `test_m87s1_fix5.py` bound tests price the served GPU layout under a fixture that patches `mx.metal.is_available` to False. My first host-fallback switch read that patched flag, so it changed the GPU formula they assert. The switch is now an explicit `host_kernels` argument set by the pool builder from the codec's check, and both pass.
- `lone, short-True` had asserted slack below one floor. Its slack depends on timing under parallel load: 1.07 F against 0.4 F when run alone. It is now a safety check only. The one-floor check stays on the two large-floor scenarios, on both layouts.

## Reproductions that do not show what they claim

- **`test_reclaimable_does_not_count_points_a_kept_record_holds`** (`test_panel_pool.py`) passes on HEAD, so it shows nothing. A successful `_Route.copy` leaves `lease.source` set to the copy's source x. That protects x, so `reclaimable` never counted x at all, and the promise was trivially within what the drop gave. It is replaced by `test_reclaimable_promises_no_point_a_staying_record_shares`: y is stored, x and y share points, y is protected, and the test fails on HEAD.
- **`test_short_joined_rows_stay_within_their_charges`** ran only at an 8192 floor. On TQ4 that size shows the host-workspace excess but hides most of the pinned-floor excess (at most 0.37 F over on HEAD). The fork test adds 131072-floor scenarios, where HEAD is 3.83 F over.

The other reproductions assert what the spec supports, and they are kept with their intent.

## What I left open

- **The pinned price reserves the filter's peak for a group's whole life.** A group of three is charged 7 pinned floors where it holds 3 between joins and filters. On the served model, at about 5 GB a floor, that may wait or refuse a third row that would fit at steady state. The cause is `BatchTurboQuantKVCache.filter` / `extend` re-reserving the full capacity per row (`_reserve_capacity`). Making those in place is the real fix, but `turboquant.py` is not among the brief's files, so I priced what the engine allocates.
- **Not measured on the GPU.** The brief forbids a model with real weights, so the 16 bytes per element host term and the pinned shares were measured on the tiny model on the CPU only. On Metal, the host term is off (`host_kernels=False`). The pinned rule and the padded-width join workspace apply there too and were not measured on the GPU. The padded-width workspace raises TQ4 join charges by the single-pass decode workspace at the batch width.
- **Item 5, a copy route with no record of its own before** (`lease.origin == 0`). It still records no loss when its end cut fails, because nothing the chat had stored is lost. Its memory is freed and nothing half cut stays reachable.
- **The "once the victim is gone" check in `_leave_root`.** It estimates the bytes freed as the victim's KV plus the points it alone holds above the root. It does not cover allocator fragmentation; `make_room` re-checks `fits` after each drop, as before.
