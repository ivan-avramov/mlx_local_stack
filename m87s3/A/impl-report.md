# M87 stage 3, Part A (points 1–6): implementation report

This covers spec `s46-m87-s3-certify.md` v0.2. The base is commit `c978de9a`, on branch `m87/stage3`. Nothing is committed.

## Files

- `mlx_vlm/turboquant.py` (changed, +105). With a floor, `BatchTurboQuantKVCache.extend` and `filter` write into exactly `max(floor, positions)`. Added `check_extend`, `_extend_into_floor`, `_filter_into_floor` and two helpers (`_allocate_state_rows`, `_write_state_rows`). Upstream lines are untouched; each change carries a fork marker.
- `mlx_vlm/generate/ar.py` (changed, +117):
  - `_extend_cache` and `GenerationBatch.filter` evaluate the TurboQuant layout one layer at a time and release each donor.
  - `GenerationBatch.extend` and `filter` mark the batch broken when a change fails part way; `next()` then refuses.
  - New `BatchGenerator.broken`.
- `mlx_vlm/server/generation.py` (changed, +19):
  - `_fail_group` drops a broken engine without `remove`, and clears the error's finished frames.
  - `_step` fails a broken batch as a whole.
  - Load measures `layer_floor_bytes`, but only when no drafter is served.
- `mlx_vlm/apc_serial.py` (changed, +31): `layer_floor_bytes_from_cache`, `measure_layer_floor_bytes`, and `SerialSlotPool.layer_floor_bytes`.
- `mlx_vlm/apc_admission.py` (changed, +47): the charge re-derived for the TurboQuant layout (`LAYER_COPIES`, `_layer`, `_by_layer`, `_pinned_need`, `charge_for`, `decide`, `settle`).
- `dev/m87s3_join_check.py` (added): the A2 driver.
- `mlx_vlm/tests/_m87s3_tiny.py` (added): test fixtures. A tiny hybrid qwen3_5, the released commit's `filter` and `extend` verbatim, and CPU device switching.
- `mlx_vlm/tests/test_m87s3_join.py` (added): the A1 tests, 86 of them.
- No file was deleted. A scratch test made during the work, `test_zz_scratch_m87s3.py`, was removed again.

## The repair in 10 lines

1. On the TurboQuant layout, a join (`_extend_cache`) handles one layer at a time: `ca.extend(cb)`, then `mx.eval` of that layer only (`_settle_layer`).
2. Right after that, the incoming prompt batch's list entry is set to `None`. The donor's own storage is released too (`_release_storage`: keys and values to `None`, recurrent state emptied). So whoever still names the donor no longer holds the arrays.
3. The old group layer is referenced only by the object being replaced, so it is freed when that one eval completes. At most the old layer, the new layer and the donor's layer are alive together.
4. A leave (`GenerationBatch.filter`) first drains pending work (`_eval_pending_state`, as today), then filters and evaluates one layer at a time. Each old layer is freed before the next is copied.
5. With a floor, `BatchTurboQuantKVCache.extend` allocates rows × `max(floor, positions)` once and writes each side's used part into it. There is no geometric reserve, so the old 1.25× growth is gone.
6. With a floor, `filter` keeps exactly the floor while the survivors' positions fit. With no left trim and storage already at the floor, the gather is the only copy. Otherwise the trimmed used part is written into a new floor. Past the floor, `filter` falls back to today's code.
7. The step that follows decodes in place, as before.
8. If a layer fails part way, the decorator marks the batch broken (`_broken`). The row lists changed before the caches, so the batch can never be used again.
9. The server sees `engine.broken`. It notifies every client, then closes and drops the engine with no `remove`, filter or eval. It clears the error's finished frames, so the clients' error objects do not pin the arrays.
10. The dropped batch is freed when the loop next rebinds its `engine` name, which needs no request. `check_extend` refuses, before anything changes, a side that has rows but no storage.

## Per scope point

