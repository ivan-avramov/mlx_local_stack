"""Hermetic fakes for the S35-P2 tests: git worlds (an OLD / NEW worktree pair as real git), a fake box (router, worker, worker log,
process facts) that extends S34's `World`, and the runner tree. Nothing here binds to the candidate: that is `adapter.py`.

Fidelity notes (what the fake box does, so a green test means something):
  - OLD / NEW are real `git worktree`s of one repo, NEW a single child commit of OLD; the fork checkouts are real nested repos pinned
    by gitlinks (S34's `make_forks`), so every pin / clean / diff check runs against git for real.
  - the worker answers from a hash of the request body (identical bodies -> identical answers on both arms), logs the fork's
    `shrink-on-retire` line (16 per-layer lines per retire, V's real shape from the S34 record) only when the ARM'S OWN REGISTRY has
    `cache_session_shrink: true` (or a test forces it), reports `prompt_tokens` / `cached_tokens` from the session it keeps, and
    `timings.peak_memory` from a configurable sequence.
  - the S34 fixtures are the committed S34 `requests.json` itself (the spec's exact-fixtures rule), 38 requests.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from bench.tests.s34_carry_over import support as S34
from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import faketok

MISSING = object()
MODEL = A.MODEL
git = S34.git


# ------------------------------------------------------------------------------------------------------- S34 fixtures
@lru_cache(maxsize=1)
def s34_doc() -> dict:
    return json.loads(A.S34_REQUESTS.read_text())


@lru_cache(maxsize=1)
def s34_id_by_body() -> dict:
    """canon(body) -> request id of the FIRST-role request with that body (a repeat control shares its body and answer)."""
    d, out = s34_doc(), {}
    for r in sorted(d["requests"], key=lambda r: r["order"]):
        out.setdefault(S34._canon(d["bodies"][r["body_sha256"]]), r["id"])
    return out


def fid(fixture: str, turn: int = 1, phase: str = "max1") -> str:
    return f"{phase}/{fixture}/first/t{turn}"


CONT1, CONT2 = fid("session-continuation", 1, "max2"), fid("session-continuation", 2, "max2")
TOOL1, TOOL2 = fid("session-tool", 1, "max2"), fid("session-tool", 2, "max2")
A1_ID = fid("a1-test_prealgebra_1003.json")
A7_ID = fid("a7-python-grade-school")
A5_ID = fid("a5-code-30000-0")


# ------------------------------------------------------------------------------------------------------- the registry
def registry_text() -> str:
    """OLD's registry: shrink ON (pre-C424), whatever `main` ships today."""
    return S34.pre_c424_registry_text()


def _v_span(text: str):
    m = re.search(rf"^  - name: {re.escape(MODEL)}\n(.*?)(?=^  - name: |\Z)", text, re.S | re.M)
    assert m, "V's entry is not in the registry copy"
    return m.start(1), m.end(1)


def edit_v(text: str, key: str, value: str) -> str:
    """Change one scalar key inside V's entry, keeping everything else (comments included) byte for byte."""
    a, b = _v_span(text)
    blk, n = re.subn(rf"(^    {key}:[ \t]*)\S+", rf"\g<1>{value}", text[a:b], count=1, flags=re.M)
    assert n == 1, f"V has no `{key}` line"
    return text[:a] + blk + text[b:]


def add_v_key(text: str, line: str) -> str:
    a, b = _v_span(text)
    return text[:a] + line + "\n" + text[a:]


def edit_other_model(text: str) -> str:
    """A change inside the FIRST other model's entry (a key unrelated to V)."""
    m = re.search(r"^  - name: Ornith-1.0-35B-mlx-uniform-4bit\n(.*?)^    prefill_step_size: 512", text, re.S | re.M)
    assert m
    return text.replace("    prefill_step_size: 512", "    prefill_step_size: 1024", 1)


def shrink_of(text: str) -> str:
    doc = yaml.safe_load(text)
    e = next(m for m in doc["models"] if m["name"] == MODEL)
    return "on" if e.get("cache_session_shrink") else "off"


def worker_argv35(text: str, *, drop=(), replace=None) -> list:
    """V's worker argv as mlx-serve builds it, the shrink flag explicit and equal to the registry's own value."""
    return S34.worker_argv(text, drop=drop, replace={"--cache-session-shrink": shrink_of(text), **(replace or {})})


# ------------------------------------------------------------------------------------------------------- git worlds
def flip_shrink(wt: Path) -> None:
    p = wt / "main_models.yaml"
    p.write_text(edit_v(p.read_text(), "cache_session_shrink", "false"))


