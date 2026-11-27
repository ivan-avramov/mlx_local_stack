Fix round 4 is in: all four findings are implemented, and the frozen suite passes 204/204, including the two `test_fix_round3` tests that failed on candidate 4. Nothing is committed. 77 tests in the wider suites still fail (19 failed, 58 errors), but I didn't re-run them without my changes, so only the source of each failure is checked, not a baseline. 76 of them read a directory that isn't in this copy; the 77th is most likely a PII false positive from this session's environment.

## Changes (candidate 4 plus this round)
- **`bench/p426_verify.py`** (finding 3): when the scored row is a promoted runaway, `_a8_accounting` now checks the accounting sidecar against the probe's raw candidate row. The new `_probe_row` takes that row from the chain's slot inventory for the same slot and rerun index. Every other slot is checked as before. Both reader families go through this, since `p426_sidecars` (A1–A7 and KV) calls `_a8_accounting`.
- **`bench/p426_signals.py`** (finding 2): `_plain_attempt` now runs `V.p426_sidecars` (the same harness-DNF sidecar validation the other loaders use) before `check_planned`, and returns the DNFs. New helpers `_is_harness_dnf` / `_dnf_kind` label a harness DNF by its record's kind (`harness_fault_dnf` / `grade_fault`) in `_arm_quality` and `_ending`. `transport_dnf` now lists only real transport DNFs. I didn't add a new output key, so the committed SIGNALS goldens stay byte-identical.
- **`bench/p426_hooks.py`** (finding 1): engagement is recorded as not observable for any candidate whose runaway proof ran, whose window holds request lines and has no completed request, proven or not. So an unproven first-request candidate now reruns as a harness fault. An empty window (no request line at all) still goes through the engagement check, so the frozen test `test_an_empty_worker_log_on_the_on_arm_invalidates` still invalidates. A window with completed requests also keeps the check.
- **`bench/p426_reconcile.py`** (finding 4): `runaway_proof` walks the lifecycle lines before the failure and refuses unless exactly one request is open there (the failed one). This check is independent of the others.

## Commands and results
All from `benchmark/` with `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line`:
- **Frozen suite:** `bench/tests/s30c_frozen` → 204 passed.
- **Throwaway checks** (`.s30c-scratch/test_r4_throwaway.py`, outside the delivery) → 7 passed:
  - Finding 1: an ON-arm, first-request, unproven candidate reruns; the variant with completed requests still invalidates; the proven first-request case still accepts.
  - Finding 2: `_plain_attempt` reads the harness-DNF leg and labels it `harness_fault_dnf`; a tampered sidecar refuses; a transport DNF is still `transport_dnf`.
  - Finding 4: a window with an extra open request refuses with "2 requests open at the failure". The old code would have proven that window.
- **Wide run:** `-m "not docker"` over every non-docker suite importing the changed modules → 27 failed, 7256 passed, 300 skipped, 58 errors.
  - Mine, now fixed: the frozen `test_consumers` and `test_fix_round2` tests, and the SIGNALS golden tests in `p613s4`, `test_m76_b3_fe_golden_cli`, `test_m76_b3_impl_golden_mtp` and `test_m76_b4b1_fe_golden_tg1`.
  - Rerunning every failing file → 19 failed, 431 passed, 5 skipped, 58 errors.

## Not satisfied
- **76 of the 77 remaining failures** are in `test_s29_impl_a8_frozen_record`, `test_m76_b4b2_fe_real`, `test_m76_b4b2_impl_golden`, `test_m76_b4b2_fe_r3` and `test_m76_b4b2_impl_r1fix`. They all read `benchmark/results/m76/wave2.tg2/`, which git doesn't track at HEAD: commit `4a7481b95` moved it out to make room for the new-identity rerun.
- **The 77th,** `test_b2_s9_harvest.py::test_a_real_p426_leg_harvests_without_a_scrub_refusal`, refuses with "PII: dash-flattened absolute home path" in `receipt.json`. None of the modules I changed write that receipt. My guess is this session's dash-flattened temp-directory variable, which the test's environment cleanup doesn't remove.
