"""M87 stage 3 D 3, end to end on the fake probe: a shipped and an APC tg1 smoke chain (`--cache`), then `bench.m87_s3_tg1`
`check` and `compare` on their out-roots; plus the message comparison and the identity refusal on synthetic inputs."""
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
import types

import pytest
import yaml

from bench import m87_s3_tg1 as M
from bench.tests import test_c147_chain_runner as H

PICK1 = H.PICK1
KEYS = {"apc_max_hot": 2, "apc_memory_limit_gb": 45}
FLAGS = {"--apc-max-hot": "2", "--apc-memory-limit-gb": "45"}
# the opencode v2 export shape the tg1 probe writes (tests/fixtures/p586/export.json): two requests, the first cold
EXPORT = json.dumps({"messages": [
    {"type": "user", "id": "u1", "text": "task"},
    {"type": "assistant", "id": "m1", "finish": "tool-calls", "tokens": {"input": 7, "cache": {"read": 0}},
     "content": [{"type": "reasoning", "text": "read it first"},
                 {"type": "tool", "id": "c1", "name": "read", "state": {"status": "completed", "input": {"path": "a.py"},
                                                                         "content": [{"type": "text", "text": "x = 1"}]}}]},
    {"type": "assistant", "id": "m2", "finish": "stop", "tokens": {"input": 3, "cache": {"read": 7}},
     "content": [{"type": "text", "text": "done."}]}]})
LIVE = {"routes": {"cold": 1, "live": 1}, "delta": {"exact_hits": 0, "restored_tokens": 0}, "route_restored_tokens": 7}


class ApcFakeOps(H.FakeOps):
    served = LIVE

    def apc_reset(self, model):
        self._c("apc_reset", model)
        return {"enabled": True, "status": "cleared", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "in_flight_polls": 1, "counters_after_reset": {"exact_hits": 0, "restored_tokens": 0}, "log_offset": 0}

    def apc_after_item(self, model, reset):
        self._c("apc_after_item", model)
        return dict(self.served, counters_after_item={"exact_hits": 0, "restored_tokens": 0})


def _facts(cache, stack):
    on = cache == "apc"
    fp = {"fake": True, "model": PICK1, "apc": {"router": "1" if on else "0", "worker": "1" if on else "0"},
          "entry": dict(KEYS) if on else {}, "flags": dict(FLAGS) if on else {}}
    return {"runtime.apc_enabled": "1" if on else "0", "runtime.arm_identity": fp, "git.stack_head": stack}


def _arm(tmp_path, cache, out, *, facts=True, stack="a" * 40, one_item=True):
    ops = (ApcFakeOps if cache == "apc" else H.FakeOps)(tmp_path)
    reg = tmp_path / f"registry-{cache}.yaml"
    doc = yaml.safe_load(H.pinned_off_registry().read_text())
    if cache == "apc":
        next(m for m in doc["models"] if m["name"] == PICK1).update(KEYS)
    reg.write_text(yaml.safe_dump(doc, sort_keys=False))
    ops.overlay = str(reg)
    env = dict(wd=tmp_path, ops=ops, uni=tmp_path / "universe.json", lines=[], out=tmp_path / out)
    extra = {"FAKE_EXPORT_DOC": EXPORT, "FAKE_MANIFEST_OVERRIDE": json.dumps(_facts(cache, stack) if facts else {})}
    argv = ["chain", "s1", "reload", "--smoke", "--probe-code-sha", "9" * 64, "--models", PICK1, "--cache", cache]
    if one_item and cache == "shipped":
        argv.append("--one-item-per-invocation")
    rc = H.run(env, argv, extra_env=extra, registry=reg, timeout=50)
    return rc, env


def _edited_copy(src, dst, edit):
    shutil.copytree(src, dst)
    doc = json.loads((dst / "chain.json").read_text())
    edit(doc)
    (dst / "chain.json").write_text(json.dumps(doc))
    return dst


