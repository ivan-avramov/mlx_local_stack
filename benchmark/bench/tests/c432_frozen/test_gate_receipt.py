"""C432 §Design 5, 7, 8: the gate step's configuration, process sweeping, and the receipt - `bench.local_gate` driven with a fake
runner that runs the real `bench.stack_suite` on a toy repository (no venv, no network)."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from bench import local_gate as G
from bench.tests.c432_frozen import toy

PLAIN = "import time\n\ndef test_a():\n    time.sleep(0.3)\n\ndef test_b():\n    pass\n"
FAIL = "def test_planted_failure():\n    assert False, 'planted'\n"
N_PAR = 20


# --------------------------------------------------------------------------- Design 5: the step sets the worker count
def test_the_pytest_step_sets_the_worker_count_explicitly_whatever_the_callers_environment(tmp_path, monkeypatch):
    """[new] Design 5: never inherited — the same explicit positive integer whether the caller has none, '1' or '2'."""
    values = []
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    for caller in (None, "1", "2"):
        if caller is None:
            monkeypatch.delenv(toy.WORKERS_ENV, raising=False)
        else:
            monkeypatch.setenv(toy.WORKERS_ENV, caller)
        (step,) = [s for s in G.steps_for("stack", tmp_path, None, pushed_base="1" * 40) if s.name == "pytest"]
        values.append(step.env.get(toy.WORKERS_ENV))
    assert all(isinstance(v, str) and v.isdigit() and int(v) >= 2 for v in values), values
    assert len(set(values)) == 1


# --------------------------------------------------------------------------- Design 7: own process group, sweep
CHILDREN = textwrap.dedent('''\
    import os, subprocess, sys, time
    mode = sys.argv[1]
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    same = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(40)"], **kw)
    gone = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(40)"], start_new_session=True, **kw)
    print(os.getpgrp(), os.getsid(0), same.pid, gone.pid, flush=True)
    if mode == "linger":
        time.sleep(0.5)
    sys.exit(3)
''')


@pytest.mark.parametrize("mode", ["linger", "orphan"])
def test_the_gate_sweeps_every_surviving_descendant_and_keeps_the_exit_code(tmp_path, mode):
    """[new] Design 7 (delivery 4: the candidate's interface -- the step carries a run token, `local_gate.run` sweeps by it
    before the lock is released): every descendant that inherited the token (same group, detached session, parent already
    exited) is killed and recorded; the step's exit code is preserved."""
    script = tmp_path / "children.py"
    script.write_text(CHILDREN)
    token = "c432" + mode + "0" * 20
    pids = []
    try:
        rc, out = G._real_runner([sys.executable, str(script), mode], str(tmp_path), {G.STACK_RUN_TOKEN_ENV: token})
        pgrp, sid, *pids = [int(x) for x in out.split()[:4]]
        assert rc == 3
        swept = G._real_sweep(token)
        assert {s.get("pid") for s in swept} >= set(pids), swept
        assert toy.wait_dead(pids, grace=3.0) == []
    finally:
        for pid in pids:
            if toy.pid_alive(pid):
                os.kill(pid, signal.SIGKILL)


SESSION_PROBE = ("import json, os\nfrom pathlib import Path\n\ndef test_where_am_i():\n"
                 "    Path(os.environ['C432_ROOT'], 'sess-' + Path(__file__).stem).write_text(\n"
                 "        json.dumps(dict(pid=os.getpid(), ppid=os.getppid(), sid=os.getsid(0), pgrp=os.getpgrp())))\n")


def test_each_lane_runs_in_its_own_session_apart_from_the_gate(tmp_path, scheduler, daemon):
    """[new] Design 7, amended in delivery 8 to C447: each lane's pytest leads its own PROCESS GROUP and is NOT a session leader
    (a session leader broke real process tests). The serial lane's process is its own group leader; the parallel lane's workers
    share their controller's group, which the controller leads; the two groups differ and share the gate's session."""
    bench = toy.make_tree(tmp_path, {"ss/test_par.py": SESSION_PROBE, "ss/test_ser.py": SESSION_PROBE, "ss/__init__.py": ""})
    toy.approve(bench, "ss/test_par.py")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-1500:]
    par = json.loads((tmp_path / "sess-test_par").read_text())
    ser = json.loads((tmp_path / "sess-test_ser").read_text())
    assert ser["pgrp"] == ser["pid"] and ser["sid"] != ser["pid"]          # a group leader, not a session leader
    assert par["pgrp"] == par["ppid"] != par["pid"] and par["sid"] != par["ppid"]
    assert par["pgrp"] != ser["pgrp"]
    assert par["sid"] == ser["sid"]                                        # the gate's own session


