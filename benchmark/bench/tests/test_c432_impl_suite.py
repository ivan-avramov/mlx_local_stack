"""C432: the two-lane stack suite, end to end, on toy trees (nested pytest + xdist in a scratch copy of `bench/`).

Each test builds `<tmp>/benchmark/bench` (the runner, no real tests), toy modules under `bench/tests/`, and a lane policy
approving some of them (own file hash + the shared-input fingerprint); then runs `python -m bench.stack_suite` there and reads
its evidence."""

from collections import Counter
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from bench import stack_lanes, stack_suite

BENCH = Path(__file__).resolve().parents[2]

OUTCOMES = '''\
import pytest

@pytest.fixture
def broken():
    raise RuntimeError("setup broke")

@pytest.fixture
def leaky():
    yield
    raise RuntimeError("teardown broke")

def test_pass():
    pass

@pytest.mark.parametrize("v", [1, 2], ids=["one space", "two::parts"])
def test_param(v):
    assert v

def test_fail():
    assert 1 == 2

def test_setup_error(broken):
    pass

def test_fail_and_teardown(leaky):
    assert 0

@pytest.mark.skip(reason="toy skip")
def test_skip():
    pass

def test_inline_skip():
    pytest.skip("inline toy skip")

@pytest.mark.xfail(reason="toy xfail")
def test_xfail():
    assert 0

@pytest.mark.xfail(reason="toy xpass")
def test_xpass():
    pass

@pytest.mark.xfail(strict=True, reason="toy strict")
def test_xpass_strict():
    pass
'''

RECORD = '''\
import json, os
from pathlib import Path

OBS = Path(os.environ["C432_OBS"])

def record(**kw):
    with (OBS / f"{os.getpid()}.jsonl").open("a") as f:
        f.write(json.dumps(kw) + "\\n")
'''

PASSES = '''\
import os
from bench.tests.recorder import record

def test_where():
    record(module=__name__, workdir=os.environ.get("STACK_WORKDIR"), tmpdir=os.environ.get("TMPDIR"),
           docker_host=os.environ.get("DOCKER_HOST"))

def test_more():
    pass
'''

SERIAL = '''\
import os
from pathlib import Path
from bench.tests.recorder import OBS, record

def test_serial_sees_no_worker():
    alive = []
    for path in OBS.glob("*.jsonl"):
        pid = int(path.stem)
        if pid == os.getpid():
            continue
        try:
            os.kill(pid, 0)
            alive.append(pid)
        except ProcessLookupError:
            pass
    record(module=__name__, alive=alive)
    assert not alive
'''

MODULE_SKIP = 'import pytest\npytest.skip("toy module skip", allow_module_level=True)\n'

FAKE_DOCKER = '''#!/bin/sh
state="$C432_DOCKER_STATE"
if [ -f "$state/down" ]; then echo "Cannot connect to the Docker daemon" >&2; exit 1; fi
echo "29.0.0"
'''


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    """The xdist / execnet the parallel lane needs: this interpreter's, else the pinned lock installed into a scratch target."""
    if all(find_spec(name) is not None for name in ("xdist", "execnet")):
        return None
    target = tmp_path_factory.mktemp("c432-scheduler")
    subprocess.run(["uv", "pip", "install", "--no-deps", "--python", sys.executable, "--target", str(target), "-r",
                    str(BENCH / "requirements-stack-gate.lock")], check=True, timeout=120, capture_output=True)
    return target


def write(tests, rel, text):
    path = tests / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    for parent in path.parents:
        (parent / "__init__.py").touch()
        if parent == tests:
            break
    path.write_text(text)


