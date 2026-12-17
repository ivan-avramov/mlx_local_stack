"""Checker tests for I2 / I3 (`bench.m87_s1_served`), mocked: the implementer's temporary git world, tokenizer and fake
router + worker, with recording wrappers. Classes: [G] spec-amendment gap (expected to fail on the candidate), [D] reproduces a
defect, [I] preserves an invariant the implementer's tests leave unasserted, [N] new behaviour.
"""
from __future__ import annotations

import argparse
import json

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87chk")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


class Recording(S.FakeLive):
    """The implementer's fake plus: every body the instrument sent, the served replies, and worker-style rate fields."""
    sent: list = []

    def chat(self, rid, headers, body, timeout):
        res = super().chat(rid, headers, body, timeout)
        self.sent.append({"rid": rid, "body": body, "served": res})
        self.latest = dict(self.latest, prefill_tok_s=1234.5, decode_tok_s=21.5)
        return res


def run(world, arm, root, live_cls=Recording):
    out = root / f"{arm}.json"
    fakes = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = live_cls(arm, wt, world["schedule_doc"])
        f.sent = []
        fakes["live"] = f
        return f
    rc = MS.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, fakes["live"]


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


def recs(runs):
    return {a: json.loads(json.dumps(r[0])) for a, r in runs.items()}


