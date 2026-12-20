# Handoff — 2026-12-20 (session 42 → 43: R1 fork mains PUSHED; release-head identity run in progress; criterion 2 + the bump next)

THE one handoff. Read this, then `docs/PLAN.md` row **M87**, then `docs/open-questions.md` top entries (newest first, down to
L50). Model names: FULL registry names. Review rounds: 3 per artifact, then the open findings go to the operator AS A TABLE
(one row per finding, rec + counterpoint). A finding that relaxes a requirement goes to the operator, never inside a lead call.
In-session ids never enter records (C445); designer lead calls use `L<n>`. Decisions: next **C478**; lead calls next **L63**.
Standing authority C394 / C398 / C400 / C401 / C403: practical quality, decide within authority as recorded lead calls, every
push needs its own word (asked in that turn).

Reply format: the global `~/.config/AGENTS.md` (status block as three separate paragraphs). Four-eyes cast on this box:
implementer Claude Opus 5.5 (fresh `claude -p` per round), checker Claude Sonnet 5.5, panel GPT-6.2 Sol High + GLM 5.2 High
(cursor-agent read-only; the brief is argv — scan it against `chain_ops.BUSY` first). Helper allow-lists: add
`Bash(mlx-vlm/.venv/bin/python:*)` and `--add-dir $HOME/.cache/huggingface/hub`; apply a candidate for a checker yourself
(`git -C mlx-vlm apply` is not allow-listed). A resumed session must run from the cwd it was created in. Pushes: source the
machine config first (the pre-push hook needs `STACK_WORKDIR`); the auto-mode classifier may ask for a repeat.

## Plan map (rewrite each session; shown on request for the roadmap)

| # | Phase / step | |
|---|---|---|
| **1** | **Release R1 — upstream 0.8.4 + M87 stage 1 + quoted special tokens (C468)** | **◀ current** |
| | 1.1 C470 exceptions, fork re-gates, fork branch pushes | done (L51; `m87/s1` pushed; `stl/v` via `main`, C475) |
| | 1.2 Merge the certified lineage into each fork's `main` (with 0.8.4) | done — PUSHED: `mlx-vlm` `main` `8432dd56`, `mlx-serve` `main` `1b1c4fe` (L52, C477) |
| | 1.3 The five remaining special-token profiles (C469 parallel tracks) | done (L61; in `8432dd56`) |
| | **1.4 Served identity + special-token recertification + served smoke** | **◀ now** — identity on `91c32f4b` done (L58, C476); release-head run `cert2` running (L62); criterion 2 owed |
| | 1.5 Stack bump to the fork mains, stack gate, the operator's push | after 1.4 |
| 2 | M87 stage 2 — legacy parity, C460 lazy interiors, L45 parked-entry priority, R1–R7, chat-id hints, L52 (3)/(4) | |
| 3–6 | M87 stages 3–6 (certify V on APC; switch; multi-user; retire legacy) | |

Side queue: C458 test timers, the L40 naming-parser hardening, instrument hardening (L47 / L49), the next upstream sync (C471:
first item after R1; upstream was 123 commits past 0.8.4 on 2026-12-18), a snapshot-completeness guard (L56).

## Session 42 result

- **Fork mains PUSHED (operator's word each):** `mlx-vlm` `m87/s1` `77160f22`; `mlx-serve` `main` `523ddb3..1b1c4fe`; `mlx-vlm`
  `main` `b2b4a97e..8432dd56` (0.8.4 + M87 stage 1 + the special-token fix for all six served models; every record-cited fork
  commit reachable). C475: no `stl/v` branch push (archive refs are stack-only; `main` carries it).
- **C470 built** (L51) and extended by C477 (merge `24bf78bd`). Gate skip baseline + 18 torch-reference tests (`81dbc9829`).
- **Identity instrument** `bench.r1_identity` (spec `docs/specs/s42-r1-served-identity.md` v0.4.2; four-eyes light, 4 fix rounds,
  panel rounds 1–2; L54, L57). **Certifying run on `91c32f4b`** (records `benchmark/results/r1/identity/s42/`): five models
  IDENTICAL with carry-over; `Ornith-1.0-35B-mlx-uniform-4bit` DIFFERENT on vision only — upstream's matmul patch embed, kept for
  `qwen3_5_moe` by the fork (L58); paired vision gate 20/20 → 18/20, accepted as its recertification (C474, C476; README note).
- **Special-token profiles** (L61): three parallel tracks → one commit; panel rounds 1–3 (round 3 nothing of substance); two fix
  rounds; residuals below.
- Found and fixed: a partial HF-cache drafter snapshot that blocked `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` with its predictor on
  this box (L56); `stl/v`'s missing fork marker (L53).
- Rulings C471–C477; lead calls L51–L62.

## State (end of session 42)

- Stack local `main` = this handoff's commit, 42 commits ahead of origin `main` `5a000ff53` (unchanged; C472 deferred the stack gate
  to 1.5). The local commits (C470/C477 gate, the identity instrument, records, docs) go out with the bump's stack push.
