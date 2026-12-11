"""Shared fakes for the M86 W4 served instrument tests (no model, no GPU, no real router).

`build_world` makes real temporary git repositories: two sibling forks (`mlx-vlm`, `mlx-serve`) and a stack repository whose
HEAD pins older fork commits and carries a minimal `main_models.yaml`. `FakeLive` simulates the router + worker with the W4
routing rules: below T, X and V_T take X's routes (V_T adds `gate:exact`), at or above T V and V_T take `mma` (V_T adds
`gate:v1`); the served response depends only on which kernel family produced it, so X == V_T below T and V == V_T above.
"""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path

from bench import m86_w4_served as W

MODEL = W.MODEL
HF = f"caslca/{MODEL}"

REGISTRY_YAML = f"""# test registry
mlx_port: 8091
manager_port: 8000
models:
  - name: Other-Model
    type: text
    hf_path: example/other
    generation_defaults:
      temperature: 0.7
  - name: {MODEL}
    type: vision
    hf_path: {HF}  # comment kept
    max_kv_cache_size: 262144
    kv_bits: 4
    tq4_attention: m72_v1
    # a comment line inside the entry
    quantized_kv_start: 0
    generation_defaults:
      temperature: 0.5
      top_p: 0.95
      top_k: 20
      min_p: 0.0
      presence_penalty: 0.0
      max_tokens: 102400
      enable_thinking: true
    draft_kind: mtp
    draft_model: {HF}-mtp-drafter
"""


def sh(args, cwd, **kw):
    r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, **kw)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    sh(["git", "init", "-q", "-b", "main"], path)
    sh(["git", "config", "user.email", "test@example.invalid"], path)
    sh(["git", "config", "user.name", "test"], path)
    sh(["git", "config", "commit.gpgsign", "false"], path)
    sh(["git", "config", "core.hooksPath", "/dev/null"], path)


def commit_all(path: Path, msg: str) -> str:
    sh(["git", "add", "-A"], path)
    sh(["git", "commit", "-q", "-m", msg], path)
    return sh(["git", "rev-parse", "HEAD"], path)


def build_world(root: Path) -> dict:
    """{'repo', 'forks': {'mlx-vlm': (old, new), ...}} — the stack repo at root/stack."""
    forks = {}
    for name, pkg in (("mlx-vlm", "mlx_vlm"), ("mlx-serve", "mlx_serve")):
        f = root / name
        init_repo(f)
        (f / pkg).mkdir()
        (f / pkg / "__init__.py").write_text(f"# {name} old\n")
        old = commit_all(f, "old")
        # a corpus large enough for the 128K fixture with a one-character-per-token tokenizer
        body = "".join(f"def fn_{i}(x):\n    return x * {i} + {i % 7}\n\n" for i in range(9000))
        (f / pkg / "big.py").write_text(body)
        (f / pkg / "dup.py").write_text(body)          # deduplicated by content
        new = commit_all(f, "new")
        forks[name] = (old, new)
    repo = root / "stack"
    init_repo(repo)
    (repo / "main_models.yaml").write_text(REGISTRY_YAML)
    (repo / "scripts").mkdir()
    for s in ("clean_agent_env.sh", "stack_stop.sh"):
        (repo / "scripts" / s).write_text("#!/bin/sh\nexit 0\n")
        (repo / "scripts" / s).chmod(0o755)
    (repo / "benchmark").mkdir()
    (repo / "benchmark" / "tool.py").write_text("print('stack benchmark file')\n")
    (repo / ".gitignore").write_text("logs/\n.env\n")
    sh(["git", "add", "-A"], repo)
    for sub, name in W.SUBMODULES:
        sh(["git", "update-index", "--add", "--cacheinfo", f"160000,{forks[name][0]},{sub}"], repo)
    sh(["git", "commit", "-q", "-m", "base"], repo)
    return {"root": root, "repo": repo, "forks": forks, "base": sh(["git", "rev-parse", "HEAD"], repo)}


class FakeTokenizer:
    """One character = one token; the chat template adds 10 tokens per message plus 3 for the generation prompt."""
    name_or_path = "fake"
    init_kwargs: dict = {}

    def encode(self, text):
        return [ord(c) for c in text]

    def decode(self, ids):
        return "".join(chr(i) for i in ids)

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True, enable_thinking=True):
        assert enable_thinking is True
        n = sum(len(m.get("content") or "") + 10 for m in messages) + 3
        return list(range(n))


def fake_tokenizer(name):
    return FakeTokenizer()


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


