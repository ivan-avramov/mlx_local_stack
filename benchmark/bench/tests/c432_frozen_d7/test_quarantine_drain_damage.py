"""C443 round-4 fixes on a toy tree through the real gate: the quarantine list is honoured by the planner (and a damaged list
refuses rather than reading as empty); the next lane never starts after an unverified drain; damaged manifest entries make the
run INCOMPLETE (never a crash) and the serial lane still runs after a clean drain."""

import json

import pytest

from bench import local_gate as G
from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d7.conftest import POLICY, toy_policy

QUARANTINE_ENV = "MLX_STACK_GATE_QUARANTINE"
PAR = ("p/test_par_a.py", "p/test_par_b.py")
SER = "p/test_ser_last.py"


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


def tree(tmp_path, *, conftest_extra=""):
    files = {m: toy.CLEAN for m in (*PAR, SER)}
    files["p/__init__.py"] = ""
    bench = toy.make_tree(tmp_path, files, conftest_extra=conftest_extra)
    toy_policy(bench)
    toy.approve(bench, *PAR)                      # SER stays unclassified -> the serial lane
    return bench


def run(bench, scheduler, daemon, extra_env=None, entry_code=None):
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon, extra_env=extra_env, entry_code=entry_code)
    read = lambda n: json.loads((res.evidence / n).read_text()) if (res.evidence / n).is_file() else {}   # noqa: E731
    return res, read("lanes.json"), read("suite-receipt.json")


def lane(tmp_path, module):
    return toy.lane_of(toy.items(tmp_path), module.split("/")[-1])


# --------------------------------------------------------------------------- quarantine
def write_quarantine(path, *modules):
    path.write_text(json.dumps(dict(version=1, modules={toy.module_path(m): dict(finding="ref-1", sha="a" * 40, at="t") for m in modules},
                                    findings={"ref-1": dict(id="ref-1")})))


def test_a_quarantined_approved_module_runs_serial_and_its_approval_stays_in_the_policy(tmp_path, scheduler, daemon):
    bench = tree(tmp_path)
    listed = tmp_path / "stack-quarantine.json"
    write_quarantine(listed, PAR[0])
    policy_before = (bench / POLICY).read_bytes()
    res, lanes, receipt = run(bench, scheduler, daemon, {QUARANTINE_ENV: str(listed)})
    assert res.rc == 0, res.out[-1500:]
    assert lane(tmp_path, PAR[0]) == {"serial"} and lane(tmp_path, PAR[1]) == {"parallel"}
    row = lanes["modules"][toy.module_path(PAR[0])]
    assert row["lane"] == "serial" and row.get("quarantined") is True and "ref-1" in row["reason"]
    assert receipt["quarantine"]["modules"] == [toy.module_path(PAR[0])]
    assert (bench / POLICY).read_bytes() == policy_before         # the live policy is never edited
    assert toy.no_overlap(toy.items(tmp_path))


def test_without_the_quarantine_list_the_same_module_runs_parallel(tmp_path, scheduler, daemon):
    """control for the test above"""
    bench = tree(tmp_path)
    res, _l, _r = run(bench, scheduler, daemon)
    assert res.rc == 0 and lane(tmp_path, PAR[0]) == lane(tmp_path, PAR[1]) == {"parallel"}


def test_a_quarantine_beats_a_current_own_hash_and_a_current_shared_fingerprint(tmp_path, scheduler, daemon):
    """Precedence: quarantine, then own-hash stale, then shared stale. A quarantined module that is also stale reports the
    quarantine."""
    bench = tree(tmp_path)
    toy.edit_module(bench, PAR[0])
    listed = tmp_path / "stack-quarantine.json"
    write_quarantine(listed, PAR[0])
    res, lanes, _r = run(bench, scheduler, daemon, {QUARANTINE_ENV: str(listed)})
    assert res.rc == 0 and lane(tmp_path, PAR[0]) == {"serial"}
    assert lanes["modules"][toy.module_path(PAR[0])].get("quarantined") is True


