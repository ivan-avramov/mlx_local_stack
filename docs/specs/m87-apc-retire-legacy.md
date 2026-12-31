# M87 — retire the legacy session cache in favour of APC (one user, many chats; then many users)

**Status 2026-12-26:** stage 1 DONE (L48), stage 2 DONE and shipped with APC off (C505, L80); stage 3 is next.

Version 0.2 (2026-12-10, designer, S36: the open questions answered by C428 / C429; four-eyes STRICT per stage). v0.1 2026-12-09. Rulings:
C428, C429, C430, C423, C424 (lazy shrink + incremental restore on APC), operator 2026-12-09 ("single user but having multiple chats … I do also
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
| LRU retention, session max | `max_hot` hot chats (default 2) + a warm-store budget (bytes), both configurable and bounded by the 45 GB total (C429, C430), LRU warm → cold; no count cap | 2 |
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
3. **Certify on APC** (`docs/specs/s46-m87-s3-certify.md`, C506): the join / leave memory peak of requests decoded together repaired first; speed under the pool's allocator limit; the first pick certified in full, every other served chat model by stage 2's comparison; memory settings and defaults revisited (the 64 GB target as a 45 GB budget on this box).
4. **Switch** the daily driver, bench routers, harness readers and AGENTS to APC (one commit set; operator's word).
5. **Two users, a smoke** (C435): shared-prefix hits, no content of one user in the other's answers. Isolation per user stays a possible later setting (the cache key keeps an empty tenant slot).
6. **Retire legacy:** caller inventory empty; the legacy path unreachable in every supported mode; code removed from the fork.

## Rulings on the v0.1 open questions (C428, C429)

Vocabulary (C429): **hot** = full preallocated floor resident, ready; **warm** = compacted to used tokens, expanded before use;
**cold** = absent, full prefill.

1. **Multi-user identity:** OWUI's forwarded user id; no strict proxy trust (local deployment). Other clients get the default
   tenant.
2. **Chat retention (C429, amended by C430):** up to `max_hot` hot chats (configurable, default 2); a hot chat is compacted to warm only when a new cache must be created and the hot count or the memory limit would be exceeded (a warm chat expanded
   or a cold one started). Warm chats share a budget, LRU beyond it (warm → cold). Total resident (weights + MTP head + hot floor
   + warm store + working set) < 45 GB on a 64 GB box; warm store up to ≈ 10 GB where that headroom allows. The budget is
   configurable (bytes), bounded by the 45 GB total; stage 3 measures switch cost and memory per setting and revisits the defaults.
3. **Prefix sharing:** within one user and across users (C435 replaced "across users never"); the empty tenant slot in the key remains.
4. **Legacy during stages 1–4:** the shipped default until stage 4's switch; removed at stage 6.
5. **Model-swap session-clear bug:** fixed now (fork, test-first, S36-P12), ahead of stage 2.

## Non-goals

Disk-backed APC, distributed workers, fast parallel decoding of several chats (its own item after stage 5, see stage 3's "Not in this stage"), changing V's sampling or certification.
