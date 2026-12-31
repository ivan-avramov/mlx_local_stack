# R1 served identity: does the release change what each served model answers?

Version 0.4.4 (2026-12-25, designer, session 45; v0.4.4: a candidate may move one fork alone, the arms then differ in exactly that gitlink; v0.4.3 (2026-12-22, session 44): a base that has `recertify_request` (every release since R1) serves its new ids, so its quoted count is its own new-id count; the instrument now also compares R1 with a later release; v0.4.2 (2026-12-18, session 42): panel round 2 (`reviews/s42/r1id-change-r2/`) — provenance of the instrument and its oracles; v0.4.1: the long fixture literal-free and a `quoted` fixture — the V smoke's long prompt quoted 66 special-token spellings, L55; v0.4: panel round 1 (`$STACK_WORKDIR/reviews/s42/r1id-change-r1/`) — served-code and configuration proof, a carry-over decision separate from the observed match; v0.3.1: a cache-hit fixture is never attributed (checker delivery 2); v0.3: verdicts judged per fixture, the tool-call digest, the task model's served path — checker delivery 1; v0.2: two full-length fixtures per model (C473); four-eyes LIGHT — a benchmark instrument, off the served data path; its verdicts
decide which certifications carry over to the R1 bump). Authority: C468 (3), C469; template: `docs/specs/s37-m86-w4-served.md`
(the M86 W4 served instrument, `benchmark/bench/m86_w4_served.py`); fixture policy after C77 / C84.

## Goal

For every model the shipped registry serves, show through the stack as it ships (registry → mlx-serve → worker, HTTP on
127.0.0.1:8000, APC off, as the daily driver serves today) whether release R1 changes its served responses on its certified
prompt shapes. A model whose responses are identical carries its certifications over to the bump; a model with a difference
gets targeted recertification of the affected axes (listed by the verdict) before the bump. **Level of the identity claim:
served response identity** — sha256 of the raw reasoning, content and tool-call fields, the completion and prompt token counts
and the finish reason (the chat API returns no token ids). Identity under the stated `max_tokens` caps, plus two full-length generations
per model.

## Arms

