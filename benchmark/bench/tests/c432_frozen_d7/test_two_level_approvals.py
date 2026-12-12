"""C443 two-level approvals through the real gate on a toy tree: an approval binds the module's own file; ONE fingerprint binds
the shared test inputs. Own-file edit -> that module serial only. Shared-input edit -> every approval serial until
`refresh-shared`. New module -> serial until `approve`. The `approve` / `refresh-shared` commands refuse what they must."""

import json

import pytest

from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d7.conftest import POLICY, toy_policy

MODULES = ("a/test_one.py", "a/test_two.py", "a/test_three.py")
KEYS = {m: toy.module_path(m) for m in MODULES}


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def tree(tmp_path, extra=None):
    files = {m: toy.CLEAN for m in MODULES}
    files["a/__init__.py"] = ""
    files.update(extra or {})
    bench = toy.make_tree(tmp_path, files)
    toy_policy(bench)
    toy.approve(bench, *MODULES)
    return bench


def run(bench, scheduler, daemon, **kw):
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, **kw)
    lanes = json.loads((res.evidence / "lanes.json").read_text()) if (res.evidence / "lanes.json").is_file() else {}
    receipt = json.loads((res.evidence / "suite-receipt.json").read_text()) if (res.evidence / "suite-receipt.json").is_file() else {}
    return res, lanes, receipt


def observed(tmp_path, module):
    return toy.lane_of(toy.items(tmp_path), module.split("/")[-1])


def test_a_current_approval_runs_parallel_and_the_shared_fingerprint_is_recorded(tmp_path, scheduler, daemon):
    """[invariant] control: after `approve` + `refresh-shared` every approved module runs in the parallel lane."""
    bench = tree(tmp_path)
    res, _lanes, receipt = run(bench, scheduler, daemon)
    assert res.rc == 0, res.out[-1500:]
    assert all(observed(tmp_path, m) == {"parallel"} for m in MODULES)
    policy = json.loads((bench / POLICY).read_text())
    assert policy["shared"]["refreshed_by"] == "tester" and policy["shared"]["refreshed_at"]
    assert receipt["mode"] == "parallel"


def test_an_edit_of_one_modules_own_file_stales_only_that_module(tmp_path, scheduler, daemon):
    bench = tree(tmp_path)
    toy.edit_module(bench, MODULES[0])
    res, lanes, receipt = run(bench, scheduler, daemon)
    assert res.rc == 0, res.out[-1500:]
    assert observed(tmp_path, MODULES[0]) == {"serial"}
    assert observed(tmp_path, MODULES[1]) == observed(tmp_path, MODULES[2]) == {"parallel"}
    assert receipt["stale_approvals"] == [KEYS[MODULES[0]]]
    row = lanes["modules"][KEYS[MODULES[0]]]
    assert row["lane"] == "serial" and row.get("stale") is True and not row.get("shared_stale")
    assert toy.STALE_WORD in res.evidence_text and toy.no_overlap(toy.items(tmp_path))


def test_rewriting_the_same_bytes_keeps_both_levels(tmp_path, scheduler, daemon):
    bench = tree(tmp_path)
    for rel in (f"bench/tests/{MODULES[0]}", "bench/toy_lib.py"):
        (bench / rel).write_bytes((bench / rel).read_bytes())
    res, _l, _r = run(bench, scheduler, daemon)
    assert res.rc == 0 and all(observed(tmp_path, m) == {"parallel"} for m in MODULES)


@pytest.mark.parametrize("target", ["bench/toy_lib.py", "conftest.py", "bench/tests/__init__.py", "bench/tests/helper_mod.py"])
def test_a_shared_input_edit_sends_the_whole_widened_set_serial_until_refresh_shared(tmp_path, scheduler, daemon, target):
    """Shared inputs: any non-test `.py` under bench/ (helpers, conftests, runner files) and the benchmark/ root conftest."""
    bench = tree(tmp_path, extra={"helper_mod.py": "X = 1\n"} if target.endswith("helper_mod.py") else None)
    toy.approve(bench, *MODULES)                                  # (re-)records the fingerprint over the helper too
    path = bench / target
    path.write_text(path.read_text() + "\n# changed after the last refresh\n")
    res, lanes, receipt = run(bench, scheduler, daemon)
    assert res.rc == 0, res.out[-1500:]                           # the run still completes and passes: serial, not refused
    assert all(observed(tmp_path, m) == {"serial"} for m in MODULES)
    assert receipt["mode"] == "serial" and receipt["stale_approvals"] == []
    assert all(lanes["modules"][k].get("shared_stale") is True for k in KEYS.values())
    assert "refresh-shared" in res.evidence_text
    toy.reset_observations(tmp_path)
    again, _l, _r = run(bench, scheduler, daemon, junit_name=".gate-junit2.xml")
    assert again.rc == 0 and all(observed(tmp_path, m) == {"serial"} for m in MODULES), "the gate never refreshes by itself"
    out = toy.lanes_cli(bench, "refresh-shared", "--by", "reviewer")
    assert out.returncode == 0, out.stderr
    toy.reset_observations(tmp_path)
    third, _l, receipt3 = run(bench, scheduler, daemon, junit_name=".gate-junit3.xml")
    assert third.rc == 0 and all(observed(tmp_path, m) == {"parallel"} for m in MODULES), third.out[-1500:]
    assert receipt3["mode"] == "parallel"


