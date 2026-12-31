"""Scope 7: the runner `benchmark/results/m76/shrink-off-s35/run_shrink_off_s35.sh <old-wt> <new-wt>`.

The tree is a real git repo (OLD, NEW = one commit above, nested fork repos, a committed S34 `requests.json` and `capacity.json`) with
a LOGGING STUB in place of the candidate module and shims for the tools the script drives (`uv`, `lsof`, `pgrep`, `sleep`), as the
S34 runner tests do. Order: proof -> OLD max1, max2 -> NEW max1, max2 -> compare -> capacity (NEW only) -> runserver.sh smoke. Exit:
S34's codes (compare's status when nonzero, 10 refused, 11 busy, 12 router never bound, 13 transport, 14 run refused, 15/17 teardown,
16 smoke) plus one new code for a capacity check failure that still wrote its `inconclusive` record. Proof refusals (rc 10, real
module) are in `test_proof.py`.
"""
import os
import subprocess

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S

KNOWN = ("run", "compare", "capacity", "smoke")


@pytest.fixture
def tr(make_tree):
    return make_tree(instrument="stub")


def _cmds(tr):
    return [c[0] for c in S.stub_calls(tr) if c and c[0] in KNOWN]


def _arg(call, flag):
    return call[call.index(flag) + 1]


def _go(tr, extra_env=None):
    return S.run_runner(tr, extra_env=extra_env)


def _router_gone(tr):
    m = tr.tmp / "router.pid"
    if not m.exists():
        return True
    try:
        os.kill(int(m.read_text()), 0)
    except (OSError, ValueError):
        return True
    return False


# ------------------------------------------------------------------------------------------------------- positive control
def test_runner_is_a_valid_executable_zsh_script():
    """[mode] the committed runner exists, is executable and parses under zsh."""
    assert A.RUNNER.exists(), f"{A.RUNNER.relative_to(A.REPO)} does not exist"
    assert os.access(A.RUNNER, os.X_OK), "the runner is not executable (mode must be 100755)"
    assert subprocess.run(["/bin/zsh", "-n", str(A.RUNNER)], capture_output=True).returncode == 0


def test_runner_positive_control_order_and_exit_0(tr):
    """[positive-control] with every stub returning 0: OLD max1, OLD max2, NEW max1, NEW max2, compare, capacity, smoke, exit 0."""
    cp = _go(tr)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    calls = [c for c in S.stub_calls(tr) if c and c[0] in KNOWN]
    assert [c[0] for c in calls] == ["run"] * 4 + ["compare", "capacity", "smoke"]
    runs = calls[:4]
    assert [(os.path.basename(_arg(c, "--arm-worktree").rstrip("/")), _arg(c, "--phase")) for c in runs] == \
        [("old", "max1"), ("old", "max2"), ("new", "max1"), ("new", "max2")]
    assert _router_gone(tr), "a router stand-in survived the script"


def test_runner_uses_a_fresh_lean_router_per_phase_and_for_the_capacity_run(tr):
    """[lean] five routers: max1, max2, max1, max2 and the capacity run at MLX_VLM_CACHE_SESSION_MAX=2; APC variables (from `.env` and
    the caller) absent in every one; only the smoke stack goes through stack_stop.sh (the lean ones are stopped by their own pids)."""
    (tr.R / ".env").write_text("HF_TOKEN=x\nAPC_DISK_ENABLED=1\nMLX_VLM_SERIAL_TEXT_APC_BEFORE_USER=1\nAPC_NUM_BLOCKS=64\n")
    cp = _go(tr, {"APC_ENABLED": "1"})
    assert cp.returncode == 0, cp.stdout[-800:]
    assert (tr.tmp / "smax.log").read_text().split() == ["1", "2", "1", "2", "2"]
    apc = [ln.strip() for ln in (tr.tmp / "apc.log").read_text().splitlines()]
    assert len(apc) == 5 and all(ln == "" for ln in apc), f"APC variables reached a router: {apc}"
    assert S.shim_text(tr).count("stop") <= 1


def test_runner_capacity_is_new_only_and_reads_its_own_frozen_file(tr):
    """[capacity] the capacity call names the NEW worktree and the committed `capacity.json` next to the runner; compare and the
    four runs name S34's committed requests.json (the same bytes)."""
    assert _go(tr).returncode == 0
    calls = S.stub_calls(tr)
    caps = [c for c in calls if c and c[0] == "capacity"]
    assert len(caps) == 1
    assert os.path.basename(_arg(caps[0], "--arm-worktree").rstrip("/")) == "new"
    frozen = [a for a in caps[0] if a.endswith("capacity.json")]
    assert frozen and os.path.realpath(frozen[0]) == os.path.realpath(tr.here / "capacity.json")
    for c in calls:
        if c and c[0] in ("run", "compare"):
            req = _arg(c, "--requests")
            assert os.path.realpath(req) == os.path.realpath(tr.s34 / "requests.json"), c
            assert open(req, "rb").read() == A.S34_REQUESTS.read_bytes()


def test_runner_never_writes_into_the_s34_record_directory(tr):
    """[S34 untouched] every file the runner has the instrument write is in its own record directory; S34's is byte-identical after."""
    before = S.tree_digest(tr.s34)
    assert _go(tr).returncode == 0
    assert S.tree_digest(tr.s34) == before, "the S34 record directory changed"
    outs = [os.path.realpath(_arg(c, "--out")) for c in S.stub_calls(tr) if c and c[0] in ("run", "capacity", "smoke")]
    assert outs and all(os.path.dirname(o) == os.path.realpath(tr.here) for o in outs), outs
    assert (tr.here / "compare.txt").exists()


