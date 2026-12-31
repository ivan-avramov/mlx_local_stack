# S32-P20 constraint 14 — change review round 3 of 3 (verify of candidate 2) + test-writer delivery 3

Members: GPT-5.6 Sol High (round-2 statuses; P13–P19), GLM 5.2 High (every round-2 item resolved; F1–F5, minor except F3).
Test-writer Claude Sonnet 5.5 delivery 3: accept (the 6 old tests superseded, `s32_part2` 560 / 560; `test_fix1.py` 58 tests with
failing cases on candidate 1); residuals R1–R3. Review budget for this amendment spent. Filter applied (operator, 2026-12-03:
practical quality, no diminishing returns): fix only what breaks or invalidates the real run; the rest are residuals.

| Finding | Raised by | Disposition |
|---|---|---|
| in-place refresh refused: `--part1-worktree` HEAD must equal part 1's commit | Sol P13 | **fix (narrow fix round 2)** — real-run blocker for the ruled in-place flow |
| `logs/` (server logs) makes real worktrees permanently dirty | Sol P14 (reproduced on X / V) | **fix** — allowlist `logs/` (output only, never executed) |
| A8 shipped base from X'^^ when no part-2 record exists | Sol P18 | **operational**: the part-2 freeze runs before part 1's A8 v8, so A8 takes the part-2 record's shipped commit |
| ignored files inside the fork submodules unchecked | Sol P17, GLM F3, TW R2 | residual — today only `mlx_vlm.egg-info/` (editable-install metadata); the fork code is the gitlink commit and untracked files surface as a modified submodule (refused) |
| an unlisted `.py` in site-packages unseen by the manifest | TW R1 | residual — in-place, the venvs are part 1's own directories, untouched since; part 1's record still checks versions + locks |
| A8 positives / rehearsal env compared at the v8, not before | Sol P16, GLM F1 | residual — a difference refuses at the v8 (wasted work, never data) |
| optional ops seams (test fakes) | Sol P15, GLM F4 | residual — production ops always carry them |
| nested schema not closed below some fields | Sol P19 | residual |
| leg-start refusal truncated to 600 chars | GLM F2 | residual (message only) |
| no leg-level check for part-1 A8 legs | GLM F5 | residual — the sequencer checks before every launch |
| stale `.pyc` | TW R3 / D5 | residual (as before) |
