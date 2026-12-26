"""Checker's tests of `bench.m87_s2_served` (spec s45 v0.2). Behaviour only; the candidate's fake server and helpers are
imported from its own test module. Each test says its class:
  DEFECT  = reproduces a defect (fails on the candidate)
  V02     = new behaviour of spec v0.2 (fails on the candidate: expected, drives the fix round)
  INVAR   = preserves an invariant / an unasserted specified behaviour (expected to pass on the candidate)
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import m87_s1_served as S1                                    # noqa: F401
from bench import s34_carry_over as s34
from bench.tests import test_m87_s2_served as T
from bench.tests.test_m87_s2_served import cap_doc, records, sched      # noqa: F401  (module fixtures)

M, GB = T.M, T.GB


def v_of(sched, recs):
    return T.verdict(sched, recs)


def mut(recs, arm, rid, **kw):
    return T.mutate(recs, arm, rid, **kw)


def non_table(v):
    """Everything the verdict says outside its per-request table and bookkeeping."""
    skip = {"table", "records", "compared_per_kind", "schema", "model", "schedule_sha256"}
    return json.dumps({k: x for k, x in v.items() if k not in skip})


# ====================================================================================================== parity: check 1
def test_INVAR_reuse_one_lower_value_with_equal_bodies_fails(records, sched):
    base = records[0]
    leg = {x["rid"]: x for x in base["legacy"]["rows"]}["alt/A/t2"]
    recs = mut(base, "apc", "alt/A/t2", cached_tokens=leg["cached_tokens"] - 3)      # inside the start window
    recs = mut(recs, "legacy", "alt/A/t2", sent_sha256=leg["sent_sha256"])
    v = v_of(sched, recs)
    assert v["verdict"] == "FAIL" and any("alt/A/t2" in f and "reuse" in f for f in v["fails"])


def test_DEFECT_reuse_is_not_judged_when_the_bodies_differ(records, sched):
    """Tool turns carry the server's call id, so the two arms' bodies always differ (the candidate's own test shows it):
    check 1 is then never applied to the very turns it exists for. A reuse 3 tokens below legacy's, inside check 2's
    window, passes. The spec: `cached_tokens` of apc >= legacy's on every request."""
    base = records[0]
    L = {x["rid"]: x for x in base["legacy"]["rows"]}
    A = {x["rid"]: x for x in base["apc"]["rows"]}
    assert L["tool/T/t2"]["sent_sha256"] != A["tool/T/t2"]["sent_sha256"]
    recs = mut(base, "apc", "tool/T/t2", cached_tokens=L["tool/T/t2"]["cached_tokens"] - 3)
    v = v_of(sched, recs)
    assert v["verdict"] == "FAIL" and any("tool/T/t2" in f and "reuse" in f for f in v["fails"]), v["fails"]


# ====================================================================================================== parity: check 2
@pytest.mark.parametrize("delta,ok", [("lo", True), ("lo-1", False), ("hi", True), ("hi+1", False)])
def test_INVAR_start_window_edges(records, sched, delta, ok):
    base = records[0]
    rid = "alt/B/t2"
    line = next(x for x in v_of(sched, base)["table"] if x["rid"] == rid)
    lo, hi = line["window"]
    got = {"lo": lo, "lo-1": lo - 1, "hi": hi, "hi+1": hi + 1}[delta]
    recs = mut(mut(base, "legacy", rid, cached_tokens=got), "apc", rid, cached_tokens=got)
    v = v_of(sched, recs)
    assert any(f"{rid}: apc started at" in f for f in v["fails"]) is (not ok)


# ====================================================================================================== parity: check 3
@pytest.mark.parametrize("field,val", [("reasoning_sha256", "0" * 64), ("tool_calls_sha256", "1" * 64),
                                       ("finish_reason", "length"), ("completion_tokens", 13)])
def test_INVAR_every_answer_field_is_compared_at_an_equal_start(records, sched, field, val):
    recs = mut(records[0], "apc", "alt/A/t1", identity={field: val})
    v = v_of(sched, recs)
    assert v["verdict"] == "FAIL" and any("alt/A/t1: equal start" in f for f in v["fails"])


def run_apc_with_cuts(tmp, sched, mp, cuts: dict, content: dict):
    path, doc, _ = sched
    mp.setattr(s34, "arm_pins", lambda wt: T.pins(*T.PIN["apc"]))
    wt = T.worktree(tmp, M.MODELS[1], {"apc_max_hot": 2, "apc_memory_limit_gb": 45})
    w = T.World(doc, "apc", {"content": content})
    real = T.factory(w)

    class Cut(real):
        def chat(self, rid, headers, body, timeout):
            res = super().chat(rid, headers, body, timeout)
            for b in cuts.get(rid, []):
                w.log += f"SABLE_APC request={res['response_id']} store=1 boundary={b} layers=4 phase=prefill\n"
            return res
    out = tmp / "apc.json"
    assert M.cmd_run(T.run_args(path, "apc", wt, out), live_factory=Cut) == 0
    return json.loads(out.read_text())


def test_V02_an_extra_prefill_cut_in_an_earlier_request_lists_a_differing_answer(tmp_path, sched, records, monkeypatch):
    """Spec check 3: with a cut elsewhere (in this request or an earlier one of its case) the partitions differ:
    different answers are listed with the cut that explains them, not a FAIL."""
    apc = run_apc_with_cuts(tmp_path, sched, monkeypatch, {"edit/X/t1": [777]}, {"edit/X/t2": "a different answer"})
    v = v_of(sched, {**records[0], "apc": apc})
    assert not any("edit/X/t2: equal start" in f for f in v["fails"]), v["fails"]
    line = next(x for x in v["table"] if x["rid"] == "edit/X/t2")
    assert "777" in json.dumps(line), line


def test_V02_the_row_records_the_prefill_cuts(tmp_path, sched, monkeypatch):
    apc = run_apc_with_cuts(tmp_path, sched, monkeypatch, {"edit/X/t1": [777]}, {})
    row = next(x for x in apc["rows"] if x["rid"] == "edit/X/t1")
    assert "777" in json.dumps(row)


def test_INVAR_a_cut_only_in_a_later_request_does_not_excuse_an_earlier_difference(tmp_path, sched, records, monkeypatch):
    apc = run_apc_with_cuts(tmp_path, sched, monkeypatch, {"edit/X/t3": [777]}, {"edit/X/t2": "a different answer"})
    v = v_of(sched, {**records[0], "apc": apc})
    assert v["verdict"] == "FAIL" and any("edit/X/t2: equal start" in f for f in v["fails"])


def test_V02_cold_only_kinds_are_named(records, sched):
    """`swap` is cold on both arms by construction (the worker is replaced): its compared pairs all started cold."""
    v = v_of(sched, records[0])
    named = non_table(v)
    assert re.search(r"\bswap\b", named), named
    assert not re.search(r"\balt\b", named), named


def test_V02_reuse_coverage_is_shown(records, sched, capsys, tmp_path):
    """v0.2: 'reuse coverage is shown' -- how many requests had their reuse compared and how many were listed."""
    v = v_of(sched, records[0])
    assert any("reuse" in k or "coverage" in k for k in v), sorted(v)


# ====================================================================================================== parity: check 4
def test_V02_an_empty_media_answer_in_apc_is_void_not_pass(records, sched):
    recs = mut(records[0], "apc", "image_think/I/t2", content="")
    v = v_of(sched, recs)
    assert v["verdict"] == "VOID" and any("image_think/I/t2" in s for s in v["voids"]), (v["verdict"], v["voids"])


def test_V02_an_empty_first_turn_marker_answer_in_apc_is_void(records, sched):
    recs = mut(records[0], "apc", "alt/A/t1", content="")
    v = v_of(sched, recs)
    assert v["verdict"] == "VOID" and any("alt/A/t1" in s for s in v["voids"]), (v["verdict"], v["voids"])


def test_INVAR_an_empty_answer_elsewhere_is_not_void(records, sched):
    assert v_of(sched, mut(records[0], "apc", "alt/A/t2", content=""))["verdict"] != "VOID"


def test_V02_void_never_hides_a_fail(records, sched):
    recs = mut(records[0], "apc", "image_think/I/t2", content="")
    recs = mut(recs, "apc", "image_swap/K/t2", content=f"{M.marker('image_swap', 'K')} green circle")
    v = v_of(sched, recs)
    assert v["verdict"] == "FAIL"


def test_INVAR_difference_against_cold_alone_is_listed_never_a_verdict(records, sched):
    recs = mut(records[0], "apc-cold", "alt/A/t1", content="entirely different words here")
    v = v_of(sched, recs)
    assert v["verdict"] == "PASS"
    assert next(x for x in v["table"] if x["rid"] == "alt/A/t1")["first_diff_vs_cold"] is not None


def test_INVAR_fail_beats_void(records, sched):
    recs = mut(records[0], "old", "image_swap/K/t2", content="yellow circle")      # known positive silent: VOID
    recs = mut(recs, "apc", "image_think/I/t2", content=f"{M.marker('image_think', 'I')} blue square")   # and a FAIL
    v = v_of(sched, recs)
    assert v["verdict"] == "FAIL" and v["voids"]


def test_INVAR_missing_cold_control_is_void(records, sched):
    v = v_of(sched, {k: x for k, x in records[0].items() if k != "apc-cold"})
    assert v["verdict"] == "VOID"


# ====================================================================================================== exit codes, records
def write_recs(tmp, recs):
    paths = {}
    for arm, rec in recs.items():
        paths[arm.replace("-", "_")] = str(tmp / f"{arm}.json")
        Path(paths[arm.replace("-", "_")]).write_text(json.dumps(rec))
    return paths


def compare_rc(tmp, sched, recs, name):
    p = write_recs(tmp, recs)
    a = SimpleNamespace(schedule=str(sched[0]), legacy=p["legacy"], apc=p["apc"], apc_cold=p.get("apc_cold"),
                        old=p.get("old"), out=str(tmp / name))
    return M.cmd_compare(a)


def test_INVAR_compare_exit_codes_fail_3_void_4(records, sched, tmp_path):
    assert compare_rc(tmp_path, sched, mut(records[0], "apc", "alt/B/t2", identity={"content_sha256": "0" * 64}), "f.json") == 3
    assert compare_rc(tmp_path, sched, {k: x for k, x in records[0].items() if k != "old"}, "v.json") == 4


def test_INVAR_a_smoke_record_is_never_graded(records, sched):
    rec = copy.deepcopy(records[0]["apc"])
    rec["status"] = "smoke"
    assert M.record_problems(rec, "apc", sched[1], sched[2])


def test_V02_run_cases_runs_the_named_cases_as_a_smoke(tmp_path, sched, monkeypatch):
    path, doc, sha = sched
    monkeypatch.setattr(s34, "arm_pins", lambda wt: T.pins(*T.PIN["legacy"]))
    wt = T.worktree(tmp_path, M.MODELS[1])
    w = T.World(doc, "legacy")
    monkeypatch.setattr(M, "Live", T.factory(w))
    out = tmp_path / "r.json"
    rc = M.main(["run", "--arm", "legacy", "--model", M.MODELS[1], "--schedule", str(path), "--arm-worktree", str(wt),
                 "--out", str(out), "--cases", "edit,regen", "--ready-timeout", "5", "--worker-log", f"{out}.log"])
    rec = json.loads(out.read_text())
    assert rc == 0 and rec["status"] == "smoke"
    assert {x["case"] for x in rec["rows"]} == {"edit", "regen"}
    assert M.record_problems(rec, "legacy", doc, sha)


def test_V02_a_cancel_still_in_flight_after_the_settle_time_is_a_harness_fault(tmp_path, sched, monkeypatch):
    path, doc, _ = sched
    monkeypatch.setattr(s34, "arm_pins", lambda wt: T.pins(*T.PIN["legacy"]))
    monkeypatch.setattr(M, "CANCEL_SETTLE_S", 0.2)
    wt = T.worktree(tmp_path, M.MODELS[1])
    w = T.World(doc, "legacy")
    real = T.factory(w)

    class Stuck(real):
        def chat_cancel(self, *a, **k):
            w.stuck = True
            return super().chat_cancel(*a, **k)

        def worker_metrics(self):
            m = super().worker_metrics()
            if getattr(w, "stuck", False):
                m["summary"]["in_flight"] = 1
            return m
    out = tmp_path / "r.json"
    rc = M.cmd_run(T.run_args(path, "legacy", wt, out), live_factory=Stuck)
    assert rc != 0, "a cancelled request still running after the settle time went on silently"


def test_INVAR_no_home_path_in_a_record(tmp_path, sched, monkeypatch):
    path, doc, _ = sched
    monkeypatch.setattr(s34, "arm_pins", lambda wt: T.pins(*T.PIN["legacy"]))
    home = os.path.expanduser("~")
    wt = T.worktree(tmp_path, M.MODELS[1])
    w = T.World(doc, "legacy")
    real = T.factory(w)

    class Homey(real):
        def launch(self):
            return {"argv": ["uv", "run", home + "/ws/place/main_models.yaml"], "pid": 100}

        def worker_facts(self):
            f = super().worker_facts()
            return {**f, "argv": f["argv"] + [home + "/.cache/x"]}
    out = tmp_path / "r.json"
    assert M.cmd_run(T.run_args(path, "legacy", wt, out, limit_cases=1), live_factory=Homey) == 0
    assert home not in out.read_text()


# ====================================================================================================== capacity
@pytest.fixture(scope="module")
def cap(cap_doc, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    rc, out = T.run_capacity(tmp_path_factory.mktemp("capbase"), cap_doc, mp)
    mp.undo()
    rec = json.loads(out.read_text())
    assert rc == 0, rec["gate"]
    return cap_doc[1], rec["rows"]


def gate(cap, fn=None, rows_to=None, limit=45 * GB):
    doc, rows = cap
    rows = copy.deepcopy(rows)
    if fn:
        fn({x["id"]: x for x in rows})
    return M.capacity_gate(doc, rows[:rows_to] if rows_to else rows, limit)


def test_INVAR_capacity_base_rows_pass(cap):
    assert gate(cap)["verdict"] == "PASS"


def test_INVAR_reuse_99_percent_edge(cap):
    doc, rows = cap
    by = {x["id"]: x for x in rows}
    prev = by["capacity/B/t1"]["prompt_tokens"]
    ok_val = math.ceil(M.REUSE_MIN * prev)

    def setc(v):
        return lambda r: r["capacity/B/t2"].__setitem__("cached_tokens", v)
    assert gate(cap, setc(ok_val))["verdict"] == "PASS"
    g = gate(cap, setc(ok_val - 1))
    assert g["verdict"] == "FAIL" and any("capacity/B/t2" in f for f in g["fails"])


def test_INVAR_window_exactly_at_the_limit_passes_one_byte_above_fails(cap):
    def at(extra):
        def f(r):
            for w in r["capacity/B/t2"]["memory"]["windows"]:
                if w["kind"] == "prefill":
                    w["peak"] = 44 * GB + extra
                    w["resident_bound"] = 45 * GB + extra
        return f
    assert gate(cap, at(0))["verdict"] == "PASS"
    g = gate(cap, at(1))
    assert g["verdict"] == "FAIL" and any("above the limit" in f for f in g["fails"])


def test_INVAR_a_dropped_chat_that_still_reads_its_history_fails(cap):
    g = gate(cap, lambda r: r["capacity/A/t3"].__setitem__("cached_tokens", r["capacity/A/t3"]["prompt_tokens"]))
    assert g["verdict"] == "FAIL" and any("capacity/A/t3" in f for f in g["fails"])


def test_INVAR_a_chat_that_stays_must_lose_nothing(cap):
    g = gate(cap, lambda r: r["capacity/B/t3"].__setitem__("cached_tokens", 0))
    assert g["verdict"] == "FAIL" and any("capacity/B/t3" in f for f in g["fails"])


def test_INVAR_fourth_chat_displacing_nothing_is_void_not_pass(cap):
    def f(r):
        d1 = r["capacity/D/t1"]["memory"]
        sid = r["capacity/D/t1"]["sessions"]["A"]
        d1["losses"] = []
        d1["records"].append({"chat_id": sid, "kind": "chat", "tokens": 1})
        d1["kv_backings"] += 1
    g = gate(cap, f, rows_to=8)
    assert g["verdict"] == "VOID" and any("nothing was displaced" in s for s in g["voids"])


def test_INVAR_missing_pool_facts_are_void_never_pass(cap):
    g = gate(cap, lambda r: r["capacity/B/t2"].__setitem__("memory", None))
    assert g["verdict"] == "VOID"


def test_INVAR_completions_window_set_must_start_at_its_charge(cap):
    def f(r):
        ws = r["capacity/completions/t1"]["memory"]["windows"]
        r["capacity/completions/t1"]["memory"]["windows"] = ws[1:]
    assert gate(cap, f)["verdict"] == "VOID"


def test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes(cap):
    """Amended in the second delivery: F10 checks the pool facts of the /v1/completions row too, so a root the pool
    keeps is in every row's report, that row's included."""
    def add(r, first=0):
        for i, x in enumerate(r.values()):
            if i >= first:
                x["memory"]["records"].append({"chat_id": "root-1", "kind": "root", "tokens": 5})
                x["memory"]["kv_backings"] += 1
    g = gate(cap, lambda r: add(r, 4))
    assert g["verdict"] == "FAIL" and any("not written down" in f for f in g["fails"])
    doc, rows = copy.deepcopy(cap[0]), copy.deepcopy(cap[1])
    doc["expected_extra_records"] = ["root:root-1"]
    add({x["id"]: x for x in rows})
    assert M.capacity_gate(doc, rows, 45 * GB)["verdict"] == "PASS"


def _two_losses(r, lost_ids):
    d1 = r["capacity/D/t1"]["memory"]
    d1["losses"] = [{"chat_id": r["capacity/D/t1"]["sessions"][c], "reason": "evicted"} for c in lost_ids]
    gone = {r["capacity/D/t1"]["sessions"][c] for c in lost_ids}
    d1["records"] = [x for x in d1["records"] if x["chat_id"] not in gone]
    d1["kv_backings"] = len(d1["records"])


def test_DEFECT_two_losses_in_one_request_are_not_both_compared_with_the_same_lru_chat(cap):
    """Designer's finding. LRU order A, B, C; D t1 drops A then B (both right). B is compared with A."""
    g = gate(cap, lambda r: _two_losses(r, ["A", "B"]), rows_to=8)
    assert not any("least recently used" in f for f in g["fails"]), g["fails"]


def test_DEFECT_the_losses_are_checked_in_the_order_of_the_pool_not_alphabetically(cap):
    """Same, with the chat ids sorted differently from the use order (A is the oldest, but its id sorts last): the pool
    reports [A, B] in the order it dropped them, which is right; sorting them first makes B look like the victim."""
    doc, rows = cap
    text = json.dumps(rows).replace("s1-A", "s1-Z")
    rows2 = json.loads(text)
    by = {x["id"]: x for x in rows2}
    _two_losses(by, ["A", "B"])
    g = M.capacity_gate(doc, rows2[:8], 45 * GB)
    assert not any("least recently used" in f for f in g["fails"]), g["fails"]


def test_INVAR_a_wrong_second_victim_still_fails(cap):
    """The fix of the two-loss defect must not stop catching a wrong victim: LRU A, B, C; dropping A and C is wrong."""
    g = gate(cap, lambda r: _two_losses(r, ["A", "C"]), rows_to=8)
    assert g["verdict"] == "FAIL" and any("least recently used" in f for f in g["fails"])


def test_INVAR_capacity_void_exit_code_is_4(tmp_path, cap_doc, monkeypatch):
    """A worker that publishes no memory lines at all: nothing observable, never a PASS: VOID, rc 4."""
    path, doc = cap_doc
    monkeypatch.setattr(s34, "arm_pins", lambda wt: T.pins("abc12345", "def6789"))
    wt = T.worktree(tmp_path, M.CAP_MODEL, {"apc_max_hot": 2, "apc_memory_limit_gb": 45})
    w = T.World(None, "apc", None, capacity=doc)
    real = T.factory(w)

    class Silent(real):
        def log_window(self, p, a, b):
            return ""
    a = SimpleNamespace(arm_worktree=str(wt), capacity=str(path), out=str(tmp_path / "c.json"), vlm_pin="abc12345",
                        serve_pin="def6789", apc_max_hot=2, apc_memory_limit_gb=45.0, timeout=60, ready_timeout=5,
                        worker_log=str(tmp_path / "w.log"))
    assert M.cmd_capacity(a, live_factory=Silent) == 4


# ====================================================================================== second delivery (spec v0.3 + F18)
def req_of(sched, rid):
    return next(r for r in sched[1]["requests"] if r["rid"] == rid)


def window_of(sched, recs, rid):
    return next(x for x in v_of(sched, recs)["table"] if x["rid"] == rid)["window"]


def both_arms(recs, rid, **kw):
    for arm in ("legacy", "apc"):
        recs = mut(recs, arm, rid, **kw)
    return recs


def start_fail(v, rid):
    return any(f.startswith(f"{rid}: apc started at") for f in v["fails"])


# ---------------------------------------------------------------------------------------------------------------- F18
def test_INVAR_F18_the_cancelled_chats_next_turn_starts_at_its_prompt_end_not_before_user_1(records, sched):
    lo, hi = window_of(sched, records[0], "cancel/C/t2")
    r = req_of(sched, "cancel/C/t2")
    anchor = next(o for o in r["expect"]["options"] if o["boundary"] == "before user 1")["at"]["at"]
    assert anchor < lo - 100                                  # the older option is far below the prompt end
    for got, bad in ((hi, False), (lo, False), (lo - 1, True), (anchor, True), (0, True)):
        v = v_of(sched, both_arms(records[0], "cancel/C/t2", cached_tokens=got))
        assert start_fail(v, "cancel/C/t2") is bad, (got, lo, hi)


@pytest.mark.parametrize("tail,kept", [(3, True), (8, True), (12, False)])
def test_INVAR_F18_the_prompt_end_option_needs_the_common_prefix_within_tol_of_the_source(tmp_path, tail, kept):
    """The re-tokenised tail may cost up to TOL tokens; a longer difference is no prompt end (the option is dropped)."""
    def render(msgs, tools, gen, think):
        ids = T.fake_render(msgs, tools, gen, think)
        return ids + [6] * (tail - 1) if gen and think else ids          # the generation tail has `tail` tokens
    out = tmp_path / "s.json"
    rc = M.cmd_freeze(SimpleNamespace(model=M.MODELS[1], out=str(out), registry=None), render=render, sampling=T.SAMPLING)
    assert rc == 0
    doc, _ = M.load_schedule(out)
    opts = {o["boundary"] for o in next(r for r in doc["requests"] if r["rid"] == "cancel/C/t2")["expect"]["options"]}
    assert ("prompt_end" in opts) is kept and "before user 1" in opts


# ----------------------------------------------------------------------------------------------------------------- F3
def known_cut(sched, rid, prompt):
    return M.pos_of(req_of(sched, rid)["expect"]["last_user"], prompt, {})


@pytest.mark.parametrize("delta,excused", [(0, False), (M.TOL, False), (M.TOL + 1, True), (-M.TOL - 1, True)])
def test_INVAR_F3_a_cut_within_tol_of_the_last_user_turn_is_no_extra_cut(records, sched, delta, excused):
    rid = "edit/X/t1"
    row = next(x for x in records[0]["apc"]["rows"] if x["rid"] == rid)
    cut = known_cut(sched, rid, row["prompt_tokens"]) + delta
    recs = mut(records[0], "apc", rid, cuts=[cut], identity={"content_sha256": "0" * 64})
    v = v_of(sched, recs)
    assert any(f.startswith(f"{rid}: equal start") for f in v["fails"]) is (not excused)


def test_INVAR_F3_the_prompt_end_is_a_known_cut_too(records, sched):
    rid = "edit/X/t1"
    row = next(x for x in records[0]["apc"]["rows"] if x["rid"] == rid)
    recs = mut(records[0], "apc", rid, cuts=[row["prompt_tokens"] - M.TOL], identity={"content_sha256": "0" * 64})
    assert any(f.startswith(f"{rid}: equal start") for f in v_of(sched, recs)["fails"])


# ---------------------------------------------------------------------------------------------------------------- F15
def test_INVAR_F15_an_old_smoke_must_hold_the_swap_case_exactly(records, sched):
    _, doc, sha = sched
    old = copy.deepcopy(records[0]["old"])
    swap = [x for x in old["rows"] if x["case"] == "image_swap"]
    old.update(status="smoke", cases=["image_swap"], rows=swap)
    assert not M.record_problems(old, "old", doc, sha)
    assert M.record_problems({**old, "rows": swap[:-1]}, "old", doc, sha)
    assert M.record_problems({**old, "cases": ["alt"]}, "old", doc, sha)
    legacy = {**copy.deepcopy(records[0]["legacy"]), "status": "smoke", "cases": ["image_swap"]}
    legacy["rows"] = [x for x in legacy["rows"] if x["case"] == "image_swap"]
    assert M.record_problems(legacy, "legacy", doc, sha)          # only `old` may be graded from a smoke
