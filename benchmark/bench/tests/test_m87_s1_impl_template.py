"""M87 stage 1 I2: the driver renders prompts exactly as the served path does (fix round 4).

The served path runs every message through `mlx_vlm.server.request_normalization._chat_message_to_prompt` before
templating (tool-call `arguments` JSON strings parsed into objects, thinking stripped from prior assistant content). The
fakes cannot see a template-only divergence, so the schedule's tool and multi-turn bodies are rendered here with V's REAL
tokenizer and chat template from the local HF cache (skipped, with the reason, when it is absent). No model, no GPU.
"""
from __future__ import annotations

import json

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

SERVED_CALL = {"id": "call_served_0", "type": "function",
               "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})}}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87tpl")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def real_tok():
    try:
        from transformers import AutoTokenizer
    except ImportError as e:
        pytest.skip(f"transformers unavailable: {e}")
    try:
        return AutoTokenizer.from_pretrained(MS.W.TOKENIZER, local_files_only=True)
    except (OSError, ValueError) as e:
        pytest.skip(f"V's tokenizer {MS.W.TOKENIZER} is not in the local HF cache: {type(e).__name__}: {e}")


def served_replies(doc: dict) -> dict:
    """A served reply for every request, shaped as the router returns them: tool calls with JSON-string arguments,
    reasoning, and (on non-tool turns) a stray thinking block left in the content."""
    out = {}
    for r in doc["requests"]:
        if r["id"] == "tool/D/t1":
            out[r["id"]] = {"content": "", "reasoning": "I should call the tool.", "tool_calls": [SERVED_CALL]}
        else:
            out[r["id"]] = {"content": "<think>leftover thought</think>\n\nThe answer.", "reasoning": "Thinking it over.",
                            "tool_calls": []}
    return out


def carrying(doc: dict) -> list:
    """The schedule's tool and multi-turn requests (every body that carries a reply or holds a tool turn)."""
    return [r for r in doc["requests"] if r["case"] == "tool" or r.get("carries")]


def test_the_driver_renders_through_the_served_normaliser(world):
    from mlx_vlm.server.request_normalization import _chat_message_to_prompt

    doc = world["schedule_doc"]
    replies = served_replies(doc)
    seen = []

    class Recording(S.FakeTok):
        def apply_chat_template(self, messages, **kw):
            seen.append(messages)
            return super().apply_chat_template(messages, **kw)

    for r in carrying(doc):
        body = MS.fill_body(r["body"], replies)
        MS.templated_ids(Recording(), body["messages"], body.get("tools"))
        assert seen[-1] == [_chat_message_to_prompt(json.loads(json.dumps(m))) for m in body["messages"]], r["id"]
    calls = [tc for msgs in seen for m in msgs for tc in m.get("tool_calls") or []]
    assert calls and all(isinstance(tc["function"]["arguments"], dict) for tc in calls)


def test_the_schedule_bodies_render_with_vs_real_template(world, real_tok):
    doc = world["schedule_doc"]
    reqs = carrying(doc)
    assert {"tool/D/t1", "tool/D/t2", "tool/D/t3"} <= {r["id"] for r in reqs} and len(reqs) > 3
    served = served_replies(doc)
    for r in reqs:
        carried = r.get("carries") or []
        calls = {m["carry_call"] for m in r["body"]["messages"] if "carry_call" in m}
        nominal = {c: {"content": "", "tool_calls": [MS.TOOL_CALL] if c in calls else []} for c in carried}
        probe = {c: MS.PROBE_REPLY for c in carried}
        tools = r["body"].get("tools")
        t_nom = MS.templated_ids(real_tok, MS.fill_messages(r["body"]["messages"], nominal), tools)
        t_probe = MS.templated_ids(real_tok, MS.fill_messages(r["body"]["messages"], probe), tools)
        t_served = MS.templated_ids(real_tok, MS.fill_body(r["body"], served)["messages"], tools)
        assert t_nom and all(isinstance(x, int) for x in t_nom), r["id"]
        # the prefix no reply can change (freeze's fixed_len, on the real template) holds for a served reply too:
        # run's drift check compares exactly this prefix
        fixed = MS.lcp(t_nom, t_probe) if carried else len(t_nom)
        assert fixed > 0 and t_served[:fixed] == t_nom[:fixed], r["id"]
        text = real_tok.decode(t_served)
        assert "leftover thought" not in text, r["id"]          # prior assistant thinking stripped, as served
        if r["id"] in ("tool/D/t2", "tool/D/t3"):
            assert "Paris" in text and MS.TOOL_RESULT in text, r["id"]


