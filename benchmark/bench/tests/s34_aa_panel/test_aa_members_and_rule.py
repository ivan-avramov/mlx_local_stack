"""S34-P5 W1 — the member table (`aa_members`) and the per-axis rule (`aa_rule`). Pure, hermetic.

Class legend: [new] exercises new behaviour; [inv] preserves an invariant; [repro] reproduces a failure the spec fixes
(here: the unreferenced V − X lean that has no null beside it).  AC = acceptance criterion of the spec.
"""

import re

import pytest

from bench.tests.s34_aa_panel.aa_world import members_by_id


def _mod():
    from bench import m76_aa_panel
    return m76_aa_panel


EXPECTED = {
    "AA-A7-x-s1s2": ("A7", "wave2.st4/tg1-m76-st4-x-s1.a1", "wave2.st4/tg1-m76-st4-x-s2.a1"),
    "AA-A7-x-s2s3": ("A7", "wave2.st4/tg1-m76-st4-x-s2.a1", "wave2.st4/tg1-m76-st4-x-s3.a1"),
    "AA-A7-v-s1s2": ("A7", "wave2.st4/tg1-m76-st4-v-s1.a1", "wave2.st4/tg1-m76-st4-v-s2.a1"),
    "AA-A7-v-s2s3": ("A7", "wave2.st4/tg1-m76-st4-v-s2.a1", "wave2.st4/tg1-m76-st4-v-s3.a1"),
    "AA-A8-x-s1s2": ("A8", "wave2.tg2.st4/tg2-m76-st4-x-s1.a1", "wave2.tg2.st4/tg2-m76-st4-x-s2.a1"),
    "AA-A8-v-s1s2": ("A8", "wave2.tg2.st4/tg2-m76-st4-v-s1.a1", "wave2.tg2.st4/tg2-m76-st4-v-s2.a1"),
}


def _table():
    return members_by_id(_mod().aa_members())


# ---------------------------------------------------------------------------------------------------- the member table
def test_members_are_exactly_the_six_pre_registered_ids():
    """[new] AC1: the table is the spec's six cross-seed members, no more (no same-seed X vs X′ / V vs V′)."""
    assert sorted(_table()) == sorted(EXPECTED)


@pytest.mark.parametrize("member", sorted(EXPECTED))
def test_member_axis_and_legs_match_the_table(member):
    """[new] AC1: axis, ref leg and test leg of each member are the spec table's (the leg may be written with or without
    its namespace directory)."""
    _, axis, ref, test = _table()[member]
    want_axis, want_ref, want_test = EXPECTED[member]
    assert axis == want_axis
    assert str(ref).endswith(want_ref.split("/", 1)[1]) and str(test).endswith(want_test.split("/", 1)[1])
    if "/" in str(ref):                               # namespace named: it is the right one
        assert str(ref) == want_ref and str(test) == want_test


@pytest.mark.parametrize("member", sorted(EXPECTED))
def test_member_is_same_arm_cross_seed_later_session_is_test(member):
    """[inv] Same arm, different seed bases; the test leg is the LATER session (never randomised per item)."""
    _, _, ref, test = _table()[member]
    pat = r"-(x|v)-s(\d)\.a1$"
    (arm_r, s_r), (arm_t, s_t) = (re.search(pat, str(ref)).groups(), re.search(pat, str(test)).groups())
    assert arm_r == arm_t, "a member compares two RUNS of one arm"
    assert int(s_t) > int(s_r), "the pseudo-treatment is the later session"


def test_no_same_seed_rerun_pair_is_a_member():
    """[inv] Spec 'Not members': same-seed re-run pairs (X vs X′, V vs V′) are not in the table; no leg appears as both sides."""
    for _, _, ref, test in _table().values():
        assert str(ref) != str(test)
        assert not re.search(r"prime|rerun|reload|′|pilot", f"{ref} {test}", re.I)


def test_axes_are_a7_and_a8_only():
    """[inv] Text axes A1–A5 stay uncalibrated: no member on them."""
    assert {a for _, a, _, _ in _table().values()} == {"A7", "A8"}


# ---------------------------------------------------------------------------------------------------- the rule
EXCEEDS, WITHIN = "exceeds the same-arm drift", "is within the same-arm drift"


def rule(axis, vx, aa):
    lean, drift, excess, label = _mod().aa_rule(axis, vx, aa)
    return lean, drift, excess, label


@pytest.mark.parametrize("axis", ["A7", "A8"])
def test_rule_excess_positive_says_exceeds(axis):
    """[new] AC4: excess > 0 → 'the V − X lean on <axis> exceeds the same-arm drift'. lean 0.25, drift 0.0625."""
    lean, drift, excess, label = rule(axis, [0.25], [0.5625, 0.4375])
    assert (lean, drift, excess) == (0.25, 0.0625, 0.1875)
    assert f"the V − X lean on {axis} {EXCEEDS}" in label


