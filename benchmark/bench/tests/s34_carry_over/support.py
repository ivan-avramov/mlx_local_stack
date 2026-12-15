"""Hermetic harness for the S34-P8 carry-over instrument tests (spec `docs/specs/s34-merge-apc-main.md` v1.2, Interfaces).

The CLI always runs in a CHILD interpreter through `driver.py`, whose seams are outside the instrument's own code: a socket-level
HTTP redirect (:8000 router, :8091 worker -> in-process fakes), a fake `psutil` + `lsof` + `pmset` fed from a facts file (what
`bench.provenance` and the instrument read), capped `time.sleep`. Git is real: every fake arm is a real git worktree with real
nested fork repos at `src/mlx-vlm` / `src/mlx-serve` pinned by gitlinks, so the instrument's pin / clean checks run for real.

No test here depends on the field names of requests.json or the arm files: behaviour is asserted through the CLI's exit
status and output (`freeze` / `run` / `compare`), through the requests the fake router receives, and through schema-free scans
(any dict holding `messages` is a request body). The one in-process use of the instrument is `load_requests` (the designer-named
way to read the frozen set), used only to learn the frozen order.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[2]  # .../benchmark
REPO = BENCH.parent
MODULE = BENCH / "bench" / "s34_carry_over.py"
SCRIPT = BENCH / "results" / "m76" / "carry-over-s34" / "run_carry_over_s34.sh"
DRIVER = HERE / "driver.py"
MODEL = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
REAL_REGISTRY = REPO / "main_models.yaml"
REAL_READER = BENCH / "spikes" / "m72_13_served_smoke.py"


PRE_C424_SHRINK_LINE = "    cache_session_shrink: true  # C85: compact idle padding; restore the full floor on active reuse."


def pre_c424_registry_text() -> str:
    """The registry as these instruments' OLD arm ran it: today's `main_models.yaml` with V's `cache_session_shrink` line
    restored byte for byte to its pre-C424 form and V's C452 `tq4_exact_verify_below` block removed (C424 turned it `false` on `main`; the S34 / S35 instruments compare shrink ON
    against OFF, so their fixtures must not follow the live value). Scoped to V's entry by name; exactly one V entry and exactly
    one shrink line in it, else the fixture refuses."""
    text = REAL_REGISTRY.read_text()
    heads = list(re.finditer(rf"(?m)^  - name: {re.escape(MODEL)}\n", text))
    assert len(heads) == 1, f"expected exactly one {MODEL} entry in the registry, found {len(heads)}"
    nxt = re.compile(r"(?m)^(  - name: |\S)").search(text, heads[0].end())
    a, b = heads[0].end(), (nxt.start() if nxt else len(text))
    block, n = re.subn(r"(?m)^    cache_session_shrink:.*$", PRE_C424_SHRINK_LINE, text[a:b])
    assert n == 1, f"expected exactly one cache_session_shrink line in {MODEL}'s entry, found {n}"
    # C452 (2026-12-15) added M86 W4's `tq4_exact_verify_below` (with its CERTIFIED comment block) to V after these
    # instruments ran; their OLD / NEW arms are V without it, so the block is removed byte for byte (exactly once, else refuse).
    block, n = re.subn(r"(?m)^    # CERTIFIED M86 W4 C1 .*\n(?:    # .*\n)*    tq4_exact_verify_below: .*\n", "", block)
    assert n == 1, f"expected exactly one C452 tq4_exact_verify_below block in {MODEL}'s entry, found {n}"
    return text[:a] + block + text[b:]
GIT_ENV = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}

PROMPTS = [
    {"id": "A1-math-1", "text": "What is 17 * 23? Show the work step by step."},
    {"id": "A7-tg1-1", "text": "Write a Python function that parses a semantic version string and returns a tuple."},
]
A1, A7 = PROMPTS[0]["id"], PROMPTS[1]["id"]
PHASES = ("max1", "max2")


def git(args, cwd, env_extra=None):
    env = {**GIT_ENV, "HOME": str(cwd), **(env_extra or {})}
    r = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True)
    assert r.returncode == 0, f"git {args} failed: {r.stderr[-400:]}"
    return r.stdout.strip()


# --------------------------------------------------------------------------------------------------- registry facts
def _block(registry_text: str, model: str = MODEL) -> str:
    m = re.search(rf"^  - name: {re.escape(model)}\n(.*?)(?=^  - name: |\Z)", registry_text, re.S | re.M)
    assert m, f"{model} entry not found in the registry copy"
    return m.group(1)


def _field(block: str, key: str) -> str:
    m = re.search(rf"^    {key}:\s*(\S+)", block, re.M)
    assert m, f"registry entry has no {key}"
    return m.group(1)


_FAKE_VENV: Path | None = None


def fake_venv() -> Path:
    """A fake venv shared by the whole test process: `bin/python` is a wrapper that runs the real interpreter with the fork
    packages resolved from `$S34_FAKE_PKG_ROOT` (default: the process's cwd, the way an editable install of the arm's own
    checkout resolves them): `<root>/src/mlx-vlm` and `<root>/src/mlx-serve`; `bin/mlx-serve` is a `#!` script on it. The
    instrument resolves packages by running each process's OWN interpreter (`find_spec`), so this is the seam."""
    global _FAKE_VENV
    if _FAKE_VENV is None:
        d = Path(tempfile.mkdtemp(prefix="s34-venv-")).resolve()
        (d / "bin").mkdir()
        py = d / "bin" / "python"
        py.write_text('#!/bin/sh\nroot="${S34_FAKE_PKG_ROOT:-$PWD}"\n'
                      f'PYTHONPATH="$root/src/mlx-vlm:$root/src/mlx-serve" exec {sys.executable} "$@"\n')
        srv = d / "bin" / "mlx-serve"
        srv.write_text(f"#!{py}\nprint('fake mlx-serve')\n")
        for f in (py, srv):
            f.chmod(0o755)
        atexit.register(shutil.rmtree, d, True)
        _FAKE_VENV = d
    return _FAKE_VENV


