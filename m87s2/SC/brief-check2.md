Second delivery, after the fix round. Your copy now holds `../S/candidate-2.diff`; what changed since the first candidate: `../S/fix1-witness.diff`, `../S/fix1-served.diff` (plain diffs) and the hook; the report: `../S/fix1-report.md`. Findings 1 to 5 were adopted; 6 was declined (not reproduced, and all copies of a key must now agree, so the credited way is that of an equal state).

Do this, and no more:
1. Re-check each fix with your test that failed on the first candidate, and by reading: does the decode-end copy really come before anything of the pool's touches the cache; is the replay's flaw carried to the restore; can a restore still pass on a state that differs from what its writing run held?
2. Look for defects the fix introduced: a good pool that now FAILs or faults (two writes of one key by different prefill chunks; a cancel before the route line; a turn whose retention failed; an uncached request), and a fault inside the new code that changes the request's own work (`canonical_prefill` is wrapped: its arguments, return value and exceptions must pass through).
3. Do not repeat the implementer's runs (93 passed, 1 skipped; 33 passed; 115 passed).

The rules, permissions and commands of your first brief hold. Report to `../SC/check-report-2.md` and end your answer with it: per finding holds or not, with the test; new findings with file, line, scenario, severity; tests added, amended or withdrawn; what you could not check; a verdict.
