"""Checker tests, delivery 4: the token-parity rule (a row whose worker prompt_tokens differs from the driver's templated length
makes every check that consumes the row INCONCLUSIVE, never PASS and never FAIL, both numbers reported). Classes: [I] invariant,
[N] new behaviour.
"""
from __future__ import annotations

import pytest

from bench import m87_s1_served as MS
from bench.tests.m87_s1_checker.test_checker_round2 import world, runs, _set_boundary  # noqa: F401
from bench.tests.m87_s1_checker.test_checker_served import recs, verdict, rows


def skew(rr, arm, rid, proc=1, d=1):
    for p in rr[arm]["processes"]:
        if p["process"] == proc:
            for r in p["rows"]:
                if r["id"] == rid:
                    r["prompt_tokens"] += d


def test_clean_runs_have_no_parity_report(world, runs):
    v = verdict(world, recs(runs))
    assert v["overall"] == "PASS" and v["token_parity"] == []


# [I] a mismatch on ANY single non-cancel row of any of the arms, either direction, is never PASS and never FAIL
@pytest.mark.parametrize("arm", ["old", "new1", "new4"])
@pytest.mark.parametrize("d", [1, -1])
def test_a_mismatch_on_any_row_is_inconclusive_never_pass_never_fail(world, runs, arm, d):
    bad = []
    for req in world["schedule_doc"]["requests"]:
        if req["kind"] == "cancel":
            continue
        rr = recs(runs)
        skew(rr, arm, req["id"], 1, d)
        v = verdict(world, rr)
        if v["overall"] != "INCONCLUSIVE" or not v["token_parity"]:
            bad.append((req["id"], v["overall"]))
    assert not bad, bad


def test_both_numbers_are_reported(world, runs):
    rr = recs(runs)
    skew(rr, "new2", "edit/E/t2", 2, 5)
    v = verdict(world, rr)
    e = next(x for x in v["token_parity"] if x["request"] == "edit/E/t2")
    assert e["arm"] == "new2" and e["worker"] == e["templated"] + 5
    assert any(str(e["worker"]) in s and str(e["templated"]) in s for s in v["checks"]["expectations_new2"]["inconclusive"])


# [I] a mismatch does not hide a FAIL that does not consume that row
def test_an_independent_fail_stands(world, runs):
    rr = recs(runs)
    skew(rr, "new2", "edit/E/t2", 1, 3)
    for r in rows(rr["new2"], "tool/D/t1"):
        r["identity"]["content_sha256"] = "9" * 64
        r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    assert verdict(world, rr)["overall"] == "FAIL"


def test_a_mismatch_in_one_case_does_not_blind_the_other_cases(world, runs):
    rr = recs(runs)
    skew(rr, "new1", "pressure/R/t1", 1, 2)
    r = rows(rr["new1"], "alt/A/t2")
    for row in r:
        row["route"]["route"] = "cold"
        row["route"]["restored_tokens"] = 0
        row["partition"] = [0, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        f = next(q for q in world["schedule_doc"]["requests"] if q["id"] == "alt/A/t2")
        tid = list(world["ids"]["alt/A/t2"][: f["fixed_len"]]) + row["prompt_ids_tail"]
        row["prefix_fingerprint"] = MS.fingerprint(tid, 0)
        row["cached_tokens"] = 0
    v = verdict(world, rr)
    assert v["checks"]["expectations_new1"]["verdict"] == "FAIL"
    assert any("alt/A/t2" in s for s in v["checks"]["expectations_new1"]["fail"])


def test_bypass_still_voids_with_a_mismatch(world, runs):
    rr = recs(runs)
    skew(rr, "new1", "edit/E/t2", 1, 1)
    rows(rr["new4"], "branch/F/t2")[0]["route"]["route"] = "bypass"
    assert verdict(world, rr)["overall"] == "VOID"


def test_old_mismatch_leaves_rule_a_alone(world, runs):
    rr = recs(runs)
    skew(rr, "old", "edit/E/t2", 1, 1)
    v = verdict(world, rr)
    assert v["checks"]["c_new1"]["verdict"] == "INCONCLUSIVE" and v["checks"]["a_new1"]["verdict"] == "PASS"


# [N] the cancelled stream has no usage: parity is borrowed from the retry (same ids) and lost when the retry mismatches
def test_cancelled_row_parity_follows_the_retry(world, runs):
    rr = recs(runs)
    skew(rr, "new1", "cancel/C/t2r", 1, 2)
    v = verdict(world, rr)
    assert v["overall"] == "INCONCLUSIVE"
    assert any(x["request"] == "cancel/C/t2" for x in v["token_parity"])


# [N] a coordinate-free violation on a mismatched row is reported INCONCLUSIVE (the adopted rule judges nothing on the row);
# the verdict must still not be PASS.
def test_a_route_violation_on_a_mismatched_row_is_not_a_pass(world, runs):
    rr = recs(runs)
    skew(rr, "new1", "alt/A/t2", 1, 1)
    for row in rows(rr["new1"], "alt/A/t2"):
        row["apc_memory"]["losses"] = [{"chat_boundary": 10, "reason": "rewound"}]       # a forbidden loss, coordinate-free
    v = verdict(world, rr)
    assert v["overall"] != "PASS"
    print("expectations_new1:", v["checks"]["expectations_new1"]["verdict"])