# ------------------------------------------------------------------------------------------------------- exit codes
@pytest.mark.parametrize("rc", [2, 3])
def test_runner_exits_with_compares_status_and_runs_neither_capacity_nor_smoke(tr, rc):
    """[contract] compare 2 / 3 -> the same exit, no capacity run, no smoke (the identity verdict gates both)."""
    cp = _go(tr, {"S35_STUB_COMPARE_RC": str(rc)})
    assert cp.returncode == rc, cp.stdout[-800:]
    assert _cmds(tr)[-1] == "compare"


@pytest.mark.parametrize("which", ["S35_STUB_RUN_NEW_RC", "S35_STUB_RUN_OLD_RC"])
@pytest.mark.parametrize("rc,code", [(2, 14), (1, 13)])
def test_runner_run_failures_map_to_13_and_14_and_stop_everything(tr, which, rc, code):
    """[contract] spec Interfaces: a `run` refusal (rc 2; e.g. NEW's worker logs a shrink line) is runner rc 14, a transport failure
    13; no compare / capacity / smoke; the failed phase's router is stopped."""
    cp = _go(tr, {which: str(rc)})
    assert cp.returncode == code, f"rc {cp.returncode}\n{cp.stdout[-800:]}"
    assert not {"compare", "capacity", "smoke"} & set(_cmds(tr))
    assert _router_gone(tr)


def test_runner_capacity_failure_exits_with_its_own_code_and_leaves_compares_verdict_standing(tr):
    """[contract] a capacity check failure that wrote its `inconclusive` record: a nonzero exit that is none of S34's codes (it is
    its own), after compare's CARRIES was written; the failing instrument's record is in the record directory."""
    cp = _go(tr, {"S35_STUB_CAPACITY_RC": str(A.CAPACITY_FAIL_INSTRUMENT_RC)})
    assert cp.returncode != 0 and cp.returncode not in A.S34_RUNNER_CODES, f"rc {cp.returncode}\n{cp.stdout[-800:]}"
    assert "CARRIES" in (tr.here / "compare.txt").read_text()
    cmds = _cmds(tr)
    assert cmds.index("capacity") > cmds.index("compare")
    assert _router_gone(tr)
    assert cmds[-2:] == ["capacity", "smoke"], f"the smoke did not follow the inconclusive capacity: {cmds}"
    assert cp.returncode == 18, f"exit {cp.returncode} (capacity inconclusive + smoke pass is exactly 18)\n{cp.stdout[-800:]}"


def test_runner_capacity_failure_does_not_fake_a_pass_when_the_smoke_also_fails(tr):
    """[contract] nonzero whatever follows the capacity failure."""
    cp = _go(tr, {"S35_STUB_CAPACITY_RC": str(A.CAPACITY_FAIL_INSTRUMENT_RC), "S35_STUB_SMOKE_RC": "2"})
    assert cp.returncode != 0
    assert _cmds(tr)[-2:] == ["capacity", "smoke"], f"the smoke did not run: {_cmds(tr)}"
    assert cp.returncode == 16 and "stop" in S.shim_text(tr), f"exit {cp.returncode} (a failed smoke after verified teardown is 16)"


def test_runner_is_nonzero_when_compare_and_capacity_pass_but_the_smoke_fails(tr):
    """[contract] smoke failure is a nonzero exit, after the capacity run."""
    cp = _go(tr, {"S35_STUB_SMOKE_RC": "2"})
    assert cp.returncode != 0
    assert _cmds(tr)[-2:] == ["capacity", "smoke"]
    assert cp.returncode == 16 and "stop" in S.shim_text(tr), f"exit {cp.returncode} (a failed smoke after verified teardown is 16)"


# ------------------------------------------------------------------------------------------------------- conventions kept from S34
def test_runner_without_two_worktrees_prints_usage_and_runs_nothing(tr):
    """[fail-closed] fewer than two arguments."""
    for args in ([], [tr.old]):
        cp = S.run_runner(tr, args=args)
        assert cp.returncode != 0 and "usage" in (cp.stdout + cp.stderr).lower()
    assert S.stub_calls(tr) == [] and not S.router_started(tr)


def test_runner_refuses_when_port_8000_is_already_owned(tr):
    """[fail-closed] a router already on :8000 (the daily driver): nothing starts."""
    sleeper = subprocess.Popen(["/bin/sleep", "600"])
    try:
        (tr.tmp / "router.pid").write_text(str(sleeper.pid))
        cp = _go(tr)
        assert cp.returncode != 0 and "run" not in _cmds(tr) and not S.router_started(tr)
    finally:
        sleeper.kill()
        sleeper.wait()


def test_a_env_file_that_fails_to_load_launches_no_router(tr):
    """[S34-P19 kept] a `.env` whose load fails stops the runner with rc 12 before that router starts."""
    (tr.R / ".env").unlink()
    for wt in (tr.old, tr.new):      # both arms resolve the same (failing) file: the one-environment rule (Sol P6) is satisfied
        (wt / ".env").write_text("HF_TOKEN=x\nfalse\n")
    cp = _go(tr)
    assert cp.returncode == 12, f"rc {cp.returncode}\n{cp.stdout[-800:]}"
    assert not S.router_started(tr)
