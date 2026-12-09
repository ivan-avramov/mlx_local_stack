"""A deterministic stand-in for V's tokenizer + chat template (hermetic: no HF cache, no network).

The count is a pure function of the messages (1 token per 4 characters of the rendered template, plus the generation prompt),
shared by the child-process fake `transformers` module (the instrument's side) and the fake worker (the served side), so a frozen
count and a served count agree to a few tokens whichever flags the instrument passes to the template.
"""
from __future__ import annotations

import json


def _text(c) -> str:
    if c is None:
        return ""
    return c if isinstance(c, str) else json.dumps(c, sort_keys=True)


def render(messages, add_generation_prompt: bool = True) -> str:
    parts = []
    for m in messages:
        body = _text(m.get("content"))
        if m.get("tool_calls"):
            body += json.dumps(m["tool_calls"], sort_keys=True)
        parts.append(f"<|{m.get('role')}|>{body}<|end|>")
    if add_generation_prompt:
        parts.append("<|assistant|>")
    return "".join(parts)


def count(text: str) -> int:
    return (len(text) + 3) // 4


def tokens_of(body: dict) -> int:
    """What the fake worker serves as `prompt_tokens` for a request body (default flags)."""
    return count(render(body.get("messages") or []))


class FakeTokenizer:
    name_or_path = "fake"

    def __init__(self, name=None, log=None):
        self.name_or_path = name
        self.tokenizer = self

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True, return_dict=False, **kw):
        text = render(messages, add_generation_prompt)
        if not tokenize:
            return text
        ids = list(range(count(text)))
        return {"input_ids": ids} if return_dict else ids

    def encode(self, text, add_special_tokens=True, **kw):
        return list(range(count(text)))

    def __call__(self, text, **kw):
        return {"input_ids": self.encode(text)}

    def decode(self, ids, **kw):
        return "x" * len(ids)
