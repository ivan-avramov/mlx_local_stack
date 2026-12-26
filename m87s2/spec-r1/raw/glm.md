I've read the spec, the supporting rulings, stage 1, and traced the relevant code paths. Here are my findings.

---

## Findings

### F1 — Scope 5 media identity is self-contradictory on whether the suffix may contain media

**Location:** `SPEC-stage2.md` scope 5, bullets 2 and 4 (lines 54–57).
**Severity:** blocker.
**Evidence:** confirmed against `mlx_vlm/generate/dispatch.py` and `mlx_vlm/apc.py`.

Scope 5 bullet 2 says: *"A prefix before the first media item matches whatever media follows."* That semantics requires restoring a media‑free prefix while re‑prefilling a suffix that **contains** media.

Scope 5 bullet 4 says: *"The part that is read must hold no media, as today; a turn that adds an image is read from the start."* Today's behavior is the opposite of bullet 2: `media_safe_prefix_min` (`mlx_vlm/apc.py:601`) returns the **end of the last media span**, and `_apc_suffix_is_text_only` (`mlx_vlm/generate/dispatch.py:1485`) admits only prefixes that include all media, so the **suffix** is text‑only. "As today" therefore means the suffix must hold no media — directly contradicting bullet 2.

**Problem.** Two implementers will build opposite things. One restores media‑free prefixes and re‑prefills media‑bearing suffixes (bullet 2); the other keeps today's "prefix includes all media, suffix text‑only" (bullet 4). The first can serve a request from a prefix that does not include the image features, and if media‑feature slicing is not model‑aware (the existing comment at `apc.py:607` says it is not), the restored prefix is inconsistent with the re‑embedded media → **T1 (served from another image's state)**. The second never reuses across a turn that adds an image and never shares a media‑free root with a media‑bearing chat, contradicting bullet 2 and scope 3.

**Failure scenario.** Chat A (text system prompt + image + "describe"). Chat B (same system prompt, text only). Implementer‑1 restores B from A's system‑prompt prefix; the suffix is text‑only, fine. Then chat A turn 2 adds a second image: implementer‑1 restores A's system‑prompt prefix (media‑free) and re‑prefills image1+text+image2; if the image‑feature tensor for image1 is not sliced to the restored boundary, the model sees image1's features shifted → wrong output. Implementer‑2 refuses the restore (suffix has media) → A turn 2 re‑prefills everything → no reuse, contradicting the Goal's "images are reused by content."

**Proposed change.** Pick one semantics and state it as a rule, not a pair of sentences. Given `media_safe_prefix_min` and the "Not in this stage" exclusion of "reuse across a turn that adds an image," the sound choice is: *the restored prefix must include every media placeholder in the request (suffix text‑only), as today; the media content hash is part of the cache key only for prefixes that include at least one media item.* Then delete bullet 2's "A prefix before the first media item matches whatever media follows" or restrict it to root‑key computation (see F2).

---

### F2 — "A prefix before the first media item matches whatever media follows" requires a prefix‑dependent cache key the spec never describes and the current code cannot do

**Location:** `SPEC-stage2.md` scope 5 bullet 2 (line 55); scope 3 (lines 38–43).
**Severity:** major.
**Evidence:** confirmed. `mlx_vlm/generate/dispatch.py:1517–1540` computes one request‑wide `apc_extra_hash` that folds the media hash for the whole request; `mlx_vlm/apc.py` exact‑cache lookup compares `entry.extra_hash == extra_hash` (e.g. `apc.py:3668`, `apc_serial.py` candidate filtering). There is no per‑prefix media hash.

**Problem.** The requirement "a prefix before the first media item matches whatever media follows" means: the cache key for a prefix of length L must not include media that sits after L. The current APC key is a single hash for the whole request, so two requests with different media never share any prefix, even a media‑free one. Scope 3's "A new chat with a known system prompt must not start cold because an old chat was dropped" relies on this sharing for the root case. The spec never describes the prefix‑dependent key structure, and acceptance criterion 2's "two chats with one system prompt" does not distinguish text‑only vs media‑bearing sharers, so the gap is not caught.