- **Running:** `$STACK_WORKDIR/r1id/chain-cert2.sh` (L62) — fresh arms `r1id/arms3` (`today` vs `r1` = `8432dd56` / `1b1c4fe`),
  V smoke, then the full six-model run (≈ 3.5 h; started 2026-12-20 06:30Z, expected done ≈ 10:30Z). Status `r1id/chain.status`
  (lines after "relaunched (prove with the release shas)"); records `r1id/cert2/`. Do not start GPU work or a gate beside it;
  CPU-only work (criterion 2's build) may run beside it (C469).
- The stack submodules still pin `4cd6fd40` / `19159d1` (the daily driver is unchanged).

## NEXT (in order — session 43)

1. Read `r1id/cert2/verdict.json` (L62). Expect the `91c32f4b` picture: five IDENTICAL, the vision axis of `Ornith-1.0-35B-mlx-uniform-4bit` DIFFERENT (C476 covers it);
   every model's quoted fixture must PASS against the new profiles. Commit the records + generated readout beside s42 and
   update the README evidence rows of every served model (carry-over / recertified, C434's per-scenario draft).
2. **Criterion 2** of `docs/specs/s40-special-token-literals.md`: a small corpus driver running `recertify_request`
   (`mlx_vlm.prompt_provenance`, in the `r1` arm env) over every prompt of the certified corpora (M76 stage 4 items, A5 / C89
   sets, the tg1 / tg2 recorded request shapes where reconstructible) for each served model: identical ids for every prompt
   without literals; list the affected prompts. Four-eyes light (an instrument).
3. **Step 1.5:** the stack commit bumping both submodules to the pushed fork mains — prepared off local `main` until the
   operator approves (it changes the daily driver); the stack gate (full, ≈ 2 h, quiet box); the operator's push.
4. Housekeeping: harvest raw logs of `m87s1*/`, `r1id/` to `evidence` (scrubbed); remove the 12 M87 arm worktrees,
   `wt-mlx-vlm-pristine`, `r1id/arms` / `arms2` after harvest; resolve the local fork branches `s37/main-merge-unload-fix`,
   `fix/unload-clears-session-caches`, `r1/main-merge` (merged), `stl/v`; fast-forward the parent checkouts to the pushed mains
   (`../mlx-vlm` is on `fix/unload-clears-session-caches`, `../mlx-serve` `main` is 8 behind `origin/main`).
5. Review the C469 trial with the operator (notes below) if not done at session 42's end.

## C469 trial notes (for the operator's review)

- Worked: three profile tracks + the identity-instrument track in parallel; identity GPU legs beside CPU suites (recorded per
  tick, no interference seen: identical repeats throughout).
- Did not fit: a gate needs the box alone (its busy census and no suites beside it), so gates serialise against everything;
  a review brief on argv with a BUSY string refused three gates (memory updated); the vision gate (a quality leg) was kept off
  suites as the provisional rule's gap (identity / capacity only) — keep that line.
- Costs: helper permission stops (allow-lists fixed), one 6.5 h idle checker window from a waiter that printed only the last
  status line (memory added), and integration of parallel tracks onto one file needed its own implementer round.
- Proposal: keep (1) and (2); add "quality legs: no suites beside" explicitly; parallel tracks should own separate modules
  where possible.

## Open residuals worth knowing

- Special tokens: Sol round 2's sentinel collision through a tool description (adversarial); two direct-render shapes the chat
  endpoint flattens; a quoted `<tool_response>` steering a template's last-query scan (template control flow); L38; Sol 4 of
  delivery 1.
- Identity instrument: the `/health` key filter is by name (widen after seeing real `/health`); a stale package beside a console
  script is not checked (declined, unsupported).
- `Ornith-1.0-35B-mlx-uniform-4bit` vision: loss not ruled out above 32 pp; one runaway self-grading turn (C476).
- Gate: the fork skip baseline is one list for all `mlx-vlm` lineages (a pre-M87 branch cannot pass it; C475).
- L53: why delivery 1's acceptance `dev/ci.py` passed the fork-marker audit that the gate failed on `stl/v` is not established.
- Stage 2 entry list (PLAN M87) as before plus L52 (3)/(4).

## Worktrees and scratch (each: resolution)

- `$STACK_WORKDIR/r1id/arms`, `arms2` (records cite them as worktree paths only): remove after harvest; `arms3`: running.
- `../mlx-vlm` worktrees: `wt-mlx-vlm-r1` (`r1/main-merge` = pushed `main`; remove), `wt-mlx-vlm-m87s1`, `wt-mlx-vlm-stl`
  (both merged into `main`; remove), `wt-mlx-vlm-pristine` (remove). `../mlx-serve` `wt-mlx-serve-r1`, `wt-mlx-serve-m87s1`
  (merged; remove).
- Four-eyes dirs `fe-stl2/` (tracks A–C, INT), `fe-r1id/`, plus the older `fe-m87s1*`, `fe-stl`: keep until stage 2 starts.
  Reviews `reviews/s42/`: keep. Gate scratch `gate-s41/`, `gate-s42/`: remove after the bump.
- Stack arms of M87 stage 1 (`m87s1*/arms/*`): heads archived; remove after the logs are harvested.