def flip_shrink_and_comment(wt: Path) -> None:
    """The realistic C424 commit: the value flips AND the line's comment is reworded (comments are not registry facts)."""
    p = wt / "main_models.yaml"
    t = edit_v(p.read_text(), "cache_session_shrink", "false")
    t = t.replace("# C85: compact idle padding; restore the full floor on active reuse.",
                  "# C424: shrink OFF (interim); idle padding is kept, no restore needed.")
    p.write_text(t)


def edit_file(rel: str, fn):
    def step(wt: Path):
        p = wt / rel
        p.write_text(fn(p.read_text()))
    return step


def v_key(key: str, value: str):
    return lambda wt: edit_file("main_models.yaml", lambda t: edit_v(t, key, value))(wt)


def add_file(rel: str, text: str = "x\n"):
    def step(wt: Path):
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(text)
    return step


def del_file(rel: str):
    return lambda wt: (wt / rel).unlink()


def chmod_registry(wt: Path) -> None:
    (wt / "main_models.yaml").chmod(0o755)


def comment_only(wt: Path) -> None:
    p = wt / "main_models.yaml"
    p.write_text(p.read_text() + "\n# a comment, no registry fact\n")


def bump_fork(fork: str, forks_root: Path):
    """Move the NEW arm's gitlink for one fork to another real commit (a different fork pin)."""
    def step(wt: Path):
        shutil.rmtree(wt / "src" / fork)
        shutil.copytree(forks_root / fork, wt / "src" / fork)
    return step


def commit(wt: Path, msg: str) -> str:
    git(["add", "-A"], wt)
    git(["commit", "-q", "-m", msg], wt)
    return git(["rev-parse", "HEAD"], wt)


class Tree:
    """R (a git repo shaped like the stack) + OLD / NEW worktrees + (optionally) the runner layout. Attributes: R, old, new, here,
    s34, tmp, env, script, old_sha, new_sha."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _exe(path: Path, text: str):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


STUB = '''import json, os, sys
with open(os.environ["S35_STUB_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
rc = int(os.environ.get("S35_STUB_" + cmd.upper().replace("-", "_") + "_RC", "0"))
if cmd == "run" and sys.argv[sys.argv.index("--arm-worktree") + 1].rstrip("/").endswith("/new"):
    rc = int(os.environ.get("S35_STUB_RUN_NEW_RC", rc))
if cmd == "run" and sys.argv[sys.argv.index("--arm-worktree") + 1].rstrip("/").endswith("/old"):
    rc = int(os.environ.get("S35_STUB_RUN_OLD_RC", rc))
if cmd in ("run", "smoke", "capacity") and "--out" in sys.argv:
    open(sys.argv[sys.argv.index("--out") + 1], "w").write("{}")
if cmd == "compare" and rc == 0:
    print("CARRIES (output-identical) cache_session_shrink on -> off")
sys.exit(rc)
'''
SHIM_UV = """#!/bin/sh
echo "uv $*" >> "$S35_SHIM_LOG"
case "$*" in
  *mlx-serve*start*)
    env | grep -E '^(APC_|[A-Za-z0-9_]*SERIAL_TEXT_APC)' | cut -d= -f1 | sort | tr '\\n' ' ' >> "$S35_APC_LOG"; echo >> "$S35_APC_LOG"
    echo "${MLX_VLM_CACHE_SESSION_MAX:-unset}" >> "$S35_SMAX_LOG"
    /bin/sleep 600 </dev/null >/dev/null 2>&1 &
    echo $! > "$S35_MARK" ;;
