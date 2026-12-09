"""S34-P8 runner `benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh <old-worktree> <new-worktree>` (spec v1.2 Interfaces,
bullet 4): lean router per arm (APC variables cleared after `.env`), `run` per phase, verified stop, then `compare`; exits with
`compare`'s status, never masked; nonzero on any problem.

The script is zsh and reads a real layout: `$XDG_CONFIG_HOME/mlx_local_stack/config.sh` (STACK_WORKDIR), `<repo>/.venv-bench/bin/python`,
`<repo>/benchmark/bench/s34_carry_over.py`, `requests.json` committed next to it, two git worktrees, `<worktree>/scripts/stack_stop.sh`,
`.env`. The test tree reproduces that layout as a real git repo (a base commit = OLD, an `origin` commit, a merge = NEW, gitlinked
fork checkouts) with a LOGGING STUB instrument, and shims only for the tools the script drives (`uv`, `lsof`, `pgrep`, `sleep`).
The pre-registered shas cannot exist in a hermetic tree, so exactly four constants (`OLD_SHA_SHORT`, `ORIGIN_SHA_SHORT`,
`OLD_FORKS`, `NEW_FORKS`) are replaced in the copy under test; every check and the whole control flow are the script's own.

Classes: [positive-control] the tree is valid and the script goes through; [contract] exit status / order; [fail-closed] a bad
precondition runs nothing; [mode] 100755; [APC-prefix] v1.2.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys

import pytest

from bench.tests.s34_carry_over import support as S

STUB = '''import json, os, sys
with open(os.environ["S34_STUB_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
rc = int(os.environ.get("S34_STUB_" + cmd.upper() + "_RC", "0"))
if cmd == "run" and sys.argv[sys.argv.index("--arm-worktree") + 1].rstrip("/").endswith("/new"):
    rc = int(os.environ.get("S34_STUB_RUN_NEW_RC", rc))
if cmd in ("run", "smoke") and "--out" in sys.argv:
    open(sys.argv[sys.argv.index("--out") + 1], "w").write("{}")
sys.exit(rc)
'''
SHIM_UV = """#!/bin/sh
echo "uv $*" >> "$S34_SHIM_LOG"
case "$*" in
  *mlx-serve*start*)
    env | grep -E '^(APC_|[A-Za-z0-9_]*SERIAL_TEXT_APC)' | cut -d= -f1 | sort | tr '\\n' ' ' >> "$S34_APC_LOG"; echo >> "$S34_APC_LOG"
    /bin/sleep 600 </dev/null >/dev/null 2>&1 &
    echo $! > "$S34_MARK" ;;
