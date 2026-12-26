Second delivery: the fixed candidate. Your copy (cwd) now stands at the specification v0.3 (`docs/specs/s45-m87-s2-measure.md`) with the fixed candidate applied by the designer (`../I/candidate-2.diff`; the first one is `../I/candidate-1.diff`).

Read `../I/brief-fix1.md` (the adopted findings F1-F16, with the declined ones), `../I/brief-fix1b.md` (F17) and `../I/fix1-report.md`. After that report the designer changed one thing by hand, F18: the start after a CANCEL is the prompt end of the cancelled request up to its re-tokenised tail (`option()`, kind `prompt_end`: the common prefix, when it reaches within TOL of the source's length); a served trial of APC started at 3,080 of a 3,081-token source where the schedule said "before user 1".

Do:
1. Re-check each fix against its finding: by one of your tests that failed before and passes now, by a new one, or by inspection, said so.
2. Look for defects the fixes introduced, above all ways to a wrong verdict: a good APC that FAILs or VOIDs, a bad one that PASSes. Real records to try the code on, read-only: `../runs/smoke/legacy-ornith.json`, `legacy-v.json`, `apcA-ornith.json` (APC slice A, media still bypassed), `swaphist-old-*.json`; they were made with the first candidate and its schedules, so take their shapes and values, not their shas. The new schedules with the real tokenizers are `../runs/p1/ornith.json` and `v.json`.
3. Your test `test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes` fails now because its fixture leaves the root out of the `/v1/completions` row, whose pool facts F10 checks. The designer agrees with the implementer: amend it. `test_INVAR_resume_refuses_a_record_whose_registry_sha_differs` is retired with `resume`: remove it. Report both.
4. Put new tests into `../IC/tests/test_m87_s2_check.py`. The candidate's own tests were run by the designer on these bytes: 52 passed; do not repeat them for their own sake.

Start each command with the program itself (no leading `cd`, no `git -C`). Command: `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 ../IC/tests/test_m87_s2_check.py`. The rules at the end of your first brief hold.

Append "Second delivery" to `../IC/check-report.md` and end your answer with it: per finding resolved or not, and how you know; new findings with file, line, scenario and severity; tests added, amended, removed; a verdict.
