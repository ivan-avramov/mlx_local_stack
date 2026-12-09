# Handoff — 2026-12-09 (session 34 → 35: M76 stage 4 + the APC merge PUSHED; close-out list, then PLAN M87)

THE one handoff. Read this, then `docs/PLAN.md` rows **M87** and **M86**, then `docs/open-questions.md` top entries (newest first:
S34-P23 … S34-P1, C424 … C413). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S35-P<n>`.
Decisions: session 34 ruled C413–C424 (next **C425**). Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: bias for **practical** quality; the designer decides within its authority as recorded lead calls; the operator
sees only major calls (picks / ship, pushes, scope). Every push needs its own word. Explain jargon plainly when bringing a call.

## State

- **Pushed:** `main` `7a153a991..c9cf030dd` (serial gate PASS `gate/stack-c9cf030dd…-aa9faef0a496.json`), `evidence`
  `d8e25a592..ac1e46a3b`. Local `main` is ahead only by docs (this handoff); they go with the next gate.
- **V** (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, TQ4 KV + `tq4_attention: m72_v1`, MTP ON; C412) is the shipped pick.
- **The APC line is merged** (C416): `origin/main` had 11 commits from another checkout (APC integration; forks mlx-vlm
  `2e374e05` → `d6ed7843`, mlx-serve `0555b2fe` → `1c3a69f5`; `runserver.sh`; origin's parallel gate `bench/stack_suite.py`, now
  THE gate code — receipts made before the merge are stale). Merge commit `64a60315e`. **V carried to the new forks (S34-P8 PASS):**
  `benchmark/results/m76/carry-over-s34/` — 36 / 36 output-identical, restore floor 4924 MiB per retire (15 × 260 + 1 × 1024) on
  both arms, `m72_v1` route counters equal, APC off. The daily driver here runs V on the new forks, APC off (origin's `runserver.sh`
  unsets it for the shared router). Forks' local `main` = the pins.
- **This box has 128 GB.** V's session floor is ≈ 4.8 GB (measured), not C108's ≈ 2.5 GB.
- Gate how-to: `m76/p426/s30-gate/run_gate_serial.sh <sha>` (serial, `MLX_STACK_GATE_WORKERS=1`) launched detached with
  `python3 -c 'os.setsid(); os.execv(…)'` as in `launch_detached.sh`; keep the launch command free of busy strings (the launcher
  script name, `mlx_vlm.server` …) or the gate refuses on your own shell. Fork gate: `run_gate_vlm.sh <vlm sha> <serve sha>`.

## NEXT (in order)

**Close-out (from session 34):**
1. **W1 (S34-P5, four-eyes light) — Accept:** candidate `$STACK_WORKDIR/fe-s34c/impl/benchmark/bench/m76_aa_panel.py` (fix
   round 1) + tests `fe-s34c/tests/benchmark/bench/tests/s34_aa_panel/` (182 passed; delivery 6 added the `stage`-path test —
   read `fe-s34c/tests-out-6.json` first; its verdict decides whether a fix is needed). Apply to the tree, full-tree run, one
   real-tree export of `AA-A7-x-s1s2` (evidence ref, polyglot root), commit. Then judging (six members; Claude via `stage` +
   blind-judge, cursor GPT-5.6 Sol High) and the readout — background, no GPU. Spec `docs/specs/s34-w1-aa-panel.md` v1.3.
2. **S34-P16 (C422 / C424): `cache_session_shrink` OFF for V, interim.** First a small instrument change (test-first, one cold
   read): the max2 phase must read the registry — shrink off → require NO shrink lines, `cached_tokens > 0`, outputs identical;
   the runner takes OLD / NEW shas as arguments (today `run_carry_over_s34.sh` hard-binds `8caecb90e` / `64a60315e`). Then the GPU
   run: OLD = `main` (shrink ON) vs NEW = the registry change (shrink OFF), + the capacity peak on this box recorded (no 64 GB
   gate). Registry only (`cache_session_shrink` is not a sampling field). Gate, push (its word).
3. Harvest the carry-over run logs (`$STACK_WORKDIR/m76/carry-over-s34/run-20261209T024204Z-77666/`; the `…63499` dir is the
   refused first launch) to `evidence` with the post-harvest scan; push with its word.
4. **C420:** archive refs for cited arm commits — inventory (every sha under `benchmark/results/` not reachable from
   `main` / `origin/*` → its branch; ≈ 30 tips: `m76-st4-*`, `m76-f45-*`, `archive/p475-u4-*`, `archive/m72-13-arm-*` …), push-level
   scan, one push to `refs/archive/<campaign>/<branch>` with the operator's word. NEVER `archive/evidence-pre-scrub-20261202`.
5. Retire S33-P6's parallel gate candidate (`fe-s33c`): check origin's `stack_suite` against S33-P6's acceptance items; gaps →
   follow-ups; remove `fe-s33c`, `fe-s33a/b/d/e`, `fe-s32*`, `fe-s31e`, `worktrees/m76-g*`, `m76-q-*`, `m76-w2-*` worktrees
   (keep their branches — C420).

**Then PLAN M87 — retire the legacy session cache in favour of APC** (operator: single user with many chats first, then many
users). (0) spec + inventory (S34-P20 gaps: the serial APC path is text-only, needs one declared tenant, never treats the MTP
drafter cache; S34-P21 port list: chat-id semantics incl. same-ID / missing-ID / edited history, C85 lifetime fixes, writable
floor, DeltaNet / rotating snapshot ring + rewind, canonical assistant replay, cancellation / unload / clear, the telemetry the
harness reads; caller inventory; chat / tenant model; open question for Go: where multi-user identity comes from) → (1) APC lazy
shrink + incremental layer-by-layer restore (C424) → (2) multi-chat single-user parity → (3) certify V on APC (the S34-P8
instrument + an APC phase) + capacity, memory thresholds revisited (64 GB target incl.) → (4) switch daily driver / bench routers /
harness / AGENTS → (5) multi-user (per-request tenant, isolation tests) → (6) retire legacy. Each stage spec → four-eyes strict →
measurement.

**Interleaved / deferred:** M86 W2 (teacher-forced KL / entropy / acceptance + kernel error) and P28 (MTP headroom, CPU) in
GPU-idle windows of M87 (0)–(2); W4 after M87 (3); part-2 panel dropped. One four-eyes strict PII item (C418 + C421 + S33-P17 +
S34-P18 Sol P1 + C357) before the next large evidence harvest. C419 (`.grades/` archives) with the next tg1 / tg2 harvest. M85
phase 6 rest + S34-P23's residual (seed the java test's Gradle home offline): opportunistic.

## Rules learned (session 34)

- Gate `main`'s own head, not only side commits; before accepting a guard change, grep every test that imports the guard.
- Check the remote before a push: `origin/main` can move from another checkout. Merge, never rebase records' shas.
- Check runtime assumptions against the fork source before GPU time (no restore log line; one shrink line per cache layer).
- Implementer briefs allow the hermetic frozen tests; helper permission patterns: `cd` and the venv pytest as separate entries.
- Export new / untracked files with `git diff --no-index /dev/null <file>` (sparse copies refuse `git add -N` on excluded paths).
- `.env` is optional on this box, and the permission rules deny reading `.env` paths: tooling must not require one.
- A network-dependent test needs every network-failure shape in its skip (S34-P23).

## Worktrees and scratch (each: resolution)

- `fe-s34c/{impl,tests}`: W1 — until Accept (NEXT 1).
- `m76/carry-over-s34/run-*`: carry-over logs — harvest (NEXT 3), then remove.
- `fe-s33c` and older `fe-*`, `worktrees/m76-*`: NEXT 5 (branches kept, C420).
- `logs/vx-panel/index.html`: the examples page source (published artifact, private) — keep.