def test_two_smoke_arms_check_and_compare_and_the_tool_says_no(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    (tmp_path / "universe.json").write_text(json.dumps({"items": {**{f"python/p{i}": {} for i in range(1, 4)},
                                                                  **{f"go/g{i}": {} for i in range(1, 4)}}}))
    rc, ship = _arm(tmp_path, "shipped", "tg1-shipped")
    assert rc == 0, ship["lines"][-5:]
    rc, apc = _arm(tmp_path, "apc", "tg1-apc", stack="b" * 40)
    assert rc == 0, apc["lines"][-5:]
    chain = json.loads((apc["out"] / "chain.json").read_text())
    assert chain["chain_config"]["schedule"]["params"]["cache"] == "apc"
    sdoc = json.loads((ship["out"] / "chain.json").read_text())
    assert "cache" not in sdoc["chain_config"]["schedule"]["params"]
    invs = chain["progress"]["invocations"]
    # one item per invocation, the pool emptied before each (and so after the A4 gate), the bracket closed after each
    assert len(invs) == 5 and all(len(r["expected_slots"]) == 1 and r["apc_pool_reset"]["status"] == "cleared"
                                  and r["apc_served"]["routes"] == LIVE["routes"] for r in invs)
    calls = [c[0] for c in apc["ops"].calls if c[0] in ("a4_gate", "apc_reset", "apc_after_item")]
    assert calls.count("apc_reset") == calls.count("apc_after_item") == 5 and calls.index("a4_gate") < calls.index("apc_reset")
    assert calls[calls.index("apc_reset"):][:2] == ["apc_reset", "apc_after_item"]
    assert not [c for c in ship["ops"].calls if c[0] in ("apc_reset", "apc_after_item")]
    # the shipped arm in the same shape: one item per invocation, nothing of APC recorded
    assert len(sdoc["progress"]["invocations"]) == 5 and all(
        len(r["expected_slots"]) == 1 and "apc_pool_reset" not in r and "apc_served" not in r
        for r in sdoc["progress"]["invocations"])

    assert M.main(["check", "--root", str(ship["out"]), "--cache", "shipped", "--workdir", str(tmp_path)]) == 0
    assert M.main(["check", "--root", str(apc["out"]), "--cache", "apc", "--workdir", str(tmp_path)]) == 0
    assert M.main(["check", "--root", str(ship["out"]), "--cache", "apc", "--workdir", str(tmp_path)]) == 2

    out = tmp_path / "cmp.json"
    with pytest.raises(M.Refused, match="stack_head"):          # an unnamed commit difference refuses
        M.compare(ship["out"], apc["out"], workdir=tmp_path)
    assert M.main(["compare", "--shipped", str(ship["out"]), "--apc", str(apc["out"]), "--out", str(out),
                   "--stack-commit", "aaaaaaa:bbbbbbb", "--workdir", str(tmp_path)]) == 0
    text = out.read_text()
    doc = json.loads(text)
    assert str(tmp_path) not in text and "certified" not in text.lower()
    assert doc["shipped"]["out_root"] == "$STACK_WORKDIR/tg1-shipped" and doc["shape"] == "one_item"
    v = doc["verdict"]
    assert v["result"] == "diagnostic" and "a smoke" in v["why"] and "['s2']" in v["why"]      # never PASS on a smoke
    assert v["certifying_sessions"] == ["s1"] and v["paired"]["delta"] == 0
    assert doc["certification"]["state"] == "pending" and doc["certification"]["open"][-1]["kind"] == "two_judge_panel"
    assert set(doc["identity"]["registry_sha256"]) == {"shipped", "apc"}
    assert doc["identity"]["registry_diff"].startswith("not checked by this tool")
    assert doc["sessions"]["reload"]["role"] == "control" and doc["reload_control"]["apc"]["n_items"] == 1
    assert doc["sessions"]["s1"]["shipped"]["strict_rate"] == doc["sessions"]["s1"]["apc"]["strict_rate"] == 1.0
    msgs = doc["sessions"]["s1"]["messages"]
    assert (msgs["messages"], msgs["equal_input"], msgs["identical"], msgs["share_equal_input"]) == (8, 8, 8, 1.0)
    assert M.main(["compare", "--shipped", str(ship["out"]), "--apc", str(apc["out"]), "--out", str(out),
                   "--stack-commit", "aaaaaaa:bbbbbbb"]) == 2                 # never overwritten

    # Sol 12: arms of different shape are refused (a shipped chain as today: many items per invocation)
    many = _edited_copy(ship["out"], tmp_path / "tg1-shipped-many",
                        lambda d: d["chain_config"]["schedule"]["params"].pop("one_item_per_invocation"))
    with pytest.raises(M.Refused, match="different shapes"):
        M.compare(many, apc["out"], stack=("aaaaaaa", "bbbbbbb"), workdir=tmp_path)

    # F2 / Sol 13: an APC item of two requests that restored nothing from the pool is not an APC item; both tools name it
    def cold(d):
        rec = d["progress"]["invocations"][0]
        rec["apc_served"].update(routes={"cold": 2}, route_restored_tokens=0)
        return rec
    bypass = _edited_copy(apc["out"], tmp_path / "tg1-apc-cold", cold)
    slot = json.loads((bypass / "chain.json").read_text())["progress"]["invocations"][0]["expected_slots"][0]
    capsys.readouterr()
    assert M.main(["check", "--root", str(bypass), "--cache", "apc", "--workdir", str(tmp_path)]) == 2
    assert f"PROBLEM {slot}: not an APC item: 2 requests" in capsys.readouterr().out
    with pytest.raises(M.Refused, match=f"{slot}: not an APC item"):
        M.compare(ship["out"], bypass, stack=("aaaaaaa", "bbbbbbb"), workdir=tmp_path)

    # two caches never share an out-root: the APC chain refuses the shipped arm's record
    rc, _ = _arm(tmp_path, "apc", "tg1-shipped", stack="b" * 40)
    assert rc == 2


def test_an_apc_arm_whose_manifest_shows_no_apc_is_aborted_at_the_barrier(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    (tmp_path / "universe.json").write_text(json.dumps({"items": {**{f"python/p{i}": {} for i in range(1, 4)},
                                                                  **{f"go/g{i}": {} for i in range(1, 4)}}}))
    rc, apc = _arm(tmp_path, "apc", "tg1-apc", facts=False)
    assert rc == 2 and H.log_has(apc, "APC")


def _events(*msgs):
    lines = []
    for mid, parts in msgs:
        for p in parts:
            if p[0] == "text":
                lines.append({"type": "text", "part": {"messageID": mid, "text": p[1]}})
            else:
                lines.append({"type": "tool_use", "part": {"messageID": mid, "tool": p[1], "state": {
                    "status": "completed", "input": p[2], "output": p[3]}}})
    return ("\n".join(json.dumps(x) for x in lines) + "\n").encode()


def test_messages_with_equal_visible_input_are_compared_byte_by_byte():
    a = M.ordered_messages(_events(("m1", [("tool", "read", {"p": "x"}, "X")]), ("m2", [("text", "done.")])), "a")
    b = M.ordered_messages(_events(("n1", [("tool", "read", {"p": "x"}, "X")]), ("n2", [("text", "done!")])), "b")
    assert M.compare_item(a, a, {}, {}) == (2, 2, {"k": None, "kind": "identical"})
    eq, ident, first = M.compare_item(a, b, {}, {})
    assert (eq, ident, first["kind"], first["k"], first["byte"]) == (2, 1, "generation", 1, 14)
    c = M.ordered_messages(_events(("n1", [("tool", "read", {"p": "x"}, "Y")]), ("n2", [("text", "done.")])), "c")
    assert M.compare_item(a, c, {}, {})[:2] == (1, 1) and M.compare_item(a, c, {}, {})[2]["kind"] == "environment"
    # the rendered prompt token count is part of the visible input: unequal counts end the equal-input run
    assert M.compare_item(a, a, {"m1": 100, "m2": 140}, {"m1": 100, "m2": 141})[:2] == (1, 1)


def test_the_paired_difference_is_apc_minus_shipped_under_the_c173_rule():
    items = [f"m::python/p{i}" for i in range(40)]
    shipped = {s: {i: 1 for i in items} for s in ("s1", "s2")}
    worse = {s: {i: int(n >= 10) for n, i in enumerate(items)} for s in ("s1", "s2")}        # APC loses 10 of 40
    got = M.paired(shipped, worse, ["s1", "s2"])
    assert got["delta"] == -0.25 and got["verdict"]["verdict"] == "LOSS"
    same = M.paired(shipped, shipped, ["s1", "s2"])
    assert same["delta"] == 0 and same["verdict"]["verdict"] == "PASS"                  # 40 concordant items: bound < 10 pp


def test_the_verdict_is_pass_only_on_a_full_run_without_a_losing_session():
    """F1 / GLM T6 / Sol 15: joint C173 with each session beside it; a joint PASS beside a LOSS session is UNDECIDED; a
    smoke, a missing certifying session or reload control is diagnostic."""
    items = [f"m::python/p{i}" for i in range(80)]
    ship = {"s1": {i: 1 for i in items}, "s2": {i: int(n >= 8) for n, i in enumerate(items)}, "reload": {i: 1 for i in items}}
    apc = {"s1": {i: int(n >= 8) for n, i in enumerate(items)}, "s2": {i: 1 for i in items}, "reload": {i: 1 for i in items}}
    full = ["reload", "s1", "s2"]
    v = M.decide(ship, apc, smoke=False, sessions=full)
    assert v["paired"]["c173"]["verdict"] == "PASS" and v["paired"]["per_session"]["s1"]["verdict"] == "LOSS"
    assert v["result"] == "UNDECIDED" and "['s1']" in v["why"]
    assert M.decide(ship, ship, smoke=False, sessions=full)["result"] == "PASS"
    for kw, why in ((dict(smoke=True, sessions=full), "a smoke"), (dict(smoke=False, sessions=["reload", "s1"]), "['s2']"),
                    (dict(smoke=False, sessions=["s1", "s2"]), "reload control")):
        got = M.decide(ship, ship, **kw)
        assert got["result"] == "diagnostic" and why in got["why"]
    differs = {"messages": {"items": [{"id": "m::python/p1", "first_difference": {"kind": "generation", "k": 3, "byte": 9}},
                                      {"id": "m::python/p2", "first_difference": {"kind": "identical", "k": None}}]}}
    c = M.certification({"s1": differs})
    assert c["state"] == "pending" and [o["kind"] for o in c["open"]] == ["message_differs_on_equal_input", "two_judge_panel"]
    assert c["open"][0]["item"] == "m::python/p1" and c["open"][0]["k"] == 3


def _slot(tmp_path, name, export, usage=None, source="row"):
    data = json.dumps(export).encode()
    f = tmp_path / f"{name}.json"
    f.write_bytes(data)
    row = {"transcript_path": str(f), "evidence_sha256": {"export": hashlib.sha256(data).hexdigest()},
           "request_usage": usage or []}
    return types.SimpleNamespace(source=source, row=row, strict_fail=False)


def _asst(mid, *content, finish="tool-calls"):
    return {"type": "assistant", "id": mid, "finish": finish, "tokens": {"cache": {"read": 0}}, "content": list(content)}


def _tool(error=None, output="ok"):
    state = {"status": "error", "input": {"cmd": "go test"}, "error": error} if error else {
        "status": "completed", "input": {"cmd": "go test"}, "content": [{"type": "text", "text": output}]}
    return {"type": "tool", "id": "x", "name": "bash", "state": state}


def test_messages_hold_reasoning_and_tool_errors_and_every_request_stands_in_the_denominator(tmp_path):
    """Sol 14 / F5: the real export (P586 fixture, a tg1 item) holds reasoning; a failed tool's error text is compared;
    a request with no visible output and the requests of an item missing in one arm stay in the denominator, listed."""
    real = (Path(H.__file__).parent / "fixtures/p586/export.json").read_bytes()
    reqs = M.ordered_messages(real, "p586")
    assert len(reqs) == 3 and reqs[0][1][0][0] == "reasoning" and reqs[0][1][0][1].startswith("Let's start")
    assert M.first_request_reuse(_slot(tmp_path, "real", json.loads(real)).row, None, "p586") == 0
    # two equal-length error texts used to compare equal (both `None`)
    e1 = {"messages": [_asst("m1", _tool(error="exit 1: FAIL a")), _asst("m2", {"type": "text", "text": "fix"})]}
    e2 = {"messages": [_asst("n1", _tool(error="exit 1: FAIL b")), _asst("n2", {"type": "text", "text": "fix"})]}
    eq, ident, first = M.compare_item(M.export_messages(e1, "a"), M.export_messages(e2, "b"), {}, {})
    assert (eq, ident, first["kind"], first["k"]) == (1, 1, "environment", 0)
    ev = [M.ordered_messages(_error_events(err), "e") for err in ("exit 1: FAIL a", "exit 1: FAIL b")]
    assert M.compare_item(ev[0], ev[1], {}, {})[2]["kind"] == "environment"
    # the export lacks a recorded request (killed before it was exported); an item is a DNF in the APC arm
    silent = {"messages": [_asst("m1", _tool()), _asst("m2", finish="error")]}
    ship = {"m::go/a": _slot(tmp_path, "sa", silent, usage=[["m1", 5, 100, 1], ["m2", 0, 120, 1], ["m3", 0, 130, 1]]),
            "m::go/b": _slot(tmp_path, "sb", silent)}
    apc = {"m::go/a": _slot(tmp_path, "aa", silent, usage=[["m1", 5, 100, 1], ["m2", 0, 120, 1], ["m3", 0, 130, 1]]),
           "m::go/b": types.SimpleNamespace(source="dnf", row=None, strict_fail=True)}
    out = M.compare_messages(ship, apc, None, "s1")
    a, b = out["items"]
    assert (out["messages"], out["equal_input"], out["not_equal_input"]) == (5, 3, 2)
    assert {"k_from": 1, "k_to": 1, "why": "no visible output in either arm"} in a["listed"]
    assert a["recorded_not_in_export"] == {"shipped": 1, "apc": 1}
    assert b["kind"] == "not_compared" and b["requests"] == 2 and "apc arm" in b["listed"][0]["why"]


def _error_events(error):
    line = {"type": "tool_use", "part": {"messageID": "m1", "tool": "bash", "state": {
        "status": "error", "input": {"cmd": "go test"}, "error": error}}}
    return (json.dumps(line) + "\n").encode()


def test_identity_refuses_any_difference_but_the_cache_and_named_commits():
    base = dict(chain_config={"x": 1}, predictor="mtp", mode="chain", smoke=False, lifecycle={}, campaign_core=None,
                frozen_prompt_date="Mon Jan 05 2026", policy_sha256="c" * 64, pinned={}, runtime={"g": 1},
                sampling_profile="deployed", fingerprint={PICK1: {"flags": {"--kv-bits": "4"}}}, stack_head="a" * 40,
                submodules={"src/mlx-vlm": "1" * 40}, serving_path={"src/mlx-vlm": "5" * 64})
    assert M.identity_problems(base, dict(base)) == ([], {})
    other = dict(base, fingerprint={PICK1: {"flags": {"--kv-bits": "8"}}})
    assert M.identity_problems(base, other)[0] == ["fingerprint differs"]
    fork = dict(base, submodules={"src/mlx-vlm": "2" * 40}, serving_path={"src/mlx-vlm": "6" * 64})
    assert "not named" in M.identity_problems(base, fork)[0][0]
    assert M.identity_problems(base, fork, forks={"src/mlx-vlm": ("1111111", "2222222")}) == (
        [], {"src/mlx-vlm": ["1" * 40, "2" * 40]})
    assert M._fp_core({"apc": {"router": "1"}, "entry": dict(KEYS, a=1), "flags": dict(FLAGS)}) == {"entry": {"a": 1}, "flags": {}}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
