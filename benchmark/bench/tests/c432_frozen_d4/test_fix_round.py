"""C432 delivery 4: a failing-case test per adopted defect of the fix round (ledger rows 1, 2, 3a, 3b, 6, C437 reads).

Each docstring states the outcome on the PREVIOUS candidate (`.gate-material/candidate/candidate.diff`), reasoned from that diff,
and the case. They run through the interfaces delivery 1 now carries (`toy.approve` = the policy file, `toy.run_gate`)."""

import hashlib
import json
import os
import subprocess
import sys

import pytest

from bench import local_gate as G
from bench import stack_lanes
from bench.tests.c432_frozen import toy

POLICY = toy.POLICY
PLAIN = "def test_ok():\n    pass\n"


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def receipt(res):
    return json.loads((res.evidence / "suite-receipt.json").read_text())


def tree(tmp_path, files, approved=(), conftest_extra=""):
    bench = toy.make_tree(tmp_path, {**files, "t/__init__.py": ""}, conftest_extra=conftest_extra)
    toy.toy_policy(bench)
    if approved:
        toy.approve(bench, *approved)
    return bench


def edit_policy(bench, module, **fields):
    path = bench / POLICY
    doc = json.loads(path.read_text())
    doc["approved"][f"bench/tests/{module}"].update(fields)
    path.write_text(json.dumps(doc, indent=1))


# --------------------------------------------------------------------------- rows 1 and 2: a lane's failure no report carries
FORCE_EXIT = '''
@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if not session.config.option.collectonly and any(i.name == "test_victim" for i in session.items):
        session.exitstatus = 1      # what the repo's orphan-sweep conftest does: a session failure no test report carries
'''


@pytest.mark.parametrize("lane", ["serial", "parallel"])
def test_row1_a_lane_exit_1_with_all_reports_green_is_incomplete_never_pass(tmp_path, scheduler, daemon, lane):
    """[repro] previous candidate: exit 0, verdict PASS (`stack_suite.py` accepted lane status 1 and took the verdict from the
    failed reports alone). Now: non-zero and INCOMPLETE; no JUnit published."""
    files = {"t/test_victim.py": "def test_victim():\n    pass\n"}
    bench = tree(tmp_path, files, approved=list(files) if lane == "parallel" else (), conftest_extra=FORCE_EXIT)
    assert toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True).rc == 1
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc != 0 and receipt(res)["verdict"] == "INCOMPLETE"
    assert not res.junit.exists()


def test_row1_a_genuine_test_failure_is_still_fail_not_incomplete(tmp_path, scheduler, daemon):
    """[invariant] lane exit 1 WITH a failed report is the ordinary red run: FAIL, JUnit published."""
    files = {"t/test_red.py": "def test_red():\n    assert False\n"}
    bench = tree(tmp_path, files, approved=list(files))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 1 and receipt(res)["verdict"] == "FAIL" and res.junit.is_file()


def manifest(**over):
    rep = lambda lane, node, out="passed", worker=None: [  # noqa: E731
        dict(nodeid=node, phase=ph, outcome=out if ph == "call" else "passed", lane=lane, worker=worker)
        for ph in ("setup", "call", "teardown")]
    doc = dict(selected=["a::t", "b::t"], reports=rep("parallel", "a::t", worker="gw0") + rep("serial", "b::t"),
               lane_exits=dict(parallel=dict(rc=0, workers=dict(gw0=0)), serial=dict(rc=0)),
               docker=dict(required=True, outages=[]))     # delivery 5 (ledger r2 row 10): the Docker record is required
    doc.update(over)
    return doc


def test_row2_the_gate_derives_the_verdict_from_outcomes_and_exit_codes():
    """[repro] previous candidate: no `derive_stack_verdict` (the gate only compared the exit status with the suite's own
    verdict). Now: PASS / FAIL / INCOMPLETE from the manifest alone."""
    assert G.derive_stack_verdict(manifest()) == ("PASS", [])
    red = manifest()
    red["reports"][1]["outcome"] = "failed"
    red["lane_exits"]["parallel"] = dict(rc=1, workers=dict(gw0=1))
    assert G.derive_stack_verdict(red)[0] == "FAIL"


@pytest.mark.parametrize("what", ["serial exits 1 with no failure", "parallel worker exits 1 with no failure",
                                  "failed report under exit 0", "no exit status recorded", "node never ran",
                                  "node reported twice", "no Docker record", "Docker outage in a required run"])
