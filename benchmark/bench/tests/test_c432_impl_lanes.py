"""C432 unit tests: lane classification (two-level approvals: own file hash + shared-input fingerprint; quarantine; stale /
unclassified), the committed policy, `approve` / `refresh-shared`, outcome normalisation and comparison, Docker continuity
helpers, and the gate's stack-step wiring and verdict re-derivation (local_gate)."""

import builtins
import hashlib
import json
from pathlib import Path

import pytest

from bench import local_gate, stack_lanes as L, stack_suite


# ------------------------------------------------------------------ a toy tree
def _tree(tmp_path):
    bench = tmp_path / "benchmark"
    files = {
        "bench/__init__.py": "",
        "bench/helper.py": "X = 1\n",
        "bench/tests/__init__.py": "",
        "bench/tests/conftest.py": "",
        "bench/tests/support.py": "Y = 1\n",
        "bench/tests/pkg/__init__.py": "",
        "bench/tests/pkg/conftest.py": "",
        "bench/tests/test_a.py": "from bench import helper\n\ndef test_a():\n    assert helper.X\n",
        "bench/tests/test_b.py": "def test_b():\n    pass\n",
        "bench/tests/pkg/test_c.py": "def test_c():\n    pass\n",
        "bench/tests/data.json": "{}\n",
        "requirements-bench.lock": "pytest==9\n",
        "run.py": "TOP = 1\n",
    }
    for rel, text in files.items():
        (bench / rel).parent.mkdir(parents=True, exist_ok=True)
        (bench / rel).write_text(text)
    return bench


A, B, C = "bench/tests/test_a.py", "bench/tests/test_b.py", "bench/tests/pkg/test_c.py"


def _policy(bench, approve=(A, B), serial=None):
    doc = dict(version=L.POLICY_VERSION, workers=2, max_workers=4, serial_warn_seconds=1, approved={}, serial=serial or {})
    L.approve(doc, list(approve), reason="audited", by="designer", bench=bench, at="2026-12-11")
    L.refresh_shared(doc, by="designer", bench=bench, at="2026-12-11")
    return L.load_policy_text(L.dump_policy(doc))


def _lanes_of(bench, policy, files=(A, B, C), **kw):
    return {f: r["lane"] for f, r in L.classify(list(files), policy, bench, **kw).items()}


# ------------------------------------------------------------------ the shared file set (a plain set, no import graph)
def test_the_shared_inputs_are_every_non_test_bench_module_the_conftests_and_the_locks(tmp_path):
    bench = _tree(tmp_path)
    (bench / "conftest.py").write_text("")
    got = L.shared_files(bench)
    assert got == sorted(["bench/__init__.py", "bench/helper.py", "bench/tests/__init__.py", "bench/tests/conftest.py",
                          "bench/tests/support.py", "bench/tests/pkg/__init__.py", "bench/tests/pkg/conftest.py",
                          "conftest.py", "requirements-bench.lock"])
    assert not any(L.is_test_module(f) for f in got)
    assert L.is_test_module(A) and not L.is_test_module("bench/test_not_under_tests.py")
    assert L.fingerprint(L.shared_table(bench)) == L.fingerprint(L.shared_table(bench))


# ------------------------------------------------------------------ two-level approvals
def test_a_current_approval_is_parallel_and_everything_else_serial_with_its_reason(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench, serial={C: {"class": "e", "reason": "real clock"}})
    rows = L.classify([A, B, C, "bench/tests/test_none.py"], policy, bench)
    assert rows[A]["lane"] == rows[B]["lane"] == "parallel" and rows[A]["reason"] == "audited"
    assert (rows[C]["lane"], rows[C]["class"], rows[C]["reason"]) == ("serial", "e", "real clock")
    assert rows["bench/tests/test_none.py"]["reason"] == "unclassified"


