Both findings are implemented, and my throwaway check passes every case. The related suites pass apart from tests that need results data this copy doesn't have. Three gaps are below: I didn't run the "before" baseline, 3 failures in my first run never came back and I couldn't identify them, and the frozen tests didn't run.

## The change
- `benchmark/bench/chain_rows.py`: (F5) `runaway_fact_problems` now also requires `request_uid` to be an integer equal to `int(request_id, 16)`. A missing, string or bool uid, or a different number, is a problem.
- `benchmark/bench/p426_verify.py`: (F1)
  - `session_rows` takes a new `chain=None` argument. It no longer refuses every candidate row. It collects them and hands them to the new `_promoted_candidates`.
  - `_promoted_candidates` runs `cr.load_slots(chain, attempt, check_unregistered=False)`. It returns a candidate as its promoted row only if four things hold:
    - exactly one scored slot of this session, same id and same rows file, holds it;
    - that scored row equals `cr.promoted_row(candidate, facts)`;
    - the accepted attempt's sealed item record (`items/<record_name(slot, rerun_index)>`) exists;
    - that record passes the same check the A8 path uses.
  - Anything else refuses: no chain doc, a chain the inventory rejects, an unpromoted candidate, facts that fail F5 or `T ≥ M − I`, or an item record that is missing or doesn't match.
  - That check is now one per-row function, `_runaway_promotion_check`, shared with `_a8_runaway_check`. Its key list `_RUNAWAY_RECORD_KEYS` now includes `request_uid`, so the item record must also agree on the uid. That addition goes slightly past the brief; I made it to keep F5 consistent.
  - The callers `load_attempt` (~318) and `_kv_load_attempt` (~2301) now pass `chain=chain`.
- `benchmark/bench/p426_signals.py`: `_plain_attempt` (~338) passes `chain=chain` to `V.session_rows`.

## Commands and results (from `benchmark/`, `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line …`)
- **Throwaway check** (`.s30c-scratch/test_check_f1_f5.py`, outside the test tree): passed.
  - A promoted candidate read by `session_rows` equals `load_slots`' scored row, with kind `tool_call_runaway` and `converged=False`.
  - These all refuse: an unpromoted candidate, no chain doc, `T < M − I`, a missing sealed item record, item-record facts that differ, and a uid that doesn't match (through the flat reader).
  - `runaway_fact_problems` flags each bad `request_uid` variant and accepts the valid one.
- **Batch 1** (chain_rows/core/hooks, p613*, s29/s29b/s30b frozen, the four m76 b8_kinds files, `test_s29_impl_a8_frozen_record.py`, s27 chain/r1, p10), run three times:
  - First run: 3 failed, 1371 passed, 33 skipped, 51 errors.
  - Same files without the A8-record file: 1374 passed, 33 skipped.
  - Exact first command again: 1374 passed, 33 skipped, 51 errors, 0 failed.
  - All 51 errors are fixture setup failing on a missing `benchmark/results/m76/wave2.tg2` (they are in `test_s29_impl_a8_frozen_record.py`, which gives the same 51 errors when run alone).
- **Batch 2** (the other 59 related files, `-m "not docker"`): 18 failed, 1409 passed, 7 skipped, 7 errors. Every failure and error is in `test_m76_b4b2_fe_real.py`, `test_m76_b4b2_impl_golden.py`, `test_m76_b4b2_impl_r1fix.py` or `test_m76_b4b2_fe_r3.py`. All trace back to that same missing data, either as a missing file or as `v8_base.json is not the tg2 KV pair's record`.

## What I could not satisfy
- **No "before" baseline.** The brief asked for one, but I had no way to restore the pre-fix candidate without stash or reset, which the rules forbid. So I haven't shown that the data-missing failures also occur on the baseline. Their causes say they come from this copy's missing data, not from the change.
- **3 failures in the first batch 1 run are unidentified.** That output kept only its last 15 lines, so their names are lost. I couldn't reproduce them: the exact command again gave 0 failures, and neither did the A8-record file alone or with the files run before or after it. The cause is unknown.
- **The frozen tests (`.s30c-material/frozen/s30c_frozen`) did not run.** They import `bench.tests.s30c_frozen`, and the test tree is read-only to me.
- **Unchanged limit:** the flat reader still refuses duplicate row ids, so a session where a candidate was discarded and the item rerun (two rows for one id) still refuses there. F1 only covers sessions whose chain accepted and promoted the candidate.
- **`_plain_attempt` (signals noise floor) checks less than the other two readers.** It loads no item records otherwise; now it reads the one sealed item record per promoted candidate through the shared check.

Nothing is committed or pushed.