def worker_argv(registry_text: str, *, drop=(), replace=None) -> list[str]:
    """The worker argv mlx-serve builds for V (flag names as `bench/arm_identity.py` lists them)."""
    b = _block(registry_text)
    flags = [("--model", _field(b, "hf_path")), ("--draft-kind", _field(b, "draft_kind")),
             ("--draft-model", _field(b, "draft_model")), ("--mtp-verify-scan", _field(b, "mtp_verify_scan")),
             ("--kv-bits", _field(b, "kv_bits")), ("--tq4-attention", _field(b, "tq4_attention")),
             ("--attention-policy", _field(b, "attention_policy")), ("--lazy-prompt-embeddings", None),
             ("--cache-session-shrink", "on"), ("--max-kv-size", _field(b, "max_kv_cache_size"))]
    replace = replace or {}
    out = [str(fake_venv() / "bin" / "python"), "-u", "-m", "mlx_vlm.server", "--host", "127.0.0.1", "--port", "8091"]
    for flag, val in flags:
        if flag in drop:
            continue
        val = replace.get(flag, val)
        out += [flag] if val is None else [flag, str(val)]
    return out


# --------------------------------------------------------------------------------------------------- real git arms
def make_forks(root: Path, tag: str) -> Path:
    """Two nested fork repos with one commit each (distinct content per `tag`)."""
    d = root / f"forks-{tag}"
    for fork in ("mlx-vlm", "mlx-serve"):
        r = d / fork
        r.mkdir(parents=True)
        (r / "fork.txt").write_text(f"{fork} {tag}\n")
        pkg = r / fork.replace("-", "_")                      # the importable package (mlx_vlm / mlx_serve)
        pkg.mkdir()
        (pkg / "__init__.py").write_text(f"# {fork} {tag}\n")
        git(["init", "-q"], r)
        git(["add", "."], r)
        git(["commit", "-q", "-m", f"{fork} {tag}"], r)
    return d


def make_worktree(root: Path, name: str, forks: Path, *, with_reader=True, head_tag=None) -> Path:
    """A real git repo shaped like an arm: registry, scripts, the counter reader, two gitlinked fork checkouts."""
    wt = root / name
    (wt / "scripts").mkdir(parents=True)
    (wt / "benchmark" / "spikes").mkdir(parents=True)
    (wt / "main_models.yaml").write_text(pre_c424_registry_text())
    (wt / "ARM").write_text(f"{head_tag or name}\n")
    (wt / "scripts" / "stack_stop.sh").write_text("#!/bin/sh\nexit 0\n")
    os.chmod(wt / "scripts" / "stack_stop.sh", 0o755)
    (wt / "runserver.sh").write_text("#!/bin/bash\nexit 0\n")
    if with_reader:
        shutil.copy2(REAL_READER, wt / "benchmark" / "spikes" / "m72_13_served_smoke.py")
    shutil.copytree(forks / "mlx-vlm", wt / "src" / "mlx-vlm")
    shutil.copytree(forks / "mlx-serve", wt / "src" / "mlx-serve")
    git(["init", "-q"], wt)
    git(["add", "-A"], wt)
    git(["commit", "-q", "-m", name], wt)
    return wt


