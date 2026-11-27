I have read all the material. Here are my findings.

---

## Findings

### F1 — Major — The probe cannot settle `budget_exhausted`, but the spec says it does
**Location:** `spec.md` §Settled constraints (l.30–40), §Interfaces (l.55–58); `token_turn_gate.py` `reconcile` (l.506–531); `arm_opencode.excerpt.py` `reconcile` (l.75–103)
**Evidence:** confirmed
**Problem:** "Recorded facts, not declarations" (l.35–40) requires the budget proof to read the server's own record (the worker log window "the chain already reconciles") and states "a probe-side claim alone never makes an item `budget_exhausted`." But §Interfaces (l.55–58) says the *probe* classification "yields outcome `budget_exhausted`" on the success path. The probe (`tg.reconcile`) has no access to the worker log; only the chain (`p426_hooks.dnf_problems`/`reconcile_dnf`) does. The two statements are irreconcilable as written: the probe cannot both "yield `budget_exhausted`" and "never make an item `budget_exhausted` from a probe-side claim alone." The spec never defines a provisional outcome, a typed abort the chain converts, or any other handoff mechanism.
**Failure scenario:** An implementer adds a `budget_exhausted` branch to `tg.reconcile` keyed on the single `provider.invalid-output` + incomplete-tool-call body. That branch yields `budget_exhausted` from the probe with *no server-record proof* — directly violating the spec's own "Recorded facts" constraint and crediting the model with a scored fail on facts the server record does not establish (the exact hazard the operator named). An implementer who instead defers to the chain has no spec text authorizing that deferral and no defined provisional outcome.
**Proposed change:** Pick one handoff and specify it. Either (a) the probe emits a typed provisional abort (e.g. `BudgetExhaustionCandidate`) carrying the error body, and the chain's hook reconciles the worker log and *then* records the scored `budget_exhausted` row; or (b) the probe is given the worker-log window (it is not today) and settles it. State which function reads the worker log, at what stage, and what the probe returns to the chain on each branch.

---

### F2 — Major — `arm_opencode.reconcile` converts this error to `TransportFailure` before any `budget_exhausted` outcome can surface
**Location:** `arm_opencode.excerpt.py` `reconcile` (l.75–83), `classify_error` (l.22–44); `spec.md` §Scope (l.15–25)
**Evidence:** confirmed
**Problem:** Today, `tg.reconcile` raises `TransportAbort("error event / Step.Failed")` for the single `provider.invalid-output` error (l.524). `arm_opencode.reconcile` catches it and, because `classify_error` maps `provider.invalid-output` → `"dropped_stream"` (non-None), raises `TransportFailure("dropped_stream", …)` (l.77–79). `TransportFailure` is a `TransportAbort`; the probe returns an *abort*, not a `Reconciliation(outcome=…)`. The spec's Scope (l.15–25) lists the probe and the chain but never touches `arm_opencode.reconcile`'s catch/convert or `classify_error`. For `budget_exhausted` to be "a scored row, not a DNF" (l.40), the probe must return a scored `Reconciliation`, not raise. The spec does not say to suppress the `TransportFailure` conversion for this error shape, nor to remove `provider.invalid-output` from `classify_error`'s `dropped_stream` mapping.
**Failure scenario:** Implementer adds `budget_exhausted` recognition in `tg.reconcile` and the chain hook, leaves `arm_opencode.reconcile`/`classify_error` as-is. The arm still raises `TransportFailure("dropped_stream")` for the very event the spec targets. The chain's `handle_p426_incomplete` sees a `dropped_stream` stamp, routes through DNF/harness-fault logic, and never produces a scored `budget_exhausted` row. AC1 fails.
**Proposed change:** Add to Scope: `arm_opencode.reconcile` must not convert the recognized incomplete-tool-call error to `TransportFailure`; specify the exact shape the arm passes through as a scored outcome vs. the shape it still raises on. Either narrow `classify_error` so the incomplete-tool-call body is not `dropped_stream`, or gate the `TransportFailure` raise on the error not matching the new shape.

---

