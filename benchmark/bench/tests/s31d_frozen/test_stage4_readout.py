"""S31-P13 acceptance 5 and 6: B8 / signals / panel on a stage-4 (x, v) record give a "V − X" readout with stage 3's rule, the A7 session
set and the reference arm's within-arm noise diagnostic under a ROLE key (no N16-labelled field for X); M1 reports `not_run` with
the ruling; stage-4 records carry `stage: 4`, stage 3's do not.

The inputs are the pieces the producers hand to the readout (B7's item -> {session: 0/1} maps, the sheet skeleton, the B8 dropped table),
not a whole harvested stage-4 world (none exists before the build). [INV] passes on the baseline; [FIX] fails on the baseline by
design (the stage-3 readout has no noise for an X reference); [NEW] needs the assumed surface (see `support`)."""
from __future__ import annotations

import json

import pytest

from bench import m76_rule
from bench import p426_plan as PL
from bench import p426_signals as S
from bench.tests.s31d_frozen import support as T

SESSIONS = ("s1", "s2", "s3")


def a7_inputs(n=43, fail_test=(), fail_ref=()):
    ref = {f"py/{k}": {s: int((k, s) not in fail_ref) for s in SESSIONS} for k in range(n)}
    test = {f"py/{k}": {s: int((k, s) not in fail_test) for s in SESSIONS} for k in range(n)}
    return test, ref


def within_keys(nf):
    return [k for k in nf if "within" in k]


# ------------------------------------------------------------------------------------------------ labels
def test_inv_the_pair_label_is_v_minus_x():
    """[INV] the label the baseline already computes for (x, v)."""
    assert PL.pair_label("x", "v") == "V − X"
    assert S.kv_sheet_skeleton(("x", "v"))["header"]["label"] == "V − X"


def test_new_the_stage4_sheet_header_is_labelled_and_stamped():
    """[NEW] the stage-4 sheet header: label "V − X" and `stage: 4`; the stage-3 header has no `stage` key (committed bytes)."""
    h4 = S.kv_sheet_skeleton(("x", "v"), stage=4)["header"]
    assert h4["label"] == "V − X" and h4["stage"] == 4
    assert "stage" not in S.kv_sheet_skeleton(("n16", "x"))["header"]
    assert S.kv_sheet_skeleton(("n16", "x"), stage=3) == S.kv_sheet_skeleton(("n16", "x"))


def test_new_the_stage4_header_never_names_n16_as_the_reference():
    """[NEW] the reference is X: no N16-labelled text anywhere in the stage-4 skeleton."""
    assert "N16" not in json.dumps(S.kv_sheet_skeleton(("x", "v"), stage=4), ensure_ascii=False).replace("V − X", "")


# ------------------------------------------------------------------------------------------------ A7: rule, sessions, noise
def test_new_a7_verdict_is_stage3s_rule_on_the_same_sessions():
    """[NEW] V − X at A7 is B7's `axis_verdict("A7", look, test, ref)` — same α*, loss bound, verdict, per-session results — over the
    plan's session set (s1, s2, s3): identical to what the stage-3 function returns on the same maps."""
    test, ref = a7_inputs(fail_test=[(k, "s2") for k in range(0, 43, 7)], fail_ref=[(k, "s1") for k in range(0, 43, 9)])
    four = S.kv_a7(test, ref, ref_arm="x", stage=4)
    three = S.kv_a7(test, ref, ref_arm="n16")
    for k in ("verdict", "alpha", "loss_bound", "lo", "hi", "per_session", "interaction_flag", "size_warnings", "descriptive"):
        assert four[k] == three[k], k
    want = m76_rule.axis_verdict("A7", 1, test, ref)
    assert four["verdict"] == S._jsonable(want["verdict"]) and four["alpha"] == 0.001


def test_fix_the_reference_xs_within_arm_noise_is_reported_under_a_role_key():
    """[FIX] stage 3 reports a within-arm noise floor for an N16 reference only (`n16_within`); stage 4's reference is X: its noise
    diagnostic is present, under a role key — no key carries the N16 label — and numerically what the N16 computation gives on the
    same maps."""
    test, ref = a7_inputs(fail_test=[(k, "s2") for k in range(0, 43, 7)], fail_ref=[(k, "s1") for k in range(0, 43, 9)])
    nf4 = S.kv_a7(test, ref, ref_arm="x", stage=4)["noise_floor"]
    nf3 = S.kv_a7(test, ref, ref_arm="n16")["noise_floor"]
    assert "n16_within" not in nf4 and not any("n16" in k.lower() for k in nf4), sorted(nf4)
    role = within_keys(nf4)
    assert len(role) == 1, sorted(nf4)
    assert nf4[role[0]] == nf3["n16_within"]
    assert nf4["test_vs_ref"] == nf3["test_vs_ref"] and "diagnostic only" in nf4["note"]
    assert set(nf4[role[0]]) == {"s1-s2", "s1-s3", "s2-s3"}


def test_inv_stage3_noise_floor_shape_is_untouched():
    """[INV] an N16 reference keeps `n16_within`; an X reference at stage 3 (no flag, or stage=3) keeps NO noise floor."""
    test, ref = a7_inputs(n=43)
    assert "n16_within" in S.kv_a7(test, ref, ref_arm="n16")["noise_floor"]
    assert "noise_floor" not in S.kv_a7(test, ref, ref_arm="x")


def test_new_stage3_x_reference_with_an_explicit_stage_keeps_no_noise_floor():
    test, ref = a7_inputs(n=43)
    assert "noise_floor" not in S.kv_a7(test, ref, ref_arm="x", stage=3)


# ------------------------------------------------------------------------------------------------ M1
def test_new_b8_and_signals_report_m1_not_run_with_the_ruling():
    """[NEW] the stage-4 dropped table is the stage-keyed ruling ("stage 1's matrix certifies memory", as C352): B8's `dropped`,
    which signals turns into `status: not_run` + `ruling`, names M1 and nothing else."""
    dropped = PL.kv_w1_dropped("s4", stage=4)
    assert list(dropped) == ["m1"] and "stage 1's matrix certifies memory" in dropped["m1"]
    assert "stage 1's matrix certifies memory" in PL.kv_w1_dropped("s3")["m1"]


def test_new_the_stage4_m1_ruling_is_its_own_text():
    """[NEW] the ruling is keyed by stage: stage 4's text does not claim to be stage 3a's."""
    assert "stage 3a" not in PL.kv_w1_dropped("s4", stage=4)["m1"]
    assert PL.kv_w1_dropped("s3")["m1"].startswith("C352")