**Failure scenario.** Chat A (system prompt S + image). Chat B (system prompt S, text only), arrives after A was dropped. Scope 3 says B must not start cold. With a request‑wide key, B's key (no media) ≠ A's root key (media hash), so B starts cold. Scope 3's goal is unmet. Two implementers: one builds a prefix‑dependent key (media hash folded only for prefixes that include media), the other keeps the request‑wide key and fails scope 3 silently.

**Proposed change.** Add to scope 5: *the cache key for a prefix of length L folds the media hash only over media whose placeholder tokens fall at positions < L; a media‑free prefix has no media hash.* State that the exact‑cache and root lookups compute this per candidate boundary, not once per request.

---

### F3 — "Every payload the processor returns counts, under any argument name" does not separate media from structural inputs

**Location:** `SPEC-stage2.md` scope 5 bullet 2 (line 55).
**Severity:** major.
**Evidence:** confirmed. `mlx_vlm/generate/dispatch.py:835–856` (`_session_media_key`) filters by name `kinds = ("image","audio","video","pixel","input_features","input_values")` and excludes `*_sizes` / `cached_*`; `dispatch.py:1517–1540` (`apc_extra_hash`) separately folds `position_ids`, `rope_deltas`, `serial_cache_layout` as structural. `audio_input_ids` (an int32 array, `mlx_vlm/models/inkling/processing_inkling.py:280`) is caught by the session key's name filter but missed by the APC key, confirming the spec's claim.

**Problem.** "Under any argument name" forbids a name filter, but the processor returns arrays that are not media: `position_ids`, `rope_deltas`, `attention_mask`, `audio_input_ids_mask`, `inputs_embeds`. An implementer who hashes every array breaks reuse (position_ids change every turn → no prefix ever matches); an implementer who keeps today's name filter misses the next Inkling‑style payload. The spec gives no rule to distinguish a media payload from a structural one, so two implementers decide differently with a visible effect on both correctness (T1, if a media payload is missed) and reuse (T5, if a structural payload is over‑counted).

**Failure scenario.** Implementer‑A hashes every array → two turns of the same chat never share a prefix (position_ids differ) → APC reuse 0 < legacy → criterion 2 "APC `cached_tokens` ≥ legacy's on every request" FAILs. Implementer‑B keeps the name filter → Inkling audio swap (equal‑size `audio_input_ids`) is confused → T1.

**Proposed change.** Replace "under any argument name" with a positive rule: *every array payload the processor returns counts as media identity except a named exclusion set (position_ids, rope_deltas, attention_mask, and the `*_sizes` / `cached_*` inputs already excluded today); the exclusion set is listed in the spec.* Add an acceptance criterion that swaps an Inkling audio payload of equal shape, not just an image.

---

### F4 — Restoring at a rewind point of a *parked* record needs a conversion stage 1 does not have, and the spec describes it only in an open question