class FakeLive:
    """The router + worker of one arm, scripted by the W4 routing rules. Knobs (attributes) inject each fault."""

    def __init__(self, arm: str, fixtures: dict, wt: Path):
        self.arm, self.wt = arm, wt
        self.frozen = {(f["id"], t["turn"]): (f, t) for f in fixtures["fixtures"] for t in f["turns"]}
        self.counts: dict = {}
        self.pid = None
        self.next_pid = 5000
        self.calls: list = []
        self.stopped = 0
        self.launched = 0
        self.requests = 0
        # fault knobs
        self.busy: list = []
        self.m50_error = None
        self.router_env = {"MLX_VLM_CACHE_SESSION_MAX": "1", "HOME": "/nonexistent"}
        self.descends_ok = True
        self.reuse_pid_on_reload = False
        self.pid_change_at = None         # request index whose post-request status pid changes
        self.regress_at = None            # request index after which a counter drops
        self.malformed_at = None          # request index answered with completion_tokens 0
        self.transport_at = None          # request index raising Transport
        self.cached_cold = None           # request index reporting cached_tokens > 0 on a cold request
        self.no_verify_at = None          # request index with no verify route
        self.no_short = False             # the short fixture misses per_query:short
        self.a4_cached = None             # override turn-2 cached tokens
        self.prompt_override: dict = {}   # (fixture, turn) -> served prompt tokens
        self.stop_frees = True
        self.unstable: set = set()        # {(fixture, turn)} answered differently in process 2
        self.flip: set = set()            # {(fixture, turn)} answered with another digest on this arm
        self.health_mode = W.ARM_MODE[arm]
        self.evb = W.ARM_T[arm]
        self.evb_flag = None if W.ARM_T[arm] is None else str(W.ARM_T[arm])   # worker argv --tq4-exact-verify-below
        self.stop_rc = 0                  # stack_stop.sh exit code (judged by facts, not by this)
        self.pids_alive_after_stop: list = []
        self.listening = True             # a listener appears on :8000
        self.process = 0
        self.order: list = []             # lifecycle / HTTP call order
        self.launch_stops = 0

    # ---- lifecycle
    def ports_busy(self):
        return list(self.busy)

    def launch(self):
        self.launched += 1
        self.order.append("launch")
        return {"argv": ["clean_agent_env.sh", "zsh", "-c", "..."], "pid": 4000, "log": "$WT/logs/main_model.log"}

    def router_listening(self, timeout):
        self.order.append("listening")
        return self.listening

    def router_ready(self, timeout):
        self.order.append("http:/health")
        return True

    def m50(self, entry=None):
        self.order.append("m50")
        if self.m50_error:
            raise W.Abort(self.m50_error)
        return {"pid": 4242, "config": str(self.wt / "main_models.yaml"), "config_sha256": W.sha256_file(self.wt / "main_models.yaml"),
                "port": 8000, "cmdline": "python mlx-serve start"}

    def router_owner(self):
        return {"pid": 4242, "cwd": str(self.wt), "env": dict(self.router_env)}

    def descends(self, pid):
        self.order.append("descends")
        return self.descends_ok

    def stop(self):
        self.stopped += 1
        self.order.append("stack_stop")
        return {"rc": self.stop_rc, "stdout": "stack_stop: :8000 free", "router_port_free": self.stop_frees,
                "launch_pids_alive": list(self.pids_alive_after_stop)}

    def stop_launch(self):
        self.stopped += 1
        self.launch_stops += 1
        self.order.append("stop_launch")
        return {"how": "launch-only", "launch_pids_alive": list(self.pids_alive_after_stop), "router_port_free": self.stop_frees}

    def power(self):
        return {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 90, "on_ac": True}

    # ---- HTTP
    def post(self, path, body, timeout):
        self.calls.append(path)
        self.order.append(f"http:{path}")
        if path == "/v1/models/load":
            self.process += 1
            if not (self.reuse_pid_on_reload and self.pid is not None):
                self.pid = self.next_pid
                self.next_pid += 1
            self.counts = {}
            return {"model": body["model"], "status": "ready"}
        if path == "/v1/models/unload":
            return {"status": "unloaded"}
        raise AssertionError(path)

    def worker_facts(self):
        argv = ["python", "-m", "mlx_vlm.server", "--model", HF, "--draft-kind", "mtp", "--tq4-attention", W.ARM_MODE[self.arm]]
        if self.evb_flag is not None:
            argv += ["--tq4-exact-verify-below", self.evb_flag]
        return {"pid": self.pid, "argv": argv, "cwd": str(self.wt), "env": {"MLX_VLM_CACHE_SESSION_MAX": "1"}}

    def worker_health(self):
        self.order.append("http:worker/health")
        blk ={"mode": self.health_mode, "route_counts": dict(self.counts)}
        if self.evb is not None:
            blk["exact_verify_below"] = self.evb
        return {"status": "healthy", "tq4_attention": blk}

    def router_status(self):
        self.order.append("http:/v1/status")
        pid =self.pid + 1000 if self._shifted else self.pid
        return {"subprocess": {"pid": pid, "state": "ready"}}

    _shifted = False

    def worker_port_free(self, timeout):
        return True

    def _routes(self, fx, turn):
        place = fx["placement"]
        below = place in ("short", "below")
        d = {"native:verify": 4, "mma_prefill": 2}
        if self.arm == "v" or (self.arm == "vt" and not below):
            d["mma"] = 30
            if self.arm == "vt":
                d["gate:v1"] = 30
        else:
            d["d2_verify"] = 30
            if place == "short" and not self.no_short:
                d["per_query:short"] = 5
            if self.arm == "vt":
                d["gate:exact"] = 35 if place == "short" and not self.no_short else 30
        return d

    def chat(self, rid, headers, body, timeout):
        i = self.requests
        self.requests += 1
        fid, t = rid.split("/")[0], int(rid.split("/")[1][1:])
        fx, turn = self.frozen[(fid, t)]
        assert body == turn["body"]
        self.calls.append(("chat", rid, headers.get(W.SESSION_HEADER)))
        if self.transport_at == i:
            raise W.Transport(f"{rid}: ConnectionResetError")
        d = self._routes(fx, turn)
        if self.no_verify_at == i:
            d = {"mma_prefill": 2}
        for k, v in d.items():
            self.counts[k] = self.counts.get(k, 0) + v
        if self.regress_at == i:
            self.counts["native:verify"] = 0
        below = fx["placement"] in ("short", "below")
        family = "X" if (self.arm == "x" or (self.arm == "vt" and below)) else "V"
        tag = f"{fid}/{t}/{family}"
        if (fid, t) in self.unstable and self.process == 2:
            tag += "/drift"
        if (fid, t) in self.flip:
            tag += f"/flip-{self.arm}"
        reasoning, content = f"reason {tag}", f"answer {tag}"
        P = self.prompt_override.get((fid, t), turn["prompt_tokens_frozen"])
        cached = 0
        if t == 2:
            P1 = self.frozen[(fid, 1)][1]["prompt_tokens_frozen"]
            cached = self.a4_cached if self.a4_cached is not None else P1 - 3
        if self.cached_cold == i:
            cached = 128
        ct = 0 if self.malformed_at == i else 400
        if self.pid_change_at == i:
            self._shifted = True
        return {"text": reasoning + W.s34.SEP + content + W.s34.SEP, "role": "assistant",
                "raw_sha256": {"reasoning": sha(reasoning), "content": sha(content), "text": sha(reasoning + content),
                               "tool_calls": sha("[]")},
                "finish_reason": "length", "completion_tokens": ct, "prompt_tokens": P, "cached_tokens": cached,
                "draft": {"draft_kind": "mtp", "draft_n": 120}, "wall_s": 1.0}


