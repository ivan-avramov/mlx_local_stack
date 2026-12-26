# M87 stage 2, Part S: implementer's report

Copy: worktree `m87s2/instr` (base `a37daef02`, spec s45 v0.6). Nothing committed or pushed.

## Files

| file | what | lines |
|---|---|---|
| `benchmark/bench/m87_s2_witness.py` (new) | the witness: copies at captures, checks at restores, known positives, the wrapping and the import hook | 718 |
| `benchmark/bench/m87s2_witness_hook/sitecustomize.py` (new; the dir holds nothing else) | start-up hook: arms the witness in the model worker only | 41 |
| `benchmark/bench/m87_s2_served.py` (changed) | `run --witness`, the env check, the witnessed-record marking, `witness-verdict` | +178 −9 |
| `benchmark/bench/tests/test_m87_s2_witness_stack.py` (new) | stack side, fake server (26 tests) | 296 |
| `benchmark/bench/tests/test_m87_s2_witness_worker.py` (new) | the witness on the fork's tiny real worker (15 tests) | 334 |
| `benchmark/bench/stack_gate_lanes.json` | the two new test modules approved (parallel lane, scan clean); shared fingerprint refreshed `905bb6e98acc → aec71c6a5604` | +12, fingerprint |
| `benchmark/bench/tests/test_c432_impl_lanes.py` | pinned approved count 463 → 465, with a dated comment | +1 −1 |

That is **937 added non-test lines, over the 700-line aim.** The witness module alone is 718. Most of it is the restore check (continuation, verify block, positives) and the signature checks of the wrapping. I did not trim further.

The shared fingerprint was refreshed with `--by implementer` (`refresh-shared` printed "review and commit it"). Its dry run listed exactly my three bench changes: two added, one changed. **The refresh and both approvals need a reviewer's look before commit.** Any further edit to these bench modules makes the fingerprint stale again.

## How the witness is loaded; what it wraps

- **Entry.** `run --arm apc --witness` adds `PYTHONPATH=<repo>/benchmark/bench/m87s2_witness_hook` to the arm's environment. The launch first unsets PYTHONPATH, then mlx-serve copies its environment into the worker.
  - The environment check accepts exactly that path (realpath). Without `--witness`, any PYTHONPATH is refused.
  - `witness_facts()` refuses if the hook dir holds anything besides `sitecustomize.py` and `__pycache__`. It records the portable hook and module paths and the sha256 of each.
  - `--witness` is refused on any arm other than `apc` and on `capacity`.
- **Worker only.** `sitecustomize.py` arms the witness only when `sys.orig_argv` names `mlx_vlm.server`, either as the script basename or as `-m mlx_vlm.server`. In any other process it does nothing: the router, uv and helpers run unchanged. It then chains any other `sitecustomize` on `sys.path`.
- **Arming.** `arm()` wraps the modules already imported. Otherwise it puts a post-import finder on `sys.meta_path` that wraps each module right after it executes. It emits `SABLE_M87S2_WITNESS {"event":"armed",…}` on stderr, which lands in the worker log.
- **Wrapped functions.** Signatures are checked before wrapping. A missing function or a different signature raises `WitnessError`, which fails loudly.
  - `mlx_vlm.apc_serial.SerialSlotPool.select`: spies on the `report` callback for the route; after the call, runs the check of the restore.
  - `SerialSlotPool.capture`: copies the state when a new point is created.
  - `SerialSlotPool.end_request`: copies what the request kept (end, replay end, cancel cut); checks the stored record's tokens; frees copies no record can use.
  - `SerialSlotPool.retire_turn`: notes the prompt end, the return value and the canonical ids.
  - `SerialSlotPool.mark_unfinished` and `SerialSlotPool.clear`: mark the request unfinished; sweep the copies.
  - `apc_serial.media_items`: the request's placeholders and the witness's own digest of the medium.
  - `mlx_vlm.generate.dispatch._prime_cached_prefix_rope_state`: the model, held by weakref.
- **Harness.** The witness loads the A1 harness from `<mlx_vlm>/tests/test_m87s2_a1.py` of the served fork, by path, executing only the part before `import pytest`. It records the harness sha256. All cloning, comparing, perturbing and cutting uses that harness, never the pool's code.
- **Faults.** An exception inside the witness becomes a `fault` entry naming the line; the wrapped call goes on unchanged. On the stack side:
  - a fault entry, no `select` entry for a request, or a wrong witness sha means **harness fault**, and that case is rerun;
  - twice means the run aborts with the record marked aborted, never PASS.

## Each check and its seeded fault

