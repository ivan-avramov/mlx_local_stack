# M87 — retire the legacy session cache in favour of APC (one user, many chats; then many users)

Version 0.1 (2026-12-09, designer, S35; DRAFT for the operator's Go on the open questions; four-eyes STRICT per stage). Rulings:
C423, C424 (lazy shrink + incremental restore on APC), operator 2026-12-09 ("single user but having multiple chats … I do also
want to support multiple users"). Inventory input: `docs/specs/m87-0-inventory.md` (search agent's map, designer spot-checks).

## Goal

The served stack keeps a per-chat KV cache so that a returning chat does not re-prefill its history. Today that is the fork's
legacy session cache: up to `MLX_VLM_CACHE_SESSION_MAX` sessions, each holding a full preallocated 256K floor (≈ 4.8 GB for V on
this box), chosen by chat id or by a message-hash chain, with shrink-on-retire (now OFF, C424). The fork also carries APC (a
content-addressed block cache with a serial text path) that the stack has kept off. The operator wants one user with many
concurrent chats served well, then many users, on one cache design. Solving it means APC serves every chat case the legacy cache
serves today — same outputs, no worse reuse, memory bounded by a budget rather than by a session count — with lazy compaction of
idle chats and incremental restore, then per-user isolation, and the legacy path removed once nothing reaches it.

## What the inventory changes in the plan (S35-P6 … P8)

- **The drafter is not a gap:** both paths reset the MTP drafter per request; no drafter cache exists to port.
- **Multi-chat rests on few slots today:** serial APC has ONE writable live slot plus `APC_CHECKPOINT_ENTRIES` exact checkpoints
  (default 2). "Many chats" is a capacity design question (how many warm chats, in what memory), not a port.
- **Multi-user is three gaps, not one:** the mlx-serve router forwards no tenant header; serial APC accepts only the declared
  `APC_DEFAULT_TENANT`; managed APC is blocked by the router's bare `/health` probe failing worker auth.
- **A legacy bug independent of APC:** a model swap (`_unload_model_cache_group`) clears APC but not the session caches — fixed
  on its own, small fail-closed fix, before stage 2's parity tests depend on clean swaps.
- **Images:** serial APC bypasses any request with media (`route=bypass`); legacy reuses a prefix when the remaining suffix is
  text-only. Vision parity needs the batched path's media salt on the serial path.

## Port list (legacy feature → APC requirement)

| legacy feature (fork) | APC requirement | stage |
|---|---|---|
| chat-id resolution (header → aliases → body → metadata → `prompt_cache_key`); anonymous hash-chain match | content-addressed routing (exact checkpoints + branch-point promotion) replaces it; the chat id stays as an eviction-affinity / telemetry hint, never a correctness key | 2 |
| same id / missing id / edited or truncated history / branching | prefix match at token level covers all four; two forks of one chat no longer overwrite each other (they share the common prefix) | 2 |
| LRU retention, session max | a memory budget (bytes) over warm chats, LRU within it; no count cap | 2 |
| headroom eviction (`get_active_memory` vs working set) | APC `serial_headroom` admission + `_make_room` | 2 |
| shrink-on-retire (eager) | lazy compaction: an idle chat's live floor is released only when another chat needs the room (C424) | 1 |
| re-floor on resume (whole-cache copy) | incremental layer-by-layer restore; transient bounded by one layer's used slice (C423) | 1 |
| writable floor / preallocation (`kv_prealloc_tokens = cap`) | the live slot keeps the full floor while active (standing rule); checkpoints store used tokens only | 1 |
| DeltaNet snapshot ring + rewind (V is hybrid: 48 linear-attention + 16 full-attention layers, its config) | ring and rewind on the serial live slot (already shared code); checkpoint boundaries store recurrent state | 2 |
| canonical assistant replay (M48) | same code path on the serial live slot; verified by the parity suite | 2 |
| media prefix reuse (text-only suffix) | media salt on the serial path; vision fixtures in the parity suite | 2 |
| cancellation / disconnect / abnormal-exit retire | serial path's cancellation handling (`cancellation_consumed`) + the parity suite's cancel cases | 2 |
| unload / clear | APC clear on unload (exists); session-clear endpoint not needed | 2 |
| telemetry: `Request completed … backend=cached_session session= cached_tokens=`, `usage.cached_tokens`, `timings.cache_n` | APC emits the same client fields; harness readers of `backend=cached_session` migrate (stage 4); a per-request peak reset or sampled active memory for capacity (S35-P3) | 1, 4 |
| `MLX_VLM_CACHE_SESSION_MAX` in routers / harness tripwires | replaced by the APC budget + `APC_ENABLED` in the shipped configuration | 4 |

## Stages (each: spec → four-eyes strict → measurement; fork work in `../mlx-vlm` / `../mlx-serve`)

1. **Lazy compaction + incremental restore + capacity telemetry** on the APC serial path (fork). Acceptance: outputs identical to
   eager restore on the carry-over fixtures; restore transient ≤ one layer's used slice + a fixed margin (measured with a
   per-request peak reset); the S35-P2 capacity phase re-run with APC on.
2. **Multi-chat single-user parity** (fork): content routing, memory-budget retention, vision salt, ring / rewind, replay, cancel,
   swap clears all caches. Acceptance: a parity suite — N interleaved chats (incl. edited history, branch, image turn, tool turn,
   cancel mid-stream) — outputs identical to the legacy path; reuse (`cached_tokens`) ≥ legacy's per request.
3. **Certify V on APC** (S34-P8 instrument + an APC phase) + capacity; memory thresholds revisited (incl. the 64 GB target).
4. **Switch** the daily driver, bench routers, harness readers and AGENTS to APC (one commit set; operator's word).
5. **Multi-user:** tenant from an authenticated principal, forwarded by the router; serial path accepts per-request tenants;
   isolation tests (no cross-tenant hit, timing included where measurable).
6. **Retire legacy:** caller inventory empty; the legacy path unreachable in every supported mode; code removed from the fork.

## Open questions for Go (designer's recommendation first)

1. **Where does multi-user identity come from?** Rec: OWUI's forwarded user id (`ENABLE_FORWARD_USER_INFO_HEADERS`), accepted by
   the router only from the local OWUI container; any other client gets the default tenant. Counterpoint: a header is trust in
   the proxy, not authentication — per-user API keys at the router are stronger but every client must carry one.
2. **"Many chats" target:** Rec: a memory budget, not a count — warm chats retained until the APC store reaches a budget (e.g.
   24 GB on this box, revisited for 64 GB at stage 3), LRU beyond it. Counterpoint: a count is easier to reason about for
   latency promises.
3. **Shared prefixes across chats:** content addressing shares identical prefixes between chats (one user) — desirable; between
   tenants never (tenant salt). Rec: accept sharing within a tenant. Counterpoint: none found beyond timing side channels within
   one user's own chats.
4. **Legacy during stages 1–4:** Rec: kept as the shipped default until stage 4's switch; removed only at stage 6. Counterpoint:
   two paths to maintain for weeks.
5. **The model-swap session-clear bug:** Rec: fix now as a small fail-closed fork fix (it is a legacy bug, independent of APC).

## Non-goals

Disk-backed APC, distributed workers, batched (continuous-batching) serving, changing V's sampling or certification.
