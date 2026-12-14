"""Checker tests for M86 W4 C1 delivery 1 (written from spec v0.4; behaviour, not source structure). Mocked only.

Class tags in each docstring: [defect] reproduces a defect, [invariant] preserves an invariant, [new] exercises specified
behaviour the implementer's tests do not assert."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "spikes"))
import m86_w4_c1_drift as D  # noqa: E402
import m86_w4_c1_identity as A  # noqa: E402

from bench import m86_w4_c1 as C1  # noqa: E402

T = 65536
K = 3
LAYERS = 3


def recs(firsts, route_of, P, native=True):
    out = []
    for f in firsts:
        for layer in range(LAYERS):
            r, p = route_of(f)
            out.append([f, layer, p, r, f - P])
        if native:
            out.append([f, LAYERS, None, "native:verify", f - P])
    return out


def vt_route(f):
    return ("d2_verify", "m72_exact") if f < T else ("mma", "m72_v1")


def x_route(f):
    return ("d2_verify", "m72_exact")


def item(P, firsts, route_of, ids, term="stop"):
    return {"prompt_tokens": P, "prompt_ids_sha256": "s", "ids": ids, "termination": term, "trace": recs(firsts, route_of, P)}


# --------------------------------------------------------------------------------------------------- C1a rule (1)
@pytest.mark.parametrize("first,route,policy,bad", [
    (T - 1, "d2_verify", "m72_exact", False), (T, "mma", "m72_v1", False), (T + 1, "mma", "m72_v1", False),
    (T - 1, "mma", "m72_v1", True), (T, "d2_verify", "m72_exact", True), (T, "mma", "m72_exact", True)])
def test_m1_gate_edges(first, route, policy, bad):
    """[new] rule (1) at T-1 / T / T+1: route and policy must be the gate's for lengths[0]."""
    P = T - 64
    v = {"prompt_tokens": P, "prompt_ids_sha256": "s", "ids": [1] * 400, "termination": "stop",
         "trace": [[first, 0, policy, route, first - P]]}
    x = {"prompt_tokens": P, "prompt_ids_sha256": "s", "ids": [1] * 400, "termination": "stop",
         "trace": [[first, 0, "m72_exact", "d2_verify", first - P]]}
    assert bool(A.check_item(v, x)["m1"]) is bad


def test_m1_exempt_routes_never_fail_rule_1():
    """[invariant] mode-independent routes on V_T at any length are listed, not checked."""
    P = T - 64
    tr = [[T - 5, 3, None, "native:verify", 1], [T + 5, 3, None, "native:verify", 1],
          [T + 8, 0, None, "per_query:k_gt_5", 1], [T + 11, 0, None, "per_query:gapped", 2]]
    v = {"prompt_tokens": P, "prompt_ids_sha256": "s", "ids": [1] * 10, "termination": "stop", "trace": tr}
    x = dict(v, trace=[])
    r = A.check_item(v, x)
    assert not r["m1"] and r["exempt"]["V_T"]


# --------------------------------------------------------------------------------------------------- C1a rule (2)
def _pair(div):
    P = T - 64
    firsts = [P + 1 + b * K for b in range(80)]
    n = next(f for f in firsts if f >= T) - P
    ids_x = list(range(1000, 1400))
    ids_v = list(ids_x)
    ids_v[div(n)] += 1
    return item(P, firsts, vt_route, ids_v), item(P, firsts, x_route, ids_x), n


def test_m2_divergence_one_token_before_the_cut_is_a_violation():
    """[new] the last token fixed before V_T's first gated >=T block must match."""
    v, x, n = _pair(lambda n: n - 1)
    assert A.check_item(v, x)["m2"] is not None


def test_m2_divergence_at_the_first_token_after_the_cut_is_allowed():
    """[new] the mixture may differ from the first token the V block decides."""
    v, x, n = _pair(lambda n: n)
    assert A.check_item(v, x)["m2"] is None


def test_m2_termination_reason_compared_when_no_v_block():
    """[new] no V_T >=T block: complete ids AND termination reason."""
    P = T - 5000
    firsts = [P + 1 + b * K for b in range(20)]
    v = item(P, firsts, vt_route, [5] * 50, term="stop")
    x = item(P, firsts, x_route, [5] * 50, term="length")
    assert A.check_item(v, x)["m2"] is not None


