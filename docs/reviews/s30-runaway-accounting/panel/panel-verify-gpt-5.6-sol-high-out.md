Prior dispositions

P1 Resolved — the probe emits only `tool_call_runaway_candidate`; p426 promotes after checking the sealed server-derived item record.

P2 Resolved — proof uses queued `M`, recorded `I`, and lower bound `T ≥ M−I`; hex request ID and decimal UID are correlated.

P3 Resolved — registered-shape restrictions, precedence, p426-only support, unchanged `classify_error`, and §4.3 exclusion are implemented.

P4 F1 partially resolved — a directly promoted row is readable through the sealed-record check, but discard-then-rerun histories remain unreadable (P10).

P5 F5 resolved — `request_uid == int(request_id, 16)` is rechecked.

P6 Resolved as dispositioned — absent/unsettled records remain systemic; kill outcomes do not promote; candidate-only window-check failures rerun once, then become `harness_fault_dnf`.

P7 R4/full item path — resolved by the reported designer run, but neither path is covered by the frozen tests.

P8
- Location: `benchmark/bench/chain_rows.py`, `load_slots`
- Severity: major
- Evidence: confirmed
- Problem: persisted candidates are scored from facts copied into `chain.json` without requiring or validating the sealed item record. `item_record_sha256` is not required. `test_three_runaways.py` demonstrates this with dummy hashes and no item records.
- Scenario: a missing, corrupted, or fabricated item record still leaves a candidate scored after restart from satisfying attempt facts.
- Proposed change: require the expected self-sealed record, matching slot/rerun, verdict, case, facts, and hash before `promoted_row`. Add restart tests for missing, tampered, wrong-slot, and dummy-hash records.

P9
- Location: `benchmark/bench/p426_hooks.py`, `_after_attempt`
- Severity: major
- Evidence: confirmed by source path
- Problem: a proven first-request runaway has no completed request for `engagement_problems`; on predictor-on arms this becomes an integrity invalidation, voiding the leg.
- Scenario: the model’s first response runs out inside a `write` call. Its telemetry proves the runaway, but the absence of an earlier completed request invalidates the leg.
- Proposed change: treat a proven runaway’s telemetry as engagement, or skip that engagement floor for proven candidates. Test a failed-only window through the real hook.

P10
- Location: `benchmark/bench/p426_verify.py`, `session_rows`
- Severity: major
- Evidence: confirmed; also acknowledged in `fix.md`
- Problem: `session_rows` rejects duplicate IDs before consulting slot inventory. A discarded candidate leaves a row, and its permitted rerun writes another row with the same ID.
- Scenario: attempt 0 is unproven; attempt 1 succeeds or promotes. The chain completes, but tg1-p426 KV/B8/signals readouts refuse the leg.
- Proposed change: select authoritative rows through `load_slots`, ignoring rows belonging to superseded harness-fault attempts. Test candidate→normal and candidate→promoted reruns through every flat reader.

P11
- Location: `benchmark/bench/p426_hooks.py`, `_after_attempt`; `benchmark/bench/chain_core.py`, candidate disposition branch
- Severity: major
- Evidence: confirmed
- Problem: even when `runaway_proof` succeeds, an accounting-only failure discards the proven model outcome and grants a rerun. Existing §5.3 behavior preserves outcomes with an accounting fault.
- Scenario: `T ≥ M−I` is proven, but pairing or boundary accounting fails; a passing rerun avoids the model’s proven failure.
- Proposed change: promote proven candidates with `accounting_fault=True`; rerun only when attribution/proof itself is absent or ambiguous.

P12
- Location: `benchmark/bench/token_turn_gate.py`, `_uncharge_tool`
- Severity: minor
- Evidence: confirmed
- Problem: the errored tool snapshot includes crossing and stall fields, but only three fields are restored. The never-executed tool can remain visible in gate metadata.
- Scenario: the errored call crosses the looping threshold; `looping` is removed, but `first_crossing_request` or `output_at_crossing` still records it.
- Proposed change: restore the complete snapshot, including flags and `stall_wait`, and test the full gate report.

The frozen tests miss P8–P11: they use dummy promotion facts, never exercise discard-then-rerun through flat readers, and replace the real hook with `DoneHooks`. Beyond the specification, candidate 2 adds the accepted widened window-fault class, the R4 rehearsal substitution, and stricter UID checking; those are not defects.
