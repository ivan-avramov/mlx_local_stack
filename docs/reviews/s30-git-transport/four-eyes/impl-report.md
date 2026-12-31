I've implemented S30-P3: git transport identities like `git@github.com:exercism/cpp.git` no longer make a file refuse as `email` and no longer enter the review list. Personal addresses and operator addresses behave as before. Criteria 1–6 hold in my checks. The listed suites fail exactly as on the baseline, and nothing was committed.

## File changed
- `benchmark/bench/p426_harvest.py`: added `_occurrences`, `_is_transport` and `_escape_ends_at`. `_emails` now wraps `_occurrences` and returns the same list as before. `Gate.check` / `_scan` now record, for each address, whether any of its occurrences is not a transport identity.
  - The operator check runs first on every occurrence, so `git@<operator domain>` still refuses as `OPERATOR_KIND` in both `main` and `evidence`.
  - An address whose every occurrence is a transport identity skips both the `main` refusal and the review list.
  - One predicate (`_is_transport`) decides both paths. Nothing else changed: credential scans, the scrub, `pii_marker`, the reserved-name list, messages and the review-list format.

## Commands and results (run from `benchmark/`)
1. **The five named suites:** `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider bench/tests/test_b2_fix2.py bench/tests/test_b2_s9_harvest.py bench/tests/test_b2_frozen_s9_harvest.py bench/tests/test_b2_frozen_add_scrub.py bench/tests/test_p426_harvest.py`
   - Before: 8 failed, 221 passed, 1 error.
   - After: the same 8 failed / 221 passed / 1 error, same test ids.
   - All 9 failures are a `FileNotFoundError` on `src/mlx-vlm/dev/p369_phase2/pins.json`. The `src/mlx-vlm` submodule isn't checked out in this copy.
2. **Criterion 6 (every test importing `p426_harvest`, directly or through the three support modules, plus all `test_p475_*`, 88 files):** run with `--continue-on-collection-errors`, because `test_t3_wave1.py` fails at collection on the same missing submodule (`registry_states.py`).
   - After: 437 failed, 1860 passed, 15 skipped, 27 errors.
   - Baseline (`git show HEAD:` version temporarily swapped in, then my version restored): identical counts.
   - Diffing the sorted FAILED/ERROR ids of the two runs gives nothing: the sets are identical.
   - I confirmed the submodule cause only for the failures I opened (the named suites and `test_t3_wave1.py`). The runs used `--tb=no`, so I didn't check the reason for every one of the 464.
3. **Throwaway checks for criteria 1–5 (64 cases):** run on both the `Gate` and the whole harvest (`T9.World(...).harvest(emails=(OPERATOR,))`, `VALID` vs quarantined, address not echoed). Criterion 4 used `op.erator@opcorp.io` in both `main` and `evidence`.
   - With the change: 64 passed.
   - Run against the baseline `Gate`: 27 failed. These were every transport case on both paths, plus criterion 3 (the evidence review list). All personal and operator cases passed, which confirms those are unchanged.
   - The scratch files sat in an untracked directory inside the copy (writing outside the copy was blocked) and are deleted. `git status` shows only `p426_harvest.py` modified.

## Choices the specification left open
- **Escaped backslashes:** a JSON escape counts as a boundary only when its backslash is not itself escaped. So in raw JSON, `a\\ngit@corp.io:x` (a literal backslash followed by `ngit`) stays an address and refuses.
- **Same address in two forms:** if an address appears once as a transport identity and once plainly in the same file, the plain occurrence still refuses or is listed.
- **Escapes outside JSON:** the escape boundary is applied to all text, not just JSON files, as the Definition is worded.

## Not done
- Criterion 7 (the real 2026-11-25 `positives.json`) is your acceptance step; I didn't run it.
- `s30a_frozen/` didn't exist and is outside my scope, so I didn't run it.
- I couldn't check the submodule state (`git submodule status` needed approval).
