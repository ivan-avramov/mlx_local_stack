# Handoff — 2026-11-25 (session 30, in flight: PLAN M85 phase 2 — the new-identity A8 decider RUNNING (s1 →))

THE one handoff. Read this, then `docs/PLAN.md` row **M85** and M76, then `docs/open-questions.md` top entries (newest first:
C396, S30-P6, C395, S30-P5 … S30-P1, C394). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S30-P<n>` (next
S30-P7). Decisions: session 30 ruled C394, C395, C396 (next **C397**).

Operator stance (C385, C390, C394): bias for quality; declarative, intent-oriented solutions; the designer decides everything within
its authority as recorded lead calls; the operator sees only blockers and push points. Every push needs its own word.

## Goal

Certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on TQ4 KV + `tq4_attention: m72_exact` + MTP ON (X) as the shipped default
(−13 GB at 256K). A1 / A5 / A7 PASS (stage 3a) and carry to the new stack (S29-P34). A8 (tg2) reruns on the testable harness,
build s4. Readout rules pre-registered: C379 (A8 verdict) + C392 (per-language floor; any language < −5 pp → PROVISIONAL, flagged).

## Ruled this session

- **C395:** `release/0.7.0` perf work stays out of the decider; after M76: reconcile it into the fork mains → pre-registered
  carry-over identity check (features OFF, vs s4) → serial prefix reuse as its own lever on X → daily-driver enablement is the
  operator's call.
- **C396:** ship X subject to the A8 readout (PASS → the designer prepares the registry / client change as one push point; C392 flag →
  PROVISIONAL; HOLD / FAIL → the operator). Stage 4 (V vs X) RUNS after the ship decision on s4 (X reruns on A1 / A5 / A7 by the
  sentinel, ≈ 2 GPU-days) during the C395 CPU window; trend report + continue / stop-early rec at each axis boundary.

## FIRST (in order)

1. The decider is running: sequencer `wave2.tg2/sequencer.pid`, launched by `wave2.tg2/launch_s30.sh` (strips interactive-session
   env, S30-P2; ALWAYS relaunch with it, never `launch_decider.sh`). Legs ≈ 5 h each (s1 n16 started 09:53Z, ETA ×0.94 of pred).
2. DONE (S30-P6): re-check s1 acknowledged 20:33Z; s2 running (X first). Earlier form of the ack, for reference:
   `launch_s30.sh --recheck-ack <sha> --recheck-ack-by designer --recheck-ack-ruling C394` (K2).
3. The end-of-run run-file publication WILL stop rc 4 (`positives.json: email`) until `s30/harvest-git-transport` is merged; after
   the decider: merge `s30/harvest-git-transport` (76ba73b9b) and `s30/panel-build` (6d9da5c55) into `main`, gate, then rerun the
   same `launch_s30.sh` (no flags) to publish. Run the 4 docker-touching suites held back (`test_m76_b4b1_fe_golden_tg1`,
   `test_m76_b4b1_fe_support`, `test_s27_impl_r1fix`, `test_s27_impl_r2fix`) on the merged head, one docker suite at a time.
4. Power 140 W / 28 V; never two docker test suites at once; check processes by pid / port only.

## State

- `main` pushed at `096a41a33`. Local, unpushed: S29's `9745e6bcf` … `1a37c94d9` (carry-over instrument / data, build s4, the
  superseded A8 records move, docs) + S30 docs (`46cbae167`, `47e6a6fce`, spec v1.2, `26c29666c`, `7f69a8cef`). Real-record tests
  fail until the rerun's data lands (B8-A8 / SIGNALS still point at the moved records).
- Local branches (not merged, each needs the gate + the operator's push word with main): `s30/harvest-git-transport` (S30-P3,
  four-eyes strict, accepted), `s30/panel-build` (S30-P5, four-eyes light, accepted). Records `docs/reviews/s30-*`.
- Phase 2 run: pilot pair `tg2-m76-n16-pilot.a2` / `tg2-m76-x-pilot.a3` VALID (pair gate passed after S30-P2: X `.venv-bench`
  opencv reinstalled → both `0e958558…`; session env stripped), pilot gate PASSED, amendment written. Superseded: n16-pilot.a1
  (VALID, other session env), x-pilot.a1 / a2 (INVALID, setup faults).
- Host: Homebrew upgrade 2026-11-25 05:13Z before every decider leg (node _4, rg 16.0, uv 0.13.10; the probe pins opencode 2.0.20).
- Latency logger `m76/p426/exec-latency-s29/` (pid file): stop after the decider and seal `run/exec_latency.json` as in S29
  (box-local times → America/Los_Angeles).
- `evidence` (pushed `162f5a584`): move the superseded A8 evidence paths to `wave2.tg2-s28-cpp-untestable/` BEFORE committing the
  rerun's evidence.

## Next, after the decider

1. Merge the two S30 branches → gate → publish run files (FIRST 3); harvest; seal exec latency; B8 / B8-A8 → signals with C392 → README.
2. The subjective panel (C161: A2's missing verdict, A8-s1 / A8-s2 — now build s4 via S30-P5; two families, both orders), exported
   in place under `benchmark/results/m76/panel/` beside `B8-A8.json` (the S30-P5 default lookup).
3. Phase 4: per C396 — A8 PASS → prepare the ship change (registry CERTIFIED, four carriers, clients, publish, README) → push point.
   Phase 5: stage 4 RUNS (C396) on s4 after the ship decision; trend calls to the operator at each axis boundary.
4. Phase 6 (CPU): M68 / P503 + S29-P9 + Y10; vmmap census bound (S28-P24); C357 PII hook; tg1 carrier audit; G3, C149, P478, P402;
   new: arm prep checks the pair's inventory digest + the gate treats interactive-session env as volatile (next identity, S30-P2);
   `test_a_real_p426_leg_harvests_without_a_scrub_refusal` fails in worktree copies (username in pytest temp path, S30-P4).

## Worktrees and scratch (each: resolution)

- `worktrees/m76-g3-{n16,x}`: the phase 2 arms — keep until the A8 readout.
- `worktrees/m76-g2-{n16,x}`: old-stack arms — remove after the A8 readout.
- `worktrees/s30-harvest-git` (branch `s30/harvest-git-transport`), `worktrees/s30-panel-build` (branch `s30/panel-build`): merge
  after the decider, then remove worktree + branch.
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: keep until the stage 4 decision.
- Scratch, keep until the readout: `m76/p426/{wave2.tg2,wave2.tg2-s28-cpp-untestable,tg2-s29,rehearsal.tg2,exec-latency-s29}/`,
  `m76/carry-over/`, `s29-cpp-read/`, `fe-s30a/`, `fe-s30b/` (helper outputs; records in `docs/reviews/s30-*`).

## Rules learned (session 30)

- A sequencer launched from a new Claude Code session splits a pair at the env pair gate: launch only via `launch_s30.sh`.
- The opencv clobber race recurs on every arm build; check arms with the gate's own `_inventory` digest, never `pip freeze`.
- Each leg's harvest runs `bench.p426_harvest` from `$STACK_REPO`: no harness code on `main` changes while a run is live.
- zsh: `${=VAR}` to split (again).

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`).
