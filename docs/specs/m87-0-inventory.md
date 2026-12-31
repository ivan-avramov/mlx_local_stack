# PLAN M87 (0) — inventory input: the legacy session cache vs APC

2026-12-09 (S35). Produced by a read-only search agent over the fork sources at `main`'s pins (mlx-vlm `d6ed7843`, mlx-serve `1c3a69f5`) and the stack; **input to the M87 (0) spec, not the spec.** Designer spot-checks (verified in source 2026-12-09): the router forwards no tenant header (`router.py` `_FORWARDED_HEADERS`), a model swap (`_unload_model_cache_group`) clears APC but not the session caches, serial APC refuses any tenant but the declared one (`generation.py` ≈ 2203), `chain_core.py:2762` reads `cache_sessions` / `session_cache` metrics keys the worker never emits, `benchmark/m1/session_mitigation_probe.py:86`'s shrink regex (`freed … MiB`) no longer matches the fork's line (`reduced owned buffers by`). Every other line is the agent's reading, unverified until the spec cites it. Paths: VLM = `src/mlx-vlm/mlx_vlm`, SERVE = `src/mlx-serve/src/mlx_serve`.

Paths are relative to the stack root. VLM = `src/mlx-vlm/mlx_vlm`, SERVE = `src/mlx-serve/src/mlx_serve`. **NOT FOUND** marks things you listed that do not exist; **GAP** marks problems I came across. I did not modify or run anything.

### A. Legacy session cache (mlx_vlm)

**Wiring and configuration**
- **Session flags:** all are in `VLM/server/cli.py:579-691`. They reach the session manager through `configure()` (`session_manager.py:541`, called at `cli.py:960-971`). The startup log line is `Per-chat cache: explicit-chat-id …` (`cli.py:972`).
- **Flag / env var / default:**
  - `--cache-session-max` / `MLX_VLM_CACHE_SESSION_MAX` / 8. The import-time default is 0 (`session_manager.py:54`).
  - `--cache-chat-id-header` / `MLX_VLM_CACHE_CHAT_ID_HEADER` / `X-MLX-VLM-Chat-Id`.
  - `--cache-anon-sessions` / `MLX_VLM_CACHE_ANON_SESSIONS` / on.
  - `--cache-session-shrink` / `MLX_VLM_SESSION_SHRINK_ON_RETIRE` / off.
  - `--cache-session-retain-prompt-end` / `MLX_VLM_SESSION_RETAIN_PROMPT_END` / on.
  - `--cache-session-evict-headroom-frac` / `MLX_VLM_SESSION_EVICT_HEADROOM_FRAC` / 0.
  - `--deltanet-rewind` / `MLX_VLM_DELTANET_REWIND` / auto.
  - `--deltanet-ring-size` / `MLX_VLM_DELTANET_RING_SIZE` / 3.
  - `--kv-prealloc-tokens` is exported as `KV_PREALLOC_TOKENS` (`cli.py:461,922`).
- **mlx-serve passes only two of these** (`SERVE/process_manager.py:187-190`): `--kv-prealloc-tokens` and `--cache-session-shrink on|off` (registry keys `kv_prealloc_tokens`, `cache_session_shrink` in `config.py:90,124,213`). Everything else, including `MLX_VLM_CACHE_SESSION_MAX`, arrives only because the worker inherits the environment.
- **Session settings are absent from the live `/v1/settings` registry** (`server/runtime_config.py`, which has only `apc_*`).
- **Only one endpoint uses the session cache:** `/v1/chat/completions` (`openai.py:2823-2829`). `/v1/responses`, `/v1/completions` and Anthropic `/v1/messages` never use it (`anthropic.py:786`, `openai.py:4044`).

**Features**
1. **Session id resolution: found** (`session_manager.py:247-293`).
   - Order: configured header → aliases (`x-session-id`, `x-session-affinity`, `x-claude-code-session-id`, `x-openwebui-chat-id`, `session-id`, `session_id`, `x-switchyard-session-id`; lines 197-205) → body `chat_id` → `metadata.chat_id` → `metadata.session_id` → `session_id` inside JSON `metadata.user_id` → `prompt_cache_key`.
   - Ids are cleaned and capped at 256 characters (`:211`).
   - **Same id:** reuses that session (`:510-515`).
   - **Missing id:** matches an existing session by chained per-message SHA-256 hashes, needing at least 2 matching turns, otherwise creates a new `anon:<uuid>` session (`:353-371, 425-456, 517-538`). The `reasoning` field is excluded from the hash (`:300`).
   - **Edited or truncated history:** handled at token level by `find_prefix_length` and `snapshot_ring.drop_after(divergence)` (`generate/common.py:802-855`); the stored turn hashes are replaced each request (`:459`).
   - **Branching:** two forks of one chat id share a single slot and overwrite each other. Anonymous forks attach to the longest matching session.