esac
exit 0
"""
SHIM_LSOF = """#!/bin/sh
case "$*" in *TCP:8000*) ;; *) exit 1 ;; esac
[ -f "$S35_MARK" ] || exit 1
pid=$(cat "$S35_MARK")
kill -0 "$pid" 2>/dev/null || exit 1
echo "$pid"
"""
STOP = '#!/bin/sh\necho stop >> "$S35_SHIM_LOG"\n[ -f "$S35_MARK" ] && kill "$(cat "$S35_MARK")" 2>/dev/null\nrm -f "$S35_MARK"\nexit 0\n'


def build_tree(tmp: Path, forks: dict, *, old_edit=None, steps=(flip_shrink,), instrument: str | None = None,
               requests_bytes: bytes | None = None, capacity: bytes | None = b'{"frozen": true}\n', runner: bool = False) -> Tree:
    """`instrument`: None (no runner layout), "stub" (a logging stub in place of the candidate module) or "real" (the candidate
    module, run in the hermetic child through the `python` wrapper: sockets blocked, empty process facts)."""
    runner = runner or bool(instrument)
    R = tmp / "R"
    here = R / "benchmark" / "results" / "m76" / "shrink-off-s35"
    s34 = R / "benchmark" / "results" / "m76" / "carry-over-s34"
    here.mkdir(parents=True)
    s34.mkdir(parents=True)
    (s34 / "requests.json").write_bytes(A.S34_REQUESTS.read_bytes() if requests_bytes is None else requests_bytes)
    # S34's recorded NEW run: the runner reads its per-retire-group shrink-line counts (read only, committed in the repo)
    (s34 / "new.json").write_bytes(A.S34_RECORDS[1].read_bytes())
    if capacity is not None:
        (here / "capacity.json").write_bytes(capacity)
    if runner and A.RUNNER.exists():      # absent runner (the feature is not there yet): the tests then fail on its exit status
        shutil.copy2(A.RUNNER, here / A.RUNNER.name)
    (R / "scripts").mkdir()
    _exe(R / "scripts" / "stack_stop.sh", STOP)
    _exe(R / "runserver.sh", "#!/bin/bash\nexit 0\n")
    t = registry_text()
    (R / "main_models.yaml").write_text(old_edit(t) if old_edit else t)
    (R / "benchmark" / "spikes").mkdir(parents=True)
    real = A.BENCH / "spikes" / "m72_13_served_smoke.py"
    if real.exists():
        shutil.copy2(real, R / "benchmark" / "spikes" / real.name)
    else:
        (R / "benchmark" / "spikes" / "m72_13_served_smoke.py").write_text("# stand-in: the sparse copy has no counter reader\n")
    for fork in ("mlx-vlm", "mlx-serve"):
        shutil.copytree(forks["A"] / fork, R / "src" / fork)
    git(["init", "-q", "-b", "main"], R)
    old_sha = commit(R, "old")
    wts = {}
    for name in ("old", "new"):
        wt = tmp / name
        git(["worktree", "add", "-q", "--detach", str(wt), old_sha], R)
        for fork in ("mlx-vlm", "mlx-serve"):
            shutil.copytree(forks["A"] / fork, wt / "src" / fork, dirs_exist_ok=True)
        wts[name] = wt
    for i, step in enumerate(steps):
        step(wts["new"])
        if git(["status", "--porcelain", "--untracked-files=all"], wts["new"]):
            commit(wts["new"], f"new step {i}")
    new_sha = git(["rev-parse", "HEAD"], wts["new"])
    tr = Tree(R=R, old=wts["old"], new=wts["new"], here=here, s34=s34, tmp=tmp, old_sha=old_sha, new_sha=new_sha, env=None,
              script=here / A.RUNNER.name)
    if instrument:
        _runner_layout(tr, instrument)
    return tr


def _runner_layout(tr: Tree, instrument: str):
    R, tmp = tr.R, tr.tmp
    (R / ".venv-bench" / "bin").mkdir(parents=True)
    mod_file = A.MODULE_FILE
    wrapper = f'#!/bin/sh\nexec {sys.executable} "$@"\n'
    if instrument == "stub":
        (R / "benchmark" / "bench").mkdir(parents=True)
        (R / "benchmark" / "bench" / mod_file.name).write_text(STUB)
    else:
        os.symlink(A.BENCH / "bench", R / "benchmark" / "bench")
        wrapper = ("#!/bin/sh\ncase \"$1\" in\n"
                   f"  *{mod_file.name}) shift\n"
                   "    export S34_FAKE_ROUTER_PORT=0 S34_FAKE_WORKER_PORT=0 S34_FACTS= "
                   f"S34_BENCH={A.BENCH} S35_MODULE={A.MODULE} PYTHONPATH={A.BENCH} PYTHONDONTWRITEBYTECODE=1\n"
                   f"    exec {sys.executable} {A.DRIVER} \"$@\" ;;\n"
                   f"  *) exec {sys.executable} \"$@\" ;;\nesac\n")
    _exe(R / ".venv-bench" / "bin" / "python", wrapper)
    (R / ".env").write_text("HF_TOKEN=x\n")
    cfg = tmp / ".config" / "mlx_local_stack"
    cfg.mkdir(parents=True)
    (cfg / "config.sh").write_text(f'STACK_WORKDIR="{tmp / "work"}"\n')
    shims = tmp / "shims"
    shims.mkdir()
    for n, t in (("uv", SHIM_UV), ("lsof", SHIM_LSOF), ("pgrep", "#!/bin/sh\nexit 1\n"), ("sleep", "#!/bin/sh\nexec /bin/sleep 0.05\n")):
        _exe(shims / n, t)
    tr.env = {"PATH": f"{shims}:/usr/bin:/bin:/opt/homebrew/bin", "HOME": str(tmp), "XDG_CONFIG_HOME": str(tmp / ".config"),
              "S35_STUB_LOG": str(tmp / "stub.log"), "S35_SHIM_LOG": str(tmp / "shim.log"), "S35_APC_LOG": str(tmp / "apc.log"),
              "S35_SMAX_LOG": str(tmp / "smax.log"), "S35_MARK": str(tmp / "router.pid"),
              "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}


def kill_marked(tr: Tree):
    m = tr.tmp / "router.pid"
    if m.exists():
        try:
            os.kill(int(m.read_text()), 9)
        except (OSError, ValueError):
            pass


def run_runner(tr: Tree, old=None, new=None, extra_env=None, timeout=300, args=None):
    a = [old or tr.old, new or tr.new] if args is None else args
    assert A.RUNNER.exists(), f"{A.RUNNER.relative_to(A.REPO)} does not exist (no run is possible, so no exit status counts)"
    return subprocess.run(["/bin/zsh", str(tr.script), *map(str, a)], cwd=tr.R, env={**tr.env, **(extra_env or {})},
                          capture_output=True, text=True, timeout=timeout)


def stub_calls(tr: Tree) -> list:
    p = tr.tmp / "stub.log"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def shim_text(tr: Tree) -> str:
    p = tr.tmp / "shim.log"
    return p.read_text() if p.exists() else ""


def router_started(tr: Tree) -> bool:
    return "mlx-serve start" in shim_text(tr)


def tree_digest(d: Path) -> dict:
    import hashlib
    return {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}


# ------------------------------------------------------------------------------------------------------- the fake box
def _canon(body) -> str:
    return S34._canon(body)


class World35(S34.World):
    """One arm's fake box on a real worktree of a `Tree`. Knobs (all default to the healthy behaviour):

    shrink_enabled      log the fork's shrink-on-retire lines (default: the arm's registry says `cache_session_shrink: true`)
    force_shrink_at     post numbers (1-based, warm-up = 1) that log shrink lines even when shrink is off
    shrink_layers / shrink_a   lines per retire group (V: 16) / their A values (V: 15 x 260 MiB + 1024 MiB)
    overrides35         {first-role request id: {text_at|ids_at|extra_tokens|finish|append}} (applies to a repeat control too)
    cont_t1_tokens      served prompt_tokens of the continuation's turn 1 (default 10000: 99 % is exactly 9900)
    cached_by_sid       {session id: f(prev prompt_tokens) -> cached_tokens} for a turn-2 request
    cap_scale           {("A"|"B", turn): factor} on the served prompt_tokens of a capacity turn (A = first big session seen)
    cap_cached          {"A"|"B": f(prev prompt_tokens) -> cached_tokens}
    cap_lose            {"A"|"B"}: that session's turn 2 finds nothing cached
    reload_after        post numbers after which a new worker pid appears (a crash / reload)
    peak_fn             f(post number) -> GB | MISSING | None | str (the served `timings.peak_memory`)
    log_fault           {post number: "delete" | "truncate"}: the worker log is deleted / emptied just before that post's response
    truncate_at         post numbers whose non-streamed body ends before its declared Content-Length (http.client.IncompleteRead)
    split35             {(first-role id, "first" | "repeat"): (reasoning, content)}: the served text split as given
    no_completion_at    post numbers that log no `Request completed` line
    start_line35        also log a synthetic start line carrying `session=` (the real worker logs none)

    Log shapes are the real ones (S34 record / fork): `Request completed: endpoint=... backend=cached_session session=...
    cached_tokens=... prompt_tokens=...`; V's retire group = 15 `TurboQuantKVCache` (260 -> 0.51 MiB) + 1 `PreallocKVCache` line.
    """

    def __init__(self, root: Path, name: str, worktree: Path, **kw):
        self.logdir = root / f"{name}-logs"
        self.logdir.mkdir(parents=True, exist_ok=True)
        text = (worktree / "main_models.yaml").read_text()
        self.shrink_enabled = shrink_of(text) == "on"
        self.force_shrink_at: set[int] = set()
        self.overrides35: dict[str, dict] = {}
        self.cont_t1_tokens = 10000
        self.cached_by_sid: dict[str, object] = {}
        self.cap_scale: dict = {}
        self.cap_cached: dict = {}
        self.cap_lose: set[str] = set()
        self.reload_after: set[int] = set()
        self.log_fault: dict[int, str] = {}
        self.truncate_at: set[int] = set()
        self.split35: dict = {}
        self.no_completion_at: set[int] = set()
        self.start_line35 = False
        self.peak_fn = lambda i: 40.0 + 0.5 * i
        self.sess_prompt: dict[str, int] = {}
        self._cap_names: dict[str, str] = {}
        super().__init__(root, name, None, worktree=worktree, **kw)
        self.shrink_a = [260.0] * 15 + [1024.0]      # V's real shape (S34 record): 16 per-layer lines, 15 x 260 MiB + 1024 MiB
        self.worker_argv = worker_argv35(self.registry_text)
        self.set_phase("max1")

    # the worker log of a phase lives outside the arm (a fresh file per World and phase)
    def set_phase(self, phase):
        self.phase = phase
        self.log_path = self.logdir / f"worker-{phase}.log"
        if not self.log_path.exists():
            self.log_path.write_text("")
        self.write_facts()

    def set_argv(self, **kw):
        self.worker_argv = worker_argv35(self.registry_text, **kw)
        self.write_facts()

    # -- answers
    def id_of(self, body):
        return s34_id_by_body().get(_canon(body))

    def _prompt_tokens(self, rid, body, sid, turn):
        if rid:
            if "session-continuation" in rid:
                return self.cont_t1_tokens + (49 if rid.endswith("/t2") else 0)
            if "session-tool" in rid:
                return 353 if rid.endswith("/t2") else 289
            return 5
        n = faketok.tokens_of(body)
        name = self._cap_names.get(sid)
        # capacity turns are served as multiples of 100 (<= 50 tokens from the count: far inside every tolerance), so that
        # 'exactly 99 %' of a prompt is an integer
        return max(100, int(round(n * self.cap_scale.get((name, turn), 1.0) / 100.0)) * 100)

    def respond35(self, body, sid):
        r = super().respond(body)
        rid = self.id_of(body)
        ov = self.overrides35.get(rid or "")
        if ov:
            ids, text = r["ids"], r["text"]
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
        has_asst = any(m.get("role") == "assistant" for m in body.get("messages", []))
        turn = 2 if has_asst else 1
        if rid is None and not has_asst and faketok.tokens_of(body) > 100_000 and sid not in self._cap_names \
                and len(self._cap_names) < 2:
            self._cap_names[sid] = "AB"[len(self._cap_names)]
        name = self._cap_names.get(sid)
        p = self._prompt_tokens(rid, body, sid, turn)
        prev = self.sess_prompt.get(sid)
        cached = 0
        if has_asst and prev is not None and name not in self.cap_lose:
            f = (self.cap_cached.get(name) if name else None) or self.cached_by_sid.get(sid)
            cached = f(prev) if f else prev - 1
        self.sess_prompt[sid] = p
        r["prompt"], r["cached"] = p, cached
        r["split"] = self.split35.get((rid, "repeat" if "-repeat" in sid else "first"))
        return r

    def timings35(self, idx):
        t = self.timings()
        pk = self.peak_fn(idx)
        if pk is not MISSING:
            t["peak_memory"] = pk
        return t

    def completion35(self, r, idx):
        c = self.completion(r)
        c["usage"]["prompt_tokens"] = r["prompt"]
        c["usage"]["total_tokens"] = r["prompt"] + r["ctoks"]
        c["timings"] = self.timings35(idx)
        if r.get("split"):
            c["choices"][0]["message"]["reasoning_content"], c["choices"][0]["message"]["content"] = r["split"]
        return c

    def log_retire(self, sid, nth):
        for la in self.shrink_a:
            cls, b = ("PreallocKVCache", 12.0) if la >= 1024.0 else ("TurboQuantKVCache", 0.51)
            self.log(f"2026-12-09 12:00:00,000 - mlx_vlm.generate - INFO - Session cache shrink-on-retire: "
                     f"{cls} offset={8 * nth} reduced owned buffers by {la - b:.2f} MiB ({la:.2f} -> {b:.2f} MiB)")

    def completed_line(self, sid, r, stream=False):
        """The fork's real completion line (b2_frozen_support.completed_line / the S34 record)."""
        return (f"2026-12-09 12:00:01,000 - mlx_vlm.server - INFO - Request completed: endpoint=/chat/completions "
                f"model=caslca/{MODEL} stream={stream} backend=cached_session session={sid} cached_tokens={r['cached']} "
                f"prompt_tokens={r['prompt']} generated_tokens={r['ctoks']} elapsed=1.000s prefill=300.0 tok/s decode=45.0 tok/s "
                f"finish_reason={r['finish']} in_flight=0")

    def reload_worker(self):
        """A new worker pid appears (a crash / reload mid-run)."""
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
                    world.posts.append({"body": body, "headers": {k.lower(): v for k, v in self.headers.items()}, "t": time.monotonic()})
                    idx = len(world.posts)
                if world.start_line35:
                    world.log(f"INFO request session={sid} stream={bool(body.get('stream'))}")
                if world.drop_at == idx:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                if world.http_error_at == idx:
                    return self._json(500, {"error": "boom"})
                r = world.respond35(body, sid)
                with world._lock:
                    nth = world._retires[sid] = world._retires.get(sid, 0) + 1
                if world.shrink_enabled or idx in world.force_shrink_at:
                    world.log_retire(sid, nth)
                if idx not in world.no_completion_at:
                    world.log(world.completed_line(sid, r, bool(body.get("stream"))))
                fault = world.log_fault.get(idx)
                if fault == "delete":
                    os.unlink(world.log_path)
                elif fault == "truncate":
                    open(world.log_path, "w").close()
                if idx in world.truncate_at and not body.get("stream"):
                    return self._cut(world.completion35(r, idx))
                if body.get("stream"):
                    self._sse(r, idx)
                elif idx in world.empty_at:
                    self._json(200, {"id": "chatcmpl-fake", "object": "chat.completion", "model": MODEL,
                                     "choices": [{"index": 0, "message": {}, "finish_reason": "stop"}]})
                else:
                    self._json(200, world.completion35(r, idx))
                if idx in world.reload_after:
                    world.reload_worker()
                if world.on_post:
                    world.on_post(idx)

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _cut(self, obj):
                """Declare the whole body, send half, close: the client's read() raises http.client.IncompleteRead."""
                data = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data[:len(data) // 2])
                self.wfile.flush()
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)

            def _sse(self, r, idx):
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                chunks = []
                if r["tool_call"]:
                    chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": 0, "id": "call_fake_1", "type": "function",
                         "function": {"name": world.tool_name, "arguments": json.dumps({"city": world.tool_city})}}]},
                        "finish_reason": None}]})
                elif r.get("split"):
                    ids = r["ids"]
                    for k, (key, p) in enumerate((("reasoning_content", r["split"][0]), ("content", r["split"][1]))):
                        ch = {"index": 0, "delta": {key: p}, "finish_reason": None}
                        if not world.no_token_ids:
                            ch["token_ids"] = ids[:5] if k == 0 else ids[5:]
                        chunks.append({"choices": [ch]})
                else:
                    text, ids = r["text"], r["ids"]
                    third = max(1, len(text) // 3)
                    for k, p in enumerate((text[:third], text[third:2 * third], text[2 * third:])):
                        ch = {"index": 0, "delta": {"content": p}, "finish_reason": None}
                        if not world.no_token_ids:
                            ch["token_ids"] = ids[3 * k: 3 * k + 3] if k < 2 else ids[6:]
                        chunks.append({"choices": [ch]})
                chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": r["finish"]}],
                               "usage": {"prompt_tokens": r["prompt"], "completion_tokens": r["ctoks"],
                                         "total_tokens": r["prompt"] + r["ctoks"],
                                         "prompt_tokens_details": {"cached_tokens": r["cached"]}},
                               "timings": world.timings35(idx)})
                for c in chunks:
                    self.wfile.write(b"data: " + json.dumps(c).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv


# ------------------------------------------------------------------------------------------------------- helpers
def peaks_sequence(values):
    """peak_fn serving `values[i-1]` at post number i (the last value afterwards)."""
    return lambda i: values[min(i, len(values)) - 1]


def lines_in(world: World35, needle: str = "shrink-on-retire") -> int:
    n = 0
    for p in world.logdir.glob("worker-*.log"):
        n += p.read_text().count(needle)
    return n


def user_text_of(body) -> str:
    us = [m for m in body["messages"] if m.get("role") == "user"]
    c = us[0]["content"]
    return c if isinstance(c, str) else json.dumps(c)


def body_count(body) -> int:
    return faketok.tokens_of(body)
