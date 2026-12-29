"""Checker tests for the M87 stage 3 tg1 APC arm (`bench.m87_s3_tg1`, `bench.chain_ops`). Behaviour, not structure."""
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

BENCH = Path.cwd() / "benchmark"
if str(BENCH) not in sys.path:
    sys.path.insert(0, str(BENCH))

from bench import chain_ops as co  # noqa: E402
from bench import m87_s3_tg1 as M  # noqa: E402

KEYS = {"apc_max_hot": 2, "apc_memory_limit_gb": 45}
FLAGS = {"--apc-max-hot": "2", "--apc-memory-limit-gb": "45"}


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


def _fake_arm(role, tmp_path, first_reads, *, reset=True):
    """An arm object with correct cache facts and one scored item per entry of first_reads (cache.read of its first request)."""
    on = role == "apc"
    fp = {"apc": {"router": "1" if on else "0", "worker": "1" if on else "0"},
          "entry": dict(KEYS) if on else {}, "flags": dict(FLAGS) if on else {}}
    man = {"runtime": {"apc_enabled": "1" if on else "0", "arm_identity": fp}}
    rec = {"file": "inv.json", "expected_slots": ["s"], "manifest": "m.json"}
    if on and reset:
        rec["apc_pool_reset"] = {"enabled": True, "status": "cleared"}
    scored = {}
    for n, read in enumerate(first_reads):
        data = json.dumps({"messages": [{"info": {"role": "assistant", "tokens": {"cache": {"read": read}}}}]}).encode()
        f = tmp_path / f"exp{role}{n}.json"
        f.write_bytes(data)
        row = {"transcript_path": str(f), "evidence_sha256": {"export": hashlib.sha256(data).hexdigest()}}
        scored[f"c|oc|m|s1|python|i{n}"] = types.SimpleNamespace(source="row", row=row, strict_fail=False)
    return dict(role=role, manifests=[(rec, man)], table=types.SimpleNamespace(scored=scored), workdir=None)


# ---- reproduces a defect -------------------------------------------------------------------------------------------
def test_headline_verdict_does_not_pass_when_one_certifying_session_is_a_loss():
    """Spec D 3: the rule is per session (C173, clustered by item). The headline pools s1 and s2: a session that loses
    half its items next to one that gains half is reported PASS."""
    items = [f"m::python/p{i}" for i in range(40)]
    ship = {"s1": {i: 1 for i in items}, "s2": {i: int(n >= 20) for n, i in enumerate(items)}}
    apc = {"s1": {i: int(n >= 20) for n, i in enumerate(items)}, "s2": {i: 1 for i in items}}
    assert M.paired(ship, apc, ["s1"])["verdict"]["verdict"] == "LOSS"
    pooled = M.paired(ship, apc, ["s1", "s2"])
    assert pooled["verdict"]["verdict"] != "PASS", "pooled headline hides a LOSS session"


# ---- preserves an invariant ----------------------------------------------------------------------------------------
def test_equal_text_with_different_tool_arguments_is_a_difference():
    a = M.ordered_messages(_events(("m1", [("text", "go"), ("tool", "edit", {"path": "a.py"}, "ok")])), "a")
    b = M.ordered_messages(_events(("n1", [("text", "go"), ("tool", "edit", {"path": "b.py"}, "ok")])), "b")
    eq, ident, first = M.compare_item(a, b, {}, {})
    assert (eq, ident, first["kind"]) == (1, 0, "generation")


def test_an_item_whose_first_request_reused_cache_voids_either_arm(tmp_path):
    for role in ("shipped", "apc"):
        arm = _fake_arm(role, tmp_path, [0, 512])
        bad = M.arm_problems(arm)
        assert len(bad) == 1 and "512" in bad[0], (role, bad)
        assert M.arm_problems(_fake_arm(role, tmp_path, [0, 0])) == []


def test_an_apc_invocation_without_a_recorded_pool_reset_is_refused(tmp_path):
    assert M.arm_problems(_fake_arm("apc", tmp_path, [0], reset=False))