def test_raw_tool_messages_fail_vs_real_template(world, real_tok):
    """Known positive: without the normaliser the real template refuses the served tool call (the freeze crash), so the
    test above can see a template-only divergence."""
    doc = world["schedule_doc"]
    r = next(x for x in doc["requests"] if x["id"] == "tool/D/t2")
    raw = MS.fill_body(r["body"], served_replies(doc))["messages"]
    with pytest.raises(Exception, match="JSON string"):
        real_tok.apply_chat_template(raw, tools=r["body"]["tools"], tokenize=True, add_generation_prompt=True,
                                     enable_thinking=True)


# ------------------------------------------------------------------- v0.2.3: the driver's ids = the server's rendering
@pytest.fixture(scope="module")
def v_config():
    try:
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(MS.W.TOKENIZER, "config.json", local_files_only=True)
    except Exception as e:  # noqa: BLE001  absent from the local HF cache (or no hub client): skipped, named
        pytest.skip(f"V's config.json is not in the local HF cache: {type(e).__name__}: {e}")
    with open(path) as f:
        return json.load(f)


def deployed_entry() -> dict:
    """V's entry in the committed registry (its generation_defaults are what mlx-serve forwards to the worker)."""
    return MS.s34.registry_entry(MS.paths.registry_path())[1]


def server_ids(real_tok, config, body, entry, monkeypatch) -> list:
    """The prompt ids as the served path builds them, through the pinned mlx_vlm's own code: the registry
    generation_defaults in MLX_VLM_GENERATION_DEFAULTS (as mlx-serve passes them), `_build_gen_args` on the body as a
    `ChatRequest`, `to_template_kwargs` + the cache-alignment kwargs (the serial path), the per-message normaliser, then
    `prompt_utils.apply_chat_template` and the tokenizer."""
    import mlx_vlm.server as server
    from mlx_vlm.prompt_utils import apply_chat_template, get_cache_alignment_kwargs
    from mlx_vlm.server.request_normalization import _build_gen_args, _chat_message_to_prompt

    monkeypatch.setenv("MLX_VLM_GENERATION_DEFAULTS", json.dumps(entry["generation_defaults"]))
    args = _build_gen_args(server.ChatRequest(**json.loads(json.dumps(body))))
    kw = args.to_template_kwargs()
    kw.update(get_cache_alignment_kwargs())
    msgs = [_chat_message_to_prompt(json.loads(json.dumps(m))) for m in body["messages"]]
    prompt = apply_chat_template(real_tok, config, msgs, tools=body.get("tools"), **kw)
    return list(real_tok.encode(prompt, add_special_tokens=False))


@pytest.mark.parametrize("rid", ["alt/A/t2", "tool/D/t3"])       # a multi-turn body without tools; with tools
def test_driver_ids_equal_the_servers_rendering(world, real_tok, v_config, monkeypatch, rid):
    entry = deployed_entry()
    tkw = MS.served_template_kwargs(entry)
    assert tkw["reasoning_effort"] == "medium"
    r = next(x for x in world["schedule_doc"]["requests"] if x["id"] == rid)
    assert bool(r["body"].get("tools")) == (rid == "tool/D/t3")
    body = MS.fill_body(r["body"], served_replies(world["schedule_doc"]))
    driver = MS.templated_ids(real_tok, body["messages"], body.get("tools"), tkw)
    srv = server_ids(real_tok, v_config, body, entry, monkeypatch)
    assert driver == srv, (rid, len(driver), len(srv))
    # known positive: without the worker's kwargs (the L23 defect) the driver is off -- V's xhigh default block
    bare = MS.templated_ids(real_tok, body["messages"], body.get("tools"))
    assert len(bare) > len(srv) and bare != srv
    print(rid, "server", len(srv), "driver", len(driver), "without kwargs", len(bare), "offset", len(bare) - len(srv))


class FailingTok(S.FakeTok):
    def apply_chat_template(self, messages, **kw):
        if any(m.get("tool_calls") for m in messages):
            raise RuntimeError("Tool call arguments for function \"probe\" were passed as a JSON string.")
        return super().apply_chat_template(messages, **kw)


def test_freeze_refuses_named_when_templating_fails(world, capsys):
    out = world["root"] / "refused-schedule.json"
    assert MS.cmd_freeze(S.freeze_args(world, out), tokenizer=FailingTok()) == MS.EXIT_REFUSED
    err = capsys.readouterr().err
    assert "REFUSED:" in err and "chat template failed" in err and "RuntimeError" in err
    assert not out.exists() and not MS.ids_path(out).exists()


def test_a_template_failure_refuses_named():
    """templated_ids refuses, named (serve_scheduled turns it into the run's Abort, never a traceback)."""
    with pytest.raises(MS.Refused, match="chat template failed"):
        MS.templated_ids(FailingTok(), [{"role": "user", "content": "x"},
                                        {"role": "assistant", "content": "", "tool_calls": [MS.PROBE_CALL]}])
