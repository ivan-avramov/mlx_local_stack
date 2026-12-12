"""Rulings 3 and 4 (`.gate-material/rulings.md`): the small unclassified modules are audited; a module is splittable only when its
tests are independent. The real policy is checked for non-regression and recorded progress; the splitting mechanism is checked
on a toy tree (policy key: `SPLITTABLE_POLICY_KEY` in `conftest.py`)."""

import json
import warnings
from pathlib import Path

import pytest

from bench import stack_lanes
from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d3.conftest import POLICY, SPLITTABLE_POLICY_KEY, UNCLASSIFIED_BEFORE_AUDIT, toy_policy

TIMES = Path(__file__).resolve().parents[4] / ".gate-material" / "module_times_step0.tsv"


def measured():
    out = {}
    for line in TIMES.read_text().splitlines():
        if line.startswith("#") or line.startswith("seconds"):
            continue
        seconds, _tests, module = line.split("\t")
        out[module.removeprefix("benchmark/")] = float(seconds)
    return out


@pytest.mark.skip(reason="RETIRED (C443): the audit acceptance used `stack_lanes.rehash`, `Index` and `SHARED_GATE_FILES`, all removed")
def test_the_measured_unclassified_modules_were_audited():
    """[new] ruling 3: of the 130 measured modules left unclassified (143.4 s), the audit approved or serial-classed those it could
    justify -- strictly fewer remain, none newly unclassified, and each decision carries a reason."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        index = stack_lanes.Index()
        policy = stack_lanes.load_policy()
        rows = stack_lanes.classify(stack_lanes._test_files(index), policy, index)
    times = measured()
    left = [f for f, r in rows.items() if r["reason"] == "unclassified" and f in times]
    assert len(left) < UNCLASSIFIED_BEFORE_AUDIT, f"{len(left)} measured modules still unclassified"
    assert all(e["reason"].strip() for e in [*policy["approved"].values(), *policy["serial"].values()])
    # Delivery 5: the committed policy is the PRE-acceptance one (the gate's own four files await the designer's single recorded
    # `--accept-shared`). Apply that acceptance in memory (the designer's command) and require nothing else to be left stale.
    import copy
    stale_now = {f for f, r in rows.items() if r.get("stale")}
    accept = [f"{f}@{stack_lanes.git_blob((index.bench / f).read_bytes())}" for f in stack_lanes.SHARED_GATE_FILES
              if (index.bench / f).is_file() and f != "bench/" + stack_lanes.POLICY_NAME]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _policy, report = stack_lanes.rehash(copy.deepcopy(policy), index, accept_shared=accept)
    assert not report["stale"], f"the audit left approvals stale beyond the pending acceptance: {sorted(report['stale'])[:5]}"
    assert all(row["status"] in ("accepted", "clear") and row["shared"] or row["status"] == "clear"
               for row in report["changed"].values()), "a changed closure file needs review beyond the gate's own files"
    assert stale_now == set(report["refreshed"]) | set(report["stale"]), "stale approvals must all be refreshed by the acceptance"


@pytest.mark.skipif(not TIMES.is_file(), reason="Step 0 module times not present in this copy")
def test_no_module_is_both_unmeasured_and_approved_without_a_time():
    """[invariant] the schedule binds on measured seconds: an approval without `seconds` is scheduled last, never mis-ordered;
    the policy records seconds for the audited approvals it can."""
    policy = stack_lanes.load_policy()
    times = measured()
    missing = [f for f in policy["approved"] if policy["approved"][f].get("seconds") is None and f in times]
    assert not missing, missing[:5]


# --------------------------------------------------------------------------- splittable (Design 1)
INDEPENDENT = "import time\n\n" + "".join(f"def test_{i}():\n    time.sleep(0.4)\n\n" for i in range(8))
COUPLED = "STATE = []\n\n" + "".join(f"def test_{i}():\n    STATE.append({i})\n    assert STATE[-1] == {i}\n\n" for i in range(4))


@pytest.fixture(scope="module")
def split_run(tmp_path_factory):
    scheduler = toy.scheduler_path(tmp_path_factory)
    daemon = toy.FakeDocker()
    root = tmp_path_factory.mktemp("c432-split")
    bench = toy.make_tree(root, {"sp/test_whole.py": INDEPENDENT, "sp/test_split.py": INDEPENDENT.replace("0.4", "0.41"),
                                 "sp/test_coupled.py": COUPLED, "sp/__init__.py": ""})
    toy_policy(bench)
    toy.approve(bench, "sp/test_whole.py", "sp/test_split.py", "sp/test_coupled.py")
    # delivery 4: the candidate marks a module splittable in its approval: `split: {chunks, basis}`
    path = bench / POLICY
    doc = json.loads(path.read_text())
    doc["approved"]["bench/tests/sp/test_split.py"]["split"] = dict(chunks=4, basis="toy: eight independent 0.41 s tests")
    path.write_text(json.dumps(doc))
    control = toy.run_gate(bench, None, scheduler=scheduler, daemon=daemon, control=True)
    toy.reset_observations(root)
    res = toy.run_gate(bench, 4, scheduler=scheduler, daemon=daemon)
    yield dict(control=control, res=res, rows=toy.items(root))
    daemon.close()


def workers_of(rows, module):
    return {r["wid"] for r in rows if toy.file_of(r["node"]).endswith(module)}


def test_an_unmarked_module_is_never_split(split_run):
    """[invariant] Design 1: a module is not split unless explicitly marked."""
    assert split_run["res"].rc == 0, split_run["res"].out[-800:]
    assert len(workers_of(split_run["rows"], "test_whole.py")) == 1
    assert len(workers_of(split_run["rows"], "test_coupled.py")) == 1


def test_a_module_marked_splittable_spreads_its_tests_over_workers_with_identical_outcomes(split_run):
    """[new] Design 1 / ruling 4: an explicitly marked module runs its independent tests on several workers; outcomes equal
    the serial reference; every test runs once."""
    assert len(workers_of(split_run["rows"], "test_split.py")) >= 2
    assert toy.outcomes(split_run["res"].junit) == toy.outcomes(split_run["control"].junit)
    nodes = [r["node"] for r in split_run["rows"]]
    assert len(nodes) == len(set(nodes))


def test_splitting_cuts_that_modules_wall_time(split_run):
    """[new] Design 1: the split module's span is shorter than the whole one's (8 x 0.4 s on one worker vs several)."""
    def span(module):
        rs = [r for r in split_run["rows"] if toy.file_of(r["node"]).endswith(module)]
        return max(r["t1"] for r in rs) - min(r["t0"] for r in rs)

    assert span("test_split.py") < 0.8 * span("test_whole.py")
