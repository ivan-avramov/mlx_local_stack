"""Checker tests, delivery 5: does the driver's template input equal what the SERVER renders? V's real tokenizer / template from
the local HF cache (skipped with the reason when absent). The server, with the serial prefix policy on (every served arm),
also passes `preserve_thinking=True` (`prompt_utils.CACHE_ALIGNMENT_KWARGS`, added at `server/openai.py:2839-2840`) and merges
system messages / applies the tool-choice policy. Classes: [D] defect, [I] invariant, [N] new behaviour.
"""
from __future__ import annotations

import json

import pytest

from bench import m87_s1_served as MS
from bench.tests.m87_s1_checker.test_checker_round2 import world  # noqa: F401
from bench.tests import test_m87_s1_impl_template as T


@pytest.fixture(scope="module")
def real_tok():
    try:
        from transformers import AutoTokenizer
    except ImportError as e:
        pytest.skip(f"transformers unavailable: {e}")
    try:
        return AutoTokenizer.from_pretrained(MS.W.TOKENIZER, local_files_only=True)
    except (OSError, ValueError) as e:
        pytest.skip(f"V's tokenizer is not in the local HF cache: {type(e).__name__}: {e}")


def render(tok, msgs, tools, **extra):
    kw = {"tokenize": True, "add_generation_prompt": True, "enable_thinking": True}
    kw.update(extra)
    if tools:
        kw["tools"] = tools
    ids = tok.apply_chat_template(MS.served_messages(msgs), **kw)
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    return [int(x) for x in ids]


def test_the_template_reads_preserve_thinking_or_not(real_tok):
    t = real_tok.chat_template if isinstance(real_tok.chat_template, str) else json.dumps(real_tok.chat_template)
    print("template references preserve_thinking:", "preserve_thinking" in t)


# [D?] every carrying request must render identically with the server's cache-alignment kwarg
def test_server_cache_alignment_kwarg_does_not_change_any_prompt(world, real_tok):
    doc = world["schedule_doc"]
    replies = T.served_replies(doc)
    diffs = []
    for r in T.carrying(doc):
        msgs = MS.fill_messages(r["body"]["messages"], replies)
        tools = r["body"].get("tools")
        a = render(real_tok, msgs, tools)
        b = render(real_tok, msgs, tools, preserve_thinking=True)
        if a != b:
            diffs.append((r["id"], len(a), len(b), MS.lcp(a, b)))
    assert not diffs, f"the server's preserve_thinking=True renders differently from the driver on: {diffs}"


@pytest.mark.parametrize("reasoning", ["", "Thinking it over."])
@pytest.mark.parametrize("content", ["The answer.", ""])
def test_preserve_thinking_is_a_no_op_for_any_reply_shape(world, real_tok, reasoning, content):
    doc = world["schedule_doc"]
    replies = {r["id"]: {"content": content, "reasoning": reasoning,
                         "tool_calls": [T.SERVED_CALL] if r["id"] == "tool/D/t1" else []} for r in doc["requests"]}
    diffs = []
    for r in T.carrying(doc):
        msgs = MS.fill_messages(r["body"]["messages"], replies)
        tools = r["body"].get("tools")
        if render(real_tok, msgs, tools) != render(real_tok, msgs, tools, preserve_thinking=True):
            diffs.append(r["id"])
    assert not diffs, diffs


# [I] genuine positive: without the per-message normaliser the real template raises on the schedule's tool turn
def test_without_the_normaliser_the_real_template_fails(world, real_tok, monkeypatch):
    doc = world["schedule_doc"]
    r = next(q for q in doc["requests"] if q["id"] == "tool/D/t2")
    msgs = MS.fill_messages(r["body"]["messages"], T.served_replies(doc))
    kw = {"tokenize": True, "add_generation_prompt": True, "enable_thinking": True, "tools": r["body"]["tools"]}
    with pytest.raises(Exception, match="(?i)json string|arguments"):
        real_tok.apply_chat_template(msgs, **kw)                      # raw: arguments is a JSON string
    monkeypatch.setattr(MS, "served_messages", lambda m: [json.loads(json.dumps(x)) for x in m])
    with pytest.raises(MS.Refused, match="chat template failed"):
        MS.templated_ids(real_tok, msgs, r["body"]["tools"])


# [I] a template error refuses cleanly at freeze: rc 2, nothing written
def test_freeze_refuses_cleanly_on_a_template_error(world, tmp_path):
    from bench.tests import m87_s1_impl_support as S

    class Raising(S.FakeTok):
        def apply_chat_template(self, *a, **k):
            raise ValueError("template exploded")
    out = tmp_path / "s.json"
    assert MS.cmd_freeze(S.freeze_args(world, out), tokenizer=Raising()) == MS.EXIT_REFUSED
    assert not list(tmp_path.glob("s.json*"))


# [I] the server's system / tool-choice steps are no-ops for this schedule (no system message, no tool_choice)
def test_schedule_has_no_system_message_or_tool_choice(world):
    for r in world["schedule_doc"]["requests"]:
        assert all(m.get("role") not in ("system", "developer") for m in r["body"]["messages"]), r["id"]
        assert "tool_choice" not in r["body"], r["id"]
