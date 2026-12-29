# M87 stage 3, part A — fix round (round 3 of 3)

Released `c978de9a`, candidate `6e0e020d` (HEAD). Nothing was committed; every change below is in the working tree of `m87/stage3`.

## Files

- `mlx_vlm/generate/ar.py`: changed. The last layer (`BatchKVCache`) now joins and leaves into exactly one floor (`_kv_floor`, `_join_kv_into_floor`, `_filter_kv_into_floor`). `extract` refuses a broken batch. The join comment now says the donor is used up.
- `mlx_vlm/turboquant.py`: changed. A trimmed leave is now copied row by row into one new floor (one copy, temporaries of one row).
- `mlx_vlm/apc_admission.py`: changed. It is the released file plus the new price (`_layered`, `_layered_kv`, `_layered_charge`, `first_token`, `_embedding_bytes`, `Charge.layered/prompt`, no lingering for layered rows). The candidate's `LAYER_COPIES`, `_by_layer`, by-layer `_pinned_need`/`_pinned_floor` and pinned raise are removed.
- `mlx_vlm/apc_serial.py`: changed. `layer_floor_bytes_from_cache` / `measure_layer_floor_bytes` return `(layer, decode_kv_elements)`, and the pool carries both.
- `mlx_vlm/server/generation.py`: changed in three places:
  - the pool is measured only if the floor is the whole context and decoding is plain;
  - the prompt part is given back at the first token;
  - a leave that fails while pausing ends the whole batch.
- `dev/m87s3_join_check.py`: changed. Two phases per window with no GPU wait; the raw peak is compared with the charge in force; missing data fails; the bound is `layer × (rows + 1) + 64 MiB`; the base must break it.
- `mlx_vlm/tests/test_m87s3_join.py`: changed (rewritten, see "Tests").
- `mlx_vlm/tests/_m87s3_tiny.py`: changed.
  - `tiny_model(positions=)` added.
  - Unused `FLOOR` removed.
  - The docstring now reads "behaviourally equal", not "verbatim".
- No file was added or deleted.

## The repair in ten lines

1. Before a join or a leave, `GenerationBatch` drains the pending step (`_eval_pending_state`). The copy and the decode step therefore never overlap.
2. A join then goes layer by layer. Each layer of the group's rows is written once into new zeroed storage, exactly one floor per row: TurboQuant via `_extend_into_floor`, the fp16 last layer via `_join_kv_into_floor`.
3. That layer is evaluated (`_settle_layer`). The donor then gives up its arrays (`_release_storage`, its list entry becomes `None`). At most one new copy of one layer exists beside the group at any time.
4. A leave works the same way. Each layer of the survivors is gathered and trimmed row by row into one new floor; the old layer is freed when its last reference goes.
5. The result: after a leave no layer is a trimmed view. Review S2's 2046-of-2048 case stays at the floor while its positions fit.
6. Past the floor, without a floor, or on the pure fp16 layout, upstream's join and leave run unchanged.
7. A layer that fails part way marks the batch broken. The worker drops the whole group at once, also when the failure happens during a pause, and nothing extracts, filters or evaluates it again.
8. An ordinary row is charged its floor plus `max(one row of the largest layer, its decode share at the group's width)` for as long as it runs.
9. Until its first token the row is also charged its prompt part. That part is given back once at the first token, and `version` is bumped so waiters are looked at again.
10. A joiner raises its peers to its own share. The raises become the peers' own. A layered row that leaves frees its KV in the leave itself, so nothing lingers for it.

## Per scope point

