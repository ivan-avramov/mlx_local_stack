"""Shared fakes for the R1 served-identity instrument tests (no model, no GPU, no router).

Round 2 (adapted to the candidate; the behaviours asserted are unchanged). Interfaces the specification leaves free, and
what the candidate chose, which these tests now follow:
 - arms: `today` and `r1`; `make-arms/prove-arms` take `--today-vlm-sha --today-serve-sha --r1-vlm-sha --r1-serve-sha`
   (no --vlm-sha/--serve-sha); `freeze` has no `--seed` (selection seed is a module constant) and takes
   `--tokenizer-factory` (module:callable(name)) and `--loader-factory` (module:callable(what)) and `--sensitivity-model`.
 - frozen file: {"models": [{"model","kind","vision","cap","fixtures": [{"id","kind","bench","body","body_sha256",
   "prompt_tokens_frozen","max_tokens","repeat",...}]}], "selection": {...}}; ids math500-1.., humanevalplus-N, mbppplus-N,
   cjudge-N (the prose corpus), tool, visionqa, full-math500, full-humanevalplus, long, sensitivity.
 - run is `R.cmd_run(Namespace, live_factory=lambda pre: live)` (main() has no live seam); the fake Live follows `W.Live`
   plus `R.parse_completion` responses; the task model is a separate `TaskLive` (listening/owner/ready/listener_pid/stop).
 - compare: `--today REC... --r1 REC...`; verdict doc {"models": {name: {"verdict", "differing": [...]}}, "overall"};
   exit 0 / 3 DIFFERENT / 4 INCONCLUSIVE / 5 INVALID / 6 INCOMPLETE / 2 refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
from pathlib import Path

import pytest

from bench import r1_identity as R

KINDS_PLAIN = ("math500", "humanevalplus", "mbppplus", "cjudge")
ARMS = ("today", "r1")
SUBMODULES = (("src/mlx-vlm", "mlx-vlm"), ("src/mlx-serve", "mlx-serve"))

TEXT_A, VISION_B, SMALL_C = "Model-Alpha-Text-8B-4bit", R.V_MODEL, "Model-Gamma-Small-2B-4bit"   # V = the control
TASK = "mlx-community/Task-Model-Delta-1.5B-4bit"
EMBED = "sentence-transformers/all-MiniLM-L6-v2"
CAPS = {TEXT_A: 262144, VISION_B: 262144, SMALL_C: 32768}
ROUTER_MODELS = (TEXT_A, VISION_B, SMALL_C)
ALL_MODELS = ROUTER_MODELS + (TASK,)
SENS = VISION_B
SAMPLING = ("      temperature: 0.5\n      top_p: 0.95\n      top_k: 20\n      min_p: 0.0\n"
            "      presence_penalty: 0.0\n      max_tokens: 102400\n      thinking_budget: 81920\n      enable_thinking: true\n")


RUNSERVER = f"""#!/bin/bash
set -euo pipefail
TASK_MODEL_HOST="127.0.0.1"
export TASK_MODEL_PORT="8092"
export EMBEDDING_MODEL="{EMBED}"
export TASK_MODEL_LOG_FILE="logs/task_model.log"
export TASK_MODEL_LOG_FILE0="logs/task_model_0.log"
export TASK_MODEL_LOG_LEVEL="INFO"
uv run python -u -m mlx_vlm.server \\
  --model $TASK_MODEL \\
  --embedding-model $EMBEDDING_MODEL \\
  --host $TASK_MODEL_HOST \\
  --port $TASK_MODEL_PORT \\
  --log-level $TASK_MODEL_LOG_LEVEL \\
  --log-file $TASK_MODEL_LOG_FILE \\
  --quantized-kv-start 0 &>$TASK_MODEL_LOG_FILE0 &
