# Handoff — 2026-11-25 (session 29 → 30: PLAN M85 phase 2 — the new-identity A8 chain STOPPED at the X pilot (pair gate: interpreters differ))

THE one handoff. Read this, then `docs/PLAN.md` row **M85** (the phased plan) and M76, then `docs/open-questions.md` top entries
(newest first: S29-P37 … S29-P1, C393 … C383). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points
`S30-P<n>`. Decisions: session 29 ruled C383–C393 (next **C394**).

Operator stance (C385, C390): bias for quality; declarative, intent-oriented solutions; **the designer decides everything within its
authority (design calls, four-eyes Go / Accept, run-time calls, reruns, holds, acks) as recorded lead calls; bring the operator only
blockers and push points.** Every push needs its own word. Run-time grants were session-scoped (C383 / C388): confirm C390 carries
into session 30 in the first reply.

## Goal

Certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on TQ4 KV + `tq4_attention: m72_exact` + MTP ON (X) as the shipped default
(−13 GB at 256K). A1 / A5 / A7 PASS (stage 3a) and **carry to the new stack** (S29-P34: old vs new greedy-identical). A8 (tg2) is
RERUN on a harness where the agent can test (the first A8 PASS is SUPERSEDED: cpp could not build / run tests, S29-P26). Readout rules
pre-registered: C379 (A8 verdict) + **C392** (per-language floor printed; any language < −5 pp → PROVISIONAL, flagged, operator; then a
conditional 2-session extension of that language).

## FIRST (in order)

1. **Fix the X pilot stop (S29-P37).** `tg2-m76-x-pilot.a1` INVALID after 6 min: `CHAIN ABORT: pair gate: interpreters: the
   interpreters' paths, content inventories or editable source trees differ` (RUNLOG under `$STACK_WORKDIR/m76/p426/wave2.tg2/`).
   N16 pilot VALID. Likely cause: the new arms `m76-g3-{n16,x}` got their venvs from `p475_kv.prepare` (`uv sync --frozen` per
   worktree); session 28 built the g2 arms' venvs by the shared procedure in `$STACK_WORKDIR/m76/p426/g2-venvs/` (`g2-venvs.log`:
   "venvs ok"). Rebuild the g3 venvs that way, verify the pair gate's interpreter inventory, rerun the X pilot
   (`--rerun tg2-m76-x-pilot --rerun-reason …`: INVALID before any item reached a result = a harness setup fault).
2. **Fix the run-file publication refusal.** The same stop logged `run files NOT published: HarvestError: quarantined positives.json:
   email`. NOT the operator's address (0 hits): find the email-shaped string the scrub matched in
   `$STACK_WORKDIR/m76/p426/wave2.tg2/run/positives.json` (the new S29 `testable` record? model output?), decide by intent, fix
   test-first if it is a harness gap.
3. Then let the chain run: pilot gate → amendment → s1 / s2 / reload (≈ 1 day). Re-check s1 will likely stop outside the grid:
   acknowledge with the K2 flags, e.g. `--recheck-ack <sha> --recheck-ack-by designer --recheck-ack-ruling C390`.
4. Power 140 W / 28 V; `env -u CLAUDE_CODE_CHILD_NOTES_DIR` for legs / gates; never two docker test suites at once; a quiet box (no
   Homebrew upgrade while the chain runs, though C384 only records it); check processes by pid / port only.

## State

- `main` pushed at `096a41a33` (phase 1: testable tg2 harness = new identity, K1 race as accounting, K2 ack actor, V1 vision rubric;
  rebased onto the 2026-11-20 upstream fork sync: mlx-vlm `2e374e05`, mlx-serve `0555b2fe`; `../mlx-vlm` fast-forwarded to it).
  **Local, unpushed** (needs a gate + the operator's word; real-record tests fail until the rerun's data lands, because B8-A8 / SIGNALS
  still point at the moved records): `9745e6bcf` carry-over instrument, `30e7c1c92` carry-over data, `c129dc449` KV build s4,
  `4a7481b95` the superseded A8 records → `benchmark/results/m76/wave2.tg2-s28-cpp-untestable/`, plus docs.
- New identity: positives PASS `82ff93bf` (`m76/p426/tg2-s29/run/`); rehearsal `20261125a`; v8 `8a259dbf` (build s4); frozen prompt
  date `Wed Nov 25 2026`; launch `m76/p426/wave2.tg2/launch_decider.sh`; latency logger `m76/p426/exec-latency-s29/` (pid file; stop
  after the decider and seal `run/exec_latency.json` as in session 29, converting box-local times with America/Los_Angeles).
- `evidence` (pushed `162f5a584`) holds the superseded A8 evidence at `benchmark/results/m76/wave2.tg2/…`: move those paths to
  `wave2.tg2-s28-cpp-untestable/` on the evidence branch BEFORE committing the rerun's evidence (same paths would collide).

## Next, after the decider

1. Harvest; seal exec latency; B8 / B8-A8 → signals with C392's rules → README (the superseded A8 row replaced; cpp with its
   ≈ 16.8 pp floor).
2. Before the panel: the panel's A8 members must carry build s4 (`p426_panel.KV_PANEL_BUILD = "s3"` stamps every KV member;
   S29-P36) — small four-eyes light. Then the subjective panel (C161: A2's missing verdict, A8-s1 / A8-s2, two families, both orders;
   re-export on the new data).
3. Phase 4: the ship recommendation → the operator. Phase 5: stage 4 (V) run or skip → the operator.
4. Phase 6 (CPU, interleave): M68 / P503 + S29-P9 + Y10; vmmap census bound (S28-P24); C357 PII hook; tg1 carrier audit for over-broad
   denies; G3, C149, P478, P402.

## Worktrees and scratch (each: resolution)

- `worktrees/m76-g3-{n16,x}`: the phase 2 arms — keep until the A8 readout.
- `worktrees/m76-g2-{n16,x}`: old-stack arms (the carry-over baseline) — remove after the A8 readout.
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: keep until the stage 4 decision.
- Scratch, keep until the readout: `m76/p426/{wave2.tg2,wave2.tg2-s28-cpp-untestable,tg2-s29,rehearsal.tg2,exec-latency-s29}/`,
  `m76/carry-over/`, `s29-cpp-read/`. The `fe-s29*` copies are removed (records under `docs/reviews/s29-*`).

## Rules learned (session 29)

- Host / toolchain changes are recorded, never blocking (C384); harvests list unrecognised files, never refuse (S29-P6).
- A guard that refuses correct records gets fixed, not overridden; rerunning a whole leg after its outcome is the operator's.
- Real-record acceptance before a gate: decider records exposed consumer bugs synthetic worlds could not (S29-P21, P22).
- Before a push, re-read what it publishes (S29-P27). Another workstream may push to `main` meanwhile: fetch, rebase, re-gate (C393).
- Measure before planning a fix (the cpp build deny: 39 / 40 sessions; all four languages shipped mostly-disabled tests).
- Per-language bounds have an item floor (≈ 16.8 pp at 20 items) no session count lowers (C392).
- zsh: `${=VAR}` to split; never pipe a command whose exit code matters; one docker suite at a time.

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`).
