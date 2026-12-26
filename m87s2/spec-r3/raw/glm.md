I've read the v0.3 spec, v0.2, both rounds' raw findings, stage 1, the rulings, and traced the code paths (`generation.py`, `dispatch.py`, `apc_serial.py`, `apc.py`, `common.py`, `session_manager.py`, `snapshot.py`, `cli.py`). Here is my verification.

## Round 2 findings: disposition in v0.3

### Reviewer S

| finding | resolved? | why |
|---|---|---|
| S1 — memory gate starts after a real allocation; waiting blocks the thread | **resolved** | scope 7: "admitted on the GPU thread before its first model work"; covers "a chat request the pool cannot take" (serial bypass); "waiting never blocks the thread that would free the memory." Acceptance 1 adds "a serial request that waits for a running batch does get its turn." |
| S2 — correct suffix positions do not prove the cached prefix is correct | **resolved** | scope 5: identity is "everything the model read to compute the rows below it is equal: the media wholly before it, in order, with their sizes, masks, video timing and the positions they gave." Acceptance 1 adds "change only the timing or a size." |
| S3 — "proven" needs a token history | **resolved** | scope 1 "What a turn leaves" names every end-of-turn case and the boundary it leaves; scope 5 requires positions equal a cold run's, else cold. |
| S4 — legacy can restore boundaries the new candidate set excludes | **resolved** | scope 1: "every boundary the legacy cache would keep for this chat at its default size"; "Layouts without recurrent state can be cut at any boundary"; "a record made from another's prefix takes the points at or below the cut with it." Acceptance 1 adds "an edit between points on a layout without recurrent state." |
| S5 — content source, record owner, recency conflated | **resolved** | scope 6: "The longest match by content is chosen first, over all records, whatever their ids"; "a longer match in another chat's record is copied, never cut." Scope 2: "its old one is superseded at the moment the new one is stored, not before: a request that fails leaves the old record in place." |
| S6 — whole-record LRU loses C464 protection | **resolved** | scope 4 states the tradeoff explicitly ("What this gives up against C464"). Count-driven (compact) and memory-driven (a–d) paths are separated. Acceptance 3 gates the victim and its next return under pressure. |
| S7 — 0.15 GB estimate not a reconstruction bound; fallback can't pass | **resolved** | A1 now covers "everything a continuation can observe: the used KV rows (as stored), recurrent and convolution state, padding and lengths of nested caches"; "there is no fallback with a second KV copy"; "the stage stops." |
| S8 — gates can pass a wrong build | **resolved** | Acceptance 2: "a control that never went through the changed code: state captured at the same boundary in the same run." Acceptance 3: "the pool's distinct KV backings, retained views included, are as many as its records." |
| S9 — qualify the baseline | **resolved** | Goal: "After stage 1 the serial policy (APC's chat route, off by default) still falls short in four ways." |

### Reviewer G

| finding | resolved? | why |
|---|---|---|
| G F1 — paused continuations not in drop order; budget not reconciled | **resolved** | scope 7: "it counts as resident, the pool never drops it, and resuming it is admitted like new work." Not the resolution the finding proposed (separate budget kept, not in scope 4 (d)), but "counts as resident" plus stage 1's "Accounting starts from synchronised MLX active + allocator-cache bytes" means the admission check sees paused-continuation bytes, so the total is bounded by `apc_memory_limit_gb`. The separate `MLX_VLM_CONTINUATION_CACHE_BYTES` cap only evicts oldest paused state sooner. |
| G F2 — rewind-point cap contradicts "internal constant" | **resolved** | scope 1: "a fixed total"; "at its default size." `DEFAULT_RING_SIZE = 3` (`snapshot.py:33`), CLI default 3 (`cli.py:718`). Constraints: "internal constant, not a setting." |
| G F3 — "engine's KV floor per row" ambiguous for merged cache | **resolved** | scope 7: "KV as the engine allocates it" (not "per row"). |
| G F4 — allocator-cache limit lowered for batch? | **resolved** | scope 7: "the same allocator-cache allowance as a serial request" (i.e. lowered to the working-set reserve per stage 1). |
| G F5 — charge timing; queued processor output uncounted | **resolved** | scope 7: "admitted on the GPU thread before its first model work"; "Processor output of queued requests … is resident when a charge is taken. It is not charged ahead; criterion 3 measures it." The admission check reads actual resident (stage 1 scope 5), so processor output is counted in the resident reading at admission; "not charged ahead" means it is not in the delta charge. Criterion 3 additionally measures the total. |

### Round 2 scope requests

| SR | resolved? | why |
|---|---|---|
| SR1 — paused continuation as only holder in criterion 1 | **resolved** | Acceptance 1: "with paused state as the only holder among the cases." |
| SR2 — measure continuation cache + pool + batch ≤ limit in criterion 3 | **resolved** | scope 7 "counts as resident"; acceptance 3 "A batch request beside a full pool stays within it too, from its charge to its end." |

## New findings

I checked for new contradictions, impossible requirements, and paths to wrong output, lost chats, or limit excess introduced by the v0.3 changes. In particular:

- **Scope 4 vs scope 7 on paused continuations.** Scope 4 (d) drops "whole records, chats and roots alike"; scope 7 says "the pool never drops [a paused continuation]." No contradiction: paused continuations are excluded from scope 4's order by design, and the admission check (reading actual resident) prevents T4. If paused state is the only holder, the newcomer is refused (acceptance 1 tests this).
- **Scope 2 "old branch as compact copy" vs scope 4.** The old branch is admitted only if it fits without dropping another chat; once admitted it is a normal record ranked by LRU. No contradiction.
- **Scope 3 (root survival) vs scope 4 (d).** Scope 3 leaves a root behind "if it fits without dropping another chat"; scope 4 (d) can later drop the root LRU. Consistent.
- **Scope 8 and `_canonical_replay_write_limit` returning `None` for nested layouts** (`dispatch.py:2665` — `type(layer) is not cache.ArraysCache` returns `None` for `CacheList`). Scope 8 requires "checks its write limit before it makes room." The spec doesn't spell out what happens when the limit can't be established, but A1 covers nested layouts, the build must handle them, and "what remains of the turn follows scope 1" implies the replay is skipped when it can't be checked. This is a mechanism the build settles without a visible effect on output, chat loss, or the limit.
- **"One id for two chats" (scope 6).** The chosen record (same id) is treated as the request's own and cut; the victim's loss is recorded `rewound`; the request's output is correct (content match). Legacy does the same. No T1, no T3.
- **Processor output of queued requests (scope 7).** "Some MB each," not charged ahead but counted in actual resident at admission. The only un-gated window is processor output creation on caller threads before the GPU-thread admission check; the spec acknowledges this and bounds it ("some MB each") with criterion 3 as the measurement. No path to T4 at realistic scale.
- **A1 fallback removed.** "There is no fallback with a second KV copy … the stage stops." Sound: the spec doesn't require the impossible.

NOTHING OF SUBSTANCE
