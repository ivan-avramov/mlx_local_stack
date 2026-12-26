# M87 stage 2, slice C: implementation report (scopes 7 and 9)

Copy: `implc`, branch `m87/stage2-c`, on HEAD `f9a21019` (slice A plus slice B's first candidate). Nothing is committed. Spec: `s44-m87-s2-parity.md` v0.7.

## Files

| file | change |
|---|---|
| `mlx_vlm/apc_admission.py` | **added** (fork-only). `WorkerAdmission`, the one ledger both routes ask. Also `Charge`, `charge_for`, `media_bytes` (the tower bound) and `engine_bytes` (what an engine's caches hold). |
| `mlx_vlm/apc_serial.py` | changed. `SerialSlotPool.pending()`. `fits` and `_room_feasible` count it. `reclaimable()` factored out of `_room_feasible`. `hold_cache_limit` / `release_cache_limit`: the limit stays down while charges run. `MemoryWindow.seen`, plus the `_OPEN_WINDOWS` WeakSet fold (the peak scheme). |
| `mlx_vlm/server/generation.py` | changed. `name_request_for_policy` and `_Admitted` (one request's windows, report and charge). The ledger is built in `_initialize_engine`. New methods `_admit_outside_pool`, `_serial_turn`, `_end_inline`, `_settle_admission`. Admission is woven into `_run_batches`, `_start_batch_request`, `_schedule_continuations`, `_release_batches`, `_run` teardown, `_emit_responses` / `_apply_cancellations` (row outcome), `_serial_zero_budget_report` and `_process_cached_request`. |
| `mlx_vlm/generate/dispatch.py` | changed. `_charge_towers`: the towers of a request the pool serves are charged before they run, on both picture paths of `stream_generate`. |
| `mlx_vlm/server/openai.py` | changed. Each request is named by its response id under the policy (completions, responses, and chat when the policy names it). Capacity mapping on `/v1/completions` and `/v1/responses`: 503 non-streamed, the error code in the stream. |
| `mlx_vlm/server/anthropic.py` | changed. One `msg_` id is shared by the memory line and the response. Capacity maps to 503 / `overloaded_error`, streamed and not. |
| `mlx_vlm/server/app.py` | changed (scope 9). `_tq4_gate_apc_namespace` is deleted, and the call is back to upstream's `model_namespace=_apc.apc_disk_namespace(...)`. |
| `mlx_vlm/tests/test_m87s2_admission.py` | **added**. 19 tests, about 3.5 s with `-n 4`. |
| `mlx_vlm/tests/test_w4_impl_config.py` | changed (scope 9). The Design 4 namespace section is retired. |
| `mlx_vlm/tests/w4_frozen_d2/test_w4_candidate_interface.py` | changed (scope 9). The Design 4 section is retired. |
| `mlx_vlm/tests/w4_frozen_d4/test_w4_fix_round.py` | changed (scope 9). The row 1 section is retired. |

**Slice B's code I touched:** none of its logic. `dispatch.py`'s `_cache_picture_features` / deferred-picture block was re-indented under one `encode_now` test, so the tower charge can sit in front of it. The behaviour is unchanged.

`_start_batch_request` (admitted inputs) changed in three small ways:
- it binds the charge to the row;
- it reuses the uid a waiter already reserved;
- it skips a second `GenerationContext` for that waiter.

## The admission in ten lines

1. There is one object, `WorkerAdmission` (`apc_admission.py:186`), on the GPU thread. The serial pool reads it through `pool.pending()`.
2. A batch row, or an inline chat the pool cannot take, is charged before its first model work (`charge_for`). The charge is the most it can add until it ends:
   - `ROW_TRANSIENT=2` × the row's KV at its width (the full-capacity floor, or wider), plus the widening of narrower rows in its group;
   - plus max(prefill chunk, decode step) workspace, plus the prompt embeddings, plus its towers.
3. `decide` calls `pool.make_room(charge)`, which is scope 4's order. The losses go into that request's windows. It returns `admit`, `wait` or `refuse`.
4. `wait` is returned when it fits once the charged rows end (`fits_after_rows`). `refuse` is returned when it would not fit even then, with every idle record gone: `APCColdCapacityUnavailable`.
5. Nothing is dropped or compacted for a request that waits or is refused (`make_room` is a no-op when infeasible).
6. `pending()` per group is the group's charges minus what its engine holds now (`engine_bytes`). `pool.fits` and `_room_feasible` add it, so serial requests are admitted against what rows can **still** add.
7. A charge ends when its row leaves its group (finished early, cancelled, failed, engine dropped, paused). `settle` releases it, and the allocator-cache limit is restored only when no charge and no serial request is left.
8. A paused continuation's charge ends at the pause. It stays resident in the reader and is never dropped by the pool. Its resume is charged and decided like new work, and never ahead of a waiter.
9. A serial chat waits only if its worst case (a cold floor + one full-capacity chunk + towers) cannot be made room for now but could once rows end. It is never refused at the gate; its own stage 1 checks decide the rest.
10. Waiting is head-of-line in arrival order. The waiter stays first in `admitting` while rows step, and it is retried only when the ledger's version changes. Keep-alives go out at the heartbeat interval. A waiter's reserved uid makes it cancellable at once.

## Scope lines: where, and which test

| spec / brief line | implemented | test (`test_m87s2_admission.py`) |
|---|---|---|
| s7 "admitted on the GPU thread before its first model work; charged the most it can add" | `_run_batches` → `_admit_outside_pool` (`generation.py:3814`) before `_log_prefill_started` / `_join_group`. `charge_for` (`apc_admission.py:219`) | `test_the_success_trace`, `test_rows_run_within_their_charges_and_report_under_their_ids` |
| s7 "room is made in scope 4's order" | `decide` → `pool.make_room` (`apc_admission.py:276`) | `test_a_batch_request_with_a_full_pool_fits_waits_or_is_refused`, `test_the_success_trace` (LRU `a` compacted, its own `compact` window) |
| s7 "KV as the engine allocates it" (prealloc floor, concatenating join, padding) | `row_bytes`, `ROW_TRANSIENT`, widen term | `test_the_serial_checks_count_what_running_rows_can_still_add` (widen), real peak test |
| s7 "same allocator-cache allowance" / brief "cache limit in force while batch rows run" | `decide` → `hold_cache_limit`. `release_cache_limit` keeps it while charges exist (`apc_serial.py:2355-2370`) | `test_the_serial_checks…` (`_saved_cache_limit` set, then restored), `test_a_cancelled_waiter_goes_at_once_and_unload_ends_a_waiter` (restored at unload) |
| brief "`fits` counts the unallocated part of running rows, also in the serial route's own checks" | `pending()`, `fits`, `_room_feasible` (`apc_serial.py:1862-1875, 2239`) | `test_the_success_trace` (serial request sees pending = charge − row), `test_two_batch_requests_together…` |
| s7 "encoding pictures … charged before it starts" (both routes) | serial pool route: `_charge_towers` (`dispatch.py:797`, called at 1527 and 1998). Batch route: `charge_for(..., inputs)` → `media_bytes` | `test_the_tower_charge_bounds_the_allocators_peak` |
| s7 "while running rows hold the room it waits, and they go on" | `held` head in `_run_batches`; rows step in the same pass | `test_two_batch_requests_together…`, `test_a_row_that_ends_otherwise…` |
| s7 "cannot fit although everything idle was dropped → stage 1's capacity error" | `decide` → `refuse`; `_admit_outside_pool` fails the request | `test_the_failure_trace`, `test_a_batch_request_with_a_full_pool…` |
| s7 "paused continuation: counts as resident, pool never drops it, resuming admitted like new work" | `_settle_admission` → `admission.paused`; resume in `_schedule_continuations` (`generation.py:4249`) | `test_the_failure_trace` (paused row untouched, resumes later), `test_a_paused_continuation_resumes_like_new_work_after_the_pool_filled` |
| s7 "Block-pool entries do not exist here" | unchanged (`_new_batch` passes no manager under the policy) | none |
| s9 "The TQ4-gate disk namespace goes (L52 (4))" | `app.py:1291` upstream form; helper deleted | retired tests below; `check_dead_helpers` / `check_call_arguments` green |
| crit. 1 "fits, waits, or refused, paused state the only holder" | ledger | `test_a_batch_request_with_a_full_pool_fits_waits_or_is_refused` |
| crit. 1 "a serial request that waits for a running batch does get its turn" | `_serial_turn` (`generation.py:3872`) | `test_a_serial_request_waits_for_a_running_row_and_gets_its_turn` |
| crit. 3 interface: one memory line under the response id; windows `admission`…`retire`, `prefill`/`decode` between, true peaks, pool facts | `_Admitted` + `_SerialMemoryReport`. The names come from `name_request_for_policy` | `test_the_success_trace`, `test_rows_run_within_their_charges_and_report_under_their_ids` (shared edges, ids = `cmpl-…`) |
| crit. 3 "a reset of the one peak counter must not hide a peak from another's window" | `_OPEN_WINDOWS` fold (`apc_serial.py:425, 445`) | `test_a_reset_for_one_request_never_hides_a_peak_from_another` |
| crit. 3 "a waiting request's `admission` window stays open" | `_Admitted` opens it at the first attempt; `prefill` begins only at admit | `test_the_failure_trace` (refused: one `admission` window), `test_a_cancelled_waiter…` (outcomes) |
| crit. 5 / brief "APC off: nothing changes" | every path is gated on the ledger or pool existing | `test_without_the_serial_policy_nothing_changes`; the regression and second sets pass |

**Traps (brief):**

| trap | test |
|---|---|
| two batch requests admitted together, the second against the first's rest | `test_two_batch_requests_together_the_second_against_the_firsts_rest` (records the rest = charge − row at the second's decision; it waits) |
| early end gives the rest back | same test (budget 40, the row ends at 2) and `test_the_success_trace` (50 → 4) |
| a failed, cancelled or engine-failed row gives its charge back | `test_a_row_that_ends_otherwise_gives_its_charge_back[cancelled, start_failed, engine_failed]` |
| an engine failure while something waits | `[engine_failed]` of the same test (the waiter is served) |
| a serial request with a running row near the limit: compacts/drops or waits, never refused while the row's end would make room | `test_a_serial_request_waits_for_a_running_row_and_gets_its_turn`, `test_the_success_trace` (b compacted for the chat) |
| a waiter and a stream of small serial requests | `test_a_waiter_is_not_passed_by_a_stream_of_small_serial_requests` |
| the pool's restore source and running record never dropped for a batch request | `test_the_running_record_and_its_restore_source_are_never_dropped` |
| continuation paused, pool filled, then resumed | `test_a_paused_continuation_resumes_like_new_work_after_the_pool_filled` |
| zero-budget request | `test_a_zero_budget_batch_request_is_reported_and_never_charged` |
| unload while a request waits | `test_a_cancelled_waiter_goes_at_once_and_unload_ends_a_waiter` |
| a cancelled waiter goes at once; heartbeats keep a waiting stream alive | same test; heartbeats in `test_a_serial_request_waits…` (`beats >= 1`) |

**The peak scheme (simplest found):** there is one MLX peak counter, and every window edge of every request resets it. Each edge first folds the raw peak it resets into every open window's `seen`, and `peak = max(raw, seen, start, end)`. A window's peak is therefore the highest peak any edge read while it was open. That is an upper bound of its own work's peak, which no other request's reset can hide. Overlapping requests over-report rather than under-report.

## Request paths

| path | worker loop | covered | how / why not |
|---|---|---|---|
| `/v1/completions`, streamed and not | `_run_batches` | yes | batch charge |
| `/v1/responses`, streamed and not | `_run_batches` | yes | batch charge |
| `/v1/messages`, streamed and not | `_run_batches` | yes | batch charge |
| continuations (`session`) | `_run_batches` | yes | batch charge (`_batch_key`); pause ends the charge; resume decided like new work |
| chat request with no prefix policy / no chat state (ordinary row) | `_run_batches` | yes | batch charge |
| chat with `prompt_cache_state` and no session (legacy cached inline) | `_run_batches` → `_process_cached_request` | yes | inline charge (key None), released at its end |
| serial chat the pool cannot take (`_serial_text_apc(request) is None`) | `_run_batches` → `_process_serial_request` | yes | inline charge |
| serial chat the pool serves | `_run_batches` → `_process_serial_request` | yes | stage 1's own admission + `pending()`; the gate waits while rows hold its worst case; towers via `_charge_towers` |
| dflash / eagle3 chats (never serial) | `_run_batches` | yes | batch charge |
| zero-budget request (any) | `_run_batches` | yes (nothing to charge) | answered before model work; a batch one prints a one-window memory line and carries no `apc_memory` chunk |
| `/v1/embeddings`, reranking | not the worker | **no** | they run their own model groups on request threads, outside `ResponseGenerator`, so the pool's thread never sees them |
| audio speech / transcription / translation, image generation and edit, meshes | not the worker | **no** | same: separate model groups and threads |
| diffusion models | `_run_diffusion` | **no** | a diffusion model's worker runs this loop instead of `_run_batches`, and `generate` never makes a diffusion request serial, so the ledger is not consulted there |
| distributed workers | `_run_distributed_batches` | **no** | the serial policy is off when a distributed worker is set (`serial_prefix_policy`) |
| serial pool reset items (`_SerialPoolReset`) | `_run_batches` | n/a | GPU-thread control items, no model work |

## Charges against measured peaks (tiny models, real allocator)

**Batch rows.** Tiny Qwen 3.5 text, `KV_PREALLOC_TOKENS=512`, CPU. Peak is the true peak above the first admission's start.

| run | charge | measured peak |
|---|---|---|
| one row, 12-token prompt, 24 tokens | 328,000 | 238,990 |
| two rows of 12 joined | 2 × 328,000 | 301,286 |
| two rows of 200 / 100 tokens joined | 2 × 1,440,960 | 913,072 |

The test `test_rows_run_within_their_charges_and_report_under_their_ids` asserts `0 < peak − start ≤ Σ charges` on the 200/100 case.

**Towers.** Tiny Qwen 3.5 vision, depth 2, measured as allocator peak minus active before. The bound was raised by an input-copy term after the first measurement: at 1024 patches the ratio was 1.47 without it.

| width / heads | 8×8 patches | 16×16 patches | 32×32 patches |
|---|---|---|---|
| width 32, 1 head | peak 849,960, bound 5,042,176 | peak 2,841,496, bound 7,979,008 | peak 10,985,984, bound 25,624,576 |
| width 64, 4 heads | peak 1,052,552, bound 5,353,472 | peak 3,209,864, bound 10,403,840 | peak 14,729,284, bound 54,198,272 |

- The bound is never below the peak; it is 2.3–5.9× the peak.
- The test asserts `peak ≤ bound ≤ 8·peak + 8 MB` on three grids.
- A tower config naming no width or depth is charged `UNBOUNDED_TOWER_FACTOR (64) × input bytes + 4 MB`. That case is asserted in the same test.

## Retired or changed tests (scope 9: "The TQ4-gate disk namespace goes (L52 (4))")

All of these test `_tq4_gate_apc_namespace` or its store names, which no longer exist. `apc_disk_namespace` itself stays and is still covered by its own tests.

- **`test_w4_impl_config.py`**, Design 4 section. Removed: `BASE_NS`, `apc_namespace`, `_gated_store_name` and `LONG_MODEL_PATH`, plus these tests:
  - `test_the_loader_namespaces_the_apc_through_the_gate_helper`
  - `test_apc_namespace_unchanged_without_the_key`
  - `test_apc_namespace_is_per_policy_with_the_key`
  - `test_gated_store_names_differ_for_kv_settings_on_a_long_model_path`
  - `test_gated_store_name_distinguishes_mode_and_threshold`
  - `test_long_namespace_unchanged_without_the_key`
- **`w4_frozen_d4/test_w4_fix_round.py`**, row 1. Removed (the docstring paragraph is replaced by a retirement note):
  - `test_gated_store_names_keep_every_kv_fingerprint_part` (4 params)
  - `test_gated_store_names_keep_the_adapter`
  - `test_gated_name_is_bounded_and_survives_the_cut` (4 params)
  - `test_gated_name_depends_on_mode_and_t_and_is_stable`
  - `test_ungated_namespace_is_unchanged` (3 params)
- **`w4_frozen_d2/test_w4_candidate_interface.py`**, Design 4 section. Removed:
  - `test_apc_namespace_unchanged_without_the_key` (3 params)
  - `test_apc_namespace_is_per_policy`
  - `test_apc_namespace_keeps_the_kv_fingerprint_within_the_128_character_store_name`

`m87s1_checker/` and `m87s2_checker/` are not touched.

## Commands run and results

- `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s2_admission.py` → **19 passed, ~3.5 s**. Run 5 more times in a loop: 19 passed each time.
- **Regression set** (brief's list) → **891 passed, 1 xfailed** (base 872 + 19 new).
  - A first run gave 844 passed, 10 errors in `test_mtp_session_cancel.py`. The cause was my new tests leaving the default device at CPU (the tiny-worker loader sets it). Fixed with a restoring autouse fixture, and the rerun is the 891.
- Regression set + `test_batch_settings_fork.py`, `test_w4_impl_config.py`, `w4_frozen_d2`, `w4_frozen_d4`, after formatting → **1115 passed, 1 xfailed**.
- **Second set**: `test_server.py`, `test_generate.py`, `test_snapshot.py`, `test_prompt_cache_lifetime.py`, `test_prompt_end_retention.py`, `test_kv_prealloc.py`, `test_batch_settings_fork.py`, `test_w4_impl_config.py`, `test_w4_impl_gate.py`, `w4_frozen`, `w4_frozen_d2`, `w4_frozen_d4` → **3165 passed, 24 skipped**.
  - One `PytestUnhandledThreadExceptionWarning` (`_admission_lock` missing on a test fake) is pre-existing; that line is not in my diff.
- `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 mlx_vlm/tests/test_native_retention_capacity.py`, in its own process → **9 passed**.
- **Mutation checks**, each reverted at once:

  | mutation | result |
  |---|---|
  | `pending()` → 0 | 6 tests fail |
  | the fold removed | the peak test fails |
  | `decide` without `wait` | 7 tests fail |
  | `settle` never releasing | the file **hangs** (waiters never admitted) instead of failing |

- **`dev/ci.py style audits`.** The audits read the git index, so I ran them twice:
  1. On the plain index (= HEAD).
  2. Through a temporary `GIT_INDEX_FILE` holding the working tree (HEAD + my changes and new files). The copy's real index was not modified.

  Results on the working tree:
  - **style**: black and autoflake pass (autoflake removed one unused import from my test; black reformatted my two new files). isort fails only on slice B's `mlx_vlm/tests/test_m87s2_media.py` (an import order already wrong at HEAD); I put that file back as it was each time.
  - **audits**: 8 of 9 green. `check_fork_markers.py` fails on `mlx_vlm/generate/dispatch.py` 780–794, which is slice B's `_cache_picture_features`. Its marker is in a docstring, not a `# Fork:` comment, and the same hunk fails on HEAD (779–793). My hunks are covered.

## What could not be satisfied, or is weaker than asked

- **Not covered by the limit:** embeddings, reranking, audio, image generation and meshes. They run outside the GPU worker in their own model groups (table above).
- **Serial gate is a bound, not the actual plan.** A serial chat waits on (cold floor + one full-capacity chunk + towers). A plan that needs more (a restore copy, a capture beside a running row) is decided by stage 1's own checks, which now count `pending()`. Such a request can be refused there even though a row's end would have made room.
- **The resume charge** uses the width recorded at first admission (prompt + budget), not the checkpoint's measured size.
- **Drafter caches are not charged on the batch route.** The DFlash/MTP drafter caches of batch rows are outside `charge_for`.
- **Legacy cached inline route.** It reports outcome `done` unless the request set `ended` or was cancelled through `serial_cancel`.
- **Zero-budget batch request** prints its one-window memory line but sends no `apc_memory` chunk. Stage 1 sends one only for serial requests.
- **`/v1/messages` capacity** maps to 503 `overloaded_error` (Anthropic's type), not `serial_apc_capacity_unavailable`, matching that protocol's error shape. The compaction endpoint's errors are not remapped.
- **Raw-path towers inside the prefill** (pictures not encoded ahead) are charged together with the first prefill chunk's workspace, not separately.
- **Slice B items reported, not fixed:** the isort order in `test_m87s2_media.py`, and the missing `# Fork:` marker on `dispatch.py::_cache_picture_features`.
- **Spec vs brief:** spec s7 charges picture encoding for "a request the pool serves", and the brief says "on both routes". Both are done: the batch route includes towers in `charge_for`. No contradiction remains.
