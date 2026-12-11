# Handoff — 2026-12-10 (session 37, checkpoint 21:05: two four-eyes STRICT builds in flight — M86 W4 in its fix round, C432 gate widening waiting on S37-P31)

THE one handoff. Read this, then `docs/PLAN.md` rows **M86** / **M87**, then `docs/open-questions.md` top entries (newest first:
S37-P31 … S37-P9, C436 … C433). Model names: FULL registry names. Review rounds: 3 per artifact. In chat use bare `P<n>` (records
keep `S37-P<n>`). Decisions: next **C437**. Standing authority C394 / C398 / C400 / C401 / C403 carries.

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

1. **M86 W4 (four-eyes STRICT, Go S37-P22)** — spec `docs/specs/s37-m86-w4-gated-verify.md` v0.2; copies `$STACK_WORKDIR/fe-w4/`
   (`impl/` = candidate staged in each repo's index, `tw/` = test-writer copy with candidate applied; frozen tests
   `w4_frozen_tests_v2.tar`, refrozen 20:32:35). Design review r1 (`reviews/s37/w4-r1/`), step-back (`w4-stepback/`), change verify
   r2 (`w4-r2/`, ledger) done. **Fix round running** (fresh Claude Opus 5.5: APC namespace bounded hash, native trace `first`,
   formatting; output `fe-w4/fix.json`). Then: test-writer (Claude Sonnet 5.5, session `c789e4e3…`, resume in `fe-w4/tw`) adds the
   failing-case tests (namespace, native trace, left-padded caller) and runs all on the fixed candidate; Accept to the operator (the
   fork + mlx-serve changes; adoption of the registry key stays a later served-config call). After merge, the designer's own checks
   (ledger rows 4 / 5): W2-harness I1 / I2 at the spec lengths and I4 pinned to the baseline fork; served A1–A4 (incl. a ≤ 2K prompt),
   C1 crossing leg (needs S37-P25 first), S1–S3, M1.
2. **C432 gate widening (four-eyes STRICT, Go S37-P27)** — spec v0.3.1; copies `$STACK_WORKDIR/fe-gate/` (frozen tests
   `c432_frozen_tests.tar`, 20:30:26; candidate `candidate.diff`); test-writer (session `c501c295…`) delivery 2 verdict: fix then
   merge, ledger `fe-gate/ledger-change.md` (blocker: a lane exit 1 with green reports → PASS). **Waiting on S37-P31 (operator):
   read-only access for parallel workers to two named inputs (polyglot corpus, bench opencode install) → projected ≈ 40–45 min
   instead of ≈ 59.** Then one fix round (ledger rows + the classification change), test-writer amends its 4 frozen defects, panel
   verify (change review), validation (sweep N 12 / 16, 1 serial + 3 parallel, order-perturbed, oversubscribed; quiet box), fork
   re-gates (digest includes `local_gate.py`).

## NEXT (in order)

1. Finish both four-eyes runs as above; Accept asks to the operator; commit approved work; push only on the operator's word (stack
   `main` is 17 docs / fix commits ahead of `origin/main` `e205908ce` at this checkpoint; it needs a gate PASS — after the gate widening lands, or a
   serial gate from a clean environment).
2. S37-P25 (clean-environment leg launch) before any leg.
3. M86 W4 post-merge checks and adoption call; then M87 stage 1 spec (four-eyes strict, scope C434 / C435 + S37-P29).
4. M86 (4) drafter trace spike (GPU, content-stratified, S37-P23).

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/fe-w4/` (impl / tw copies of both forks): until W4 Accept; then harvest the diffs into the forks, archive the
  ledgers, remove. `$STACK_WORKDIR/fe-gate/` (impl / tw stack copies, private `wd/`): until C432 Accept; same.
- `$STACK_WORKDIR/gate-widen/step0-41b4c2c1b24a/` (Step 0 JUnit + manifests) and `step0-scratch/`: keep until C432 validation
  (the serial reference), then remove the scratch clone.
- `$STACK_WORKDIR/reviews/s37/`: review material and ledgers — keep. `$STACK_WORKDIR/websearch/s37-*`: private screen output — scratch.
- Fork local branch `s37/main-merge-unload-fix` (`0cce75c2`): until the 0.8.4 adoption.
