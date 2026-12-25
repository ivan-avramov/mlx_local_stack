"""Hermetic tests of `bench.m87_s2_served` (spec s45 v0.3): a fake renderer and a fake server, no weights, no ports.
A full PASS, then one seeded fault per check, each of which the instrument must catch; then one test per finding of fix
round 1 (`test_F<n>_...`)."""
from __future__ import annotations

import copy
import json
import os
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import m87_s1_served as S1
from bench import m87_s2_served as M
from bench import s34_carry_over as s34

SAMPLING = {"temperature": 0.3, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0}
ROLE = {"system": 11, "user": 12, "assistant": 13, "tool": 14}
EXPAND = 100          # the fake worker's media expansion (positions per media item beyond the rendered marker)
GB = 1 << 30


def toks(s: str) -> list:
    return [zlib.crc32(w.encode()) % 50000 + 100 for w in (s or "").split()]


def fake_render(msgs, tools, gen, think):
    ids = [1] + ([2] + toks(json.dumps(tools)) if tools else [])
    for m in msgs:
        c = m.get("content")
        text = " ".join(x.get("text", "") for x in c) if isinstance(c, list) else c
        ids += [ROLE[m["role"]]] + toks(text) + (toks(json.dumps(m["tool_calls"])) if m.get("tool_calls") else []) + [4]
    return ids + ([13] + ([5] if think else []) if gen else [])


def served_tokens(body: dict) -> int:
    """The fake worker's prompt count of a sent body: the rendering with each media item expanded."""
    msgs, n_media, media_types = [], 0, ("image_url", "video_url")
    for m in body["messages"]:
        if isinstance(m.get("content"), list):
            n_media += sum(c.get("type") in media_types for c in m["content"])
            m = {**m, "content": [{"type": "text", "text": "<<media x>>"} if c.get("type") in media_types else c
                                  for c in m["content"]]}
        msgs.append(m)
    return len(fake_render(msgs, body.get("tools"), True, body.get("enable_thinking"))) + EXPAND * n_media


def freeze(tmp: Path, name="s.json") -> Path:
    out = tmp / name
    assert M.cmd_freeze(SimpleNamespace(model=M.MODELS[1], out=str(out), registry=None), render=fake_render,
                        sampling=SAMPLING) == 0
    return out


@pytest.fixture(scope="module")
def sched(tmp_path_factory):
    p = freeze(tmp_path_factory.mktemp("sched"))
    doc, sha = M.load_schedule(p)
    return p, doc, sha


# ------------------------------------------------------------------------------------------------------------- freeze
def test_freeze_twice_gives_the_same_bytes(tmp_path, sched):
    a, b = freeze(tmp_path / "a"), freeze(tmp_path / "b")
    assert a.read_bytes() == b.read_bytes() == sched[0].read_bytes()
    assert Path(f"{a}.table.md").read_bytes() == Path(f"{b}.table.md").read_bytes()
    for n in M.MEDIA:
        assert Path(f"{a}.media/{n}").read_bytes() == Path(f"{b}.media/{n}").read_bytes()
    assert M.cmd_freeze(SimpleNamespace(model=M.MODELS[1], out=str(a), registry=None), render=fake_render,
                        sampling=SAMPLING) == 2         # never overwritten