### F3 — Major — "Not at budget" is specified as a §5.2 harness-fault rerun, but the existing routing makes it a DNF
**Location:** `spec.md` §Settled constraints l.32–34; `chain_core.excerpt.py` `handle_p426_incomplete` (l.209–270); `chain_incident.excerpt.py` `P426_DNF_CAUSES` (l.18), `classify_p426_dnf_cause` (l.39–40)
**Evidence:** confirmed
**Problem:** The spec says the not-at-budget case "is a harness fault and reruns once by the existing §5.2 rule … Never a leg abort." But `dropped_stream` (the stamp cause this error produces today) is in `P426_DNF_CAUSES` (l.18), so `classify_p426_dnf_cause` returns it as a *DNF* cause, and `handle_p426_incomplete` routes it through `p426_dnf_eligible` → records a DNF and continues (no rerun). §5.2 harness-fault reruns are gated by `HARNESS_FAULT_CAUSES` (l.219), a separate list the spec does not modify. The spec never says to remove `dropped_stream` (or the incomplete-tool-call sub-shape) from the DNF-cause path and route it to `p426_abort_route`/§5.2 instead.
**Failure scenario:** Same error below budget: chain records a `dnf` (slot continues, no rerun) instead of the §5.2 single rerun the spec requires. AC2 ("one harness-fault rerun of that item") fails — the item is DNF'd, not rerun. Conversely, if the implementer routes *all* `dropped_stream` to §5.2 to satisfy this, they break existing `dropped_stream` DNF behavior, violating AC3.
**Proposed change:** Define a distinct stamp cause for the incomplete-tool-call-at-budget shape (separate from generic `dropped_stream`), put it in `HARNESS_FAULT_CAUSES` (not `P426_DNF_CAUSES`), and specify the chain's branch: confirm-against-worker-log → `budget_exhausted` scored row; not-at-budget → §5.2 rerun; second fault → `harness_fault_dnf`. State explicitly that generic `dropped_stream` DNF behavior is unchanged.

---

### F4 — Major — §4.3 DNF reconciliation is the actual voiding point; the spec never rewrites it
**Location:** `spec.md` §Goal (l.5–10); `p426_hooks.excerpt.py` `dnf_problems` (l.21–45); `chain_core.excerpt.py` `p426_dnf_eligible` (l.176–205)
**Evidence:** confirmed
**Problem:** The spec's own Goal states the leg was voided because "§4.3 knows only `stream_closed_before_completion`." `p426_hooks.dnf_problems` calls `pr.reconcile_dnf(abort_manifest, pr.parse_log(data), before, after)` (l.36) and returns `record["problems"]` as the reason the abort is "not an eligible item DNF" (l.44), which `p426_dnf_eligible` turns into `ChainAbort` (l.203–204). The spec's Scope (l.20) names `p426_hooks.py` and `p426_reconcile.py`, but the body of the spec never says what `reconcile_dnf` must now accept, nor that `dnf_problems` must stop returning problems for the budget-exhaustion shape. If F1/F2 are fixed so the probe returns a scored row (not an abort), `p426_dnf_eligible` is never reached for this case and §4.3 is moot — but the spec never states that, and never reconciles it with the "not at budget" branch which *does* still need §4.3 (or explicitly must not).
**Failure scenario:** Implementer fixes the probe (F1/F2) but leaves `dnf_problems`/`reconcile_dnf` as-is. For the not-at-budget branch routed to §5.2 (F3), the §5.2 rerun path calls `p426_before_rerun` (settle check) — fine. But if any path still funnels through `p426_dnf_eligible` (e.g. a `dropped_stream` stamp that survives), `reconcile_dnf` still rejects the incomplete-tool-call shape and the leg still aborts. The original voiding path is not provably closed.
**Proposed change:** Explicitly state that `budget_exhausted` rows never enter `p426_dnf_eligible`/`dnf_problems` (because they are scored rows, not aborts), and that the not-at-budget rerun path uses `p426_abort_route`/§5.2, not the §4.3 DNF reconciliation. Add an acceptance test that the §4.3 path is unreachable for this error shape.

---

