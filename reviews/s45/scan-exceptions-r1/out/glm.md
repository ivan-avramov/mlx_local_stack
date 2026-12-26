## Cold read, round 1 of 3

### 1. Can the change let through anything other than those three commits with exactly the recorded findings?

No. The exception mechanism is tight. In `_scan` (`benchmark/bench/local_gate.py:1310-1324`), an exception applies only when the commit SHA is in the table **and** the SHA-256 of the JSON-encoded **whole findings list** (PII + naming + message) equals the recorded fingerprint. Any divergence drops through to `out += findings`.

- **Different remote:** the stack branch is gated by `remote == "origin"` (`local_gate.py:1596`). The fork branch is gated the same way (`local_gate.py:1594`). `exceptions` stays `None` otherwise (`local_gate.py:1592`).
- **Changed scanner / extra findings / a PII or credential finding in the same commit:** all change the findings list, so the hash mismatches and the commit is reported with every finding. PII findings are part of the list (`local_gate.py:1316`), so a credential finding can never be hidden by a naming-only fingerprint. The recorded-fact test `test_the_stacks_own_exceptions_are_exactly_the_approved_commits_and_match_todays_scan` additionally asserts `all(" naming: " in f for f in findings)` (`test_c470_fork_scan.py:207`), so a PII finding appearing today fails two ways.
- **Canonical origin only:** stack uses `identity(remote_url) == "stack"` (`local_gate.py:1596`), which matches only `ivan-avramov/mlx_local_stack` on `github.com` (`local_gate.py:42, 168-171`). Fork uses `remote_url in MLX_VLM_ORIGIN_URLS` (`local_gate.py:44-49, 1594`).
- **Evidence branch:** for `refs/heads/evidence` on the stack, `naming=False` (`local_gate.py:1598`), so the findings list is PII-only. The stored fingerprint was computed with naming findings, so the hash cannot match — the exception is inert on evidence, and PII findings are still reported. Correct.

### 2. Does it change the outcome for any other repository or commit?

No. `mlx-serve` has no exception branch (falls through to `exceptions = None`). `mlx-vlm`'s path is unchanged in behaviour — two new entries are added to the existing `MLX_VLM_FORK_SCAN_EXCEPTIONS` table (`local_gate.py:126-127`). The stack gets a new, separate `STACK_SCAN_EXCEPTIONS` table (`local_gate.py:129-130`) scoped to its own canonical origin. No other commit or repo is affected.

### 3. Do the tests assert this, and would they fail if the condition were loosened?

Yes, and yes for the documented conditions.

- `test_the_stacks_own_exceptions_are_exactly_the_approved_commits_and_match_todays_scan` (`test_c470_fork_scan.py:203-209`) asserts the table is exactly `APPROVED_STACK_COMMITS` and that fingerprints match today's real scan (I verified: the stack commit `25d8a52e` is present in the checkout and its single naming finding `MED = importlib.import_module(...)` hashes to the recorded `a59fba27…`).
- `test_a_stack_exception_applies_to_the_stacks_canonical_origin_only` (`test_c470_fork_scan.py:217-227`) covers five cases: canonical origin passes; `remote="other"`, a non-GitHub URL, `url=None`, and `repo="mlx-vlm"` all fail. Removing the `identity(remote_url) == "stack"` check would make the non-GitHub-URL case pass → test fails. Removing `remote == "origin"` would make the `remote="other"` case pass → test fails.
- The fork side retains `test_a_new_finding_in_an_excepted_commit_still_blocks_with_the_whole_list` and `test_the_fingerprint_must_match_in_order_and_under_the_commit_sha` (`test_c470_fork_scan.py:128-151`), which bind the same mechanism the stack reuses.

Minor gap (not a defect): no `repo="mlx-serve"` case is parametrized for the stack exception, so removing the `repo == "stack"` clause from the `elif` is not directly caught — but the `elif` is only reached after the `mlx-vlm` branch, and `mlx-serve` would still need `identity(url) == "stack"`, which the code handles correctly.

### 4. Is the lanes file change consistent with the source change?

Yes. Verified:
- `bench/local_gate.py` blob SHA in `stack_gate_lanes.json:4611` is `c517f1c22d5139338358dba61e5eede457e97f29`, which matches `git rev-parse HEAD:benchmark/bench/local_gate.py`.
- `shared.sha256` (`stack_gate_lanes.json:4539`) is `77c1babe…`; I recomputed `hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()` over the recorded `shared.files` table and it matches exactly.
- All `shared.files` blob SHAs match the current tree (zero mismatches across the full table).
- `refreshed_at` is `2026-12-26`, matching the commit date.

### Defects

None of substance. The change is minimal, fail-closed outside the three named commits, bound to the exact findings list by SHA-256, scoped to the canonical origin, and consistent across the source, the table, the tests and the lanes fingerprint.

VERDICT: merge
