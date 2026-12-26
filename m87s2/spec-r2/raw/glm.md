I've read the spec (v0.2), v0.1, round-1 findings, stage 1, umbrella, rulings, and traced the code paths (`apc_serial.py`, `apc.py`, `generate/dispatch.py`, `generate/common.py`, `server/generation.py`, `server/session_manager.py`, `server/openai.py`, `snapshot.py`). Here is my verification.

## Round-1 findings: disposition in v0.2

| finding | resolved? | why |
|---|---|---|
| S1 (batch charge late/early; paused state) | resolved | scope 7 charges "the most it can hold until it ends" before start; paused continuation named as held state |
| S2 (token count is no media plan; positions) | resolved | "Position" vocabulary; scope 5 makes positions equal a cold run's, else cold |
| S3 / G F2 / G F3 / SR1 / SR2 (identity, audio, arrays) | resolved | scope 5: identity per boundary; `audio_input_ids` named; unknown arrays → uncached; criterion 1 adds audio/video swap |
| G F1 (scope 5 self-contradiction on suffix media) | resolved | identity ignores later media; the read part holds none; stated apart |
| S4 / G F5 (nested recurrent, metadata, one-run equality) | resolved | "Rewind point" includes nested caches + metadata; A1 per layout; A2 within one run |
| S5 (what each end-of-turn leaves) | resolved | scope 1 lists every end-of-turn case; criterion 1 tests by next-request reuse |
| S6 / G F10 (ownership, superseded, failed copy) | resolved | scope 2 + scope 6; source stays on failed copy; one id for two chats recorded `rewound` |
| S7 / G F8 / SR3 (four-point cap loses legacy hit) | resolved | anchor, prompt-end, divergence kept always; others up to legacy ring size; per-record (old branch is its own record) |
| S8 (explicit victim order, hot too) | resolved | scope 4 (a)–(d) with hot records in (c)/(d) |
| S9 / G F6 (root promise unachievable) | resolved | only materialised roots; ranked like a chat; no promise for uncaptured prefixes |
| S10 (criteria pass wrong build) | resolved | criterion 1 adds negative controls, next-request reuse, strict within-APC arm; criterion 3 adds owned-bytes bound |
| G F4 (prefix of parked record is new conversion) | resolved | scope 2 last paragraph: layer-by-layer, fenced, never via full-length floor |
| G F7 (batch block pool) | correctly declined | `_new_batch` passes `apc_manager=None` when `serial_prefix_policy()` on (generation.py:3742) |
| G F9 (what old branch copies) | resolved | "the whole old record" |
| G F11 (why legacy 0 for image+thinking) | resolved | scope 5 names the cause (no retention plan for media) |

All round-1 findings are resolved or correctly declined.

## New findings

### F1 — Paused continuations are not in scope 4's drop order, and their budget is not reconciled with the limit

**Location:** SPEC-stage2.md scope 4 (lines 55–62) and scope 7 (lines 77–82).
**Severity:** major.
**Evidence:** confirmed. `server/generation.py:3933` `_schedule_continuations` sizes paused continuations against `MLX_VLM_CONTINUATION_CACHE_BYTES` (`get_continuation_cache_bytes`, generation.py:457), a budget separate from the serial pool's `limit_bytes`. Scope 7 says "the limit covers every request of the worker" and "a paused continuation included (that is held state, not a running request)" — so paused continuations must be droppable against the one limit. But scope 4's order lists only records, chats and roots; it never names paused continuations, and the spec never says to fold `MLX_VLM_CONTINUATION_CACHE_BYTES` into `apc_memory_limit_gb` or to drop a paused continuation in scope 4's order.

**Problem.** Two implementers diverge with a visible effect. One keeps the existing continuation budget alongside the APC limit (so a full pool plus a full continuation budget can cross the threshold — T4); the other charges paused continuations against `apc_memory_limit_gb` and drops them in scope 4 (but where: before (b), with (d)?). Neither the charge nor the drop rank nor the reason code is stated. A paused continuation dropped silently is T3.

**Failure scenario.** Pool at 40 GB (weights 20 + three 5.3 GB hot chats + 2.7 GB points + working set). Two paused batch continuations hold 6 GB against `MLX_VLM_CONTINUATION_CACHE_BYTES` (default, separate). A batch request needing 5 GB is admitted because the serial pool sees 5 GB free — but the 6 GB of paused state pushes resident to 51 GB. T4. Or, under the same pressure, implementer-A drops a serial chat (6.1 GB) while implementer-B drops a paused continuation (3 GB); different chats survive.

**Proposed change.** Add paused continuations to scope 4's order (e.g., "(d) drop whole records, chats, roots and paused continuations alike, LRU first") and state that `MLX_VLM_CONTINUATION_CACHE_BYTES` is removed or folded into `apc_memory_limit_gb`. Add a reason code for a dropped paused continuation.

### F2 — The rewind-point cap contradicts "internal constant"

**Location:** SPEC-stage2.md scope 1 (line 42) and Constraints (line 92).
**Severity:** minor.
**Evidence:** confirmed. Scope 1: "the newest others up to the legacy ring's size." Constraints: "The number of rewind points is an internal constant, not a setting." The legacy ring's size is `_deltanet_ring_size` (`session_manager.py:46`, set by `--deltanet-ring-size`), a setting.

**Problem.** Two implementers read "the legacy ring's size" differently: one tracks the configured ring size (so `--deltanet-ring-size 8` yields up to 11 points per record, ≈1.65 GB); the other uses the default 3 (fixed, ≈0.45 GB). The per-chat memory difference is up to ≈1.2 GB, which affects how many chats fit under criterion 3's 45 GB limit.

