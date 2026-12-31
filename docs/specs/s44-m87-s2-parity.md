# M87 stage 2 — one copy per chat, images, chat-id hints: APC at least as good as the legacy cache

Version 0.8 (2026-12-25, designer, session 45: an old branch goes before any chat, L78). v0.7 (after slice A's first served trial, L75: the anchor on every turn, captures add no prefill cut, optional points cost no record, the pool's report, records with an id. v0.6: Go given, C500; scopes 5 and 10 leave the legacy route alone. v0.5, session 44: v0.4 closed after panel round 3, the last; v0.5 adds only what the operator ruled since: scope 4 approved (C496), penalties (scope 10, C497), media read once (scope 5, C495), and video in the parity schedule; not reviewed again; four-eyes STRICT: a cache-memory data path). The operator approved the plan
(C494). Umbrella `docs/specs/m87-apc-retire-legacy.md`; stage 1 `docs/specs/s40-m87-s1-lazy-compaction.md` (v0.3.7), whose
vocabulary, configuration, windows, reason codes and conversion bounds hold unless a line here changes them.
Base: fork `mlx-vlm` `24232dcb` plus the C493 and C495 fixes, `mlx-serve` `370edb4`.

## Goal

APC is to replace the legacy session cache for one user with several chats. After stage 1 the serial policy (APC's chat route, off by default) still falls short in four ways:

- It stores a long chat about twice. At 255K tokens the chat itself is 5.3 GB and its prompt-end interior checkpoint another
  5.2 GB (S41), so three such chats push each other out at a 45 GB limit (L45).
- A chat that holds an image bypasses the cache on every turn.
- It guesses from the tokens which chat a request belongs to (stage 1 R7).
- Requests on the other endpoints allocate memory outside its limit.

Solving it means: every chat case the legacy cache serves is served by APC with at least the same reuse and the same output;
a chat holds its KV once; images are reused by content; and the limit covers every request of the worker.

## Vocabulary (changes to stage 1)

- **Chat record**: one chat's token ids, one KV backing (a hot floor or a compact copy) and its rewind points.
- **Rewind point**: a boundary at or below the record's retained boundary, plus everything a layer cannot get back by cutting its KV:
  the recurrent state with its metadata, in nested caches too (about 0.15 GB on V, independent of length). It holds no KV. On a model
  without recurrent layers it needs no state.
- **Root**: a prefix that two or more chats share, kept as a record of its own.
- **Position**: a token's place after the processor and the model have expanded media: the coordinates of the forward pass. Every boundary,
  plan and limit check below is in positions.

## Scope

1. **One KV copy per chat.** Every capture becomes a rewind point on the chat's record, instead of a checkpoint with its own KV.
   - A record always keeps: every boundary the legacy cache would keep for this chat at its default size (its last three
     retained states, the latest before-user anchor, the latest prompt end), then the latest divergence. Interval points fill what is left of a
     fixed total, the newest first. Points at one boundary are one point.
   - The before-user anchor and the prompt end are captured on every turn of every chat, whatever other switches say. Interval and divergence points are optional: one that would cost a
     record is skipped.
   - A capture adds no cut to the prefill. The anchor and the prompt end are where the legacy route cuts too; an optional point is taken where the prefill
     stops anyway, at or before the place it was wanted. So a request computes the same as on the legacy route when both start at one boundary, and criterion 2 can compare it strictly.
   - Compacting a slot keeps its points; expanding a record restores them; a cut drops the points above it; a record made from another's
     prefix takes the points at or below the cut with it.
   - Layouts without recurrent state can be cut at any boundary, not only at points, as the legacy cache does.
   - **What a turn leaves.** The record ends at the longest prefix of the history the client can send back that has matching state: after a
     normal turn the planned boundary, or the point where the canonical echo really diverges if that is earlier; after a replay refused for its
     length, the best point below it; after a cancel or an error past the first write, the latest prompt end, never a part of the unfinished
     answer. Only when no such state exists is the record dropped, with a reason.
   - **Report.** The memory line of a request and `/metrics` name what the pool holds after it: `records`, a list of `{chat_id, kind, tokens}` with kind `chat` (a chat's current record), `branch` (an old
     branch or a superseded record) or `root`; `kv_backings`; and each loss carries the `chat_id` of the record it is about.
2. **Routing.** A request may start from a record's retained boundary or from any of its rewind points; the longest usable one
   wins, with stage 1's ties. What happens to the source:
   - it is the chat's own record (scope 6): it moves to the request and is cut at the boundary. Below its latest prompt end
     (an edit, a regenerate) the whole old record is first kept as a compact copy, a chat of its own in scope 4's order, if that drops
     no other chat; otherwise its loss is recorded (`rewound`), as in stage 1;
   - it is any other record: a new record is made from the prefix. The source stays as it was, also when making the new one fails, and its
     recency is renewed.
   A chat has one current record. When its request was served from another record or cold, its old one is superseded at the moment the new
   one is stored, not before: a request that fails leaves the old record in place. A superseded record stays usable, with its points, until room is
   needed.
   Making a floor or a compact record from the first part of a compact or hot one is a conversion like stage 1's: layer by
   layer, charged before it starts, fenced, never reachable half done, and never by way of a full-length floor.
3. **Roots survive their owner.** When the last record that holds a materialised root is dropped or cut below it, the root stays behind as a
   compact record, if it fits without dropping another chat. From then on it is ranked like a chat (scope 4). There is no promise for a
   prefix at which no state was captured.
4. **Drop order.** This replaces stage 1's classes (C464) and L45's parked-entry priority. C464 was an operator ruling; the
   operator approved this change on 2026-12-24 (C496). When a slot is needed (`apc_max_hot`), the least recently used idle hot chat is compacted; room for
   that is made as below, and if it would cost a more recently used chat or root, that chat is dropped itself. When memory is needed, in turn: (a) release the allocator cache; (b) drop superseded records; (c) compact idle hot chats, least recently used first,
   where that saves memory; (d) drop whole records, hot or parked: old branches kept after an edit
   first, however recent, then chats and roots alike, least recently used first (v0.8, L78). A root is used when a request starts
   from it. The requesting chat's restore source and the running request are never dropped, and its own old
   record only when nothing else is left (recorded). Rewind points are not dropped to make room: without the
   record's KV they are worth nothing, and with it they cost little.
   A compaction that finds no room drops its own chat only if (d) names it. Compaction and leaving a root behind do not renew recency.
   What this gives up against C464: a chat is kept whole or not at all, where C464 could drop the long parked copy and keep the shorter
   prompt end; and a root in recent use outlives a chat that is not. What it gives: one rule that a user can predict, and about half the memory per chat.
5. **Images, audio, video.** The serial route accepts media in the request.
   - Identity is the content, per boundary: a record matches at a boundary only if everything the model read to compute the rows below it is
     equal: the media wholly before it, in order, with their sizes, masks, video timing and the positions they gave. Media after the boundary do
     not count, so a text chat can start from a root that an image chat left. A boundary inside a media item is not usable.
   - What identifies media is what the model's forward pass reads for them (Inkling's `audio_input_ids` included, which today's APC
     key misses). An array the processor returns that is neither known media nor known structure (ids, masks, positions) makes the
     request uncached, with a reason; it is never ignored.
   - The part that is read must hold no media placeholder of any kind, audio included; a turn that adds media is read from the start.
     Media already in the reused prefix are not handed to the model again.
   - Positions after a restore, and in the canonical replay, equal those of a cold run of the same request (grids and video timing
     included). Where the code cannot establish them, the request is served cold and nothing is stored.
   - Media are read once on the serial route: the request is generated from the inputs its admission counted. Today a chat fetches and prepares them
     twice, so a link that works once fails, and one that changes is counted wrongly (C495). The legacy route is not changed for this (C500).
   - Chats with media get a retention plan. Today only chats without media get one, because the plan renders and encodes text only;
     that is why such a chat reuses nothing with thinking on.
