"""Scope 5: the verdict. Output identity of every fixture as S34 decides it (per-field raw digests, completion tokens, finish reason,
token ids when exposed; ids on one side only are a difference) + the within-arm repeat controls; the summary names the changed field
and its two values. Records are real: the healthy pair, or the healthy NEW / OLD with one phase run again on a fake that differs.

rc 0 = CARRIES; rc 3 = a difference (named by fixture id); rc 2 = refusal. Classes: [carry] [diff] [repeat] [summary].
"""
import re

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S

CHANGED = re.compile(r"cache_session_shrink.{0,80}?\bon\b.{0,40}?\boff\b", re.I | re.S)


def test_carry_the_healthy_pair_carries_and_says_so(healthy):
    """[carry] 36 / 36 fixtures identical, repeat controls identical, shrink on -> off: rc 0 and the word CARRIES."""
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert r.rc == 0, r.out[-1500:]
    assert "CARRIES" in r.out


def test_summary_names_the_changed_field_and_both_values(healthy):
    """[summary] spec scope 5: 'The summary names the changed field and its two values' (cache_session_shrink: on -> off)."""
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert "cache_session_shrink" in r.out
    assert CHANGED.search(r.out), f"no `cache_session_shrink ... on ... off` in the output:\n{r.out[-1500:]}"


def test_summary_pins_the_s34_request_set(healthy):
    """[summary] the verdict is on S34's exact fixtures: the summary carries the S34 requests.json sha256 (as S34's did)."""
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert A.sha256_file(A.S34_REQUESTS) in r.out


def test_summary_counts_the_36_s34_fixtures(healthy):
    """[summary] 36 fixtures, none differing."""
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert re.search(r'"fixtures":\s*36', r.out) and re.search(r'"differ":\s*0', r.out), r.out[-800:]


def test_the_records_pin_the_s34_requests_sha256(healthy):
    """[summary] scope 2: its sha256 is pinned in the new record (both arms')."""
    sha = A.sha256_file(A.S34_REQUESTS)
    for arm in ("old", "new"):
        assert sha in A.strings_in(healthy.record(arm)), f"{arm} record does not pin {sha[:12]}"


def test_the_records_hold_the_same_request_set_as_s34s(healthy):
    """[summary] same roster sha as S34's record: the arms replayed S34's fixtures, not a re-freeze."""
    s34 = A.load(A.S34_RECORDS[0])
    for arm in ("old", "new"):
        assert healthy.record(arm)["roster_sha256"] == s34["roster_sha256"]


# ------------------------------------------------------------------------------------------------------- differences (real runs)
DIFFS = [
    ("text", S.A1_ID, {"text_at": 7}, "max1"),
    ("completion tokens", S.A7_ID, {"extra_tokens": 1}, "max1"),
    ("finish reason", S.A5_ID, {"finish": "length"}, "max1"),
    ("token id", S.A7_ID, {"ids_at": 3}, "max1"),
    ("continuation text (max2)", S.CONT2, {"text_at": 5}, "max2"),
]


@pytest.mark.parametrize("what,rid,ov,phase", DIFFS, ids=[d[0] for d in DIFFS])
def test_diff_each_compared_field_makes_rc_3_and_names_the_fixture(healthy, rerun, what, rid, ov, phase):
    """[diff] one field differs on NEW in one fixture (the arm otherwise passes its own checks): rc 3, that fixture named, no other."""
    res, out, _ = rerun("new", phase, overrides35={rid: ov})
    assert res.rc == 0, res.out[-1500:]
    r = A.compare(healthy.out["old"], out)
    assert r.rc == 3, f"rc {r.rc}\n{r.out[-1500:]}"
    assert rid.split("/first/")[0].split("/", 1)[1] in r.out, f"{rid} not named:\n{r.out[-1500:]}"
    assert "CARRIES" not in r.out


def test_diff_token_ids_on_one_side_only_is_a_difference(healthy, rerun):
    """[diff] spec: 'one-sided ids are a difference' (NEW exposes none while OLD does)."""
    res, out, _ = rerun("new", "max1", no_token_ids=True)
    assert res.rc == 0, res.out[-1500:]
    r = A.compare(healthy.out["old"], out)
    assert r.rc == 3, r.out[-1500:]