# --------------------------------------------------------------------------- Design 8: receipt through a real toy gate run
def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout.strip()


def flat(doc, prefix=""):
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield from flat(v, f"{prefix}.{k}".lower())
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from flat(v, f"{prefix}[{i}]")
    else:
        yield prefix, doc


def find(doc, word):
    return [(k, v) for k, v in flat(doc) if word in k]


class ToyRunner:
    """Run the stack step for real on the toy clone; fake everything that needs a venv or network."""

    def __init__(self, daemon, scheduler, aftermath=None):
        self.daemon, self.scheduler, self.aftermath, self.root = daemon, scheduler, aftermath, None

    def __call__(self, argv, cwd, env):
        if "bench.stack_suite" not in argv:
            if "import mlx_vlm, mlx_serve" in " ".join(argv):
                return 0, f"{cwd}/src/mlx-vlm/mlx_vlm/__init__.py {cwd}/src/mlx-serve/src/mlx_serve/__init__.py"
            xml = next((a.split("=", 1)[1] for a in argv if a.startswith("--junitxml=")), None)
            if xml:   # the BFCL modules' own step (its environment is faked): one passing case per module it was given
                cases = "".join(f'<testcase classname="benchmark.{a[:-3].replace("/", ".")}" name="test_toy"/>'
                                for a in argv if a.startswith("bench/tests/test_") and a.endswith(".py"))
                Path(xml).write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
            return 0, ""
        merged = {k: v for k, v in {**os.environ, **env}.items() if v is not None}
        merged.pop(G.STACK_PARALLEL_LOCK_ENV, None)
        bench = Path(cwd)
        merged.update(PYTHONPATH=os.pathsep.join(filter(None, [str(self.scheduler or ""), str(bench)])),
                      C432_ROOT=str(self.root), C432_REAL_WD=merged["STACK_WORKDIR"], DOCKER_HOST=self.daemon.host,
                      PYTHONDONTWRITEBYTECODE="1", PATH=str(toy.FAKEBIN) + os.pathsep + merged.get("PATH", ""))
        rest = argv[argv.index("bench.stack_suite") + 1:]
        r = subprocess.run([sys.executable, "-m", "bench.stack_suite", *rest], cwd=cwd, env=merged, capture_output=True,
                           text=True, stdin=subprocess.DEVNULL, timeout=420)
        if self.aftermath:
            self.aftermath(Path(cwd).parent)
        return r.returncode, r.stdout + r.stderr


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def gate_toy(tmp_path, monkeypatch, daemon, scheduler, files, approved, *, aftermath=None):
    """Commit the toy stack as a live repository and run `G.run('stack', ...)` over it. Returns (receipt path, doc, observer rows)."""
    tree = tmp_path / "tree"
    tree.mkdir()
    bench = toy.make_tree(tree, files)
    toy.approve(bench, *approved)
    live = tmp_path / "live"
    live.mkdir()
    shutil.copytree(bench, live / "benchmark", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(tree / "pyproject.toml", live / "pyproject.toml")
    _git(live, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
        _git(live, "config", k, v)
    _git(live, "remote", "add", "origin", "git@github.com:ivan-avramov/mlx_local_stack")
    _git(live, "add", "-A")
    _git(live, "commit", "-q", "-m", "toy")
    _git(live, "update-ref", "refs/remotes/origin/main", "HEAD")
    sha = _git(live, "rev-parse", "HEAD")
    baselines = tmp_path / "baselines"
    baselines.mkdir()
    (baselines / "stack.skips.txt").write_text("")
    monkeypatch.setenv("STACK_WORKDIR", str(tree / "work"))
    monkeypatch.setattr(G, "_submodules", lambda scratch, live: None)
    runner = ToyRunner(daemon, scheduler, aftermath)
    runner.root = tree
    path = G.run("stack", sha, live=live, gate_dir=tmp_path / "gate", baselines=baselines, runner=runner, busy=lambda: [],
                 dirty=lambda s, a: False, artifacts=lambda d: True)
    return Path(path), json.loads(Path(path).read_text()), toy.items(tree), live, sha


def widened(n=N_PAR):
    files = {f"rc/test_p{i}.py": PLAIN for i in range(n)}
    files.update({"rc/test_s.py": PLAIN, "rc/__init__.py": ""})
    return files, [k for k in files if k.startswith("rc/test_p")]


def test_a_widened_pass_receipt_records_what_ran_and_how(tmp_path, monkeypatch, daemon, scheduler):
    """[new] Design 8: observed worker count, classification hash, executed runner hash, per-lane wall time, fence configuration,
    Docker outage windows (none here), and the lane manifest kept beside the receipt."""
    files, approved = widened()
    path, doc, rows, live, sha = gate_toy(tmp_path, monkeypatch, daemon, scheduler, files, approved)
    assert doc["verdict"] == "PASS", doc["problems"]
    seen = {r["wid"] for r in rows if r["worker"]}
    assert seen and any(v == len(seen) for _k, v in find(doc, "worker")), (len(seen), find(doc, "worker"))
    assert any(isinstance(v, str) and len(v) >= 16 for _k, v in find(doc, "classif"))
    # The executed runner's hash is the combined digest over the four runner files of the clone (the candidate's recipe; the
    # specification allows it): sha256 of the sorted JSON map file -> sha256(file), computed here from the committed files.
    files = {n: hashlib.sha256(subprocess.run(["git", "-C", str(live), "show", f"{sha}:benchmark/bench/{n}"],
                                              capture_output=True, check=True).stdout).hexdigest()
             for n in G.STACK_RUNNER_FILES}
    runner_hash = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    assert any(isinstance(v, str) and runner_hash in v for _k, v in find(doc, "runner")), find(doc, "runner")
    lane_times = [v for _k, v in find(doc, "lane") if isinstance(v, (int, float)) and not isinstance(v, bool)]
    assert len(lane_times) >= 2 and all(t >= 0 for t in lane_times)
    assert find(doc, "worker_setup")        # delivery 7 (C443): the fence configuration became the plain worker setup
    assert find(doc, "docker")
    side = [p for p in path.parent.iterdir() if p.name.startswith(path.stem) and "lane" in p.name and p != path]
    assert side, sorted(p.name for p in path.parent.iterdir())


def test_the_classification_hash_follows_the_approvals(tmp_path, monkeypatch, daemon, scheduler):
    """[new] Design 8: a different approved set records a different classification hash."""
    files, approved = widened(6)
    docs = []
    for i, subset in enumerate((approved, approved[:3])):
        sub = tmp_path / f"r{i}"
        sub.mkdir()
        docs.append(gate_toy(sub, monkeypatch, daemon, scheduler, files, subset)[1])
    a, b = ([v for _k, v in find(d, "classif") if isinstance(v, str)] for d in docs)
    assert a and b and a != b


def test_a_widened_pass_without_its_lane_evidence_is_not_a_pass(tmp_path, monkeypatch, daemon, scheduler):
    """[new] Design 8: a widened PASS requires the evidence; deleting the manifest after the run turns it into a FAIL."""
    def strip(scratch):
        for p in (scratch / ".gate-junit.stack-suite").glob(toy.LANE_MANIFEST_GLOB):
            p.unlink()

    files, approved = widened(6)
    _p, doc, *_ = gate_toy(tmp_path, monkeypatch, daemon, scheduler, files, approved, aftermath=strip)
    assert doc["verdict"] == "FAIL"


def test_a_failed_widened_run_keeps_diagnostics_for_every_worker_id(tmp_path, monkeypatch, daemon, scheduler):
    """[repro] today only `gw0`-`gw3` manifests are kept; Design 6: diagnostics for every worker id and every lane."""
    files, approved = widened()
    files["rc/test_p0.py"] = PLAIN + FAIL
    path, doc, rows, *_ = gate_toy(tmp_path, monkeypatch, daemon, scheduler, files, approved)
    assert doc["verdict"] == "FAIL"
    seen = {r["wid"] for r in rows if r["worker"]}
    assert seen
    kept = " ".join(doc["failure_artifacts"])
    for wid in seen:
        assert wid in kept, (wid, doc["failure_artifacts"])
    assert any("serial" in a for a in doc["failure_artifacts"])