2. **LRU retention and session max: found.** An `OrderedDict`, evicted with `popitem(last=False)` (`session_manager.py:382-416`).
3. **Headroom eviction: found** (`session_manager.py:68-146`). The signal is `mx.get_active_memory` against `max_recommended_working_set_size` (falling back to physical RAM, `:78`). It never evicts the session in use.
4. **Shrink-on-retire and re-floor on resume: found.**
   - Shrink: `_shrink_cache_entries` (`common.py:699-744`), invoked from `PromptCacheState.update()` (`:863-869`).
   - Leaf caches: `PreallocKVCache._shrink_to_offset` (`models/cache.py:4084-4142`, skips when the saving is under 1/32 of capacity, `:4115-4122`), `PreallocQuantizedKVCache` (`:4145+`) and `TurboQuantKVCache` (`turboquant.py:6553-6900`).
   - Re-floor: the `_needs_refloor` flag (`models/cache.py:4023-4045, 4158-4179`).
5. **Writable floor / preallocation: found.**
   - `maybe_preallocate_kv_cache` (`common.py:513-540`); `get_kv_prealloc_tokens` (`server/generation.py:656`), passed into the cached path at `:2345-2347`.
   - Prompt-cache trimming keeps the floor (`common.py:128-131`).
   - Canonical replay must fit the admitted rows (`dispatch.py:2400-2423`).
6. **DeltaNet / linear-attention state, snapshot ring and rewind: found.**
   - Ring: `snapshot.py:33-194` (`DeltaNetSnapshotRing`, `find_nearest`, `drop_after`; default size 3), created per session at `session_manager.py:374`.
   - Rewind: `_probe_live_prefix` and `_restore_live_prefix` (`generate/dispatch.py:831-878`).
   - Rotating/SWA guards: `common.py:885-1230`.
   - Asymmetric (thinking-template) anchoring: `dispatch.py:1751-1787, 2161-2227`.
7. **Canonical assistant replay: found.** Called M48 in the code.
   - Plan: `SessionRetention` (`common.py:651-696`); built in `openai.py:2905-2992` with `_retention_boundary` (`:529`) and `_canonical_assistant_suffix` (`:550`).
   - Applied in `dispatch.py:2073-2160` through `_retire_asymmetric_session` (`common.py:1232`) and `_prefill_canonical_suffix` (`dispatch.py:2426`).
   - Skipped for media, transient or tool-result context (`openai.py:2920`) and for SWA layers (`dispatch.py:2083-2088`).
8. **MTP drafter in a session: partly.**
   - MTP and suffix drafting run inline on the cached path (`generation.py:380-411, 2376-2392`). dflash/eagle3 are rejected there.
   - **NOT FOUND: any drafter cache kept across turns.** The drafter is reset every request (`speculative/mtp.py:1038`).
   - An aborted MTP stream retires the session (`dispatch.py:2291-2330`).
9. **Vision / images in sessions: partly.**
   - A prefix is reused only when the remaining suffix is text-only (`dispatch.py:862`); video timing is part of the key (`common.py:806`); reuse drops `pixel_values` (`dispatch.py:1423-1430`).
   - No retention plan is built for media requests.
10. **Cancellation / client disconnect: found.**
    - Disconnect checks: `openai.py:185, 2017, 3132, 4082`.
    - Cancellation: `_TokenIterator` and `_cancel` (`generation.py:1465-1562, 1676-1694, 2126-2163`), checked in the cached loop at `:2523-2529`.
    - `_retire_session_on_abnormal_exit` clears the session on any early close, with a per-session epoch (`dispatch.py:2291-2330`). Cancel/zero-token clears are at `dispatch.py:1888-1891, 1953-1958, 2041-2047`.
11. **Unload / clear: partly.**
    - `POST /unload` → `unload_model_sync` → `clear_session_caches()` (`app.py:1749, 1299-1347`; `session_manager.py:419`).
    - **NOT FOUND: an endpoint to clear or list sessions.** `/v1/cache/reset` clears APC only.
    - **GAP:** a model swap goes through `get_cached_model` → `_unload_model_cache_group` (`app.py:894, 680-729`), which does **not** call `clear_session_caches`.
