"""C432 §Design 1, 2, 3, 5, 6 and AC1 / AC3 / AC4 (stale approval): lanes, approval-bound membership, identical outcomes.

Each test is classed `[new]` (exercises behaviour the specification adds), `[invariant]` (preserves today's behaviour the
specification keeps) or `[repro]` (reproduces a failure the specification fixes).
"""

from pathlib import Path

import pytest

from bench.tests.c432_frozen import toy

APPROVED = {f"lane/test_par_{i}.py": toy.CLEAN + toy.SLOW for i in range(4)}
APPROVED["lane/test_par_modskip.py"] = toy.MODULE_SKIP
SERIAL = {"lane/test_ser_plain.py": toy.CLEAN,
          # a serial module's import side effect: a worker must never import it (Design 4: excluded before worker import)
          "lane/test_ser_import_marker.py": (
              "import os\nfrom pathlib import Path\nif os.environ.get('PYTEST_XDIST_WORKER'):\n"
              "    Path(os.environ['C432_ROOT'], 'imported-by-worker').touch()\n\ndef test_marker():\n    pass\n")}
# Hazardous modules that nobody approved: the source scan only proposes, so they run serially and (with the real environment) pass.
HAZARDS = {f"lane/test_haz_{name}.py": src for name, src in toy.VIOLATIONS.items()}
HELPER = "lane_helper.py"
IMPORTING = {"lane/test_par_helper.py": "from bench.tests.lane_helper import VALUE\n\ndef test_uses_helper():\n    assert VALUE == 1\n",
             "lane/test_par_lib.py": "from bench import toy_lib\n\ndef test_uses_lib():\n    assert toy_lib.VALUE == 1\n"}
ALL = {**APPROVED, **SERIAL, **HAZARDS, **IMPORTING, HELPER: "VALUE = 1\n", "lane/__init__.py": ""}


def build(tmp_path, files=None):
    bench = toy.make_tree(tmp_path, files or ALL)
    toy.approve(bench, *APPROVED, *IMPORTING)
    return bench


@pytest.fixture(scope="module")
def scheduler(tmp_path_factory):
    return toy.scheduler_path(tmp_path_factory)


@pytest.fixture(scope="module")
def daemon():
    d = toy.FakeDocker()
    yield d
    d.close()


@pytest.fixture(scope="module")
def runs(tmp_path_factory, scheduler, daemon):
    """One serial control, then the gate at N=2 and N=3 on the same tree and inputs (AC1 / AC3 shape)."""
    root = tmp_path_factory.mktemp("c432-lanes")
    bench = build(root)
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    control_rows = toy.items(root)
    toy.reset_observations(root)
    out = dict(root=root, bench=bench, control=control, control_rows=control_rows, gate={})
    for n in (2, 3):
        res = toy.run_gate(bench, n, scheduler=scheduler, daemon=daemon, junit_name=f".gate-junit-{n}.xml")
        out["gate"][n] = (res, toy.items(root))
        toy.reset_observations(root)
    return out


@pytest.mark.parametrize("n", [2, 3])
def test_gate_passes_and_publishes_when_the_serial_run_passes(runs, n):
    """[new] AC1: same verdict as the serial run (green), JUnit published."""
    assert runs["control"].rc == 0
    res, _ = runs["gate"][n]
    assert res.rc == 0, res.out[-2000:]
    assert res.junit.is_file()


@pytest.mark.parametrize("n", [2, 3])
def test_node_set_and_per_node_outcomes_equal_the_serial_reference(runs, n):
    """[new] AC1 / AC3: node-id set, setup/call/teardown kinds (skip, xfail, xpass) and normalised skip reasons equal serial."""
    res, _ = runs["gate"][n]
    assert toy.outcomes(res.junit) == toy.outcomes(runs["control"].junit)


@pytest.mark.parametrize("n", [2, 3])
def test_approved_modules_run_on_workers_and_every_other_module_serially(runs, n):
    """[new] Design 2: only explicit approvals reach workers; unclassified / unapproved hazard modules stay serial."""
    _, rows = runs["gate"][n]
    for rel in (*APPROVED, *IMPORTING):
        if "modskip" in rel:
            continue
        assert toy.lane_of(rows, Path(rel).name) == {"parallel"}, rel
    for rel in (*SERIAL, *HAZARDS):
        assert toy.lane_of(rows, Path(rel).name) == {"serial"}, rel
    workers = {r["wid"] for r in rows if r["worker"]}
    assert 1 <= len(workers) <= n


