"""Arm-side worker of `bench.stl_recert` (spec `s43 special-token criterion 2` v0.3): one long-lived process per (arm,
model), run by the ARM's own interpreter (`<arm>/.venv/bin/python -B -c <stl_recert.WORKER_BOOT> <this file> <side>`:
the bootstrap executes this file by path, so no argv element carries its source; cwd = the arm, the override variables
cleared, the arm's served cache settings, PYTHONDONTWRITEBYTECODE=1 -- nothing is written into the arm), fed JSON lines
on stdin, answering JSON lines on the protocol channel (the original stdout; everything the libraries print goes to
stderr). Stdlib only at import; the fork is imported lazily.

Sides.
  today  the stack-owned extractor on mlx-vlm 4cd6fd40: `today_ids` calls ONLY that release's own functions, in the
         order its chat-completions endpoint calls them, and returns the final logical input ids (spec criterion 2c).
         Mirror of 4cd6fd40 (paths relative to the fork's `mlx_vlm/`):
           server/openai.py 2673-2686   chat compaction is a server switch (default OFF); ON in this environment is
                                        refused (`unsupported`), never emulated
           server/openai.py 2726-2745   user media parts are collected; every message goes through
                                        `request_normalization._chat_message_to_prompt` (84-124: list content -> text,
                                        the 4cd6fd40 thinking strip `_strip_assistant_thinking` 64-81 on assistant
                                        strings, tool-call arguments parsed to dicts, reasoning_content copied to
                                        `reasoning`). A body with any part other than text / input_text is refused
                                        (`unsupported`, as `recertify_request` refuses it): media is out of scope.
           server/openai.py 2747-2753   `compaction.with_transient_context` (compaction.py 664-699), suffix and stable
           server/openai.py 2755-2756   `_normalize_instruction_messages`, `_ensure_effective_input` (HTTP 400 ->
                                        `rejected`)
           server/openai.py 2758-2762   `tools.policy._prepare_chat_tool_choice` (policy.py 46-114; HTTP 400 ->
                                        `rejected`)
           server/openai.py 2764-2766   `get_cached_model` -> here `load_today` (utils.py `load` 985-995 without the
                                        weights: the model package resolved by `get_model_and_args` (registers the
                                        fork's processor classes), `load_image_processor`, `load_processor(path, True,
                                        eos_token_ids=config eos)`, the image processor attached). The served `config` is
                                        `model.config` (needs the weights); the extractor passes the `load_config` dict,
                                        whose `model_type` is what `apply_chat_template` reads (prompt_utils.py
                                        1430-1431)
           server/openai.py 2793-2798   `server.app._build_gen_args(request, processor)` (app.py 238-247; any exception
                                        -> HTTP 400 -> `rejected`); tenant id = `APC_DEFAULT_TENANT` or None as
                                        `_read_tenant_id` without headers (app.py 250-261)
           server/openai.py 2831-2836   `gen_args.to_template_kwargs()`, plus `get_cache_alignment_kwargs()` when the
                                        request has a prefix policy (`prefix_policy`), plus `tool_choice`
           server/openai.py 2838-2848   `continuation.render_prompt(apply_chat_template, processor, config, messages,
                                        num_images=0, num_audios=0, video=None, tools=tools, **template_kwargs)` with the
                                        server package's `apply_chat_template` (what app.py 1391-1393 wires in)
           server/generation.py 2133-2153  `_cpu_preprocess`: `prepare_inputs(processor, prompts=prompt,
                                        image_token_index=config image_token_index, add_special_tokens=<served rule>)`;
                                        the served rule is `utils.should_add_special_tokens(model_type, processor)`
                                        (utils.py 2616-2627; the dispatch path's rule, generate/dispatch.py 746-756);
                                        `_cpu_preprocess`'s own rule (its model-type list) is reported beside it, and a
                                        model where the two rules differ is refused (`load` -> error)
  r1     `mlx_vlm.prompt_provenance.recertify_request(body, model_dir, prefix_policy=...)` of mlx-vlm 8432dd56; its
         `new_ids` are the r1 side, its `today_ids` a diagnostic (`emulation_agrees` in the driver).

Protocol (one JSON object per line). Every reply carries `"ok"`.
  -> {"op": "hello"}                       <- {executable, prefix, mlx_vlm_file, python, side, thinking_markers}
  -> {"op": "load", "model_dir": d, "snapshot_files": [...]}
                                           <- {model_dir (realpath), snapshot: {name: sha256}, add_special_tokens,
                                               add_special_rules, recertify: {module, file} (r1), modules: [...]}
  -> {"op": "body", "id": k, "body": {...}, "prefix_policies": [false, true], "probes": [...], "render": false}
     (`render` true, tests only: the today side's per-mode result also carries the rendered `prompt`)
                                           <- {"id": k, "modes": {"false"|"true": per-mode result}}
     per-mode result: today -> {ids | null, rejected, unsupported, error, literal_token_index}
                      r1    -> {ids (new_ids) | null, today_ids, rejected (recertify's {today, new} or the side's own),
                                affected, identical, normalisation_differs, thinking_literal, profile, model,
                                unsupported, error}
  -> {"op": "modules"}                     <- {modules: [every imported mlx_vlm module file]}
  -> {"op": "close"}                       <- {closed: true}; the process exits 0
`probes` (today side only): [{"window": text, "at": char index of the literal inside the window}] -- the token index
of the nearest literal: the first token of the today encoding whose character span reaches `render.find(window) +
at` (fast-tokenizer offsets; null when the window is not found verbatim or the offsets encoding is not the served ids).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

PROTOCOL = 1
# the snapshot files whose sha256 each side reports (present ones only); the driver compares them across the sides
SNAPSHOT_FILES = ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
                  "added_tokens.json", "chat_template.jinja", "chat_template.json", "processor_config.json",
                  "preprocessor_config.json", "video_preprocessor_config.json", "tokenizer.model", "vocab.json",
                  "merges.txt", "generation_config.json")
TEXT_PART_TYPES = ("text", "input_text")
CPU_PREPROCESS_GEMMA = ("gemma3", "gemma3n", "gemma4", "gemma4_unified")   # server/generation.py 2137-2142


class Unsupported(Exception):
    """A body this side does not reconstruct (media parts, compaction ON)."""


class Rejected(Exception):
    """The endpoint answers this body with an HTTP 4xx (detail kept)."""

    def __init__(self, status, detail):
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_shas(model_dir, names=SNAPSHOT_FILES) -> dict:
    out = {}
    for n in names:
        p = os.path.join(model_dir, n)
        if os.path.isfile(p):
            out[n] = sha256_file(p)
    return out


def module_files() -> list:
    """Every imported `mlx_vlm` module's file (namespace packages without a file are skipped)."""
    out = set()
    for name, mod in list(sys.modules.items()):
        if name == "mlx_vlm" or name.startswith("mlx_vlm."):
            f = getattr(mod, "__file__", None)
            if f:
                out.add(os.path.realpath(f))
    return sorted(out)