def make_tree(root, files, *, approve=(), serial=None, workers=2):
    bench = root / "benchmark"
    shutil.copytree(BENCH / "bench", bench / "bench", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copyfile(BENCH.parent / "pyproject.toml", root / "pyproject.toml")
    tests = bench / "bench/tests"
    tests.mkdir()
    (tests / "__init__.py").touch()
    write(tests, "recorder.py", RECORD)
    for rel, text in files.items():
        write(tests, rel, text)
    policy(bench, approve=approve, serial=serial, workers=workers)
    for name in ("home", "tmp", "work", "obs", "out", "dockerstate", "bin"):
        (root / name).mkdir()
    fake = root / "bin/docker"
    fake.write_text(FAKE_DOCKER)
    fake.chmod(0o755)
    return bench


def policy(bench, *, approve=(), serial=None, workers=2, seconds=None, split=None):
    """The toy lane policy, ready: `approve` approved by their file hashes, the shared-input fingerprint recorded now."""
    doc = dict(version=stack_lanes.POLICY_VERSION, workers=workers, max_workers=8, serial_warn_seconds=3600, seed=[],
               serial=serial or {}, approved={})
    stack_lanes.approve(doc, [f"bench/tests/{rel}" for rel in approve], reason="toy approval", by="test", bench=bench)
    for rel in approve:
        doc["approved"][f"bench/tests/{rel}"]["seconds"] = (seconds or {}).get(rel, 1.0)
    for rel, chunks in (split or {}).items():
        doc["approved"][f"bench/tests/{rel}"]["split"] = dict(chunks=chunks, basis="toy")
    stack_lanes.refresh_shared(doc, by="test", bench=bench)
    (bench / "bench" / stack_lanes.POLICY_NAME).write_text(stack_lanes.dump_policy(doc))


def invoke(bench, scheduler, *, workers="2", docker=True, required=False, extra_env=None, timeout=180, extra_args=(),
           report=None, entry=None):
    """`entry`: Python source run with `-c` in place of `-m bench.stack_suite` (it calls `stack_suite.main`)."""
    root = bench.parent
    path = [str(Path(sys.executable).parent), os.defpath, "/usr/sbin", "/sbin"]
    if docker:
        path.insert(0, str(root / "bin"))
    env = {"PATH": os.pathsep.join(path), "PYTHONPATH": os.pathsep.join(([str(scheduler)] if scheduler else []) + [str(bench)]),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "HOME": str(root / "home"), "TMPDIR": str(root / "tmp"),
           "STACK_WORKDIR": str(root / "work"), "GIT_CEILING_DIRECTORIES": str(root), "C432_OBS": str(root / "obs"),
           "C432_REAL_WORKDIR": str(root / "work"), "C432_DOCKER_STATE": str(root / "dockerstate"),
           **(extra_env or {})}
    if workers is not None:
        env["MLX_STACK_GATE_WORKERS"] = workers
    if required:
        env["MLX_STACK_GATE_DOCKER"] = "required"
    report = report or root / "out/.gate-junit.xml"
    cmd = [sys.executable, *(["-c", entry] if entry else ["-m", "bench.stack_suite"]), "-q", "-p", "no:cacheprovider",
           f"--junitxml={report}", *extra_args, "bench/tests/"]
    with subprocess.Popen(cmd, cwd=bench, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True, text=True) as child:
        try:
            out, _ = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            raise
    evidence = report.with_suffix(".stack-suite")
    receipt = json.loads((evidence / "suite-receipt.json").read_text()) if (evidence / "suite-receipt.json").is_file() else None
    lanes = json.loads((evidence / "lanes.json").read_text()) if (evidence / "lanes.json").is_file() else None
    return dict(rc=child.returncode, out=out, receipt=receipt, lanes=lanes, junit=report, evidence=evidence, env=env)


def plain_serial(bench, env):
    """The reference: one plain pytest process over the same tree (today's serial gate)."""
    report = bench.parent / "out/plain.xml"
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", "bench/tests/"],
                         cwd=bench, env=env, capture_output=True, text=True, timeout=180)
    return run.returncode, report


def junit_outcomes(path):
    out = Counter()
    for case in ET.parse(path).iter("testcase"):
        kids = tuple((k.tag, k.get("type"), k.get("message")) for k in case if k.tag in ("failure", "error", "skipped"))
        out[case.get("classname"), case.get("name"), kids] += 1
    return out


def observations(bench):
    rows = []
    for path in (bench.parent / "obs").glob("*.jsonl"):
        rows += [dict(json.loads(line), pid=int(path.stem)) for line in path.read_text().splitlines()]
    return rows


# ------------------------------------------------------------------ outcome parity (AC1 / AC5 in miniature)
def test_two_lanes_report_every_outcome_exactly_as_the_serial_run(tmp_path, scheduler):
    files = {"test_outcomes_par.py": OUTCOMES, "test_passes_par.py": PASSES, "test_outcomes_ser.py": OUTCOMES,
             "test_serial_last.py": SERIAL, "test_skipped_par.py": MODULE_SKIP, "test_skipped_ser.py": MODULE_SKIP}
    bench = make_tree(tmp_path, files, approve=["test_outcomes_par.py", "test_passes_par.py", "test_skipped_par.py"])
    result = invoke(bench, scheduler)
    receipt, lanes = result["receipt"], result["lanes"]
    assert result["rc"] == 1, result["out"]
    assert receipt["verdict"] == "FAIL" and not receipt["problems"], receipt["problems"]
    # Both lanes ran to completion; the parallel lane's failures did not stop the serial lane.
    assert receipt["lanes"]["parallel"]["modules"] == 3 and receipt["lanes"]["serial"]["modules"] == 3
    assert receipt["xdist_workers"] == 2 and receipt["worker_budget"] == 2
    rows = lanes["modules"]
    assert {f.rsplit("/", 1)[1]: r["lane"] for f, r in rows.items()} == {
        "test_outcomes_par.py": "parallel", "test_passes_par.py": "parallel", "test_skipped_par.py": "parallel",
        "test_outcomes_ser.py": "serial", "test_serial_last.py": "serial", "test_skipped_ser.py": "serial"}
    assert rows["bench/tests/test_outcomes_ser.py"]["reason"] == "unclassified"
    assert rows["bench/tests/test_outcomes_par.py"]["worker"] in ("gw0", "gw1")
    # Every failure kind is in the merged JUnit exactly as a plain serial pytest run reports it.
    rc, plain = plain_serial(bench, result["env"])
    assert rc == 1
    assert junit_outcomes(result["junit"]) == junit_outcomes(plain)
    kinds = Counter(r["kind"] for r in lanes["reports"] if r["nodeid"].endswith(("_par.py::test_xpass_strict",
                                                                                 "_par.py::test_xpass", "_par.py::test_xfail"))
                    and r["phase"] == "call")
    assert kinds == Counter({"xpass_strict": 1, "xpassed": 1, "xfailed": 1})
    reasons = {r["nodeid"].rsplit("::", 1)[1]: r["skip_reason"] for r in lanes["reports"]
               if r["skip_reason"] and "_par.py" in r["nodeid"]}
    assert reasons["test_skip"] == "Skipped: toy skip" and reasons["test_inline_skip"] == "Skipped: inline toy skip"
    assert sorted(r for _n, r in lanes["collection_skips"]) == ["Skipped: toy module skip"] * 2
    # Lanes never overlap: the serial module saw no live worker.
    serial_rows = [r for r in observations(bench) if r["module"].endswith("test_serial_last")]
    assert serial_rows and serial_rows[0]["alive"] == []
    assert {"FAIL" in result["out"], "test_fail" in " ".join(receipt["failed_tests"])} == {True}