**Location:** `SPEC-stage2.md` scope 1–2 (lines 30–37); Q1 counterpoint (line 111).
**Severity:** major.
**Evidence:** confirmed. Stage 1 scope 3 defines two conversions: `compact_layers` (slot→parked, `mlx_vlm/apc_serial.py:638`) and `expand_layers` (parked/interior→slot, `apc_serial.py:618`), both operating at the entry's own boundary. `expand_layers` calls `_clone_prompt_cache_for_apc(..., min_capacity_tokens=cap)` of the entry (stage 1 scope 3); there is no "expand to a boundary shorter than the entry's stored boundary." Scope 2 says a request may start "from any of [the record's] rewind points" and that for another chat "the prefix is copied and the source stays as it was" — i.e. copy a compact KV cut to R < B plus the rewind point's recurrent state. That is a third conversion.

**Problem.** The conversion's semantics, transient bound, and failure handling are unspecified. Two implementers may build (a) expand‑to‑B‑then‑trim‑to‑R (two conversions, peak ≈ floor + one layer, but wastes a full floor transiently) or (b) expand‑only‑to‑R (one conversion, lower peak, but requires cutting packed TQ4 rows mid‑pack — which is exactly A1). Stage 1's transient bound (criterion 2) is defined for expand and compact, not for "expand‑to‑shorter." A half‑converted cut cache is a T2 threat the spec's scope 4 (commit/cancel/failure) does not cover for this conversion.

**Failure scenario.** Chat A parked at 255K. Chat B branches at rewind point R=120K. Implementer‑a expands A to a 255K floor then trims to 120K: peak = 5.3 GB floor + 5.2 GB source + one layer ≈ 10.5 GB, which under a 45 GB limit with two other chats resident may cross the threshold (T4) or, if it raises mid‑trim, leaves a 255K floor trimmed to 120K — a valid cache, but the spec's "half‑converted cache never reachable" rule (stage 1 scope 4) was not written for a trim‑after‑expand and may not drop it correctly.

**Proposed change.** Add a scope item: *Restoring at a rewind point R of a parked record at B is a conversion that builds a floor at R by copying each layer's used slice [0, R) from the compact entry (A1) and attaching the rewind point's recurrent state; it is charged and fenced like a compact conversion, and a raise drops the destination with `conversion_failed`.* State its transient bound in criterion 4.

---

### F5 — A2 and acceptance criterion 1 conflict on partition‑dependence of recurrent state

**Location:** `SPEC-stage2.md` A2 (line 72) and acceptance criterion 1 (line 82).
**Severity:** major.
**Evidence:** confirmed against stage 1 A3 (`stage1.md:165`) which requires "the same following prefill partition" for identity.

A2 says: *"The recurrent state at a boundary depends only on the tokens before it **and on the prefill partition**."* Acceptance criterion 1 says: *"restoring at every kind of rewind point equals a store made at that boundary, tensor for tensor."*

**Problem.** If the recurrent state depends on the prefill partition, then a rewind point captured during a prefill with partition P1 is not tensor‑equal to a store made at that boundary with partition P2. Criterion 1's "tensor for tensor" only holds when the partitions match. An implementer who reads A2 as "partition matters" will gate rewind‑point restore on matching the original partition (which the request's suffix length may not give); an implementer who reads criterion 1 as "tensor‑equal regardless" will skip the partition check and serve a request from a state that A2 says is wrong → T1.

**Failure scenario.** Chat A turn 1 prefilled in 4 K‑token chunks; rewind point captured at 4 096. Turn 2's suffix is 1 000 tokens; the prefill partition for [0, 4096) would now be one 4 096 chunk (same) — fine. Turn 3 branches at the 4 096 rewind point but with a 8 000‑token suffix; the chunk grid for [0, 4096) is still one chunk — fine. But on a model whose `prefill_step_size` differs per request (e.g. a long‑context mode), the partition for [0, 4096) changes; A2 says the captured state is wrong for the new partition; criterion 1 says it's tensor‑equal. If the implementer trusts criterion 1, turn 3's recurrent state is off by low‑bit drift, logits drift, and over a 2 K‑token generation the output diverges → T1, silent.

**Proposed change.** Either drop "and on the prefill partition" from A2 (state that recurrent state is a function of tokens only, and prove it with a same‑tokens‑different‑chunk‑size test in criterion 1), or qualify criterion 1: *"equals a store made at that boundary **with the same prefill partition**, tensor for tensor; a different partition is reported, not compared."*

---

### F6 — Scope 3's "a new chat must not start cold" is unachievable under scope 4's drop order for roots under pressure

**Location:** `SPEC-stage2.md` scope 3 (lines 38–43) and scope 4 (lines 44–48).
**Severity:** major.
**Evidence:** confirmed by reading; no code yet.

Scope 3: *"Dropping the last record that holds a root leaves the root behind as its own compact entry, **if it fits without dropping another chat's record**. A new chat with a known system prompt must not start cold because an old chat was dropped."* Scope 4: *"The chat is the unit: roots unused for longest, then other chats by least-recent use."*