6. **Chat-id hints.** The id resolved today (header, body, metadata) reaches the pool. The longest match by content is chosen first, over all
   records, whatever their ids. The id then says whether the chosen record is the chat's own: it is when it was stored under the same id, or,
   for a request without an id, when it was stored without one and stage 1's lineage rule says so (a record with an id is continued in place only under that id). So a longer match in another chat's record is copied, never cut. The id
   never makes a record match and never rules one out: a wrong, reused or missing id never leads to state of other tokens or other
   media. One id used for two chats can cut the other chat's record: the legacy cache does the same; the loss is recorded (`rewound`).
7. **The limit covers every request.** Work outside the pool (the batch route, a chat request the pool cannot take) is admitted on the GPU
   thread before its first model work: it is charged the most it can add until it ends (KV as the engine allocates it, prefill workspace, the
   same allocator-cache allowance as a serial request), and room is made in scope 4's order.
   Encoding the pictures of a request the pool serves is charged in the same way, before it starts.
   - While running batch rows hold the room it waits, and they go on: waiting never blocks the thread that would free the memory.
   - When it cannot fit although everything idle was dropped, it is refused with stage 1's capacity error. A paused continuation is held
     state with its own budget: it counts as resident, the pool never drops it, and resuming it is admitted like new work.
   - Processor output of queued requests (decoded pictures, some MB each) is resident when a charge is taken. It is not charged ahead; criterion 3
     measures it.
   - Block-pool entries do not exist here: with the serial policy on, the batch engine gets no APC manager.