esac
exit 0
"""
SHIM_LSOF = """#!/bin/sh
case "$*" in *TCP:8000*) ;; *) exit 1 ;; esac
[ -f "$S34_MARK" ] || exit 1
pid=$(cat "$S34_MARK")
kill -0 "$pid" 2>/dev/null || exit 1
echo "$pid"
"""
SHIM_PGREP = "#!/bin/sh\nexit 1\n"
SHIM_SLEEP = "#!/bin/sh\nexec /bin/sleep 0.05\n"
STOP = '#!/bin/sh\necho stop >> "$S34_SHIM_LOG"\n[ -f "$S34_MARK" ] && kill "$(cat "$S34_MARK")" 2>/dev/null\nrm -f "$S34_MARK"\nexit 0\n'


def _exe(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def tree(tmp_path, forks):
    assert S.SCRIPT.exists(), f"{S.SCRIPT.relative_to(S.REPO)} does not exist"
    R = tmp_path / "R"
    here = R / "benchmark" / "results" / "m76" / "carry-over-s34"
    here.mkdir(parents=True)
    (here / "requests.json").write_text('{"frozen": true}\n')
    (R / "scripts").mkdir()
    _exe(R / "scripts" / "stack_stop.sh", STOP)
    _exe(R / "runserver.sh", "#!/bin/bash\nexit 0\n")
    (R / "main_models.yaml").write_text(S.REAL_REGISTRY.read_text())
    (R / "benchmark" / "spikes").mkdir(parents=True)   # the TQ4 counter reader both arms must hold (spec v1.2 runner preflight)
    (R / "benchmark" / "spikes" / "m72_13_served_smoke.py").write_text("# fixture stand-in for the counter reader\n")
    for fork in ("mlx-vlm", "mlx-serve"):
        shutil.copytree(forks["A"] / fork, R / "src" / fork)
    S.git(["init", "-q", "-b", "main"], R)
    S.git(["add", "-A"], R)
    S.git(["commit", "-q", "-m", "old"], R)
    old = S.git(["rev-parse", "HEAD"], R)
    S.git(["checkout", "-q", "-b", "origin"], R)
    (R / "origin.txt").write_text("origin\n")
    S.git(["add", "-A"], R)
    S.git(["commit", "-q", "-m", "origin"], R)
    origin = S.git(["rev-parse", "HEAD"], R)
    S.git(["checkout", "-q", "main"], R)
    for fork in ("mlx-vlm", "mlx-serve"):
        shutil.rmtree(R / "src" / fork)
        shutil.copytree(forks["B"] / fork, R / "src" / fork)
    S.git(["add", "-A"], R)
    S.git(["commit", "-q", "-m", "forks B"], R)
    S.git(["merge", "-q", "--no-ff", "-m", "merge origin", "origin"], R)
    new = S.git(["rev-parse", "HEAD"], R)
    wts = {}
    for name, sha, fk in (("old", old, "A"), ("new", new, "B")):
        wt = tmp_path / name
        S.git(["worktree", "add", "-q", "--detach", str(wt), sha], R)
        for fork in ("mlx-vlm", "mlx-serve"):
            shutil.copytree(forks[fk] / fork, wt / "src" / fork, dirs_exist_ok=True)
        wts[name] = wt
    # layout the script reads (untracked): venv wrapper, stub instrument, .env, config.sh, shims
    (R / ".venv-bench" / "bin").mkdir(parents=True)
    _exe(R / ".venv-bench" / "bin" / "python", f'#!/bin/sh\nexec {sys.executable} "$@"\n')
    (R / "benchmark" / "bench").mkdir(parents=True, exist_ok=True)
    (R / "benchmark" / "bench" / "s34_carry_over.py").write_text(STUB)
    (R / ".env").write_text("HF_TOKEN=x\n")
    cfg = tmp_path / ".config" / "mlx_local_stack"
    cfg.mkdir(parents=True)
    (cfg / "config.sh").write_text(f'STACK_WORKDIR="{tmp_path / "work"}"\n')
    shims = tmp_path / "shims"
    shims.mkdir()
    for n, t in (("uv", SHIM_UV), ("lsof", SHIM_LSOF), ("pgrep", SHIM_PGREP), ("sleep", SHIM_SLEEP)):
        _exe(shims / n, t)
    # the copy of the script under test, with the four pre-registered constants replaced by this tree's facts
    text = S.SCRIPT.read_text()
    vlm = lambda fk: S.git(["rev-parse", "HEAD"], forks[fk] / "mlx-vlm")[:8]
    srv = lambda fk: S.git(["rev-parse", "HEAD"], forks[fk] / "mlx-serve")[:8]
    for pat, rep in ((r"^OLD_SHA_SHORT=\S+", f"OLD_SHA_SHORT={old[:9]}"), (r"^ORIGIN_SHA_SHORT=\S+", f"ORIGIN_SHA_SHORT={origin[:9]}"),
                     (r"^OLD_FORKS=\(.*\)", f"OLD_FORKS=({vlm('A')} {srv('A')})"),
                     (r"^NEW_FORKS=\(.*\)", f"NEW_FORKS=({vlm('B')} {srv('B')})")):
        text, n = re.subn(pat, rep, text, flags=re.M)
        assert n == 1, f"the runner no longer has a line matching {pat!r}: this test's constant replacement needs updating"
    # v1.3 (P3): NEW is the approved merge sha exactly. That sha cannot exist in a hermetic tree: this tree's merge stands in.
    text = re.sub(r"^NEW_SHA_FULL=\S+", f"NEW_SHA_FULL={new}", text, flags=re.M)
    script = here / "run_carry_over_s34.sh"
    script.write_text(text)
    env = {"PATH": f"{shims}:/usr/bin:/bin:/opt/homebrew/bin", "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config"),
           "S34_STUB_LOG": str(tmp_path / "stub.log"), "S34_SHIM_LOG": str(tmp_path / "shim.log"),
           "S34_APC_LOG": str(tmp_path / "apc.log"), "S34_MARK": str(tmp_path / "router.pid"),
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    yield dict(R=R, here=here, script=script, wts=wts, env=env, tmp=tmp_path, old=old, new=new, origin=origin)
    mark = tmp_path / "router.pid"
    if mark.exists():
        try:
            os.kill(int(mark.read_text()), 9)
        except (OSError, ValueError):
            pass


def _router_gone(t):
    """The lean router stand-in is not alive (v1.3 P10: the runner stops its own processes by pid; the marker file stays)."""
    m = t["tmp"] / "router.pid"
    if not m.exists():
        return True
    try:
        os.kill(int(m.read_text()), 0)
    except (OSError, ValueError):
        return True
    return False


def _run(t, args, extra_env=None, timeout=300):
    return subprocess.run(["/bin/zsh", str(t["script"]), *map(str, args)], cwd=t["R"], env={**t["env"], **(extra_env or {})},
                          capture_output=True, text=True, timeout=timeout)


def _calls(t):
    p = t["tmp"] / "stub.log"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _cmds(t):
    return [c[0] for c in _calls(t) if c]


def _go(t, extra_env=None):
    return _run(t, [t["wts"]["old"], t["wts"]["new"]], extra_env)


# ---------------------------------------------------------------------------------------------------- controls / contract
def test_runner_is_executable_and_valid_zsh_mode_100755():
    """[mode] the committed runner is executable (mode 100755) and parses under zsh."""
    assert S.SCRIPT.exists()
    assert os.access(S.SCRIPT, os.X_OK), "the runner is not executable (mode must be 100755)"
    assert subprocess.run(["/bin/zsh", "-n", str(S.SCRIPT)], capture_output=True).returncode == 0


def test_runner_positive_control_runs_old_then_new_then_compare_then_smoke_and_exits_0(tree):
    """[positive-control][contract] the test tree is valid: with every stub returning 0 the script exits 0 after, in order, OLD
    max1, OLD max2, NEW max1, NEW max2, compare (both arm files, the frozen requests), smoke; one router per phase, each stopped."""
    cp = _go(tree)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    calls = _calls(tree)
    runs = [c for c in calls if c[0] == "run"]
    assert [(os.path.basename(c[c.index("--arm-worktree") + 1].rstrip("/")), c[c.index("--phase") + 1]) for c in runs] == \
        [("old", "max1"), ("old", "max2"), ("new", "max1"), ("new", "max2")]
    cmds = [c[0] for c in calls]
    assert cmds[-2:] == ["compare", "smoke"] and cmds.count("compare") == 1
    comp = next(c for c in calls if c[0] == "compare")
    assert os.path.basename(comp[1]) == "old.json" and os.path.basename(comp[2]) == "new.json" and "--requests" in comp
    shim = (tree["tmp"] / "shim.log").read_text()
    assert shim.count("mlx-serve start") == 4, "one lean router per arm and phase"
    assert shim.count("stop") <= 1, "v1.3 P10: only the smoke stack is stopped through stack_stop.sh (lean phases stop their own pids)"
    assert _router_gone(tree), "a router stand-in survived the script"


@pytest.mark.parametrize("rc", [2, 3])
def test_runner_exits_with_compares_status_unmasked_and_skips_the_smoke(tree, rc):
    """[contract] spec: 'exits with compare's status (never masked)'. compare 2 / 3 -> the script exits 2 / 3 and runs no smoke."""
    cp = _go(tree, {"S34_STUB_COMPARE_RC": str(rc)})
    assert cp.returncode == rc, f"compare returned {rc}, the script exited {cp.returncode}\n{cp.stdout[-800:]}"
    assert "smoke" not in _cmds(tree)


