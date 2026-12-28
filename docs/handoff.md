# Handoff — 2026-12-28 UTC (session 46: M87 stage 3 — the repair, speed, memory and settings are done; the certification runs)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
C506). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C512**; lead calls next **L93**.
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
| **3** | **M87 stage 3 — certify `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` on APC; capacity and memory settings revisited (the 64 GB target included)** | **◀ certification running: `docs/specs/s46-m87-s3-certify.md` v0.3 (Go: C507)** |
| 4 | Switch the daily driver, the benchmark routers, the harness readers and AGENTS to APC (operator's word) | |
| 5 | Multi-user: tenants, isolation | |
| 6 | Retire the legacy cache | |

Side queue: record the macOS version in the provenance and refuse a capacity run on a busy idle GPU (L81), C458 test timers, the L40 naming-parser hardening, instrument hardening (L47 / L49), a snapshot-completeness guard (L56), capture every agentic request body at server ingress in future runs
(L64), the criterion-2 driver's `literal_token_index` mislabel (L65 residual), a sorted `run`-time readout (L65 residual), the `mlx-vlm` folder `tests_cpu` (102 of its 137 tests fail on the shipped
`main` too, mostly names its hand-made modules lack; no gate runs it: repair or retire it).

## Session 46 so far (M87 stage 3; each result has a README under `benchmark/results/m87/s3/`)

Parts A to D 2 ran on `mlx-vlm` `229a6ea9`; from the runs in front of D 3 on the library is `334da343` (L91: only APC's memory estimate changed; the first pick's charges are the same). Branch `m87/s3-join`, local: fork folder and `$STACK_WORKDIR/m87s3/impl`. Any later change repeats what it can affect.

| Step | State |
|---|---|
| A: the memory of requests decoded together (A1 to A3) | DONE, PASS (L86 to L88, C508; `joint-peaks/`) |
| B: speed against the shipped cache | DONE, PASS after the allocator allowance went from 1 to 2 GiB (L89; `speed/`) |
| C: switching, capacity, subagents, defaults | DONE at 45; the limit is now 42 (C511) and both repeats at 42 are done (L92) (C509; `switch/`, `capacity/`, `subagents/`) |
| D 1: cold requests | DONE, all 26 answers identical (L90; `identity-on/`) |
| D 2: continued chats, five models | PASS on `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` and `Ornith-1.0-35B-mlx-uniform-4bit`; the other three are refused at load; the estimate behind it is corrected (C510, L91), D 2 is repeated for them and for `Ornith-1.0-35B-mlx-uniform-4bit` (`m87s3/D2b/`; `continued/`) |
| A 4: APC off, six models answer as before | DONE, all six identical (`identity-off/`); one request alone on `/v1/completions` is still to do |
| **D 3: tg1, shipped cache then APC, about 12 h, and the runs in front of it** | **◀ RUNNING:** `m87s3/D3/run43.sh`: C 4 and C 2 at 42 done (L92), one 255K chat per model for the real peak done (`peaks/`: at most 35.3 GB by macOS, the limit holds); D 2 again on four models done (`continued/`); **tg1 since 2026-12-28 08:00 UTC, shipped arm first**; log `D3/run.status`, ends with `ALLDONE` |
| Fork gate, stack gate, README, records, the operator's word on the bump | to do |

- Left of A 4: one request alone on `/v1/completions`, APC off, released library against the candidate (arms `m87s3/A4/arms/`).
- D 2 at 42 (`continued/`): `Qwen3.8-27B-mlx-uniform-4bit` PASS; `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` and `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` have no differing answer and restores PASS, but one VOID row each (L93). `m87s3/SW/run.sh` and `run2.sh` (detached) run a supplement for each after tg1; log `SW/status`, ends `SHDONE`; verdicts `SW/verdict.json`, `SW/shared5-verdict.json`. `Ornith-1.0-35B-mlx-uniform-4bit` PASS.
- D 3: read `D3/long-check-*.out` and `D3/long-compare.json`; the rule is C173; add the two-judge panel; harvest, then `bench.opencode_snapshots --apply`.
- The slower 240K prompts (735 to 780 s on both caches, 688 s on 26 December) are not explained; the two plain TurboQuant models also read 255K at 116 to 118 tokens/s against 128 to 130 in October and November (`peaks/`).

## State

- The upstream project moved to `Neywa-Labs/mlx-vlm`: point the fork's `upstream` remote there at the next sync (last synced `aaa362c0`).
- **Four upstream bugs offered (C499):** pull requests #3054 to #3057 there. They stay open and unsigned by the operator's decision: not tracked, never raise it again. Take upstream's version at the next sync if they are merged.
- Stage 2's raw records: `evidence` `81252c196`; its arm commits under `refs/archive/s45/`.
- `origin/main` is `3317847f8`; everything after it is local (tools, records, decisions) and needs the full gate before its push. It pins the fork mains `mlx-vlm` `c978de9a` and `mlx-serve` `370edb48`.

## NEXT (in order)

0. Session start: show the operator the plan overview first (the map above, the current phase expanded into steps) and wait for the go. Homebrew is usually upgraded between sessions: check the tg2 Gradle
   baseline (C360) and `bench.stack_lanes status`.
1. Finish the table above, in its order. The limit holds at the worker's real peak (`peaks/`). Still open: the total of the whole stack against about 48 GB at its peak (C511): the router takes 0.06 GB, the title model peaked at 3.5 GB, the container runtime took 0.9 GB with no container running (highest 2.7); OpenWebUI is not measured. Measure it after tg1. `m87s3/C42/ledger.py` logs every process of the stack to `ledger.jsonl`; stop it at the end.
   Before the gates: the text "1 GiB" in the report note of `bench/m87_s3_speed.py` is outdated. tg2 only if tg1 is undecided and the operator says so (C507). Fast parallel decoding: after stage 5 (L85).
2. The weekly serial reference is due about 2026-12-29: last run 2026-12-22 (L68). About 4.6 h, quiet box, not across local midnight.
3. Upgrade the fork's `.venv` to `transformers` 5.15.0 or later (its tests need it).
4. The side queue above fills idle GPU and review time.

## Open for the operator

- Nothing now. Later: the bump on `main`, and every push. Keep a still wallpaper (never an animated one: L82).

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
