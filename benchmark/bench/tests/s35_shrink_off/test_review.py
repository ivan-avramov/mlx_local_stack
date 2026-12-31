"""Change review, round 1 (Sol P1 P5 P6 P7 P8 P9; the capacity items live in test_capacity.py, P2 in test_verdict.py).

Each test names its finding and states the reproducible failing case. They are written against candidate 1, where each FAILS; none
of them touches an existing assertion. Controls (marked [control]) pass on candidate 1 by design: they keep a fix from over-refusing.
"""
import re
from pathlib import Path

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S


def _refused(tr, cp):
    assert cp.returncode == 10, f"expected rc 10 (refused before any router), got {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    assert not S.router_started(tr), "a router was started although the runner must refuse"


def _proceeds(tr, cp):
    assert cp.returncode != 10, f"refused although nothing is wrong:\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    assert S.router_started(tr), "accepted but the runner never reached a router"


# ------------------------------------------------------------------------------------------------------- Sol P1
def test_sol_p1_an_old_that_is_not_the_stacks_main_is_refused_before_any_router(make_tree):
    """Sol P1. The stack's `main` moves on by one commit that changes a V serving default (kv_bits); OLD stays on the earlier commit
    and NEW is its single-parent child with the same fork pins. The pair is internally a perfect one-field arm, but OLD is not main:
    rc 10, no router. (Candidate 1 proves only 'NEW is OLD's child', so it goes on to start a router.)"""
    tr = make_tree(instrument="real")
    p = tr.R / "main_models.yaml"
    p.write_text(S.edit_v(p.read_text(), "kv_bits", "8"))
    S.git(["add", "main_models.yaml"], tr.R)
    S.git(["commit", "-q", "-m", "main moves on: V serving default changed"], tr.R)
    assert S.git(["rev-parse", "main"], tr.R) != tr.old_sha, "the fixture did not move main"
    _refused(tr, S.run_runner(tr))


def test_sol_p1_control_old_equal_to_main_proceeds(make_tree):
    """[control] OLD = main (the healthy tree): the same runner goes on to a router."""
    tr = make_tree(instrument="real")
    assert S.git(["rev-parse", "main"], tr.R) == tr.old_sha
    _proceeds(tr, S.run_runner(tr))


# ------------------------------------------------------------------------------------------------------- Sol P5 (run)
@pytest.mark.parametrize("fault", ["delete", "truncate"])
def test_sol_p5_a_worker_log_lost_mid_phase_on_the_off_arm_is_refused_not_no_shrink_lines(healthy, make_world, work, fault):
    """Sol P5. The NEW (shrink OFF) arm's worker log is deleted / emptied during max1 (after post 4). A scan of what is left would
    report 'no shrink lines'; a phase whose log no longer covers it must be refused (rc 2) and recorded as no pass.
    (Candidate 1 records a pass with zero shrink lines.)"""
    w = make_world(healthy.tree, "new", log_fault={4: fault})
    out = work / f"p5-{fault}.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max1")
    assert r.rc == 2 and not out.exists(), f"rc {r.rc}, record written: {out.exists()}\n{r.out[-1200:]}"


# ------------------------------------------------------------------------------------------------------- Sol P6
def test_sol_p6_two_arms_that_resolve_different_env_contents_are_refused(make_tree):
    """Sol P6. OLD resolves the stack's `.env`; NEW has its own untracked `.env` with another serving-relevant setting. Git status
    ignores untracked files, so the proof is green, but the arms would launch with different environments: rc 10, no router.
    (Dummy variable values only.)"""
    tr = make_tree(instrument="real")
    (tr.new / ".env").write_text("HF_TOKEN=x\nMLX_VLM_SESSION_RETAIN_PROMPT_END=off\n")
    _refused(tr, S.run_runner(tr))


def test_sol_p6_control_equal_env_contents_in_both_arms_proceed(make_tree):
    """[control] each arm has its own `.env`, byte-equal: not a difference."""
    tr = make_tree(instrument="real")
    for wt in (tr.old, tr.new):
        (wt / ".env").write_text("HF_TOKEN=x\n")
    _proceeds(tr, S.run_runner(tr))