def test_workers_get_private_workdir_tmpdir_and_a_refusing_docker_host(tmp_path, scheduler):
    bench = make_tree(tmp_path, {"test_passes_par.py": PASSES}, approve=["test_passes_par.py"])
    result = invoke(bench, scheduler)
    assert result["rc"] == 0, result["out"]
    (row,) = [r for r in observations(bench) if r["module"].endswith("test_passes_par")]
    evidence = result["evidence"]
    # Fix round 5: private, and outside the clone (no longer under the evidence dir; test_c432_impl_round5 checks repositories).
    assert Path(row["workdir"]).name == "workdir" and Path(row["workdir"]) != tmp_path / "work"
    assert not Path(os.path.realpath(row["workdir"])).is_relative_to(os.path.realpath(tmp_path))
    assert not Path(os.path.realpath(row["tmpdir"])).is_relative_to(os.path.realpath(tmp_path))
    assert row["docker_host"].startswith("unix://") and not Path(row["docker_host"][7:]).exists()
    setup = result["receipt"]["worker_setup"]
    assert "private" in setup["workdir"] and "never created" in setup["docker_host"] and "C443" in setup["enforcement"]
    assert result["receipt"]["verdict"] == "PASS" and result["junit"].is_file()
    assert not (evidence / "fence").exists()          # C443: no shims, no children's sitecustomize


SHARED_INPUTS = '''\
import os, socket, subprocess, sys
from pathlib import Path

WD = Path(os.environ["STACK_WORKDIR"])

def test_reads_the_corpus():
    assert (WD / "polyglot-benchmark" / "x.txt").read_text() == "corpus"

def test_reads_the_install():
    assert (WD / "opencode-2.0.20" / "bin" / "opencode").read_text() == "#!/bin/sh\\n"

def test_runs_children_and_binds_ports_unfenced():
    subprocess.run([sys.executable, "-c", "print(1)"], check=True, capture_output=True)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.close()
'''


def test_workers_read_the_two_shared_inputs_through_their_private_workdir(tmp_path, scheduler):
    """C437 (reads stay allowed) under C443 (no run-time enforcement): the polyglot corpus and the bench-owned opencode
    install are reachable read-side from a worker's private workdir; ordinary children and port-0 binds just work."""
    bench = make_tree(tmp_path, {"test_inputs_par.py": SHARED_INPUTS}, approve=["test_inputs_par.py"])
    (tmp_path / "work/polyglot-benchmark").mkdir()
    (tmp_path / "work/polyglot-benchmark/x.txt").write_text("corpus")
    (tmp_path / "work/opencode-2.0.20/bin").mkdir(parents=True)
    (tmp_path / "work/opencode-2.0.20/bin/opencode").write_text("#!/bin/sh\n")
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-3000:])
    assert receipt["worker_setup"]["shared_inputs"] == ["opencode-2.0.20", "polyglot-benchmark"]
    assert result["lanes"]["modules"]["bench/tests/test_inputs_par.py"]["lane"] == "parallel"


SPLITTABLE = '''\
import os, time
from bench.tests.recorder import record

def _t(i):
    time.sleep(0.4)
    record(module=__name__, test=i, worker=os.environ.get("PYTEST_XDIST_WORKER"))

def test_0(): _t(0)
def test_1(): _t(1)
def test_2(): _t(2)
def test_3(): _t(3)
def test_4(): _t(4)
def test_5(): _t(5)
'''


def test_a_module_marked_splittable_runs_in_its_recorded_chunks_and_no_other_module_is_split(tmp_path, scheduler):
    """rulings.md: a splittable module (independent tests) is dispatched in its recorded contiguous chunks; every other module
    stays one scheduling unit; outcomes as the serial run reports them."""
    files = {"test_split_par.py": SPLITTABLE, "test_whole_par.py": SPLITTABLE}
    bench = make_tree(tmp_path, files, workers=3)
    policy(bench, approve=list(files), workers=3, split={"test_split_par.py": 3})
    result = invoke(bench, scheduler, workers="3")
    receipt, lanes = result["receipt"], result["lanes"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-3000:])
    rows = observations(bench)
    split_workers = {r["worker"] for r in rows if r["module"].endswith("test_split_par")}
    whole_workers = {r["worker"] for r in rows if r["module"].endswith("test_whole_par")}
    assert len(split_workers) >= 2 and len(whole_workers) == 1
    chunks = receipt["split"]["bench/tests/test_split_par.py"]
    assert [len(c) for c in chunks] == [2, 2, 2]                       # contiguous, canonical order
    assert [n.rsplit("::", 1)[1] for c in chunks for n in c] == [f"test_{i}" for i in range(6)]
    assert lanes["modules"]["bench/tests/test_split_par.py"]["split"] == 3
    rc, plain = plain_serial(bench, result["env"])
    assert rc == 0 and junit_outcomes(result["junit"]) == junit_outcomes(plain)


