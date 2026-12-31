# M87 stage 1 — the hot / warm / cold policy on serial APC: lazy compaction, incremental restore, phase memory telemetry

Version 0.3.7 (2026-12-17, designer, session 41; four-eyes STRICT: a cache-memory data path and a changed cache contract).
v0.3.7: fix round 6's checker findings — chat lineage (a request continues a chat only from its hot slot, parked entry or
latest prompt-end interior; any other restore starts a branch) and branch roots last in class (1) (L36).
v0.3.6 (2026-12-17, designer, session 41; four-eyes STRICT: a cache-memory data path and a changed cache contract).
v0.3.6: C464 — warm drops by value for continuations (interval interiors, then entries the request supersedes, then other
chats by LRU, the active chat's latest prompt-end interior last); the warm budget reserves no step workspace; windows carry
an ordinal and the report a count (C465); judged on continuation reuse (fix round 6).
v0.3.5 (2026-12-17, designer, session 41; four-eyes STRICT: a cache-memory data path and a changed cache contract).
v0.3.5: C462 — criterion 4's gated run on `new2` FAILed in five ≈ 255K prefill windows (active peak ≤ 47.93 GB, resident
upper bound ≤ 49.01 GB > 48.32 GB): G1 is decided — scope 5 charges the allocator-cache allowance and every step's transient
workspace; the warm store evicts by class (fifth fix round); scope 7 windows carry their wall time (L25).
v0.3.4: C459 — residuals R1, R2 (cancel check through decode admission and retire), R3, R4, R5 move back into stage 1's
scope (fourth fix round, checker-verified); R2's recency part stays declined; R6, G1, G2 as before.
v0.3.3: change review round 3 of 3 (the cap) — residuals carried to stage 2 ("Residuals"); scope 6: the mlx-serve registry
validates the two keys whenever they are set.
v0.3.2: change review round 2 of 3 (GPT-6.2 Sol High, GLM 5.2 High; `$STACK_WORKDIR/reviews/s40/m87s1-change-r2/`) — criterion 2
covers copy conversions and the pool's served conversions; criterion 4 gates a total-resident upper bound; scope 8 refuses disk
with the serial path on any layout; the two knobs are validated only when the serial path is requested.
v0.3.1: scope 6 — a runtime override equal to its default counts as unset (checker D3, declined).
v0.3: design review round 1 of 3 (GPT-6.2 Sol High, GLM 5.2 High, Claude Sonnet 5.5; `$STACK_WORKDIR/reviews/s40/m87s1-spec-r1/`)
applied — see "Review dispositions"; the changes are not re-reviewed. v0.2: the step-back research (GPT-6.2 Sol High,
`$STACK_WORKDIR/reviews/s40/m87s1-research/`). v0.1 same day.
Rulings: C423, C424 (lazy shrink + incremental restore on APC), C429 (hot / warm / cold), C430 (`max_hot` + warm budget,
configurable), C433 (order), C434 (two knobs, README per scenario), C435 (shared prefix, empty tenant-salt slot), S35-P3
(the readout gap), S37-P29 (disk namespace), L14 (V_T is the shipped V; C1c's reused-verify-written-prefix case is stage 3's).
Umbrella: `docs/specs/m87-apc-retire-legacy.md` v0.2; inventory `docs/specs/m87-0-inventory.md`. Base: stack `main`
`9e1a60ed7`, fork pins `mlx-vlm` `4cd6fd40` / `mlx-serve` `19159d1`.

## Goal

The served stack keeps a per-chat KV cache so a returning chat does not re-prefill its history. On the fork's serial APC path
(the cache that is to replace the legacy session cache) a chat today is either the one writable live slot or a compact exact
checkpoint, and a returning chat is restored by one whole-cache copy, so a switch briefly needs a second full cache; the
worker cannot even show that transient (its only readout is a never-reset process high-water). The operator wants up to
`max_hot` chats held at full floor, an idle chat compacted only when another chat needs the room, a compacted chat expanded
layer by layer, everything bounded by one memory threshold, and the transient measurable. Solving it means: on the serial APC
path, compaction and restore transparent to outputs; a hot chat's retained state never also held as its own warm copy; the
compaction and restore transients bounded by one layer's used slice plus a fixed margin, shown by a readout that also shows
today's whole-cache restore failing that bound; the configured threshold never crossed; and the policy configured by exactly
`max_hot` and the memory threshold.

