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
import os
import subprocess
import sys
from pathlib import Path

from bench import m87_s1_served as MS
from bench.tests import m86_w4_served_impl_support as W4S


class FakeTok:
    """One character = one token; the template wraps each message in role markers. Like V's template, an absent (or
    xhigh / high) `reasoning_effort` renders an extra effort block first (V: a system block; the L23 42-token offset), so
    a driver that templates without the worker's kwargs is visibly off; every other kwarg is accepted and ignored.
    v0.2.5: turns open with ChatML's `<|im_start|>{role}\\n` (a `USER_TURN_OPEN_MARKERS` entry, so the worker's own
    retention anchor finds the latest user turn) and the generation prompt is `<|im_start|>assistant\\n<think>\\n` (like
    V's, it renders differently once content follows); `encode` takes the worker's `add_special_tokens` keyword."""
    name_or_path = "fake"
    init_kwargs: dict = {}
    EFFORT_BLOCK = "<|effort|>xhigh<|end|>"

    def encode(self, text, add_special_tokens=True):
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
            s += f"<|im_start|>{m['role']}\n{body}<|end|>"
        if add_generation_prompt:
            s += "<|im_start|>assistant\n<think>\n"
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
        write_arm_python(wt, arm)
    proof = MS.prove(world["arms_dir"], world["base"], shas)
    world["proof"] = dump(root / "proof.json", proof)
    world["source_reader"] = world_source_reader(fv)
    return world


# The real arm pins of src/mlx-vlm (the committed I1 proof's gitlinks): OLD for `old`, the stage 1 fork for new*
REAL_VLM_OLD = "4cd6fd40dc154103c837381f478a19bb10d7d4a3"
REAL_VLM_NEW = "2d30bb42ced276dd2162ca0ee7b643e205aada68"


def installed_vlm_pin() -> str:
    """The commit of the mlx_vlm these tests import (the stack's submodule checkout)."""
    import mlx_vlm
    root = Path(mlx_vlm.__file__).resolve().parents[1]
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()


def world_source_reader(fake_vlm_pins) -> object:
    """`source_reader` for `compare` in the fake world: the fake mlx-vlm fork holds no mlx_vlm source, so both its pins
    stand for the INSTALLED mlx-vlm's commit, read with `git show` from the submodule's object store (the real check
    runs). C481: the verdict rules are tested on whatever fork the stack pins; the facts about stage 1's own pins are
    tested on stage 1's own code (`run_on_stage1`)."""
    installed = installed_vlm_pin()
    # fix 8b: the pin must be in the store -- a missing object is a setup error raised here, at world build
    # (`PinObjectMissing` names the pin, the store and the fetch), never a skip and never an obscure REFUSED
    MS.default_source_reader(installed)
    alias = dict.fromkeys(fake_vlm_pins, installed)

    def reader(pin):
        return MS.default_source_reader(alias.get(pin, pin))
    return reader


def run_on_stage1(tmp_path: Path, body: str) -> dict:
    """C481: `body` (assigns `out`) in a child process that imports mlx_vlm as M87 stage 1's new arms ran it
    (`REAL_VLM_NEW`, extracted from the submodule's object store), whatever fork the stack pins. A missing pin raises."""
    MS.default_source_reader(REAL_VLM_NEW)
    src = tmp_path / "stage1-mlx-vlm"
    src.mkdir()
    tar = subprocess.run(["git", "-C", str(MS.VLM_REPO), "archive", REAL_VLM_NEW, "mlx_vlm"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(src)], input=tar.stdout, check=True)
    bench, result = Path(__file__).resolve().parents[2], tmp_path / "stage1-result.json"
    want = str(src.resolve() / "mlx_vlm" / "__init__.py")
    code = (f"import json, os, sys\nsys.path[:0] = [{str(src.resolve())!r}, {str(bench)!r}]\n"
            # the venv's editable-install finder would serve a module stage 1 lacks from the installed fork
            "sys.meta_path[:] = [f for f in sys.meta_path if not getattr(f, '__module__', '').startswith('__editable___mlx_vlm')]\n"
            "import mlx_vlm\n"
            f"if os.path.realpath(mlx_vlm.__file__) != {want!r}:\n"
            "    raise SystemExit('not the stage 1 code: ' + mlx_vlm.__file__)\n"
            "from bench import m87_s1_served as MS\nfrom bench.tests import m87_s1_impl_support as S\nI1 = MS._i1()\n"
            f"{body}\n"
            f"stray = [n for n, m in sys.modules.items() if n.split('.')[0] == 'mlx_vlm' and getattr(m, '__file__', None)\n"
            f"         and not os.path.realpath(m.__file__).startswith({str(src.resolve()) + os.sep!r})]\n"
            "if stray:\n    raise SystemExit(f'modules outside the stage 1 code: {stray}')\n"
            f"open({str(result)!r}, 'w').write(json.dumps(out))\n")
    r = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(bench), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(result.read_text())