"""
TASK_ARGV = ["python", "-u", "-m", "mlx_vlm.server", "--model", TASK, "--embedding-model", EMBED, "--host", "127.0.0.1",
             "--port", "8092", "--log-level", "INFO", "--log-file", "logs/task_model.log", "--quantized-kv-start", "0"]
ADDED = ("<think>", "</think>", "<tool_call>", "</tool_call>", "<|im_start|>", "<|im_end|>", "<|image_pad|>")
QUOTED_EXTRA = 49


def fake_recertify(arm, wt, hf_path, body):
    """The recertify seam (candidate's call shape: arm, worktree, hf_path, body -> counts or None)."""
    if arm == "today":
        return None
    base = len(json.dumps(body["messages"])) // 4 + 1
    return {"today_ids": base, "new_ids": base + QUOTED_EXTRA, "module": "mlx_vlm.fake", "signature": "(fake)"}


def registry_yaml() -> str:
    out = (f"mlx_port: 8091\nmanager_port: 8000\ntask_model:\n  name: {TASK}\n  hf_path: {TASK}\n  generation_defaults:\n"
           f"    max_tokens: 512\n  presentation:\n    role: task\n    context: 30000\nmodels:\n")
    for name, caps in ((TEXT_A, "[tools, thinking]"), (VISION_B, "[tools, vision, thinking]"), (SMALL_C, "[tools, thinking]")):
        out += (f"  - name: {name}\n    type: text\n    hf_path: example/{name}\n    max_kv_cache_size: {CAPS[name]}\n"
                f"    generation_defaults:\n{SAMPLING}    presentation:\n      capabilities: {caps}\n")
    return out


def canon(body) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def sha(b) -> str:
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def sh(args, cwd):
    r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    sh(["git", "init", "-q", "-b", "main"], path)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false"),
                 ("core.hooksPath", "/dev/null")):
        sh(["git", "config", k, v], path)


def commit_all(path: Path, msg: str) -> str:
    sh(["git", "add", "-A"], path)
    sh(["git", "commit", "-q", "-m", msg], path)
    return sh(["git", "rev-parse", "HEAD"], path)


def build_world(root: Path, literal_source: bool = False) -> dict:
    forks = {}
    for name, pkg in (("mlx-vlm", "mlx_vlm"), ("mlx-serve", "mlx_serve")):
        f = root / name
        init_repo(f)
        (f / pkg).mkdir()
        (f / pkg / "__init__.py").write_text(f"# {name} old\n")
        (f / pkg / "big.py").write_text("".join(f"def fn_{i}(x):\n    return x * {i} + {i % 7}\n\n" for i in range(9000)))
        if literal_source and name == "mlx-vlm":      # a source file quoting the special tokens (the contact smoke's case)
            (f / pkg / "quote.py").write_text("".join(f"# splits on {ADDED[0]} ... {ADDED[1]} and {ADDED[2]} (case {i})\n"
                                                      for i in range(200)))
        old = commit_all(f, "old")
        (f / pkg / "__init__.py").write_text(f"# {name} candidate\n")
        forks[name] = (old, commit_all(f, "new"))
    repo = root / "stack"
    init_repo(repo)
    (repo / "main_models.yaml").write_text(registry_yaml())
    (repo / "runserver.sh").write_text(RUNSERVER)
    (repo / "openwebui-init").mkdir()
    (repo / "openwebui-init" / "model_settings.json").write_text(json.dumps({"task_model_id": TASK}))
    (repo / "scripts").mkdir()
    for s in ("clean_agent_env.sh", "stack_stop.sh"):
        (repo / "scripts" / s).write_text("#!/bin/sh\nexit 0\n")
        (repo / "scripts" / s).chmod(0o755)
    (repo / "benchmark").mkdir()
    (repo / "benchmark" / "tool.py").write_text("print('x')\n")
    (repo / ".gitignore").write_text("logs/\n.env\n")
    sh(["git", "add", "-A"], repo)
    for sub, name in SUBMODULES:
        sh(["git", "update-index", "--add", "--cacheinfo", f"160000,{forks[name][0]},{sub}"], repo)
    sh(["git", "commit", "-q", "-m", "base"], repo)
    return {"root": root, "repo": repo, "forks": forks, "base": sh(["git", "rev-parse", "HEAD"], repo),
            "shas": {sub: forks[name][1] for sub, name in SUBMODULES}, "old": {sub: forks[name][0] for sub, name in SUBMODULES}}