## Vocabulary

- **Slot**: a writable cache at the full floor (`kv_prealloc_tokens = max_kv_cache_size`) with its own DeltaNet snapshot ring
  and retention state. **Hot** = a slot. **Retained boundary** of a slot: `serial_cache_boundary(cache) == len(token_ids)`
  after the turn's retention (prompt-end retention / canonical replay as today) — the consumed count, never the sampled count.
- **Parked entry**: the warm form of a slot, produced by compacting it at its retained boundary. **Interior checkpoint**: an
  exact checkpoint captured during prefill as today (guarded prompt end, observed divergence, interval boundaries, branch
  roots). Both live in the warm store; they differ in what expansion does to them (scope 3).
- **Conversion**: a compaction (slot → parked entry) or an expansion (parked entry or interior checkpoint → slot).
- **Commit point**: the first step of a request that changes another chat's state (a compaction, a drop, a move out of the
  warm store) or allocates a destination floor. **First write**: the first mutation of the leased slot's KV or recurrent
  state — a prefill chunk's cache update, an in-place trim or rewind, a canonical-replay prefill.

## Scope

1. **Hot set and routing.** Up to `max_hot` slots. A request is routed by content only, by one total order over the
   admissible candidates (hot slots, parked entries, interior checkpoints; today's suffix, guard-token, RoPE and rewind
   admissibility rules): the longest usable boundary wins; on a tie a hot slot beats a warm entry; between hot slots, the one
   whose retained tail the use would not discard, then the most recently used; between warm entries, today's order. Probing
   is non-destructive. The chat id stays a diagnostic. `max_hot = 1` is a one-slot shape. Exactly one slot is leased
   (writable) at a time; parking a slot after its turn copies no KV.
2. **A hot slot used below its retained boundary.** A request whose usable boundary on a hot slot is shorter than that slot's
   retained boundary (an edit, a branch, an unrelated chat sharing a prefix) takes the slot in place only after the slot's
   retained state is compacted to a parked entry (a lazy compaction, charged as one) — or, if the budget cannot hold it, the
   loss is recorded (`rewound`). No retained tail is discarded silently.
3. **Conversions.** An expansion builds the destination floor layer by layer: at most one layer's source, destination
   staging and temporaries are in flight beyond the committed state; each layer is evaluated with every stream the serial path
   uses synchronised, then its old backing released (moved entries) before the next. The result equals, tensor for tensor and
   metadata for metadata, today's `_clone_prompt_cache_for_apc(…, min_capacity_tokens=cap)` of the same entry (TQ4: every
   packed leaf and its codec metadata as stored, never dequantised; recurrent state carried unresized and detached from the
   source). Expanding a **parked entry** moves it (it leaves the warm store); expanding an **interior checkpoint** copies it
   and leaves it immutable and warm, as today (its bytes charged as retained before the copy is admitted). A compaction is the
   mirror conversion at the slot's retained boundary and yields the same entry today's compact checkpoint clone of that slot
   yields. No alias, cached view, old layer list or suspended generator keeps released layers alive after a conversion.
4. **Commit, cancel, failure.** A cancel before the request's commit point changes nothing. Once committed, conversions run
   to completion (a cancel is honoured after the current conversion finishes); committed compactions, drops and moves stand
   and are recorded. A cancel after the commit point and before the first write parks the leased slot intact. Only the
   request's own leased slot is invalidated by its abnormal exit, cancel or zero-token path, and only after its first write.
   A conversion that raises part-way drops the affected chat with a recorded reason (`conversion_failed`) — a half-converted
   cache is never reachable, selectable or resumed — and the request is served from the next admissible candidate or cold.
   Unload, model swap and `/v1/cache/reset` clear every slot and entry on the GPU thread (no free while a lease is out).
   Every chat that leaves the hot or warm state other than by expansion or compaction carries a reason code (`evicted`,
   `rewound`, `conversion_failed`, `abnormal_exit`, `reset`) in the request's telemetry.
