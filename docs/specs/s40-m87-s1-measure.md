# M87 stage 1 — the measurement instruments (criteria 2–4 of `s40-m87-s1-lazy-compaction.md`)

Version 0.2.7 (2026-12-17, designer, session 41; four-eyes LIGHT: benchmark instruments, no serving change — L16). v0.2.7:
the operator's ruling on the review-cap table (C465) — "v0.2.7 rules" below, on top of v0.2.6. v0.2.6:
the panel verify (round 2 of 3, `$STACK_WORKDIR/reviews/s41/m87s1-instr-r2/`) — "v0.2.6 rules" below, applied on top of
v0.2.5 (L28). v0.2.5:
the outside panel review (round 1 of 3, GPT-6.2 Sol High + GLM 5.2 High, `$STACK_WORKDIR/reviews/s41/m87s1-instr-r1/`) —
see "v0.2.5 rules" below; they override earlier wording where they differ. v0.2.4:
the certified chain (L24): the exact restored-boundary bound includes the source's retained history rendering of its carried
reply; I3 builds media-free chats instead of replaying S35's bodies. v0.2.3:
the I2 smoke on `new2` (L23): render with the served template kwargs; carry `content` only; converging turns; measured
pressure inputs. v0.2.2:
multi-turn bodies carry the served reply (not a fixed echo); pressure-fixture inputs fixed from the L22 previews. v0.2.1:
I2 records per-request prefill / decode rates (descriptive; stage 1 residual R6). v0.2: the
step-back research (GPT-6.2 Sol High, `$STACK_WORKDIR/reviews/s40/m87s1-measure-research/`) — see "Step-back". Measures the
M87 stage 1 fork candidate against its specification v0.3.2, criteria 2 (transient bound), 3 (served transparency and
identity) and 4 (threshold gate, capacity). Reuses the M86 W4 served instrument (`benchmark/bench/m86_w4_served.py`: arm
worktrees, `Live`, frozen fixtures, served-response identity) and the C1 in-process loaders
(`benchmark/spikes/m86_w4_c1_drift.py`).

## Goal

