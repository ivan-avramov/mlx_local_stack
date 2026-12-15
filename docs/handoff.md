# Handoff — 2026-12-15 (session 39: M86 W4 C1 built (L13) and PASSED (L14); gate on bc5e44e8d running; W4 adoption ask open)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C452**; lead calls next **L15**. Standing authority C394 / C398 / C400 / C401 / C403;
session 39: the operator stepped away with "keep going, and accept work as you judge it towards the goal … keep the GPU busy".

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
and every declined blocker / major of a review. Every push needs its own word. Reply format: the global `~/.config/AGENTS.md`.
Four-eyes: specs state supported conditions + threat model; adopt only findings that fail under them (memory
`four-eyes-judging-bar`). Every detached launch gets a notifying waiter. Pushes and gate launches source the machine config with
`set -a` (the pre-push hook refuses without `STACK_WORKDIR` exported).

**Gate launches** (L9): source the machine config (`set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a`),
PATH = the operator's + `$HOME/.orbstack/bin`, via `scripts/clean_agent_env.sh`; 140 W AC, battery ≥ 80 %; quiet box (`:8000` free,
no suite beside). Template: `git show origin/evidence:gate-widen/validation7/queue.sh`. A push of code needs a PASS receipt on the
pushed head: push the gated sha first, then the docs-only commits after it.

## State

- origin `main` = `7a7700d01`. Local `main` ahead: `8afd14ccf` (feat(bench): the C1 instrument — CODE), `c4773753b` (L13),
  `78e227751` (handoff checkpoint), `bc5e44e8d` (data(bench): C1 records + readout + README row), `3c4646697` (L14), this handoff.
- **M86 W4 C1 PASS (L14)**, readout `benchmark/results/m86/w4/c1/C1.md`: C1a 72 / 72 identity, C1b A5 V_T vs V PASS (5.3 pp),
  C1c as expected, C1d below-T bit-identical. W4's acceptance list is complete.
- **Running (CPU):** `$STACK_WORKDIR/gate-s39/queue.sh` — widened stack gate on `bc5e44e8d` (≈ 90 min), then the serial
  reference (≈ 3.5 h); status `gate-s39/queue.status`. OrbStack was started for it (it was down).
- C1 arm heads archived `refs/archive/s39/c1-{x,v,vt}` (local; publish with the push).

## NEXT (in order)

1. Gate PASS → push ask: `bc5e44e8d` (gated) first, then the docs-only commits after it; with it the archive refs.
2. Evidence harvest (after the gate, never beside it): `$STACK_WORKDIR/c1/` raw records (C1a run records 17 MB with ids + traces,
   C1d fixtures / run 4.3 MB, `c1c.json.worker.log`, queue / chain logs, probes) to `evidence` under `m86/w4/c1/`, post-harvest
   scan + scrub (C451 pattern, `bench.evidence_backfill`); then remove `$STACK_WORKDIR/c1/arms/*` worktrees.
3. **W4 adoption — the operator's call** (open; rec: adopt). Shape: fast-forward fork `main`s to `w4/gated-verify` (`mlx-vlm`
   `4cd6fd40`, `mlx-serve` `19159d1`; both on the stack's current pins; fork gates PASS C441), push them; stack submodule bump;
   V's registry entry `tq4_exact_verify_below: 65536` annotated `CERTIFIED M86 W4 C1 2026-12-15`; `docs/serving-path.md` rule;
   README pick text; the four sampling carriers unchanged (no sampling change); stack gate; daily driver at its next restart.
4. M87 stage 1 spec (scope C434 / C435; the APC disk namespace must cover the TQ4 mode; C1c's reused-verify-written-prefix case
   for stage 3). Contention-tolerant chain-test timers (C449 (1)). The drafter trace (content-stratified; needs real agentic
   session prompts).

## Open residuals worth knowing (recorded, not blocking)

- C1 (L13): thinking budget not enforced in-process (C1a); C1d holds a fourth ≈ 64K TQ4 cache; the pure C1d `analyze` skips the
  schedule check for schedule-less fixtures (the CLI refuses them).
- A skip message embedding a path / pid / time would give the reference the same false positive C450 fixed (none today).
- L8's syscall-level cause is not established. C448's three residuals (explicit `registry_path`, pre-preload, unverified router swap).

## Worktrees and scratch (each: resolution)

- Stack worktrees `$STACK_WORKDIR/c1/arms/{x,v,vt}` (detached `c54ccd70f` / `5acb12646` / `9ddc27cf3`, base `7a7700d01`):
  archived (`refs/archive/s39/c1-*`); remove after the harvest (NEXT 2).
- `$STACK_WORKDIR/fe-c1/` (briefs, diffs, reports, checker tests; copies removed): keep.
- `$STACK_WORKDIR/c1/` (probes, ids, proof, raw records, logs): harvest per NEXT 2. `$STACK_WORKDIR/gate-s39/`: the gate run.
- `$STACK_WORKDIR/reviews/s39/c1-cand-r1/`, `reviews/s38/`: keep. `$STACK_WORKDIR/gate/`: keep.
- Session-37 helper copies: removed (L12). Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
