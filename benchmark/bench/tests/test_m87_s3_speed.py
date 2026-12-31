"""Hermetic tests of `bench.m87_s3_speed` (spec s46 parts B, C 1, C 4): a character-level fake tokenizer and template, a
fake server with a prefix cache, no weights, no ports. One test per behaviour; every check has a seeded case it refuses."""
from __future__ import annotations

import copy
import json
import random
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import m87_s1_served as S1
from bench import m87_s2_served as S2
from bench import m87_s3_speed as M
from bench import s34_carry_over as s34

GB = 1 << 30
SAMPLING = {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0}
ROLE = {"system": 11, "user": 12, "assistant": 13, "tool": 14}
SPECIAL = "<|im_end|>"
SMALL = dict(COLD={"cold16k": 300, "cold240k": 900}, WARM_HISTORY=600, WARM_NEW=150,
             SWITCH_CHATS=(("S32", 200), ("S128", 400), ("S255", 700)), SWITCH_NEW=150, AGENT_PARENT=900,
             AGENT_PARENT_STEP=200, AGENT_SHARED=600, AGENT_FROM=900, AGENT_TO=2300, DECODE_TIMED=16, DECODE_WRITE=4,
             DECODE_AGENT=8, GPU_IDLE_S=0.05, GPU_STEP_S=0.01, FLUSH_TOKENS=120, SWITCH_ROUTE_WAIT_S=0.3,
             RELEASE_WAIT_S=10)
# the worker's memory-report window kinds per way, as the committed stage 2 capacity records hold them
# (benchmark/results/m87/s2/s45/final/capacity-hot{1,2}.json: a parked return compacts and restores, a hot one neither)
WINDOWS = {"cold": ["admission", "prefill", "decode", "retire"], "hot": ["admission", "prefill", "decode", "retire"],
           "parked": ["admission", "compact", "admission", "restore", "admission", "prefill", "decode", "retire"]}


class Tok:
    def encode(self, text):
        return [ord(c) for c in text]

    def decode(self, ids):
        return "".join(chr(i) for i in ids)

    def get_added_vocab(self):
        return {SPECIAL: 1}


def render(msgs, tools, gen, think):
    ids = [1] + ([2] + [ord(c) for c in json.dumps(tools)] if tools else [])
    for m in msgs:
        ids += [ROLE[m["role"]]] + [ord(c) for c in m["content"]] + [4]
    return ids + ([13, 5] if gen else [])


def corpus(planted=False) -> str:
    rng = random.Random(5)
    text = " ".join(rng.choice(S2.WORDS) for _ in range(60_000))
    # planted: quoted every 60 characters, as in our own text: no long window is free of it
    return SPECIAL + SPECIAL.join(text[i: i + 60] for i in range(0, len(text), 60)) if planted else text


@pytest.fixture(autouse=True)
def small(monkeypatch):
    for k, v in SMALL.items():
        monkeypatch.setattr(M, k, v)
    monkeypatch.setattr(S2, "ROUTE_WAIT_S", 0.05)


def freeze(path: Path, planted=False) -> int:
    return M.cmd_freeze(SimpleNamespace(out=str(path)), tokenizer=Tok(), render=render, corpus=corpus(planted),
                        sampling=SAMPLING)


@pytest.fixture
def inputs(tmp_path):
    p = tmp_path / "inputs.json"
    assert freeze(p) == 0
    return p