# --------------------------------------------------------------------------------------------------- C1a rule (3)
def test_m3_crossing_starts_at_first_query_length_T():
    """[new] X's block with lengths[0] == T crosses (V_T needs an mma block); T-1 does not."""
    P = T - 64
    ids = [7] * 400
    xs_cross = item(P, [T - 3, T], x_route, ids)
    xs_not = item(P, [T - 3, T - 1], x_route, ids)
    vt_no_mma = item(P, [T - 3, T - 1], lambda f: ("d2_verify", "m72_exact"), ids)
    assert A.check_item(vt_no_mma, xs_cross)["m3"]
    assert not A.check_item(vt_no_mma, xs_not)["m3"]


def test_m3_exempt_only_block_at_or_above_T_is_not_crossing():
    """[new] crossing needs a GATED X block >= T; a native/exempt record alone is not one."""
    P = T - 64
    x = {"prompt_tokens": P, "prompt_ids_sha256": "s", "ids": [1] * 10, "termination": "stop",
         "trace": [[T + 4, 3, None, "native:verify", 4], [T + 4, 0, None, "per_query:k_gt_5", 4]]}
    v = dict(x)
    assert not A.check_item(v, x)["crossing"]


# ----------------------------------------------------------------------------------------- C1a aggregate verdict
def ids_doc(n=3):
    return {"items": [{"id": f"i{k}"} for k in range(n)], "repeat_items": ["i0"]}


def runrec(arm, items, status="complete"):
    return {"arm": arm, "role": "main", "status": status, "items": items}


def good_items(n=3):
    P = T - 64
    firsts = [P + 1 + b * K for b in range(80)]
    ids = list(range(500))
    return ({f"i{k}": item(P, firsts, vt_route, ids) for k in range(n)},
            {f"i{k}": item(P, firsts, x_route, ids) for k in range(n)})


def runs_of(v, x, extra=None):
    d = {("vt", "main"): runrec("vt", v), ("x", "main"): runrec("x", x),
         ("vt", "repeat"): {"items": {"i0": v["i0"]}}}
    d.update(extra or {})
    return d


def test_check_pass_baseline():
    """[invariant] a faithful crossing on all items with a matching repeat control is PASS."""
    v, x = good_items()
    assert A.check(ids_doc(), runs_of(v, x))["verdict"] == "PASS"


def test_empty_traces_on_both_arms_are_not_a_pass():
    """[defect] an item whose V_T and X traces are both empty (the trace hook never engaged / wrong arm wiring) is checked
    against nothing: rule (1) has no records, X has no gated block so the item is 'not crossing', ids match -> vacuous PASS
    for a 65K prompt. Expected: incomplete evidence -> INCONCLUSIVE (spec: any part's evidence incomplete)."""
    v, x = good_items()
    for d in (v, x):
        for it in d.values():
            it["trace"] = []
    assert A.check(ids_doc(), runs_of(v, x))["verdict"] != "PASS"


def test_rerun_with_only_one_arm_recorded_still_requires_rerun():
    """[new] (2) violated, only V_T's rerun present -> RERUN_REQUIRED, never a verdict on one arm."""
    v, x = good_items()
    v["i1"]["ids"] = [-1] + v["i1"]["ids"][1:]
    res = A.check(ids_doc(), runs_of(v, x, {("vt", "rerun"): {"items": {"i1": v["i1"]}}}))
    assert res["verdict"] == "RERUN_REQUIRED" and res["rerun_required"] == ["i1"]


def test_rerun_not_reproduced_is_inconclusive_and_reproduced_is_fail():
    """[new] spec: (2) not reproduced -> INCONCLUSIVE; reproduced -> FAIL."""
    v, x = good_items()
    v["i1"]["ids"] = [-1] + v["i1"]["ids"][1:]
    gv, gx = good_items()
    ok = {("vt", "rerun"): {"items": {"i1": gv["i1"]}}, ("x", "rerun"): {"items": {"i1": gx["i1"]}}}
    bad = {("vt", "rerun"): {"items": {"i1": v["i1"]}}, ("x", "rerun"): {"items": {"i1": x["i1"]}}}
    assert A.check(ids_doc(), runs_of(v, x, ok))["verdict"] == "INCONCLUSIVE"
    assert A.check(ids_doc(), runs_of(v, x, bad))["verdict"] == "FAIL"