### F5 — Major — `budget_exhausted` is not on `reconcile`'s recognized-outcome list, so the gate rejects it
**Location:** `token_turn_gate.py` `reconcile` (l.526–528); `spec.md` §Settled constraints l.30
**Evidence:** confirmed
**Problem:** `tg.reconcile` l.526–528: `if outcome is not None and not killed and outcome not in ("context_overflow", "client_inactivity", "compaction_failed"): raise TransportAbort("unknown terminal outcome")`. `budget_exhausted` is not in that tuple. If an implementer wires `budget_exhausted` as a derived outcome passed to `reconcile`, the gate raises `TransportAbort("unknown terminal outcome")` and the item aborts. The spec never says to add `budget_exhausted` to this allow-list.
**Failure scenario:** Implementer sets `outcome = "budget_exhausted"` in `tg.reconcile`'s new branch; the very next line raises `TransportAbort("unknown terminal outcome")`. AC1 fails.
**Proposed change:** Add `budget_exhausted` to the recognized-outcome tuple at l.527, and specify the exit-code/precondition under which `reconcile` may set it (single error, `provider.invalid-output`, body matches the server's incomplete-tool-call message, exit 1).

---

### F6 — Major — `arm_opencode.reconcile`'s derivation list omits `budget_exhausted`
**Location:** `arm_opencode.excerpt.py` `reconcile` (l.97–101); `spec.md` §Scope (l.15–25)
**Evidence:** confirmed
**Problem:** `arm_opencode.reconcile` derives the outcome as `outcome or next((f for f in ("client_inactivity", "context_overflow", "compaction_failed") if f in stream.gate.flags), None)` (l.99–101). Even if `tg.reconcile` adds `budget_exhausted` to `gate.flags`, this derivation list does not include it, so the arm returns `outcome=None` and the row is not scored as `budget_exhausted`. The spec's Scope does not list this line for change.
**Failure scenario:** `tg.reconcile` sets the flag; `arm_opencode.reconcile` returns `Reconciliation(outcome=None, …)`; the chain scores the item as a normal non-converged/empty row, not `budget_exhausted`. AC4 ("appears in the runaway tax by kind") fails — the kind is missing.
**Proposed change:** Add `budget_exhausted` to the derivation tuple at l.99–101, and specify the order relative to the existing three (it should take precedence when the error shape matches).

---

### F7 — Major — "graded on its final tree" is undefined for a stream that never published an assistant message
**Location:** `spec.md` §Settled constraints l.30–31, §Goal l.7; `rust_react.events.excerpt.jsonl` (last two events); `token_turn_gate.py` `reconcile` (l.580–595)
**Evidence:** confirmed
**Problem:** The spec says a `budget_exhausted` item is "graded on its final tree like any non-converged item (convergence false)." But in the real event stream, the runaway `write` produced a `tool_use` part with `status: error` and then the `provider.invalid-output` error event — *no `step_finish` ever fired for the runaway message*, so no usage was charged and no assistant message was published. `tg.reconcile` enforces `if not set(gate.usage) <= seen: raise TransportAbort("live message missing in export")` (l.583) and `if not killed and not outcome and stream.active and stream.active not in seen: raise TransportAbort("unfinished live message absent from export")` (l.588–589). With `outcome="budget_exhausted"` (not killed), `stream.active` is the runaway message id which is absent from the export's assistant messages → `TransportAbort`. The spec does not define how `budget_exhausted` relaxes these reconciliation invariants or what "final tree" means when no assistant message was published.
**Failure scenario:** Replay the real events with the new outcome. `tg.reconcile` hits l.588–589 and raises `TransportAbort("unfinished live message absent from export")`. AC1 fails.
**Proposed change:** Specify the reconciliation invariants `budget_exhausted` relaxes (the unfinished live message, the live-message-in-export check, the `client silent, worker idle` finish check at l.585) and what the "final tree" is when the runaway message was never published (the export's last published assistant tree, or an explicit empty/non-converged marker). State whether the runaway `write`'s `tool_use` event with `status: error` is accepted, rejected, or ignored by `EventStream.accept`.

---

### F8 — Major — The "second error event → still `TransportAbort`" rule conflicts with `TransportFailure` conversion
**Location:** `spec.md` §Interfaces l.56–58; `arm_opencode.excerpt.py` `reconcile` (l.75–83), `classify_error` (l.22–44)
**Evidence:** confirmed
**Problem:** The spec's failure path: "the same events with any second error event, or an error body other than the server's incomplete-tool-call message, still raise `TransportAbort`." But `arm_opencode.reconcile` raises `TransportFailure` whenever *all* errors classify via `classify_error` (l.77–78). Two `provider.invalid-output` errors both classify as `dropped_stream` → `TransportFailure`, not `TransportAbort`. The spec's "still raise `TransportAbort`" is not what the code does, and the spec does not say to change the arm's conversion for the multi-error case.
**Failure scenario:** Two `provider.invalid-output` errors arrive. Spec says `TransportAbort`; code raises `TransportFailure("dropped_stream")`. The chain treats it as a retriable incident, not the spec's intended hard abort. AC3's "every existing terminal outcome behaves exactly as before" is fine, but the spec's own stated failure-path behavior is wrong.
**Proposed change:** Specify the arm's behavior for the multi-error and wrong-body cases: either `classify_error` returns `None` for the incomplete-tool-call body when the count ≠ 1 / body mismatches, or the arm's `TransportFailure` raise is gated on the recognized single-event shape. State the exact condition under which the arm raises `TransportAbort` vs. `TransportFailure`.

---

### F9 — Major — The `tool_use` part with `status: error` is not addressed; `tool_completion_input` accepts it and charges an empty tool call
**Location:** `rust_react.events.excerpt.jsonl` (the `write` tool_use with `state.status: "error"`, `input: {}`); `token_turn_gate.py` `tool_completion_input` (l.269–288), `EventStream.accept` (l.393–396)
**Evidence:** confirmed
**Problem:** The runaway `write` arrives as a `tool_use` event with `state.status: "error"` and `state.input: {}`. `tool_completion_input` (l.273) accepts `status in ("completed","error")` and returns `state["input"]` (here `{}`). `EventStream.accept` then calls `self.gate.tool("write", {})` (l.399), charging an identical empty tool call to the gate's looping/identical-call detector. The spec never mentions this part. An implementer focusing on the error event will leave the `tool_use` part charged, which can trip `looping` (identical_calls ≥ 8) on a single item or pollute the trajectory. Worse, the spec's "graded on its final tree" depends on the gate's view of the trajectory; an extra phantom tool call is a fact the server record does not establish (the tool never actually ran).
**Failure scenario:** A runaway `write` with `status: error` charges an empty `write({})` to the gate. If the item had earlier identical calls, `max_identical_run_live` crosses `identical_calls` and the gate flags `looping`, changing the outcome from `budget_exhausted` to `looping` (a kill outcome) — an existing outcome changing, violating AC3, and the model credited with a different failure than the server record proves.
**Proposed change:** Specify how `EventStream.accept` treats a `tool_use` part whose `state.status == "error"` when the outcome is `budget_exContinuing F9 and the remaining findings.

---

**F9 (cont.)** Proposed change: Specify how `EventStream.accept` treats a `tool_use` part with `state.status == "error"` when the outcome is `budget_exhausted`: either skip charging it to the gate (the tool never executed — the server record shows no tool completion), or define a separate "incomplete tool call" part handling that does not increment `identical_run`. State that the runaway part must not trip `looping`/`hard_ceiling` on its own.

---

### F10 — Major — The worker-log proof is under-specified and may credit the model without the server record establishing it
**Location:** `spec.md` §Settled constraints l.30–35, §Supported conditions l.48–52; `worker_log.excerpt.txt`
**Evidence:** confirmed
**Problem:** The spec says the proof is "the server's record of that request shows its generated tokens reached the request's resolved `max_tokens` (within the record's granularity, e.g. the stream-telemetry interval)." The worker log shows `Stream Telemetry | tokens=102000` at the last interval (l.12) and `Request failed` with no `generated_tokens` line (l.14) — the final `Request completed … generated_tokens=K` line the spec names in §Supported conditions (l.52) is *absent* for this failed request. The last telemetry is 102000, but `max_tokens=102400`; the spec's "within the record's granularity" must therefore span a 500-token telemetry interval and tolerate the absence of a completion line. The spec never says whether 102000 (below max by 400, within one interval) settles `budget_exhausted`, nor whether the *absence* of a `Request completed` line is itself a problem. An implementer could require an exact `generated_tokens >= max_tokens` and reject the real case (AC1 fails), or accept any telemetry near max and over-credit.
**Failure scenario:** Implementer requires `Request completed … generated_tokens=K` with `K >= max_tokens`. The real run has no such line (the request failed); the proof fails; the item routes to "not at budget" → harness-fault rerun, and the model is not scored for the runaway. AC1 fails. Conversely, implementer accepts `tokens=102000` as "within granularity" without defining the interval; a future run at 99000 tokens with a server error could be mis-credited as `budget_exhausted`.
**Proposed change:** Define the exact proof predicate: (a) the last `Stream Telemetry` `tokens` value for the request's `uid` is within one telemetry interval of `max_tokens` (state the interval, e.g. 500), OR a `Request completed … generated_tokens=K` line with `K >= max_tokens - interval`; (b) a `Request failed … error=Generation ended with an incomplete tool call.` line for the same `uid`; (c) the `uid` is the request of the item being reconciled. State that the absence of a completion line is acceptable iff (a) and (b) hold.

---

### F11 — Major — `budget_exhausted` is not in `PRECEDENCE` / `KILL_OUTCOMES`; interaction with the gate's kill/precedence logic is undefined
**Location:** `token_turn_gate.py` `PRECEDENCE` (l.21–29), `KILL_OUTCOMES` (l.19), `reconcile` (l.508–528); `spec.md` §Settled constraints l.40–42
**Evidence:** confirmed
**Problem:** `budget_exhausted` is a scored, non-killed outcome (the spec says "graded … convergence false," "a scored row, not a DNF"). But it is not in `PRECEDENCE` and not in `KILL_OUTCOMES`. `reconcile`'s `killed = outcome in KILL_OUTCOMES` (l.526) will be False, so the unfinished-live-message and finish checks at l.585–589 still fire (see F7). And `gate.primary` (l.132) returns the first PRECEDENCE flag — if `budget_exhausted` is added to `gate.flags` but a `looping`/`hard_ceiling` flag also set (e.g. from F9's phantom tool call, or from the runaway genuinely crossing `output_tokens`), `primary` returns the kill outcome, not `budget_exhausted`. The spec never says where `budget_exhausted` sits in precedence or whether it suppresses/overrides kill flags.
**Failure scenario:** Runaway crosses `output_tokens` (327680) before the server error arrives — `hard_ceiling` is set. `gate.primary` returns `hard_ceiling`, a kill outcome. The item is scored as `hard_ceiling`, not `budget_exhausted`. AC4 ("appears in the runaway tax by kind") fails; an existing outcome (`hard_ceiling`) changes its triggering condition (now fires inside a tool-call runaway it didn't before), violating AC3.
**Proposed change:** Define `budget_exhausted`'s position in `PRECEDENCE` relative to kill outcomes, and whether the server-error-at-budget path suppresses `looping`/`hard_ceiling` flags for the same item. State the precedence rule when both `budget_exhausted` and a kill flag are set.

---

### F12 — Minor — `acc_strict@budget` and "runaway tax by kind" consumers are named but not specified
**Location:** `spec.md` §Scope l.18–19, §Acceptance criteria l.78–79; `token_turn_gate.py` (no `acc_strict` reference)
**Evidence:** confirmed
**Problem:** The spec says consumers reading non-converged kinds (B8 / B8-A8 / runaway tax) need the new kind's name, and AC4 says it "counts as a fail in `acc_strict@budget`" and "appears in the runaway tax by kind." Neither `acc_strict@budget` nor the runaway-tax consumer is in the provided material, so an implementer cannot confirm the kind-name contract. The spec lists these consumers in Scope but gives no interface.
**Failure scenario:** Implementer names the kind `budget_exhausted`; a consumer expects `budget_hit` (already in `PRECEDENCE` at l.28) or a different name. The runaway tax silently drops the row.
**Proposed change:** State the exact kind string in one place and list every consumer that must read it, with the field name each reads. (The spec already says "one name everywhere" — make the name explicit.)

---

### F13 — Minor — "the request's resolved `max_tokens`" is not defined at the reconciliation layer
**Location:** `spec.md` §Settled constraints l.32; `token_turn_gate.py` `POLICY["max_tokens"]` (l.16), `resolved_thinking_budget` (l.158–165)
**Evidence:** confirmed
**Problem:** The spec says the proof compares generated tokens to "the request's resolved `max_tokens`." `token_turn_gate.py` has a fixed `POLICY["max_tokens"]=102400` (l.16) and a `resolved_thinking_budget` (l.158) that resolves a *thinking* budget, not max_tokens. The worker log shows `max_tokens=102400` in the `Generation queued` line (l.3). It is unclear whether "resolved max_tokens" means the policy constant, the per-request queued value, or something the gate resolves. An implementer could compare against the wrong number.
**Failure scenario:** A future item runs with a per-request `max_tokens` different from the policy constant (e.g. a known positive with a small max_tokens per AC5). The proof compares against the policy constant (102400), not the queued value, and never settles.
**Proposed change:** Define "resolved `max_tokens`" as the value in the request's `Generation queued: … max_tokens=N` worker-log line (the server's record of what it actually enforced), and state that the policy constant is not the proof source.

---

### F14 — Scope request — Require a negative test that a probe-side claim alone does NOT produce `budget_exhausted`
**Location:** `spec.md` §Acceptance criteria (l.71–84), §Settled constraints l.35–40
**Problem:** AC5 adds a known *positive* (budget exhaustion on the real engine path). There is no acceptance criterion for the negative case the operator explicitly named: "without the harness ever crediting the model with something the server's own record does not prove." The "Recorded facts" constraint has no test that enforces it.
**Proposed change:** Add an AC: a probe that emits the exact `provider.invalid-output` + incomplete-tool-call event but whose worker-log window shows fewer-than-budget tokens (or no record) is scored as a harness-fault rerun, never as `budget_exhausted`. Add a second AC: deleting/withholding the worker-log window for an otherwise-budget run does not yield `budget_exhausted`.

---

### F15 — Scope request — Require an AC that the §4.3 DNF path is unreachable for this shape
**Location:** `spec.md` §Goal l.5–10, §Acceptance criteria
**Problem:** The Goal names §4.3 (`stream_closed_before_completion`) as the voiding mechanism. No AC verifies it is no longer reachable for the incomplete-tool-call-at-budget shape. Without it, F4's risk (an implementer leaves `reconcile_dnf` as-is and a residual path still aborts) is uncaught.
**Proposed change:** Add an AC: replaying the real events through the full chain (probe + arm + `handle_p426_incomplete` + hooks) produces no `p426_dnf_eligible`/`dnf_problems` call for this item and no `ChainAbort`.

---

## Summary
The spec's *intent* is sound and its constraints are well-named, but as written an implementer following it literally will not achieve the goal: the probe is told to yield `budget_exhausted` while simultaneously forbidden from settling it (F1); the arm converts the target error to `TransportFailure` before any scored row can surface (F2); the not-at-budget branch is routed to DNF instead of the §5.2 rerun the spec requires (F3); the actual voiding path (§4.3) is never rewritten (F4); and the gate will reject `budget_exhausted` at three separate allow-lists (F5, F6, F11) the spec never touches. F7 and F9 mean the real event stream — no published assistant message, a phantom `tool_use` with `status: error` — trips existing reconciliation invariants the spec doesn't relax, so AC1 fails on the actual replay. F10 leaves the proof predicate loose enough to either reject the real case or over-credit. F12–F13 are contract gaps. F14–F15 are scope requests for ACs that enforce the operator's stated protection.
