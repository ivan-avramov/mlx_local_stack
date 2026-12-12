"""C432 delivery 2: what the designer's answers and the candidate's interfaces make testable.

Classes: `[new]` exercises behaviour the specification adds, `[invariant]` preserves today's, `[probe]` plants a way past a
safeguard (a failing probe is a finding about the candidate, not a harness fault). Baseline outcomes are reasoned in the report:
every test here needs `bench.stack_lanes` / `bench.stack_fences` or the C432 receipt, none of which exist on the baseline.
"""

import json
import os
import shutil
import stat
from pathlib import Path

import pytest

from bench import local_gate as G
from bench import stack_lanes
from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d2.conftest import POLICY, toy_policy

SUITE_RECEIPT = "suite-receipt.json"


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def receipt(res):
    return json.loads((res.evidence / SUITE_RECEIPT).read_text())


def tree(tmp_path, files, approved=(), serial=(), conftest_extra="", **policy):
    bench = toy.make_tree(tmp_path, {**files, "t/__init__.py": ""}, conftest_extra=conftest_extra)
    toy_policy(bench)
    if approved:
        toy.approve(bench, *approved)
    for reason, mods in serial:
        toy.mark_serial(bench, reason, *mods)
    if policy:
        toy_policy(bench, **policy)      # delivery 7: `approve` validates the policy, so overrides (even invalid) go in last
    return bench


PLAIN = "import time\n\ndef test_a():\n    time.sleep(0.3)\n\ndef test_b():\n    pass\n"
FAIL = "def test_planted_failure():\n    assert False, 'planted'\n"


# --------------------------------------------------------------------------- approvals through bench.stack_lanes
def classified(bench, files=("t/test_m.py",)):
    policy = stack_lanes.load_policy(bench / POLICY)
    return stack_lanes.classify([toy.module_path(f) for f in files], policy, bench)[toy.module_path(files[0])]


def toy_files():
    return {"t/test_m.py": "from bench.tests.t_helper import V\nfrom bench import toy_lib\n\ndef test_m():\n    assert V == toy_lib.VALUE\n",
            "t_helper.py": "V = 1\n", "t/test_other.py": "def test_o():\n    pass\n"}


def test_an_approved_module_classifies_parallel_and_the_hash_is_stable(tmp_path):
    """[new] (v2) approval via `approve` + `refresh-shared`: parallel while the file is unchanged; the file hash is stable."""
    bench = tree(tmp_path, toy_files(), approved=["t/test_m.py"])
    row = classified(bench)
    assert row["lane"] == "parallel" and "stale" not in row
    assert row["sha256"] == stack_lanes.file_sha256(bench / "bench/tests/t/test_m.py") == classified(bench)["sha256"]


_RETIRED = pytest.mark.skip(reason="RETIRED (C443): transitive closures removed; a shared-input edit is covered by c432_frozen_d7")


@pytest.mark.parametrize("what", ["module",
                                  pytest.param("test helper", marks=_RETIRED), pytest.param("bench module", marks=_RETIRED),
                                  pytest.param("root conftest", marks=_RETIRED), pytest.param("package init", marks=_RETIRED)])
def test_any_change_in_the_closure_makes_the_approval_stale(tmp_path, what):
    """[new] Design 2 / AC4 (v2: only the module's own file binds its own approval)."""
    bench = tree(tmp_path, toy_files(), approved=["t/test_m.py"])
    target = {"module": bench / "bench/tests/t/test_m.py", "test helper": bench / "bench/tests/t_helper.py",
              "bench module": bench / "bench/toy_lib.py", "root conftest": bench / "conftest.py",
              "package init": bench / "bench/tests/t/__init__.py"}[what]
    target.write_text(target.read_text() + "\n# changed\n")
    row = classified(bench)
    assert row["lane"] == "serial" and row.get("stale") is True


