`test_fix_round4.py` is written: 17 tests, all passing on candidate 5. All of `s30c_frozen` on candidate 5 is **221 passed, 0 failed** (204 frozen plus 17 new), run with `cd benchmark && ../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line bench/tests/s30c_frozen`. My frozen files are unchanged. I did not run the wider suites; the implementer's report lists 76 failures from result data missing in this copy, plus one PII refusal, and I haven't checked them.

**Finding 3 (sidecar hash):** the two `test_fix_round3` promoted-accounting tests pass on candidate 5, one per loader. They failed on candidate 4 with "the accounting sidecar names another row".

The candidate 4 column below is my reading of `candidate4.diff` and the fix report, because I can't switch copies.

## New tests

**1 (Sol P10) hook, through the real `P426Hooks.after_attempt`:**

| Test | Class | Cand 5 | Cand 4 |
|---|---|---|---|
| ON arm, no completed request, T < M − I (failure line present): `harness_fault` | (a) | pass | fails: it invalidated, because engagement was marked not observable only for a proven proof |
| ON arm, no completed request, ended by another server error (no `incomplete tool call` failure line): `harness_fault` | (a) | pass | fails, same cause |
| OFF arm, unproven first-request candidate: `harness_fault` | (b) | pass | pass |
| ON arm with a completed request and no drafter counters, T < M − I: still `invalidate` | (b) | pass | pass |
| ON arm, empty log: still `invalidate` | (b) | pass | pass |
| ON arm, proven first-request candidate: still `accept` | (b) | pass | pass |

**2 (Sol P11) signals' `_plain_attempt`:**

| Test | Class | Cand 5 | Cand 4 |
|---|---|---|---|
| Discard-route leg and plain harness-DNF leg: `b` read as a harness DNF. `transport_dnf` is empty, `nonconv_kinds` is `{harness_fault_dnf: 1}`, `_ending` kind is `harness_fault_dnf` (×2 legs) | (a) | pass | fails: `_plain_attempt` has no sidecar handling, so `check_planned` refuses on row count |
| A harness-DNF slot is `(False, False)` in the noise-floor outcomes | (a) | pass | fails, same cause |
| A transport DNF (from `p426_dnf`) keeps `transport_dnf` | (b) | pass | pass |
| Tampered harness-DNF sidecar refuses with "unsealed or not chain.json's record" (×2 legs) | (b) | pass | refuses, but for the row-count reason, so my message assertion fails |
| Stray harness-DNF sidecar refuses | (b) | pass | fails: it is ignored and the leg reads |
| Plain leg: no DNF label | (b) | pass | pass |

**4 (Sol P13) `runaway_proof`:**

| Test | Class | Cand 5 | Cand 4 |
|---|---|---|---|
| Two open requests (earlier one never terminated), latest reaches T = 102000: refused, reason mentions "open" | (a) | pass | fails: only the last start was examined, so it was proven |
| Control: earlier request completed, one open: proven | (b) | pass | pass |
| T < M − I with one open request: still "not proven spent" | (b) | pass | pass |

On candidate 4 that is 9 failures by my reading: 2 for finding 1, 6 for finding 2 and 1 for finding 4. The tampered-sidecar tests fail there on the message assertion; the refusal itself happens for the wrong reason.

## Verdict

**Merge.** Nothing is left open from the earlier rounds: the promoted-accounting readout, the P10 engagement carve-out, the harness-DNF label in signals and the two-open-request proof all hold on candidate 5. Two things I did not exercise: signals' `_plain_attempt` on a leg combining a harness DNF with a promoted-accounting slot, and the whole-suite regeneration of the committed SIGNALS and B8-A8 outputs against real data, which the implementer also could not run here.
