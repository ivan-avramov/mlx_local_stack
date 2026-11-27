I amended the seam tests to the candidate's mechanism and added `test_fix_round.py`. On candidate 1, `s30c_frozen` gives **139 passed, 6 failed** (145 tests). The 6 failures are the F1 and F5 tests, which are expected to fail here until the fix round lands. I touched nothing outside `benchmark/bench/tests/s30c_frozen/`.

## Amended tests (each keeps the behaviour it meant)

**`support.py`** (rewritten):
- The invented seam is gone: `CANDIDATE_CAUSE`, `WindowHooks`, `candidate_stamp` and `promoted_records` are removed.
- `replay()` now passes `runaway_candidate=True` by default, as the p426 arm does.
- The helpers added:
  - `proof()` wraps `p426_reconcile.runaway_proof`.
  - `DoneHooks` is a done-hook double that never reaches the §4.3 DNF reconciliation.
  - `write_item_record` writes the sealed item record.
  - `run_done_barrier` drives one candidate through `pump_barrier`.

**`test_probe_candidate.py`:** 1 amended, 1 new.
- *Amended:* "candidate is not a scored outcome" now excludes the candidate kind from the scored set. The candidate is in `PRECEDENCE`, and my old set treated that as scored.
- *New (class b/c):* `test_a_consumer_without_the_p426_flag_keeps_the_transport_abort`. It covers criterion 6 at the probe: without `runaway_candidate=True` the same events still abort.
- *Via the replay default:* the 5 other tests that failed on baseline now pass, with their assertions unchanged except the candidate-marker test, which now checks the gate's primary outcome and flag instead of searching the result for "runaway".
- *Guards:* the deviation, kill-precedence and neighbour tests now run with the flag on, so they guard against over-accepting.

**`test_chain_promotion.py`** (rewritten, 25 old tests mapped):

| Behaviour meant | Now tested via |
|---|---|
| Real record proves T 102000, M 102400, I 500, id and uid consistent | `runaway_proof` on the real fixture and the generated window |
| M is the queued value | `runaway_proof` with M=50000; the barrier persists the sealed record's M |
| T ≥ M − I boundary, 7 cases | `runaway_proof` with a given interval |
| I from the receipt, else the default 500 | `p426_hooks.telemetry_interval`, 6 receipt cases |
| No-proof cases | `runaway_proof`, 9 cases (adds interval unknown and window withheld) |
| Promotion, the leg continues | done barrier plus sealed record: `.continue` written, no DNF/fault/INVALID, facts and record hash on the accepted attempt, ledger kind `row` |
| Doesn't count toward `MAX_P426_DNF` | barrier with the DNF limit already held |
| Discard then rerun, then `harness_fault_dnf` | barrier with 4 causes (hook `harness_fault`, hook infrastructure error, record missing, record unreconciled) × first and second fault |
| Systemic faults | the hook returning `invalidate` leaves the leg INVALID with no promotion; the abort-route tests are unchanged |
| Non-p426 refuses | done barrier on `abort_restart` and `incident_retry` raises `ChainAbort` matching "candidate" |

**`test_consumers.py`:** the `S.KIND in TAX_CATEGORIES` assertion now checks the tax counts the kind by key when an item has it, and omits the key otherwise.

**Untouched:** `test_server_record.py` and `test_three_runaways.py` are unchanged.

## New tests: `test_fix_round.py` (20 tests)

| Test | Class | Candidate 1 |
|---|---|---|
| F1: promoted candidate read by `session_rows` as its `tool_call_runaway` row | (a) | **fails**: `RefusalError` at `p426_verify.py:226` |
| F1: that row is a strict fail by kind in the signals | (a) | **fails**, same cause |
| F1: unpromoted candidate still refuses, 4 variants (no facts, no `chain.json`, facts that don't prove, facts without `max_tokens`) | (b) | pass |
| F1: a probe row naming the promoted kind is refused | (b) | pass |
| F1: a leg without a candidate reads unchanged | (b) | pass |
| F5: mismatched `request_uid` not scored by the slot inventory, 3 values | (a) | **fails** (3): `load_slots` does not raise |
| F5: readout refuses a mismatched uid | (a) | passes, but vacuously (it refuses everything today) |
| F5: sealed record with a mismatched uid not promoted at the barrier | (a) | **fails**: it is promoted |
| F5: consistent uid still scored | (b) | pass |
| Discard end to end, 5 causes (the four above plus facts that don't prove): first fault → one rerun queued, second → `harness_fault_dnf` scored strict 0 with nothing pending, no `ChainAbort` | (c) | pass |
| The discarded attempt is an ordinary `harness_fault` attempt without the runaway key | (b) | pass |

## Not observable or not covered
- **Real done hook end to end:** `P426Hooks.after_attempt` needs the whole fake-ops world, so the proof is tested directly and the chain with the hook's decision. No test covers the hook's own reconciliation of a live window.
- **Signals and KV loaders:** `_kv_load_attempt` and the signals loader need whole harvested attempts, so F1 is tested at `session_rows`, which they delegate to.
- **F1 interface assumption:** `session_rows(reader, <root>/<session>, session, where)` with `chain.json` beside the session directory. If the fix round changes that signature, only `session_rows_of` in `test_fix_round.py` changes.
- **F5, request_uid absent:** a missing `request_uid` is not tested, because the spec doesn't say what it should do.
- **Criterion 5:** still not run.