def test_a_shipped_arm_with_an_apc_fact_is_refused_and_an_apc_arm_without_one_too():
    on = {"apc": {"router": "1", "worker": "1"}, "entry": dict(KEYS), "flags": dict(FLAGS)}
    off = {"apc": {"router": "0", "worker": "0"}, "entry": {}, "flags": {}}
    assert co.cache_fact_problems("shipped", "1", off, strict=True)
    assert co.cache_fact_problems("shipped", "0", on, strict=True)
    assert co.cache_fact_problems("apc", "0", on, strict=True)
    assert co.cache_fact_problems("apc", "1", off, strict=True)
    assert co.cache_fact_problems("apc", "1", on, strict=True) == []
    assert co.cache_fact_problems("shipped", "0", off, strict=True) == []


def test_env_tripwire_accepts_exactly_the_apc_environment_and_refuses_a_shipped_one():
    base = "MLX_SERVE_CONFIG=/x/main_models.yaml MLX_VLM_CACHE_SESSION_MAX=1 "
    apc = " ".join(f"{k}={v}" for k, v in co.APC_ENV.items())
    assert co.env_tripwires(base + apc, "/x/main_models.yaml", "apc") == []
    assert co.env_tripwires(base + apc, "/x/main_models.yaml", "shipped")
    assert co.env_tripwires(base, "/x/main_models.yaml", "apc")
    # the registry keys travel as MLX_VLM_APC_* in the worker: they are not APC_* variables of the arm
    assert co.env_tripwires(base + apc + " MLX_VLM_APC_MAX_HOT=2", "/x/main_models.yaml", "apc") == []


def test_compare_item_cutoff_and_prompt_mismatch_stop_the_equal_run():
    a = M.ordered_messages(_events(("m1", [("text", "a")]), ("m2", [("text", "b")])), "a")
    b = M.ordered_messages(_events(("n1", [("text", "a")])), "b")
    eq, ident, first = M.compare_item(a, b, {}, {})
    assert (eq, ident, first["kind"]) == (1, 1, "cutoff")
    eq, ident, first = M.compare_item(a, a, {"m1": 10}, {"m1": 11})
    assert (eq, ident, first["kind"]) == (0, 0, "prompt_tokens")


def test_a_dnf_slot_scores_zero_even_with_a_passing_row():
    dnf = types.SimpleNamespace(source="dnf", strict_fail=False, row={"passed": True, "converged": True})
    ok = types.SimpleNamespace(source="row", strict_fail=False, row={"passed": True, "converged": True})
    nc = types.SimpleNamespace(source="row", strict_fail=False, row={"passed": True, "converged": False})
    assert (M.strict(dnf), M.strict(ok), M.strict(nc)) == (0, 1, 0)


def test_paired_difference_is_apc_minus_shipped_and_ignores_items_not_in_every_session():
    items = [f"m::python/p{i}" for i in range(40)]
    ship = {s: {i: 1 for i in items} for s in ("s1", "s2")}
    apc = {s: {i: int(n >= 4) for n, i in enumerate(items)} for s in ("s1", "s2")}
    r = M.paired(ship, apc, ["s1", "s2"])
    assert r["delta"] < 0 and r["n_items"] == 40


# ---- new behaviour the candidate's tests leave unasserted -----------------------------------------------------------
def test_share_of_messages_counts_every_message_including_items_without_a_transcript(tmp_path):
    """Spec: 'with their share of all messages'. A DNF item has no transcript; its messages are not in the denominator,
    so the share is over compared items only (recorded as such)."""
    dnf = types.SimpleNamespace(source="dnf", row=None, strict_fail=True)
    out = M.compare_messages({"m::python/a": dnf}, {"m::python/a": dnf}, None, "s1")
    assert out["messages"] == 0 and out["share_equal_input"] is None
    assert out["items"][0]["kind"] == "not_compared"


# ================= round 3 (re-check of the fix round) =================
REAL_EXPORT = BENCH / "bench/tests/fixtures/p586/export.json"


