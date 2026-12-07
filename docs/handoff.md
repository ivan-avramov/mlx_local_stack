# Handoff — 2026-12-07 (session 33: stage 4 COMPLETE — every gate PASS; the V call is OPEN with the operator, S33-P22)

THE one handoff. Read this, then `docs/PLAN.md` row **M85**, then `docs/open-questions.md` top entries (newest first: S33-P22 …
S33-P1, C411). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S33-P<n>` (next **S33-P23**).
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
- **Part 2 COMPLETE:** A7 tg1 V − N16 PASS +0.0 pp, loss bound 3.9 pp; 10 / 10 legs VALID (N16 pilot rerun a2, S33-P15); B8 all 5
  pairs accepted; 0 flags; `v_eligible` blocked only on A8. C409 tg1 deviation within noise; every non-identical item first differs
  at a tool-printed clock / address (S33-P16). Data `26bf168ee`; evidence `3b9b4c243` (local; 587 files scrubbed post-harvest, S33-P17).
- **A8 V − X DONE:** PASS +1.25 pp, loss bound 2.5 pp; panel A8-s1 / A8-s2 complete (556 verdicts), part 1 SIGNALS 0 flags;
  part 2 SIGNALS `v_eligible` PASS (`5839ccee3`). C409 (b): generated DEVIATION, investigated — no harness defect (S33-P21,
  `results/m76/st4p2/A8_FIRST_DIFFERENCES.md`). Evidence `e1f0c54b9` (local). **The V call: S33-P22 (OPEN).**
- **Harvest scrub bug (S33-P17):** hostname containing the username survives as `<user>-mac-1`; post-harvest scan + scrub every
  harvest until the four-eyes strict fix (after stage 4).
- **Parallel gate** (S33-P6 … P10, spec `docs/specs/s33-gate-parallel.md` v1.3): four-eyes light, write phase done — candidate in
  `$STACK_WORKDIR/fe-s33c/impl` (uncommitted), tests frozen `fe-s33c/frozen-1/` (01:46:50Z), test-writer session
  `96a97e1b-d41d-4540-8116-892a448f2fd8`. Next: delivery 2, panel change review, validation (1 serial + 3 parallel, ≈ 3 h quiet
  box) — at the end-of-stage-4 gate, never mid-stage.

## FIRST (in order)

1. The operator's V call (S33-P22): (a) ship V — prepare the registry change OFF `main` (memory: registry change = daily-driver
   change), CERTIFIED M76 stage 4, the four sampling carriers unchanged (attention variant only — verify), README pick; (b) keep X;
   (c) run the part-2 panel first (`p426_panel --lever kv kv-export … --stage 4 --part 2`, members A1–A7).
2. Evidence still to commit before the push: the rehearsals (`rehearsal/st4p2/20261204a`, `rehearsal.tg2/st4/20261204a`) and the
   A8 positives records (incl. both FAIL records) — the same scan + post-harvest scrub (S33-P17).
3. End-of-stage-4: serial gate → in the same quiet slot the parallel gate's validation (S33-P6 … P10) and the S33-P17 scrub fix
   (four-eyes strict) → push `main` + `evidence` only with the operator's word.

## Rules learned (session 33)

- Launch every gate detached in its own session (`s30-gate/launch_detached.sh`, `setsid`): a gate attached to a session dies
  with it (S33-P1).
- A receipt commit must differ from the arms only by rule (b)'s classes: build it on C, merge it into `main` (S33-P3); never gate
  `main`'s head when it carries later harness code.
- Frozen prompt dates are part of the comparison: match the reference run's date when an identity / reproduction check follows
  (S33-P11 / P12). The v8 binds the positives' and build inputs' dates, not the rehearsal's.
- Read a premise from the recorded facts, not a label (`proofs: "none"` = no proof; S33-P2).
- Build test arguments as the CLI parses them: a hand-set attribute the command never sets makes the test vacuous (S33-P19).
- No heavy harness CLI beside a leg (v8 freeze / refresh proof / manifest builds): it cost a pilot rerun (S33-P15). Build the A8 v8
  between part 2 tg1 and A8.

## Worktrees and scratch (each: resolution)

- `worktrees/m76-st4-{n16,x,v}`: keep through stage 4's readout; never `uv sync`.
- `worktrees/s33-receipt-c`: merged and removed (S33-P3).
- `fe-s33a`, `fe-s33b`, `fe-s33d`, `fe-s33e` (cold-read material): keep until stage 4 ends. `fe-s33c/{impl,tests}` (parallel gate): keep until
  its Accept.
- Session 32's `fe-s32*`, `m76-g3-*` … : as session 32's handoff (remove after stage 4).
- Gate scratch of the two aborted runs: removed.

## Pushes

Nothing pushed beyond `main` `f51ac1dc7` / `evidence` `d8e25a592`. The next push is the end-of-stage-4 push after a gate, with the
operator's word.