# ------------------------------------------------------------------------------------------------------------- freeze
def test_freeze_writes_exact_lengths_once_and_the_same_bytes(tmp_path, inputs):
    assert freeze(tmp_path / "b.json") == 0 and (tmp_path / "b.json").read_bytes() == inputs.read_bytes()
    assert freeze(inputs) == 2                                               # never overwritten
    doc, _ = M.load_inputs(inputs)
    sp = doc["speed"]
    assert {c: sp[c]["tokens"] for c in M.COLD} == M.COLD and sp["warm_history"]["tokens"] == M.WARM_HISTORY
    assert sp["warm"]["tokens"] - sp["warm"]["expect_reuse"] == M.WARM_NEW and sp["warm"]["expect_reuse"] > M.WARM_HISTORY - 8
    sw = {r["rid"]: r for r in doc["switch"]["requests"]}
    assert sw["switch/S255/t1"]["tokens"] == 700 and sw["switch/S255/t3"]["tokens"] == 1000
    ob, ways = doc["switch"]["others_between"], doc["switch"]["ways"]
    for chat, _ in M.SWITCH_CHATS:          # every size: an immediate return, one after one other chat, one after two
        assert sorted(v for k, v in ob.items() if k.startswith(f"switch/{chat}/") and v is not None) == [0, 1, 2], chat
    assert ways["2"]["switch/S255/t2"] == ways["1"]["switch/S255/t2"] == "hot" and ways["1"]["switch/S255/t3"] == "parked"
    assert ways["2"]["switch/S128/t3"] == "hot" and ways["1"]["switch/S128/t3"] == "parked"
    assert all(M.body(doc, r)["stream_options"] == {"include_usage": True} for r in M.all_requests(doc))
    subs = [r for r in doc["agents"]["turns"][-1] if r["chat"] != "parent"]
    assert [r["tokens"] for r in subs] == [M.AGENT_TO] * 3 and doc["agents"]["shared_prefix_tokens"] >= M.AGENT_SHARED - 4
    assert all(r["body"]["stream"] and isinstance(r["body"]["seed"], int) for r in M.all_requests(doc))
    planted = tmp_path / "p.json"                                            # a quoted special token is never cut in
    assert freeze(planted, planted=True) == 0 and SPECIAL not in planted.read_text()
    assert json.loads(planted.read_text())["corpus"]["special_token_spellings_blanked"] > 1000
    bad = json.loads(inputs.read_text())
    bad["speed"]["cold16k"]["body"]["seed"] += 1
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(s34.Refused):
        M.load_inputs(tmp_path / "bad.json")


# --------------------------------------------------------------------------------------------------------- fake server
class World:
    def __init__(self, arm, session_max=1, max_hot=2, **fault):
        self.arm, self.apc, self.session_max, self.max_hot, self.f = arm, arm == "apc", session_max, max_hot, fault
        self.log, self.pool, self.hot, self.sent, self.n = "worker started\n", {}, [], [], 0
        self.inflight = self.peak_inflight = 0
        self.lock = threading.Lock()
        self.events, self.pending = [], []                     # sends and resets in order; late log lines


def env_of(w):
    return {"MLX_VLM_CACHE_SESSION_MAX": "1", **S2.APC_ENV} if w.apc else {"MLX_VLM_CACHE_SESSION_MAX": str(w.session_max)}