FORCE_EXIT = '''\
import pytest

@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if not session.config.option.collectonly and any(i.name == "test_victim" for i in session.items):
        session.exitstatus = 1      # a session-level failure no test report carries
'''


@pytest.mark.parametrize("lane", ["serial", "parallel"])
def test_a_session_level_failure_with_every_report_green_is_incomplete(tmp_path, scheduler, lane):
    """Ledger row 1: the serial run exits 1 here; a lane exit without a failed report is INCOMPLETE, never a PASS."""
    files = {"conftest.py": FORCE_EXIT, "test_victim.py": "def test_victim():\n    pass\n",
             "test_other.py": "def test_other():\n    pass\n"}
    bench = make_tree(tmp_path, files, approve=["test_victim.py", "test_other.py"] if lane == "parallel" else ())
    result = invoke(bench, scheduler)
    rc, _plain = plain_serial(bench, result["env"])
    assert rc == 1
    receipt = result["receipt"]
    assert result["rc"] == 1 and receipt["verdict"] == "INCOMPLETE", (receipt["problems"], result["out"][-2000:])
    assert any("no failed report" in p for p in receipt["problems"]), receipt["problems"]
    assert not result["junit"].exists()
    exits = result["lanes"]["lane_exits"]
    if lane == "parallel":
        # Every worker collects every parallel item (`loadfile`), so each worker session holds the victim and exits 1.
        assert set(exits["parallel"]["workers"]) == {"gw0", "gw1"} and set(exits["parallel"]["workers"].values()) == {1}
        assert exits["parallel"]["rc"] == 0        # the xdist controller's own exit status does not carry it
    else:
        assert exits["serial"]["rc"] == 1
    assert {r["lane"] for r in result["lanes"]["reports"]} == {lane}


# ------------------------------------------------------------------ membership (Design 2, two-level approvals)
USES_HELPER = "from bench.tests.helper_c432 import VALUE\n\ndef test_v():\n    assert VALUE\n"


def test_a_changed_module_runs_that_module_serial_and_the_rest_stays_parallel(tmp_path, scheduler):
    files = {"helper_c432.py": "VALUE = 1\n", "test_uses_helper.py": USES_HELPER, "test_other_par.py": PASSES}
    bench = make_tree(tmp_path, files, approve=["test_uses_helper.py", "test_other_par.py"])
    (bench / "bench/tests/test_uses_helper.py").write_text(USES_HELPER + "\n# edited after approval\n")
    result = invoke(bench, scheduler)
    assert result["rc"] == 0, result["out"]
    rows = result["lanes"]["modules"]
    assert rows["bench/tests/test_uses_helper.py"]["lane"] == "serial" and rows["bench/tests/test_uses_helper.py"]["stale"]
    assert rows["bench/tests/test_other_par.py"]["lane"] == "parallel"
    assert result["receipt"]["stale_approvals"] == ["bench/tests/test_uses_helper.py"]
    assert any("stale" in w for w in result["receipt"]["warnings"])
    assert result["receipt"]["shared_inputs"]["current"] is True


def test_a_changed_shared_helper_runs_every_approved_module_serial_until_refreshed(tmp_path, scheduler):
    files = {"helper_c432.py": "VALUE = 1\n", "test_uses_helper.py": USES_HELPER, "test_other_par.py": PASSES}
    bench = make_tree(tmp_path, files, approve=["test_uses_helper.py", "test_other_par.py"])
    (bench / "bench/tests/helper_c432.py").write_text("VALUE = 2\n")
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 0 and receipt["mode"] == "serial", (receipt["problems"], result["out"][-2000:])
    assert {r["lane"] for r in result["lanes"]["modules"].values()} == {"serial"}
    assert all(result["lanes"]["modules"][f"bench/tests/{m}"]["shared_stale"] for m in ("test_uses_helper.py", "test_other_par.py"))
    assert receipt["shared_inputs"]["current"] is False and any("refresh-shared" in w for w in receipt["warnings"])
    assert receipt["stale_approvals"] == []
    # One reviewed command refreshes the fingerprint; the approvals are current again.
    assert stack_lanes.main(["--bench", str(bench), "refresh-shared", "--by", "test"]) == 0
    shutil.rmtree(result["evidence"])
    result["junit"].unlink()
    again = invoke(bench, scheduler)
    assert again["rc"] == 0 and again["receipt"]["mode"] == "parallel", again["receipt"]["problems"]
    assert again["lanes"]["modules"]["bench/tests/test_uses_helper.py"]["lane"] == "parallel"


