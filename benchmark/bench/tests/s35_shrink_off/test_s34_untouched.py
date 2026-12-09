"""Acceptance: 'the S34 package passes unchanged; the new tests live in their own package.' The S34 test package and the S34 record
directory are byte-identical to the baseline this suite was written against; the S34 package itself is run by the operator's
command (`pytest bench/tests/s34_carry_over`), not from inside this suite."""
import subprocess

import pytest

from bench.tests.s35_shrink_off import adapter as A

PATHS = ["benchmark/bench/tests/s34_carry_over", "benchmark/results/m76/carry-over-s34"]


def _git(*args):
    return subprocess.run(["git", "-C", str(A.REPO), *args], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"})


def test_the_s34_tests_and_record_directory_equal_the_baseline():
    """[S34 untouched] no change (tracked or untracked) under the S34 test package or the S34 record directory against the baseline."""
    if _git("rev-parse", "--verify", f"{A.BASELINE_SHA}^{{commit}}").returncode != 0:
        pytest.skip(f"baseline {A.BASELINE_SHA} not present in this repository")
    d = _git("diff", "--name-status", A.BASELINE_SHA, "--", *PATHS)
    assert d.returncode == 0 and d.stdout.strip() == "", f"S34 files differ from the baseline:\n{d.stdout}{d.stderr}"
    u = _git("ls-files", "--others", "--exclude-standard", "--", *PATHS)
    assert u.stdout.strip() == "", f"untracked files under the S34 paths:\n{u.stdout}"


def test_the_new_tests_do_not_live_in_the_s34_package():
    """[own package] this suite is `bench/tests/s35_shrink_off`, a sibling of the S34 package."""
    assert A.HERE.name == "s35_shrink_off" and (A.HERE.parent / "s34_carry_over" / "__init__.py").exists()
