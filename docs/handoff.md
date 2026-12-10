# Handoff — 2026-12-10 (session 35 → 36: shrink OFF certified + merged, OWUI 0.14 fix, W1, archive level; GATE IN FLIGHT)

THE one handoff. **This file is UNCOMMITTED on purpose** (a commit would move `main`'s tip under the running gate): commit it right
after the `main` push. Read this, then `docs/PLAN.md` rows **M87** / **M86**, then `docs/open-questions.md` top entries (newest
first: S35-P25 … S35-P1, C427 … C425). Model names: FULL registry names. Review rounds: 3 per artifact. In chat use bare `P<n>`
(records keep `S36-P<n>`). Decisions: next **C428**. Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major
calls and every DECLINED blocker / major of a review (as a table, in the reply). Every push needs its own word. End every reply
with the status block (`~/.config/AGENTS.md`: Status / Calls for me / Blocking / New findings / Next, cumulative ids).

## In flight

- **The serial gate on `main` `7b06ea415`** (started 2026-12-10 ≈ 04:05Z, ≈ 3 h): detached PID in
  `$STACK_WORKDIR/m76/p426/s30-gate/gate-7b06ea415.pid`, log `gate-7b06ea415.log`, receipt under `$STACK_WORKDIR/gate/`
  (`stack-7b06ea415…json`). Verify the process is gone before reading; never run suites / heavy git beside it.

## State (nothing pushed in S35)

- `origin/main` `c9cf030dd`; local `main` `7b06ea415` = all S35 work: W1 (`26e747779`), S35-P9 / P14 / P15 hook + instrument fixes,
  C425 archive level (`0c7ceb088`), S35-P2 instrument (`7eb722d7e`), **shrink OFF for V (`32fe05dd2`, C424, certified S35-P16:
  36 / 36 identical, capacity high-water 32.22 GB)**, the OWUI 0.14 fix (`7b06ea415`, S35-P24). `origin/evidence` `ac1e46a3b`;
  local `evidence` + `316f159c4` (S34-P8 logs).
- The daily driver runs on stock OWUI `:latest` (0.14.0, unpinned official releases, C427); bring-up + task routing verified live.
  **Web search returns nothing** (S35-P25, operator deciding: Brave API key / wider pool / wait).
- Global agent config is single-sourced in `~/.config/AGENTS.md` (Claude via `~/.claude/CLAUDE.md` import, Codex via symlink);
  **Cursor User Rules must stay empty** (canary S35-P21: `cursor-agent` applies them to the cold reviewers). Remove the canary line if
  still there.
- `fseventsd` ballooned to 106 GB (box-notes); restarted by the operator 2026-12-10. Check swap / `fseventsd` (`top -o mem`, All
  Processes) before any leg; > ≈ 1 GB swap → restart first.

## NEXT (in order)

1. **Gate result:** PASS → ask the operator's word to push `main`; FAIL → root-cause (zero flakes), fix, re-gate.
2. **Commit this handoff** (after the push) and push it with the next push.
3. **`evidence`:** harvest with `bench.evidence_backfill` (+ the post-harvest scan; never the `private/` dirs): S35-P2 attempt 1
   `$STACK_WORKDIR/m76/shrink-off-s35/run-20261209T224859Z-60961/` + `attempt1-records/`, attempt 2 `run-20261210T003806Z-25846/`,
   `smoke-diag/` (OWUI diagnosis logs; `owui-e2e-014*` holds live third-party text — check before publishing, likely exclude).
   Commit on the local `evidence` (sparse worktree `worktrees/s35-evidence`), push with the operator's word (incl. `316f159c4`).
4. **C420 archive push:** regenerate the manifest (`scripts/c420_archive_manifest.py --name
   45135baa8f437576f7d7baf055e8f30dec13a508=m63/m63-s2-data --name add3a04672f9d3897cc8f0c1e2581e48754ab10a=m76/m76-x-s30-pilot-arm`,
   preflight on) to `benchmark/results/archive/c420-manifest.json`, commit (data path), push `main` (data-only level), then the
   manifest's atomic `push` command with the operator's word, then an anonymous `git ls-remote` read-back.
5. **S35-P25** web search: operator chose wait-and-retest (C428); retest with the OWUI e2e gate's SearXNG self-test later.
6. **S35-P19 replication** of stage-4 part 2 (12 legs) + A8 (9 legs) on a clean box: short spec first (how the harness records a
   replicate attempt, the pre-registered sign / label rule, a swap / `fseventsd` ceiling in the monitor); ≈ 2.5 GPU-days, in M87 (0)'s
   design window (panels only beside legs).
7. **PLAN M87 (0):** spec draft `docs/specs/m87-apc-retire-legacy.md` v0.1 — bring its five open questions to the operator for Go.
8. Residuals: the smoke instrument's `IndexError` when the worker vanishes (refuse cleanly); W4 priority raised by W1.

## Rules learned (session 35)

- Declined majors go to the operator in the reply; never write a fact about the operator's setup the operator did not state (S35-P21).
- A guard / exemption for a new record directory needs its own path rule (S35-P9, P14); grep every test that imports the guard.
- Fake logs in tests miss real lines (S35-P15: the startup banner); check an OFF-scan against a real log before the GPU run.
- A floating upstream tag (`:main`) breaks the daily driver silently — official releases only (C427); bring-up must fail loudly.
- Test a reviewer's factual hypothesis before adopting it (`git grep -z -o` format; `no_log` volumes still deliver live events).

## Worktrees and scratch (each: resolution)

- `worktrees/s35-old`, `worktrees/s35-new` (branches `s35-shrink-off` merged, `s35-shrink-off-attempt1` = attempt 1's NEW, cited
  only by scratch records): remove after the evidence harvest; archive `s35-shrink-off-attempt1` if a committed record cites it.
- `worktrees/s35-evidence` (sparse `evidence`): until the evidence push. `worktrees/s35-c425-full`: remove.
- `fe-s35b`, `fe-s35d`, `fe-s35g`, `fe-s34c` (four-eyes copies + `fix/stack` worktrees): remove the worktrees; keep the material dirs.
- `$STACK_WORKDIR/archive-logs/`: keep. `m76-f45-*`, `m76-st4-*` worktrees: keep until the archive push.