# --------------------------------------------------------------------------------------------------- the fake box
def _canon(body) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


class World:
    """One arm's fake box: a real worktree, fake router + worker HTTP servers, a worker log, and the process / power facts."""

    def __init__(self, root: Path, name: str, forks: Path, prompts=PROMPTS, *, with_reader=True, router_pid=4101, worker_pid=4102,
                 worktree: Path | None = None):
        self.name, self.root = name, root
        self.worktree = worktree or make_worktree(root, name, forks, with_reader=with_reader)
        self.registry = self.worktree / "main_models.yaml"
        self.registry_text = self.registry.read_text()
        self.facts_path = root / f"{name}-facts.json"
        self.log_path = self.worktree / "logs" / "worker-max1.log"      # one fresh worker log per phase (the runner's contract)
        self.log_path.parent.mkdir(exist_ok=True)
        self.log_path.write_text("")
        self.texts = {p["text"]: p["id"] for p in prompts}
        self.overrides: dict[str, dict] = {}
        self.flaky = False            # an identical body repeated in this world answers differently (broken repeat control)
        self.no_token_ids = False     # the server returns no token ids
        self.health_status = 200
        self.zero_tq4 = False
        self.zero_mtp = False
        self.drop_at: int | None = None
        self.http_error_at: int | None = None
        # fix-round-3 knobs (all default to the healthy behaviour)
        self.fallback_only = False     # only `fallback:*` route counters rise (the certified route never ran)
        self.shrink_if = None          # callable(session id) -> bool: which sessions log a shrink-on-retire line (None: all)
        self.shrink_nth_max: int | None = None   # a session logs a shrink only for its first N retirements (None: every one)
        self.shrink_layers = 4         # cache layers per retire: a retire logs this many shrink lines (the real fork: 16 per retire)
        # the "before" size A (MiB) of the shrink lines: a number (every layer), a per-layer LIST (its length = lines logged), or
        # a callable(session id, nth retire) returning either
        self.shrink_a = 1024.0
        self._retires: dict[str, int] = {}
        self.worker_smax = "auto"      # worker MLX_VLM_CACHE_SESSION_MAX: "auto" (the phase's), "absent", or a literal
        self.tool_name, self.tool_city, self.tool_again = "get_weather", "Paris", False
        self.no_done = False           # streams end after the final usage chunk without `data: [DONE]`
        self.truncate_stream = False   # streams end after their first chunk (no finish reason, usage or [DONE])
        self.empty_at: set[int] = set()  # chat completion numbers answered with `choices[0].message == {}`
        self.unloaded = False
        self.private_dir = Path(tempfile.mkdtemp(prefix="s34-private-")).resolve()   # the raw answers' home (outside everything)
        self.worker_cwd: str | None = None
        self.worker_imports: list[str] | None = None   # files the worker has open / mapped (default: inside its own arm)
        self.on_post = None
        self.posts: list[dict] = []
        self._seen: dict[str, int] = {}
        self._lock = threading.Lock()
        # process / power facts
        self.phase = "max1"
        self.router_pid, self.worker_pid = router_pid, worker_pid
        self.router_listeners, self.worker_listeners = [router_pid], [worker_pid]
        self.router_argv = [str(fake_venv() / "bin" / "mlx-serve"), "start"]
        self.router_cwd = str(self.worktree)
        self.router_config = str(self.registry)
        self.router_session_max: str | None = None
        self.router_env_extra: dict[str, str] = {}
        self.worker_argv = worker_argv(self.registry_text)
        self.worker_env_extra: dict[str, str] = {}
        self.extra_procs: dict[str, dict] = {}
        self.power = {"wattage": 140, "voltage_mv": 28000, "battery": 85, "on_ac": True}
        self.router_srv, self.worker_srv = self._serve("router"), self._serve("worker")
        self.write_facts()

    # -- facts
    def set_phase(self, phase):
        self.phase = phase
        self.log_path = self.worktree / "logs" / f"worker-{phase}.log"
        if not self.log_path.exists():
            self.log_path.write_text("")
        self.write_facts()

    def write_facts(self):
        smax = "1" if self.phase == "max1" else "2"
        renv = {"MLX_SERVE_CONFIG": self.router_config, "MLX_VLM_CACHE_SESSION_MAX": self.router_session_max or smax,
                "HOME": str(self.root), **self.router_env_extra}
        wenv = {"HOME": str(self.root), "MLX_VLM_LOG_FILE": str(self.log_path), "MLX_VLM_LOG_LEVEL": "INFO",
                **self.worker_env_extra}
        if self.worker_smax == "auto":
            wenv["MLX_VLM_CACHE_SESSION_MAX"] = smax
        elif self.worker_smax != "absent":
            wenv["MLX_VLM_CACHE_SESSION_MAX"] = self.worker_smax
        imports = self.worker_imports if self.worker_imports is not None else [
            str(self.worktree / "src" / "mlx-vlm" / "mlx_vlm" / "server.py"),
            str(self.worktree / "src" / "mlx-serve" / "mlx_serve" / "app.py")]
        procs = {str(self.router_pid): {"argv": self.router_argv, "cwd": self.router_cwd, "env": renv, "ppid": 1},
                 str(self.worker_pid): {"argv": self.worker_argv, "cwd": self.worker_cwd or str(self.worktree), "env": wenv,
                                        "ppid": self.router_pid, "open_files": imports}, **self.extra_procs}
        facts = {"procs": procs, "power": self.power,
                 "listeners": {"8000": self.router_listeners, "8091": self.worker_listeners}}
        tmp = self.facts_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(facts))
        os.replace(tmp, self.facts_path)

    def log(self, line):
        with open(self.log_path, "a") as f:
            f.write(line + "\n")

    def unload(self):
        """`POST /v1/models/unload`: the worker exits (its port frees); the next chat request cold-loads a new worker pid."""
        self.unloaded = True
        self.worker_listeners = []
        self.write_facts()

    def reload(self):
        self.unloaded = False
        self.worker_pid += 10
        self.worker_listeners = [self.worker_pid]
        self.write_facts()

    # -- servers
    def _serve(self, kind):
        world = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if kind == "router":
                    code = world.health_status if self.path.startswith("/health") else 404
                    self._json(code, {"status": "ok" if code == 200 else "down"})
                else:
                    self._json(200, world.worker_health())

            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if kind == "router" and self.path.startswith("/v1/models/unload"):
                    world.unload()
                    return self._json(200, {"status": "ok"})
                if kind != "router" or not self.path.startswith("/v1/chat/completions"):
                    return self._json(200, {})
                sid = self.headers.get("x-session-id", "-")
                if world.unloaded:
                    world.reload()
                with world._lock:
                    world.posts.append({"body": body, "headers": {k.lower(): v for k, v in self.headers.items()}})
                    idx = len(world.posts)
                world.log(f"INFO request session={sid} stream={bool(body.get('stream'))}")
                if world.drop_at == idx:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                if world.http_error_at == idx:
                    return self._json(500, {"error": "boom"})
                r = world.respond(body)
                with world._lock:
                    nth = world._retires[sid] = world._retires.get(sid, 0) + 1
                if (world.shrink_if is None or world.shrink_if(sid)) and (world.shrink_nth_max is None or nth <= world.shrink_nth_max):
                    # the session retires as the request ends: the fork's own line (no session id on it, no restore line exists)
                    a = world.shrink_a(sid, nth) if callable(world.shrink_a) else world.shrink_a
                    per_layer = list(a) if isinstance(a, (list, tuple)) else [a] * world.shrink_layers   # one line per cache layer
                    b = 12.0
                    for la in per_layer:      # a retire is a BURST of lines (the fork's `_shrink_cache_entries`, one per layer)
                        world.log(f"2026-12-08 12:00:00,000 - mlx_vlm.generate - INFO - Session cache shrink-on-retire: "
                                  f"PreallocKVCache offset={8 * nth} reduced owned buffers by {la - b:.2f} MiB "
                                  f"({la:.2f} -> {b:.2f} MiB)")
                world.log(f"INFO Request completed session={sid} tokens={r['ctoks']}")
                if body.get("stream"):
                    self._sse(r)
                elif idx in world.empty_at:
                    self._json(200, {"id": "chatcmpl-fake", "object": "chat.completion", "model": MODEL,
                                     "choices": [{"index": 0, "message": {}, "finish_reason": "stop"}]})
                else:
                    self._json(200, world.completion(r))
                if world.on_post:
                    world.on_post(idx)

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _sse(self, r):
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                chunks = []
                if r["tool_call"]:
                    chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": 0, "id": "call_fake_1", "type": "function",
                         "function": {"name": world.tool_name,
                                      "arguments": json.dumps({"city": world.tool_city})}}]}, "finish_reason": None}]})
                else:
                    text, ids = r["text"], r["ids"]
                    third = max(1, len(text) // 3)
                    for k, p in enumerate((text[:third], text[third:2 * third], text[2 * third:])):
                        ch = {"index": 0, "delta": {"content": p}, "finish_reason": None}
                        if not world.no_token_ids:
                            ch["token_ids"] = ids[3 * k: 3 * k + 3] if k < 2 else ids[6:]
                        chunks.append({"choices": [ch]})
                chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": r["finish"]}],
                               "usage": {"prompt_tokens": 5, "completion_tokens": r["ctoks"], "total_tokens": 5 + r["ctoks"],
                                         "prompt_tokens_details": {"cached_tokens": r["cached"]}},
                               "timings": world.timings()})
                if world.truncate_stream:
                    chunks = chunks[:1]
                for c in chunks:
                    self.wfile.write(b"data: " + json.dumps(c).encode() + b"\n\n")
                if not world.no_done and not world.truncate_stream:
                    self.wfile.write(b"data: [DONE]\n\n")

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    @property
    def router_port(self):
        return self.router_srv.server_address[1]

    @property
    def worker_port(self):
        return self.worker_srv.server_address[1]

    def close(self):
        for s in (self.router_srv, self.worker_srv):
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.private_dir, ignore_errors=True)

    # -- behaviour
    def user_text(self, body):
        msgs = [m for m in body.get("messages", []) if m.get("role") == "user"]
        c = msgs[-1].get("content") if msgs else ""
        return c if isinstance(c, str) else json.dumps(c)

    def respond(self, body) -> dict:
        h = hashlib.sha256(_canon(body).encode()).hexdigest()
        with self._lock:
            seen = self._seen[h] = self._seen.get(h, 0) + 1
        ids = [int(h[i:i + 4], 16) for i in range(0, 40, 4)]
        text = "R:" + h[:40]
        if self.flaky and seen > 1:
            text += "!"
        msgs = body.get("messages", [])
        r = {"text": text, "ids": ids, "finish": "stop", "ctoks": len(ids), "tool_call": False,
             "cached": 128 if any(m.get("role") == "assistant" for m in msgs) else 0}
        if body.get("tools") and (self.tool_again or not any(m.get("role") == "tool" for m in msgs)):
            r.update(tool_call=True, finish="tool_calls", text="")
        ov = self.overrides.get(self.texts.get(self.user_text(body), ""))
        if ov:
            if "text_at" in ov:
                i = ov["text_at"]
                r["text"] = text[:i] + ("#" if text[i] != "#" else "@") + text[i + 1:]
            if "ids_at" in ov:
                r["ids"] = list(ids)
                r["ids"][ov["ids_at"]] += 1
            if "extra_tokens" in ov:
                r["ctoks"] += ov["extra_tokens"]
            if "finish" in ov:
                r["finish"] = ov["finish"]
            if "append" in ov:
                r["text"] += ov["append"]
        return r

    def timings(self):
        return {"draft_kind": "mtp", "draft_rounds": 0 if self.zero_mtp else 5, "draft_n": 0 if self.zero_mtp else 10,
                "draft_n_accepted": 0 if self.zero_mtp else 7}

    def completion(self, r) -> dict:
        choice = {"index": 0, "message": {"role": "assistant", "content": r["text"], "reasoning_content": ""},
                  "finish_reason": r["finish"]}
        if not self.no_token_ids:
            choice["token_ids"] = r["ids"]
        return {"id": "chatcmpl-fake", "object": "chat.completion", "model": MODEL, "choices": [choice],
                "usage": {"prompt_tokens": 5, "completion_tokens": r["ctoks"], "total_tokens": 5 + r["ctoks"],
                          "prompt_tokens_details": {"cached_tokens": r["cached"]}}, "timings": self.timings()}

    def worker_health(self) -> dict:
        n = 0 if self.zero_tq4 else 100 + 7 * len(self.posts)
        if self.fallback_only:     # V's certified routes never run; only the fallbacks count
            rc = {"p2s": 0, "mma": 0, "native:prefill": 0, "native:verify": 0, "fallback:prefill": n, "fallback:verify": n}
        else:                      # V's positive routes (bench/p475_kv.py ROUTE_RULES["V"]); d2_verify stays 0
            rc = {"p2s": n, "mma": n, "native:prefill": n, "native:verify": n, "d2_verify": 0}
        return {"status": "ok", "tq4_attention": {"mode": "m72_v1", "route_counts": rc}}