@pytest.mark.parametrize("axis", ["A7", "A8"])
def test_rule_excess_zero_says_within(axis):
    """[new] AC4 boundary: excess = 0 exactly → 'within' (the spec's `excess ≤ 0`). lean 0.25, drift 0.25 (dyadic: exact)."""
    lean, drift, excess, label = rule(axis, [0.25], [0.75, 0.25])
    assert (lean, drift, excess) == (0.25, 0.25, 0.0)
    assert f"the V − X lean on {axis} {WITHIN}" in label
    assert EXCEEDS not in label


@pytest.mark.parametrize("axis", ["A7", "A8"])
def test_rule_excess_negative_says_within(axis):
    """[new] AC4: excess < 0 → 'within'. lean 0.25, drift 0.5."""
    lean, drift, excess, label = rule(axis, [0.25], [1.0, 0.0])
    assert (lean, drift, excess) == (0.25, 0.5, -0.25)
    assert f"the V − X lean on {axis} {WITHIN}" in label


def test_rule_label_names_the_axis_it_was_asked_about():
    """[new] AC4 'on the right label per axis': the same numbers give the axis in the sentence."""
    assert "on A7" in rule("A7", [0.25], [0.5625, 0.4375])[3] and "on A8" in rule("A8", [0.25], [0.5625, 0.4375])[3]
    assert "on A8" not in rule("A7", [0.25], [0.5625, 0.4375])[3]


def test_rule_with_the_spec_numbers_reproduces_the_stated_leans():
    """[repro] Spec: A7 s1/s2/s3 shares 0.468/0.446/0.381 → lean 0.432 → 6.8 pp; A8 0.551/0.442 → 0.3 pp (to rounding)."""
    lean7 = rule("A7", [0.468, 0.446, 0.381], [0.5])[0]
    lean8 = rule("A8", [0.551, 0.442], [0.5])[0]
    assert lean7 == pytest.approx(0.0683, abs=1e-4)
    assert lean8 == pytest.approx(0.0035, abs=1e-4)


def test_rule_drift_is_the_mean_absolute_deviation_over_the_axis_members():
    """[new] Drift = mean |share − 0.5| over the A/A members (sign-blind): 0.625 and 0.375 are both 0.125 away."""
    _, drift, _, _ = rule("A7", [0.5], [0.625, 0.375, 0.5, 0.75])
    assert drift == pytest.approx((0.125 + 0.125 + 0.0 + 0.25) / 4)


def test_rule_lean_is_signed_so_a_lean_to_v_is_within_the_drift():
    """[new] lean = 0.5 − mean(V − X share) is not folded: V − X shares above 0.5 (a lean to V) give a negative lean and the
    'within' label (reading chosen: C2 in aa_world)."""
    lean, _, excess, label = rule("A7", [0.75], [0.5])
    assert lean == -0.25 and excess == -0.25
    assert WITHIN in label


def test_rule_returns_the_four_fields_as_a_tuple():
    """[inv] Interface: (lean, drift, excess, label)."""
    out = _mod().aa_rule("A7", [0.25], [0.5])
    assert len(out) == 4 and isinstance(out[3], str) and all(isinstance(x, float) for x in out[:3])


@pytest.mark.parametrize("axis", ["A1", "A5", "A9", "", None])
def test_rule_refuses_an_axis_other_than_a7_a8(axis):
    """[new] Only A7 / A8 are calibrated."""
    from bench.p426_verify import RefusalError          # delivery 3: the repo's refusal (rc 2 at the CLI), not an exception list
    with pytest.raises(RefusalError):
        _mod().aa_rule(axis, [0.25], [0.5])


@pytest.mark.parametrize("vx, aa", [([], [0.5]), ([0.25], [])])
def test_rule_refuses_an_empty_member_set(vx, aa):
    """[new] No V − X members or no A/A members: no reading (never a silent 0 / NaN label)."""
    from bench.p426_verify import RefusalError          # delivery 3
    with pytest.raises(RefusalError):
        _mod().aa_rule("A7", vx, aa)


def test_rule_labels_never_claim_a_p_value_or_equivalence():
    """[inv] Spec: never a p-value, never an equivalence claim."""
    for aa in ([0.5625, 0.4375], [0.75, 0.25], [1.0, 0.0]):
        label = rule("A7", [0.25], aa)[3]
        assert not re.search(r"p-?value|equivalen|\bp\s*[<=]", label, re.I)
