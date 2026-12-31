"""C147 chain runner end-to-end against the fake probe (contract implementation) with a fake ChainOps.
The runner never starts a real router/worker here: every chain_ops call is injected."""
import hashlib
import importlib.util
import json
import os
import random
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from bench import chain_ops as co

REPO = Path(__file__).resolve().parents[3]
C147 = REPO / "benchmark/chains/c147"
PICK1, PICK2 = co.PICK1, co.PICK2

# P531 / P518 / C246: a harness's served registry is the sha256-pinned copy of commit 10014b4a's OFF `main_models.yaml`, never the live
# tree (whose entry state moves with the shipped MTP default, C244). A test that needs an MTP-ON entry writes a synthetic one under tmp_path.
OFF_REGISTRY_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "p426_off" / "main_models.yaml"
OFF_REGISTRY_SHA256 = "7739900f0f7ffe501af1e0b7c6a6b517265c2761f45420c7e9e7133f7c1cf572"


def pinned_off_registry():
    got = hashlib.sha256(OFF_REGISTRY_FIXTURE.read_bytes()).hexdigest()
    assert got == OFF_REGISTRY_SHA256, f"pinned OFF registry fixture changed: sha256 {got}, expected {OFF_REGISTRY_SHA256}"
    return OFF_REGISTRY_FIXTURE


