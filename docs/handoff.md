# Handoff — 2026-11-26 (session 30, in flight: C397 — runaway accounting build, then a NEW tg2 identity and the A8 decider rerun)

THE one handoff. Read this, then `docs/PLAN.md` row **M85** and M76, then `docs/open-questions.md` top entries (newest first:
C397, S30-P7, C396, S30-P6, C395, S30-P5 … S30-P1, C394). Model names: FULL registry names only. Review rounds: 3 per artifact.
Label points `S30-P<n>` (next S30-P8). Decisions: session 30 ruled C394 – C397 (next **C398**).

Operator stance (C385, C390, C394): bias for quality; declarative, intent-oriented solutions; the designer decides everything within
its authority as recorded lead calls; the operator sees only blockers and push points. Every push needs its own word.

## Goal

Certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on TQ4 KV + `tq4_attention: m72_exact` + MTP ON (X) as the shipped default
(−13 GB at 256K). A1 / A5 / A7 PASS (stage 3a) and carry to the new stack (S29-P34). A8 (tg2) reruns on a harness that accounts
model runaways as item outcomes (C397), build s4. Readout rules pre-registered: C379 + C392.

## Ruled this session

- **C395:** `release/0.7.0` perf work out of the decider; after M76: reconcile → carry-over identity check → prefix-reuse lever on X
  (needs TQ4 checkpoint support first) → daily-driver enablement is the operator's.
- **C396:** ship X subject to the A8 readout (PASS → ship change as one push point; C392 flag → PROVISIONAL; HOLD / FAIL → the
  operator). Stage 4 (V vs X) RUNS after the ship decision on s4; trend calls at each axis boundary.
- **C397 (S30-P7):** `tg2-m76-x-s2.a1` went INVALID on a model runaway (full 102,400-token budget inside a streamed `write` tool call
  → server "incomplete tool call" error → §4.3 DNF refused → leg abort). Option B: fix the platform (spec
  `docs/specs/s30-runaway-accounting.md` v1.1, four-eyes STRICT), new tg2 identity, rerun the decider. Server-side
  `finish_reason: "length"` fix → separate, bundled with the C395 merged stack.

## Open with the operator

- Whether stage 4's A1 / A5 / A7 legs (V + the sentinel's X reruns; independent of the tg2 harness) may run on the idle GPU during
  the C397 build (only reorders C396) — asked 2026-11-26, no answer yet.

## FIRST (in order)

1. C397 build in flight in `$STACK_WORKDIR/fe-s30c/{impl,tests}` (implementer Claude Opus 5.5, test-writer Claude Sonnet 5.5;
   panel Sol + GLM; design review r1 adopted → v1.1). Next: freeze the tests when delivery 1 returns (BEFORE revealing the
   candidate), second delivery, strict verify, Accept, merge. Real records of the failed item: `fe-s30c/*/.s30c-material/reference/`.
2. Then the new identity on `m76-g3-{n16,x}` rebuilt at the merged head: positives (incl. the new real-engine runaway positive,
   AC5) → rehearsal → v8 → pilot pair → s1 / s2 / reload. Launch ONLY via a `launch_s30.sh`-style launcher (strips session env).
   The 4 docker-touching suites held back by S30-P3 + any docker suite of the C397 build: one at a time, never during a leg.
3. Power 140 W / 28 V; check processes by pid / port only.

## State

- `main` pushed at `096a41a33`. Local, unpushed: S29's commits + S30 (docs, S30-P3 `49f6df2db`, S30-P5 `08e3695fd` merged, the C397
  spec). Real-record tests fail until the rerun's data lands.
- The S29-identity decider is STOPPED: pilots `tg2-m76-n16-pilot.a2` / `tg2-m76-x-pilot.a3` VALID, s1 pair VALID (dossier PASS,
  re-check acknowledged S30-P6), `tg2-m76-x-s2.a1` INVALID (the runaway). All superseded by the C397 identity; keep as records
  (move to a `wave2.tg2-s30-runaway-unaccounted/` namespace before the new identity uses `wave2.tg2/`, as S29-P26 did).
- The run files of the stopped run were never published (the email refusal, now fixed on `main`).
- Host: Homebrew upgrade 2026-11-25 05:13Z (node _4, rg 16.0, uv 0.13.10; the probe pins opencode 2.0.20).
- Latency logger `m76/p426/exec-latency-s29/` (pid file): stop and seal as in S29 when the namespace moves.
- `evidence` (pushed `162f5a584`): move superseded A8 evidence paths before committing new evidence.

## Next, after the new decider

1. Harvest → publish → seal exec latency → B8 / B8-A8 → signals (C392) → README (runaway tax now includes `tool_call_runaway`).
2. The subjective panel (C161; A8 members build s4 via S30-P5), exported in place beside `B8-A8.json`.
3. Phase 4 per C396 → push point. Phase 5: stage 4 (C396). C395 queue (reconcile release line + the server `finish_reason` fix).
4. Phase 6 (CPU): M68 / P503 + S29-P9 + Y10; vmmap census bound; C357 PII hook; tg1 carrier audit; G3, C149, P478, P402; arm prep
   checks the pair's inventory digest + interactive-session env volatile (S30-P2); the username-in-pytest-temp-path test (S30-P4).

## Worktrees and scratch (each: resolution)

- `worktrees/m76-g3-{n16,x}`: phase 2 arms — rebuild at the C397 head; keep until the A8 readout.
- `worktrees/m76-g2-{n16,x}`: old-stack arms — remove after the A8 readout.
- `fe-s30c/{impl,tests}` (worktrees): the C397 build — remove after Accept + records in `docs/reviews/s30-runaway-accounting/`.
- `m76-w2-*`, `m76-q-*`, `m76-f45-*`: keep until stage 4 is done.
- Scratch, keep until the readout: `m76/p426/{wave2.tg2,wave2.tg2-s28-cpp-untestable,tg2-s29,rehearsal.tg2,exec-latency-s29}/`,
  `m76/carry-over/`, `s29-cpp-read/`, `fe-s30a/`, `fe-s30b/`.

## Rules learned (session 30)

- A sequencer launched from a new Claude Code session splits a pair at the env pair gate: launch only via `launch_s30.sh`.
- The opencv clobber race recurs on every arm build; check arms with the gate's own `_inventory` digest, never `pip freeze`.
- Each leg's harvest runs `bench.p426_harvest` from `$STACK_REPO`: no harness code on `main` changes while a run is live.
- A model outcome can surface in a stream shape the harness does not know; classify by the server's own record, never void a leg.
- zsh: `${=VAR}` to split; guard `rmdir`/`rm` targets with `${VAR:?}`.

## Archives (local, no push)

Unchanged from session 28 (`$STACK_WORKDIR/archive/*`, branches `archive/*`).
