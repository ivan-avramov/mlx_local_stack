# Handoff — 2026-11-29 (session 31 → 32: M76 X SHIPPED; stage 4 next)

THE one handoff. Read this, then `docs/PLAN.md` row **M85** and M76, then `docs/open-questions.md` top entries (newest first:
C399, S31-P9 … S31-P1). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S32-P<n>`.
Decisions: session 31 ruled C399 (next **C400**).

Operator stance (C385, C390, C394, C398): bias for quality; declarative, intent-oriented solutions; the designer decides everything
within its authority as recorded lead calls (process calls, review rounds within the cap, tests, four-eyes Go / Accept); the operator
sees only major calls (picks / ship, pushes, phase 4 / 5, anything AGENTS reserves). Every push needs its own word. A change that
alters what the daily driver serves (this checkout's `main_models.yaml`) waits off `main` until the operator approves (S31-P9).
S31 (operator): watch for ratholing — size a fix to the data, question the constraint when rounds keep finding one defect class.

## Goal

M76 is decided: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` ships TQ4 KV + `tq4_attention: m72_exact` + MTP ON (X), CERTIFIED M76
2026-11-29 (C399). Next: M76 stage 4 (V = `m72_v1` vs X, C396 (2)), then phase 6 and the C395 `release/0.7.0` reconciliation.

## Ruled / recorded this session

- **C399:** ship X; one push of `main` + `evidence` on a green full gate.
- S31-P4 / P7: S30-P12 re-scoped to an exact-name hook exemption (`exercism.local`, `diff_violations` only) — merged `c2a8e1f96`.
- S31-P6: the v8 record's `grader_image_id` was mis-typed in `build_inputs.json` (the tg2 grader's id); B8-A8 accepts a sealed
  erratum (`run/v8_erratum.json`, `13e226c0`) for that one field; v8 freezes now MEASURE the id (`0b61f09db`).
- S31-P5: re-check s1 acknowledged (safe side). S31-P8: panel complete (576 A8 verdicts; A2 `p0096` re-judged), 0 flags.

## State

- Readout (`benchmark/results/m76/SIGNALS.md`): A8 PASS +2.5 pp [−3.1, +9.4], loss bound 3.1 pp at α* 0.001; per language cpp +5,
  java +5, javascript 0, rust 0 pp; 0 promoted `tool_call_runaway`; panel A8 0.495 / 0.502. Costs: −13 GB at 256K, decode 0.80× at
  8K–128K / 0.97× beyond, prefill 0.95–0.98×.
- `main`: the ship change `b817de144`, tests `4359c3041`, this handoff; push of `main` (`096a41a33..`) and `evidence`
  (`162f5a584..f4fb16881`) per C399 after the gate — check `git log origin/main` for whether it happened.
- `evidence` (local commits): `5e16e6b04` S28 namespace move, `ca7290bd9` stopped-run evidence, `f4fb16881` C397 evidence + the
  pre-freeze rehearsal manifests the erratum cites.
- Local branch `archive/s31-ship-on-main` = the superseded tip with the ship change on `main` (S31-P9); remove after the push.
- Host: Homebrew last upgraded 2026-11-25 05:13Z; the decider is over, so host updates are free again.

## Next (in order)

1. **Stage 4 prep (C396 (2)):** the F45 arm builder (`bench.p475_kv`) refuses the shipped registry as its base (the base entry
   already has `tq4_attention`; tests now read the native16 base from git at `9076bcfce`) — stage 4 needs arms built on the X-shipped
   registry (V vs X, the sentinel X reruns on A1 / A5 / A7, ≈ 2 GPU-days, trend calls to the operator at each axis boundary). Own
   proposal (it changes how arms derive from the registry), then arm build → v8 (now measured grader id) → legs.
2. C395 after M76: reconcile `release/0.7.0` (+ its `sable-docs` base) into the fork mains → carry-over identity check → serial
   prefix reuse on X (prerequisite: TQ4 checkpoint support; today `_serial_text_apc` is off when `kv_bits` is set).
3. Phase 6 (CPU): M68 / P503 + S29-P9 + Y10 (+ `test_runserver_term` under load, S30-P16; `test_a_real_p426_leg_harvests_without_a_
   scrub_refusal` fails under the interactive session env, passes in the gate — S30-P4); `piicheck` `\ No newline` line count (Sol
   r3 P5); vmmap census bound; C357 PII hook; tg1 carrier audit; G3, C149, P478, P402; arm prep checks the pair's inventory digest +
   session env volatile in the pair gate (S30-P2); collapse S30-P10's harvest vector filter into the exact-name rule (S31-P7).
4. Server-side `finish_reason: "length"` for a budget-cut tool call (C397 separate proposal), bundled with the C395 stack.

## Worktrees and scratch (each: resolution)

- `worktrees/m76-g3-{n16,x}`, `m76-g2-{n16,x}`, `m76-ship`: remove after the push (keep `m76-g3-x` if stage 4 reuses it).
- `worktrees/evidence-s31`: remove after the push.
- `fe-s30e/`, `fe-s31a/`, `fe-s31b/`, `fe-s31c/` (worktrees `impl` / `tests`): records kept in `docs/reviews/`; raw material stays
  in scratch (quotes PII patterns); remove the worktrees (`unlink` the `.venv-bench` symlinks first).
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: keep until stage 4 is done.
- Scratch to keep: `m76/p426/{wave2.tg2,wave2.tg2-s30-runaway-unaccounted,rehearsal.tg2,exec-latency-s29}/`,
  `m76/panel-a2-p0096-first-attempt/`.

## Rules learned (session 31)

- Size a guard fix to the data: list what the real records trip before designing a mechanism (S31-P4).
- A typed box-ops input that names a measured fact is a defect waiting: freezes measure, inputs may only confirm (S31-P6).
- A change to the served registry is a daily-driver change: prepare it off `main` until the operator's word (S31-P9).
- Judge contexts hold one order per item (S26-P18); a failed judge call with no output is a one-item harness fault (S31-P8).
- Launch sequencers / gates only through the env-stripping launchers; no BUSY strings in your own command line (S30).

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`), plus `archive/s31-ship-on-main`.