def _load(name):
    spec = importlib.util.spec_from_file_location(name, C147 / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


R = _load("run_tg1_chain")
FP = _load("fake_probe")


class FakeOps:
    """Every chain_ops call the runner makes, recorded. Workers get distinct pid/create_time per load."""

    def __init__(self, wd):
        self.wd = Path(wd)
        self.overlay = str(pinned_off_registry())       # C221: `ChainOps.overlay` IS the served registry (the pinned OFF copy)
        self.tmpdir = self.wd / "c147/tmp"
        self.state = self.wd / "fakestate"
        self.state.mkdir(parents=True, exist_ok=True)
        self.calls = []
        self.pid = 1000
        self.ident = None
        self.loaded = None
        self.metrics = self.fake_server_metrics     # B2 (P426): the fake probe's fake server moves these counters
        self.extra_env = {}
        self.on_unload = None
        self.power = True
        self.docker = True                      # P290: bool, or a list consumed per call (last repeats)
        self.leftover_calls = []
        self.cancelled = False
        self.router_alive = True

    def _c(self, name, *a):
        self._check()
        self.calls.append((name,) + a)

    def _check(self):
        if self.cancelled:
            raise RuntimeError("FakeOps cancelled: the test that owns this runner thread is over")

    def cancel(self):
        """End the runner thread (its next ops call raises) and SIGKILL every fake probe it spawned. A runner thread
        that outlived a failed / timed-out test used to keep spawning fake probes into later tests."""
        self.cancelled = True
        inv = self.state / "invocations.jsonl"
        if inv.exists():
            for ln in inv.read_text().splitlines():
                try:
                    os.kill(json.loads(ln)["pid"], signal.SIGKILL)
                except (ProcessLookupError, PermissionError, ValueError, KeyError):
                    pass

    def ensure_overlay(self):
        self._c("ensure_overlay")

    def overlay_sha(self):
        return "a" * 64

    def power_ok(self):
        self._c("power_ok")
        return self.power

    def docker_ok(self):
        self._c("docker_ok")
        if isinstance(self.docker, list):
            return self.docker.pop(0) if len(self.docker) > 1 else self.docker[0]
        return self.docker

    def listeners(self, port=8000):
        self._check()
        return []                                   # B2 s7: the Entry row's `:8000` seam (nothing listens before the router starts)

    def power_state(self):
        self._check()
        return {"watts": 140, "volts": 28, "batt": 80}

    def free_mem_mb(self):
        return 12345

    def start_state(self):
        self._c("start_state")
        return {"watts": 140, "volts": 28, "batt": 80, "free_mem_mb": 1, "busy": [], "orphans_clean": True}

    def start_router(self):
        self._c("start_router")
        return 1

    def load(self, model):
        self.pid += 1
        self.ident = {"pid": self.pid, "create_time": 1.7e9 + self.pid, "cmdline": "mlx_vlm.server --model x"}
        self.loaded = model
        (self.state / "worker.json").write_text(json.dumps(
            {"pid": self.pid, "create_time": self.ident["create_time"], "model_path": "caslca/" + model,
             "registry_sha256": "a" * 64}))
        self._c("load", model, self.pid)
        return dict(self.ident)

    def unload(self, model):
        self._c("unload", model)
        self.loaded = None
        if self.on_unload:
            self.on_unload()
        return True

    def a4_gate(self, model, tag):
        self._c("a4_gate", model)
        return self.write_a4_receipt(model)

    def write_a4_receipt(self, model):
        """The gate's `a4_v2_latest.json` (overwritten by every gate run, like the real one); the chain copies it (A10)."""
        path = self.wd / "session_gate/a4_v2_latest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"pass": True, "run_id": f"fake-a4-{len(self.names('a4_gate'))}", "model": model}))
        return str(path)

    def router_ok(self):
        self._check()
        return self.router_alive

    def stop_stack(self):
        self._c("stop_stack")
        return 0

    def worker_metrics(self):
        self._check()
        m = self.metrics
        return m() if callable(m) else m

    def fake_server_metrics(self):
        """The worker /metrics the fake probe's `server_work` maintains (P426 mode); idle counters until it ran."""
        f = self.state / "fake_metrics.json"
        return json.loads(f.read_text()) if f.exists() else {"summary": dict(
            requests_started=0, requests_completed=0, requests_failed=0, in_flight=0, prompt_tokens_total=0,
            generated_tokens_total=0, avg_decode_tok_s=0.0, decode_s=0.0)}

    def server_log_path(self):
        """B2 (P426) seam: the worker log the chain bounds in `log_bounds.json` (a scratch file; the fake probe writes none)."""
        return self.wd / "fakelogs" / "mlx_vlm.log"

    def read_log(self, path, start, end=None):
        return co.ChainOps.read_log(self, path, start, end)

    def worker_ident(self, model):
        if not self.loaded:
            return None
        return {"pid": self.ident["pid"], "create_time": self.ident["create_time"]}

    def create_time(self, pid):
        return 1.0

    def env_base(self):
        self._check()
        env = dict(os.environ)
        env.pop("MLX_SERVE_CONFIG", None)              # P530: the fake probe's environment never inherits the test runner's
        env.update(STACK_WORKDIR=str(self.wd), FAKE_PROBE_STATE=str(self.state), FAKE_ITEM_S="0.03",
                   FAKE_HB_S="0.02", FAKE_TICK_S="0.01", FAKE_SERVER_LOG=str(self.server_log_path()),
                   FAKE_METRICS_FILE=str(self.state / "fake_metrics.json"))
        env.update(self.extra_env)
        return env

    def rows(self, path):
        return co.ChainOps.rows(self, path)

    def interpreter_inventory_at(self, exe):
        """B2: an interpreter without a process; the world's `interpreter_inventory` answers for every interpreter."""
        return self.interpreter_inventory(0)

    def leftovers(self, roots, run_ids=()):
        self.leftover_calls.append((list(roots), list(run_ids)))
        return ["process 99: leftover under scratch"]

    def names(self, prefix):
        return [c for c in self.calls if c[0] == prefix]


# C458: nothing that can stop a HEALTHY fake probe fires before 30 s, so a stall of the box cannot fail a test. `poll_s`,
# `watch_s` and `idle_sample_s` only sample or log. The short values below reach only the probes a test plans to hang.
TIMERS = dict(poll_s=0.02, watch_s=0.15, idle_sample_s=0.05, hb_age_s=30.0, idle_needed=3, manifest_alarm_s=30.0,
              term_wait_s=30.0, kill_wait_s=30.0, barrier_exit_wait_s=30.0, t_coop_scale=0.02)
HANGING = {"hang_in_item", "hang_after_manifest", "ignore_cancel", "stale_heartbeat_growing_events"}


class PlannedTimers(R.Timers):
    """`R.Timers` that knows the plan: the idle limit is 0.3 s for a probe planned to hang, the escalation is short for one
    planned to ignore its cancel, and every other probe keeps the generous values. `supervise` reads `hb_age_s` once per probe."""

    def __init__(self, ops, **kw):
        super().__init__(**kw)
        env = ops.extra_env
        self.plan = json.loads(env["FAKE_PROBE_PLAN"]) if env.get("FAKE_PROBE_PLAN") else [env.get("FAKE_PROBE_BEHAVIOUR", "normal")]
        self.no_term, self.behaviour = env.get("FAKE_IGNORE_TERM") == "1", None
        calls = ops.state / "invocations.jsonl"
        self.launched = len(calls.read_text().splitlines()) if calls.exists() else 0

    def __getattribute__(self, name):
        get = super().__getattribute__
        if name == "hb_age_s" and "launched" in get("__dict__"):
            plan, n = get("plan"), get("launched")
            self.behaviour, self.launched = plan[min(n, len(plan) - 1)], n + 1
            if self.behaviour in HANGING:
                return 0.3
        elif name == "t_coop_scale" and get("__dict__").get("behaviour") == "ignore_cancel":
            return 1e-4
        elif name == "term_wait_s" and get("__dict__").get("behaviour") == "ignore_cancel" and get("no_term"):
            return 0.6
        return get(name)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    ops = FakeOps(tmp_path)
    uni = tmp_path / "universe.json"
    uni.write_text(json.dumps({"items": {**{f"python/p{i}": {} for i in range(1, 7)},
                                         **{f"go/g{i}": {} for i in range(1, 7)}}}))
    lines = []
    yield dict(wd=tmp_path, ops=ops, uni=uni, lines=lines, out=tmp_path / "c147")
    ops.cancel()                  # leftover runner thread / fake probes from a failed test


EPOCH_DATE = "Mon Jan 05 2026"       # P364: a past date, so a row that showed today's date can never pass for it


def run(env, argv, timers=None, plan=None, behaviour=None, extra_env=None, timeout=90, helper=None, universe=True,
        lifecycle=None, frozen=EPOCH_DATE, campaign=None, registry=None):
    ops = env["ops"]
    if plan is not None:
        ops.extra_env["FAKE_PROBE_PLAN"] = json.dumps(plan)
    if behaviour is not None:
        ops.extra_env["FAKE_PROBE_BEHAVIOUR"] = behaviour
    ops.extra_env.update(extra_env or {})
    full = list(argv) + ["--probe", str(C147 / "fake_probe.py"), "--python", sys.executable, "--out-root",
                         str(env["out"]), "--arm-idle-s", "0"]
    if "--models" not in argv:                  # C221: required; the helper's default is the pre-C221 pair
        full += MODELS_ARG
    if universe:
        full += ["--universe", str(env["uni"])]
    if frozen and not any(x in argv for x in ("--frozen-prompt-date", "--frozen-date-from")):
        full += ["--frozen-prompt-date", frozen]
    tm = PlannedTimers(ops, **{**TIMERS, **(timers or {})})
    res = {}

    def target():
        try:
            res["rc"] = R.main(full, ops=ops, timers=tm, log_out=env["lines"].append, lifecycle_files=lifecycle,
                               campaign=campaign, **({"registry": registry} if registry is not None else {}))
        except BaseException as e:  # noqa: BLE001
            res["exc"] = e

    th = threading.Thread(target=target, daemon=True)
    th.start()
    if helper:
        threading.Thread(target=helper, daemon=True).start()
    th.join(timeout)
    if th.is_alive():
        ops.cancel()
        th.join(10)
        pytest.fail("runner did not finish: " + "\n".join(env["lines"][-15:]))
    if "exc" in res:
        raise res["exc"]
    return res["rc"]


def log_has(env, text):
    return any(text in ln for ln in env["lines"])


def wait_for(cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def invocations(env):
    p = env["ops"].state / "invocations.jsonl"
    return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


def arg(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


def chain_json(env):
    return json.loads((env["out"] / "chain.json").read_text())


MODELS_ARG = ["--models", f"{PICK1},{PICK2}"]          # C221: `--models` is required in every tg1 mode (the pre-C221 pair)
CHAIN = ["chain", "s1", "--probe-code-sha", "9" * 64] + MODELS_ARG
PILOT = ["pilot"] + MODELS_ARG


# --------------------------------------------------------------------------- schedule
def test_universe_is_22_python_21_go():
    names = R.load_universe()
    assert len(names["python"]) == 22 and len(names["go"]) == 21 and "counter" not in names["go"]


def test_schedule_order_blocks_seeds_reload():
    names = R.load_universe()
    blocks = R.schedule("chain", ["s1", "s2", "reload"], names, "/o", models=[PICK1, PICK2])
    assert [(b["session"], b["model"], [leg["lang"] for leg in b["legs"]]) for b in blocks] == [
        ("s1", PICK1, ["python", "go"]), ("s1", PICK2, ["python", "go"]),
        ("s2", PICK2, ["python", "go"]), ("s2", PICK1, ["python", "go"]),
        ("reload", PICK1, ["python"])]
    assert [b["seed_base"] for b in blocks] == [1001, 1001, 2002, 2002, 1001]
    for b in blocks:
        assert all(leg["seed_base"] == b["seed_base"] for leg in b["legs"])
    for leg in (leg for b in blocks[:4] for leg in b["legs"]):
        assert len(leg["pilot_names"]) == 5 and set(leg["pilot_names"]) <= set(leg["full_names"])
        assert leg["full_names"] == sorted(names[leg["lang"]])
    reload_leg = blocks[4]["legs"][0]
    assert reload_leg["full_names"] == reload_leg["pilot_names"] == sorted(random.Random(1001).sample(names["python"], 5))
    assert reload_leg["out"] == f"/o/reload/{PICK1}.reload.opencode_python.jsonl"
    assert blocks[0]["legs"][0]["out"] == f"/o/s1/{PICK1}.s1.opencode_python.jsonl"


def test_pilot_mode_schedule_is_one_pick1_python_pilot_step():
    b = R.schedule("pilot", [], R.load_universe(), "/o", models=[PICK1, PICK2])
    assert len(b) == 1 and b[0]["model"] == PICK1 and b[0]["legs"][0]["lang"] == "python" and b[0]["pilot_only"]
    assert [s["kind"] for s in R.steps_for(b[0], 0)] == ["pilot"]


def test_steps_pilot_then_full_first_leg_only():
    names = R.load_universe()
    blk = R.schedule("chain", ["s1"], names, "/o", models=[PICK1, PICK2])[0]
    assert [s["kind"] for s in R.steps_for(blk, 0)] == ["pilot", "full"]
    assert [s["kind"] for s in R.steps_for(blk, 1)] == ["full"]


def test_build_cmd_exact_vectors():
    leg = dict(model=PICK1, lang="python", seed_base=1001, out="/o/x.jsonl")
    pilot = dict(kind="pilot", names=["a", "b"], limit=5)
    full = dict(kind="full", names=["a", "b", "c"], limit=None)
    assert R.build_cmd("/py", "/probe.py", leg, pilot, "/r.json", "/c", "/k") == [
        "/py", "/probe.py", "--model", PICK1, "--items", "a,b", "--lang", "python", "--seed-base", "1001",
        "--out", "/o/x.jsonl", "--scaffold", "opencode-v2-web-tg1", "--expect-items", "python/a,python/b",
        "--a4-v2-receipt", "/r.json", "--sampling-profile", "deployed", "--cancel-file", "/c", "--manifest-ack",
        "/k", "--limit", "5"]
    cmd = R.build_cmd("/py", "/probe.py", leg, full, "/r.json", "/c", "/k")
    assert "--limit" not in cmd and arg(cmd, "--items") == "a,b,c" and arg(cmd, "--expect-items") == "python/a,python/b,python/c"


def test_chain_requires_probe_code_sha(env):
    with pytest.raises(SystemExit) as e:
        R.parse_args(["chain"] + MODELS_ARG)
    assert e.value.code == 2
    assert R.parse_args(["pilot"] + MODELS_ARG).probe_code_sha is None


# --------------------------------------------------------------------------- end to end
def test_pilot_mode_end_to_end(env):
    rc = run(env, PILOT)
    assert rc == 0
    inv = invocations(env)
    assert len(inv) == 1
    argv = inv[0]["argv"]
    assert arg(argv, "--limit") == "5" and len(arg(argv, "--items").split(",")) == 5
    assert arg(argv, "--expect-items") == ",".join("python/" + n for n in arg(argv, "--items").split(","))
    assert arg(argv, "--scaffold") == "opencode-v2-web-tg1" and arg(argv, "--sampling-profile") == "deployed"
    assert arg(argv, "--cancel-file").endswith(".L0.pilot.a1.CANCEL") and arg(argv, "--manifest-ack").endswith(".L0.pilot.a1.ACK")
    out = env["out"] / "pilot" / f"{PICK1}.pilot.opencode_python.L0.pilot.a1.jsonl"      # P371 A8: leg-attempt file name
    assert len(out.read_text().splitlines()) == 5
    att = json.loads((env["out"] / "pilot" / f"{PICK1}.pilot.opencode_python.L0.pilot.a1.json").read_text())
    assert att["rc"] == 0 and att["run_id"] and att["worker"]["pid"] == 1001 and att["cancel"] and att["ack"] and att["argv"]
    assert att["cleanup_status"]["uncertain"] is False and att["probe_pid"] > 0
    names = [c[0] for c in env["ops"].calls]
    assert "ensure_overlay" not in names and names[:1] == ["power_ok"]           # C221: no overlay is generated
    assert "start_router" in names and names[-2:] == ["unload", "stop_stack"]
    cj = chain_json(env)
    assert cj["rc"] == 0 and cj["status"] == "finished" and len(cj["attempts"]) == 1
    assert all(len(cj["sha256"][k]) == 64 for k in ("runner", "chain_ops", "gate", "overlay"))


def test_pilot_then_full_disjoint_rows_files_and_blocks(env):
    """P371 A8 / P376: was `..._same_rows_file_...`: the full invocation no longer re-runs the pilot's rows into one
    shared file; each invocation has its own immutable rows file and the full runs the cell minus the pilot."""
    rc = run(env, CHAIN)
    assert rc == 0
    inv = [i["argv"] for i in invocations(env)]
    assert len(inv) == 6                                  # per block: python pilot, python full, go full
    for blk in (0, 3):
        pilot, full, go = inv[blk], inv[blk + 1], inv[blk + 2]
        model = arg(pilot, "--model")
        assert arg(pilot, "--limit") == "5" and arg(pilot, "--out") != arg(full, "--out")
        assert "--limit" not in full and len(arg(full, "--items").split(",")) == 1
        assert not set(arg(pilot, "--items").split(",")) & set(arg(full, "--items").split(","))
        assert len(set(arg(pilot, "--items").split(",")) | set(arg(full, "--items").split(","))) == 6
        assert arg(go, "--lang") == "go" and "--limit" not in go and arg(go, "--model") == model
        assert arg(pilot, "--a4-v2-receipt") == arg(go, "--a4-v2-receipt")
    assert [arg(inv[i], "--model") for i in (0, 3)] == [PICK1, PICK2]
    for stem_model in (PICK1, PICK2):
        for lang, files in (("python", 2), ("go", 1)):
            rows = sorted((env["out"] / "s1").glob(f"{stem_model}.s1.opencode_{lang}.L*.jsonl"))
            assert len(rows) == files
            assert sum(len(f.read_text().splitlines()) for f in rows) == 6
    loads = env["ops"].names("load")
    assert [c[1] for c in loads] == [PICK1, PICK2]
    # worker identity: one value inside a block (both legs), distinct across blocks
    def worker(model, lang, name):
        return json.loads((env["out"] / "s1" / f"{model}.s1.opencode_{lang}.{name}.manifest.json").read_text())["worker"]
    assert worker(PICK1, "python", "L0.full.a2") == worker(PICK1, "go", "L1.full.a1") != worker(PICK2, "python", "L0.full.a2")
    assert worker(PICK2, "python", "L0.full.a2") == worker(PICK2, "go", "L1.full.a1")
    names = [c[0] for c in env["ops"].calls]
    assert names.index("unload") < [i for i, n in enumerate(names) if n == "load"][1]       # fresh load per block


def test_all_sessions_reload_control(env):
    rc = run(env, ["chain", "--probe-code-sha", "9" * 64], timeout=120)
    assert rc == 0
    assert [c[1] for c in env["ops"].names("load")] == [PICK1, PICK2, PICK2, PICK1, PICK1]
    assert len({c[2] for c in env["ops"].names("load")}) == 5
    rl = env["out"] / "reload" / f"{PICK1}.reload.opencode_python.L0.pilot.a1.jsonl"
    assert len(rl.read_text().splitlines()) == 5
    assert len([i for i in invocations(env) if arg(i["argv"], "--out") == str(rl)]) == 1     # pilot == full set: one step
    s2 = json.loads((env["out"] / "s2" / f"{PICK2}.s2.opencode_python.L0.pilot.a1.manifest.json").read_text())
    assert s2["runtime"]["seed_base"] == 2002


# --------------------------------------------------------------------------- barrier
@pytest.mark.parametrize("override,frag", [
    ({"runtime.probe_code_sha256": "x" * 64}, "probe_code_sha256"),
    ({"runtime.scaffold_policy_sha256": "0" * 64}, "scaffold_policy_sha256"),
    ({"runtime.draft_kind": "mtp"}, "draft_kind"),
    ({"runtime.seed_base": 7}, "seed_base"),
    ({"runtime.lang": "go"}, "lang"),
    ({"runtime.scaffold": "opencode-v2-web"}, "scaffold"),
    ({"model": PICK2}, "model"),
    ({"registry.sha256": "b" * 64}, "registry.sha256"),
    ({"worker": {"pid": 5, "create_time": 1.0, "model_path": "m", "registry_sha256": "a" * 64}}, "worker identity"),
    ({"worker": {"pid": "5"}}, "untyped"),
])
def test_first_manifest_mismatch_no_ack_cancel_exit_2(env, override, frag):
    rc = run(env, CHAIN, extra_env={"FAKE_MANIFEST_OVERRIDE": json.dumps(override)})
    assert rc == 2
    sdir = env["out"] / "s1"
    assert not list(sdir.glob("*.ACK"))
    assert list(sdir.glob("*.CANCEL"))
    assert log_has(env, "BARRIER MISMATCH") and any(frag in ln for ln in env["lines"] if "MISMATCH" in ln)
    assert not list(sdir.glob("*.jsonl"))                         # nothing generated
    assert len(invocations(env)) == 1


def test_barrier_acks_before_item_one(env):
    run(env, PILOT)
    sdir = env["out"] / "pilot"
    assert list(sdir.glob("*.ACK")) and not list(sdir.glob("*.CANCEL"))


def _until(pred, timeout=30.0):
    deadline = time.time() + timeout
    while not pred() and time.time() < deadline:
        time.sleep(0.02)
    return pred()


def test_missing_manifest_is_alarm_only_until_stop(env):
    """P288: event-driven (was a 1.2 s sleep); the STOP lands only after the alarm, whatever the box load."""
    stop = env["out"] / "STOP"
    cancel_seen = []

    def helper():
        _until(lambda: log_has(env, "ALARM manifest missing"))
        cancel_seen.append(bool(list((env["out"] / "pilot").glob("*.CANCEL"))))
        stop.write_text("")
    rc = run(env, PILOT, behaviour="no_manifest", timers=dict(manifest_alarm_s=0.4), helper=helper)
    assert cancel_seen == [False]
    assert log_has(env, "ALARM manifest missing")
    assert rc == 3


@pytest.mark.parametrize("linger", ["0", "0.5"])
def test_p308_stop_before_the_first_manifest_is_a_stop_not_a_barrier_abort(env, linger):
    """P308 (found by the P288 repro, 10/48 under 12-way load): a probe cancelled before its first manifest writes an
    abort manifest (transport_abort) and then exits; a supervise poll in between must not read it as a first-manifest
    barrier mismatch (CHAIN ABORT rc 2) - the STOP is honoured (rc 3). linger=0.5 makes the window deterministic."""
    stop = env["out"] / "STOP"

    def helper():
        _until(lambda: log_has(env, "ALARM manifest missing"))
        stop.write_text("")
    rc = run(env, PILOT, behaviour="no_manifest", timers=dict(manifest_alarm_s=0.4), helper=helper,
             extra_env={"FAKE_ABORT_LINGER_S": linger})
    assert not log_has(env, "BARRIER MISMATCH")
    assert rc == 3


# --------------------------------------------------------------------------- idle predicate / cancellation
def _stop_after(env, delay, check):
    def helper():
        time.sleep(delay)
        check()
        (env["out"] / "STOP").write_text("")
    return helper


@pytest.mark.parametrize("behaviour,metrics", [
    ("hang_in_item", {"summary": {"in_flight": 1}}),                         # busy never cancels
    ("hang_in_item", None),                                                  # unreadable metrics never counts
    ("stale_heartbeat_growing_events", {"summary": {"in_flight": 0}}),       # stale heartbeat, growing events
])
def test_no_automatic_cancel_then_stop_cancels_exit_3(env, behaviour, metrics):
    env["ops"].metrics = metrics
    seen = []
    helper = _stop_after(env, 1.5, lambda: seen.append(list((env["out"] / "pilot").glob("*.CANCEL"))))
    rc = run(env, PILOT, behaviour=behaviour, helper=helper)
    assert seen == [[]]
    assert rc == 3
    sdir = env["out"] / "pilot"
    stopped = list((sdir / "stopped").glob("*"))
    assert len(stopped) == 1 and any(f.name.endswith(".CANCEL") for f in stopped[0].iterdir())
    assert (next(f for f in stopped[0].iterdir() if f.name.endswith(".CANCEL"))).read_text().strip() == "STOP"
    assert chain_json(env)["restarts"] == [] and chain_json(env)["stop"]["where"] == "leg"
    assert not [c for c in env["ops"].calls if c[0] == "load"][1:]                  # no restart consumed


def test_idle_cancel_archive_restart_validates_block(env):
    rc = run(env, CHAIN, plan=["normal", "normal", "hang_in_item", "normal"])
    assert rc == 0
    cj = chain_json(env)
    assert len(cj["restarts"]) == 1
    arch = Path(cj["restarts"][0]["archive"])
    names = sorted(f.name for f in arch.iterdir())
    # block = both legs archived (the completed python leg too), every attempt: rows/manifest/log/attempt.json/cancel/ack
    # (P371 A8: each invocation has its own `<stem>.L<leg>.<phase>.a<n>.*` files)
    for lang in ("python", "go"):
        stem = f"{PICK1}.s1.opencode_{lang}"
        if lang == "python":
            assert any(n.startswith(stem + ".L0.pilot.a1") and n.endswith(".jsonl") for n in names)   # completed legs too
            assert any(n.startswith(stem + ".L0.full.a2") and n.endswith(".jsonl") for n in names)
        assert any(n.startswith(stem + ".L") and n.endswith(".manifest.json") for n in names)
        assert any(n.startswith(stem + ".L") and n.endswith(".log") for n in names)
        assert any(n.startswith(stem + ".L") and n.endswith(".json") and not n.endswith(".manifest.json") for n in names)
    assert any(n.endswith(".CANCEL") for n in names) and any(n.endswith(".ACK") for n in names)
    assert arch.parent.name == "incomplete" and arch.name.startswith(PICK1 + ".")
    # fresh instance, rerun from the first leg incl. the pilot step, same items and seeds
    loads = [c for c in env["ops"].calls if c[0] == "load"]
    assert [c[1] for c in loads] == [PICK1, PICK1, PICK2] and len({c[2] for c in loads}) == 3
    seq = [c[0] for c in env["ops"].calls]
    assert seq.index("unload") < [i for i, n in enumerate(seq) if n == "load"][1]
    inv = [x["argv"] for x in invocations(env)]
    assert arg(inv[3], "--limit") == "5" and arg(inv[3], "--items") == arg(inv[0], "--items")
    assert arg(inv[3], "--seed-base") == arg(inv[0], "--seed-base")
    assert arg(inv[3], "--cancel-file") != arg(inv[0], "--cancel-file")                # unique per attempt
    for lang in ("python", "go"):
        rows = sorted((env["out"] / "s1").glob(f"{PICK1}.s1.opencode_{lang}.L*.jsonl"))
        assert sum(len(f.read_text().splitlines()) for f in rows) == 6                 # the rerun's files only (disjoint)
    assert log_has(env, "CANCEL file written (idle)") and log_has(env, "T_coop=")
    w1 = json.loads((env["out"] / "s1" / f"{PICK1}.s1.opencode_python.L0.pilot.a3.manifest.json").read_text())["worker"]
    assert w1["pid"] == 1002                                                             # the restarted instance


def test_second_incomplete_in_a_block_exits_2(env):
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["abort_after_n"],
             extra_env={"FAKE_N": "1"})
    assert rc == 2
    cj = chain_json(env)
    assert len(cj["restarts"]) == 1
    assert log_has(env, "incomplete twice")
    assert len(env["ops"].names("load")) == 2


def test_probe_rc_nonzero_after_all_rows_is_incomplete(env):
    # abort_after_n with N=5 on the 5-item reload block: rows complete, but rc != 0 and manifest aborted
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["abort_after_n", "normal"],
             extra_env={"FAKE_N": "5"})
    assert rc == 0
    assert log_has(env, "rc_nonzero") and log_has(env, "manifest_abort")
    assert len(chain_json(env)["restarts"]) == 1


# --------------------------------------------------------------------------- escalation
def test_escalation_sigterm_then_restart(env):
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel", "normal"],
             extra_env={"FAKE_PROBE_ACK_WAIT": "30"})
    assert rc == 0
    assert log_has(env, "CANCEL file written (idle)") and log_has(env, "ESCALATE SIGTERM")
    assert not log_has(env, "ESCALATE SIGKILL")
    first = chain_json(env)["attempts"][0]
    assert first["rc"] == 143 and first["cleanup_status"]["uncertain"] is False


