Round-2 dispositions

- P1 — Sol P10 / GLM F-new-1: resolved. `session_slots` uses the slot inventory’s authoritative attempt; unexplained duplicate rows still refuse.
- P2 — Sol P9: resolved for the reported proven first-request case. Proven runaways without completed requests mark engagement unobservable.
- P3 — Sol P11: resolved. Proven accounting-only failures are promoted with `accounting_fault`; failed proof reruns.
- P4 — Sol P12: resolved. `_uncharge_tool` restores the complete captured gate state while preserving later changes.
- P5 — GLM F-new-2: resolved. Hook-level disposition tests were added.
- P6 — A1–A7/KV sidecars: resolved for those two loaders. Both validate and skip accounting/harness-DNF sidecars.
- P7 — Sol P8: closed as declined. I found no new evidence reopening it; production scoring loaders recheck a sealed record, while `load_slots` trusts the chain’s persisted promotion.
- P8 — Signals’ `transport_dnf` label: not resolved, intentionally recorded as descriptive residual.
- P9 — Bare `session_rows`: not resolved, intentionally recorded. Its production callers perform the record check.

Open findings

P10
- Location: `benchmark/bench/p426_hooks.py::_after_attempt`; `benchmark/bench/p426_reconcile.py::fault_class`
- Severity: major
- Evidence: confirmed by source tracing
- Problem: The engagement exemption applies only after runaway proof succeeds. A first-request candidate with insufficient telemetry, unknown interval, or no failure line has no completed request; on a predictor-on arm, engagement fails, makes the fault `integrity`, and invalidates the leg instead of rerunning the item.
- Concrete failure scenario: The first request ends inside a tool call with `T < M−I`. The server window is settled but proof fails. The off arm reruns; the on arm voids the leg.
- Proposed change: Whenever a candidate window has no completed request, mark engagement unobservable independently of whether runaway proof succeeds. Keep genuinely absent/unsettled records systemic through their existing checks. Add on-arm tests for insufficient telemetry, unknown `I`, and missing failure line.

P11
- Location: `benchmark/bench/p426_signals.py::_plain_attempt`
- Severity: major
- Evidence: confirmed by source tracing
- Problem: Signals still cannot read a terminal `harness_fault_dnf` produced after two candidate proof failures. `session_slots` removes that id from rows, but `_plain_attempt` loads only transport DNFs; `check_planned` therefore sees a missing scheduled item and refuses.
- Concrete failure scenario: A candidate is unproven twice and becomes `harness_fault_dnf`. A1–A7 and KV read it after the round-3 fix, but the signals plain reader rejects the leg.
- Proposed change: Make `_plain_attempt` validate and merge P426 harness-DNF sidecars before `check_planned`, preserving a separate harness-DNF classification instead of labelling it transport.

P12
- Location: `material/frozen_tests/`
- Severity: minor
- Evidence: confirmed
- Problem: None of the 174 frozen tests exercises `p426_sidecars`; the round-3 repair is covered only by reported scratch tests.
- Concrete failure scenario: Either generic loader regresses on an accounting or harness-DNF sidecar while all frozen tests remain green.
- Proposed change: Freeze tests for both loaders, both sidecar kinds, promoted-accounting and terminal-harness-DNF histories, and the orphan/tampered refusal cases. Include the signals case from P11.

P13
- Location: `benchmark/bench/p426_reconcile.py::runaway_proof`; `test_chain_promotion.py::NO_PROOF`
- Severity: minor
- Evidence: confirmed
- Problem: `runaway_proof` selects the latest start but does not itself establish that no earlier request remains open. The existing two-open test passes only because the latest request has too little telemetry.
- Concrete failure scenario: Two requests remain open and the latest reaches `T ≥ M−I`; the proof helper returns facts. Other reconciliation checks appear to prevent promotion, but the helper violates its stated single-open contract.
- Proposed change: Explicitly require exactly one open request and test two open requests where the latest reaches the threshold.

P14
- Location: R4/probe-path tests and committed-output regeneration
- Severity: minor
- Evidence: confirmed verification gap
- Problem: Frozen tests do not cover the real probe-to-row path or R4 wiring. Byte-identical SIGNALS/B8-A8 regeneration was also not run because committed records were absent.
- Concrete failure scenario: The real overlay or receipt shape changes while unit fixtures continue passing.
- Proposed change: Preserve a real R4 positive and add probe-path regression coverage; rerun committed-output regeneration where the records exist.

P15
- Location: `session_slots`, `p426_sidecars`, R4 rehearsal
- Label: scope note, no severity
- Evidence: confirmed
- Problem: Candidate 4 goes beyond the specification by resolving all inventory-explained duplicate histories, adding stricter sidecar refusals than A8, and using R4 as the known-positive mechanism instead of the named `bench.p475_kv` route.
- Concrete failure scenario: These broaden accepted duplicate histories and refusal behavior beyond S30-specific records.
- Proposed change: No code change required; record these as accepted scope extensions.