Stage 1 claims that compaction and layer-by-layer restore change no output, keep their transient within one layer's used slice
plus 64 MiB, and keep the worker under its configured memory threshold — on V as it ships. Solving it means three instruments
that run the candidate on V on this box and return a verdict by rules frozen before any run: an in-process transient check
whose known positive (today's whole-cache restore) visibly fails the bound; a served comparison through `mlx-serve` of the
candidate against itself without conversions and against today's stack; and a capacity run that gates the threshold and
records the numbers stage 3 and the README need.

## Arms (each a stack commit in its own worktree under `$STACK_WORKDIR`, one local commit on the base)

- `old` — today's forks (`mlx-vlm` `4cd6fd40`, `mlx-serve` `19159d1`); registry unchanged.
- `new1`, `new2`, `new4` — the stage 1 fork commits (pinned shas, recorded); V's entry gains `apc_max_hot: 1` / `2` / `4` and
  `apc_memory_limit_gb: 45` / `45` / ample (the device working set). Nothing else differs (proved from git facts, as
  `m86_w4_served prove-arms`).
- Every served arm runs with the serial-APC environment (`APC_ENABLED=1`, `MLX_VLM_SERIAL_TEXT_APC=1`,
  `APC_DEFAULT_TENANT=<label>`, `APC_DISK_ENABLED=0`) passed by the launcher, recorded, and checked against the worker's own
  `/health` `apc` block before the first request; `MLX_VLM_CACHE_SESSION_MAX=1`; lean router; M50 ownership as W4.

## I1 — transient (criterion 2), in-process

`benchmark/spikes/m87_s1_transient.py` on the `new` fork, V loaded in-process from its registry entry (TQ4) and once with a
native-fp16 KV layout of the same weights. For boundaries ≈ 32K, 128K, 255K tokens (frozen code-corpus prompts, C1's
builder, sized with V's tokenizer), prefill a real cache, then measure through the candidate's served conversion path
(`SerialSlotPool`; helpers `measure_conversion` / `MemoryWindows` where the pool calls them): compaction with release;
scope 2's compaction that keeps the slot; expansion of a parked entry; expansion of an interior checkpoint. The known positive:
today's `_clone_prompt_cache_for_apc(…, min_capacity_tokens=cap)` on the same checkpoint, the source unlinked inside the
window. Verdict per spec criterion 2 (bounds, steady-state deltas, post-clear drop; void known positive → the run stops).
Layer sizes for the bounds are computed by the instrument from the cache objects, never taken from the candidate's own
allowance. Checkpoints at the three cuts are independent materialised hybrid checkpoints (recurrent state and metadata at the
cut), from one prefix ladder where the real capture path yields them, else separate prefills; destructive trials use copies
kept outside measured residency. Before any weights load, an allocator calibration on the pinned MLX: a known-value
allocate / reset / free / clear sequence, and a resident spike invisible at both window edges that the threshold readout must
catch (else I3's gate is void). After each window and `mx.clear_cache()`: the active delta and the expected ownership (which
objects still hold the source). **3(b) here:** OLD and NEW code each restore an independent copy of one materialised TQ4
checkpoint; used packed KV, recurrent state, metadata, offsets and floor compared; then the same continuation sampled with
deployed settings, the same seed and MTP engaged, **token ids** compared (strict token identity lives here; the served API
exposes none). Records: per (layout, boundary, kind) the window record, the per-layer bytes, the bound and the margin.

## I2 — served transparency and identity (criterion 3)

`benchmark/bench/m87_s1_served.py`: `freeze` writes the schedule (spec criterion 3's cases, deployed sampling, recorded seeds,
token counts from V's tokenizer; the crossing turn placed by the frozen T); `run --arm` serves one arm twice (the repeat
control) through `Live`; `compare` judges. Identity is served-response identity (sha256 of the raw reasoning and content
fields, completion tokens, finish reason — the chat API returns no token ids), as W4. Per request recorded: route, restored
boundary and its prefix fingerprint, `cached_tokens`, the prefill partition, the `apc_memory` report (windows, losses with
victim fingerprint and reason), tool-call / result fields, and the per-request prefill and decode rates as the worker reports
them (descriptive only: `old` vs `new*` rates on the same requests, reported with the run's order and power state, never a
latency claim — stage 1 residual R6, the allocator-cache limit lowered during serial requests). **Expectations** are a frozen, reviewed per-request per-arm table
written at `freeze` from each policy and the templated prefixes — never a second implementation of the policy, never learned
from the run being judged; pressure fixtures are sized from the policy's byte budget so the warm drop actually occurs.
**The exact bound (v0.2.4):** a request's restored boundary is at most its longest common prefix with any earlier request of the
same case and process **or with that request's retained history rendering** (its messages + the carried reply rendered as
history, as the server's canonical retention stores it) + the 64-token slack. **Rendering = the server's:** the driver templates with the same kwargs the worker applies (the deployed `reasoning_effort`
the worker defaults to when a body omits it — `medium` for V — and the server's per-message normaliser); token parity on
every row is the check. **Multi-turn bodies carry the served reply's `content` and tool calls, not its reasoning** — what the
server's canonical retention renders (it strips thinking: clients echo `content`; an empty content is not retained); turns ask
for short, converging answers and the reply budget lets them finish (`finish_reason` `stop` with non-empty content); a
continuation whose source reply hit the budget or came back empty is no control (its comparisons INCONCLUSIVE, recorded).
Earlier wording: **Multi-turn bodies carry the served reply:** a chat's next turn appends the assistant message exactly as the arm served it
(content and tool calls), as real clients do — a fixed echo would sit below the retained
boundary and force scope 2's compaction on every arm; bodies are therefore built per arm from its own responses, the frozen
part is the user / tool text and the seeds; a request is compared across arms only when its whole history is identical on
both. **Pressure inputs** (from the L22 previews on V): a chat's warm footprint ≈ 70 KB per prompt token (measured on the
`new2` smoke: interior checkpoints 43–49 KB, a parked entry ≈ 24 KB per token); the warm budget at 45 GB and `max_hot 2` =
22.24 GB (the worker's own report; the L22-based 8.6 GB estimate was wrong) (limit − active after load ≈ 24.8 GB − two floors − the 1 GiB reserve, read from the
worker's `/metrics` `server.apc.serial` at run time and recorded); the freeze takes both as inputs and records them.
The `new4` control proves zero conversions on every request it serves as a control (an edit's scope-2 compaction happens
whatever the limit: such requests are not transparency controls). Rules: (a) `new1`, `new2` vs `new4`: identical wherever
both served the request from the same boundary; (b) the same-checkpoint check is I1's (one materialised checkpoint restored
by old and new code: equal bytes, equal continuation); (c) `old` vs `new*`: identical on every request with equal route,
boundary and prefill partition (≥ 8 such requests in the schedule, checked at `freeze` by a dry route model and again on the
records); a `new*` request reusing less than `old` must carry a loss naming the chat and reason; `bypass` anywhere voids the
run. Empty or undersized comparison sets never PASS (a set below its frozen minimum is INCONCLUSIVE); a limited `new*` arm
needs at least one real converted-vs-unconverted witness to pass (a). The cancel case is a served smoke (route after the
cancel, the expected loss or preservation, worker cleanup before the next request); its exact semantics are criterion 1's
hermetic tests. A within-arm repeat difference makes the affected comparisons INCONCLUSIVE, never PASS.

## I3 — threshold and capacity (criterion 4)

**v0.2.4:** S35's committed bodies are not replayed — one contains literal media placeholder tokens (`<|image_pad|>`,
`<|vision_start|>`; S35's corpus is mlx-vlm's own source), which the worker's media guard turns into an APC-ineligible request
(served cold, no route line). The two-chat phase uses S35's sizes, structure and session headers with fresh corpus windows whose
token ids contain no media placeholder token of V's config (checked with V's tokenizer at freeze; refuse otherwise).

