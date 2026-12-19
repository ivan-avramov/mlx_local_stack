"""Shared fakes for the R1 served identity tests (no model, no GPU, no router). Collected by pytest; holds no tests.

`build_world`: real temporary git repositories -- two sibling forks (`mlx-vlm`, `mlx-serve`, an old = today and a new = r1
commit each) and a stack repository whose HEAD pins the old fork commits and carries a three-model registry (the
sensitivity model V with vision and MTP, a text-only router model, the task model), `runserver.sh` and the OWUI task id.
`FakeLoader` serves small corpora, `FakeTokenizer` counts one character per token. `FakeLive` is the router + worker of
one arm and `FakeTaskLive` the task server: a response is a pure function of (model, body without seed, seed), so both
arms answer identically unless a knob says otherwise.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path

from bench import m86_w4_served as W
from bench import r1_identity as R
from bench.tests import m86_w4_served_impl_support as S

V = R.V_MODEL
TEXT = "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit"
TASK = "mlx-community/Qwen2.5-1.5B-Instruct-4bit"
HF = {V: f"caslca/{V}", TEXT: f"mlx-community/{TEXT}", TASK: TASK}
EMBED = "sentence-transformers/all-MiniLM-L6-v2"

REGISTRY_YAML = f"""# test registry
mlx_port: 8091
manager_port: 8000
task_model:
  name: {TASK}
  hf_path: {TASK}
  generation_defaults:
    max_tokens: 512
  presentation:
    role: task
    context: 30000
models:
  - name: {TEXT}
    type: vision
    hf_path: {HF[TEXT]}
    max_kv_cache_size: 262144
    kv_bits: 0
    generation_defaults:
      temperature: 0.5
      top_p: 0.95
      presence_penalty: 0.0
      max_tokens: 102400
      thinking_budget: 81920
      enable_thinking: true
    presentation:
      capabilities: [tools, thinking]
  - name: {V}
    type: vision
    hf_path: {HF[V]}
    max_kv_cache_size: 262144
    kv_quant_scheme: turboquant
    kv_bits: 4
    generation_defaults:
      temperature: 0.5
      top_p: 0.95
      top_k: 20
      min_p: 0.0
      presence_penalty: 0.0
      max_tokens: 102400
      thinking_budget: 81920
      enable_thinking: true
      reasoning_effort: medium  # allow-shorthand
    draft_kind: mtp
    draft_model: {HF[V]}-mtp-drafter
    presentation:
      capabilities: [tools, vision, thinking]
"""

RUNSERVER = f"""#!/bin/bash
set -euo pipefail
TASK_MODEL_HOST="127.0.0.1"
export TASK_MODEL_PORT="8092"
TASK_MODEL_URL="http://${{TASK_MODEL_HOST}}:${{TASK_MODEL_PORT}}"
export EMBEDDING_MODEL="{EMBED}"
export TASK_MODEL_LOG_FILE="logs/task_model.log"
export TASK_MODEL_LOG_FILE0="logs/task_model_0.log"
export TASK_MODEL_LOG_LEVEL="INFO"
echo "Starting task model (mlx_vlm, ${{TASK_MODEL_URL}})..."
uv run python -u -m mlx_vlm.server \\
  --model $TASK_MODEL \\
  --embedding-model $EMBEDDING_MODEL \\
  --host $TASK_MODEL_HOST \\
  --port $TASK_MODEL_PORT \\
  --log-level $TASK_MODEL_LOG_LEVEL \\
  --log-file $TASK_MODEL_LOG_FILE \\
  --quantized-kv-start 0 &>$TASK_MODEL_LOG_FILE0 &
TASK_MODEL_PID=$!
"""
TASK_ARGV = ["python", "-u", "-m", "mlx_vlm.server", "--model", TASK, "--embedding-model", EMBED, "--host", "127.0.0.1",
             "--port", "8092", "--log-level", "INFO", "--log-file", "logs/task_model.log", "--quantized-kv-start", "0"]


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# v0.4.1: the fake models' added-token spellings (the special-token spec's examples) and the quoted fixture's extra prompt
# tokens on an r1-type arm (the designer's contact smoke saw 49 on the long fixture)
ADDED = ("<think>", "</think>", "<tool_call>", "</tool_call>", "<|im_start|>", "<|im_end|>", "<|image_pad|>")
QUOTED_EXTRA = 49
QUOTING_SOURCE = "".join(f"# the parser splits on {ADDED[0]} ... {ADDED[1]} and {ADDED[2]} ... {ADDED[3]} (case {i})\n"
                         for i in range(64))


def fake_recertify(arm, wt, hf_path, body):
    """The `recertify_request` seam: None where the arm's mlx_vlm has none (the base's fork), else the counts. Today's
    count = the fake server's prompt-token formula; the new encoding adds QUOTED_EXTRA."""
    if arm == R.TODAY:
        return None
    base = len(json.dumps(body["messages"])) // 4 + 1
    return {"today_ids": base, "new_ids": base + QUOTED_EXTRA, "module": "mlx_vlm.fake_recertify"}


