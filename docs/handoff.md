# Handoff — 2026-12-09 (session 34, in progress: merge of origin's APC line done locally, V carried over; serial gate running)

THE one handoff. Read this, then `docs/PLAN.md` row **M86**, then `docs/open-questions.md` top entries (newest first: S34-P19 …
S34-P1, C423 … C413, C412). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S34-P<n>`.
Decisions: session 33 ruled C411, C412; session 34 ruled C413–C424 (next **C425**). Standing authority C394 / C398 / C400 / C401 /
C403 carries.

Operator stance: bias for **practical** quality; the designer decides within its authority as recorded lead calls; the operator
sees only major calls (picks / ship, pushes, scope). Every push needs its own word (C413 / C416 cover the pending `main` push).

## State

- **V shipped (C412)** — `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` serves TQ4 KV + `tq4_attention: m72_v1`.
- **`origin/main` had diverged (S34-P6):** 11 commits of the APC integration line (forks mlx-vlm `2e374e05` → `d6ed7843`, mlx-serve
  `0555b2fe` → `1c3a69f5`, `runserver.sh`, its own parallel stack gate `bench/stack_suite.py`). Resolved per C416: merge commit
  `64a60315e` (no rebase / force), then local `main` merged in (`60544a191`), registry note (`dd2d78e78`). **Local `main` =
  `dd2d78e78`**, fast-forwarded; submodules on the new pins; `.venv` synced (mlx-vlm 0.8.1); the forks' local `main` fast-forwarded
  to the pins. The daily driver here now runs V on the new forks, APC off (origin's `runserver.sh` unsets it for the shared router).
- **V carried to the new forks (S34-P8, PASS):** `benchmark/results/m76/carry-over-s34/` — 36 / 36 frozen fixtures output-identical
  OLD `8caecb90e` vs NEW `64a60315e`, repeat controls identical, restore floor A2 = A1 = 4924 MiB per retire (15 × 260 + 1 × 1024)
  on both arms, `m72_v1` route counters equal, APC off, imports in-arm, NEW `runserver.sh` smoke pass. Instrument
  `bench/s34_carry_over.py` (four-eyes strict, accepted S34-P17; 144 hermetic tests).
- **Pushed this session:** `evidence` `d8e25a592..ac1e46a3b` (C417, after the S34-P7 PII exemption `439b957f9`). **`main` not
  pushed yet** (`origin/main` = `7a153a991`).
- **Gates:** mlx-vlm pairing gate PASS (`gate/mlx-vlm-d6ed7843…-0f48905bede8.json`, paired mlx-serve `1c3a69f5`). **Serial stack
  gate on `dd2d78e78` RUNNING** (launched 2026-12-09 ≈ 04:35Z, PID 385, `MLX_STACK_GATE_WORKERS=1`,
  `m76/p426/s30-gate/run_gate_serial.sh`, log `s30-gate/gate-dd2d78e78.log`). On PASS: push exactly `dd2d78e78` to `main`
  (a fast-forward of `origin/main`; C413 / C416). The gate code is now origin's `stack_suite` (policy digest changed by the merge:
  any receipt made before the merge is stale).

## NEXT (in order)

**Close in this session:**
1. Serial gate PASS → push `main` `dd2d78e78` (C413 / C416; FAIL → the operator).
2. **S34-P16 (C422 / C424):** `cache_session_shrink` OFF for V (interim) — carry-over instrument on the merged stack, ON vs OFF
   identity + the capacity peak on this box recorded (no 64 GB gate). Registry + carriers in one commit, gate, push (its word).
3. **W1 (S34-P5):** Accept (`$STACK_WORKDIR/fe-s34c`: candidate fix round 1, 182 tests; read `fe-s34c/tests-out-6.json`, the
   `stage`-path test), full-tree run, one real-tree export, commit; judging (six members, Claude via `stage` + blind-judge, cursor
   GPT-5.6 Sol High) and the readout run in the background beside the GPU work.
4. Harvest the carry-over run logs (`$STACK_WORKDIR/m76/carry-over-s34/run-*`) to `evidence` with the post-harvest scan.
5. **C420:** archive refs for cited arm commits (inventory → scan → one push, the operator's word; never
   `archive/evidence-pre-scrub-20261202`).
6. Retire S33-P6's parallel gate candidate (`fe-s33c`): check origin's `stack_suite` against S33-P6's acceptance items; gaps →
   follow-ups. Clean worktrees / scratch (below).

**Then PLAN M87 — retire the legacy session cache in favour of APC** (single user, many chats first; then many users). Stages:
(0) spec + inventory (S34-P20 gaps: serial APC text-only, single declared tenant, MTP drafter cache; S34-P21 port list: chat-id
semantics, C85 lifetime fixes, writable floor, DeltaNet / rotating snapshot ring + rewind, canonical assistant replay,
cancellation / unload / clear, harness telemetry; caller inventory; chat / tenant model) → (1) lazy shrink + incremental
layer-by-layer restore (C424) → (2) multi-chat single-user parity on serial APC → (3) certify V on APC (S34-P8 instrument + APC
phase) + capacity; thresholds revisited (64 GB incl.) → (4) daily driver / bench routers / harness / AGENTS switch → (5) multi-user
(per-request tenant from an authenticated principal; isolation tests) → (6) retire legacy (caller inventory, unreachable in every
mode). Each stage spec → four-eyes strict → measurement.

**Interleaved / deferred:**
- M86 W2 (teacher-forced KL / entropy / acceptance + W3 kernel error) and P28 (MTP-head headroom, CPU) in GPU-idle windows of M87
  stages 0–2. W4 (V gated to long context) after M87 (3) — it changes V's serving path. Part-2 panel: dropped (W1 calibrates).
  Exec-latency logger: with the next A8 campaign.
- One four-eyes strict PII item = C418 + C421 + S33-P17 (hosts before the user) + S34-P18 Sol P1 (diff-path parsing) + C357; before
  the next large evidence harvest (after M87 (1)).
- C419 (`.grades/` archives, no caches / executables): with the next tg1 / tg2 harvest.
- M85 phase 6 rest (M68 / P503 / S29-P9 / Y10 flakes, vmmap bound, tg1 carrier audit, residuals): deferred, opportunistic.

## Rules learned (session 34)

- Gate `main`'s own head, not only side commits: since C′ (12-04) `main` was never fully gated, so stale test premises piled up.
- Check the remote before a push: `origin/main` can move from another checkout (S34-P6). Merge, never rebase records' shas.
- Check runtime assumptions against the fork source before GPU time (no restore log line; one shrink line per cache layer).
- Implementer briefs allow running the hermetic frozen tests; a candidate that never ran its own entry point hid a crash twice.
- Permission patterns for helpers: allow `cd` and the venv pytest as separate commands (compound patterns are denied).
- `.env` is optional on this box (the permission rules deny reading `.env` paths; tooling must not require one).

## Worktrees and scratch (each: resolution)

- `worktrees/s34-co-old` (OLD arm @ `8caecb90e`), `worktrees/s34-merge-apc` (branch `s34/merge-apc`, merged into `main`): remove
  after the push. `worktrees/m76-st4-{n16,x,v}`, `m76-f45-*`, `m76-g*`, `m76-q-*`, `m76-w2-*`: keep the branches (C420: cited arm
  commits are archived, never deleted); worktrees may go after the C420 push.
- `fe-s34a` … `fe-s34h`: cold-read / four-eyes material — remove after the push, except `fe-s34c` (W1, until Accept).
- `fe-s33c` (parallel gate candidate): until step 8. `fe-s33a/b/d/e`, `fe-s32*`, `fe-s31e`: remove after the push.
- `s34-evstage` (evidence stage, committed as `ac1e46a3b`): remove.
- `logs/vx-panel/index.html`: the examples page source (published artifact, private) — keep.