**Problem.** The root is left behind only if it fits. The moment it is "unused" (its owner dropped), scope 4 ranks it first to drop. So under any sustained pressure (the 45 GB / three‑255K‑chat regime the acceptance criteria exercise), a root survives only until the next admission, then is dropped. "Must not start cold" is therefore conditional on no pressure between the old chat's drop and the new chat's arrival — a condition the spec does not state. The operator asked to judge what scope 4's order loses; this is what it loses: roots, which C464/​L45 explicitly protected ("a branch root never outranks a chat's latest prompt end"), now rank below every chat.

**Failure scenario.** Three 255K chats cycle (criterion 3). A fourth chat arrives with the same system prompt. The root was left behind when chat D's predecessor was dropped, but the next admission (one of the cycling three) dropped the root first (scope 4: "roots unused for longest"). Chat D starts cold. Scope 3's "must not start cold" is violated. Legacy, being per‑chat, also starts D cold — so this is not a T5 regression, but the spec states the root survival as a requirement and it is not deliverable under the drop order it also specifies.

**Proposed change.** Either (a) state the condition: *"a root survives until the next pressure event; under sustained pressure it is dropped first, and a new chat then starts cold — same as legacy"*, or (b) if root survival is intended to hold under pressure, amend scope 4 to rank a root in active use (a chat arrived within the last N seconds looking for it) above other chats' rewind points, not below them.

---

### F7 — Scope 7 unifies the limit over the batch route but does not reconcile the serial pool's room‑maker with the APC block pool's `_make_room`

**Location:** `SPEC-stage2.md` scope 7 (line 56).
**Severity:** major.
**Evidence:** confirmed. The batch route today calls `apc_manager._make_room` (`mlx_vlm/server/generation.py:4019`, `3550`) which evicts **block‑pool** entries; the serial pool's `ensure_room` (`apc_serial.py:2024`) compacts hot slots and drops **serial** warm entries. Scope 7 says "the pool makes room for it (hot chats are compacted, then dropped, in scope 4's order)" — i.e. the serial pool. The two room‑makers are separate and the spec does not say which runs, in what order, or whether the block pool is drained at all.

**Problem.** "The limit covers every request of the worker" means one budget for weights + serial pool (hot floors, parked entries, rewind points) + block pool + batch KV + drafter. Scope 7 names only the serial pool as the room‑maker for batch allocations. If the block pool is not drained, a batch request can fill the block pool while the serial pool compacts hot chats to make room — the limit is respected on the serial side but crossed on the block side (T4). If both are drained, the drop order between a hot chat (scope 4: "other chats by LRU") and a block‑pool entry (today: LRU on blocks) is unspecified — two implementers pick different victims.

**Failure scenario.** Batch request arrives; serial pool has 2 hot chats (10.6 GB) and the block pool has 8 GB. Limit 45 GB, weights 20 GB, working set 2 GB, batch needs 6 GB → 4 GB must go. Implementer‑A calls `serial_pool.ensure_room` only → compacts one hot chat (saves 0.1 GB, the compact‑vs‑floor delta) then drops the other → still short → raises `APCColdCapacityError` (the spec says "it is not refused," so this is a spec violation). Implementer‑B calls both → drops block entries first → batch fits, but a returning serial chat now misses its block prefix → T5.

**Proposed change.** Add to scope 7: *the room‑making order for a batch allocation is: release the allocator cache; evict block‑pool entries (LRU) until the block pool is at its derived floor; then compact/drop serial hot chats and warm entries per scope 4. State which of the block pool and the serial warm store is charged first against the single threshold, and that a batch request that still does not fit waits (not refuses).*

---

### F8 — "A chat has at most four [rewind points]" leaves the within‑chat rewind‑point order unspecified beyond two kinds

**Location:** `SPEC-stage2.md` scope 1 (line 32) and scope 4 (line 47).
**Severity:** minor.
**Evidence:** confirmed by reading.