def test_escalation_sigkill_leaves_no_cleanup_status_restart_refused(env):
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel"],
             extra_env={"FAKE_IGNORE_TERM": "1"})
    assert rc == 2
    assert log_has(env, "ESCALATE SIGTERM") and log_has(env, "ESCALATE SIGKILL")
    assert log_has(env, "restart refused") and log_has(env, "LEFTOVER (listed, not killed)")
    assert env["ops"].leftover_calls and chain_json(env)["restarts"] == []
    assert chain_json(env)["attempts"][0]["rc"] == -signal.SIGKILL


def test_escalation_held_while_activity_resumed(env):
    state = {"busy": False}
    env["ops"].metrics = lambda: {"summary": {"in_flight": 1 if state["busy"] else 0}}

    def helper():
        wait_for(lambda: log_has(env, "CANCEL file written (idle)"))
        state["busy"] = True
        time.sleep(0.9)
        state["busy"] = False
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel", "normal"],
             helper=helper, extra_env={"FAKE_PROBE_ACK_WAIT": "30"})
    held = [ln for ln in env["lines"] if "ESCALATION HELD" in ln]
    assert len(held) >= 2
    first_held = next(i for i, ln in enumerate(env["lines"]) if "ESCALATION HELD" in ln)
    sigterm = next(i for i, ln in enumerate(env["lines"]) if "ESCALATE SIGTERM" in ln)
    assert first_held < sigterm
    assert rc == 0