def test_a_quarantined_module_runs_serial_and_the_receipt_records_the_quarantine(tmp_path, scheduler):
    files = {"test_passes_par.py": PASSES, "test_other_par.py": "def test_o():\n    pass\n"}
    bench = make_tree(tmp_path, files, approve=list(files))
    listed = tmp_path / stack_lanes.QUARANTINE_NAME
    stack_lanes.add_quarantine(listed, ["bench/tests/test_passes_par.py"], dict(id="ref-x", sha="a" * 40, at="t"))
    result = invoke(bench, scheduler, extra_env={stack_suite.QUARANTINE_ENV: str(listed)})
    receipt, rows = result["receipt"], result["lanes"]["modules"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-2000:])
    assert rows["bench/tests/test_passes_par.py"]["lane"] == "serial" and rows["bench/tests/test_passes_par.py"]["quarantined"]
    assert "ref-x" in rows["bench/tests/test_passes_par.py"]["reason"]
    assert rows["bench/tests/test_other_par.py"]["lane"] == "parallel"
    assert receipt["quarantine"]["modules"] == ["bench/tests/test_passes_par.py"] and receipt["quarantine"]["sha256"]
    assert receipt["quarantined"] == ["bench/tests/test_passes_par.py"]
    # A quarantine list the suite cannot read refuses before anything runs (never read as empty).
    listed.write_text("{")
    shutil.rmtree(result["evidence"])
    result["junit"].unlink()
    bad = invoke(bench, scheduler, extra_env={stack_suite.QUARANTINE_ENV: str(listed)})
    assert bad["rc"] == 1 and bad["receipt"] is None and "quarantine" in bad["out"]


def test_one_worker_runs_everything_serially(tmp_path, scheduler):
    bench = make_tree(tmp_path, {"test_passes_par.py": PASSES}, approve=["test_passes_par.py"])
    result = invoke(bench, scheduler, workers="1")
    assert result["rc"] == 0 and result["receipt"]["mode"] == "serial"
    assert result["lanes"]["modules"]["bench/tests/test_passes_par.py"]["lane"] == "serial"


# ------------------------------------------------------------------ incomplete runs (AC5)
def test_a_killed_worker_is_an_incomplete_run_with_its_diagnostics_kept(tmp_path, scheduler):
    crash = "import os\n\ndef test_crash():\n    os._exit(23)\n"
    bench = make_tree(tmp_path, {"test_crash_par.py": crash, "test_passes_par.py": PASSES},
                      approve=["test_crash_par.py", "test_passes_par.py"])
    result = invoke(bench, scheduler)
    assert result["rc"] == 1 and result["receipt"]["verdict"] == "INCOMPLETE", result["receipt"]
    assert not result["junit"].exists()
    names = {p.name for p in result["evidence"].iterdir()}
    assert {"parallel.json", "serial.json", "suite-receipt.json", "lanes.json"} <= names
    assert result["receipt"]["lanes"]["serial"]["rc"] is not None   # the serial lane still ran


def test_a_detached_survivor_is_swept_and_recorded(tmp_path, scheduler):
    leak = ("import subprocess, sys\n\ndef test_leak():\n"
            "    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'], start_new_session=True)\n")
    bench = make_tree(tmp_path, {"test_leak_ser.py": leak})
    result = invoke(bench, scheduler)
    assert result["rc"] == 0, result["out"]
    swept = result["receipt"]["swept"]["serial"]
    assert len(swept) == 1 and "time.sleep(300)" in swept[0]["cmdline"]


# ------------------------------------------------------------------ Docker continuity (AC6)
DOCKER_MODULE = '''\
import os
from pathlib import Path

def test_first():
    pass

def test_outage_starts_here():
    Path(os.environ["C432_DOCKER_STATE"], "down").touch()
    assert False, "grader unreachable"
'''

RECOVER = '''\
import os
from pathlib import Path

def test_recover():
    Path(os.environ["C432_DOCKER_STATE"], "down").unlink()
'''


def test_docker_unreachable_at_the_start_refuses_when_required(tmp_path, scheduler):
    bench = make_tree(tmp_path, {"test_passes_par.py": PASSES})
    (tmp_path / "dockerstate/down").touch()
    result = invoke(bench, scheduler, required=True)
    assert result["rc"] == 1 and result["receipt"]["verdict"] == "REFUSED"
    assert "unreachable" in " ".join(result["receipt"]["problems"])
    assert not (result["evidence"] / "canonical.json").exists()


def test_a_mid_run_outage_is_recorded_with_its_window_and_attributed(tmp_path, scheduler):
    files = {"test_docker_ser.py": DOCKER_MODULE, "test_z_recover_ser.py": RECOVER}
    serial = {"bench/tests/test_docker_ser.py": {"class": "a", "reason": "toy Docker module"}}
    bench = make_tree(tmp_path, files, serial=serial)
    result = invoke(bench, scheduler, required=True)
    docker = result["receipt"]["docker"]
    assert result["rc"] == 1 and result["receipt"]["verdict"] == "FAIL"
    wheres = [(p["where"].split("/")[-1], p["ok"]) for p in docker["probes"]]
    assert wheres == [("start", True), ("test_docker_ser.py", True), ("test_docker_ser.py", False), ("end", True)]
    (window,) = docker["outages"]
    assert window["start"] <= window["end"] and window["failed_probes"][0].startswith("after ")
    # Ledger r2 row 10: up before the module, down after it — one-sided, so the failure is not attributed ("unknown").
    assert docker["failures"] == [dict(nodeid=n, attribution="unknown") for n in result["receipt"]["failed_tests"]]