def make_world(root: Path) -> dict:
    """build_world + the three arms (W.make_arm) + the proof (W.prove) + frozen fixtures (W.cmd_freeze, fake tokenizer)."""
    import argparse
    world = build_world(root)
    repo, base = world["repo"], world["base"]
    shas = {sub: world["forks"][name][1] for sub, name in W.SUBMODULES}
    world["shas"] = shas
    world["arms_dir"] = root / "workdir" / "arms"
    world["arms"] = {}
    for arm in W.ARMS:
        wt = world["arms_dir"] / arm
        W.make_arm(repo, base, wt, arm, shas, sync=False)
        world["arms"][arm] = wt
    proof = W.prove(world["arms_dir"], base, shas)
    world["proof"] = dump(root / "proof.json", proof)
    fx = root / "fixtures.json"
    a = argparse.Namespace(out=str(fx), repo=str(repo), base="HEAD", vlm_sha=shas["src/mlx-vlm"], tokenizer_factory=None)
    assert W.cmd_freeze(a, tokenizer=FakeTokenizer()) == 0
    world["fixtures"] = fx
    world["fixtures_doc"] = json.loads(fx.read_text())
    return world


def run_args(world: dict, arm: str, out: Path) -> "object":
    import argparse
    return argparse.Namespace(arm=arm, arm_worktree=str(world["arms"][arm]), fixtures=str(world["fixtures"]),
                              proof=str(world["proof"]), out=str(out), timeout=60.0, ready_timeout=5.0)


def deep(doc):
    return copy.deepcopy(doc)


def dump(path: Path, doc) -> Path:
    path.write_text(json.dumps(doc))
    return path