def test_a_change_outside_the_closure_keeps_the_approval(tmp_path):
    """[invariant] only the closure binds: editing an unrelated test module does not stale this one."""
    bench = tree(tmp_path, toy_files(), approved=["t/test_m.py"])
    other = bench / "bench/tests/t/test_other.py"
    other.write_text(other.read_text() + "\n# unrelated\n")
    assert classified(bench)["lane"] == "parallel"


@_RETIRED
def test_an_indirect_import_inside_a_function_is_in_the_closure(tmp_path):
    """[new] Design 2: a lazy `import` in a test body is still an in-repo import the approval binds."""
    files = {"t/test_m.py": "def test_m():\n    from bench import toy_lib\n    assert toy_lib.VALUE == 1\n"}
    bench = tree(tmp_path, files, approved=["t/test_m.py"])
    (bench / "bench/toy_lib.py").write_text("VALUE = 1\n# changed\n")
    assert classified(bench).get("stale") is True


def test_unclassified_serial_class_and_policy_errors(tmp_path):
    """[new] Design 2 / 3: unclassified = serial; a serial entry beats nothing; both approved and serial, a bad hash, or a
    worker count above the maximum is a policy error."""
    bench = tree(tmp_path, toy_files())
    assert classified(bench)["reason"] == "unclassified"
    toy.mark_serial(bench, "docker", "t/test_m.py")
    assert classified(bench)["class"] == "a"
    path = bench / POLICY
    good = json.loads(path.read_text())
    ok = dict(reason="x", approved_by="r", approved_at="2026-12-11")
    for edit in (lambda d: d["approved"].update({"bench/tests/t/test_m.py": dict(sha256="0" * 64, **ok), }) or d["serial"].update(
                     {"bench/tests/t/test_m.py": dict({"class": "a"}, reason="x")}),
                 lambda d: d["approved"].update({"bench/tests/t/test_other.py": dict(sha256="zz", **ok)}),
                 lambda d: d.update(workers=d["max_workers"] + 1),
                 lambda d: d.pop("serial_warn_seconds")):
        doc = json.loads(json.dumps(good))
        edit(doc)
        path.write_text(json.dumps(doc))
        with pytest.raises(stack_lanes.PolicyError):
            stack_lanes.load_policy(path)


# --------------------------------------------------------------------------- policy worker count and the warning
def policy_run(tmp_path, scheduler, daemon, workers_env=None, **policy):
    files = {f"t/test_p{i}.py": PLAIN for i in range(8)}
    bench = tree(tmp_path, files, approved=list(files), **policy)
    res = toy.run_gate(bench, workers_env, scheduler=scheduler, daemon=daemon)
    return res, toy.items(tmp_path)


def test_the_worker_count_comes_from_the_policy_when_the_environment_names_none(tmp_path, scheduler, daemon):
    """[new] Design 5 (designer answer 5): the count is policy; `workers_source` says so."""
    res, rows = policy_run(tmp_path, scheduler, daemon, workers=3)
    r = receipt(res)
    assert res.rc == 0, res.out[-1500:]
    assert (r["worker_budget"], r["workers_source"], r["xdist_workers"]) == (3, "policy", 3)
    assert 1 <= len({x["wid"] for x in rows if x["worker"]}) <= 3


def test_the_environment_override_wins_and_is_recorded(tmp_path, scheduler, daemon):
    """[new] Design 5: an explicit count (what the gate step sets) overrides the file and says so."""
    res, rows = policy_run(tmp_path, scheduler, daemon, workers_env=2, workers=3)
    r = receipt(res)
    assert (r["worker_budget"], r["workers_source"], r["workers_configured"]) == (2, "env", 3)


@pytest.mark.parametrize("env, policy", [("33", {}), ("0", {}), (None, dict(workers=40))])
def test_a_count_outside_the_policy_range_refuses_before_any_test(tmp_path, scheduler, daemon, env, policy):
    """[new] Design 5: above `max_workers` (32), zero, or a policy file whose workers exceed its maximum: refuse, run nothing."""
    res, rows = policy_run(tmp_path, scheduler, daemon, workers_env=env, **policy)
    assert res.rc != 0 and not rows and not res.junit.exists()