def test_runner_is_nonzero_when_compare_passes_but_the_smoke_fails(tree):
    """[contract] 'exiting nonzero on any problem': compare 0 and a failing smoke is not an exit 0."""
    cp = _go(tree, {"S34_STUB_SMOKE_RC": "2"})
    assert cp.returncode != 0 and "smoke" in _cmds(tree)


@pytest.mark.parametrize("which", ["S34_STUB_RUN_RC", "S34_STUB_RUN_NEW_RC"])
@pytest.mark.parametrize("rc", [1, 2])
def test_runner_is_nonzero_and_skips_compare_when_an_arm_run_fails(tree, which, rc):
    """[contract] a failing `run` (transport rc 1, refusal rc 2) on either arm is nonzero (never compare's 0) and compare is not run."""
    cp = _go(tree, {which: str(rc), "S34_STUB_COMPARE_RC": "0"})
    assert cp.returncode != 0
    assert "compare" not in _cmds(tree) and "smoke" not in _cmds(tree)
    assert _router_gone(tree), "the router of the failed run was not stopped"


# ---------------------------------------------------------------------------------------------------- fail-closed
def test_runner_without_two_worktrees_prints_usage_and_runs_nothing(tree):
    """[fail-closed] fewer than two arguments: nonzero, a usage message, no instrument call, no router."""
    for args in ([], [tree["wts"]["old"]]):
        cp = _run(tree, args)
        assert cp.returncode != 0 and "usage" in (cp.stdout + cp.stderr).lower(), cp.stderr[-500:]
    assert _calls(tree) == [] and not (tree["tmp"] / "router.pid").exists()


