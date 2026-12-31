P1 — Location: `spec.md:30-39, 60-62`; `worker_log.excerpt.txt:1-20`  
Severity: blocker  
Evidence: confirmed  
Problem: The real server record does not prove that generation reached 102,400 tokens. Its last telemetry is 102,000; the request fails without a `generated_tokens` completion record. “Within telemetry granularity” proves only proximity, not exhaustion.  
Concrete failure scenario: Generation ends naturally inside an incomplete tool call at 102,001 tokens. It produces the same 102,000 telemetry line and incomplete-tool-call error, yet the specification credits `budget_exhausted`.  
Proposed change: Require an exact server-side generated-token count on failed requests. That conflicts with the settled “no serving-stack change” constraint and needs operator resolution. Otherwise rename the outcome to describe near-budget evidence and acknowledge that it cannot meet the stated no-false-credit protection.

P2 — Location: `spec.md:56-62`; `p426_hooks.excerpt.py:1-19`; `chain_core.excerpt.py:270-310`  
Severity: blocker  
Evidence: confirmed  
Problem: The specified unproven-candidate path has no corresponding chain disposition. Once the probe has produced and graded a row, existing post-outcome mismatch handling either invalidates/aborts or preserves it as an accounting fault. Item reruns are currently for pre-outcome faults.  
Concrete failure scenario: The probe emits `budget_exhausted`, but the log contains only 90,000 tokens. A literal implementation either invalidates the leg or keeps the unsupported model outcome; it cannot perform the required one-item rerun safely.  
Proposed change: Define whether `budget_exhausted` is provisional or confirmed. Prefer a provisional probe result that is not committed as a scored row until chain reconciliation succeeds. Specify the new disposition, row/sidecar lifecycle, pending-rerun ledger state, and prefix validation.

P3 — Location: `spec.md:20-24, 48-52, 78`; `chain_core.excerpt.py:1-18`; `arm_opencode.excerpt.py:70-101`  
Severity: major  
Evidence: confirmed  
Problem: tg1 is declared supported, but server-proof reconciliation and item-only reruns are specified only for `p426_continue`. Non-p426 tg1 uses `abort_restart`, which archives and reruns the load rather than one item.  
Concrete failure scenario: A tg1 item has the registered error without conclusive budget evidence. The shared probe identifies it, but the tg1 chain follows `abort_restart`, violating the item-only harness-fault rule.  
Proposed change: Either limit supported tg1 explicitly to `p426_continue`, drop tg1 from this change, or specify equivalent proof and per-item rerun handling for every supported tg1 transport policy.

P4 — Location: `spec.md:30-39, 56-63`; `arm_opencode.excerpt.py:70-101`; `token_turn_gate.py:500-529`  
Severity: major  
Evidence: confirmed  
Problem: The probe interface says client events yield `budget_exhausted`, while the settled constraint says a probe-side claim alone never may. The arm currently derives outcomes entirely inside probe reconciliation; the server record is unavailable there.  
Concrete failure scenario: A non-p426 consumer receives the matching client event. Extending the shared classifier returns `budget_exhausted` without any server proof, changing an existing `dropped_stream` transport incident into a credited model outcome.  
Proposed change: Define a distinct candidate signal such as `possible_budget_exhaustion`. Only a server-record-aware chain hook may promote it. Consumers without that hook must retain their current transport behavior or refuse the candidate.

P5 — Location: `spec.md:56-69`; `token_turn_gate.py:527-529, 550-605`; `arm_opencode.excerpt.py:98-101`  
Severity: major  
Evidence: hypothesis—the required session export is absent; the existing rejection paths are confirmed  
Problem: The specification does not define reconciliation of the failed active assistant message. Current code permits trailing assistant errors only for kill, context-overflow, and inactivity outcomes; the arm’s derived-outcome list also omits the new outcome.  
Concrete failure scenario: The real export contains a final assistant message with the provider error, no usage, and `finish="error"`. Event classification succeeds, but export reconciliation raises `unexpected assistant error`, still voiding the leg.  
Proposed change: Include the real export fixture and specify its required terminal shape, usage treatment, active-message linkage, outcome derivation, whitelist, and precedence behavior.

P6 — Location: `spec.md:32-33, 50-51, 60-64`; `worker_log.excerpt.txt:1-20`  
Severity: major  
Evidence: confirmed  
Problem: “The request’s server record” is not operationally defined. The queue record uses hexadecimal `request=116fcac00`, telemetry uses decimal `uid=4680625152`, and the failure line has no request identifier. The requested persisted `generated_tokens` value also does not exist for this failure.  
Concrete failure scenario: A parser associates the failure with another request or stores inferred 102,400 as “recorded,” falsely crediting the model.  
Proposed change: Specify exact correlation rules, including hex/decimal identity, window boundaries, the single-open-request invariant, and rejection of ambiguous records. Persist the observed lower bound and telemetry interval—not an inferred generated-token count.

P7 — Location: `spec.md:35-37, 70-72`; `chain_core.excerpt.py:73-91`  
Severity: minor  
Evidence: confirmed  
Problem: “Never a leg abort” conflicts with the settled rule that independent systemic faults still abort. The required rerun’s settle check can fail because the worker identity changed or work remains in flight.  
Concrete failure scenario: The error is below budget and the worker then disappears. Acceptance criterion 2 literally demands no abort, while the systemic-fault rules demand one.  
Proposed change: Qualify it as “never a leg abort solely because proof of budget exhaustion is absent; independent systemic faults retain existing behavior.”

P8 — Location: `spec.md:71-73`; `arm_opencode.excerpt.py:24-34`; `chain_incident.excerpt.py:11-18`  
Severity: minor  
Evidence: confirmed  
Problem: Acceptance criterion 3 says every existing DNF cause behaves exactly as before, but the target event currently maps to `dropped_stream`, an existing DNF cause whose behavior must change.  
Concrete failure scenario: An implementer preserves `dropped_stream` behavior to satisfy AC3, so the original incident remains a DNF/abort rather than the new scored outcome.  
Proposed change: Exempt the precisely registered incomplete-tool-call shape from AC3; require all other `provider.invalid-output` and `dropped_stream` shapes to remain unchanged.