def media_part(body) -> str | None:
    """The first non-text content part of any message (its type), else None."""
    for i, m in enumerate((body or {}).get("messages") or []):
        content = m.get("content") if isinstance(m, dict) else None
        for part in content if isinstance(content, list) else ():
            kind = part.get("type") if isinstance(part, dict) else type(part).__name__
            if kind not in TEXT_PART_TYPES:
                return f"message {i} has a {kind!r} part"
    return None


def _status(exc):
    return getattr(exc, "status_code", None)


def _as_rejection(exc):
    """An HTTPException (4xx) or a request-schema ValidationError (FastAPI's 422), else None."""
    st = _status(exc)
    if isinstance(st, int) and 400 <= st < 500:
        return Rejected(st, getattr(exc, "detail", str(exc)))
    if type(exc).__name__ == "ValidationError":
        try:
            detail = json.loads(exc.json(include_url=False))
        except Exception:  # noqa: BLE001 -- the message is detail enough
            detail = str(exc)
        return Rejected(422, detail)
    return None


# ================================================================================================= today (4cd6fd40)
def today_functions() -> dict:
    """The 4cd6fd40 functions the endpoint calls (lazy imports)."""
    from mlx_vlm import server as server_pkg
    from mlx_vlm.prompt_utils import get_cache_alignment_kwargs
    from mlx_vlm.server import compaction, continuation
    from mlx_vlm.server import request_normalization as rn
    from mlx_vlm.server.app import _build_gen_args
    from mlx_vlm.server.openai import _ensure_effective_input
    from mlx_vlm.server.schemas import ChatRequest
    from mlx_vlm.tools.policy import _prepare_chat_tool_choice
    from mlx_vlm.utils import prepare_inputs
    return {"ChatRequest": ChatRequest, "chat_compaction_enabled": rn.chat_compaction_enabled,
            "chat_message_to_prompt": rn._chat_message_to_prompt, "with_transient_context": compaction.with_transient_context,
            "normalize_instruction_messages": rn._normalize_instruction_messages,
            "ensure_effective_input": _ensure_effective_input, "prepare_chat_tool_choice": _prepare_chat_tool_choice,
            "build_gen_args": _build_gen_args, "get_cache_alignment_kwargs": get_cache_alignment_kwargs,
            "render_prompt": continuation.render_prompt, "apply_chat_template": server_pkg.apply_chat_template,
            "prepare_inputs": prepare_inputs}