def factory(w: World):
    class FakeLive:
        def __init__(self, wt, registry, doc, log_path, extra_env):
            self.wt, self.registry = wt, registry
            w.extra_env = extra_env

        def ports_busy(self): return []
        def launch(self): return {"argv": ["fake"], "pid": 100}
        def router_listening(self, t): return True
        def router_ready(self, t): return True
        def descends(self, pid): return True
        def m50(self, entry=None): return {"pid": 100, "config_sha256": s34.sha256_file(self.registry)}
        def router_owner(self): return {"pid": 100, "cwd": str(self.wt), "env": env_of(w)}
        def power(self): return {"wattage_w": w.f.get("watts", 140), "battery_pct": w.f.get("battery", 90)}
        def sleep(self, s): pass
        def stop(self): return {"launch_pids_alive": [], "router_port_free": True}
        def stop_launch(self): return self.stop()
        def log_size(self, p):
            for item in [x for x in w.pending if x[0] <= time.monotonic()]:   # a late line reaches the log
                w.pending.remove(item)
                w.log += item[1]
            return len(w.log)

        def log_window(self, p, a, b): return w.log[a:b]
        def post(self, path, body, timeout): return {}

        def worker_facts(self):
            apc = ["--apc-max-hot", str(w.max_hot), "--apc-memory-limit-gb", "45"] if w.apc else []
            return {"pid": 200, "argv": ["python", "-m", "worker", "--model", f"caslca/{M.MODEL}", *apc], "env": env_of(w)}

        def worker_health(self):
            return {"apc_enabled": w.apc, "tq4_attention": {"route_counts": {"mma": w.n}}}

        def worker_metrics(self):
            m = {"summary": {"in_flight": 0}, "server": {}}
            if w.apc:
                m["server"]["apc"] = {"enabled": True, "serial": {"max_hot": w.max_hot, "memory_limit_bytes": 45 * GB,
                                                                  "hot_count": len(w.hot)}}
            return m

        def cache_reset(self):
            w.pool, w.hot = {}, []
            w.events.append(("reset",))
            return {}

        def stream(self, rid, headers, body, timeout):
            if rid in w.f.get("transport", ()):
                raise s34.Transport("connection reset")
            with w.lock:
                w.inflight += 1
                w.peak_inflight = max(w.peak_inflight, w.inflight)
            time.sleep(0.01)
            ids = render(body["messages"], body.get("tools"), True, True)
            sid = headers[M.SESSION_HEADER]
            with w.lock:
                w.n += 1
                w.events.append(("stream", rid, sid))
                if rid in w.f.get("drop", ()):              # the worker lost the chat: a cold start
                    w.pool.pop(sid, None)
                    w.hot = [s for s in w.hot if s != sid]
                cached = min(S1.lcp(w.pool.get(sid, []), ids), len(ids) - 1)
                cached = w.f.get("cached", {}).get(rid, cached)
                parked = sid in w.pool and (sid not in w.hot or rid in w.f.get("park", ())) and not w.f.get("all_hot")
                w.pool[sid] = ids
                w.hot = ([s for s in w.hot if s != sid] + [sid])[-w.max_hot:]
                w.sent.append(rid)
                resp = f"chatcmpl-{w.n}"
                if w.apc and not (rid in w.f.get("no_route", ()) and w.f.setdefault("misses", 0) < w.f.get("miss", 9)):
                    way = "cold" if cached == 0 else "parked" if parked else "hot"
                    route = {"cold": "cold", "hot": "live", "parked": "apc"}[way]
                    lines = (f"SABLE_APC request={resp} route={route} restored_tokens="
                             f"{w.f.get('route', {}).get(rid, cached)} prefill_tokens={len(ids) - cached} layers=64 "
                             f"replayed_tokens=0 reason=none\n")
                    ws = [{"kind": k, "start_active": 20 * GB, "start_cache": GB, "end_active": 20 * GB, "end_cache": GB,
                           "peak": 22 * GB, "cache_limit": GB, "resident_bound": 23 * GB, "fence_failed": False,
                           "elapsed_s": 0.1, "outcome": "done"} for k in WINDOWS[way]]
                    rep = {"windows": ws, "losses": [], "hot_count": len(w.hot), "record_count": len(w.pool),
                           "limit_bytes": 45 * GB}
                    lines += f"SABLE_APC request={resp} memory {json.dumps(rep)}\n"
                    late = w.f.get("late", {}).get(rid)
                    if late is None:
                        w.log += lines
                    else:                                    # the lines reach the log `late` seconds later
                        w.pending.append((time.monotonic() + late, lines))
                elif rid in w.f.get("no_route", ()):
                    w.f["misses"] += 1
                w.inflight -= 1
            slow = w.f.get("slow", 1.0) if w.apc else 1.0
            ttft = round(0.001 * (len(ids) - cached) * slow, 4)
            return {"response_id": resp, "ttft_s": ttft, "decode_s": 0.5 * slow, "terminal_s": ttft + 0.5 * slow + 0.01,
                    "done_s": ttft + 0.5 * slow + 0.02, "wall_s": 1.0, "chunks": 9, "finish_reason": "length",
                    "prompt_tokens": len(ids) + w.f.get("extra", 0), "cached_tokens": cached,
                    "completion_tokens": w.f.get("decoded", {}).get(rid, body["max_tokens"]),
                    "timings": {"prompt_per_second": 900.0, "predicted_per_second": 30.0, "draft_kind": "mtp",
                                "prompt_ms": ttft * 1000 * w.f.get("server_slow", 1.0), "predicted_ms": 500.0 * slow}}
    return FakeLive


def box(gpu=0):
    return M.Box(gpu=lambda: gpu, pressure=lambda: "normal", swap=lambda: 10.0,
                 power=lambda: {"wattage_w": 140, "voltage_mv": 28000, "battery_pct": 90},
                 facts=lambda: {"macos": "27.3", "build": "Z1",
                                                                                     "boot_time": "2026-12-20T00:00:00Z"},
                 sleep=lambda s: None, every=0.01)


def worktree(tmp: Path, apc: bool) -> Path:
    import yaml
    wt = tmp / "wt"
    (wt / "scripts").mkdir(parents=True, exist_ok=True)
    for s in ("clean_agent_env.sh", "stack_stop.sh"):
        (wt / "scripts" / s).write_text("#!/bin/sh\n")
    entry = {"name": M.MODEL, "hf_path": f"caslca/{M.MODEL}",
             **({"apc_max_hot": 2, "apc_memory_limit_gb": 45} if apc else {})}
    (wt / "main_models.yaml").write_text(yaml.safe_dump({"mlx_port": 8091, "models": [entry]}))
    return wt


def pins():
    return {"head": "f" * 40, "parents": ["e" * 40], "submodules": {
        "src/mlx-vlm": {"gitlink": "abc12345" + "0" * 32, "checked_out": "abc12345" + "0" * 32},
        "src/mlx-serve": {"gitlink": "def6789" + "0" * 33, "checked_out": "def6789" + "0" * 33}}}


