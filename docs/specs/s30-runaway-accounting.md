# S30 / C397 — a model runaway is an item outcome in every stream shape (four-eyes strict)

## Goal

On 2026-11-26 `tg2-m76-x-s2.a1` (M76 A8, `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, arm X) was declared INVALID after 6 h
16 min because one item's model output ran away: on `rust/react` the model generated its whole `max_tokens` budget (102,400)
inside a streamed `write` tool call; the server (`mlx_vlm/tools/streaming.py:282`) then ended the stream with
`{"error": "Generation ended with an incomplete tool call."}`, the pinned opencode client reported a `provider.invalid-output`
error event, the shared probe classifier (`benchmark/bench/token_turn_gate.py`, `reconcile`) raised
`TransportAbort("error event / Step.Failed")`, and the `p426_continue` chain found no eligible item DNF (§4.3 knows only
`stream_closed_before_completion`) and aborted the leg. The same budget exhaustion outside a tool call ends with
`finish_reason=length` and is graded as a non-converged item. Solving it means: a model-caused terminal outcome is accounted
as that item's outcome — graded on its final tree, non-converged, counted as a fail in `acc_strict@budget` and in the runaway
tax — in every stream shape the server produces for it, proven from the server's own record; an item failure the harness cannot
attribute to the model reruns that one item as a harness fault; only systemic faults abort a leg (AGENTS: "a harness fault reruns
that one item, never the leg").

## Scope

- The shared probe classifier (`benchmark/bench/token_turn_gate.py`) and the tg2 / tg1 probes that use it
  (`benchmark/run_opencode_probe_v2.py`, `benchmark/run_tg1_probe.py` and their `bench/` modules), so tg1 legs gain it too.
- The `p426_continue` chain path (`benchmark/bench/chain_core.py`, `p426_hooks.py`, `p426_reconcile.py`) where an item outcome
  is reconciled against the worker log window.
- A tg2 known positive (`bench.p475_kv` / the tg2 positives) for the new outcome.
- Consumers that read non-converged kinds (B8 / B8-A8 / signals runaway tax) when they need the new kind's name.
- New tests in `benchmark/bench/tests/s30c_frozen/`.

## Settled constraints (designer, C397)

- **The new terminal outcome `budget_exhausted`** (name free; one name everywhere): the client's single error event is
  `provider.invalid-output` whose response body is the server's incomplete-tool-call error, the probe exit is the one that event
  produces, AND the server's record of that request shows its generated tokens reached the request's resolved `max_tokens`
  (within the record's granularity, e.g. the stream-telemetry interval). The item is then graded on its final tree like any
  non-converged item (convergence false: not `finish_reason == "stop"` below budget), and the leg continues.
- **Not at budget** (the same error with generated tokens below `max_tokens`, or no server record that settles it): not a model
  outcome the harness can prove; the item is a harness fault and reruns once by the existing §5.2 rule (a second fault: the
  existing `harness_fault_dnf`). Never a leg abort.
- **Recorded facts, not declarations:** the budget proof reads the server's own record (the worker log window the chain already
  reconciles, or an equivalent server record); a probe-side claim alone never makes an item `budget_exhausted`.
- A `budget_exhausted` item is a scored row, not a DNF: it does not count toward `MAX_P426_DNF`.
- Every existing outcome, refusal and abort keeps its behaviour; systemic faults (identity change, cleanup uncertainty, unsettled
  worker, rows not a prefix, more than the DNF limit) still abort.
- No change to the serving stack (`src/*`, the arm registries) or to the opencode carrier / prompts: the server-side fix (end with
  `finish_reason: "length"`) is a separate later proposal (C397).
- This is a new tg2 identity (I1): the frozen campaign core changes; nothing pools with the S29 identity.

## Supported conditions and data

- tg2 (opencode v2 probe, pinned opencode 2.0.20) and tg1 (P311-lite) items on the served stack; streaming chat completions with
  tool calls; the worker log lines as the fork writes them (`Generation queued … max_tokens=N`, `Stream Telemetry | uid=… |
  tokens=K`, `Request failed: … error=Generation ended with an incomplete tool call.`, `Request completed … generated_tokens=K`).
- One item's runaway may take up to its generation budget's wall time; the existing supervision deadlines apply.

## Interfaces

- Probe classification: success path — the event sequence of the 2026-11-26 `rust/react` transcript (a `write` tool part with
  `status: error`, then one `provider.invalid-output` error event with the incomplete-tool-call body, exit 1) yields outcome
  `budget_exhausted`, a graded row with convergence false; failure path — the same events with any second error event, or an
  error body other than the server's incomplete-tool-call message, still raise `TransportAbort`.
- Chain reconciliation: success path — a `budget_exhausted` row whose request's server record reaches `max_tokens` is accepted
  and the leg continues to the next item; failure path — a `budget_exhausted` row whose server record shows fewer generated tokens
  (or none) is not accepted as a model outcome: the item reruns as a harness fault.
- The leg view / item records: the new outcome is visible per item (kind, the request's generated tokens and `max_tokens` as
  recorded) for the B8-A8 runaway tax and the per-language descriptives.

## Acceptance criteria

1. Replaying the real 2026-11-26 `rust/react` events and worker-log window through the probe and chain yields a graded
   `budget_exhausted` row for that item and no abort.
2. The same error below budget → one harness-fault rerun of that item (and on a second fault the existing harness-fault DNF);
   never a leg abort.
3. Every existing terminal outcome (`context_overflow`, `client_inactivity`, `compaction_failed`, kill outcomes, DNF causes,
   harness-fault routes) behaves exactly as before; every existing refusal still refuses.
4. A `budget_exhausted` item counts as non-converged and as a fail in `acc_strict@budget`; it does not count toward
   `MAX_P426_DNF`; it appears in the runaway tax by kind.
5. A tg2 known positive injects a budget exhaustion inside a streamed tool call on the real engine path (a small `max_tokens`
   on a prompt that writes a file is acceptable) and shows: the item is graded non-converged, the leg continues, the server
   record proves the budget.
6. tg1's probe classifies the same event sequence the same way (shared classifier).
7. The full related suites fail only as on the baseline.

## Non-goals

- The server's stream termination (`finish_reason: "length"`) and the ≈ 4 min post-generation delay on a 100K-token tool call:
  a separate proposal bundled with the C395 merged stack.
- Other runaway shapes not observed (e.g. thinking-budget exhaustion is already graded).
- Re-scoring the superseded S29-identity legs.

## Open questions

None.
