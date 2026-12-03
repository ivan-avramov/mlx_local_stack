# S32-P20 constraint 14 — change review round 2 of 3 (verify of candidate 1) + test-writer delivery 2

Members: GPT-5.6 Sol High (P1–P17 incl. round-1 statuses), GLM 5.2 High (round-1 statuses all resolved; F1–F6). Test-writer Claude
Sonnet 5.5 delivery 2 (97 / 97 frozen tests after interface alignment; D1–D5). Raw outputs in `$STACK_WORKDIR/fe-s32e/`.

**Designer's real-data check (not raised by any member):** `p426_plan.env_manifest` of two real worktrees built from the same
`uv.lock` (`m76-st4-x`, `m76-g3-x`) differs on 24 / 58 / 19 distributions (`.venv` / `.venv-bench` / `src/mlx-vlm/.venv`): RECORD
hashes console scripts whose shebang embeds the venv path. The candidate would refuse every real refreshed family — **blocker,
adopted** (location-independent manifest; acceptance = those two real venvs compare equal).

| Finding | Raised by | Disposition |
|---|---|---|
| one-sided plan constants never refuse | Sol P11, GLM F1, TW D2 | **adopted** |
| env manifest checked only at freeze; positives use the non-`--ignored` check; skip-worktree / assume-unchanged hide edits | Sol P12, TW D4, TW D1 | **adopted**: recompute + clean check before every execution; flagged index bits refuse |
| rehearsal records unbound to refreshed heads | Sol P13 | **adopted** |
| A8's shipped base derived from X'^^ | Sol P14, GLM F6 | **adopted**: equals the recorded shipped commit, ancestor of `main` |
| proof schema not closed; differences truncated at 12; part-1 gitlinks unnamed | Sol P15, P16, GLM F5 | **adopted** |
| plan extraction under the host interpreter | GLM F3 | **adopted**: the arm's `.venv-bench` interpreter, recorded |
| interpreter version from `pyvenv.cfg` | GLM F2 | **adopted** (folded into the manifest fix) |
| allowlist rejects ignored leg rows / other depths | GLM F4 | **adopted** |
| part 2's tg1 binds no probe / plugin / carrier / draw | TW D3 | **adopted** (against part 1's tg1 v8) |
| plan normalization maps arm strings everywhere | Sol P10 | **adopted**: identity-designated fields only |
| A8 still accepts part 1's own X / V commits | Sol P7 | **declined**: those commits' `run_tg2_chain.py` refuses (x, v) at leg start — no data can come from them |
| old manifests need old worktrees coexisting | Sol P8 | **adapted** (runbook): part 1's worktrees are moved aside, never deleted, venvs intact, and passed as `--part1-worktree` |
| plan re-derived from commit code, not sealed records' plan data | Sol P9 | **declined**: each commit's own code over its committed inputs IS the plan that run uses; the sealed rows' actual items / seeds / budgets are compared per row by C409's deviation analysis |
| an untracked unchecked-hash `.pyc` under `__pycache__/` | TW D5 | **residual** (adversarial; Python validates ordinary `.pyc` against its source) |
| no AC11 tests in the candidate | Sol P17 | **moot** (the test-writer's suite) |
| 6 old `s32_part2` part-2 freeze success-path tests fail | TW §2 | **superseded** by the test-writer (re-founded on `RefreshWorld`) |