12. **Lifetime fixes (C85): no "C85" or "lifetime fix" comment exists in the fork.**
    - The code side: fork commit `5b43e5d9` (release rejected session state before the replacement allocation), the eval and synchronize before publishing a shrunk cache (`models/cache.py:4130-4134`), and `tests/test_prompt_cache_lifetime.py`.
    - "C85" appears only in stack docs (`docs/open-questions.md:2415`, `docs/transfer-findings.md:68`) and `main_models.yaml:356`.
13. **Telemetry: found.**
    - Log lines:
      - `Request completed: … backend=%s session=%s cached_tokens=%d …` (`generation.py:751-775`).
      - `Prefill completed: … cached_tokens=%d` (`:2786, 3980`).
      - `Prefix Cache Telemetry | Total Prompt | Skipped Context | Prompt Delta` (`dispatch.py:1646`).
      - `DeltaNet snapshot rewind: restored from offset` (`:875`).
      - `Prompt-end retention: …` (`:2063, 2113, 2148`).
      - `Session cache shrink-on-retire: …` (`common.py:736`).
      - `Headroom eviction: dropped chat_id=` (`session_manager.py:139`).
      - Stream Telemetry `| cached` (`generation.py:2638`).
      - Debug-level LRU and anonymous-match lines (`session_manager.py:411, 524, 535`).
    - Response fields:
      - Chat completions: `usage.prompt_tokens_details.cached_tokens` (`schemas.py:1006-1019`).
      - `timings.cache_n` and `prompt_n` (`schemas.py:592-658`).
      - Responses API: `input_tokens_details.cached_tokens` (`schemas.py:581`).
      - Anthropic: `cache_read_input_tokens` (`schemas.py:1320`).
    - `/metrics`: the per-request envelope carries `session_id`, `cached_tokens`, `backend` (`cached_session`) and `apc_enabled` (`generation.py:905-981`).
    - **NOT FOUND: a session-count or pool field in `/metrics` or `/health`.**

### B. APC path

- **Manager and blocks:**
  - `APCManager` (`VLM/apc.py:3188`): a block pool with LRU free queue, a hash table, and an exact-checkpoint `OrderedDict`.
  - Defaults: `block_size` 16 and `num_blocks` 2048 (`apc.py:78-80`).
  - `from_env` (`apc.py:5519-5588`) is called on model load (`app.py:1218`).
  - Unload clears it twice (`app.py:693-713`).
  - The per-request coordinator is in `apc_coordinator.py`.
- **Enabling it:**
  - Env vars: `APC_ENABLED` plus `APC_BLOCK_SIZE`, `APC_NUM_BLOCKS`, `APC_DISK_ENABLED|PATH|MAX_GB|WORKERS|NAMESPACE|QUEUE_MAX_GB|SHARD_MAX_BLOCKS`, `APC_CHECKPOINT_ENTRIES` (default 2), `APC_CHECKPOINT_INTERVAL_TOKENS` (2048), `APC_CHECKPOINT_GUARD_TOKENS`, `APC_EXACT_MIN_TOKENS`, `APC_MEMORY_MAX_GB`, `APC_MEMORY_RESERVE_GB`, `APC_MAX_POOL_TENSORS`, `APC_LAYER_MAJOR_MEMORY_MIN_TOKENS`, `APC_DISK_MIN_FREE_RAM_GB`, `APC_HASH`, `APC_TRACE` (`apc.py:136-155, 1297-1339, 3217-3306`).
  - Live settings `apc_enabled` and other `apc_*` keys are in `runtime_config.py:76-165, 321-365`.
  - The on-disk namespace fingerprints the KV-quant config (`apc.py:292`).
- **Serial text APC** (the path that replaces the session slot):
  - Switched on by `MLX_VLM_SERIAL_TEXT_APC=1` (`generation.py:2167-2172`); set per request only in chat completions (`openai.py:2810-2824`).
  - It uses **one writable `PromptCacheState`** per worker (`generation.py:3494`), so the ring, rewind, M48 replay and prealloc floor all still apply.
  - The chat id is resolved for diagnostics only. Routing is by content: exact checkpoints plus branch-point promotion (`dispatch.py:958-1160`, `apc.py:3531-3600`).
  - Eligibility (`generation.py:2174-2225`): requires `APC_DEFAULT_TENANT`, disk off, `apc_mode == "exact"`, and either fp16 KV or TQ4 turboquant with start 0. dflash/eagle3, diffusion and distributed workers are excluded (`:1948-1956`).
  - `MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER` (`:1895-1904, 3498`) is mapped from `SABLE_SERIAL_TEXT_APC_BEFORE_USER` by `SERVE/process_manager.py:44-45, 386-403`.