Five cold ≈ 255K prefills: the three-chat run extends the exact two-chat phase on `new2` after that phase is recorded.

`m87_s1_served.py capacity` on `new2` and `new1` (45 GB): S35-P2's two ≈ 255K chats (turn 1 each, then turn 2 each), and a
three-chat run on `new2`. **Gated:** every window's total-resident upper bound (the `apc_memory` field) ≤ the limit, no OOM, no
transport error, one worker pid throughout. **Recorded:** per-window peaks, hot / warm / duplicate bytes, switch cost (wall
time of the conversion windows), reuse (`cached_tokens` / turn-1 prompt ≥ 99 % or `inconclusive` with its reason).

## v0.2.5 rules (panel round 1; each test-first)

- **Inputs, not JSON (I2).** Within-arm repeats, cross-arm history equality and reuse-shortfall comparisons key on the recorded
  sent token ids (bodies that differ only in fields the template does not render, e.g. a server-generated tool-call id, are the
  same input); the raw body digest stays recorded for provenance, and the non-rendered controls (seed, sampling, max tokens)
  are compared separately. `compare` refuses (rc 2) when V's tokenizer is missing or does not reproduce every recorded sent id
  list, from the CLI and the library entry alike — no prompt-only fallback.
- **The exact bound is the worker's retention (I2).** The retained history rendering is reproduced as the worker computes it
  (`messages + assistant(content) + user(".")` with the generation prompt, sliced at the dummy user turn; thinking stripped,
  content stripped of newlines); a reply with tool calls or empty content has none (the worker retains none). No credit for an
  earlier request's generated span (its ids are not observed); a cancelled request contributes its sent ids only.