def load_today(model_dir):
    """(processor, config, add_special, rules): `utils.load` (utils.py 985-995) without the weights."""
    from pathlib import Path

    from mlx_vlm.utils import (get_model_and_args, load_config, load_image_processor, load_processor,
                               should_add_special_tokens)
    path = Path(model_dir)
    config = load_config(path)
    get_model_and_args(config=dict(config), model_path=path)     # registers the model package's processor classes
    image_processor = load_image_processor(path)
    processor = load_processor(path, True, eos_token_ids=config.get("eos_token_id"))
    if image_processor is not None:
        processor.image_processor = image_processor
    model_type = config.get("model_type")
    served = bool(should_add_special_tokens(model_type, processor))
    cpu = (getattr(processor, "chat_template", None) is None) if model_type in CPU_PREPROCESS_GEMMA else True
    return processor, config, served, {"should_add_special_tokens": served, "cpu_preprocess": bool(cpu)}


def today_render(body: dict, processor, config, prefix_policy: bool, fns: dict) -> str:
    """The rendered prompt 4cd6fd40's chat-completions endpoint gives `body` (order cited in the module docstring).
    Raises Rejected (HTTP 4xx) or Unsupported."""
    why = media_part(body)
    if why:
        raise Unsupported(why)
    if fns["chat_compaction_enabled"]():
        raise Unsupported("chat compaction is ON in this environment (the served stack ships it OFF)")
    try:
        request = fns["ChatRequest"].model_validate(body)
    except Exception as e:  # noqa: BLE001 -- FastAPI answers a schema failure 422
        rej = _as_rejection(e)
        if rej is None:
            raise
        raise rej from e
    processed = [fns["chat_message_to_prompt"](m.model_dump(exclude_none=True)) for m in request.messages]
    fns["with_transient_context"](processed, request, include_suffix=False)          # the stable copy (unused here)
    processed = fns["with_transient_context"](processed, request)
    try:
        fns["normalize_instruction_messages"](processed)
        fns["ensure_effective_input"](processed, images=[], audio=[])
        processed, tools, tool_choice = fns["prepare_chat_tool_choice"](processed, request.tools, request.tool_choice)
    except Exception as e:  # noqa: BLE001
        rej = _as_rejection(e)
        if rej is None:
            raise
        raise rej from e
    try:
        gen_args = fns["build_gen_args"](request, processor, tenant_id=os.environ.get("APC_DEFAULT_TENANT") or None)
    except Exception as e:  # noqa: BLE001 -- server/openai.py 2797-2798: any failure is HTTP 400
        raise Rejected(400, str(e)) from e
    template_kwargs = gen_args.to_template_kwargs()
    if prefix_policy:
        template_kwargs.update(fns["get_cache_alignment_kwargs"]())
    if tool_choice is not None:
        template_kwargs["tool_choice"] = tool_choice
    return fns["render_prompt"](fns["apply_chat_template"], processor, config, processed, num_images=0, num_audios=0,
                                video=None, tools=tools, **template_kwargs)


