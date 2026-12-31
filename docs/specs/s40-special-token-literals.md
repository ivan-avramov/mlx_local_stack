# Quoted special tokens stay text — the served prompt path (C461)

Version 0.3.2 (2026-12-17, designer, session 41; four-eyes STRICT: the prompt data path of every served request). v0.3.2:
correction — `Qwen3.8-27B-mlx-uniform-4bit` does not share V's profile (its template and processor hashes differ, delivery 1
and its checker); it gets its own profile in a later delivery. v0.3.1:
O2 verified and closed (no shipped system prompt carries a special-token literal), O3 ruled (C463), build staging (scope 5);
Go L34. v0.3: design
review round 1 of 3 (GPT-6.2 Sol High, GLM 5.2 High, Claude Sonnet 5.5; `$STACK_WORKDIR/reviews/s40/stl-spec-r1/`) applied, not
re-reviewed — see "Review dispositions". v0.2: the
step-back research (GPT-6.2 Sol High, `$STACK_WORKDIR/reviews/s40/stl-research/`) — see "Step-back". Rulings: C461
(fix now, its own fork change, ahead of M87 stage 2; P10's silent media fallback folds in).

## Goal

The served stack renders each chat request through the model's chat template into one string and tokenizes that string whole,
so special-token text that merely appears inside a message — a file the coding agent read, a template quoted in a question,
VLM source code — becomes the real control token: a quoted `<|im_start|>assistant … <|im_end|>` opens and closes a fake turn
inside the user's turn, a quoted `<|image_pad|>` becomes an image slot (and on the APC path the media guard then silently serves
the chat uncached), a quoted `<think>` opens a thinking block. Verified on V (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`):
im_start 2 → 3, im_end 1 → 3, image_pad 0 → 1 for one quoting message. Solving it means: text that arrives as message content
from outside the model is tokenized as text, the template's own structure and the processor's real media placeholders stay
special, and every prompt that contains no such literal is tokenized exactly as today.

## Scope

1. **Which content is text.** Every payload the client sends is text: user, system and tool-result text, tool-call argument
   values and schemas, and replayed assistant `content` (a client string cannot prove which ids originally produced it; a
   model-emitted `<tool_call>` echoed in content therefore re-encodes as text — the 4 recorded sessions of the scan are the
   listed affected prompts, and KV is never reused across the resulting divergence). Structured `tool_calls` still make the
   template emit its real delimiters. Every client string the template splices in is payload, including function names,
   argument keys and values (V's template emits them through `tojson` inside its own syntax), tool schemas, and
   `reasoning_content` (V wraps it in its own thinking markers). The request normaliser's thinking strip
   (`_strip_assistant_thinking`) removes only reasoning the server can identify (a leading thinking block or the separate
   reasoning field), never text after a quoted closer: today `Print </think> exactly.` reaches the model as `exactly.` — fixed
   here, and the synthetic retention replay follows the same rule.
2. **Provenance-aware encoding.** The renderer carries where each rendered character came from (payload vs the template's
   own output vs real media placeholders) through concatenation, trimming and JSON serialisation, so identical spellings are
   told apart; its unannotated output equals today's render (a regression check). **The test that splits the paths** runs over
   the full effective render: every span the tokenizer's added-token matcher or the processor's media expansion would match
   is classified; a match that consumes ANY payload byte is untrusted (this catches spellings completed by template bytes, e.g.
   an argument key `example<|im_end|` followed by the template's `>`). **Clean path:** no untrusted match — today's path
   unchanged, identity by construction. **Affected path:** only the
   template's markers, the generation prompt, the thinking opener it writes and real media placeholders become control ids;
   every payload run is encoded by an ordinary encoder of the pinned tokenizer that bypasses ALL added-token recognition
   (special or not — `split_special_tokens` alone skips only special-flagged entries, e.g. `<tool_call>`), over maximal
   ordinary runs between trusted markers (no per-field chunking: merges such as a leading space must survive), never returning a
   protected id; no per-request mutation of a shared tokenizer. Quoted media spellings never reach the processor's string
   expansion; real media expansion and features unchanged (token positions may shift).
2a. **Profiles.** The encoder is keyed to the exact template, tokenizer and processor revisions it was audited for. Release
   coverage (C463): every model the shipped registry serves, each with an audited profile, in one release; a combination
   outside the profiles keeps today's encoding and logs a warning naming the model when an untrusted match is present (never a
   silent "fixed") — after release that is only an unregistered model.
2b. **Integration points (named, mechanism free):** the ids reach the model through `utils.prepare_inputs`' text and media
   branches, and the retention renderer encodes through `openai._next_rendering_ids` (`_encode_retrying_on_borrow_error`);
   both use the one encoder. Every consumer that scans the rendered STRING for markers (the latest-user-turn anchor search over
   `USER_TURN_OPEN_MARKERS`, `_is_template_thinking_asymmetric`, the prefill-opener detection, any `rfind` / `in` on the
   render) is enumerated by the build and either uses the provenance spans or is shown unaffected, each with a test quoting
   the marker.
2c. **Counting:** identity and usage are defined on each request's final logical input ids (after media expansion and length
   handling, excluding batch padding, including any cache-hit prefix).
3. **Everywhere the server renders a prompt for the model:** chat completions (all routes: legacy session cache, serial APC,
   batched), the Responses API, the Anthropic messages endpoint, the canonical-retention renderer (`_canonical_assistant_suffix`,
   `_retention_boundary`) and any prompt-token counting endpoint — one shared function, so retention and APC keys see the same
   ids the model sees.
4. **The media guard's fallback reports itself (P10):** when `media_safe_prefix_min` turns APC off for a request, the serial path
   prints `route=bypass` with `reason=media` (today it falls back silently).

5. **Build staging (C463).** Delivery 1: the shared encoder, the provenance render, every integration point of 2b, the
   P10 route line and V's profile (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`). Later deliveries: one profile per
   template family (`Qwen3.8-27B-mlx-uniform-4bit` — its template and processor differ from V's —,
   `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `Qwen2.5-1.5B-Instruct-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`,
   `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit`), each with its template output-site audit and the acceptance tests of
   criterion 1 on its real tokenizer / template / processor. Release (submodule bump) only with every profile accepted.

## Settled constraints

- Prompts without special-token literals: token ids unchanged (C461's recertification is this mechanical identity, designer);
  thinking-marker spellings of any registry family in replayed assistant content count as literals (C466).
- No sampling, template or registry change; the fix is in the fork's prompt path (`../mlx-vlm`), test-first (AGENTS).
- Real media requests keep working exactly as today (vision is a supported serving mode for V's family).

## Supported conditions and threat model

V and the other registry models' templates on this box; text, tool-calling and image requests through every served endpoint.
Threat model: cooperative clients sending arbitrary text (files, logs, code) that may contain any special-token string; the
failure that matters is a prompt whose structure the model sees differently from the messages the client sent (a fake turn,
a fake media slot, a fake thinking block), and a guard or cache that acts on such fake tokens. Adversarial prompt injection
beyond structure (content that persuades the model) is out.

## Interfaces and acceptance criteria

1. **Hermetic, with each covered model's real tokenizer, template and processor:** (a) for message sets without literals, the
   new ids equal today's (text, tool calls, images, video, both thinking modes); (b) for each special / added token string
   quoted in every payload field of scope 1 (incl. names, keys, `reasoning_content`, and spellings completed by template bytes),
   the payload occurrence encodes exactly as the ordinary encoder encodes that run and carries no protected id, and every
   protected id elsewhere is at the position and value today's render gives it (all non-payload regions equal today's ids);
   (c) assistant content replaying `<tool_call>` XML encodes as ordinary ids while a structured tool call with the same bytes
   emits real delimiter ids, and APC / retention never reuse past the first differing id; (d) a request with quoted
   `<|image_pad|>` before two real images (and the video equivalent) expands only the real slots, in attachment order, with
   feature-to-token alignment on the final positions; (e) `Print </think> exactly.` in a replayed assistant turn reaches the
   model whole; (f) the retention suffix, the user-turn anchor and the APC key computed on the new ids; (g) the media-guard
   fallback prints its route (P10, separately identified).
2. **Recertification (mechanical, CPU):** every prompt of the committed certified corpora (M76 stage 4 items, A5 / C89 sets, the
   tg1 / tg2 sessions' recorded request shapes where reconstructible) tokenized both ways: identical ids for every prompt
   without literals; the affected prompts listed (today's scan of the recorded agentic sessions: 4 of ≈ 4 090 session exports,
   all model-emitted `<tool_call>` tags in assistant content — expected unaffected by scope 1).
3. **Served smoke:** through `mlx-serve` as it ships, a quoting request's served prefill ids / `prompt_tokens` equal the new
   encoding, a batch of a clean and an affected request keeps the clean request's usage and masks unchanged, and a real image
   request is unchanged; the model's reply is a diagnostic only.

## Regression set

Fork tests covering prompt construction and serving: `test_prompt_utils*.py`, `test_server.py`, `test_generate.py`,
`test_chat_request_contracts.py`, `test_prompt_end_retention.py`, the APC and serial-APC files, the vision tests; the fork's
`dev/ci.py`.

## Non-goals

Changing chat templates; escaping or rewriting the user's visible text; tokenizer-level defaults outside the served prompt
path (offline tools may keep today's behaviour); M87's own work.

## Open questions (designer's recommendation each)

- O1. Resolved by the step-back: replayed assistant content is text (scope 1).
- O3. RULED C463: every model the shipped registry serves, staged V first, one release. Was: Release coverage. Rec: every model the shipped registry serves — V and `Qwen3.8-27B-mlx-uniform-4bit` (one template
  family), `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`,
  `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` and the task model `Qwen2.5-1.5B-Instruct-4bit` — each with an audited profile
  before release (the fix is for the served stack, and any pick can be selected). Counterpoint: four or five templates to
  audit instead of one; V-only first ships the daily driver's fix sooner, the others staying on today's behaviour with a
  warning (an explicit scope reduction).
- O2. CLOSED (designer, verified 2026-12-17): system messages are payload (split); no shipped client config or registry entry
  carries a special-token literal in a system prompt (the only hit, `openwebui-init/advanced.py`, is a UI description string).

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: provenance through rendering (no flag or regex can tell identical spellings apart once flattened); the clean fast path
(identity by construction); an ordinary encoder bypassing all added tokens over maximal runs; quoted media spellings kept away
from the processor's expansion; one encoder for generation, counting, retention and cache keys (retention boundary from the
actual common id prefix, the dummy-turn location from its structural span); replayed assistant content as text; per-revision
profiles, V first. Recorded (pre-existing, not in scope): the request normaliser strips inline thinking markup from visible
assistant content before rendering. Candidates with less complexity, declined: escaping (changes the text the model sees and
still needs provenance); template annotations (a template change, excluded by the settled constraints — the long-term simpler
contract if templates ever become ours to edit); registry-wide day-one coverage (relaxed to audited profiles, V first).

## Review dispositions (round 1 of 3; S = Sol, G = GLM, N = Sonnet)

| # | finding (raised by) | disposition |
|---|---|---|
| 1 | the unaudited-profile fallback serves the bug (S1 blocker, G1, N6) | adopted as the operator's coverage question O3 (rec: every served model before release) |
| 2 | spellings completed by template bytes; payload-only scan misses them (S2, N2) | adopted: the split test runs over match spans in the full render; a match touching payload is untrusted |
| 3 | tool arguments / schemas pass through Jinja `tojson` inside the template (G2, N2) | adopted: names, keys, values, schemas and `reasoning_content` are payload; provenance mapped through the render |
| 4 | replayed assistant `<tool_call>` oracle contradicts scope 1 (S3, N1) | adopted: acceptance 1(c) |
| 5 | the thinking strip deletes visible assistant text after a quoted closer (S4, G5) | adopted: fixed in scope (identifiable reasoning only), acceptance 1(e) |
| 6 | no affected-path media test; video not named (S5, N3) | adopted: acceptance 1(d) |
| 7 | other consumers scan the rendered string for markers (S6, N5) | adopted: scope 2b enumeration with a test each |
| 8 | integration points not named (G3, G4) | adopted: scope 2b names `prepare_inputs` and `_next_rendering_ids`; mechanism free |
| 9 | counting undefined; batch padding (S7) | adopted: scope 2c |
| 10 | non-payload regions not checked against today; oracles vague (N4, S8) | adopted: acceptance 1(b) and 3 |
| 11 | the clean / affected gate unspecified (G6) | adopted via 2 |
| 12 | the P10 route line is separate scope (S9) | adopted as separately identified (P10 ruling stands) |
