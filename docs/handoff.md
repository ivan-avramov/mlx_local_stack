# Handoff — 2026-12-12 (session 37 → 38: C432 widened gate in re-validation; M86 W4 verified except C1)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first,
down to C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids (`P<n>`) never enter records (C445);
designer lead calls use `L<n>`. Decisions: next **C448**; lead calls next **L3**. Standing authority C394 / C398 / C400 / C401 / C403.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
and every declined blocker / major of a review. Every push needs its own word. Reply format: the global `~/.config/AGENTS.md`
(revised in S37: ids only for referenceable items, every question its own id, mid-turn findings restated in the final reply, a
3-line block — verified Status / Calls for me / Next). Four-eyes: specs state supported conditions + threat model (single developer
+ AI agents, accidental mistakes, one box); adopt only findings that fail under them; step-back research before any fix round where
findings repeat (memory `four-eyes-judging-bar`). Every detached launch gets a notifying waiter (memory `detached-helpers-need-a-waiter`).

## In flight (started 10:31 on 2026-12-12, ≈ 10 h)

**C432 re-validation of `main` `cbd8dfbe9`** — queue `$STACK_WORKDIR/gate-widen/validation2/queue.sh`, progress `queue.status`,
watch `watch.log` (5 min), logs `<step>.log`. Steps: `gate16` (`local_gate run --repo stack`, the push path, 16 workers → a widened
receipt in `$STACK_WORKDIR/gate/stack-cbd8dfbe9…`), `reference` (`local_gate reference`: serial run + node-by-node comparison with
the widened PASS), `w8` / `w12` (validation-only runs via `$STACK_WORKDIR/gate-widen/validate_run.py`, evidence `<dir>/stack-suite/
lanes.json` + `junit.xml`). Power-gated (140 W AC, ≥ 80 %). **The queue is a child of the session-37 window: the operator keeps that
window open until `queue.status` says `done`.** If it died: rerun the remaining steps detached (the steps are independent).

Read the results:
1. `gate16`: verdict + wall (receipt `started` / `ended`; cross-check `ps -o etime` in `watch.log`); failures by module from the
   receipt's `.junit.xml`.
2. `reference`: match (reference receipt beside the widened one) or a finding + quarantine list (`$STACK_WORKDIR/gate/…quarantine`).
3. `w8` / `w12`: outcomes vs the serial reference (per node: setup / call / teardown, xfail / XPASS kind, skip reason) and wall; pick
   the worker count by measured wall (45 min is a guide, C443). If not 16: set `workers` in `benchmark/bench/stack_gate_lanes.json`,
   `refresh-shared` after review, and one more `local_gate run` at that count for the push receipt.
4. A shuffled-order run at the chosen count (`validate_run.py <repo> <sha> <out> <N> 7`).
5. Any module still failing in parallel → quarantine / serial (data only, reviewed commit). Contention context: at 16 workers the
   parallel lane's summed test time was 2.2× its serial time (L2).
6. Then re-gate both forks once (`local_gate.py` changed the policy digest): `run --repo mlx-serve` / `--repo mlx-vlm` at the stack's
   pins (`src/mlx-vlm` `3b604471`, `src/mlx-serve` `1c3a69f5`).
7. Push ask for `main` (49 commits ahead of `origin/main` `e205908ce` at this handoff) — its own operator word.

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