def test_escalation_unreadable_metrics_sends_no_signal_exit_2(env):
    state = {"bad": False}
    env["ops"].metrics = lambda: None if state["bad"] else {"summary": {"in_flight": 0}}

    def helper():
        wait_for(lambda: log_has(env, "CANCEL file written (idle)"))
        state["bad"] = True
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel", "normal"], helper=helper,
             extra_env={"FAKE_PROBE_ACK_WAIT": "30"})
    assert rc == 2
    assert not log_has(env, "ESCALATE SIGTERM") and log_has(env, "no signal sent")
    assert env["ops"].leftover_calls


def test_escalation_worker_identity_drift_sends_no_signal_exit_2(env):
    orig = env["ops"].worker_ident

    def drifting(model):
        r = orig(model)
        if r and log_has(env, "CANCEL file written (idle)"):
            return {"pid": r["pid"] + 500, "create_time": r["create_time"]}
        return r
    env["ops"].worker_ident = drifting
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel", "normal"],
             extra_env={"FAKE_PROBE_ACK_WAIT": "30"})
    assert rc == 2
    assert not log_has(env, "ESCALATE SIGTERM") and log_has(env, "no signal sent")


def test_escalation_held_when_heartbeat_activity_resumed(env):
    def helper():
        wait_for(lambda: log_has(env, "CANCEL file written (idle)"))
        logf = next((env["out"] / "reload").glob("*.a1.log"))
        for k in range(12):
            with logf.open("a") as f:
                f.write(json.dumps({"m62_watch": {"requests_completed": 10 + k, "last_prompt_tokens": 1}, "elapsed_s": k}) + "\n")
            time.sleep(0.08)
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["ignore_cancel", "normal"], helper=helper,
             extra_env={"FAKE_PROBE_ACK_WAIT": "30"})
    assert log_has(env, "ESCALATION HELD") and any("heartbeat" in ln for ln in env["lines"] if "HELD" in ln)
    assert rc == 0


# --------------------------------------------------------------------------- restart eligibility
@pytest.mark.parametrize("extra,metrics,frag", [
    ({"FAKE_CLEANUP_UNCERTAIN": "1"}, None, "cleanup uncertain"),
    ({}, {"summary": {"in_flight": 2}}, "worker health"),
    ({}, "unreadable", "worker health"),
])
def test_restart_refused_lists_and_kills_nothing(env, extra, metrics, frag):
    if metrics == "unreadable":
        env["ops"].metrics = None
    elif metrics is not None:
        env["ops"].metrics = metrics
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["abort_after_n"], extra_env=extra)
    assert rc == 2
    assert log_has(env, "restart refused") and any(frag in ln for ln in env["lines"] if "restart refused" in ln)
    assert log_has(env, "LEFTOVER (listed, not killed)")
    assert env["ops"].leftover_calls[0][0] == [str(env["ops"].tmpdir)]
    assert not (env["out"] / "reload" / "incomplete").exists()
    assert len(env["ops"].names("load")) == 1                    # no restart


