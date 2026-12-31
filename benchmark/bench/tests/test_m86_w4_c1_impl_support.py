"""Shared fakes for the M86 W4 C1 tests (no model, no GPU, no router). Collected by pytest; holds no tests.

`make_world`: the served instrument's git world (`m86_w4_served_impl_support.build_world`) plus a committed
`benchmark/results/m76/ids.json` (A5 task seeds), the three arms and their proof, and a C1 ids file frozen with `StandIn`
(4 characters per token; the chat template adds 10 tokens per message and 3 for the generation prompt). `FakeC1Live` is the
router + worker of one arm by the W4 routing rules for a crossing item (V_T: exact routes then mma; V: mma; X: exact).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path

from bench import m86_w4_c1 as C1
from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S

A5_SEEDS = (11, 22, 33)
HF = S.HF


class StandIn:
    """A tokenizer stand-in: ceil(len / 4) tokens per message content + 10 per message + 3 (generation prompt)."""
    name_or_path = "standin"
    init_kwargs: dict = {}
    chat_template = "standin-template"

    def __init__(self):
        self.calls = []

    def apply_chat_template(self, messages, add_generation_prompt=True, tokenize=True, **kw):
        assert tokenize is True and add_generation_prompt is True
        self.calls.append(dict(kw))
        n = sum(-(-len(m.get("content") or "") // 4) + 10 for m in messages) + 3
        h = int(hashlib.sha256("".join(m.get("content") or "" for m in messages).encode()).hexdigest()[:6], 16)
        return [h] + list(range(n - 1))


def make_world(root: Path, tokenizer=None) -> dict:
    world = S.build_world(root)
    repo = world["repo"]
    a5 = {"axes": {"longctx": {"items": [{"id": f"a5-{s}", "task_seed": s} for s in A5_SEEDS],
                                "smoke_items": [{"id": "smoke", "task_seed": 44}]}}}
    (repo / "benchmark" / "results" / "m76").mkdir(parents=True)
    (repo / C1.A5_IDS).write_text(json.dumps(a5))
    S.sh(["git", "add", C1.A5_IDS], repo)              # not `add -A`: the gitlinks have no working-tree directories
    S.sh(["git", "commit", "-q", "-m", "a5 ids"], repo)
    world["base"] = S.sh(["git", "rev-parse", "HEAD"], repo)
    shas = {sub: world["forks"][name][1] for sub, name in W.SUBMODULES}
    world["shas"] = shas
    world["arms_dir"] = root / "workdir" / "arms"
    world["arms"] = {}
    for arm in W.ARMS:
        wt = world["arms_dir"] / arm
        W.make_arm(repo, world["base"], wt, arm, shas, sync=False)
        world["arms"][arm] = wt
    world["proof"] = S.dump(root / "proof.json", W.prove(world["arms_dir"], world["base"], shas))
    ids = root / "ids.json"
    a = argparse.Namespace(out=str(ids), repo=str(repo), base="HEAD", tokenizer_factory=None)
    assert C1.cmd_freeze(a, tokenizer=tokenizer or StandIn()) == 0
    world["ids"] = ids
    world["ids_doc"] = json.loads(ids.read_text())
    return world


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def answer_for(item: dict) -> str:
    if item["task"] == "retrieval":
        return ", ".join(item["expected"]["needles"])
    return f"The chain resolves. ANSWER: {item['expected']['answer']}"


def response(reasoning: str, content: str, *, finish="stop", ct=300, pt=0, cached=0) -> dict:
    return {"text": reasoning + W.s34.SEP + content + W.s34.SEP, "role": "assistant", "reasoning_chars": len(reasoning),
            "content_chars": len(content),
            "raw_sha256": {"reasoning": sha(reasoning), "content": sha(content), "text": sha(reasoning + content),
                           "tool_calls": sha("[]")},
            "finish_reason": finish, "completion_tokens": ct, "prompt_tokens": pt, "cached_tokens": cached,
            "draft": {"draft_kind": "mtp", "draft_n": 120}, "wall_s": 1.0}


class FakeC1Live(S.FakeLive):
    """The router + worker of one arm for C1: crossing routes, graded answers. Knobs: `wrong` (items answered wrongly),
    `dnf` (items finishing by length), `no_cross` (V_T items with no mma), `prompt_override` {item: tokens},
    `transport_item`, `drift` (items answered differently, e.g. in a repeat), C1c log behaviour."""

    def __init__(self, arm, ids_doc, wt, extra_env=None, log=None):
        super().__init__(arm, {"fixtures": []}, wt)
        self.ids_doc = ids_doc
        self.by = C1.items_by_id(ids_doc)
        self.extra_env = dict(extra_env or {})
        self.wrong: set = set()
        self.dnf: set = set()
        self.no_cross: set = set()
        self.c1_prompt: dict = {}
        self.transport_item = None
        self.drift: set = set()
        self.chats: list = []
        self.c1c_canon = 40
        self.c1c_bad_line = None
        self.c1c_no_line = False
        self.c1c_no_t2_line = False
        self.c1c_cached_delta = -2
        self.c1c_t2_gates = None
        self.c1c_pt_delta = 0             # served turn-2 prompt_tokens = the body's StandIn templated count + this
        self.c1c_delay = 0.0              # seconds after the response before a turn's retention lines land in the log
        self.c1c_R: dict = {}
        self.timers: list = []

    def worker_facts(self):
        f = super().worker_facts()
        f["env"].update({k: str(v) for k, v in self.extra_env.items()})
        return f

    def _crossing_routes(self, iid):
        if self.arm == "v":
            return {"mma": 45, "gate:v1": 0, "native:verify": 4}
        if self.arm == "x":
            return {"d2_verify": 45, "native:verify": 4}
        if iid in self.no_cross:
            return {"d2_verify": 45, "gate:exact": 45, "native:verify": 4}
        return {"d2_verify": 30, "gate:exact": 30, "mma": 15, "gate:v1": 15, "native:verify": 4}

    def chat(self, rid, headers, body, timeout):
        i = self.requests
        self.requests += 1
        parts = rid.split("/")
        self.chats.append((rid, headers.get(W.SESSION_HEADER)))
        if self.transport_item is not None and parts[0] == self.transport_item:
            raise W.Transport(f"{rid}: ConnectionResetError")
        if parts[0] == "c1c":
            return self._c1c(parts[1], int(parts[2][1:]), body)
        iid = parts[0]
        it = self.by[iid]
        assert C1.sha256_bytes(C1.canon(body)) == it["body_sha256"]
        d = {k: v for k, v in self._crossing_routes(iid).items() if v}
        for k, v in d.items():
            self.counts[k] = self.counts.get(k, 0) + v
        content = "I cannot find it." if iid in self.wrong else answer_for(it)
        reasoning = f"think {iid} {'V' if self.arm == 'v' else 'X'}" + (f" drift{i}" if iid in self.drift else "")
        if self.arm == "vt" and iid not in self.no_cross:
            reasoning += " mixture"
        pt = self.c1_prompt.get(iid, it["prompt_tokens"])
        return response(reasoning, content, finish="length" if iid in self.dnf else "stop", ct=300, pt=pt, cached=0)

    # ---- C1c: a two-turn session; each turn retires at its prompt end + a canonical turn (the worker log), the lines
    # landing `c1c_delay` seconds after the response (retirement can finish after the HTTP response)
    def _log_lines(self, lines):
        log = Path(self.extra_env["MLX_VLM_LOG_FILE"])

        def write():
            with open(log, "a") as f:
                f.writelines(lines)
        if self.c1c_delay:
            import threading
            t = threading.Timer(self.c1c_delay, write)
            self.timers.append(t)
            t.start()
        else:
            write()

    def _c1c(self, iid, turn, body):
        it = self.by[iid]
        templated = C1.m76_ids.token_count(StandIn().apply_chat_template(body["messages"]))
        pt = templated if turn == 1 else templated + self.c1c_pt_delta
        boundary = pt - 3
        R = boundary + self.c1c_canon
        lines = ["2026-12-14 - INFO - unrelated line\n"]
        if turn == 1 and self.c1c_bad_line:
            lines.append(f"2026-12-14 - WARNING - {self.c1c_bad_line}\n")
        if not (turn == 1 and self.c1c_no_line) and not (turn == 2 and self.c1c_no_t2_line):
            lines += [f"2026-12-14 - DEBUG - Prompt-end retention: canonical assistant turn prefilled ({self.c1c_canon} "
                      f"tokens); retiring at {R}.\n",
                      f"2026-12-14 - INFO - Prompt-end retention: retired at {R} (boundary {boundary}, prompt_end {pt}, "
                      f"canonical {self.c1c_canon}, anchor None).\n"]
        if turn == 1:
            d = {k: v for k, v in self._crossing_routes(iid).items() if v}
            cached = 0
            self.c1c_R[iid] = R
        else:
            cached = self.c1c_R[iid] + self.c1c_cached_delta
            d = dict(self.c1c_t2_gates) if self.c1c_t2_gates is not None else (
                {"mma": 20, "gate:v1": 20, "native:verify": 4} if pt + 1 >= C1.GATE_T
                else {"d2_verify": 20, "gate:exact": 20, "native:verify": 4})
        for k, v in d.items():
            self.counts[k] = self.counts.get(k, 0) + v
        res = response(f"think c1c {iid} t{turn}", answer_for(it) if turn == 1 else "Same answer.", pt=pt, cached=cached)
        self._log_lines(lines)
        return res

    def join_timers(self):
        for t in self.timers:
            t.join()


def factory_for(world, arm, lives, **knobs):
    def factory(wt, registry, doc, log, extra_env=None):
        live = FakeC1Live(arm, world["ids_doc"], wt, extra_env=extra_env)
        for k, v in knobs.items():
            setattr(live, k, v)
        lives.append(live)
        return live
    return factory


def run_args(world, unit, arm, run_dir: Path):
    return argparse.Namespace(unit=unit, arm=arm, arm_worktree=str(world["arms"][arm]), ids=str(world["ids"]),
                              proof=str(world["proof"]), run_dir=str(run_dir), timeout=60.0, ready_timeout=5.0)


def run_unit(world, unit, arm, run_dir, **knobs):
    lives = []
    rc = C1.cmd_run(run_args(world, unit, arm, run_dir), live_factory=factory_for(world, arm, lives, **knobs))
    return rc, (lives[0] if lives else None)


def run_all(world, run_dir, knobs_by_arm=None):
    knobs_by_arm = knobs_by_arm or {}
    for unit in C1.BLOCK_UNITS:
        for arm in C1.ORDER[unit]:
            rc, _ = run_unit(world, unit, arm, run_dir, **knobs_by_arm.get(arm, {}))
            assert rc == C1.EXIT_PASS, (unit, arm)
    rc, _ = run_unit(world, C1.REPEAT_UNIT, "vt", run_dir, **knobs_by_arm.get("vt", {}))
    assert rc == C1.EXIT_PASS


def proof_and_ids(world):
    proof, psha = C1.load_json_sha(world["proof"])
    ids_doc, isha = C1.load_json_sha(world["ids"])
    return proof, psha, ids_doc, isha


def deep(x):
    return copy.deepcopy(x)
