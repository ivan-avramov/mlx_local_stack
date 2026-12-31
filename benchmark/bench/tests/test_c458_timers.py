"""C458: a stall of the box never fails a chain test. The chain runner is tested against real fake-probe processes, so its timers
run on the real clock; a timer that can stop a healthy probe must therefore be generous unless the test plans the hang."""
from __future__ import annotations

import re
import time
from pathlib import Path

import psutil
import pytest

from bench.tests import test_c147_chain_runner as T
from bench.tests.m64_support import SMOKE, env as m64_env, run as m64_run  # noqa: F401
from bench.tests.test_c147_chain_runner import env  # noqa: F401

STOPS_A_PROBE = ("hb_age_s", "term_wait_s", "kill_wait_s", "barrier_exit_wait_s")
SILENT = {"FAKE_ITEM_S": "1.0", "FAKE_HB_S": "9"}      # one item of 1 s without a heartbeat: over three times the old 0.3 s limit


def test_a_probe_frozen_for_a_second_is_not_cancelled(env):  # noqa: F811
    """What a stall of the box does to a probe: the real process gets no CPU for 1 s, then goes on."""
    frozen = []

    def helper():
        assert T.wait_for(lambda: list((env["out"] / "pilot").glob("*.a1.ACK")))
        probe = next(p for p in psutil.Process().children() if any("fake_probe.py" in x for x in p.cmdline()))
        probe.suspend()
        try:
            time.sleep(1.0)
        finally:
            probe.resume()
        frozen.append(probe.pid)
    assert T.run(env, T.PILOT, extra_env={"FAKE_ITEM_S": "0.3"}, helper=helper) == 0
    assert frozen and not T.log_has(env, "CANCEL file written")


def test_an_m64_probe_that_stalls_for_a_second_is_not_cancelled(m64_env):  # noqa: F811
    assert m64_run(m64_env, SMOKE, extra_env=SILENT) == 0
    assert not any("CANCEL file written" in ln for ln in m64_env["lines"])


def test_a_healthy_probe_beside_a_hanging_one_keeps_the_generous_limit(env):  # noqa: F811
    env["ops"].extra_env["FAKE_PROBE_PLAN"] = '["normal", "ignore_cancel", "normal"]'
    tm = T.PlannedTimers(env["ops"], **T.TIMERS)
    assert [(tm.hb_age_s, tm.t_coop_scale) for _ in range(4)] == [(30.0, 0.02), (0.3, 1e-4), (30.0, 0.02), (30.0, 0.02)]


def test_the_shared_timers_cannot_stop_a_healthy_probe():
    assert all(T.TIMERS[k] >= 30 for k in STOPS_A_PROBE)


@pytest.mark.parametrize("name", STOPS_A_PROBE)
def test_no_test_shortens_a_timer_that_stops_a_probe(name):
    """Only `PlannedTimers` may, and only for a probe that is planned to hang."""
    bad = []
    for p in sorted(Path(__file__).parent.rglob("*.py")):
        for m in re.finditer(rf"\b{name}[\"']?\s*[=:]\s*([0-9.e-]+)", p.read_text(errors="replace")):
            if float(m.group(1)) < 30:
                bad.append(f"{p.name}: {m.group(0)}")
    assert not bad, bad