def ids_of(out) -> list:
    ids = out["input_ids"]
    if hasattr(ids, "reshape"):
        ids = ids.reshape(-1)
    if hasattr(ids, "tolist"):
        ids = ids.tolist()
    if ids and isinstance(ids[0], (list, tuple)):
        ids = [t for row in ids for t in row]
    return [int(t) for t in ids]


def today_ids(body, processor, config, prefix_policy, add_special, fns) -> tuple[list, str]:
    prompt = today_render(body, processor, config, prefix_policy, fns)
    out = fns["prepare_inputs"](processor, images=None, audio=None, videos=None, prompts=prompt,
                                image_token_index=config.get("image_token_index"), add_special_tokens=add_special)
    return ids_of(out), str(prompt)


def literal_token_index(prompt: str, ids: list, tokenizer, probes, add_special) -> int | None:
    """The token index of the nearest payload literal (see the module docstring), or None."""
    chars = []
    for p in probes or []:
        w, at = p.get("window"), p.get("at")
        if not isinstance(w, str) or not isinstance(at, int):
            continue
        k = prompt.find(w)
        if k >= 0:
            chars.append(k + at)
    if not chars:
        return None
    try:
        enc = tokenizer(prompt, add_special_tokens=add_special, return_offsets_mapping=True)
    except Exception:  # noqa: BLE001 -- a slow tokenizer has no offsets: the position stays unknown
        return None
    got = list(enc["input_ids"])
    if got and isinstance(got[0], (list, tuple)):
        got = list(got[0])
    if [int(t) for t in got] != list(ids):
        return None
    offs = enc["offset_mapping"]
    if offs and isinstance(offs[0], (list, tuple)) and offs[0] and isinstance(offs[0][0], (list, tuple)):
        offs = offs[0]
    target = min(chars)
    for i, (a, b) in enumerate(offs):
        if b > target and b > a:
            return i
    return None


# ============================================================================================================= r1
def r1_function():
    from mlx_vlm import prompt_provenance as pp
    return pp, pp.recertify_request