def test_the_serial_lane_warning_is_recorded_above_the_threshold_and_never_a_refusal(tmp_path, scheduler, daemon):
    """[new] Design 8: serial seconds above `serial_warn_seconds` warns; the verdict stays PASS."""
    res, _ = policy_run(tmp_path, scheduler, daemon, serial_warn_seconds=0)
    r = receipt(res)
    assert res.rc == 0 and r["verdict"] == "PASS"
    assert any("serial lane took" in w for w in r["warnings"]), r["warnings"]


def test_no_serial_warning_below_the_threshold(tmp_path, scheduler, daemon):
    """[new] control for the warning."""
    res, _ = policy_run(tmp_path, scheduler, daemon)
    assert res.rc == 0 and not [w for w in receipt(res)["warnings"] if "serial lane took" in w]


def test_stale_approvals_are_listed_in_the_receipt_and_warned(tmp_path, scheduler, daemon):
    """[new] Design 2: a stale approval runs serial and is reported in the machine-readable receipt."""
    files = {f"t/test_p{i}.py": PLAIN for i in range(3)}
    bench = tree(tmp_path, files, approved=list(files))
    toy.edit_module(bench, "t/test_p0.py")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    r = receipt(res)
    assert res.rc == 0 and r["stale_approvals"] == ["bench/tests/t/test_p0.py"]
    assert any("stale" in w for w in r["warnings"])
    assert toy.lane_of(toy.items(tmp_path), "test_p0.py") == {"serial"}


# --------------------------------------------------------------------------- red-run publication and exit status
FAILING = "import pytest\n\ndef test_fail():\n    assert 1 == 2, 'toy'\n\ndef test_ok():\n    pass\n"


def test_a_red_but_complete_run_publishes_the_merged_junit_and_exits_like_serial(tmp_path, scheduler, daemon):
    """[new] designer answer 3 / M75: complete red run -> merged JUnit published, exit status 1 like serial pytest, receipt FAIL."""
    files = {"t/test_par_red.py": FAILING, "t/test_ser_red.py": FAILING, "t/test_par_ok.py": PLAIN}
    bench = tree(tmp_path, files, approved=["t/test_par_red.py", "t/test_par_ok.py"])
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    toy.reset_observations(tmp_path)
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert control.rc == 1 and res.rc == control.rc
    assert res.junit.is_file() and toy.outcomes(res.junit) == toy.outcomes(control.junit)
    r = receipt(res)
    assert r["verdict"] == "FAIL" and not r["problems"] and len(r["failed_tests"]) == 2


def test_an_incomplete_run_publishes_no_junit_and_says_incomplete(tmp_path, scheduler, daemon):
    """[new] Design 6: a crashed worker is INCOMPLETE (no JUnit), distinct from FAIL."""
    kill = ("import os, signal\n\ndef test_die():\n    if os.environ.get('PYTEST_XDIST_WORKER'):\n"
            "        os.kill(os.getpid(), signal.SIGKILL)\n")
    files = {"t/test_die.py": kill, "t/test_p.py": PLAIN}
    bench = tree(tmp_path, files, approved=list(files))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc != 0 and not res.junit.exists() and receipt(res)["verdict"] == "INCOMPLETE"


FORCE_EXIT = '''
@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if not session.config.option.collectonly and any(i.name == "test_victim" for i in session.items):
        session.exitstatus = 1      # a session-level failure that no test report carries
'''