| Point | Implemented in | Covered by (`tests/test_m87s3_join.py`) |
|---|---|---|
| A1: one layer's copies beside the group, from the drain to the end of the next step | `ar._extend_cache`, `GenerationBatch.filter`, `_settle_layer`, `_release_storage` | `test_the_success_trace`: the driver's verdict, the bound is 2 × layer × rows + 64 MiB, and the released run breaks it |
| A2: exactly one floor per row while positions fit | `turboquant._extend_into_floor`, `_filter_into_floor` | `test_the_success_trace` (each TurboQuant layer is rows × 2048; the released one grew to 2375/2487/2560); `test_a_join_…` / `test_a_leave_…_in_exactly_the_floor` |
| A3: contents unchanged | the same code (paddings, offsets and eligibility as upstream's) | the success trace (state digests and next tokens equal the released commit's after every change; token ids equal); the cache matrix (6 state pairs × 13 cases); `test_real_codecs_…` (4, 3.5 and k4/v3 bits) |
| A4: admission re-derived for TurboQuant; fp16 unchanged | `apc_admission` (`LAYER_COPIES`, `_by_layer`), `apc_serial.measure_layer_floor_bytes`, load in `generation.py` | the success trace (the charge covers the peak in every window); `test_m87s2_admission.py` (unchanged, 47 tests incl. the four `_JOINS` orderings on the real worker); m87s2_checker (fake pools have no layer size, so they keep the old formula) |
| A5: an error mid-join or mid-leave ends the batch | `ar._ends_batch_on_failure`, `_refuse_broken`, `BatchGenerator.broken`; `generation._fail_group`, `_step` | `test_the_failure_trace[mid-join, mid-leave, mid-join-apc-off]`; `test_a_side_with_rows_but_no_storage_is_refused_before_anything_changes` |
| A6: pausing unchanged; fp16 layout unchanged | `_layer_by_layer` is False without a TurboQuant entry; an empty `filter` takes today's path | `test_m87s2_admission.py` pause/continuation tests; `test_batch*.py`, `test_kv_prealloc.py` (unchanged, pass) |

The trap tests:

- **Incoming row longer / shorter:** join cases "the incoming row longer" and "the incoming row shorter".
- **Leave without left trim (gather only):** "without a left trim (a gather only)" and "untrimmed from storage past the floor".
- **Padded survivor (eligibility, offset and mask inputs):** "a padded survivor" and the join case "a padded group". Eligibility, offsets and left padding are compared to the released values.
- **Growth past the floor by decoding:** "past the floor" (join and leave), plus `test_real_codecs_…`, which decodes 40 → 70 past a 64-token floor. Its growth and the leave past the floor equal the released code's.
- **`prealloc_tokens` 0:** the "no floor" cases.
- **Every state type:** MSE, Prod, Polar, PolarProd, Split, plus mixed split/whole key and value states. Real codecs at 4, 3.5 and 4/3 split bits.
- **Rows but no storage:** refused in both directions, with nothing changed. At the engine level the row lists stay unchanged and the batch is not broken. A side with no rows and no storage still joins.
- **APC off:** `test_the_failure_trace[mid-join-apc-off]` runs the worker with no APC and no pool. The success trace runs the engine without an APC manager.

Known positives, checked by running the tests against the old behaviour:

- With the released `filter` and `extend` patched in, 22 of the matrix tests fail: the nearly full join, both leaves from storage past the floor, all three real-codec tests and the refusal test.
- With the `broken` flag disabled, the failure trace records `['remove', 'filter', 'eval']` after the failure, and the engine is kept.

## The charge now, with the measured peak

On the TurboQuant layout, with no drafter served, the pool measures `layer` = the largest single layer of one row at full floor. Then:

- A group of N > 1 rows within the floor is charged `N × (floor + LAYER_COPIES × layer)` on the pinned part, with `LAYER_COPIES = 2`. A join holds the old layer, the new layer and the donor's layer (one layer extra). A leave holds the gathered survivors and their new floor beside the old layer (two layers extra).
- The pinned part is the whole floor.
- Each row of a joined group carries the per-row need. The joiner is charged it, and peers below it are raised to it (`decide` adds the raise to `peer.pinned`).
- Nothing lingers after a leave, because the leave already freed the row.
- A lone row, a group wider than the floor, other layouts, and a served drafter keep stage 2's formula (`PINNED_COPIES`: 3N − 2 floors).

Measured on the success trace (GPU, whole steps in one command buffer, 32-layer tiny model). One row's floor F = 40.9 MB and one layer L = 8.39 MB (the fp16 last layer). "Peak" is the caches' peak: the larger group plus the excess above it, net of the decode step's own workspace. "Pinned charge" is the formula above. "Held" is all charges in force, including workspace.

