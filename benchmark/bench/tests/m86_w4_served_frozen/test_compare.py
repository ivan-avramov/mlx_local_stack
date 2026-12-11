"""compare: A1-A4 verdicts from three arm receipts produced by `run` against the fake stack (spec §Acceptance).

Receipts come from real `run` invocations (so the receipt schema is the implementer's), never hand-built.
Classes in brackets: [new] new behaviour, [inv] invariant, [fix] failure the spec fixes.
"""
import json

import pytest

from . import support as S
from .test_run import OK_ENV, go


def guess_compare_argv(receipts, out):
    """GUESS: `compare --receipt X=F --receipt V=F --receipt VT=F --out VERDICT.json`. Exit 0 whenever a verdict was produced
    (PASS / FAIL / INCONCLUSIVE are results, not errors); nonzero + no VERDICT file on any refusal."""
    argv = ["compare", "--out", out]
    for a, p in receipts.items():
        argv += ["--receipt", f"{a}={p}"]
    return argv


def status(verdict, check):
    """GUESS: verdict.json = {"A1": {"status": "PASS"|"FAIL"|"INCONCLUSIVE", ...}, "A2": ..., "A3": ..., "A4": ...}."""
    return json.loads(verdict.read_text())[check]["status"]


@pytest.fixture(scope="module")
def base_arms(frozen, tmp_path_factory):
    d = tmp_path_factory.mktemp("basearms")
    out = {}
    for arm in ("X", "V"):
        st = S.FakeStack(arm)
        try:
            r, p = go(arm, st, frozen, d, name=f"{arm}.json")
            assert r.returncode == 0, r.stderr
            out[arm] = p
        finally:
            st.close()
    return out


@pytest.fixture
def pipeline(base_arms, frozen, stacks, tmp_path):
    def run(vt=None, x=None):
        rec = dict(base_arms)
        stacks_ = {}
        if x is not None:
            stx = stacks("X", **x)
            r, p = go("X", stx, frozen, tmp_path, name="X2.json")
            assert r.returncode == 0, r.stderr
            rec["X"], stacks_["X"] = p, stx
        stv = stacks("VT", **(vt or {}))
        r, p = go("VT", stv, frozen, tmp_path, name="VT.json")
        assert r.returncode == 0, r.stderr
        rec["VT"], stacks_["VT"] = p, stv
        out = tmp_path / "verdict.json"
        c = S.run_module(guess_compare_argv(rec, out))
        return c, out, stacks_

    return run


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d2 test_compare_exit_codes_0_3_4_2 (exit 0 leg)")
def test_all_pass(pipeline):  # [new]
    c, out, _ = pipeline()
    assert c.returncode == 0, c.stderr
    assert {k: status(out, k) for k in ("A1", "A2", "A3", "A4")} == dict.fromkeys(("A1", "A2", "A3", "A4"), "PASS")


@pytest.mark.parametrize("knob", [{"route_below_mma": True}, {"route_above_d2": True}, {"reported_threshold": 0}],
                         ids=["mma-below-T", "d2_verify-above-T", "runtime-reports-wrong-threshold"])
@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d3 test_row6_* (A1 FAIL cases)")
def test_a1_fails_on_wrong_routes_or_runtime(pipeline, knob):  # [new]
    c, out, _ = pipeline(vt=knob)
    assert c.returncode == 0, c.stderr
    assert status(out, "A1") == "FAIL"


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d3 test_a2_fails_alone_when_a_below_t_digest_differs")
def test_a2_fail_when_below_T_digests_differ_with_stable_repeats(pipeline):  # [new]
    c, out, _ = pipeline(vt={"below_wrong": True})
    assert c.returncode == 0, c.stderr
    assert status(out, "A2") == "FAIL" and status(out, "A3") == "PASS"


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d3 test_a3_fails_alone_when_an_above_t_digest_differs")
def test_a3_fail_when_above_T_digests_differ_from_V(pipeline):  # [new]
    c, out, _ = pipeline(vt={"above_wrong": True})
    assert c.returncode == 0, c.stderr
    assert status(out, "A3") == "FAIL" and status(out, "A2") == "PASS"


@pytest.mark.parametrize("arm,bucket,check", [("VT", "k8", "A2"), ("VT", "s1k5", "A2"), ("VT", "k128", "A3"), ("X", "k32", "A2")])
@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d2 test_disagreeing_repeat_is_never_retried + test_compare_exit_codes_0_3_4_2")
def test_disagreeing_second_process_repeat_is_inconclusive_and_never_retried(pipeline, arm, bucket, check):  # [fix]
    knobs = {"unstable_bucket": bucket}
    c, out, st = pipeline(vt=knobs if arm == "VT" else None, x=knobs if arm == "X" else None)
    assert c.returncode == 0, c.stderr
    assert status(out, check) == "INCONCLUSIVE"        # never PASS, never FAIL
    seeds = [e["seed"] for e in st[arm].chat_log if e["bucket"] == bucket]
    assert len(seeds) == 2 and len(set(seeds)) == 1, "exactly one first pass + one repeat; the disagreement is not retried"
    assert st[arm].loads == 2


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d3 test_a4_fails_when_turn_two_holds_gate_exact")
def test_a4_fail_when_exact_gate_appears_on_the_reused_prefix_turn(pipeline):  # [new]
    c, out, _ = pipeline(vt={"a4_gate_exact": True})
    assert c.returncode == 0, c.stderr
    assert status(out, "A4") == "FAIL"
    assert status(out, "A1") == "PASS" and status(out, "A2") == "PASS"


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d2 test_compare_exit_codes_0_3_4_2 (exit 2 leg) and d3 test_row9_*")
def test_compare_refuses_an_incomplete_receipt(base_arms, frozen, stacks, tmp_path):  # [fix] aborted attempt: no verdict
    st = stacks("VT", malformed_on=3)
    r, p = go("VT", st, frozen, tmp_path, name="VT.json")
    assert r.returncode != 0
    out = tmp_path / "verdict.json"
    c = S.run_module(guess_compare_argv({**base_arms, "VT": p}, out))
    assert c.returncode != 0 and not out.exists()


@pytest.mark.skip(reason="RETIRED (delivery 3): replaced by d2 test_arm_record_refused_by_compare_when_filed_under_another_arm")
def test_compare_refuses_a_receipt_filed_under_the_wrong_arm(base_arms, tmp_path):  # [inv] the receipt names its arm
    out = tmp_path / "verdict.json"
    c = S.run_module(guess_compare_argv({"X": base_arms["X"], "V": base_arms["V"], "VT": base_arms["V"]}, out))
    assert c.returncode != 0 and not out.exists()
