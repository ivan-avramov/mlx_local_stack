"""Instrument validation for the C432 frozen tests: the toy tree, the observer and the outcome comparison against known positives.
These hold on the baseline and after the change (serial mode, `MLX_STACK_GATE_WORKERS=1`)."""

import pytest

from bench.tests.c432_frozen import test_lanes as L
from bench.tests.c432_frozen import toy


@pytest.fixture(scope="module")
def serial(tmp_path_factory):
    scheduler = toy.scheduler_path(tmp_path_factory)
    daemon = toy.FakeDocker()
    root = tmp_path_factory.mktemp("c432-instr")
    bench = toy.make_tree(root, L.ALL)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    crows = toy.items(root)
    toy.reset_observations(root)
    gate = toy.run_gate(bench, 1, scheduler=scheduler, daemon=daemon)
    yield dict(control=control, crows=crows, gate=gate, grows=toy.items(root))
    daemon.close()


def test_the_serial_gate_equals_the_serial_control_on_the_toy_tree(serial):
    """[invariant] AC1's reference shape: `MLX_STACK_GATE_WORKERS=1` is the serial run."""
    assert serial["control"].rc == 0 and serial["gate"].rc == 0, serial["gate"].out[-1500:]
    assert toy.outcomes(serial["gate"].junit) == toy.outcomes(serial["control"].junit)
    assert sorted(r["node"] for r in serial["grows"]) == sorted(r["node"] for r in serial["crows"])
    assert not any(r["worker"] for r in serial["grows"])


def test_the_outcome_comparison_distinguishes_skip_reason_xfail_and_failure(tmp_path):
    """[invariant] known positives for `toy.outcomes`: it sees a changed skip reason, a pass vs xfail and a failure."""
    def case(body):
        p = tmp_path / "j.xml"
        p.write_text(f'<testsuites><testsuite><testcase classname="c" name="n">{body}</testcase></testsuite></testsuites>')
        return toy.outcomes(p)

    base = case('<skipped type="pytest.skip" message="a.py:3: reason one"/>')
    assert base == case('<skipped type="pytest.skip" message="b.py:99: reason one"/>')
    assert base != case('<skipped type="pytest.skip" message="a.py:3: reason two"/>')
    assert base != case("")
    assert case('<failure message="assert 1 == 2">x</failure>') != case('<error message="assert 1 == 2">x</error>')
    assert case('<skipped type="pytest.xfail" message="r"/>') != case('<skipped type="pytest.skip" message="r"/>')


def test_the_overlap_check_has_a_known_positive():
    """[invariant] `toy.no_overlap` fails on interleaved lanes."""
    rows = [dict(worker=True, t0=0, t1=2), dict(worker=False, t0=1, t1=3)]
    assert not toy.no_overlap(rows)
    assert toy.no_overlap([dict(worker=True, t0=0, t1=1), dict(worker=False, t0=1, t1=3)])
