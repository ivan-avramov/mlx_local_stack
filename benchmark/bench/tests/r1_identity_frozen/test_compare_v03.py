"""Spec v0.3: verdicts judged per fixture (round 3). Same interfaces as test_compare.py."""
import json

import pytest

from . import support as S


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.full_world(tmp_path_factory.mktemp("v03"))


def _cmp(world, tmp_path, k_r1=None, k_today=None):
    recs = S.run_both(world, tmp_path, k_today, k_r1)
    out = tmp_path / "verdict.json"
    rc = S.compare(world, recs, out)
    return rc, json.loads(out.read_text())


def vd(v, m):
    return v["models"][m]["verdict"]


def test_stable_repeated_difference_is_not_masked_by_another_unstable_repeat(world, tmp_path):      # the round-2 defect
    k = S.Knobs(flip={(S.TEXT_A, "math500-1")}, unstable={(S.TEXT_A, "math500-2")})
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert rc == 3 and vd(v, S.TEXT_A) == "DIFFERENT"
    assert v["models"][S.TEXT_A]["recertify_axes"] == ["math500"] and v["models"][S.TEXT_A]["unstable"]


def test_unrepeated_difference_is_different_when_determinism_is_shown(world, tmp_path):
    rc, v = _cmp(world, tmp_path, k_r1=S.Knobs(flip={(S.TEXT_A, "mbppplus-2")}))          # mbppplus-2 has no repeat
    assert rc == 3 and vd(v, S.TEXT_A) == "DIFFERENT"
    (d,) = v["models"][S.TEXT_A]["differing"]
    assert d["fixture"] == "mbppplus-2" and v["models"][S.TEXT_A]["recertify_axes"] == ["mbppplus"]


def test_unrepeated_difference_is_not_different_while_a_repeat_is_unstable(world, tmp_path):
    k = S.Knobs(flip={(S.TEXT_A, "mbppplus-2")}, unstable={(S.TEXT_A, "math500-3")})
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert rc == 4 and vd(v, S.TEXT_A) == "INCONCLUSIVE"
    dd = v["models"][S.TEXT_A]["differing"]               # v0.4 (Sol 9): the process-2 drift is listed too (unattributed)
    assert "mbppplus-2" in [d["fixture"] for d in dd] and not any(d["attributed"] for d in dd)
    assert v["models"][S.TEXT_A]["unstable"] and v["models"][S.TEXT_A]["recertify_axes"] == []


def test_unstable_repeated_fixture_that_also_differs_is_not_attributed(world, tmp_path):
    k = S.Knobs(flip={(S.TEXT_A, "math500-1")}, unstable={(S.TEXT_A, "math500-1")})
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert vd(v, S.TEXT_A) == "INCONCLUSIVE"


def test_stable_difference_is_different_whatever_a_precondition_elsewhere_shows(world, tmp_path):
    k = S.Knobs(flip={(S.TEXT_A, "humanevalplus-2")}, cached_at=0)             # request 0: math500-1 of the first model
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert rc == 3 and vd(v, S.TEXT_A) == "DIFFERENT"
    assert v["models"][S.TEXT_A]["preconditions"]                               # still listed


def test_prompt_token_difference_wins_over_unstable_and_precondition(world, tmp_path):
    k = S.Knobs(prompt_shift={(S.TEXT_A, "mbppplus-3"): 2}, unstable={(S.TEXT_A, "math500-1")}, cached_at=1)
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert rc == 3 and vd(v, S.TEXT_A) == "DIFFERENT"


def test_inconclusive_lists_unstable_and_differing_fixtures(world, tmp_path):
    k = S.Knobs(unstable={(S.TEXT_A, "math500-1")}, flip={(S.TEXT_A, "cjudge-1")})
    rc, v = _cmp(world, tmp_path, k_r1=k)
    m = v["models"][S.TEXT_A]
    assert m["verdict"] == "INCONCLUSIVE" and any("math500-1" in u for u in m["unstable"])
    assert "cjudge-1" in [d["fixture"] for d in m["differing"]]       # (v0.4 Sol 9: plus the process-2 drift, unattributed)


def test_difference_on_an_unrepeated_full_length_fixture_is_different(world, tmp_path):
    rc, v = _cmp(world, tmp_path, k_r1=S.Knobs(flip={(S.VISION_B, "full-humanevalplus")}))
    assert vd(v, S.VISION_B) == "DIFFERENT" and v["models"][S.VISION_B]["recertify_axes"] == ["humanevalplus"]


def test_instability_in_today_arm_only_also_counts(world, tmp_path):
    k = S.Knobs(unstable={(S.TEXT_A, "math500-2")})
    rc, v = _cmp(world, tmp_path, k_today=k, k_r1=S.Knobs(flip={(S.TEXT_A, "mbppplus-1")}))
    assert vd(v, S.TEXT_A) == "INCONCLUSIVE"


def test_precondition_on_the_differing_fixture_itself_is_not_attributed(world, tmp_path):
    """Interpretation (ambiguous in v0.3, see report): a difference on a fixture that reported cached_tokens > 0 is
    explained by the cache, so it must not be attributed. Request index 1 is math500-2 of the first model, process 1."""
    k = S.Knobs(flip={(S.TEXT_A, "math500-2")}, cached_at=1)
    rc, v = _cmp(world, tmp_path, k_r1=k)
    assert vd(v, S.TEXT_A) == "INCONCLUSIVE"
