"""Delivery 2: what the designer's clarifications and the candidate's own seams make testable (in-process, no production bypass).

Seam used: `W.cmd_run(args, live_factory=...)` replaces the whole `Live` (router / worker / M50 ownership) in-process; the
candidate's `FakeLive` / `make_world` (bench/tests/m86_w4_served_impl_support.py) are reused as the fake stack.
Classes: [clar] = a designer clarification (2026-12-11 08:58), [inv] invariant, [fix] failure the spec fixes, [new] new behaviour.
"""
import json
import subprocess
from pathlib import Path

import pytest

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S


def guess_run_record(tmp_path, arm, name=None):
    """GUESS (candidate's layout): a completed run writes `<out>`; an aborted one `<out>.aborted.json` and no `<out>`."""
    return tmp_path / (name or f"{arm}.json")


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.make_world(tmp_path_factory.mktemp("w4d2"))


def run_arm(world, arm, tmp_path, name=None, live_cls=S.FakeLive, **knobs):
    out = guess_run_record(tmp_path, arm, name)
    holder = {}

    def factory(wt, registry, doc, log):
        live = live_cls(arm, world["fixtures_doc"], wt)
        for k, v in knobs.items():
            setattr(live, k, v)
        holder["live"] = live
        return live
    rc = W.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, holder["live"], out


def compare(world, tmp_path, recs):
    out = tmp_path / "verdict.json"
    import argparse
    a = argparse.Namespace(x=str(recs["x"]), v=str(recs["v"]), vt=str(recs["vt"]), fixtures=str(world["fixtures"]),
                           proof=str(world["proof"]), out=str(out))
    return W.cmd_compare(a), out


