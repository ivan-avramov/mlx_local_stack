"""M87 stage 1 instruments, spec `m87-s1 measure` v0.2.6 (panel round 2, fix round 8): one or more tests per rule of the
section "v0.2.6 rules", each written first and observed failing on the fix-7 instruments, passing after. Fakes first (no
model, no GPU, no router); the stack's mlx-vlm object store and the loaded mlx_vlm where named (I1's reference proof)."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import types
from pathlib import Path

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m87_s1_transient as I1  # noqa: E402

s34 = MS.s34
REPO = Path(__file__).resolve().parents[3]


# ============================================================================================================ fixtures
@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87v026")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def records(world):
    root = world["root"] / "runs"
    root.mkdir()
    out = {}
    for arm in MS.ARMS:
        rc, path, _ = S.run_arm(world, arm, root)
        assert rc == MS.EXIT_PASS, arm
        out[arm] = json.loads(path.read_text())
    return out


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def verdict(world, recs, tok=None):
    return MS.compare(recs, *ctx(world), tokenizer=tok or S.FakeTok(), source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def set_route(world, row, route, b):
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == row["id"])
    tid = list(world["ids"][row["id"]][: f["fixed_len"]]) + row["prompt_ids_tail"]
    row["route"]["route"], row["route"]["restored_tokens"] = route, b
    row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
    row["expected_prefix_sha256"] = MS.fingerprint(tid, b)
    if row.get("cached_tokens") is not None:
        row["cached_tokens"] = b


def run_arm_with(world, arm, root, cls=S.FakeLive, **knobs):
    root.mkdir(parents=True, exist_ok=True)
    out = root / f"{arm}.json"
    made = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = cls(arm, wt, world["schedule_doc"])
        for k, v in knobs.items():
            setattr(f, k, v)
        made["live"] = f
        return f
    rc = MS.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, made.get("live")


def aborted(out: Path) -> dict:
    return json.loads(out.with_name(out.name + ".aborted.json").read_text())


def W_(kind, **kw):
    return S.FakeLive.win(kind, **kw)


def contiguous(*kinds, start=21 << 30, cache=1 << 30):
    return [W_(k, start=start, cache=cache) for k in kinds]


def cap_row(ws, *, route="live", restored=0, prefill=50, completion=10, **over):
    r = {"id": "r0", "prompt_tokens": 100, "frozen_prompt_tokens": 100,
         "route": {"route": route, "restored_tokens": restored, "prefill_tokens": prefill},
         "identity": {"completion_tokens": completion},
         "apc_memory": {"windows": ws, "limit_bytes": MS.LIMIT_BYTES}}
    r.update(over)
    return r


def gate(rows_, **kw):
    d = dict(limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1}, expected_requests=len(rows_))
    d.update(kw)
    return MS.capacity_gate(rows_, **d)


# ===================================================================================== Required windows (I3, I2)
def test_the_full_window_set_with_its_route_facts_passes():
    assert gate([cap_row(contiguous("admission", "prefill", "decode", "retire"))])["verdict"] == "PASS"
    assert gate([cap_row(contiguous("admission", "restore", "prefill", "decode", "retire"), route="apc",
                         restored=40)])["verdict"] == "PASS"


@pytest.mark.parametrize("kinds,over,needle", [
    (("admission", "decode", "retire"), {}, "prefill"),                                  # prefill_tokens > 0
    (("admission", "prefill", "retire"), {}, "decode"),                                  # completion_tokens > 0
    (("admission", "prefill", "decode", "retire"), {"route": "apc", "restored": 40}, "restore"),   # a restored entry
    (("admission", "prefill", "restore", "decode", "retire"), {"route": "apc", "restored": 40}, "order"),
])
def test_a_missing_required_window_or_one_out_of_order_is_inconclusive(kinds, over, needle):
    """Contiguous admission -> retire is not enough: the windows the route facts require must be there, in the scope-7
    order (admission, then compact / restore, then prefill, decode, retire)."""
    g = gate([cap_row(contiguous(*kinds), **over)])
    assert g["verdict"] == "INCONCLUSIVE" and any(needle in x for x in g["inconclusive"]), g


def _drop(path):
    def f(r):
        if len(path) == 1:
            r.pop(path[0])
        else:
            r[path[0]].pop(path[1])
    return f


@pytest.mark.parametrize("strip", [
    _drop(("route",)), _drop(("identity",)), _drop(("route", "route")), _drop(("route", "prefill_tokens")),
    _drop(("route", "restored_tokens")), _drop(("identity", "completion_tokens")),
    lambda r: r["route"].update(prefill_tokens=None), lambda r: r["identity"].update(completion_tokens="10"),
    lambda r: r.update(identity=None),
], ids=["no-route", "no-identity", "no-route-kind", "no-prefill", "no-restored", "no-completion", "prefill-None",
        "completion-str", "identity-None"])
def test_a_gate_row_lacking_a_fact_the_window_rule_needs_is_inconclusive(strip):
    """F16 (fix 8b): requirements come from the row's facts, so a row lacking one cannot show it has what they require --
    even a full window set is INCONCLUSIVE, never PASS; the missing fact is named."""
    for kinds in (("admission", "retire"), ("admission", "prefill", "decode", "retire")):
        r = cap_row(contiguous(*kinds))
        strip(r)
        g = gate([r])
        assert g["verdict"] == "INCONCLUSIVE" and any("fact" in x for x in g["inconclusive"]), (kinds, g)


def test_no_prefill_window_is_required_when_nothing_was_prefilled():
    assert gate([cap_row(contiguous("admission", "decode", "retire"), prefill=0)])["verdict"] == "PASS"


def test_a_count_mismatched_row_is_not_judged_by_the_gate():
    """A row whose served prompt_tokens differ from its frozen count is INCONCLUSIVE (recorded) -- never FAIL, whatever
    its windows read."""
    ws = contiguous("admission", "prefill", "decode", "retire")
    ws[1] = W_("prefill", start=MS.LIMIT_BYTES, cache=1 << 30)              # its window reads over the limit
    ws[2] = W_("decode", start=MS.LIMIT_BYTES, cache=1 << 30)
    ws[3] = W_("retire", start=MS.LIMIT_BYTES, cache=1 << 30)
    ws[0]["end_active"] = MS.LIMIT_BYTES
    g = gate([cap_row(ws, prompt_tokens=101)])
    assert g["verdict"] == "INCONCLUSIVE" and not g["fail"], g
    assert any("frozen count" in x and "not judged" in x for x in g["inconclusive"])


def test_an_i2_cell_missing_a_required_window_is_inconclusive_not_pass(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t2"):                     # route apc, restored > 0, a prefill: prefill dropped
        r["apc_memory"]["windows"] = [w for w in r["apc_memory"]["windows"] if w["kind"] != "prefill"]
    v = verdict(world, recs)
    e = v["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and any("alt/A/t2" in x and "prefill" in x for x in e["inconclusive"]), e
    assert "alt/A/t2" not in v["checks"]["a_new1"]["witnesses"]


# ============================================================================================== Switch cost
def test_switch_cost_is_unavailable_without_a_complete_memory_report():
    doc = {"requests": [{"id": "x", "chat": "A", "turn": 1}]}
    for mem in (None, {}, {"windows": []}, {"windows": contiguous("admission", "prefill")}):     # missing / incomplete
        per = MS.capacity_numbers(doc, [{"id": "x", "apc_memory": mem}])["per_request"]["x"]
        assert isinstance(per["switch_cost"], str) and per["switch_cost"].startswith("unavailable"), (mem, per)
    # fix 9 (v0.2.7, Sol 13): "complete" is the gate's completeness -- the route facts included
    full = MS.capacity_numbers(doc, [cap_row(contiguous("admission", "prefill", "decode", "retire"), id="x")])
    assert full["per_request"]["x"]["switch_cost"] == 0.0              # a complete report with no conversion: 0


# ========================================================================== Controls and witnesses (I2 rule (a))
def test_a_required_control_reported_not_compared_blocks_pass(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "edit/E/t2"):                           # a different boundary on new1: REPORTED
        set_route(world, r, r["route"]["route"], r["route"]["restored_tokens"] - 1)
    a = verdict(world, recs)["checks"]["a_new1"]
    assert a["items"]["edit/E/t2"]["verdict"] == "REPORTED"
    assert a["verdict"] == "INCONCLUSIVE" and "edit/E/t2" in a["lost_controls"], a["inconclusive"][:3]


def test_a_witness_is_only_a_request_with_its_own_completed_restore(world, records):
    """A live route on a slot whose lineage starts at a restore (v0.2.5's `expanded_slot`) is no witness (v0.2.6)."""
    recs = S.deep(records)
    for r in rows(recs["new1"], "tool/D/t1"):                           # an earlier restore in tool/D's lineage
        ws = r["apc_memory"]["windows"]
        ws.insert(1, dict(ws[1], kind="restore"))
    a = verdict(world, recs)["checks"]["a_new1"]
    assert "tool/D/t2" not in a["witnesses"] and "tool/D/t3" not in a["witnesses"], a["witness_kind"]
    assert all(k == ["restore", "restore"] for k in a["witness_kind"].values())


def test_freeze_predicts_witnesses_by_the_same_definition():
    """The dry route model counts only restore-requiring cells (a compaction-only first turn is no predicted witness)."""
    def req(rid, arm_cell, new4_control=True):
        e4 = {"control": new4_control, "nominal": ["cold", 0], "require_windows": [], "require_any_windows": []}
        cells = {"old": {"nominal": ["cold", 0]}, "new4": e4,
                 **{a: dict(arm_cell) for a in MS.LIMITED_ARMS}}
        return {"id": rid, "case": rid.split("/")[0], "kind": "normal", "expect": cells}
    compact_only = {"nominal": ["cold", 0], "require_windows": ["compact"], "require_any_windows": []}
    restore = {"nominal": None, "route": ["apc"], "require_windows": ["restore"], "require_any_windows": []}
    d = MS.dry_route([req("x/A/t1", compact_only)])
    assert d["a_witness"] == {a: 0 for a in MS.LIMITED_ARMS}, d
    d = MS.dry_route([req("x/A/t1", compact_only), req("x/A/t2", restore)])
    # fix 9 (v0.2.7, Sol 6): a restore-requiring cell predicts a witness only when the freeze NAMES it as a
    # direct-restore control at the boundary common with new4
    assert d["a_witness"] == {a: 0 for a in MS.LIMITED_ARMS}, d
    named = dict(req("x/A/t2", restore), source="x/A/t1", witness_for=list(MS.LIMITED_ARMS),
                 witness_boundary=MS.WITNESS_BOUNDARY)
    named["expect"]["new4"].update(route=["live"])
    d = MS.dry_route([req("x/A/t1", compact_only), named])
    assert d["a_witness"] == {a: 1 for a in MS.LIMITED_ARMS}, d


def test_the_frozen_schedule_still_predicts_a_witness_per_limited_arm(world):
    d = world["schedule_doc"]["dry_route"]
    assert all(d["a_witness"][a] >= 1 for a in MS.LIMITED_ARMS) and not MS.dry_problems(d)
    assert d["a_witness"] == MS.dry_route(world["schedule_doc"]["requests"])["a_witness"]


# ============================================================================================ Loss attribution (I2)
def shortfall(world, records, boundary_of):
    """new1 reuses 10 tokens less than old on pressure/P/t2 (both processes), a loss of P's state recorded on that
    request at `boundary_of(old's cached_tokens)`."""
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:                                # the only loss record of P's state is this one
        for r in p["rows"]:
            if r["case"] == "pressure" and isinstance(r.get("apc_memory"), dict):
                r["apc_memory"]["losses"] = [x for x in r["apc_memory"].get("losses") or []
                                             if x.get("chat_boundary", 0) < 32000 or x.get("chat_boundary", 0) > 33500]
    for k, (o, n) in enumerate(zip(rows(recs["old"], "pressure/P/t2"), rows(recs["new1"], "pressure/P/t2"))):
        n["cached_tokens"] = o["cached_tokens"] - 10
        n["apc_memory"]["losses"] = [{"chat_boundary": boundary_of(o["cached_tokens"]), "reason": "evicted"}]
    return verdict(world, recs)["checks"]["c_new1"]


def test_a_loss_below_olds_reused_boundary_does_not_explain_the_shortfall(world, records):
    ok = shortfall(world, records, lambda old: old)                    # at OLD's reused boundary: explained
    assert ok["verdict"] != "FAIL" and [x["request"] for x in ok["explained_shortfalls"]] == ["pressure/P/t2"] * 2, ok
    bad = shortfall(world, records, lambda old: old - 5)               # above NEW's reuse, below OLD's: unattributed
    assert bad["verdict"] == "FAIL" and any("pressure/P/t2" in x for x in bad["fail"]), bad["fail"]


# ===================================================================================== Request ids (I2, I3)
@pytest.mark.parametrize("knobs,needle", [
    ({"response_id_at": {0: "chatcmpl-other"}}, "response id"),
    ({"response_id_at": {0: None}}, "response id"),
    # 9e: a /metrics latest without its request id is no abort by itself (the real worker never sends one; the report
    # is the stderr line with the route's id) -- see test_m87_s1_impl_v027.py
    ({"dup_route_line_at": 0}, "route line"),
])
def test_the_response_id_joins_the_route_line_and_the_memory_report(world, tmp_path, knobs, needle):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, **knobs)
    assert rc == MS.EXIT_ABORT, rc
    assert needle in aborted(out)["abort"], aborted(out)["abort"]