def test_a_missing_quarantine_file_is_an_empty_list(tmp_path, scheduler, daemon):
    bench = tree(tmp_path)
    res, _l, receipt = run(bench, scheduler, daemon, {QUARANTINE_ENV: str(tmp_path / "does-not-exist.json")})
    assert res.rc == 0 and lane(tmp_path, PAR[0]) == {"parallel"}
    assert receipt["quarantine"]["present"] is False


@pytest.mark.parametrize("text", ["{not json", "[]", '{"modules": []}', '{"modules": {"bench/tests/p/test_par_a.py": "x"}}',
                                  '{"modules": {"bench/tests/p/test_par_a.py": {}}}', ""],
                         ids=["not-json", "list", "modules-list", "entry-not-object", "entry-without-finding", "empty-file"])
def test_a_damaged_quarantine_list_refuses_the_run_and_is_never_read_as_empty(tmp_path, scheduler, daemon, text):
    bench = tree(tmp_path)
    listed = tmp_path / "stack-quarantine.json"
    listed.write_text(text)
    res, _l, receipt = run(bench, scheduler, daemon, {QUARANTINE_ENV: str(listed)})
    assert res.rc != 0
    assert receipt.get("verdict") not in ("PASS", "FAIL"), receipt.get("verdict")
    assert toy.items(tmp_path) == [], "no test ran: a quarantine the gate cannot read must not become an empty one"
    assert not res.junit.exists()


# --------------------------------------------------------------------------- the drain rule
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


def test_the_serial_lane_never_starts_after_an_unverified_drain(tmp_path, scheduler, daemon):
    """The parallel lane's drain reports survivors past its timeout: the serial lane must not start beside them; the run is
    INCOMPLETE (never PASS, never a bare FAIL) with the diagnostics kept and no JUnit published."""
    bench = tree(tmp_path)
    res, lanes, receipt = run(bench, scheduler, daemon, entry_code=UNVERIFIED_DRAIN)
    assert res.rc != 0 and receipt["verdict"] == "INCOMPLETE", (receipt.get("verdict"), res.out[-1500:])
    assert lane(tmp_path, PAR[0]) == {"parallel"}
    assert lane(tmp_path, SER) == set(), "the serial lane started beside unverified survivors"
    assert any("survive" in p for p in receipt["problems"]), receipt["problems"]
    assert not (res.evidence / "serial.json").exists()
    kept = {p.name for p in res.evidence.iterdir()}
    assert {"parallel.json", "lanes.json", "suite-receipt.json"} <= kept, sorted(kept)
    assert not res.junit.exists()
    assert G.derive_stack_verdict(lanes)[0] == "INCOMPLETE"


def test_a_verified_drain_lets_the_serial_lane_run(tmp_path, scheduler, daemon):
    """control for the test above"""
    bench = tree(tmp_path)
    res, _l, receipt = run(bench, scheduler, daemon)
    assert res.rc == 0 and receipt["verdict"] == "PASS" and lane(tmp_path, SER) == {"serial"}


# --------------------------------------------------------------------------- damaged entries
DAMAGE = '''\
import atexit, json

def pytest_configure(config):
    target = config.getoption("stack_gate_manifest", None)
    if target is None:
        return
    worker = getattr(config, "workerinput", None)
    if {controller} and worker is None and target.name == "parallel.json":
        atexit.register(lambda: target.write_text(json.dumps({{"workers": 3}})))
    if not {controller} and worker is not None and worker["workerid"] == "gw0":
        path = target.with_suffix(".gw0.json")
        def damage():
            doc = json.loads(path.read_text())
            doc["workers"] = [{{"id": "gw0"}}]
            doc["collection_skips"].append(["only-a-node-id"])
            path.write_text(json.dumps(doc))
        atexit.register(damage)
'''


@pytest.mark.parametrize("controller, needle", [(True, "parallel.json: manifest damaged"), (False, "parallel.gw0.json: manifest damaged")],
                         ids=["controller-shape", "nested-worker-entry"])