def run(tmp, inputs, monkeypatch, part, arm, block=1, gpu=0, max_hot=2, tag="", **fault):
    monkeypatch.setattr(s34, "arm_pins", lambda wt: pins())
    d = tmp / f"{part}-{arm}-{block}-{max_hot}{tag}"
    w = World(arm, session_max=2 if (part == "agents" and arm == "shipped") else 1, max_hot=max_hot, **fault)
    if arm == "apc" and max_hot != 2:
        import yaml
        wt = worktree(d, True)
        doc = yaml.safe_load((wt / "main_models.yaml").read_text())
        doc["models"][0]["apc_max_hot"] = max_hot
        (wt / "main_models.yaml").write_text(yaml.safe_dump(doc))
    else:
        wt = worktree(d, arm == "apc")
    a = SimpleNamespace(part=part, arm=arm, arm_worktree=str(wt), inputs=str(inputs), out=str(d / "run.json"),
                        vlm_pin="abc12345", serve_pin="def6789", block=block, reps=1,
                        apc_max_hot=max_hot if arm == "apc" else None, apc_memory_limit_gb=45.0 if arm == "apc" else None,
                        pause_s=0, timeout=30, ready_timeout=5, worker_log=str(d / "w.log"))
    rc = M.cmd_run(a, live_factory=factory(w), box=box(gpu))
    return rc, Path(a.out), w


def load(p: Path) -> dict:
    return json.loads(p.read_text())


# ----------------------------------------------------------------------------------------------------------- part B
def test_a_block_records_every_cell_with_its_evidence(tmp_path, inputs, monkeypatch):
    for arm in M.ARMS:
        rc, out, w = run(tmp_path, inputs, monkeypatch, "speed", arm)
        rec = load(out)
        assert rc == 0 and rec["status"] == "complete" and not rec["rejected"], rec.get("abort")
        assert [x["cell"] for x in rec["rows"]] == list(M.CELLS) and len(rec["writes"]) == 1
        assert rec["inputs_sha256"] == s34.sha256_file(inputs) and rec["host"]["macos"] and rec["gate"]["gpu_busy_pct"]
        x = rec["rows"][0]
        assert x["box"]["samples"] >= 2 and x["box"]["pressure"] == ["normal"] and x["kernel_routes"] == {"mma": 1}
        assert x["box"]["power_samples"] >= 2 and x["box"]["power_w"] == [140] and x["box"]["power_mv"] == [28000]
        assert x["allocator_limit"] == ([GB] if arm == "apc" else None) and x["predictor"]["draft_kind"] == "mtp"
        assert x["allocator_start"] == ({"limit": GB, "cache_bytes": GB, "active_bytes": 20 * GB} if arm == "apc" else
                                        {"limit": None, "cache_bytes": None, "active_bytes": None})
        assert (x["routes"][-1]["route"] == "cold") if arm == "apc" else x["routes"] == []
        assert w.extra_env == (S2.APC_ENV if arm == "apc" else {"MLX_VLM_CACHE_SESSION_MAX": "1"})
        # F7: every cold repetition (three: two cold cells and the warm history) starts after the same FLUSH_N short
        # requests on fresh sessions and a pool reset, on both arms
        ev = w.events
        timed = [i for i, e in enumerate(ev) if e[0] == "stream" and e[1] in ("speed/cold16k", "speed/cold240k",
                                                                             "speed/warm_history")]
        assert len(timed) == 3 and len(rec["flushes"]) == 3 * M.FLUSH_N
        for i in timed:
            assert ev[i - 1] == ("reset",) and all(e[0] == "stream" and e[1].startswith("speed/flush/")
                                                  for e in ev[i - 1 - M.FLUSH_N:i - 1])
        assert len({f["session"] for f in rec["flushes"]}) == len(rec["flushes"])


@pytest.mark.parametrize("fault,cell,needle", [
    ({"cached": {"speed/cold16k": 40}}, "cold16k", "not cold: 40"),
    ({"cached": {"speed/warm": 10}}, "warm", "not the intended boundary"),
    ({"route": {"speed/cold240k": 7}}, "cold240k", "route line cold restored 7"),
    ({"decoded": {"speed/cold16k": 3}}, "cold16k", "not the fixed"),
    ({"extra": 2}, "cold16k", "frozen 300"),
], ids=["warm-cache", "wrong-boundary", "route-disagrees", "changed-decode", "changed-prompt"])
def test_a_request_that_is_not_what_it_claims_is_no_row(tmp_path, inputs, monkeypatch, fault, cell, needle):
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "speed", "apc", **fault)
    rec = load(out)
    assert rc == 0 and cell not in [x["cell"] for x in rec["rows"]]
    assert any(x["cell"] == cell and any(needle in r for r in x["reasons"]) for x in rec["rejected"]), rec["rejected"]


