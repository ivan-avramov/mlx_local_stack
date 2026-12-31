"""Checker tests, delivery 6 (spec v0.2.3): content-only carries, the convergence rule and its INCONCLUSIVE scope, the served
template kwargs, the chosen values. Classes: [I] invariant, [N] new behaviour, [D] defect.
"""
from __future__ import annotations

import json
import math

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests.m87_s1_checker.test_checker_round2 import world  # noqa: F401
from bench.tests.m87_s1_checker.test_checker_served import Recording, recs, verdict, rows, set_reply


def run_with(world, arm, root, **knobs):
    out = root / f"{arm}.json"
    holder = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = Recording(arm, wt, world["schedule_doc"])
        f.sent = []
        for k, v in knobs.items():
            setattr(f, k, v)
        holder["live"] = f
        return f
    rc = MS.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    assert rc == 0
    return json.loads(out.read_text())


def all_runs(world, tmp_path_factory, name, **knobs):
    root = tmp_path_factory.mktemp(name)
    return {arm: run_with(world, arm, root, **knobs) for arm in MS.ARMS}


@pytest.fixture(scope="module")
def clean(world, tmp_path_factory):
    return all_runs(world, tmp_path_factory, "v023clean")


# ---- [I] REPLACED in delivery 8 (spec v0.2.5: "no credit for an earlier request's generated span"): the span cap tests
# (`test_generated_span_is_capped_at_the_budget_constant`, and round2's `test_generated_span_is_capped`) are retired with the
# helper; what they protected (a bound that cannot be widened by a recorded reply length) is asserted below.
@pytest.mark.parametrize("tokens", [0, 1, 511, 8192, 10 ** 9, -1, None])
def test_the_exact_bound_gives_no_credit_for_any_recorded_reply_length(world, clean, tokens):
    assert not hasattr(MS, "generated_span")
    sdoc = world["schedule_doc"]
    ids = world["ids"]
    base = MS.rows_of(recs({a: (clean[a], None) for a in MS.ARMS})["new1"])[1]
    want = MS.exact_hi(sdoc, ids, base)
    import copy
    other = copy.deepcopy(base)
    for r in other.values():
        if r.get("identity"):
            r["identity"]["completion_tokens"] = tokens
    assert MS.exact_hi(sdoc, ids, other) == want


# ---- [I] carries: content and tool calls only, never any reasoning field
def test_carried_message_never_has_reasoning():
    reply = {"content": "ok", "reasoning": "secret thoughts", "tool_calls": [{"id": "x", "function": {"name": "f", "arguments": "{}"}}]}
    m = MS.carried_message(reply)
    assert set(m) <= {"role", "content", "tool_calls"}
    assert "secret thoughts" not in json.dumps(m)
    assert MS.carried_message({"content": None, "reasoning": "r", "tool_calls": []}) == {"role": "assistant", "content": ""}


def test_no_sent_body_carries_reasoning(world, clean):
    for arm in MS.ARMS:
        # recorded bodies are rebuilt by compare; check the live objects through the recorded reply + fill_body
        sdoc = world["schedule_doc"]
        for p in clean[arm]["processes"]:
            replies = {}
            for row in p["rows"]:
                req = next(r for r in sdoc["requests"] if r["id"] == row["id"])
                body = MS.fill_body(req["body"], replies)
                assert all(not any("reasoning" in k for k in m) for m in body["messages"])
                if row.get("reply") is not None:
                    replies[row["id"]] = row["reply"]


# ---- [I] a non-converged source can never PASS or FAIL a comparison that consumes it
CARRIED = ["alt/A/t1", "edit/E/t1", "branch/F/t1", "tool/D/t1", "pressure/P/t1"]


@pytest.mark.parametrize("src", CARRIED)
@pytest.mark.parametrize("arm", ["new1", "new4", "old"])
def test_unconverged_source_makes_its_continuations_inconclusive(world, clean, tmp_path_factory, src, arm):
    root = tmp_path_factory.mktemp("v023u")
    rr = recs({a: (clean[a], None) for a in MS.ARMS})
    rr[arm] = run_with(world, arm, root, length_ids={src})
    v = verdict(world, rr)
    assert v["overall"] in ("INCONCLUSIVE", "FAIL")       # never PASS
    conts = [r["id"] for r in world["schedule_doc"]["requests"] if src in (r.get("carries") or [])]
    assert conts
    touched = {"old": ["c_new1", "c_new2", "c_new4"], "new1": ["a_new1", "c_new1"], "new4": ["a_new1", "a_new2", "c_new4"]}[arm]
    for cname in touched:
        for rid in conts:
            item = v["checks"][cname]["items"].get(rid)
            if item is not None:
                assert item["verdict"] in ("INCONCLUSIVE", "REPORTED"), (cname, rid, item)
    assert v["non_controls"]["count"] >= len(conts) or arm == "new4"