@pytest.mark.parametrize("n", [2, 3])
def test_the_lanes_never_overlap_in_time(runs, n):
    """[new] Design 1: the parallel lane and the serial lane run one after the other."""
    _, rows = runs["gate"][n]
    assert any(r["worker"] for r in rows) and any(not r["worker"] for r in rows)
    assert toy.no_overlap(rows)


@pytest.mark.parametrize("n", [2, 3])
def test_every_selected_item_executes_exactly_once_and_modules_are_not_split(runs, n):
    """[new] Design 1 [SB]: every selected item in exactly one lane; a module never split."""
    _, rows = runs["gate"][n]
    nodes = [r["node"] for r in rows]
    assert sorted(nodes) == sorted(r["node"] for r in runs["control_rows"])
    assert len(nodes) == len(set(nodes))
    owner = {}
    for r in rows:
        assert owner.setdefault(toy.file_of(r["node"]), r["wid"] or "serial") == (r["wid"] or "serial")


@pytest.mark.parametrize("n", [2, 3])
def test_the_serial_lane_keeps_todays_relative_order_and_files_keep_item_order(runs, n):
    """[invariant] Design 1 [SB]: order within a file, and of the serial lane's items, as in the serial run."""
    _, rows = runs["gate"][n]
    control = runs["control_rows"]
    ser_nodes = {r["node"] for r in rows if not r["worker"]}
    assert [r["node"] for r in rows if not r["worker"]] == [r["node"] for r in control if r["node"] in ser_nodes]
    for f in {toy.file_of(r["node"]) for r in rows if r["worker"]}:
        assert [r["node"] for r in rows if toy.file_of(r["node"]) == f] == [r["node"] for r in control if toy.file_of(r["node"]) == f]


def test_serial_modules_are_never_imported_by_a_worker(runs):
    """[new] Design 4: serial modules are excluded before worker import."""
    assert not (runs["root"] / "imported-by-worker").exists()


def test_each_worker_has_its_own_private_workdir_and_serial_keeps_the_real_one(runs):
    """[new] Design 4: a private per-worker STACK_WORKDIR; the serial lane keeps the real one."""
    _, rows = runs["gate"][3]
    real = str(runs["root"] / "work")
    by_worker = {}
    for r in rows:
        if r["worker"]:
            by_worker.setdefault(r["wid"], set()).add(r["wd"])
        else:
            assert r["wd"] == real
    assert by_worker
    for wid, wds in by_worker.items():
        assert len(wds) == 1 and real not in wds and not next(iter(wds)).startswith(real + "/"), wid
    assert len({next(iter(w)) for w in by_worker.values()}) == len(by_worker)


@pytest.mark.parametrize("n", [2, 3])
def test_a_lane_manifest_of_module_lane_worker_and_outcome_is_kept_for_a_pass(runs, n):
    """[new] Design 8 [SB]: a PASS keeps the per-module lane / worker / outcome manifest in its evidence."""
    res, _ = runs["gate"][n]
    found = sorted(res.evidence.glob(toy.LANE_MANIFEST_GLOB)) if res.evidence.is_dir() else []
    assert found, f"no {toy.LANE_MANIFEST_GLOB} in {res.evidence}"
    text = found[0].read_text()
    for rel in (*APPROVED, *SERIAL):
        assert Path(rel).name in text


def test_the_default_is_never_the_callers_environment(tmp_path, monkeypatch, daemon, scheduler):
    """[new] Design 5: the worker count is fixed in configuration; an unset caller environment does not change what runs."""
    bench = build(tmp_path)
    monkeypatch.delenv(toy.WORKERS_ENV, raising=False)
    res = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon)
    rows = toy.items(tmp_path)
    assert res.rc == 0, res.out[-2000:]
    assert any(r["worker"] for r in rows), "workers are chosen by the gate's own configuration, not left to the caller"


