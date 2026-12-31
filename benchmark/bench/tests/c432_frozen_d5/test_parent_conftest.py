"""C432 delivery 6: the converse of the delivery-5 trigger. The third fix round keeps a SUBPACKAGE's files contiguous but lets a
directory's own files sit between its subdirectories' blocks. Does a package's own file lose the package conftest's fixtures when a
subpackage's files are between it and another own file of the package?

Toy: `bench/tests/conftest.py` (the tests package's own conftest) defines a fixture used by two root files; a subpackage `pk` (with
its own conftest fixture) sits between them in the schedule (root `test_r1` 100 s, `pk/*` 75 s, root `test_r2` 50 s)."""

import json
import subprocess
import sys

import pytest

from bench import stack_lanes
from bench.tests.c432_frozen import toy

ROOT_CONFTEST = "import pytest\n\n@pytest.fixture(scope='session')\ndef rootfx():\n    return 'root'\n"
PK_CONFTEST = "import pytest\n\n@pytest.fixture(scope='session')\ndef pkfx():\n    return 'pk'\n"
SECONDS = {"test_r1.py": 100.0, "pk/test_p.py": 75.0, "test_r2.py": 50.0}


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def build(tmp_path):
    files = {"conftest.py": ROOT_CONFTEST, "pk/conftest.py": PK_CONFTEST, "pk/__init__.py": "",
             "test_r1.py": "def test_r1(rootfx):\n    assert rootfx == 'root'\n",
             "test_r2.py": "def test_r2(rootfx):\n    assert rootfx == 'root'\n",
             "pk/test_p.py": "def test_p(pkfx, rootfx):\n    assert (pkfx, rootfx) == ('pk', 'root')\n"}
    bench = toy.make_tree(tmp_path, files)
    toy.toy_policy(bench)
    toy.approve(bench, *SECONDS)
    path = bench / toy.POLICY
    doc = json.loads(path.read_text())
    for module, s in SECONDS.items():
        doc["approved"][f"bench/tests/{module}"]["seconds"] = s
    path.write_text(json.dumps(doc, indent=1))
    return bench


def test_the_lane_order_puts_the_subpackage_between_two_root_files():
    """[instrument] the planted order, from the real planner."""
    from bench import stack_suite

    order = stack_suite.parallel_order([f"bench/tests/{m}" for m in SECONDS], {f"bench/tests/{m}": s for m, s in SECONDS.items()})
    assert [f.rsplit("/", 1)[-1] for f in order] == ["test_r1.py", "test_p.py", "test_r2.py"]


def test_plain_pytest_in_the_planned_order_keeps_every_fixture(tmp_path, scheduler, daemon):
    """[instrument] whether this order is itself a pytest problem (decides what the next test means)."""
    bench = build(tmp_path)
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "bench/tests/test_r1.py",
            "bench/tests/pk/test_p.py", "bench/tests/test_r2.py"]
    p = subprocess.run(argv, cwd=bench, env=toy._tool_env(bench), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert p.returncode == 0, p.stdout[-1500:]


@pytest.mark.parametrize("workers", [2, 3])
def test_a_directorys_own_files_keep_their_conftest_fixtures_around_a_subpackage_block(tmp_path, scheduler, daemon, workers):
    """[probe] through the real lane planning: same outcomes as the serial run, exit 0."""
    bench = build(tmp_path)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    assert control.rc == 0, control.out[-800:]
    toy.reset_observations(tmp_path)
    res = toy.run_gate(bench, workers, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, [n for _c, n in toy.failing(res.junit)] if res.junit.is_file() else res.out[-1200:]
    assert toy.outcomes(res.junit) == toy.outcomes(control.junit)
