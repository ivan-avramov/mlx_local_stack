# Handoff — 2026-12-24 (session 44: the upstream sync, the idle-watcher fix, C485 and its follow-up C492 SHIPPED and pushed; next M87 stage 2)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
L62). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
Before ANY gate, scan the commit: `git push --dry-run origin <sha>:refs/heads/main` must refuse only for the missing receipt (S44 lost both gates to one word). A stack gate must not cross local midnight: `test_p364_datefreeze` then skips itself and the gate FAILS on its skip list (S44, L68); it takes 2 h 20 min. In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C499**; lead calls next **L74**.
Standing authority C394 / C398 / C400 / C401 / C403: practical quality, decide within authority as recorded lead calls, every
push needs its own word (asked in that turn).

Reply format: the global `~/.config/AGENTS.md` (status block as three separate paragraphs). Four-eyes cast on this box:
implementer Claude Opus 5.5 (fresh `claude -p` per round), checker Claude Sonnet 5.5 (resumed per delivery), panel GPT-6.2 Sol
High + GLM 5.2 High (cursor-agent read-only; the brief is argv — scan it against `chain_ops.BUSY` first, and scrub usernames,
including dash-encoded scratch paths). Launch every long chain, gate or helper in its OWN session (`subprocess.Popen(...,
start_new_session=True)`), never `nohup … &`: session 42's exit killed its chain (L63). A resumed session must run from the cwd
it was created in. Pushes: source the machine config first (the pre-push hook needs `STACK_WORKDIR`); OrbStack must be running
(it stopped by itself twice in session 43; `gate-s43/gate2.sh` starts it first).

## Plan map (rewrite each session; shown on request for the roadmap)

| # | Phase / step | |
|---|---|---|
| 1 | Release R1 — upstream 0.8.4 + M87 stage 1 + quoted special tokens (C468) | DONE — landed and pushed (C482) |
| 1b | After the release: the serial reference (L68), housekeeping (L69) | DONE |
| 1c | The upstream sync (C484): mlx-vlm 0.8.6, mlx-serve 0.3.1 | DONE — landed and pushed (C489) |
| 1d | The idle-watcher fix (C486) | DONE — landed and pushed |
| 1e | Batches keyed by sampling settings (C485) | DONE — landed and pushed |
| 1f | The C485 follow-up (C492): a request's error ends that request only; seeds with every filter; prompt order | DONE — landed and pushed |
| 1g | C493: a cached chat tells two images of one size apart; C495: video and audio in chats | built (`c522fa28`), gates running on the bump at the head of `chore/c493-bump` |
| **2** | **M87 stage 2 — legacy parity, C460 lazy interiors, L45 parked-entry priority, chat images (C493), R7 (chat-id hints; R1–R5 were fixed in stage 1, C459; R6 is measured in stage 3), L52 (3)/(4)** | **◀ spec v0.4 reviewed and ruled (C496); build next; includes C497** |
| 3–6 | M87 stages 3–6 (certify V on APC; switch; multi-user; retire legacy) | |

Side queue: C458 test timers, the L40 naming-parser hardening, instrument hardening (L47 / L49), a snapshot-completeness guard (L56), capture every agentic request body at server ingress in future runs
(L64), the criterion-2 driver's `literal_token_index` mislabel (L65 residual), a sorted `run`-time readout (L65 residual).

## Session 44 result

- **C484 — the upstream sync:** merged in two steps, merge review closed after 3 rounds; served identity
  (`benchmark/results/r1/identity/s44/`): all six models IDENTICAL; token ids (`benchmark/results/r1/recert/s44/`): 24,890 bodies, 0
  different; memory and speed (`benchmark/results/r1/capacity/s44/`): no shown difference, two loads per arm leave a few percent open.
- **C486 — idle watcher:** fixed on the fork, live-checked. **C485** shipped (`3a32a0bc`, C491), three review rounds, live-checked, both gates PASS. **C492** shipped (`24232dcb`), three review rounds, live-checked (`benchmark/results/r1/batch-row-errors/s44/`), both gates PASS. **C487** authorized this session's fork pushes only.
- **C488:** exact scan exceptions for our four sync commits. The three `mlx-vlm` prose lines it owed are in the C485
  commit.
- **L73 — before a stack gate:** `python -m bench.stack_lanes status` ends `stale=0 shared=current`; the gate runs FROM a checkout holding that
  commit; Docker is up. Two full runs were lost to this. `sync-s44/stackgate4.sh` starts and stops OrbStack. A bump of
  `mlx-serve` alone also needs an `mlx-vlm` receipt paired with the new pin (`--mlx-serve-sha`), else the push hook refuses.

## State

- `origin/main` holds `0a9ef1757` (gate PASS), pinning the fork mains `mlx-vlm` `24232dcb` and `mlx-serve` `370edb4`.
- Archive refs `refs/archive/s44/{r1id-today,r1id-r1,fork-scan}`: pushed 2026-12-23.

## NEXT (in order)

1. C493 and C495: `mlx-vlm` `c522fa28`, stack bump on `chore/c493-bump`; `c493/gates.sh` runs both gates (`gates.status`). Then ask for: the
   fork push, landing the bump on `main`, the stack push. Records after the bump are on the same branch, so that `main` can fast-forward.
2. M87 stage 2's spec (`docs/specs/s44-m87-s2-parity.md` v0.4, C494; three review rounds done, raw in `$STACK_WORKDIR/m87s2/`): build it (C496 ruled; C497, the penalties after a cache hit, joins it)
   (four-eyes strict). A review's brief is argv: scan it against `chain_ops.BUSY` before dispatch beside a gate (it cost one fork gate run today).

## Open for the operator

- Nothing but the pushes and the landing of item 1. C498 (a compiled slice in `mistral_large4`) is ruled: it goes into the next `mlx-vlm` change.

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/c485/`: `panel*`, `fu*`, `live*` are reviews and live logs, keep until stage 2 starts; `gates3.sh` and `stackgate3.sh` run
  both gates in turn, keep as templates.
- `$STACK_WORKDIR/c493/`: `mlx-vlm` is the worktree of `fix/c493-media-identity`, `bump` of `chore/c493-bump`, remove both once shipped; `r1`–`r3`, `check-*`, `live` are reviews and logs,
  keep until then. `s44-image-reuse/`: harvested, remove after C493's live check.
- `sync-s44/`: launch scripts and logs, on `evidence` `2578ed073`; keep the scripts as templates.
- `$STACK_WORKDIR/r1id/arms3/{today,r1}` (archived): the only release-arm worktrees; `bench.stl_recert` reads them by default. Keep
  until the next release.
- `m87s1*/`, `r1id/`, `recert-s43/` (logs only now, harvested, L69): `evidence` is pushed, so remove (keep `r1id/arms3`); the five uncited drafts
  and the CA bundle L69 names go with them.
- Four-eyes dirs `fe-recert/`, `fe-bump/` (session 43), `fe-stl2/`, `fe-r1id/` and older: keep until stage 2 starts. Reviews
  `reviews/s43/`: keep. `gate-s43/`: the gate and reference launch scripts; keep as templates.
- `mlx-vlm` branch `s37/main-merge-unload-fix`: keep (S37-P20 cites `0cce75c2`; a fork has no pushable archive refs).