def test_m1_violation_is_fail_even_with_repeat_mismatch():
    """[new] FAIL outranks the instability INCONCLUSIVE."""
    v, x = good_items()
    v["i2"]["trace"][0][3] = "mma"
    v["i2"]["trace"][0][2] = "m72_v1"
    rep = {"items": {"i0": dict(v["i0"], ids=[9, 9])}}
    res = A.check(ids_doc(), runs_of(v, x, {("vt", "repeat"): rep}))
    assert res["verdict"] == "FAIL" and res["inconclusive"]


# ------------------------------------------------------------------------------------------------------- C1c
def log(n, R, boundary=None, prompt_end=None):
    s = f"DEBUG Prompt-end retention: canonical assistant turn prefilled ({n} tokens); retiring at {R}.\n"
    if boundary is not None:
        s += (f"INFO Prompt-end retention: retired at {R} (boundary {boundary}, prompt_end {prompt_end}, canonical {R - boundary},"
              " anchor None).\n")
    return s


def turns(cached, pt2=T + 120, gates=None):
    t1 = {"prompt_tokens": T - 64, "cached_tokens": 0, "crossed_vt": True}
    t2 = {"prompt_tokens": pt2, "cached_tokens": cached, "route_delta": gates or {"gate:v1": 40, "mma": 40}}
    return t1, t2


B, N = T - 64 - 5, 219
R = B + N


@pytest.mark.parametrize("cached,ok", [(R - 16, True), (R, True), (R - 17, False), (R + 1, False), (0, False)])
def test_c1c_reuse_window_edges(cached, ok):
    """[new] turn 2 cached_tokens in [R-16, R]."""
    R_ = B + N
    t1, t2 = turns(cached)
    r = C1.c1c_session_check(t1, t2, log(N, R_, B, T - 64))
    assert r["as_expected"] is ok


def test_c1c_retained_length_must_be_boundary_plus_canonical():
    """[new] the INFO line's boundary + canonical must equal R."""
    t1, t2 = turns(B + N)
    bad = log(N, B + N, B, T - 64).replace(f"canonical {N},", f"canonical {N + 7},")
    assert not C1.c1c_session_check(t1, t2, bad)["as_expected"]


def test_c1c_boundary_beyond_prompt_end_means_generated_token_retained():
    """[new] boundary > prompt end -> a generated token retained -> not as expected."""
    t1, t2 = turns(B + N)
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, T - 60, T - 64))["as_expected"]


def test_c1c_missing_info_line_is_not_a_pass():
    """[new] spec: retained length = the recorded boundary + canonical length. With only the DEBUG canonical line the
    boundary is unknown, so the equation cannot be shown; the candidate reports as_expected (contested: the designer's
    settled call reads only the 'retiring at R.' line)."""
    t1, t2 = turns(B + N)
    assert not C1.c1c_session_check(t1, t2, log(N, B + N))["as_expected"]


def test_c1c_route_below_T_needs_exact_and_above_T_needs_v():
    """[new] route by the implied first query length."""
    t1, t2 = turns(B + N, pt2=T - 500, gates={"gate:v1": 3})
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]
    # withdrawn (delivery 2): a gate-only delta {"gate:exact": 3} at T-500 cannot come from the shipped worker (verify_lengths
    # counts d2_verify / per_query:short after gate:exact) and turn 2 must now sit at >= T + 64.
    t1, t2 = turns(B + N, pt2=T + 500, gates={"gate:exact": 1, "gate:v1": 3})
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]


def test_c1c_two_canonical_lines_in_one_window_not_accepted():
    """[invariant] sessions must not share a log window (strict sequence): two retention lines -> not as expected."""
    t1, t2 = turns(B + N)
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64) * 2)["as_expected"]


# ------------------------------------------------------------------------------------------------ verdict
def parts(**over):
    p = {"C1a": {"verdict": "PASS", "fail": [], "inconclusive": []},
         "C1b": {"inconclusive": [], "quality_non_pass": [], "decision_pass": True, "vt_floors_met": True, "descriptive": {}},
         "C1c": {"outcome": {"verdict": "AS_EXPECTED"}},
         "C1d": {"verdict": "PASS", "fail": [], "inconclusive": [], "descriptive": {}}}
    p.update(over)
    return p