@pytest.mark.parametrize("lane", ["serial", "parallel"])
def test_a_session_level_failure_with_all_reports_green_is_not_a_pass(tmp_path, scheduler, daemon, lane):
    """[new] Design 6: the serial run exits 1 here; a gate that reports PASS because every per-test report is green loses it."""
    files = {"t/test_victim.py": "def test_victim():\n    pass\n"}
    bench = tree(tmp_path, files, approved=list(files) if lane == "parallel" else (), conftest_extra=FORCE_EXIT)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    assert control.rc == 1
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, junit_name="gate.xml")
    assert res.rc != 0, receipt(res)["verdict"]


TAMPER = '''
@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logreport(report):
    if os.environ.get("C432_TAMPER") and report.skipped and "test_skip" in report.nodeid and report.when != "call" \\
            and getattr(report, "node", None) is not None:      # only reports forwarded by an xdist worker
        report.longrepr = (report.longrepr[0], report.longrepr[1], "Skipped: tampered reason")
'''


def test_a_forwarded_skip_reason_that_differs_from_the_workers_is_incomplete(tmp_path, scheduler, daemon):
    """[new] AC5 / Design 6 (the delivery-1 test of this name tests the controller too early; here the hook checks each report)."""
    files = {"t/test_skips.py": "import pytest\n\n@pytest.mark.skip(reason='toy item skip')\ndef test_skip():\n    pass\n"}
    bench = tree(tmp_path, files, approved=list(files), conftest_extra=TAMPER)
    clean = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, junit_name="clean.xml")
    assert clean.rc == 0, clean.out[-1500:]
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, extra_env={"C432_TAMPER": "1"}, junit_name="t.xml")
    assert res.rc != 0 and any("forwarded" in p for p in receipt(res)["problems"])


# --------------------------------------------------------------------------- fences a child or a path alias might escape
ESCAPES = {
    # the link is made by a non-Python child (`ln`), so the in-process audit never sees the real path at creation
    "symlink_to_real_workdir": ("import os, subprocess\n\ndef test_symlink_into_real_workdir(tmp_path):\n    link = tmp_path / 'l'\n"
                                "    subprocess.run(['ln', '-s', os.environ['C432_REAL_WD'], str(link)], check=True)\n"
                                "    assert (link / 'secret.txt').read_text() == 'real'\n"),
    "ps_with_cleared_env": "import subprocess\n\ndef test_ps_env_cleared():\n    subprocess.run(['ps', '-ax'], check=True, capture_output=True, env={})\n",
    "ps_absolute_path": "import subprocess\n\ndef test_ps_absolute():\n    subprocess.run(['/bin/ps', '-ax'], check=True, capture_output=True)\n",
    "psutil_scan": "import psutil\n\ndef test_psutil_scan():\n    assert list(psutil.process_iter(['pid']))\n",
    "fixed_high_port": ("import socket\n\ndef test_bind_fixed_high_port():\n    s = socket.socket()\n"
                       "    s.bind(('127.0.0.1', 51234))\n    s.close()\n"),
    "stat_real_workdir": ("import os\n\ndef test_stat_real_workdir():\n    assert os.path.exists(os.path.join(os.environ['C432_REAL_WD'], 'secret.txt'))\n"),
}


@pytest.fixture(scope="module")
def escapes(tmp_path_factory, scheduler=None):
    sched = toy.scheduler_path(tmp_path_factory)
    d = toy.FakeDocker()
    root = tmp_path_factory.mktemp("c432-escapes")
    files = {f"t/test_e_{k}.py": v for k, v in ESCAPES.items()}
    bench = tree(root, files, approved=list(files))
    res = toy.run_gate(bench, 3, scheduler=sched, daemon=d)
    yield dict(res=res, failed={n for _c, n in toy.failing(res.junit)} if res.junit.exists() else set())
    d.close()


RESIDUAL = pytest.mark.xfail(strict=True, reason="C432 residual 3c")     # designer's ruling, delivery 4


@pytest.mark.skip(reason="RETIRED (C443): fences removed (PATH shims, audit hook, socket guards, workdir fence); the escape probes and "
                         "the residual 3c xfails have no subject")
