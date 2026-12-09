"""S34-P8 fix round 3, runner side (change review r2 P3 / P8 / P10; spec v1.3). Reuses the zsh runner tree of
`test_runner_script.py` (real git repo, logging stub instrument, shims for `uv` / `lsof` / `pgrep` / `sleep`).

The approved NEW merge sha (`64a60315e199a89650fc98cc29761c022921a769`) cannot exist in a hermetic tree: in the copy under test
that 40-hex literal (when the script holds it) is replaced by this tree's merge sha, exactly like the four constants the frozen
runner tests replace. Every check and the whole control flow stay the script's own.

Written against candidate 3: the tests marked [control] pass on it; the others EXPECT the fixed behaviour and fail on it.
"""
import os
import shutil
import subprocess

import pytest

from bench.tests.s34_carry_over import support as S
from bench.tests.s34_carry_over import test_runner_script as T
from bench.tests.s34_carry_over.test_runner_script import tree, _calls, _cmds, _exe, _go, _run  # noqa: F401  (fixture + helpers)

APPROVED = "64a60315e199a89650fc98cc29761c022921a769"


def _approve(t):
    text = t["script"].read_text()
    if APPROVED in text:
        t["script"].write_text(text.replace(APPROVED, t["new"]))
    return t


@pytest.fixture
def ptree(tree):
    return _approve(tree)


SWEEP = '''#!/bin/sh
echo stop >> "$S34_SHIM_LOG"
[ -f "$S34_MARK" ] && kill "$(cat "$S34_MARK")" 2>/dev/null
rm -f "$S34_MARK"
# the real stack_stop.sh sweeps matching processes system-wide: here, whatever the test registered as a bystander
[ -f "$S34_VICTIM" ] && kill "$(cat "$S34_VICTIM")" 2>/dev/null
exit 0
'''
LSOF_VICTIM = '''#!/bin/sh
case "$*" in
  *TCP:8092*) if [ -f "$S34_VICTIM" ] && kill -0 "$(cat "$S34_VICTIM")" 2>/dev/null; then cat "$S34_VICTIM"; exit 0; fi; exit 1 ;;
  *TCP:8000*) ;;
  *) exit 1 ;;
esac
[ -f "$S34_MARK" ] || exit 1
pid=$(cat "$S34_MARK")
kill -0 "$pid" 2>/dev/null || exit 1
echo "$pid"
'''
LSOF_NO_NEWLINE = '''#!/bin/sh
case "$*" in *TCP:8000*) ;; *) exit 1 ;; esac
[ -f "$S34_MARK" ] || exit 1
pid=$(cat "$S34_MARK")
kill -0 "$pid" 2>/dev/null || exit 1
printf '%s' "$pid"
'''
UV_LOGENV = '''#!/bin/sh
echo "uv $*" >> "$S34_SHIM_LOG"
case "$*" in
  *mlx-serve*start*)
    echo "$(pwd)|${MLX_VLM_LOG_FILE-UNSET}|${MLX_VLM_LOG_LEVEL-UNSET}" >> "$S34_LOGENV"
    /bin/sleep 600 </dev/null >/dev/null 2>&1 &
    echo $! > "$S34_MARK" ;;
esac
exit 0
'''


@pytest.fixture
def stree(monkeypatch, request):
    """The runner tree whose stack_stop.sh sweeps a registered bystander (the real script's system-wide sweep), with an lsof
    shim that also reports that bystander as the :8092 listener."""
    monkeypatch.setattr(T, "STOP", SWEEP)
    t = _approve(request.getfixturevalue("tree"))
    _exe(t["tmp"] / "shims" / "lsof", LSOF_VICTIM)
    t["env"]["S34_VICTIM"] = str(t["tmp"] / "victim.pid")
    return t


# ===================================================================================================== P3: the approved sha
def test_the_runner_names_the_approved_new_merge_sha_P3():
    """[P3] spec v1.3: 'NEW is the approved merge sha exactly'. The committed runner holds the approved full sha."""
    assert APPROVED in S.SCRIPT.read_text(), "the runner does not bind NEW to the approved merge sha"


def test_the_approved_new_merge_runs_control_P3(ptree):
    """[control][P3] with the tree's merge as the approved sha, the whole script goes through (rc 0, four runs, compare, smoke)."""
    cp = _go(ptree)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-1200:]}\n{cp.stderr[-600:]}"
    assert _cmds(ptree)[-2:] == ["compare", "smoke"]


def test_a_trial_merge_with_extra_changes_is_refused_before_any_arm_P3(ptree, forks):
    """[P3] the review's case: a separate merge of origin/main with an extra change (same parents, same fork gitlinks, a clean
    tree) is NOT the approved merge: the runner refuses before any router or instrument call (candidate 3 accepts it)."""
    t, trial = ptree, ptree["tmp"] / "trial"
    S.git(["worktree", "add", "-q", "--detach", str(trial), t["new"]], t["R"])
    for fork in ("mlx-vlm", "mlx-serve"):
        shutil.copytree(forks["B"] / fork, trial / "src" / fork, dirs_exist_ok=True)
    (trial / "extra.txt").write_text("a change the approved merge does not carry\n")
    S.git(["add", "extra.txt"], trial)
    S.git(["commit", "-q", "--amend", "--no-edit"], trial)
    assert S.git(["rev-parse", "HEAD"], trial) != t["new"], "the trial merge is the approved one"
    assert S.git(["rev-parse", "HEAD^2"], trial) == t["origin"] and S.git(["status", "--porcelain", "--untracked-files=no"], trial) == ""
    cp = _run(t, [t["wts"]["old"], trial])
    assert cp.returncode != 0, f"a trial merge was accepted as NEW:\n{cp.stdout[-800:]}"
    assert _calls(t) == [], "an instrument call ran for a NEW that is not the approved merge"
    assert not (t["tmp"] / "router.pid").exists()