# ---- [I] a digest difference on a continuation whose source did not converge is INCONCLUSIVE, never FAIL
def test_digest_difference_on_a_non_control_is_not_a_fail(world, clean, tmp_path_factory):
    root = tmp_path_factory.mktemp("v023d")
    rr = recs({a: (clean[a], None) for a in MS.ARMS})
    rr["new1"] = run_with(world, "new1", root, length_ids={"edit/E/t1"})
    for r in rows(rr["new1"], "edit/E/t2"):
        set_reply(r, "reasoning", "a different thought")      # the reply and its digest (v0.2.5)
    v = verdict(world, rr)
    assert "edit/E/t2" not in v["checks"]["c_new1"]["fail"]
    assert v["checks"]["c_new1"]["items"]["edit/E/t2"]["verdict"] == "INCONCLUSIVE"


# ---- [I] an unrelated FAIL still stands next to non-control INCONCLUSIVE
def test_an_independent_fail_stands_next_to_non_controls(world, clean, tmp_path_factory):
    root = tmp_path_factory.mktemp("v023f")
    rr = recs({a: (clean[a], None) for a in MS.ARMS})
    rr["new2"] = run_with(world, "new2", root, length_ids={"alt/A/t1"})
    for r in rows(rr["new2"], "shared_prefix/G/t1"):
        set_reply(r, "reasoning", "another thought")           # the reply and its digest (v0.2.5)
    assert verdict(world, rr)["overall"] == "FAIL"


# ---- [I] an empty content on a source is no control (server retains nothing for it)
def test_empty_content_source_is_no_control(world, clean, tmp_path_factory):
    root = tmp_path_factory.mktemp("v023e")
    rr = recs({a: (clean[a], None) for a in MS.ARMS})
    rr["new1"] = run_with(world, "new1", root, empty_ids={"branch/F/t1"})
    v = verdict(world, rr)
    assert v["overall"] != "PASS"
    assert v["checks"]["c_new1"]["items"]["branch/F/t2"]["verdict"] in ("INCONCLUSIVE", "REPORTED")


# ---- [I] the convergence rule itself
@pytest.mark.parametrize("fin,content,calls,conv", [
    ("stop", "x", [], True), ("stop", "  ", [], False), ("stop", "", [], False), ("length", "x", [], False),
    ("tool_calls", "", [{"id": "c"}], True), ("tool_calls", "", [], False), ("stop", "x", [{"id": "c"}], True),
    (None, "x", [], False)])
def test_reply_unconverged_rule(fin, content, calls, conv):
    r = {"identity": {"finish_reason": fin}, "reply": {"content": content, "reasoning": "", "tool_calls": calls}}
    assert (MS.reply_unconverged(r) is None) is conv


# ---- [I] chosen values hold the spec's constraints
def test_value_constraints():
    assert MS.CHAT_STEP > MS.BOUNDARY_SLACK + 2 * MS.REPLY_SPAN
    assert MS.REPLY_SPAN >= MS.MAX_TOKENS
    assert MS.GATE_T - MS.CROSS_T1 > MS.MAX_TOKENS + MS.LOOKAHEAD
    cap = MS.KV_CAP
    # the largest pressure chat at the designer's inputs (22.24 GB, 70 KB per token)
    n = MS.pressure_tokens(22_240_000_000, 70_000)
    big = n + 2 * MS.CHAT_STEP
    assert big + MS.REPLY_SPAN + MS.MAX_TOKENS + MS.LOOKAHEAD + 600 <= cap, big
    assert 3 * n * 70_000 >= 1.25 * 22_240_000_000


def test_timeout_default_follows_the_formula():
    import argparse
    ap = MS.build_parser() if hasattr(MS, "build_parser") else None
    want = math.ceil(1.5 * (262144 / 200 + MS.MAX_TOKENS / 5))
    src = open(MS.__file__).read()
    assert str(want) in src, want


# ---- [I] template kwargs: the registry's deployed fields, alignment kwarg, effort aliases
def test_served_template_kwargs_from_the_registry():
    entry = {"generation_defaults": {"reasoning_effort": "medium", "thinking_budget": 81920}}
    kw = MS.served_template_kwargs(entry)
    assert kw["enable_thinking"] is True and kw["reasoning"] is True
    assert kw["reasoning_effort"] == kw["reasoning_strength"] == "medium"
    assert kw["thinking_budget"] == 81920 and kw["preserve_thinking"] is True
    none = MS.served_template_kwargs({"generation_defaults": {}})
    assert "reasoning_effort" not in none and "thinking_budget" not in none


def test_schedule_records_the_template_kwargs_and_no_reasoning_carry(world):
    doc = world["schedule_doc"]
    s = json.dumps(doc)
    assert doc.get("reasoning_carried") is False or doc.get("params", {}).get("reasoning_carried") is False \
        or '"reasoning_carried": false' in s
    assert "template_kwargs" in s