def arm_flags(world: dict) -> list:
    f = world["forks"]
    return ["--repo", str(world["repo"]), "--base", "HEAD",
            "--today-vlm-sha", f["mlx-vlm"][0], "--today-serve-sha", f["mlx-serve"][0],
            "--r1-vlm-sha", f["mlx-vlm"][1], "--r1-serve-sha", f["mlx-serve"][1]]


# ------------------------------------------------------------------------------------------------ test seams
class FakeTokenizer:
    """One character = one token; the template adds 10 per message, 3 for the generation prompt, 50 for a tool schema."""
    name_or_path = "fake"
    init_kwargs: dict = {}

    def encode(self, text):
        return [ord(c) for c in text]

    def decode(self, ids):
        return "".join(chr(i) for i in ids)

    def get_added_vocab(self):
        return {s: 100000 + i for i, s in enumerate(ADDED)}

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True, enable_thinking=False, tools=None):
        n = sum(len(m["content"]) if isinstance(m.get("content"), str) else 0 for m in messages) + 10 * len(messages) + 3
        return list(range(n + (50 if tools else 0)))


def tokenizer_factory(name=None):
    return FakeTokenizer()


_IMG = Path(os.environ.get("TMPDIR", "/tmp")) / "r1id_frozen_fake_img.png"


def loader_factory(what):
    """The candidate's loader protocol: bench name -> items; "visionqa-meta" -> ids; ("visionqa", ids) -> items."""
    if what == "visionqa-meta":
        return [{"id": f"vqa-{i:02d}"} for i in range(7)]
    if isinstance(what, tuple):
        _IMG.write_bytes(b"\x89PNG fake image bytes")
        return [{"id": i, "prompt": f"What is in image {i}?", "answer": "A", "options": None,
                 "meta": {"source": "s", "source_kind": "chartqa", "source_id": i, "answer_numeric": None,
                          "image_path": str(_IMG), "image_format": "PNG"}} for i in what[1]]
    n = {"math500": 12, "humanevalplus": 9, "mbppplus": 8, "cjudge": 6}[what]
    items = [{"id": f"{what}/{i}", "prompt": f"{what} problem number {i}: compute {i} + {i}.", "answer": str(2 * i)} for i in range(n)]
    return list(reversed(items))


SEAMS = ["--tokenizer-factory", "bench.tests.r1_identity_frozen.support:tokenizer_factory",
         "--loader-factory", "bench.tests.r1_identity_frozen.support:loader_factory", "--sensitivity-model", SENS]


def make_arms(world, out_dir: Path) -> int:
    # C481: restored on exit -- left set, it pointed every later module of the process at this fake world
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(world["root"] / "workdir"))
        return R.main(["make-arms", *arm_flags(world), "--out-dir", str(out_dir), "--no-sync"])


def prove_arms(world, arms_dir, out) -> int:
    return R.main(["prove-arms", *arm_flags(world), "--arms-dir", str(arms_dir), "--out", str(out)])


def freeze(world, out: Path, *extra, relabel=False) -> int:
    """v0.4.1: freeze needs the arms (the quoted counts); test factories make the file non-certifying, `relabel=True`
    relabels it as a production freeze would (as the candidate's own tests do) so carry-over can be exercised on fakes."""
    arms = world.get("arms_dir") or (world["root"] / "workdir" / "arms")
    rc = R.main(["freeze", "--repo", str(world["repo"]), "--base", "HEAD", "--out", str(out), "--arms-dir", str(arms),
                 "--recertify-factory", "bench.tests.r1_identity_frozen.support:fake_recertify", *SEAMS, *extra])
    if rc == 0 and relabel:
        d = json.loads(Path(out).read_text())
        d["factories"] = {"tokenizer": None, "loader": None, "recertify": None}
        d["non_certifying"] = False
        d["non_certifying_reasons"] = []
        d["instrument"] = dict(d.get("instrument") or {}, dirty=False, dirty_files=0,
                               commit=(d.get("instrument") or {}).get("commit") or "0" * 40)   # the copy is uncommitted
        Path(out).write_text(json.dumps(d))
    return rc


def load(p):
    return json.loads(Path(p).read_text())


def fixtures_of(doc, model):
    return next(m for m in doc["models"] if m["model"] == model)["fixtures"]


def fx(doc, model, fid):
    return next(f for f in fixtures_of(doc, model) if f["id"] == fid)


