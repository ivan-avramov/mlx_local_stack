"""Shared fakes for the M86 W4 served-instrument tests (no model, no GPU, no real router).

Nothing here guesses the CLI; the argv guesses sit at the top of each test file (`guess_*`). What this module DOES fix, as the
fake's contract (the implementer reads it here; it follows the stack's existing shapes):

  router  (one ephemeral port)   POST /v1/models/load, POST /v1/models/unload, GET /v1/models (worker status, with `pid`),
                                 POST /v1/chat/completions -> OpenAI body: choices[0].message.{content, reasoning_content},
                                 choices[0].finish_reason, usage.completion_tokens, usage.prompt_tokens_details.cached_tokens
  worker  (second ephemeral port) GET /health -> {"pid", "tq4_attention": {"mode", "exact_verify_below", "route_counts"},
                                 "mtp": {"drafted", "accepted"}}   (the `tq4_attention` block is provenance.tq4_route_counts' shape)

A load starts a NEW worker "process" (new pid, zeroed counters, `generation` + 1). Prompt size is read back from the request as
chars / 4 (the tests freeze with `--chars-per-token 4`). The fake behaves like a correct stack unless a knob says otherwise.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[3]          # .../benchmark
T = 65536
CHARS_PER_TOKEN = 4
TARGETS = {"s1k5": 1536, "k8": 8192, "k32": 32768, "tm8": T - 8192, "tp4": T + 4096, "k128": 131072}
GEN = 200                                                  # fake generation length (far below T)
SKIP_OWNERSHIP_ENV = "M86_W4_ALLOW_FAKE_ROUTER_FOR_TESTS"   # GUESS: the one seam the implementer must give the tests
FAMILY_MODE = {"X": "m72_exact", "V": "m72_v1", "VT": "m72_v1"}
GITLINKS = {"mlx-vlm": "19159d1" + "0" * 33, "mlx-serve": "e16f79c3" + "0" * 32}   # GUESS: gitlink paths; shas per spec
OLD_LINKS = {"mlx-vlm": "a" * 40, "mlx-serve": "b" * 40}
MODEL = "fake-registry-model"


def make_corpus(path: Path, n_chars: int = 700_000) -> Path:
    rng = random.Random(7)
    lines, size = [], 0
    while size < n_chars:
        ln = f"def f{rng.randrange(10**6)}(a, b):  # {rng.randrange(10**9)}\n    return a * {rng.randrange(999)} + b\n"
        lines.append(ln)
        size += len(ln)
    path.write_text("".join(lines))
    return path


def run_module(args, cwd=None, env_extra=None, timeout=300):
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG", "PYTHONPATH")}
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-m", "bench.m86_w4_served", *map(str, args)], cwd=cwd or BENCH_DIR,
                       capture_output=True, text=True, timeout=timeout, env=env)
    if "No module named" in r.stderr and "m86_w4_served" in r.stderr:     # a refusal test must not pass on a missing module
        import pytest
        pytest.fail("bench.m86_w4_served does not exist yet (no vacuous 'nonzero exit' passes)")
    if "unrecognized arguments" in r.stderr or "invalid choice" in r.stderr:   # likewise for a wrong guessed argv
        import pytest
        pytest.fail(f"guessed argv rejected by the CLI: {r.stderr[-300:]}")
    return r


# ------------------------------------------------------------------------------------------------------ fake stack
class FakeStack:
    def __init__(self, arm, **knobs):
        self.arm, self.knobs = arm, knobs
        self.lock = threading.Lock()
        self.pid, self.generation, self.loaded = 1000, 0, False
        self.counts, self.mtp = {}, [0, 0]
        self.chat_log, self.loads, self.unloads, self.requests_seen = [], 0, 0, 0
        self.sessions = set()
        self.http_hits = 0                                  # every request of any kind (M50 refusal test)
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _send(self, code, body, raw=False):
                data = body.encode() if raw else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                with outer.lock:
                    outer.http_hits += 1
                    outer._get(self)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                with outer.lock:
                    outer.http_hits += 1
                    outer._post(self, body)

        self.router = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.worker = ThreadingHTTPServer(("127.0.0.1", 0), H)
        for s in (self.router, self.worker):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.router_url = f"http://127.0.0.1:{self.router.server_address[1]}"
        self.worker_url = f"http://127.0.0.1:{self.worker.server_address[1]}"

    def close(self):
        for s in (self.router, self.worker):
            s.shutdown()
            s.server_close()

    # -- routing
    def _get(self, h):
        if h.server is self.worker:
            if not self.loaded or self.knobs.get("health_503"):
                return h._send(503, {"error": "not ready"})
            return h._send(200, self._health())
        if h.path.startswith("/v1/models"):
            return h._send(200, {"data": [{"id": MODEL, "status": "ready" if self.loaded else "unloaded", "pid": self.pid}]})
        h._send(404, {})

    def _post(self, h, body):
        if h.path == "/v1/models/load":
            if not self.loaded:
                self.loaded, self.loads = True, self.loads + 1
                self.pid, self.generation = self.pid + 1, self.generation + 1
                self.counts, self.mtp, self.sessions = {}, [0, 0], set()
            return h._send(200, {"status": "ready", "pid": self.pid})
        if h.path == "/v1/models/unload":
            self.loaded, self.unloads = False, self.unloads + 1
            return h._send(200, {"status": "unloaded"})
        if h.path == "/v1/chat/completions":
            return self._chat(h, body)
        h._send(404, {})

    def _health(self):
        mode = FAMILY_MODE[self.arm]
        evb = self.knobs.get("reported_threshold", T if self.arm == "VT" else None)
        return {"pid": self.pid, "tq4_attention": {"mode": mode, "exact_verify_below": evb, "route_counts": dict(self.counts)},
                "mtp": {"drafted": self.mtp[0], "accepted": self.mtp[1]}}

    # -- chat
    def _chat(self, h, body):
        self.requests_seen += 1
        k, n = self.knobs, self.requests_seen
        req = json.loads(body)
        text = "".join(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]) for m in req["messages"])
        est = len(text) // CHARS_PER_TOKEN
        sid = h.headers.get("x-session-id")
        turn = 2 if (sid and sid in self.sessions) else 1
        if sid:
            self.sessions.add(sid)
        a4 = turn == 2
        bucket = min(TARGETS, key=lambda b: abs(TARGETS[b] - est)) if not (a4 and turn == 2) else "a4t2"
        self.chat_log.append(dict(n=n, seed=req.get("seed"), est=est, bucket=bucket, sid=sid, turn=turn,
                                  generation=self.generation, max_tokens=req.get("max_tokens")))
        if k.get("drop_on") == n:
            h.close_connection = True
            return h.connection.close()
        if k.get("http500_on") == n:
            return h._send(500, {"error": "boom"})
        if k.get("malformed_on") == n:
            return h._send(200, "<<not json", raw=True)
        if k.get("no_choices_on") == n:
            return h._send(200, {"usage": {}})
        below = est + GEN < T and not a4
        family = "x" if self.arm == "X" else "v" if self.arm == "V" else ("x" if below else "v")
        if self.arm == "VT" and k.get("below_wrong") and below:
            family = "w"
        if self.arm == "VT" and k.get("above_wrong") and not below:
            family = "w"
        if k.get("unstable_bucket") == bucket and self.generation >= 2 and self.arm == k.get("unstable_arm", self.arm):
            family += "-drift"
        # routes
        delta = {}
        if self.arm == "X":
            delta = {"d2_verify": 5}
        elif self.arm == "V":
            delta = {"mma": 5}
        else:
            exact = below and not (a4 and turn == 2)
            if exact:
                delta = {"d2_verify": 5, "gate:exact": 5}
            else:
                delta = {"mma": 5, "gate:v1": 5}
        if bucket == "s1k5" and not k.get("no_short_route"):
            delta["per_query:short"] = 5
        if self.arm == "VT" and k.get("route_below_mma") and below:
            delta["mma"] = 3
        if self.arm == "VT" and k.get("route_above_d2") and not below:
            delta["d2_verify"] = 3
        if self.arm == "VT" and k.get("a4_gate_exact") and a4 and turn == 2:
            delta["gate:exact"] = 2
        for key, v in delta.items():
            self.counts[key] = self.counts.get(key, 0) + v
        if not k.get("mtp_zero"):
            self.mtp[0] += 30
            self.mtp[1] += 20
        if k.get("pid_change_on") == n:
            self.pid += 1
        if k.get("regress_on") == n:
            self.counts = {key: max(0, v - 50) for key, v in self.counts.items()}
        cached = 0
        if a4 and turn == 2:
            cached = k.get("a4_cached", T + 4000)
        elif k.get("cached_on_cold") == n:
            cached = 128
        out = {"choices": [{"message": {"content": f"answer|{family}|{bucket}|{turn}", "reasoning_content": f"think|{family}|{bucket}|{turn}"},
                            "finish_reason": "stop"}],
               "usage": {"prompt_tokens": est, "completion_tokens": GEN + (1 if family.startswith("v") else 0),
                         "prompt_tokens_details": {"cached_tokens": cached}}}
        h._send(200, out)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------------------------------------------ git arms
def _git(cwd, *args, check=True):
    env = {"PATH": os.environ["PATH"], "HOME": str(cwd), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    r = subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if check and r.returncode:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


REGISTRY = f"""mlx_port: 8001
models:
  {MODEL}:
    hf_path: example/model
    tq4_attention: m72_v1
    kv_bits: 4
