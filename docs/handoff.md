# Handoff — 2026-12-29 UTC (session 46: M87 stage 3 — measured, landed and pushed; records and the whole-stack memory remain)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
C506). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C513**; lead calls next **L96**.
Standing authority C394 / C398 / C400 / C401 / C403: practical quality, decide within authority as recorded lead calls, every
push needs its own word (asked in that turn), and so does a stack bump on `main`.

**Before any gate** (session 45 lost two fork gates, session 44 three runs):
- `git push --dry-run origin <sha>:refs/heads/main`, in the FORK and in the stack, must refuse only for the missing receipt (session 46 found a naming refusal in the fork only after both gates had passed; an exception rolls the gate policy, and both gates repeat).
- Fork, at the exact commit and with the library installed in the test environment: `uvx pre-commit run --all-files`; all nine audits of `dev/ci.py`; `pytest --collect-only mlx_vlm/tests` in ONE run. Session 46 lost three fork gates to unformatted files, an outdated pin of `test_server.py` in `.fork-marker-allowlist`, and two test files with the same name.
- Fork: run the guards the stage's own tests leave out (`test_dropped_upstream_guards.py`), and the stage's tests BEFORE other server tests in one process (a test that replaces a module's class and never restores it shows only so). Every new skip must be in `benchmark/gate/mlx-vlm.skips.txt`, and a removed test must leave it; that file is part of the policy, so the gate runs FROM a checkout that holds the change.
- Stack: `bench.stack_lanes status` ends `stale=0 shared=current`; run the session's new stack tests and those that read the fork against the new pin; Docker up; do not cross local midnight (`test_p364_datefreeze`). 2 h 18 min; the fork gate 1 h 16 min.
- A side checkout needs `mlx-vlm` and `mlx-serve` beside it (links do), and it must have its own local branch `main`: the gate clones it, and the v8 / s32 verifiers resolve `refs/heads/main`. Session 46 lost one stack gate (4 of 24,801 tests) to a launch from a linked worktree on another branch; a standalone clone with `main` at the candidate passed.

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
| **3** | **M87 stage 3 — certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on APC; capacity and memory settings revisited (the 64 GB target included)** | **◀ landed and pushed (C512); open: serial reference, raw records, whole-stack memory, closing records. `docs/specs/s46-m87-s3-certify.md` v0.3 (Go: C507)** |
| 4 | Switch the daily driver, the benchmark routers, the harness readers and AGENTS to APC (operator's word) | |
| 5 | Multi-user: tenants, isolation | |
| 6 | Retire the legacy cache | |

Side queue: record the macOS version in the provenance and refuse a capacity run on a busy idle GPU (L81), C458's second half (its modules back to the parallel lane), the power mode in the provenance (L95), the L40 naming-parser hardening, instrument hardening (L47 / L49), a snapshot-completeness guard (L56), capture every agentic request body at server ingress in future runs
(L64), the criterion-2 driver's `literal_token_index` mislabel (L65 residual), a sorted `run`-time readout (L65 residual), the `mlx-vlm` folder `tests_cpu` (102 of its 137 tests fail on the shipped
`main` too, mostly names its hand-made modules lack; no gate runs it: repair or retire it).

## Session 46 so far (M87 stage 3; each result has a README under `benchmark/results/m87/s3/`)

Parts A to D 2 ran on `mlx-vlm` `229a6ea9`; the runs in front of D 3 and tg1 ran on `334da343` (L91: only APC's memory estimate changed), and the library is now `edd858cf` (L94: the estimate once more, for two models; the first pick's charges are the same throughout), the fork's `main`. Any later change repeats what it can affect.

| Step | State |
|---|---|
| A: the memory of requests decoded together (A1 to A3) | DONE, PASS (L86 to L88, C508; `joint-peaks/`) |
| B: speed against the shipped cache | DONE, PASS after the allocator allowance went from 1 to 2 GiB (L89; `speed/`) |
| C: switching, capacity, subagents, defaults | DONE at 45; the limit is now 42 (C511) and both repeats at 42 are done (L92) (C509; `switch/`, `capacity/`, `subagents/`) |
| D 1: cold requests | DONE, all 26 answers identical (L90; `identity-on/`) |
| D 2: continued chats, five models | DONE: PASS on `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (45), `Ornith-1.0-35B-mlx-uniform-4bit` (45 and 42) and `Qwen3.8-27B-mlx-uniform-4bit` (42); the other two had one VOID row each, both filled by supplements (L93; `continued/`) |
| A 4: APC off, six models answer as before | DONE, all six identical, and one request alone on `/v1/completions` as well (`identity-off/`) |
| D 3: tg1, shipped cache and APC | DONE, **PASS**: 43 of 43 in both sessions on both caches, all 449 comparable messages identical, the panel a wash (`tg1/`); tg2 is not needed |
| L94: the estimate repaired; two models again | DONE: PASS, and VOID only on the known picture turn; peaks 34.1 and 33.5 GB (`continued/`, `peaks/`) |
| L95: why long prompts read slower | DONE: the machine's power, not the cache (`power/`); High Power mode is on since 2026-12-28 local |
| Gates, first round | PASS: fork `edd858cf`, stack `9aa266dc2` (2026-12-29 02:12 local); before that one chain test failed and was fixed (C458) |
| Gates, second round (with C512's exception) | PASS: fork `edd858cf` (03:30 local), stack `19d571e04` (08:03 local; the run before it failed on its launch place, see the gate checklist) |
| The operator's word: fork push, stack bump on `main`, stack push | DONE 2026-12-29 (C512) |
| **Weekly serial reference on `19d571e04`** | **◀** running since 08:04 local, about 4.6 h: `m87s3/gates/ref.sh`, log `gates/ref-status`, ends `DONE` |
| Raw records on `evidence`; whole-stack peak against about 48 GB; registry comment, README, `serving-path.md`, PLAN | to do |

- Raw transcripts of tg1 (`m87s3/tg1-{shipped,apc}-long`) and the stage's raw logs are not on `evidence` yet; after that, `bench.opencode_snapshots --apply`.
- Speeds of this stage were taken in Automatic power mode (L95).

## State

- The upstream project moved to `Neywa-Labs/mlx-vlm`: point the fork's `upstream` remote there at the next sync (last synced `aaa362c0`).
- **Four upstream bugs offered (C499):** pull requests #3054 to #3057 there. They stay open and unsigned by the operator's decision: not tracked, never raise it again. Take upstream's version at the next sync if they are merged.
- Stage 2's raw records: `evidence` `81252c196`; its arm commits under `refs/archive/s45/`.
- `origin/main` is `19d571e04`; it pins the fork mains `mlx-vlm` `edd858cf` and `mlx-serve` `370edb48`. Commits after it are documents and records.

## NEXT (in order)

0. Session start: show the operator the plan overview first (the map above, the current phase expanded into steps) and wait for the go. Homebrew is usually upgraded between sessions: check the tg2 Gradle
   baseline (C360) and `bench.stack_lanes status`.
1. Finish the table above, in its order. The limit holds at the worker's real peak (`peaks/`). Still open: the total of the whole stack against about 48 GB at its peak (C511): the router takes 0.06 GB, the title model peaked at 3.5 GB, the container runtime took 0.9 GB with no container running (highest 2.7); OpenWebUI is not measured. Measure it before the end of the stage. `m87s3/C42/ledger.py` logs every process of the stack to `ledger.jsonl`; stop it at the end.
   Fast parallel decoding: after stage 5 (L85).
2. The weekly serial reference runs now, on the commit that landed (see the table): the one before it was 2026-12-22 (L68). About 4.6 h, quiet box, not across local midnight.
3. Upgrade the fork's `.venv` to `transformers` 5.15.0 or later (its tests need it).
4. The side queue above fills idle GPU and review time.

## Open for the operator

- Nothing open. Keep a still wallpaper (never an animated one: L82).

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/m87s2/`: briefs, reports, run queues and logs of stage 2, harvested; its code copies are removed. Keep `runs/forkgate.sh`, `runs/stackgate.sh`, `runs/stackdep.sh` (gates in turn, and the fork-dependent stack tests; `dep.par` / `dep.ser` list them, split `dep.ser` to go faster), `watchf.sh`, `runs/harvest_list.py`; the rest goes when stage 3 starts.
- `$STACK_WORKDIR/m87s3/`: stage 3. `impl/` (fork clone), `arms/` (five stack worktrees; `b2ship` and `b2apc` serve D 3), `A4/arms/`, `D1/arms/` (two each): archive the commits that records cite, then remove when stage 3 lands. `helper.py` starts a helper; the other folders hold briefs, reports, queues and logs.
- `$STACK_WORKDIR/upstream-pr/`: the checkout behind #3054 to #3057; remove when they close.
- `$STACK_WORKDIR/l81/`: the prefill launcher (`leg.sh`), and the scripts and logs of the clean-up (L83). Keep `leg.sh` for stage 3's timings; the rest goes when stage 3 starts.
- `$STACK_WORKDIR/fe-*`: only briefs, reports, reviews and `saved/` (patches, untracked files and unpublished commits of the removed checkouts) are left.
- `$STACK_WORKDIR/m76/` (about 1 million files) and `opencode_transcripts/` (0.7 million; `bench.stl_recert` reads it): run records, not yet checked against `evidence`; keep until they are.
- `$STACK_WORKDIR/r1id/arms3/{today,r1}` (archived): `bench.stl_recert` reads them by default. Keep until the next release.
- Older, due: `c485/`, `c493/` (reviews and logs of shipped work), `sync-s44/`, `gate-s43/` (their launch scripts are superseded by the three above), the four-eyes dirs `fe-*` up to session 43. Look inside before removing.
- `mlx-vlm` branch `s37/main-merge-unload-fix`: keep (S37-P20 cites `0cce75c2`; a fork has no pushable archive refs).