# ------------------------------------------------------------------------------------------------------- fakes
class Knobs:
    """Fault knobs shared by the fake servers of ONE arm run (set by the test before `run`)."""

    def __init__(self, **kw):
        self.flip: set = set()            # {(model, fixture)} answered differently on this arm
        self.flip_offset = 7              # the answer's reasoning differs from the other arm's at this offset
        self.unstable: set = set()        # {(model, fixture)} answered differently in process 2
        self.prompt_shift: dict = {}      # {(model, fixture): +n prompt tokens}
        self.ignore_seed = False
        self.cached_at = None             # request index reporting cached_tokens 64
        self.malformed_at = None
        self.transport_at = None
        self.pid_change_at = None
        self.busy: list = []
        self.tool_prose = False           # the tool fixture answers in prose (no tool call)
        self.code_outside: set = set()    # {"arm", "process"}: served-code evidence resolves outside the arm worktree
        self.sent_mismatch = False
        self.extra_argv: list = []        # extra worker argv on this arm
        self.tool_args = '{"city": "Paris"}'
        self.health_mode = "m72_v1"      # the worker /health tq4_attention.mode
        self.quoted_delta = 0             # quoted prompt tokens off the recertify expectation
        self.__dict__.update(kw)


class Answers:
    def __init__(self, arm, k: Knobs):
        self.arm, self.k, self.requests, self.process = arm, k, 0, 0

    def answer(self, model, fid, body):
        k, i = self.k, self.requests
        self.requests += 1
        if k.transport_at == i:
            raise R.Transport(f"{fid}: ConnectionResetError")
        core = {a: b for a, b in body.items() if a != "seed"}
        tag = sha(json.dumps(core, sort_keys=True))[:12] + ("" if k.ignore_seed else f" seed {body['seed']}")
        reasoning, content = f"reasoning {tag}" + " tail" * 5, f"answer {tag}"
        if (model, fid) in k.flip:
            reasoning = reasoning[:k.flip_offset] + "#" + reasoning[k.flip_offset + 1:]
        if (model, fid) in k.unstable and self.process == 2:
            content += " drift"
        calls, finish = [], "length"
        if fid == "tool":
            calls = [{"id": f"srv-{i}", "type": "function", "function": {"name": "get_weather", "arguments": k.tool_args}}]
            content, finish = "", "tool_calls"
            if k.tool_prose:
                calls, content, finish = [], "It is sunny in Paris.", "stop"
        P = (len(json.dumps(body["messages"])) // 4 + 1 + k.prompt_shift.get((model, fid), 0)
             + ((QUOTED_EXTRA if self.arm != "today" else 0) + k.quoted_delta if fid == "quoted" else 0))
        usage = {"prompt_tokens": P, "completion_tokens": 0 if k.malformed_at == i else 300,
                 "prompt_tokens_details": {"cached_tokens": 64 if k.cached_at == i else 0}}
        doc = {"choices": [{"message": {"role": "assistant", "reasoning": reasoning, "content": content, "tool_calls": calls},
                            "finish_reason": finish}], "usage": usage, "timings": {"draft_kind": "none"}}
        return R.parse_completion(doc, fid, 1.0)


class CodeFake:
    @staticmethod
    def code(wt):
        return {"prefix": str(Path(wt) / ".venv"),
                "origins": {"mlx_vlm": str(Path(wt) / "src" / "mlx-vlm" / "mlx_vlm" / "__init__.py"),
                            "mlx_serve": str(Path(wt) / "src" / "mlx-serve" / "src" / "mlx_serve" / "__init__.py")}}