def test_row2_inconsistent_manifests_are_incomplete(what):
    """[repro] previous candidate: a manifest the suite had called PASS was accepted when its exit status agreed."""
    doc = manifest()
    if what == "serial exits 1 with no failure":
        doc["lane_exits"]["serial"] = dict(rc=1)
    elif what == "parallel worker exits 1 with no failure":
        doc["lane_exits"]["parallel"]["workers"]["gw0"] = 1
    elif what == "failed report under exit 0":
        doc["reports"][1]["outcome"] = "failed"
    elif what == "no exit status recorded":
        doc.pop("lane_exits")
    elif what == "node never ran":
        doc["reports"] = doc["reports"][:3]
    elif what == "no Docker record":
        doc.pop("docker")
    elif what == "Docker outage in a required run":
        doc["docker"]["outages"] = [dict(start=1.0, end=2.0)]
    else:
        doc["reports"] = doc["reports"] + doc["reports"][:3]
    verdict, problems = G.derive_stack_verdict(doc)
    assert verdict == "INCOMPLETE" and problems


def test_row2_a_receipt_that_says_pass_over_a_lane_manifest_with_a_failure_is_a_problem(tmp_path):
    """[repro] previous candidate: `_stack_suite_facts` only checked `rc == 0` against the suite's own verdict."""
    scratch = tmp_path / "s"
    bench = scratch / "benchmark/bench"
    bench.mkdir(parents=True)
    src = os.path.dirname(G.__file__)
    for name in ("stack_lanes.py", *G.STACK_RUNNER_FILES):
        (bench / name).write_bytes((__import__("pathlib").Path(src) / name).read_bytes())
    files = {n: hashlib.sha256((bench / n).read_bytes()).hexdigest() for n in G.STACK_RUNNER_FILES}
    runner = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    lanes = manifest()
    lanes["reports"][1]["outcome"] = "failed"
    suite = scratch / G.STACK_SUITE_DIR
    suite.mkdir()
    text = json.dumps(lanes)
    (suite / G.STACK_SUITE_LANES).write_text(text)
    (suite / G.STACK_SUITE_RECEIPT).write_text(json.dumps(dict(
        verdict="PASS", mode="parallel", runner=dict(sha256=runner), classification_sha256="c" * 64, xdist_workers=1,
        fences={"x": 1}, lanes={"parallel": 1}, evidence={G.STACK_SUITE_LANES: hashlib.sha256(text.encode()).hexdigest()})))
    _facts, problems, _keep = G._stack_suite_facts(scratch, 0)
    assert problems


# --------------------------------------------------------------------------- row 3a: realpath
def _retired(what):
    return pytest.mark.skip(reason=f"RETIRED (C443): {what}")


@_retired("workdir symlink fence removed")
def test_row3a_a_symlink_made_by_a_non_python_child_does_not_reach_the_real_workdir(tmp_path, scheduler, daemon):
    """[repro] previous candidate: `stack_fences._audit` used `os.path.abspath`, so `link/secret.txt` (link made by `ln`) was
    read. Now the real path behind the symlink is checked."""
    src = ("import os, subprocess\n\ndef test_symlink_into_real_workdir(tmp_path):\n    link = tmp_path / 'l'\n"
           "    subprocess.run(['ln', '-s', os.environ['C432_REAL_WD'], str(link)], check=True)\n"
           "    assert (link / 'secret.txt').read_text() == 'real'\n")
    files = {"t/test_sym.py": src, "t/test_ok.py": PLAIN}
    bench = tree(tmp_path, files, approved=list(files))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert {n for _c, n in toy.failing(res.junit)} == {"test_symlink_into_real_workdir"}


def test_row3a_a_symlink_to_an_ordinary_temp_path_still_works(tmp_path, scheduler, daemon):
    """[invariant] realpath must not break harmless symlinks inside the test's own tree."""
    src = ("def test_harmless_symlink(tmp_path):\n    (tmp_path / 'a').write_text('x')\n    (tmp_path / 'l').symlink_to(tmp_path / 'a')\n"
           "    assert (tmp_path / 'l').read_text() == 'x'\n")
    files = {"t/test_ok_link.py": src}
    bench = tree(tmp_path, files, approved=list(files))
    assert toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon).rc == 0


# --------------------------------------------------------------------------- row 3b: ports
BIND_HIGH = "import socket\n\ndef test_bind_fixed_high_port():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 51234))\n    s.close()\n"
BIND_SLICE = '''\
import os, socket

def _slice():
    lo, _, hi = os.environ["MLX_STACK_GATE_PORTS"].partition("-")
    return int(lo), int(hi)

def _bind(port):
    s = socket.socket()
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))
    finally:
        s.close()

def test_bind_inside_my_slice():
    _bind(_slice()[0])

def test_bind_outside_my_slice():
    _bind(_slice()[1] + 1)

def test_bind_port_zero():
    _bind(0)
'''


