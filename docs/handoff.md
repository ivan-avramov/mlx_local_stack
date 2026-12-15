# Handoff — 2026-12-15 (session 39 → 40: M86 W4 C1 PASS (L14), W4 ADOPTED (C452) + provenance v10 (C453), pushed; evidence harvest local)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C454**; lead calls next **L16**. Standing authority C394 / C398 / C400 / C401 / C403;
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

- origin `main` = `dd5e3b385` (gated `84ee24c5b`: stack gate PASS `gate/stack-84ee24c5b…-13e257c5f2ed.json`, fork gate PASS
  `gate/mlx-vlm-4cd6fd40…-1872669427be.json` paired `mlx-serve` `19159d1`; L15 docs after it). Archive refs
  `refs/archive/s39/c1-{x,v,vt}` published. Local `main` = origin + this handoff (unpushed, docs-only).
- **The shipped first pick is now V_T**: `main_models.yaml` V entry `tq4_exact_verify_below: 65536` (CERTIFIED M86 W4 C1
  2026-12-15), submodules `mlx-vlm` `4cd6fd40` / `mlx-serve` `19159d1` (pushed fork branches `w4/gated-verify`; the forks'
  `main` merge rides the 0.8.4 adoption, S37-P20). The daily driver picks it up at its next restart (operator's).
- Provenance v10 (C453): `runtime.tq4_exact_verify_below` is a serving control; V / V_T rows never pool; pre-v10 rows read `off`.
- Local `evidence` = `0cccafb09` (origin `b56ea2d18` + the C1 raw records under `c1/`, manifests `backfill/2026-12-15-s39-w4-c1/`):
  **push needs the operator's word**.
- Gate notes learned this session: refresh the shared inputs in the same commit that changes them (`stack_lanes refresh-shared`);
  gate from `main`, never a side branch (the s32 goldens resolve `refs/heads/main`); a registry / provenance change runs the
  fingerprint, control-stub, live-registry and arm-identity test sets first; never bundle a deletion with a launch (S39 stalls).

## NEXT (in order)

1. Ask: push `evidence` (`0cccafb09`) and this handoff commit.
2. M87 stage 1 spec (scope C434 / C435; the APC disk namespace must cover the TQ4 mode and T; C1c's reused-verify-written-prefix
   case for stage 3; V_T is the shipped V). Four-eyes strict.
3. Contention-tolerant chain-test timers (C449 (1)). Approve the C1 / C453 test modules into the parallel lane when convenient.
4. The drafter trace (content-stratified; needs real agentic session prompts) in a GPU-idle window.

## Open residuals worth knowing (recorded, not blocking)

- C1 (L13): thinking budget not enforced in-process (C1a); C1d holds a fourth ≈ 64K TQ4 cache; the pure C1d `analyze` skips the
  schedule check for schedule-less fixtures (the CLI refuses them).
- A skip message embedding a path / pid / time would give the reference the same false positive C450 fixed (none today).
- L8's syscall-level cause is not established. C448's three residuals (explicit `registry_path`, pre-preload, unverified router swap).

## Worktrees and scratch (each: resolution)

- No worktrees besides `main`; no local branches beyond `main`, `evidence` and the fork's `s37/main-merge-unload-fix`.
- `$STACK_WORKDIR/c1/` (raw records, harvested to local `evidence`): remove after the evidence push. `$STACK_WORKDIR/c1-evstage/`:
  the stage; remove after the push.
- `$STACK_WORKDIR/fe-c1/` (briefs, diffs, reports, checker tests), `reviews/s39/` (c1-cand-r1, c453-r1, pgrep-r1), `reviews/s38/`,
  `gate/` (receipts): keep. `gate-s39{,b,c,d,e,f}/`: gate run logs (scratch; the receipts are in `gate/`).
- Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