def test_diff_neither_side_exposing_ids_is_not_a_difference(healthy, rerun):
    """[control] no ids on either side compare equal: a NEW-side-only change in the other direction is the difference above, this is not."""
    res_o, out_o, _ = rerun("old", "max1", no_token_ids=True)
    res_n, out_n, _ = rerun("new", "max1", no_token_ids=True)
    assert res_o.rc == 0 and res_n.rc == 0
    r = A.compare(out_o, out_n)
    assert r.rc == 0, r.out[-1200:]


@pytest.mark.parametrize("arm", ["old", "new"])
def test_repeat_a_broken_repeat_control_in_either_arm_is_rc_3(healthy, rerun, arm):
    """[repeat] within-arm repeat controls: an arm whose identical request answers differently the second time is a STOP."""
    res, out, _ = rerun(arm, "max1", flaky=True)
    assert res.rc == 0, res.out[-1500:]
    pair = (out, healthy.out["new"]) if arm == "old" else (healthy.out["old"], out)
    r = A.compare(*pair)
    assert r.rc == 3, f"rc {r.rc}\n{r.out[-1500:]}"
    assert "repeat" in r.out.lower()


def test_diff_a_difference_never_hides_behind_the_slice_change(healthy, rerun):
    """[diff] the admitted shrink difference does not relax the identity rule: with a text difference AND the on -> off slice, rc 3."""
    res, out, _ = rerun("new", "max1", overrides35={S.A1_ID: {"text_at": 0}})
    r = A.compare(healthy.out["old"], out)
    assert r.rc == 3 and "cache_session_shrink" in r.out, r.out[-1200:]


# ------------------------------------------------------------------------------------------------------- review round 1 (Sol P2)
SPLIT_A = ("alpha␞beta", "gamma")        # reasoning, content
SPLIT_B = ("alpha", "beta␞gamma")        # the same joined text (reasoning + SEP + content + SEP), another field split


def test_review_sol_p2_rows_differing_only_in_the_reasoning_content_split_are_not_carries(healthy, rerun):
    """Sol P2. One fixture is answered with reasoning `alpha<SEP>beta` / content `gamma` on OLD and reasoning `alpha` / content
    `beta<SEP>gamma` on NEW: same joined text, same token counts, finish and ids, different fields. Under S35 that is a difference
    (rc 3, the fixture named), never CARRIES. (Candidate 1 decides on the joined text's digest alone and says CARRIES.)"""
    both = lambda s: {(S.A1_ID, "first"): s, (S.A1_ID, "repeat"): s}
    res_o, out_o, _ = rerun("old", "max1", split35=both(SPLIT_A))
    res_n, out_n, _ = rerun("new", "max1", split35=both(SPLIT_B))
    assert res_o.rc == 0 and res_n.rc == 0, (res_o.out[-600:], res_n.out[-600:])
    r = A.compare(out_o, out_n)
    assert r.rc == 3 and "CARRIES" not in r.out, f"rc {r.rc}\n{r.out[-1500:]}"
    assert "a1-test_prealgebra_1003" in r.out, f"the fixture is not named:\n{r.out[-1500:]}"


def test_review_sol_p2_a_repeat_control_differing_only_in_the_split_is_a_stop(healthy, rerun):
    """Sol P2 (repeat controls). Within each arm the first and the repeat answer split the same joined text differently: STOP
    (rc 3, 'repeat' named), though the arms agree with each other. (Candidate 1: CARRIES.)"""
    knob = {(S.A1_ID, "first"): SPLIT_A, (S.A1_ID, "repeat"): SPLIT_B}
    res_o, out_o, _ = rerun("old", "max1", split35=knob)
    res_n, out_n, _ = rerun("new", "max1", split35=knob)
    assert res_o.rc == 0 and res_n.rc == 0, (res_o.out[-600:], res_n.out[-600:])
    r = A.compare(out_o, out_n)
    assert r.rc == 3 and "repeat" in r.out.lower(), f"rc {r.rc}\n{r.out[-1500:]}"