| Window (ordering) | Rows | Repaired peak | Pinned charge, new | Held | Released peak | Old pinned charge (3N−2)·F |
|---|---|---|---|---|---|---|
| join, 2nd row | 2 | 78.0 + 24.0 = 102.0 MB | 2(F+2L) = 115.4 MB | 379.5 MB | 78.0 + 142.3 = 220.4 MB | 163.6 MB |
| join, 3rd row | 3 | 117.0 + 40.0 = 157.0 MB | 3(F+2L) = 173.0 MB | 379.5 MB | 131.9 + 290.9 = 422.8 MB | 286.3 MB |
| leave, longest first | 3→2 | 117.0 + 13.0 = 130.0 MB | 173.0 MB | 379.5 MB | 131.9 + 178.8 = 310.7 MB | 286.3 MB |
| join, nearly full row (1990/2048) | 3 | 117.0 + 34.6 = 151.7 MB | 173.0 MB | 386.1 MB | 136.9 + 304.5 = 441.4 MB | 286.3 MB |
| leave | 3→2 | 117.0 + 9.1 = 126.1 MB | 173.0 MB | 209.1 MB | 136.9 + 178.1 = 315.0 MB | 286.3 MB |
| leave | 2→1 | 72.1 + 2.1 = 74.1 MB | 115.4 MB | 125.3 MB | 87.5 + 44.0 = 131.5 MB | 163.6 MB |

The repaired excess is always within 2 × L × rows (32 or 48 MB): 24.0 / 40.0 / 13.0 / 34.6 / 9.1 / 2.1 MB. The released run exceeds that bound by 4–6× under the same emulation, and in two windows its charge was short even with the old charge.

The four `_JOINS` orderings of stage 2 (two and three rows, either first leaver) pass `test_m87s2_admission.py` with the new charge. Those tests have no per-window figures, so they appear here only as passing.

## Tests retired or changed

None. No existing test, and nothing in `m87s1_checker/` or `m87s2_checker/`, was changed.

## Commands run (cwd is the copy)

