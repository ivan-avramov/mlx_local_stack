"""Spec v0.4.2: provenance of the instrument and its oracles (round 5). Interfaces: support.py."""
import json

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.full_world(tmp_path_factory.mktemp("v042"))


def cmp(world, recs, out):
    rc = S.compare(world, recs, out)
    return rc, json.loads(out.read_text())


def _world_with(tmp_path, patch=None, sens=None):
    """A relabelled-certifying world whose fixtures file is patched (dict -> dict) BEFORE any run, so records bind to it."""
    w = S.build_world(tmp_path)
    w["arms_dir"] = tmp_path / "workdir" / "arms"
    assert S.make_arms(w, w["arms_dir"]) == 0
    w["proof"] = tmp_path / "proof.json"
    assert S.prove_arms(w, w["arms_dir"], w["proof"]) == 0
    w["fixtures"] = tmp_path / "fixtures.json"
    extra = ("--sensitivity-model", sens) if sens else ()
    assert S.freeze(w, w["fixtures"], *extra, relabel=True) == 0
    if patch:
        d = json.loads(w["fixtures"].read_text())
        patch(d)
        w["fixtures"].write_text(json.dumps(d))
    w["doc"] = S.load(w["fixtures"])
    return w


def test_sol3_a_dirty_instrument_freeze_carries_nothing_over(tmp_path):
    def dirty(d):
        d["instrument"].update(dirty=True, dirty_files=3)
    w = _world_with(tmp_path, dirty)
    rc, v = cmp(w, S.run_both(w, tmp_path), tmp_path / "v.json")
    assert rc == 0 and v["overall"] == "IDENTICAL"                           # the observation is unaffected
    assert not any(m["carry_over"]["decision"] for m in v["models"].values())
    assert any("uncommitted" in r for m in v["models"].values() for r in m["carry_over"]["reasons"])


def test_sol3_a_freeze_without_a_recorded_instrument_commit_carries_nothing_over(tmp_path):
    def nocommit(d):
        d["instrument"]["commit"] = None
    w = _world_with(tmp_path, nocommit)
    rc, v = cmp(w, S.run_both(w, tmp_path), tmp_path / "v.json")
    assert not any(m["carry_over"]["decision"] for m in v["models"].values())


def test_sol3_compare_does_not_trust_a_stored_certifying_flag(tmp_path):
    def forge(d):
        d["instrument"].update(dirty=True, dirty_files=1)
        d["non_certifying"], d["non_certifying_reasons"] = False, []
    w = _world_with(tmp_path, forge)
    rc, v = cmp(w, S.run_both(w, tmp_path), tmp_path / "v.json")
    assert not any(m["carry_over"]["decision"] for m in v["models"].values())


def test_sol4_another_sensitivity_model_is_diagnostic_only(tmp_path):
    w = _world_with(tmp_path, sens=S.TEXT_A)
    assert json.loads(w["fixtures"].read_text())["sensitivity_model"] == S.TEXT_A
    rc, v = cmp(w, S.run_both(w, tmp_path), tmp_path / "v.json")
    assert not any(m["carry_over"]["decision"] for m in v["models"].values())
    assert any(R.V_MODEL in r for m in v["models"].values() for r in m["carry_over"]["reasons"])


def test_baseline_with_a_clean_instrument_and_v_control_carries_over(world, tmp_path):
    rc, v = cmp(world, S.run_both(world, tmp_path), tmp_path / "v.json")
    assert rc == 0 and all(m["carry_over"]["decision"] for m in v["models"].values())


@pytest.mark.parametrize("args,covered", [('{"city": "Paris"}', True), ('{}', False), ('{"town": "Paris"}', False),
                                          ('["Paris"]', False), ('not json', False)])
def test_sol6_the_tool_axis_needs_every_required_parameter(world, tmp_path, args, covered):
    k = S.Knobs(tool_args=args)
    recs = S.run_both(world, tmp_path, k_today=k, k_r1=S.Knobs(tool_args=args))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    axes = v["models"][S.TEXT_A]["carry_over"]["axes"]
    assert ("tool" in axes) == covered, (args, axes)


def test_sol6_a_call_that_is_valid_on_today_but_loses_a_parameter_on_r1_is_a_difference(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(tool_args="{}"))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 3 and v["models"][S.TEXT_A]["verdict"] == "DIFFERENT"


def test_sol2_a_health_runtime_report_difference_is_a_configuration_difference(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(health_mode="m72_exact"))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    m = v["models"][S.TEXT_A]
    assert rc == 3 and "configuration" in m["reasons"] and m["carry_over"]["decision"] is False
    assert any("tq4_attention.mode" in d for d in m["configuration_differences"])


def test_sol2_volatile_health_counters_are_not_configuration(world, tmp_path):
    rc, v = cmp(world, S.run_both(world, tmp_path), tmp_path / "v.json")      # route_counts differ between the arms
    assert rc == 0 and not v["models"][S.TEXT_A].get("configuration_differences")


def test_sol8_a_quoted_cache_hit_is_not_a_pass(world, tmp_path):
    """The quoted row of the first model is the 18th request (index 17) of process 1."""
    n = len(S.fixtures_of(world["doc"], S.TEXT_A))
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(cached_at=n - 1))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    m = v["models"][S.TEXT_A]
    assert m["quoted"]["status"] == "UNCLEAN" and m["carry_over"]["decision"] is False
