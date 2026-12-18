# Handoff — 2026-12-18 (session 41 → 42: M87 stage 1 MEASURED — every criterion PASSES on `2d30bb42`; quoted special tokens delivery 1 accepted onto `stl/v`)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
L16). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C471**; lead calls next **L51**.
Standing authority C394 / C398 / C400 / C401 / C403: practical quality, decide within authority as recorded lead calls, every
push needs its own word.

Reply format: the global `~/.config/AGENTS.md`. Four-eyes cast on this box: implementer Claude Opus 5.5 (fresh `claude -p` per
round), checker Claude Sonnet 5.5 (resumable: fork checker session `f1bbad02-feb5-40e5-a094-3bef428e941c` in
`$STACK_WORKDIR/fe-m87s1/checker`, instrument checker `b059295f-8778-4597-a25e-405e6523ccc7` in `$STACK_WORKDIR/fe-m87s1m/checker/stack`),
panel GPT-6.2 Sol High + GLM 5.2 High (cursor-agent read-only). Helpers rename themselves `claude` in `ps`: find them by PID /
etime. The naming hook reads commit messages and added lines per line: keep each full model name on one line; the words
"static" / "low" trip it too (rename, or mark the line `allow-shorthand`). No test suites beside a GPU leg. <!-- allow-shorthand: names the hook trigger words -->

## Plan map (rewrite each session; shown on request for the roadmap)

| # | Phase / step | |
|---|---|---|
| **1** | **Release R1 — upstream 0.8.4 + M87 stage 1 + quoted special tokens (C468)** | **◀ current** |
| | **1.1 Fork branch pushes (C467): `mlx-serve` `m87/s1` `85ca4d9` PUSHED; `mlx-vlm` `m87/s1` `77160f22` gate PASS but the push is BLOCKED by naming findings (see below); `stl/v` `c1c46a87` not yet gated** | **◀ now** |
| | 1.2 Merge the certified lineage into each fork's `main` (with 0.8.4); fork CI + fork gate | |
| | 1.3 The five remaining special-token profiles (C463; parallel tracks, C469) | |
| | 1.4 Served identity check of every served model (today vs bumped, APC off) + special-token recertification and smoke | |
| | 1.5 Stack gate, the bump, the operator's push | |
| 2 | M87 stage 2 — legacy parity, C460 lazy interiors, L45 parked-entry priority, R1–R7, chat-id hints | |
| 3 | M87 stage 3 — certify V on APC: real sessions, capacity, latency (R6), the L18 MTP trace | |
| 4 | M87 stage 4 — switch the daily driver, bench routers, harness to APC | |
| 5 | M87 stage 5 — multi-user: tenant from the OWUI user, isolation tests | |
| 6 | M87 stage 6 — retire the legacy session cache | |

Side queue: C458 test timers (shortens every gate), the L40 naming-parser hardening, instrument hardening (L47 / L49).

