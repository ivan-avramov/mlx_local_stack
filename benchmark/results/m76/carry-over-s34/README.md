# S34-P8 carry-over record

V (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`) output-identity check between OLD = `8caecb90e` (forks mlx-vlm `2e374e05` /
mlx-serve `0555b2fe`) and NEW = exactly the approved merge `64a60315e199a89650fc98cc29761c022921a769` of `origin/main`
`7a153a991` into local `main` (forks `d6ed7843` / `1c3a69f5`).
Rule and checks: `docs/specs/s34-merge-apc-main.md` v1.3. Instrument: `benchmark/bench/s34_carry_over.py`.

## Files

- `requests.json` — the frozen fixtures (every request body, session id, stream flag, idle gap and order, each with its
  sha256; roster sha256). Written once by `freeze`, committed before any arm runs; the runner refuses an uncommitted or
  modified copy.
- `old.json`, `new.json` — per arm and phase (`max1`, `max2`): entry and exit checks, per request the decoded text
  (scrubbed copy) with sha256 digests of the raw response fields (what `compare` decides on), completion tokens, finish
  reason, token ids when returned (`token_ids_source` names the field), timings, draft counters, TQ4 route-counter deltas
  and worker-log evidence (shrink / restore lines with their session); the arm pins (stack head, parents, fork gitlinks and
  checkouts) and the resolved fork package paths.
- `compare.txt` — `compare` output: differing fixtures with first-difference positions, repeat controls, the summary.
- `smoke.json` — NEW-only `runserver.sh` daily-path smoke (written only when `compare` exits 0).
- Router, worker (one fresh INFO log per phase), instrument and stop logs, and the unscrubbed answers (`private/`, never
  published) stay in `$STACK_WORKDIR/m76/carry-over-s34/run-<utc>-<pid>/` (scratch; logs harvest to `evidence`).

## Procedure

1. Freeze (once): `.venv-bench/bin/python benchmark/bench/s34_carry_over.py freeze --prompts-file
   benchmark/results/m76/carry-over/prompts.json --corpus-root <mlx-vlm checkout> --corpus-commit <sha> --out
   benchmark/results/m76/carry-over-s34/requests.json`; commit it.
2. Run (detached): `benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh <old-worktree> <new-worktree>`.

## Fixtures

- `max1` (router at `MLX_VLM_CACHE_SESSION_MAX=1`): A1 math and A7 tg1 first turns from the C393 prompts file; A5 code
  prompts at 30 000 / 120 000 / 500 000 characters, 2 per length, from the corpus commit's `*.py` blobs. Each sent twice
  (first, repeat control) on its own session id; temperature 0, seed 0, `max_tokens` 1024, thinking as deployed.
- `max2` (router at `=2`): session S1 (non-streamed continuation: turn 1, then turn 2 after a 10 s idle with a fixed
  assistant echo) interleaved with session S2 (streamed tool call, then a fixed tool-call + tool-result replay). The block
  runs twice on fresh session ids (repeat control).

## Exit codes

`compare`: 0 identical, 3 differences (to the operator; nothing is pushed; token ids on one arm only count as a difference),
2 roster / request-sha / arm-check / runtime-slice refusal, a roster missing a pre-registered fixture, or two arm files of the
same stack (equal head or fork gitlinks). Runner: `compare`'s status when nonzero; 0 only when `compare` is 0 and the smoke passed; 10–17 setup, arm, stop or
smoke failures (listed in the script header).
