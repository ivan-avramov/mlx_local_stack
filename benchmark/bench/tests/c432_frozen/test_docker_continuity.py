"""C432 §Design 9 and AC6: the Docker daemon (the grader's endpoint) is probed at the start (unreachable -> refuse), around each
Docker-lane module and at the end; an outage window is recorded. The daemon is an in-test HTTP-over-unix server (`toy.FakeDocker`)."""

import threading

import pytest

from bench.tests.c432_frozen import toy

D1 = ('import os, time\nfrom pathlib import Path\n\ndef test_daemon_goes_down():\n'
      '    Path(os.environ["C432_DOWN_MARKER"]).touch()\n    time.sleep(1.5)\n')
D2 = ('import os\nfrom pathlib import Path\n\ndef test_daemon_comes_back():\n'
      '    Path(os.environ["C432_DOWN_MARKER"]).unlink()\n')
PLAIN = "def test_plain():\n    pass\n"


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


def test_an_unreachable_daemon_at_the_start_refuses_before_any_test_runs(tmp_path, scheduler):
    """[new] AC6: unreachable at start refuses (no test executed, non-zero)."""
    daemon = toy.FakeDocker()
    daemon.stop()                                  # socket path now refuses
    try:
        bench = toy.make_tree(tmp_path, {"dk/test_plain.py": PLAIN, "dk/__init__.py": ""})
        # the push gate's step states the rule ("required"); a bare run of the suite only records the probe
        res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, extra_env={"MLX_STACK_GATE_DOCKER": "required"})
        assert res.rc != 0
        assert not toy.items(tmp_path)
        assert not res.junit.exists()
        assert "docker" in res.out.lower(), res.out[-1500:]   # refused for the daemon, not for another reason
    finally:
        daemon.close()


def test_an_outage_inside_the_docker_lane_that_recovers_is_recorded_with_its_window(tmp_path, scheduler):
    """[new] AC6: the daemon drops during one Docker-lane module and is back before the end; the evidence records the outage
    (word + the module it bracketed)."""
    daemon = toy.FakeDocker()
    stop = threading.Event()
    toy.watch_outage(daemon, stop)
    try:
        bench = toy.make_tree(tmp_path, {"dk/test_d1.py": D1, "dk/test_d2.py": D2, "dk/test_plain.py": PLAIN, "dk/__init__.py": ""})
        toy.mark_serial(bench, "docker", "dk/test_d1.py", "dk/test_d2.py")
        res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon,
                           extra_env={"C432_DOWN_MARKER": str(daemon.down_marker)})
        text = res.evidence_text
        assert toy.OUTAGE_WORD in text, res.out[-1500:]
        assert "test_d1" in text
    finally:
        stop.set()
        daemon.close()


def test_a_run_with_a_steady_daemon_records_no_outage(tmp_path, scheduler):
    """[new] AC6 control: no outage window is invented when every probe succeeds."""
    daemon = toy.FakeDocker()
    try:
        bench = toy.make_tree(tmp_path, {"dk/test_d1.py": PLAIN, "dk/test_plain.py": PLAIN, "dk/__init__.py": ""})
        toy.mark_serial(bench, "docker", "dk/test_d1.py")
        res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
        assert res.rc == 0, res.out[-1500:]
        assert toy.OUTAGE_WORD not in res.evidence_text.replace("outages: []", "").replace('"outages": []', "")
    finally:
        daemon.close()
