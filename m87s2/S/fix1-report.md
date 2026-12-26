# Fix round 1: M87 stage 2, Part S (the witness)

Copy: the `instr` worktree, uncommitted. Spec `s45` v0.6 Part S (read-only). Fork `../impl` (read-only, not changed).
Only findings 1 to 5 were fixed. Nothing was committed or pushed. No server, router, Docker or real-size model was started.

## Per finding

### 1. A kept state is copied before the pool's own code touches it (`m87_s2_witness.py`)
- **Decode end.** The `end_request` wrapper now copies the live cache *before* the real `end_request` runs (`_end_pre` → `Witness.take_end`). This happens only for a finished, written, cached lease. `on_end` no longer copies anything after the store; it keeps the label check, the `end` entry and the sweep. If the pool stores something other than that state, no record holds the copy's key: it is swept, and the restore finds no copy (FAIL, `missing`).
- **Replay end.** `retire_turn`'s `canonical_prefill` argument is wrapped (`_replay`). The cache is copied the moment the replay returns (`how: replay`). `take_end` then sees this request's copy at that key and does not copy again.
- **The retire cut.** Before the replay runs, the cut cache is compared bit for bit with every copy for the prompt-end key, the request's own capture copy among them (`Witness.check_cut`). This emits a `cut` entry `{where, boundary, equal, diffs, copies_for_key}`. If there is no replay (no canonical ids, or the replay failed and was cut back), the same check runs on the stored prompt end after `retire_turn` returns (`where: the stored prompt end`). If the cut differs, the replay-end copy carries the differences (`Copy.flaw`). A restore from it is then never equal (`reason: the copy was written from a cut that differed from its prompt-end copy`). The verdict also FAILs on any `cut` entry that is not equal (`m87_s2_served.py`).
- **Cancel.** The witness no longer takes any copy from a state after a cut. A cancelled turn's restore is checked against the capture copy from the live cache. If that copy is missing, the row is a FAIL, never a copy of the cut result.
- Tests that failed before and pass now: the checker's `test_a_row_damaged_while_the_pool_stores_the_turn_is_seen` (a damaged row at the replay end) and `test_a_later_recurrent_state_kept_by_the_retire_cut_is_seen` (my baseline run on the first candidate: both FAILED).
- My own tests:
  - `test_a_row_damaged_while_the_pool_stores_a_decode_end_is_seen`: symmetric rendering, so a real decode end is restored from its `end` copy; the control is `test_the_decode_end_is_restored_from_its_own_copy`. It failed when I temporarily moved the copy back after `end_request`, and passes now.
  - `test_a_later_recurrent_state_kept_by_the_retire_cut_fails_the_cut_and_the_restore`.
  - `test_a_row_damaged_by_the_retire_cut_is_seen`.
  - `test_a_faulty_cut_stored_at_the_prompt_end_without_a_replay_is_seen`, with a clean control in the same test.
  - `test_the_retire_cuts_of_the_clean_script_equal_their_prompt_end_copies`.
  - The checker's cancel test (`test_a_cancel_cut_…`) still passes.
  - These were written after the fix. Apart from the decode-end test, none was run against the first candidate.

### 2. A restore must equal the copy of its source; several copies must agree (`Witness.check`)
- The first equal copy is no longer taken. The newest copy is the reference. Every other copy for the key is compared with it, and so is the handed state.
- If any copy differs: `equal_state: false`, `copies_equal: false`, `reason: "<k> of the <n> copies for this key differ from the newest: the source's cannot be told"`. A flawed copy (finding 1) also makes the row unequal.
- The verdict (`witness_verdict`) treats a row with `copies_for_key > 1` that is not `copies_equal: true` as a FAIL ("copies for this key not shown equal"), so a row cannot hide it.
- Tests that failed before and pass now: the checker's `test_a_restore_equal_to_a_damaged_second_copy_still_fails` (baseline: FAILED).
- New tests: `test_two_unequal_copies_for_one_key_fail_and_say_so` (worker) and `test_a_row_over_several_copies_not_shown_equal_fails` (stack).

