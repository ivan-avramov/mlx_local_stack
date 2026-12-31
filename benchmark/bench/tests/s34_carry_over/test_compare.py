"""S34-P8 `compare` (spec v1.2 Interfaces, bullet 3; Constraints/Rule).

Arm files are produced by the instrument's own two-phase `run` against fake arms (OLD on forks A, NEW on forks B: two real,
different stacks), so no arm-file schema is assumed. Rule: request present (the exact roster, non-empty, every pre-registered
fixture kind / length / session), decoded text, completion-token count, finish reason identical (token ids too when returned;
returned by ONE arm only counts as a difference); repeat controls identical; the two files must be two different stacks.
rc 0 identical; rc 3 differing fixtures with first-difference positions; rc 2 roster / request-sha mismatch, empty set, a roster
missing a pre-registered fixture, or two arm files of the same stack.

Classes: [pass] identical -> 0; [diff] one kind of difference -> rc 3 + the named fixture; [roster] rc 2; [vacuity] an empty
comparison is never a PASS; [P2] [P3] [P4] fix-round-1 defects.
"""
import json

import pytest

from bench.tests.s34_carry_over import support as S
from bench.tests.s34_carry_over.conftest import freeze as do_freeze

A1, A7 = S.A1, S.A7


def compare(old, new, requests):
    return S.cli(["compare", old, new, "--requests", requests])


def _diff(r):
    assert r.rc == 3, f"rc {r.rc}:\n{r.out[-1500:]}"
    assert "usage:" not in r.out


def _roster_refusal(r):
    assert r.rc == 2, f"rc {r.rc}:\n{r.out[-1500:]}"
    assert "usage:" not in r.out, "rc 2 came from argument parsing"


# ------------------------------------------------------------------------------------------------------------- pass
def test_identical_behaviour_on_two_different_stacks_compares_rc_0(base_arms, frozen):
    """[pass] spec: 'rc 0 when every fixture is present on both and identical by the rule' (OLD forks A, NEW forks B, same answers)."""
    r = compare(base_arms["old"], base_arms["new"], frozen)
    assert r.rc == 0, r.out[-1500:]


def test_the_verdict_is_symmetric_on_identical_arms(base_arms, frozen):
    """[pass] swapping the arguments of identical arms is still rc 0."""
    assert compare(base_arms["new"], base_arms["old"], frozen).rc == 0


def test_no_token_ids_on_either_arm_still_compares_rc_0(arm, frozen):
    """[pass] spec: 'the forks at both pins return none' -> a server returning no token ids on BOTH arms is not a difference."""
    old, _ = arm("old", frozen, "A", no_token_ids=True)
    new, _ = arm("new", frozen, "B", no_token_ids=True)
    assert compare(old, new, frozen).rc == 0


# ------------------------------------------------------------------------------------------------------------- diffs
def test_a_text_difference_is_rc_3_with_the_fixture_and_the_first_difference_position(base_arms, frozen, arm):
    """[diff] rule: decoded text identical. One character differs at index 7 of A1's text: rc 3, A1 named with position 7 (8 is
    accepted: an implementation may join a reasoning prefix and a separator before the content), A7 not named."""
    new, _ = arm("new", frozen, "B", overrides={A1: {"text_at": 7}})
    r = compare(base_arms["old"], new, frozen)
    _diff(r)
    assert S.names_position(r.out, A1, [7, 8]), f"{A1} with its first-difference position (7) is not named:\n{r.out[-1500:]}"
    assert A7 not in r.out, "an identical fixture is reported as differing"


def test_a_completion_token_count_difference_is_rc_3_and_named(base_arms, frozen, arm):
    """[diff] rule: completion-token count identical (text, ids and finish reason equal, count +1)."""
    new, _ = arm("new", frozen, "B", overrides={A7: {"extra_tokens": 1}})
    r = compare(base_arms["old"], new, frozen)
    _diff(r)
    assert A7 in r.out and A1 not in r.out, r.out[-1500:]