# --------------------------------------------------------------------------------------------------- CLI runner
class Result:
    def __init__(self, cp):
        self.rc, self.stdout, self.stderr = cp.returncode, cp.stdout, cp.stderr
        self.out = cp.stdout + "\n" + cp.stderr


def cli(args, world: World | None = None, *, timeout=600) -> Result:
    assert MODULE.exists(), "benchmark/bench/s34_carry_over.py does not exist"
    import tempfile
    root = world.root if world else Path(tempfile.gettempdir())
    env = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "PYTHONPATH": str(BENCH), "HOME": str(root), "TMPDIR": str(root),
           "S34_FAKE_ROUTER_PORT": str(world.router_port if world else 0),
           "S34_FAKE_WORKER_PORT": str(world.worker_port if world else 0),
           "S34_FACTS": str(world.facts_path) if world else "", "PYTHONDONTWRITEBYTECODE": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "S34_BENCH": str(BENCH)}
    diag = HERE / "diag_replace.json"        # diagnostic runs only (see driver.py): present only while a diagnostic run is made
    if diag.exists():
        env["S34_DIAG_REPLACE"] = diag.read_text()
    cp = subprocess.run([sys.executable, str(DRIVER), *map(str, args)], cwd=BENCH, env=env, capture_output=True, text=True,
                        timeout=timeout)
    r = Result(cp)
    assert "HERMETIC-GUARD" not in r.out, f"the instrument tried a non-fake connection:\n{r.out[-1500:]}"
    assert "No module named" not in r.out, r.out[-800:]
    assert "Traceback" not in r.out, f"the instrument crashed:\n{r.out[-1800:]}"
    return r


