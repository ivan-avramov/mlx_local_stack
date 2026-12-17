# Quoted special tokens stay text — the served prompt path (C461)

Version 0.2 (2026-12-17, designer, session 40; four-eyes STRICT: the prompt data path of every served request). v0.2: the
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
   template emit its real delimiters.
2. **Provenance-aware encoding.** The renderer carries where each rendered character came from (payload vs the template's
   own output vs real media placeholders) through concatenation, trimming and JSON serialisation, so identical spellings are
   told apart; its unannotated output equals today's render (a regression check). **Clean path:** a request whose rendered
   payload contains no spelling the tokenizer or the processor would interpret (checked on the effective text: adjacent parts
   concatenate, normalisation applies) takes today's path unchanged — identity by construction. **Affected path:** only the
   template's markers, the generation prompt, the thinking opener it writes and real media placeholders become control ids;
   every payload run is encoded by an ordinary encoder of the pinned tokenizer that bypasses ALL added-token recognition
   (special or not — `split_special_tokens` alone skips only special-flagged entries, e.g. `<tool_call>`), over maximal
   ordinary runs between trusted markers (no per-field chunking: merges such as a leading space must survive), never returning a
   protected id; no per-request mutation of a shared tokenizer. Quoted media spellings never reach the processor's string
   expansion; real media expansion and features unchanged (token positions may shift).
2a. **Profiles.** The encoder is keyed to the exact template, tokenizer and processor revisions it was audited for — V first,
   then each registry model as audited; an unaudited combination keeps today's encoding and logs a warning naming the model
   when a quoted spelling is present (never a silent "fixed").
3. **Everywhere the server renders a prompt for the model:** chat completions (all routes: legacy session cache, serial APC,
   batched), the Responses API, the Anthropic messages endpoint, the canonical-retention renderer (`_canonical_assistant_suffix`,
   `_retention_boundary`) and any prompt-token counting endpoint — one shared function, so retention and APC keys see the same
   ids the model sees.
4. **The media guard's fallback reports itself (P10):** when `media_safe_prefix_min` turns APC off for a request, the serial path
   prints `route=bypass` with `reason=media` (today it falls back silently).

## Settled constraints

- Prompts without special-token literals: token ids unchanged (C461's recertification is this mechanical identity, designer).
- No sampling, template or registry change; the fix is in the fork's prompt path (`../mlx-vlm`), test-first (AGENTS).
- Real media requests keep working exactly as today (vision is a supported serving mode for V's family).

## Supported conditions and threat model

V and the other registry models' templates on this box; text, tool-calling and image requests through every served endpoint.
Threat model: cooperative clients sending arbitrary text (files, logs, code) that may contain any special-token string; the
failure that matters is a prompt whose structure the model sees differently from the messages the client sent (a fake turn,
a fake media slot, a fake thinking block), and a guard or cache that acts on such fake tokens. Adversarial prompt injection
beyond structure (content that persuades the model) is out.

## Interfaces and acceptance criteria

1. **Hermetic, with each registry model's real tokenizer and template where cached:** for a message set without literals, the
   new ids equal today's (V, X and every registry model with a cached tokenizer); for each special / added token string quoted
   in user, system, tool-result and tool-argument text, the new ids contain that token's character tokens and no extra special
   token (counts of every special id equal the clean message's); assistant content echoing a model-emitted `<tool_call>` keeps
   its tokens; a real image request's placeholders and their expansion are unchanged; the generation prompt and thinking opener
   unchanged; the canonical-retention suffix and the APC key computed on the new ids; the media-guard fallback prints its route.
2. **Recertification (mechanical, CPU):** every prompt of the committed certified corpora (M76 stage 4 items, A5 / C89 sets, the
   tg1 / tg2 sessions' recorded request shapes where reconstructible) tokenized both ways: identical ids for every prompt
   without literals; the affected prompts listed (today's scan of the recorded agentic sessions: 4 of ≈ 4 090 session exports,
   all model-emitted `<tool_call>` tags in assistant content — expected unaffected by scope 1).
3. **Served smoke:** through `mlx-serve` as it ships, a quoting request's served `prompt_tokens` equals the new count, the
   reply shows no fake-turn artefact, and a real image request is unchanged.

## Regression set

Fork tests covering prompt construction and serving: `test_prompt_utils*.py`, `test_server.py`, `test_generate.py`,
`test_chat_request_contracts.py`, `test_prompt_end_retention.py`, the APC and serial-APC files, the vision tests; the fork's
`dev/ci.py`.

## Non-goals

Changing chat templates; escaping or rewriting the user's visible text; tokenizer-level defaults outside the served prompt
path (offline tools may keep today's behaviour); M87's own work.

## Open questions (designer's recommendation each)

- O1. Resolved by the step-back: replayed assistant content is text (scope 1).
- O2. System messages: external text (split). Rec: split. Counterpoint: an operator might rely on special tokens in a system
  prompt deliberately; none in the shipped configs (to be verified).

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: provenance through rendering (no flag or regex can tell identical spellings apart once flattened); the clean fast path
(identity by construction); an ordinary encoder bypassing all added tokens over maximal runs; quoted media spellings kept away
from the processor's expansion; one encoder for generation, counting, retention and cache keys (retention boundary from the
actual common id prefix, the dummy-turn location from its structural span); replayed assistant content as text; per-revision
profiles, V first. Recorded (pre-existing, not in scope): the request normaliser strips inline thinking markup from visible
assistant content before rendering. Candidates with less complexity, declined: escaping (changes the text the model sees and
still needs provenance); template annotations (a template change, excluded by the settled constraints — the long-term simpler
contract if templates ever become ours to edit); registry-wide day-one coverage (relaxed to audited profiles, V first).
