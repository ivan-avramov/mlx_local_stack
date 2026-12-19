# R1 served identity: does the release change what each served model answers?

Version 0.3.1 (2026-12-18, designer, session 42; v0.3.1: a cache-hit fixture is never attributed (checker delivery 2); v0.3: verdicts judged per fixture, the tool-call digest, the task model's served path — checker delivery 1; v0.2: two full-length fixtures per model (C473); four-eyes LIGHT — a benchmark instrument, off the served data path; its verdicts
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
them (`mlx-vlm` `4cd6fd40`, `mlx-serve` `19159d1`), nothing else; `r1` — both gitlinks to the release candidate (default
`mlx-vlm` `91c32f4b`, `mlx-serve` `1b1c4fe`: fork `main` with upstream MLX-VLM 0.8.4, M87 stage 1 and quoted-special-tokens
delivery 1), nothing else. The registry file is byte-identical in both arms. The later special-token profiles change no clean
prompt by construction (spec `s40-special-token-literals.md` criterion 2, proven on CPU by `recertify_request`); a candidate
with them may be served as a further `r1` arm with the same fixtures. A proof step records the arms' git facts (one parent,
exactly the two gitlinks differ) before any router starts. Each arm is served by a lean router as `m86_w4_served` does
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
