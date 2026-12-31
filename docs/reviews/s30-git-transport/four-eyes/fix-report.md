The two adopted findings are in, and every test that ran passed except 9, all failing for one environmental reason: a file in the `src/mlx-vlm` submodule is missing from this copy.

## The change
- `benchmark/bench/p426_harvest.py`, in `_is_transport` only:
  - **Finding 2 (scp-like):** a `git@<host>` counts as transport only when the `:` is followed by a path character `[A-Za-z0-9._~/-]` (new `_PATH` set).
  - **Finding 1 (URL userinfo):** the bare `://` test is replaced by a case-insensitive check that the text right before `git` ends with `ssh://`, `git+ssh://` or `ssh+git://` (new `_SSH_SCHEMES`).
  - The docstring is updated to match.
- Everything else is unchanged from the candidate: the operator check runs first, one predicate serves both paths, and the JSON escape boundary still checks backslash parity.

## Commands and results
- From `benchmark/`: `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line` on `bench/tests/test_b2_fix2.py`, `test_b2_s9_harvest.py`, `test_b2_frozen_s9_harvest.py`, `test_b2_frozen_add_scrub.py`, `test_p426_harvest.py`, plus the frozen tests copied to a scratch package `<copy>/_scratch_s30a/s30a_frozen/`.
  - **Result: 363 passed, 8 failed, 1 error.**
  - All 9 non-passes are the same `FileNotFoundError` for `src/mlx-vlm/dev/p369_phase2/pins.json`. The `src/mlx-vlm` submodule directory is empty in this copy. Those 9 are the 8 failures in `test_b2_fix2.py` and the error in `test_b2_s9_harvest.py::test_a_real_p426_leg_harvests_without_a_scrub_refusal`.
  - I did not run the baseline to compare. Because the file is missing whatever the code does, I expect these to fail the same way there.
  - The whole frozen test file and the other three listed test files passed.
- Throwaway check of `_occurrences(...)` on 22 inputs: **0 wrong**.
  - Transport: `git@github.com:exercism/cpp.git`, `git@host.io:~u/r`, `git@host.io:/srv/r.git`, `GIT@GitHub.com:x/y`, `ssh://…`, `git+ssh://…`, `ssh+git://…`, `SSH://GIT@…`, `Git+SSH://…`, and JSON-serialized text where the identity follows `\n` or `\t`.
  - Address: `https://git@gmail.com/x`, `http://git@corp.io/`, `ftp://git@host.io/`, `git@gmail.com: thanks`, `git@gmail.com:` at end of text, `git@gmail.com:"`, bare `git@gmail.com`, `foo.git@gmail.com:x`, `xgit@corp.io:x`, the raw-JSON `x\\ngit@corp.io:x`, and `deploy@corp.io:r.git`.
- The scratch directory and check script are deleted. I nearly put the scratch copy under `bench/tests/`, but the tool refused that command before it ran, so nothing was written there.

## Could not satisfy / notes
- I couldn't run the 9 tests above without the `src/mlx-vlm` submodule contents. `git submodule update --force` would provide them, but that writes into submodule state, which is outside this brief.
- The scheme check doesn't require a boundary before the scheme, so `xssh://git@h:` would also count as transport. This follows the spec's wording ("immediately preceded by `ssh://`…") literally. I did not tighten it because the brief limits me to the two findings.
- No contradiction between the frozen tests and the specification.

Nothing is committed.