# ===================================================================================================== v1.5: listeners from output
def test_an_lsof_listener_line_without_a_final_newline_still_counts_v15(ptree):
    """[v1.5] spec v1.5: 'a port's listeners are counted from non-empty lsof output (never line endings)'. `lsof -t` printing
    the owner pid with NO trailing newline (a real tool, a shim, a pipe) is still one listener: the router is seen bound, the
    run goes through to rc 0 (a line count reads 0 listeners and the runner aborts with 'router never bound')."""
    t = ptree
    _exe(t["tmp"] / "shims" / "lsof", LSOF_NO_NEWLINE)
    cp = _go(t)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-900:]}\n{cp.stderr[-500:]}"
    assert [c for c in _cmds(t)].count("run") == 4


def test_a_listener_pid_without_a_newline_on_8092_is_still_a_busy_port_v15(stree):
    """[v1.5][P10] the bystander on :8092 is reported by an lsof that prints its pid WITHOUT a newline (the victim pid file is
    written bare): the runner sees :8092 busy and never reaches (or sweeps) it: the bystander survives and the exit is nonzero.
    (A line-count reads the port free and the full-stack teardown of the smoke kills the bystander.)"""
    t = stree
    victim = subprocess.Popen(["/bin/sleep", "600"])
    try:
        (t["tmp"] / "victim.pid").write_text(str(victim.pid))     # no trailing newline, so is lsof's output below
        assert (t["tmp"] / "victim.pid").read_bytes() == str(victim.pid).encode()
        cp = _go(t)
        assert victim.poll() is None, f"the bystander was killed (runner rc {cp.returncode})"
        assert cp.returncode != 0
        assert "smoke" not in _cmds(t), "the runner went on to the smoke with a service on :8092"
    finally:
        victim.kill()
        victim.wait()


# ===================================================================================================== P8: explicit per-phase log
def test_every_lean_phase_launches_with_its_own_explicit_worker_log_P8(ptree):
    """[P8] spec v1.3: 'each phase writes an explicit worker INFO log'. The four lean launches (OLD max1/max2, NEW max1/max2)
    each carry `MLX_VLM_LOG_FILE` (the fork's worker-log variable; chain_ops / run_m59 set it the same way), pointing at four
    distinct files (a fresh log per phase) (candidate 3 leaves the worker log to the inherited environment)."""
    t = ptree
    _exe(t["tmp"] / "shims" / "uv", UV_LOGENV)
    t["env"]["S34_LOGENV"] = str(t["tmp"] / "logenv.txt")
    cp = _go(t)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-800:]}\n{cp.stderr[-500:]}"
    rows = [ln.split("|") for ln in (t["tmp"] / "logenv.txt").read_text().splitlines()]
    assert len(rows) == 4, rows
    paths = []
    for cwd, log, _lvl in rows:
        assert log != "UNSET", "a lean phase was launched without MLX_VLM_LOG_FILE"
        paths.append(os.path.normpath(os.path.join(cwd, log)))
    assert len(set(paths)) == 4, f"the phases share worker log files: {paths}"


# ===================================================================================================== P10: teardown scope
def test_a_pre_existing_8092_process_survives_the_lean_phases_P10(stree):
    """[P10] spec v1.3: 'lean phases stop only the processes they started (full teardown only for the smoke stack)'. A task
    worker already listening on :8092 must survive: the runner either refuses (non-zero) with it alive or never sweeps it.
    stack_stop.sh here sweeps registered bystanders system-wide, as the real one does (candidate 3 calls it after each lean
    phase: the bystander dies, the runner goes on, rc 0)."""
    t = stree
    victim = subprocess.Popen(["/bin/sleep", "600"])
    try:
        (t["tmp"] / "victim.pid").write_text(str(victim.pid))
        cp = _go(t)
        assert victim.poll() is None, f"a pre-existing :8092 process was killed by the run (runner rc {cp.returncode})"
        assert cp.returncode != 0, "the runner went through with a service already on :8092"
    finally:
        victim.kill()
        victim.wait()


def test_without_a_bystander_the_swept_tree_goes_through_control_P10(stree):
    """[control][P10] the same tree with no bystander: the runner is rc 0 (so the test above is not refused by the tree itself)."""
    cp = _go(stree)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-1200:]}\n{cp.stderr[-600:]}"
    assert T._router_gone(stree), "a lean router survived the run"


def test_lean_phases_do_not_run_the_full_stack_teardown_P10(stree):
    """[P10] the full-stack teardown (`stack_stop.sh`: system-wide sweep, `docker compose down`) belongs to the owned smoke
    stack only: across a whole successful run it is invoked at most once (candidate 3: after every lean phase and the smoke),
    and every lean router is still gone at the end (stopped by its own pid)."""
    cp = _go(stree)
    assert cp.returncode == 0, cp.stdout[-800:]
    shim = (stree["tmp"] / "shim.log").read_text().splitlines()
    assert shim.count("stop") <= 1, f"stack_stop.sh ran {shim.count('stop')} times (lean phases must not run the full teardown)"
    assert T._router_gone(stree)