def test_verdict_precedence_fail_inconclusive_quality_pass():
    """[new] FAIL > INCONCLUSIVE > quality non-pass > PASS, every reason kept."""
    assert C1.c1_verdict(parts())["overall"] == "PASS"
    qnp = {"inconclusive": [], "quality_non_pass": ["loss"], "decision_pass": False, "vt_floors_met": True}
    assert C1.c1_verdict(parts(C1b=qnp))["overall"] == "QUALITY_NON_PASS"
    assert C1.c1_verdict(parts(C1b=qnp, C1c={"outcome": {"verdict": "NOT_AS_EXPECTED"}}))["overall"] == "INCONCLUSIVE"
    r = C1.c1_verdict(parts(C1b=qnp, C1c={"outcome": {"verdict": "NOT_AS_EXPECTED"}},
                            C1d={"verdict": "FAIL", "fail": ["x"], "inconclusive": []}))
    assert r["overall"] == "FAIL" and r["quality_non_pass"] and r["inconclusive"]


def test_verdict_b_without_decision_pass_never_silently_passes():
    """[invariant] C1b record neither inconclusive nor quality-flagged but decision not PASS -> not PASS."""
    b = {"inconclusive": [], "quality_non_pass": [], "decision_pass": False, "vt_floors_met": True, "decision": {"verdict": "UNDECIDED"}}
    assert C1.c1_verdict(parts(C1b=b))["overall"] != "PASS"


# ------------------------------------------------------------------------------------------------------- C1d
def test_partition_edges_by_block_start():
    """[new] block starting at T-1 is below T (even when its rows end above), at T is above."""
    rows = [{"first": T - 1, "t_eff": T + 1}, {"first": T, "t_eff": T}]
    below, above = D.partition(rows)
    assert below == [rows[0]] and above == [rows[1]]


@pytest.mark.parametrize("below,above,rows,want", [
    (127, 300, 427, "below_short"), (128, 127, 255, "above_short"), (128, 272, 399, "above_short"),
    (128, 272, 400, "ok")])
def test_fixture_status_edges(below, above, rows, want):
    """[new] 128 per side mandatory below, 400 rows total."""
    assert D.fixture_status({"below": below, "above": above, "rows": rows}) == want


def _fx(fid="f0"):
    rows = [{"block": b, "first": 65000 + b * 3, "slot": j, "t_eff": 65000 + b * 3 + j, "eq_vt_x": True, "eq_v_x": False,
             "kl_vt_x": 0.01, "kl_v_x": 0.01, "kl_viso_x": 0.01} for b in range(200) for j in range(3)]
    routes = [{"block": r["block"], "first": r["first"],
               "routes": {"VT": ({"gate:exact": 3, "d2_verify": 3} if r["first"] < T else {"gate:v1": 3, "mma": 3})}}
              for r in rows[::3]]
    return ({"fixture": fid, "status": "ok", "counts": {}},
            {"fixture": fid, "rows": rows, "block_routes": routes, "prefill_identical": True})


def test_analyze_pass_baseline():
    """[invariant] four clean fixtures pass (kept so the next two tests are meaningful)."""
    fr = [_fx(f"f{i}") for i in range(4)]
    assert D.analyze({"fixtures": [f for f, _ in fr]}, {"status": "complete", "fixtures": [r for _, r in fr]})["verdict"] == "PASS"


def test_analyze_with_no_fixtures_is_not_a_pass():
    """[defect] zero fixtures supplied -> no below-T row was ever compared; the spec's mandatory below-T evidence is absent.
    Expected INCONCLUSIVE (any part's evidence incomplete), not PASS."""
    assert D.analyze({"fixtures": []}, {"status": "complete", "fixtures": []})["verdict"] != "PASS"


def test_analyze_with_fewer_than_four_fixtures_is_not_a_pass():
    """[defect] the spec's C1d has 4 fixtures; a record with one is incomplete evidence, not PASS."""
    f, r = _fx()
    assert D.analyze({"fixtures": [f]}, {"status": "complete", "fixtures": [r]})["verdict"] != "PASS"


# ================================================================================================ delivery 2
# S1 -- route counters, not only gate counters
def test_s1_above_T_exact_verify_route_beside_v_counters_is_not_expected():
    """[new] first >= T: gate:v1 and mma, but also d2_verify in the delta -> not as expected (candidate 1 accepted it)."""
    t1, t2 = turns(B + N, gates={"gate:v1": 40, "mma": 40, "d2_verify": 2})
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]


def test_s1_above_T_gate_v1_without_mma_is_not_expected():
    """[new] gate:v1 alone (no mma route counted) is not a V block."""
    t1, t2 = turns(B + N, gates={"gate:v1": 40})
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]


def test_s1_above_T_full_v_delta_is_expected():
    """[invariant] the shipped-worker delta for a >= T turn 2 passes."""
    t1, t2 = turns(B + N, gates={"gate:v1": 40, "mma": 40})
    assert C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]