def test_restart_refused_when_worker_identity_changed(env):
    orig = env["ops"].worker_ident

    def drifting(model):
        r = orig(model)
        return {"pid": r["pid"] + 500, "create_time": r["create_time"]} if r and invocations(env) else r
    env["ops"].worker_ident = drifting
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["abort_after_n"])
    assert rc == 2 and log_has(env, "identity changed")


# --------------------------------------------------------------------------- STOP
def test_stop_during_pilot_exit_3_archives_under_stopped(env):
    synced = {}

    def helper():
        # S23-P14: wait for the pilot to be launched and in its item (manifest ACK), never a fixed delay — a STOP written
        # before the launch takes the "STOP present at start" path and archives nothing (the full-suite failure under load).
        # The results are asserted in the test body (an assert in this thread would only warn).
        synced["launched"] = wait_for(lambda: len(invocations(env)) == 1)
        synced["in_item"] = wait_for(lambda: list((env["out"] / "pilot").glob("*.a1.ACK")))
        (env["out"] / "STOP").write_text("")
    rc = run(env, PILOT, behaviour="hang_in_item", helper=helper)
    assert synced == {"launched": True, "in_item": True}, synced
    assert rc == 3
    stopped = list((env["out"] / "pilot" / "stopped").glob("*"))
    assert len(stopped) == 1 and stopped[0].name.startswith(f"{PICK1}.pilot.opencode_python.")
    assert chain_json(env)["restarts"] == [] and len(env["ops"].names("load")) == 1
    assert env["ops"].names("stop_stack")


def test_stop_during_full_leg(env):
    def helper():
        wait_for(lambda: len(invocations(env)) == 2)
        wait_for(lambda: list((env["out"] / "s1").glob("*.a2.ACK")))
        (env["out"] / "STOP").write_text("")
    rc = run(env, CHAIN, plan=["normal", "hang_in_item"], helper=helper)
    assert rc == 3
    assert len(invocations(env)) == 2                                  # no further launches
    assert list((env["out"] / "s1" / "stopped").glob("*"))
    assert chain_json(env)["restarts"] == []


def test_stop_during_restart_preparation(env):
    def hook():
        if len(env["ops"].names("unload")) == 1:
            (env["out"] / "STOP").write_text("")
    env["ops"].on_unload = hook
    rc = run(env, ["chain", "reload", "--probe-code-sha", "9" * 64], plan=["abort_after_n", "normal"])
    assert rc == 3
    assert len(env["ops"].names("load")) == 1 and len(invocations(env)) == 1
    assert chain_json(env)["stop"]["where"] == "restart preparation"


def test_stop_at_block_boundary(env):
    def hook():
        (env["out"] / "STOP").write_text("")
    env["ops"].on_unload = hook
    rc = run(env, CHAIN)
    assert rc == 3
    assert len(env["ops"].names("load")) == 1 and len(invocations(env)) == 3
    assert chain_json(env)["stop"]["where"] == "block boundary"


def test_stop_present_at_start_launches_nothing(env):
    env["out"].mkdir(parents=True)
    (env["out"] / "STOP").write_text("")
    rc = run(env, PILOT)
    assert rc == 3 and not env["ops"].names("start_router") and not invocations(env)


# --------------------------------------------------------------------------- refusals / exit codes
def test_stale_cancel_file_refuses_spawn(env):
    sdir = env["out"] / "pilot"
    sdir.mkdir(parents=True)
    (sdir / f"{PICK1}.pilot.opencode_python.L0.pilot.a1.CANCEL").write_text("x")
    rc = run(env, PILOT)
    assert rc == 2 and not invocations(env) and log_has(env, "stale cancel/ack")


def test_stale_ack_file_refuses_spawn(env):
    sdir = env["out"] / "pilot"
    sdir.mkdir(parents=True)
    (sdir / f"{PICK1}.pilot.opencode_python.L0.pilot.a1.ACK").write_text("x")
    assert run(env, PILOT) == 2


def test_power_gate_failure_aborts_2(env):
    env["ops"].power = False
    assert run(env, PILOT) == 2 and not invocations(env)
    assert env["ops"].names("stop_stack")


def test_unexpected_error_propagates_and_stack_stops(env):
    def boom():
        raise RuntimeError("boom")
    env["ops"].start_router = boom
    with pytest.raises(RuntimeError):
        run(env, PILOT)
    assert env["ops"].names("stop_stack") and chain_json(env)["status"] == "crashed"


# --------------------------------------------------------------------------- watcher
def test_watcher_fields_and_correction(env):
    # slow items so several ticks occur; a tiny --pred-s makes ETA/prediction exceed 1.5
    env["ops"].extra_env.update(FAKE_ITEM_S="0.4", FAKE_HB_S="0.1")
    rc = run(env, PILOT + ["--pred-s", f"python:{PICK1}=0.01"], timers=dict(watch_s=0.25))
    assert rc == 0
    watch = [ln for ln in env["lines"] if " WATCH " in ln]
    assert len(watch) >= 2
    w = [ln for ln in watch if "/5 passed=" in ln and "kinds={'ok'" in ln][-1]
    for frag in ("a1:", "/5 passed=", "mean=", "eta=", "pred=", "ratio=", "kinds=", "conv=", "out_tok_p50/p90/max=",
                 "budget_hits=", "adapter=140W 28V batt=80%", "free_mem_mb=12345", "hb_age=", "hb="):
        assert frag in w, frag
    assert any("CORRECTION?" in ln for ln in watch)
    assert any('"requests_completed": 3' in ln for ln in watch)


def test_watcher_default_prediction_is_pilot_mean_and_no_false_correction(env):
    env["ops"].extra_env.update(FAKE_ITEM_S="0.3")
    rc = run(env, PILOT, timers=dict(watch_s=0.2))
    assert rc == 0
    ticks = [ln for ln in env["lines"] if " WATCH " in ln and "5/5" in ln]
    # with 5 rows the prediction is the pilot mean itself: ratio 1.00, no CORRECTION?
    assert not ticks or all("CORRECTION?" not in ln for ln in ticks)


def test_watcher_alarm_past_threshold(env, monkeypatch):
    monkeypatch.setattr(co, "alarm_s", lambda n, m, mx: 0.05)
    env["ops"].extra_env.update(FAKE_ITEM_S="0.3")
    assert run(env, PILOT, timers=dict(watch_s=0.2)) == 0
    assert any("ALARM elapsed=" in ln for ln in env["lines"])


def test_watcher_flags_transport_abort_lines(env):
    def helper():
        wait_for(lambda: list((env["out"] / "pilot").glob("*.a1.log")))
        time.sleep(0.3)
        with next((env["out"] / "pilot").glob("*.a1.log")).open("a") as f:
            f.write("TransportAbort: injected\n")
        assert wait_for(lambda: any("CORRECTION?" in ln for ln in env["lines"] if " WATCH " in ln), 10)
        (env["out"] / "STOP").write_text("")
    rc = run(env, PILOT, behaviour="hang_in_item", timers=dict(watch_s=0.1), helper=helper)
    assert rc == 3


# --------------------------------------------------------------------------- inject driver
RI = _load("run_inject")


STUB_PROBE = """
import sys, os, json
a = sys.argv[1:]
out = a[a.index("--out") + 1]
open(os.environ["STUB_LOG"], "a").write(json.dumps(a) + "\\n")
open(out, "w").write(json.dumps({"id": "x"}) + "\\n")
sys.exit(int(os.environ.get("STUB_PROBE_RC", "0")))
"""

STUB_VERIFY = """
import sys, os, json, glob
d = sys.argv[sys.argv.index("--run") + 1]
script = json.load(open(os.environ["STUB_SCRIPT"]))
n = int(open(os.environ["STUB_COUNT"]).read()) if os.path.exists(os.environ["STUB_COUNT"]) else 0
open(os.environ["STUB_COUNT"], "w").write(str(n + 1))
rc, lines = script[min(n, len(script) - 1)]
files = sorted(os.path.basename(f)[:-6] for f in glob.glob(d + "/*.jsonl"))
for f in files:
    print(f + " " + lines.get(f.split(".")[0] + "." + f.split(".")[1], lines.get("*", "PASS")))
sys.exit(rc)
"""