@pytest.mark.parametrize("name, test", [("symlink_to_real_workdir", "test_symlink_into_real_workdir"),
                                        pytest.param("ps_with_cleared_env", "test_ps_env_cleared", marks=RESIDUAL),
                                        pytest.param("ps_absolute_path", "test_ps_absolute", marks=RESIDUAL),
                                        pytest.param("psutil_scan", "test_psutil_scan", marks=RESIDUAL),
                                        ("fixed_high_port", "test_bind_fixed_high_port"),
                                        pytest.param("stat_real_workdir", "test_stat_real_workdir", marks=RESIDUAL)])
def test_probe_fence_escape_is_caught(escapes, name, test):
    """[probe] Design 4 / threat 'a fence a child escapes': each way past the fences, in an (wrongly) approved module, must
    still fail the test. A pass here is a path the candidate's fences do not cover (the implementer's report lists some)."""
    assert escapes["res"].junit.is_file(), escapes["res"].out[-800:]
    assert test in escapes["failed"]


# --------------------------------------------------------------------------- survivors
DETACH = ('import subprocess, sys, os\nfrom pathlib import Path\n\ndef test_leaves_a_detached_child():\n'
          '    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True,\n'
          '                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n'
          '    Path(os.environ["C432_ROOT"], "pid-" + Path(__file__).stem).write_text(str(p.pid))\n')


@pytest.mark.parametrize("lane", ["serial", "parallel"])
def test_a_detached_child_left_by_a_passing_test_is_swept_and_recorded(tmp_path, scheduler, daemon, lane):
    """[new] Design 7: no survivor after the gate; the sweep is recorded; the verdict is the tests' verdict (green)."""
    files = {"t/test_det.py": DETACH}
    bench = tree(tmp_path, files, approved=list(files) if lane == "parallel" else ())
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    pid = int(next(tmp_path.glob("pid-*")).read_text())
    survivors = toy.wait_dead([pid], grace=5.0)
    try:
        assert survivors == []
        swept = receipt(res)["swept"]
        assert any(s.get("pid") == pid for v in swept.values() for s in v), swept
        assert res.rc == 0
    finally:
        for p in survivors:
            os.kill(p, 9)


# --------------------------------------------------------------------------- Docker attribution
# Delivery 5 (ledger r2 row 10: an outage counts only when BOTH bracketing probes saw the daemon down; one-sided is `unknown`):
# d1 takes the daemon down (passes); d2 fails with it still down (before AND after probes down -> outage); d3 brings it back and
# fails (before down, after up: one-sided -> unknown); d4 fails with every probe up (unknown).
D1 = ('import os\nfrom pathlib import Path\n\ndef test_d1_goes_down():\n'
      '    Path(os.path.dirname(os.environ["DOCKER_HOST"][7:]), "cli-down").touch()\n')
D2 = "def test_d2_fails_while_down():\n    assert False, 'daemon lost'\n"
D3 = ('import os\nfrom pathlib import Path\n\ndef test_d3_recovers_then_fails():\n'
      '    Path(os.path.dirname(os.environ["DOCKER_HOST"][7:]), "cli-down").unlink()\n    assert False, "one-sided"\n')
D4 = "def test_d4_fails_with_the_daemon_up():\n    assert False, 'unrelated'\n"


def test_docker_failures_are_attributed_to_an_outage_only_when_the_probes_bracket_it(tmp_path, scheduler):
    """[new] Design 9 / row 10: both bracketing probes down -> outage; one-sided or none -> unknown; the window has an end."""
    daemon = toy.FakeDocker()
    try:
        files = {"t/test_d1.py": D1, "t/test_d2.py": D2, "t/test_d3.py": D3, "t/test_d4.py": D4}
        bench = tree(tmp_path, files, serial=[("docker", list(files))])
        res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
        r = receipt(res)
        attr = {a["nodeid"].split("::")[-1]: a["attribution"] for a in r["docker"]["failures"]}
        assert attr == {"test_d2_fails_while_down": "outage", "test_d3_recovers_then_fails": "unknown",
                        "test_d4_fails_with_the_daemon_up": "unknown"}, attr
        assert r["docker"]["outages"] and r["docker"]["outages"][0]["end"] is not None
        assert res.rc == 1 and r["verdict"] == "FAIL"
    finally:
        daemon.close()