def test_a_finish_reason_difference_is_rc_3_and_named(base_arms, frozen, arm):
    """[diff] rule: finish reason identical (stop vs length)."""
    new, _ = arm("new", frozen, "B", overrides={A1: {"finish": "length"}})
    r = compare(base_arms["old"], new, frozen)
    _diff(r)
    assert A1 in r.out and A7 not in r.out, r.out[-1500:]


def test_a_token_id_difference_is_rc_3_with_the_index(base_arms, frozen, arm):
    """[diff] rule: token ids too when both arms return them. Same text, count and finish; the id at index 3 differs: rc 3, the
    fixture named, index 3 reported."""
    new, _ = arm("new", frozen, "B", overrides={A7: {"ids_at": 3}})
    r = compare(base_arms["old"], new, frozen)
    _diff(r)
    assert S.names_position(r.out, A7, [3]), f"{A7} with token index 3 is not named:\n{r.out[-1500:]}"


def test_every_differing_fixture_is_named(base_arms, frozen, arm):
    """[diff] spec: 'rc 3 with each differing fixture'. Two fixtures differ in two different ways: both named."""
    new, _ = arm("new", frozen, "B", overrides={A1: {"text_at": 12}, A7: {"finish": "length"}})
    r = compare(base_arms["old"], new, frozen)
    _diff(r)
    assert A1 in r.out and A7 in r.out, r.out[-1500:]
    assert S.names_position(r.out, A1, [12, 13])


def test_a_difference_in_either_direction_is_rc_3(base_arms, frozen, arm):
    """[diff] the verdict does not depend on which arm is first."""
    new, _ = arm("new", frozen, "B", overrides={A1: {"text_at": 2}})
    assert compare(new, base_arms["old"], frozen).rc == 3


def test_a_broken_repeat_control_is_rc_3_even_when_the_arms_agree(arm, frozen):
    """[diff] rule: 'repeat controls identical'. Both arms answer the repeat of a body differently from its first (flaky decoding)
    in the same way, so the arms agree with each other; the control failed: rc 3 naming a repeat control."""
    old, _ = arm("old", frozen, "A", flaky=True)
    new, _ = arm("new", frozen, "B", flaky=True)
    r = compare(old, new, frozen)
    _diff(r)
    assert "repeat" in r.out.lower(), f"the broken repeat control is not named:\n{r.out[-900:]}"


# --------------------------------------------------------------------------------------------- P3: one-sided token ids
def test_token_ids_returned_by_one_arm_only_are_a_difference_rc_3_P3(arm, frozen):
    """[P3] spec v1.2: 'Token ids returned by one arm only count as a difference'. OLD returns ids, NEW none: rc 3."""
    old, _ = arm("old", frozen, "A")
    new, _ = arm("new", frozen, "B", no_token_ids=True)
    r = compare(old, new, frozen)
    _diff(r)
    assert "token" in r.out.lower(), f"the difference is not attributed to token ids:\n{r.out[-900:]}"


def test_token_ids_returned_by_the_other_arm_only_are_a_difference_rc_3_P3(arm, frozen):
    """[P3] the mirror: NEW returns ids, OLD none."""
    old, _ = arm("old", frozen, "A", no_token_ids=True)
    new, _ = arm("new", frozen, "B")
    _diff(compare(old, new, frozen))


# --------------------------------------------------------------------------------------------- P2: same stack
def test_an_arm_compared_with_itself_is_refused_rc_2_P2(base_arms, frozen):
    """[P2] spec v1.2: 'two arm files of the same stack (equal head or fork gitlinks)' -> rc 2. The same file twice is the
    cheapest way a carry-over could 'pass' without comparing two stacks."""
    r = compare(base_arms["old"], base_arms["old"], frozen)
    _roster_refusal(r)
    out_lc = r.out.lower()
    assert any(k in out_lc for k in ("same stack", "same head", "gitlink", "head", "identical stack")), r.out[-600:]


def test_a_second_run_of_the_same_stack_is_refused_rc_2_P2(arm, frozen, base_arms, make_world, tmp_path):
    """[P2] two different arm FILES of one stack (the same worktree run twice) are still the same stack."""
    old2, _ = arm("old", frozen, "A")        # same fork pins as base OLD; its own worktree and HEAD
    r = compare(base_arms["old"], old2, frozen)
    _roster_refusal(r)   # equal fork gitlinks even though the heads differ