8. **Order of checks.** A canonical replay checks its write limit before it makes room, so an over-long replay drops no chat (L52 (3)); where
   the limit cannot be determined (a nested layout), there is no replay;
   what remains of the turn follows scope 1.
9. **Dead code.** The TQ4-gate disk namespace goes (L52 (4)).
10. **Penalties see the whole prompt** (C497). The repetition, presence and frequency penalties, and any processor that reads the token history, get
    the reused tokens too: an answer does not depend on what was reused. This is for the serial route; the legacy route gets it only where the
    code is shared (C500).

## Constraints

- Settled by the operator: the writing cache keeps the full floor; exactly two settings, `apc_max_hot` and
  `apc_memory_limit_gb` (C434); prefix reuse shared across users, with an empty tenant-salt slot (C435); APC stays off in the shipped
  configuration until stage 4.
- Designer: serial processing stays, one request at a time on the GPU. Conversions stay layer by layer, with stage 1's bounds.
- The number of rewind points is an internal constant, not a setting.

## Assumptions (to be shown by the build before anything rests on them)

- A1. Cutting a record to b < n gives the checkpoint the **same run** would have stored at b, in everything a continuation can observe: the used
  KV rows (as stored), recurrent and convolution state, padding and lengths of nested caches. Unused capacity may differ. The legacy rewind
  already relies on it. It is shown per layout, for rows written by prefill, by decoding and by MTP verification. If it fails for a
  layout of criterion 2's models, the stage stops and the operator decides; there is no fallback with a second KV copy.
- A2. The recurrent state at a boundary depends on the tokens before it and on the prefill partition (stage 1 A3). So equality is claimed
  within one run only; against another partition outputs are listed, not compared (C457).
- A3. For both models of criterion 2, a prompt's media part expands to the same positions on every turn. Measured, not relied on: if it does
  not hold, the boundary does not match and the turn is read again.

## Supported conditions and threat model

Stage 1's, plus: chats with images; requests on `/v1/completions`, `/v1/responses` and `/v1/messages` beside the pool. Cooperative
but buggy clients: edited history, branches, a swapped image, one chat id for two chats, cancels. The failures that matter:
(T1) a request served from another chat's or another image's state; (T2) a half-converted cache used; (T3) a chat lost
without a reason; (T4) the limit crossed; (T5) reuse worse than legacy.

## Acceptance

1. **Hermetic, no weights.** Each scope item, success and failure. In particular:
   - A1 for fp16, TQ4, recurrent and nested layouts, with a negative control that keeps a later recurrent state;
   - injected failures at each layer of a move, a copy and a prefix conversion: source intact, or dropped with a reason;
   - what each way of ending a turn leaves (echo as planned, earlier echo, replay refused, cancel, error), by the exact boundary of the **next** request;
   - an edit two user turns back, after enough turns to fill the points, hot and parked, and an edit between points on a layout
     without recurrent state: reuse ≥ the legacy cache's on the same script;
   - a longer match in another chat's record, with ids: the next turn of both chats, also when the request fails;
   - media: append, replace by equal size, reorder, remove, and change only the timing or a size, for image, video and audio; a text chat started from an image chat's root;
     positions after a restore and in a replay equal a cold run's;
   - one id for two chats: outputs as with two ids, and both chats' next turns;
   - each penalty set, a short new turn on a long reused prefix: the same tokens as a cold run; a media link that answers once works;
   - a root still served after its owner was dropped; a hot chat dropped directly when compaction saves nothing;
   - a batch request with a full pool: it fits, waits, or is refused, with paused state as the only holder among the cases;
     a serial request that waits for a running batch does get its turn.