- `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s3_join.py`: **86 passed**, 15.5 s. The success trace takes 14 s; it runs in a child process for the `MLX_MAX_*` settings.
- `… -n 4 mlx_vlm/tests/test_m87s1_*.py mlx_vlm/tests/m87s1_checker mlx_vlm/tests/test_m87s2_*.py mlx_vlm/tests/m87s2_checker`: **1154 passed, 1 xfailed**.
- `… -n 4 mlx_vlm/tests/test_turboquant*.py mlx_vlm/tests/test_batch*.py mlx_vlm/tests/test_mtp_batch*.py mlx_vlm/tests/test_tq4_*.py mlx_vlm/tests/test_kv_prealloc.py mlx_vlm/tests/test_epicache_batch.py`: **1172 passed**, run twice (before and after black's reformat).
- `… -n 4 mlx_vlm/tests/test_apc*.py mlx_vlm/tests/test_serial*.py mlx_vlm/tests/test_session*.py mlx_vlm/tests/test_dropped_upstream_guards.py mlx_vlm/tests/test_cached_tokens_reporting.py mlx_vlm/tests/test_batch_settings_fork.py mlx_vlm/tests/test_native_retention_capacity.py`: **411 passed, 1 skipped**. The last three files are the continuation and batch-group tests.
- After the last code change (the drafter guard): `… -n 4 test_m87s3_join.py test_m87s2_*.py m87s2_checker test_mtp_batch*.py test_dropped_upstream_guards.py`: **1003 passed, 1 skipped**.
- `… -n 4 mlx_vlm/tests/test_server.py mlx_vlm/tests/test_generate.py`: **15 failed, 959 passed, 15 skipped**. It stopped at the cap. The first failures are all response-template, inkling and muse parsing, plus `test_idle_batch_generator_is_recreated_for_new_sampler`, which fails only under xdist and passes alone.
  - Re-run with `-k "not response_template and not inkling and not muse"`: **2 failed, 2233 passed**.
  - The same subset against a copy of the released package (the five changed files restored from `git show c978de9a`) gave the same **2 failed, 2233 passed**, with the same test names.
  - Serially, the response-template family fails on that released copy too.
  - Run alone, `test_failed_batch_release_keeps_worker_alive` passes (it is the `_fail_group` test).
- `.venv/bin/python dev/ci.py style audits`:
  - style **ok**. Black had reformatted `turboquant.py` on the first run; it is clean now.
  - 8 source audits **ok** (parity, symbols, deletions, fork markers, dead helpers, body divergence, registries, call arguments).
  - `check_upstream_test_copies.py` **FAIL**: 229 NEW, all in upstream's `test_server.py` response-template, inkling, muse and Harmony-split tests. That is the same family the fork's own copy fails on the released copy. I could not run this audit itself against the released tree, because it reads the working tree.
- Driver (A2), on a tiny 8-layer model directory with random weights in the scratchpad, `--lengths 200,800,1900 --kv-bits 4 --kv-prealloc-tokens 2048`:
  - It ran unchanged against the released package (the copy above) and against the repair.
  - `--compare base.json repair.json`: token ids equal; repair within the bound and charge covered in every window; "base shows the old peak: False", so **A2: FAIL, exit 1**. That is by design: on a small model with default command buffers, the comparison proves nothing.

## Choices made where the spec leaves one

- **How the window is read:** it opens after `mx.synchronize()`, so in-flight prefill and decode work completes first. Its peak is taken net of the decode step's own workspace: the next step's rise minus the rise of the plain decode step right after it. The step workspace is charged separately and is the same with or without a change. The spec's raw measure (`window_above`) is still written; it is dominated by the step workspace.
- **Known positive for the peak:** a small model frees each consumed layer early, so on CPU and with default buffers the released peak does not show. The hermetic trace sets `MLX_MAX_OPS_PER_BUFFER` / `MLX_MAX_MB_PER_BUFFER` = 100000 in a child process, which makes a step free nothing until it ends, as a large model's does. This is emulation, not the L79 machine.
- **Per-layer evaluation scope:** every layer of a layout with any TurboQuant entry, including the recurrent layers and the fp16 last layer. The simpler rule is "the whole layout or nothing". The fp16 last layer keeps its released join, padded to the positions rather than the floor, so it holds at most one floor per row.
- **Charge for joined rows:** the simpler uniform per-row unit, with peers raised, instead of per-ordering accounting.
- **Speculative (MTP) batches:** their join and leave go through `_batch_state`, not `_extend_cache` or `GenerationBatch.filter`. They get the exact-floor storage of `BatchTurboQuantKVCache`, but not the per-layer evaluation or the broken flag. So the server measures no layer size when a drafter is served, and those keep stage 2's charge.

## What could not be satisfied, and why

- **The A2 verdict on a tiny model with default settings** cannot pass, because the base never shows the old peak there. The driver reports this honestly as FAIL. The real A2 run needs a real model, which this brief forbids running.
- **The L79 GPU peak itself** was not reproduced with default settings on any tiny model (CPU or GPU). The hermetic proof relies on the command-buffer emulation above.
- **`check_upstream_test_copies.py` fails** (229 in the template and Harmony family). The evidence points to a pre-existing environment cause, but I could not run the audit against the released tree to prove it.
- **Formatting of the three new untracked files:** `pre-commit` and `uvx black/isort/autoflake` needed approval I did not have, and pre-commit's `--all-files` skips untracked files. They are formatted by hand, with lines ≤ 88. The five tracked files pass the pinned hooks.
- **Speculative batches** are not repaired layer by layer (see above). A5's broken-batch handling also does not reach `SpeculativeGenerationBatch`.

## Added by the designer after the builder's report

The builder left stage 2's price in force whenever a drafter is served. The first pick is served with `draft_kind: mtp`, whose batches always decode plainly, so
the new price would never have applied to it. The load now measures the layer size wherever a batch decodes plainly (no drafter, `mtp`, `suffix`), using the
engine's own rule `_effective_prefill_draft`; `dflash` / `eagle3` keep stage 2's price. Test: `test_the_new_price_holds_wherever_joined_requests_decode_plainly`
(failed for `mtp` and `suffix` before). After it: 1071 passed, 1 skipped on `test_m87s3_join.py`, `test_m87s1_config.py`, `test_m87s2_*.py`, `m87s2_checker`,
`test_mtp_batch*.py`, `test_dropped_upstream_guards.py`.
