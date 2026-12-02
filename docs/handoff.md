# Handoff — 2026-12-02 (session 32: M76 stage 4 V − X done on A1 / A5 / A7; interim push; part 2 + A8 next)

THE one handoff. Read this, then `docs/PLAN.md` row **M85**, then `docs/open-questions.md` top entries (newest first: S32-P11 …
S32-P1, C405 … C402, C401). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S32-P<n>` (next
S32-P12 in session 32; a new session starts `S33-P1`). Decisions: session 32 ruled C402–C405 (next **C406**).

Operator stance (C385, C390, C394, C398, C403): bias for quality; the designer decides everything within its authority as recorded
lead calls (process, review rounds within the cap, tests, four-eyes Go / Accept, run-time calls); the operator sees only major
calls (picks / ship, pushes, scope). Every push needs its own word. A change to what the daily driver serves waits off `main`
until the operator approves (S31-P9).

## Goal

M76 stage 4: can V (`tq4_attention: m72_v1`, the matrix-unit TQ4 MTP verify kernel, lossy; decode ≈ 1.27× X at long context,
same memory) replace the shipped X (`m72_exact`) for `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`? V ships only if V − X AND
V − N16 both PASS on A1 / A5 / A7, and A8 V − X PASS (C396 (2), C404).

## State

- **Part 1 (V − X), `benchmark/results/m76/st4/`:** A1 PASS (loss bound 8.8 pp), A5 PASS (9.2 pp), **A7 PASS** +2.3 pp [+0.0,
  +7.0] (loss bound 0.0 pp); 0 flags (S32-P3, S32-P10). Panel (A2 / A3 / A4 + members) not run. Every axis near ceiling.
- **Part 2 (V − N16) + A8 V − X:** spec `docs/specs/s32-m76-stage4-part2.md` v1.3 (design r1 + verify r2 of 3 adopted;
  ledgers `docs/reviews/s32-part2-design/`); not built. Fresh order-balanced (N16, V) pair (S32-P5); A8 V − X under part 1's
  identity, its tg2 v8 gated on A7 PASS (now satisfied). Round 3 of 3 = the change review of the candidate.
- **Pushes:** C405 authorises ONE interim push of `main` + `evidence` after a quiet-box gate on `main`'s sha (in progress at this
  rewrite, see FIRST 1). The end-of-stage-4 push needs its own word.

## FIRST (in order)

1. C405: if not yet done — full gate on `main` HEAD (`$STACK_WORKDIR/m76/p426/s30-gate/run_gate.sh <sha>`), PASS → `git push origin
   main evidence`; FAIL → nothing pushed, to the operator. Nothing else runs beside the gate.
2. Part-2 / A8 build: Go under C394 / C403 (the designer's) → four-eyes strict (implementer Claude Opus `claude -p` in a worktree,
   test-writer Claude Sonnet resumable, panel Sol + GLM read-only; memory `four-eyes-cast-this-box`). Include S32-P11 (harvest
   username scrub, failing test first). No helper test suites beside a leg or gate.
3. Then on GPU: the A8 V − X decider (stage-3 shape: positives on X, rehearsal, v8, pilot, sizing re-check, s1 / s2 / reload) and
   part 2's Wave 1 + tg1 (N16 base gate first: the part-2 tg1 v8 binds N16 `be4e0fffd`'s suite receipt).
4. Before each run: arm worktrees clean (move harvested rows out, byte-checked vs `main`, S32-P7); `mediaanalysisd` idle (it made
   tg1 s1 / s2 speed-invalid, S32-P10); power 140 W / 28 V.

## Launchers and records (stage 4, `$STACK_WORKDIR/m76/p426/`)

- `st4/launch_wave1.sh` (Wave 1), `st4/tg1_rehearsal.sh <tag> '<date>'`, `st4/tg1_v8.sh <r1x> <r1v> <r2> <r3>`, `st4/launch_tg1.sh`;
  all strip the session env. tg1 run dir `st4/wave2/tg1/` (out-base must be a child of `st4/wave2/`, S32-P8); rehearsal
  `rehearsal/st4/20261201a/` (publish root: a shared clone of `main`, P576). Frozen `st4/frozen.s4.json`; v8 `2aac78d8…`.
- Evidence staging (manual this session): verify each `destination: evidence` file of every HARVEST.json by `published_sha256`,
  copy into a sparse `evidence` worktree at its published path, scan username / home path / hostname / tokens, scrub to `<user>`
  with `SCRUB_MANIFEST.json` entries (S32-P11).

## Worktrees and scratch (each: resolution)

- `worktrees/m76-st4-{n16,x,v}`: stage-4 arms — keep through part 2's readout.
- `worktrees/evidence-s32` (sparse, branch `evidence`): the evidence commit `2e30d73c3` — remove after the C405 push.
- `worktrees/m76-g3-{n16,x}`, `m76-g2-{n16,x}`: superseded stage-3 arms — remove after the stage-4 readout.
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: stage 1–3 — keep until stage 4 is done.
- `fe-s31e/{impl,tests}` (worktrees): S31-P13 build, merged — remove (`unlink` `.venv-bench` first).
- `fe-s32a/`: part-2 design review material and raw outputs — keep (records in `docs/reviews/s32-part2-design/`).
- Scratch to keep: `m76/p426/st4/` (incl. `arm-rows-wave1/`, `wave2/tg1/`), `m76/p426/rehearsal/st4/`, and session 31's list.

## Next, after stage 4

Panel for V − X (and V − N16) → README → the operator's V call; then C395 (fork reconcile), phase 6 (CPU items as session 31's
handoff listed: M68 / P503, S29-P9, Y10, piicheck line count, C357 hook, tg1 carrier audit, G3, C149, P478, P402, S30-P2, S31-P7,
C397 server-side `finish_reason`).

## Rules learned (session 32)

- A stage's out-base / run dir is a child of its scratch root; check the parent rule before writing records (S32-P8).
- Arm worktrees collect harvested rows; move them (byte-checked) before the next freeze (S32-P7).
- Harvest scrubs paths, not bare usernames: scan evidence before every evidence commit (S32-P11).
- When a stage grows, revisit "push once at the end" — exposure is measured in GPU-days (C405).