2. **Parity, served, on V and `Ornith-1.0-35B-mlx-uniform-4bit`** (every served chat model has recurrent layers; a model without
   them is covered by criterion 1 only). One frozen schedule on the shipped legacy stack and on APC, deployed sampling, fixed seeds:
   two chats alternating; tool-call turns; an edited message; a regenerate; a branch and a return to the old branch; two chats with one
   system prompt; a missing id; one id for two chats; an image chat, thinking on and off; an image swapped for one of equal size; a video chat with a second turn, and its clip swapped; a
   cancel mid-stream; a turn after a model swap.
   - Reuse: APC's `cached_tokens` ≥ legacy's on every request. One lower value is a FAIL.
     The schedule fits both arms' memory without a drop, so that no reuse is lost to pressure; pressure is criterion 3's.
   - Expected boundary per request, written down before the run; a request that starts elsewhere is a FAIL.
   - Output, between arms: token ids identical wherever both start at the same boundary and the whole history was written with the same prefill
     partition (A2), which the runner derives from the recorded routes of the earlier turns; other
     requests are listed, not compared (C457). At least one compared request per case kind above, else the run is void.
   - Output, within APC (stage 1's strict arm): each hot, parked, copied, rewound and image restore, replay included, against a control that
     never went through the changed code: state captured at the same boundary in the same run, continued with the same partition. Token ids
     identical. The warm turns of the image chat with thinking on are among them.
   - Known positive: the unfixed legacy commit `24232dcb` answers with the old image; both arms here must not.
   - Image chats with thinking on: APC reuses all but the last turn's new tokens from turn 2 on (legacy: 0).
3. **Capacity, 45 GB limit.** Three 255K chats, two turns each, `apc_max_hot` 2 and 1: every second turn restores ≥ 99 % of its
   history (stage 1: 0 of 3). No window above the limit; no transport error. A batch request beside a full pool stays within it too, from its charge to its end.
   After each retire there is one record per chat of the schedule plus the branches and roots written down before the run, and the pool's
   distinct KV backings, retained views included, are as many as its records.
   Under pressure (a fourth chat): the dropped record is the one scope 4 names, its chat's next turn reads what the plan says, and
   tool-call turns of the chats that stay lose no reuse.
4. **Stage 1's transient bounds** (its criterion 2) hold again on the changed conversions, with its known positive.
5. **Unchanged:** with APC off, the shipped legacy route gives the same outputs as the base commit (served identity instrument).

## Not in this stage

Parallel decoding of several chats; reuse across a turn that adds an image; disk; per-user isolation (stage 5); the switch (stage 4);
prefill and decode speed under the pool's allocator limit (R6, stage 3); a fair prompt order inside a batch (C492 (i): the batch route has no
prefix cache beside the serial pool, so no prompt waits there).

## Open questions, with the designer's answers

- **Q1. Rewind points, or stage 1's interiors made lazily (C460's first direction)?** Rewind points: compaction would otherwise create
  the duplicate again for every parked chat. Counterpoint: a branch from a parked chat must copy a prefix out of a compact cache, a conversion stage 1
  does not have.
