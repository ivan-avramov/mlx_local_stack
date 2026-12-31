## Report: S30-P3 second delivery

**Verdict: merge.** I found nothing that needs a fix.

### Runs
Both runs used `s30a_frozen` plus the same 73 suite files, `--tb=line --continue-on-collection-errors`. The four excluded files did not run, and no docker or container was started.

| | passed | failed | skipped | time |
|---|---|---|---|---|
| Baseline | 2223 | 57 | 2 | 882 s |
| Candidate | 2279 | 1 | 2 | 985 s |

The totals are 2282 in both runs, so the same tests ran. This is count-level evidence; I did not diff the full test-id lists, only the failure ids.

- **Baseline failures:** 56 are my `[FIX]` tests and 1 is `test_b2_s9_harvest.py::test_a_real_p426_leg_harvests_without_a_scrub_refusal`.
- **Candidate failure:** only that one test.
- **Same failure either way:** the `HarvestError` reads `leg:receipt.json: PII: dash-flattened absolute home path with a username`. It looks like the box's own username in pytest's temp path (the test runs under `pytest-of-<box user>/`) tripping the PII scan. It is unrelated to the email gate and fails identically with and without the candidate.
- **The id sets are not identical:** the candidate's set is the baseline's minus the 56 `[FIX]` tests. Every existing-suite failure is the same single one.

### My tests (142)
| Class | Count | Baseline | Candidate |
|---|---|---|---|
| `[FIX]` | 56 | all fail | all pass |
| `[INV]` | 86 | all pass | all pass |

### Review of `p426_harvest.py` against the spec
No findings.
- **Operator check:** it still runs first for every occurrence. I confirmed `GIT@OPCORP.IO:r`, `git@opcorp.io` and `ssh://git@a.opcorp.io/r` still give `operator_email`.
- **Personal addresses:** these still refuse. The checks that refuse are `x@y.io git@y.io:r`, `git@gmail.com` bare, `a\\ngit@corp.io:x` (an escaped backslash followed by a literal `n`) and `\u00zzgit@corp.io:x` (a malformed `\u` escape).
- **Mixed files:** a transport identity and a bare `git@github.com` in the same file still refuse, because classification is per address and any non-transport occurrence wins.
- **Performance:** a 2 MB run of backslashes plus a 100,000-repeat file ran in 0.24 s together.
- **Dead code:** `_emails` is now unused outside the module (a grep found no other caller). It is harmless.

### Deviations and residual risks
- **R1, spec-conformant:** a prose personal address followed by a colon (`mail git@gmail.com: thanks`) is classed as a transport identity and passes `main`. A URL such as `https://git@gmail.com/x` also passes. The spec's definition implies both. This is the one way an address with local part exactly `git` could reach `main`. I recommend accepting it, but the operator should know about it.
- **R2, spec-conformant:** `C:\ngit@corp.io:x` (a Windows-path-like string) passes, because the escape-boundary rule applies to all text, not just JSON.
- **Untested gaps:** the `git@host:` and `https://git@host` shapes in R1 have no frozen test. I did not run criterion 7, the real `positives.json`, which is the designer's check.