Scope 1 keeps four capture kinds (guarded prompt end, observed divergence, interval, before‑user anchor) and caps total rewind points at four. Scope 1 says "the latest prompt end and a root in use are dropped last." Scope 4 says "rewind points of a chat go before the chat." Among the remaining kinds (interval, observed divergence, before‑user anchor) and among multiple interval boundaries, the drop order is unspecified. Stage 1's C464 order (which this replaces) had a detailed within‑chat order; scope 4 drops it without a replacement for rewind points.

**Problem.** Two implementers keep different interval boundaries when more than four candidates exist. Keeping the boundary closest to the next likely edit saves a re‑prefill; keeping the oldest does not. This affects reuse (T5) but not correctness.

**Failure scenario.** A 255K chat with interval boundaries every 32K (8 candidates) plus a prompt end and a divergence (10 total, cap 4). Implementer‑A keeps the 3 newest intervals + prompt end; implementer‑B keeps the 3 oldest + prompt end. An edit at 200K: A reuses the 192K rewind point (8 K re‑prefill); B reuses the 32K rewind point (168 K re‑prefill). Both pass the words of the scope; the reuse difference is visible.

**Proposed change.** Add a within‑chat order for rewind points: *newest boundary first, except the latest prompt end and a root in use are kept last (dropped last); observed‑divergence and before‑user anchor rank with interval boundaries by boundary position.*

---

### F9 — "The old branch is kept as a copy" does not say what is copied

**Location:** `SPEC-stage2.md` scope 2, third bullet (line 35).
**Severity:** minor.
**Evidence:** confirmed by reading.

"Moved and cut. The old branch is kept as a copy only when that drops no other chat." The "old branch" is the state at the record's pre‑cut boundary B when the request cuts to R < B. "A copy" could mean (a) a full copy of the record at B (KV + rewind points, ≈ 5.2 GB + 0.6 GB), or (b) only the tail [R, B) plus a rewind point at B. The legacy cache keeps the old branch as a full session (per‑chat), suggesting (a). The memory accounting differs by ≈ 5 GB per retained branch, which changes whether "that drops no other chat" is true.

**Failure scenario.** An edit at 120K of a 255K chat. Interpretation (a) keeps a 5.2 GB copy of the 255K state → exceeds the warm budget → drops another chat → the old branch is `rewound`. Interpretation (b) keeps a 2.8 GB tail [120K, 255K) → fits → old branch retained. Different chats survive depending on the reading.

**Proposed change.** State: *the old branch is kept as a full compact copy of the record at its pre‑cut boundary (KV cut to B plus its rewind points), charged as a new chat record for scope 4's order.*

---

### F10 — A wrong chat‑id hint can cut another chat's record (T3), which the spec frames as "never the output"

**Location:** `SPEC-stage2.md` scope 6 (line 53) and Q3 (line 113).
**Severity:** minor.
**Evidence:** confirmed by reading scope 2's "continues that chat: the record moves to the request and is cut at the boundary."

Scope 6: *"A wrong, reused or missing id changes only what is dropped or copied, never the output."* Q3: *"A wrong hint costs that chat's reuse, not correctness."* But scope 2 says a "continues" decision **moves and cuts** the source record. If a wrong hint says "continues chat A" for a request that is actually chat B, chat A's record is moved to the request and cut at the restore boundary — chat A loses its tail. That is a T3 (a chat lost without a reason) for chat A. "That chat's reuse" in Q3 is ambiguous: it could mean the current request's chat (B) or the victim (A).

**Problem.** The spec's threat model lists T3 as a failure that matters. A wrong hint causes T3 for the victim chat. The spec's "never the output" is true for the current request but masks the T3. An implementer who reads "never correctness" may not record the victim's loss with a reason code (scope 4 requires reason codes for losses).