- **What is observed (I2).** The served worker reports the restored boundary length, never the restored tokens: the recorded
  hash is `expected_prefix_sha256` (the driver's prompt slice at that boundary), labelled so; restored-content identity rests on
  I1's in-process check and served output identity.
- **Witnesses (I2 rule (a)).** A transparency witness is a compared request whose output consumed converted state (a completed
  `restore` window in that request, or a live route on a slot expanded earlier, at a boundary equal to `new4`'s); a request
  that only compacted another chat is a separate check. A required control that is lost from the compared set (it converted on
  `new4`, or is missing) blocks PASS.
- **Loss attribution (I2).** A reuse shortfall is explained only by a loss of that chat's state recorded after the request
  that last stored it and no later than the miss; otherwise it is reported unattributed (never an explained shortfall).
- **Digests and scrub (I2 / I3).** Record validation recomputes every identity digest from the stored reply; a scrubbed reply
  field is flagged and its digest taken from the unscrubbed text at capture (the flag recorded); corrupted records refuse,
  differing responses FAIL identity — separate tests.
- **Attribution and transport (I2 / I3).** Route line, response and memory report are joined by request id wherever exposed
  (ambiguity aborts); a cancel needs affirmative evidence the client closed at the intended cut; an EOF before the cut without
  a finish is a transport fault (abort); a cleanup timeout aborts before any retry.
- **Runtime binding (I2 / I3).** Preflight records and checks, per arm, the resolved import path and revision of `mlx_vlm` /
  `mlx_serve` in the arm's interpreter (inside the arm worktree's submodules) and the worker's full argv against the
  registry-derived expectation (equal across arms but for the stated keys; prefill step size, KV and drafter settings
  included). I3 rechecks ownership and pins at exit, as I2.
- **I3 fixtures and evidence.** The runner validates the frozen roster's media-free proof, session layout and sizes rendered with
  the deployed template kwargs, and served `prompt_tokens` equal to the frozen counts, before gating. A request's window set
  must run contiguously from `admission` to `retire` with every field present (`cache_limit` included); otherwise its gate
  cell is INCONCLUSIVE. The calibration is bound to the tested runtime (MLX version and the I1 run that produced it). Each
  window reports active peak, cache allowance and the upper bound separately. Switch cost is the conversion windows' own wall
  time (the worker's window durations, L25); request-level times stay descriptive.
- **I1.** The known positive counts only from a completed, fenced restore window with the source released; a failed fence is
  INCONCLUSIVE (a measurement failure), not a candidate FAIL. The calibration's threshold-readout check requires
  `resident_bound ≥ start + cache limit + spike − tol`. 3(b) compares used tensors bitwise (byte views), and the record proves
  the OLD reference — `_clone_prompt_cache_for_apc` and every function and class it reaches — is source-identical to the OLD
  pin (else the run refuses); the continuation runs the shipped generator on both legs (it isolates the restore).
- **Reproducibility.** Every verdict records its own script sha, each judged record's sha and `instrument_sha256` (a record
  from another instrument version is reported in the verdict), and the schedule, id sidecar and capacity roster are committed
  beside the records.

## v0.2.6 rules (panel round 2; each test-first)

- **Required windows (I3, I2).** Beyond contiguity: a request whose route line reports `prefill_tokens > 0` has a `prefill`
  window, one with `completion_tokens > 0` a `decode` window, one whose route restored from a parked / interior entry a
  `restore` window; window kinds appear in the scope-7 order. A missing required window makes the cell INCONCLUSIVE (never
  PASS). A row whose served `prompt_tokens` differs from its frozen count is not judged by the gate (INCONCLUSIVE, recorded).
- **Capacity workload (I3).** The roster is bound to S35-P2's registered shape (two chats ≈ 255K, the three-chat phase,
  sizes within the frozen tolerance of the S35 targets, never self-declared targets); before launch the runner re-renders
  every body with V's tokenizer and the deployed kwargs and re-checks the media proof and the counts (refuse on any
  difference).
- **Controls and witnesses (I2 rule (a)).** Every required control of the frozen (a) set must be in the compared set (a
  required row reported-not-compared blocks PASS). Witnesses are only requests with a completed `restore` window of their
  own; `freeze` predicts witnesses by the same definition.
- **Loss attribution (I2).** A loss explains a reuse shortfall only when it names that chat, is recorded after the request
  that last stored that chat's state and no later than the miss, and its boundary is ≥ the boundary OLD (or the reference arm)
  reused for that request; otherwise the shortfall is unattributed.
- **Request ids (I2, I3).** The response's own id (the chat API `id` = the worker's `serial_request_id`; `X-Request-ID` on a
  stream) is captured and must equal the route line's and the memory report's request id; a missing or duplicated id in any
  source aborts. Cancel cleanup is awaited for that id.
- **Runtime (I2, I3).** The listener's executable (the worker pid's resolved executable path) must be the arm's virtualenv
  interpreter that the probe ran; normalised worker argv is equal across `new*` arms except `--apc-max-hot` /
  `--apc-memory-limit-gb` (enforced); every verdict-producing path, transport faults included, runs the exit M50 and pin
  checks.
- **Rendering provenance (I2).** The tokenizer's revision equals the schedule's frozen revision (library and CLI); each
  record's fork pins equal the arm proof's; a reached dependency that cannot be resolved makes the rendering-identity check
  refuse; a restored boundary or `cached_tokens` above the request's own prompt length FAILs regardless of the slack. A
  reply with a scrubbed field contributes no retained rendering (comparisons that need it are INCONCLUSIVE, recorded); reply
  fields are captured as separate response fields, never split out of one text.