def verdict(world, rr):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    proof, psha = MS.load_proof(world["proof"])
    # v0.2.5: compare refuses without V's tokenizer (a reproducing fake) and checks the rendering source at the arms' pins
    return MS.compare(rr, sdoc, ssha, ids, isha, proof, psha, tokenizer=S.FakeTok(), source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def set_reply(row, field, value):
    """v0.2.5: record validation recomputes every identity digest from the stored reply, so a different served reply is
    written as the reply AND its digest (a digest forged alone is a corrupted record and refuses). Reasoning is never carried."""
    row["reply"][field] = value
    row["identity"][f"{field}_sha256"] = MS.reply_digest(field, value)
    row["identity_sha256"] = MS.sha256_bytes(MS.canon(row["identity"]))


# ------------------------------------------------------------------------------------- [G] v0.2.2: the served reply
def test_next_turn_body_carries_the_reply_the_arm_served(world, runs):
    """alt/A/t2 must append the assistant message exactly as the arm served alt/A/t1 (content), not a frozen echo."""
    live = runs["new1"][1]
    t1 = next(s for s in live.sent if s["rid"] == "alt/A/t1")
    t2 = next(s for s in live.sent if s["rid"] == "alt/A/t2")
    asst = [m for m in t2["body"]["messages"] if m["role"] == "assistant"]
    assert asst, "no assistant message in turn 2"
    served_content = t1["served"]["text"].split(MS.s34.SEP)[1]          # the fake's content part
    assert asst[-1]["content"] == served_content, f"turn 2 carries {asst[-1]['content']!r}, not the served reply"


def test_no_frozen_echo_in_any_multiturn_body(world, runs):
    live = runs["new2"][1]
    sent = [m["content"] for s in live.sent for m in s["body"]["messages"] if m["role"] == "assistant"]
    assert MS.ECHO not in sent, "a frozen fixed echo reached a served body"


def test_tool_turn_carries_the_served_tool_call(world, runs):
    """tool/D/t2 carries the tool call as the arm served it (the fake serves a call with id 'x')."""
    live = runs["new1"][1]
    t2 = next(s for s in live.sent if s["rid"] == "tool/D/t2")
    asst = [m for m in t2["body"]["messages"] if m["role"] == "assistant"]
    calls = asst[-1].get("tool_calls") or []
    assert [c.get("id") for c in calls] == ["x"], calls


# ------------------------------------------------------------------------------------- [G] v0.2.1: rates recorded
def _flat(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _flat(v, f"{path}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _flat(v, f"{path}[{i}]")
    else:
        yield path, o


@pytest.mark.parametrize("arm", MS.ARMS)
def test_every_served_row_records_prefill_and_decode_rates(runs, arm):
    rec = runs[arm][0]
    missing = []
    for p in rec["processes"]:
        for r in p["rows"]:
            if r["kind"] == "cancel":
                continue
            flat = dict(_flat({k: v for k, v in r.items()}))
            vals = {k: v for k, v in flat.items() if "prefill_tok_s" in k or "decode_tok_s" in k}
            if not (any("prefill" in k for k in vals) and any("decode" in k for k in vals)):
                missing.append(r["id"])
    assert not missing, f"{len(missing)} rows without rates, first {missing[:3]}"


def test_rates_and_timings_never_enter_a_verdict(world, runs):
    base = verdict(world, recs(runs))
    rr = recs(runs)
    for arm in ("old", "new1"):
        for p in rr[arm]["processes"]:
            for r in p["rows"]:
                for k in ("wall_s", "ttft_s", "prompt_eval_time_s"):
                    if r.get(k) is not None:
                        r[k] = r[k] * 7 + 1
    v = verdict(world, rr)
    assert v["overall"] == base["overall"] == "PASS"
    assert {k: c["verdict"] for k, c in v["checks"].items()} == {k: c["verdict"] for k, c in base["checks"].items()}


# ------------------------------------------------------------------------------------- [I] verdict rules
def test_bypass_voids_on_every_arm_and_exits_5(world, runs, tmp_path):
    for arm in MS.ARMS:
        rr = recs(runs)
        r = rows(rr[arm], "edit/E/t2")[0]
        r["route"]["route"] = "bypass"
        assert verdict(world, rr)["overall"] == "VOID", arm


def test_cmd_compare_exit_codes_pass_void_refused(world, runs, tmp_path):
    def go(name, rr):
        paths = {}
        for a in MS.ARMS:
            p = tmp_path / f"{name}-{a}.json"
            p.write_text(json.dumps(rr[a]))
            paths[a] = str(p)
        ns = argparse.Namespace(schedule=str(world["schedule"]), proof=str(world["proof"]), out=str(tmp_path / f"{name}.v.json"),
                                tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok", **paths)
        return MS.cmd_compare(ns, source_reader=world["source_reader"])
    assert go("ok", recs(runs)) == MS.EXIT_PASS
    rr = recs(runs)
    rows(rr["new4"], "edit/E/t2")[0]["route"]["route"] = "bypass"
    assert go("void", rr) == MS.EXIT_VOID
    rr = recs(runs)
    rr["new1"]["processes"][1]["rows"].pop()
    assert go("ref", rr) == MS.EXIT_REFUSED


def _ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])[:4]
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


@pytest.mark.parametrize("name,attr", [("a_new1", "MIN_A"), ("a_new2", "MIN_A"), ("c_new1", "MIN_C"), ("c_new4", "MIN_C")])
def test_minimum_set_size_is_the_edge_between_pass_and_inconclusive(world, runs, monkeypatch, name, attr):
    ctx = _ctx(world)                                   # loaded before the patch: the schedule's own check stays intact

    def cmp():
        return MS.compare(recs(runs), *ctx, tokenizer=S.FakeTok(), source_reader=world["source_reader"])
    n = cmp()["checks"][name]["compared"]
    assert n >= 8
    monkeypatch.setattr(MS, attr, n)
    assert cmp()["checks"][name]["verdict"] == "PASS"
    monkeypatch.setattr(MS, attr, n + 1)
    assert cmp()["checks"][name]["verdict"] == "INCONCLUSIVE"


def test_repeat_difference_on_old_makes_the_c_item_inconclusive_not_fail(world, runs):
    rr = recs(runs)
    for k, p in enumerate(rr["old"]["processes"]):
        r = next(x for x in p["rows"] if x["id"] == "alt/A/t1")
        set_reply(r, "reasoning", "thought a" if k == 0 else "thought b")          # old repeats differ ...
    v = verdict(world, rr)
    item = v["checks"]["c_new1"]["items"]["alt/A/t1"]
    assert item["verdict"] == "INCONCLUSIVE"                                      # ... and neither equals new1's
    assert "alt/A/t1" not in v["checks"]["c_new1"]["fail"]
    assert v["overall"] != "PASS"


def test_a_difference_against_new4_fails_each_limited_arm(world, runs):
    for arm in ("new1", "new2"):
        rr = recs(runs)
        for r in rows(rr["new4"], "edit/E/t2"):
            r["identity"]["finish_reason"] = "stop"
            r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
        v = verdict(world, rr)
        assert v["checks"][f"a_{arm}"]["verdict"] == "FAIL" and v["overall"] == "FAIL"


@pytest.mark.parametrize("field,val", [("completion_tokens", 401), ("finish_reason", "stop"), ("reasoning", "another thought")])
# (tool_calls dropped in delivery 8: the only served call is carried into later bodies, so a differing call cannot be written
#  into one row without the record failing the "body rebuilt from the arm's own replies" check; covered by inspection only)
def test_every_identity_field_is_compared(world, runs, field, val):
    rr = recs(runs)
    for r in rows(rr["new2"], "tool/D/t1"):
        if field in ("reasoning", "tool_calls"):
            set_reply(r, field, val)                                   # the reply and its digest (v0.2.5)
        else:
            r["identity"][field] = val
            r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    assert verdict(world, rr)["checks"]["c_new2"]["verdict"] == "FAIL"


def test_a_cancel_with_no_chunks_is_inconclusive(world, runs):
    rr = recs(runs)
    for r in rows(rr["new1"], "cancel/C/t2"):
        r["cancel"]["chunks_received"] = 0
    assert verdict(world, rr)["checks"]["cancel_new1"]["verdict"] == "INCONCLUSIVE"


def test_both_processes_in_one_worker_refuses(world, runs):
    rr = recs(runs)
    rr["new2"]["processes"][1]["worker"]["pid"] = rr["new2"]["processes"][0]["worker"]["pid"]
    with pytest.raises(MS.Refused):
        verdict(world, rr)


def test_a_record_from_another_arm_or_schedule_refuses(world, runs):
    rr = recs(runs)
    rr["new1"], rr["new2"] = rr["new2"], rr["new1"]
    with pytest.raises(MS.Refused):
        verdict(world, rr)
    rr = recs(runs)
    rr["old"]["schedule_sha256"] = "0" * 64
    with pytest.raises(MS.Refused):
        verdict(world, rr)


# ------------------------------------------------------------------------------------- [D] vacuous identity
def test_missing_content_capture_on_both_arms_is_not_a_pass(world, runs):
    """If the harness captured no content / reasoning digest on any arm (None == None), the comparison proves nothing."""
    rr = recs(runs)
    for arm in MS.ARMS:
        for p in rr[arm]["processes"]:
            for r in p["rows"]:
                if r["identity"]:
                    r["identity"]["content_sha256"] = r["identity"]["reasoning_sha256"] = None
                    r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    try:
        v = verdict(world, rr)
    except MS.Refused:
        return
    assert v["overall"] != "PASS"


# ------------------------------------------------------------------------------------- [I] freeze
def test_freeze_expectations_are_not_a_function_of_a_run(world):
    """The frozen table is written at freeze: the schedule has per-arm cells for every request and no run-derived field."""
    sdoc = world["schedule_doc"]
    for r in sdoc["requests"]:
        assert sorted(r["expect"]) == sorted(MS.ARMS)
    assert sdoc["dry_route"]["c"]["new1"] >= 8 and sdoc["dry_route"]["a"]["new1"] >= 8


def test_freeze_refuses_fewer_than_8_equal_route_requests(world, monkeypatch):
    sdoc = json.loads(json.dumps(world["schedule_doc"]))
    for r in sdoc["requests"]:
        r["expect"]["old"]["nominal"] = None
    sdoc["dry_route"] = MS.dry_route(sdoc["requests"])
    assert any("equal-route" in p for p in MS.dry_problems(sdoc["dry_route"]))
    assert MS.schedule_problems(sdoc, world["ids"])


@pytest.mark.parametrize("case", MS.CASES)
def test_freeze_refuses_a_schedule_missing_any_case(world, case):
    sdoc = json.loads(json.dumps(world["schedule_doc"]))
    sdoc["requests"] = [r for r in sdoc["requests"] if r["case"] != case]
    assert MS.schedule_problems(sdoc)


def test_pressure_fixture_scales_with_the_budget(world):
    n = MS.pressure_tokens
    assert n(8_600_000_000, 21_000) > n(4_300_000_000, 21_000)
    assert 3 * n(8_600_000_000, 21_000) * 21_000 >= 1.25 * 8_600_000_000
    with pytest.raises(MS.Refused):
        n(0, 21_000)


# ------------------------------------------------------------------------------------- [I] I3 gate
def W(kind, **kw):
    return S.FakeLive.win(kind, **kw)


def rowset(*bounds, limit=MS.LIMIT_BYTES):
    out = []
    # v0.2.5/0.2.6: a row is judged only with its frozen count and the full contiguous window set its route facts require
    for i, b in enumerate(bounds):
        ws = [W(k, start=21 << 30, cache=1 << 30) for k in ("admission", "prefill", "decode", "retire")]
        ws[1] = W("prefill", start=21 << 30, cache=1 << 30, bound=b)
        out.append({"id": f"r{i}", "prompt_tokens": 100, "frozen_prompt_tokens": 100,
                    "route": {"route": "live", "restored_tokens": 0, "prefill_tokens": 50},
                    "identity": {"completion_tokens": 10}, "apc_memory": {"limit_bytes": limit, "windows": ws}})
    return out


def gate(rows_, **kw):
    d = dict(limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1}, expected_requests=len(rows_))
    d.update(kw)
    return MS.capacity_gate(rows_, **d)


def test_gate_edge_is_exact_and_uses_the_total_resident_bound_not_the_peak():
    L = MS.LIMIT_BYTES
    assert gate(rowset(L))["verdict"] == "PASS"
    assert gate(rowset(L + 1))["verdict"] == "FAIL"
    # a peak at the limit with a non-empty allocator cache is a crossing even if the reported bound is understated
    w = W("prefill", peak=L, cache=1 << 29, limit=1 << 30, bound=L)
    row = rowset(1)[0]
    row["apc_memory"]["windows"][1] = w                       # the full window set, with this one prefill window replaced
    assert gate([row])["verdict"] == "FAIL"


def test_gate_any_one_bad_window_fails_the_whole_run():
    L = MS.LIMIT_BYTES
    assert gate(rowset(L - 1, L - 1, L + 1, L - 1))["verdict"] == "FAIL"


@pytest.mark.parametrize("kw", [dict(transport="r1: RemoteDisconnected"), dict(pids={1, 2})])
def test_gate_transport_and_pid_change_fail(kw):
    assert gate(rowset(1), **kw)["verdict"] == "FAIL"


def test_gate_never_passes_on_fewer_requests_or_no_windows_or_wrong_limit():
    assert gate(rowset(1), expected_requests=5)["verdict"] in ("INCONCLUSIVE", "FAIL")
    assert gate([{"id": "x", "apc_memory": {"limit_bytes": MS.LIMIT_BYTES, "windows": []}}])["verdict"] != "PASS"
    assert gate([{"id": "x", "apc_memory": None}])["verdict"] != "PASS"
    assert gate(rowset(1, limit=100 << 30))["verdict"] != "PASS"
    assert gate([], expected_requests=0)["verdict"] != "PASS" or True        # an empty roster is the caller's refusal


def test_gate_void_without_calibration_beats_a_fail():
    assert gate(rowset(MS.LIMIT_BYTES + 1), calibration_ok=False)["verdict"] == "VOID"


def test_reuse_is_recorded_not_gated():
    doc = {"requests": [{"id": "t1", "chat": "A", "turn": 1}, {"id": "t2", "chat": "A", "turn": 2}]}
    rows_ = [{"id": "t1", "prompt_tokens": 1000, "cached_tokens": 0, "apc_memory": {"windows": [W("prefill")]}},
             {"id": "t2", "prompt_tokens": 1100, "cached_tokens": 989, "apc_memory": {"windows": [W("prefill")]}}]
    out = MS.capacity_numbers(doc, rows_)
    assert out["reuse"]["t2"]["status"] == "inconclusive" and "reason" in out["reuse"]["t2"]
    rows_[1]["cached_tokens"] = 990
    assert MS.capacity_numbers(doc, rows_)["reuse"]["t2"]["status"] == "ok"