def test_a_damaged_lane_manifest_is_incomplete_not_a_crash_and_the_serial_lane_still_runs(tmp_path, scheduler, daemon, controller, needle):
    bench = tree(tmp_path, conftest_extra=DAMAGE.format(controller=controller))
    res, _l, receipt = run(bench, scheduler, daemon)
    assert res.rc != 0 and receipt["verdict"] == "INCOMPLETE", (receipt.get("verdict"), receipt.get("problems"), res.out[-1200:])
    assert any(needle in p for p in receipt["problems"]), receipt["problems"]
    assert lane(tmp_path, SER) == {"serial"}, "a clean drain: the serial lane still runs"
    assert receipt["lanes"]["serial"]["rc"] == 0
    assert not res.junit.exists()


# derive_stack_verdict on damaged entries (the gate re-derives the verdict from the kept lane manifest)
def good_manifest():
    node = "benchmark/bench/tests/p/test_x.py::test_a"
    return dict(selected=[node], reports=[dict(nodeid=node, phase=ph, outcome="passed", kind="passed", lane="serial", worker=None)
                                          for ph in ("setup", "call", "teardown")],
                lane_exits=dict(serial=dict(rc=0)), docker=dict(required=False, outages=[]), mode="serial", modules={})


def test_the_damage_shapes_start_from_a_manifest_that_derives_pass():
    assert G.derive_stack_verdict(good_manifest()) == ("PASS", [])


def damaged(mutate):
    doc = good_manifest()
    mutate(doc)
    return doc


SHAPES = {
    "report-none": lambda d: d["reports"].append(None),
    "report-string": lambda d: d["reports"].append("x"),
    "nodeid-int": lambda d: d["reports"][0].update(nodeid=7),
    "nodeid-list": lambda d: d["reports"][0].update(nodeid=["a"]),
    "lane-list": lambda d: d["reports"][0].update(lane=["serial"]),
    "worker-dict": lambda d: d["reports"][0].update(worker={"id": 1}),
    "phase-list": lambda d: d["reports"][0].update(phase=["call"]),
    "outcome-dict": lambda d: d["reports"][1].update(outcome={"x": 1}),
    "selected-int": lambda d: d["selected"].append(5),
    "selected-list": lambda d: d["selected"].append(["a"]),
    "selected-none": lambda d: d.update(selected=None),
    "reports-dict": lambda d: d.update(reports={}),
    "lane-exits-list": lambda d: d.update(lane_exits=[]),
    "serial-exit-list": lambda d: d["lane_exits"].update(serial=[]),
    "rc-list": lambda d: d["lane_exits"]["serial"].update(rc=[0]),
    "rc-dict": lambda d: d["lane_exits"]["serial"].update(rc={"x": 1}),
    "docker-list": lambda d: d.update(docker=[]),
    "docker-outages-str": lambda d: d["docker"].update(outages="none"),
    "docker-missing": lambda d: d.pop("docker"),
}


FINDING = pytest.mark.xfail(strict=True, reason="d7 finding (minor): a report whose outcome is not a recognised string derives PASS; only "
                                                "the suite's own plugin writes outcomes, so no supported condition reaches it")


@pytest.mark.parametrize("shape", [pytest.param(s, marks=FINDING) if s == "outcome-dict" else s for s in SHAPES])
def test_damaged_manifest_entries_derive_incomplete_and_never_raise(shape):
    verdict, problems = G.derive_stack_verdict(damaged(SHAPES[shape]))
    assert verdict == "INCOMPLETE" and problems, (shape, verdict)


def test_the_selected_set_is_built_once_so_the_derivation_is_not_quadratic():
    """Measured, not asserted by reading: n = 4000 selected nodes must derive in a time that a per-node rebuild (n x n) cannot."""
    import time

    n = 4000
    nodes = [f"benchmark/bench/tests/p/test_x.py::test_{i}" for i in range(n)]
    doc = dict(selected=nodes, lane_exits=dict(serial=dict(rc=0)), docker=dict(required=False, outages=[]), mode="serial",
               modules={}, reports=[dict(nodeid=nd, phase=ph, outcome="passed", kind="passed", lane="serial", worker=None)
                                    for nd in nodes for ph in ("setup", "call", "teardown")])
    t0 = time.monotonic()
    assert G.derive_stack_verdict(doc) == ("PASS", [])
    assert time.monotonic() - t0 < 5.0
