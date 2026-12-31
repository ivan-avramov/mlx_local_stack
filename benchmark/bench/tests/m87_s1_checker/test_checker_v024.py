"""Checker tests, delivery 7, amended in delivery 8 to spec v0.2.5 / v0.2.6: the exact bound with the worker's retained history
rendering, its no-tokenizer behaviour (REFUSED, no prompt-only fallback), the label, the retention rendering identity.
Mocked: the implementer's fake world and fake tokenizer. Classes: [I] invariant, [N] new behaviour, [D] defect.
"""
from __future__ import annotations

import json

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests.m87_s1_checker.test_checker_round2 import world, runs, _set_boundary  # noqa: F401
from bench.tests.m87_s1_checker.test_checker_served import recs, verdict, rows


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def cmp(world, rr, tok="fake"):
    return MS.compare(rr, *ctx(world), tokenizer=S.FakeTok() if tok == "fake" else tok, source_reader=world["source_reader"])


def hist_for(world, rr, arm="new1", k=1):
    sdoc, _, ids, _, _, _ = ctx(world)
    by = MS.rows_of(rr[arm])[k]
    return sdoc, ids, by, MS.history_renderings(sdoc, ids, by, S.FakeTok(), sdoc.get("template_kwargs"))


# [N] v0.2.5: a reply with tool calls or an empty content has no retained rendering (the worker retains none); every other served
# request has one
def test_renderings_exist_exactly_for_replies_the_worker_retains(world, runs):
    sdoc, ids, by, h = hist_for(world, recs(runs))
    want = set()
    for f in sdoc["requests"]:
        r = by.get(f["id"])
        if f["kind"] == "cancel" or not r or not isinstance(r.get("reply"), dict):
            continue
        rep = r["reply"]
        if not rep.get("tool_calls") and (rep.get("content") or "").strip("\n").strip():
            want.add(f["id"])
    assert set(h) == want
    assert any((by[f["id"]].get("reply") or {}).get("tool_calls") for f in sdoc["requests"] if f["id"] in by)   # the case exists
    assert all(len(h[i]) > 0 for i in h)


def test_clean_run_passes_with_the_tokenizer_and_is_refused_without_it(world, runs):
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    ok = cmp(world, recs(runs))
    assert ok["overall"] == "PASS" and ok["exact_bound"]["history_rendering"] is True
    # v0.2.5: no tokenizer -> REFUSED (every check INCONCLUSIVE, the reason recorded), never a prompt-only verdict
    no = MS.compare(recs(runs), sdoc, ssha, ids, isha, proof, psha, source_reader=world["source_reader"])
    assert no["overall"] == "REFUSED" and no["refused"]
    assert all(c["verdict"] == "INCONCLUSIVE" for c in no["checks"].values())


# [I] the bound with the rendering is never below the prompt-only bound and never beyond the overlap with a rendering
def test_history_bound_never_below_prompt_only_and_never_beyond_the_rendering(world, runs):
    sdoc, ids, by, h = hist_for(world, recs(runs))
    plain = MS.exact_hi(sdoc, ids, by)
    full = MS.exact_hi(sdoc, ids, by, h)
    seen = []
    for f in sdoc["requests"]:
        rid = f["id"]
        assert full[rid][0] >= plain[rid][0]
        tid = MS.sent_ids(f, ids, by[rid])
        cap = max([MS.lcp(tid, h[g]) for g, _ in seen if g in h] + [0])
        cap = max(cap, plain[rid][0] - MS.HI_SLACK)
        assert full[rid][0] <= cap + MS.HI_SLACK, (rid, full[rid], cap)
        seen.append((rid, tid))


# [I] stale KV still FAILs: a boundary one past the exact bound, on the edit turn and two continuation turns
def test_stale_boundaries_still_fail_with_the_history_bound(world, runs):
    base = recs(runs)
    sdoc, ids, by, h = hist_for(world, base)
    full = MS.exact_hi(sdoc, ids, by, h)
    for rid in ("edit/E/t3", "alt/A/t2", "branch/F/t3"):
        hi = full[rid][0]
        ok = recs(runs)
        _set_boundary(world, ok, "new1", rid, hi, route="live")
        v_ok = cmp(world, ok)
        assert v_ok["overall"] != "REFUSED", v_ok.get("refused")
        assert not any(rid in x and "stale" in x for x in v_ok["checks"]["expectations_new1"]["fail"]), rid
        bad = recs(runs)
        _set_boundary(world, bad, "new1", rid, hi + 1, route="live")
        v_bad = cmp(world, bad)["checks"]["expectations_new1"]
        assert v_bad["verdict"] == "FAIL" and any(rid in x and "stale" in x for x in v_bad["fail"]), (rid, v_bad["fail"][:3])


def test_edit_turn_bound_is_unchanged_by_the_history_rendering(world, runs):
    sdoc, ids, by, h = hist_for(world, recs(runs))
    assert MS.exact_hi(sdoc, ids, by, h)["edit/E/t3"] == MS.exact_hi(sdoc, ids, by)["edit/E/t3"]


# [I] a tokenizer that does not reproduce the sent ids: REFUSED (no fallback), reason recorded (F15, resolved by v0.2.5)
def test_a_wrong_tokenizer_is_refused_not_judged(world, runs):
    class Wrong(S.FakeTok):
        def apply_chat_template(self, *a, **k):
            return [1, 2, 3]
    v = cmp(world, recs(runs), tok=Wrong())
    assert v["overall"] == "REFUSED" and v["refused"]


# F15 on the real rule: a continuation that restores at the full-rule bound is judged (never a false candidate FAIL, because
# there is no prompt-only fallback any more); without a tokenizer nothing is judged
def test_f15_a_legitimate_continuation_is_not_a_candidate_fail_and_no_tokenizer_judges_nothing(world, runs):
    base = recs(runs)
    sdoc, ids, by, h = hist_for(world, base)
    plain = MS.exact_hi(sdoc, ids, by)
    full = MS.exact_hi(sdoc, ids, by, h)
    gaps = [r["id"] for r in sdoc["requests"] if full[r["id"]][0] > plain[r["id"]][0] and r["id"] != "edit/E/t3"]
    if not gaps:
        pytest.skip("the fake template leaves no gap between the two bounds")
    rid = gaps[0]
    legit = recs(runs)
    _set_boundary(world, legit, "new1", rid, full[rid][0], route="live")
    v = cmp(world, legit)
    assert v["overall"] != "REFUSED" and not any(rid in x and "stale" in x for x in v["checks"]["expectations_new1"]["fail"])
    sdoc_, ssha, ids_, isha, proof, psha = ctx(world)
    none = MS.compare(legit, sdoc_, ssha, ids_, isha, proof, psha, source_reader=world["source_reader"])
    assert none["overall"] == "REFUSED" and all(c["verdict"] == "INCONCLUSIVE" for c in none["checks"].values())


# ---- I3 roster: the pure parts
def test_media_check_helpers_exist():
    for name in ("MEDIA_CONFIG_KEYS", "CAP_WINDOW_SEEDS", "CAP_WINDOW_TRIES"):
        assert hasattr(MS, name), name
    assert set(MS.CAP_WINDOW_SEEDS) == {"A", "B", "C"} and len(set(MS.CAP_WINDOW_SEEDS.values())) == 3
