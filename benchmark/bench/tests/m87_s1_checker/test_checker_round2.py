"""Checker tests, delivery 2 (fix round): the per-arm body building, the reworked expectation bounds, the reuse minimum and the
per-chat loss windows. Classes: [D] reproduces a defect, [I] invariant, [N] new behaviour.
"""
from __future__ import annotations

import json

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests.m87_s1_checker.test_checker_served import Recording, run, recs, verdict, rows  # noqa: F401


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87chk2")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def runs(world):
    root = world["root"] / "runs"
    root.mkdir()
    res = {}
    for arm in MS.ARMS:
        rc, path, live = run(world, arm, root)
        assert rc == 0, arm
        res[arm] = (json.loads(path.read_text()), live)
    return res


def test_table_dump(world):
    """Print the frozen bounds (for the report); asserts only that every cell is well formed."""
    for r in world["schedule_doc"]["requests"]:
        e = r["expect"]["new1"]
        assert e["lo"] <= e["hi"]
        print(r["id"], "fixed", r["fixed_len"], "lcp_any", r["lcp_any"], "lcp_src", r["lcp_source"], "lo", e["lo"],
              "hi", e["hi"], e["route"], "ncarry", len(r["carries"]))


# [D] the upper bound adds the reply spans even where every earlier request diverges INSIDE the fixed region (an edit
# before any carried reply): no reply can extend the match there, so the boundary cannot legitimately exceed lcp_any.
def test_upper_bound_is_tight_when_the_divergence_precedes_every_reply(world):
    wide = []
    for r in world["schedule_doc"]["requests"]:
        if r["source"] and r["carries"] and r["lcp_any"] < r["fixed_len"]:
            hi = r["expect"]["new1"]["hi"]
            if hi > r["lcp_any"] + MS.HI_SLACK:
                wide.append((r["id"], hi - r["lcp_any"]))
    assert not wide, f"upper bound admits a boundary past the edit point by (tokens): {wide}"


