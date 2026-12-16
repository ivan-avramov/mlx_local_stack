"""Shared fakes for the M87 stage 1 instrument tests (no model, no GPU, no router).

`make_world` reuses W4's temporary git world (two sibling forks with an old and a new commit, a stack repository pinning the
old ones) and makes the four M87 arms with the module's pins pointed at those fork commits. `FakeTok` is a character-level
tokenizer whose chat template depends on the content (so common prefixes are real). `FakeLive` simulates the router + worker
on serial APC: it serves every scheduled request, looked up by its request id on the body the arm actually sent (per-arm
bodies carry the served reply), by the frozen expectation table (the first allowed route -- old's nominal route where the
table predicts one -- the common prefix of the sent prompt with the source's sent prompt as boundary, the required
conversion windows and losses), so a clean run passes every rule; knobs inject each fault.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from bench import m87_s1_served as MS
from bench.tests import m86_w4_served_impl_support as W4S


class FakeTok:
    """One character = one token; the template wraps each message in role markers. Like V's template, an absent (or
    xhigh / high) `reasoning_effort` renders an extra effort block first (V: a system block; the L23 42-token offset), so
    a driver that templates without the worker's kwargs is visibly off; every other kwarg is accepted and ignored."""
    name_or_path = "fake"
    init_kwargs: dict = {}
    EFFORT_BLOCK = "<|effort|>xhigh<|end|>"

    def encode(self, text):
        return [ord(c) for c in text]

    def decode(self, ids):
        return "".join(chr(i) for i in ids)

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True, enable_thinking=True, tools=None,
                            **kw):
        assert enable_thinking is True
        s = self.EFFORT_BLOCK if kw.get("reasoning_effort", "xhigh") in ("xhigh", "high") else ""
        s += "" if not tools else "<tools>" + json.dumps(tools, sort_keys=True) + "</tools>"
        for m in messages:
            body = m.get("content") or ""
            if m.get("tool_calls"):
                body += json.dumps(m["tool_calls"], sort_keys=True)
            s += f"<|{m['role']}|>{body}<|end|>"
        if add_generation_prompt:
            s += "<|assistant|><think>\n"
        return self.encode(s) if tokenize else s


def fake_tok(name):
    return FakeTok()


class DriftTok(FakeTok):
    """A tokenizer whose template drifted since the freeze (a different first token)."""

    def apply_chat_template(self, messages, **kw):
        ids = super().apply_chat_template(messages, **kw)
        return [ids[0] + 1] + ids[1:]


def drift_tok(name):
    return DriftTok()


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def make_world(root: Path, monkeypatch) -> dict:
    world = W4S.build_world(root)
    fv, fs = world["forks"]["mlx-vlm"], world["forks"]["mlx-serve"]
    monkeypatch.setattr(MS, "OLD_PINS", {"vlm": fv[0], "serve": fs[0]})
    monkeypatch.setattr(MS, "NEW_PINS", {"vlm": fv[1], "serve": fs[1]})
    shas = MS.fork_shas_all(world["repo"])
    world["shas"] = shas
    world["arms_dir"] = root / "workdir" / "arms"
    world["arms"] = {}
    for arm in MS.ARMS:
        wt = world["arms_dir"] / arm
        MS.make_arm(world["repo"], world["base"], wt, arm, shas, sync=False)
        world["arms"][arm] = wt
    proof = MS.prove(world["arms_dir"], world["base"], shas)
    world["proof"] = dump(root / "proof.json", proof)
    return world


def freeze_args(world: dict, out: Path, **kw):
    import argparse
    d = dict(out=str(out), repo=str(world["repo"]), base="HEAD", vlm_sha=world["forks"]["mlx-vlm"][1],
             warm_budget_bytes=1_000_000, warm_bytes_per_token=100, tokenizer_factory=None)
    d.update(kw)
    return argparse.Namespace(**d)


def freeze(world: dict, root: Path) -> Path:
    out = root / "schedule.json"
    assert MS.cmd_freeze(freeze_args(world, out), tokenizer=FakeTok()) == 0
    world["schedule"] = out
    world["schedule_doc"] = json.loads(out.read_text())
    world["ids"] = MS.load_ids(MS.ids_path(out))[0]
    return out