FAKE_MLX = "0.32.4"


def fake_worker_argv(arm: str) -> list:
    """The worker argv the arm's mlx-serve builds for V (the fake's registry-derived expectation and its worker)."""
    argv = ["python", "-m", "mlx_vlm.server", "--model", W4S.HF, "--draft-kind", "mtp", "--tq4-attention", "m72_v1"]
    for k, fl in (("apc_max_hot", "--apc-max-hot"), ("apc_memory_limit_gb", "--apc-memory-limit-gb")):
        v = MS.ARM_KEYS[arm].get(k)
        if v is not None:
            argv += [fl, str(v)]
    return argv


def runtime_result(wt: Path, arm: str, **over) -> dict:
    """What the arm's interpreter probe prints for a correctly installed arm (paths inside the arm worktree)."""
    d = {"python": str(wt / MS.ARM_PYTHON), "mlx_vlm": str(wt / "src" / "mlx-vlm" / "mlx_vlm" / "__init__.py"),
         "mlx_serve": str(wt / "src" / "mlx-serve" / "src" / "mlx_serve" / "__init__.py"), "mlx": FAKE_MLX,
         "argv": fake_worker_argv(arm)}
    d.update(over)
    return d


def write_arm_python(wt: Path, arm: str, **over) -> Path:
    """A stand-in for the arm's `.venv/bin/python` (untracked: the arm stays clean): it prints the probe's result line."""
    py = wt / MS.ARM_PYTHON
    py.parent.mkdir(parents=True, exist_ok=True)
    line = MS.RUNTIME_MARK + json.dumps(runtime_result(wt, arm, **over))
    py.write_text("#!/bin/sh\ncat <<'EOF'\n" + line + "\nEOF\n")
    py.chmod(0o755)
    return py


