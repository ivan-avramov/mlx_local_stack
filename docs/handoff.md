# Handoff — 2026-12-13 (session 38 → 39: C432 widened gate PASS; C448 provenance fix built; M86 W4 C1 spec accepted)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C451**; lead calls next **L12**. Standing authority C394 / C398 / C400 / C401 / C403.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
and every declined blocker / major of a review. Every push needs its own word. Reply format: the global `~/.config/AGENTS.md`.
Four-eyes: specs state supported conditions + threat model; adopt only findings that fail under them (memory `four-eyes-judging-bar`).
Every detached launch gets a notifying waiter. **Gate launches source the machine config** (`set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a`;
L9: without it `POLYGLOT_DIR` / `NLTK_DATA` are unset and 8 tests skip), PATH = the operator's + `$HOME/.orbstack/bin`, via
`scripts/clean_agent_env.sh`; 140 W AC, battery ≥ 80 %. Template: `$STACK_WORKDIR/gate-widen/validation7/queue.sh`.

## In flight (check first)

- Nothing running. C432 validated (L11): widened PASS + serial reference MATCH on `e0986fdb2`. Pushed 2026-12-13 under C449 (2) /
  C450: `main` `e205908ce..e0986fdb2` (level full) then `..e9689595a` (docs-only); `evidence` `e8b3f9189..37003f4ce` (data-only).
  Commits after `e9689595a` are local (docs-only; a push needs its own word).

## What session 38 did

- **C432 widened gate: first PASS** (`fe87e69a9`, 16 workers, 90.6 min wall: parallel 458 modules / 1 101 s, serial 288 / 3 965 s;
  22 942 tests; skips = the baseline). Path there, each a recorded lead call: L4 (census of every real host process call in the
  parallel lane → 58 modules serial: `proc_guard` and the provenance name scans), L5 (lane drain crash on psutil's macOS
  SystemError → fixed, fail-closed), L7 (52 modules running the chain runner with sub-second test timers → serial class e),
  L8 (Apple Git EINVAL temp-file transient under load → exact, bounded retry in the A/A fixture helper), L9 (skip baseline + 131
  recorded retirements; gate launches source the machine config). Shuffled-order (seed 7) PASS on `518526aef`; 24-worker run's
  parallel lane PASS on `cc1c4c377`. Fork gates PASS at the stack's pins (`mlx-vlm` `3b604471`, `mlx-serve` `1c3a69f5`).
  Policy 463 parallel / 172 serial. Projected ≈ 90 min against ≈ 210 min serial (C443: 45 min is a guide).
- **C448 (operator):** provenance reads APC from the router M50 verified at entry and retention from the `mlx_port` worker
  descending from it (no argv substring match); built, reviewed rounds 1–2 of 3; no regrade of past records.
- **M86 W4 C1:** spec `docs/specs/s38-m86-w4-c1-crossing.md` v0.4 accepted for the build after 3 review rounds (L6; C448 (1)
  accepted its residual). Not built.
- Housekeeping: W4 served arm commits archived (`refs/archive/s37/w4-served-{x,v,vt}`), arm worktrees and `fe-w4/accept-*`
  removed, W4 served scratch harvested to local `evidence` `37003f4ce`.

## NEXT (in order)

1. Housekeeping: `$STACK_WORKDIR/gate-widen/` (validation1–8, scan-census, git128-repro logs) is CITED by L2–L11 → harvest
   the cited logs + receipts summaries to `evidence` (`bench.evidence_backfill`, post-harvest scan), push with its own word, then
   scratch; `evidence-stage/s38-w4-served/` → scratch (pushed); the session-37 `fe-w4/{impl,tw}`, `fe-gate/`, `fe-gate5/`,
   `fe-served/` helper copies → remove (keep their `*.diff` / `*.json`). The archive refs `refs/archive/s37/w4-served-{x,v,vt}`
   (C420) are local only: publish with their records on the operator's word.
2. **M86 W4 C1 build** (four-eyes light, spec v0.4): C1a in-process id / block-route harness (a per-block route trace in the fork
   if none exists — a fork change needs its own word if it touches shipped code), C1b / C1c served instrument on the C444 pattern,
   C1d V_T arm in the W2 spike; then GPU ≈ 1–1.5 days; then the W4 adoption ask (stack submodule bump + registry key).
3. M87 stage 1 spec (scope C434 / C435; APC disk namespace must cover the TQ4 mode; C1c names the reused-verify-written-prefix case
   for M87 stage 3).
4. Contention-tolerant chain-test timers (C449 (1)): their own proposal, when the queue allows.
5. Drafter trace (content-stratified) only if the GPU is idle.

## Worktrees and scratch (each: resolution)

- None besides `main`. `$STACK_WORKDIR/gate-widen/` (validation1–7, scan-census, git128-repro logs, `validate_run.py`): keep until
  the push, then scratch. `$STACK_WORKDIR/evidence-stage/s38-w4-served/`: scratch after the `evidence` push.
- `$STACK_WORKDIR/reviews/s38/`: keep (serial-census, l5-drain, l7-timers, l8-git, c448-r1/r2, c1-spec-r1..r3).
- `$STACK_WORKDIR/fe-w4/{impl,tw}`, `fe-gate/`, `fe-gate5/`, `fe-served/`: helper copies from session 37 — remove after the push
  (their diffs / ledgers under `reviews/s37/` and the `*.diff` / `*.json` files stay).
- Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