def test_a_changed_module_file_sends_only_that_module_serial(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    (bench / A).write_text((bench / A).read_text() + "\n# edited\n")
    rows = L.classify([A, B], policy, bench)
    assert rows[A]["lane"] == "serial" and rows[A]["stale"] and rows[A]["reason"] == L.STALE_OWN
    assert rows[A]["approved_sha256"] == policy["approved"][A]["sha256"]
    assert rows[B]["lane"] == "parallel"


@pytest.mark.parametrize("shared", ["bench/helper.py", "bench/tests/conftest.py", "bench/tests/support.py",
                                    "bench/tests/pkg/conftest.py", "requirements-bench.lock", "bench/new_module.py"])
def test_a_shared_input_change_sends_the_whole_widened_set_serial_until_refreshed(tmp_path, shared):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    path = bench / shared
    path.write_text((path.read_text() if path.exists() else "") + "\n# edited\n")
    rows = L.classify([A, B], policy, bench)
    assert {r["lane"] for r in rows.values()} == {"serial"}
    assert all(r["shared_stale"] and r["reason"] == L.STALE_SHARED and not r.get("stale") for r in rows.values())
    previous = L.refresh_shared(policy, by="designer", bench=bench)
    assert previous and policy["shared"]["sha256"] != previous
    assert _lanes_of(bench, policy, (A, B)) == {A: "parallel", B: "parallel"}


def test_changes_outside_the_shared_set_and_the_module_keep_the_approvals(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    for rel in (C, "bench/tests/data.json", "run.py"):
        (bench / rel).write_text((bench / rel).read_text() + "\n# edited\n")
    assert _lanes_of(bench, policy, (A, B)) == {A: "parallel", B: "parallel"}


def test_a_policy_without_a_shared_fingerprint_runs_every_approval_serial(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    del policy["shared"]
    rows = L.classify([A, B], policy, bench)
    assert {r["lane"] for r in rows.values()} == {"serial"} and rows[A]["reason"] == L.NOT_READY


def test_a_quarantined_module_runs_serial_whatever_its_approval(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    rows = L.classify([A, B], policy, bench, quarantine={A: dict(finding="ref-1")})
    assert rows[A]["lane"] == "serial" and rows[A]["quarantined"] and "ref-1" in rows[A]["reason"]
    assert rows[B]["lane"] == "parallel"


# ------------------------------------------------------------------ approve / refresh-shared
def test_approve_records_the_file_hash_reason_who_and_when_and_refuses_serial_modules(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench, approve=(), serial={C: {"class": "a", "reason": "docker"}})
    assert L.approve(policy, [A], reason="audited: no host state", by="designer", bench=bench, at="2026-12-11") == {A: None}
    entry = policy["approved"][A]
    assert entry == dict(sha256=L.file_sha256(bench / A), reason="audited: no host state", approved_by="designer",
                         approved_at="2026-12-11")
    (bench / A).write_text("def test_a():\n    pass\n")
    entry["seconds"] = 3.0
    assert L.approve(policy, [A], reason="re-audited", by="operator", bench=bench) == {A: entry["sha256"]}
    assert policy["approved"][A]["seconds"] == 3.0 and policy["approved"][A]["sha256"] == L.file_sha256(bench / A)
    for modules, kw, message in (([C], {}, "serial"), (["bench/tests/support.py"], {}, "not a test module"),
                                 ([A], dict(reason=" "), "reason"), ([A], dict(by="someone@example.invalid"), "role")):
        args = dict(reason="r", by="designer") | kw
        with pytest.raises(L.PolicyError, match=message):
            L.approve(policy, modules, bench=bench, **args)


def test_the_shared_diff_summary_lists_added_removed_and_changed_files(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    store = {L.git_blob(b"X = 1\n"): b"X = 1\n"}
    (bench / "bench/helper.py").write_text("X = 2\nZ = 3\n")
    (bench / "bench/tests/support.py").unlink()
    (bench / "bench/added.py").write_text("")
    diff = L.shared_diff(policy, bench, read_blob=store.get)
    assert diff == dict(added=["bench/added.py"], removed=["bench/tests/support.py"], changed={"bench/helper.py": (2, 1)})
    (bench / "bench/tests/conftest.py").write_text("# x\n")
    assert L.shared_diff(policy, bench, read_blob=store.get)["changed"]["bench/tests/conftest.py"] is None   # no old blob


def test_the_cli_approves_and_refreshes_with_who_and_dry_run(tmp_path, capsys):
    bench = _tree(tmp_path)
    path = bench / "bench" / L.POLICY_NAME
    path.write_text(L.dump_policy(_policy(bench, approve=())))
    assert L.main(["--bench", str(bench), "approve", "--by", "designer", "--reason", "audited", "--dry-run", A]) == 0
    assert A not in L.load_policy(path)["approved"]
    assert L.main(["--bench", str(bench), "approve", "--by", "designer", "--reason", "audited", A]) == 0
    assert L.load_policy(path)["approved"][A]["approved_by"] == "designer"
    (bench / "bench/helper.py").write_text("X = 9\n")
    capsys.readouterr()
    assert L.main(["--bench", str(bench), "refresh-shared", "--by", "designer", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "changed  bench/helper.py" in out and "dry run" in out
    assert L.classify([A], L.load_policy(path), bench)[A]["shared_stale"]
    assert L.main(["--bench", str(bench), "refresh-shared", "--by", "designer"]) == 0
    doc = L.load_policy(path)
    assert doc["shared"]["refreshed_by"] == "designer" and doc["shared"]["refreshed_at"]
    assert L.classify([A], doc, bench)[A]["lane"] == "parallel"
    assert L.main(["--bench", str(bench), "approve", "--by", "x@example.invalid", "--reason", "r", A]) == 1


@pytest.mark.parametrize("change, message", [
    (lambda d: d.pop("serial"), "missing"),
    (lambda d: d.update(version=1), "version"),
    (lambda d: d.update(workers=0), "workers"),
    (lambda d: d.update(workers=9), "workers"),
    (lambda d: d["approved"][A].update(sha256="ab"), "sha256"),
    (lambda d: d["approved"][A].pop("approved_by"), "approved_by"),
    (lambda d: d["approved"][A].update(reason=""), "reason"),
    (lambda d: d["approved"].update({"elsewhere/test_x.py": d["approved"][A]}), "test module"),
    (lambda d: d["serial"].update({"bench/tests/test_x.py": {"class": "z", "reason": "r"}}), "class"),
    (lambda d: d["serial"].update({A: {"class": "a", "reason": "r"}}), "both"),
    (lambda d: d["shared"].update(sha256="0" * 64), "fingerprint"),
    (lambda d: d["shared"]["files"].update({"bench/x.py": "nothex"}), "fingerprint"),
    (lambda d: d["approved"][A].update(split=dict(chunks=1, basis="x")), "split"),
], ids=["no-serial", "version", "workers-0", "workers-9", "sha", "who", "reason", "path", "class", "both", "fingerprint",
        "blob", "split"])
def test_load_policy_refuses_malformed_policies(tmp_path, change, message):
    doc = json.loads(L.dump_policy(_policy(_tree(tmp_path))))
    change(doc)
    with pytest.raises(L.PolicyError, match=message):
        L.load_policy_text(json.dumps(doc))


def test_a_split_is_validated_and_carried(tmp_path):
    bench = _tree(tmp_path)
    policy = _policy(bench)
    policy["approved"][A]["split"] = dict(chunks=2, basis="measured")
    assert L.classify([A], L.load_policy_text(L.dump_policy(policy)), bench)[A]["split"] == 2
    ids = [f"f.py::t{i}" for i in range(7)]
    assert stack_suite.split_chunks(ids, 3) == [ids[0:3], ids[3:5], ids[5:7]]
    assert stack_suite.split_chunks(ids[:2], 3) == [ids[0:1], ids[1:2]]        # never an empty chunk


# ------------------------------------------------------------------ quarantine list (outside the policy)
def test_the_quarantine_list_adds_findings_and_a_damaged_list_refuses(tmp_path):
    path = tmp_path / L.QUARANTINE_NAME
    assert L.load_quarantine(path) == {}
    assert L.add_quarantine(path, [A, B], dict(id="ref-1", sha="a" * 40, at="t")) == [A, B]
    assert L.add_quarantine(path, [B, C], dict(id="ref-2", sha="b" * 40, at="t")) == [C]
    got = L.load_quarantine(path)
    assert {m: e["finding"] for m, e in got.items()} == {A: "ref-1", B: "ref-1", C: "ref-2"}
    assert set(json.loads(path.read_text())["findings"]) == {"ref-1", "ref-2"}
    for text in ("{", "[]", json.dumps(dict(modules={A: {}}))):
        path.write_text(text)
        with pytest.raises(L.PolicyError, match="quarantine"):
            L.load_quarantine(path)


# ------------------------------------------------------------------ the committed policy
def test_the_committed_policy_is_ready_and_carries_the_audited_classification():
    """Fix round 4: the policy ships in the two-level schema, ready — every approval's own hash current and the shared-input
    fingerprint recorded at this tree — with the audited classification carried over (reasons kept)."""
    policy = L.load_policy()
    assert policy["version"] == 2 and policy["workers"] == 16 and policy["workers"] <= policy["max_workers"]
    # C447 validation (2026-12-12): test_m64_arm_oc_parity moved approved -> serial class b (host process scan under contention)
    # C447 re-validation census (2026-12-12, L4): 58 modules reaching the real proc_guard scan or the provenance name scans moved
    # approved -> serial class b (test_m62_revision5 re-approved after the cold read); L7: the 52 modules running the real chain
    # runner with the sub-second test Timers moved approved -> serial class e
    # M87 s2 Part S (2026-12-25): test_m87_s2_witness_stack and test_m87_s2_witness_worker approved (scan clean)
    assert len(policy["approved"]) == 465 and len(policy["serial"]) == 172
    ok, why, _ = L.shared_state(policy)
    assert ok, why
    stale = [f for f, r in L.classify(list(policy["approved"]), policy).items() if r["lane"] != "parallel"]
    assert stale == [], "re-audit, then `python -m bench.stack_lanes approve`: " + ", ".join(stale[:5])
    assert all(e["reason"] and e["approved_by"] for e in policy["approved"].values())
    assert set(policy["seed"]) == set(stack_suite.CPU_FILES) and len(stack_suite.CPU_FILES) == 6
    assert all(s in policy["approved"] or s in policy["serial"] for s in policy["seed"])
    for file in list(policy["approved"]) + list(policy["serial"]):
        assert (L.BENCH / file).is_file(), file


def test_the_committed_policy_classifies_the_row_2_reaudit_findings_serial():
    """Ledger r2 row 2: each approval that hit a fence in the row-2 re-audit stays serial with its class."""
    serial = L.load_policy()["serial"]
    want = {"bench/tests/p475s1/test_c296_fixes.py": "b", "bench/tests/test_b2_fix2.py": "b",
            "bench/tests/test_provenance_fingerprint.py": "b", "bench/tests/test_c151_start_time.py": "c",
            "bench/tests/test_p371_review_r2_f11.py": "c", "bench/tests/test_exit_guard_drivers.py": "d",
            "bench/tests/test_m50_entrypoints.py": "d", "bench/tests/test_run_agentbench_os.py": "f"}
    assert {f: serial.get(f, {}).get("class") for f in want} == want


# ------------------------------------------------------------------ order
def test_schedule_and_projection():
    assert L.schedule(["x", "y", "z", "w"], dict(x=1.0, y=5.0, w=5.0)) == ["w", "y", "x", "z"]
    assert L.projected_wall(100, [10, 10, 40], 2, overhead_s=5) == 145
    assert L.projected_wall(100, [10, 10, 10, 10], 2) == 120
    assert L.lpt_wall([5, 4, 3, 3, 3], 2) == 10   # greedy longest-first: 5+3 | 4+3+3 (the optimum, 9, is not LPT's)
    assert L.lpt_wall([], 4) == 0.0


def _never_split(order):
    """Every directory's files (its subdirectories' included) form one contiguous run of `order`."""
    for f in order:
        parts = Path(f).parts
        for depth in range(1, len(parts)):
            prefix = parts[:depth]
            at = [i for i, g in enumerate(order) if Path(g).parts[:depth] == prefix]
            assert at == list(range(at[0], at[-1] + 1)), (prefix, order)


def test_package_blocks_keep_every_directory_contiguous_and_order_blocks_longest_first():
    seconds = {"t/pk/a.py": 100.0, "t/x.py": 75.0, "t/pk/c.py": 50.0, "t/pk/b.py": 1.0, "t/q/s/d.py": 80.0,
               "t/q/e.py": 2.0, "t/pk/deep/f.py": 60.0, "t/y.py": 90.0}
    files = [*seconds, "t/pk/u.py", "t/z.py"]
    order = L.package_blocks(L.schedule(files, seconds))
    assert order == ["t/pk/a.py", "t/pk/deep/f.py", "t/pk/c.py", "t/pk/b.py", "t/pk/u.py", "t/y.py",
                     "t/q/s/d.py", "t/q/e.py", "t/x.py", "t/z.py"]
    _never_split(order)
    flat = ["t/a.py", "t/b.py", "t/c.py"]
    assert L.package_blocks(L.schedule(flat, {"t/b.py": 3.0, "t/c.py": 2.0})) == ["t/b.py", "t/c.py", "t/a.py"]


@pytest.mark.parametrize("seed", [None, 0, 1, 7, 12345])
def test_the_parallel_lane_order_never_splits_a_directory_normal_or_seeded(seed):
    policy = L.load_policy()
    approved = sorted(policy["approved"])
    order = stack_suite.parallel_order(approved, {f: policy["approved"][f].get("seconds") for f in approved}, seed)
    assert sorted(order) == approved
    _never_split(order)
    if seed is None:
        assert order[0] == max(approved, key=lambda f: (policy["approved"][f].get("seconds") or 0.0))


# ------------------------------------------------------------------ outcomes
@pytest.mark.parametrize("longrepr, want", [
    (("/x/test_a.py", 3, "Skipped: no corpus"), "Skipped: no corpus"),
    (["/x/test_a.py", 3, "Skipped: no corpus"], "Skipped: no corpus"),
    ("('/x/test_a.py', 3, 'Skipped: no corpus')", "Skipped: no corpus"),
    ("plain text", "plain text"),
    (None, None),
])
def test_skip_reasons_normalise_alike_across_lanes(longrepr, want):
    assert L.skip_reason(longrepr) == want


def test_compare_reports_selected_node_outcome_and_verdict_differences():
    def doc(outcome, verdict, extra=(), selected=("t.py::a",)):
        reports = [dict(nodeid="t.py::a", phase="call", outcome=outcome, kind=outcome, skip_reason=None), *extra]
        return dict(reports=reports, verdict=verdict, selected=list(selected),
                    collection_skips=[["t.py", ("t.py", 1, "Skipped: x")]])
    assert L.compare(doc("passed", "PASS"), doc("passed", "PASS")) == []
    diffs = L.compare(doc("passed", "PASS"), doc("failed", "FAIL", [dict(nodeid="u.py::b", phase="call", outcome="passed")],
                                                 selected=("t.py::a", "u.py::b")))
    assert "selected only in B: u.py::b" in diffs and any(d.startswith("only in B: u.py::b") for d in diffs)
    assert any(d.startswith("t.py::a:") for d in diffs) and any(d.startswith("verdict:") for d in diffs)
    assert L.differing_node_files(doc("passed", "PASS"), doc("failed", "FAIL", selected=("t.py::a", "v.py::c"))) == \
        ["t.py", "v.py"]


# ------------------------------------------------------------------ Docker continuity (Design 9)
def test_outage_windows_and_attribution():
    probes = [dict(where="start", t=1, ok=True), dict(where="before bench/tests/test_d.py", t=2, ok=True),
              dict(where="after bench/tests/test_d.py", t=3, ok=False), dict(where="before bench/tests/test_e.py", t=4, ok=False),
              dict(where="after bench/tests/test_e.py", t=5, ok=True), dict(where="before bench/tests/test_f.py", t=6, ok=True),
              dict(where="after bench/tests/test_f.py", t=7, ok=True), dict(where="end", t=8, ok=True)]
    assert stack_suite.outage_windows(probes) == [dict(start=3, end=5, failed_probes=["after bench/tests/test_d.py",
                                                                                      "before bench/tests/test_e.py"])]
    docker = {"bench/tests/test_d.py", "bench/tests/test_e.py", "bench/tests/test_f.py"}
    got = stack_suite.attribute(["bench/tests/test_d.py::x", "bench/tests/test_e.py::w", "bench/tests/test_f.py::y",
                                 "bench/tests/test_g.py::z"], probes, docker)
    assert [g["attribution"] for g in got] == ["unknown"] * 3
    assert stack_suite.outage_windows([dict(where="end", t=1, ok=False)])[0]["end"] is None


def test_a_failure_is_an_outage_only_when_both_bracketing_probes_saw_the_daemon_down():
    probes = [dict(where="before bench/tests/test_d.py", t=1, ok=True), dict(where="after bench/tests/test_d.py", t=2, ok=False),
              dict(where="before bench/tests/test_e.py", t=3, ok=False), dict(where="after bench/tests/test_e.py", t=4, ok=False)]
    got = stack_suite.attribute(["bench/tests/test_d.py::x", "bench/tests/test_e.py::y"], probes,
                                {"bench/tests/test_d.py", "bench/tests/test_e.py"})
    assert [g["attribution"] for g in got] == ["unknown", "outage"]


def test_worker_budget_is_the_configured_count_unless_explicitly_set():
    policy = dict(workers=16, max_workers=32)
    assert stack_suite.worker_budget(None, policy) == 16
    assert stack_suite.worker_budget("24", policy) == 24     # AC3's oversubscribed run (~1.5 x N), validation only
    for bad in ("0", "-1", "x", "33"):
        with pytest.raises(stack_suite.SuiteError):
            stack_suite.worker_budget(bad, policy)


# ------------------------------------------------------------------ damaged manifests (fix round 4)
def _manifest(**changes):
    doc = dict(rootdir="/r", config_file="None", selected=["t.py::a"], collection_skips=[["t.py", "Skipped: x"]],
               collection_errors=[], exitstatus=0, workers=["gw0"], worker_errors=[], docker_probes=[],
               reports=[dict(nodeid="t.py::a", phase="call", outcome="passed", kind="passed", xfail=None, skip_reason=None,
                             worker="gw0")])
    doc.update(changes)
    return doc


@pytest.mark.parametrize("changes", [
    dict(workers=[{"id": "gw0"}]), dict(worker_errors=[["gw1"]]), dict(selected=[["t.py::a"]]),
    dict(collection_skips=[["t.py"]]), dict(collection_skips=[[["t.py"], "x"]]), dict(collection_errors=[["t.py", 3]]),
    dict(reports=[dict(nodeid="t.py::a", phase="call", outcome="passed", kind=["x"])]),
    dict(reports=[dict(nodeid="t.py::a", phase="call", outcome="passed", worker={"gw": 0})]), dict(reports=["x"]),
    dict(docker_probes=[dict(where="start", ok="yes", t=1)]), dict(exitstatus=True),
], ids=["workers", "worker-errors", "selected", "skip-short", "skip-node", "error-text", "kind", "worker", "report",
        "probe", "exit-bool"])
def test_a_damaged_nested_manifest_entry_is_a_finding_never_an_exception(tmp_path, changes):
    path = tmp_path / "parallel.gw0.json"
    path.write_text(json.dumps(_manifest(**changes)))
    problems = []
    assert stack_suite._read_manifest(path, (0, 1), None, problems) is None
    assert len(problems) == 1 and "manifest damaged" in problems[0], problems
    assert stack_suite.manifest_damage(_manifest()) is None


# ------------------------------------------------------------------ local_gate wiring (Designs 5, 7, 8)
def test_the_stack_digest_covers_the_runner_files_and_the_fork_digests_do_not():
    gate = Path(local_gate.__file__)
    for repo in ("mlx-vlm", "mlx-serve"):
        assert local_gate._gate_source(repo) == gate.read_bytes()
    stack = local_gate._gate_source("stack")
    for name in local_gate.STACK_RUNNER_FILES:
        assert gate.with_name(name).read_bytes() in stack, name
    assert set(local_gate.STACK_RUNNER_FILES) == set(stack_suite.RUNNER_FILES)
    assert not gate.with_name("stack_fences.py").exists()


def test_the_stack_step_sets_workers_token_and_docker_explicitly(tmp_path, monkeypatch):
    monkeypatch.setenv(stack_suite.WORKERS_ENV, "31")   # never inherited
    step = [s for s in local_gate.steps_for("stack", tmp_path / "run", parity=None) if s.name == "pytest"][0]
    assert step.env[stack_suite.WORKERS_ENV] == str(L.configured_workers()) == "16"
    assert step.env[stack_suite.RUN_TOKEN_ENV] == local_gate.run_token(tmp_path / "run")
    assert local_gate.run_token(tmp_path / "run") != local_gate.run_token(tmp_path / "other")
    assert step.env[stack_suite.DOCKER_ENV] == "required"
    assert local_gate.STACK_QUARANTINE_ENV == stack_suite.QUARANTINE_ENV


def _report(nodeid, phase, outcome, lane="serial", worker=None):
    return dict(nodeid=nodeid, phase=phase, outcome=outcome, kind=outcome, xfail=None, skip_reason=None, lane=lane,
                worker=worker)


MODULES = {"bench/tests/test_s.py": dict(lane="serial", reason="unclassified"),
           "bench/tests/test_p.py": dict(lane="parallel", reason="toy")}


def _lanes(*, serial_rc=0, worker_status=0, parallel_rc=0, fail=None, drop=None, parallel=True, outages=()):
    """A lane manifest: one node per lane, each setup / call / teardown; `fail` = the node whose call failed. A widened one
    ran 2 workers (the parallel node on gw0, gw1 idle)."""
    nodes = {"bench/tests/test_s.py::test_s": ("serial", None)}
    if parallel:
        nodes["bench/tests/test_p.py::test_p"] = ("parallel", "gw0")
    reports = []
    for nodeid, (lane, worker) in nodes.items():
        for phase in ("setup", "call", "teardown"):
            if nodeid != drop:
                reports.append(_report(nodeid, phase, "failed" if (nodeid == fail and phase == "call") else "passed",
                                       lane, worker))
    exits = dict(serial=dict(rc=serial_rc))
    modules = dict(MODULES) if parallel else {"bench/tests/test_s.py": MODULES["bench/tests/test_s.py"]}
    if parallel:
        exits["parallel"] = dict(rc=parallel_rc, workers=dict(gw0=worker_status, gw1=5))
    return dict(selected=list(nodes), collection_skips=[], reports=reports, lane_exits=exits, modules=modules,
                mode="parallel" if parallel else "serial", workers=2 if parallel else 1, order_seed=None,
                docker=dict(required=True, outages=list(outages)))


GREEN = json.dumps(_lanes()).encode()


def _clone(tmp_path, receipt=None, lanes=GREEN):
    scratch = tmp_path / "run"
    bench = scratch / "benchmark" / "bench"
    bench.mkdir(parents=True)
    for name in local_gate.STACK_RUNNER_FILES:
        (bench / name).write_text(f"# {name}\n")
    files = {n: hashlib.sha256((bench / n).read_bytes()).hexdigest() for n in local_gate.STACK_RUNNER_FILES}
    runner = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    suite = scratch / local_gate.STACK_SUITE_DIR
    suite.mkdir()
    if lanes is not None:
        (suite / local_gate.STACK_SUITE_LANES).write_bytes(lanes)
    if receipt is not None:
        try:
            parsed = json.loads(lanes) if lanes is not None else {}
        except ValueError:
            parsed = {}
        serial = isinstance(parsed, dict) and parsed.get("mode") == "serial"
        rows = parsed.get("modules", MODULES) if isinstance(parsed, dict) else MODULES
        doc = dict(runner=dict(sha256=runner), verdict="PASS", mode="serial" if serial else "parallel",
                   classification_sha256=L.classification_sha256(rows), worker_budget=1 if serial else 2,
                   xdist_workers=0 if serial else 2, worker_setup=None if serial else dict(workdir="private"),
                   lanes=dict(parallel={}, serial={}),
                   evidence={local_gate.STACK_SUITE_LANES: hashlib.sha256(lanes if lanes is not None else b"").hexdigest()})
        doc.update(receipt)
        (suite / local_gate.STACK_SUITE_RECEIPT).write_text(json.dumps(doc))
    return scratch


def test_suite_facts_accept_a_widened_pass_with_its_evidence(tmp_path):
    record, problems, keep = local_gate._stack_suite_facts(_clone(tmp_path, receipt={}), 0)
    assert problems == [] and record["verdict"] == "PASS" and record["derived_verdict"] == "PASS"
    assert [p.name for p in keep] == [local_gate.STACK_SUITE_RECEIPT, local_gate.STACK_SUITE_LANES]


@pytest.mark.parametrize("receipt, lanes, rc, problem", [
    (None, GREEN, 0, "no readable"),
    (dict(runner=dict(sha256="0" * 64)), GREEN, 0, "runner hash"),
    ({}, GREEN, 1, "exit status"),
    (dict(verdict="FAIL"), GREEN, 0, "re-derived"),
    ({}, None, 0, "lane manifest"),
    ({}, b"[]", 0, "lane manifest"),
    (dict(worker_setup=None), GREEN, 0, "without worker_setup"),
    (dict(classification_sha256=None), GREEN, 0, "without classification_sha256"),
], ids=["no-receipt", "runner", "exit", "verdict", "no-lanes", "lanes-list", "worker-setup", "classification"])
def test_suite_facts_refuse_inconsistent_evidence(tmp_path, receipt, lanes, rc, problem):
    _, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path, receipt=receipt, lanes=lanes), rc)
    assert any(problem in p for p in problems), problems


@pytest.mark.parametrize("lanes, problem", [
    (_lanes(serial_rc=1), "serial lane exited 1 with no failed report"),
    (_lanes(parallel_rc=1), "parallel lane exited 1 with no failed report"),
    (_lanes(worker_status=1), "worker gw0 exited 1 with no failed report"),
    (_lanes(serial_rc=2), "serial lane exited 2"),
    (_lanes(serial_rc=0, fail="bench/tests/test_s.py::test_s"), "serial lane exited 0 with a failed report"),
    (_lanes(drop="bench/tests/test_p.py::test_p"), "not executed"),
    (dict(_lanes(), lane_exits=dict(serial=dict(rc=0))), "no exit status"),
    (dict(_lanes(), reports=[*_lanes()["reports"], ["not", "a", "report"]]), "damaged"),
    (dict(_lanes(), reports=[dict(r, nodeid=[r["nodeid"]]) for r in _lanes()["reports"]]), "damaged"),
    (dict(_lanes(), selected=[{"n": 1}]), "damaged"),
], ids=["serial-exit-1", "parallel-exit-1", "worker-exit-1", "serial-exit-2", "exit-0-failed", "missing-node", "no-exits",
        "report-list", "nodeid-list", "selected-dict"])
def test_the_gate_re_derives_the_verdict_from_node_outcomes_and_lane_exits(tmp_path, lanes, problem):
    """The suite says PASS and exits 0; the gate's own reading of the per-node outcomes and exit codes says otherwise (a
    damaged entry included: INCOMPLETE, never an exception)."""
    data = json.dumps(lanes).encode()
    record, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path, receipt={}, lanes=data), 0)
    assert record["derived_verdict"] == "INCOMPLETE"
    assert any(problem in p for p in problems), problems
    assert any("re-derived" in p for p in problems), problems


def test_the_verdict_derivation_builds_the_selected_set_once(monkeypatch):
    """Fix round 4, failing case on the candidate: `set(selected)` was rebuilt for every executed node (quadratic: a 22 000
    node suite rebuilt a 22 000-element set 22 000 times). The number of sets built is independent of the node count."""
    def lanes(n):
        nodes = [f"bench/tests/test_s.py::t{i}" for i in range(n)]
        reports = [_report(x, ph, "passed") for x in nodes for ph in ("setup", "call", "teardown")]
        return dict(selected=nodes, reports=reports, lane_exits=dict(serial=dict(rc=0)), docker=dict(outages=[]))

    built = []

    def counting_set(*args):
        built.append(len(args[0]) if args and hasattr(args[0], "__len__") else None)
        return builtins.set(*args)

    monkeypatch.setattr(local_gate, "set", counting_set, raising=False)
    counts = {}
    for n in (10, 400):
        built.clear()
        assert local_gate.derive_stack_verdict(lanes(n)) == ("PASS", [])
        counts[n] = len(built)
    assert counts[10] == counts[400] < 10, counts


def test_a_complete_red_run_re_derives_as_fail(tmp_path):
    data = json.dumps(_lanes(serial_rc=1, fail="bench/tests/test_s.py::test_s")).encode()
    record, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path, receipt=dict(verdict="FAIL"), lanes=data), 1)
    assert problems == [] and record["derived_verdict"] == "FAIL"
    _, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path / "b", receipt=dict(verdict="PASS"), lanes=data), 0)
    assert any("re-derived" in p for p in problems) and any("exit status" in p for p in problems), problems