**Failure scenario.** Client reuses chat‑id "X" for two different chats (the spec's "one chat id for two chats" supported condition). Chat B's request with id "X" is routed by content to chat A's record (longest prefix). The hint says "continues X" → A's record is moved and cut. A's next turn finds its tail gone → `rewound`. If the implementer doesn't record this (reading "never correctness" as "no harm"), T3 is silent.

**Proposed change.** Amend scope 6: *a wrong or reused id can cause another chat's record to be moved and cut; the victim's loss is recorded (`rewound`) with the hint as the reason. "Never the output" applies to the current request only.*

---

### F11 — Acceptance criterion 2's "legacy: 0" for image chats with thinking on is asserted without explaining why APC can reuse where legacy cannot

**Location:** `SPEC-stage2.md` acceptance criterion 2, last bullet (line 95).
**Severity:** minor.
**Evidence:** hypothesis. C493 (`rulings.md`) says "With thinking on (the deployed default) a chat with an image reuses nothing." The spec asserts APC reuses "all but the last turn's new tokens from turn 2 on" but does not state the mechanism by which APC reuses where legacy reuses 0.

**Problem.** If legacy reuses 0 for image‑with‑thinking because of a mechanism APC also has (e.g. asymmetric rendering re‑renders the prefix so token ids diverge, or the prompt‑end retention drops image chats), then APC will also reuse 0 and the criterion fails. The spec assumes APC can reuse but doesn't identify the legacy blocker it removes. A3 (image expands to the same token count every turn) is necessary but not sufficient — the prefix must also be byte‑identical across turns, which depends on the template and thinking mode.

**Failure scenario.** Thinking on causes the chat template to re‑render prior turns' thinking blocks differently (asymmetric rendering, `mlx_vlm/generate/common.py:765`). Legacy's `find_prefix_length` returns 0 because the token ids diverge at the thinking block. APC has the same token ids → same divergence → APC also reuses 0. Criterion 2's "APC reuses all but the last turn's new tokens from turn 2 on" FAILs.

**Proposed change.** State the mechanism: *legacy reuses 0 for image‑with‑thinking because [specific reason — e.g. the legacy prompt‑end retention does not fire for media‑bearing requests, or the asymmetric anchor is not captured]; APC removes this by [specific change].* If the reason is template re‑rendering, A3 must be strengthened to cover thinking‑block stability.

---

### Scope requests (no severity)

**SR1.** Add an acceptance criterion for an audio swap (equal‑shape `audio_input_ids`, Inkling) and a video swap, not just an image swap (criterion 1 lists only "a swapped image of equal size"). F3's gap is only caught if non‑image media is tested.

**SR2.** Add a criterion that two chats with one system prompt, one media‑bearing and one text‑only, share the root (tests F2's prefix‑dependent key). Criterion 2's "two chats with one system prompt" should be split into text‑only/text‑only and text‑only/media‑bearing.

**SR3.** State whether the four‑rewind‑point cap (scope 1) is per chat record or per chat across its hot and parked forms. A chat that is hot (record = hot floor) and has 4 rewind points, when compacted, keeps its 4 rewind points (scope 1: "Compacting a slot keeps its rewind points"). If a branch from it creates a second record with its own rewind points, is the cap 4 per record or 4 per chat? Two implementers may answer differently, affecting memory (0.6 GB vs 1.2 GB per chat).

---

### What can be cut without losing the purpose

- **Scope 9 (dead TQ4‑gate disk namespace).** Keep — it is cleanup the codebase already needs (L52 (4)) and costs nothing.
- **The four‑point cap as an internal constant.** Keep, but make it a per‑kind cap (one prompt end, one divergence, one anchor, one interval) rather than a total cap of four. That removes F8's ambiguity (each kind has a slot; no within‑kind ordering needed) without losing the memory bound (still ≤ 0.6 GB per chat).
- **Q2's "keep the old branch only when no other chat is dropped."** This is a memory‑saving conditional that adds F9's ambiguity. If the purpose is "at least as good as legacy," and legacy keeps the old branch unconditionally (per‑chat LRU), then APC matching legacy means keeping the old branch as a normal chat record ranked by LRU — no special conditional. Cutting the conditional removes F9 and simplifies scope 4 (the old branch is just another chat). The cost is at most one extra 5.2 GB record under pressure, which scope 4's LRU handles.
