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

v1.1 — design review round 1 (Sol, GLM) adopted, not re-reviewed: candidate → chain promotion (Sol P2 / P4, GLM F1); the
proven fact is a recorded lower bound, named for what it proves (Sol P1, GLM F10); the exact registered shape and every pipeline
step it passes (GLM F2 / F3 / F5 / F6 / F7 / F8 / F9 / F11, Sol P5 / P8); request correlation and `max_tokens` source (Sol P6,
GLM F13); p426 chains only (Sol P3); systemic faults unchanged (Sol P7); no-false-credit and §4.3-unreachable criteria (GLM F14 /
F15); one kind name (GLM F12).

## Scope

- The shared probe classifier (`benchmark/bench/token_turn_gate.py`) and its probe-side callers (`benchmark/bench/arm_opencode.py`
  `reconcile` / `classify_error`; the tg2 probe `benchmark/run_opencode_probe_v2.py`; the tg1 probe via `bench/tg1_runner.py`).
- The `p426_continue` chain (`benchmark/bench/chain_core.py`, `p426_hooks.py`, `p426_reconcile.py`): promotion of the candidate
  against the worker log window it already reconciles.
- A tg2 known positive (`bench.p475_kv` positives) for the new outcome.
- Consumers of non-converged kinds that must name the new kind (B8 / B8-A8 per-item kinds, the signals runaway tax).
- New tests in `benchmark/bench/tests/s30c_frozen/`.

## Definitions

- **The registered shape** (client side, as the pinned opencode 2.0.20 emits it; the 2026-11-26 `rust/react` events are the
  reference): the in-flight assistant message's tool part ends `state.status == "error"` with an empty `input`, the client emits
  exactly ONE error event `{"type": "provider.invalid-output", "status": 200, "response": {"body": <the server's JSON
  {"error": "Generation ended with an incomplete tool call."}>}}`, no `step_finish` for that message, and the client exits 1.
  Anything else (a second error event, another body, another type, another exit) is NOT the registered shape and keeps today's
  behaviour exactly (`dropped_stream` / `TransportAbort` / `TransportFailure` as now).
- **The server's record** (worker log, the item's reconciled window): the request is the one whose `Generation queued: request=<hex>
  … max_tokens=M` line opens it, correlated with `Stream Telemetry | uid=<decimal of the same id>` lines and with exactly one
  `Request failed: … error=Generation ended with an incomplete tool call.` line while it is the single open request of the
  window. `M` (the queued value, not the policy constant) is the budget. The telemetry interval `I` is the worker's recorded
  `MLX_VLM_STREAM_TELEMETRY_INTERVAL` (receipt env), else the fork default 500.
- **`tool_call_runaway`** (the one kind name everywhere): the registered shape AND a server record whose last telemetry count `T`
  for that request satisfies `T ≥ M − I` (with `I > 0`). What it proves: the model produced at least `T` tokens in one message
  and the generation ended inside an unclosed tool call; the item is non-converged (its finish is not `stop`). Persist `T`, `M`,
  `I` and the request id as recorded — never an inferred generated-token count.

## Settled constraints (designer, C397)

- **Candidate, then promotion.** The probe never decides `tool_call_runaway`. On the registered shape it ends the item with a
  candidate result (a typed outcome distinct from every scored outcome and from every transport abort) carrying the client
  evidence and the item's final tree grade, written so that it is not an accepted row until promoted. Only the `p426_continue`
  chain, reading the server's record, promotes it: proof holds → the item's scored row (graded on the final tree as it is on disk,
  convergence false, kind `tool_call_runaway`), the leg continues; proof absent or ambiguous (no single correlated request, no
  failure line, `T < M − I`, `I` unknown) → the candidate is discarded and the item reruns once as a pre-outcome harness fault
  (§5.2; a second fault → the existing `harness_fault_dnf`).