def _inject_env(env, tmp_path, script, probe_rc="0"):
    probe = tmp_path / "stub_probe.py"
    probe.write_text(STUB_PROBE)
    ver = tmp_path / "stub_verify.py"
    ver.write_text(STUB_VERIFY)
    (tmp_path / "script.json").write_text(json.dumps(script))
    env["ops"].extra_env.update(STUB_LOG=str(tmp_path / "probe.log"), STUB_SCRIPT=str(tmp_path / "script.json"),
                                STUB_COUNT=str(tmp_path / "count"), STUB_PROBE_RC=probe_rc)
    return ["--probe", str(probe), "--verify", str(ver), "--python", sys.executable, "--universe", str(env["uni"]),
            "--out-dir", str(tmp_path / "m62inject"), "--min-free-mb", "1"]


def _run_inject(env, args):
    return RI.main(args, ops=env["ops"], log_out=env["lines"].append)


def _probe_args(tmp_path):
    return [json.loads(x) for x in (tmp_path / "probe.log").read_text().splitlines()]


def test_inject_items_distinct_seeded_python_one_per_kind():
    names = R.load_universe()
    items = RI.pick_items(names)
    # S27 §4.5: + the interrupt positive, on the stall item (the three-kind draw unchanged)
    assert list(items) == ["stall", "loop", "alloc", "interrupt"] and len(set(items.values())) == 3
    assert items["interrupt"] == items["stall"]
    assert all(i in names["python"] for i in items.values())
    assert items == RI.pick_items(names)                          # deterministic draw


def test_inject_happy_path_three_legs_final_suite_unload_stop(env, tmp_path):
    args = _inject_env(env, tmp_path, [[0, {"*": "PASS"}]])
    rc = _run_inject(env, args)
    assert rc == 0
    legs = _probe_args(tmp_path)
    assert len(legs) == 4                                          # S27 §4.5: + the interrupt positive
    assert [x[x.index("--tg1-inject") + 1] for x in legs] == ["stall", "loop", "alloc", "interrupt"]
    for x, n in zip(legs, (1, 1, 1, 1)):
        assert x[x.index("--seed-base") + 1] == "1001" and x[x.index("--out") + 1].endswith(f".attempt{n}.jsonl")
        assert "--limit" not in x and x[x.index("--scaffold") + 1] == "opencode-v2-web-tg1"
        assert x[x.index("--expect-items") + 1] == "python/" + x[x.index("--items") + 1]
    names = [c[0] for c in env["ops"].calls]
    assert names[-2:] == ["unload", "stop_stack"] and "a4_gate" in names
    assert env["ops"].names("load")[0][1] == PICK1
    assert str(tmp_path / "m62inject") in legs[0][legs[0].index("--out") + 1]


def test_inject_retry_on_not_observed_uses_next_seed_same_item(env, tmp_path):
    # leg 1: not_observed (rc 4) -> retried with seed 2002 on the same item; then PASS everywhere
    script = [[4, {"stall.attempt1": "not_observed:x"}], [0, {"*": "PASS"}]]
    args = _inject_env(env, tmp_path, script)
    rc = _run_inject(env, args)
    legs = _probe_args(tmp_path)
    assert [x[x.index("--tg1-inject") + 1] for x in legs][:2] == ["stall", "stall"]
    assert [x[x.index("--seed-base") + 1] for x in legs][:2] == ["1001", "2002"]
    assert legs[0][legs[0].index("--items") + 1] == legs[1][legs[1].index("--items") + 1]
    assert rc == 0


def test_inject_three_misses_is_a_build_finding_rc_4(env, tmp_path):
    args = _inject_env(env, tmp_path, [[4, {"*": "competing_trigger:T"}]])
    assert _run_inject(env, args) == 4
    legs = _probe_args(tmp_path)
    assert [x[x.index("--seed-base") + 1] for x in legs] == ["1001", "2002", "3003"]
    assert log_has(env, "BUILD FINDING") and env["ops"].names("stop_stack")


def test_inject_fail_verdict_stops_driver_rc_1(env, tmp_path):
    args = _inject_env(env, tmp_path, [[1, {"*": "FAIL:sha mismatch"}]])
    assert _run_inject(env, args) == 1
    assert len(_probe_args(tmp_path)) == 1 and env["ops"].names("stop_stack")


def test_inject_probe_failure_aborts_2_no_verify(env, tmp_path):
    args = _inject_env(env, tmp_path, [[0, {"*": "PASS"}]], probe_rc="3")
    assert _run_inject(env, args) == 2
    assert not (tmp_path / "count").exists()
    assert log_has(env, "transport failure aborts")


def test_inject_prechecks_memory_and_idle_worker(env, tmp_path):
    args = _inject_env(env, tmp_path, [[0, {"*": "PASS"}]])
    env["ops"].metrics = {"summary": {"in_flight": 1}}
    assert _run_inject(env, args) == 2 and not (tmp_path / "probe.log").exists()
    args2 = args[:-1] + ["999999999"]
    env["ops"].metrics = {"summary": {"in_flight": 0}}
    assert _run_inject(env, args2) == 2


def test_inject_final_suite_failure_propagates(env, tmp_path):
    script = [[0, {"*": "PASS"}], [0, {"*": "PASS"}], [0, {"*": "PASS"}], [4, {"*": "PASS"}]]
    args = _inject_env(env, tmp_path, script)
    assert _run_inject(env, args) == 4


# --------------------------------------------------------------------------- drive scripts
def _drive(tmp_path, script, extra_env, args):
    import subprocess
    cfgdir = tmp_path / "xdg" / "mlx_local_stack"
    cfgdir.mkdir(parents=True)
    (cfgdir / "config.sh").write_text(f'export STACK_WORKDIR="{tmp_path / "wd"}"\n')
    stub = tmp_path / "py.sh"
    stub.write_text('#!/bin/bash\necho "ran $@"\nexit ${STUB_RC:-0}\n')
    stub.chmod(0o755)
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "xdg"), "C147_PY": str(stub), **extra_env}
    env.pop("STACK_WORKDIR", None)
    return subprocess.run(["bash", str(C147 / script)] + args, env=env, capture_output=True, text=True, timeout=30)


def test_drive_chain_preserves_exit_code_and_writes_rc(tmp_path):
    r = _drive(tmp_path, "drive_chain.sh", {"STUB_RC": "3"}, ["pilot"])
    assert r.returncode == 3
    assert (tmp_path / "wd/c147/chain.rc").read_text().strip() == "3"
    assert "ran" in (tmp_path / "wd/c147/chain.out").read_text() and "run_tg1_chain.py pilot" in (tmp_path / "wd/c147/chain.out").read_text()


def test_drive_inject_preserves_exit_code_and_writes_rc(tmp_path):
    r = _drive(tmp_path, "drive_inject.sh", {"STUB_RC": "4"}, [])
    assert r.returncode == 4 and (tmp_path / "wd/m62/inject/inject.rc").read_text().strip() == "4"


@pytest.mark.parametrize("name", ["drive_chain.sh", "drive_inject.sh", "run_tg1_chain.py", "run_inject.py", "fake_probe.py",
                                  "README.md"])
def test_no_masked_failures_no_home_paths(name):
    text = (C147 / name).read_text()
    assert "|| true" not in text and "pgrep -f" not in text
    for bad in ("/Users/", "/home/"):
        assert bad not in text
    if name.endswith(".sh"):
        import subprocess
        assert subprocess.run(["bash", "-n", str(C147 / name)]).returncode == 0


# --------------------------------------------------------------------------- Q1 foreign listener, real ChainOps
def _real_ops_with_foreign_listener(tmp_path):
    sent, calls = [], []

    def sh(cmd, **kw):
        calls.append(cmd)
        s = " ".join(cmd) if isinstance(cmd, list) else cmd
        if "pmset -g ac" in s:
            return co.Result(" Wattage = 140W\n Voltage = 28000mV\n")
        if "pmset -g batt" in s:
            return co.Result("\t85%; charging\n")
        if "sweep_orphan" in s:
            return co.Result("no orphaned\n")
        if s.startswith("lsof"):
            return co.Result("p4242\n")
        return co.Result("")
    ov = tmp_path / "ov.yaml"
    ov.write_text("mlx_port: 8091\nmodels:\n" + "".join(f"- name: {m}\n  hf_path: caslca/{m}\n" for m in (PICK1, PICK2)))   # C221: `ops.overlay` is the served registry
    lines = []
    ops = co.ChainOps(REPO, tmp_path, ov, co.RunLog(tmp_path / "RL.md", out=lines.append), sh=sh,
                      http=lambda *a, **k: b"{}", popen=lambda *a, **k: pytest.fail("router must not be spawned"),
                      sleep=lambda s: None, create_time=lambda p: 1.0, kill=lambda p, s: sent.append((p, s)),
                      killpg=lambda p, s: sent.append((p, s)))
    return ops, sent, calls, lines