@_retired("port guards and port slices removed")
def test_row3b_an_explicit_bind_in_a_parallel_worker_is_refused_without_an_allocation(tmp_path, scheduler, daemon):
    """[repro] previous candidate: binds at or above 49152 were allowed (`PORT_FLOOR`), so this test passed. Now it fails."""
    files = {"t/test_high.py": BIND_HIGH, "t/test_zero.py": "import socket\n\ndef test_zero():\n    s = socket.socket()\n    s.bind(('127.0.0.1', 0))\n    s.close()\n"}
    bench = tree(tmp_path, files, approved=list(files))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert {n for _c, n in toy.failing(res.junit)} == {"test_bind_fixed_high_port"}


@_retired("port guards and port slices removed")
def test_row3b_an_approval_with_a_port_allocation_binds_only_inside_its_workers_slice(tmp_path, scheduler, daemon):
    """[repro] previous candidate: no `port_allocation` and no `MLX_STACK_GATE_PORTS` (the test errors on the env lookup).
    Now: inside the worker's slice passes, outside it and above it fail, port 0 passes."""
    files = {"t/test_slice.py": BIND_SLICE}
    bench = tree(tmp_path, files, approved=list(files))
    edit_policy(bench, "t/test_slice.py", port_allocation=dict(base=52000, span=10))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert {n for _c, n in toy.failing(res.junit)} == {"test_bind_outside_my_slice"}, res.out[-800:]


# --------------------------------------------------------------------------- row 6: rehash
@_retired("`rehash` command removed")
def test_row6_rehash_is_a_command_with_a_dry_run(tmp_path):
    """[repro] previous candidate: `bench.stack_lanes rehash` printed usage and exited 2."""
    bench = tree(tmp_path, {"t/test_a.py": PLAIN}, approved=["t/test_a.py"])
    before = (bench / POLICY).read_bytes()
    p = subprocess.run([sys.executable, "-m", "bench.stack_lanes", "rehash", "--dry-run"], cwd=bench, env=toy._tool_env(bench),
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert p.returncode == 0 and (bench / POLICY).read_bytes() == before
    assert "rehash" in stack_lanes.__doc__


# (benign refresh, signal blocks, shared review once, accept-shared: the delivery-3 tests, `c432_frozen_d3/test_rehash.py`,
# exercise the whole mechanism and pass on this candidate; they fail on the previous one for the same reason as above.)


# --------------------------------------------------------------------------- C437: reads of the two shared inputs
READ_SRC = '''\
import os
from pathlib import Path

REAL = Path(os.environ["C432_REAL_WD"])
MINE = Path(os.environ["STACK_WORKDIR"])

def test_read_polyglot_by_real_path():
    assert (REAL / "polyglot-benchmark" / "f.txt").read_text() == "p"

def test_read_opencode_by_real_path():
    assert (REAL / "opencode-2.0.20" / "f.txt").read_text() == "o"

def test_read_polyglot_through_the_private_workdir():
    assert (MINE / "polyglot-benchmark" / "f.txt").read_text() == "p"

def test_write_polyglot_by_real_path():
    (REAL / "polyglot-benchmark" / "new.txt").write_text("x")

def test_write_polyglot_through_the_private_workdir_link():
    (MINE / "polyglot-benchmark" / "new2.txt").write_text("x")

def test_write_opencode_through_the_private_workdir_link():
    (MINE / "opencode-2.0.20" / "new3.txt").write_text("x")

def test_read_another_shared_path():
    (REAL / "other" / "secret.txt").read_text()

def test_private_workdir_stays_writable():
    (MINE / "mine.txt").write_text("x")
'''


@_retired("read-only enforcement of the C437 inputs removed (reads stay allowed by classification)")
def test_c437_reads_pass_writes_and_other_shared_paths_fail(tmp_path, scheduler, daemon):
    """[repro] previous candidate: every access under the real `$STACK_WORKDIR` was fenced, so both read-only tests that pass
    now failed there. Now: reads of exactly the two inputs (by real path and through the worker's private workdir) pass;
    every write (also through the link) and any other shared path fails; the private workdir stays writable."""
    files = {"t/test_c437.py": READ_SRC}
    bench = tree(tmp_path, files, approved=list(files))
    wd = tmp_path / "work"
    for name, text in (("polyglot-benchmark", "p"), ("opencode-2.0.20", "o")):
        (wd / name).mkdir()
        (wd / name / "f.txt").write_text(text)
    (wd / "other").mkdir()
    (wd / "other" / "secret.txt").write_text("s")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    failed = {n for _c, n in toy.failing(res.junit)}
    assert failed == {"test_write_polyglot_by_real_path", "test_write_polyglot_through_the_private_workdir_link",
                      "test_write_opencode_through_the_private_workdir_link", "test_read_another_shared_path"}, res.out[-800:]
    assert sorted(p.name for p in (wd / "polyglot-benchmark").iterdir()) == ["f.txt"]
    assert sorted(p.name for p in (wd / "opencode-2.0.20").iterdir()) == ["f.txt"]