- **Images:**
  - Batched APC: salts the hash with image, audio and video content (`generation.py:1996-2017`, `apc.py:266-289, 511`) and requires a text-only suffix.
  - Serial APC: **text-only**. It bypasses any media or embeddings (`generation.py:2205-2222`, `dispatch.py:1437-1450`) and logs `route=bypass` (`generation.py:2246`).
- **Tenants:**
  - Read from `X-APC-Tenant` / `X-Tenant-Id`, falling back to `APC_DEFAULT_TENANT` (`app.py:250-261`); mixed in by `tenant_scoped_hash` (`apc.py:176`).
  - Serial APC accepts **only the one declared tenant** (`generation.py:2203`).
  - **GAP:** the mlx-serve router does not forward tenant headers (`SERVE/router.py:103-114` forwards session headers only).
- **MTP drafter cache:** **NOT FOUND** in APC. Drafter state is reset per request.
- **Multi-session / concurrency:** all GPU work is serialized on one worker thread. Multiple chats on the serial path depend on `APC_CHECKPOINT_ENTRIES` exact checkpoints (default 2) plus the single live slot.
- **Eviction and memory accounting:**
  - `_make_room` (`apc.py:3461`), `_evict_idle_locked` and the exact-cache cap (`:3404`).
  - Admission: `serial_headroom` checks working set, reserve and required bytes (`:3596`); `prepare_serial_cold` handles cold admission (`:3646`).
  - Byte estimates come from `PrefillMemoryPlan`; there is a cold-capacity retry (`generation.py:2442-2505`).
  - Continuation merges also call `_make_room` (`:3460-3469`).
- **Telemetry:**
  - `GET /v1/cache/stats` and `POST /v1/cache/reset` (`app.py:1665-1684`).
  - The `apc` block in `/health` and `/metrics` includes `serial_before_user` (`app.py:226-234`).
  - `APCStats` fields: `lookups_hit/miss`, `matched/stored/restored_tokens`, `token_hit_rate`, `exact_hits/stores`, `memory_evictions`, `rejects_by_reason`, `resident_bytes`, `disk_*` (`apc.py:753-806, 4449-4477`).
  - stderr `SABLE_APC` lines:
    - `route=apc|live|cold|rejected|bypass` with `restored_tokens`, `prefill_tokens`, `replayed_tokens`, `reason` (`dispatch.py:978`, `generation.py:2247`).
    - `store= phase=prefill|retire` (`dispatch.py:1857, 2273`) and `sampled/consumed/retained_tokens` (`:2279`).
    - `recovery=` (`dispatch.py:924`; `generation.py:2484, 2494`), `cancellation_consumed` (`:2230`), `serial_before_user` (`:3501`).
  - Clients still see `cached_tokens` and `cache_n`.
- **`docs/specs/apc-stack-main-integration.md`:**
  - Integrates VLM `348379f4` and Serve `090c252c`, with shared/daily/bench kept APC-off.
  - Its retirement table (`:17-27`) *retains* the legacy LRU, hash routing, headroom eviction and chat-id resolution, as well as `PromptCacheState`, the floor, the rewind, the replay and cancel/unload.
  - Managed APC is blocked: the router's bare `/health` probe cannot pass worker auth (`:13`).
  - `docs/PLAN.md:204` (M87) is this retirement plan.

### C. Stack callers outside src/

- **`runserver.sh`:**
  - `:179-180` unsets `APC_ENABLED` and `MLX_VLM_SERIAL_TEXT_APC`.
  - `:205` sets `MLX_VLM_CACHE_SESSION_MAX=2` on the router.
- **`main_models.yaml`:** `kv_prealloc_tokens: 262144` at `:92,150,247,293,355`; `cache_session_shrink: true` (C85) at `:356`.
- **`docs/serving-path.md`:**
  - `:15-17` prealloc rule.
  - `:27-40` APC off and the dedicated serial worker recipe (env vars at `:37`).
  - `:44-47` historical note that the session cache shadowed APC.
  - `:91-92` prompt-end-retention flag.