@pytest.fixture(scope="module")
def good_xv(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("xv")
    recs = {}
    for arm in ("x", "v"):
        rc, _, out = run_arm(world, arm, d)
        assert rc == 0
        recs[arm] = out
    return recs


# ------------------------------------------------------------------------------------------ clarification 2
@pytest.mark.parametrize("knob,val", [("cached_cold", 1), ("no_verify_at", 1), ("no_short", True), ("a4_cached", 100)],
                         ids=["cold-cached-tokens", "no-mtp-engagement", "short-without-per_query-short", "a4-turn2-not-cached"])
def test_precondition_failure_is_inconclusive_not_an_abort(world, good_xv, tmp_path, knob, val):  # [clar]
    rc, live, out = run_arm(world, "vt", tmp_path, **{knob: val})
    assert rc == 0, "a precondition failure records the arm; it does not abort (clarification 2)"
    assert out.exists()
    crc, verdict = compare(world, tmp_path, {**good_xv, "vt": out})
    assert crc == 4, "no FAIL, some INCONCLUSIVE"
    assert "INCONCLUSIVE" in verdict.read_text()


# ------------------------------------------------------------------------------------------ aborts (rc 1, no verdict)
class NoBaseline(S.FakeLive):
    def worker_health(self):
        raise W.Transport("HTTP 503 on /health")


class NoTq4Block(S.FakeLive):
    def worker_health(self):
        return {"status": "healthy"}


@pytest.mark.parametrize("knob,val", [("pid_change_at", 3), ("regress_at", 3), ("malformed_at", 3), ("transport_at", 3),
                                      ("reuse_pid_on_reload", True), ("m50_error", "M50: router config differs")],
                         ids=["pid-change", "counter-regression", "malformed", "transport", "same-worker-pid-on-reload", "ownership"])
def test_abort_is_nonzero_records_aborted_and_stops_router(world, tmp_path, knob, val):  # [fix] [clar]
    rc, live, out = run_arm(world, "vt", tmp_path, **{knob: val})
    assert rc != 0
    assert not out.exists()
    assert out.with_name(out.name + ".aborted.json").exists()
    assert live.stopped == 1, "the router is stopped on every abort"


@pytest.mark.parametrize("cls", [NoBaseline, NoTq4Block], ids=["health-unreachable", "health-without-tq4-block"])
def test_missing_health_baseline_aborts_before_any_generation(world, tmp_path, cls):  # [fix]
    rc, live, out = run_arm(world, "vt", tmp_path, live_cls=cls)
    assert rc != 0 and not out.exists()
    assert not [c for c in live.calls if isinstance(c, tuple) and c[0] == "chat"]


def test_ownership_fault_sends_no_request(world, tmp_path):  # [clar] M50 before any request, replaced in-process only
    rc, live, out = run_arm(world, "vt", tmp_path, m50_error="M50: not the sole owner")
    assert rc != 0 and live.requests == 0


def test_no_production_ownership_bypass():  # [clar] no flag / env switch skips M50 in the CLI
    import re
    src = Path(W.__file__).read_text()
    assert not re.search(r"(bypass|skip[_-]?owner|no[_-]?owner|allow[_-]fake|insecure)", src, re.I)
    help_text = subprocess.run([__import__("sys").executable, "-m", "bench.m86_w4_served", "run", "--help"], capture_output=True,
                               text=True, cwd=Path(W.__file__).resolve().parent.parent).stdout
    assert set(re.findall(r"--[a-z-]+", help_text)) <= {"--help", "--arm", "--arm-worktree", "--fixtures", "--proof", "--out",
                                                         "--timeout", "--ready-timeout"}


# ------------------------------------------------------------------------------------------ record facts (M50, clarification 5)
def test_record_carries_router_pid_config_sha_and_worker_argv(world, tmp_path):  # [clar] [new]
    rc, live, out = run_arm(world, "vt", tmp_path)
    assert rc == 0
    rec = json.loads(out.read_text())
    assert rec["router"]["pid"] == 4242
    assert rec["router"]["config_sha256"] == W.sha256_file(world["arms"]["vt"] / "main_models.yaml")
    assert rec["router"]["exit"]["config_sha256"] == rec["router"]["config_sha256"], "reverified at exit"
    for p in rec["processes"]:
        argv = p["worker"]["argv"]
        assert "--model" in argv and "--draft-kind" in argv and "--tq4-attention" in argv
    assert rec["processes"][0]["worker"]["pid"] != rec["processes"][1]["worker"]["pid"]


# ------------------------------------------------------------------------------------------ compare exit codes, repeats
def test_compare_exit_codes_0_3_4_2(world, good_xv, tmp_path_factory):  # [clar]
    d = tmp_path_factory.mktemp("codes")
    _, _, vt_ok = run_arm(world, "vt", d, name="ok.json")
    assert compare(world, d, {**good_xv, "vt": vt_ok})[0] == 0
    d2 = tmp_path_factory.mktemp("c3")
    rc, _, vt_flip = run_arm(world, "vt", d2, flip={("c8k", 1)})
    assert rc == 0 and compare(world, d2, {**good_xv, "vt": vt_flip})[0] == 3
    d3 = tmp_path_factory.mktemp("c4")
    rc, _, vt_unst = run_arm(world, "vt", d3, unstable={("c32k", 1)})
    assert rc == 0 and compare(world, d3, {**good_xv, "vt": vt_unst})[0] == 4
    d4 = tmp_path_factory.mktemp("c2")
    assert compare(world, d4, {**good_xv, "vt": d4 / "missing.json"})[0] == 2


def test_disagreeing_repeat_is_never_retried(world, tmp_path):  # [fix]
    rc, live, out = run_arm(world, "vt", tmp_path, unstable={("c8k", 1)})
    assert rc == 0
    chats = [c for c in live.calls if isinstance(c, tuple) and c[0] == "chat" and c[1].startswith("c8k/")]
    assert len(chats) == 2 and live.process == 2


def test_arm_record_refused_by_compare_when_filed_under_another_arm(world, good_xv, tmp_path):  # [inv]
    rc, _, out = run_arm(world, "vt", tmp_path)
    assert compare(world, tmp_path, {"x": good_xv["x"], "v": good_xv["v"], "vt": good_xv["v"]})[0] == 2


# ------------------------------------------------------------------------------------------ the real launch line on this box
def test_launch_script_works_without_a_dotenv(world, tmp_path, monkeypatch):  # [fix] S34-P19: `.env` is optional on this box
    wt = tmp_path / "wt"
    wt.mkdir()
    captured = {}

    class P:
        pid = 1

        def poll(self):
            return None
    live = W.Live.__new__(W.Live)
    live.wt, live.registry, live.log_path, live.proc = wt, wt / "main_models.yaml", tmp_path / "log", None
    with monkeypatch.context() as m:       # `W.subprocess` is the global module: patch only around the launch
        m.setattr(W.subprocess, "Popen", lambda argv, **kw: captured.update(argv=argv, cwd=kw["cwd"]) or P())
        live.launch()
    script = captured["argv"][-1]
    assert not (wt / ".env").exists()
    probe = script.replace("exec uv run mlx-serve start", "exec sh -c 'echo ok:$MLX_VLM_CACHE_SESSION_MAX:${APC_ENABLED-absent}'")
    assert probe != script
    r = subprocess.run(["zsh", "-c", probe], cwd=wt, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "ok:1:absent"