# [D] and the consequence at compare: a stale boundary beyond the edit point is expected, and not compared against old
def test_a_boundary_past_the_edit_point_is_not_expected(world, runs):
    req = next(r for r in world["schedule_doc"]["requests"] if r["id"] == "edit/E/t3")
    bad_b = req["lcp_any"] + 1000
    rr = recs(runs)
    for row in rows(rr["new1"], "edit/E/t3"):
        row["route"]["route"] = "live"
        row["route"]["restored_tokens"] = bad_b
        row["partition"] = [bad_b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        tid = list(world["ids"]["edit/E/t3"][: req["fixed_len"]]) + row["prompt_ids_tail"]
        row["prefix_fingerprint"] = MS.fingerprint(tid, bad_b)
        row["cached_tokens"] = bad_b
    v = verdict(world, rr)
    assert v["checks"]["expectations_new1"]["verdict"] == "FAIL", (v["overall"], v["checks"]["expectations_new1"])


def test_overall_verdict_of_that_stale_boundary(world, runs):
    """Documents the outcome (asserts it is not PASS): the stale-boundary row is 'reported, not compared' under (c)."""
    req = next(r for r in world["schedule_doc"]["requests"] if r["id"] == "edit/E/t3")
    bad_b = req["lcp_any"] + 1000
    rr = recs(runs)
    for row in rows(rr["new1"], "edit/E/t3"):
        row["route"]["route"] = "live"
        row["route"]["restored_tokens"] = bad_b
        row["partition"] = [bad_b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        tid = list(world["ids"]["edit/E/t3"][: req["fixed_len"]]) + row["prompt_ids_tail"]
        row["prefix_fingerprint"] = MS.fingerprint(tid, bad_b)
        row["cached_tokens"] = bad_b
    assert verdict(world, rr)["overall"] != "PASS"


# [I] a continuation served below the lower bound / a cold route on a must-reuse cell is still a FAIL
def test_a_wrong_route_or_low_boundary_fails_on_a_must_reuse_cell(world, runs):
    rr = recs(runs)
    for row in rows(rr["new1"], "alt/A/t2"):
        row["route"]["route"] = "cold"
        row["route"]["restored_tokens"] = 0
        row["partition"] = [0, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        tid = list(world["ids"]["alt/A/t2"][: world["schedule_doc"]["requests"][2]["fixed_len"]]) + row["prompt_ids_tail"]
        row["prefix_fingerprint"] = MS.fingerprint(tid, 0)
        row["cached_tokens"] = 0
    v = verdict(world, rr)
    assert v["checks"]["expectations_new1"]["verdict"] == "FAIL"
    assert v["overall"] != "PASS"


# [I] the reuse minimum: cold rows alone never PASS; exactly the minimum passes
def test_reuse_minimum_edge(world, runs, monkeypatch):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    proof, psha = MS.load_proof(world["proof"])
    n = len(MS.compare(recs(runs), sdoc, ssha, ids, isha, proof, psha)["checks"]["c_new1"]["items"])
    got = MS.compare(recs(runs), sdoc, ssha, ids, isha, proof, psha)["checks"]["c_new1"]
    reusing = sum(1 for k in got["items"].values() if k["verdict"] == "PASS")
    assert got["verdict"] == "PASS" and n > 0 and reusing >= MS.MIN_C_REUSE
    monkeypatch.setattr(MS, "MIN_C_REUSE", 10 ** 6)
    assert MS.compare(recs(runs), sdoc, ssha, ids, isha, proof, psha)["checks"]["c_new1"]["verdict"] == "INCONCLUSIVE"


# [I] an arm that serves a different reply makes later turns reported, never compared, never a PASS-by-omission
def test_a_diverged_first_reply_fails_turn_one_and_the_run(world, runs):
    rr = recs(runs)
    for row in rows(rr["new2"], "alt/A/t1"):
        row["identity"]["content_sha256"] = "9" * 64
        row["identity_sha256"] = MS.sha256_bytes(MS.canon(row["identity"]))
    v = verdict(world, rr)
    assert v["overall"] == "FAIL"


# [D] drift: a record whose sent body was not built from the arm's own replies refuses
def test_sent_body_tampering_refuses(world, runs):
    rr = recs(runs)
    rows(rr["new1"], "alt/A/t2")[0]["sent_body_sha256"] = "0" * 64
    with pytest.raises(MS.Refused):
        verdict(world, rr)


# ---- delivery 3: exact_hi probes
def _set_boundary(world, rr, arm, rid, b, route="apc"):
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == rid)
    for row in rows(rr[arm], rid):
        row["route"]["route"] = route
        row["route"]["restored_tokens"] = b
        row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        tid = list(world["ids"][rid][: f["fixed_len"]]) + row["prompt_ids_tail"]
        row["prefix_fingerprint"] = MS.fingerprint(tid, b)
        row["cached_tokens"] = b


# WITHDRAWN (delivery 4, designer's disposition of F12): `test_retry_after_cancel_cannot_restore_the_cancelled_requests_own_prompt`
# asserted that a retry restoring to just short of the cancelled prompt is stale. The cancelled slot is lost (its abnormal_exit
# loss stays required) but the interior checkpoints its prefill captured (e.g. the guarded prompt end) are legitimate sources
# for the retry, so that boundary is not stale. The test is removed, not skipped.


# [I] a boundary one past the exact bound fails, the bound itself passes
def test_exact_bound_edge_on_the_edit_turn(world, runs):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    hi = MS.exact_hi(sdoc, ids, MS.rows_of(recs(runs)["new1"])[1])["edit/E/t3"][0]
    ok = recs(runs)
    _set_boundary(world, ok, "new1", "edit/E/t3", hi, route="live")
    assert verdict(world, ok)["checks"]["expectations_new1"]["verdict"] == "PASS"
    bad = recs(runs)
    _set_boundary(world, bad, "new1", "edit/E/t3", hi + 1, route="live")
    assert verdict(world, bad)["checks"]["expectations_new1"]["verdict"] == "FAIL"


# [I] a source is always an earlier request of the same case
def test_sources_never_cross_cases(world, runs):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    for arm in ("new1", "new4"):
        for k in (1, 2):
            ex = MS.exact_hi(sdoc, ids, MS.rows_of(recs(runs)[arm])[k])
            assert all(src is None or src.split("/")[0] == rid.split("/")[0] for rid, (b, src) in ex.items())


# [I] completion_tokens at / beyond MAX_TOKENS, missing, negative or a cancelled row: the span is capped at MAX_TOKENS
@pytest.mark.parametrize("val,want", [(0, 0), (511, 511), (-1, "cap"), (None, "cap"), (10 ** 9, "cap")])
def test_generated_span_is_capped(val, want):
    # AMENDED in delivery 6 (spec v0.2.3 raises the reply budget): the cap is the budget constant MS.MAX_TOKENS, not 512.
    want = MS.MAX_TOKENS if want == "cap" else want
    assert MS.generated_span({"identity": {"completion_tokens": val}}) == want
    assert MS.generated_span({"identity": None}) == MS.MAX_TOKENS


# [I] the tool turn aborts, never serves a made-up result, when the first tool call is missing
def test_tool_turn_without_a_served_call_cannot_be_built(world):
    sdoc = world["schedule_doc"]
    t2 = next(r for r in sdoc["requests"] if r["id"] == "tool/D/t2")
    with pytest.raises(MS.Refused):
        MS.fill_body(t2["body"], {"tool/D/t1": {"content": "x", "reasoning": "y", "tool_calls": []}})