| scope | where | test |
|---|---|---|
| A1/A2: every layer into one floor, last layer included; one copy beside the group; no growth after a leave (S2) | `ar.py` `_kv_floor` / `_join_kv_into_floor` / `_filter_kv_into_floor`, the `extend` and `filter` loops; `turboquant.py` `_filter_into_floor`, `_extend_into_floor` | `test_the_success_trace`; `test_a_join_…` / `test_a_leave_…` (incl. "a full group trimmed"); `test_the_last_layer_joins/leaves_into_exactly_the_floor` (incl. "full group (S2)"); `test_the_last_layer_keeps_upstreams_way_…` |
| fp16 layout keeps its own join, leave and charge | `_layer_by_layer` (unchanged) and `_kv_floor` (exactly `BatchKVCache`); `_layered` needs `layer_floor_bytes` | `test_m87s2_admission.py` (47 passed, fp16 layouts there); checker `test_fp16_layout_is_not_layer_by_layer_and_donor_is_kept` passes |
| A4 price | `apc_admission.py` `_layered*`, `first_token`; `generation.py` `_build_serial_pool`, `_settle_admission` | `test_a_rows_prompt_part_is_given_back_at_its_first_token`; `test_the_price_covers_the_true_peak_of_short_rows_beside_a_wide_one` (GPU worker, known positive); `test_three_requests_that_fit_…` |
| drain before a join or leave | `GenerationBatch.extend` / `filter` call `_eval_pending_state()` first (read in the code; candidate's, unchanged) | each driver window's change phase includes the drained step; it stays within the bound |
| share follows the path that runs | `_layered_kv`: a lone row gets `step_workspace` (fused kernels, `_turboquant_attention_applies`); joined rows get the dequant chain or in-flight | price test on the GPU worker |
| embeddings' dtype from the model | `_embedding_bytes` (`embed_tokens` scales/weight dtype, else 4) | `test_a_rows_prompt_part…` (unknown → 4) |
| only where the floor is the whole context; MTP/suffix new, dflash/eagle3 stage 2; chats unchanged | `_build_serial_pool` (`whole and plain`); `_layered` (ordinary key, no holds) | `test_the_new_price_holds_wherever_joined_requests_decode_plainly` (plain, mtp, suffix, dflash, short floor) |
| A5/S4: a leave that fails while pausing ends the batch | `generation.py` `_schedule_continuations` (`engine.broken` → `_fail_group(drop=True)`, `engine = None`, `break`); `ar.py` `extract` → `_refuse_broken` | `test_a_leave_that_fails_while_pausing_ends_the_whole_batch` (two pauses in one pass). Without the fix it fails: the batch is touched again `['remove', 'suspend', 'remove', 'filter']` |
| G2: pause and resume on this layout through the worker | the code as is (continuations keep stage 2's price) | `test_a_continuation_paused_and_resumed_stays_within_its_charge` (GPU) |
| G3: the donor is used up | comment in `_extend_cache` | — |
| driver | `dev/m87s3_join_check.py` | `test_the_success_trace` (verdict PASS, base breaks the bound) |
| failure traces | candidate's, kept | `test_the_failure_trace[mid-join, mid-leave, mid-join-apc-off]` |

## How the charge is computed now

For an ordinary row on a pool whose floor is the whole context, with plain decoding:

- **lone:** `floor + step_workspace(1, width)` (+ prompt part)
- **joined:** `floor + max(layer, step_workspace(1, width) + max((2·4 + act) · elements · ⌈width⌉₂₅₆, _IN_FLIGHT / 2))` (+ prompt part)
- **prompt part:** `prefill_workspace(prompt) + 2 · prompt · hidden · act + towers`, given back at the first token.
- `elements` = kv_heads × (key dim + value dim) of the widest TurboQuant layer.
- `act` = the embeddings' dtype size.
- `_IN_FLIGHT` = 1 GiB, so each joined row carries 512 MiB.

Everything else keeps stage 2's price: continuations, resumed rows, chats, fp16, dflash/eagle3, and a floor short of the context.

**Measured, A2 trace** (tiny GPU engine: 8 layers, 8 kv heads × 128, floor 32768; rows of 300/700/1500 tokens). "Above the group" is measured against the bound; "beyond charge" is the raw peak minus the charge (≤ 0 means covered):

| window | repair change | repair step | released change / step | bound |
|---|---|---|---|---|
| join → 2 rows | 256.0 MiB, charge −830 | 87.0, −1854 | 0.0 / **675.4** | 448 |
| join → 3 rows | 384.0, −1285 | 288.4, −1381 | 0.0 / **1131.8** | 576 |
| leave 3 → 2 | 45.2, −1432 | −249.5, −970 | 0.0 / **783.3** (charge +62.6) | 576 |
| leave 2 → 1 | 0.0, −580 | −706.0, −529 | 0.0 / −125.5 (charge +39.4) | 448 |

Verdict: A2 PASS. Tokens and per-row digests are equal. The repaired engine's capacities are all 32768; the released engine kept trimmed views.

**Measured, real GPU worker** (8-layer model above, capacity 8192; a 7000-token row with rows of 100 and 150 beside it):

| rows | peak above base | charge (new) | without the decode share |
|---|---|---|---|
| 1 | ≤ 132 MiB | 341 | 341 |
| 2 | ≤ 859 | 1304–1312 | 280–288 |
| 3 | ≤ 1120 | 1956–1973 | 420–437 |

With the released price the same run gave a 3-row peak of 1121 MiB against a charge of 954.

**A3 figures** (the worker's pool set to the first model's sizes: floor 5.32 GB, layer and pinned 1.07 GB, 2048 elements; rows of 1500/800/400 + 100):

- **new price:** the third needs 19.18 GB beside the first two (6.40 GB per row after the raises).
- **released price:** the third needs 42.30 GB.
- **result:** under the test's limit (half-way between the two), three rows decode together with the new price; with the released price the third waits and at most two decode together.

**Real model, computed and not measured:** a row costs about 5.32 + max(1.07, ws + max(20.5 KB × w, 0.54 GB)). That is about 6.4 GB per row up to w ≈ 52K, and about 7.4 GB at 100K. The bound's known positive on the real model is from the earlier probe:

| rows | released peak − held | bound | broken by |
|---|---|---|---|
| 2 | 3.5 GB | 3.28 GB | 0.2 GB |
| 3 | 6.2 GB | 4.35 GB | 1.85 GB |

## Tests retired or changed

In `test_m87s3_join.py`, where the spec changes the figures:

- **`test_the_success_trace`.** It was a child process that emulated command buffers through `MLX_MAX_*`, with a bound of two layers. It now runs in-process with the A2 verdict (Part A, A2: the bound is "one layer of the group's rows + one row + 64 MiB"; two phases; raw peak against the charge). Its kinds are now join, join, leave, leave, and the fp16 last layer is also at the floor (A1: "the unquantized last one included").
- **`test_the_new_price_holds_wherever_joined_requests_decode_plainly`.** The measure now returns `(layer, elements)`, and a "short floor" case was added (A4: "only where the floor is the whole context").
- **Added:**
  - the last-layer join/leave tests (A1, S2);
  - the "a full group trimmed" leave case (S2);
  - the prompt-part ledger test (A4);
  - the GPU price test (A4, known positive);
  - A3;
  - the pause-failure test (A5, S4);
  - the pause/resume test (G2).
- **Failure traces:** kept; `_Fault` gained `note` and `check`.

In `../AC/tests/test_m87s3_check_a.py` (read-only, not changed), 5 tests no longer hold; the other 53 pass:

- `test_one_layer_peak_within_layer_copies_in_a_random_ordering[0-3]`: `AttributeError: … no attribute 'LAYER_COPIES'`. A4's new price retires the candidate's layer-copy constant; A1/A2's bound replaces it.
- `test_admission_formula_is_unchanged_without_a_layer_size`: `'WorkerAdmission' object has no attribute '_by_layer'`. The gate is now `_layered(key, holds, width)` (A4).

`m87s1_checker/` and `m87s2_checker/`: not changed; all pass.

## Commands and results

- `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s3_join.py mlx_vlm/tests/test_m87s1_*.py mlx_vlm/tests/m87s1_checker mlx_vlm/tests/test_m87s2_*.py mlx_vlm/tests/m87s2_checker` → 1262 passed, 1 xfailed (88.5 s). That run was before the ledger test was added (the file then had 108 tests). After adding it, `… -n 4 mlx_vlm/tests/test_m87s3_join.py mlx_vlm/tests/test_m87s2_admission.py` → 156 passed. The file alone: 109 tests in about 7 s.
- `… -n 4 mlx_vlm/tests/test_turboquant*.py mlx_vlm/tests/test_batch*.py mlx_vlm/tests/test_mtp_batch*.py mlx_vlm/tests/test_tq4_*.py mlx_vlm/tests/test_kv_prealloc.py mlx_vlm/tests/test_epicache_batch.py` → 1172 passed.
- `… -n 4 test_server.py test_generate.py test_apc*.py test_serial*.py test_session*.py test_dropped_upstream_guards.py test_cached_tokens_reporting.py test_batch_settings_fork.py test_native_retention_capacity.py` → 1166 passed, 23 skipped, **169 failed**.
  - The first run stopped at the cap of 10 with 23 failures.
  - I re-ran it with `--maxfail=60` (xdist ran past that) to list every failure. The listing shows 168 failures, all in `test_server.py`'s response-template and tool-parsing tests (`test_response_template_*`, `test_inkling_*`, anthropic/chat tool-call tests). Their error is "The model generated tool calls, but none could be parsed."
  - The environment has transformers 5.14.0, below the fork's 5.15.0 floor.
  - The one other id in the listing, `TestResponseGenerator::test_failed_batch_release_keeps_worker_alive`, came from a log line; alone it passes.
- `.venv/bin/python dev/ci.py style audits` → style ok; 8 audits ok; `check_upstream_test_copies.py` FAIL with 229 new cases, the known transformers 5.14 count.
- `.venv/bin/python -B -m pytest … ../AC/tests/test_m87s3_check_a.py` → 53 passed, 5 failed (see above).
- Revert check: with the pause fix disabled, the pause-failure test fails (the batch is touched four more times); with it restored, it passes.

## What could not be satisfied, and why

- **Not run on the real model.** The brief forbids real weights. The real-model figures above are computed from the earlier probe's sizes.
- **The 168 `test_server.py` failures were not run on the released commit.** I attribute them to transformers 5.14 from the error text alone; checking out the released tree in the copy would have meant writing outside the allowed files.
- **The in-flight term was measured only on the tiny GPU model.** `_IN_FLIGHT / 2` per joined row comes from flat 0.74–0.98 GB peaks there. On the first model the layer term (1.07 GB) dominates. On small models the term over-charges.
- **Contradiction with the spec.** The spec says a lone request never takes the fast kernels. In the code, a lone unpadded row does take them (`_turboquant_attention_applies`). I charge what runs: the step workspace alone, raised when a peer joins.
- **Continuations keep stage 2's price, as A6 says.** On the GPU worker, stage 2's formula fell short for three ordinary rows at 7000 tokens (peak 1121 MiB against a charge of 954). Ordinary rows now use the new price. A wide continuation group on the GPU is still priced by that formula; the pause/resume test covers only narrow widths (≤ 1508).
- **Over-charge after a leave.** Raised peers keep their raise after the wide row leaves, until they end. This is safe but means fewer rows are admitted.
- **Simpler choices taken:**
  - the new price is limited to ordinary groups;
  - continuations and the fp16 layout are left exactly as released;
  - A3's sizes are set on the real worker's pool rather than taken from a model that large.
