"""Exercise the official stack pytest stage in a scratch tree containing only toy tests.

C432: parallel-lane membership is a two-level approval (`bench.stack_lanes`: the module's own file hash and the shared-input
fingerprint), no longer a path allowlist. Each tree writes its own toy lane policy (`approve`) once its files and conftest
are final; the worker count is the policy's (`workers`), never the fast-core tier."""

from collections import Counter
from functools import partial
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

from bench import local_gate, stack_lanes


BENCH = Path(__file__).resolve().parents[2]
SERIAL = Path("test_unlisted_gate_control.py")
COLLECT_SKIP = Path("test_unlisted_gate_collect_skip.py")
PARALLEL = [Path("test_toy_par_a.py"), Path("pkg/test_toy_par_b.py"), Path("test_toy_par_c.py")]   # approved by hash
WORKERS = "MLX_STACK_GATE_WORKERS"
POLICY_WORKERS, POLICY_MAX = 2, 4
MAIN = "import sys; from bench.stack_suite import main; sys.exit(main(sys.argv[1:]))"

# Replace only the operating-system command that reports the fast-core tier.
# An implementation using a native API still exercises the real-host budget.
TOPOLOGY_DRIVER = '''\
import subprocess
import sys
from pathlib import Path
from bench.stack_suite import main

answer = sys.argv.pop(1)
class ProbeProcess(subprocess.Popen):
    def __init__(self, args, *rest, **kw):
        if (isinstance(args, (list, tuple)) and Path(args[0]).name == "sysctl"
                and "hw.perflevel0.physicalcpu" in args):
            Path("../topology-probed").touch()
            values_only = any(str(a).startswith("-") and "n" in str(a) for a in args)
            text = answer if values_only else "hw.perflevel0.physicalcpu: " + answer
            args = [sys.executable, "-c", "import sys; print(sys.argv[1]); sys.exit(int(sys.argv[2]))",
                    text, "1" if answer == "unknown" else "0"]
        super().__init__(args, *rest, **kw)
subprocess.Popen = ProbeProcess
sys.exit(main(sys.argv[1:]))
'''

# These are observers of the toy pytest sessions. Each process owns its trace.
# Worker identity comes from xdist. No coordinator report format is assumed.
OBSERVER = '''\
import json
import os
from pathlib import Path
import pytest

bench = Path(__file__).parent
proof = bench.parent / "observations"

def record(kind, value):
    with (proof / str(os.getpid())).open("a") as f:
        f.write(json.dumps([kind, value]) + "\\n")

def worker(config):
    return hasattr(config, "workerinput")

def pytest_sessionstart(session):
    assert Path.cwd() == bench
    if worker(session.config):
        record("worker", session.config.workerinput["workerid"])
        (bench.parent / "workers" / str(os.getpid())).touch()

@pytest.hookimpl(optionalhook=True)
def pytest_xdist_setupnodes(config, specs):
    record("pool", len(specs))
    assert config.getoption("dist") == "loadfile"
    if (bench.parent / "observe-budget-only").exists():
        pytest.exit("observed proposed pool before worker startup", returncode=3)

def pytest_collection_finish(session):
    if not worker(session.config):
        record("selection", [item.nodeid for item in session.items])

def pytest_collectstart(collector):
    if isinstance(collector, pytest.Module) and worker(collector.config):
        assert collector.path.name not in {"test_unlisted_gate_control.py",
                                            "test_unlisted_gate_collect_skip.py"}

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    if item.path.name == "test_unlisted_gate_control.py" and not worker(item.config):
        pids = list((bench.parent / "workers").iterdir())
        for path in pids:
            try:
                os.kill(int(path.name), 0)
            except ProcessLookupError:
                continue
            pytest.fail("parallel worker still alive during the serial control")
        record("prior_workers", len(pids))
    record("worker_item" if worker(item.config) else "local_item", item.nodeid)
    yield
'''

