# M86 W4 served acceptance (A1–A4): a small served instrument

Version 0.2 (2026-12-11, designer, S37; v0.1 + the four-eyes step-back research (GPT-6.2 Sol High, `$STACK_WORKDIR/reviews/s37/w4served-stepback/sol.out`); four-eyes LIGHT — a benchmark instrument, off the served data path; its results gate the
operator's adoption call for `tq4_exact_verify_below`). Authority: C433 / C438; spec `docs/specs/s37-m86-w4-gated-verify.md`
§Acceptance A1–A4 and §Status.

## Goal

Show, through the stack as it ships (registry → mlx-serve → worker, HTTP on 127.0.0.1:8000), that the registry key gates the worker
and that served generations behave as the construction promises: below T, V_T's served responses equal X's; from a prompt at or
above T, V_T's equal V's; a reused prefix routes its first block by the reused length. **Level of the identity claim: served response
identity** — sha256 of the raw reasoning and content fields, completion token count and finish reason. The chat API returns no
generated token ids, so literal token identity is not observed here; the offline teacher-forced bit-identity (I1 / I2) backs it.

## Arms

Three stack worktrees, each a local commit of `main` that changes only (i) both gitlinks to the accepted W4 fork commits
(`e16f79c3`, `19159d1`) and (ii) for X: V's entry `tq4_attention: m72_exact`; for V: nothing else; for V_T: V's entry
`tq4_exact_verify_below: 65536`. A proof step records the arms' git facts (one parent, the exact file and field differences) before
any router starts (a small W4-specific runner; the S34 instrument stays unchanged). Each arm is served by a lean router (`MLX_VLM_CACHE_SESSION_MAX=1`, no OWUI, `APC_ENABLED` absent), launched via
`scripts/clean_agent_env.sh`, ownership verified (M50 rules), stopped via `scripts/stack_stop.sh`, `:8000` verified free between arms.

## Fixtures (frozen before any router, hashed)

Prompts from the fixed corpus construction of the W2 / W4 spikes (code slice + question, thinking on), at ≈ 1.5K (X's short-block
branch: first query length ≤ 2048), 8K, 32K, T − 8K (≈ 57K), T + 4K (≈ 69K) and 128K; deployed sampling (`params_for(...,
profile="deployed")`), an explicit per-fixture seed (`rowschema.sample_seed`), `max_tokens` 512, a fresh session id per request. A4: a
two-request session — request 1 a prompt of T + 4K, request 2 the same messages plus a short user turn (the reused prefix > T).

Mechanics adopted from the step-back research: preload through `POST /v1/models/load` (a missing worker health is never a zero
baseline); generation through :8000, counters from the worker's own `/health`; each request bracketed by health snapshots and the
router's worker status — a changed worker pid, a regressing counter, a malformed response or a transport error aborts the attempt
without a verdict. Cold fixtures require `cached_tokens == 0` and positive MTP engagement; the short fixture must show
`per_query:short`; generation + verify lookahead stays well below T on the below-T fixtures. A4 uses an explicit `x-session-id`:
turn 1 primes a T + 4K prompt, turn 2 (frozen continuation) must report `cached_tokens > T`, with its uncached suffix + generation
far below T.

## Measurements (per arm, per fixture)

Response text and reasoning text digests (sha256 of the raw fields) plus the token count; the worker's `/health` route counters
before and after the request (the delta is the request's routes); the runtime report (`tq4_attention` mode, `exact_verify_below`);
a repeat of every fixture **in a second, independent worker process** of the same arm (unload / load, pid changed; the A4 pair
replayed together from an empty session) — the determinism control.

## Acceptance

- A1: the V_T arm's runtime report shows `exact_verify_below: 65536`; the ≈ 8K request's delta holds X's verify routes
  (`d2_verify` / `per_query:short`) and `gate:exact`, no `mma`; the ≥ T requests hold `mma` and `gate:v1`, no `d2_verify`.
- Determinism control: every fixture's repeat in the second worker process of the same arm has identical digests. If not, that
  fixture is INCONCLUSIVE for gate attribution (never a pass, never retried until it agrees).
- A2: for every fixture with prompt + generation below T (incl. ≈ 1.5K), V_T's response digests equal X's (stable repeats + equality
  = PASS at the response level; stable repeats + difference = FAIL).
- A3: for every fixture with prompt ≥ T, V_T's digests equal V's.
- A4: request 2 reports `cached_tokens > T`; its delta on V_T holds `gate:v1` / `mma` and no `gate:exact` or exact verify route.
  (An all-V delta shows every eligible decision was V; the first block's numeric length is covered by the offline length tests.)
- Transport or HTTP errors abort nonzero (never graded); every receipt records router pid / config sha / worker argv (M50).

## Cost

Build ≈ ½ day CPU (implementer + test-writer, mocked HTTP for the unit tests); runs ≈ 1.5 GPU hours (3 arms × 7 fixtures × 2,
dominated by the 128K prefills).

## Non-goals

Quality grading; speed (S1–S3 done); the C1 crossing leg (the long-context harness, its own run).
