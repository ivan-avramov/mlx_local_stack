"""L5 (session 38): psutil's macOS `proc_cmdline` can raise SystemError for a process mid-exit (P585). The gate runner's lane
drain and run-token sweep must not crash on it: group membership and the token kill still cover every process; only the
descriptive record says the command line was unreadable."""

from __future__ import annotations

import sys
import types

import pytest

from bench import stack_suite


class _Proc:
    def __init__(self, pid, *, pgid, env=None, bad_cmdline=False):
        self.pid, self.pgid, self.env, self.bad = pid, pgid, env or {}, bad_cmdline
        self.killed = False

    def _cmd(self):
        if self.bad:
            raise SystemError("<built-in function proc_cmdline> returned a result with an exception set")
        return ["python", "-m", "x"]

    def cmdline(self):
        return self._cmd()

    def name(self):
        return "python"

    def create_time(self):
        return 1.0

    def status(self):
        return "running"

    def environ(self):
        return dict(self.env)

    def kill(self):
        self.killed = True

    def as_dict(self, attrs):
        # psutil.Process.as_dict lets SystemError through (it only maps AccessDenied / ZombieProcess to ad_value)
        return {a: (self.pid if a == "pid" else getattr(self, "_cmd" if a == "cmdline" else a)()) for a in attrs}


def _fake_psutil(procs):
    mod = types.ModuleType("psutil")
    mod.STATUS_ZOMBIE = "zombie"
    for name in ("NoSuchProcess", "AccessDenied", "ZombieProcess"):
        setattr(mod, name, type(name, (Exception,), {}))

    def process_iter(attrs=None):
        for p in procs:
            if attrs:
                p.info = p.as_dict(attrs)
            yield p

    mod.process_iter = process_iter
    mod.pids = lambda: [p.pid for p in procs]
    return mod


@pytest.fixture
def host(monkeypatch):
    procs = [_Proc(101, pgid=7, bad_cmdline=True), _Proc(102, pgid=7), _Proc(103, pgid=9),
             _Proc(104, pgid=9, env={stack_suite.RUN_TOKEN_ENV: "tok"}, bad_cmdline=True)]
    monkeypatch.setitem(sys.modules, "psutil", _fake_psutil(procs))
    by_pid = {p.pid: p for p in procs}
    monkeypatch.setattr(stack_suite.os, "getpgid", lambda pid: by_pid[pid].pgid)
    return by_pid


def test_group_membership_survives_an_unreadable_cmdline(host):
    members = stack_suite._group_members(7)
    assert sorted(p.pid for p in members) == [101, 102]


def test_the_token_sweep_kills_a_token_carrier_whose_cmdline_is_unreadable(host):
    rows = stack_suite.sweep("tok")
    assert host[104].killed and not host[101].killed and not host[102].killed
    assert [r["pid"] for r in rows] == [104]
    assert "unreadable" in rows[0]["cmdline"]


def test_a_group_member_whose_state_cannot_be_read_counts_as_alive(host, monkeypatch):
    def refuse():
        raise SystemError("status refused")
    monkeypatch.setattr(host[102], "status", refuse)
    assert sorted(p.pid for p in stack_suite._group_members(7)) == [101, 102]


def test_an_unreadable_environ_is_never_verified_empty(host, monkeypatch):
    """Cold read R1: a process whose environ read raises SystemError may carry the token: the sweep cannot kill it, so the
    pending check must not report the run empty (the drain retries, then records a survivor)."""
    def refuse():
        raise SystemError("<built-in function proc_environ> returned a result with an exception set")
    monkeypatch.setattr(host[103], "environ", refuse)
    stack_suite.sweep("tok")
    assert stack_suite.sweep_pending("tok") is True


def test_a_token_carrier_whose_state_cannot_be_read_is_pending(host, monkeypatch):
    def refuse():
        raise SystemError("status refused")
    monkeypatch.setattr(host[104], "status", refuse)
    assert stack_suite.sweep_pending("tok") is True


def test_the_pending_check_is_empty_once_no_process_carries_the_token(host):
    assert stack_suite.sweep_pending("other-token") is False