- **I1 reference proof.** Dependencies resolve at both pins (OLD's own bindings included) and the shipped cache types'
  methods are walked explicitly; an unresolved dependency refuses; the proof is checked before 3(b) is graded; per-leg MTP
  counters (drafted / accepted) are recorded where the generator exposes them, and a leg with zero accepted drafts is
  INCONCLUSIVE.
- **Switch cost.** A request with no or an incomplete memory report has switch cost `unavailable`, never 0.

## v0.2.7 rules (C465; each test-first, checker-verified, no further panel round)

- **Legal resume (12a).** After a `compact` / `restore` window the interrupted phase's window may resume (`admission →
  compact → admission`, `prefill → compact → prefill`, …); otherwise the scope-7 order. Tested on the archived S40
  `capacity/two/B/t1` sequence unmodified.
- **Window ordinals (12).** Where the worker reports window ordinals and a count (the fix-round-6 fork), a gap, a repeat or a
  count mismatch makes the cell INCONCLUSIVE; on a pin that reports none the record says `ordinals: unavailable`.
- **Faults (Sol "Additional").** A setup or observation failure (before a measured request reaches the worker, or reading
  telemetry after it) aborts with no verdict, the item rerun; FAIL only on an evidenced worker transport failure or OOM during
  a measured request.
- **I1 (Sol 1).** MTP engagement (accepted drafts > 0 on both legs) is checked before continuation ids are graded; tensor
  identity is graded on its own; module-level assignments and re-exports of reached names compared at both pins.
- **Rendering proof (Sol 4).** `binding_differs` makes the rendering-identity check refuse; the over-prompt check runs on every
  row whether or not its retention bound is computable.
- **Ids (Sol 9).** Every request id in the bracket (stderr memory lines, data chunks, route lines) is validated; a data chunk
  without an id aborts; the cancel terminal record is found by the request id, with the pre-request id set detecting stale or
  duplicate entries.
- **Venv (Sol 10).** The worker's loaded native libraries (`lsof -p` text entries) must lie under the arm's `.venv`; argv
  compared with the per-worktree paths normalised (the prefix before `--model` included).
- **Switch cost and replay (Sol 13).** Switch cost uses the gate's completeness checks; the schedule, id sidecar and capacity
  roster are committed beside the records.
- **Witness controls (Sol 6).** `freeze` names the specific direct-restore controls with a common boundary for `new1`, `new2`
  and `new4`; a shorter restore does not satisfy the prediction.
- **Reuse shortfalls (Sol 7, step-back; the operator's relaxation of criterion 3(c)).** The driver parses the worker's own
  store lines (`store=1 boundary=… phase=…`) and loss records; a shortfall is gated (FAIL) only when those events show the
  chat's state stored and no loss covering it; otherwise it is reported descriptively as `unattributed` with the events
  listed.
- **Residual (Sol 8).** A scrubbed reply marks later cells of its case INCONCLUSIVE (recorded).
- **I3 reuse is labelled (C464).** The capacity run's reuse numbers are recorded as `non-representative (fresh ≈ 255K
  prefills, fixed echo)`.

## Run rules

Quiet box, 140 W AC, battery ≥ 80 % at start (logged every tick); a watcher (`bench_watch` or equivalent) logs progress, ETA,
errors and power every five minutes; detached launches with a notifying waiter; I1 before I2 / I3 (a void instrument stops
the chain); idle ≥ 10 minutes between served arms; never beside a gate run. Estimated GPU time: I1 ≈ 45 min, I2 ≈ 2 h, I3 ≈
1 h.

## Acceptance criteria (instrument)

Offline sensitivity first: `compare` on mutated records (one digest changed, a required row deleted, an equal-length wrong
prefix fingerprint, both arms cold, an empty set, a late cancel, a cache spike invisible at both edges) never returns PASS.

Hermetic tests (fakes, no GPU): arm proof refuses any registry or gitlink difference beyond the stated keys; `freeze` refuses a
schedule without ≥ 8 equal-route requests or without each criterion-3 case; `compare` returns PASS / FAIL / INCONCLUSIVE per
rule on scripted records, incl. a `bypass` void, a repeat difference, a reuse shortfall with and without a loss record; I1's
verdict on scripted window records incl. the void known positive; I3's gate on scripted reports at, below and above the limit;
every transport / ownership fault aborts nonzero. A `--limit 5` smoke on the GPU before the full runs.

## Non-goals

Latency claims; the 64 GB box; the legacy-cache comparison (stage 2); changing the candidate.

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: in-process strict token identity for 3(b) and served response identity elsewhere (the served API and the OLD pin
expose no token ids; no patched OLD); the frozen per-request per-arm expectation table; the zero-conversion proof for `new4`;
budget-sized pressure fixtures; empty / undersized sets never PASS and the offline mutation checks; the allocator calibration
with an edge-invisible spike; ownership after clear; five cold prefills. To the operator (relaxations of the stage-1
criteria): the served cancel case as a smoke with its semantics proven hermetically; optionally, criterion 3(c) as a small
frozen OLD/NEW compatibility probe at known matching checkpoints instead of the full schedule (saves OLD's long stress
replays; gives up the OLD-relative reuse guarantee on edits and pressure).