def freeze_args(world: dict, out: Path, **kw):
    import argparse
    d = dict(out=str(out), repo=str(world["repo"]), base="HEAD", vlm_sha=world["forks"]["mlx-vlm"][1],
             warm_budget_bytes=1_000_000, warm_bytes_per_token=100, tokenizer_factory=None,
             v_config=CAP_CFG)                    # Follow-up 9f: V's config (media ids) for the fake tokenizer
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
        self.worker_argv = None             # override the worker's argv (default: the registry-derived expectation)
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
        # v0.2.6 request ids: the response's own id (the worker's serial_request_id) joins the route line and the memory
        # report; knobs: {request index: id} overrides, a /metrics latest without its id, duplicated log lines
        self.response_id_at: dict = {}
        self.latest_without_id = False
        self.latest_without_memory = False
        self.dup_memory_line_at = None
        # 9e: the real worker (mlx-vlm 2d30bb42) prints every serial request's memory report on stderr; its /metrics
        # latest never carries a request id (`latest_without_id`). Knobs: latest's report differing from stderr's at a
        # request index, no stderr memory line at a request index
        self.latest_memory_differs_at = None
        self.no_memory_line_at = None
        self.dup_route_line_at = None
        self.exe_override = None            # the worker pid's OS-resolved executable (default: the arm's interpreter)
        self.reasoning_of: dict = {}        # {request id: served reasoning} (default `reason <tag>`)
        # v0.2.7 knobs: store lines, a foreign id in the bracket, the worker's lsof text entries, transport faults
        # outside the measured call
        self.emit_stores = True
        self.foreign_line_at = None
        self.text_entries = None            # list of paths, or an exception to raise (default: the arm's .venv libraries)
        self.metrics_fail_at = None         # {"before" | "after": request index}: /metrics raises Transport there
        self.reset_fail = False             # the worker's /v1/cache/reset raises Transport
        # follow-up 9b (C465): what a failed measured call leaves behind, for the driver's evidence probe -- any of
        # "pid_gone" (the worker pid no longer exists), "oom_log" (a Metal OOM line in the worker log bracket),
        # "router_dead" (the router's /v1/status reports the worker failed); empty: a bare transport error
        self.failure_evidence: set = set()
        self.dead_pids: set = set()
        self.router_failed = False
        self.status_fail_after = False      # the router's /v1/status raises Transport after a failed measured call
        # follow-up 9c: the fork's store line (`store=<0|1> ... phase=<prefill|retire>`, mlx-vlm 2d30bb42): a retire
        # capture that was not stored (`store=0`), a store line in another shape; the fork's window ordinals
        self.emit_store0 = False
        self.bad_store_line = False
        # 9d: the fake world's fork pins are on neither reviewed list, so its worker emits ordinals by default
        self.emit_ordinals = True
        # 9g: the worker's own cancel acknowledgement (`SABLE_APC request=<id> cancellation_consumed=1 stage=<stage>
        # emitted_tokens=<n>`, mlx-vlm `_report_serial_cancel`, every pin) is written LATE: on the `cancel_line_delay`-th
        # /metrics poll after the cancel (None: never). A request sent while it is still pending gets it written first,
        # inside its own bracket (the I2 old leg's abort); `cancel_line_raced` records that
        self.cancel_line_delay = 2
        self.cancel_stage, self.cancel_emitted = "running", 9
        self.cancel_line_dup = False
        self._pending_cancel = None
        self.cancel_line_raced = False

    def _leave_evidence(self):
        ev = set(self.failure_evidence)
        if "pid_gone" in ev:
            self.dead_pids.add(self.pid)
        if "oom_log" in ev:
            self.log += ("[METAL] Command buffer execution failed: Insufficient Memory "
                         "(00000008:kIOGPUCommandBufferCallbackErrorOutOfMemory)\n")
        if "router_dead" in ev:
            self.router_failed = True

    def worker_alive(self, pid):
        return pid not in self.dead_pids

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
            self._pending_cancel = None
            return {"status": "ready"}
        if path == "/v1/models/unload":
            return {"status": "unloaded"}
        raise AssertionError(path)

    def worker_facts(self):
        argv = self.worker_argv if self.worker_argv is not None else fake_worker_argv(self.arm)
        return {"pid": self.pid, "argv": list(argv), "cwd": str(self.wt), "env": dict(self.worker_env)}

    def worker_executable(self, pid):
        return self.exe_override if self.exe_override is not None else str(self.wt / MS.ARM_PYTHON)

    def worker_text_entries(self, pid):
        """The worker's `lsof -d txt` entries (v0.2.7): by default the base interpreter, a system library and MLX's
        native library inside the arm's .venv."""
        if isinstance(self.text_entries, Exception):
            raise self.text_entries
        if self.text_entries is not None:
            return list(self.text_entries)
        sp = Path(self.wt) / ".venv" / "lib" / "python3.12" / "site-packages"
        return ["/opt/base/python3.12", "/usr/lib/dyld", str(sp / "mlx" / "lib" / "libmlx.dylib"),
                str(sp / "mlx" / "core.cpython-312-darwin.so")]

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

    def _cancel_line(self, wid):
        line = (f"SABLE_APC request={wid} cancellation_consumed=1 stage={self.cancel_stage} "
                f"emitted_tokens={self.cancel_emitted}\n")
        self.log += line * (2 if self.cancel_line_dup else 1)

    def _flush_pending_cancel(self, *, raced):
        if self._pending_cancel is not None:
            self._cancel_line(self._pending_cancel[0])
            self._pending_cancel = None
            self.cancel_line_raced = self.cancel_line_raced or raced

    def worker_metrics(self):
        if self._pending_cancel is not None and self.cancel_line_delay is not None:
            self._pending_cancel[1] += 1
            if self._pending_cancel[1] >= self.cancel_line_delay:
                self._flush_pending_cancel(raced=False)
        f = self.metrics_fail_at or {}
        after, self._after = getattr(self, "_after", False), False       # the first read after a response
        if f.get("before") == self.requests and not after:
            raise MS.Transport("TimeoutError on /metrics (before the request)")
        if f.get("after") is not None and f["after"] == self.requests - 1 and after:
            raise MS.Transport("TimeoutError on /metrics (after the response)")
        apc = {"enabled": True}
        if self._serial() is not None:
            apc["serial"] = self._serial()
        return {"latest": self.latest, "recent": [], "summary": {"requests_completed": self.completed,
                                                                 "in_flight": self.in_flight},
                **({"apc_memory_terminal": list(self.terminal)} if self.terminal else {}), "server": {"apc": apc}}

    def router_status(self):
        if self.router_failed:
            return {"subprocess": {"pid": None, "state": "failed", "failure_reason": "worker_exit"}}
        if self.status_fail_after and getattr(self, "_failed_call", False):
            raise MS.Transport("URLError on /v1/status")
        return {"subprocess": {"pid": self.pid + (1000 if self._shifted else 0), "state": "ready"}}

    def worker_port_free(self, timeout):
        return True

    def cache_reset(self):
        if self.reset_fail:
            raise MS.Transport("URLError on /v1/cache/reset")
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
        return self._ordinals({"windows": wins, "hot_count": 1, "hot_bytes": 5 << 30, "warm_parked_bytes": 0,
                               "warm_interior_bytes": 0, "duplicate_bytes": 0, "limit_bytes": MS.LIMIT_BYTES,
                               "losses": losses})

    def _ordinals(self, mem):
        if self.emit_ordinals:          # follow-up 9c: the fork's `ordinal` per window and `window_count` per report
            for j, w in enumerate(mem["windows"]):
                w["ordinal"] = j
            mem["window_count"] = len(mem["windows"])
        return mem

    @staticmethod
    def win(kind, *, start=21 << 30, peak=26 << 30, cache=1 << 30, limit=1 << 30, bound=None):
        w = {"kind": kind, "start_active": start, "start_cache": cache, "end_active": start, "end_cache": cache,
             "peak": peak, "largest_released": 0, "largest_allocated": 0, "outcome": "done", "reason": None,
             "cache_limit": limit, "fence_failed": False}
        w["resident_bound"] = bound if bound is not None else max(start + cache, peak + max(cache, limit))
        return w

    def _emit(self, rid_worker, route, b, P, mem, i=None):
        line = (f"SABLE_APC request={rid_worker} route={route} restored_tokens={b} prefill_tokens={P - b} layers=64 "
                f"replayed_tokens=0 reason=none\n")
        self.log += line * (2 if i is not None and self.dup_route_line_at == i else 1)
        if self.arm != "old" and self.emit_stores:
            # v0.2.7: the worker's store event of the prompt-end capture (`store=1 boundary=<n> layers=<k> phase=...`)
            if self.bad_store_line:
                self.log += f"SABLE_APC request={rid_worker} store=yes boundary={P} layers=64 phase=prefill\n"
            else:
                self.log += f"SABLE_APC request={rid_worker} store=1 boundary={P} layers=64 phase=prefill\n"
            if self.emit_store0:
                self.log += f"SABLE_APC request={rid_worker} store=0 boundary={P + 400} layers=64 phase=retire\n"
        if self.foreign_line_at is not None and i == self.foreign_line_at:
            self.log += "SABLE_APC request=chatcmpl-foreign memory {\"windows\": []}\n"
        if mem is not None and not (i is not None and self.no_memory_line_at == i):
            mline = f"SABLE_APC request={rid_worker} memory {json.dumps(mem)}\n"
            self.log += mline * (2 if i is not None and self.dup_memory_line_at == i else 1)

    def _latest(self, wid, mem, **kw):
        out = dict(kw)
        if mem is not None and not self.latest_without_memory:
            out["apc_memory"] = mem
            if self.latest_memory_differs_at is not None and self.latest_memory_differs_at == self.requests - 1:
                out["apc_memory"] = dict(mem, hot_bytes=mem.get("hot_bytes", 0) + 1)
        if self.arm != "old" and not self.latest_without_id:
            out["request_id"] = wid                 # the NEW worker's /metrics latest names its request
        return out

    def _ids(self, i, wid, stream=False):
        """The response's own id fields as `s34.send` / `chat_cancel` capture them (v0.2.6)."""
        rid = self.response_id_at.get(i, wid)
        return {"response_id": rid, "response_ids": [] if rid is None else [rid],
                "request_id_header": rid if stream else None}

    def chat(self, rid, headers, body, timeout):
        if self.cancel_line_delay is not None:
            self._flush_pending_cancel(raced=True)          # the worker writes it now: inside this request's bracket
        i = self.requests
        self.requests += 1
        self._after = True
        if self.transport_at == i:
            self._leave_evidence()
            self._failed_call = True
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
        wid = f"chatcmpl-{self.process}-{i}"
        if self.no_route_at != i:
            self._emit(wid, route, b, P, mem, i)
        tag = f"{req['id']}|{b}"
        reasoning = self.reasoning_of.get(req["id"], f"reason {tag}")
        content = "" if req["id"] in self.empty_ids else f"answer {tag}"
        self.completed += 1
        self.latest = self._latest(wid, mem, prompt_tokens=P, cached_tokens=b, ttft_s=1.0, prompt_eval_time_s=0.5,
                                   prefill_tok_s=900.0, decode_tok_s=20.0)
        calls = []
        if req["case"] == "tool" and req["turn"] == 1:
            calls = [{"id": "x", "function": {"name": "get_weather", "arguments": "{\"city\": \"Paris\"}"}}]
        if req["id"] in self.length_ids or req["id"] not in self.carried:
            finish = "length"
        else:
            finish = "tool_calls" if calls else "stop"
        return {"text": reasoning + MS.s34.SEP + content + MS.s34.SEP, "role": "assistant",
                "reasoning": reasoning, "content": content, **self._ids(i, wid),
                "raw_sha256": {"reasoning": sha(reasoning), "content": sha(content), "text": sha(tag),
                               "tool_calls": sha(MS.s34.tool_calls_text(calls))},   # as `s34.send` captures it
                "tool_calls": calls, "finish_reason": finish, "completion_tokens": 400, "prompt_tokens": P,
                "cached_tokens": b, "wall_s": 1.0}

    def chat_cancel(self, rid, headers, body, after_chunks, timeout):
        i = self.requests
        self.requests += 1
        self._after = True
        req, tid = self.request_of(rid, body)
        route, b = self.decide(req, tid)
        mem = None if self.arm == "old" else self.memory(req, route, b)
        wid = f"chatcmpl-{self.process}-{i}"
        if mem is not None:
            mem["windows"][-1]["outcome"] = "cancelled"
            self.terminal.append({"request_id": wid, "outcome": "cancelled", "reason": None, "apc_memory": mem})
        self._emit(wid, route, b, len(tid), None, i)
        ids = self._ids(i, wid, stream=True)
        if not self.late_cancel:
            self._pending_cancel = [wid, 0]              # a finished stream had nothing to cancel: no acknowledgement
        if self.late_cancel:
            return {"chunks_received": 300, "finish_seen": "length", "done_seen": True, "wall_s": 9.0, **ids}
        return {"chunks_received": after_chunks, "finish_seen": None, "done_seen": False, "wall_s": 2.0, **ids}

    def _cap_chat(self, i, rid, bsha):
        req = self.cap_by_body[bsha]
        P = req["frozen_prompt_tokens"]
        if self.cap_oom_at == i:
            self._leave_evidence()
            self._failed_call = True
            raise MS.Transport(f"{rid}: RemoteDisconnected")
        b = 0 if req["turn"] == 1 else int(P * 0.995)
        route = "cold" if b == 0 else "live"
        wins = [self.win("admission"), self.win("prefill"), self.win("decode"), self.win("retire")]
        if self.cap_bound_over == i:
            wins[1] = self.win("prefill", peak=MS.LIMIT_BYTES - (1 << 29), cache=1 << 29, limit=1 << 30)
        mem = self._ordinals({"windows": wins, "hot_count": 2, "hot_bytes": 10 << 30, "warm_parked_bytes": 1 << 30,
                              "warm_interior_bytes": 2 << 30, "duplicate_bytes": 1 << 30, "limit_bytes": MS.LIMIT_BYTES,
                              "losses": []})
        wid = f"chatcmpl-c-{i}"
        self._emit(wid, route, b, P, mem, i)
        self.completed += 1
        self.latest = self._latest(wid, mem, prompt_tokens=P, cached_tokens=b, ttft_s=2.0, prompt_eval_time_s=1.0)
        return {"text": "r" + MS.s34.SEP + "c" + MS.s34.SEP, "role": "assistant", "reasoning": "r", "content": "c",
                **self._ids(i, wid),
                "raw_sha256": {"reasoning": sha("r"), "content": sha("c"), "text": sha("rc"), "tool_calls": sha("[]")},
                "tool_calls": [], "finish_reason": "length", "completion_tokens": 100, "prompt_tokens": P, "cached_tokens": b,
                "wall_s": 3.0}