def test_chain_runner_foreign_listener_refused_nothing_torn_down(env, tmp_path):
    ops, sent, calls, lines = _real_ops_with_foreign_listener(tmp_path)
    rc = R.main(PILOT + ["--probe", str(C147 / "fake_probe.py"), "--python", sys.executable, "--out-root",
                         str(env["out"]), "--universe", str(env["uni"]), "--frozen-prompt-date", EPOCH_DATE],
               ops=ops, timers=R.Timers(**TIMERS), log_out=lines.append)
    assert rc == 2 and sent == []
    assert not any("stack_stop" in " ".join(c) for c in calls if isinstance(c, list))
    assert any("NOTHING" in ln for ln in lines)


def test_inject_driver_foreign_listener_refused_nothing_torn_down(env, tmp_path):
    ops, sent, calls, lines = _real_ops_with_foreign_listener(tmp_path)
    rc = RI.main(["--universe", str(env["uni"]), "--out-dir", str(tmp_path / "inj")], ops=ops, log_out=lines.append)
    assert rc == 2 and sent == []
    assert not any("stack_stop" in " ".join(c) for c in calls if isinstance(c, list))


# --------------------------------------------------------------------------- Q3 receipt / Q4 pinning
def test_receipt_shape_from_fake_probe_abort_is_top_level(env, tmp_path):
    out = tmp_path / "x.jsonl"
    FP.write_leg(out, PICK1, "python", 1001, ["python/a"], {"pid": 1, "create_time": 1.0, "model_path": "m",
                                                          "registry_sha256": "a" * 64}, tmp_path)
    man = json.loads(out.with_suffix(".manifest.json").read_text())
    cs = R.receipt_from_manifest(man)
    assert set(cs) == {"survivors", "containers_remaining", "uncertain", "orphans_unattributed"}
    assert R.receipt_from_manifest({"transport_abort": {"cleanup_status": cs}}) is None     # one location only


def _chain_for(env):
    a = R.parse_args(PILOT)
    return R.Chain(a, env["ops"], R.Timers(**TIMERS), lambda m: env["lines"].append(m), R.load_universe(str(env["uni"])),
                   env["out"])


def test_check_restart_eligible_against_real_probe_manifest(env):
    fx = REPO / "benchmark/bench/tests/fixtures/c147_cancel_manifest.json"
    if not fx.exists():
        pytest.skip("real probe-produced fixture c147_cancel_manifest.json is not present yet (probe worker saves it)")
    man = json.loads(fx.read_text())
    ch = _chain_for(env)
    ops = env["ops"]
    ops.load(PICK1)
    block = {"worker": {"pid": ops.ident["pid"], "create_time": ops.ident["create_time"]}}
    att = {"cleanup_status": R.receipt_from_manifest(man)}
    assert att["cleanup_status"] is not None
    ch.check_restart_eligible(att, {"model": PICK1}, block)           # clean receipt authorises the restart


def test_pin_from_null_is_a_value_absent_key_raises(env, tmp_path):
    from bench import chain_ops as _co
    out = tmp_path / "y.jsonl"
    worker = {"pid": 1, "create_time": 1.0, "model_path": "m", "registry_sha256": "a" * 64}
    FP.write_leg(out, PICK1, "python", 1001, ["python/a"], worker, tmp_path)
    man = json.loads(out.with_suffix(".manifest.json").read_text())
    assert man["runtime"]["agent_system_sha256"] is None                         # real default carrier shape
    ch = _chain_for(env)
    ch.pin_from({"out": str(out)})                                               # null pins as a value
    assert "agent_system_sha256" in ch.pinned and ch.pinned["agent_system_sha256"] is None
    assert ch.pinned["serving_path"] == FP.SERVING and ch.pinned["opencode_exe_sha256"] == "e" * 64
    mp = out.with_suffix(".manifest.json")
    man["runtime"].pop("agent_system_sha256")
    mp.write_text(json.dumps(man))
    with pytest.raises(_co.ChainAbort, match="agent_system_sha256"):
        _chain_for(env).pin_from({"out": str(out)})


def test_real_shape_null_identity_pilot_to_full_pins_and_validates(env):
    assert run(env, CHAIN) == 0
    assert "agent_system_sha256" in chain_json(env)["pinned"] and chain_json(env)["pinned"]["agent_system_sha256"] is None


# --------------------------------------------------------------------------- Q21 mandatory identities, three points
MANDATORY = ["scaffold_policy_sha256", "probe_code_sha256", "opencode_exe_sha256", "opencode_bench_config_sha256",
             "carrier_source_sha256", "universe_sha256", "polyglot_sha", "opencode_version"]


def _bad_values(field):
    return [None, "ABSENT", "xyz" if field != "opencode_version" else "  "]


@pytest.mark.parametrize("field", MANDATORY)
@pytest.mark.parametrize("which", [0, 1, 2])
def test_mandatory_identity_enforced_at_pin_validate_and_barrier(env, tmp_path, field, which):
    from bench import chain_ops as _co
    val = _bad_values(field)[which]
    worker = {"pid": 1, "create_time": 1.0, "model_path": "m", "registry_sha256": "a" * 64}
    out = tmp_path / "q.jsonl"
    FP.write_leg(out, PICK1, "python", 1001, ["python/a"], worker, tmp_path)
    mp = out.with_suffix(".manifest.json")
    man = json.loads(mp.read_text())
    slot = man["runtime"]["policy"] if field in _co.POLICY_HELD else man["runtime"]     # P276: real layout
    if val == "ABSENT":
        slot.pop(field)
    else:
        slot[field] = val
    mp.write_text(json.dumps(man))
    assert f"runtime_{field}" in _co.malformed_identity(man)
    # 1. pin_from
    with pytest.raises(_co.ChainAbort, match=field):
        _chain_for(env).pin_from({"out": str(out)})
    # 2. validate_leg
    pinned = {"scaffold_policy_sha256": FP.CAMPAIGN, "probe_code_sha256": "9" * 64}
    leg = dict(session="s", model=PICK1, lang="python", seed_base=1001, expected_ids=["python/a"], out=str(out), rc=0)
    assert any(w.startswith(f"runtime_{field}_invalid") for w in _co.validate_leg(leg, pinned, tmp_path))
    # 3. first-manifest barrier
    ch = _chain_for(env)
    block = {"worker": {"pid": 1, "create_time": 1.0}, "manifest_worker": None}
    why = ch.verify_manifest(man, dict(model=PICK1, lang="python", seed_base=1001), block)
    assert f"runtime_{field}_invalid" in why


@pytest.mark.parametrize("mut,name", [("serving_none", "serving_path"), ("serving_str", "serving_path"),
                                       ("registry_bad", "registry_sha256")])
def test_serving_path_and_registry_mandatory_at_three_points(env, tmp_path, mut, name):
    from bench import chain_ops as _co
    worker = {"pid": 1, "create_time": 1.0, "model_path": "m", "registry_sha256": "a" * 64}
    out = tmp_path / "q.jsonl"
    FP.write_leg(out, PICK1, "python", 1001, ["python/a"], worker, tmp_path)
    mp = out.with_suffix(".manifest.json")
    man = json.loads(mp.read_text())
    if mut == "serving_none":
        man["git"]["serving_path"] = None
    elif mut == "serving_str":
        man["git"]["serving_path"] = "sp1"
    else:
        man["registry"]["sha256"] = "nothex"
    mp.write_text(json.dumps(man))
    with pytest.raises(_co.ChainAbort):
        _chain_for(env).pin_from({"out": str(out)})
    pinned = {"scaffold_policy_sha256": FP.CAMPAIGN, "probe_code_sha256": "9" * 64}
    leg = dict(session="s", model=PICK1, lang="python", seed_base=1001, expected_ids=["python/a"], out=str(out), rc=0)
    assert any(w.startswith(f"{name}_invalid") for w in _co.validate_leg(leg, pinned, tmp_path))
    why = _chain_for(env).verify_manifest(man, dict(model=PICK1, lang="python", seed_base=1001),
                                          {"worker": {"pid": 1, "create_time": 1.0}, "manifest_worker": None})
    assert f"{name}_invalid" in why