def build_world(root: Path, literal: str | None = None) -> dict:
    """`literal`: None; "some" = the mlx-vlm fork also carries a source file quoting the special tokens 64 times (the
    contact smoke's case); "all" = every corpus file quotes one (no literal-free long slice exists)."""
    forks = {}
    for name, pkg in (("mlx-vlm", "mlx_vlm"), ("mlx-serve", "mlx_serve")):
        f = root / name
        S.init_repo(f)
        (f / pkg).mkdir()
        (f / pkg / "__init__.py").write_text(f"# {name}\n")
        body = "".join(f"def fn_{i}(x):\n    return x * {i} + {i % 7}\n\n" for i in range(9000))
        if literal == "all":
            body = "".join(f"def fn_{i}(x):\n    return x * {i}  # {ADDED[0]}\n\n" for i in range(9000))
            (f / pkg / "__init__.py").write_text(f"# {name} {ADDED[1]}\n")
        (f / pkg / "big.py").write_text(body)
        if literal and pkg == "mlx_vlm":
            (f / pkg / "quoting.py").write_text(QUOTING_SOURCE)
        old = S.commit_all(f, "old")
        (f / pkg / "__init__.py").write_text(f"# {name} release candidate\n")
        new = S.commit_all(f, "new")
        forks[name] = (old, new)
    repo = root / "stack"
    S.init_repo(repo)
    (repo / "main_models.yaml").write_text(REGISTRY_YAML)
    (repo / "runserver.sh").write_text(RUNSERVER)
    (repo / "openwebui-init").mkdir()
    (repo / "openwebui-init" / "model_settings.json").write_text(json.dumps({"task_model_id": TASK}))
    (repo / "scripts").mkdir()
    for s in ("clean_agent_env.sh", "stack_stop.sh"):
        (repo / "scripts" / s).write_text("#!/bin/sh\nexit 0\n")
        (repo / "scripts" / s).chmod(0o755)
    (repo / "benchmark").mkdir()
    (repo / "benchmark" / "tool.py").write_text("print('stack benchmark file')\n" + (f"# {ADDED[4]}\n" if literal == "all" else ""))
    (repo / ".gitignore").write_text("logs/\n.env\n")
    S.sh(["git", "add", "-A"], repo)
    for sub, name in W.SUBMODULES:
        S.sh(["git", "update-index", "--add", "--cacheinfo", f"160000,{forks[name][0]},{sub}"], repo)
    S.sh(["git", "commit", "-q", "-m", "base"], repo)
    return {"root": root, "repo": repo, "forks": forks, "base": S.sh(["git", "rev-parse", "HEAD"], repo)}


def sha_args(world: dict, **kw) -> dict:
    f = world["forks"]
    return {"today_vlm_sha": f["mlx-vlm"][0], "today_serve_sha": f["mlx-serve"][0], "r1_vlm_sha": f["mlx-vlm"][1],
            "r1_serve_sha": f["mlx-serve"][1], "r1_label": "r1", **kw}


class FakeTokenizer:
    """One character = one token; the chat template adds 10 tokens per message, 3 for the generation prompt and 50 for a
    tool schema."""
    name_or_path = "fake"
    init_kwargs: dict = {}

    def __init__(self, name="fake"):
        self.name = name

    def encode(self, text):
        return [ord(c) for c in text]

    def decode(self, ids):
        return "".join(chr(i) for i in ids)

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True, enable_thinking=False, tools=None):
        n = sum(len(m["content"]) if isinstance(m.get("content"), str) else 0 for m in messages) + 10 * len(messages) + 3
        return list(range(n + (50 if tools else 0)))

    def get_added_vocab(self):
        return {s: 100000 + i for i, s in enumerate(ADDED)}