GREEN_OUTAGE = '''\
import os
from pathlib import Path

def test_takes_the_daemon_down():
    Path(os.environ["C432_DOCKER_STATE"], "down").touch()
'''


def test_a_docker_required_green_run_with_a_recorded_outage_is_never_a_pass(tmp_path, scheduler):
    """Ledger r2 row 10, failing case on the candidate (PASS / exit 0): every test green, an outage recorded mid-run."""
    files = {"test_docker_ser.py": GREEN_OUTAGE, "test_z_recover_ser.py": RECOVER}
    serial = {"bench/tests/test_docker_ser.py": {"class": "a", "reason": "toy Docker module"}}
    bench = make_tree(tmp_path, files, serial=serial)
    result = invoke(bench, scheduler, required=True)
    receipt = result["receipt"]
    assert receipt["docker"]["outages"] and not receipt["failed_tests"]
    assert result["rc"] == 1 and receipt["verdict"] == "INCOMPLETE", receipt["problems"]
    assert any("Docker outage" in p for p in receipt["problems"]) and not result["junit"].exists()
    assert result["lanes"]["docker"]["required"] and result["lanes"]["docker"]["outages"]


# ------------------------------------------------------------------ fix round 2: failing cases on the candidate
SKIP_TEARDOWN = '''\
import pytest

@pytest.fixture
def leaky():
    yield
    raise RuntimeError("teardown broke")

def test_skips_then_teardown_breaks(leaky):
    pytest.skip("skipped in the call")

def test_plain():
    pass
'''


@pytest.mark.parametrize("lane", ["serial", "parallel"])
def test_a_skip_with_a_teardown_error_is_reported_as_the_serial_run_reports_it(tmp_path, scheduler, lane):
    """Ledger r2 row 7, failing case on the candidate (INCOMPLETE, JUnit withheld): pytest writes ONE testcase holding both the
    `skipped` and the `error`; the run is a FAIL with that JUnit, exactly as plain serial pytest."""
    files = {"test_compound.py": SKIP_TEARDOWN}
    bench = make_tree(tmp_path, files, approve=list(files) if lane == "parallel" else ())
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 1 and receipt["verdict"] == "FAIL", (receipt["problems"], result["out"][-2000:])
    rc, plain = plain_serial(bench, result["env"])
    assert rc == 1 and junit_outcomes(result["junit"]) == junit_outcomes(plain)
    (kids,) = [k for (_c, name, k) in junit_outcomes(result["junit"]) if name == "test_skips_then_teardown_breaks"]
    assert [tag for tag, _t, _m in kids] == ["skipped", "error"]


DAMAGE_CONTROLLER = '''\
import atexit, json, os

def pytest_configure(config):
    target = config.getoption("stack_gate_manifest", None)
    if target is not None and target.name == "parallel.json" and not hasattr(config, "workerinput"):
        atexit.register(lambda: target.write_text(json.dumps({"workers": 3})))   # valid JSON, damaged shape
'''


def test_a_damaged_controller_manifest_is_an_incomplete_run_and_the_serial_lane_still_runs(tmp_path, scheduler):
    """Ledger r2 row 8, failing case on the candidate (REFUSED: the controller manifest was parsed outside the guarded
    reader, the exception stopped the run before the serial lane)."""
    files = {"conftest.py": DAMAGE_CONTROLLER, "test_passes_par.py": PASSES, "test_serial_last.py": SERIAL}
    bench = make_tree(tmp_path, files, approve=["test_passes_par.py"])
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 1 and receipt["verdict"] == "INCOMPLETE", (receipt["verdict"], receipt["problems"])
    assert any("parallel.json: manifest damaged" in p for p in receipt["problems"]), receipt["problems"]
    assert receipt["lanes"]["serial"]["rc"] == 0 and (result["evidence"] / "serial.json").is_file()
    assert any(r["module"].endswith("test_serial_last") for r in observations(bench))
    assert not result["junit"].exists()


DAMAGE_WORKER_NESTED = '''\
import atexit, json, os

def pytest_configure(config):
    target = config.getoption("stack_gate_manifest", None)
    if target is not None and hasattr(config, "workerinput") and config.workerinput["workerid"] == "gw0":
        path = target.with_suffix(".gw0.json")
        def damage():
            doc = json.loads(path.read_text())
            doc["workers"] = [{"id": "gw0"}]                 # nested damage: an unhashable worker entry
            doc["collection_skips"].append(["only-a-node-id"])
            path.write_text(json.dumps(doc))
        atexit.register(damage)
'''