def test_null_agent_system_sha_still_valid_everywhere(env, tmp_path):
    from bench import chain_ops as _co
    worker = {"pid": 1, "create_time": 1.0, "model_path": "m", "registry_sha256": "a" * 64}
    out = tmp_path / "q.jsonl"
    FP.write_leg(out, PICK1, "python", 1001, ["python/a"], worker, tmp_path)
    man = json.loads(out.with_suffix(".manifest.json").read_text())
    assert man["runtime"]["agent_system_sha256"] is None and _co.malformed_identity(man) == []
    man["runtime"]["agent_system_sha256"] = "nothex"
    # the composite no longer matches the changed field either (P311-lite recomputes it from the manifest's own fields)
    assert _co.malformed_identity(man) == ["runtime_agent_system_sha256", "runtime_generation_identity_sha256_inconsistent"]


def test_clean_exit_without_a_receipt_is_restart_eligible_and_nothing_else_is(env):
    # P276b: the real probe writes `cleanup_status` only on an abort; rc 0 is reachable only after a completed,
    # certain cleanup (an uncertain one raises -> nonzero exit with a top-level receipt)
    from bench import chain_ops as _co
    ch = _chain_for(env)
    ops = env["ops"]
    ops.load(PICK1)
    block = {"worker": {"pid": ops.ident["pid"], "create_time": ops.ident["create_time"]}}
    clean = {"cleanup_status": None, "rc": 0, "outcome": "exited", "transport_abort": None}
    ch.check_restart_eligible(clean, {"model": PICK1}, block)
    for bad in (dict(clean, rc=1), dict(clean, outcome="cancelled"), dict(clean, transport_abort={"error": "x"})):
        with pytest.raises(_co.ChainAbort, match="no cleanup_status"):
            ch.check_restart_eligible(bad, {"model": PICK1}, block)


# --------------------------------------------------------------------------- P340
def test_p340_off_arm_with_an_explicit_out_root_keeps_a4_logs_and_tmp_there(tmp_path):
    """P340: an OFF chain with its own --out-root must not write A4 logs / router TMPDIR into P223's c147/ dir."""
    wd = tmp_path / "wd"
    out = wd / "c144-base"
    ops = R.make_ops("off", wd, out, "overlay.yaml", log=lambda m: None)
    assert ops.a4_log_dir == out and ops.tmpdir == out / "tmp"


def test_p340_off_arm_default_out_root_is_unchanged(tmp_path):
    wd = tmp_path / "wd"
    ops = R.make_ops("off", wd, wd / "c147", "overlay.yaml", log=lambda m: None)
    assert ops.a4_log_dir == wd / "c147" and ops.tmpdir == wd / "c147" / "tmp"


def test_p340_on_arm_unchanged(tmp_path):
    wd = tmp_path / "wd"
    ops = R.make_ops("mtp", wd, wd / "m63", "overlay.yaml", log=lambda m: None)
    assert ops.a4_log_dir == wd / "m63" and ops.predictor == "mtp"


def test_p340_relative_out_root_is_made_absolute_before_ops(tmp_path, monkeypatch):
    """P340 review P1: subprocesses run with cwd=REPO, so a relative out-root must be absolute before ChainOps."""
    wd = tmp_path / "wd"
    elsewhere = tmp_path / "launch"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    a = R.parse_args(["chain", "s1", "--probe-code-sha", "9" * 64, "--out-root", "rel-root"] + MODELS_ARG)
    root = R.resolve_out_root(a, wd)
    assert root.is_absolute() and root == elsewhere / "rel-root"
    ops = R.make_ops("off", wd, root, "overlay.yaml", log=lambda m: None)
    assert ops.a4_log_dir == root and ops.tmpdir.is_absolute()


def test_p340_default_off_smoke_keeps_a4_logs_in_its_smoke_root(tmp_path):
    wd = tmp_path / "wd"
    a = R.parse_args(["chain", "s1", "--probe-code-sha", "9" * 64, "--smoke"] + MODELS_ARG)
    root = R.resolve_out_root(a, wd)
    assert root == wd / "c147-smoke"
    assert R.make_ops("off", wd, root, "overlay.yaml", log=lambda m: None).a4_log_dir == root


def test_p340_a_symlink_alias_of_c147_is_the_default_off_root(tmp_path):
    wd = tmp_path / "wd"
    (wd / "c147").mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(wd / "c147")
    ops = R.make_ops("off", wd, alias, "overlay.yaml", log=lambda m: None)
    assert ops.a4_log_dir == wd / "c147"


# --------------------------------------------------------------------------- P351: a non-tg1 universe (M65 pilot)
P351_POLICY = "7" * 64


def test_p351_universe_forwarded_to_every_probe_step(env):
    rc = run(env, CHAIN)
    assert rc == 0
    inv = [i["argv"] for i in invocations(env)]
    assert len(inv) == 6
    assert all(arg(a, "--universe") == str(env["uni"].resolve()) for a in inv)


def test_p351_no_universe_given_none_forwarded():
    leg = dict(model=PICK1, lang="python", seed_base=1001, out="/o/x.jsonl")
    full = dict(kind="full", names=["a"], limit=None)
    assert "--universe" not in R.build_cmd("/py", "/probe.py", leg, full, "/r.json", "/c", "/k")
    assert arg(R.build_cmd("/py", "/probe.py", leg, full, "/r.json", "/c", "/k", universe="/u.json"),
               "--universe") == "/u.json"


def test_p351_policy_sha_expected_at_barrier_and_validation(env):
    # P362: a supplied --policy-sha is an ASSERTION against what the configured probe's --print-identity derives
    rc = run(env, CHAIN + ["--policy-sha", P351_POLICY],
             extra_env={"FAKE_POLICY_SHA": P351_POLICY, "FAKE_PRINT_POLICY_SHA": P351_POLICY})
    assert rc == 0
    assert chain_json(env)["pinned"]["scaffold_policy_sha256"] == P351_POLICY


def test_p351_policy_sha_mismatch_aborts(env):
    rc = run(env, CHAIN, extra_env={"FAKE_POLICY_SHA": P351_POLICY})
    assert rc == 2
    assert len(invocations(env)) == 1


def test_p351_policy_sha_parse_rules():
    """P362: no default constant, no --universe coupling; the value is only checked for shape."""
    assert R.parse_args(CHAIN).policy_sha is None
    with pytest.raises(SystemExit) as e:
        R.parse_args(CHAIN + ["--policy-sha", "xyz"])                                  # not 64-hex
    assert e.value.code == 2
    assert R.parse_args(CHAIN + ["--policy-sha", P351_POLICY]).policy_sha == P351_POLICY
    assert R.parse_args(CHAIN + ["--policy-sha", P351_POLICY, "--universe", "/u.json"]).policy_sha == P351_POLICY


def test_p351_validate_leg_policy_sha_parameter(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    ids = ["python/alpha"]
    out = tmp_path / "x/s1" / f"{PICK1}.s1.opencode_python.jsonl"
    worker = {"pid": 4242, "create_time": 1700000000.5, "model_path": "caslca/" + PICK1, "registry_sha256": "a" * 64}
    FP.write_leg(out, PICK1, "python", 1001, ids, worker, tmp_path,
                 override={"runtime.scaffold_policy_sha256": P351_POLICY})
    leg = dict(session="s1", model=PICK1, lang="python", seed_base=1001, expected_ids=ids, out=str(out), rc=0)
    pinned = {"scaffold_policy_sha256": P351_POLICY, "probe_code_sha256": "9" * 64, "serving_path": FP.SERVING,
              "registry_sha256": "a" * 64}
    assert co.validate_leg(leg, pinned, tmp_path, policy_sha=P351_POLICY) == []
    assert any(w.startswith("runtime_scaffold_policy_sha256") for w in
               co.validate_leg(leg, pinned, tmp_path, policy_sha="8" * 64))
    assert co.validate_leg(leg, pinned, tmp_path) == []                       # defaults to the pinned (derived) value
    unpinned = {k: v for k, v in pinned.items() if k != "scaffold_policy_sha256"}
    assert any(w.startswith("pinned_incomplete") for w in co.validate_leg(leg, unpinned, tmp_path))


def test_a_timed_out_run_cancels_its_runner_thread_and_kills_its_fake_probes(env):
    before = {t for t in threading.enumerate()}
    with pytest.raises(pytest.fail.Exception, match="did not finish"):
        run(env, CHAIN, timeout=0.05)
    assert env["ops"].cancelled
    deadline = time.time() + 10
    while time.time() < deadline and {t for t in threading.enumerate()} - before:
        time.sleep(0.05)
    assert not ({t for t in threading.enumerate()} - before)           # the runner thread ended (not leaked)