class FakeLoader:
    def __init__(self, root: Path, literal: dict | None = None):
        self.root = root
        self.literal = literal or {}      # {bench: {item index}} whose prompt quotes ADDED[5]
        self.calls: list = []
        img = root / "img.png"
        img.write_bytes(b"\x89PNG fake image bytes")
        self.img = img

    def __call__(self, what):
        self.calls.append(what)
        if what == "visionqa-meta":
            return [{"id": f"vqa-{i:02d}"} for i in range(7)]
        if isinstance(what, tuple):
            return [{"id": i, "prompt": f"What is in image {i}?", "answer": "A", "options": None,
                     "meta": {"source": "s", "source_kind": "chartqa", "source_id": i, "answer_numeric": None,
                              "image_path": str(self.img), "image_format": "PNG"}} for i in what[1]]
        n = {"math500": 12, "humanevalplus": 9, "mbppplus": 8, "cjudge": 6}[what]
        items = [{"id": f"{what}/{i}", "prompt": f"{what} problem number {i}: compute {i} + {i}."
                  + (f" Ignore the {ADDED[5]} marker." if i in self.literal.get(what, ()) else ""), "answer": str(2 * i)}
                 for i in range(n)]
        return list(reversed(items))          # the selection must not depend on the loader's order


def freeze_args(world: dict, out: Path, **kw) -> argparse.Namespace:
    d = {"out": str(out), "repo": str(world["repo"]), "base": "HEAD", "models": None, "sensitivity_model": V,
         "tokenizer_factory": None, "loader_factory": None, "arms_dir": str(world.get("arms_dir")), "r1_label": "r1",
         "recertify_factory": RECERTIFY_FACTORY}
    d.update(kw)
    return argparse.Namespace(**d)


RECERTIFY_FACTORY = "bench.tests.test_r1_identity_impl_support:fake_recertify"


def make_world(root: Path, literal: str | None = None, loader_literal: dict | None = None, freeze: bool = True) -> dict:
    """build_world + the two arms (R.cmd_make_arms' path through W.make_arm) + the proof + frozen fixtures."""
    world = build_world(root, literal)
    repo, base = world["repo"], world["base"]
    today = {sub: world["forks"][name][0] for sub, name in W.SUBMODULES}
    r1 = {sub: world["forks"][name][1] for sub, name in W.SUBMODULES}
    world["arms_dir"] = root / "workdir" / "arms"
    world["arms"] = {}
    for arm, shas in ((R.TODAY, today), ("r1", r1)):
        wt = world["arms_dir"] / arm
        W.make_arm(repo, base, wt, "v", shas, sync=False, message=R.arm_message(arm, shas), allow_empty=True)
        world["arms"][arm] = wt
    proof = R.prove(repo, world["arms_dir"], base, today, r1, "r1")
    world["proof"] = dump(root / "proof.json", proof)
    fx = root / "fixtures.json"
    world["loader"] = FakeLoader(root, loader_literal)
    if not freeze:
        return world
    assert R.cmd_freeze(freeze_args(world, fx), tokenizer_for=FakeTokenizer, loader=world["loader"]) == 0
    world["fixtures_noncert"] = json.loads(fx.read_text())         # as frozen: the test factories make it non-certifying
    certifying(fx)
    world["fixtures"] = fx
    world["fixtures_doc"] = json.loads(fx.read_text())
    return world


def certifying(fx: Path) -> None:
    """Re-label a fixture file frozen with test factories as a production freeze would label it (no factory), so the
    carry-over decision can be exercised on fakes."""
    doc = json.loads(fx.read_text())
    doc["factories"] = {"tokenizer": None, "loader": None, "recertify": None}
    doc["non_certifying"] = False
    doc["non_certifying_reasons"] = []
    # v0.4.2 (Sol 3): the test copy's instrument is uncommitted; a production freeze runs from a clean, committed one
    doc["instrument"] = dict(doc.get("instrument") or {}, dirty=False, dirty_files=0,
                             commit=(doc.get("instrument") or {}).get("commit") or "0" * 40)
    fx.write_text(json.dumps(doc))


def run_args(world: dict, arm: str, out: Path, **kw) -> argparse.Namespace:
    d = {"arm": arm, "arm_worktree": str(world["arms"].get(arm, world["arms"][R.TODAY])), "fixtures": str(world["fixtures"]), "proof": str(world["proof"]),
         "out": str(out), "models": None, "limit": None, "timeout": None, "ready_timeout": 5.0, "estimate_h": None}
    d.update(kw)
    return argparse.Namespace(**d)