5. **Warm store and admission.** The warm store is bounded by bytes only. Room is made, in order: release the allocator
   cache; compact the least recently used idle hot slot when the hot count would exceed `max_hot` or when its net saving is
   needed (the compaction's own cost charged before its savings are counted; a slot whose saving does not cover its cost is
   not compacted); drop warm entries (`evicted`) in this order (C464, amending C462): (1) interval interior checkpoints
   (not at a request's prompt end), oldest first; (2) entries of the requesting chat that the current request supersedes,
   other than its restore source; (3) other chats by least-recent use — within a chat, older prompt-end interiors, then its
   parked entry, then its latest prompt-end interior (on a gated-delta model the rewind point of every tool-call turn and
   edit: its recurrent snapshot is not a duplicate of the hot slot, only its KV is). Within class (1) branch roots (a shared
   prefix two chats diverge from) go last; they never outrank any chat's latest prompt-end interior. **Chat lineage:** a
   request continues a chat only when it routes from that chat's hot slot, its parked entry or its latest prompt-end
   interior; a restore from any other interior starts a branch (an edit or a regenerate from an older prompt end is one; the
   old branch then ranks as another chat's, by least-recent use, never as superseded); a restore source is superseded once
   the request stores a newer prompt end of its chat. One ranking serves every drop path (pool and manager); else the next admissible
   candidate, else cold, else today's
   rejection. The need for room covers a new floor (expansion, cold start) and the working set of a request on an existing
   slot. Every allocation the serial path admits — a conversion, an interior-checkpoint capture, suffix prefill, MTP verify,
   canonical replay — is charged against the threshold before it is made; a release is credited only once it is reclaimable;
   actual headroom is re-read after each release. Accounting starts from synchronised MLX active + allocator-cache bytes
   (which already include weights and every resident buffer); the store's accounting projects changes and never adds the same
   bytes twice. **The threshold is held as the windows' total-resident bound (C462):** every charge counts the allocator-cache
   allowance in force (the cache limit during the request, which the cache may fill at any point of the window) as resident —
   the working-set reserve is that allowance, not slack for workspace — and the transient workspace of the step it admits — the suffix prefill per chunk at the
   request's context (activations, the growing floor, captures made inside the prefill while their sources live), MTP verify,
   capture and preservation copies — so that every window's active peak plus that allowance stays ≤ the threshold. A
   workspace estimate is an upper bound derived from the model and the step (never learned from the request it admits). The
   warm budget reserves no step workspace (C464): the workspace is charged when a step is admitted, dropping warm entries then.
   **Evaluation (C464):** the policy is judged on continuation reuse — agentic tool-call turns, canonical continuations, chats
   alternating — never tuned on fresh-prefill workloads. Interior checkpoints keep today's capture schedule and selection; their bytes that duplicate a hot slot's
   prefix are reported (scope 7), not removed (O3).
6. **Configuration.** The serial policy has exactly two knobs, on the worker (CLI flag + environment, as the fork's other
   serving flags) and as `mlx-serve` registry keys passed as flags only when set: `apc_max_hot` (int ≥ 1, default 2) and
   `apc_memory_limit_gb` (total resident threshold: active + allocator cache; default the device working-set recommendation
   today's headroom uses). On the serial path: the resident count cap (`_exact_cache_max`) does not bound the warm store, and
   the capture schedule keeps today's effective capture budget as an internal constant (decoupled from residency); the
   APC-resident byte cap (`memory_max_bytes`, default min(8 GiB, working set / 10)) and reserve are replaced by the
   threshold's derived budget. Every `APC_*` capacity input (`APC_CHECKPOINT_ENTRIES`, `APC_EXACT_CACHE_ENTRIES`,
   `APC_MEMORY_MAX_GB`, `APC_MEMORY_RESERVE_GB`, their runtime overrides) set by any source while the serial path is on
   refuses at load naming the input (a runtime override equal to its default counts as unset: under the pool it changes
   nothing); inputs that shape only the batched block pool are listed as such by the build and left alone. After load, a
   threshold below weights + one actual floor (the resolved layout and codec: packed overhead, recurrent state, allocation
   rounding) + the working-set reserve refuses with a named error. Malformed values refuse at load when the serial path is
   requested (other serving modes ignore the two knobs); the mlx-serve registry validates the two keys whenever they are set
   (a malformed registry key is a configuration error in every mode).
7. **Phase memory telemetry.** Each serial request is covered by contiguous windows from admission to retire —
   `admission`, then per conversion attempt `compact` / `restore`, then `prefill`, `decode`, `retire` — each an ordered
   attempt record: kind, start / end active and allocator-cache bytes (every stream the serial path uses synchronised at the
   edge), the absolute window peak, the largest released and the largest allocated layer bytes (conversions), and the outcome
   (`done` / `cancelled` / `failed` + reason), its wall time `elapsed_s` (monotonic, begin to close incl. the fence; L25)
   and its ordinal within the request; the request report carries the window count (C465).
   At request end: hot count and bytes, warm bytes (parked / interior), duplicate
   bytes, the threshold, and the reason codes of scope 4. Published in the per-request `/metrics` envelope (`apc_memory`) and
   one `SABLE_APC request=<id> memory …` stderr line. Every existing peak readout — the envelope's `peak_memory_gb`,
   `GenerationResult.peak_memory` and the streaming chunks' peak, on every route (serial, batched, legacy) — reads one process
   high-water accumulator that folds the raw MLX peak in before every reset, so each stays the process high-water since load,
   monotone, as today.
8. **Disk.** APC's disk cache refuses to start, with a named error, whenever the resolved KV scheme is turboquant or a TQ4
   attention mode or `tq4_exact_verify_below` is set (it can store bytes its namespace does not describe), and whenever the
   serial path is requested (any layout: the serial path cannot use disk, and a silent `bypass` would serve without it). A versioned disk descriptor is the disk stage's work (non-goal).

## Settled constraints

- The writing cache keeps the full floor; compaction only while idle; full floor restored before any write (AGENTS; operator).
- The policy surface is `max_hot` + one memory threshold, nothing more (C434, operator); warm budget derived, not hard-coded
  (C429, operator); defaults revisited in stage 3 (C430, operator).
- Prefix reuse shared across users; the cache key keeps an empty tenant-salt slot (C435, operator). Stage 1 keeps the serial
  path's single declared tenant.
- No sampling, thinking or certification change (designer, from C424).
- Fork work in `../mlx-vlm` / `../mlx-serve`, test-first; the stack's `src/*` move only by a submodule bump (AGENTS).
- Legacy stays the shipped default until stage 4; APC stays off in every shipped and bench configuration (AGENTS, umbrella).

## Assumptions (designer, unverified until the build cites them)

- A1. Copying each layer's used slice into a preallocated floor, evaluated per layer, produces the same bytes as today's
  one-graph clone (both copy the same slice; no arithmetic). Checked by scope 3's equality.
- A2. All serial-path GPU work runs on the one GPU thread, so a window peak is attributable to that window.
- A2a. `mx.reset_peak_memory` sets the counter to zero and the allocator raises it to the absolute active bytes on
  allocation (so a window's absolute peak is `max(peak, start, end)`); freed backing can stay in the allocator cache. **A
  build-time known-value test on the deployed MLX pin confirms this before any GPU criterion runs** (allocate a known amount,
  reset, allocate, free, read); if it fails, the readout is redefined before the run (operator sees it).
- A3. Continuing a chat from a restored floor and from the slot it was compacted from yields identical logits (same bytes,
  offset, capacity and the same following prefill partition).

## Supported conditions and data formats

This box (128 GB), V (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, its shipped registry entry: TQ4 KV, `m72_v1` with
`tq4_exact_verify_below: 65536`, MTP ON, `max_kv_cache_size` 262 144) the only resident model; serial text APC on
(`APC_ENABLED=1`, `MLX_VLM_SERIAL_TEXT_APC=1`, `APC_DEFAULT_TENANT` set, `APC_DISK_ENABLED=0`, exact mode), text-only
requests, one tenant; the threshold acts on the configured limit (a 45 GB limit on this box stands in for the 64 GB box,
whose own measurement is stage 3); 140 W AC, quiet box. Cache layouts in scope: native fp16 `PreallocKVCache`, TQ4
`TurboQuantKVCache`, DeltaNet `ArraysCache`, `CacheList` nesting — the layouts the serial path admits today.

**Threat model.** Single local operator; clients cooperative but buggy (edited histories, branches, cancels, disconnects,
retries). The failures that matter: (T1) a request served from another chat's or a wrong-boundary cache (a routing or key
error); (T2) a partially converted cache served or selected; (T3) a chat lost without a recorded reason or outside the
policy's order; (T4) the worker crossing the configured threshold or device memory (OOM, a transport error); (T5) a disk
entry read under different serving settings. Hostile tenants, timing channels and multi-user isolation are out (stage 5).

## Interfaces (success / failure traced)

- Worker: `--apc-max-hot N` / `MLX_VLM_APC_MAX_HOT`, `--apc-memory-limit-gb X` / `MLX_VLM_APC_MEMORY_LIMIT_GB` (spelling may
  follow the fork's convention; the registry keys are fixed: `apc_max_hot`, `apc_memory_limit_gb`). `/health`'s `apc` block
  carries both resolved values and the derived warm budget.
- Telemetry (scope 7): `/metrics` envelope `apc_memory = {windows: [{kind, start_active, start_cache, end_active, end_cache,
  peak, largest_released, largest_allocated, outcome, reason}], hot_count, hot_bytes, warm_parked_bytes, warm_interior_bytes,
  duplicate_bytes, limit_bytes, losses: [{chat_boundary, reason}]}` (bytes, ints); the stderr line carries the same.
- Success: `max_hot 2`, limit 45 GB; chat A (≈ 120K) then B (≈ 120K) then A turn 2 then B turn 2: no conversion window, both
  turn 2s `route=live` at their retained boundaries. With `max_hot 1`: B's admission compacts A (`compact` window within its
  bound), A turn 2 expands A's parked entry (`restore` within its bound) after compacting B; outputs equal to `max_hot 2`'s.
- Failure: an expansion raises at layer k (injected `MemoryError`): the chat is dropped `conversion_failed`, the request is
  served from the next admissible candidate or cold with correct output, nothing half-converted is reachable, other slots
  unchanged; a retry of that chat is served (cold or from an interior checkpoint). A cancel before the commit point: every
  slot and entry unchanged. A cancel during a conversion: the conversion finishes, then the request ends; the leased slot is
  parked intact. `apc_max_hot 0`, a non-integer, or `APC_CHECKPOINT_ENTRIES` set beside serial APC: refused at load naming
  the input. A threshold of 20 GB with V (weights alone ≈ 20 GB): refused after load.

## Acceptance criteria

1. **Hermetic (no GPU weights):** each scope item's success and failure path has a test; conversions tensor- and
   metadata-equal to today's clone functions for every in-scope layout (fp16, TQ4, `ArraysCache`, `CacheList`), at boundaries
   below, at and above `tq4_exact_verify_below`, including a slot whose sampled count exceeds its consumed count (the parked
   entry's tokens and KV offset agree on the consumed boundary); per-layer ownership at every handoff (a byte-accounting fake
   allocator: after layer i commits, its old backing is unreferenced) with a negative control that stages the whole compact
   cache before growing the floor and fails it; the routing order on competing hits both ways and on ties (hot vs longer
   warm, hot vs hot, an unrelated chat sharing a prefix with two hot chats); scope 2's compaction before an in-place rewind;
   an interior-checkpoint expansion leaves the checkpoint warm, and an edit below the retained boundary after it still reuses
   it; the admission order and threshold on scripted schedules (warm store beyond today's count of 2 under a permissive
   threshold; warm bytes beyond the old 8 GiB cap; compaction before a drop; a working-set need on a live slot); T1 — a slot
   or entry whose tokens differ from the request below the claimed boundary is never selected; T2 / T3 — injected failures at
   every layer index, cancels on both sides of the commit point and of the first write, and every reason code; telemetry
   windows contiguous and complete, and the process high-water monotone across a large non-serial allocation, a smaller
   serial request and a following non-serial response (a peak in no window still counted); scope 6 refusals for every input
   from every source and the after-load feasibility refusal; scope 8 refusals; A2a's known-value test.
2. **Transient bound (in-process, real V weights, GPU; fixtures and margin frozen before any run):** with `M = 64 MiB`, for
   V (TQ4) and a native-fp16 layout of the same model at boundaries ≈ 32K, 128K and 255K tokens:
   - expansion of a parked entry: window peak ≤ end active + largest released layer + `M`, and
     `end_active − start_active ≤ Σ(floor_i − compact_i) + M`;
   - compaction: window peak ≤ start active + largest allocated layer + `M`, and
     `start_active − end_active ≥ Σ(floor_i − compact_i) − M`;
   - a conversion that keeps its source (an interior-checkpoint expansion; scope 2's compaction before an in-place use):
     window peak ≤ end active + largest allocated layer + `M`, and `end_active − start_active` ≤ the destination's bytes + `M`;
   - after the window and `mx.clear_cache()`, active falls by at most `M` (no leaked source);
   - each kind is exercised through the pool's served conversion path (the code a request runs), not only a helper.
   **Known positive:** today's whole-cache clone on the same materialised checkpoint and floor, other residency unchanged,
   the source retained through clone and evaluation as today and then unlinked inside the window, measured by the same
   readout, exceeds the expansion peak bound by more than half the summed source layers. If it does not, the instrument is
   void: the run stops and the instrument is fixed before the candidate is judged (never a neutral outcome).
3. **Served transparency and identity (through `mlx-serve` as it ships; stack commits in their own worktrees; the runner
   sets `APC_DISK_ENABLED=0` explicitly and records the environment):** one frozen multi-chat schedule, deployed sampling with
   recorded seeds: two chats alternating; three chats under a limit that forces conversions and a warm drop; an edited
   history; a branch returning to a shared boundary; an unrelated chat sharing a prefix; a tool-result turn; a cancel
   mid-stream; a turn crossing `tq4_exact_verify_below`.
   - (a) **Transparency, strict:** NEW at `max_hot 1` and `max_hot 2` (limit 45 GB) against NEW at `max_hot 4` with an ample
     limit (no conversions): token ids identical per request, wherever both sides serve the request from the same boundary.
   - (b) **Same-checkpoint, strict:** OLD's and NEW's restore of one materialised checkpoint: equal used KV bytes, recurrent
     state, metadata and floor, and equal continuation token ids with MTP ON.
   - (c) **NEW vs OLD:** token ids identical on every request whose route, restored boundary and prefill partition are equal
     on both arms (the schedule contains at least 8 such requests); every request's route, boundary and `cached_tokens` as the
     schedule's per-arm expectation derived from each arm's policy (`bypass` anywhere voids the run); NEW's `cached_tokens` ≥
     OLD's wherever OLD's boundary is still admissible on NEW, and each expected miss names its victim and reason; requests
     with different boundaries are reported, not compared for identity.
   A within-arm repeat control on each arm. A difference in (a), (b) or (c) is a FAIL of the candidate, not a tolerance.
4. **Threshold (gated) and capacity (recorded):** S35-P2's two-chat capacity phase (two ≈ 255K chats, turn 2 each) on NEW at
   `max_hot` 2 and 1 with the 45 GB limit, and a three-chat run at `max_hot` 2. **Gated:** every window's peak plus allocator
   cache stays ≤ the limit — read as a total-resident upper bound (active peak plus an upper bound of the allocator cache in the
   same window), never as edge samples alone — no OOM, no transport error. A crossing is a defect of the candidate's charging
   (incl. prefill / verify workspace), fixed before acceptance. **Recorded (C424):** per-window peaks, hot / warm / duplicate bytes,
   switch cost, reuse ≥ 99 % or the attempt `inconclusive` with its reason. These numbers fill the README's per-scenario
   section draft (C434) and feed stage 3.

## Regression set

Fork `mlx-vlm`: `test_apc.py`, `test_apc_exact_mode.py`, `test_apc_settings.py`, `test_apc_all_models.py`,
`test_native_apc_allocation_first.py`, `test_native_retention_capacity.py`, `test_serial_cold_capacity_recovery.py`,
`test_serial_packed_restore_floor.py`, `test_serial_packed_restore_rounding.py`, `test_session_cache.py`,
`test_prompt_cache_lifetime.py`, `test_prompt_end_retention.py`, `test_prealloc_retire_trim.py`, `test_kv_prealloc.py`,
`test_snapshot.py`, `test_mtp_session_cancel.py`, `test_tq4_m72_memory.py`, `test_cli_memory_limits.py`, the W4 tests
(`test_w4_impl_*`, `w4_frozen*`); the fork's `dev/ci.py` gate before its commit. `mlx-serve`: its config / process-manager
tests. Stack: the packages reading `peak_memory` / `timings` (capacity ladder, carry-over, provenance) run at the submodule
bump with the stack gate.

## Non-goals

Legacy parity (stage 2: vision salt on the serial path, the parity suite against the legacy cache, chat-id hints); changing
which interior checkpoints are captured; disk-backed APC and its descriptor; multi-user (stage 5); the daily-driver switch,
bench routers, harness readers and provenance fields for the two knobs (stages 3–4: any fingerprinted row on APC needs them
first); the 64 GB box and the defaults' revision (stage 3); the drafter (reset per request, unchanged).

## Open questions (designer's recommendation each)

- O1. Stage boundary: the umbrella puts memory-budget retention in stage 2; this spec brings the hot set, the threshold and the
  warm LRU into stage 1, because lazy compaction is defined by them (C429 / C430) and with one slot it reduces to "compact on
  every switch". Rec: bring them in (lead call). Counterpoint: a larger stage-1 candidate and review.
- O2. `APC_*` capacity inputs on the serial path: refused (scope 6). Rec: refuse. Counterpoint: a bench recipe that sets
  `APC_CHECKPOINT_ENTRIES` breaks; none ships APC today.
- O3. Interior checkpoints' duplicate bytes (the guarded prompt-end capture copies nearly a hot chat's whole prompt): reported,
  not removed. Rec: report; stage 3 decides with the numbers (a lazy prompt-end capture from the snapshot ring is the likely
  remedy). Counterpoint: at 255K a hot chat costs its floor plus ≈ its prompt again until then.
- O4. Threshold default when unset: the device working-set recommendation; stage-1 runs set 45 GB explicitly. Rec: keep.
  Counterpoint: a 45 GB default matches the 64 GB target; C430 leaves defaults to stage 3.

## Step-back (research, GPT-6.2 Sol High, cold on the request and code; designer's dispositions)

Adopted: ownership as the crux; end-state-relative bounds and the known-positive construction; allocator-cache accounting and
fenced window edges; admission that charges compaction before its savings; the same-checkpoint check and per-request route
checks; the explicit disk-off arm environment. Adapted in v0.3: the part-way conversion rule (research: keep at a valid
boundary and resume) became "conversions finish under cancel; a raising conversion drops the chat, recorded" — simpler, and a
raising conversion is a rare pressure fault; the versioned disk descriptor became a disk refusal (disk is a non-goal).
Candidates with less complexity, each declined: (a) relax the one-layer bound (clone-then-publish, the full overlap admitted):
simpler failure handling, but less warm capacity and more rejections near the limit, and the operator asked for incremental
restore (C423, C424); (b) `max_hot = 1` only: keeps the ownership problem and makes the common two-chat case pay a conversion
per switch (C430 sets default 2). None found that meets the need with less.

## Review dispositions (round 1 of 3; S = Sol, G = GLM, N = Sonnet)

| # | finding (raised by) | disposition |
|---|---|---|
| 1 | cancel-before-first-write contradicts conversions that precede the first write (S1, N4, G6) | adopted: commit point and first write defined; conversions finish under cancel; a raising conversion drops the chat recorded (scope 4) |
| 2 | hot-first routing replays more than OLD; tie rules undefined across slots (S2, N6, G7) | adopted: one total order, hot wins ties only (scope 1); G7's concrete slot-pool interface declined (mechanism left free; probing non-destructive stated) |
| 3 | an unrelated or edited request rewinds a hot slot in place and loses its tail silently (N6) | adopted: compaction before an in-place use below the retained boundary, else `rewound` recorded (scope 2) |
| 4 | moving every warm entry on expansion removes interior checkpoints (S3, N2 ii) | adopted: parked entries move, interior checkpoints copy and stay (scope 3) |
| 5 | goal "held once" unreachable while interior checkpoints duplicate the prompt (N2 i) | adopted: goal reworded to the slot's own warm copy; duplicates reported (O3, with the numbers' counterpoint) |
| 6 | admitted allocations not all charged; no gate on the threshold (S4, G3, G SR1) | adopted: every serial allocation charged; threshold gated in criterion 4 (the bound, not the capacity numbers, C424 stands) |
| 7 | end-relative restore bound passes a leaked source or a stage-all-first copy (N3, S5) | adopted: steady-state delta and post-window drop checks (criterion 2); per-layer ownership test + stage-all negative control (criterion 1) |
| 8 | hidden count cap and APC byte cap survive with the knobs unset (G1, G2, S6, N9) | adopted: residency count cap removed on the serial path, capture budget decoupled; byte cap replaced by the derived budget; every capacity input refused from any source; after-load feasibility (scope 6) |
| 9 | resetting the process-wide peak breaks `peak_memory_gb` and other readers; windows do not tile (G4, S7, N5) | adopted: one high-water accumulator for every readout on every route; contiguous windows incl. admission and retire (scope 7) |
| 10 | reset-peak semantics unverified (G5) | adopted: build-time known-value test (A2a) |
| 11 | telemetry schema too thin; which stream (N8, S7) | adopted: ordered attempt records with all fields; every stream the serial path uses synchronised |
| 12 | identity across arms with different restored boundary or prefill partition is not guaranteed (N1) | adopted: criterion 3 split into transparency (strict), same-checkpoint (strict) and NEW-vs-OLD identity only where route, boundary and partition are equal |
| 13 | `cached_tokens` NEW ≥ OLD fails a correct eviction (S10) | adopted: per-arm expectations from each arm's policy; expected misses name victim and reason |
| 14 | admission drops warm before lossless compaction; live-route working set cannot trigger compaction (N7) | adopted: compaction (net-saving) before drops; working-set need included (scope 5) |
| 15 | cold-started slot has no retire store; boundary for compaction (G8) | adopted: retained boundary defined as the consumed count; sampled > consumed test; the v0.2 description of today's retire store corrected (it is conditional) |
| 16 | disk descriptor incomplete / truncated / over-inclusive (S8, S9, G9, N10) | adapted: disk refuses on turboquant / TQ4-attention settings (scope 8); the descriptor is the disk stage's (non-goal) — removes the mechanism instead of guarding it |
| 17 | a void known positive must not pass as INCONCLUSIVE (G10) | adopted: void instrument stops the run (criterion 2) |
| 18 | reason code for a chat lost by abnormal exit (N, scope request) | adopted as part of T3 (scope 4 reason codes), not a scope widening |

## Residuals (accepted at the review cap, L21; stage 2's entry list unless the GPU runs reach them first)

(R7, fix round 6, L36) A model that rewinds a hot slot in place lets an unrelated chat sharing ≥ 1 024 prompt tokens
route through another chat's hot slot and continue its lineage (that chat's prompt end then ranks as superseded); on a
gated-delta model it needs a ring snapshot at the shared cut. Lineage is inferred from routing, not from a chat id — stage 2's
chat-id hints make it exact.