### 3. A select at a boundary above 0 with no check is a FAIL; a cancelled request's start is compared (`m87_s2_served.py`)
- `witness_verdict`: every `select` entry with an integer `boundary > 0` and no `check` is a FAIL ("restored at b … and no witness row for that restore"), cancelled or not. The old check on `cached_tokens` stays.
- A cancelled request's start is now compared with its twin's. The start is the `restored_tokens` of its route line (`route_start`); the partial answer is not compared. A different or missing start with no differing row is VOID, named.
- To make that possible, `serve` records `routes` for a cancelled request on an apc arm too. It reads the log once for both `routes` and `witness`, and waits for the route line as for any apc request. The fake in `test_m87_s2_served.py` (`FakeLive.chat_cancel`) now writes that route line on apc arms.
- Tests that failed before and pass now: the checker's `test_a_warm_cancelled_request_without_a_witness_row_fails`. It FAILED with the new rule temporarily disabled, and passes with it on.
- New test: `test_a_cancelled_request_records_its_start_and_is_compared_by_it`. It covers both arms recording start 0, another start giving VOID, a missing start giving VOID, and another partial answer still giving PASS.

### 4. MLX's random state is saved and restored whatever its type (`save_state` / `restore_state`)
- In mlx 0.32.4, `mx.random.state` is a read-only `_RandomState` holding one uint32 key `[hi, lo]`. I checked this with a probe that was then deleted: item assignment raises.
- `save_state` now always keeps the key arrays and evaluates them. `restore_state` assigns them back when the state is a list. Otherwise it calls `mx.random.seed(hi << 32 | lo)`, which sets exactly that key, and then checks that the state equals the saved key. A state of any other shape, or a failed restore, raises `WitnessError`; inside a check that is a `fault` entry, which is a harness fault.
- Tests that failed before and pass now:
  - The checker's `test_position_and_random_state_are_put_back` (baseline: FAILED).
  - `test_a_check_whose_continuation_draws_leaves_the_next_draw_as_it_was`. The continuation draws from the random state on every forward. A draw on the worker thread after each request must equal the same draw in a run without the witness.
  - `test_the_random_state_is_put_back_after_a_draw`.
  - All three FAILED with the non-list restore temporarily disabled.

### 5. The hook sees the worker behind options that take a value (`m87s2_witness_hook/sitecustomize.py`)
- `_is_worker` skips the value of `-X`, `-W` and `--check-hash-based-pycs`. A `-c` means "not the worker".
- Tests that failed before and pass now: the checker's `test_the_hook_recognises_the_worker_command_line[-X dev]` and `[-W ignore]`. Both FAILED with the skip temporarily disabled; all 6 cases pass now.

## The checker's tests in the instrument's modules
- **Worker side**, in `test_m87_s2_witness_worker.py`: `test_control_the_script_is_clean`, the two finding 1 tests, the cancel-cut test, the second-copy test, the handed-cache test, the memory-readings test, the position/random-state test and the ways test. Their helpers `scenario`, `two_chats_then_x2`, `damage_after`, `cut_fault_inside`, `stored_ends` and `cancelled_x2` came along. The assertions are unchanged.
- **Stack side**, in `test_m87_s2_witness_stack.py`: the cancelled-select test, the twin pins/schedule test, the unequal-continuation test, the own-twin test and the hook command-line test (6 cases).
- The only change: `_hook()` loads `M.WITNESS_HOOK / "sitecustomize.py"` instead of `Path.cwd()/benchmark/...`. It is the same file, but this does not depend on the cwd.
- Every copied test passes, and none was left failing as unsupported by the spec.