class FakeLive:
    """Router + worker of one arm (the `W.Live` surface the candidate drives)."""

    def __init__(self, arm, pre, knobs: Knobs):
        self.arm, self.wt, self.k = arm, pre["wt"], knobs
        self.models = {m["model"]: m for m in pre["fixtures"]["models"]}
        self.ans = Answers(arm, knobs)
        self.model, self.pid, self.next_pid = None, None, 5000
        self.launched = 0
        self.loads: list = []
        self.sent: list = []
        self._shift = False

    def ports_busy(self):
        return list(self.k.busy)

    def launch(self):
        self.launched += 1
        return {"argv": ["clean_agent_env.sh"], "pid": 4000, "log": "$WT/logs/main_model.log"}

    def router_listening(self, timeout):
        return True

    def router_ready(self, timeout):
        return True

    def m50(self, entry=None):
        reg = self.wt / "main_models.yaml"
        return {"pid": 4242, "config_sha256": hashlib.sha256(reg.read_bytes()).hexdigest(), "port": 8000}

    def router_owner(self):
        return {"pid": 4242, "cwd": str(self.wt), "env": {"MLX_VLM_CACHE_SESSION_MAX": "1", "HOME": "/nonexistent"}}

    def descends(self, pid):
        return True

    def stop(self):
        return {"rc": 0, "router_port_free": True, "launch_pids_alive": []}

    def stop_launch(self):
        return {"how": "launch-only", "launch_pids_alive": [], "router_port_free": True}

    def power(self):
        return {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 90, "on_ac": True}

    def post(self, path, body, timeout):
        if path == "/v1/models/load":
            self.model = body["model"]
            self.ans.process = 1 if self.ans.process != 1 else 2
            self.pid, self.next_pid = self.next_pid, self.next_pid + 1
            self.loads.append(self.model)
            return {"status": "ready"}
        if path == "/v1/models/unload":
            return {"status": "unloaded"}
        raise AssertionError(path)

    def worker_facts(self):
        m = self.models[self.model]
        return {"pid": self.pid, "argv": ["python", "-m", "mlx_vlm.server", "--model", m["hf_path"], *self.k.extra_argv], "cwd": str(self.wt),
                "env": {"MLX_VLM_CACHE_SESSION_MAX": "1"}}

    def worker_health(self):
        # route_counts differ between the arms by construction: volatile, never configuration
        return {"status": "healthy", "loaded_model": self.model, "tq4_attention": {
            "mode": self.k.health_mode, "route_counts": {"mma": self.ans.requests + (7 if self.arm != "today" else 0)}}}

    def router_status(self):
        return {"subprocess": {"pid": self.pid + 1000 if self._shift else self.pid, "state": "ready"}}

    def worker_port_free(self, timeout):
        return True

    def arm_code(self):
        return CodeFake.code(self.wt if "arm" not in self.k.code_outside else self.wt.parent / "elsewhere")

    def process_code(self, who, facts):
        return CodeFake.code(self.wt if "process" not in self.k.code_outside else self.wt.parent / "elsewhere")

    last_sent_sha256 = None

    def chat(self, rid, headers, body, timeout):
        fid = rid[len(self.model) + 1:].rsplit("/p", 1)[0]
        frozen = {f["id"]: f for f in self.models[self.model]["fixtures"]}[fid]
        assert body == frozen["body"] and headers.get(R.SESSION_HEADER)
        self.last_sent_sha256 = "0" * 64 if self.k.sent_mismatch else hashlib.sha256(json.dumps(body).encode()).hexdigest()
        self.ans.arm_name = self.arm
        self.sent.append((self.model, fid, self.ans.process))
        if self.k.pid_change_at == self.ans.requests:
            self._shift = True
        return self.ans.answer(self.model, fid, body)


