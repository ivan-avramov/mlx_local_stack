# Handoff — 2026-12-09 (session 35 → 36: W1 done, the archive push level and the shrink-OFF instrument built; GPU run in flight)

THE one handoff. Read this, then `docs/PLAN.md` rows **M87** and **M86**, then `docs/open-questions.md` top entries (newest first:
S35-P14 … S35-P1, C426 … C425). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S36-P<n>`.
Decisions: session 35 ruled C425 (archive push level) and C426 (review dispositions accepted; next **C427**). Standing authority
C394 / C398 / C400 / C401 / C403 carries.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major calls
(picks / ship, pushes, scope) and every DECLINED blocker / major of a four-eyes review (S35 lesson: a side agent flagged that
declined majors were only written to open-questions — always put them in the reply as a table). Every push needs its own word.

## State

- **Nothing pushed in S35.** `origin/main` = `c9cf030dd`; local `main` ahead by the S35 commits (W1, S35-P9 hook fix, C425 archive
  level, S35-P2 instrument, S35-P14 hook fix, docs). `origin/evidence` = `ac1e46a3b`; local `evidence` + `316f159c4` (the S34-P8
  carry-over logs, scan clean).
- **V** (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, TQ4 KV + `m72_v1`, MTP ON) is the shipped pick; `cache_session_shrink: true`
  on `main` until the S35-P2 run certifies OFF (C424).
- **W1 DONE** (S35-P10, `d9826cc22`): A7 V − X lean +6.8 pp exceeds the same-arm drift +2.8 pp (+4.0 pp) → W4's priority rises;
  A8 within. Descriptive; README row added.
- **C425 archive push level** accepted (S35-P11, `0c7ceb088`): `local_gate.check_lines` routes `refs/archive/…` first;
  `scripts/c420_archive_manifest.py`. Real-repo dry run: 24 / 24 `level: archive`, 2 naming warnings, pre-scrub refused.
- **S35-P2 instrument** accepted (S35-P13, `7eb722d7e`); capacity requests frozen (2 × 255 000 tokens).

## In flight

- **The S35-P2 GPU run** (started 2026-12-09T22:49Z, ≈ 2 h): runner PID in `$STACK_WORKDIR/m76/shrink-off-s35/runner.pid`, log
  `runner-20261209T224859Z.log`, run dir `run-20261209T224859Z-60961/` (pre-run checks recorded there). Arms: OLD
  `worktrees/s35-old` = `main` `7eb722d7e`; NEW `worktrees/s35-new` = branch `s35-shrink-off` `bbcf76e6a` (one line:
  `cache_session_shrink: false`). Proof PASS. Outputs in `benchmark/results/m76/shrink-off-s35/` (`proof.json`, `old.json`,
  `new.json`, `compare.txt`, `capacity-result.json`, `smoke.json`).

## NEXT (in order)

1. **Read the S35-P2 run:** compare CARRIES (output-identical, `cache_session_shrink on → off`) → merge `s35-shrink-off` into
   `main` (the registry ship; C424 ruled it) with the records; capacity `pass` → record the high-water in README / `main_models.yaml`
   comment; `inconclusive` → its reason, the identity verdict stands. A DIFFER / refusal → the operator.
2. **Gate** the final `main` sha (serial, ≈ 3 h; `local_gate.py` changed so the policy digest rolled, C426), never beside a leg.
3. **Pushes, each with the operator's word:** `main`; `evidence` (+ the S35-P2 run logs harvested with `bench.evidence_backfill`
   and the post-harvest scan, as `316f159c4`); then the C420 archive push: regenerate the manifest
   (`scripts/c420_archive_manifest.py --name 45135baa8f…=m63/m63-s2-data --name add3a04672…=m76/m76-x-s30-pilot-arm`, preflight
   on), commit it, run its `push` command, anonymous `git ls-remote` read-back.
4. **PLAN M87 (0):** spec draft `docs/specs/m87-apc-retire-legacy.md` v0.1 + inventory `docs/specs/m87-0-inventory.md`; bring the
   five open questions to the operator for Go; then stage 1 (lazy compaction + incremental restore + a per-request peak reset,
   S35-P3) as a four-eyes strict fork build. The model-swap session-clear bug (inventory GAP) as its own small fork fix.
5. Interleaved: M86 W2 / P28 in GPU-idle windows; W4 after M87 (3) (its priority raised by W1).

## Rules learned (session 35)

- Declined majors go to the operator in the reply (table), not only to open-questions.
- A guard exemption for a new record directory needs its own path rule (S35-P9, S35-P14); grep every test that imports the guard.
- Sparse helper copies miss data the tests read (`benchmark/spikes/`, S34 records): check the package runs at baseline first.
- The pre-push gate needed an archive level for C420 (create-only, PII blocking, naming warnings) — a receipt per arm tip is not
  feasible.
- `git grep -z -o` prints `<rev>:<path>\0<match>\n` (verified; a reviewer's hypothesis was wrong — test before adopting).

## Worktrees and scratch (each: resolution)

- `worktrees/s35-old`, `worktrees/s35-new` (branch `s35-shrink-off`): the S35-P2 arms — remove after NEXT 1 (merge keeps the branch
  commit on `main`).
- `worktrees/s35-evidence` (sparse `evidence`): holds `316f159c4` — remove after the evidence push.
- `worktrees/s35-c425-full`, `fe-s35b/*`, `fe-s35d/*`, `fe-s34c/*`: four-eyes copies — remove (material stays in the `fe-*` dirs).
- `$STACK_WORKDIR/archive-logs/`: full logs of the removed m76 arm worktrees (leg slices are on `evidence`) — keep.
- `m76-f45-*`, `m76-st4-*` worktrees: arm branches cited by records — keep until the archive push.
