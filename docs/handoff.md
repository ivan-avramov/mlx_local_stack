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

## State

- origin `main` = `4f36b72c7`. Local `main` = this handoff's commit, ≈ 30 commits ahead: docs + rulings C455–C462, L16–L24, the
  M87 stage 1 instruments (`486013377` + fixes through `e94d20f88`), the I1 records (`ff9a05091`), two specs. **The instrument
  code is ungated: a push needs the stack gate on the pushed head first, and the operator's word.**
- **M87 stage 1 fork (local, unpushed):** `../mlx-vlm` branch `m87/s1` = `b46be0cd`; `../mlx-serve` branch `m87/s1` = `f1e0dfc`.
  Spec `docs/specs/s40-m87-s1-lazy-compaction.md` v0.3.4; instruments `docs/specs/s40-m87-s1-measure.md` v0.2.4.
- **Criterion 2 + 3(b) PASS** (I1, L23, `benchmark/results/m87/s1/i1/`).
- **Criterion 3 (I2):** all four arm legs ran (records `$STACK_WORKDIR/m87s1/i2-{old,new1,new2,new4}.json`, UNCOMMITTED — keep
  the directory). Offline re-`compare` with the v0.2.4 bound (`i2-verdict-v024.json`): expectations PASS on all four arms, cancel
  smokes PASS, identity 18–22 compared requests per pair with 0 differences; INCONCLUSIVE only on `tool/D/t2`, `tool/D/t3` —
  the server's random tool-call UUID differs between repeats, but V's template does not render tool-call ids (verified: the
  prompts are identical), so the rule must compare repeats on recorded token ids, not raw JSON.
- **Criterion 4 (I3, `new2`, `i3b-new2.json`): gate FAIL** — see C462. `new1` not run.

## NEXT (in order)

1. **Outside review of the instruments (four-eyes light step 6, skipped in S40):** panel opinion (GPT-6.2 Sol High + GLM 5.2
   High) on `benchmark/bench/m87_s1_served.py` + `benchmark/spikes/m87_s1_transient.py` and their tests, with the spec v0.2.4,
   the checker reports (`$STACK_WORKDIR/fe-m87s1m/checker/stack/checker-report-*.md`) and L23 / L24's real-stack corrections.
   No GPU. Required before any stage 1 PASS is recorded.
2. **Instrument fix 7** (fresh implementer + the instrument checker): repeats and cross-arm history compared on recorded token
   ids (bodies differing only in fields the template does not render are identical inputs); F15 — `compare` refuses (rc 2)
   when V's tokenizer is missing or does not reproduce the recorded ids, instead of a stricter fallback (the checker's failing
   probe `test_checker_v024.py` sits in `$STACK_WORKDIR/fe-m87s1m/checker/stack/benchmark/bench/tests/m87_s1_checker/`). Then
   offline `compare` on the four I2 records; commit them under `benchmark/results/m87/s1/i2/` with a readout.
3. **M87 stage 1 fix round 5 (C462)**, four-eyes strict on the fork (fresh implementer copy at `b46be0cd` via
   `$STACK_WORKDIR/fe-m87s1/setup-copies4.sh`; fork checker resumable): admission charges prefill / verify workspace + the
   allocator-cache allowance; class-ordered warm eviction. Re-accept (fork CI, commit on `m87/s1`, update the instruments'
   `NEW_PINS`, rebuild arms `make-arms` / `prove-arms`, re-freeze I2 / I3 on the new base). Re-run I3 on `new2` and `new1`
   (≈ 3 h GPU) — and I2 if the fork change could touch its routes (it can: eviction order), so re-run the four I2 legs too
   (≈ 5 h; chain them with `$STACK_WORKDIR/m87s1/chain.sh` patterns).
4. Close stage 1: records + readouts, PLAN M87, README per-scenario configuration draft (C434) from I3's numbers; the stack
   gate; ask the operator to push (main + the fork branches + archive refs for arm heads cited by records, C420).
5. **Quoted special tokens (C461, C463):** spec `docs/specs/s40-special-token-literals.md` v0.3 (design review round 1
   applied). Coverage RULED (C463): every model the shipped registry serves, one release, staged V's profile first — V and
   `Qwen3.8-27B-mlx-uniform-4bit` share one profile; `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` and `Qwen2.5-1.5B-Instruct-4bit` are
   close Qwen relatives; `Ornith-1.0-35B-mlx-uniform-4bit` and `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` need real template
   audits (≈ 2× the V-only work). Next: Go (lead call) → build (four-eyes strict; the implementer builds the encoder + V's
   profile, then one profile per template family) → recertification identity check per model → served smoke. Build only when
   no GPU leg runs.
6. C458 chain-test timers; M87 stage 2 spec (legacy parity + C460 lazy interiors + R6 speed + the silent media bypass route line).

## Open residuals worth knowing

- R6: during serial requests the pool lowers MLX's allocator-cache limit to the 1 GiB reserve — possible speed cost (stage 3).
- C460: interior checkpoints duplicate ≈ 45–49 KB per prompt token of a hot chat (≈ 10.3 GB at 255K) — stage 2.
- A text chat quoting VLM special tokens is served outside APC silently (C461 fixes the cause; stage 2 the route line).
- Fork tests are order-dependent across files in arbitrary one-process orders (L20); run regression groups A / B / C.

## Worktrees and scratch (each: resolution)

- Stack arms `$STACK_WORKDIR/m87s1/arms/{old,new1,new2,new4}` (base `486013377`): rebuilt in NEXT 3; archive heads cited by
  records under `refs/archive/s40/m87s1-<arm>` before removal (C420). `$STACK_WORKDIR/m87s1/`: all I1 / I2 / I3 records, logs,
  watches, schedules — keep until committed / harvested.
- `../mlx-vlm` worktrees `$STACK_WORKDIR/wt-mlx-vlm-m87s1` (branch `m87/s1`; keep), `wt-mlx-vlm-pristine` (detached `31b7b6e9`;
  remove when convenient); `../mlx-serve` worktree `wt-mlx-serve-m87s1` (branch `m87/s1`; keep).
- Four-eyes dirs `$STACK_WORKDIR/fe-m87s1/` (fork; copies `impl`, `impl4`, `checker`), `fe-m87s1m/` (instruments): keep until
  stage 1 closes. Reviews `$STACK_WORKDIR/reviews/s40/`: keep. L22 previews `fe-m87s1/preview/`: keep.
- Fork local branch `s37/main-merge-unload-fix`: until the 0.8.4 adoption.