def test_worker_counts_above_four_are_accepted(tmp_path, daemon, scheduler):
    """[new] Design 5 / Step 0 (floor computed for N 12-16): the single-digit / four-worker ceiling is gone."""
    bench = build(tmp_path)
    res = toy.run_gate(bench, 8, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-2000:]
    assert 1 <= len({r["wid"] for r in toy.items(tmp_path) if r["worker"]}) <= 8


@pytest.mark.parametrize("override", ["0", "-1", "two", "1.5", ""])
def test_a_malformed_worker_override_still_refuses_before_running_anything(tmp_path, daemon, scheduler, override):
    """[invariant] today's worker_budget refusal of non-positive-integer overrides."""
    bench = toy.make_tree(tmp_path, ALL)
    res = toy.run_gate(bench, override, scheduler=scheduler, daemon=daemon)
    assert res.rc != 0 and not toy.items(tmp_path)


# --------------------------------------------------------------------------- AC4: stale approval, unclassified
def _changed_module(bench):
    toy.edit_module(bench, "lane/test_par_0.py")


def _changed_helper(bench):
    toy.edit_module(bench, HELPER)


def _changed_bench_import(bench):
    toy.edit_module(bench, "bench/toy_lib.py")


_RETIRED_CLOSURE = pytest.mark.skip(reason="RETIRED (C443): transitive closures removed; a helper or bench-module edit now changes the "
                                           "shared fingerprint and sends the whole widened set serial (see c432_frozen_d7)")


@pytest.mark.parametrize("target, change", [("test_par_0.py", _changed_module),
                                            pytest.param("test_par_helper.py", _changed_helper, marks=_RETIRED_CLOSURE),
                                            pytest.param("test_par_lib.py", _changed_bench_import, marks=_RETIRED_CLOSURE)],
                         ids=["module", "test-helper", "bench-module"])
def test_a_stale_approval_runs_serial_and_is_reported(tmp_path, daemon, scheduler, target, change):
    """[new] AC4 / Design 2: a changed module, test helper or in-repo `bench.*` import voids its approval -> serial, reported."""
    bench = build(tmp_path)
    change(bench)
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    rows = toy.items(tmp_path)
    assert res.rc == 0, res.out[-2000:]
    assert toy.lane_of(rows, target) == {"serial"}
    assert toy.lane_of(rows, "test_par_1.py") == {"parallel"}          # untouched approvals stay parallel
    assert toy.STALE_WORD in res.evidence_text and target.lower() in res.evidence_text
    assert toy.no_overlap(rows)


def test_rewriting_identical_bytes_keeps_the_approval(tmp_path, daemon, scheduler):
    """[invariant] the approval binds content, not mtime: rewriting the same bytes keeps the module parallel."""
    bench = build(tmp_path)
    path = bench / "bench/tests/lane/test_par_0.py"
    path.write_bytes(path.read_bytes())
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0
    assert toy.lane_of(toy.items(tmp_path), "test_par_0.py") == {"parallel"}


def test_a_new_unclassified_module_falls_back_to_serial(tmp_path, daemon, scheduler):
    """[new] Design 2: unclassified = serial, never an error."""
    bench = build(tmp_path)
    toy.write_module(bench / "bench/tests", "lane/test_brand_new.py", toy.CLEAN)
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-2000:]
    assert toy.lane_of(toy.items(tmp_path), "test_brand_new.py") == {"serial"}


def test_the_six_cpu_files_need_not_exist_for_the_gate_to_run(tmp_path, daemon, scheduler):
    """[repro] Design 2 seeds approvals from `CPU_FILES`, but unclassified = serial: a tree without them must not refuse
    (today's gate raises on a missing audited file)."""
    bench = build(tmp_path, {"only/test_one.py": toy.CLEAN, "only/__init__.py": ""})
    toy.approve(bench, "only/test_one.py")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-2000:]


def test_a_module_listed_serial_with_a_reason_is_never_parallel(tmp_path, daemon, scheduler):
    """[new] Design 3: a serial class (here Docker) wins; the module runs in the serial lane."""
    bench = build(tmp_path)
    toy.mark_serial(bench, "docker", "lane/test_ser_plain.py")
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    assert res.rc == 0, res.out[-2000:]
    assert toy.lane_of(toy.items(tmp_path), "test_ser_plain.py") == {"serial"}