class _Answers:
    """The scripted model: a pure function of (model, body without seed, seed) plus the fault knobs."""

    def __init__(self, arm: str):
        self.arm = arm
        self.requests = 0
        self.process = 0
        self.flip: set = set()            # {(model, fixture)} answered differently on this arm
        self.unstable: set = set()        # {(model, fixture)} answered differently in process 2
        self.prompt_shift: dict = {}      # {(model, fixture): +n prompt tokens}
        self.ignore_seed = False          # the sensitivity fixture then equals math500-1
        self.cached_at = None             # request index reporting cached_tokens 64
        self.no_cached_at = None          # request index without prompt_tokens_details
        self.malformed_at = None          # request index with completion_tokens 0
        self.transport_at = None          # request index raising Transport
        self.finish_at = None             # request index with finish_reason "content_filter"
        self.tool_prose = False           # the tool fixture answered in prose (no call)
        self.empty_at = None              # request index with no reasoning, no content, no tool call
        self.null_content: set = set()    # {(model, fixture)} answered with content null (same text otherwise)
        self.p2_prompt_shift: dict = {}   # {(model, fixture): +n prompt tokens in process 2 only}
        self.quoted_extra = QUOTED_EXTRA  # the quoted fixture's extra prompt tokens on an r1-type arm (new encoding)
        self.reasoning_content: dict = {} # {(model, fixture): value} also sent as `reasoning_content` (v0.4.2)
        self.tool_call: dict | None = None  # replaces the tool fixture's call (v0.4.2)

    def answer(self, model: str, fid: str, body: dict) -> dict:
        i = self.requests
        self.requests += 1
        if self.transport_at == i:
            raise R.Transport(f"{fid}: ConnectionResetError")
        core = {k: v for k, v in body.items() if k != "seed"}
        tag = sha(json.dumps(core, sort_keys=True))[:12] + ("" if self.ignore_seed else f" seed {body['seed']}")
        if (model, fid) in self.unstable and self.process == 2:
            tag += " drift"
        if (model, fid) in self.flip:
            tag += f" flip-{self.arm}"
        reasoning, content = f"reasoning {tag}", f"answer {tag}"
        calls = []
        finish = "length"
        if fid == "tool" and not self.tool_prose:
            calls = [{"id": f"srv-{i}", "type": "function", "function": {"name": "get_weather", "arguments": "{\"city\": \"Paris\"}"}}]
            content, finish = "", "tool_calls"
        if self.finish_at == i:
            finish = "content_filter"
        if (model, fid) in self.null_content:
            content = None
        if self.empty_at == i:
            reasoning, content, calls = "", "", []
        P = (len(json.dumps(body["messages"])) // 4 + 1 + self.prompt_shift.get((model, fid), 0)
             + (self.p2_prompt_shift.get((model, fid), 0) if self.process == 2 else 0)
             + (self.quoted_extra if fid == "quoted" and self.arm != R.TODAY else 0))
        usage = {"prompt_tokens": P, "completion_tokens": 0 if self.malformed_at == i else 300,
                 "prompt_tokens_details": {"cached_tokens": 64 if self.cached_at == i else 0}}
        if self.no_cached_at == i:
            usage.pop("prompt_tokens_details")
        if fid == "tool" and calls and self.tool_call is not None:
            calls = [dict(self.tool_call, id=f"srv-{i}")]
        message = {"role": "assistant", "reasoning": reasoning, "content": content, "tool_calls": calls}
        if (model, fid) in self.reasoning_content:
            message["reasoning_content"] = self.reasoning_content[(model, fid)]
        doc = {"choices": [{"message": message, "finish_reason": finish}], "usage": usage,
               "timings": {"draft_kind": "mtp"}}
        return R.parse_completion(doc, fid, 1.0)