# S2 -- turn 1 must cross
def test_s2_non_crossing_turn_1_is_not_expected():
    """[new] a turn 1 whose V_T delta is not crossed_vt does not exercise the mixture."""
    t1, t2 = turns(B + N)
    t1["crossed_vt"] = False
    assert not C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"]


# GLM -- turn 2 at >= T + 64
@pytest.mark.parametrize("pt2,ok", [(T + 63, False), (T + 64, True), (T + 65, True)])
def test_glm_turn_2_placement_edge(pt2, ok):
    """[new] served turn-2 prompt must be >= T + 64."""
    t1, t2 = turns(B + N, pt2=pt2)
    assert C1.c1c_session_check(t1, t2, log(N, B + N, B, T - 64))["as_expected"] is ok


# S3 -- attribution
def test_s3_attribution_needs_exactly_one_retired_line_per_window():
    """[new] 0 or 2 INFO retired lines in a turn's window -> a problem; exactly 1 -> none."""
    one = log(N, B + N, B, T - 64)
    assert C1.attribution_problems("t", one) == []
    assert C1.attribution_problems("t", "")
    assert C1.attribution_problems("t", one + one)


def test_s3_stray_retention_lines_outside_windows_are_reported():
    """[new] a retention line outside every turn window is unattributable."""
    assert C1.stray_problems("x", "") == []
    assert C1.stray_problems("x", log(N, B + N, B, T - 64))


def test_s3_late_retirement_is_waited_for(tmp_path):
    """[new] wait_retirement returns True once the INFO line lands within the bound, False when it never does."""
    p = tmp_path / "w.log"
    p.write_text("")
    assert C1.wait_retirement(p, 0, 0.2) is False
    p.write_text(log(N, B + N, B, T - 64))
    assert C1.wait_retirement(p, 0, 0.5) is True


# S4 -- instrument problem on a rerun
def test_s4_instrument_problem_on_rerun_is_inconclusive_not_fail():
    """[new] (2) violated on main; both reruns have an empty trace (invalid) and the same differing ids: candidate 1 reported
    a reproduced FAIL; the rerun shows nothing -> INCONCLUSIVE."""
    v, x = good_items()
    v["i1"]["ids"] = [-1] + v["i1"]["ids"][1:]
    rv = dict(v["i1"], trace=[])
    rx = dict(x["i1"], trace=[])
    res = A.check(ids_doc(), runs_of(v, x, {("vt", "rerun"): {"items": {"i1": rv}}, ("x", "rerun"): {"items": {"i1": rx}}}))
    assert res["verdict"] == "INCONCLUSIVE"


# S6 -- missing rows against the replay schedule
def _sched_fx(drop_rows=0, fid="f0", P=T - 256, n_cont=600):
    fx = {"fixture": fid, "status": "ok", "counts": {}, "prompt_ids": list(range(P)), "continuation": list(range(n_cont))}
    rows, routes = [], []
    for b in range(n_cont // K):
        first = P + b * K
        routes.append({"block": b, "first": first,
                       "routes": {"VT": ({"gate:exact": 3, "d2_verify": 3} if first < T else {"gate:v1": 3, "mma": 3})}})
        for j in range(K):
            rows.append({"block": b, "first": first, "slot": j, "t_eff": first + j, "eq_vt_x": True, "eq_v_x": False,
                         "eq_xp_x": True, "kl_vt_x": 0.01, "kl_v_x": 0.01, "kl_viso_x": 0.01})
    if drop_rows:
        rows = rows[:-drop_rows]
    return fx, {"fixture": fid, "prompt_tokens": P, "rows": rows, "block_routes": routes, "prefill_identical": True,
                "probe_cache": D.PROBE_CACHE}


def _analyze(drop):
    fr = [_sched_fx(drop if i == 0 else 0, f"f{i}") for i in range(4)]
    return D.analyze({"fixtures": [f for f, _ in fr]}, {"status": "complete", "fixtures": [r for _, r in fr]})


def test_s6_full_schedule_passes():
    """[invariant] a complete run against the frozen schedule passes."""
    assert _analyze(0)["verdict"] == "PASS"


def test_s6_rows_missing_from_the_schedule_are_inconclusive_not_a_shortfall():
    """[new] 30 above-T rows missing from the run: candidate 1 reported only a descriptive shortfall and PASS."""
    assert _analyze(30)["verdict"] == "INCONCLUSIVE"