def run_phase(world: World, requests, out, phase, *, worker_log=True, extra=(), **kw) -> Result:
    """`run` as the runner calls it: the phase's worker log (`--worker-log`, the file the worker's MLX_VLM_LOG_FILE names) and a
    private dir for the raw answers (`--private-dir`, outside the published dir and the arm)."""
    world.set_phase(phase)
    args = ["run", "--requests", requests, "--arm-worktree", world.worktree, "--registry", world.registry, "--phase", phase,
            "--out", out, "--private-dir", world.private_dir]
    if worker_log:
        args += ["--worker-log", world.log_path]
    return cli([*args, *extra], world, **kw)


def run_arm(world: World, requests, out) -> list[Result]:
    """Both phases of one arm, accumulating into `out`; stops at the first failure."""
    res = []
    for ph in PHASES:
        res.append(run_phase(world, requests, out, ph))
        if res[-1].rc != 0:
            break
    return res


# --------------------------------------------------------------------------------------------------- schema-free helpers
def bodies_in(path) -> list[dict]:
    """Every request body in a requests.json, schema-free: any dict that holds `messages`."""
    found: list[dict] = []

    def walk(o):
        if isinstance(o, dict):
            if "messages" in o:
                found.append(o)
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.loads(Path(path).read_text()))
    return found


def user_chars(b) -> int:
    return sum(len(m["content"]) for m in b.get("messages", []) if m.get("role") == "user" and isinstance(m.get("content"), str))


def frozen_order(path) -> list[dict]:
    """The frozen request bodies in send order, via the instrument's own `load_requests` (the designer-named reader)."""
    sys.path.insert(0, str(BENCH))
    from bench import s34_carry_over as M
    doc, _ = M.load_requests(path)
    return [doc["bodies"][r["body_sha256"]] for r in sorted(doc["requests"], key=lambda r: r["order"])]


def strings_in(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from strings_in(k)
            yield from strings_in(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings_in(v)


def names_position(out: str, fixture_id: str, positions) -> bool:
    """The output names `fixture_id` on a line and a number from `positions` appears on that line or the next."""
    lines = out.splitlines()
    for i, ln in enumerate(lines):
        if fixture_id in ln:
            window = " ".join(lines[i:i + 2])
            if any(re.search(rf"(?<!\d){p}(?!\d)", window) for p in positions):
                return True
    return False