@pytest.mark.parametrize("kw,needle", [({"gpu": 40}, "GPU busy"), ({"watts": 96}, "power 96"), ({"battery": 15}, "battery")])
def test_a_busy_box_is_refused_before_the_first_request(tmp_path, inputs, monkeypatch, kw, needle):
    rc, out, w = run(tmp_path, inputs, monkeypatch, "speed", "shipped", **kw)
    ab = load(Path(f"{out}.aborted.json"))
    assert rc == 2 and w.sent == [] and ab["status"] == "refused" and any(needle in x for x in ab["refused"])


def test_a_transport_error_aborts_and_a_missing_route_line_reruns_its_item_once(tmp_path, inputs, monkeypatch):
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "speed", "shipped", transport=("speed/cold240k",))
    assert rc == 1 and "connection reset" in load(Path(f"{out}.aborted.json"))["abort"]
    rc, out, w = run(tmp_path, inputs, monkeypatch, "speed", "apc", no_route=("speed/cold16k",), miss=1)
    assert rc == 0 and w.sent.count("speed/cold16k") == 2 and len(load(out)["rows"]) == 3
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "speed", "apc", tag="b", no_route=("speed/cold16k",), miss=9)
    assert rc == 1 and "harness fault twice" in load(Path(f"{out}.aborted.json"))["abort"]


@pytest.fixture
def blocks(tmp_path, inputs, monkeypatch):
    """One shipped and one apc block, cloned to `n` blocks with alternating, well spaced times."""
    recs = {arm: load(run(tmp_path, inputs, monkeypatch, "speed", arm)[1]) for arm in M.ARMS}

    def make(n, apc_factor=lambda b: 1.0, gap=900):
        out, t = [], 1_800_000_000
        for b in range(1, n + 1):
            for arm in (M.ARMS if b % 2 else M.ARMS[::-1]):
                r = copy.deepcopy(recs[arm])
                r["block"] = b
                r["started"], r["finished"] = (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(x)) for x in (t, t + 300))
                t += 300 + gap
                if arm == "apc":
                    for x in r["rows"]:
                        x["ttft_s"], x["decode_s"] = x["ttft_s"] * apc_factor(b), x["decode_s"] * apc_factor(b)
                out.append(r)
        return out
    return make


def report(tmp, recs, name="r"):
    files = []
    for i, r in enumerate(recs):
        (p := tmp / f"{name}{i}.json").write_text(json.dumps(r))
        files.append(str(p))
    rc = M.cmd_report(SimpleNamespace(run=files, out=str(tmp / f"{name}.json")))
    return rc, load(tmp / f"{name}.json") if (tmp / f"{name}.json").exists() else None


def test_the_rule_is_read_at_five_and_ten_pairs_only(tmp_path, blocks):
    rc, v = report(tmp_path, blocks(5), "pass")
    assert rc == 0 and v["speed"]["verdict"] == "PASS" and v["speed"]["cells"]["warm.prefill"]["median_ratio"] == 1.0
    assert "cache_limit_gb" in v["allocator_limit"]
    rc, v = report(tmp_path, blocks(5, lambda b: 1.2), "slow")
    assert rc == 3 and v["speed"]["cells"]["cold240k.decode"]["verdict"] == "SLOWER"
    rc, v = report(tmp_path, blocks(5, lambda b: (1.0, 1.1)[b % 2]), "wide")
    assert rc == 4 and v["speed"]["verdict"] == "MORE RUNS" and v["speed"]["cells"]["cold16k.prefill"]["interval"][1] > 1.05
    for n in (4, 6, 9):                          # an interim look shows the estimates and decides nothing
        rc, v = report(tmp_path, blocks(n), f"n{n}")
        c = v["speed"]["cells"]["cold16k.prefill"]
        assert rc == 4 and v["speed"]["verdict"] == c["verdict"] == M.NOT_A_LOOK and c["n"] == n and c["median_ratio"] == 1.0
    rc, v = report(tmp_path, blocks(10), "ten")
    assert rc == 0 and v["speed"]["verdict"] == "PASS"
    # the server's own clock is shown beside the client's
    assert v["speed"]["cells"]["cold240k.decode"]["server_clock"] == {"field": "timings.predicted_ms", "n": 10,
                                                                      "median_ratio": 1.0}