def test_runner_refuses_swapped_worktrees_before_any_arm(tree):
    """[fail-closed] OLD must be the old commit and NEW the merge: the arms passed in the wrong order run nothing."""
    cp = _run(tree, [tree["wts"]["new"], tree["wts"]["old"]])
    assert cp.returncode != 0
    assert _calls(tree) == [] and not (tree["tmp"] / "router.pid").exists()


def test_runner_refuses_a_new_worktree_that_is_not_the_merge_before_any_arm(tree):
    """[fail-closed] NEW must be a merge of origin/main: the OLD worktree passed as NEW runs nothing."""
    cp = _run(tree, [tree["wts"]["old"], tree["wts"]["old"]])
    assert cp.returncode != 0 and _calls(tree) == []


def test_runner_refuses_a_nonexistent_worktree_before_any_arm(tree):
    """[fail-closed] a missing worktree runs nothing (positive control: the same tree runs when both exist)."""
    cp = _run(tree, [tree["wts"]["old"], tree["tmp"] / "does-not-exist"])
    assert cp.returncode != 0 and _calls(tree) == []


def test_runner_refuses_a_worktree_with_tracked_changes_before_any_arm(tree):
    """[fail-closed] an arm runs as it ships: a tracked change in the OLD worktree refuses."""
    (tree["wts"]["old"] / "main_models.yaml").write_text(S.REAL_REGISTRY.read_text() + "\n# local edit\n")
    cp = _go(tree)
    assert cp.returncode != 0 and _calls(tree) == []


def test_runner_refuses_when_the_frozen_requests_changed_since_their_commit(tree):
    """[fail-closed] requests.json is frozen = committed and unmodified."""
    (tree["here"] / "requests.json").write_text('{"frozen": false}\n')
    cp = _go(tree)
    assert cp.returncode != 0 and _calls(tree) == []


def test_runner_refuses_when_port_8000_is_already_owned(tree):
    """[fail-closed] a router already on :8000 (the daily driver) refuses: nothing starts, no instrument call."""
    sleeper = subprocess.Popen(["/bin/sleep", "600"])
    try:
        (tree["tmp"] / "router.pid").write_text(str(sleeper.pid))
        cp = _go(tree)
        assert cp.returncode != 0 and "run" not in _cmds(tree)
        assert "mlx-serve start" not in ((tree["tmp"] / "shim.log").read_text() if (tree["tmp"] / "shim.log").exists() else "")
    finally:
        sleeper.kill()
        sleeper.wait()


# ---------------------------------------------------------------------------------------------------- APC prefix rule
def test_runner_clears_every_apc_variable_after_env_is_loaded_P_APC(tree):
    """[APC-prefix] spec v1.2: every APC variable (any `APC_*`, any `*SERIAL_TEXT_APC*`) is cleared after `.env` is loaded. `.env`
    and the caller's environment set APC_ENABLED, APC_DISK_ENABLED, APC_NUM_BLOCKS and MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER; the
    routers the script starts must see none of them."""
    (tree["R"] / ".env").write_text("HF_TOKEN=x\nAPC_DISK_ENABLED=1\nMLX_VLM_SERIAL_TEXT_APC_BEFORE_USER=1\nAPC_NUM_BLOCKS=64\n")
    cp = _go(tree, {"APC_ENABLED": "1"})
    assert cp.returncode == 0, cp.stdout[-800:]
    seen = [ln.strip() for ln in (tree["tmp"] / "apc.log").read_text().splitlines()]
    assert len(seen) == 4 and all(ln == "" for ln in seen), f"APC variables reached a router: {seen}"


def test_runner_runs_without_any_env_file_S34_P19(tree):
    """[S34-P19] `.env` is optional, as for `runserver.sh` (a warning) and the arm builder (`p475_kv.py`, linked only when present):
    with no `.env` in the repository or either worktree the runner still runs every phase, compare and the smoke, and exits 0."""
    for p in (tree["R"] / ".env",):
        p.unlink()
    cp = _go(tree)
    assert cp.returncode == 0, f"rc {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    assert [c[0] for c in _calls(tree)][-2:] == ["compare", "smoke"]


def test_a_env_file_that_fails_to_load_launches_no_router_S34_P19(tree):
    """[S34-P19, cold read Sol P1] only OLD has a `.env` and loading it fails (its last command returns nonzero): the runner stops
    with rc 12 before that arm's router starts; no `mlx-serve start` ran."""
    (tree["R"] / ".env").unlink()
    (__import__("pathlib").Path(tree["wts"]["old"]) / ".env").write_text("HF_TOKEN=x\nfalse\n")
    cp = _go(tree)
    assert cp.returncode == 12, f"rc {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    shim = (tree["tmp"] / "shim.log").read_text() if (tree["tmp"] / "shim.log").exists() else ""
    assert "mlx-serve start" not in shim, "a router started from an environment that failed to load"
