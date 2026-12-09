# S35-P2 — the carry-over instrument for a registry-only arm (shrink OFF for V) + a capacity phase

Version 1.1 (2026-12-09, designer; four-eyes light; v1.1: S35-P3, the capacity readout's limit). Rulings: C422, C424 (operator). Base: `docs/specs/s34-merge-apc-main.md`
v1.3–1.6 (the S34-P8 instrument, `benchmark/bench/s34_carry_over.py` + `benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh`).

## Goal

C424 ships `cache_session_shrink: false` for `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V) as an interim step, certified
by the S34-P8 carry-over check: OLD = `main` (shrink ON) vs NEW = `main` + the one-line registry change (shrink OFF), outputs
identical, plus the capacity peak on this box recorded (no 64 GB gate). Today the instrument cannot run that arm pair: it
assumes shrink ON (its `max2` check requires shrink lines and a restore floor), it refuses two arms with equal fork gitlinks,
it refuses any runtime-slice difference, its runner hard-binds S34's OLD / NEW shas and writes into the S34 record directory,
and it measures no capacity. Solving it means the instrument certifies an arm pair that differs in exactly one registered
runtime field, reads every shrink expectation from the arm's own recorded facts, and records each arm's
`mx.get_peak_memory` high-water mark with two retained sessions near the 256K cap.

## Scope

1. **Registry-aware `max2`.** The arm's shrink state is the recorded fact the entry checks already verify (registry
   `cache_session_shrink` = worker `--cache-session-shrink`, `runtime_slice.cache_session_shrink`). Shrink ON: today's checks,
   unchanged. Shrink OFF: the phase's worker log holds NO shrink-on-retire line for any session; the continuation's turn 2 has
   `cached_tokens > 0` (session reuse); the tool-turn checks are unchanged; the restore floor is recorded as not applicable
   (an explicit marker, never a number).
2. **`compare` with one pre-registered varied field.** `compare … --vary <runtime-slice key>` (repeatable; none = today's
   behaviour). Refuses: a slice difference on a key not declared; a declared key whose values are EQUAL on the two arms (the
   declaration is checked against the facts); a declared key outside `RUNTIME_SLICE_KEYS`. The restore floors are compared only
   when both arms are shrink ON; otherwise each arm's floor state is reported and the floor plays no part in the verdict.
   Output identity of every fixture and the repeat controls decide the verdict as today. The summary names the varied keys
   with both values.
3. **Same-stack refusal by facts.** Two arm files are refused as one stack when their heads are equal, or when their fork
   gitlinks AND their registry entry for the model are equal (nothing varied). Equal gitlinks with a differing registry entry
   are a valid pair. The arm file records the sha256 of the model's registry entry (canonical JSON of the parsed entry).
4. **Capacity phase `cap2`** (router `MLX_VLM_CACHE_SESSION_MAX=2`), added by `freeze --capacity`: warm-up; session C1 turn 1
   (a long code prompt from the corpus, ≈ 700 000 characters, its own seed); session C2 turn 1 (another seed, same length);
   a 10 s idle; C1 turn 2 (C1's history + a fixed assistant echo + a short user turn); C2 turn 2 (same shape). `max_tokens`,
   temperature, seed as the other fixtures. Role `cap` (no repeat control: cost). Per request the row already records
   `timings.peak_memory` (the worker's `mx.get_peak_memory`, a process high-water mark; fresh worker per phase); the phase
   additionally records `capacity`: per request id `{prompt_tokens, cached_tokens, peak_memory_gb}`, the phase maximum, and
   the shrink lines attributed per session, and per request the high-water delta (its `peak_memory` minus the previous
   request's). Checks: each turn 1 prefilled ≥ 150 000 prompt tokens and the turn 2's `cached_tokens > 0` (else refused:
   not a two-sessions-near-the-cap measurement); the shrink expectations of (1) apply. `cap2` fixtures take part in output
   identity like every fixture. `compare` reports both arms' `cap2` maxima and the per-request series side by side,
   descriptive (no threshold, C424).
   **What it can show (S35-P3):** the worker's only memory readout is the monotone process high-water mark (no per-request
   reset, no active-memory endpoint; the stack is measured as it ships). The recorded capacity number is the SHIPPED state's
   (shrink OFF) high-water with two retained near-cap sessions. A resume transient (shrink ON's re-floor copy) shows only if
   it sets a new high-water; a resume delta of 0 is reported as "not shown (≤ the earlier high-water)", never as "no
   spike". Measuring that transient itself needs a per-request peak reset or a sampled active-memory readout — a fork change,
   in PLAN M87 (1)'s capacity measurement (C423), not here.
5. **Runner generalised.** `run_carry_over_s34.sh <old-worktree> <new-worktree> <record-dir> [--vary <key>]…`: the record dir
   is a directory under `benchmark/results/` holding a committed, unmodified `requests.json`; arm files, `compare.txt` and the
   smoke go there. Arm identity from facts: both worktrees clean, HEADs differ, NEW descends from OLD (`merge-base
   --is-ancestor`), fork pins = checkouts in each (recorded by the instrument as today). S34's sha constants and its
   merge-parent checks are removed (S34's record stands at `032048a7c`). The phases run are those the requests file holds,
   in its order (`max1`, `max2`, then `cap2` when present). `--vary` passes through to `compare`. Everything else (lean
   routers, APC clearing, own-process teardown, exit codes, smoke) unchanged.
6. **Freeze reproducibility.** With the same prompts file and corpus commit, `freeze` (with or without `--capacity`) writes
   `max1` / `max2` requests whose `request_sha256` and bodies equal S34's committed `requests.json`; the S34 file still loads
   and runs (no `cap2`).

## Settled constraints

- The tested variable is `cache_session_shrink` only (registry-only change; not a sampling field, so no client carriers) —
  designer, C424.
- Capacity is recorded, never gated (C424); `mx.get_peak_memory`, never RSS (AGENTS).
- An arm runs as it ships (a stack commit in its own worktree); M50 provenance checks unchanged.
- The S34 record directory and its files are never written.

## Supported conditions

This box (128 GB), forks at `main`'s pins on both arms, V the only resident model, APC off, 140 W AC. Corpus: the S34 freeze
inputs (`benchmark/results/m76/carry-over/prompts.json`, the corpus commit recorded in S34's `requests.json`).

## Interfaces (success / failure traced)

- Success: `freeze --capacity --out benchmark/results/m76/shrink-off-s35/requests.json` → commit → runner
  `<main-wt> <shrink-off-wt> benchmark/results/m76/shrink-off-s35 --vary cache_session_shrink` → OLD max1, max2, cap2 pass;
  NEW max1, max2 (no shrink lines, reuse), cap2 pass → `compare --vary cache_session_shrink` rc 0 "CARRIES", capacity block
  for both arms → smoke → rc 0.
- Failure: NEW worker logs a shrink line under shrink OFF → `run` rc 2 (exit check), runner rc 14, compare not run.
  A slice difference on `tq4_attention` with only `--vary cache_session_shrink` → compare rc 2. `--vary cache_session_shrink`
  with both arms ON → compare rc 2. A `cap2` turn 1 with 90 000 prompt tokens → `run` rc 2.

## Acceptance criteria

- Every scope item's success and failure path has a hermetic test (fakes, no GPU); the existing package passes, with the
  tests that pin S34's runner bindings amended to the generalised interface (only the test-writer amends them).
- `freeze` reproducibility (6) shown on the committed S34 inputs (corpus from a local mlx-vlm checkout at the recorded commit;
  skipped with its reason when that commit is absent).

## Non-goals

APC, multi-chat, the lazy shrink / incremental restore of C424 (2) (PLAN M87 (1)), a memory threshold, the 64 GB box.

## Open questions

None for Go (C422 / C424 decide the arm pair; the capacity phase's ≥ 150 000-token floor and ≈ 700 000-character prompts are the
designer's, from S34's measured 3.2–4.1 characters per token).