| check | seeded fault | test |
|---|---|---|
| used rows bit-equal | `_Route.own` hands a cache with one changed KV row (`H.perturb_kv_row`) | worker `test_a_restore_with_one_changed_row_fails`: a non-equal row whose difference is in `keys` |
| metadata equal | `_Route.copy` hands changed metadata (`H.perturb_metadata`) | worker `test_a_restore_with_changed_metadata_fails`: the copy rows fail |
| recurrent state of the boundary | `serial.cut_layers` keeps the later recurrent state (`H.cut(…, keep_later=True)`) | worker `test_a_restore_with_the_later_recurrent_state_fails` |
| witness present | copies at prefill points suppressed | worker `test_a_restore_whose_witness_copy_is_missing_fails`: `missing` and not equal. Stack `test_a_restore_without_a_witness_copy_fails` gives the verdict FAIL |
| another medium at equal ids | the pool's `identical_below` ignores media | worker `test_another_picture_at_equal_token_ids_finds_no_witness`: missing, `other_media_copies ≥ 1` |
| witness changes nothing | the witness touches the handed cache after its check | worker `test_a_witness_that_changes_an_answer_is_seen_by_the_comparison`: answers differ from the unwitnessed run. Stack `test_a_witness_that_changes_an_answer_is_void_and_named` (answer and start) gives VOID, named; `test_a_differing_answer_after_a_differing_row_is_listed_not_void` |
| fault in the witness ≠ changed answer | `Witness.check` raises | worker `test_a_fault_inside_the_witness_is_a_fault_entry_and_changes_no_answer` (answers identical). Stack `test_a_fault_inside_the_witness_reruns_its_case` |
| each way occurs | the fake drops each way in turn | stack `test_a_way_that_does_not_occur_is_void_and_named` (parametrized, 7 ways); `test_two_settings_count_together_toward_the_ways` |
| each known positive fires | the fake reports each positive unfired | stack `test_a_known_positive_that_never_fires_is_void` (parametrized, 3) |
| every warm request has a row | a warm request without a check | stack `test_a_warm_request_without_a_witness_row_fails` |
| stored record's tokens | label mismatch | stack `test_a_label_of_other_tokens_fails` |
| missing function or other signature | `capture` with another signature; `capture` deleted; prime with another signature | worker `test_a_missing_function_or_another_signature_fails_loudly` |
| loaded only in the worker | the hook in a non-worker script, and in a script named `mlx_vlm.server` | worker `test_the_hook_does_nothing_outside_the_model_worker`, `test_the_hook_arms_the_worker_and_wraps_the_pool_once_imported` |
| witness not loaded | no witness lines | stack `test_a_witness_that_did_not_load_is_a_harness_fault_never_a_pass` (aborts) |

On the clean script, `test_every_restore_has_an_equal_witness_row_and_the_ways_and_positives_occur` checks the following:
- Every warm request has an equal row at its cached boundary.
- The ways `live`, `live_cut`, `apc`, `copy`, `after_replay` and `after_cancel` occur.
- All three known positives fire, with the verify block, 16 steps and a logit difference of 0.0.
- A live cut records its retained end and how its later rows had been written.

The script is: X t1; Y t1 with X's system prompt; X t2; X t3 editing t2; C t1 cancelled after 2 tokens; C t2. It runs at `max_hot 1`.

`test_a_text_turn_after_a_picture_is_witnessed` covers `after_medium`. `test_the_witness_changes_nothing` shows the same tokens and starts as without the witness. `test_copies_are_freed_when_no_record_can_use_them` shows copies held during the run and 0 after a reset.

## Commands run and results

1. `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_served.py benchmark/bench/tests/test_m87_s2_witness_stack.py benchmark/bench/tests/test_m87_s2_witness_worker.py`
   → **80 passed, 1 skipped** in 14.8 s. The worker module skips here with the stated reason: `…/src/mlx-vlm/mlx_vlm/apc_serial.py has no stage 2 SerialSlotPool`.
2. `PYTHONPATH=benchmark ../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_witness_worker.py`
   → **15 passed** in 5.0 s; a second run gave 15 passed in 7.9 s.
   - The fork venv's editable install points at a different checkout that has no stage-2 pool. So the module puts `Path(sys.prefix).parent` (= `../impl`) first on `sys.path` when it holds `mlx_vlm/apc_serial.py`. The hook's subprocess tests pass that tree on PYTHONPATH too.
   - The first runs found and fixed one witness bug: copies taken at the end of a request had no writer.
3. `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_c432_impl_lanes.py benchmark/bench/tests/test_parallel_stack_gate.py`
   → **115 passed**. This is after the approvals, the count update and `refresh-shared`. Before them, 1 failed on the pinned count and the stale fingerprint.
4. `python -m bench.stack_lanes scan` on the two new modules: no hazards.

