# Handoff — 2026-11-26 (session 30, in flight: C397 — runaway accounting build, then a NEW tg2 identity and the A8 decider rerun)

THE one handoff. Read this, then `docs/PLAN.md` row **M85** and M76, then `docs/open-questions.md` top entries (newest first:
C397, S30-P7, C396, S30-P6, C395, S30-P5 … S30-P1, C394). Model names: FULL registry names only. Review rounds: 3 per artifact.
Label points `S30-P<n>` (next S30-P8). Decisions: session 30 ruled C394 – C398 (next **C399**).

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

Nothing. C398: process calls (review rounds within the cap, tests, four-eyes logistics) are the designer's; stop only for major calls.

## FIRST (in order)

1. **C397 ACCEPTED and on `main`** (`49a0b3c84`; record `docs/reviews/s30-runaway-accounting/`). The new arms: `m76-g3-n16` @
   `d7e5cb266` (= `096a41a33` + C397 cherry-picked; S29 pattern: the arm sits on the last gated commit before the S29 data move,
   whose real-record tests pass) and `m76-g3-x` @ `4a4dccd64` (+ the X registry commit). Venvs unchanged (same pins), inventory
   `.venv-bench` `0e958558…`, `.venv` `8f21180f…` — re-verify with the gate's own `_inventory` before the pilots.
2. The full gate of `d7e5cb266` is RUNNING (`$STACK_WORKDIR/m76/p426/s30-gate/run_gate.sh`, log `gate-d7e5cb266.log`, receipt under
   `$STACK_WORKDIR/gate/`). v8 binds its PASS receipt. A FAIL → read it before anything else.
3. S30-P10 (mDNS false positive) — merge into `main` BEFORE the positives (every harvest of the new run then uses it); its last
   test delivery is running in `fe-s30d/tests`.
4. Then, all launched with interactive-session env stripped (as `launch_s30.sh` does): positives on `m76-g3-n16` (main-clone at
   `d7e5cb266`) → rehearsal incl. the new R4 (`run_tg2_chain.py --rehearsal r4`, X arm; PASS = RUNLOG `PROMOTED …
   tool_call_runaway`) → v8 (build s4, the new gate receipt) → decider (a new `wave2.tg2/launch_*.sh` from `launch_s30.sh`).
5. Power 140 W / 28 V; one docker suite at a time; processes by pid / port only.

## State

- `main` pushed at `096a41a33`. Local, unpushed: S29 + S30 commits through `5f94d3b19` (C397, S30-P3, S30-P5, docs, data moves).
- The stopped S29-identity run is committed under `benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/`; its scratch moved to
  `$STACK_WORKDIR/m76/p426/wave2.tg2-s30-runaway-unaccounted/`; its `run/` files are not yet published (publish into that results
  namespace by hand once S30-P10 is merged, after its gate check passes).
- Host: Homebrew upgrade 2026-11-25 05:13Z (node _4, rg 16.0, uv 0.13.10; the probe pins opencode 2.0.20).
- Latency logger `m76/p426/exec-latency-s29/` still running; seal per run window as in S29.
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
- `fe-s30c/{impl,tests}` (worktrees): C397 accepted, records committed — remove (`unlink` the src symlinks first).
- `fe-s30d/{impl,tests}` (worktrees): S30-P10 build — merge, records to `docs/reviews/s30-pii-allowed-vectors/`, remove.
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