def test_a_damaged_nested_worker_manifest_entry_is_incomplete_and_the_serial_lane_still_runs(tmp_path, scheduler):
    """Fix round 4, failing case on the candidate (a TypeError on the unhashable entry: REFUSED, the serial lane never
    ran): the top-level shape is intact, a nested entry is not."""
    files = {"conftest.py": DAMAGE_WORKER_NESTED, "test_passes_par.py": PASSES, "test_more_par.py": "def test_m():\n    pass\n",
             "test_serial_last.py": SERIAL}
    bench = make_tree(tmp_path, files, approve=["test_passes_par.py", "test_more_par.py"])
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 1 and receipt["verdict"] == "INCOMPLETE", (receipt["verdict"], receipt["problems"])
    assert any("parallel.gw0.json: manifest damaged" in p for p in receipt["problems"]), receipt["problems"]
    assert receipt["lanes"]["serial"]["rc"] == 0 and (result["evidence"] / "serial.json").is_file()
    assert any(r["module"].endswith("test_serial_last") for r in observations(bench))
    assert not result["junit"].exists()


# A survivor the drain cannot verify gone (in reality: one that outlives SIGKILL past the drain timeout). The drain itself
# runs; its verdict on the parallel lane is replaced by "unverified", as the real one returns after its timeout.
UNVERIFIED_DRAIN = '''\
import sys
from bench import stack_suite as s

real = s.drain

def drain(pgid, token, label, **kw):
    records, problem = real(pgid, token, label, **kw)
    if label == "parallel lane":
        problem = "parallel lane: processes survive the lane after SIGKILL (planted): the next lane would overlap them"
    return records, problem

s.drain = drain
sys.exit(s.main(sys.argv[1:]))
'''


def test_an_unverified_drain_never_starts_the_next_lane_and_is_incomplete_with_diagnostics_kept(tmp_path, scheduler):
    """Fix round 4, failing case on the candidate (the drain problem was recorded and the serial lane started anyway, beside
    the survivors)."""
    files = {"test_passes_par.py": PASSES, "test_serial_last.py": SERIAL}
    bench = make_tree(tmp_path, files, approve=["test_passes_par.py"])
    result = invoke(bench, scheduler, entry=UNVERIFIED_DRAIN)
    receipt, lanes = result["receipt"], result["lanes"]
    assert result["rc"] == 1 and receipt["verdict"] == "INCOMPLETE", (receipt["verdict"], result["out"][-2000:])
    assert any("serial lane was not started" in p for p in receipt["problems"]), receipt["problems"]
    assert not any(r["module"].endswith("test_serial_last") for r in observations(bench))
    assert not (result["evidence"] / "serial.json").exists() and "serial" not in lanes["lane_exits"]
    assert receipt["lanes"]["serial"]["rc"] is None and "not started" in receipt["lanes"]["serial"]["skipped"]
    assert {"canonical.json", "parallel.json", "parallel.gw0.json", "parallel.gw1.json", "lanes.json",
            "suite-receipt.json"} <= {p.name for p in result["evidence"].iterdir()}
    assert not result["junit"].exists()
    from bench import local_gate
    assert local_gate.derive_stack_verdict(lanes)[0] == "INCOMPLETE"


GROUP_SURVIVOR = '''\
import os, subprocess, sys
from pathlib import Path

def test_leaves_a_child_with_a_cleared_environment():
    # Same process group as the worker (no new session), no run token (env cleared): invisible to a token-only sweep.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], env={},
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path(os.environ["C432_OBS"], "survivor.pid").write_text(str(child.pid))
'''

SURVIVOR_CHECK = '''\
import os
from pathlib import Path

def test_the_parallel_lane_left_nothing_running():
    pid = int(Path(os.environ["C432_OBS"], "survivor.pid").read_text())
    try:
        os.kill(pid, 0)
        alive = True
    except ProcessLookupError:
        alive = False
    assert not alive, f"the parallel lane's survivor {pid} overlaps the serial lane"
'''


def test_the_parallel_lanes_group_is_killed_and_drained_before_the_serial_lane(tmp_path, scheduler):
    """Ledger r2 row 9, failing case on the candidate (the serial test fails: the one token scan misses a same-group child
    that cleared its environment, which then overlaps the serial lane)."""
    files = {"test_survivor_par.py": GROUP_SURVIVOR, "test_z_check_ser.py": SURVIVOR_CHECK}
    bench = make_tree(tmp_path, files, approve=["test_survivor_par.py"])
    result = invoke(bench, scheduler)
    receipt = result["receipt"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-2000:])
    pid = int((tmp_path / "obs/survivor.pid").read_text())
    swept = receipt["swept"]["parallel"]
    assert any(s["pid"] == pid and s["by"] == "lane group" for s in swept), swept


NO_SPLIT = '''\
import pytest

@pytest.hookimpl(tryfirst=True, optionalhook=True)
def pytest_xdist_make_scheduler(config, log):
    from xdist.scheduler import LoadFileScheduling
    return LoadFileScheduling(config, log)      # as if xdist's private split hook had changed: the split is a no-op
'''


def test_a_split_that_did_not_land_is_a_recorded_warning_never_a_verdict(tmp_path, scheduler):
    """Ledger r2 row 13, failing case on the candidate (nothing recorded where the split modules ran)."""
    files = {"conftest.py": NO_SPLIT, "test_split_par.py": SPLITTABLE}
    bench = make_tree(tmp_path, files, workers=3)
    policy(bench, approve=["test_split_par.py"], workers=3, split={"test_split_par.py": 3})
    result = invoke(bench, scheduler, workers="3")
    receipt = result["receipt"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-2000:])
    assert len(receipt["split_landed"]["bench/tests/test_split_par.py"]) == 1
    assert any("did not land" in w for w in receipt["warnings"])