def run_args(world: dict, arm: str, out: Path, **kw):
    import argparse
    d = dict(arm=arm, arm_worktree=str(world["arms"][arm]), schedule=str(world["schedule"]), proof=str(world["proof"]),
             out=str(out), timeout=60.0, ready_timeout=5.0, limit=None, worker_log=None,
             tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok")
    d.update(kw)
    return argparse.Namespace(**d)


def dump(path: Path, doc) -> Path:
    path.write_text(json.dumps(doc))
    return path


def deep(doc):
    return copy.deepcopy(doc)


class FakeLive:
    """Router + worker of one arm on serial APC (scripted by the frozen table)."""

    def __init__(self, arm: str, wt: Path, schedule: dict | None = None, capacity: dict | None = None):
        self.arm, self.wt = arm, wt
        self.sched = schedule
        self.by_id = {r["id"]: r for r in (schedule or {}).get("requests", [])}
        self.tok = FakeTok()
        self.sent_ids: dict = {}            # this worker process's templated prompts, by request id (the per-arm bodies)
        self.cap = capacity
        self.cap_by_body = {r["body_sha256"]: r for r in (capacity or {}).get("requests", [])}
        self.pid, self.next_pid, self.process = None, 7000, 0
        self.log = ""
        self.completed, self.in_flight = 0, 0
        self.latest: dict | None = None
        self.terminal: list = []
        self.requests, self.resets, self.stopped, self.launch_stops = 0, 0, 0, 0
        self.order: list = []
        # fault knobs
        self.busy: list = []
        self.m50_error = None
        self.descends_ok = True
        self.router_env = {"MLX_VLM_CACHE_SESSION_MAX": "1", **MS.APC_ENV, "TMPDIR": "/nonexistent"}
        self.worker_env = {"MLX_VLM_CACHE_SESSION_MAX": "1", **MS.APC_ENV}
        self.transport_at = None
        self.pid_change_at = None
        self.no_route_at = None
        self.bypass_at = None
        self.serial_override = None
        self.power_state = {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 90, "on_ac": True}
        self.late_cancel = False
        self.cap_bound_over = None          # capacity request index whose window exceeds the limit
        self.cap_oom_at = None              # capacity request index raising Transport
        self._shifted = False
        # the worker's template kwargs, read independently from the arm's registry (generation_defaults fill what the
        # body omits): only the effort changes the fake template
        reg = Path(wt) / MS.REGISTRY
        gd = (MS.s34.registry_entry(reg)[1].get("generation_defaults") or {}) if reg.is_file() else {}
        self.template_kwargs = {"reasoning_effort": gd["reasoning_effort"]} if gd.get("reasoning_effort") else {}
        # replies: a turn some later turn carries converges (stop / tool_calls, non-empty content); a reply nobody
        # carries finishes by length (so a finish_reason difference stays observable there); knobs force either
        self.carried = {c for r in (schedule or {}).get("requests", []) for c in r.get("carries") or []}
        self.length_ids: set = set()        # request ids served with finish_reason length
        self.empty_ids: set = set()         # request ids served with an empty content

    # ---- lifecycle
    def ports_busy(self):
        return list(self.busy)

    def launch(self):
        self.order.append("launch")
        return {"argv": ["clean_agent_env.sh", "zsh", "-c", "..."], "pid": 4000, "log": "$WT/logs/main_model.log"}

    def router_listening(self, timeout):
        return True

    def router_ready(self, timeout):
        return True

    def m50(self, entry=None):
        self.order.append("m50")
        if self.m50_error:
            raise MS.Abort(self.m50_error)
        return {"pid": 4242, "config": str(self.wt / "main_models.yaml"),
                "config_sha256": MS.sha256_file(self.wt / "main_models.yaml"), "port": 8000}

    def router_owner(self):
        return {"pid": 4242, "cwd": str(self.wt), "env": dict(self.router_env)}

    def descends(self, pid):
        return self.descends_ok

    def stop(self):
        self.stopped += 1
        return {"rc": 0, "router_port_free": True, "launch_pids_alive": []}

    def stop_launch(self):
        self.stopped += 1
        self.launch_stops += 1
        return {"how": "launch-only", "launch_pids_alive": [], "router_port_free": True}

    def power(self):
        return dict(self.power_state)

    def sleep(self, s):
        pass

    # ---- worker
    def post(self, path, body, timeout):
        self.order.append(path)
        if path == "/v1/models/load":
            self.process += 1
            self.pid = self.next_pid
            self.next_pid += 1
            self.log = f"SABLE_MODEL_ATTEMPT id=att{self.process}\n"
            self.completed, self.latest, self.terminal = 0, None, []
            self.sent_ids = {}
            return {"status": "ready"}
        if path == "/v1/models/unload":
            return {"status": "unloaded"}
        raise AssertionError(path)

    def worker_facts(self):
        argv = ["python", "-m", "mlx_vlm.server", "--model", W4S.HF, "--draft-kind", "mtp", "--tq4-attention", "m72_v1"]
        for k, fl in (("apc_max_hot", "--apc-max-hot"), ("apc_memory_limit_gb", "--apc-memory-limit-gb")):
            v = MS.ARM_KEYS[self.arm].get(k)
            if v is not None:
                argv += [fl, str(v)]
        return {"pid": self.pid, "argv": argv, "cwd": str(self.wt), "env": dict(self.worker_env)}

    def worker_health(self):
        return {"status": "healthy", "apc_enabled": True}

    def _serial(self):
        if self.arm == "old":
            return None
        if self.serial_override is not None:
            return self.serial_override
        keys = MS.ARM_KEYS[self.arm]
        lim = MS.LIMIT_BYTES if "apc_memory_limit_gb" in keys else 100 << 30
        return {"max_hot": keys["apc_max_hot"], "memory_limit_bytes": lim, "warm_budget_bytes": 18 << 30, "hot_count": 0}

    def worker_metrics(self):
        apc = {"enabled": True}
        if self._serial() is not None:
            apc["serial"] = self._serial()
        return {"latest": self.latest, "recent": [], "summary": {"requests_completed": self.completed,
                                                                 "in_flight": self.in_flight},
                **({"apc_memory_terminal": list(self.terminal)} if self.terminal else {}), "server": {"apc": apc}}

    def router_status(self):
        return {"subprocess": {"pid": self.pid + (1000 if self._shifted else 0), "state": "ready"}}

    def worker_port_free(self, timeout):
        return True

    def cache_reset(self):
        self.resets += 1
        return {"enabled": True, "status": "cleared"}

    def log_size(self, path):
        return len(self.log.encode())

    def log_window(self, path, start, end):
        return self.log.encode()[start:end].decode()

    def log_head(self, path):
        return self.log.splitlines()[0] if self.log else ""

    # ---- the scripted policy (from the frozen table), on the body the arm actually sent
    def request_of(self, rid, body):
        """The scheduled request by its id (the bodies are per arm: never looked up by a frozen body hash); the body's
        templated ids recorded for the turns that reuse it."""
        req = self.by_id[rid]
        assert not any("carry" in m or "carry_call" in m for m in body["messages"]), "a placeholder reached the worker"
        tid = self.tok.apply_chat_template(MS.served_messages(body["messages"]), tools=body.get("tools"),
                                           enable_thinking=body.get("enable_thinking", True), **self.template_kwargs)
        self.sent_ids[req["id"]] = tid
        return req, tid

    def decide(self, req, tid):
        e = req["expect"][self.arm]
        if req["source"] is None:
            return "cold", 0
        allowed = e["route"]
        if self.arm == "old":
            route = e["nominal"][0] if e["nominal"] else "apc"
        elif self.arm == "new1":
            route = "apc" if "apc" in allowed else allowed[0]
        else:
            route = "live" if "live" in allowed else allowed[0]
        return route, (0 if route == "cold" else MS.lcp(tid, self.sent_ids[req["source"]]))

    def memory(self, req, route, b):
        e = req["expect"][self.arm]
        kinds = list(e["require_windows"])
        if route == "apc" and "restore" not in kinds:
            kinds.append("restore")
        wins = [self.win("admission")] + [self.win(k) for k in kinds] + [self.win("prefill"), self.win("decode"),
                                                                       self.win("retire")]
        losses = [{"chat_boundary": max(1, req["lcp_source"]), "reason": r} for r in e["require_losses"]]
        if req["id"] == "pressure/R/t1" and self.arm in MS.LIMITED_ARMS:
            p1 = next(r for r in self.sched["requests"] if r["id"] == "pressure/P/t1")
            losses.append({"chat_boundary": p1["prompt_tokens_frozen"], "reason": "evicted"})
        return {"windows": wins, "hot_count": 1, "hot_bytes": 5 << 30, "warm_parked_bytes": 0, "warm_interior_bytes": 0,
                "duplicate_bytes": 0, "limit_bytes": MS.LIMIT_BYTES, "losses": losses}

    @staticmethod
    def win(kind, *, start=21 << 30, peak=26 << 30, cache=1 << 30, limit=1 << 30, bound=None):
        w = {"kind": kind, "start_active": start, "start_cache": cache, "end_active": start, "end_cache": cache,
             "peak": peak, "largest_released": 0, "largest_allocated": 0, "outcome": "done", "reason": None,
             "cache_limit": limit, "fence_failed": False}
        w["resident_bound"] = bound if bound is not None else max(start + cache, peak + max(cache, limit))
        return w

    def _emit(self, rid_worker, route, b, P, mem):
        self.log += (f"SABLE_APC request={rid_worker} route={route} restored_tokens={b} prefill_tokens={P - b} layers=64 "
                     f"replayed_tokens=0 reason=none\n")
        if mem is not None:
            self.log += f"SABLE_APC request={rid_worker} memory {json.dumps(mem)}\n"

    def chat(self, rid, headers, body, timeout):
        i = self.requests
        self.requests += 1
        if self.transport_at == i:
            raise MS.Transport(f"{rid}: ConnectionResetError")
        if self.pid_change_at == i:
            self._shifted = True
        if self.cap is not None:
            return self._cap_chat(i, rid, MS.sha256_bytes(MS.canon(body)))
        req, tid = self.request_of(rid, body)
        route, b = self.decide(req, tid)
        if self.bypass_at == i:
            route, b = "bypass", 0
        P = len(tid)
        mem = None if self.arm == "old" else self.memory(req, route, b)
        if self.no_route_at != i:
            self._emit(f"chatcmpl-{self.process}-{i}", route, b, P, mem)
        tag = f"{req['id']}|{b}"
        reasoning, content = f"reason {tag}", ("" if req["id"] in self.empty_ids else f"answer {tag}")
        self.completed += 1
        self.latest = {"prompt_tokens": P, "cached_tokens": b, "ttft_s": 1.0, "prompt_eval_time_s": 0.5,
                       "prefill_tok_s": 900.0, "decode_tok_s": 20.0, **({"apc_memory": mem} if mem is not None else {})}
        calls = []
        if req["case"] == "tool" and req["turn"] == 1:
            calls = [{"id": "x", "function": {"name": "get_weather", "arguments": "{\"city\": \"Paris\"}"}}]
        if req["id"] in self.length_ids or req["id"] not in self.carried:
            finish = "length"
        else:
            finish = "tool_calls" if calls else "stop"
        return {"text": reasoning + MS.s34.SEP + content + MS.s34.SEP, "role": "assistant",
                "raw_sha256": {"reasoning": sha(reasoning), "content": sha(content), "text": sha(tag),
                               "tool_calls": sha(json.dumps(calls))},
                "tool_calls": calls, "finish_reason": finish, "completion_tokens": 400, "prompt_tokens": P,
                "cached_tokens": b, "wall_s": 1.0}

    def chat_cancel(self, rid, headers, body, after_chunks, timeout):
        i = self.requests
        self.requests += 1
        req, tid = self.request_of(rid, body)
        route, b = self.decide(req, tid)
        mem = None if self.arm == "old" else self.memory(req, route, b)
        if mem is not None:
            mem["windows"][-1]["outcome"] = "cancelled"
            self.terminal.append({"request_id": f"chatcmpl-{self.process}-{i}", "outcome": "cancelled", "reason": None,
                                  "apc_memory": mem})
        self._emit(f"chatcmpl-{self.process}-{i}", route, b, len(tid), None)
        if self.late_cancel:
            return {"chunks_received": 300, "finish_seen": "length", "done_seen": True, "wall_s": 9.0}
        return {"chunks_received": after_chunks, "finish_seen": None, "done_seen": False, "wall_s": 2.0}

    def _cap_chat(self, i, rid, bsha):
        req = self.cap_by_body[bsha]
        P = req["frozen_prompt_tokens"]
        if self.cap_oom_at == i:
            raise MS.Transport(f"{rid}: RemoteDisconnected (worker OOM)")
        b = 0 if req["turn"] == 1 else int(P * 0.995)
        route = "cold" if b == 0 else "live"
        wins = [self.win("admission"), self.win("prefill"), self.win("decode"), self.win("retire")]
        if self.cap_bound_over == i:
            wins[1] = self.win("prefill", peak=MS.LIMIT_BYTES - (1 << 29), cache=1 << 29, limit=1 << 30)
        mem = {"windows": wins, "hot_count": 2, "hot_bytes": 10 << 30, "warm_parked_bytes": 1 << 30,
               "warm_interior_bytes": 2 << 30, "duplicate_bytes": 1 << 30, "limit_bytes": MS.LIMIT_BYTES, "losses": []}
        self._emit(f"chatcmpl-c-{i}", route, b, P, mem)
        self.completed += 1
        self.latest = {"prompt_tokens": P, "cached_tokens": b, "ttft_s": 2.0, "prompt_eval_time_s": 1.0, "apc_memory": mem}
        return {"text": "r" + MS.s34.SEP + "c" + MS.s34.SEP, "role": "assistant",
                "raw_sha256": {"reasoning": sha("r"), "content": sha("c"), "text": sha("rc"), "tool_calls": sha("[]")},
                "tool_calls": [], "finish_reason": "length", "completion_tokens": 100, "prompt_tokens": P, "cached_tokens": b,
                "wall_s": 3.0}


def run_arm(world: dict, arm: str, root: Path, **knobs) -> tuple[int, Path, FakeLive]:
    out = root / f"{arm}.json"
    fakes = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        assert extra_env == MS.APC_ENV
        f = FakeLive(arm, wt, world["schedule_doc"])
        for k, v in knobs.items():
            setattr(f, k, v)
        fakes["live"] = f
        return f
    rc = MS.cmd_run(run_args(world, arm, out), live_factory=factory)
    return rc, out, fakes.get("live")