def test_a_new_test_module_stays_serial_until_it_is_approved(tmp_path, scheduler, daemon):
    bench = tree(tmp_path, extra={"a/test_new.py": toy.CLEAN})
    res, lanes, _r = run(bench, scheduler, daemon)
    assert res.rc == 0, res.out[-1500:]
    assert observed(tmp_path, "a/test_new.py") == {"serial"}
    assert lanes["modules"][toy.module_path("a/test_new.py")]["reason"] == "unclassified"
    assert all(observed(tmp_path, m) == {"parallel"} for m in MODULES)        # a test module is not a shared input
    out = toy.lanes_cli(bench, "approve", "--by", "reviewer", "--reason", "pure, no host state", toy.module_path("a/test_new.py"))
    assert out.returncode == 0, out.stderr
    toy.reset_observations(tmp_path)
    res2, _l, _r = run(bench, scheduler, daemon, junit_name=".gate-junit2.xml")
    assert res2.rc == 0 and observed(tmp_path, "a/test_new.py") == {"parallel"}     # no `refresh-shared` needed
    entry = json.loads((bench / POLICY).read_text())["approved"][toy.module_path("a/test_new.py")]
    assert entry["reason"] == "pure, no host state" and entry["approved_by"] == "reviewer" and entry["approved_at"]


# --------------------------------------------------------------------------- the commands
def policy_bytes(bench):
    return (bench / POLICY).read_bytes()


@pytest.mark.parametrize("argv, why", [
    (["--by", "r", "--reason", "", "bench/tests/a/test_new.py"], "empty reason"),
    (["--by", "r", "--reason", "   ", "bench/tests/a/test_new.py"], "blank reason"),
    (["--by", "me@example.com", "--reason", "x", "bench/tests/a/test_new.py"], "an email as the role"),
    (["--by", "r", "--reason", "x", "bench/toy_lib.py"], "not a test module"),
    (["--by", "r", "--reason", "x", "bench/tests/a/test_missing.py"], "no such file"),
    (["--by", "r", "--reason", "x", "bench/tests/a/test_serial.py"], "a serial module"),
], ids=lambda v: v if isinstance(v, str) else "")
def test_approve_refuses_and_leaves_the_policy_untouched(tmp_path, argv, why):
    bench = tree(tmp_path, extra={"a/test_new.py": toy.CLEAN, "a/test_serial.py": toy.CLEAN})
    toy.mark_serial(bench, "docker", "a/test_serial.py")
    before = policy_bytes(bench)
    out = toy.lanes_cli(bench, "approve", *argv)
    assert out.returncode != 0 and "refused" in out.stderr, (why, out.stdout, out.stderr)
    assert policy_bytes(bench) == before


def test_approve_dry_run_changes_nothing_and_a_real_run_records_who_and_when(tmp_path):
    bench = tree(tmp_path, extra={"a/test_new.py": toy.CLEAN})
    before = policy_bytes(bench)
    key = toy.module_path("a/test_new.py")
    assert toy.lanes_cli(bench, "approve", "--dry-run", "--by", "r", "--reason", "why", key).returncode == 0
    assert policy_bytes(bench) == before
    assert toy.lanes_cli(bench, "approve", "--by", "r", "--reason", "why", key).returncode == 0
    entry = json.loads((bench / POLICY).read_text())["approved"][key]
    assert (entry["reason"], entry["approved_by"]) == ("why", "r") and entry["approved_at"] and len(entry["sha256"]) == 64


def test_refresh_shared_prints_the_diff_records_who_and_never_touches_the_approvals(tmp_path):
    bench = tree(tmp_path)
    approvals = json.loads((bench / POLICY).read_text())["approved"]
    lib = bench / "bench/toy_lib.py"
    lib.write_text(lib.read_text() + "OTHER = 2\n")
    out = toy.lanes_cli(bench, "refresh-shared", "--dry-run", "--by", "reviewer")
    assert out.returncode == 0 and "toy_lib.py" in out.stdout, (out.stdout, out.stderr)
    assert json.loads((bench / POLICY).read_text())["shared"]["refreshed_by"] == "tester"       # a dry run records nothing
    out = toy.lanes_cli(bench, "refresh-shared", "--by", "reviewer")
    assert out.returncode == 0 and "toy_lib.py" in out.stdout
    doc = json.loads((bench / POLICY).read_text())
    assert doc["shared"]["refreshed_by"] == "reviewer" and doc["shared"]["refreshed_at"]
    assert doc["approved"] == approvals
    assert toy.lanes_cli(bench, "refresh-shared", "--by", "x@example.com").returncode != 0


def test_a_policy_that_is_both_approved_and_serial_is_refused(tmp_path):
    bench = tree(tmp_path)
    doc = json.loads((bench / POLICY).read_text())
    doc["serial"][toy.module_path(MODULES[0])] = {"class": "a", "reason": "docker"}
    (bench / POLICY).write_text(json.dumps(doc))
    out = toy.lanes_cli(bench, "refresh-shared", "--by", "r")
    assert out.returncode != 0 and "refused" in out.stderr
