# Handoff — 2026-12-12 (session 37 → 38: C432 widened gate in re-validation; M86 W4 verified except C1)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids (`P<n>`) never enter records (C445);
designer lead calls use `L<n>`. Decisions: next **C448**; lead calls next **L4**. Standing authority C394 / C398 / C400 / C401 / C403.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
and every declined blocker / major of a review. Every push needs its own word. Reply format: the global `~/.config/AGENTS.md`
(revised in S37: ids only for referenceable items, every question its own id, mid-turn findings restated in the final reply, a
3-line block — verified Status / Calls for me / Next). Four-eyes: specs state supported conditions + threat model (single developer
+ AI agents, accidental mistakes, one box); adopt only findings that fail under them; step-back research before any fix round where
findings repeat (memory `four-eyes-judging-bar`). Every detached launch gets a notifying waiter (memory `detached-helpers-need-a-waiter`).

## In flight

Nothing. The C432 re-validation finished (L3): failures down to 2 modules (`test_p371_review_r1_f5` deterministic,
`test_p371_a3_core` intermittent); wall 70 min at 16 workers / 82 at 8 / 71 at 12 (keep 16). **Next steps:** move both modules
to serial (reviewed policy edit in `benchmark/bench/stack_gate_lanes.json`, re-pin the count in `test_c432_impl_lanes.py`,
`refresh-shared` after review, commit); one `local_gate run --repo stack` (16 workers) for a widened PASS; `local_gate reference
--sha <that sha>`; a shuffled-order run (`$STACK_WORKDIR/gate-widen/validate_run.py <repo> <sha> <out> 16 7`); fork re-gates at the
stack's pins (`src/mlx-vlm` `3b604471`, `src/mlx-serve` `1c3a69f5`); push ask for `main`. Launch every run detached WITH a
notifying waiter, PATH = the operator's + `$HOME/.orbstack/bin`, via `scripts/clean_agent_env.sh`; 140 W AC and ≥ 80 % battery.

## State

- **C432 gate widening** (C446 merged, C447 fix round 5 committed): two non-overlapping lanes in directory blocks; private worker
  dirs outside the clone; lanes lead process groups (not sessions); refusing `DOCKER_HOST`; two-level approvals (`approve`,
  `refresh-shared`, reviewed); quarantine file; derived verdict + receipt cross-checks; `reference --sha`; `release` needs a
  matching reference. Policy v2: 573 parallel / 176 serial. The weekly serial reference is a designer duty (C439, no scheduler).
  First validation (L2) failed on two runner defects, both fixed in round 5 with failing tests.
- **M86 W4** (C438 / C440 / C441): fork branches pushed — `mlx-vlm` `w4/gated-verify` `4cd6fd40`, `mlx-serve` `w4/gated-verify`
  `19159d1` (fork gates PASS). Every acceptance item PASSED: I1 / I2 / I4 (bit-identical), S1 (T = 65 536), S2 / S3 / M1,
  served A1–A4 (L1, `benchmark/results/m86/w4/`). **Owed: C1** (crossing leg — a long-context leg harness with prompts at T − g;
  legs launch via `scripts/clean_agent_env.sh`), then the operator's adoption call (stack submodule bump + registry key).
- Web search waived (C436); fork `main` merge of the unload fix deferred to the 0.8.4 adoption (local branch
  `s37/main-merge-unload-fix`).

## NEXT (in order)

1. Finish the C432 re-validation as above; fork re-gates; push ask.
2. M86 W4 C1: spec (supported conditions stated) → four-eyes light → GPU; then the adoption ask.
3. M87 stage 1 spec (scope C434 / C435; APC disk namespace must cover the TQ4 mode).
4. Drafter trace (content-stratified) only if the GPU is idle.

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/m86/w4-served/arms/{x,v,vt}` (stack worktrees, detached local arm commits `412ae671c` / `bba94d775` /
  `539e09d73`, cited by `benchmark/results/m86/w4/served/`): archive the three commits under `refs/archive/s37/w4-served-{x,v,vt}`
  (C420), then remove the worktrees. `$STACK_WORKDIR/m86/w4-served/fixtures.json`: harvest to `evidence`, then scratch.
- `$STACK_WORKDIR/fe-w4/accept-{vlm,serve}` (fork worktrees on the pushed `w4/gated-verify` branches): remove (branches stay).
  `$STACK_WORKDIR/fe-w4/{impl,tw}`, `fe-gate/`, `fe-gate5/`, `fe-served/`: helper copies — remove after the push (diffs and
  ledgers under `$STACK_WORKDIR/reviews/s37/` and the `fe-*` dirs' `*.diff` / `*.json`: keep those).
- `$STACK_WORKDIR/gate-widen/` (Step 0, validation, validation2, `validate_run.py`, `step0_measure.py`): keep until the push.
- `$STACK_WORKDIR/reviews/s37/`: keep. Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
