# M87 stage 2 — one copy per chat, images, chat-id hints: APC at least as good as the legacy cache

Version 0.1 (2026-12-24, designer, session 44; four-eyes STRICT: a cache-memory data path). The operator approved the plan
(C494). Umbrella `docs/specs/m87-apc-retire-legacy.md`; stage 1 `docs/specs/s40-m87-s1-lazy-compaction.md` (v0.3.7), whose
vocabulary, configuration, windows, reason codes and conversion bounds hold unless a line here changes them.
Base: fork `mlx-vlm` `24232dcb` plus the C493 fix, `mlx-serve` `370edb4`.

## Goal

APC is to replace the legacy session cache for one user with several chats. After stage 1 it still falls short in four ways:

- It stores a long chat about twice. At 255K tokens the chat itself is 5.3 GB and its prompt-end interior checkpoint another
  5.2 GB (S41), so three such chats push each other out at a 45 GB limit (L45).
- A chat that holds an image bypasses the cache on every turn.
- It guesses from the tokens which chat a request belongs to (stage 1 R7).
- Requests on the other endpoints allocate memory outside its limit.

Solving it means: every chat case the legacy cache serves is served by APC with at least the same reuse and the same output;
a chat holds its KV once; images are reused by content; and the limit covers every request of the worker.

## Vocabulary (changes to stage 1)

- **Chat record**: one chat's token ids, one KV backing (a hot floor or a compact copy) and its rewind points.
- **Rewind point**: a boundary at or below the record's retained boundary, plus the recurrent state at that boundary (about
  0.15 GB on V, independent of length). It holds no KV. On a model without recurrent layers it needs no state.
- **Root**: a prefix that two or more chats share.

## Scope

1. **One KV copy per chat.** The capture policy keeps its boundaries (guarded prompt end, observed divergence, interval,
   before-user anchor) and stores a rewind point at each. Compacting a slot keeps its rewind points; expanding a record
   restores them. A chat has at most four; the latest prompt end and a root in use are dropped last.
2. **Routing.** A request may start from a record's retained boundary or from any of its rewind points; the longest usable one
   wins, with stage 1's ties. What happens to the source:
   - the request continues that chat: the record moves to the request and is cut at the boundary;
   - another chat, or unknown: the prefix is copied and the source stays as it was;
   - the same chat, but below its latest prompt end (an edit, a regenerate): moved and cut. The old branch is kept as a copy
     only when that drops no other chat; otherwise its loss is recorded (`rewound`), as on the legacy cache.
3. **Roots survive their owner.** Dropping the last record that holds a root leaves the root behind as its own compact entry, if it
   fits without dropping another chat's record. A new chat with a known system prompt must not start cold because an old chat
   was dropped.
4. **Drop order.** The chat is the unit: roots unused for longest, then other chats by least-recent use, the requesting chat never.
   Rewind points of a chat go before the chat. This replaces stage 1's classes (C464) and L45's parked-entry priority, which
   ranked duplicates that no longer exist. C464 was an operator ruling: the operator decides this change with the reviewed spec.
5. **Images, audio, video.** The serial route accepts media in the request.
   - Identity is the content (as C493), covering everything inside the reused prefix. A prefix before the first media
     item matches whatever media follows. Every payload the processor returns counts, under any argument name; the APC key of today
     misses some (Inkling's `audio_input_ids`).
   - The part that is read must hold no media, as today; a turn that adds an image is read from the start.
   - Chats with media get a retention plan as text chats do, so that they are reused with thinking on. The plan must count
     expanded placeholder tokens.
6. **Chat-id hints.** The id resolved today (header, body, metadata) decides whether a request continues a chat (scope 2) and
   which chat is used last (scope 4). It never selects or excludes a cache: a wrong, reused or missing id changes only what is
   dropped or copied, never the output. Without an id, stage 1's lineage rule holds.
7. **The limit covers every request.** Before a request on the batch route allocates, the pool makes room for it (hot chats are
   compacted, then dropped, in scope 4's order). A request that fits only alone waits until the running ones end; it is not refused.
8. **Order of checks.** A canonical replay checks its write limit before it makes room, so an over-long replay drops no chat (L52 (3)).
9. **Dead code.** The TQ4-gate disk namespace goes (L52 (4)).

## Constraints

- Settled by the operator: the writing cache keeps the full floor; exactly two settings, `apc_max_hot` and
  `apc_memory_limit_gb` (C434); prefix reuse shared across users, with an empty tenant-salt slot (C435); APC stays off in the shipped
  configuration until stage 4.
- Designer: serial processing stays, one request at a time on the GPU. Conversions stay layer by layer, with stage 1's bounds.
- The four-point cap is an internal constant, not a setting.

## Assumptions (to be shown by the build before anything rests on them)

- A1. A TQ4 cache of n tokens, cut to b < n, is byte-equal in its used part to one stored at b: later tokens do not change
  earlier packed rows. The legacy rewind already relies on it. If it fails for a layout, that layout keeps stage 1's interior copy.
- A2. The recurrent state at a boundary depends only on the tokens before it and on the prefill partition (stage 1 A3).
- A3. For the served models, a prompt's image part expands to the same number of tokens on every turn.

## Supported conditions and threat model

Stage 1's, plus: chats with images; requests on `/v1/completions`, `/v1/responses` and `/v1/messages` beside the pool. Cooperative
but buggy clients: edited history, branches, a swapped image, one chat id for two chats, cancels. The failures that matter:
(T1) a request served from another chat's or another image's state; (T2) a half-converted cache used; (T3) a chat lost
without a reason; (T4) the limit crossed; (T5) reuse worse than legacy.

## Acceptance

1. **Hermetic, no weights.** Each scope item, success and failure. In particular: A1 for fp16 and TQ4 layouts; restoring
   at every kind of rewind point equals a store made at that boundary, tensor for tensor; injected failures at each layer of a move and
   of a copy; the same chat id sent by two different chats gives the same outputs as two ids; a swapped image of equal size;
   a root still served after its owner was dropped; a batch request arriving with a full pool.
2. **Parity, served, on V and `Ornith-1.0-35B-mlx-uniform-4bit`** (every served chat model has recurrent layers; a model without
   them is covered by criterion 1 only). One frozen schedule on the shipped legacy stack and on APC, deployed sampling, fixed seeds:
   two chats alternating; tool-call turns; an edited message; a regenerate; a branch and a return to the old branch; two chats with one
   system prompt; a missing id; one id for two chats; an image chat, thinking on and off; an image swapped for one of equal size; a
   cancel mid-stream; a turn after a model swap.
   - Reuse: APC's `cached_tokens` ≥ legacy's on every request. One lower value is a FAIL.
   - Output: token ids identical wherever both start at the same boundary with the same prefill partition; other
     requests are listed, not compared (C457).
   - Known positive: the unfixed legacy commit `24232dcb` answers with the old image; both arms here must not.
   - Image chats with thinking on: APC reuses all but the last turn's new tokens from turn 2 on (legacy: 0).
3. **Capacity, 45 GB limit.** Three 255K chats, two turns each, `apc_max_hot` 2 and 1: every second turn restores ≥ 99 % of its
   history (stage 1: 0 of 3). No window above the limit; no transport error. A batch request beside a full pool stays within it too.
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
- **Q2. Keep the old branch on an edit?** Only when no other chat is dropped for it. Counterpoint: a user who returns to an old branch pays a full read.
- **Q3. May a hint cause an in-place cut?** Yes; it is what avoids a 5 GB copy at every tool call. A wrong hint costs that chat's reuse, not correctness.
