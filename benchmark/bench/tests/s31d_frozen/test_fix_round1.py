"""S31-P13 fix round 1 (candidate 2): failing-case tests for the two adopted fixes.

(1) An explicit `stage=3` behaves as the default in `p426_signals.kv_a7` / `kv_sheet_skeleton` (candidate 1 stamped `header.stage = 3`
    and gave an X reference a noise floor; the delivery-2 run of the two tests in `test_stage4_readout.py` was red on that behaviour).
(2) Spec v1.2 constraint 10: the stage-4 B8 re-checks, from the arm commits it reads, that X's entry hashes to the frozen record's
    shipped hash and that V = X + `tq4_attention: m72_v1`; any mismatch is a reason (never a pass).

Class [FIX] = reproduces the candidate-1 failure; [NEW] = new behaviour. The recheck is tested on its function (`p426_verify.
kv_st4_shipped_recheck`, the candidate's own name) over registry texts built from the fixtures; whole-world B8 wiring is covered by the
candidate's own fixtures, not here."""
from __future__ import annotations

import pytest

from bench import p426_plan as PL
from bench import p426_signals as S
from bench import p426_verify as V
from bench.tests.s31d_frozen import support as T

ENTRY = T.ENTRY
SESSIONS = ("s1", "s2", "s3")


def maps(n=43):
    ref = {f"py/{k}": {s: int(not (k % 7 == 0 and s == "s2")) for s in SESSIONS} for k in range(n)}
    test = {k: dict(v) for k, v in ref.items()}
    return test, ref


# ------------------------------------------------------------------------------------------------ fix 1
@pytest.mark.parametrize("ref_arm", ["x", "n16"])
def test_fix_explicit_stage3_a7_equals_the_default(ref_arm):
    """[FIX] `kv_a7(..., stage=3)` is `kv_a7(...)`: same record, key for key (X reference: no noise floor; N16: `n16_within`)."""
    test, ref = maps()
    assert S.kv_a7(test, ref, ref_arm=ref_arm, stage=3) == S.kv_a7(test, ref, ref_arm=ref_arm)


@pytest.mark.parametrize("pair", [("n16", "x"), ("x", "v")])
def test_fix_explicit_stage3_skeleton_equals_the_default_and_has_no_stage_field(pair):
    """[FIX] `kv_sheet_skeleton(pair, stage=3)` equals the default and its header carries no `stage` (a stage-3 record has none)."""
    assert S.kv_sheet_skeleton(pair, stage=3) == S.kv_sheet_skeleton(pair)
    assert "stage" not in S.kv_sheet_skeleton(pair, stage=3)["header"]


def test_fix_a_stamped_stage3_header_would_be_refused_by_the_record_rule():
    """[INV] why the stamp was wrong: `stage_of_record` refuses `stage: 3`, so a sheet header stamped 3 is not a valid stage-3 record."""
    with pytest.raises(ValueError):
        PL.stage_of_record({"stage": 3})


def test_new_stage4_noise_floor_still_role_keyed_after_the_fix():
    """[NEW] the fix did not disturb stage 4: X reference at stage 4 keeps `reference_within`, no N16 key."""
    test, ref = maps()
    nf = S.kv_a7(test, ref, ref_arm="x", stage=4)["noise_floor"]
    assert "n16_within" not in nf and any("within" in k for k in nf)


# ------------------------------------------------------------------------------------------------ fix 2
def recheck(x_text=None, v_text=None, shipped=None, want="auto"):
    shipped = T.shipped_text() if shipped is None else shipped
    sha = PL.canonical_entry_sha256(shipped, ENTRY) if want == "auto" else want
    frozen = dict(shipped=dict(main_commit="1" * 40, entry_sha256=sha))
    texts = dict(x=T.fixture_text("x") if x_text is None else x_text, v=T.fixture_text("v") if v_text is None else v_text)
    return V.kv_st4_shipped_recheck(frozen, texts)


def entry_edit(text, old, new):
    i = text.index(f"- name: {ENTRY}")
    assert old in text[i:], old
    return text[:i] + text[i:].replace(old, new, 1)


def test_new_a_matching_x_and_v_have_no_problem():
    """[NEW] X's entry hashes to the recorded shipped hash and V = X + m72_v1 (comments and the arm note do not matter)."""
    r = recheck()
    assert r["problems"] == [] and r["x_entry_sha256"] == r["entry_sha256"]


@pytest.mark.parametrize("old,new", [
    ("    prefill_step_size: 512", "    prefill_step_size: 1024"),
    ("    kv_bits: 4", "    kv_bits: 6"),
    ("    tq4_attention: m72_exact", "    tq4_attention: m72_v1"),
], ids=["non-kv-key", "kv-bits", "tq4-mode"])
def test_new_an_x_that_is_not_the_shipped_entry_is_a_reason(old, new):
    """[NEW] an X commit whose entry differs from the shipped one (any key) is a reason naming the shipped entry."""
    r = recheck(x_text=entry_edit(T.fixture_text("x"), old, new))
    assert any("shipped" in p and p.startswith("x:") for p in r["problems"]), r["problems"]
    assert r["x_entry_sha256"] != r["entry_sha256"]


def test_new_a_recorded_hash_that_is_not_the_shipped_entrys_is_a_reason():
    """[NEW] the frozen record's hash is checked against X, not trusted: a record naming another entry's hash is a reason."""
    r = recheck(want="0" * 64)
    assert any(p.startswith("x:") and "shipped" in p for p in r["problems"]), r["problems"]


@pytest.mark.parametrize("want", [None, "", "abc", 7])
def test_new_a_missing_or_malformed_recorded_hash_is_a_reason(want):
    """[NEW] a frozen record without a well-formed shipped sha256 cannot pass the re-check."""
    assert recheck(want=want)["problems"]


@pytest.mark.parametrize("old,new", [
    ("    prefill_step_size: 512", "    prefill_step_size: 1024"),
    ("    mtp_verify_scan: joint_v1", "    mtp_verify_scan: per_query"),
    ("    kv_bits: 4", "    kv_bits: 6"),
], ids=["non-kv-key", "mtp-key", "kv-bits"])
def test_new_a_v_that_is_not_x_plus_m72_v1_is_a_reason(old, new):
    """[NEW] V's entry must be X's with `tq4_attention: m72_v1` and nothing else."""
    r = recheck(v_text=entry_edit(T.fixture_text("v"), old, new))
    assert any(p.startswith("v:") and "m72_v1" in p for p in r["problems"]), r["problems"]


def test_new_v_with_x_s_mode_is_a_reason():
    """[NEW] V carrying `m72_exact` (no treatment) is a reason."""
    assert any(p.startswith("v:") for p in recheck(v_text=T.fixture_text("x"))["problems"])


def test_new_an_arm_registry_without_the_entry_is_a_reason_not_a_crash():
    """[NEW] an arm text lacking the entry yields a problem list (a reason), not an exception."""
    r = recheck(x_text="models: []\n")
    assert r["problems"] and r["x_entry_sha256"] is None
