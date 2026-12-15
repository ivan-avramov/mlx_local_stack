# Handoff — 2026-12-15 (session 39: M86 W4 C1 built (L13) and PASSED (L14); W4 adopted (C452) + provenance v10 (C453) on branch `s39/w4-adopt`, gate running)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C454**; lead calls next **L15**. Standing authority C394 / C398 / C400 / C401 / C403;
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

- origin `main` = `7a7700d01`. Local `main` = `fa0c91e28` (C1 instrument `8afd14ccf`, C1 records `bc5e44e8d`, docs). Branch
  `s39/w4-adopt` = `main` + C453 provenance (`44c50e511`, `dcaf36973`), the W4 adoption (`a19875bba`: submodules `mlx-vlm`
  `4cd6fd40` / `mlx-serve` `19159d1`, V's `tq4_exact_verify_below: 65536`, README), shared-input refreshes (`da0eacab3`,
  `379e57688`), docs. Working tree: `src/*` checked out at the W4 pins (the branch).
- **Gate on `379e57688` running** (`$STACK_WORKDIR/gate-s39c/`, ≈ 90 min). The earlier gate on `bc5e44e8d` FAILED only on the
  lane self-tests: the C1 commit had not refreshed the shared test inputs (C453 entry); receipt kept.
- Pre-gate checks on the branch (CPU): fingerprint-touching modules 1 077, control-stub modules 184, live-registry readers
  3 380 + s34 / s35 354, arm-identity consumers 443 — all pass after the C453 fixture amendments.
- **M86 W4 C1 PASS (L14)**; W4 adopted (C452: no fork push — the pins live on the forks' pushed `w4/gated-verify`; fork `main`
  merges ride the 0.8.4 adoption). Daily driver picks it up at its next restart (`uv` envs follow the submodules).

## NEXT (in order)

1. Gate PASS → fast-forward `main` to `s39/w4-adopt`, delete the branch → **push ask** (C452 (2) covered only the C1 work; the
   head now carries the adoption + C453 code): `main` + `refs/archive/s39/c1-{x,v,vt}`.
2. Evidence harvest (never beside a gate): `$STACK_WORKDIR/c1/` raw records (C1a run records 17 MB, C1d fixtures / run 4.3 MB,
   `c1c.json.worker.log`, queue / chain logs, probes) → `evidence` `m86/w4/c1/`, post-harvest scan + scrub (C451 pattern); then
   remove `$STACK_WORKDIR/c1/arms/*`.
3. Approve the new / amended test modules into the parallel lane when convenient (`stack_lanes approve`; 3 stale + the C1 / C453
   modules run serial meanwhile).
4. M87 stage 1 spec (scope C434 / C435; C1c's reused-verify-written-prefix case for stage 3; V_T now the shipped V). Contention-
   tolerant chain-test timers (C449 (1)). The drafter trace (content-stratified; needs real agentic session prompts).

## Open residuals worth knowing (recorded, not blocking)

- C1 (L13): thinking budget not enforced in-process (C1a); C1d holds a fourth ≈ 64K TQ4 cache; the pure C1d `analyze` skips the
  schedule check for schedule-less fixtures (the CLI refuses them).
- A skip message embedding a path / pid / time would give the reference the same false positive C450 fixed (none today).
- L8's syscall-level cause is not established. C448's three residuals (explicit `registry_path`, pre-preload, unverified router swap).

## Worktrees and scratch (each: resolution)

- Stack worktrees `$STACK_WORKDIR/c1/arms/{x,v,vt}` (detached `c54ccd70f` / `5acb12646` / `9ddc27cf3`, base `7a7700d01`):
  archived (`refs/archive/s39/c1-*`); remove after the harvest (NEXT 2).
- `$STACK_WORKDIR/fe-c1/` (briefs, diffs, reports, checker tests; copies removed): keep.
- `$STACK_WORKDIR/c1/` (probes, ids, proof, raw records, logs): harvest per NEXT 2. `$STACK_WORKDIR/gate-s39{,b,c}/`: gate runs.
- Local branch `s39/w4-adopt`: merge into `main` on gate PASS, then delete.
- `$STACK_WORKDIR/reviews/s39/c1-cand-r1/`, `reviews/s38/`: keep. `$STACK_WORKDIR/gate/`: keep.
- Session-37 helper copies: removed (L12). Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