## The served runs and the verdict, per model

`<S>` is the frozen schedule from `bench.m87_s2_served freeze`. `<apc arm>` is the apc stack worktree; P and G are as in Part P. Run the four legs one at a time, idle between them, under the usual router and box checks.

```
python -m bench.m87_s2_served run --arm apc --model <full registry name> --schedule <S> --arm-worktree <apc arm> --vlm-pin P --serve-pin P --apc-memory-limit-gb G --out apc-<model>.json
python -m bench.m87_s2_served run --arm apc --witness --model <full registry name> --schedule <S> --arm-worktree <apc arm> --vlm-pin P --serve-pin P --apc-memory-limit-gb G --out witnessed-<model>.json
python -m bench.m87_s2_served run --arm apc --apc-max-hot 1 --model <full registry name> --schedule <S> --arm-worktree <apc arm> --vlm-pin P --serve-pin P --apc-memory-limit-gb G --out apc-hot1-<model>.json
python -m bench.m87_s2_served run --arm apc --witness --apc-max-hot 1 --model <full registry name> --schedule <S> --arm-worktree <apc arm> --vlm-pin P --serve-pin P --apc-memory-limit-gb G --out witnessed-hot1-<model>.json
python -m bench.m87_s2_served witness-verdict --schedule <S> --witnessed witnessed-<model>.json --witnessed witnessed-hot1-<model>.json --apc apc-<model>.json --apc apc-hot1-<model>.json --out witness-verdict-<model>.json
```

- The models are Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed and Ornith-1.0-35B-mlx-uniform-4bit.
- An existing Part P `apc` record of the same build and arguments serves as the default-hot twin. The `--apc-max-hot 1` witnessed run needs its own unwitnessed `--apc-max-hot 1` twin.
- `witness-verdict` exit codes: 0 PASS, 1 FAIL, 3 VOID, 2 refused. It prints the per-request table.

## What the spec left open, and what I chose

- **Copy identity.** A copy is keyed by content: boundary, token-prefix hash, media key and salt, not by point object. Merged or shared points and a copy's points therefore find the source's copies. A key may hold several copies; a restore is equal if it equals one of them (newest first). The row names which copy matched (writer, how written).
- **Media key.**
  - no placeholder below the boundary: `"none"`;
  - every placeholder below the boundary: the witness's own digest of the medium's inputs;
  - placeholders on both sides of the boundary: no key, so a restore there is reported missing, which is a FAIL. On the served models a restore lands on text boundaries, so I expect none.
  - Continuing after a picture with text tokens is a normal check: way `after_medium`.
- **Ways.** `after_replay` means the restored rows include a canonical-replay segment. `after_cancel` means the copy's writer ended unfinished (a cancel or an error).
- **Known positives.** They run only on restores of up to 16384 tokens, each until it has fired once per process. `later_recurrent` must be seen both by the comparison and in the logits.
- **Verify block.** 3 tokens, one accepted and the rest rolled back via `_mtp_verify_target` + `commit`. It runs only when the model has `speculative_logits_from_hidden`; otherwise `verify_block: 0` in the row.
- **Restored state.** The model's position state (underscore names containing rope or position, on the model, the language model and its inner model) and `mx.random.state` are snapshotted and restored exactly around each continuation. The handed cache is only cloned, never written.
- **Memory.** Copies are full used-row copies in host numpy, outside MLX accounting, with no delta sharing between copies. They are freed after every request and every `clear` when no record's points or retained end can use them.
- **Fully KV layouts.** Cut at arbitrary boundaries, they would have no witness. Both served models are hybrid.

## Expected costs per model (estimates, not measured on the served models)

- **Copy size, KV at the boundary.**
  - Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed (TurboQuant 4-bit KV): about 0.15 GB at 10K and 1 GB at 70K.
  - Ornith-1.0-35B-mlx-uniform-4bit (fp16 KV): about 0.5 GB at 10K and 3.5 GB at 70K.
- **Copies per request.** Up to about 8 (interval 2048, capture budget 8). In the crossing case, host memory held by the witness could reach about 25 GB on Ornith-1.0-35B-mlx-uniform-4bit. **Check the box's headroom before the 70K cases.** I could not read it here.
- **Per restore.** Transiently about two copies on the device, plus the continuation.
- **Time.** About 1–2 s per copy at 70K. The check (chunk of up to 64 tokens, 16 steps and a verify block, on both sides) takes about 2–5 s at 70K and well under 1 s at 10K. On the tiny model each check took milliseconds.

The witness's timings land in each row (`witness_s`, `copy_s`, `copy_bytes`). The verdict summarizes them, so the first witnessed run replaces these estimates with measured numbers.