def test_a_pre_c432_clone_needs_no_suite_receipt(tmp_path):
    (tmp_path / "run" / "benchmark" / "bench").mkdir(parents=True)
    assert local_gate._stack_suite_facts(tmp_path / "run", 0) == (None, [], [])


def test_a_serial_mode_pass_needs_no_widened_evidence_but_is_still_re_derived(tmp_path):
    serial = json.dumps(_lanes(parallel=False)).encode()
    scratch = _clone(tmp_path, receipt=dict(mode="serial", worker_setup=None), lanes=serial)
    record, problems, keep = local_gate._stack_suite_facts(scratch, 0, expected_workers=1)
    assert problems == [] and record["derived_verdict"] == "PASS"
    scratch = _clone(tmp_path / "b", receipt=dict(mode="serial", worker_setup=None), lanes=None)
    _, problems, _ = local_gate._stack_suite_facts(scratch, 0)
    assert any("lane manifest" in p for p in problems), problems


@pytest.mark.parametrize("receipt, lanes, expected, problem", [
    (dict(xdist_workers=12, worker_budget=12), GREEN, None, "observed workers"),
    (dict(xdist_workers=1), GREEN, None, "observed workers"),
    ({}, json.dumps(dict(_lanes(), lane_exits=dict(serial=dict(rc=0), parallel=dict(rc=0, workers=dict(gw0=0))))).encode(),
     None, "observed workers"),
    (dict(classification_sha256="c" * 64), GREEN, None, "classification hash"),
    ({}, json.dumps(dict(_lanes(), modules=dict(MODULES, **{"bench/tests/test_p.py": dict(lane="serial", reason="x")}))).encode(),
     None, "its module row says"),
    ({}, GREEN, 16, "not the 16 the gate set"),
    (dict(order_seed=7), GREEN, None, "validation run"),
    ({}, json.dumps(dict(_lanes(), mode="serial")).encode(), None, "disagrees with the receipt"),
], ids=["claims-12", "claims-1", "one-exit-record", "class-hash", "rows-changed", "budget", "order-seed", "mode"])
def test_receipt_claims_are_cross_checked_against_the_lane_manifest_and_the_gates_count(tmp_path, receipt, lanes, expected,
                                                                                       problem):
    _, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path, receipt=receipt, lanes=lanes), 0, expected_workers=expected)
    assert any(problem in p for p in problems), problems


def test_a_docker_required_green_run_with_an_outage_is_never_a_pass(tmp_path):
    data = json.dumps(_lanes(outages=[dict(start=1, end=2, failed_probes=["after bench/tests/test_d.py"])])).encode()
    record, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path, receipt={}, lanes=data), 0)
    assert record["derived_verdict"] == "INCOMPLETE" and any("Docker outage" in p for p in problems), problems
    red = json.dumps(_lanes(serial_rc=1, fail="bench/tests/test_s.py::test_s", outages=[dict(start=1, end=2)])).encode()
    record, problems, _ = local_gate._stack_suite_facts(_clone(tmp_path / "b", receipt=dict(verdict="FAIL"), lanes=red), 1)
    assert record["derived_verdict"] == "FAIL" and problems == []
