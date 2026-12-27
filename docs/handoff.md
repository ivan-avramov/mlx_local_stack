# Handoff — 2026-12-26 (session 46: the slow prefills traced to the animated wallpaper, the workdir cleaned up; M87 stage 3 has its Go, part A and the measuring tools are being built)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
C494). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C508**; lead calls next **L87**.
Standing authority C394 / C398 / C400 / C401 / C403: practical quality, decide within authority as recorded lead calls, every
push needs its own word (asked in that turn), and so does a stack bump on `main`.

**Before any gate** (session 45 lost two fork gates, session 44 three runs):
- `git push --dry-run origin <sha>:refs/heads/main` must refuse only for the missing receipt.
- Fork: run the guards the stage's own tests leave out (`test_dropped_upstream_guards.py`), and the stage's tests BEFORE other server tests in one process (a test that replaces a module's class and never restores it shows only so). Every new skip must be in `benchmark/gate/mlx-vlm.skips.txt`, and a removed test must leave it; that file is part of the policy, so the gate runs FROM a checkout that holds the change.
- Stack: `bench.stack_lanes status` ends `stale=0 shared=current`; run the session's new stack tests and those that read the fork against the new pin; Docker up; do not cross local midnight (`test_p364_datefreeze`). 2 h 18 min; the fork gate 1 h 16 min.
- A side checkout needs `mlx-vlm` and `mlx-serve` beside it (links do).

Reply format: the global `~/.config/AGENTS.md` (status block as three separate paragraphs). Four-eyes cast on this box:
implementer Claude Opus 5.5 (fresh `claude -p` per round), checker Claude Sonnet 5.5 (resumed per delivery), panel GPT-6.2 Sol
High + GLM 5.2 High (cursor-agent read-only; the brief is argv and must hold no `chain_ops.BUSY` string: beside a gate it refuses the gate, and `scripts/stack_stop.sh` KILLS every process whose command line has the server's path; write "`generation.py` in the `server` directory". Scrub usernames,
including dash-encoded scratch paths). Launch every long chain, gate or helper in its OWN session (`subprocess.Popen(...,
start_new_session=True)`), never `nohup … &` (L63). A resumed session must run from the cwd it was created in. Pushes: source the machine config first (the pre-push hook needs `STACK_WORKDIR`).

## Plan map (rewrite each session; shown on request for the roadmap)

| # | Phase / step | |
|---|---|---|
| 1 | Release R1, the upstream sync, the idle-watcher fix, batches by sampling settings, images / video / audio in chats | DONE — landed and pushed (C482, C489, C486, C485, C492, C493, C495) |
| 2 | M87 stage 2 — APC matches the shipped cache for one user with several chats | DONE — landed and pushed (C500 to C505, L74 to L80) |
| **3** | **M87 stage 3 — certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on APC; capacity and memory settings revisited (the 64 GB target included)** | **◀ building: `docs/specs/s46-m87-s3-certify.md` v0.2 (Go: C507)** |
| 4 | Switch the daily driver, the benchmark routers, the harness readers and AGENTS to APC (operator's word) | |
| 5 | Multi-user: tenants, isolation | |
| 6 | Retire the legacy cache | |

Side queue: record the macOS version in the provenance and refuse a capacity run on a busy idle GPU (L81), C458 test timers, the L40 naming-parser hardening, instrument hardening (L47 / L49), a snapshot-completeness guard (L56), capture every agentic request body at server ingress in future runs
(L64), the criterion-2 driver's `literal_token_index` mislabel (L65 residual), a sorted `run`-time readout (L65 residual), the `mlx-vlm` folder `tests_cpu` (102 of its 137 tests fail on the shipped
`main` too, mostly names its hand-made modules lack; no gate runs it: repair or retire it).

## Session 45 result

- **M87 stage 2 shipped:** fork `main` `c978de9a` (17 commits), stack `main` `5f64b59aa`; both gates PASS on exactly these commits. APC stays off in every shipped configuration.
  Results: `benchmark/results/m87/s2/s45/final/README.md` (L80); slices `slice-a/`, `slice-b/`; assumption A1 `a1/`.
- **Four upstream bugs offered (C499):** pull requests #3054 to #3057 on `Neywa-Labs/mlx-vlm`. They stay open and unsigned by the operator's decision (the sign-off needs work by hand): not tracked, never raise it again. Take upstream's version at the next sync if they are merged.
- **Raw records:** `evidence` `81252c196`; arm commits under `refs/archive/s45/`.

## State

- The upstream project moved to `Neywa-Labs/mlx-vlm`: point the fork's `upstream` remote there at the next sync (last synced `aaa362c0`).

- `origin/main` holds `5f64b59aa` (gate PASS) plus records, pinning the fork mains `mlx-vlm` `c978de9a` and `mlx-serve` `370edb48`.

## NEXT (in order)

0. Session start: show the operator the plan overview first (the map above, the current phase expanded into steps) and wait for the go. Homebrew is usually upgraded between sessions: check the tg2 Gradle
   baseline (C360) and `bench.stack_lanes status`.
1. The slow prefills are settled (L84: 688 s after the restart; it was the state of the box).
   Leaks of files (L83): the Docker test's folders are fixed (`dd3ce602b`, not pushed: it needs a gate); still to build: a step after harvest that removes the opencode snapshots of finished runs (after the tg1 tool lands, it touches the same code).
2. The weekly serial reference (S37-P49) is due about 2026-12-29: last run 2026-12-22 (L68). About 4.6 h, quiet box, not across local midnight.
3. M87 stage 3 by its specification, in this order: part A built, checked (Claude Sonnet 5.5) and verified by the panel (one pass left in the budget: the verify) → A2 and A3 on the weights → part B (speed) → library frozen → part C and the proposed setting → A4, D1, D2 → D3 (tg1, about 12 h) → both gates → the operator. About 37 GPU hours.
   tg2 only on the operator's word. Fast parallel decoding: after stage 5 (L85).
4. The side queue above fills idle GPU and review time.

## Open for the operator

- Nothing. Keep a still wallpaper (never an animated one: L82).

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/m87s2/`: briefs, reports, run queues and logs of stage 2, harvested; its code copies are removed. Keep `runs/forkgate.sh`, `runs/stackgate.sh`, `runs/stackdep.sh` (gates in turn, and the fork-dependent stack tests; `dep.par` / `dep.ser` list them, split `dep.ser` to go faster), `watchf.sh`, `runs/harvest_list.py`; the rest goes when stage 3 starts.
- `$STACK_WORKDIR/m87s3/`: stage 3. `impl/` (fork clone, branch `m87/stage3`: part A), `st-served/` and `st-tg1/` (stack worktrees, branches `m87/s3-served` and `m87/s3-tg1`: the measuring tools), briefs and reports in `A/`, `AC/` (checker), `I-served/`, `I-tg1/`, the reviews in `spec-r1/`; `helper.py` starts a helper. Merge the accepted diffs, then remove the copies.
- `$STACK_WORKDIR/upstream-pr/`: the checkout behind #3054 to #3057; remove when they close.
- `$STACK_WORKDIR/l81/`: the prefill launcher (`leg.sh`), and the scripts and logs of the clean-up (L83). Keep `leg.sh` for stage 3's timings; the rest goes when stage 3 starts.
- `$STACK_WORKDIR/fe-*`: only briefs, reports, reviews and `saved/` (patches, untracked files and unpublished commits of the removed checkouts) are left.
- `$STACK_WORKDIR/m76/` (about 1 million files) and `opencode_transcripts/` (0.7 million; `bench.stl_recert` reads it): run records, not yet checked against `evidence`; keep until they are.
- `$STACK_WORKDIR/r1id/arms3/{today,r1}` (archived): `bench.stl_recert` reads them by default. Keep until the next release.
- Older, due: `c485/`, `c493/` (reviews and logs of shipped work), `sync-s44/`, `gate-s43/` (their launch scripts are superseded by the three above), the four-eyes dirs `fe-*` up to session 43. Look inside before removing.
- `mlx-vlm` branch `s37/main-merge-unload-fix`: keep (S37-P20 cites `0cce75c2`; a fork has no pushable archive refs).