# ------------------------------------------------------------------------------------------------------- Sol P7
REAL_COMPLETED = re.compile(r"Request completed: endpoint=\S+ model=\S+ stream=\w+ backend=cached_session session=\S+ "
                            r"cached_tokens=\d+ prompt_tokens=\d+ generated_tokens=\d+ ")


def test_sol_p7_the_fake_logs_the_real_line_shapes(healthy):
    """Sol P7 (the fake itself). Completion lines are the fork's `Request completed: endpoint=... backend=cached_session session=...
    cached_tokens=... prompt_tokens=...`; no other line carries `session=` (no synthetic start line); every retire group is V's 15
    `TurboQuantKVCache` + 1 `PreallocKVCache` shrink lines. [fixture check: passes on candidate 1 by design]"""
    healthy.require()
    lines = (healthy.worlds["old"].logdir / "worker-max2.log").read_text().splitlines()
    comp = [x for x in lines if "Request completed" in x]
    assert comp and all(REAL_COMPLETED.search(x) for x in comp), comp[:2]
    assert not [x for x in lines if "session=" in x and "Request completed" not in x], "a synthetic line carries session="
    shr = [x for x in lines if "shrink-on-retire" in x]
    assert shr and len(shr) % 16 == 0
    for i in range(0, len(shr), 16):
        grp = shr[i:i + 16]
        assert sum("TurboQuantKVCache" in x for x in grp) == 15 and sum("PreallocKVCache" in x for x in grp) == 1, grp


def test_sol_p7_a_start_line_alone_is_not_the_warm_up_witness(healthy, make_world, work):
    """Sol P7. The worker logged a line with the warm-up's `session=` (a start line) but never a `Request completed` line for it:
    the log does not witness the warm-up (rc 2). (Candidate 1 accepts any line carrying `session=`.)"""
    w = make_world(healthy.tree, "new", start_line35=True, no_completion_at={1})
    out = work / "p7-witness.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max1")
    assert r.rc == 2 and not out.exists(), f"rc {r.rc}, record written: {out.exists()}\n{r.out[-1200:]}"


# ------------------------------------------------------------------------------------------------------- Sol P8
def test_sol_p8_a_private_dir_inside_the_s34_record_is_refused_and_nothing_is_written(healthy, make_world, work, tmp_path):
    """Sol P8. `--private-dir` under .../benchmark/results/m76/carry-over-s34/ (a separate arm, a scratch --out): the S35 profile
    never writes into the S34 record, raw answers included: rc 2, no directory created, no record. (Candidate 1 guards --out only.)"""
    w = make_world(healthy.tree, "new")
    priv = tmp_path / "benchmark" / "results" / "m76" / "carry-over-s34" / "private"
    out = work / "p8.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max1", extra=("--private-dir", priv))
    assert r.rc == 2, f"rc {r.rc}\n{r.out[-1200:]}"
    assert not (tmp_path / "benchmark").exists(), "something was created under the S34 record path"
    assert not list(work.glob("p8.json*")), "a record was written"


# ------------------------------------------------------------------------------------------------------- Sol P9
def test_sol_p9_old_max1_runs_without_the_layer_line_reference(healthy, make_world, work):
    """Sol P9. Only OLD's max2 consumes the per-group line counts: a direct OLD `max1` run without `--layer-lines-from` runs and
    records. (Candidate 1 refuses it.)"""
    w = make_world(healthy.tree, "old")
    out = work / "p9.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max1", layer_lines=False)
    assert r.rc == 0 and out.exists(), f"rc {r.rc}\n{r.out[-1200:]}"


def test_sol_p9_control_old_max2_still_needs_the_reference(healthy, make_world, work):
    """[control] OLD `max2` consumes the counts: without the reference it still refuses (rc 2, nothing recorded)."""
    w = make_world(healthy.tree, "old")
    out = work / "p9c.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max2", layer_lines=False)
    assert r.rc == 2 and not out.exists(), r.out[-1200:]