MEDIA_MARK = "¤"                                   # FakeTok: one char = one token; this char's id is the fake media id
CAP_CFG = {"image_token_id": ord(MEDIA_MARK), "video_token_id": ord("¥")}
S35_RECORD = Path(__file__).resolve().parents[2] / "results" / "m76" / "shrink-off-s35" / "capacity.json"


def s35_registered() -> dict:
    """S35-P2's registered capacity shape, read from its committed record (target / tolerance / window, roster sha)."""
    doc = json.loads(S35_RECORD.read_text())
    return {**{k: doc["params"][k] for k in ("target_tokens", "tolerance_tokens", "window_chars")},
            "roster_sha256": doc["roster_sha256"]}


def capacity_doc_rendered(template_kwargs: dict, *, tok=None, cfg=None, target=None, media_in=None) -> dict:
    """A frozen capacity roster in the validated shape AT S35-P2's registered sizes (v0.2.6): every chat's turn 1 renders
    (FakeTok, the given deployed template kwargs) to exactly the registered target, later turns longer; its media-free
    proof is the re-rendering's own counts / id digests (so the runner's pre-launch re-render reproduces it). `media_in`:
    a request id whose body carries the fake media placeholder (the proof still claims it media-free)."""
    tok = tok or FakeTok()
    cfg = CAP_CFG if cfg is None else cfg
    reg = s35_registered()
    target = reg["target_tokens"] if target is None else target
    over = len(MS.cap_chat_ids(tok, [{"role": "user", "content": ""}], template_kwargs))
    reqs, bodies, checked = [], {}, {}
    for phase, chat, turn, idle in MS.CAP_LAYOUT:
        rid = MS.cap_rid(phase, chat, turn)
        if chat == "warmup":
            content = "Say OK."
        else:
            head = f"{chat}:" + (MEDIA_MARK if rid == media_in else "")
            content = head + "x" * (target - over - len(head) + 100 * (turn - 1))
        msgs = [{"role": "user", "content": content}]
        b = {"model": MS.MODEL, "messages": msgs, "max_tokens": 32, "temperature": 0.0, "seed": 0, "stream": False}
        bsha = MS.sha256_bytes(MS.canon(b))
        bodies[bsha] = b
        ids = MS.cap_chat_ids(tok, msgs, template_kwargs)
        checked[rid] = {"tokens": len(ids), "ids_sha256": MS.sha256_bytes(MS.canon(ids)), "media_tokens": 0}
        reqs.append({"id": rid, "phase": phase, "chat": chat, "turn": turn, "idle_before_s": idle, "body_sha256": bsha,
                     "frozen_prompt_tokens": len(ids), "headers": {"x-session-id": f"s-{chat}"}})
    return {"schema": MS.SCHEMA_CAPACITY, "requests": reqs, "bodies": bodies, "template_kwargs": template_kwargs,
            "source_s35": {"path": "benchmark/results/m76/shrink-off-s35/capacity.json",
                           "roster_sha256": reg["roster_sha256"]},
            "sizes": {k: reg[k] for k in ("target_tokens", "tolerance_tokens", "window_chars")},
            "media_check": {"media_free": True, "requests": checked, "token_ids": MS.media_token_ids(cfg),
                            "config_sha256": MS.sha256_bytes(MS.canon(cfg)),
                            "tokenizer": {"name": MS.s34.V_TOKENIZER, "revision": MS.s34.snapshot_revision(tok)[0]}}}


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
