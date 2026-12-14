# Handoff — 2026-12-13 (session 38 → 39: C432 widened gate validated and pushed; C448 / C450 built; M86 W4 C1 spec accepted)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C452**; lead calls next **L12**. Standing authority C394 / C398 / C400 / C401 / C403.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
and every declined blocker / major of a review. Every push needs its own word (session 38's pre-authorisation does not carry over).
Reply format: the global `~/.config/AGENTS.md`. Four-eyes: specs state supported conditions + threat model; adopt only findings that
fail under them (memory `four-eyes-judging-bar`). Every detached launch gets a notifying waiter.

**Gate launches** (L9): source the machine config (`set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a`
— without it `POLYGLOT_DIR` / `NLTK_DATA` are unset and 8 tests skip, which fails the skip baseline), PATH = the operator's +
`$HOME/.orbstack/bin`, via `scripts/clean_agent_env.sh`; 140 W AC, battery ≥ 80 %; quiet box (`:8000` free, no suite beside).
Template: `git show origin/evidence:gate-widen/validation7/queue.sh` (`local_gate run --repo stack --sha …`, then
`local_gate reference --sha …`). A push of code needs a PASS receipt on the pushed head: push the gated sha first
(`git push origin <sha>:refs/heads/main`), then the docs-only commits after it.

## State (all pushed; nothing running)

- origin `main` = this handoff's commit; origin `evidence` = `b56ea2d18`; archive refs `refs/archive/s37/w4-served-{x,v,vt}`
  published. Working tree clean; only `main` checked out.
- **C432 widened gate: validated (L11).** `e0986fdb2`: widened PASS at 16 workers (85.5 min: parallel 458 modules / 15 225 tests /
  1 068 s, serial 289 / 7 723 / 3 767 s; 141 skips = `benchmark/gate/stack.skips.txt`) and serial reference MATCH (0 differences).
  Policy 463 parallel / 172 serial. ≈ 90 min accepted (C449 (1)); fully serial ≈ 210 min. Fork gates PASS at the stack's pins
  (`mlx-vlm` `3b604471`, `mlx-serve` `1c3a69f5`).
- How it got there (each recorded): L4 host-process-scan census → 58 modules serial; L5 lane-drain psutil SystemError fix; L7 52
  chain-timer modules serial (class e); L8 Apple Git EINVAL temp-file transient → exact bounded retry in the A/A fixture helper;
  L9 skip baseline + gate launches source the config; L10 / C450 the reference comparator compares an xfail by reason + crash line,
  not its traceback (per-run temp paths); quarantine list empty again.
- **C448 built:** manifests take APC from the router M50 verified at entry and retention from the `mlx_port` worker descending from
  it; no argv substring matching; past records stand (no regrade).
- **C451 done:** the gate logs L2–L11 cite are on `evidence` under `gate-widen/` (205 files, 1.7 MB; failure excerpts / summaries,
  not full listings).
- **M86 W4 C1:** spec `docs/specs/s38-m86-w4-c1-crossing.md` v0.4 accepted for the build after 3 review rounds (L6; C448 (1) accepted
  its residual). Not built. W4 itself: fork branches `w4/gated-verify` pushed (`mlx-vlm` `4cd6fd40`, `mlx-serve` `19159d1`); every
  acceptance item passed except C1; the adoption (stack submodule bump + registry key `tq4_exact_verify_below`) is the operator's
  call after C1.

## NEXT (in order)

1. Housekeeping: remove the session-37 helper copies `$STACK_WORKDIR/fe-w4/{impl,tw}`, `fe-gate/`, `fe-gate5/`, `fe-served/`
   (keep their `*.diff` / `*.json` and everything under `reviews/s37/`).
2. **M86 W4 C1 build** (four-eyes light, spec v0.4): C1a in-process token-id / per-block route harness (a per-block route trace in the
   fork if none exists — a fork change touching shipped code needs its own word); C1b / C1c served instrument on the C444 pattern
   (ids file at `T − g` with a filler search, the A5 decision test vs V at n 72, the session-retention check); C1d the V_T arm in
   the W2 spike. Then GPU ≈ 1–1.5 days (140 W AC, ABBA, waiters, `scripts/clean_agent_env.sh`), the readout, the W4 adoption ask.
   Every implementer / test-writer run is CPU work: never beside a gate.
3. M87 stage 1 spec (scope C434 / C435; the APC disk namespace must cover the TQ4 mode; C1c names the reused-verify-written-prefix
   case for M87 stage 3).
4. Contention-tolerant chain-test timers (C449 (1)): their own proposal, when the queue allows — would let the 52 L7 modules return
   to parallel.
5. Drafter trace (content-stratified) only if the GPU is idle.

## Open residuals worth knowing (recorded, not blocking)

- A skip message embedding a path / pid / time would give the reference the same false positive C450 fixed for xfails (none today).
- L8's syscall-level cause is not established (a trace on Apple Git-157 vs upstream git under load would find it).
- C448: an explicit `registry_path` that differs from the served registry gets retention "unknown"; before the first preload no
  worker exists; a router replaced mid-run without re-verification keeps the verified APC value until C106 refuses at exit.

## Worktrees and scratch (each: resolution)

- No worktrees besides `main`.
- `$STACK_WORKDIR/reviews/s38/` (serial-census, l5-drain, l7-timers, l8-git, c448-r1/r2, c450-r1, c1-spec-r1..r3): keep.
- `$STACK_WORKDIR/gate/` receipts (widened, reference, the quarantine file with its resolved finding): keep (the gate's own store).
- `$STACK_WORKDIR/fe-w4/{impl,tw}`, `fe-gate/`, `fe-gate5/`, `fe-served/`: NEXT item 1.
- Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
