# Handoff — 2026-12-11 (session 37, checkpoint 16:15: C432 simplified gate merged (C446), validation running; M86 W4 verified except C1)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first:
S37-P44 … S37-P9, C438 … C433). Model names: FULL registry names. Review rounds: 3 per artifact. In-session ids (`P<n>`) never enter records (C445); lead calls use `L<n>`. Decisions: next **C447**; lead calls next **L3**. Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major
calls and every DECLINED blocker / major of a review (as a table, in the reply). Every push needs its own word. End every reply
with the status block (`~/.config/AGENTS.md`). Keep the GPU busy with useful work where a certified instrument exists.

## Session 37 so far (settled)

- Problem review done; order C433: fork merge → gate widening (C432) → M86 W4 → M87 stage 1; the drafter trace in GPU-idle windows.
  M87 scope C434 / C435: policy = `max_hot` + a memory threshold, README per deployment scenario; prefix reuse shared across users
  by default (empty tenant-salt slot); stage 5 = a two-user correctness smoke; stage 3 reports the shared-prefix length per client.
- Web search: no API key ships; the OWUI web-search acceptance check is waived (C436, AGENTS annotated); S35-P25 parked; the
  qualifier's foreign-engine credit (S37-P10) is a residual.
- Fork `main` merge of the unload fix deferred to the 0.8.4 adoption (S37-P20): gate FAIL on skip drift only (0.8.4's torch-reference
  tests). Merge kept on local fork branch `s37/main-merge-unload-fix` (`0cce75c2`); stack pins `3b604471` (fix branch, on the fork's
  origin) — only a release tag would need the pins on the fork's `origin/main`.
- C432 Step 0 done (S37-P26): healthy serial suite 12 567 s / 708 modules (3 h 30 min), Docker modules 1 525 s; one failure fixed
  (S37-P24: the harvest test leaked an agent shell's dash-flattened home path; test-only fix `08c6e29e9`). **S37-P25 open (designer):
  a real leg launched from an agent shell would refuse at harvest (`CLAUDE_CODE_CHILD_NOTES_DIR` in the router's recorded
  environment) — fix before the next leg (rec: launch from a clean environment).**
- Drafter: acceptance declines with session position, not context length (S37-P23, CPU); the GPU trace must stratify by content kind.
- APC's on-disk namespace ignores `tq4_attention` (S37-P29, pre-existing, not live) → M87 stage 1 / 2.

## In flight

1. **C432 validation (started 16:12, ≈ 8–9 h, quiet box)** on `main` `de37caa34` (the simplified widened gate, C446): queue
   `$STACK_WORKDIR/gate-widen/validation/queue.sh` — gate1–3 (`local_gate run --repo stack`, 16 workers), `reference` (serial run +
   node-by-node comparison with the widened PASS), `seeded` (order seed 7, 16 workers) and `oversub` (24 workers) via
   `/private/tmp/…/scratchpad/validate_run.py` (gate-like clone, validation only); power-gated (140 W AC, ≥ 80 %); watch
   `watch.log`. Then: compare the seeded / oversubscribed outcomes with the serial reference; report wall times against the 45 min
   guide; re-gate both forks (the digest includes `local_gate.py`).
2. **M86 W4:** accepted (C438 / C440), fork branches pushed (C441: mlx-vlm `4cd6fd40`, mlx-serve `19159d1`); I1 / I2 / I4, S1 (T =
   65 536), S2 / S3 / M1, served A1–A4 (L1) all PASS. Owed before the adoption call: **C1** (crossing leg; needs a long-context leg
   harness with prompts at T − g; legs launch via `scripts/clean_agent_env.sh`). Then the operator's adoption call (submodule bump +
   registry key).

## NEXT (in order)

1. Finish both four-eyes runs as above; Accept asks to the operator; commit approved work; push only on the operator's word (stack
   `main` is 17 docs / fix commits ahead of `origin/main` `e205908ce` at this checkpoint; it needs a gate PASS — after the gate widening lands, or a
   serial gate from a clean environment).
2. W4 served instrument (A1–A4) spec → four-eyes light → GPU; then C1. Legs launch via `scripts/clean_agent_env.sh`.
3. M86 W4 post-merge checks and adoption call; then M87 stage 1 spec (four-eyes strict, scope C434 / C435 + S37-P29).
4. M86 (4) drafter trace spike (GPU, content-stratified, S37-P23).

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/fe-w4/` (impl / tw copies of both forks): until W4 Accept; then harvest the diffs into the forks, archive the
  ledgers, remove. `$STACK_WORKDIR/fe-gate/` (impl / tw stack copies, private `wd/`): until C432 Accept; same.
- `$STACK_WORKDIR/gate-widen/step0-41b4c2c1b24a/` (Step 0 JUnit + manifests) and `step0-scratch/`: keep until C432 validation
  (the serial reference), then remove the scratch clone.
- `$STACK_WORKDIR/reviews/s37/`: review material and ledgers — keep. `$STACK_WORKDIR/websearch/s37-*`: private screen output — scratch.
- Fork local branch `s37/main-merge-unload-fix` (`0cce75c2`): until the 0.8.4 adoption.
