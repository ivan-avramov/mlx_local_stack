# Handoff — 2026-11-27 (session 30 → 31: the C397-identity A8 decider RUNNING)

THE one handoff. Read this, then `docs/PLAN.md` row **M85** and M76, then `docs/open-questions.md` top entries (newest first:
S30-P17 … S30-P1, C398 … C394). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S31-P<n>`.
Decisions: session 30 ruled C394 – C398 (next **C399**).

Operator stance (C385, C390, C394, C398): bias for quality; declarative, intent-oriented solutions; the designer decides everything
within its authority as recorded lead calls — incl. process calls (review rounds within the cap, tests, four-eyes logistics, Go /
Accept); the operator sees only major calls (picks / ship, pushes, phase 4 / 5, anything AGENTS reserves). Every push needs its own
word. Confirm in the first reply that C394 / C398 carry into session 31.

## Goal

Certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on TQ4 KV + `tq4_attention: m72_exact` + MTP ON (X) as the shipped default
(−13 GB at 256K). A1 / A5 / A7 PASS (stage 3a) and carry to the new stack (S29-P34). A8 (tg2) reruns on the C397 identity (a model
runaway is an item outcome, never a voided leg), build s4. Readout: C379 + C392 + the pre-registered S30-P13 sensitivity readout.

## Ruled this session (details in open-questions)

- **C395:** `release/0.7.0` perf work out of M76; after M76: reconcile it → pre-registered carry-over identity check → serial prefix
  reuse as its own lever on X (prerequisite: checkpoint support for TQ4 caches; today `_serial_text_apc` is off when `kv_bits` is set).
- **C396:** ship X subject to the A8 readout (PASS → the ship change as one push point; C392 flag → PROVISIONAL; HOLD / FAIL →
  the operator). Stage 4 (V = `m72_v1` vs X) RUNS after the ship decision on s4 (X reruns on A1 / A5 / A7 by the sentinel, ≈ 2
  GPU-days), with trend calls to the operator at each axis boundary.
- **C397:** fix the platform for model runaways (option B), new tg2 identity, rerun the decider. Server-side `finish_reason: "length"`
  for a budget-cut tool call (and the ≈ 4 min finish delay on a 100K-token call) → a separate proposal bundled with the C395 stack.
- **C398:** process calls are the designer's; a third Sol / GLM verify where useful (within the 3-round cap).

## FIRST (in order)

1. **The decider is RUNNING** (launched 2026-11-27 15:06Z, `$STACK_WORKDIR/m76/p426/wave2.tg2/launch_s30.sh`; sequencer pid in
   `wave2.tg2/sequencer.pid`; log `wave2.tg2/sequence.log`). Arms N16 `6ab9ea24b`, X `b63ccb7fd` (`worktrees/m76-g3-{n16,x}`); v8
   `6455e296…`; positives `bdd259db…`; rehearsal manifest `20261127d` (R2 INVALID as injected, R3 VALID, R4 PROMOTED). Relaunch /
   resume ONLY with `launch_s30.sh` (+ flags): never from a raw shell (session env splits pairs at the env pair gate), never with
   BUSY strings (`run_tg2_chain`, `bench.p426_wave2`, `mlx_vlm.server`, …) anywhere in your own command line (the gate / chain busy
   detectors match your shell's argv).
2. Expected stop: re-check s1 outside the grid → acknowledge with `launch_s30.sh --recheck-ack <sha> --recheck-ack-by designer
   --recheck-ack-ruling C398` after reading `run/recheck-s1.json` (S30-P6 did the same; outside on the safe side is fine). A leg with
   a model runaway now continues (`PROMOTED … tool_call_runaway` in its RUNLOG) — check each one is real (server log) when you see it.
3. Never run helper test suites (four-eyes) beside a gate or a leg (S30-P16). Power 140 W / 28 V; one docker suite at a time.
4. **S30-P12** (the commit hook applies S30-P10's marked-vector exemption): candidate 4 in `$STACK_WORKDIR/fe-s30e/impl` (diff
   `fe-s30e/candidate4.diff`), 607 / 607 frozen tests (`fe-s30e/frozen/s30e_frozen`); design opinion r1 + verify r2 done, fix rounds
   1–3 done (header block parsing; `"\n"`-only split; Unicode labels; per-added-line scanning). Remaining: verify r3 (Sol + GLM) on
   candidate 4 — run it between legs ONLY if no gate / leg is affected (it is read-only, cursor-agent), then Accept, then merge into
   `main` AFTER the decider (it also tightens the harvest gate: no harness change under a live run). Needed to commit any
   `positives.json` (the hook refuses its marked `.local` test vector until then).

## State

- `main` pushed at `096a41a33`. Local, unpushed: S29 + S30 commits through `a4aba0fbb` (C397 `49a0b3c84`, S30-P3 `49f6df2db`, S30-P5
  `08e3695fd`, S30-P10 `cd4347db3`, the R4 fixes `bc66741d2` (schedule) / `30f2747f4` (budget 560) / `f268eac36` (shape), docs,
  data moves; the arms carry the same changes as cherry-picks on `096a41a33`). Real-record tests on `main` fail until the rerun's data lands (B8-A8 / SIGNALS point at the moved S28 records) — that
  is why the arms sit on `096a41a33` + cherry-picks.
- Superseded: `benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/` (the stopped S29-identity run, committed `5f94d3b19`; its
  `run/` files are in the working tree, UNTRACKED — commit them once S30-P12 is merged).
- The new run's harvests use `main`'s harvest code (S30-P3 and S30-P10 merged), so its end-of-run publication should pass; COMMITTING
  its records still needs S30-P12.
- Host: Homebrew upgrade 2026-11-25 05:13Z (node _4, rg 16.0, uv 0.13.10; the probe pins opencode 2.0.20).
- Latency logger `$STACK_WORKDIR/m76/p426/exec-latency-s29/` (pid file) running since S29: after the decider stop it and seal
  `run/exec_latency.json` per run window (S29 format: `benchmark/results/m76/wave2.tg2-s28-cpp-untestable/run/exec_latency.json`).
- `evidence` (pushed `162f5a584`): move superseded A8 evidence paths (`wave2.tg2/…` → the two superseded namespaces) BEFORE committing
  the new run's evidence (same paths would collide).

## Next, after the decider

1. Harvest / publish → seal exec latency → merge S30-P12 → commit the run's records (+ the stopped run's `run/` files) → B8 / B8-A8 →
   signals with C392 + the S30-P13 sensitivity readout (X s2 `rust/react` forced to fail if it passed; both verdicts to the operator if
   they differ) → README (runaway tax incl. `tool_call_runaway`; the S29-identity X runaway reported descriptively).
2. The subjective panel (C161: A2's missing verdict, A8-s1 / A8-s2 as build s4 via S30-P5), exported in place under
   `benchmark/results/m76/panel/` beside `B8-A8.json`; two families, both orders.
3. Phase 4 per C396 → the ship change + push point to the operator (with the X-vs-prefix-reuse trade-off of C395). Then stage 4 (C396).
4. Phase 6 (CPU): M68 / P503 + S29-P9 + Y10 (+ `test_runserver_term` under load, S30-P16; `test_a_real_p426_leg_harvests_without_a_scrub_
   refusal` fails under the interactive session env, passes in the gate — S30-P4); vmmap census bound; C357 PII hook; tg1 carrier audit;
   G3, C149, P478, P402; arm prep checks the pair's inventory digest + interactive-session env volatile in the pair gate (S30-P2).

## Worktrees and scratch (each: resolution)

- `worktrees/m76-g3-{n16,x}`: the C397-identity arms (branches `m76-g3-*`) — keep until the A8 readout.
- `worktrees/m76-g2-{n16,x}`: old-stack arms — remove after the A8 readout.
- `fe-s30e/{impl,tests}` (worktrees): S30-P12 build — Accept, merge, records to `docs/reviews/s30-hook-allowed-vectors/` (ledger only;
  raw reports quote PII patterns → keep in scratch), then remove (`unlink` the `src/*` and `.venv-bench` symlinks first).
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: keep until stage 4 is done.
- Scratch, keep until the readout: `m76/p426/{wave2.tg2,wave2.tg2-s30-runaway-unaccounted,wave2.tg2-s28-cpp-untestable,tg2-s29,tg2-s30,
  tg2-s30b,rehearsal.tg2,exec-latency-s29,s30-gate}/`, `m76/carry-over/`, `s29-cpp-read/`, `fe-s30{a,b,c,d,f}/` (helper outputs;
  `fe-s30d/record/` holds S30-P10's raw review record).

## Rules learned (session 30)

- Launch sequencers / gates only through the env-stripping launchers; never put BUSY strings in your own command line.
- The opencv clobber race recurs on every arm build; check arms with the gate's own `_inventory` digest, never `pip freeze`.
- No harness code on `main` changes while a run is live (each leg's harvest runs `bench.p426_harvest` from `$STACK_REPO`).
- A model outcome can surface in a stream shape the harness does not know: classify by the server's own record, never void a leg.
- A real-engine known positive finds what replaying one real record cannot (R4 found two defects in an accepted, triple-reviewed build).
- Never run helper test suites beside a gate or a leg; a load-sensitive test failure is root-caused, then rerun on a quiet box.
- Guards that refuse correct records get fixed, not bypassed (no `--no-verify`; no bulk-marking of hook-flagged lines).
- zsh: `${=VAR}` to split; guard `rmdir` / `rm` targets with `${VAR:?}`; the box's local time is PST (logs mix local and UTC).

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`).
