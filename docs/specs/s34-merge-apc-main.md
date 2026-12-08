# S34-P8 — one `main`: V (C412) and the APC integration line merged, V carried over to the new forks, pushed

v1.0 (designer, 2026-12-07; operator: "proceed as you recommend" on S34-P6 call A — (c) spec the merge, then (a)). Four-eyes
strict (the served stack and two qualified lines).

## Goal

`origin/main` (`7a153a991`) and local `main` (`8caecb90e` + docs) diverged at `f51ac1dc7`: origin carries 11 commits of the APC
integration (`docs/specs/apc-stack-main-integration.md`: forks mlx-vlm `2e374e05` → `d6ed7843`, mlx-serve `0555b2fe` → `1c3a69f5`,
`runserver.sh`, its parallel stack gate `bench/stack_suite.py`); local carries 70 commits (M76 stage 4, V shipped with
`tq4_attention: m72_v1` on the old forks, C412). Solving it means: one `main` holding both, whose served configuration —
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` as V on the new forks, APC off on the shared / daily and benchmark profiles — is
shown to behave as the certified V, gated and pushed; every sha a record cites stays reachable.

## Settled constraints

- (designer) A merge commit of `origin/main` into local `main`, never a rebase or force push: records cite local shas (receipt
  merges, data commits, arm bases). `git merge-tree` on `main` / `origin/main`: no textual conflict.
- (designer) The registry and clients are local `main`'s (V, C412); fork pins and `runserver.sh` are origin's. APC stays off on
  the shared / daily and ordinary benchmark profiles (origin's contract), verified on the live router and worker.
- (C393 precedent, designer) The V carry-over check, pre-registered here before any data: `benchmark/spikes/m77_served_greedy.py`
  over `benchmark/results/m76/carry-over/prompts.json` (A1 math, A5 long context at 30 000 / 120 000 / 500 000 characters, A7 a
  tg1 first turn; `--prompts 1 --max-tokens 1024`), seeded greedy, the shipped state (MTP ON), on two arms run as they ship, each a
  stack commit in its own worktree with a lean router (`MLX_VLM_CACHE_SESSION_MAX=1`): OLD = `8caecb90e` (forks `2e374e05` /
  `0555b2fe`), NEW = the merge commit (forks `d6ed7843` / `1c3a69f5`); quiet box, 140 W AC, order OLD → NEW. Token-identical on
  every prompt (and the repeat controls identical) → V's M76 stage 4 certification carries to the new forks (registry note
  `CERTIFIED M76 stage 4 2026-12-07; carried to forks d6ed7843 / 1c3a69f5 by S34-P8`). Any difference → stop: the differing
  prompts' axes go to the operator with the first-difference positions (rerun on the new stack, or hold the merge); nothing is
  pushed.
- (designer) One parallel gate: origin's `bench/stack_suite.py` stays; S33-P6's candidate (`fe-s33c`) is retired unless origin's
  misses an S33-P6 acceptance item (identical pass / fail / skip node-id sets over 1 serial + 3 parallel runs, ≤ 45 min, every
  surfaced flake root-caused) — a missing item becomes a follow-up on origin's gate, not a second gate.
- (AGENTS) Fork changes, if any are needed, are committed and pushed in the fork before the gitlink moves (push with the
  operator's word: given for this item, "go for push as well for the forks").

## Steps

1. Merge in a temporary worktree branch `s34/merge-apc` (from local `main`); run the suites the merge touches (origin's new and
   changed tests, the registry-fact tests, closure / identity tests, `test_local_gate*`); a failure is judged as a merge
   conflict (fixed on the branch, test-first) or a pre-existing defect (its own call).
2. Carry-over check (GPU, ≈ 1 h incl. loads), only after step 1 is green.
3. Fast-forward local `main` to the merge (plus the registry note), serial gate (`launch_detached.sh`), push `main` (a
   fast-forward of `origin/main`) + `evidence`.

## Acceptance criteria

1. The merge commit's parents are local `main` and `origin/main` `7a153a991`; its tree = `git merge-tree` result + only the
   step-1 fixes and the registry note.
2. Live check on NEW: router / worker cmdline name the merged worktree, `--model` / `--draft-kind` as the registry, APC off, KV
   TQ4 with `tq4_attention` `m72_v1`.
3. The carry-over record (`benchmark/results/m76/carry-over-s34/`) holds both arms' outputs, the comparison and the pins; the
   rule above applied as written.
4. Gate PASS on the pushed sha.

## Non-goals

APC on for any profile; W1–W4; the S33-P17 scrub fix (separate).