def _apc_arm_with_bracket(tmp_path, n_requests, served):
    msgs = [{"type": "assistant", "id": f"m{i}", "finish": "stop", "tokens": {"cache": {"read": 0 if i == 0 else 5}},
             "content": [{"type": "text", "text": "x"}]} for i in range(n_requests)]
    data = json.dumps({"messages": msgs}).encode()
    f = tmp_path / "exp.json"
    f.write_bytes(data)
    row = {"transcript_path": str(f), "evidence_sha256": {"export": hashlib.sha256(data).hexdigest()}, "request_usage": []}
    fp = {"apc": {"router": "1", "worker": "1"}, "entry": dict(KEYS), "flags": dict(FLAGS)}
    man = {"runtime": {"apc_enabled": "1", "arm_identity": fp}}
    rec = {"file": "inv.jsonl", "expected_slots": ["s"], "manifest": "m.json",
           "apc_pool_reset": {"enabled": True, "status": "cleared"}}
    if served is not None:
        rec["apc_served"] = served
    scored = {"c|oc|m|s1|python|i0": types.SimpleNamespace(source="row", row=row, strict_fail=False, file="inv.jsonl")}
    return dict(role="apc", doc={"chain_config": {"schedule": {"params": {"one_item_per_invocation": True}}}},
                manifests=[(rec, man)], table=types.SimpleNamespace(scored=scored), workdir=None)


# preserves an invariant: the real committed export is readable and its first request is cold
def test_real_committed_export_is_read_by_the_first_request_and_message_readers():
    doc = json.loads(REAL_EXPORT.read_text())
    msgs = M.assistant_messages(doc, "real")
    assert len(msgs) == 3 and msgs[0]["tokens"]["cache"]["read"] == 0
    em = M.export_messages(doc, "real")
    assert len(em) == 3 and em[0][1][0][0] == "reasoning"


# new behaviour: the APC-service rule
@pytest.mark.parametrize("served,ok", [
    (None, False),
    ({"delta": {"exact_hits": 0, "restored_tokens": 0}, "routes": {"cold": 2}, "route_restored_tokens": 0}, False),
    ({"delta": {"exact_hits": 0, "restored_tokens": 0}, "routes": {"cold": 1, "live": 1}, "route_restored_tokens": 900}, True),
    ({"delta": {"exact_hits": 1, "restored_tokens": 50}, "routes": {}, "route_restored_tokens": 0}, True),
])
def test_an_item_of_two_requests_counts_as_apc_only_when_something_was_restored(tmp_path, served, ok):
    bad = M.arm_problems(_apc_arm_with_bracket(tmp_path, 2, served))
    assert (bad == []) is ok, bad


def test_a_single_request_item_needs_no_restore(tmp_path):
    assert M.arm_problems(_apc_arm_with_bracket(tmp_path, 1, None)) == []


def _maps(lose_s1):
    items = [f"m::python/p{i}" for i in range(40)]
    ship = {"s1": {i: 1 for i in items}, "s2": {i: 1 for i in items}, "reload": {i: 1 for i in items}}
    apc = {s: dict(ship[s]) for s in ship}
    if lose_s1:
        apc["s1"] = {i: int(n >= 8) for n, i in enumerate(items)}
    return ship, apc


# new behaviour: the verdict states
def test_verdict_is_diagnostic_for_a_smoke_a_missing_session_or_control_and_pass_only_on_a_full_clean_run():
    ship, apc = _maps(False)
    assert M.decide(ship, apc, smoke=True, sessions=["reload", "s1", "s2"])["result"] == "diagnostic"
    assert M.decide(ship, apc, smoke=False, sessions=["reload", "s1"])["result"] == "diagnostic"
    assert M.decide(ship, apc, smoke=False, sessions=["s1", "s2"])["result"] == "diagnostic"
    assert M.decide(ship, apc, smoke=False, sessions=["reload", "s1", "s2"])["result"] == "PASS"
    ship, apc = _maps(True)
    assert M.decide(ship, apc, smoke=False, sessions=["reload", "s1", "s2"])["result"] != "PASS"
    assert M.certification({})["state"] == "pending"


# new behaviour: a DNF in one arm leaves the other arm's requests in the denominator
def test_an_item_that_is_a_dnf_in_one_arm_counts_the_other_arms_requests(tmp_path):
    data = REAL_EXPORT.read_bytes()
    f = tmp_path / "e.json"
    f.write_bytes(data)
    row = {"transcript_path": str(f), "evidence_sha256": {"export": hashlib.sha256(data).hexdigest()}, "request_usage": []}
    ok = types.SimpleNamespace(source="row", row=row)
    dnf = types.SimpleNamespace(source="dnf", row=None)
    out = M.compare_messages({"k": ok}, {"k": dnf}, None, "s1")
    assert out["messages"] == 3 and out["equal_input"] == 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