CASES = '''\
import pytest

class TestCases:
    @pytest.mark.parametrize("value", [1, 2], ids=["one space", "two::parts"])
    def test_value(self, value):
        assert value > 0

@pytest.mark.skip(reason="toy item skip")
def test_skip():
    pass

@pytest.mark.xfail(strict=True, reason="toy expected failure")
def test_expected_failure():
    assert False
'''


def write_module(tests, rel, source):
    path = tests / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    for parent in path.parents:
        (parent / "__init__.py").touch()
        if parent == tests:
            break
    path.write_text(source)


def make_tree(root, files):
    # Copy coordinator code and hooks into scratch so even file-relative lookups
    # resolve here. Never let an inner pytest discover the outer test suite.
    from bench.stack_suite import main

    assert callable(main)
    bench = root / "benchmark"
    shutil.copytree(BENCH / "bench", bench / "bench",
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copyfile(BENCH.parent / "pyproject.toml", root / "pyproject.toml")
    shutil.copytree(BENCH / "gate", bench / "gate")
    shutil.copyfile(BENCH / "requirements-bench.lock", bench / "requirements-bench.lock")
    (bench / "gate/stack.skips.txt").write_text("")
    (bench / "bench/tests").mkdir()
    (bench / "conftest.py").write_text(OBSERVER)
    for rel, source in files.items():
        write_module(bench / "bench/tests", rel, source)
    for name in ("home", "tmp", "work", "observations", "workers"):
        (root / name).mkdir()
    approve(bench, ())
    return bench


def approve(bench, rels, *, workers=POLICY_WORKERS, max_workers=POLICY_MAX):
    """The toy tree's lane policy: `rels` (under bench/tests) approved by their current file hash and the shared-input
    fingerprint recorded, all else unclassified. Call it after the last change to a module or its conftests (a later change
    makes the approval stale: serial)."""
    doc = dict(version=stack_lanes.POLICY_VERSION, workers=workers, max_workers=max_workers, serial_warn_seconds=3600, seed=[],
               serial={}, approved={})
    stack_lanes.approve(doc, [f"bench/tests/{Path(rel).as_posix()}" for rel in rels], reason="toy approval", by="test",
                        bench=bench)
    stack_lanes.refresh_shared(doc, by="test", bench=bench)
    (bench / "bench" / stack_lanes.POLICY_NAME).write_text(stack_lanes.dump_policy(doc))


@pytest.fixture(scope="module")
def invoke(tmp_path_factory):
    """Give nested development-mode coordinators their scheduling dependencies."""
    if all(find_spec(name) is not None for name in ("xdist", "execnet")):
        return partial(_invoke, scheduler_path=None)
    target = tmp_path_factory.mktemp("nested-scheduler")
    subprocess.run(["uv", "pip", "install", "--no-deps", "--python", sys.executable,
                    "--target", str(target), "-r", str(BENCH / "requirements-stack-gate.lock")],
                   check=True, timeout=60)
    return partial(_invoke, scheduler_path=target)


def _invoke(bench, workers, *, scheduler_path, control=False, topology=None):
    root = bench.parent
    env = {
        "PATH": os.pathsep.join((str(Path(sys.executable).parent), os.defpath, "/usr/sbin", "/sbin")),
        "PYTHONPATH": str(bench), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
        "HOME": str(root / "home"), "TMPDIR": str(root / "tmp"),
        "STACK_WORKDIR": str(root / "work"), "GIT_CEILING_DIRECTORIES": str(root),
    }
    if scheduler_path is not None:
        env["PYTHONPATH"] = os.pathsep.join((str(scheduler_path), str(bench)))
    if workers is not None:
        env[WORKERS] = workers
    report = root / ("control.xml" if control else ".gate-junit.xml")
    entry = ["-c", MAIN]
    if control:
        entry = ["-m", "pytest"]
    elif topology is not None:
        entry = ["-c", TOPOLOGY_DRIVER, topology]
    elif workers is None:
        entry = ["-m", "bench.stack_suite"]
    cmd = [sys.executable, *entry, "-q", "-p", "no:cacheprovider", f"--junitxml={report}", "bench/tests/"]
    with subprocess.Popen(cmd, cwd=bench, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            return child.wait(timeout=120)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            raise


def process_events(bench, kind):
    for path in (bench.parent / "observations").iterdir():
        entries = []
        for line in path.read_text().splitlines():
            event, value = json.loads(line)
            if event == kind:
                entries.append(value)
        if entries:
            yield entries


def events(bench, kind):
    return [value for entries in process_events(bench, kind) for value in entries]


def junit(path):
    """Compare gate identifiers, outcome kinds, multiplicity and skip/xfail reasons."""
    cases = Counter()
    for case in ET.parse(path).iter("testcase"):
        outcome = next((child for child in case if child.tag in {"skipped", "failure", "error"}), None)
        result = ("pass",)
        if outcome is not None:
            message = outcome.get("message", "")
            details = message + " " + "".join(outcome.itertext())
            reasons = tuple(s for s in ("toy module skip", "toy item skip", "toy expected failure") if s in details)
            result = (outcome.tag, outcome.get("type"), message, reasons)
        cases[case.get("classname"), case.get("name"), result] += 1
    return cases


def receipt_of(bench):
    path = bench.parent / ".gate-junit.stack-suite/suite-receipt.json"
    return json.loads(path.read_text()) if path.is_file() else None


@pytest.mark.parametrize("workers", ["1", None, "4"], ids=["serial", "default", "four-requested"])
def test_exact_execution_and_merged_junit(invoke, tmp_path, workers):
    # C432: the approved toy modules run on workers (the policy's count, or the explicit request up to its maximum);
    # the unclassified one runs serially after them; the merged JUnit equals one plain serial pytest run.
    files = {rel: CASES for rel in [*PARALLEL, SERIAL]}
    files[COLLECT_SKIP] = 'import pytest\npytest.skip("toy module skip", allow_module_level=True)\n'
    skipped_files = {COLLECT_SKIP}
    if workers is None:
        files[PARALLEL[-1]] = files[COLLECT_SKIP]       # a collection skip inside the parallel lane too
        skipped_files.add(PARALLEL[-1])
    runnable_files = set(files) - skipped_files
    bench = make_tree(tmp_path, files)
    approve(bench, PARALLEL)
    assert invoke(bench, None, control=True) == 0
    control = tmp_path / "control.xml"
    expected = Counter(events(bench, "local_item"))
    assert len(expected) == 4 * len(runnable_files)
    assert set(expected.values()) == {1}
    skips = local_gate.skipped_from_junit(control)
    assert len(skips) == 2 * len(runnable_files) + len(skipped_files)
    (bench / "gate/stack.skips.txt").write_text("\n".join(skips) + "\n")
    for trace in (tmp_path / "observations").iterdir():
        trace.unlink()

    assert invoke(bench, workers) == 0
    started = events(bench, "worker")
    limit = int(workers or POLICY_WORKERS)
    remote = events(bench, "worker_item")
    if limit == 1:
        assert not started and not remote
    else:
        assert len(started) == len(set(started)) == limit
        assert events(bench, "pool") == [limit]
        assert set(events(bench, "prior_workers")) == {limit}
        assert sum(Counter(ids) == expected for ids in events(bench, "selection")) == 1
        remote_files = {nodeid.split("::", 1)[0] for nodeid in remote}
        assert len(remote_files) == len(runnable_files) - 1
        assert all(Path(p).name != SERIAL.name for p in remote_files)
        files_per_worker = [{n.split("::", 1)[0] for n in ids} for ids in process_events(bench, "worker_item")]
        assert sum(map(len, files_per_worker)) == len(remote_files)        # a module is never split
    assert Counter(remote + events(bench, "local_item")) == expected
    merged = tmp_path / ".gate-junit.xml"
    assert junit(merged) == junit(control)
    assert local_gate.skipped_from_junit(merged) == skips
    receipt = receipt_of(bench)
    assert receipt["worker_budget"] == limit and receipt["workers_source"] == ("policy" if workers is None else "env")


@pytest.mark.parametrize("override", ["0", "-1", "two", "1.5"])
def test_invalid_worker_override_refuses(invoke, tmp_path, override):
    bench = make_tree(tmp_path, {rel: "def test_valid(): pass\n" for rel in [*PARALLEL, SERIAL]})
    approve(bench, PARALLEL)
    assert invoke(bench, override) != 0
    assert not events(bench, "worker")
    assert not events(bench, "local_item")


def test_a_request_above_the_configured_maximum_refuses_before_any_pool(invoke, tmp_path):
    # C432 Design 5: the policy's `max_workers` bounds an explicit request (the fast-core tier no longer does).
    bench = make_tree(tmp_path, {rel: "def test_valid(): pass\n" for rel in [*PARALLEL, SERIAL]})
    approve(bench, PARALLEL)
    (tmp_path / "observe-budget-only").touch()
    assert invoke(bench, str(POLICY_MAX + 1)) != 0
    assert not events(bench, "pool") and not events(bench, "worker") and not events(bench, "local_item")
    assert receipt_of(bench) is None and not (tmp_path / ".gate-junit.xml").exists()   # refused before any evidence


@pytest.mark.parametrize("topology", ["unknown", "1"])
def test_the_fast_core_tier_is_recorded_and_never_sets_the_worker_count(invoke, tmp_path, topology):
    # C432 Design 5: an unavailable or single-core tier used to mean serial; the count is now the policy's, and the tier
    # is only recorded in the receipt.
    bench = make_tree(tmp_path, {rel: "def test_valid(): pass\n" for rel in [*PARALLEL, SERIAL]})
    approve(bench, PARALLEL)
    assert invoke(bench, None, topology=topology) == 0
    assert (tmp_path / "topology-probed").exists()
    assert events(bench, "pool") == [POLICY_WORKERS] and len(events(bench, "worker")) == POLICY_WORKERS
    executed = events(bench, "local_item") + events(bench, "worker_item")
    assert len(set(executed)) == len(executed) == len(PARALLEL) + 1
    assert receipt_of(bench)["topology"]["perflevel0"] == (None if topology == "unknown" else 1)


FAULTS = {
    "missing": '''
def pytest_collection_modifyitems(config, items):
    if any((bench.parent / "workers").iterdir()):
        for i, item in enumerate(items):
            if item.name == "test_victim":
                items.pop(i)
                record("injected", "missing")
                break
''',
    "duplicate": '''
def pytest_collection_modifyitems(config, items):
    if any((bench.parent / "workers").iterdir()):
        victim = next((item for item in items if item.name == "test_victim"), None)
        if victim is not None:
            items.append(victim)
            record("injected", "duplicate")
''',
    "same_count_replacement": '''
def pytest_collection_modifyitems(config, items):
    if any((bench.parent / "workers").iterdir()):
        for i, item in enumerate(items):
            if item.name == "test_victim":
                items[i] = next(t for t in items if t.name == "test_control")
                record("injected", "same_count_replacement")
                break
''',
    "unreported": '''
@pytest.hookimpl(tryfirst=True)
def pytest_runtestloop(session):
    if not session.config.option.collectonly and any(i.name == "test_victim" for i in session.items):
        record("injected", "unreported")
        return True  # selected, pytest exits zero, no runtest reports
''',
    "partial_child": '''
def pytest_runtest_call(item):
    if item.name == "test_victim":
        record("injected", "partial_child")
        os._exit(0)  # apparent success before pytest finishes writing its evidence
''',
    "missing_collect_skip": '''
def pytest_collectreport(report):
    if report.skipped and report.nodeid.endswith("/test_unlisted_gate_collect_skip.py"):
        record("injected", "missing_collect_skip")
''',
    "crash": '''
def pytest_runtest_call(item):
    if worker(item.config) and item.name == "test_probe":
        record("injected", "crash")
        os._exit(23)
''',
    "cleanup": '''
def pytest_sessionfinish(session):
    if not session.config.option.collectonly and any(i.name == "test_victim" for i in session.items):
        record("injected", "cleanup")
        session.exitstatus = 1
''',
    "worker_cleanup": '''
passed_cleanup_probe = False
is_worker = False

def pytest_configure(config):
    global is_worker
    is_worker = worker(config)

def pytest_runtest_logreport(report):
    global passed_cleanup_probe
    if report.when == "call" and report.passed and report.nodeid.endswith("::test_cleanup_probe"):
        passed_cleanup_probe = True
        if not is_worker:
            record("forwarded_pass", report.nodeid)

def pytest_sessionfinish(session, exitstatus):
    if worker(session.config) and passed_cleanup_probe and exitstatus == 0:
        session.exitstatus = 1
        record("injected", "worker_cleanup")
''',
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_split_rejects_incomplete_coverage_or_failed_child(invoke, tmp_path, fault):
    # "cleanup" / "worker_cleanup": a session-level exit status no test report carries (C432 ledger row 1) in the serial
    # lane / in a worker; every other fault loses, duplicates or replaces an execution, a collection skip, or a worker.
    files = {rel: "def test_probe(): pass\n" for rel in PARALLEL}
    files[SERIAL] = "def test_control(): pass\ndef test_victim(): pass\n"
    if fault == "worker_cleanup":
        files[PARALLEL[0]] = "def test_cleanup_probe(): pass\n"
    if fault == "missing_collect_skip":
        # The canonical tree skips this module. The later tree collects an empty
        # module. Both trees have exactly the same runnable test IDs.
        files[COLLECT_SKIP] = (
            "from pathlib import Path\nimport pytest\n"
            "if not any((Path.cwd().parent / 'workers').iterdir()):\n"
            "    pytest.skip('toy module skip', allow_module_level=True)\n"
        )
    bench = make_tree(tmp_path, files)
    with (bench / "conftest.py").open("a") as f:
        f.write(FAULTS[fault])
    approve(bench, PARALLEL)          # after the conftest change: the approvals are current
    assert invoke(bench, None) != 0
    assert fault in events(bench, "injected")
    if fault == "worker_cleanup":
        assert len(events(bench, "forwarded_pass")) == 1
    assert events(bench, "pool") == [len(events(bench, "worker"))] == [POLICY_WORKERS]
    assert receipt_of(bench)["verdict"] == "INCOMPLETE"
    assert not (tmp_path / ".gate-junit.xml").exists()


@pytest.mark.parametrize("repo", ["stack", "mlx-vlm", "mlx-serve"])
def test_official_pytest_step(tmp_path, monkeypatch, repo):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    base = "1" * 40
    (step,) = [s for s in local_gate.steps_for(repo, tmp_path, None, pushed_base=base) if s.name == "pytest"]
    report = f"--junitxml={tmp_path / '.gate-junit.xml'}"
    if repo == "stack":
        assert step.cwd == tmp_path / "benchmark"
        assert step.argv == [str(tmp_path / ".venv-bench/bin/python"), "-m", "bench.stack_suite",
                             "-q", "-p", "no:cacheprovider", report, "bench/tests/"]
        assert step.env[local_gate.PUSHED_BASE_ENV] == base
        assert step.env["STACK_WORKDIR"] == str(tmp_path / "work")
        assert all(step.env[k] is None for k in ("PYTEST_PLUGINS", "PYTEST_ADDOPTS"))
    elif repo == "mlx-vlm":
        assert step.cwd == tmp_path
        assert step.argv == [str(tmp_path / ".venv/bin/python"), "-m", "pytest", "-q", "-o", "addopts=",
                             report, "mlx_vlm/tests"]
    else:
        assert step.cwd == tmp_path
        assert step.argv == ["uv", "run", "--no-sync", "pytest", "-q", report, "tests/"]