def test_repetitions_pair_by_block_cell_and_rep_and_a_missing_one_drops_its_pair(tmp_path, blocks):
    """Sol 1: in every block apc rep 0 and shipped rep 1 of cold240k are rejected; pairing by medians would compare
    apc rep 1 with shipped rep 0. Paired by rep, no cold240k pair remains; each drop is listed with its arm."""
    recs = blocks(5)
    for r in recs:
        r["reps"] = 2
        r["rows"] = [{**x, "rep": k} for x in r["rows"] for k in (0, 1)]
        gone = 0 if r["arm"] == "apc" else 1
        out = [x for x in r["rows"] if x["cell"] == "cold240k" and x["rep"] == gone]
        r["rows"] = [x for x in r["rows"] if x not in out]
        r["rejected"] = [{**x, "reasons": ["decoded 3 (stop), not the fixed 16"]} for x in out]
    rc, v = report(tmp_path, recs, "pairs")
    sp = v["speed"]
    assert sp["cells"]["cold240k.prefill"]["n"] == 0 and sp["cells"]["cold240k.prefill"]["verdict"] == M.NOT_A_LOOK
    assert sp["cells"]["cold16k.prefill"]["n"] == 10 and sp["cells"]["cold16k.prefill"]["verdict"] == "PASS"
    drops = [u for u in sp["unpaired"] if u["cell"] == "cold240k"]
    assert len(drops) == 10 and all(len(u["arms"]) == 1 and "decoded 3" in u["arms"][0]["reason"] for u in drops)
    assert {(u["rep"], u["arms"][0]["arm"]) for u in drops} == {(0, "apc"), (1, "shipped")} and rc == 4


def test_one_setting_per_arm_and_a_control_is_reported_apart(tmp_path, blocks):
    recs = blocks(5)
    rc, v = report(tmp_path, recs, "ok")
    st = v["speed"]["settings"]
    assert st["apc"]["apc_max_hot"] == 2 and st["shipped"]["session_max"] == 1 and st["apc"]["apc_env"] == S2.APC_ENV
    assert st["shipped"]["allocator_not_reported"] == ["limit", "cache_bytes", "active_bytes"]
    assert st["apc"]["allocator_not_reported"] == []
    for k, val in (("apc_max_hot", 1), ("apc_memory_limit_gb", 30.0), ("session_max", 2)):
        bad = copy.deepcopy(recs)
        arm = "shipped" if k == "session_max" else "apc"
        next(r for r in bad if r["arm"] == arm and r["block"] == 3)["args"][k] = val
        assert report(tmp_path, bad, f"mix-{k}")[0] == 2, k
    bad = copy.deepcopy(recs)
    next(r for r in bad if r["arm"] == "shipped" and r["block"] == 2)["registry_sha256"] = "0" * 64
    assert report(tmp_path, bad, "mix-reg")[0] == 2                  # another worktree among the shipped records
    ctl = copy.deepcopy(recs)
    for r in ctl:
        r["control"] = "cache-limit-1"
        if r["arm"] == "shipped":
            r["registry_sha256"] = "c" * 64
    assert report(tmp_path, recs[:2] + ctl[2:], "ctl-mixed")[0] == 2   # a control record among --run: refused
    files = []
    for i, r in enumerate(ctl):
        (p := tmp_path / f"ctl{i}.json").write_text(json.dumps(r))
        files.append(str(p))
    rc = M.cmd_report(SimpleNamespace(run=[str(f) for f in sorted(tmp_path.glob("ok[0-9]*.json"))], control=files,
                                      out=str(tmp_path / "ctl.json")))
    v = load(tmp_path / "ctl.json")
    assert rc == 0 and v["control"]["name"] == "cache-limit-1" and v["control"]["verdict"] == "PASS"
    assert v["control"]["settings"]["shipped"]["registry_sha256"] == "c" * 64 and v["speed"]["verdict"] == "PASS"


def test_a_block_out_of_arm_order_is_named_and_a_late_block_is_refused(tmp_path, blocks, inputs, monkeypatch):
    recs = blocks(5)
    b2 = sorted((r for r in recs if r["block"] == 2), key=lambda r: M.ts(r["started"]))
    for k in ("started", "finished"):                                 # block 2 starts with the shipped arm as block 1
        b2[0][k], b2[1][k] = b2[1][k], b2[0][k]
    assert report(tmp_path, recs, "order")[1]["speed"]["not_alternating"] == [2, 3]
    # F9: before a block, the other arm's last record in the directory must be 10 minutes old (the seconds missing)
    rc, out, w = run(tmp_path, inputs, monkeypatch, "speed", "shipped", tag="first")
    fin = M.ts(load(out)["finished"])
    d = tmp_path / "speed-apc-1-2late"
    d.mkdir()
    (d / "b1-shipped.json").write_text(out.read_text())
    monkeypatch.setattr(M, "now_s", lambda: fin + 100)
    with pytest.raises(s34.Refused, match="500 s of the 600 s idle between arms are missing"):
        M.idle_problem(d / "run.json", "apc")
    rc, _, w = run(tmp_path, inputs, monkeypatch, "speed", "apc", tag="late")
    assert rc == 2 and w.sent == []
    monkeypatch.setattr(M, "now_s", lambda: fin + 601)
    M.idle_problem(d / "run.json", "apc")
    M.idle_problem(d / "run.json", "shipped")                         # the same arm again: no idle needed


