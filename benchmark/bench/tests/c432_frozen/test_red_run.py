"""C432 AC5 (red-run parity), §Design 6 (outcome verification) and §Design 1 (both lanes run to completion)."""

import pytest

from bench.tests.c432_frozen import toy

PAR_FAIL, PAR_OK = "red/test_par_fail.py", "red/test_par_ok.py"
SER_FAIL, SER_OK = "red/test_ser_fail.py", "red/test_ser_ok.py"
FILES = {PAR_FAIL: toy.FAILING + toy.SLOW, PAR_OK: toy.CLEAN + toy.SLOW, SER_FAIL: toy.FAILING, SER_OK: toy.CLEAN,
         "red/__init__.py": ""}

TAMPER = '''
_cfg = {}

def pytest_configure(config):
    _cfg["config"] = config

@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logreport(report):
    # Only the xdist controller, only when asked: change a forwarded skip reason (a worker saw the original). The controller
    # is recognised when the report arrives (xdist registers its `dsession` plugin after this conftest is configured).
    config = _cfg.get("config")
    if os.environ.get("C432_TAMPER") and config is not None and config.pluginmanager.has_plugin("dsession") \\
            and report.skipped and "test_skip" in report.nodeid and report.when != "call":
        report.longrepr = (report.longrepr[0], report.longrepr[1], "Skipped: tampered reason")
'''

SKIPS = "import pytest\n\n@pytest.mark.skip(reason='toy item skip')\ndef test_skip():\n    pass\n\ndef test_other():\n    pass\n"
COLLECT_REASON = ("import os, pytest\n"
                  "pytest.skip('worker-side reason' if os.environ.get('PYTEST_XDIST_WORKER') else 'canonical reason',"
                  " allow_module_level=True)\n")
KILL = '''\
import os, signal, subprocess, sys, time
from pathlib import Path

def test_killed_worker():
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    same = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    detached = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
    Path(os.environ["C432_ROOT"], "pids").write_text(f"{same.pid} {detached.pid}")
    time.sleep(0.3)
    os.kill(os.getpid(), signal.SIGKILL)
'''


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


@pytest.fixture(scope="module")
def red(tmp_path_factory, scheduler, daemon):
    root = tmp_path_factory.mktemp("c432-red")
    bench = toy.make_tree(root, FILES)
    toy.approve(bench, PAR_FAIL, PAR_OK)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    control_rows = toy.items(root)
    toy.reset_observations(root)
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    return dict(control=control, control_rows=control_rows, res=res, rows=toy.items(root))


def test_failures_in_both_lanes_fail_the_gate(red):
    """[new] AC5: planted failures in the parallel and the serial lane give a FAIL, as the serial run does."""
    assert red["control"].rc != 0
    assert red["res"].rc != 0


def test_the_junit_of_a_red_run_is_published_and_reports_failures_exactly_as_serial(red):
    """[new] AC5: assertion failure, raise, setup error and strict XPASS are reported per node with the serial run's kinds
    and first message lines, in both lanes."""
    assert red["res"].junit.is_file(), red["res"].out[-1500:]
    assert toy.outcomes(red["res"].junit) == toy.outcomes(red["control"].junit)
    names = {n for _c, n in toy.failing(red["res"].junit)}
    assert names == {"test_fail_assert", "test_fail_raise", "test_error_in_setup", "test_strict_xpass"}
    assert len([k for k in toy.failing(red["res"].junit)]) == 8


def test_both_lanes_run_every_item_even_when_the_other_lane_failed(red):
    """[new] Design 1: failures are outcomes, not aborts - the parallel lane's failures do not stop the serial lane."""
    assert sorted(r["node"] for r in red["rows"]) == sorted(r["node"] for r in red["control_rows"])
    assert toy.lane_of(red["rows"], "test_par_fail.py") == {"parallel"}
    assert toy.lane_of(red["rows"], "test_ser_fail.py") == {"serial"}
    assert toy.lane_of(red["rows"], "test_ser_ok.py") == {"serial"}
    assert toy.no_overlap(red["rows"])


def test_a_forwarded_skip_reason_that_differs_from_the_workers_is_a_fail(tmp_path, scheduler, daemon):
    """[new] AC5 / Design 6: the forwarded reports are compared with the normalised skip reason (today they are not)."""
    bench = toy.make_tree(tmp_path, {"skipx/test_skips.py": SKIPS, "skipx/test_serial.py": toy.CLEAN, "skipx/__init__.py": ""},
                          conftest_extra=TAMPER)
    toy.approve(bench, "skipx/test_skips.py")
    clean = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, junit_name="clean.xml")
    assert clean.rc == 0, clean.out[-1500:]                    # the toy tree itself is green
    toy.reset_observations(tmp_path)
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, extra_env={"C432_TAMPER": "1"}, junit_name="tampered.xml")
    assert res.rc != 0


def test_a_collection_skip_reason_that_differs_between_canonical_and_worker_collection_is_a_fail(tmp_path, scheduler, daemon):
    """[invariant] Design 1 [SB]: the lane plan is checked against the canonical collection, collection skips (with reasons) included."""
    bench = toy.make_tree(tmp_path, {"skipc/test_c.py": COLLECT_REASON, "skipc/test_other.py": SKIPS, "skipc/__init__.py": ""})
    toy.approve(bench, "skipc/test_c.py", "skipc/test_other.py")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc != 0


def test_a_killed_worker_is_an_incomplete_run_with_diagnostics_kept_and_children_swept(tmp_path, scheduler, daemon):
    """[new] AC5 / Design 6 / Design 7: a SIGKILLed worker -> incomplete-run FAIL; every worker id's diagnostics kept;
    its same-group and its detached child are swept before the gate returns."""
    files = {f"kill/test_p{i}.py": toy.SLOW for i in range(3)}
    files["kill/test_kill.py"] = KILL
    files["kill/__init__.py"] = ""
    bench = toy.make_tree(tmp_path, files)
    toy.approve(bench, *[k for k in files if k.endswith(".py") and "__init__" not in k])
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    pids = [int(p) for p in (tmp_path / "pids").read_text().split()]
    survivors = toy.wait_dead(pids, grace=5.0)
    try:
        assert res.rc != 0
        assert toy.INCOMPLETE_WORD in res.evidence_text
        names = [p.name for p in res.evidence.rglob("*")] if res.evidence.is_dir() else []
        for wid in ("gw0", "gw1"):
            assert any(wid in n for n in names), f"no diagnostics kept for {wid}: {names}"
        assert survivors == [], f"children of the killed worker survived the gate: {survivors}"
    finally:
        import os
        import signal
        for pid in survivors:
            os.kill(pid, signal.SIGKILL)


def test_a_test_failure_is_not_an_incomplete_run(red):
    """[new] Design 6: crashes / missing reports (incomplete-run FAIL) are distinct from test failures."""
    assert toy.INCOMPLETE_WORD not in red["res"].out.lower()
