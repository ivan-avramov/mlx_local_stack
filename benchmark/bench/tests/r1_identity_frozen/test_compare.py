"""`compare` verdicts (spec §Verdicts), driven through real `run` records of the fakes (round 2: candidate's interfaces).

Tests named `test_defect_*` assert the SPECIFICATION where the candidate (round 1) deviates; they are expected to fail until fixed.
"""
import json

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.full_world(tmp_path_factory.mktemp("cmp"))


def _cmp(world, tmp_path, k_today=None, k_r1=None, models=None):
    recs = S.run_both(world, tmp_path, k_today, k_r1, models)
    out = tmp_path / "verdict.json"
    rc = S.compare(world, recs, out)
    return rc, (json.loads(out.read_text()) if out.exists() else None), recs


def test_identical_when_every_fixture_matches_and_repeats_are_stable(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path)
    assert rc == 0 and v["overall"] == "IDENTICAL"
    assert set(S.model_verdicts(v).values()) == {"IDENTICAL"} and set(v["models"]) == set(S.ALL_MODELS)


def test_different_on_a_stable_cross_arm_difference_lists_fixture_bench_and_offset(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_r1=S.Knobs(flip={(S.TEXT_A, "humanevalplus-2")}, flip_offset=7))
    assert rc == 3 and v["overall"] == "DIFFERENT"
    mv = S.model_verdicts(v)
    assert mv[S.TEXT_A] == "DIFFERENT" and all(x == "IDENTICAL" for m, x in mv.items() if m != S.TEXT_A)
    (d,) = v["models"][S.TEXT_A]["differing"]
    assert d["fixture"] == "humanevalplus-2" and d["bench"] == "humanevalplus"
    assert d["first_differing_offset"]["reasoning"] == 7
    assert "humanevalplus" in v["models"][S.TEXT_A]["recertify_axes"]


def test_different_on_any_prompt_token_difference(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_r1=S.Knobs(prompt_shift={(S.SMALL_C, "cjudge-1"): 1}))
    assert rc == 3 and S.model_verdicts(v)[S.SMALL_C] == "DIFFERENT"
    assert v["models"][S.SMALL_C]["input_changes"] == ["cjudge-1"]


def test_different_on_a_prompt_token_difference_even_when_a_repeat_is_unstable(world, tmp_path):
    k = S.Knobs(prompt_shift={(S.SMALL_C, "cjudge-1"): 1}, unstable={(S.SMALL_C, "math500-1")})
    rc, v, _ = _cmp(world, tmp_path, k_r1=k)
    assert S.model_verdicts(v)[S.SMALL_C] == "DIFFERENT"


def test_inconclusive_on_an_unstable_repeat_never_a_pass(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_r1=S.Knobs(unstable={(S.TEXT_A, "math500-1")}))
    assert rc == 4 and S.model_verdicts(v)[S.TEXT_A] == "INCONCLUSIVE" and v["overall"] == "INCONCLUSIVE"


def test_unstable_repeat_with_a_difference_on_the_same_fixture_is_inconclusive(world, tmp_path):
    k = S.Knobs(unstable={(S.TEXT_A, "math500-1")}, flip={(S.TEXT_A, "math500-1")})
    rc, v, _ = _cmp(world, tmp_path, k_r1=k)
    assert S.model_verdicts(v)[S.TEXT_A] == "INCONCLUSIVE" and rc == 4


def test_inconclusive_when_cached_tokens_positive(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_r1=S.Knobs(cached_at=2))
    assert rc == 4 and S.model_verdicts(v)[S.TEXT_A] == "INCONCLUSIVE"


def test_invalid_when_the_sensitivity_fixture_does_not_differ(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_today=S.Knobs(ignore_seed=True), k_r1=S.Knobs(ignore_seed=True))
    assert rc == 5 and v["overall"] == "INVALID"


def test_difference_in_the_other_arm_only_is_still_seen_when_flipped_on_today(world, tmp_path):
    rc, v, _ = _cmp(world, tmp_path, k_today=S.Knobs(flip={(S.TASK, "mbppplus-2")}))
    assert rc == 3 and S.model_verdicts(v)[S.TASK] == "DIFFERENT"      # the task model is compared like the others


def test_missing_task_record_is_incomplete_never_identical(world, tmp_path):
    recs = S.run_both(world, tmp_path)
    rc = S.compare(world, {"today": recs["today"][:1], "r1": recs["r1"][:1]}, tmp_path / "v.json")
    assert rc == 6 and json.loads((tmp_path / "v.json").read_text())["overall"] == "INCOMPLETE"


def test_compare_refuses_records_made_on_other_fixtures(world, tmp_path):
    recs = S.run_both(world, tmp_path)
    other = tmp_path / "other_fixtures.json"
    d = json.loads(world["fixtures"].read_text())
    d["created"] = "1999-01-01T00:00:00Z"
    other.write_text(json.dumps(d))
    w2 = dict(world, fixtures=other)
    assert S.compare(w2, recs, tmp_path / "v.json") == 2


def test_compare_refuses_a_tampered_raw_sidecar(world, tmp_path):
    recs = S.run_both(world, tmp_path)
    side = recs["r1"][0].with_name(recs["r1"][0].name + ".raw.json")
    side.write_text(side.read_text().replace("reasoning ", "reasonXng ", 1))
    assert S.compare(world, recs, tmp_path / "v.json") == 2


def test_compare_refuses_an_aborted_record(world, tmp_path):
    recs = S.run_both(world, tmp_path)
    rec = json.loads(recs["r1"][0].read_text())
    rec["status"] = "aborted"
    recs["r1"][0].write_text(json.dumps(rec))
    assert S.compare(world, recs, tmp_path / "v.json") == 2


def test_compare_never_overwrites(world, tmp_path):
    recs = S.run_both(world, tmp_path)
    assert S.compare(world, recs, tmp_path / "v.json") == 0
    assert S.compare(world, recs, tmp_path / "v.json") == 2


def test_record_carries_power_state_never_a_refusal(world, tmp_path):
    out = tmp_path / "r.json"
    assert S.run_arm(world, "today", out)[0] == 0
    p = json.loads(out.read_text())["power_start"]
    assert p["ac_140w"] is True and p["battery_ok"] is True


# ------------------------------------------------------------------------------------------------- defects (spec-literal)
def test_defect_a_stable_difference_is_not_masked_by_another_fixtures_unstable_repeat(world, tmp_path):
    """Spec: DIFFERENT = 'a fixture with stable repeats differs across arms'; INCONCLUSIVE = 'a repeat is unstable'. Here
    math500-1 (repeated, stable) differs while math500-2's repeat is unstable: the candidate reports the whole model
    INCONCLUSIVE and withholds the axes to recertify. The spec's DIFFERENT clause is per fixture."""
    k = S.Knobs(flip={(S.TEXT_A, "math500-1")}, unstable={(S.TEXT_A, "math500-2")})
    rc, v, _ = _cmp(world, tmp_path, k_r1=k)
    assert S.model_verdicts(v)[S.TEXT_A] == "DIFFERENT"
    # v0.4 (Sol 9): the process-2 drift of math500-2 is also listed (unattributed); the attributed set is unchanged
    assert [d["fixture"] for d in v["models"][S.TEXT_A]["differing"] if d["attributed"]] == ["math500-1"]
    assert v["models"][S.TEXT_A]["recertify_axes"] == ["math500"]