ORDERED = {f"test_m{i}.py": f"def test_a():\n    pass\n\ndef test_b():\n    pass\n" for i in range(6)}


def test_an_order_seed_shuffles_both_lanes_and_is_recorded_validation_only(tmp_path, scheduler):
    """Ledger r2 row 14 (AC3): `--order-seed=N` shuffles the module order of both lanes (seed recorded, outcomes as the plain
    serial run); `MLX_STACK_GATE_WORKERS` above the policy's count oversubscribes (recorded). Neither is ever in the push
    gate's step; the gate refuses such a receipt (`_stack_suite_facts`)."""
    approve = ["test_m0.py", "test_m1.py", "test_m2.py"]
    bench = make_tree(tmp_path, ORDERED, approve=approve, workers=2)
    result = invoke(bench, scheduler, workers="3", extra_args=["--order-seed=11"])
    receipt, lanes = result["receipt"], result["lanes"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-2000:])
    assert receipt["order_seed"] == lanes["order_seed"] == 11 and receipt["worker_budget"] == 3
    serial_files = ["bench/tests/test_m3.py", "bench/tests/test_m4.py", "bench/tests/test_m5.py"]
    assert sorted(lanes["serial_order"]) == serial_files and lanes["serial_order"] == stack_suite.permuted(serial_files, 11)
    ran = [r["nodeid"].partition("::")[0].rsplit("/", 1)[1] for r in lanes["reports"] if r["lane"] == "serial"
           and r["phase"] == "call"]
    assert list(dict.fromkeys(ran)) == [f.rsplit("/", 1)[1] for f in lanes["serial_order"]] != sorted(dict.fromkeys(ran))
    assert any("seed 11" in w for w in receipt["warnings"]) and any("oversubscribed" in w for w in receipt["warnings"])
    rc, plain = plain_serial(bench, result["env"])
    assert rc == 0 and junit_outcomes(result["junit"]) == junit_outcomes(plain)
    assert invoke(bench, scheduler, extra_args=["--order-seed=x"])["rc"] == 2


def test_an_order_seed_never_splits_a_directorys_files():
    """Row 14 follow-up (found by the row-2 fence audit): pytest given a package's files as non-contiguous arguments drops
    that package's conftest fixtures for the later ones. The seeded order shuffles directories as blocks."""
    files = [f"bench/tests/{d}test_{i}.py" for d in ("", "pkg_a/", "pkg_b/", "pkg_a/sub/") for i in range(4)]
    for seed in range(40):
        order = stack_suite.permuted(files, seed)
        assert sorted(order) == sorted(files)
        dirs = [f.rsplit("/", 1)[0] for f in order]
        runs = [d for i, d in enumerate(dirs) if i == 0 or dirs[i - 1] != d]
        assert len(runs) == len(set(runs)), (seed, order)                      # each directory exactly one block
        tree = [d for d in runs if d.startswith("bench/tests/pkg_a")]
        assert runs.index(tree[-1]) - runs.index(tree[0]) == len(tree) - 1    # pkg_a and pkg_a/sub adjacent
    assert len({tuple(stack_suite.permuted(files, s)) for s in range(10)}) > 1
    assert stack_suite.permuted(files, None) == files


def test_every_approval_stale_runs_a_serial_mode_pass_the_gate_accepts(tmp_path, scheduler):
    """Ledger r2 row 5: after a common-conftest edit (a shared input) every approval is stale; the run is a serial-mode PASS
    with no xdist / worker setup, and the gate accepts it."""
    from bench import local_gate

    files = {"test_passes_par.py": PASSES, "test_more_par.py": "def test_m():\n    pass\n"}
    bench = make_tree(tmp_path, files, approve=list(files))
    (bench / "bench/tests/conftest.py").write_text("# a common-conftest edit\n")
    result = invoke(bench, scheduler, report=tmp_path / local_gate.STACK_SUITE_DIR.replace(".stack-suite", ".xml"),
                    extra_env={local_gate.STACK_PARALLEL_LOCK_ENV: str(BENCH / "requirements-stack-gate.lock")})
    receipt = result["receipt"]
    assert result["rc"] == 0 and receipt["verdict"] == "PASS", (receipt["problems"], result["out"][-2000:])
    assert receipt["mode"] == "serial" and "no current approval" in receipt["mode_reason"]
    assert receipt["worker_budget"] == 2 and receipt["xdist_workers"] == 0 and "worker_setup" not in receipt
    assert not (result["evidence"] / "parallel-install.log").exists()          # no xdist setup for an empty lane
    assert all(result["lanes"]["modules"][f"bench/tests/{f}"]["shared_stale"] for f in files)
    record, problems, _keep = local_gate._stack_suite_facts(tmp_path, result["rc"], expected_workers=2)
    assert problems == [] and record["derived_verdict"] == "PASS" and record["mode"] == "serial"