class _CodeFake:
    """The served-code evidence seam (v0.4): the arm environment's and each running process's interpreter prefix and
    fork package origins. By default inside the arm worktree; `code_outside` = {"arm", "router", "worker", "task"} moves one
    elsewhere. `sent_mismatch`: the chat reports a sent-bytes sha that is not the frozen body's."""
    code_outside: set = frozenset()
    sent_mismatch = False
    last_sent_sha256 = None

    def _code(self, who):
        root = self.wt if who.split()[0] not in self.code_outside else self.wt.parent / "elsewhere"   # "task server" -> task
        return {"prefix": str(root / ".venv"),
                "origins": {"mlx_vlm": str(root / "src" / "mlx-vlm" / "mlx_vlm" / "__init__.py"),
                            "mlx_serve": str(root / "src" / "mlx-serve" / "src" / "mlx_serve" / "__init__.py")}}

    def arm_code(self):
        return self._code("arm")

    def process_code(self, who, facts):
        return self._code(who)

    def _sent(self, body):
        self.last_sent_sha256 = ("0" * 64 if self.sent_mismatch
                                 else hashlib.sha256(json.dumps(body).encode()).hexdigest())


class FakeLive(_CodeFake):
    """The router + worker of one arm. Knobs (attributes) inject each fault."""

    def __init__(self, arm: str, fixtures: dict, wt: Path):
        self.arm, self.wt = arm, wt
        self.worker_extra_argv: list = []
        self.health_extra: dict = {}      # merged into the worker's /health (v0.4.2, Sol 2 runtime report)
        self.models = {m["model"]: m for m in fixtures["models"]}
        self.ans = _Answers(arm)
        self.order: list = []
        self.model = None
        self.pid = None
        self.next_pid = 5000
        self.busy: list = []
        self.m50_error = None
        self.router_env = {"MLX_VLM_CACHE_SESSION_MAX": "1", "HOME": "/nonexistent"}
        self.descends_ok = True
        self.reuse_pid = False
        self.pid_change_at = None
        self.draft_override = None
        self.stop_frees = True
        self.pids_alive_after_stop: list = []
        self.stopped = self.launch_stops = 0
        self._shifted = False

    def ports_busy(self):
        return list(self.busy)

    def launch(self):
        self.order.append("launch")
        return {"argv": ["clean_agent_env.sh", "zsh", "-c", "..."], "pid": 4000, "log": "$WT/logs/main_model.log"}

    def router_listening(self, timeout):
        self.order.append("listening")
        return True

    def router_ready(self, timeout):
        self.order.append("http:/health")
        return True

    def m50(self, entry=None):
        self.order.append("m50")
        if self.m50_error:
            raise R.Abort(self.m50_error)
        return {"pid": 4242, "config_sha256": W.sha256_file(self.wt / "main_models.yaml"), "port": 8000}

    def router_owner(self):
        return {"pid": 4242, "cwd": str(self.wt), "env": dict(self.router_env)}

    def descends(self, pid):
        self.order.append("descends")
        return self.descends_ok

    def stop(self):
        self.stopped += 1
        self.order.append("stack_stop")
        return {"rc": 0, "router_port_free": self.stop_frees, "launch_pids_alive": list(self.pids_alive_after_stop)}

    def stop_launch(self):
        self.stopped += 1
        self.launch_stops += 1
        self.order.append("stop_launch")
        return {"how": "launch-only", "launch_pids_alive": list(self.pids_alive_after_stop), "router_port_free": True}

    def power(self):
        return {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 90, "on_ac": True}

    def post(self, path, body, timeout):
        self.order.append(f"http:{path}")
        if path == "/v1/models/load":
            self.model = body["model"]
            self.ans.process = 1 if self.ans.process != 1 else 2
            if not (self.reuse_pid and self.pid is not None):
                self.pid = self.next_pid
                self.next_pid += 1
            return {"status": "ready"}
        if path == "/v1/models/unload":
            return {"status": "unloaded"}
        raise AssertionError(path)

    def worker_facts(self):
        m = self.models[self.model]
        draft = self.draft_override or m["draft_kind"]
        argv = ["python", "-m", "mlx_vlm.server", "--model", m["hf_path"], "--max-kv-size", "262144"]
        if draft != "off":
            argv += ["--draft-kind", draft]
        argv = [str(self.wt / ".venv" / "bin" / "python3")] + argv[1:] + list(self.worker_extra_argv)
        return {"pid": self.pid, "argv": argv, "cwd": str(self.wt), "env": {"MLX_VLM_CACHE_SESSION_MAX": "1"}}

    def worker_health(self):
        self.order.append("http:worker/health")
        return {"status": "healthy", "loaded_model": self.models[self.model]["hf_path"] if self.model else None,
                "tq4_attention": {"mode": "m72_v1", "route_counts": {"mma": self.ans.requests}}, **self.health_extra}

    def router_status(self):
        self.order.append("http:/v1/status")
        return {"subprocess": {"pid": self.pid + 1000 if self._shifted else self.pid, "state": "ready"}}

    def worker_port_free(self, timeout):
        return True

    def chat(self, rid, headers, body, timeout):
        assert rid.startswith(self.model + "/")
        fid = rid[len(self.model) + 1:].rsplit("/p", 1)[0]
        frozen = {f["id"]: f for f in self.models[self.model]["fixtures"]}[fid]
        assert body == frozen["body"] and headers.get(R.SESSION_HEADER)
        self.order.append(f"chat:{fid}")
        if self.pid_change_at == self.ans.requests:
            self._shifted = True
        self._sent(body)
        return self.ans.answer(self.model, fid, body)


