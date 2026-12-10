# S35-P2 shrink-OFF carry-over record

C424 interim step: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V) ships `cache_session_shrink: false`. OLD = `main`
(shrink ON); NEW = its single-parent child whose only change is that one registry field. Spec:
`docs/specs/s35-shrink-off-carry-over.md` v1.2. Instrument: `benchmark/bench/s34_carry_over.py` (`--profile shrink-off-s35`
and the `prove-arms`, `freeze-capacity`, `capacity` subcommands; S34's own invocations are unchanged).

## Files

- `run_shrink_off_s35.sh` — the launcher: `run_shrink_off_s35.sh <old-worktree> <new-worktree>`.
- `capacity.json` — the frozen capacity requests (warm-up; sessions A and B, each a code prompt from S34's corpus commit
  sized with V's tokenizer and chat template to about 255 000 input tokens; their turn 2). Written once by `freeze-capacity`,
  committed before the run.
- `proof.json` — the one-field arm proof from git facts (`main`'s sha = OLD's head, parent, tree diff, parsed registry
  diff, fork gitlinks).
- `old.json`, `new.json` — per arm and phase (`max1`, `max2`), as S34's records, plus the profile, the pinned requests sha256,
  the arm's shrink state and (OLD max2) the S34 per-group line-count reference. NEW's max2 records the not-applicable
  restore-floor marker.
- `compare.txt` — `compare` output; its summary names the changed field (`cache_session_shrink on → off`).
- `capacity-result.json` — NEW only: `pass` with `high_water_gb` (the maximum `timings.peak_memory` over the warm-up and
  every request, labelled "process high-water incl. model load"), or `inconclusive` with its reasons and no number.
- `smoke.json` — NEW-only `runserver.sh` daily-path smoke.
- The fixtures are S34's: `../carry-over-s34/requests.json` (sha256 pinned in the runner), read only. The S34 record
  directory is never written. Logs and the private raw answers stay in `$STACK_WORKDIR/m76/shrink-off-s35/run-<utc>-<pid>/`.

## Procedure

1. Freeze the capacity requests (once): `.venv-bench/bin/python benchmark/bench/s34_carry_over.py freeze-capacity
   --corpus-root <a checkout holding S34's corpus commit, e.g. an arm's src/mlx-vlm> --out
   benchmark/results/m76/shrink-off-s35/capacity.json`; commit it (with this runner) on `main`.
2. Prepare NEW: a worktree of a commit whose only parent is OLD (`main`) and whose only change is V's
   `cache_session_shrink: true` → `false` in `main_models.yaml`; forks checked out at the gitlinks in both worktrees.
2b. Before the run (designer, recorded in the run log): regenerate the client configs (`configgen`) from OLD's and NEW's
   registries and show the outputs byte-identical (S35-P12, P10); `git -C <wt>/src/mlx-vlm status --porcelain
   --untracked-files=all` and the same for `src/mlx-serve` empty in both worktrees (S35-P13, GLM D1).
3. Run (detached, quiet box, 140 W AC): `benchmark/results/m76/shrink-off-s35/run_shrink_off_s35.sh <main-worktree>
   <shrink-off-worktree>`. Order: proof → OLD max1, max2 → NEW max1, max2 → compare → capacity → smoke.
4. A rerun needs the record files of the failed attempt moved away first (the runner never overwrites them).

## Exit codes

Runner: `compare`'s status when nonzero (3 differences, 2 refusal); 0 only when compare is 0, capacity passed and the smoke
passed; 10 refused before any router (main unresolved, proof incl. OLD != `main`, inputs, a record file present, the two
arms' `.env` not both absent / byte-identical), 11 port busy, 12 router never bound, 13 transport (run), 14 arm check
refused (run / capacity entry), 15 own processes did not stop, 16 smoke failed, 17 smoke teardown failed, 18 capacity
inconclusive (record written; the identity verdict stands; the smoke ran and passed). `capacity`: 0 pass, 4 inconclusive
(record written: any failure once the warm-up is sent, incl. an OOM on load or an interrupted response), 2 refused before
the warm-up (incl. a `capacity.json` whose turn-1 counts lie outside [250 000, 255 000] or whose tokenizer is not V's
registry `hf_path`) or by the entry arm check. `prove-arms` (needs `--main-sha`, which the runner resolves once) and
`freeze-capacity`: 0 written, 2 refused.

## Result (2026-12-10, attempt 2; S35-P16)

CARRIES: 36 / 36 output-identical, `cache_session_shrink on → off` the only change. Capacity PASS: process high-water 32.22 GB (two retained ≈ 255K sessions, shrink OFF, incl. model load). Smoke FAILED for an unrelated reason reproduced on OLD: the OWUI image's API change breaks `openwebui-init` (S35-P20); the smoke's `IndexError` is a residual of the instrument. Attempt 1 refused falsely on the startup banner (S35-P15); its records are kept in scratch, not here.
