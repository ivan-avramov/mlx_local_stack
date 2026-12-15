"""Acceptance: 'the S34 package passes unchanged; the new tests live in their own package.' The S34 test package and the S34 record
directory are byte-identical to the baseline this suite was written against; the S34 package itself is run by the operator's
command (`pytest bench/tests/s34_carry_over`), not from inside this suite."""
import hashlib
import subprocess

import pytest

from bench.tests.s35_shrink_off import adapter as A

PATHS = ["benchmark/bench/tests/s34_carry_over", "benchmark/results/m76/carry-over-s34"]
# The one admitted change since the baseline (S36, C424 fixture fix): the S34 fixtures pin V's shrink ON instead of reading the
# live registry, which C424 turned OFF; C452 (S39): they also drop V's tq4_exact_verify_below block. Exact content hash:
# any further edit to the file fails as before.
ADMITTED = {"benchmark/bench/tests/s34_carry_over/support.py":
            "5654d3e2ffb8fee408928e73da0baf73c5fa3ae47653e03d7c2a1802c25a57b1"}


def _git(*args):
    return subprocess.run(["git", "-C", str(A.REPO), *args], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"})


def test_the_s34_tests_and_record_directory_equal_the_baseline():
    """[S34 untouched] no change (tracked or untracked) under the S34 test package or the S34 record directory against the baseline."""
    if _git("rev-parse", "--verify", f"{A.BASELINE_SHA}^{{commit}}").returncode != 0:
        pytest.skip(f"baseline {A.BASELINE_SHA} not present in this repository")
    d = _git("diff", "--name-status", A.BASELINE_SHA, "--", *PATHS)
    assert d.returncode == 0, d.stderr
    changed = [line.split("\t") for line in d.stdout.splitlines() if line.strip()]
    def admitted(c):
        if not (c[0] == "M" and c[1] in ADMITTED):
            return False
        same_mode = _git("ls-tree", A.BASELINE_SHA, "--", c[1]).stdout.split()[:1] == _git("ls-files", "-s", "--", c[1]).stdout.split()[:1]
        return same_mode and hashlib.sha256((A.REPO / c[1]).read_bytes()).hexdigest() == ADMITTED[c[1]]

    unexpected = [c for c in changed if not admitted(c)]
    assert not unexpected, f"S34 files differ from the baseline:\n{d.stdout}"
    u = _git("ls-files", "--others", "--exclude-standard", "--", *PATHS)
    assert u.stdout.strip() == "", f"untracked files under the S34 paths:\n{u.stdout}"


def test_the_new_tests_do_not_live_in_the_s34_package():
    """[own package] this suite is `bench/tests/s35_shrink_off`, a sibling of the S34 package."""
    assert A.HERE.name == "s35_shrink_off" and (A.HERE.parent / "s34_carry_over" / "__init__.py").exists()