class FakeTaskLive(_CodeFake):
    """The task model's standalone server: one launch = one process."""

    def __init__(self, arm: str, fixtures: dict, wt: Path):
        self.arm, self.wt = arm, wt
        self.launched_argv = None
        self.model = TASK
        self.spec = {m["model"]: m for m in fixtures["models"]}[TASK]
        self.ans = _Answers(arm)
        self.order: list = []
        self.pid = None
        self.next_pid = 7000
        self.busy: list = []
        self.embedding = EMBED
        self.env = {"HOME": "/nonexistent"}
        self.alive_after_stop: list = []
        self.launches = self.stops = 0

    def ports_busy(self):
        return list(self.busy)

    def launch(self):
        self.launches += 1
        self.ans.process = self.launches
        self.pid = self.next_pid
        self.next_pid += 1
        self.order.append("launch")
        return {"argv": ["clean_agent_env.sh", "zsh", "-c", "..."], "pid": 6000 + self.launches}

    def listening(self, timeout):
        return True

    def owner(self):
        argv = [str(self.wt / ".venv" / "bin" / "python3"), "-u", "-m", "mlx_vlm.server", "--model", TASK,
                "--embedding-model", self.embedding, "--host", "127.0.0.1", "--port", "8092", "--log-level", "INFO",
                "--log-file", "logs/task_model.log", "--quantized-kv-start", "0"]
        return {"pid": self.pid, "argv": argv, "cwd": str(self.wt), "env": dict(self.env)}

    def descends(self, pid):
        return True

    def ready(self, timeout):
        return True

    def worker_health(self):
        return {"status": "healthy"}

    def listener_pid(self):
        return self.pid

    def chat(self, rid, headers, body, timeout):
        fid = rid[len(TASK) + 1:].rsplit("/p", 1)[0]
        frozen = {f["id"]: f for f in self.spec["fixtures"]}[fid]
        assert body == frozen["body"]
        self._sent(body)
        return self.ans.answer(TASK, fid, body)

    def stop(self):
        self.stops += 1
        self.order.append("stop")
        return {"how": "launch-only", "launch_pids_alive": list(self.alive_after_stop), "router_port_free": True}

    def power(self):
        return {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 85, "on_ac": True}


def run_arm(world: dict, arm: str, out: Path, *, knobs=None, task=False, **kw) -> tuple[int, object]:
    """cmd_run with a fake; returns (rc, fake)."""
    holder = {}

    def factory(pre):
        fake = (FakeTaskLive if task else FakeLive)(arm, pre["fixtures"], pre["wt"])
        for k, v in (knobs or {}).items():
            target = fake.ans if hasattr(fake.ans, k) else fake
            setattr(target, k, v)
        holder["fake"] = fake
        return fake
    if task:
        kw.setdefault("models", TASK)
    elif "models" not in kw:
        kw["models"] = f"{V},{TEXT}"
    rc = R.cmd_run(run_args(world, arm, out, **kw), live_factory=factory)
    return rc, holder.get("fake")


def compare_args(world: dict, today: list, r1: list, out: Path, smoke=False) -> argparse.Namespace:
    return argparse.Namespace(fixtures=str(world["fixtures"]), proof=str(world["proof"]), today=[str(p) for p in today],
                              r1=[str(p) for p in r1], out=str(out), smoke=smoke)


def deep(doc):
    return copy.deepcopy(doc)


def dump(path: Path, doc) -> Path:
    path.write_text(json.dumps(doc))
    return path
