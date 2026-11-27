# Fix round 2 report — S30 / C397 (four-eyes strict)

All four adopted findings are implemented. All 145 frozen tests pass, including the 2 F1 tests that failed on candidate 2. The related non-docker suites fail exactly as on the baseline. Nothing is committed.

## Changes, one line per file
- **`bench/token_turn_gate.py`** (finding 4): the stream now records the gate's state both before and after the errored tool part is charged. Un-charging puts back every field the charge changed (loop/tool fields, crossing metadata, decision backlog, stall state, stop reason) and removes the flags the charge added. A field or flag a later event changed stays, for example a watchdog `exec_timeout`; if a later event changed anything, the gate re-checks.
- **`bench/p426_hooks.py`** (findings 2 and 3):
  - Finding 2: a proven candidate whose window has no completed request records engagement as `ok=True, observable=False`; with completed requests the engagement check is unchanged.
  - Finding 3: a proven candidate whose failed checks are all accounting checks now takes the §5.3 accounting-fault path (sidecar written, `accounting_fault` disposition). A rerun happens only when the proof is absent or ambiguous.
- **`bench/chain_core.py`** (finding 3): at `done`, an `accounting_fault` disposition on a candidate is promoted. `p426_runaway_facts(..., accounting=True)` requires the sealed record to be `invalid`, fault class `accounting`, case `tool_call_runaway`, with a passing `runaway_proof`; otherwise the candidate is discarded and the item reruns. The attempt carries both the facts and `accounting_fault: true`.
- **`bench/chain_rows.py`** (finding 3): `load_slots` no longer refuses a proven candidate because of an accounting fault; it scores it with `accounting_fault=True`.
- **`bench/p426_verify.py`** (finding 1):
  - New `session_slots(...)` returns the rows plus the slot each one was resolved from; `session_rows` wraps it.
  - An id with a candidate row, or with more than one row, is resolved through `load_slots`. It takes the scored slot's row, and every other row of that id must be a superseded harness-fault attempt's own row from its own file; anything else refuses. If `chain` isn't passed, it reads `chain.json` beside the session directory.
  - `load_items(..., slots=)` takes the accepted attempt's record (`<slot>.json` or `<slot>.r<i>.json`) and reads but ignores superseded ones.
  - `load_attempt` (B8 A1–A7) and `_kv_load_attempt` use these and check promoted rows against their item records.
  - New `promoted_records_check`; `_promoted_candidates` is removed.
- **`bench/p426_signals.py`** (finding 1): `_plain_attempt` uses `session_slots` plus `promoted_records_check`.

## Commands and results
- **Frozen tests:** `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line bench/tests/s30c_frozen` → 145 passed. On candidate 2: 143 passed, 2 failed (`test_a_promoted_candidate_is_read_by_the_readout_as_its_promoted_row`, `test_the_readouts_promoted_row_is_a_strict_fail_by_kind_in_the_signals`).
- **Related suites:** the 262 test files that import `p426_verify`, `p426_signals` or `chain_rows`, run with `-m "not docker"` in 6 shards (`.s30c-scratch/runtests.py`). I compared them with `.s30c-scratch/fr2_compare.py` against `base*.xml`, which was produced after HEAD `0c13d55f7`. Both sides: 7,749 cases, 299 skipped, the same 77 failures/errors, no new failures. The 77 baseline failures are 51 `test_s29_impl_a8_frozen_record` errors plus real-record tests (`test_b2_s9_harvest`, `test_m76_b4b2_fe_*`, …).
  - Shards 1, 2 and 5 were stopped by the 600 s background limit on their first run; I reran each with a longer limit and all completed.
- **Throwaway checks:** `.s30c-scratch/fr2_check.py` (not a test file) → 26/26 pass:
  - Finding 1: candidate then normal rerun, and candidate then promoted rerun, each read as the accepted row. A true duplicate, a stray extra row, a duplicate without `chain.json`, and an unpromoted rerun candidate all refuse. A plain leg reads unchanged. `load_items` picks the `.r1` record; without `slots` it keeps today's refusal. `promoted_records_check` passes on a sealed `.r1` record.
  - Finding 2: ON arm, proven, no completed request → accept, engagement not observable. With a completed request → engagement still fails and the item is invalidated. Unproven → no accept.
  - Finding 3: proven plus accounting-only failure → `accounting_fault` with sidecar. At the chain → promoted with the accounting-fault marking and the leg continues. Without a passing proof → rerun. `load_slots` scores it with the fault marked.
  - Finding 4: a scenario where the charge does set looping and crossing metadata → all charge fields return to their pre-charge values, no looping, candidate is the primary outcome. A later `exec_timeout` flag survives.

## What I could not satisfy, and boundaries
- **Item record no longer checked inside `session_rows`.** Candidate 2's `session_rows` read the item record of a promoted candidate. The frozen F1 tests call `session_rows` with no item records on disk and expect success, so I moved that check to the callers (`load_attempt`, `_kv_load_attempt`, `_plain_attempt`; A8 already did it). The guard still exists in every loader; a bare `session_rows` call no longer does it.
- **A1–A7 / KV `load_items` and sidecars.** This reader still doesn't skip `.accounting.json` / `.harness_dnf.json` sidecars, as before this change. So on those readers, a promoted candidate with an accounting fault (finding 3), or any slot ending in `harness_fault_dnf`, refuses just as any accounting fault does today. The A8 readers handle both. I left it, since it is outside the four findings.
- **No frozen test contradicts the specification.**

I did not touch the frozen tests or the spec, and did not commit or push.