Two stack worktrees, each ONE local commit on the base (this repository's HEAD at freeze): `today` — gitlinks as the base pins
them (`mlx-vlm` `4cd6fd40`, `mlx-serve` `19159d1`), nothing else; `r1` — the gitlinks to the release candidate, those that move (at least one) (default
`mlx-vlm` `91c32f4b`, `mlx-serve` `1b1c4fe`: fork `main` with upstream MLX-VLM 0.8.4, M87 stage 1 and quoted-special-tokens
delivery 1), nothing else. The registry file is byte-identical in both arms. The later special-token profiles change no clean
prompt by construction (spec `s40-special-token-literals.md` criterion 2, proven on CPU by `recertify_request`); a candidate
with them may be served as a further `r1` arm with the same fixtures. A proof step records the arms' git facts (one parent,
exactly the moved gitlinks differ) before any router starts. Each arm is served by a lean router as `m86_w4_served` does
(`MLX_VLM_CACHE_SESSION_MAX=1`, no OWUI, `APC_ENABLED` absent, launched via `scripts/clean_agent_env.sh`, M50 ownership
verified before any request, stopped via the arm's `scripts/stack_stop.sh`, `:8000` verified free between arms).

## Models and fixtures (frozen before any router, hashed)

Every model of the registry (today six, the task model included), each exactly as shipped (predictor state, KV settings,
`generation_defaults`). The task model is served as `runserver.sh` serves it (its own server on :8092, launched from the arm
worktree, ownership checked on that listener); its deployed `max_tokens` is 512, so its full-length fixtures run at 512
(labelled) and its long fixture follows its 30K cap. Per model:

- **Certified prompt shapes (C77's policy):** three seeded-random items from each of Math500, HumanEvalPlus, MBPPPlus and the
  prose corpus (12), request bodies built by the harness's own request builder for that bench, sampling
  `params_for(model, profile="deployed")`, an explicit per-item seed (`rowschema.sample_seed`), thinking as deployed: the request carries the
  deployed `thinking_budget` with the `max_tokens` override, as the harness sends it, and the server's resolved budget is
  recorded per fixture (a change between arms is a difference); `max_tokens` 4096.
- **Tool call:** one request with a tool schema whose deployed answer is a tool call (the C84 tool smoke's shape), `max_tokens`
  4096.
- **Vision (vision models only):** one `visionqa_v1` item with its real image, `max_tokens` 4096.
- **Full length:** the first Math500 and the first HumanEvalPlus item again at the deployed `max_tokens` and thinking budget
  (no cap): the natural-stop path, decode positions past 4K and the answer field, which the capped fixtures rarely reach.
- **Long context:** one prompt of ≈ 72K tokens (the W2 / W4 spikes' code-slice construction; `min(72K, cap − 8K)` for a model
  whose cap is smaller), `max_tokens` 512.
- **Literal-free:** no payload of the fixtures above contains a spelling of the model's added / special tokens or its
  processor's media spellings (checked at freeze with the model's own tokenizer; the long fixture's source slices are
  chosen or filtered to satisfy it), so they test numerics, not the quoted-token encoding.
- **Quoted (expected difference):** one short user message quoting every added-token spelling of the model, `max_tokens`
  512. Its prompt tokens must equal `recertify_request`'s today-id count in `today` (its new-id count when that
  release has `recertify_request` itself, v0.4.3) and its new-id count in `r1` (the
  special-token spec's criterion 3, served); a mismatch is DIFFERENT (`quoted-encoding`). Its response digests are a
  diagnostic, never an axis to recertify and never part of IDENTICAL.
- **Sensitivity (known positive, one model):** V's first Math500 item with seed + 1 — its digests must differ from the seed's.

Selection is outcome-independent (`Random` with a recorded seed over sorted unique ids) and recorded with every body's sha256.

## Measurements (per arm, per model, per fixture)

Digests of the raw reasoning and content fields, completion / prompt tokens, finish reason, `cached_tokens` (must be 0: APC
off), the worker's runtime report (`draft_kind`, KV mode) and argv. **Determinism control:** the first five fixtures and the
long one repeated in a second, independent worker process of the same arm (unload / load, pid changed). Each request bracketed
by the worker's `/health` and the router's worker status; a changed worker pid, a transport / HTTP error or a malformed response
aborts the attempt without a verdict (nonzero; the arm's record goes to `<out>.aborted.json`).

## Verdicts (`compare`, per model, judged per fixture)

A fixture is *stable* when its repeat (where it has one) matches in each arm; the model's determinism is shown when every
repeated fixture is stable.

- **IDENTICAL:** every fixture's digests and token counts equal across arms, every repeated fixture stable within each arm.
- **DIFFERENT:** any stable repeated fixture differs across arms, or an unrepeated fixture differs while the model's
  determinism is shown, or any fixture's prompt tokens differ (an input change) — whatever other fixtures show;
  the verdict lists the fixtures, their bench (the axis to recertify), and the first differing character offset of each field.
- **INCONCLUSIVE:** no DIFFERENT fixture, and a repeat is unstable or a precondition fails (`cached_tokens > 0`, a missing
  field); never a pass. Every verdict lists the unstable and the differing fixtures. A fixture that itself reports `cached_tokens > 0`
  is listed but never attributed (a cache hit explains its difference).
- The sensitivity fixture must differ (else the run is INVALID: the instrument cannot see a difference).

## Proof of what was served (v0.4)

- **Served code = proven code:** before any request and again at exit, each arm's submodule checkouts equal the proof's
  gitlinks; the arm environment's installed `mlx_vlm` / `mlx_serve` resolve under that arm worktree's `src/`; the router and
  worker (and the task server) run the arm environment's interpreter; launch environments carry no uv project / environment,
  `VIRTUAL_ENV` or `PYTHONPATH` override (cleared after `.env` is sourced). A mismatch refuses (before launch) or aborts.
- **Served configuration equal across arms:** per model and process, the worker's argv and runtime report (model path,
  predictor kind and model, KV settings) are recorded; a cross-arm difference (beyond the arm's own path prefix) makes that
  model DIFFERENT with reason `configuration`. The task server's argv is the one `runserver.sh` defines at the base (a test
  pins the equality).
- **Bodies:** each row records the sha256 of the bytes actually sent; fixtures record any loader / tokenizer factory used,
  and a run with one is non-certifying.
- **Rows decide:** `compare` derives preconditions from each row's values (never a stored list); the sensitivity pair and the
  repeats that show determinism must be clean rows; every matched observation (process 1 and 2) is compared across arms and
  each difference names its process; digests preserve field presence and JSON value (absent ≠ null ≠ ""); a response with
  no reasoning, no content and no tool call aborts; records made by different instrument versions are refused.
- **Tool coverage:** when `today`'s tool fixture is not a call to the intended tool, that model's tool axis is listed as
  uncovered (not a difference; the operator decides that axis).
- **Thinking budget:** the server reports no resolved budget; the recorded value is the harness's resolution, and the
  clamp code is checked in source between the two pins (unchanged for R1: ratio 0.8, same headroom cap — designer, S42).

## Provenance of the instrument and its oracles (v0.4.2)

- A certifying freeze needs a clean instrument checkout (no uncommitted change under `benchmark/`) and records its commit;
  each run checks the instrument files' hash at start and at exit (a change aborts).
- Certification requires V's sensitivity control; another `--sensitivity-model` is diagnostic only (non-certifying).
- Digests carry the presence and value of every reasoning wire key (`reasoning`, `reasoning_content`), not a first-non-null
  alias.
- The tool axis is covered only when `today`'s call is a `function` call to the frozen tool with every required parameter of
  its schema (baseline only; losing it in `r1` stays a difference).
- The quoted oracle: the probe records its interpreter and the imported module's file, which must lie in the arm's `.venv` /
  `src/`; a quoted PASS needs clean rows (`cached_tokens == 0`).
- The literal-free scan exempts only typed media URL fields (`image_url` / `video_url` parts), and reads media spellings from
  the model snapshot's own processor.
- The workers' runtime reports (`/health`: predictor, KV mode) are compared across arms like argv (`configuration`).

## Carry-over decision (v0.4)

Per model, `carry_over` is true only when its verdict is IDENTICAL, every frozen fixture of the model was observed, the
sensitivity fixture differs, the run is not a smoke and not non-certifying, and every model of the proven registry is in
the records; it names the covered axes (an uncovered tool axis excluded). A smoke compare writes overall `SMOKE` with its own
exit code and never a carry-over; an INVALID run carries nothing over.

## Run discipline

Model-major (one model's `today` then `r1`, so each comparison completes early), a 5-minute watcher (item progress, ETA vs the
estimate, errors, finish reasons, and whether a test suite ran beside the leg — C469: identity legs may run beside CPU-only
suites, recorded per tick), 140 W AC and battery ≥ 80 % at each arm start (recorded; identity is not a rate, so it is recorded,
not a refusal mid-run), a `--limit` smoke that takes one fixture of every kind for one model before the full run (L47).

## Cost

Build ≈ ½ day CPU (implementer + test-writer, mocked HTTP for the unit tests; reuse `m86_w4_served`'s arm, router and M50
machinery rather than copy it). Runs ≈ 9–11 GPU hours (6 models × 2 arms × ≈ 17 fixtures + 6 repeats; dominated by the 4096-token
reasoning generations, the two full-length ones and the long prefills).

## Non-goals

Quality grading (the rows are not graded); speed and memory (stage 3); APC on (M87 stage 3); token-level identity (no token ids).