Confirmed in round 3, outside output and residency on the served path, each to be fixed with a failing test first in stage 2
(its cancel / unload / clear parity work): (R1) unload whose 10 s join times out clears the warm store on the HTTP thread
without `reset` losses — the worker must own pool teardown (both reviewers); (R2) the request's cancel check is cleared when
routing returns, so a cancel during decode admission does not stop the next compaction or drop; (R3) an optional capture or a
preservation copy larger than the whole warm budget drains warm entries before it is skipped (pre-check feasibility); a swap's
warm credit can leave the store above its budget after a cancel; (R4) a compaction during decode admission reopens
`admission`, so verification runs under the wrong window label; a setup failure after `begin_request` publishes no
`apc_memory` report; (R5) a failed fence still reports a numeric resident bound and can mark the window `done`. (R6) during every serial request the pool lowers MLX's allocator-cache limit to the 1 GiB working-set reserve (fix round 2,
to keep the resident bound valid) and restores it after: a possible prefill / decode speed cost on the APC path, unmeasured in
stage 1 beyond the descriptive rates of the measurement instruments; stage 3 measures it under the latency rules before a slower
APC path is read as a caching problem (alternative if it costs: bound the cache by sampling instead of lowering the limit). Decided by the
GPU instruments (criteria 2 / 4), a crossing or a void calibration being a defect: (G1) prefill / verify workspace charging
(Sol 4) — decided by I3 (FAIL, C462; scope 5 v0.3.5); (G2) the resident upper bound on the deployed MLX (Sol 6). Declined: a cancelled unwritten request refreshing its
chat's recency; a failed restore falling to cold rather than to a newly parked shorter hit (correct output, a rare fault);
the terminal peak sampled before retire (still monotone); N2 of the decode-charge refusal; image / diffusion peak readers;
`clear()` with a lease out (unreachable served).