- **Q2. Keep the old branch on an edit?** Yes, when no other chat is dropped for it (stage 1's behaviour). Counterpoint: a copy of up to 5 GB that is often never used; it is then the least recently used chat and goes first.
- **Q3. May a hint cause an in-place cut?** Yes; it is what avoids a 5 GB copy at every tool call. A wrong hint costs that chat's reuse, not correctness.

## Panel ledger

Round 1 (GPT-6.2 Sol High, 10 findings; GLM 5.2 High, 11 and 3 scope requests; raw in `$STACK_WORKDIR/m87s2/spec-r1/`):

| finding | disposition |
|---|---|
| the charge of a batch request starts late and ends early; paused state (S1) | adopted: scope 7 charges the request's most, before its start; refusal only when it cannot fit |
| a token count is no media retention plan: positions (S2) | adopted: "Position", scope 5 |
| identity and the text-only rule are different checks; audio placeholders; arrays under any name (S3, G F2, G F3, SR1, SR2) | adopted: identity per boundary, unknown arrays make a request uncached |
| scope 5 contradicts itself on media in the suffix (G F1) | adapted: identity ignores later media, the read part holds none; both now said apart |
| nested recurrent layers, metadata, equality only within one run (S4, G F5) | adopted: "Rewind point", A1, A2 |
| what each way of ending a turn leaves (S5) | adopted: scope 1 |
| ownership, superseded records, a failed copy (S6) | adopted: scopes 2 and 6. One id for two chats may still cut a record: legacy does the same |
| four points can lose a legacy hit (S7, G F8, SR3) | adopted: the legacy ring's points plus the prompt end, anchor and divergence, per record |
| an explicit order of victims, hot records too (S8) | adopted: scope 4, one least-recently-used order |
| the root promise cannot be kept (S9, G F6) | adopted: only materialised roots; ranked by use, not first |
| criteria that pass a wrong build (S10) | adopted: criteria 1–3 |
| a prefix of a parked record is a new conversion (G F4) | adopted: scope 2 |
| the batch route's block pool (G F7) | declined: it does not exist with the serial policy on (`_new_batch` passes no manager); said in scope 7 |
| what "the old branch" copies (G F9) | adopted: the whole record. Cutting the condition: declined, stage 1 has it |
| a wrong id cuts another chat (G F10) | adopted: scope 6 |
| why legacy reuses nothing for images with thinking (G F11) | adopted: scope 5 names the cause |

Round 2 (same panel; raw in `$STACK_WORKDIR/m87s2/spec-r2/`; a first dispatch had v0.1's text by mistake and is void). GLM: round 1 resolved, 5 new; Sol: 9.

| finding | disposition |
|---|---|
| the charge must start before the first allocation; waiting must not block the thread (S1, G F5) | adapted: admission before the first model work, waiting leaves rows running; queued pictures are measured, not charged (some MB against a 45 GB limit) |
| equal rows need equal timing and positions, not only equal pixels (S2) | adopted: scope 5 |
| "proven" needs a token history (S3) | adopted: scope 1, "What a turn leaves" |
| legacy boundaries that the points miss; cuts at any boundary without recurrent state (S4) | adopted: scope 1 |
| chosen record, owner and recency are different things (S5) | adopted: scopes 2 and 6: content chooses, the id only says whose it is |
| C464 does lose something; slots and memory both short (S6) | adopted: scope 4 says what is given up |
| no fallback that breaks the one-copy goal; what equality means (S7) | adopted: A1 |
| gates: warm image turns, duplicate records (S8) | adopted: criteria 2 and 3 |
| name the baseline (S9) | adopted: Goal |
| cut roots and the old branch's copy (S9, G) | declined: stage 1 has both, so cutting them would make APC worse than it is |
| paused continuations: drop order and budget (G F1) | adapted: they keep their budget, count as resident, are never dropped |
| the cap follows a setting (G F2) | adopted: legacy's default size, a constant |
| the engine's floor per row; the allocator allowance (G F3, G F4) | adopted: "as the engine allocates it", the serial request's allowance |

Round 3 (last; raw in `$STACK_WORKDIR/m87s2/spec-r3/`). GLM: nothing of substance. Sol: 6.

| finding | disposition |
|---|---|
| preprocessing allocates before the charge; so does encoding pictures (S1) | encoding: adopted, scope 7. Processor output of queued requests: declined, measured in criterion 3 (some MB each) |
| a failed copy can have dropped the chat's own record (S2) | adopted: scope 4, last of all and recorded |
| a longer foreign match loses the chat's older points (S3) | adopted: a superseded record stays usable until room is needed (scope 2) |
| an echo that diverges between points; an unknown replay limit (S4) | the first is scope 1's rule (the longest prefix that has state); the second adopted, scope 8 |
| slots and memory both short: which goes first (S5) | adopted: scope 4 |
| equal offsets do not mean equal write history (S6) | adopted: criterion 2 |