# ========================================================================================================== serve
class Worker:
    def __init__(self, side: str, fns=None):
        if side not in ("today", "r1"):
            raise SystemExit(f"unknown side {side!r}")
        self.side, self.fns = side, fns
        self.model_dir = None
        self.processor = self.config = self.add_special = self.tokenizer = None

    def hello(self) -> dict:
        import importlib.util as u
        spec = u.find_spec("mlx_vlm")
        markers = []
        try:
            from mlx_vlm.prompt_utils import THINKING_FORMATS
            markers = sorted({s for f in THINKING_FORMATS for s in (*f.openers, *f.closers)})
        except Exception as e:  # noqa: BLE001
            markers = {"error": f"{type(e).__name__}: {e}"}
        return {"side": self.side, "protocol": PROTOCOL, "executable": sys.executable, "prefix": sys.prefix,
                "python": sys.version.split()[0], "mlx_vlm_file": getattr(spec, "origin", None) if spec else None,
                "thinking_markers": markers}

    def load(self, model_dir, names=SNAPSHOT_FILES) -> dict:
        self.model_dir = os.path.realpath(model_dir)
        out = {"model_dir": self.model_dir, "snapshot": snapshot_shas(self.model_dir, names)}
        if self.side == "today":
            self.fns = self.fns or today_functions()
            self.processor, self.config, self.add_special, rules = load_today(self.model_dir)
            if rules["should_add_special_tokens"] != rules["cpu_preprocess"]:
                raise RuntimeError(f"the served add_special_tokens rules differ for this model: {rules}")
            self.tokenizer = getattr(self.processor, "tokenizer", self.processor)
            out.update(add_special_tokens=self.add_special, add_special_rules=rules)
        else:
            import inspect
            pp, fn = r1_function()
            out["recertify"] = {"module": pp.__name__, "file": os.path.realpath(pp.__file__),
                                "fn_file": os.path.realpath(inspect.getsourcefile(fn) or ""),
                                "signature": str(inspect.signature(fn))}
        out["modules"] = module_files()
        return out

    def one_mode(self, body, prefix_policy, probes, render=False) -> dict:
        if self.side == "today":
            res = {"ids": None, "rejected": None, "unsupported": None, "error": None, "literal_token_index": None}
            try:
                ids, prompt = today_ids(body, self.processor, self.config, prefix_policy, self.add_special, self.fns)
                res["ids"] = ids
                if render:            # tests only (the driver never asks: no prompt text leaves the worker)
                    res["prompt"] = prompt
                if probes:
                    res["literal_token_index"] = literal_token_index(prompt, ids, self.tokenizer, probes,
                                                                     self.add_special)
            except Rejected as e:
                res["rejected"] = {"status": e.status, "detail": e.detail}
            except Unsupported as e:
                res["unsupported"] = str(e)
            except Exception as e:  # noqa: BLE001 -- a body raised: reported, the driver makes the model ERROR
                res["error"] = f"{type(e).__name__}: {e}"
            return res
        res = {"ids": None, "today_ids": None, "rejected": None, "unsupported": None, "error": None, "affected": None,
               "identical": None, "normalisation_differs": None, "thinking_literal": None, "profile": None,
               "model": None}
        pp, fn = r1_function()
        try:
            r = fn(body, self.model_dir, prefix_policy=bool(prefix_policy))
        except pp.RecertificationUnsupported as e:
            res["unsupported"] = str(e)
            return res
        except Exception as e:  # noqa: BLE001
            rej = _as_rejection(e)
            if rej is not None:
                res["rejected"] = {"new": {"status": rej.status, "detail": rej.detail}, "today": None, "raised": True}
            else:
                res["error"] = f"{type(e).__name__}: {e}"
            return res
        get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
        new, old = get("new_ids"), get("today_ids")
        res.update(ids=None if new is None else [int(t) for t in new],
                   today_ids=None if old is None else [int(t) for t in old],
                   rejected=get("rejected"), affected=get("affected"), identical=get("identical"),
                   normalisation_differs=get("normalisation_differs"), thinking_literal=get("thinking_literal"),
                   profile=None if get("profile") is None else str(get("profile")), model=get("model"))
        return res

    def handle(self, msg: dict) -> dict:
        op = msg.get("op")
        if op == "hello":
            return self.hello()
        if op == "load":
            return self.load(msg["model_dir"], tuple(msg.get("snapshot_files") or SNAPSHOT_FILES))
        if op == "body":
            if self.model_dir is None:
                raise RuntimeError("body before load")
            modes = {}
            for p in msg.get("prefix_policies") or (False, True):
                modes[json.dumps(bool(p))] = self.one_mode(msg["body"], bool(p), msg.get("probes"),
                                                           render=bool(msg.get("render")))
            return {"id": msg.get("id"), "modes": modes}
        if op == "modules":
            return {"modules": module_files()}
        if op == "close":
            return {"closed": True}
        raise RuntimeError(f"unknown op {op!r}")


def serve(side: str, stdin=None, proto=None, fns=None) -> int:
    worker = Worker(side, fns)
    stdin = stdin or sys.stdin
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        msg = {}
        try:
            msg = json.loads(line)
            reply = {"ok": True, **worker.handle(msg)}
        except Exception as e:  # noqa: BLE001 -- a protocol / load failure: reported, the driver decides
            msg = msg if isinstance(msg, dict) else {}
            reply = {"ok": False, "op": msg.get("op"), "id": msg.get("id"), "error": f"{type(e).__name__}: {e}"}
        proto.write(json.dumps(reply) + "\n")
        proto.flush()
        if reply.get("closed"):
            return 0
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    side = argv[0] if argv else ""
    sys.dont_write_bytecode = True        # nothing is written into the arm (also `-B` / PYTHONDONTWRITEBYTECODE)
    # the protocol channel is the original stdout; anything a library prints goes to stderr
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return serve(side, sys.stdin, proto)


if __name__ == "__main__":
    sys.exit(main())