def test_a_duplicated_stderr_memory_report_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, latest_without_memory=True, dup_memory_line_at=0)
    assert rc == MS.EXIT_ABORT and "memory" in aborted(out)["abort"] and "duplicat" in aborted(out)["abort"]


def test_a_clean_run_records_the_joined_response_id(records):
    for arm, rec in records.items():
        for r in (x for p in rec["processes"] for x in p["rows"]):
            assert r["response_id"] == r["route"]["request_id"], (arm, r["id"])
            if arm != "old" and r["kind"] != "cancel":
                assert r["apc_memory_join"] == "request_id", (arm, r["id"])


def test_a_cancelled_streams_id_must_be_the_route_lines(world, tmp_path):
    idx = [r["id"] for r in world["schedule_doc"]["requests"]].index("cancel/C/t2")
    rc, out, _ = run_arm_with(world, "new1", tmp_path, response_id_at={idx: "chatcmpl-elsewhere"})
    assert rc == MS.EXIT_ABORT and "response id" in aborted(out)["abort"], aborted(out)["abort"]


class LateTerminal(S.FakeLive):
    """The cancelled request's terminal record lands after another request's: cleanup waits for THIS request's id."""

    def chat_cancel(self, *a, **kw):
        out = super().chat_cancel(*a, **kw)
        self.held = self.terminal.pop()
        self.terminal.append({"request_id": "chatcmpl-unrelated", "outcome": "done", "apc_memory": None})
        self.polls = 0
        return out

    def worker_metrics(self):
        if getattr(self, "held", None) is not None:
            self.polls += 1
            if self.polls > 2:
                self.terminal.append(self.held)
                self.held = None
        return super().worker_metrics()