**Blocker for 1.1 — RULED C470 (approved; session 42 builds it first):** a fork code push blocks on naming findings in its introduced commits; the gate accepts only sha-bound, operator-approved fingerprints (`local_gate.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS`, today only upstream-sync commits to fork `main`). Ours are code false positives — `m87/s1`: `274a5fe0` ×5 (bisection `low` / `high`, `Qwen3.8-27B` in a comment), `f98644e5` ×2 ("The tiny hybrid model", `low`); `stl/v`: `df2439f0` ×23 (`Gemma` in tests that quote other families' markers, `low` as a `reasoning_effort` value). History cannot be rewritten (records cite `274a5fe0` / `2d30bb42`, C420). Designer's rec: approve sha-bound fingerprints for exactly these three commits, applied to every `origin` push of the fork (branches and `main`, which C468's merge will need too); editing `local_gate.py` rolls the gate policy digest, so the stack and both fork branches re-gate after it (≈ 2 h + 2 × 30 min). The full finding lists: run `bench.local_gate check` with the push line (see `$STACK_WORKDIR/gate-s41/fork-gates.sh`). <!-- allow-shorthand: quotes the flagged words -->

Session 42 trial (C469, provisional — review with the operator at its end): CPU-only suites beside identity / capacity GPU legs only, never beside perf legs, recorded per leg; the special-token profiles as 2–3 parallel four-eyes tracks; C458's timers to shorten gates; a one-request-per-case smoke before any certified chain.

## Session 41 result (supersedes the NEXT items it names)

- **M87 stage 1 MEASURED — every criterion PASSES** on `mlx-vlm` `m87/s1` `2d30bb42` / `mlx-serve` `f1e0dfc` with the v0.2.7
  instruments: I1, I3 `new2` / `new1`, I2 four arms + `compare` (L45, L46, L48; the I2 contact corrections checker-verified,
  L49). Records + generated readout `benchmark/results/m87/s1/s41/S41.md` (`make_readout.py`), S40 records
  `…/s40/`, preview `…/preview-s41/`. README evidence row + C434 per-scenario draft; PLAN M87 updated.
- **Close stage 1 (next):** the stack gate on `main`'s head (`bench.local_gate run --repo stack`, ≈ 90 min, no suite beside
  it; launcher pattern `$STACK_WORKDIR/gate-s41/run-gate.sh`), then ASK the operator to push: `main`, the fork branches
  `mlx-vlm` `m87/s1` (`2d30bb42`) and `stl/v` (delivery 1 — or keep it local until its release), `mlx-serve` `m87/s1`
  (`f1e0dfc`), and archive refs (C420) for every arm head a record cites — `m87s1/arms/*` (S40), `m87s1b/arms/*` (preview),
  `m87s1c/arms/*` (certified), via `scripts/c420_archive_manifest.py`. Then remove the arms and worktrees per their resolutions.
- Rulings this session: C464, C465, C466. Lead calls L25–L49. Stage 2 entry list (PLAN M87): legacy parity, C460 lazy interiors
  (removes L45's three-long-chat thrash), L45's parked-entry priority, R1–R7, chat-id hints, the media-id hardening (L49).
  Next instrument round: `run --limit` samples one request per case (L47).
- **Quoted special tokens (NEXT 5):** delivery 1 (encoder, integration points, V's profile) ACCEPTED onto fork branch
  `mlx-vlm` `stl/v` off `4cd6fd40` (worktree `$STACK_WORKDIR/wt-mlx-vlm-stl`; spec v0.3.2 + C466; panel budget spent, L37 /
  L42; checker "merge" delivery 5) — see L50. Next: later deliveries add `Qwen3.8-27B-mlx-uniform-4bit`,
  `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `Qwen2.5-1.5B-Instruct-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`,
  `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` profiles (four-eyes strict, `fe-stl/` sessions resumable); then recertification
  (criterion 2, `recertify_request` over the certified corpora) and the served smoke (criterion 3); release only with every
  profile; the merge with `m87/s1` (both touch `server/openai.py`, `generate/dispatch.py`) at release.

## State (end of session 41)

- origin `main` = `5a000ff53` (gate PASS, full level). Local `main` = this handoff's commit, 11 commits ahead (docs, C467–C470,
  the `mlx-vlm` gate skip baseline `fc118feb3`) — they go out with session 42's first stack push (re-gate first: C470 edits
  `local_gate.py`, which rolls the gate policy digest).
- Pushed archive refs (C420): `refs/archive/s40/m87s1-*`, `s41/m87s1b-*`, `s41/m87s1c-*` (the 12 arm heads the M87 records cite).
- Forks: `mlx-serve` `m87/s1` = `85ca4d9` PUSHED (ruff-format commit on `f1e0dfc`). `mlx-vlm` `m87/s1` = `77160f22` (pre-commit
  formatting commit on `2d30bb42`), gate PASS, push blocked → C470; `mlx-vlm` `stl/v` = `c1c46a87` (formatting commit on
  `df2439f0`), not gated yet. Every commit a record cites stays reachable as a parent.
- Fork `main` lines: `mlx-vlm` `origin/main` `b2b4a97e` carries upstream 0.8.4 ("for evaluation", 2026-12-07); the stack pins
  `4cd6fd40` (on `w4/gated-verify`); `mlx-serve` `origin/main` `1c3a69f5`, the stack pins `19159d1`. **The parent `../mlx-vlm`
  checkout is on branch `fix/unload-clears-session-caches` (`3b604471`), not `main`** — check it (and the local branch
  `s37/main-merge-unload-fix`) before C468's merge: either part of 0.8.4's adoption or its own item.
- M87 stage 1: every measured criterion PASS on `2d30bb42` (L45, L46, L48, L49); records `benchmark/results/m87/s1/s41/`.
  Quoted special tokens: delivery 1 accepted on `stl/v` (L50); not released.

## NEXT (in order — session 42)

1. **C470** (first): the sha-bound naming exceptions for `274a5fe0`, `f98644e5`, `df2439f0` — test-first, one cold read; widen
   the exception scope to every `origin` ref of `mlx-vlm`; re-gate stack `main`, `mlx-vlm` `m87/s1` (`77160f22`, paired with
   `mlx-serve` `85ca4d9`) and `stl/v` (`c1c46a87`, paired with `19159d1`); push them (C467's approval covers these pushes;
   the stack push needs the operator's word again). Pattern: `$STACK_WORKDIR/gate-s41/fork-gates.sh`; gate launches source the
   machine config; zsh: brace `${sha}:refs/...` (`:r` is a modifier); run the forks' own `pre-commit run --all-files` before
   any fork commit, never hand-formatted black.
2. **Plan step 1.2 (C468):** merge the certified lineage into each fork's `main` (with 0.8.4), conflicts by behaviour review
   (the fork's merge rules, `../mlx-vlm/AGENTS.md`), fork CI + gate. Large design task — do it in a clear context.
3. **Plan step 1.3:** the five special-token profiles as 2–3 parallel four-eyes tracks (C469 trial) on the merged `main`.
4. **Plan step 1.4:** served identity check of every served model (today vs bumped, APC off); special-token recertification
   (`recertify_request` over the certified corpora) and the served smoke. A one-request-per-case smoke before any chain (L47).
5. **Plan step 1.5:** the stack gate, the bump, the operator's push.
6. Housekeeping (any CPU window): harvest the raw logs of `m87s1/`, `m87s1b/`, `m87s1c/` (driver logs, watchers, the certified
   chain's worker log excerpts) to the `evidence` branch, scrubbed (AGENTS); then remove the 12 arm worktrees (heads archived)
   and `wt-mlx-vlm-pristine`. C458's timers (shortens every gate). Review the C469 trial with the operator at session end.

## Open residuals worth knowing

- Stage 2 entry list (PLAN M87): legacy parity; C460 lazy interiors (removes L45's three-long-chat thrash); L45 parked-entry
  priority; R1–R7 (R6 the allocator-cache limit during serial requests — speed, stage 3; R7 lineage by routing); chat-id hints.
- Instruments: media ids trusted from the schedule (L49); `run --limit` should sample one request per case (L47).
- Guards: the naming parser's three pre-existing weaknesses (L40).
- Special tokens: Sol 4's two reuse-only retention cases; an assistant-only foreign-family thinking block answered 400 (as the
  base); L38's pre-existing legacy anchor defect.
- Fork tests are order-dependent across files in arbitrary one-process orders (L20); run regression groups A / B / C.

## Worktrees and scratch (each: resolution)

- Stack arms `$STACK_WORKDIR/m87s1/arms/*`, `m87s1b/arms/*`, `m87s1c/arms/*`: heads archived on the remote; remove after the
  logs are harvested (NEXT 6). The directories hold the raw logs / watchers — keep until harvested.
- `../mlx-vlm` worktrees: `wt-mlx-vlm-m87s1` (`m87/s1`; keep), `wt-mlx-vlm-stl` (`stl/v`; keep), `wt-mlx-vlm-pristine` (remove).
  `../mlx-serve` worktree `wt-mlx-serve-m87s1` (`m87/s1`; keep).
- Four-eyes dirs: `fe-m87s1/` (fork; checker session `f1bbad02-…`), `fe-m87s1m/` (instruments; implementer `b0865941-…`, checker
  `b059295f-…`), `fe-stl/` (special tokens; implementer `c615c1da-…`, checker `b550ef06-…`): keep — resumable for stage 2 /
  the profiles. Reviews `$STACK_WORKDIR/reviews/s40/`, `s41/`: keep. Gate scratch `gate-s41/`: keep until the pushes are done.
- Fork local branches `s37/main-merge-unload-fix`, `fix/unload-clears-session-caches` (the parent checkout's): resolve in step 1.2.
