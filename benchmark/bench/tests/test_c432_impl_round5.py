"""C432 fix round 5 (C447): the two runner defects the validation run confirmed, on toy trees (helpers: test_c432_impl_suite).

1. A parallel worker's `tmp_path`, TMPDIR and private STACK_WORKDIR lie outside the gate's clone and outside any repository
   (they were under the evidence dir, inside the clone), and are removed after the run.
2. Each lane is a process-group leader, not a new session (tests inspecting orphans / detached shells fail under a session
   leader)."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from bench.tests.test_c432_impl_suite import invoke, make_tree, observations, scheduler  # noqa: F401 -- `scheduler` is a fixture

WHERE = '''\
import os, subprocess
from bench.tests.recorder import record

def test_where(tmp_path):
    git = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=tmp_path, capture_output=True, text=True)
    record(module=__name__, tmp_path=str(tmp_path), tmpdir=os.environ.get("TMPDIR"), workdir=os.environ.get("STACK_WORKDIR"),
           docker_host=os.environ.get("DOCKER_HOST"), git_rc=git.returncode, git_top=git.stdout.strip())
'''

XDIST = '''\
from bench.tests.recorder import record

def test_xdist_origin():
    import xdist         # only the parallel lane has it (the canonical collection runs without xdist)
    record(module=__name__, xdist=xdist.__file__)
'''

PROC = '''\
import os
from bench.tests.recorder import record

def test_proc():
    record(module=__name__, pid=os.getpid(), ppid=os.getppid(), pgrp=os.getpgrp(), sid=os.getsid(0))
'''


def _inside_a_repository(path):
    path = Path(os.path.realpath(path))
    return any((p / ".git").exists() for p in (path, *path.parents))


def test_parallel_tmp_and_private_dirs_are_outside_the_clone_and_any_repository(tmp_path, scheduler):  # noqa: F811
    bench = make_tree(tmp_path, {"test_where_par.py": WHERE}, approve=["test_where_par.py"])
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)      # the toy root is the gate's clone
    result = invoke(bench, scheduler)          # TMPDIR of the gate process = <clone>/tmp (inside the clone)
    assert result["rc"] == 0 and result["receipt"]["verdict"] == "PASS", (result["receipt"]["problems"], result["out"][-3000:])
    (row,) = [r for r in observations(bench) if r["module"].endswith("test_where_par")]
    clone = Path(os.path.realpath(tmp_path))
    for key in ("tmp_path", "tmpdir", "workdir"):
        path = Path(os.path.realpath(row[key]))
        assert not path.is_relative_to(clone), (key, path)
        assert not _inside_a_repository(path), (key, path)
    assert row["git_rc"] != 0, row["git_top"]                  # git sees no repository from a worker's tmp_path
    assert not Path(row["docker_host"][len("unix://"):]).is_relative_to(clone)
    # Removed after the run, like the evidence-dir copy was with the scratch clone.
    for key in ("tmp_path", "tmpdir", "workdir"):
        assert not Path(row[key]).exists(), (key, row[key])


def test_the_lock_installed_scheduler_is_outside_the_clone_and_removed(tmp_path):
    """The gate installs xdist / execnet from the lock (MLX_STACK_GATE_PARALLEL_LOCK); the install is a work dir of the lane
    too: inside the clone, tests measuring repo-local module closures count it (test_p311_closure, test_p371_closures)."""
    bench = make_tree(tmp_path, {"test_xdist_par.py": XDIST}, approve=["test_xdist_par.py"])
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    lock = Path(__file__).resolve().parents[2] / "requirements-stack-gate.lock"
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv unavailable: the gate's lock install cannot run")
    path = os.pathsep.join([str(tmp_path / "bin"), str(Path(sys.executable).parent), str(Path(uv).parent), os.defpath])
    result = invoke(bench, None, extra_env={"MLX_STACK_GATE_PARALLEL_LOCK": str(lock), "PATH": path})
    assert result["rc"] == 0 and result["receipt"]["verdict"] == "PASS", (result["receipt"]["problems"], result["out"][-3000:])
    (row,) = [r for r in observations(bench) if r["module"].endswith("test_xdist_par")]
    origin = Path(os.path.realpath(row["xdist"]))
    assert not origin.is_relative_to(os.path.realpath(tmp_path)) and not _inside_a_repository(origin), origin
    assert not origin.exists()
    assert (result["evidence"] / "parallel-install.log").is_file()      # the diagnostic stays in the evidence dir


def test_each_lane_leads_its_process_group_but_not_a_new_session(tmp_path, scheduler):  # noqa: F811
    bench = make_tree(tmp_path, {"test_proc_par.py": PROC, "test_proc_ser.py": PROC}, approve=["test_proc_par.py"])
    result = invoke(bench, scheduler)          # the gate (stack_suite main) is itself started as a session leader
    assert result["rc"] == 0 and result["receipt"]["verdict"] == "PASS", (result["receipt"]["problems"], result["out"][-3000:])
    rows = {r["module"].rsplit(".", 1)[1]: r for r in observations(bench)}
    serial, worker = rows["test_proc_ser"], rows["test_proc_par"]
    # Serial lane: the pytest process is the lane, leads its own group, stays in the gate's session (the gate is its parent).
    assert serial["pgrp"] == serial["pid"], json.dumps(serial)
    assert serial["sid"] != serial["pid"] and serial["sid"] == serial["ppid"], json.dumps(serial)
    # Parallel lane: the worker is in its controller's group (the lane), same session as the gate, never a session leader.
    assert worker["pgrp"] == worker["ppid"] and worker["pgrp"] != worker["pid"], json.dumps(worker)
    assert worker["sid"] == serial["sid"] and worker["sid"] != worker["pgrp"], json.dumps(worker)