def test_cancel_cleanup_is_awaited_for_the_cancelled_requests_own_id(world, tmp_path):
    rc, out, live = run_arm_with(world, "new1", tmp_path, cls=LateTerminal)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc != MS.EXIT_PASS else rc
    rec = json.loads(out.read_text())
    c = rows(rec, "cancel/C/t2")[0]["cancel"]
    assert c["terminal_outcome"] == "cancelled" and c["cleanup"]["request_id"] == rows(rec, "cancel/C/t2")[0][
        "route"]["request_id"]


class Resp:
    def __init__(self, body=None, lines=None, headers=None):
        self.body, self.lines, self.headers = body, [(x + "\n").encode() for x in (lines or [])], headers or {}

    def read(self):
        return json.dumps(self.body).encode()

    def __iter__(self):
        return iter(self.lines)

    def close(self):
        pass


def test_s34_send_captures_the_response_id_and_the_reply_fields_separately(monkeypatch):
    """Additive fields of the shared sender: `response_id` (the chat API `id`), the stream's chunk ids, the X-Request-ID
    header, and the raw reasoning / content as separate fields (never split out of the joined text)."""
    body = {"id": "chatcmpl-7", "choices": [{"message": {"role": "assistant", "content": "c", "reasoning": "r" + s34.SEP},
                                             "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 0}}}
    monkeypatch.setattr(s34, "post_raw", lambda path, b, headers, timeout: Resp(body=body))
    plain = s34.send({"id": "x", "headers": {}, "stream": False}, {}, 5.0)
    assert not {"response_id", "response_ids", "request_id_header", "reasoning", "content"} & set(plain)   # existing callers
    r = s34.send({"id": "x", "headers": {}, "stream": False}, {}, 5.0, capture_ids=True)
    assert r["response_id"] == "chatcmpl-7" and r["reasoning"] == "r" + s34.SEP and r["content"] == "c"
    assert {k: v for k, v in r.items() if k not in ("wall_s", "first_chunk_s")} == \
        {**{k: v for k, v in plain.items() if k not in ("wall_s", "first_chunk_s")},
         **{k: r[k] for k in ("response_id", "response_ids", "request_id_header", "reasoning", "content")}}
    lines = ["data: " + json.dumps({"id": "chatcmpl-9", "choices": [{"delta": {"content": "a"}}]}),
             "data: " + json.dumps({"id": "chatcmpl-9", "choices": [{"delta": {}, "finish_reason": "stop"}],
                                    "usage": {"completion_tokens": 1, "prompt_tokens": 2}}), "data: [DONE]"]
    monkeypatch.setattr(s34, "post_raw", lambda path, b, headers, timeout: Resp(lines=lines,
                                                                               headers={"X-Request-ID": "chatcmpl-9"}))
    r = s34.send({"id": "x", "headers": {}, "stream": True}, {}, 5.0, capture_ids=True)
    assert r["response_id"] == "chatcmpl-9" and r["response_ids"] == ["chatcmpl-9"] and r["request_id_header"] == "chatcmpl-9"


def test_the_cancel_stream_captures_its_chunk_ids(monkeypatch):
    lines = ["data: " + json.dumps({"id": "chatcmpl-5", "choices": [{"delta": {"content": "t"}}]})] * 4
    monkeypatch.setattr(s34, "post_raw", lambda path, body, headers, timeout: Resp(lines=lines))
    got = MS.M87Live.__new__(MS.M87Live).chat_cancel("r", {}, {}, 3, 5.0)
    assert got["response_ids"] == ["chatcmpl-5"] and got["response_id"] == "chatcmpl-5"


# =================================================================================================== Runtime
def test_the_listener_executable_must_be_the_probed_arm_interpreter(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, exe_override=sys.executable)
    assert rc == MS.EXIT_ABORT and "executable" in aborted(out)["abort"], aborted(out)["abort"]


def test_the_runner_records_the_os_resolved_executable(records):
    for arm, rec in records.items():
        for p in rec["processes"]:
            assert p["worker"]["executable"]["matches_probe"] is True, arm


def test_the_live_executable_is_resolved_by_the_os_not_the_driver():
    exe = MS.M87Live.__new__(MS.M87Live).worker_executable(os.getpid())
    assert os.path.realpath(exe) == os.path.realpath(sys.executable)


def test_worker_argv_differing_across_new_arms_refuses_compare(world, records):
    recs = S.deep(records)
    for p in recs["new2"]["processes"]:
        p["worker"]["argv"] = p["worker"]["argv"] + ["--prefill-step-size", "1024"]
    with pytest.raises(MS.Refused, match="argv"):
        verdict(world, recs)
    ok = S.deep(records)                                               # the policy flags alone may differ (they do)
    assert verdict(world, ok)["overall"] == "PASS"


def test_a_capacity_transport_fault_still_runs_the_exit_m50(world, tmp_path):
    from bench.tests.test_m87_s1_impl import passing_calibration, run_capacity
    rc, out, f = run_capacity(world, tmp_path, "new2", passing_calibration(), cap_oom_at=3,
                              failure_evidence={"oom_log"})                    # follow-up 9b: an evidenced OOM
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_FAIL and "router_exit" in rec and f.order.count("m50") == 2


def test_a_capacity_transport_fault_with_a_failing_exit_m50_aborts(world, tmp_path):
    from bench.tests.test_m87_s1_impl import passing_calibration, run_capacity

    class Late(S.FakeLive):
        def m50(self, entry=None):
            if entry is not None:
                raise MS.Abort("M50: served config drifted")
            return super().m50(entry)
    import bench.tests.m87_s1_impl_support as SS
    real = SS.FakeLive
    try:
        SS.FakeLive = Late
        rc, out, f = run_capacity(world, tmp_path, "new2", passing_calibration(), cap_oom_at=3,
                                  failure_evidence={"oom_log"})                # follow-up 9b: an evidenced OOM
    finally:
        SS.FakeLive = real
    assert rc == MS.EXIT_ABORT and "M50" in aborted(out)["abort"]


# ============================================================================================ Rendering provenance
class RevTok(S.FakeTok):
    init_kwargs = {"_commit_hash": "a" * 40}


def test_compare_refuses_a_tokenizer_at_another_revision(world, records):
    v = MS.compare(S.deep(records), *ctx(world), tokenizer=RevTok(), source_reader=world["source_reader"])
    assert v["overall"] == "REFUSED" and "revision" in v["refused"]


def test_record_fork_pins_must_equal_the_arm_proofs(world, records):
    recs = S.deep(records)
    recs["new2"]["pins"]["submodules"]["src/mlx-serve"]["checked_out"] = "0" * 40
    with pytest.raises(MS.Refused, match="pins"):
        verdict(world, recs)


def test_an_unresolved_reached_dependency_refuses_the_rendering_identity(world, records, monkeypatch):
    real = I1.source_identity

    def unresolved(fn, read, **kw):
        r = real(fn, read, **kw)
        return dict(r, unresolved=["mlx_vlm.x:y: from .z import w"])
    monkeypatch.setattr(I1, "source_identity", unresolved)
    MS._RENDER_MEMO.clear()
    try:
        v = verdict(world, S.deep(records))
    finally:
        MS._RENDER_MEMO.clear()
    assert v["overall"] == "REFUSED" and "unresolved" in v["refused"]


def test_a_boundary_above_the_requests_own_prompt_fails_regardless_of_slack(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "cancel/C/t2r"):                     # its exact bound (+ slack) is above its prompt
        set_route(world, r, r["route"]["route"], r["prompt_tokens_templated"] + 1)
    e = verdict(world, recs)["checks"]["expectations_new1"]
    assert e["verdict"] == "FAIL" and any("cancel/C/t2r" in x and "own prompt" in x for x in e["fail"]), e["fail"][:3]


def test_a_scrubbed_reply_contributes_no_retained_rendering(world, records):
    recs = S.deep(records)
    for arm in MS.ARMS:
        for r in rows(recs[arm], "edit/E/t1"):
            r["reply"]["content"] = r["reply"]["content"] + " $HOME"
            r["reply_scrubbed"] = ["content"]
    v = verdict(world, recs)
    assert v["exact_bound"]["scrubbed_renderings"], v["exact_bound"].get("scrubbed_renderings")
    e = v["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and any("edit/E/t2" in x and "scrubbed" in x for x in e["inconclusive"])


def test_reply_fields_are_taken_from_the_separate_response_fields():
    """A reasoning that itself contains the joined text's separator is recovered exactly (never split out of `text`)."""
    reasoning, content = "think" + s34.SEP + "more", "answer"
    res = {"text": reasoning + s34.SEP + content + s34.SEP, "reasoning": reasoning, "content": content,
           "tool_calls": [], "raw_sha256": {"reasoning": S.sha(reasoning), "content": S.sha(content)}}
    rep = MS.reply_of(res)
    assert rep["reasoning"] == reasoning and rep["content"] == content
    with pytest.raises(MS.Abort):
        MS.reply_of(dict(res, content="tampered"))


# ======================================================================================== Capacity workload (I3)
def test_the_registered_s35_shape_is_the_committed_records():
    assert MS.S35_REGISTERED == S.s35_registered()
    assert MS.S35_REGISTERED["roster_sha256"] == "c7a03e63c4b1289e04dfaa0d13b934b75c9336a2b03c98ba2b25e0a4b93f3460"
    assert (MS.S35_REGISTERED["target_tokens"], MS.S35_REGISTERED["tolerance_tokens"]) == \
        (s34.CAP_TARGET_TOKENS, s34.CAP_TOLERANCE_TOKENS)


def small_roster(tkw):
    """An internally consistent roster with SELF-DECLARED sizes (turn 1 at 1000 tokens)."""
    d = S.capacity_doc_rendered(tkw, target=1000)
    d["sizes"] = {"target_tokens": 1000, "tolerance_tokens": 100, "window_chars": 10_000}
    return d


def test_a_roster_with_self_declared_sizes_is_refused():
    tkw = {"enable_thinking": True}
    assert MS.capacity_doc_problems(S.capacity_doc_rendered(tkw), tkw) == []
    bad = MS.capacity_doc_problems(small_roster(tkw), tkw)
    assert any("registered" in x for x in bad), bad


def test_a_roster_not_derived_from_the_registered_s35_roster_is_refused():
    tkw = {"enable_thinking": True}
    d = S.capacity_doc_rendered(tkw)
    d["source_s35"]["roster_sha256"] = "0" * 64
    assert any("roster" in x for x in MS.capacity_doc_problems(d, tkw))


def cap_world_doc(world, arm, **kw):
    from bench.tests.test_m87_s1_impl import arm_tkw
    return S.capacity_doc_rendered(arm_tkw(world, arm), **kw)


def run_cap(world, tmp_path, arm, cdoc, **render):
    from bench.tests.test_m87_s1_impl import i1_record, passing_calibration
    cpath = S.dump(tmp_path / "capacity.json", cdoc)
    calp = S.dump(tmp_path / "cal.json", i1_record(world, arm, passing_calibration()))
    out = tmp_path / f"cap-{arm}.json"

    def factory(wt, registry, doc, log_path, extra_env=None):
        return S.FakeLive(arm, wt, None, capacity=cdoc)
    a = argparse.Namespace(arm=arm, arm_worktree=str(world["arms"][arm]), proof=str(world["proof"]), out=str(out),
                           capacity=str(cpath), calibration=str(calp), timeout=60.0, ready_timeout=5.0, worker_log=None)
    kw = {"tokenizer": S.FakeTok(), "v_config": S.CAP_CFG}
    kw.update(render)
    return MS.cmd_capacity(a, live_factory=factory, **kw), out


def test_the_capacity_runner_re_renders_every_body_before_launch(world, tmp_path):
    rc, out = run_cap(world, tmp_path, "new1", cap_world_doc(world, "new1"))
    assert rc == MS.EXIT_PASS, rc
    rec = json.loads(out.read_text())
    assert rec["re_render"]["requests"] == len(MS.CAP_LAYOUT) and rec["re_render"]["ok"] is True   # every body


@pytest.mark.parametrize("mutate,needle", [
    ("count", "re-render"),
    ("media", "media"),
    ("config", "config"),
])
def test_a_body_whose_re_rendering_differs_from_its_proof_is_refused(world, tmp_path, capsys, mutate, needle):
    if mutate == "media":
        d = cap_world_doc(world, "new1", media_in="capacity/two/B/t1")      # a placeholder the proof calls media-free
        render = {}
    elif mutate == "config":
        d = cap_world_doc(world, "new1")
        render = {"v_config": {"image_token_id": 5}}                        # V's config names other media ids
    else:
        d = cap_world_doc(world, "new1")
        r = d["requests"][3]                                               # A t2: no size bound, only the re-render
        r["frozen_prompt_tokens"] += 1                                     # proof and count agree, the rendering not
        d["media_check"]["requests"][r["id"]]["tokens"] += 1
        render = {}
    rc, out = run_cap(world, tmp_path, "new1", d, **render)
    err = capsys.readouterr().err
    assert rc == MS.EXIT_REFUSED and not out.exists() and needle in err, err[-400:]


# ============================================================================================ I1 reference proof
def ident(**over) -> dict:
    gen = {"function": "mlx_vlm.generate.ar.generate_step", "source_sha256": "ab" * 32, "draft_kind": "mtp",
           "drafter": "D"}
    d = {"structure": [], "ids": {"old": [1, 2], "new": [1, 2]}, "compare": I1.BYTE_COMPARE,
         "generator": {"old": dict(gen), "new": dict(gen)}}
    d.update(over)
    return d


def proof_ok(**over) -> dict:
    items = [{"name": "mlx_vlm.apc:_clone_prompt_cache_for_apc", "new_sha256": "c" * 64, "old_sha256": "c" * 64}]
    d = {"items": items, "digest": I1.source_digest(items), "identical": True, "unresolved": []}
    d.update(over)
    return d


def test_the_proof_is_checked_before_3b_is_graded():
    s = ident(structure=[{"path": "/0", "what": "tensor bytes"}])
    assert I1.identity_verdict(s, old_reference=proof_ok(), require_reference=True)["verdict"] == "FAIL"
    v = I1.identity_verdict(s, old_reference=None, require_reference=True)
    assert v["verdict"] == "INCONCLUSIVE" and "not graded" in v["reason"], v


def test_an_unresolved_dependency_makes_the_proof_refuse():
    assert I1.old_reference_problems(proof_ok()) == []
    assert any("unresolved" in x for x in I1.old_reference_problems(proof_ok(unresolved=["mlx_vlm.a:f: import q"])))


def test_a_leg_with_zero_accepted_drafts_is_inconclusive():
    ok = {"rounds": 4, "accepted": 6, "drafted": 12}
    assert I1.identity_verdict(ident(mtp={"old": ok, "new": ok}), old_reference=proof_ok(),
                               require_reference=True)["verdict"] == "PASS"
    zero = dict(ok, accepted=0)
    v = I1.identity_verdict(ident(mtp={"old": ok, "new": zero}), old_reference=proof_ok(), require_reference=True)
    assert v["verdict"] == "INCONCLUSIVE" and "accepted" in v["reason"]
    none = {"rounds": None, "accepted": None, "drafted": None}               # no speculative round ran on the leg
    assert I1.identity_verdict(ident(mtp={"old": ok, "new": none}), old_reference=proof_ok(),
                               require_reference=True)["verdict"] == "INCONCLUSIVE"


def test_the_continuation_records_the_drafters_counters_per_leg(monkeypatch):
    import numpy as np
    pytest.importorskip("mlx_vlm.generate")
    from mlx_vlm.generate import ar
    drafter = types.SimpleNamespace(speculative_total_rounds=10, speculative_total_accepted=20.0,
                                    speculative_total_drafted=30)

    def fake_step(*a, **kw):
        for t in (5, 6, 7):
            drafter.speculative_total_rounds += 1
            drafter.speculative_total_accepted += 2.0
            drafter.speculative_total_drafted += 3
            yield t, None
    monkeypatch.setattr(ar, "generate_step", fake_step)
    b = I1.Bench.__new__(I1.Bench)
    b.mx = types.SimpleNamespace(array=np.array)
    b.w2 = types.SimpleNamespace(reset_request_state=lambda lm: None, CHUNK=8, KV={})
    b.lm = b.model = None
    b.drafter = drafter
    out = b.continuation(None, [1, 2], {"temperature": 0.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0}, set())
    assert out == [5, 6, 7] and b.last_mtp == {"rounds": 3, "accepted": 6, "drafted": 9}


PKG3 = {
    "__init__.py": "",
    "b.py": "def helper(x):\n    return x\n\n\ndef other(x):\n    return -x\n",
    "a.py": "from .b import helper\n\n\ndef start(x):\n    return helper(x)\n",
}


@pytest.fixture()
def fakepkg3(tmp_path, monkeypatch):
    name = "m87v026fakepkg3"
    d = tmp_path / name
    d.mkdir()
    for f, src in PKG3.items():
        (d / f).write_text(src)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield name
    for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[k]


def test_source_identity_resolves_the_old_pins_own_bindings(fakepkg3):
    """Identical segments at both pins, but OLD binds `helper` to another function: not identical (OLD's bindings
    resolved); OLD importing from a module it does not have: unresolved, not identical."""
    name = fakepkg3
    mod = importlib.import_module(f"{name}.a")
    old = {f"{name}/{f}": src for f, src in PKG3.items()}
    assert I1.source_identity(mod.start, old.get, package=name)["identical"] is True
    old[f"{name}/a.py"] = PKG3["a.py"].replace("from .b import helper", "from .b import other as helper")
    r = I1.source_identity(mod.start, old.get, package=name)
    assert r["identical"] is False and f"{name}.a:start" in r["differ"], r
    old[f"{name}/a.py"] = PKG3["a.py"].replace("from .b import helper", "from .gone import helper")
    r = I1.source_identity(mod.start, old.get, package=name)
    assert r["identical"] is False and r["unresolved"], r


def test_the_old_reference_proof_walks_the_shipped_cache_types():
    pytest.importorskip("mlx_vlm.apc")
    r = I1.old_reference_proof(S.REAL_VLM_OLD, I1.OLD_REPO)      # fix 8b: a missing pin object raises, never skips
    want = {"mlx_vlm.models.cache:KVCache", "mlx_vlm.models.cache:ArraysCache", "mlx_vlm.models.cache:CacheList",
            "mlx_vlm.models.cache:PreallocKVCache", "mlx_vlm.turboquant:TurboQuantKVCache"}
    assert want <= set(r["starts"]) and want <= set(r["compared"]), sorted(set(r["compared"]))[:10]


# ============================================================ Follow-up 8b: a missing pin object fails loudly
ABSENT = "0123456789abcdef0123456789abcdef01234567"                 # no such commit in any store


def assert_names_pin_store_and_fetch(msg: str, pin: str = ABSENT):
    assert pin in msg and "src/mlx-vlm" in msg and "object store" in msg, msg
    assert f"git -C src/mlx-vlm fetch ../../../mlx-vlm {pin}" in msg, msg      # how to obtain it: the sibling fork


def test_git_show_reader_refuses_a_pin_absent_from_the_store_naming_it_and_how_to_fetch():
    with pytest.raises(I1.PinObjectMissing) as e:
        I1.git_show_reader(I1.OLD_REPO, ABSENT)
    assert isinstance(e.value, I1.Refused)
    assert_names_pin_store_and_fetch(str(e.value))


def test_compare_refusal_for_a_missing_pin_object_names_it():
    from bench.tests.test_m87_s1_impl_v025 import pin_recs, REAL_ARM_PINS
    MS._RENDER_MEMO.clear()
    r = MS.retention_render_identity(pin_recs({**REAL_ARM_PINS, "new4": ABSENT}))
    assert r["identical"] is False
    bad = [p for p in r["problems"] if "new4" in p]
    assert len(bad) == 1, r["problems"]
    assert_names_pin_store_and_fetch(bad[0])


def test_i1_run_refuses_a_missing_old_pin_object_naming_it(tmp_path, monkeypatch, capsys):
    from bench.tests.test_m87_s1_impl_v025 import i1_world
    a, out = i1_world(tmp_path, monkeypatch, old_pin=ABSENT)
    a.old_repo = str(I1.OLD_REPO)
    assert I1.cmd_run(a) == I1.EXIT_REFUSED and not out.exists()
    assert_names_pin_store_and_fetch(capsys.readouterr().err)


def test_the_fake_world_reader_fails_loudly_when_a_real_pin_is_absent(monkeypatch):
    """The fake world reads the installed mlx-vlm's pin (C481): a store without it is a setup error raised at world build,
    never a skip and never an obscure REFUSED in every compare."""
    monkeypatch.setattr(S, "installed_vlm_pin", lambda: ABSENT)
    with pytest.raises(I1.PinObjectMissing) as e:
        S.world_source_reader(("a" * 40, "b" * 40))
    assert_names_pin_store_and_fetch(str(e.value))