- **`configgen/`:** no matches.
- **`scripts/`:**
  - `session_pinning_gate.py:10-214` parses `Request completed … session= cached_tokens=` and opencode session pinning.
  - `websearch/owui_e2e_gate.py:186-193` sends OWUI `chat_id` and `session_id`.
  - `campaign_review.py:156` pops `APC_ENABLED`.
- **`benchmark/bench/` (each sends, reads or checks legacy-session behaviour):**
  - `client.py:110-116` sends `x-session-id` under `MLX_BENCH_SESSION_PREFIX`. `generate.py`, `driver.py`, `reasoning.py`, `retrieval.py`, `run_*`, `p475_kv.py`, `row_scores.py`, `answer_key.py`, `vision_gate.py` and `web_audit.py` carry that `session_id` as a row key.
  - `session_cache_probe.py` (M45) pins `X-MLX-VLM-Chat-Id`, runs anonymous opencode and the LRU eviction legs, and reads `cached_tokens`.
  - `stack_smoke.py:136-138` pins a chat id and requires `cached_tokens > 0` on turn 3.
  - `s34_carry_over.py` checks router/worker `MLX_VLM_CACHE_SESSION_MAX` = 1 or 2 (`:711-741, 1308`), parses shrink lines with `SHRINK_RE` (`:76-78`), and treats every `APC_*` variable as forbidden (`:52`).
  - `p426_leg.py:248-260` and `p426_reconcile.py:12-16, 844` require `backend=cached_session` and read session/`cached_tokens`.
  - `chain_ops.py:226-229` tripwires: `MLX_VLM_CACHE_SESSION_MAX=1`, `APC_ENABLED` absent.
  - `chain_core.py:2058, 2704` call `reset_cache_session`, a stub (`arm_ops.py:30`). **GAP:** `chain_core.py:2762` reads metrics keys `cache_sessions` / `session_cache` that the worker never emits.
  - `capacity_ladder.py:93-130` reads `cache_n`; `parity_replay.py:358` reads `usage.cached_tokens`.
  - `provenance.py:63-66, 288-293, 406, 529-572, 1748` fingerprints `kv_prealloc_tokens`, `cache_session_shrink`, `apc_enabled` (`MLX_BENCH_APC`) and `session_retain_prompt_end`. `compare.py:64-70, 340` and `compare_predictor.py:36-44` refuse mismatched comparisons on those fields.
  - `arm_identity.py:21-29` lists the session flags (`--cache-session-retain-prompt-end`, `--cache-session-shrink`).
  - `probe_oom.py:11-13` uses session max 8 vs 0/1; `probe_apc_memory.py` reads `/metrics` APC counters; `p426_secrets.py:24` handles `KV_PREALLOC_TOKENS`.
- **`benchmark/m1/`:**
  - `session_mitigation_probe.py` launches workers with `--cache-session-max`, shrink and headroom. **GAP:** its shrink regex expects `freed … MiB` (`:86`), but the server now logs `reduced owned buffers by` (`common.py:737`).
  - `mtp_probe.py:237-241` sets `MLX_VLM_CACHE_SESSION_MAX` and pops `APC_ENABLED`.
  - `README.md:23` says APC must be absent.
- **`benchmark/chains/`:**
  - `m59/*.sh`, `m61/*.sh`, `m54/launch_redo.sh` unset or check `APC_ENABLED`.
  - `m59/run_m59.py:5-55` uses session max 1.
  - `m59/c137_replay.py:36` sends `x-session-id`.
  - `c147/fake_probe.py:193` fakes the `backend=cached_session` line.
- **`benchmark/spikes/`:** `m72_13_served_smoke.py:4, 74` and `m77_served_greedy.py:36-41` send `x-session-id` and read `cached_tokens`. `m72_*` and `kv_prealloc_ab.md` touch prealloc only.
- **Other benchmark files:** `owui_task_route_probe.py:128` sends body `chat_id`; `run_dsh_probe.py:176` mentions session max 2.

**Test counts:**

| Area | Files touching this area |
|---|---|
| Stack bench tests (fixtures excluded) | 82 |
| mlx-vlm session cache (incl. `test_session_cache`, `test_prompt_cache_lifetime`, `test_prompt_end_retention`, `test_prealloc_retire_trim`, `test_kv_prealloc`, `test_snapshot`, `test_mtp_session_cancel`) | 39 |
| mlx-vlm APC | 36 |
| mlx-vlm serial APC | 6 |
| mlx-serve (session headers / shrink) | 7 |