def test_the_report_excludes_a_block_without_idle_or_power_and_refuses_mixed_records(tmp_path, blocks):
    recs = blocks(6, gap=900)
    late = [r for r in recs if r["block"] == 3][1]                       # the second arm of block 3: 60 s after the first
    late["started"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(
        M.ts([r for r in recs if r["block"] == 3][0]["finished"]) + 60))
    [r for r in recs if r["block"] == 5][0]["rows"][1]["box"]["power_w"] = [96]
    rc, v = report(tmp_path, recs, "ex")
    ex = v["speed"]["excluded_blocks"]
    assert set(ex) == {"3", "5"} and "idle" in ex["3"][0] and "power [96]" in ex["5"][0] and v["speed"]["paired_blocks"] == [1, 2, 4, 6]
    other = copy.deepcopy(recs)
    other[0]["inputs_sha256"] = "0" * 64
    assert report(tmp_path, other, "mixed")[0] == 2


# --------------------------------------------------------------------------------------------------------- parts C
def test_switch_rows_are_classed_by_the_route_line(tmp_path, inputs, monkeypatch):
    """Item 8 (replaces the checker's `test_defect_a_chat_in_a_hot_slot_counts_as_hot`, whose rule "a restore without a
    compact is hot" the designer ruled wrong): the route line is the fact -- live = hot, apc = parked, cold."""
    rc, out, w = run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=2)
    rec = load(out)
    by = {x["rid"]: x for x in rec["rows"]}
    assert rc == 0 and not rec["rejected"] and all(x["way"]["as_intended"] for x in rec["rows"]), rec["rejected"]
    assert by["switch/S255/t2"]["way"]["got"] == "hot" and by["switch/S128/t3"]["way"]["got"] == "hot"
    assert by["switch/S32/t3"]["way"]["got"] == "parked" and by["switch/S32/t3"]["memory"]["restore"]
    assert by["switch/S32/t1"]["records_before"]["from"] == "the pool reset"
    assert by["switch/S128/t3"]["records_before"] == {"hot": 2, "parked": 1, "from": "switch/S255/t2"}
    assert w.sent.count("switch/S32/t1") == 1
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=1)
    assert {x["rid"]: x["way"]["got"] for x in load(out)["rows"]}["switch/S128/t3"] == "parked"
    # a worker that keeps everything hot, parks a chat anyway or drops one: the row stays, under its real way, marked
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=1, tag="hot", all_hot=True)
    x = next(x for x in load(out)["rows"] if x["rid"] == "switch/S128/t3")
    assert rc == 0 and x["way"]["got"] == "hot" and not x["way"]["as_intended"] and \
        "took the way hot (route live), intended parked" in x["way"]["marks"][0]
    rc, out, _ = run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=2, tag="park",
                     park=("switch/S255/t2", "switch/S255/t4"), drop=("switch/S32/t4",))
    sw = load(out)
    _, v = report(tmp_path, [sw], "sw")
    t = v["switch"][0]
    assert v["speed"] is None and t["apc_max_hot"] == 2 and t["apc_memory_limit_gb"] == 45.0 and len(t["rows"]) == 12
    assert t["not_reached"] == ["S255/hot"] and not t["rejected"]
    d = next(x for x in t["rows"] if x["rid"] == "switch/S32/t4")
    assert d["way"] == "cold" and not d["as_intended"] and any("not the intended boundary" in m for m in d["marks"])
    other = copy.deepcopy(sw)
    other["args"]["apc_memory_limit_gb"] = 30.0
    assert report(tmp_path, [sw, other], "sw2")[0] == 2                           # both legs at one limit
    assert run(tmp_path, inputs, monkeypatch, "switch", "shipped")[0] == 2         # APC only


def test_a_late_switch_line_is_waited_for_and_never_sent_again(tmp_path, inputs, monkeypatch):
    """Sol 6 / GLM S13: a row of part C 1 is never sent twice; lines later than stage 2's wait are waited for, lines
    that never come abort the leg."""
    rc, out, w = run(tmp_path, inputs, monkeypatch, "switch", "apc", late={"switch/S128/t2": 0.15})
    assert rc == 0 and w.sent.count("switch/S128/t2") == 1 and len(load(out)["rows"]) == 12
    rc, out, w = run(tmp_path, inputs, monkeypatch, "switch", "apc", tag="never", late={"switch/S128/t2": 99})
    assert rc == 1 and w.sent.count("switch/S128/t2") == 1 and "never sent twice" in load(Path(f"{out}.aborted.json"))["abort"]