class FakeTaskLive:
    """The task model's standalone server: one launch = one process."""

    def __init__(self, arm, pre, knobs: Knobs):
        self.arm, self.wt, self.k = arm, pre["wt"], knobs
        self.spec = {m["model"]: m for m in pre["fixtures"]["models"]}[TASK]
        self.ans = Answers(arm, knobs)
        self.pid, self.next_pid, self.launches = None, 7000, 0
        self.sent: list = []

    def ports_busy(self):
        return list(self.k.busy)

    def launch(self):
        self.launches += 1
        self.ans.process = self.launches
        self.pid, self.next_pid = self.next_pid, self.next_pid + 1
        return {"argv": ["clean_agent_env.sh"], "pid": 6000 + self.launches}

    def listening(self, timeout):
        return True

    def owner(self):
        return {"pid": self.pid, "argv": list(TASK_ARGV), "cwd": str(self.wt), "env": {"HOME": "/nonexistent"}}

    def arm_code(self):
        return CodeFake.code(self.wt if "arm" not in self.k.code_outside else self.wt.parent / "elsewhere")

    def process_code(self, who, facts):
        return CodeFake.code(self.wt if "process" not in self.k.code_outside else self.wt.parent / "elsewhere")

    last_sent_sha256 = None

    def descends(self, pid):
        return True

    def ready(self, timeout):
        return True

    def worker_health(self):
        return {"status": "healthy"}

    _shift = False

    def listener_pid(self):
        return self.pid + 1000 if self._shift else self.pid

    def chat(self, rid, headers, body, timeout):
        fid = rid[len(TASK) + 1:].rsplit("/p", 1)[0]
        self.last_sent_sha256 = "0" * 64 if self.k.sent_mismatch else hashlib.sha256(json.dumps(body).encode()).hexdigest()
        self.ans.arm_name = self.arm
        if self.k.pid_change_at == self.ans.requests:
            self._shift = True
        assert body == {f["id"]: f for f in self.spec["fixtures"]}[fid]["body"]
        self.sent.append((TASK, fid, self.ans.process))
        return self.ans.answer(TASK, fid, body)

    def stop(self):
        return {"how": "launch-only", "launch_pids_alive": [], "router_port_free": True}

    def power(self):
        return {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 85, "on_ac": True}


def run_arm(world, arm, out, knobs=None, models=None, limit=None, task=False, arms_dir=None, fixtures=None):
    """cmd_run with the fakes; returns (rc, fake or None)."""
    k = knobs or Knobs()
    holder = {}

    def factory(pre):
        holder["fake"] = (FakeTaskLive if task else FakeLive)(arm, pre, k)
        return holder["fake"]
    wt = (arms_dir or world["arms_dir"]) / arm
    models = TASK if task else (models or ",".join(ROUTER_MODELS))
    ns = argparse.Namespace(arm=arm, arm_worktree=str(wt), fixtures=str(fixtures or world["fixtures"]), proof=str(world["proof"]),
                            out=str(out), models=models, limit=limit, timeout=None, ready_timeout=5.0, estimate_h=None)
    rc = R.cmd_run(ns, live_factory=factory)
    return rc, holder.get("fake")


def full_world(root: Path, literal_source: bool = False, extra_freeze=()) -> dict:
    """build_world + make-arms + prove-arms + freeze, all through the subcommands."""
    w = build_world(root, literal_source)
    w["arms_dir"] = root / "workdir" / "arms"
    assert make_arms(w, w["arms_dir"]) == 0
    w["proof"] = root / "proof.json"
    assert prove_arms(w, w["arms_dir"], w["proof"]) == 0
    w["fixtures"] = root / "fixtures.json"
    assert freeze(w, w["fixtures"], *extra_freeze, relabel=True) == 0
    w["doc"] = load(w["fixtures"])
    return w


def run_both(world, tmp_path, k_today=None, k_r1=None, models=None, tag=""):
    """Run each arm over the router models (and the task model); returns {arm: [record paths]}."""
    recs = {}
    for arm, k in (("today", k_today), ("r1", k_r1)):
        paths = []
        for task in (False, True):
            out = tmp_path / f"{arm}{tag}{'-task' if task else ''}.json"
            rc, _ = run_arm(world, arm, out, knobs=k or Knobs(), task=task, models=models)
            assert rc == 0, (arm, task, rc)
            paths.append(out)
        recs[arm] = paths
    return recs


def compare(world, recs, out, *extra):
    return R.main(["compare", "--fixtures", str(world["fixtures"]), "--proof", str(world["proof"]),
                   "--today", *map(str, recs["today"]), "--r1", *map(str, recs["r1"]), "--out", str(out), *extra])


def model_verdicts(doc) -> dict:
    return {m: v["verdict"] for m, v in doc["models"].items()}


def literal_loader_factory(what):
    """Like loader_factory, but math500 items 0..8 quote an added-token spelling."""
    items = loader_factory(what)
    if what == "math500":
        for it in items:
            if int(it["id"].split("/")[1]) < 9:
                it["prompt"] += f" Mind the {ADDED[5]} marker."
    return items


def spellings_in(obj) -> list:
    text = json.dumps(obj)
    return [a for a in ADDED if a in text]