def test_media_are_what_the_schedule_says():
    def pixel(png, x, y):
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", png[16:24])
        raw = zlib.decompress(png[png.index(b"IDAT") + 4: png.index(b"IEND") - 8])
        row = raw[y * (3 * w + 1) + 1: (y + 1) * (3 * w + 1)]
        return tuple(row[3 * x: 3 * x + 3])
    for n, (kind, col, shp) in M.MEDIA.items():
        b = M.media_bytes(n)
        if kind == "png":
            assert pixel(b, M.IMG // 2, M.IMG // 2) == M.COLOURS[col] and pixel(b, 2, 2) == (255, 255, 255)
            corner = pixel(b, M.IMG // 2 + M.IMG // 4 - 2, M.IMG // 2 + M.IMG // 4 - 2)
            assert (corner == M.COLOURS[col]) == (shp == "square")
        else:
            assert b[:4] == b"RIFF" and b[8:12] == b"AVI " and b.count(b"00db") == 2 * M.VID_FRAMES
    assert len(M.media_bytes("swap_a.png")) > 0 and len(M.media_bytes("clip_a.avi")) == len(M.media_bytes("clip_b.avi"))


def test_case_table_and_expected_starts(sched):
    _, doc, _ = sched
    by = {r["rid"]: r for r in doc["requests"]}

    def bounds(rid):
        return [o["boundary"] for o in by[rid]["expect"]["options"]]
    assert {r["kind"] for r in doc["requests"]} == set(M.CASE_KINDS)
    assert by["alt/A/t1"]["expect"]["options"] == []                       # cold
    o = by["alt/A/t2"]["expect"]["options"][0]      # carried reply before the boundary: the worker's own count
    assert o["at"]["mode"] == "from_end" and o["source"] == "alt/A/t1" and o["carries"] is None
    assert bounds("alt/A/t3") == ["kept_end"]       # the kept end of t1 lies inside t2's prompt: dominated, dropped
    assert bounds("edit/X/t3") == ["before user 2", "kept_end"]
    assert bounds("regen/X/t2r") == ["prompt_end", "kept_end"]
    assert bounds("cancel/C/t2") == ["prompt_end", "before user 1"]         # up to the prompt's re-tokenised tail
    assert bounds("swap/X/t2") == [] and by["swap/X/t2"]["swap_before"]
    assert by["image_think/I/t2"]["expect"]["options"][0]["at"]["mode"] == "from_end"
    assert by["shared_system/U/t1"]["expect"]["options"][0]["source"] == "shared_system/S/t1"
    x1, x2 = by["crossing/L/t1"]["expect"]["tokens"], by["crossing/L/t2"]["expect"]["tokens"]
    assert x1 + M.MAX_TOKENS < M.GATE_T < x2
    assert by["same_id/P/t1"]["chat_id"] == by["same_id/Q/t1"]["chat_id"] and by["missing_id/X/t1"]["chat_id"] is None
    table = Path(f"{sched[0]}.table.md").read_text()
    assert all(r["rid"] in table for r in doc["requests"])


def test_a_request_that_reads_a_medium_starts_from_zero(sched):
    by = {r["rid"]: r for r in sched[1]["requests"]}        # scope 5: the part that is read holds no medium
    for rid in ("image_swap/K/t2", "image_swap/M/t2", "video/V/t3"):
        assert by[rid]["expect"]["options"] == [] and by[rid]["expect"]["reads_media"], rid
    for rid in ("image_think/I/t2", "image_swap/K/t3", "video/V/t2"):        # only text after the start: it may be warm
        assert by[rid]["expect"]["options"], rid


def test_F17_the_picture_is_swapped_in_the_history(sched, records):
    by = {r["rid"]: r for r in sched[1]["requests"] if r["case"] == "image_swap"}
    assert sorted(by) == ["image_swap/K/t1", "image_swap/K/t2", "image_swap/K/t3", "image_swap/M/t1", "image_swap/M/t2"]
    assert {r["chat"]: r["thinking"] for r in by.values()} == {"K": False, "M": True}
    assert [rid for rid, r in by.items() if r["old_answer"]] == ["image_swap/K/t2"]
    palette = set().union(*M.OTHER.values(), *(v[1:] for v in M.MEDIA.values()))
    for rid, r in by.items():
        assert r["answer"] and (r["expect"]["options"] or r["expect"]["reads_media"]) or rid.endswith("t1")
        media = [i for i, m in enumerate(r["messages"]) if isinstance(m.get("content"), list)]
        assert media == [1] and (rid.endswith("t1") or len(r["messages"]) > 2)       # the picture sits in the history
        assert not any(set(M.words(m.get("content") or "")) & palette for m in r["messages"] if m["role"] == "assistant")
    for rid in ("image_swap/K/t2", "image_swap/M/t2"):       # the new picture is read: from the start
        assert verdict(sched, mutate(records[0], "apc", rid, content="a green square"))["verdict"] == "FAIL"  # media


def test_freeze_refuses_an_unwritable_expectation(monkeypatch, tmp_path):
    real = M.build_cases

    def bad(cw=(0, 0)):
        rq = real(cw)
        for r in rq:     # media before the expected boundary and a carried reply after it: no position can be written
            if r["rid"] == "image_think/I/t3":
                r["messages"] = r["messages"][:4] + [M.carry("image_think/I/t2"), M.user("again")]
                r["expect_from"] = [["kept_end", "image_think/I/t1"]]
        return rq
    monkeypatch.setattr(M, "build_cases", bad)
    assert M.cmd_freeze(SimpleNamespace(model=M.MODELS[1], out=str(tmp_path / "x.json"), registry=None),
                        render=fake_render, sampling=SAMPLING) == 2


# --------------------------------------------------------------------------------------------------------- fake server
class World:
    def __init__(self, sdoc, arm, fault=None, capacity=None):
        self.sdoc, self.arm, self.fault, self.cap = sdoc, arm, fault or {}, capacity
        self.by = {r["rid"]: r for r in sdoc["requests"]} if sdoc else {}
        self.worker_pid, self.model, self.resets, self.calls = 200, None, 0, []
        self.log, self.pool, self.order, self.rows = "worker started\n", {}, [], {}


def env_of(w: World) -> dict:
    return {"MLX_VLM_CACHE_SESSION_MAX": "1", **M.APC_ENV} if w.arm in M.APC_ARMS else {"MLX_VLM_CACHE_SESSION_MAX": "16"}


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
        def power(self): return {"wattage_w": 140}
        def sleep(self, s): pass
        def stop(self): return {"launch_pids_alive": [], "router_port_free": True}
        def stop_launch(self): return self.stop()
        def log_size(self, p): return None if w.fault.get("no_log") else len(w.log)

        def log_window(self, p, a, b):
            if w.calls and w.calls[-1][0] == w.fault.get("blink"):            # once: a harness fault
                raise OSError("log rotated " + w.fault.pop("blink"))
            return w.log[a:b]

        def post(self, path, body, timeout):
            if path == "/v1/models/load" and body["model"] != w.model:
                w.model, w.worker_pid, w.pool = body["model"], w.worker_pid + 1, {}
            return {}

        def worker_facts(self):
            hf = f"caslca/{w.model}"
            apc = ["--apc-max-hot", "2", "--apc-memory-limit-gb", "45"] if w.arm in M.APC_ARMS else []
            return {"pid": w.worker_pid, "argv": ["python", "-m", "mlx_vlm.server", "--model", hf, *apc], "env": env_of(w)}

        def worker_health(self): return {"apc_enabled": w.arm in M.APC_ARMS}

        def worker_metrics(self):
            stuck = int(bool(w.fault.get("stuck")) and any(c[0] == "cancel/C/t1" for c in w.calls))
            m = {"summary": {"requests_completed": 0, "in_flight": stuck}, "server": {}}
            if w.arm in M.APC_ARMS:
                m["server"]["apc"] = {"enabled": True, "serial": {"max_hot": w.fault.get("max_hot", 2),
                                                                   "memory_limit_bytes": 45 * GB}}
            return m

        def cache_reset(self):
            w.resets, w.pool = w.resets + 1, {}
            return {}

        def chat_cancel(self, rid, hdr, body, after, timeout):
            assert body["stream"] is True
            w.calls.append((rid, hdr, body))
            if w.arm in M.APC_ARMS:              # the worker logs its route before the stream is cut
                w.log += f"SABLE_APC request=c-{rid} route=cold restored_tokens=0\n"
            return {"chunks_received": after, "closed_at_cut": True, "ended": "cut", "response_id": "c-" + rid}

        def chat(self, rid, headers, body, timeout):
            if rid in w.fault.get("transport", ()):
                raise s34.Transport("connection reset")
            w.calls.append((rid, headers, body))
            return (cap_reply if w.cap else parity_reply)(w, rid, headers, body)

        def completions(self, body, timeout):
            return cap_reply(w, "capacity/completions/t1", {}, body)
    return FakeLive


def answer(rid: str, req: dict, arm: str) -> str:
    mk = M.marker(req["case"], req["chat"])
    if req["answer"]:
        a = req["old_answer"] if (arm == "old" and req["old_answer"]) else req["answer"]
        return f"It is a {a['colour']} {a['shape']}."
    if rid == "crossing/L/t1":                  # the fixed text the next turn carries: its kept end applies
        return M.asst(mk)["content"]
    return f"{mk} {req['fact'] or ''}: an answer to {rid}."


def reply(rid, content, reasoning, prompt, cached, calls=(), finish="stop"):
    calls = list(calls)
    text = reasoning + s34.SEP + content + s34.SEP + (s34.tool_calls_text(calls) if calls else "")
    sh = {"reasoning": s34.sha256_bytes(reasoning.encode()), "content": s34.sha256_bytes(content.encode()),
          "tool_calls": s34.sha256_bytes(s34.tool_calls_text(calls).encode())}
    return {"text": text, "raw_sha256": sh, "role": "assistant", "finish_reason": finish, "completion_tokens": 12,
            "prompt_tokens": prompt, "cached_tokens": None, "content": content, "reasoning": reasoning,
            "usage": {"prompt_tokens": prompt, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": cached}},
            "timings": {}, "tool_calls": calls, "response_id": "chatcmpl-" + rid, "wall_s": 0.1}


def parity_reply(w: World, rid, headers, body):
    """Starts where the schedule's rule says from its own earlier answers (apc-cold: 0); an apc arm logs a route line."""
    req, f = w.by[rid], w.fault
    prompt = served_tokens(body)
    cached = 0 if w.arm == "apc-cold" else M.start_window(req, w.rows, prompt)[1]
    cached = f.get("cached", {}).get(rid, cached)
    content = f.get("content", {}).get(rid, answer(rid, req, w.arm))
    calls = []
    if rid == "tool/T/t1" and not f.get("no_call"):
        calls = [{"id": f"call_{w.arm}", "type": "function",
                  "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})}}]
        content = ""
    w.rows[rid] = {"prompt_tokens": prompt, "reply": {"content": content, "tool_calls": calls}}
    if w.arm in M.APC_ARMS and rid not in f.get("no_route", ()):
        w.log += f"SABLE_APC request=chatcmpl-{rid} route=apc restored_tokens={f.get('route', {}).get(rid, cached)}\n"
    return reply(rid, content, f"thinking about {rid}", prompt, cached, calls, "tool_calls" if calls else "stop")


# ---------------------------------------------------------------------------------------------------- the arm worktree
def worktree(tmp: Path, model: str, apc: dict | None = None) -> Path:
    wt = tmp / "wt"
    (wt / "scripts").mkdir(parents=True, exist_ok=True)
    for s in ("clean_agent_env.sh", "stack_stop.sh"):
        (wt / "scripts" / s).write_text("#!/bin/sh\n")
    entry = {"name": model, "hf_path": f"caslca/{model}", **(apc or {})}
    import yaml
    (wt / "main_models.yaml").write_text(yaml.safe_dump({"mlx_port": 8091, "models": [entry]}))
    return wt


def pins(vlm, serve):
    return {"head": "f" * 40, "parents": ["e" * 40], "submodules": {
        "src/mlx-vlm": {"gitlink": vlm + "0" * (40 - len(vlm)), "checked_out": vlm + "0" * (40 - len(vlm))},
        "src/mlx-serve": {"gitlink": serve + "0" * (40 - len(serve)), "checked_out": serve + "0" * (40 - len(serve))}}}


PIN = {"legacy": ("c522fa28", "370edb4"), "old": ("24232dcb", "370edb4"), "apc": ("abc12345", "def6789"),
       "apc-cold": ("abc12345", "def6789")}


def run_args(sched_path, arm, wt, out, **kw):
    apc = arm in M.APC_ARMS
    d = dict(arm=arm, arm_worktree=str(wt), model=M.MODELS[1], schedule=str(sched_path), out=str(out),
             vlm_pin=PIN[arm][0] if apc else None, serve_pin=PIN[arm][1] if apc else None, session_max=16,
             apc_max_hot=2 if apc else None, apc_memory_limit_gb=45.0 if apc else None, swap_model=None, cases=None,
             timeout=60, ready_timeout=5, worker_log=str(out) + ".worker.log")
    return SimpleNamespace(**{**d, **kw})


def run_arm(tmp, sched, arm, monkeypatch, fault=None, live=None, arm_pins=None, **kw):
    path, doc, _ = sched
    monkeypatch.setattr(s34, "arm_pins", arm_pins or (lambda wt: pins(*PIN[arm])))
    apc = {"apc_max_hot": 2, "apc_memory_limit_gb": 45} if arm in M.APC_ARMS else None
    wt = worktree(tmp / arm, M.MODELS[1], apc)
    w = World(doc, arm, fault)
    out = tmp / arm / "rec.json"
    rc = M.cmd_run(run_args(path, arm, wt, out, **kw), live_factory=(live or factory)(w))
    return rc, out, w


@pytest.fixture(scope="module")
def records(sched, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("arms")
    recs, worlds = {}, {}
    for arm in M.ARMS:
        rc, out, w = run_arm(tmp, sched, arm, mp)
        assert rc == 0, out.read_text()[-500:]
        recs[arm], worlds[arm] = json.loads(out.read_text()), w
    mp.undo()
    return recs, worlds


def verdict(sched, recs):
    return M.compare(recs, sched[1], sched[2])


# ---------------------------------------------------------------------------------------------------------------- run
def test_run_rechecks_the_arm_at_the_end(tmp_path, sched, monkeypatch):
    calls = []

    def drifting(wt):
        calls.append(wt)
        return pins(*PIN["legacy"]) if len(calls) == 1 else pins("c522fa28", "1111111")
    rc, out, _ = run_arm(tmp_path, sched, "legacy", monkeypatch, arm_pins=drifting, cases="alt")
    assert rc == 1 and "arm worktree changed" in json.loads(Path(f"{out}.aborted.json").read_text())["abort"]


def test_run_checks_and_records(records, sched):
    recs, worlds = records
    _, doc, sha = sched
    n_cases = len(M.cases_of(doc))
    assert worlds["legacy"].resets == n_cases                       # a fresh cache per case
    assert worlds["apc-cold"].resets == n_cases + len(doc["requests"])   # ... and before every request
    assert worlds["apc"].extra_env == M.APC_ENV and worlds["legacy"].extra_env == {"MLX_VLM_CACHE_SESSION_MAX": "16"}
    for arm, rec in recs.items():
        assert rec["status"] == "complete" and rec["schedule_sha256"] == sha and not M.record_problems(rec, arm, doc, sha)
        assert len(rec["swaps"]) == 1 and os.path.expanduser("~") not in json.dumps(rec)
    sent = [b for r, h, b in worlds["apc"].calls if r == "tool/T/t2"][0]
    assert sent["messages"][3] == {"role": "tool", "tool_call_id": "call_apc", "content": M.TOOL_RESULT}
    assert [c[1] for c in worlds["apc"].calls if c[0] == "missing_id/X/t1"] == [{}]
    vid = [b for r, h, b in worlds["apc"].calls if r == "video/V/t1"][0]["messages"][1]["content"][0]
    assert vid["type"] == "video_url" and vid["video_url"]["url"].endswith("clip_a.avi")


def test_run_refuses_a_wrong_arm(tmp_path, sched, monkeypatch):
    path, doc, _ = sched
    monkeypatch.setattr(s34, "arm_pins", lambda wt: pins(*PIN["legacy"]))
    wt = worktree(tmp_path, M.MODELS[1], {"apc_max_hot": 2})       # legacy arm carrying an APC key
    w = World(doc, "legacy")
    assert M.cmd_run(run_args(path, "legacy", wt, tmp_path / "r.json"), live_factory=factory(w)) == 2
    wt = worktree(tmp_path / "b", M.MODELS[1])
    monkeypatch.setattr(s34, "arm_pins", lambda wt: pins("deadbeef", "370edb4"))
    assert M.cmd_run(run_args(path, "legacy", wt, tmp_path / "r.json"), live_factory=factory(w)) == 2
    assert not (tmp_path / "r.json").exists()


def test_run_aborts_on_a_worker_that_is_not_the_arm(tmp_path, sched, monkeypatch):
    rc, out, _ = run_arm(tmp_path, sched, "apc", monkeypatch, fault={"max_hot": 4})
    assert rc == 1 and json.loads(Path(f"{out}.aborted.json").read_text())["status"] == "aborted"


def test_harness_fault_reruns_one_case(tmp_path, sched, monkeypatch):
    rc, out, _ = run_arm(tmp_path, sched, "legacy", monkeypatch, fault={"blink": "branch/X/t2"})
    rec = json.loads(out.read_text())
    assert rc == 0 and [x["rid"] for x in rec["discarded"]] == ["branch/X/t1"] and rec["status"] == "complete"


# ------------------------------------------------------------------------------------------------------------ compare
def test_full_pass(records, sched, tmp_path):
    recs, _ = records
    v = verdict(sched, recs)
    assert v["verdict"] == "PASS", (v["fails"][:3], v["voids"][:3])
    assert all(n > 0 for n in v["compared_per_kind"].values())
    assert verdict(sched, {k: x for k, x in recs.items() if k != "old"})["verdict"] == "VOID"      # no known positive
    a = SimpleNamespace(schedule=str(sched[0]), out=str(tmp_path / "v.json"),
                        **{arm.replace("-", "_"): write(tmp_path, arm, rec) for arm, rec in recs.items()})
    assert M.cmd_compare(a) == 0


def write(tmp, arm, rec) -> str:
    (p := tmp / f"{arm}.json").write_text(json.dumps(rec))
    return str(p)


def mutate(recs, arm, rid, **kw):
    out = copy.deepcopy(recs)
    for x in (x for x in out[arm]["rows"] if x["rid"] == rid):
        for k, v in kw.items():
            (x["reply"] if k == "content" else x)[k] = {**x["identity"], **v} if k == "identity" else v
    return out


def both(arms, rid, **kw):
    return [(a, rid, kw) for a in arms]


FAULTS = {   # seeded faults: [(arm, request, changes)], the verdict, a line it must hold
    "lower-reuse": (both(["legacy"], "branch/X/t4", cached_tokens=10**6), "FAIL", "branch/X/t4: reuse apc"),
    "wrong-start": (both(["legacy", "apc"], "alt/B/t2", cached_tokens=1), "FAIL", "alt/B/t2: apc started at 1"),
    "changed-answer": (both(["apc"], "edit/X/t2", identity={"content_sha256": "0" * 64}), "FAIL",
                       "edit/X/t2: equal start"),
    "wrong-colour": (both(["apc"], "image_think/I/t2", content="a blue square"), "FAIL", "names ['blue'] instead"),
    "old-is-exempt": (both(["old"], "image_swap/K/t2", content="green circle"), "PASS", None),
    "foreign-code": (both(["apc-cold"], "alt/B/t2", content=f"{M.marker('alt', 'A')} {M.fact('alt', 'B')}"), "FAIL",
                     "alt/B/t2 apc-cold: the answer quotes another chat's code"),
    "known-positive": (both(["old"], "image_swap/K/t2", content="yellow circle"), "VOID", "known positive did not fire"),
    "missing-case-kind": ([x for t in (1, 2, 3) for x in both(["legacy"], f"video/V/t{t}", input_sha256="1" * 64)],
                          "VOID", "['video']"),
    "image-thinking": (both(["legacy", "apc"], "image_think/I/t3", cached_tokens=0), "FAIL", "image_think/I/t3: apc read"),
    "F4-no-media-content": (both(["apc"], "video/V/t2", content=""), "VOID", "video/V/t2 apc: the answer '' is unscorable"),
    "F6-own-code-missing": (both(["apc"], "same_id/Q/t2", content="I do not know."), "FAIL",
                            "same_id/Q/t2 apc: the answer lacks its own planted code"),
    "F6-neither-has-it": (both(["apc", "apc-cold"], "same_id/Q/t2", content="?"), "VOID", "apc-cold lacks it too"),
    "F6-another-chats-code": (both(["apc"], "same_id/Q/t2", content=M.fact("same_id", "P")), "FAIL",
                              "another chat's code"),
    "F7-known-positive-both": (both(["old"], "image_swap/K/t2", content="yellow circle, not green"), "VOID",
                               "known positive did not fire"),
    "F8-cancel-not-cut": (both(["apc"], "cancel/C/t1", cancel={"closed_at_cut": False, "ended": "finish"}), "VOID",
                          "not cut mid-stream"),
    "F9-cold-not-cold": (both(["apc-cold"], "branch/X/t2", cached_tokens=12), "VOID", "branch/X/t2: apc-cold started at 12"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_seeded_fault(records, sched, name):
    changes, want, needle = FAULTS[name]
    recs = records[0]
    for arm, rid, kw in changes:
        recs = mutate(recs, arm, rid, **kw)
    v = verdict(sched, recs)
    assert v["verdict"] == want and (needle is None or any(needle in s for s in v["fails"] + v["voids"])), \
        (v["fails"][:3], v["voids"][:3])


def test_compare_refuses_an_incomplete_record(records, sched, tmp_path):
    recs = copy.deepcopy(records[0])
    recs["apc"]["rows"].pop()
    assert M.record_problems(recs["apc"], "apc", sched[1], sched[2])
    a = SimpleNamespace(schedule=str(sched[0]), legacy=write(tmp_path, "legacy", recs["legacy"]),
                        apc=write(tmp_path, "apc", recs["apc"]), apc_cold=None, old=None, out=str(tmp_path / "v.json"))
    assert M.cmd_compare(a) == 2


# ------------------------------------------------------------------------------------------------ fix round 1, Part P
def test_F1_after_an_answer_the_start_follows_the_recorded_answer(sched, records):
    by = {r["rid"]: r for r in sched[1]["requests"]}
    r, o = by["edit/X/t2"], by["edit/X/t2"]["expect"]["options"][0]
    assert o["prompt_end"] == {"mode": "src_end", "src": "edit/X/t1", "k": 1}     # the trial: 3087 of a 3088 source
    n1, n2 = by["edit/X/t1"]["expect"]["tokens"], r["expect"]["tokens"]
    rows = {"edit/X/t1": {"prompt_tokens": n1, "reply": {"content": "another answer", "tool_calls": []}}}
    assert M.start_window(r, rows, n2)[1] == n1 - 1
    rows["edit/X/t1"]["reply"]["content"] = o["carries"]                         # equal bytes: the kept end
    assert M.start_window(r, rows, n2)[1] == o["at"]["at"] > n1
    rows["edit/X/t1"]["reply"]["tool_calls"] = [{"id": "x"}]                     # a tool call: the prompt end
    assert M.start_window(r, rows, n2)[1] == n1 - 1
    t2 = by["tool/T/t2"]                                                         # after a call (trial: 636 of 637)
    assert M.start_window(t2, {"tool/T/t1": {"prompt_tokens": 637, "reply": {"tool_calls": [{}]}}}, 700)[1] == 636
    assert M.start_window(by["regen/X/t2r"], {}, by["regen/X/t2r"]["expect"]["tokens"])[1] == \
        by["regen/X/t2r"]["expect"]["tokens"] - 1                                # a request always reads one token
    recs = records[0]                    # an apc that starts at the kept end although its answer differs: FAIL
    for arm in ("legacy", "apc"):
        recs = mutate(recs, arm, "edit/X/t2", cached_tokens=o["at"]["at"], routes=[{"restored_tokens": o["at"]["at"]}])
    assert any("edit/X/t2: apc started at" in f for f in verdict(sched, recs)["fails"])


def test_F2_tool_turns_compare_inputs_with_the_call_ids_normalised(records, sched):
    rows = {arm: {x["rid"]: x for x in rec["rows"]} for arm, rec in records[0].items()}
    lt, at = rows["legacy"]["tool/T/t2"], rows["apc"]["tool/T/t2"]
    assert lt["sent_sha256"] != at["sent_sha256"] and lt["input_sha256"] == at["input_sha256"]
    assert "compared equal" in next(x for x in verdict(sched, records[0])["table"] if x["rid"] == "tool/T/t2")["results"]
    recs = mutate(records[0], "apc", "tool/T/t2", cached_tokens=lt["cached_tokens"] - 1)
    assert any("tool/T/t2: reuse apc" in f for f in verdict(sched, recs)["fails"])


def test_F3_prefill_cuts_known_and_extra(records, sched):
    r = {x["rid"]: x for x in sched[1]["requests"]}["edit/X/t2"]
    row = {x["rid"]: x for x in records[0]["apc"]["rows"]}["edit/X/t2"]
    lu = M.pos_of(r["expect"]["last_user"], row["prompt_tokens"], {})
    assert M.extra_cuts(r, {**row, "cuts": [lu - 2, row["prompt_tokens"], 777]}) == [777]
    diff = mutate(records[0], "apc", "edit/X/t2", identity={"content_sha256": "0" * 64}, cuts=[lu - 1])
    assert any("edit/X/t2: equal start" in f for f in verdict(sched, diff)["fails"])      # a known cut excuses nothing
    diff = mutate(diff, "apc", "edit/X/t1", cuts=[777])
    v = verdict(sched, diff)
    assert not any("edit/X/t2: equal start" in f for f in v["fails"])
    assert "777" in json.dumps(next(x for x in v["table"] if x["rid"] == "edit/X/t2"))


def test_F4_cold_only_kinds_and_a_stuck_cancel(records, sched, tmp_path, monkeypatch):      # + FAULTS F4-*
    assert verdict(sched, records[0])["cold_only_kinds"] == ["swap"]
    monkeypatch.setattr(M, "CANCEL_SETTLE_S", 0.05)
    rc, out, _ = run_arm(tmp_path, sched, "legacy", monkeypatch, fault={"stuck": True}, cases="cancel")
    assert rc == 1 and "still in flight" in json.loads(Path(f"{out}.aborted.json").read_text())["abort"]


def test_a_cancel_the_legacy_cache_forgets_is_no_missing_pair(records, sched):
    recs = mutate(records[0], "legacy", "cancel/C/t2", cached_tokens=0)      # as served: legacy keeps nothing after a cancel
    v = verdict(sched, recs)
    assert v["verdict"] == "PASS" and v["no_pair_kinds"] == ["cancel"], (v["fails"][:3], v["voids"][:3])
    assert v["compared_per_kind"]["cancel"] == 0
    both_cold = mutate(recs, "apc", "cancel/C/t2", cached_tokens=0, identity={"content_sha256": "x"})
    v = verdict(sched, both_cold)                                              # APC lost it too: no excuse
    assert v["verdict"] == "FAIL" and v["no_pair_kinds"] == []
    other = mutate(records[0], "legacy", "swap/X/t1", input_sha256="x")        # any other kind still needs its pair
    other = mutate(other, "legacy", "swap/X/t2", input_sha256="x")
    assert any("['swap']" in x for x in verdict(sched, other)["voids"])


def test_F5_no_invented_tool_call_and_a_capacity_tool_turn(tmp_path, sched, monkeypatch, records, cap_doc):
    rc, out, w = run_arm(tmp_path, sched, "apc", monkeypatch, fault={"no_call": True}, cases="tool")
    rec = json.loads(out.read_text())
    assert rc == 0 and [c[0] for c in w.calls] == ["tool/T/t1"] and "call_none" not in out.read_text()
    assert [x["rid"] for x in rec["rows"] if x.get("skipped")] == ["tool/T/t2", "tool/T/t3"]
    full = copy.deepcopy(records[0])
    _, lout, _ = run_arm(tmp_path / "l", sched, "legacy", monkeypatch, fault={"no_call": True}, cases="tool")
    for arm, rows in (("apc", rec["rows"]), ("legacy", json.loads(lout.read_text())["rows"])):
        full[arm]["rows"] = [x for x in full[arm]["rows"] if x["case"] != "tool"] + rows
    v = verdict(sched, full)
    assert v["verdict"] == "VOID" and any("kind tool is not measured" in s for s in v["voids"]), v["fails"]
    _, doc = cap_doc
    c3 = doc["bodies"][next(r for r in doc["requests"] if r["id"] == "capacity/C/t3")["body_sha256"]]
    assert "tools" not in c3 and c3["messages"][-2]["tool_calls"] and c3["messages"][-1]["role"] == "tool"


def test_F6_a_planted_code_per_chat(sched):                                         # + FAULTS F6-*
    reqs = sched[1]["requests"]
    texts = {json.dumps(m) for x in reqs for m in x["messages"]}
    for r in reqs:                                                    # only its passage holds it (tool chat: none)
        assert sum(M.fact(r["case"], r["chat"]) in t for t in texts) in (0, 1)
    assert {r["kind"] for r in reqs if r["fact"]} == {"alt", "shared_system", "missing_id", "same_id"}


def test_F7_media_answers(records, sched):                                          # + FAULTS F7-*
    ans = {"colour": "red", "shape": "square"}
    assert M.media_grade("Red square.", ans) == ("pass", [])
    assert M.media_grade("red square, not blue", ans)[0] == "void"
    assert M.media_grade("an orange rectangle", ans) == ("fail", ["orange", "rectangle"])
    assert M.media_grade("", ans)[0] == "void" and M.media_grade("a red circle", ans)[0] == "fail"


def test_F9_compare_checks_pins_and_one_build(records, sched, tmp_path):            # + FAULTS F9-*
    for i, (arm, key, val) in enumerate((("legacy", "pins", pins("c522fa28", "1111111")),
                                         ("apc-cold", "pins", pins("abc12345", "9" * 7)),
                                         ("apc-cold", "args", {**records[0]["apc"]["args"], "apc_max_hot": 1}))):
        recs, d = {**records[0], arm: {**records[0][arm], key: val}}, tmp_path / str(i)
        d.mkdir()
        a = SimpleNamespace(schedule=str(sched[0]), out=str(d / "v.json"),
                            **{k.replace("-", "_"): write(d, k, x) for k, x in recs.items()})
        assert M.cmd_compare(a) == 2


def test_F13_no_resume(tmp_path, sched, monkeypatch):
    with pytest.raises(SystemExit):
        M.main(["run", "--arm", "legacy", "--model", M.MODELS[1], "--schedule", "s", "--arm-worktree", ".", "--out", "o",
                "--resume"])
    rc, out, _ = run_arm(tmp_path, sched, "legacy", monkeypatch, fault={"transport": ("edit/X/t2",)})
    assert rc == 1 and Path(f"{out}.aborted.json").exists()
    assert run_arm(tmp_path, sched, "legacy", monkeypatch)[0] == 2                # never continued
    out.unlink()
    assert run_arm(tmp_path, sched, "legacy", monkeypatch)[0] == 2                # the abort record stays
    Path(f"{out}.aborted.json").rename(tmp_path / "kept.json")
    rc, out, _ = run_arm(tmp_path, sched, "legacy", monkeypatch)                  # again from the start
    assert rc == 0 and json.loads(out.read_text())["status"] == "complete"


def test_F14_route_line_and_worker_log(tmp_path, sched, monkeypatch, records):
    monkeypatch.setattr(M, "ROUTE_WAIT_S", 0.05)
    rc, out, _ = run_arm(tmp_path / "a", sched, "apc", monkeypatch, fault={"no_route": ("edit/X/t2",)}, cases="edit")
    assert rc == 1 and "no route line" in json.loads(Path(f"{out}.aborted.json").read_text())["abort"]
    rc, out, _ = run_arm(tmp_path / "b", sched, "legacy", monkeypatch, fault={"no_log": True}, cases="edit")
    assert rc == 1 and "missing or empty" in json.loads(Path(f"{out}.aborted.json").read_text())["abort"]
    rc, out, _ = run_arm(tmp_path / "c", sched, "apc", monkeypatch, fault={"route": {"regen/X/t2": 5}})
    v = verdict(sched, {**records[0], "apc": json.loads(out.read_text())})
    assert rc == 0 and any("regen/X/t2: apc usage says" in f for f in v["fails"])


def test_F15_old_with_the_swapped_image_only(records, sched, tmp_path, monkeypatch):
    rc, out, _ = run_arm(tmp_path, sched, "old", monkeypatch, cases="image_swap")
    old = json.loads(out.read_text())
    assert rc == 0 and old["status"] == "smoke" and not M.record_problems(old, "old", sched[1], sched[2])
    assert M.record_problems({**old, "cases": ["image_swap", "alt"]}, "old", sched[1], sched[2])
    assert M.record_problems({**old, "arm": "apc"}, "apc", sched[1], sched[2])                 # only `old`
    assert verdict(sched, {**records[0], "old": old})["verdict"] == "PASS"


# ----------------------------------------------------------------------------------------------------------- capacity
TARGET, TOL_T = s34.CAP_TARGET_TOKENS, s34.CAP_TOLERANCE_TOKENS
CHARS_PER_TOKEN = 7


def fake_tids(tok, messages, tools=None, template_kwargs=None, *, add_generation_prompt=True):
    return list(range(sum(len(m["content"]) for m in messages) // CHARS_PER_TOKEN))


def s1_roster(corpus: str) -> dict:
    n = TARGET * CHARS_PER_TOKEN - 70
    win = {c: {"offset": i * 2_100_000, "chars": n} for i, c in enumerate("ABC")}
    msgs = {("warmup", 1): [{"role": "user", "content": "Say hello."}]}
    for c in "ABC":
        o = win[c]["offset"]
        msgs[(c, 1)] = s34.cap_messages(corpus[o: o + n])
        msgs[(c, 2)] = s34.cap_turn2(msgs[(c, 1)])
    for c in "AB":
        msgs[(c, 3)] = msgs[(c, 2)] + [{"role": "assistant", "content": S1.ECHO}, {"role": "user", "content": S1.T3_USER}]
    reqs, bodies, checked = [], {}, {}
    for phase, chat, turn, idle in S1.CAP_LAYOUT:
        b = s34.body(msgs[(chat, turn)])
        sha = s34.sha256_bytes(s34.canon(b))
        bodies[sha] = b
        rid = S1.cap_rid(phase, chat, turn)
        nt = len(fake_tids(None, msgs[(chat, turn)]))
        checked[rid] = {"tokens": nt, "ids_sha256": "x", "media_tokens": 0}
        reqs.append({"id": rid, "phase": phase, "chat": chat, "turn": turn, "idle_before_s": idle, "body_sha256": sha,
                     "frozen_prompt_tokens": nt, "headers": {s34.SESSION_HEADER: f"s1-{chat}"}})
    return {"schema": S1.SCHEMA_CAPACITY, "template_kwargs": {"enable_thinking": True}, "requests": reqs, "bodies": bodies,
            "media_check": {"media_free": True, "requests": checked, "token_ids": {"image_token_id": -7}},
            "sizes": {"target_tokens": TARGET, "tolerance_tokens": TOL_T, "window_chars": s34.CAP_WINDOW_CHARS},
            "source_s35": {"roster_sha256": S1.S35_REGISTERED["roster_sha256"]}, "windows": win,
            "corpus": {"commit": "c" * 40, "sha256": "d" * 64}}


CORPUS = ("lorem ipsum dolor sit amet " * 400_000)[:10_000_000]


def s1_file(tmp: Path) -> Path:
    s1 = s1_roster(CORPUS)
    assert not S1.capacity_doc_problems(s1), S1.capacity_doc_problems(s1)[:3]
    (p := tmp / "s1.json").write_text(json.dumps(s1))
    return p


def freeze_capacity(s1_path, out, extra=None, quoted=lambda body, tkw: 0) -> int:
    mp = pytest.MonkeyPatch()
    mp.setattr(S1, "templated_ids", fake_tids)
    a = SimpleNamespace(s1_capacity=str(s1_path), out=str(out), repo=".", tokenizer_factory=None, extra_record=extra)
    try:
        return M.cmd_freeze_capacity(a, tokenizer=object(), corpus=CORPUS, quoted_extra=quoted)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def cap_doc(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cap")
    out = tmp / "cap.json"
    assert freeze_capacity(s1_file(tmp), out) == 0
    return out, json.loads(out.read_text())


def test_the_frozen_length_counts_quoted_special_tokens_as_the_server_encodes_them(tmp_path, cap_doc):
    """Session 45: the roster's corpus is source code that quotes special tokens; the server keeps them as text (C461), so
    its prompts are longer than the plain tokenizer's count."""
    seen = []

    def quoted(body, tkw):
        seen.append(tkw)
        return 7 if len(body["messages"]) == 1 else 9
    out = tmp_path / "cap.json"
    assert freeze_capacity(s1_file(tmp_path), out, quoted=quoted) == 0
    plain = {r["id"]: r["frozen_prompt_tokens"] for r in cap_doc[1]["requests"]}
    doc = json.loads(out.read_text())
    got = {r["id"]: r["frozen_prompt_tokens"] for r in doc["requests"]}
    n_msgs = {r["id"]: len(doc["bodies"][r["body_sha256"]].get("messages") or []) for r in doc["requests"]}
    assert got == {k: None if v is None else v + (7 if n_msgs[k] == 1 else 9) for k, v in plain.items()}
    assert len(seen) == sum(v is not None for v in plain.values()) and all(t == {"enable_thinking": True} for t in seen)


def window(kind, active, peak):
    return {"kind": kind, "start_active": active, "start_cache": GB, "end_active": active, "end_cache": GB, "peak": peak,
            "cache_limit": GB, "resident_bound": peak + GB, "fence_failed": False}


def cap_reply(w: World, rid, headers, body):
    """The fake pool: max three chats; a fourth displaces the least recently used; a dropped chat reads from the start."""
    f, doc = w.fault, w.cap
    req = next(r for r in doc["requests"] if r["id"] == rid)
    chat, sid = req["chat"], (headers or {}).get(s34.SESSION_HEADER)
    prompt = req["frozen_prompt_tokens"] or 12
    cached, losses = 0, []
    if chat != "completions":
        cached = w.pool.get(sid, 0)
        if sid not in w.pool and len(w.pool) >= 3:
            lru = next(s for s in w.order if s in w.pool)
            del w.pool[lru]
            losses.append({"chat_id": lru, "reason": "evicted"})
        w.pool[sid] = prompt
        w.order = [s for s in w.order if s != sid] + [sid]
    records = [{"chat_id": s, "kind": "chat", "tokens": n} for s, n in w.pool.items()]
    if f.get("lost") == rid:
        records = records[1:]
    peak = (50 if f.get("over") == rid else 30) * GB
    rep = {"windows": [window(k, 20 * GB, peak if k == "prefill" else 21 * GB) for k in ("admission", "prefill", "decode", "retire")],
           "records": records, "kv_backings": len(records) + (1 if f.get("backing") == rid else 0), "losses": losses}
    resp_id = "chatcmpl-" + rid
    w.log += f"SABLE_APC request={resp_id} memory {json.dumps(rep)}\n"
    if chat == "completions":
        return {"response_id": resp_id, "prompt_tokens": prompt, "cached_tokens": 0, "usage": {}, "wall_s": 0.1}
    return reply(rid, "ok", "think", prompt, min(cached, prompt))


def cap_args(tmp, cap_path, **kw):
    wt = worktree(tmp, M.CAP_MODEL, {"apc_max_hot": 2, "apc_memory_limit_gb": 45})
    d = dict(arm_worktree=str(wt), capacity=str(cap_path), out=str(tmp / "cap-result.json"), vlm_pin="abc12345",
             serve_pin="def6789", apc_max_hot=2, apc_memory_limit_gb=45.0, timeout=60, ready_timeout=5,
             worker_log=str(tmp / "w.log"))
    return SimpleNamespace(**{**d, **kw})


def run_capacity(tmp, cap_doc, monkeypatch, fault=None):
    path, doc = cap_doc
    monkeypatch.setattr(s34, "arm_pins", lambda wt: pins("abc12345", "def6789"))
    a = cap_args(tmp, path)
    rc = M.cmd_capacity(a, live_factory=factory(World(None, "apc", fault, capacity=doc)))
    return rc, Path(a.out)


def test_capacity_roster(cap_doc):
    _, doc = cap_doc
    assert [(r["chat"], r["turn"]) for r in doc["requests"]] == list(M.CAP_LAYOUT)
    d1 = next(r for r in doc["requests"] if r["id"] == "capacity/D/t1")
    assert TARGET - TOL_T <= d1["frozen_prompt_tokens"] <= TARGET and d1["headers"] == {s34.SESSION_HEADER: "m87s2-capacity-D"}
    taken = [(i * 2_100_000, i * 2_100_000 + TARGET * CHARS_PER_TOKEN) for i in range(3)]
    o, n = doc["d_window"]["offset"], doc["d_window"]["chars"]
    assert all(o + n <= s or o >= e for s, e in taken)


def test_capacity_pass(tmp_path, cap_doc, monkeypatch):
    rc, out = run_capacity(tmp_path, cap_doc, monkeypatch)
    rec = json.loads(out.read_text())
    assert rc == 0 and rec["gate"]["verdict"] == "PASS", rec["gate"]


@pytest.mark.parametrize("fault,needle", [
    ({"over": "capacity/B/t2"}, "above the limit"),
    ({"over": "capacity/completions/t1"}, "capacity/completions/t1: prefill window"),
    ({"lost": "capacity/C/t3"}, "a chat lost without a reason"),
    ({"backing": "capacity/D/t2"}, "KV backings for"),
], ids=["window-above-limit", "completions-above-limit", "lost-chat", "second-backing"])
def test_capacity_faults(tmp_path, cap_doc, monkeypatch, fault, needle):
    rc, out = run_capacity(tmp_path, cap_doc, monkeypatch, fault)
    rec = json.loads(out.read_text())
    assert rc == 3 and rec["gate"]["verdict"] == "FAIL" and any(needle in f for f in rec["gate"]["fails"]), rec["gate"]


def test_capacity_pool_reader():
    assert M.pool_facts({"windows": []}) is None                    # stage 1's report: the names are not published
    f = M.pool_facts({"records": [{"chat_id": "a", "kind": "chat"}, {"chat_id": "r", "kind": "root"}], "kv_backings": 2,
                      "losses": [{"chat_id": "b", "reason": "evicted"}, {"chat_id": "a0"}, {"reason": "evicted"}]})
    assert f["chat_ids"] == ["a"] and f["extra"] == ["root:r"] and f["lost"] == ["b", "a0"] and f["unnamed_losses"]


@pytest.fixture(scope="module")
def cap_rows(cap_doc, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    rc, out = run_capacity(tmp_path_factory.mktemp("caprows"), cap_doc, mp)
    mp.undo()
    assert rc == 0
    return json.loads(out.read_text())["rows"]


def gate_of(cap_doc, rows, fn=None, upto=None, **kw):
    rows = copy.deepcopy(rows)
    if fn:
        fn({x["id"]: x for x in rows})
    return M.capacity_gate(cap_doc[1], rows[:upto] if upto else rows, kw.pop("limit", 45 * GB), **kw)


def test_capacity_wrong_victim_and_transport(tmp_path, cap_doc, cap_rows, monkeypatch):
    def wrong(r):
        rep, s = r["capacity/D/t1"]["memory"], r["capacity/D/t1"]["sessions"]
        rep["losses"] = [{"chat_id": s["B"], "reason": "evicted"}]
        rep["records"] = [x if x["chat_id"] != s["B"] else {**x, "chat_id": s["A"]} for x in rep["records"]]
    g = gate_of(cap_doc, cap_rows, wrong)
    assert g["verdict"] == "FAIL" and any("the least recently used chats are ['A']" in f for f in g["fails"])
    rc, out = run_capacity(tmp_path, cap_doc, monkeypatch, {"transport": ("capacity/C/t2",)})
    ab = json.loads(Path(f"{out}.aborted.json").read_text())
    assert rc == 3 and ab["gate"]["verdict"] == "FAIL" and "connection reset" in ab["gate"]["fails"][0]
    assert len(json.loads(out.read_text())["rows"]) == 5                            # every row written as it came


def test_F10_capacity_losses(cap_doc, cap_rows):
    def early(r):                                       # C t1 drops A: a loss before the fourth chat
        rep, s = r["capacity/C/t1"]["memory"], r["capacity/C/t1"]["sessions"]
        rep["losses"] = [{"chat_id": s["A"], "reason": "evicted"}]
        r["capacity/A/t2"]["cached_tokens"] = 0
    g = gate_of(cap_doc, cap_rows, early, upto=4)
    assert any("before the fourth chat came" in f for f in g["fails"])
    assert any("capacity/A/t2: second turn reused" in f for f in g["fails"])     # 99 % whatever is reported lost

    def at_completions(r):
        x = r["capacity/completions/t1"]
        x["memory"]["losses"] = [{"chat_id": x["sessions"]["A"], "reason": "evicted"}]
        x["memory"]["records"] = x["memory"]["records"][1:]
        x["memory"]["kv_backings"] -= 1
    assert any("on the /v1/completions request" in f for f in gate_of(cap_doc, cap_rows, at_completions)["fails"])

    def blind(r):                                       # no pool facts at B t2, then C t2 lists one chat too many
        del r["capacity/B/t2"]["memory"]["records"]
        r["capacity/C/t2"]["memory"]["records"].append({"chat_id": "s1-X", "kind": "chat"})
        r["capacity/C/t2"]["memory"]["kv_backings"] += 1
    g = gate_of(cap_doc, cap_rows, blind, upto=6)
    assert g["verdict"] == "VOID" and any("after a report without pool facts" in s for s in g["voids"])


def with_old_version(r, then):
    """A t2 replaces the model's answer: the pool keeps A's old version; at B t2 it needs room (`then`)."""
    a, b = r["capacity/A/t2"], r["capacity/B/t2"]
    was = next(z["tokens"] for z in r["capacity/C/t1"]["memory"]["records"] if z["chat_id"] == a["sessions"]["A"])
    a["memory"]["records"].append({"chat_id": None, "kind": "branch", "tokens": was})
    a["memory"]["kv_backings"] += 1
    then(b, was)


def test_an_old_version_kept_after_an_edit_is_no_extra_record_and_goes_first(cap_doc, cap_rows):
    def goes(b, was):
        size = next(z["tokens"] for z in b["memory"]["records"] if z["chat_id"] == b["sessions"]["B"])
        b["memory"]["losses"] = [{"chat_id": None, "chat_boundary": was, "reason": "evicted"},
                                 {"chat_id": b["sessions"]["B"], "chat_boundary": size, "reason": "rewound"}]
    g = gate_of(cap_doc, cap_rows, lambda r: with_old_version(r, goes))
    assert g["verdict"] == "PASS", g

    def outlives_a_chat(b, was):                        # as served on 2026-12-25: the live chat C went, the old A stayed
        m, c = b["memory"], b["sessions"]["C"]
        m["losses"] = [{"chat_id": c, "chat_boundary": 9, "reason": "evicted"}]
        m["records"] = [z for z in m["records"] if z["chat_id"] != c] + [{"chat_id": None, "kind": "branch", "tokens": was}]
    g = gate_of(cap_doc, cap_rows, lambda r: with_old_version(r, outlives_a_chat), upto=5)
    assert g["verdict"] == "FAIL" and any("while an old version of a chat was kept" in f for f in g["fails"])

    def unknown(b, was):                                # a branch nobody's edit explains
        b["memory"]["records"].append({"chat_id": None, "kind": "branch", "tokens": was + 1})
        b["memory"]["kv_backings"] += 1
    g = gate_of(cap_doc, cap_rows, lambda r: with_old_version(r, unknown), upto=5)
    assert any("records not written down before the run" in f for f in g["fails"])


def test_no_displaced_chat_after_the_fourth_is_void(cap_doc, cap_rows):
    g = gate_of(cap_doc, cap_rows, lambda r: [x["memory"].__setitem__("losses", []) for x in r.values()])
    assert any("nothing was displaced" in s for s in g["voids"])


def test_F11_capacity_grades_only_at_its_settings(cap_doc, cap_rows):
    assert gate_of(cap_doc, cap_rows, limit=60 * GB)["verdict"] == "VOID"
    assert gate_of(cap_doc, cap_rows, max_hot=4)["verdict"] == "VOID"
    assert gate_of(cap_doc, cap_rows, max_hot=1)["verdict"] == "PASS"
    g = gate_of(cap_doc, cap_rows, lambda r: r["capacity/B/t1"].__setitem__("prompt_tokens", 1000))
    assert any("capacity/B/t1: served prompt_tokens 1000 != frozen" in s for s in g["voids"])


def test_F12_completions_work_must_be_observed(cap_doc, cap_rows):
    def two(r):
        ws = r["capacity/completions/t1"]["memory"]["windows"]
        r["capacity/completions/t1"]["memory"]["windows"] = [ws[0], ws[-1]]
    g = gate_of(cap_doc, cap_rows, two)
    assert g["verdict"] == "VOID" and any("no prefill or decode window" in s for s in g["voids"])


def test_F13_capacity_grading_error_keeps_the_record(tmp_path, cap_doc, monkeypatch):
    def broken(*a, **k):
        raise TypeError("a row without cached_tokens")
    monkeypatch.setattr(M, "capacity_gate", broken)
    rc, out = run_capacity(tmp_path, cap_doc, monkeypatch)
    rec = json.loads(out.read_text())
    assert rc == 1 and len(rec["rows"]) == len(M.CAP_LAYOUT) and "cached_tokens" in rec["gate"]["error"]


def test_F16_freeze_capacity_extra_records(tmp_path):
    s1 = s1_file(tmp_path)
    assert freeze_capacity(s1, tmp_path / "c.json", ["root:r1", "branch:b2"]) == 0
    assert json.loads((tmp_path / "c.json").read_text())["expected_extra_records"] == ["branch:b2", "root:r1"]
    assert freeze_capacity(s1, tmp_path / "d.json", ["chat:x"]) == 2
    with pytest.raises(SystemExit):
        M.main(["freeze-capacity", "--s1-capacity", str(s1), "--out", str(tmp_path / "e.json"), "--extra-record"])