def test_subagents_are_released_together_and_tabled(tmp_path, inputs, monkeypatch):
    rc, out, w = run(tmp_path, inputs, monkeypatch, "agents", "shipped")
    rec = load(out)
    assert rc == 0 and w.extra_env == {"MLX_VLM_CACHE_SESSION_MAX": "2"} and w.peak_inflight == 4
    assert len(rec["rows"]) == 4 * M.AGENT_TURNS and isinstance(rec["total_s"], float)
    assert len(rec["turns"]) == M.AGENT_TURNS and all(t["complete"] and t["send_spread_s"] < 0.5 for t in rec["turns"])
    assert rec["total_s"] == round(sum(t["release_to_last_token_s"] for t in rec["turns"]), 3)
    assert all(x["taken"] is None and x["send_s"] >= 0 for x in rec["rows"])     # the shipped worker writes no route line
    _, v = report(tmp_path, [rec], "ag")
    t = v["agents"][0]
    assert t["session_max"] == 2 and set(t["shared_prefix_taken"]) == {"sub1", "sub2", "sub3"}
    assert all(len(v_) == M.AGENT_TURNS for v_ in t["shared_prefix_taken"].values())  # every turn reported
    assert t["read_again_tokens"] == 0 and len(t["requests"]) == 32
    # APC: the worker's order of taking; a rejected row enters no sum, its turn has no time, the total none
    rc, out, w = run(tmp_path, inputs, monkeypatch, "agents", "apc", decoded={"agents/sub1/t3": 3})
    rec = load(out)
    assert rc == 0 and sorted(x["taken"] for x in rec["rows"] if x["turn_index"] == 1) == [1, 2, 3, 4]
    assert not rec["turns"][2]["complete"] and rec["turns"][2]["rejected"] == ["agents/sub1/t3"] and rec["total_s"] is None
    _, v = report(tmp_path, [rec], "ag2")
    t = v["agents"][0]
    assert [x["rid"] for x in t["rejected"]] == ["agents/sub1/t3"] and len(t["requests"]) == 31
    assert next(x for x in t["shared_prefix_taken"]["sub1"] if x["turn"] == 3)["counted"] is False


def test_the_timed_stream_takes_its_times_from_output_events_never_the_terminal_chunk(monkeypatch):
    """Sol 3: the terminal chunk carries text here; it does not set the last-token time; its time and [DONE]'s are kept."""
    clock = [0.0]

    class Resp:
        def __iter__(self):
            for ev in events:
                clock[0] += 1.0
                yield (ev if isinstance(ev, str) else "data: " + json.dumps(ev)).encode() + b"\n"

        def close(self):
            pass

    def ch(delta, finish=None):
        return {"id": "x", "choices": [{"delta": delta, "finish_reason": finish}]}
    events = [ch({"role": "assistant"}), ch({"content": "a"}), ch({"content": "b"}), ch({"content": "c"}, "length"),
              {"id": "x", "choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 3},
               "timings": {"prompt_ms": 7.0, "predicted_ms": 9.0}}, "data: [DONE]"]
    sent = {}
    monkeypatch.setattr(M.s34, "post_raw", lambda path, b, h, t: (sent.update(b), Resp())[1])
    out = M.stream_timed("r", {}, {"messages": []}, 5, clock=lambda: clock[0])
    assert (out["ttft_s"], out["decode_s"], out["terminal_s"], out["done_s"]) == (2.0, 1.0, 4.0, 6.0)
    assert out["timings"] == {"prompt_ms": 7.0, "predicted_ms": 9.0} and sent["stream_options"] == {"include_usage": True}


def test_run_refusals(tmp_path, inputs, monkeypatch):
    monkeypatch.setattr(s34, "arm_pins", lambda wt: pins())
    wt = worktree(tmp_path, False)
    base = dict(part="speed", arm="shipped", arm_worktree=str(wt), inputs=str(inputs), out=str(tmp_path / "o.json"),
                vlm_pin="abc12345", serve_pin="def6789", block=1, reps=1, apc_max_hot=None, apc_memory_limit_gb=None,
                pause_s=0, timeout=30, ready_timeout=5, worker_log=None)
    for kw in ({"block": None}, {"vlm_pin": None}, {"arm": "apc"}, {"serve_pin": "1111111"}):
        assert M.cmd_run(SimpleNamespace(**{**base, **kw}), live_factory=factory(World("shipped")), box=box()) == 2, kw
    assert not (tmp_path / "o.json").exists()
