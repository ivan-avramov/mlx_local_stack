# M86 W4 served acceptance (A1–A4): a small served instrument

Version 0.1 (2026-12-11, designer, S37; four-eyes LIGHT — a benchmark instrument, off the served data path; its results gate the
operator's adoption call for `tq4_exact_verify_below`). Authority: C433 / C438; spec `docs/specs/s37-m86-w4-gated-verify.md`
§Acceptance A1–A4 and §Status.

## Goal

Show, through the stack as it ships (registry → mlx-serve → worker, HTTP on 127.0.0.1:8000), that the registry key gates the worker
and that served generations behave as the construction promises: below T, V_T's token streams equal X's; from a prompt at or above T,
V_T's equal V's; a reused prefix routes its first block by the reused length.

## Arms

Three stack worktrees, each a local commit of `main` that changes only (i) both gitlinks to the accepted W4 fork commits
(`e16f79c3`, `19159d1`) and (ii) for X: V's entry `tq4_attention: m72_exact`; for V: nothing else; for V_T: V's entry
`tq4_exact_verify_below: 65536`. A proof step records the arms' git facts (one parent, the exact file and field differences) before
any router starts. Each arm is served by a lean router (`MLX_VLM_CACHE_SESSION_MAX=1`, no OWUI, `APC_ENABLED` absent), launched via
`scripts/clean_agent_env.sh`, ownership verified (M50 rules), stopped via `scripts/stack_stop.sh`, `:8000` verified free between arms.

## Fixtures (frozen before any router, hashed)

Prompts from the fixed corpus construction of the W2 / W4 spikes (code slice + question, thinking on), at ≈ 1.5K (X's short-block
branch: first query length ≤ 2048), 8K, 32K, T − 8K (≈ 57K), T + 4K (≈ 69K) and 128K; deployed sampling (`params_for(...,
profile="deployed")`), an explicit per-fixture seed (`rowschema.sample_seed`), `max_tokens` 512, a fresh session id per request. A4: a
two-request session — request 1 a prompt of T + 4K, request 2 the same messages plus a short user turn (the reused prefix > T).

## Measurements (per arm, per fixture)

Response text and reasoning text digests (sha256 of the raw fields) plus the token count; the worker's `/health` route counters
before and after the request (the delta is the request's routes); the runtime report (`tq4_attention` mode, `exact_verify_below`);
a same-arm repeat of every fixture (the determinism control).

## Acceptance

- A1: the V_T arm's runtime report shows `exact_verify_below: 65536`; the ≈ 8K request's delta holds X's verify routes
  (`d2_verify` / `per_query:short`) and `gate:exact`, no `mma`; the ≥ T requests hold `mma` and `gate:v1`, no `d2_verify`.
- Determinism control: every fixture's repeat on the same arm has identical digests. If not, the identity checks below are
  reported as not decidable for that fixture (never as a difference).
- A2: for every fixture with prompt + generation below T (incl. ≈ 1.5K), V_T's digests equal X's.
- A3: for every fixture with prompt ≥ T, V_T's digests equal V's.
- A4: request 2's delta on V_T holds only `mma` / `gate:v1` verify routes.
- Transport or HTTP errors abort nonzero (never graded); every receipt records router pid / config sha / worker argv (M50).

## Cost

Build ≈ ½ day CPU (implementer + test-writer, mocked HTTP for the unit tests); runs ≈ 1.5 GPU hours (3 arms × 7 fixtures × 2,
dominated by the 128K prefills).

## Non-goals

Quality grading; speed (S1–S3 done); the C1 crossing leg (the long-context harness, its own run).