"""


class Arms:
    """A base repo and three real worktrees (X / V / VT), each one commit on the base; `edit(arm, fn)` amends an arm's files /
    gitlinks BEFORE its commit via `mutate[arm]`."""

    def __init__(self, root: Path, mutate=None, build_arms=True):
        self.root, mutate = Path(root), mutate or {}
        self.repo = self.root / "base"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "main_models.yaml").write_text(REGISTRY)
        (self.repo / "README.md").write_text("base\n")
        for p, sha in OLD_LINKS.items():
            _git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},{p}")
        _git(self.repo, "add", "main_models.yaml", "README.md")
        _git(self.repo, "commit", "-q", "-m", "base")
        self.base = _git(self.repo, "rev-parse", "HEAD")
        self.dirs = {}
        if not build_arms:
            return
        for arm in ("X", "V", "VT"):
            d = self.root / f"arm_{arm}"
            _git(self.repo, "worktree", "add", "-q", "-b", f"arm-{arm}", str(d), self.base)
            reg = d / "main_models.yaml"
            txt = reg.read_text()
            if arm == "X":
                txt = txt.replace("tq4_attention: m72_v1", "tq4_attention: m72_exact")
            if arm == "VT":
                txt = txt.replace("    tq4_attention: m72_v1\n", "    tq4_attention: m72_v1\n    tq4_exact_verify_below: 65536\n")
            reg.write_text(txt)
            for p, sha in GITLINKS.items():
                _git(d, "update-index", "--add", "--cacheinfo", f"160000,{sha},{p}")
            if arm in mutate:
                mutate[arm](d)
            _git(d, "add", "-A")
            _git(d, "commit", "-q", "--allow-empty", "-m", f"arm {arm}")
            self.dirs[arm] = d

    def head(self, arm):
        return _git(self.dirs[arm], "rev-parse", "HEAD")


def two_parent_arm(root: Path):
    """Arms whose VT commit has two parents (the base and a side commit that touches nothing the arm changes)."""
    a = Arms(root)
    d = a.dirs["VT"]
    _git(a.repo, "checkout", "-q", "-b", "side", a.base)
    (a.repo / "side.txt").write_text("s\n")
    _git(a.repo, "add", "side.txt")
    _git(a.repo, "commit", "-q", "-m", "side")
    side = _git(a.repo, "rev-parse", "HEAD")
    tree = _git(d, "rev-parse", "HEAD^{tree}")
    new = _git(d, "commit-tree", tree, "-p", a.base, "-p", side, "-m", "two parents")
    _git(d, "reset", "-q", "--hard", new)
    return a
