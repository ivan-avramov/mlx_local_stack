# Handoff — 2026-12-04 (session 33: C′ gate PASS, C411 built, A8 positives PASS, part 2 tg1 RUNNING, A8 v8 fix pending tests)

THE one handoff. Read this, then `docs/PLAN.md` row **M85**, then `docs/open-questions.md` top entries (newest first: S33-P14 …
S33-P1, C411). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S33-P<n>` (next **S33-P15**).
Decisions: session 33 ruled C411 (next **C412**). Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: bias for **practical** quality; the designer decides within its authority as recorded lead calls; the operator
sees only major calls (picks / ship, pushes, scope). Every push needs its own word.

## Goal

M76 stage 4: can V (`tq4_attention: m72_v1`) replace the shipped X (`m72_exact`) for `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`?
V ships only if V − X AND V − N16 PASS on A1 / A5 / A7 and A8 V − X PASS (C396 (2), C404); C409's deviation analysis must show
reproduction within noise before part 2 / A8 feed the call.

## State

- **Receipt commit C′ `71c532ca0`** (C `37da99ce4` + the S33-P1 test fix; merged into `main` as an ancestor, `aedb28025`): gate
  PASS (21 194 passed, 2 h 50 min), receipt `$STACK_WORKDIR/gate/stack-71c532ca0…-ee514674f361.json` sha `64109208…`. Rule (b)
  accepts it for N16′ and X′.
- **C411 built** (`d8c4e3d95`): loop transfer with one in-flight request completed un-cancelled (same record's stall + interrupt)
  and C410's between-calls label. Not exercised by the sealed positives (rust loop declined under the Nov 26 date).
- **A8 positives on X′ PASS** `789f04fc…` (`st4/a8/run/positives.json`, frozen date `Thu Nov 26 2026`, S33-P12); FAIL records
  kept in `st4/a8/positives-20261204-fail{,2}/`. Loop detection proven in javascript only (S33-P14: carry into the V readout).
- **Part 2 tg1 RUNNING** (launched 2026-12-04 20:05 PST by `st4p2/queue_s33.sh`, sequencer PID 66825; 10 legs ≈ 1 day; v8
  `199f94c6…`, frozen date `Tue Dec 01 2026`, S33-P11). Log `st4p2/wave2/tg1/sequence.log`.
- **A8 v8 refused** (S33-P13): the refresh proof compared stage 3's raw `grader_image_id`; fix UNCOMMITTED in the main tree
  (`p426_plan.stage3_a8_v8` reads S31-P6's erratum, pinned; `p426_freeze.a8_refresh_section`; tests
  `test_s33_a8_erratum_refresh.py`). Cold read done (Sol, 4 / 5 adopted). **Tests NOT run** (never beside a leg).
- **Parallel gate** (S33-P6 … P10, spec `docs/specs/s33-gate-parallel.md` v1.3): four-eyes light, write phase done — candidate in
  `$STACK_WORKDIR/fe-s33c/impl` (uncommitted), tests frozen `fe-s33c/frozen-1/` (01:46:50Z), test-writer session
  `96a97e1b-d41d-4540-8116-892a448f2fd8`. Next: delivery 2, panel change review, validation (1 serial + 3 parallel, ≈ 3 h quiet
  box) — at the end-of-stage-4 gate, never mid-stage.

## FIRST (in order)

1. When tg1 ends (`DONE` in its sequence.log): run `test_s33_a8_erratum_refresh.py` + `s32_arm_refresh/test_refresh_a8_v8.py` +
   `test_fix1.py` + the C411 / positives suites; fix any closed-schema fixture that lacks `stage3_v8.erratum`; commit; then
   `st4/a8/freeze_v8.sh` (build inputs `st4/wave2.tg2/build_inputs.json`, no typed grader id — S31-P6 measures it).
2. A8 sequencer (pair x,v, out-base `st4/wave2.tg2`, stage 3's `wave2.tg2/launch_s30.sh` shape with `--stage 4 --part 1`), then
   pilot → sizing re-check → s1 / s2 / reload. Meanwhile (CPU): part 2's B8 / SIGNALS `--stage 4 --part 2`, extend
   `results/m76/st4p2/make_deviation.py` with tg1 (V′ vs part 1's V, same items / seeds / date) and regenerate.
3. After A8: B8-A8 / SIGNALS `--stage 4 --b8-a8`; deviation (b) X′ vs stage 3's X; panel members for part 2 / A8 if the plan
   names them; the V readout → the operator's V call (include S33-P14's loop coverage).
4. End-of-stage-4: gate (serial) → the parallel gate's validation in the same quiet slot → push only with the operator's word.

## Rules learned (session 33)

- Launch every gate detached in its own session (`s30-gate/launch_detached.sh`, `setsid`): a gate attached to a session dies
  with it (S33-P1).
- A receipt commit must differ from the arms only by rule (b)'s classes: build it on C, merge it into `main` (S33-P3); never gate
  `main`'s head when it carries later harness code.
- Frozen prompt dates are part of the comparison: match the reference run's date when an identity / reproduction check follows
  (S33-P11 / P12). The v8 binds the positives' and build inputs' dates, not the rehearsal's.
- Read a premise from the recorded facts, not a label (`proofs: "none"` = no proof; S33-P2).
- No heavy harness CLI beside a leg (v8 freeze / refresh proof / manifest builds): it cost a pilot rerun (S33-P15). Build the A8 v8
  between part 2 tg1 and A8.

## Worktrees and scratch (each: resolution)

- `worktrees/m76-st4-{n16,x,v}`: keep through stage 4's readout; never `uv sync`.
- `worktrees/s33-receipt-c`: merged and removed (S33-P3).
- `fe-s33a`, `fe-s33b`, `fe-s33d` (cold-read material): keep until stage 4 ends. `fe-s33c/{impl,tests}` (parallel gate): keep until
  its Accept.
- Session 32's `fe-s32*`, `m76-g3-*` … : as session 32's handoff (remove after stage 4).
- Gate scratch of the two aborted runs: removed.

## Pushes

Nothing pushed beyond `main` `f51ac1dc7` / `evidence` `d8e25a592`. The next push is the end-of-stage-4 push after a gate, with the
operator's word.