**Failure scenario.** Operator sets `--deltanet-ring-size 8` for legacy compatibility. Implementer-A keeps 8 interval points per APC record; three 255K chats now need 3 × (5.3 + 1.65) = 20.85 GB instead of 17.25 GB, evicting a chat that implementer-B would keep.

**Proposed change.** Replace "up to the legacy ring's size" with a fixed internal constant (e.g., "up to 3 others"), or state explicitly that the cap tracks the configured `_deltanet_ring_size` and amend the constraint.

### F3 — "The engine's KV floor per row" is ambiguous for a merged-cache batch

**Location:** SPEC-stage2.md scope 7 (line 77).
**Severity:** minor.
**Evidence:** hypothesis. `BatchGenerator` uses one merged `prompt_cache` for all rows, not a per-row floor. The spec's charge "the engine's KV floor per row, prompt and answer, its prefill workspace" reads as a per-row charge, but the batch engine's KV is merged.

**Problem.** Two implementers compute different charges: one charges `N_rows × (floor + prompt + answer) + workspace`; another charges the merged cache's peak (which is smaller, since rows share the cache structure). The admission decision differs — one refuses a request the other admits.

**Failure scenario.** A 4-row batch with a 262K floor. Per-row charge: 4 × 5.3 GB = 21.2 GB. Merged charge: ~5.3 GB (shared floor) + per-row KV rows. Implementer-A refuses (21 GB doesn't fit); implementer-B admits. Different behavior under the same limit.

**Proposed change.** State the charge as "the merged cache's peak resident bytes (the floor plus every row's KV at its prompt-end plus answer, and the prefill workspace)," not "per row."

### F4 — Whether the allocator-cache limit is lowered during a batch request is unspecified

**Location:** SPEC-stage2.md scope 7 (line 81).
**Severity:** minor.
**Evidence:** hypothesis. Stage 1's `SerialSlotPool.begin_request` lowers `mx.set_cache_limit` to `SERIAL_WORKING_SET_RESERVE_BYTES` (1 GiB) for serial requests (`apc_serial.py:2070`). Scope 7 says "The allocator-cache allowance in force during such a request is part of the charge" but doesn't say whether the limit is lowered for a batch request.

**Problem.** If the limit is not lowered, the charge includes the default allocator-cache allowance (potentially several GB), making batch requests refuse where they would fit under a lowered limit. If it is lowered, the charge is smaller but the batch engine's allocations may be slower (the same trade-off stage 1 documents as R6). Two implementers pick differently.

**Failure scenario.** Default allocator-cache allowance 4 GB. Implementer-A (not lowered) charges 4 GB and refuses a 6 GB batch request at 39 GB resident; implementer-B (lowered to 1 GB) charges 1 GB and admits it.

**Proposed change.** State whether `mx.set_cache_limit` is lowered for a batch request (and to what), or say the charge uses the in-force limit and the lowering is stage 1's mechanism applied here.

### F5 — When the batch charge is taken (queueing vs start) is ambiguous; queued processor output may be uncounted

**Location:** SPEC-stage2.md scope 7 (lines 77, 80).
**Severity:** minor.
**Evidence:** hypothesis. Scope 7: "charged, before it is started" and "It waits when running requests hold the room." "Before it is started" could mean at queue time (the request waits in the queue if the charge doesn't fit) or just before GPU start (the request is queued unconditionally and charged at dispatch). "Processor output made before the queue is resident memory like any other: counted when the charge is taken" — so processor output is counted at charge time, but between queueing and charge time it is resident and uncounted.

**Problem.** If the charge is at start time, multiple queued batch requests' processor output (embeddings, pixel arrays) is resident and uncounted simultaneously — T4. If at queue time, the limit is enforced at queue time and the gap closes. Two implementers pick differently.

**Failure scenario.** Three batch requests queued while one runs. Each has 1.5 GB of processor output. Implementer-A (charge at start) leaves 4.5 GB uncounted; resident crosses the limit. Implementer-B (charge at queue) refuses the third.

**Proposed change.** State that the charge is taken when the request is queued (so "it waits" means "waits in the queue for room"), and that processor output is counted from the moment it is made.

## What can still be cut without losing the purpose

- **Scope 3 (roots).** Roots are not a legacy feature (the legacy cache has no roots). The Goal is "at least as good as legacy"; legacy parity does not require roots. Cutting scope 3 removes the root-survival promise, the "ranked like a chat" branch of scope 4, and the "text chat from an image chat's root" criterion. The operator approved roots (C494), so this is a scope request, not a cut I recommend.
- **Q2's conditional ("keep the old branch only when no other chat is dropped").** As round-1 reviewer G noted, cutting the conditional — keeping the old branch as a normal chat record ranked by LRU — removes ambiguity and simplifies scope 4. The cost is at most one extra ≈5 GB record under pressure, which scope 4's LRU handles. The spec keeps it; cutting it loses nothing the Goal requires.
- **The "Position" vocabulary entry.** Needed for scope 5; cannot be cut.

## Scope requests

**SR1.** Add to criterion 1 a case where a paused continuation is the only idle state holding room for a batch request, and assert (a) it is dropped with a reason code before the batch request is refused, and (b) the batch request's charge counts it. F1's gap is only caught if paused-state dropping is tested.

**SR2.** Add to criterion 3 a measurement that `MLX_VLM_CONTINUATION_CACHE_BYTES` (if it still exists) plus the serial pool's resident bytes plus the batch engine's resident bytes stays ≤ `apc_memory_limit_gb` throughout a run with paused continuations.
