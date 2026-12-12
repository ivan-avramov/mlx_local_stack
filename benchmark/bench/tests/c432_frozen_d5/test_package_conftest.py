"""C432 delivery 5: files of one package, passed to pytest non-contiguously by the longest-first schedule, must still see that
package's conftest fixtures (the fix report's finding: `s34_carry_over/test_run.py` -> "fixture 'frozen' not found").

Reproduced first by hand on the real tree: `pytest s34_carry_over/test_compare.py test_p609_suite_receipt.py
s34_carry_over/test_run.py` errors the third file's setup. The trigger is a file of the PARENT package (here `bench/tests/test_x.py`)
between two files of the subpackage; a file of a sibling package in between does not trigger it.

The toy tree: `pk` (a package with session-scoped conftest fixtures) has three approved files; a tests-root file `test_x.py` is
approved too; the recorded seconds make the schedule order `pk/test_a` (100 s), `test_x` (75 s), `pk/test_c` (50 s), `pk/test_b`
(1 s). Through the real lane planning (`stack_suite`, `stack_lanes.schedule`); plain serial pytest is the reference."""

import json

import pytest

from bench import stack_lanes
from bench.tests.c432_frozen import toy

CONFTEST = ("import pytest\n\n@pytest.fixture(scope='session')\ndef corpus(tmp_path_factory):\n    return tmp_path_factory.mktemp('c')\n\n"
            "@pytest.fixture(scope='session')\ndef frozen(tmp_path_factory, corpus):\n    return 'frozen'\n")
USES = "def test_{n}(frozen):\n    assert frozen == 'frozen'\n"
SECONDS = {"pk/test_a.py": 100.0, "test_x.py": 75.0, "pk/test_c.py": 50.0, "pk/test_b.py": 1.0}


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def build(tmp_path, seconds=SECONDS):
    files = {"pk/conftest.py": CONFTEST, "pk/__init__.py": "",
             "pk/test_a.py": USES.format(n="a"), "pk/test_b.py": USES.format(n="b"), "pk/test_c.py": USES.format(n="c"),
             "test_x.py": "def test_x():\n    pass\n"}
    bench = toy.make_tree(tmp_path, files)
    toy.toy_policy(bench)
    toy.approve(bench, *SECONDS)
    path = bench / toy.POLICY
    doc = json.loads(path.read_text())
    for module, s in seconds.items():
        doc["approved"][f"bench/tests/{module}"]["seconds"] = s
    path.write_text(json.dumps(doc, indent=1))
    return bench


def test_the_toy_schedule_really_interleaves_the_package():
    """[instrument] the planted order is the schedule's own: pk's files are not contiguous."""
    order = stack_lanes.schedule([f"bench/tests/{m}" for m in SECONDS], {f"bench/tests/{m}": s for m, s in SECONDS.items()})
    pk = [i for i, f in enumerate(order) if "/pk/" in f]
    assert pk != list(range(pk[0], pk[-1] + 1))


def test_plain_pytest_with_the_interleaved_argument_order_really_loses_the_fixtures(tmp_path, scheduler, daemon):
    """[instrument] known positive: the defect is pytest's own behaviour for this argument order (not the gate's fences)."""
    import subprocess
    import sys

    bench = build(tmp_path)
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist",
            "bench/tests/pk/test_a.py", "bench/tests/test_x.py", "bench/tests/pk/test_c.py", "bench/tests/pk/test_b.py"]
    p = subprocess.run(argv, cwd=bench, env=toy._tool_env(bench), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert p.returncode != 0 and "fixture 'frozen' not found" in p.stdout


@pytest.mark.parametrize("workers", [2, 3])
def test_package_files_scheduled_non_contiguously_keep_their_conftest_fixtures(tmp_path, scheduler, daemon, workers):
    """[repro] the gate's lane passes that argument order: `test_c` / `test_b` error with "fixture 'frozen' not found" although
    the serial run passes them. Wanted: the same outcomes as serial, exit 0."""
    bench = build(tmp_path)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    assert control.rc == 0, control.out[-800:]
    toy.reset_observations(tmp_path)
    res = toy.run_gate(bench, workers, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, [n for _c, n in toy.failing(res.junit)] if res.junit.is_file() else res.out[-1200:]
    assert toy.outcomes(res.junit) == toy.outcomes(control.junit)


def test_the_same_files_in_a_contiguous_order_pass(tmp_path, scheduler, daemon):
    """[control] with the tests-root file scheduled last (pk contiguous) the gate passes: the defect is the order."""
    bench = build(tmp_path, seconds={"pk/test_a.py": 100.0, "test_x.py": 1.0, "pk/test_c.py": 90.0, "pk/test_b.py": 80.0})
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-1200:]