## Commands run (final state)
1. Stack side: `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_served.py benchmark/bench/tests/test_m87_s2_witness_stack.py benchmark/bench/tests/test_m87_s2_witness_worker.py`
   → **93 passed, 1 skipped** (the skip is the worker module, outside the fork interpreter).
2. Witness: `PYTHONPATH=benchmark ../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_witness_worker.py`
   → **33 passed** (run 3 times after the last code change, the same each time, about 7 to 12 s).
   - Baseline before the fixes, with the copied checker tests: 4 failed, 20 passed. The failures were the finding 1 tests (2), the finding 2 test and the finding 4 test. The finding 5 hook tests were not in that baseline run (the hook was already fixed); the stack-side baseline came from the reverts described above.
   - The stack module in the fork interpreter: 39 passed.
3. The checker's file, in the fork interpreter: **19 passed**. In `.venv-bench`: **10 passed, 9 skipped**. Running it may have written `__pycache__` under `../SC/tests/`, where one already was. The file itself was not touched.
4. Lanes:
   - `python -m bench.stack_lanes scan` on both witness test modules: no hazards.
   - The two modules were **re-approved** (`approve --by implementer`, same reason as round 1), because their changes had made the earlier approvals stale.
   - `refresh-shared --by implementer`: 3 shared inputs changed (`m87_s2_served.py`, `m87_s2_witness.py`, `sitecustomize.py`). Fingerprint `aec71c6a5604 → bb30adbc4d4f`. `status` now says `parallel=465 serial=351 stale=0 shared=current`.
   - Then `benchmark/bench/tests/test_c432_impl_lanes.py benchmark/bench/tests/test_parallel_stack_gate.py` → **115 passed**. The pinned approved count stays 465.
- I ran no other suites. The diagnostic and probe test files I wrote along the way were deleted.

## Left open / for the reviewer
1. **The all-copies-equal rule can FAIL a good pool.** If two independent writes of one key (for example, two cold prefills of the same tokens with different chunking) are not bit-equal, the row FAILs. On the tiny model every key held exactly 1 copy, so this was never exercised. At size it is unknown. This is what the brief asked for. If it fires on a real run, the `reason` names it.
2. **New harness-fault path in Part P runs.** A cancelled request on an apc arm now needs its route line within `ROUTE_WAIT_S`, or the run gets a harness fault. The worker prints the route line in `_select_serial_prefix` (`report`, `dispatch.py:1126-1133`), before generation, so a cancel after `CANCEL_AFTER_CHUNKS` chunks has one. A cancel that hits before select (`dispatch.py:1135`) would have none, and would now fault where it did not before.
3. **Older twin records.** An unwitnessed apc record made before this change has no `routes` on its cancelled rows. Paired with a new witnessed record it gives VOID ("start … differ"), so both arms of a Part S pair must be made with this instrument.
4. **The witness reads pool internals.** The decode-end copy follows the lease's own fields (`written`, `uncached`, `unfinished`, `cache`) to decide whether the pool will store a finished turn. If they disagree with what the pool does, the copy is missing and the restore FAILs, so it fails closed, but it is a reading of the code under test.
5. **The cut check compares state only, with no continuation.** It is bit for bit on used rows, recurrent state and metadata, as the brief asks. The continuation still runs at the next restore from the replay end.
6. **Memory at size.** `check` now puts every copy for a key on the device, one after another, to compare them. That adds transient device memory when a key has several copies. The memory-readings test passes on the tiny model only (the checker's caveat still applies).
7. **Files to review before commit.**
   - `stack_gate_lanes.json`: the re-approval and the refreshed fingerprint, done by the implementer.
   - `test_m87_s2_served.py`: the fake's route line for cancelled requests. This module was not named in the brief, but it is in the copy.
8. **Not in scope:** finding 6 (the way credited from the newest copy) is unchanged.
9. **Size.** Witness, hook and the two witness test modules come to 1,990 lines. The spec's 2,400-line bound is for the instrument as a whole, and I did not recount it.
