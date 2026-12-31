# S35-P2 — the carry-over check for a one-field registry arm (shrink OFF for V) + a NEW-only capacity run

Version 1.2 (2026-12-09, designer; four-eyes light). Rulings: C422, C424 (operator). v1.1: S35-P3 (the capacity readout's
limit). v1.2: the step-back research (GPT-6.2 Sol High, `$STACK_WORKDIR/fe-s35b/research/`) adopted — see "Step-back". Base:
`docs/specs/s34-merge-apc-main.md` v1.3–1.6 (the S34-P8 instrument `benchmark/bench/s34_carry_over.py` and its runner).

## Goal

C424 ships `cache_session_shrink: false` for `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V) as an interim step, certified
by the S34-P8 carry-over check: OLD = `main` (shrink ON) vs NEW = `main` + the one-line registry change (shrink OFF), outputs
identical, plus the capacity peak on this box recorded (no 64 GB gate). Today the instrument cannot run that arm pair: it
assumes shrink ON (its `max2` check requires shrink lines and a restore floor), it refuses two arms with equal fork gitlinks,
it refuses any runtime-slice difference, its runner hard-binds S34's OLD / NEW shas and writes into the S34 record directory,
and it measures no capacity. Solving it means the instrument certifies an arm pair that provably differs in exactly that one
registry field, on S34's exact fixtures, reads every shrink expectation from the arm's own recorded facts, and records the
shipped state's `mx.get_peak_memory` high-water mark with two retained sessions near the 256K cap.

## Scope

1. **One-field arm proof (git facts, before any router).** NEW's HEAD is a single-parent child of OLD's HEAD; the unfiltered
   tree diff OLD → NEW is exactly `main_models.yaml` (mode unchanged), and parsing both committed blobs, the only difference
   is V's `cache_session_shrink` `true` → `false` (every other key of every model equal). Both fork gitlinks equal on the two
   arms and each worktree's fork checkouts equal its gitlinks; both worktrees clean. Any other shape refuses (rc 10).
2. **Exact S34 fixtures.** Both arms run the committed `benchmark/results/m76/carry-over-s34/requests.json`, its sha256 pinned
   in the new record (no re-freeze); the runner refuses a different file or bytes.
3. **Slice rule.** `compare` admits a runtime-slice difference only on `cache_session_shrink`, only `on` (OLD) → `off` (NEW),
   in both phases, entry and exit; every other slice key present and equal. Anything else refuses (rc 2). The worker argv
   carries an explicit `--cache-session-shrink off` on NEW and `on` on OLD (an omitted flag refuses: the fork's CLI default
   would then come from `MLX_VLM_SESSION_SHRINK_ON_RETIRE`).
4. **`max2` by the arm's own fact.** Shrink ON (OLD): today's checks, plus each retire group has the same number of per-layer
   lines as S34's record for this model (identical omissions cannot compare equal). Shrink OFF (NEW): no `shrink-on-retire`
   line anywhere in the phase's complete worker-log windows; restore floor recorded as not applicable (an explicit marker,
   never a number, never compared across arms). Both arms: the continuation's turn 2 reuses its session — `cached_tokens`
   ≥ 99 % of turn 1's `prompt_tokens` (S34 recorded 7 548 of 7 549) — and the two arms' `cached_tokens` are equal per request;
   the tool-turn checks and repeat controls unchanged.
5. **Verdict.** Output identity of every fixture as today (per-field raw digests, completion tokens, finish reason, token ids
   when exposed; one-sided ids are a difference) + the within-arm repeat controls. The summary names the changed field and its
   two values.
6. **Capacity run (NEW only, after compare = 0, before the smoke)** on a fresh lean router at `MLX_VLM_CACHE_SESSION_MAX=2`,
   from its own frozen request file (`capacity.json`, written by a `freeze-capacity` subcommand, committed before the run):
   warm-up; session A turn 1 and session B turn 1, two distinct code prompts from the S34 corpus commit, each sized with V's
   pinned tokenizer and chat template to ≈ 255 000 input tokens (room for `max_tokens` and the continuation under the 262 144
   cap; recorded per prompt); a 10 s idle; A turn 2 then B turn 2 (each its history + a fixed assistant echo + a short user
   turn). Checks: served `prompt_tokens` of each turn 1 within 2 % of the frozen count (no truncation); A's and B's turn 2
   `cached_tokens` ≥ 99 % of their turn 1 prompt (both sessions survived the other's admission) and one worker PID throughout;
   no shrink line. Recorded: `timings.peak_memory` after the warm-up (baseline) and after each request, in GB as served; the
   reported number is the maximum, labelled "process high-water incl. model load". A failed check, an OOM, a lost session or
   missing telemetry records the attempt as `inconclusive` with its reason (never a number, never a veto on the identity
   verdict). What it cannot show (S35-P3): a transient below an earlier high-water.
7. **Runner.** A new launcher in the new record dir (`benchmark/results/m76/shrink-off-s35/run_shrink_off_s35.sh <old-wt>
   <new-wt>`), reusing the S34 runner's lean-router / APC-clearing / own-process teardown / exit-code conventions (shared code
   may move to a sourced helper; the S34 runner's behaviour and its tests stay as they are). Order: (1) proof → OLD max1,
   max2 → NEW max1, max2 → compare → capacity → `runserver.sh` smoke on NEW (as S34, APC off). Exit codes as S34 plus one for
   a capacity check failure that still wrote its `inconclusive` record (the identity verdict stands either way; the record
   says so).

## Settled constraints

- The tested variable is `cache_session_shrink` only; registry-only (not a sampling field: no client carriers change; the
  commit's `configgen` outputs are checked unchanged) — designer, C424.
- Capacity is recorded, never gated (C424); `mx.get_peak_memory`, never RSS (AGENTS).
- An arm runs as it ships; M50 provenance checks unchanged. The S34 record directory and its files are never written.

## Supported conditions

This box (128 GB), forks at `main`'s pins on both arms, V the only resident model, APC off, 140 W AC, quiet box; the HF cache
holds V's tokenizer.

## Interfaces (success / failure traced)

- Success: `freeze-capacity --out benchmark/results/m76/shrink-off-s35/capacity.json` → commit → runner `<main-wt>
  <shrink-off-wt>` → proof OK → four phases pass → compare rc 0 "CARRIES", changed field `cache_session_shrink on → off` →
  capacity pass, high-water recorded → smoke → rc 0.
- Failure: NEW also changes `kv_quant_scheme` → rc 10 before any router. NEW's worker logs a shrink line → `run` rc 2,
  runner rc 14. NEW's continuation turn 2 `cached_tokens` 12 → `run` rc 2. A capacity turn 1 served 180 000 tokens against a
  frozen 255 000 → capacity `inconclusive` recorded, runner exit = the capacity code, compare's verdict stands.

## Acceptance criteria

Every scope item's success and failure path has a hermetic test (fakes, no GPU); the S34 package passes unchanged; the new
tests live in their own package.

## Non-goals

APC, multi-chat, C424 (2)'s lazy shrink / incremental restore (PLAN M87 (1)), a memory threshold, the 64 GB box, an OLD-arm
capacity run (its resume transient is not observable, S35-P3).

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: replay S34's committed fixtures instead of re-freezing (a self-consistent new roster can still differ); the one-field
proof from git facts replaces a registry-entry hash + relaxed same-stack rule; the directional single-key slice rule replaces a
generic `--vary`; reuse ≥ 99 % instead of `> 0`; per-group layer-line count on OLD; capacity NEW-only, tokenizer-sized,
two-session reuse witnesses, `inconclusive` instead of a number on failure; the explicit worker flag (the fork's env default).
Declined: dropping the `runserver.sh` smoke — this is a daily-driver change and the smoke costs minutes.