# --------------------------------------------------------------------------------------------- roster / sha / empty
def test_a_missing_phase_is_rc_2(base_arms, frozen, make_world, tmp_path):
    """[roster] spec: 'request present (the exact roster)'. NEW ran only phase max1: rc 2, the missing phase named."""
    w = make_world("new1", "B")
    out = tmp_path / "new1.json"
    assert S.run_phase(w, frozen, out, "max1").rc == 0
    r = compare(base_arms["old"], out, frozen)
    _roster_refusal(r)
    assert "max2" in r.out, r.out[-600:]


def test_a_request_sha_mismatch_is_rc_2_for_the_edited_prompt(base_arms, frozen_edited):
    """[roster] spec: 'rc 2 on a roster / request-sha mismatch'. Both arms ran the frozen requests; the requests file given to
    compare has A1's prompt edited (same ids, different sha)."""
    r = compare(base_arms["old"], base_arms["new"], frozen_edited)
    _roster_refusal(r)
    assert "request" in r.out.lower(), r.out[-600:]


def test_arms_recorded_against_different_requests_do_not_compare(base_arms, frozen, frozen_edited, arm):
    """[roster] NEW ran the edited requests, OLD the original: whichever requests file compare is given, one arm mismatches."""
    new, _ = arm("new", frozen_edited, "B", prompts=[dict(S.PROMPTS[0], text=S.PROMPTS[0]["text"] + " Be brief."), S.PROMPTS[1]])
    _roster_refusal(compare(base_arms["old"], new, frozen))
    _roster_refusal(compare(base_arms["old"], new, frozen_edited))


def test_an_extra_fixture_in_one_arm_is_refused_rc_2(base_arms, frozen_no_a7, arm):
    """[roster] NEW's arm file was recorded against a roster with A7; the requests file given has none: rc 2."""
    r = compare(base_arms["old"], base_arms["new"], frozen_no_a7)
    _roster_refusal(r)


def _emptied(src, dst):
    """The same file with every list / object value emptied (scalars kept): an arm (or request set) holding nothing."""
    doc = json.loads(src.read_text())
    doc = {k: ([] if isinstance(v, list) else ({} if isinstance(v, dict) else v)) for k, v in doc.items()} if isinstance(doc, dict) else []
    dst.write_text(json.dumps(doc))
    return dst


def test_an_empty_set_is_rc_2_never_a_vacuous_pass(base_arms, frozen, tmp_path):
    """[vacuity] spec: 'rc 2 on ... an empty set'. Arm files holding no fixture against the real roster -> rc 2; arm files plus a
    requests file all emptied -> still rc 2, never 0 (zero fixtures identical is not 'every fixture identical')."""
    e_old, e_new = _emptied(base_arms["old"], tmp_path / "e-old.json"), _emptied(base_arms["new"], tmp_path / "e-new.json")
    e_req = _emptied(frozen, tmp_path / "e-req.json")
    _roster_refusal(compare(e_old, e_new, frozen))
    _roster_refusal(compare(e_old, e_new, e_req))


# --------------------------------------------------------------------------------------------- P4: the roster guard
def test_a_roster_without_the_a7_fixture_cannot_pass_P4(frozen_no_a7, arm, corpus, tmp_path):
    """[P4] spec v1.2: 'a roster missing any pre-registered fixture kind / length / session' -> rc 2. A roster frozen without the
    A7 prompt is refused either at freeze (REFUSED, no out) or, if frozen, by compare (rc 2 naming A7) on two arms that ran it."""
    r, out = do_freeze(tmp_path, corpus, S.PROMPTS[:1], "noa7-direct")
    if r.rc != 0:
        assert r.rc == 2 and "REFUSED:" in r.out and not out.exists()
        return
    old, _ = arm("old", frozen_no_a7, "A", prompts=S.PROMPTS[:1])
    new, _ = arm("new", frozen_no_a7, "B", prompts=S.PROMPTS[:1])
    c = compare(old, new, frozen_no_a7)
    _roster_refusal(c)
    assert "A7" in c.out, f"the missing pre-registered kind is not named:\n{c.out[-600:]}"
