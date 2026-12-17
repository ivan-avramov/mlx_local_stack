"""Checker tests, delivery 8 (spec v0.2.5 / v0.2.6): independent probes of the required-window rule, the compared-set controls
rule, and the gate's handling of rows with missing facts. Mocked (the implementer's fake world). Classes: [I] invariant,
[N] new behaviour, [D] defect probe.
"""
from __future__ import annotations

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests.m87_s1_checker.test_checker_round2 import world, runs, _set_boundary  # noqa: F401
from bench.tests.m87_s1_checker.test_checker_served import recs, verdict, rows


def win(kind):
    return S.FakeLive.win(kind, start=21 << 30, cache=1 << 30)


def row(kinds, *, route="live", restored=0, prefill=50, completion=10, **over):
    r = {"id": "r0", "prompt_tokens": 100, "frozen_prompt_tokens": 100,
         "route": {"route": route, "restored_tokens": restored, "prefill_tokens": prefill},
         "identity": {"completion_tokens": completion},
         "apc_memory": {"limit_bytes": MS.LIMIT_BYTES, "windows": [win(k) for k in kinds]}}
    r.update(over)
    return r


def gate(rows_):
    return MS.capacity_gate(rows_, limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1},
                            expected_requests=len(rows_))


FULL = ("admission", "prefill", "decode", "retire")
RESTORED = ("admission", "restore", "prefill", "decode", "retire")


# [N] a record omitting any required window never PASSes the gate, whichever window and whichever route facts
@pytest.mark.parametrize("kinds,over", [
    (("admission", "decode", "retire"), {}),                                   # no prefill window, prefill_tokens > 0
    (("admission", "prefill", "retire"), {}),                                  # no decode window, completion > 0
    (("admission", "prefill", "decode", "retire"), {"route": "apc", "restored": 40}),   # no restore window
    (("admission", "prefill", "decode"), {}),                                  # no retire
    (("prefill", "decode", "retire"), {}),                                     # no admission
    (("admission", "decode", "prefill", "retire"), {}),                        # out of order
    (("admission", "restore", "decode", "retire"), {"route": "apc", "restored": 40}),   # restore but no prefill
])
def test_an_omitted_required_window_never_passes(kinds, over):
    assert gate([row(kinds, **over)])["verdict"] in ("INCONCLUSIVE", "FAIL")
    assert gate([row(FULL if not over else RESTORED, **over)])["verdict"] == "PASS"          # the control passes


# [I] a FAIL elsewhere still dominates an INCONCLUSIVE row
def test_a_fail_dominates_an_incomplete_row():
    bad = row(FULL, id="r1")
    bad["apc_memory"]["windows"][1]["resident_bound"] = MS.LIMIT_BYTES + 1
    assert gate([row(("admission", "retire")), bad])["verdict"] == "FAIL"


# [D?] route facts absent: the windows the facts would require cannot be derived. A row with NO route / completion facts and
# only admission + retire is contiguous; does the gate PASS it?
def test_a_row_with_no_route_facts_and_no_work_windows_does_not_pass():
    r = row(("admission", "retire"))
    r.pop("route")
    r["identity"] = {}
    g = gate([r])
    assert g["verdict"] != "PASS", g


# [N] a count-mismatched row is not judged: INCONCLUSIVE, never FAIL even when its windows read over the limit
@pytest.mark.parametrize("served", [101, 99, None, True])
def test_a_count_mismatch_is_not_judged(served):
    r = row(FULL, prompt_tokens=served)
    r["apc_memory"]["windows"][1]["resident_bound"] = MS.LIMIT_BYTES * 2
    g = gate([r])
    assert g["verdict"] == "INCONCLUSIVE" and not g["fail"], g


# [I] a row's own frozen count missing: not judged
def test_a_row_without_a_frozen_count_is_not_judged():
    r = row(FULL)
    r.pop("frozen_prompt_tokens")
    assert gate([r])["verdict"] == "INCONCLUSIVE"


# ---- I2 rule (a): every required control is in the compared set
def test_every_required_control_lost_from_the_compared_set_blocks_pass(world, runs):
    sdoc = world["schedule_doc"]
    ctrl = MS.required_controls(sdoc, "new1")              # the frozen (a) set for new1, not every new4 control
    assert ctrl
    base = verdict(world, recs(runs))
    assert base["overall"] == "PASS"
    blocked = 0
    for rid in ctrl:
        rr = recs(runs)
        rs = rows(rr["new1"], rid)
        if not rs or rs[0].get("route", {}).get("route") in (None, "cold") and not rs[0]["route"].get("restored_tokens"):
            continue
        b = rs[0]["route"]["restored_tokens"]
        _set_boundary(world, rr, "new1", rid, b + 1 if b == 0 else b - 1, route=rs[0]["route"]["route"])   # a different boundary
        v = verdict(world, rr)
        assert v["overall"] != "PASS", rid
        blocked += 1
    assert blocked >= 1
