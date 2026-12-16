# Handoff — 2026-12-16 (session 40 → 41: M87 stage 1 built, accepted on the fork branches, I1 PASS; I2 / I3 chain running)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
L16). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint) — session 40 missed this once (L21 → C459). In-session ids never enter records
(C445); designer lead calls use `L<n>`. Decisions: next **C460**; lead calls next **L24**. Standing authority C394 / C398 /
C400 / C401 / C403; the operator's stance: practical quality, decide within authority as recorded lead calls, every push needs
its own word, a requirement relaxation goes to the operator (session 40 applied one inside L16 → ratified by C457).

Reply format: the global `~/.config/AGENTS.md`. Four-eyes cast on this box: implementer Claude Opus 5.5 (fresh `claude -p`
per round), checker Claude Sonnet 5.5 (resumable), panel GPT-6.2 Sol High + GLM 5.2 High (cursor-agent read-only). Helper
processes rename themselves `claude` in `ps`: find them by PID / etime, never assume one is gone (S40 launched a duplicate).
Commit messages: keep each full model name on ONE line (the naming hook reads per line; "static" / "low" also trip it).  <!-- allow-shorthand: names the hook trigger words -->

## State

- origin `main` = `4f36b72c7` (docs pushed under C455). Local `main` = `075e9fd65`, 15 commits ahead: docs + rulings
  (C456–C459, L16–L23) + the M87 stage 1 instruments (`486013377`, fixes `242a8d20c`, `e92389fb9`, `ee21ce6db`, `075e9fd65`) +
  the I1 records (`ff9a05091`). **Code commits are ungated: a push needs the stack gate on the pushed head first** (and the
  operator's word).
- **M87 stage 1 fork (accepted, local, unpushed):** `../mlx-vlm` branch `m87/s1` = `b46be0cd` (on W4 `4cd6fd40`:
  `044abf1a` L17 test fix, `31b7b6e9` L20 test fix, `f98644e5` stage 1, `b46be0cd` fix round 4 / C459); `../mlx-serve` branch
  `m87/s1` = `f1e0dfc` (the two registry keys). Not in the stack's submodules; APC stays off everywhere.
- Spec `docs/specs/s40-m87-s1-lazy-compaction.md` v0.3.4 (residuals R6, G1, G2; R1–R5 fixed under C459); instruments spec
  `docs/specs/s40-m87-s1-measure.md` v0.2.3.
- **Criterion 2 + 3(b) PASS** (I1, L23): `benchmark/results/m87/s1/i1/I1.md` — 24 / 24 trials, calibration PASS, known
  positive trips in every cell, same-checkpoint token ids equal.
- **Running (detached chain, gated):** `$STACK_WORKDIR/m87s1/chain.sh` — I2 legs `old` → `new1` → `new2` → `new4` (10 min idle
  between) → `compare` → I3 capacity `new2` → `new1`. Progress `$STACK_WORKDIR/m87s1/chain.status`, per-leg `*.log` /
  `*.watch`. Schedule `i2-schedule.json` (29 requests, frozen on the arms' base `486013377`, warm budget 22.24 GB, 70 KB per
  token), capacity roster `i3-capacity.json`, arm proof `proof.json`. The `new2` smoke 3 was clean (no parity notice, all
  `stop`, turn 2 `live` at the retained boundary).

## NEXT (in order)

1. When the chain ends: read `chain.status`; `compare`'s verdict (`i2-verdict.json`) and I3's gate (`i3-new2.json`,
   `i3-new1.json`). Commit the records under `benchmark/results/m87/s1/{i2,i3}/` with readouts (PII / path check first);
   logs to `evidence` at the next harvest. A FAIL is a candidate defect → its own fix round (four-eyes strict) before
   anything builds on stage 1. G1 (prefill / verify workspace charging) and G2 (the resident bound) are decided by I3's gate.
2. Stage 1 closes when criteria 2–4 pass: record the lead note, update PLAN M87 and README's per-scenario configuration draft
   (C434) from I3's numbers. Then the stack gate on local `main` and ask the operator to push (main + the fork branches
   `m87/s1` + an archive ref if records cite arm heads).
3. C458: contention-tolerant chain-test timers (one-sided timers + a guard test), after the GPU chain (needs quiet-box gates).
4. M87 stage 2 spec (legacy parity + residual R6 speed check plan); the P28 round trace rides stage 3 (L18).

## Open residuals worth knowing (recorded, not blocking)

- R6: during serial requests the pool lowers MLX's allocator-cache limit to the 1 GiB reserve — possible speed cost, stage 3.
- O3 measured (L23): interior checkpoints duplicate a hot chat's prefix, ≈ 45 KB per prompt token.
- Fork tests are order-dependent across files in arbitrary one-process orders (L20 residual); run regression groups A / B / C.
- Declined round-3 items (C459): a cancelled unwritten request refreshing recency; a failed restore falling to cold; terminal
  peak sampled before retire; the registry refusing a malformed key with APC off.

## Worktrees and scratch (each: resolution)

- Stack arms `$STACK_WORKDIR/m87s1/arms/{old,new1,new2,new4}` (detached, heads `3e78e428` / `19e3f3d5` / `67d17a8b` /
  `73bb2b49`): in use by the chain → after the records are committed, archive the heads under `refs/archive/s40/m87s1-<arm>`
  (C420; records cite them), then remove.
- `../mlx-vlm` worktrees `$STACK_WORKDIR/wt-mlx-vlm-m87s1` (branch `m87/s1`, the accepted fork; keep until pushed) and
  `wt-mlx-vlm-pristine` (detached `31b7b6e9`, a clean test copy; remove when convenient). `../mlx-serve` worktree
  `wt-mlx-serve-m87s1` (branch `m87/s1`; keep until pushed).
- Four-eyes dirs `$STACK_WORKDIR/fe-m87s1/` (fork) and `fe-m87s1m/` (instruments): briefs, diffs, reports — keep; their
  `impl*/` and `checker/` copies (≈ several GB) can go once stage 1 closes. Reviews `$STACK_WORKDIR/reviews/s40/`: keep.
  Previews `fe-m87s1/preview/` (L22): keep.
- Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