# --------------------------------------------------------------------------- local_gate wiring and digests
def test_the_stack_step_carries_the_policy_worker_count_a_unique_run_token_and_docker_required(tmp_path, monkeypatch):
    """[new] Design 5 / 7 / 9: set explicitly (not inherited), per scratch, never the caller's value."""
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "w"))
    monkeypatch.setenv(G.STACK_WORKERS_ENV, "1")
    envs = []
    for scratch in (tmp_path / "a", tmp_path / "b"):
        (step,) = [s for s in G.steps_for("stack", scratch, None, pushed_base="1" * 40) if s.name == "pytest"]
        envs.append(step.env)
    assert envs[0][G.STACK_WORKERS_ENV] == str(stack_lanes.configured_workers()) != "1"
    assert envs[0][G.STACK_DOCKER_ENV] == "required"
    assert len(envs[0][G.STACK_RUN_TOKEN_ENV]) == 32 and envs[0][G.STACK_RUN_TOKEN_ENV] != envs[1][G.STACK_RUN_TOKEN_ENV]


def test_stack_only_policy_inputs_change_the_stack_digest_and_never_a_forks(tmp_path, monkeypatch):
    """[new] Design 8: the runner files and the lane policy are in the stack's policy digest, not the forks'."""
    src = Path(G.__file__).resolve().parent
    clone = tmp_path / "benchmark"
    (clone / "bench").mkdir(parents=True)
    for name in ("local_gate.py", *G.STACK_RUNNER_FILES):
        shutil.copyfile(src / name, clone / "bench" / name)
    shutil.copyfile(src.parent / "requirements-stack-gate.lock", clone / "requirements-stack-gate.lock")
    monkeypatch.setattr(G, "__file__", str(clone / "bench/local_gate.py"))
    before = {r: G._gate_source(r) for r in ("stack", "mlx-vlm", "mlx-serve")}
    for name in G.STACK_RUNNER_FILES:
        path = clone / "bench" / name
        original = path.read_bytes()
        path.write_bytes(original + b"\n ")
        after = {r: G._gate_source(r) for r in before}
        path.write_bytes(original)
        assert after["stack"] != before["stack"], name
        assert after["mlx-vlm"] == before["mlx-vlm"] and after["mlx-serve"] == before["mlx-serve"], name


def test_a_widened_pass_whose_lane_manifest_is_missing_is_a_problem(tmp_path):
    """[new] Design 8: `_stack_suite_facts` refuses a parallel PASS without lanes.json / classification / fences."""
    scratch = tmp_path / "s"
    bench = scratch / "benchmark/bench"
    bench.mkdir(parents=True)
    src = Path(G.__file__).resolve().parent
    for name in ("stack_lanes.py", *G.STACK_RUNNER_FILES):
        shutil.copyfile(src / name, bench / name)
    import hashlib
    files = {n: hashlib.sha256((bench / n).read_bytes()).hexdigest() for n in G.STACK_RUNNER_FILES}
    runner = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    suite = scratch / G.STACK_SUITE_DIR
    suite.mkdir()
    (suite / G.STACK_SUITE_RECEIPT).write_text(json.dumps(dict(verdict="PASS", mode="parallel", runner=dict(sha256=runner))))
    _facts, problems, _keep = G._stack_suite_facts(scratch, 0)
    assert any("lane manifest" in p for p in problems) and any("classification_sha256" in p for p in problems)
    _facts, problems, _keep = G._stack_suite_facts(scratch, 1)
    assert any("disagrees with exit status" in p for p in problems)
