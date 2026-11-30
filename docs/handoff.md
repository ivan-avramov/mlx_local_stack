# Handoff — 2026-11-29 (session 31 → 32: M76 stage 4 Wave 1 RUNNING; X shipped)

THE one handoff. Read this, then `docs/PLAN.md` row **M85**, then `docs/open-questions.md` top entries (newest first: C401, S31-P15,
S31-P14 … S31-P1, C400, C399). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S32-P<n>`.
Decisions: session 31 ruled C399, C400, C401 (next **C402**).

Operator stance (C385, C390, C394, C398): bias for quality; declarative, intent-oriented solutions; the designer decides everything
within its authority as recorded lead calls (process, review rounds within the cap, tests, four-eyes Go / Accept, run-time calls);
the operator sees only major calls (picks / ship, pushes, phase 4 / 5, anything AGENTS reserves). Every push needs its own word.
A change to what the daily driver serves (this checkout's `main_models.yaml`) waits off `main` until the operator approves (S31-P9).
Watch for ratholing: size a fix to the data; when rounds keep finding one defect class, question the constraint (S31-P4).
Confirm in the first reply that C394 / C398 / C400 / C401 carry into session 32.

## Goal

M76 stage 4 part 1: V (`tq4_attention: m72_v1`, decode 1.36–1.41× native16 at 196K–256K, same memory, not exact) vs the shipped X
(`m72_exact`) on A1 / A2 / A3 / A4 / A5 (Wave 1) and A7 (tg1), stage-3 rules (C396 (2), C400, spec `docs/specs/s31-m76-stage4.md`
v1.2). V ships only if V − X AND V − N16 both PASS (part 2, not built — S31-P15 call 1).

## Shipped / pushed this session

- X shipped (C399, CERTIFIED M76 2026-11-29): `main` pushed `096a41a33..22ec6d50f` (gate PASS), `evidence` `162f5a584..f4fb16881`.
- Local, unpushed after `22ec6d50f`: the stage-4 machinery `996f55aef` (S31-P13, four-eyes strict), docs through the S31-P15 entry.
  Push at the end of stage 4 after one quiet-box gate (S31-P15 call 4, operator's word).

## FIRST (in order)

1. **Stage 4 Wave 1 is RUNNING** (launched 2026-11-29 17:26 PST = 2026-11-30 01:26Z — the sequence log is box-local PST; the first leg
   `math500-m76-st4-x-smoke` ended VALID and harvested 17:40 PST; `$STACK_WORKDIR/m76/p426/st4/launch_wave1.sh`; pid in
   `st4/wave1.pid`; log `st4/wave1/sequence.log`, stdout `st4/wave1.stdout`): 30 legs, block 1 X → V, block 2 V → X, M1 dropped.
   Arms `$STACK_WORKDIR/worktrees/m76-st4-{n16,x,v}` (branches `m76-st4-{base,x,v}`): base `be4e0fffd` (= shipped main `996f55aef`
   + KV keys restored), X `38a59f881`, V `dfe4e19e4`; frozen `st4/frozen.s4.json` (`07521621…`). Relaunch / resume ONLY via the
   launcher (session env stripped); never BUSY strings in your own command line. Each leg runs its own 5-minute watcher.
2. When Wave 1 ends: harvest is per leg (`benchmark/results/m76/wave1.st4/`); B8 / signals for stage 4:
   `p426_verify --lever kv all --pair x,v --stage 4 --out benchmark/results/m76/st4/B8.json …`, then `p426_signals all --lever kv
   --stage 4 …` into `benchmark/results/m76/st4/`. Bring the operator the A1 / A5 trend call (C396 (3)) with the part-2 call.
3. Then tg1 (A7): tg1 rehearsal (`p426_freeze rehearsal --stage 4 …`, scratch `m76/p426/rehearsal/st4/`), a quiet-box full gate of
   the X arm commit `38a59f881` (the v8 binds the reference arm's suite receipt; `m76/p426/s30-gate/run_gate.sh <sha>`), v8
   (`--stage 4`, bound to the Wave 1 record's x / v commits), pilot pair, s1 / s2 / reload (sessions from stage 3's B7 plan).
   Look at `p426_wave2.py --stage 4` and the stage-3 launchers (`m76/p426/wave2.tg2/launch_s30.sh`) for the shape.
4. Never run helper test suites or a gate beside a leg (S30-P16); power 140 W / 28 V; one docker suite at a time.

## Ruled at the end of session 31 (C401, answers S31-P15)

1. Part 2 (V − N16): decided at the Wave 1 trend call — build only if V − X trends PASS (bring that call to the operator).
2. Part 2 reruns N16 (stage-3 N16 legs not reused).
3. The after-cap stage-4 fix (spoofed `--workdir`) is accepted.
4. Push `main` once at the end of stage 4 after a quiet-box gate — ask the operator's word for that push.

## Next, after stage 4

1. Stage 4 readout + the subjective panel for V − X (members `benchmark/results/m76/panel.st4/`, two families, both orders,
   one order per judge context — S26-P18) → README → the operator's V call (only with part 2).
2. C395: reconcile `release/0.7.0` (+ `sable-docs`) into the fork mains → carry-over identity check → serial prefix reuse on X
   (prerequisite: TQ4 checkpoint support).
3. Phase 6 (CPU): M68 / P503 + S29-P9 + Y10 (+ `test_runserver_term` under load, S30-P16; `test_a_real_p426_leg_harvests_without_
   a_scrub_refusal` fails under an agent session env, passes in the gate — S30-P4); `piicheck` `\ No newline` line count; C357 PII
   hook; tg1 carrier audit; G3, C149, P478, P402; S30-P2 arm-prep inventory check; collapse S30-P10's harvest filter into the
   exact-name rule (S31-P7); server-side `finish_reason: "length"` for a budget-cut tool call (C397), with C395.

## Worktrees and scratch (each: resolution)

- `worktrees/m76-st4-{n16,x,v}`: stage 4 arms — keep until the stage-4 readout (and part 2).
- `worktrees/m76-g3-{n16,x}`, `m76-g2-{n16,x}`: superseded stage-3 arms — remove after the stage-4 readout.
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: stage 1–3 — keep until stage 4 is done.
- `fe-s31e/{impl,tests}` (worktrees): the S31-P13 build, accepted and merged — remove (`unlink` `.venv-bench` first); raw review
  material stays in `fe-s30e/`, `fe-s31a/` … `fe-s31e/` (quotes PII patterns; records in `docs/reviews/`).
- Scratch to keep: `m76/p426/st4/`, `m76/p426/{wave2.tg2,wave2.tg2-s30-runaway-unaccounted,rehearsal.tg2,exec-latency-s29}/`,
  `m76/panel-a2-p0096-first-attempt/`.

## Rules learned (session 31)

- Size a guard fix to the data; list every consumer of a rule before scoping it to one entry point (S31-P4, S31-P10).
- A typed input naming a measured fact is a defect waiting: freezes measure, inputs only confirm (S31-P6).
- Real-record tests must read committed records, not scratch copies (they never ran in the gate, S31-P10).
- Never strip `git show` output when writing a file back (the trailing blank line; S31-P14).
- Judge contexts hold one order per item; a failed judge call with no output is a one-item harness fault (S31-P8).

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`).