- **Every pipeline step the registered shape crosses** accepts it as the candidate: export reconciliation (the failed live message
  has no usage and is not a missing / unexpected message for this outcome), the errored never-executed tool part is not charged to
  the gate's tool / loop accounting, outcome derivation and allow-lists know the candidate. An earlier kill outcome (`looping`,
  `hard_ceiling`, `budget_hit`, … as the gate already decides them) keeps precedence exactly as today.
- **Scope of support:** only chains with the `p426_continue` policy (tg2, tg1-p426) promote. Any other consumer of the classifier
  that receives the candidate refuses it and keeps its current transport behaviour.
- A `tool_call_runaway` row is a scored item, not a DNF: it never counts toward `MAX_P426_DNF` and never enters the §4.3 DNF
  reconciliation (`p426_dnf_eligible` / `dnf_problems`).
- Systemic faults keep their behaviour (identity change, cleanup uncertainty, an unsettled worker, rows not a prefix, more than the
  DNF limit): "never a leg abort" means never solely because the budget proof is absent.
- No change to the serving stack (`src/*`, the arm registries) or to the opencode carrier / prompts; the server-side fix
  (`finish_reason: "length"`) is a separate later proposal (C397).
- A new tg2 identity (I1): the frozen campaign core changes; nothing pools with the S29 identity.
- Residual (recorded, accepted): a generation that ends naturally within the last telemetry interval inside a tool call that a
  server parser defect misjudges as incomplete is promoted as `tool_call_runaway`.

## Supported conditions and data

- tg2 (opencode v2 probe, pinned opencode 2.0.20) and tg1-p426 items on the served stack; streaming chat completions with tool
  calls; the worker log lines as the fork writes them (above).
- One item's runaway may take up to its generation budget's wall time; the existing supervision deadlines apply.

## Interfaces

- Probe: the reference `rust/react` event stream + its export → the candidate (not a row, not an abort); the same with a second
  error event, another body or another exit → today's behaviour.
- Chain: candidate + a server record with `T ≥ M − I` → a scored `tool_call_runaway` row, leg continues; candidate + `T < M − I`
  / no correlated request / two open requests / no failure line → candidate discarded, one item rerun.
- Records: the item's row / leg view carries kind `tool_call_runaway` and `T`, `M`, `I`, the request id; B8-A8 per-item kinds and
  the runaway tax read the kind.

## Acceptance criteria

1. Replaying the real 2026-11-26 `rust/react` events, export and worker-log window through probe and chain yields a scored
   `tool_call_runaway` row (`T` 102000, `M` 102400, `I` 500), no abort, and no call into `p426_dnf_eligible` / `dnf_problems`.
2. No false credit: the same client events with a worker log showing `T < M − I`, with no correlated request, with two open
   requests, with no failure line, or with the log window withheld → never `tool_call_runaway`; one item rerun (second fault →
   `harness_fault_dnf`). (v1.2 note: at the chain level a worker log that is absent or never settles is an integrity / systemic
   fault under the systemic carve-out — never a credit; "withheld" holds at the proof level.)
3. Every other shape and outcome behaves exactly as before: other `provider.invalid-output` bodies and counts, generic
   `dropped_stream` DNFs, `context_overflow`, `client_inactivity`, `compaction_failed`, kill outcomes and their precedence,
   harness-fault routes, every existing refusal.
4. A `tool_call_runaway` item is non-converged and a fail in `acc_strict@budget`, does not count toward `MAX_P426_DNF`, and
   appears by kind in B8-A8's per-item kinds and the runaway tax.
5. A tg2 known positive on the real engine path (a small `max_tokens` on a prompt that writes a file through a tool call)
   produces the registered shape and a promoted `tool_call_runaway` row; the leg continues.
6. A non-p426 consumer receiving the candidate refuses it (today's transport behaviour).
7. The full related suites fail only as on the baseline.

## Non-goals

- The server's stream termination (`finish_reason: "length"`) and the ≈ 4 min post-generation delay on a 100K-token tool call:
  a separate proposal bundled with the C395 merged stack.
- Other runaway shapes not observed (e.g. thinking-budget exhaustion is already graded).
- Re-scoring the superseded S29-identity legs.

## Open questions

None.
