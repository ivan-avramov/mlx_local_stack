# Handoff — 2026-12-14 (session 39, checkpoint: M86 W4 C1 instrument built and accepted; C1 GPU legs running)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids never enter records (C445); designer
lead calls use `L<n>`. Decisions: next **C452**; lead calls next **L14**. Standing authority C394 / C398 / C400 / C401 / C403;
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

- origin `main` = `7a7700d01` (pushed this session with the operator's word). Local `main` ahead: `8afd14ccf` (feat(bench): the C1
  instrument — CODE, needs a stack gate before its push), `c4773753b` (docs: L13), this handoff.
- **M86 W4 C1 instrument accepted (L13)**, four-eyes light, one fix round (checker F1–F3, Sol S1–S9, GLM turn-2 placement,
  designer F4). L12: no fork change (the W4 fork's `Tq4Trace`); C1c's V_T launch at `MLX_VLM_LOG_LEVEL=DEBUG`.
- Designer pre-check (descriptive): 12 / 12 crossing prompts route by first query length and keep V_T = X through the first V block.
- **Running (GPU):** C1a chain `$STACK_WORKDIR/c1/c1a-chain.sh` (V_T main 72 → X main 72 → V_T repeat 4; ≈ 112 s / item, ETA
  ≈ 4.5 h from 16:05Z), watcher `c1a-watch.jsonl`; then `queue2.sh` (C1b smoke b1 V_T `--limit 5` → C1d freeze → C1d run).
  The C1a chain runs the instrument from `$STACK_WORKDIR/fe-c1/designer/stack` (byte-identical to `8afd14ccf`'s files).

## NEXT (in order)

1. When C1a ends: `m86_w4_c1_identity.py check --ids … --proof … --vt c1a-vt-main.json --x c1a-x-main.json --vt-repeat
   c1a-vt-repeat.json --out c1a-check.json`; exit 5 → `--role rerun --items …` on both arms, check again.
2. Inspect the C1b smoke (`$STACK_WORKDIR/c1/c1b-smoke/`: placement, `crossed_vt`, grading); then the C1b schedule in a fresh run dir
   `c1/c1b/` (b1 vt v x → b2 v x vt → b3 x vt v → r; ≈ 7 h, a watcher), `compare`; C1c with `--c1b-run-dir c1/c1b`; C1d `analyze`;
   `verdict`. Readout under `benchmark/results/m86/w4/c1/` + harvest (rows on `main`, logs on `evidence`, scrubbed).
3. The stack gate on the final `main` sha (CPU, quiet box: never beside a leg), then the push ask; archive the arm heads under
   `refs/archive/s39/c1-{x,v,vt}` (C420) with the records.
4. The W4 adoption ask (stack submodule bump + registry key `tq4_exact_verify_below`), the operator's call, after C1's verdict.
5. M87 stage 1 spec (scope C434 / C435); contention-tolerant chain-test timers (C449 (1)); the drafter trace (content-stratified,
   needs real agentic session prompts — not W2's code corpus).

## Open residuals worth knowing (recorded, not blocking)

- C1 (L13): thinking budget not enforced in-process (C1a); C1d holds a fourth ≈ 64K TQ4 cache; the pure C1d `analyze` skips the
  schedule check for schedule-less fixtures (the CLI refuses them).
- A skip message embedding a path / pid / time would give the reference the same false positive C450 fixed (none today).
- L8's syscall-level cause is not established. C448's three residuals (explicit `registry_path`, pre-preload, unverified router swap).

## Worktrees and scratch (each: resolution)

- Stack worktrees `$STACK_WORKDIR/c1/arms/{x,v,vt}` (detached `c54ccd70f` / `5acb12646` / `9ddc27cf3`, base `7a7700d01`): C1
  legs; archive refs (C420) then remove after the harvest.
- Fork worktree `$STACK_WORKDIR/c1/vlm-w4` (`mlx-vlm` `4cd6fd40`, detached): in-process C1a / C1d PYTHONPATH; remove after C1.
- `$STACK_WORKDIR/fe-c1/` (briefs, diffs, reports; copies `impl/`, `tw/`, `designer/`): remove the copies after C1 (keep diffs /
  json / reports); `designer/stack` runs C1a — not before the chain ends.
- `$STACK_WORKDIR/c1/` (probes, ids, proof, records): harvest per NEXT 2.
- `$STACK_WORKDIR/reviews/s39/c1-cand-r1/`, `reviews/s38/`: keep. `$STACK_WORKDIR/gate/`: keep.
- Session-37 helper copies: removed (L12). Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
