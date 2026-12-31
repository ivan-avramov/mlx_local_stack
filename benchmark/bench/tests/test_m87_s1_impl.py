"""M87 stage 1 served instruments I2 / I3 (`bench.m87_s1_served`): mocked (no model, no GPU, no router).

Real temporary git repositories for the arms and their proof; a content-dependent fake tokenizer for the freeze; a fake
router + worker on serial APC for the runs; the compare and the capacity gate on scripted records, including the offline
sensitivity checks of the spec's "Acceptance criteria (instrument)".
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests import m86_w4_served_impl_support as W4S


# ------------------------------------------------------------------------------------------------- shared world
@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87w")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def records(world):
    root = world["root"] / "runs"
    root.mkdir()
    out = {}
    for arm in MS.ARMS:
        rc, path, live = S.run_arm(world, arm, root)
        assert rc == 0, (arm, path.with_name(path.name + ".aborted.json").read_text()
                         if path.with_name(path.name + ".aborted.json").exists() else None)
        out[arm] = json.loads(path.read_text())
    return out


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def verdict(world, recs):
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    # v0.2.5: compare refuses without V's tokenizer (no prompt-only fallback): the fake world's tokenizer
    return MS.compare(recs, sdoc, ssha, ids, isha, proof, psha, tokenizer=S.FakeTok(), source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def sent_ids(world, row):
    """The templated ids the row was sent with: the frozen fixed prefix + the recorded tail."""
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == row["id"])
    return list(world["ids"][row["id"]][: f["fixed_len"]]) + row["prompt_ids_tail"]


def set_route(world, row, route, b):
    row["route"]["route"], row["route"]["restored_tokens"] = route, b
    row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
    row["expected_prefix_sha256"] = MS.fingerprint(sent_ids(world, row), b)     # v0.2.5 label
    if row.get("cached_tokens") is not None:
        row["cached_tokens"] = b


def set_reply(row, field, text):
    """v0.2.5: a different served response is a different stored reply AND its digest (a digest alone is a corrupted
    record, refused)."""
    row["reply"][field] = text
    row["identity"][f"{field}_sha256"] = MS.reply_digest(field, text)
    row["identity_sha256"] = MS.sha256_bytes(MS.canon(row["identity"]))


# ================================================================================================ registry / arms
def test_arm_registry_text_inserts_only_the_keys():
    base = W4S.REGISTRY_YAML
    t = MS.arm_registry_text(base, "new1")
    assert "    apc_max_hot: 1\n    apc_memory_limit_gb: 45\n" in t
    assert t.replace("    apc_max_hot: 1\n    apc_memory_limit_gb: 45\n", "") == base
    assert MS.arm_registry_text(base, "old") == base
    assert "apc_memory_limit_gb" not in MS.arm_registry_text(base, "new4")
    assert MS.registry_change_problems(base, t, "new1") == []
    assert MS.registry_change_problems(base, MS.arm_registry_text(base, "new4"), "new4") == []


@pytest.mark.parametrize("edit,needle", [
    (lambda t: t.replace("apc_max_hot: 1", "apc_max_hot: 2"), "apc_max_hot=2"),
    (lambda t: t.replace("apc_memory_limit_gb: 45", "apc_memory_limit_gb: 45.0"), "apc_memory_limit_gb=45.0"),
    (lambda t: t.replace("kv_bits: 4", "kv_bits: 8"), "differs beyond the policy keys"),
    (lambda t: t.replace("temperature: 0.7", "temperature: 0.6"), "another model entry differs"),
    (lambda t: t.replace("mlx_port: 8091", "mlx_port: 8092"), "differs outside models"),
    (lambda t: t.replace("    apc_max_hot: 1\n", "    apc_max_hot: 1\n    apc_extra: 3\n"), "differs beyond"),
])
def test_registry_change_refuses_anything_beyond_the_keys(edit, needle):
    base = W4S.REGISTRY_YAML
    bad = MS.registry_change_problems(base, edit(MS.arm_registry_text(base, "new1")), "new1")
    assert bad and any(needle in x for x in bad), bad


def test_registry_refuses_a_base_already_carrying_a_key():
    base = W4S.REGISTRY_YAML.replace("    kv_bits: 4\n", "    kv_bits: 4\n    apc_max_hot: 3\n")
    with pytest.raises(MS.Refused):
        MS.arm_registry_text(base, "new1")


def test_proof_records_every_arm(world):
    proof = json.loads(Path(world["proof"]).read_text())
    assert proof["schema"] == MS.SCHEMA_PROOF and sorted(proof["arms"]) == sorted(MS.ARMS)
    assert proof["arms"]["old"]["tree_diff"] == []
    assert sorted(e["path"] for e in proof["arms"]["new1"]["tree_diff"]) == sorted(
        ["main_models.yaml", "src/mlx-serve", "src/mlx-vlm"])
    assert proof["arms"]["new4"]["policy_keys"] == {"apc_max_hot": 4}


def test_proof_refuses_swapped_pins(world):
    swapped = {"old": world["shas"]["new"], "new": world["shas"]["old"]}
    with pytest.raises(MS.Refused):
        MS.prove(world["arms_dir"], world["base"], swapped)


def test_proof_refuses_an_extra_tree_change(world, tmp_path):
    wt = tmp_path / "extra"
    MS.make_arm(world["repo"], world["base"], wt, "new2", world["shas"], sync=False)
    (wt / "benchmark" / "tool.py").write_text("print('changed')\n")
    S.W4S.sh(["git", "commit", "-q", "-am", "extra"], wt)
    with pytest.raises(MS.Refused):
        MS.arm_proof(wt, "new2", world["base"], world["shas"])


def test_proof_refuses_a_registry_change_on_old(world, tmp_path):
    wt = tmp_path / "oldreg"
    MS.make_arm(world["repo"], world["base"], wt, "old", world["shas"], sync=False)
    (wt / "main_models.yaml").write_text(MS.arm_registry_text(W4S.REGISTRY_YAML, "new1"))
    S.W4S.sh(["git", "commit", "-q", "--amend", "-am", "old with keys"], wt)
    with pytest.raises(MS.Refused):
        MS.arm_proof(wt, "old", world["base"], world["shas"])


def test_make_arms_refuses_outside_workdir(world, tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    (tmp_path / "wd").mkdir()
    a = argparse.Namespace(repo=str(world["repo"]), out_dir=str(tmp_path / "elsewhere"), base="HEAD", no_sync=True)
    assert MS.cmd_make_arms(a) == MS.EXIT_REFUSED


# ========================================================================================================== freeze
def test_freeze_writes_schedule_ids_and_table(world):
    doc = world["schedule_doc"]
    assert [c for c in MS.CASES if c not in {r["case"] for r in doc["requests"]}] == []
    assert Path(str(world["schedule"]) + ".table.md").read_text().startswith("# M87 s1 served schedule")
    assert MS.schedule_problems(doc, world["ids"]) == []
    dry = doc["dry_route"]
    assert min(dry["c"].values()) >= MS.MIN_C and min(dry["a"].values()) >= MS.MIN_A
    assert min(dry["a_witness"].values()) >= 1
    cr = doc["facts"]["crossing"]
    assert cr["t2_lcp"] < MS.GATE_T <= cr["t2_tokens"] and cr["t1_tokens"] + MS.MAX_TOKENS < MS.GATE_T
    assert sum(1 for r in doc["requests"] if r["kind"] == "cancel") == 1
    p = next(r for r in doc["requests"] if r["id"] == "pressure/P/t1")
    assert p["prompt_tokens_frozen"] > MS.pressure_tokens(1_000_000, 100)


def test_freeze_bodies_are_deployed_and_seeded(world):
    for r in world["schedule_doc"]["requests"]:
        b = r["body"]
        assert b["seed"] == MS.rowschema.sample_seed(r["id"], 0, base=MS.SEED_BASE)
        assert b["enable_thinking"] is True and b["max_tokens"] == MS.MAX_TOKENS
        assert b["temperature"] == 0.5 and b["top_k"] == 20


def test_freeze_reuse_cells_bound_to_the_source_prefix(world):
    for r in world["schedule_doc"]["requests"]:
        n = len(r["carries"])
        for arm, e in r["expect"].items():
            reach_reply = n and r["lcp_any"] >= r["fixed_len"]
            assert e["hi"] == r["lcp_any"] + ((n + 1) * MS.REPLY_SPAN if reach_reply else 0) + MS.HI_SLACK
            if r["source"] and e["lo"]:
                assert e["lo"] == max(0, r["lo_base"] - MS.BOUNDARY_SLACK)
                assert r["lo_base"] <= min(r["lcp_source"], r["fixed_len"])


def test_freeze_multiturn_bodies_carry_placeholders_not_an_echo(world):
    """v0.2.2: no frozen assistant text anywhere; every later turn carries its chat's earlier served reply."""
    for r in world["schedule_doc"]["requests"]:
        asst = [m for m in r["body"]["messages"] if m["role"] == "assistant"]
        assert all(set(m) == {"role", "carry"} for m in asst), r["id"]
        assert MS.ECHO not in json.dumps(r["body"])
        if r["turn"] > 1:
            assert r["carries"], r["id"]
        assert r["fixed_len"] <= r["prompt_tokens_frozen"]
    d2 = next(r for r in world["schedule_doc"]["requests"] if r["id"] == "tool/D/t2")
    assert {"role": "tool", "carry_call": "tool/D/t1", "content": MS.TOOL_RESULT} in d2["body"]["messages"]


def test_fill_body_uses_the_arm_reply_and_refuses_a_missing_one(world):
    r = next(q for q in world["schedule_doc"]["requests"] if q["id"] == "tool/D/t2")
    call = {"id": "srv-1", "type": "function", "function": {"name": "get_weather", "arguments": "{}"}}
    b = MS.fill_body(r["body"], {"tool/D/t1": {"content": "c", "reasoning": "why", "tool_calls": [call]}})
    asst, tool = b["messages"][1], b["messages"][2]
    # v0.2.3: content + tool calls only, never the reasoning (the server's canonical retention strips thinking)
    assert asst == {"role": "assistant", "content": "c", "tool_calls": [call]}
    assert not any("reasoning" in k for m in b["messages"] for k in m)
    assert tool == {"role": "tool", "tool_call_id": "srv-1", "content": MS.TOOL_RESULT}
    with pytest.raises(MS.Refused):
        MS.fill_body(r["body"], {})
    with pytest.raises(MS.Refused, match="no tool call"):
        MS.fill_body(r["body"], {"tool/D/t1": {"content": "c", "reasoning": "", "tool_calls": []}})


def test_freeze_predicts_reuse_rows_for_rule_c(world):
    dry = world["schedule_doc"]["dry_route"]
    assert min(dry["c_reuse"].values()) >= MS.MIN_C_REUSE
    doc = S.deep(world["schedule_doc"])
    for r in doc["requests"]:
        if r["expect"]["old"]["nominal"] and r["expect"]["old"]["nominal"][0] != "cold":
            r["expect"]["old"]["nominal"] = None
    doc["dry_route"] = MS.dry_route(doc["requests"])
    assert any("reusing a cache" in x for x in MS.schedule_problems(doc))


def test_freeze_refuses_two_chats_sharing_a_retained_boundary_length(world):
    doc = S.deep(world["schedule_doc"])
    assert MS.window_overlaps(doc["retained_windows"]) == []
    q = next(r for r in doc["requests"] if r["id"] == "pressure/Q/t1")
    q["prompt_tokens_frozen"] = q["fixed_len"] = next(r for r in doc["requests"]
                                                       if r["id"] == "pressure/P/t1")["prompt_tokens_frozen"]
    doc["retained_windows"] = MS.retained_windows(doc["requests"])
    assert any("share a retained boundary" in x for x in MS.schedule_problems(doc))


def test_freeze_build_refuses_equal_sized_chats(world, monkeypatch, tmp_path):
    monkeypatch.setattr(MS, "CHAT_STEP", 0)
    a = S.freeze_args(world, tmp_path / "s.json")
    assert MS.cmd_freeze(a, tokenizer=S.FakeTok()) == MS.EXIT_REFUSED
    assert not (tmp_path / "s.json").exists()


def test_freeze_refuses_existing_out_and_missing_budget(world, tmp_path):
    assert MS.cmd_freeze(S.freeze_args(world, world["schedule"]), tokenizer=S.FakeTok()) == MS.EXIT_REFUSED
    a = S.freeze_args(world, tmp_path / "s.json", warm_budget_bytes=0)
    assert MS.cmd_freeze(a, tokenizer=S.FakeTok()) == MS.EXIT_REFUSED
    assert not (tmp_path / "s.json").exists()


def test_freeze_refuses_above_the_cap(world, tmp_path):
    a = S.freeze_args(world, tmp_path / "s.json", warm_budget_bytes=10 ** 12, warm_bytes_per_token=1)
    assert MS.cmd_freeze(a, tokenizer=S.FakeTok()) == MS.EXIT_REFUSED


def test_schedule_problems_catch_a_missing_case_and_an_undersized_set(world):
    doc = S.deep(world["schedule_doc"])
    doc["requests"] = [r for r in doc["requests"] if r["case"] != "tool"]
    assert any("missing" in x for x in MS.schedule_problems(doc))
    doc = S.deep(world["schedule_doc"])
    for r in doc["requests"]:
        r["expect"]["old"]["nominal"] = None
    doc["dry_route"] = MS.dry_route(doc["requests"])
    assert any("(c)" in x for x in MS.schedule_problems(doc))
    doc = S.deep(world["schedule_doc"])
    doc["requests"][3]["body"]["seed"] += 1
    assert any("body_sha256" in x for x in MS.schedule_problems(doc))


def test_load_schedule_refuses_a_foreign_ids_sidecar(world, tmp_path):
    doc = S.deep(world["schedule_doc"])
    p = tmp_path / "s.json"
    p.write_text(json.dumps(doc))
    ids = S.deep(world["ids"])
    ids["alt/A/t1"] = ids["alt/A/t1"][:-1]
    MS.ids_path(p).write_bytes(MS.ids_blob(ids))
    with pytest.raises(MS.Refused):
        MS.load_schedule(p)


# ============================================================================================================= run
def test_run_records_both_processes(world, records):
    for arm, rec in records.items():
        assert rec["status"] == "complete" and [p["process"] for p in rec["processes"]] == [1, 2]
        n = len(world["schedule_doc"]["requests"])
        assert all(len(p["rows"]) == n for p in rec["processes"])
        assert rec["apc_env"] == MS.APC_ENV and rec["limited"] is None
        for p in rec["processes"]:
            assert len(p["resets"]) == len(MS.CASES)
    r = rows(records["new1"], "alt/B/t1")[0]
    # 9e: the report is the stderr memory line carrying the route line's id (latest's, when present, must equal it)
    assert r["apc_memory_source"] == "stderr" and "compact" in MS.window_kinds(r["apc_memory"])
    c = rows(records["new1"], "cancel/C/t2")[0]
    assert c["cancel"]["terminal_outcome"] == "cancelled" and c["apc_memory_source"] == "terminal"


def test_clean_records_pass(world, records):
    v = verdict(world, records)
    assert v["overall"] == "PASS", {k: (c["verdict"], c["fail"][:2], c["inconclusive"][:2]) for k, c in v["checks"].items()}
    assert v["checks"]["a_new1"]["witnesses"]


def test_cmd_compare_exit_codes(world, records, tmp_path):
    paths = {arm: S.dump(tmp_path / f"{arm}.json", rec) for arm, rec in records.items()}
    a = argparse.Namespace(schedule=str(world["schedule"]), proof=str(world["proof"]), out=str(tmp_path / "v.json"),
                           tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok",
                           **{arm: str(p) for arm, p in paths.items()})
    sr = world["source_reader"]
    assert MS.cmd_compare(a, source_reader=sr) == MS.EXIT_PASS
    assert MS.cmd_compare(a, source_reader=sr) == MS.EXIT_REFUSED      # out exists
    bad = S.deep(records["new2"])
    set_route(world, rows(bad, "alt/A/t1")[0], "bypass", 0)
    a.new2, a.out = str(S.dump(tmp_path / "b.json", bad)), str(tmp_path / "v2.json")
    assert MS.cmd_compare(a, source_reader=sr) == MS.EXIT_VOID


def test_run_refuses_before_launch(world, tmp_path):
    made = []

    def factory(busy=(), power=None):
        def f(wt, registry, doc, log_path, extra_env=None):
            x = S.FakeLive("new1", wt, world["schedule_doc"])
            x.busy = list(busy)
            if power:
                x.power_state = power
            made.append(x)
            return x
        return f
    assert MS.cmd_run(S.run_args(world, "new1", tmp_path / "a.json"), live_factory=factory(busy=[8000])) == MS.EXIT_REFUSED
    weak = {"wattage_w": 96, "voltage_mv": 20000, "battery_pct": 50, "on_ac": True}
    assert MS.cmd_run(S.run_args(world, "new1", tmp_path / "b.json"), live_factory=factory(power=weak)) == MS.EXIT_REFUSED
    assert all("launch" not in x.order for x in made)
    # the wrong arm's worktree
    assert MS.cmd_run(S.run_args(world, "new1", tmp_path / "c.json", arm_worktree=str(world["arms"]["new2"])),
                      live_factory=factory()) == MS.EXIT_REFUSED
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("knob,value,needle", [
    ("transport_at", 3, "Transport"),
    ("pid_change_at", 2, "pid changed"),
    ("no_route_at", 4, "no SABLE_APC route line"),
    ("m50_error", "M50: owner", "M50"),
    ("descends_ok", False, "not the process this run launched"),
])
def test_run_faults_abort_and_stop(world, tmp_path, knob, value, needle):
    knobs = {knob: value}
    if knob == "transport_at":
        knobs["failure_evidence"] = {"pid_gone"}   # follow-up 9b: a measured transport fault aborts (1) with evidence
    rc, out, live = S.run_arm(world, "new1", tmp_path, **knobs)
    assert rc == MS.EXIT_ABORT
    assert not out.exists()
    rec = json.loads(out.with_name(out.name + ".aborted.json").read_text())
    assert rec["status"] == "aborted" and needle in rec["abort"], rec["abort"]
    assert live.stopped == 1


def test_run_aborts_on_missing_apc_env(world, tmp_path):
    env = {"MLX_VLM_CACHE_SESSION_MAX": "1", "APC_ENABLED": "1"}
    rc, out, live = S.run_arm(world, "new2", tmp_path, router_env=env)
    assert rc == MS.EXIT_ABORT and live.requests == 0
    assert "MLX_VLM_SERIAL_TEXT_APC" in json.loads(out.with_name(out.name + ".aborted.json").read_text())["abort"]


def test_run_aborts_when_the_worker_policy_differs(world, tmp_path):
    rc, out, live = S.run_arm(world, "new2", tmp_path, serial_override={"max_hot": 4, "memory_limit_bytes": MS.LIMIT_BYTES,
                                                                         "warm_budget_bytes": 1, "hot_count": 0})
    assert rc == MS.EXIT_ABORT and live.requests == 0
    assert "max_hot" in json.loads(out.with_name(out.name + ".aborted.json").read_text())["abort"]


def test_run_limit_smoke_is_never_compared(world, records, tmp_path):
    out = tmp_path / "smoke.json"

    def factory(wt, registry, doc, log_path, extra_env=None):
        return S.FakeLive("new1", wt, world["schedule_doc"])
    assert MS.cmd_run(S.run_args(world, "new1", out, limit=5), live_factory=factory) == MS.EXIT_PASS
    smoke = json.loads(out.read_text())
    assert smoke["limited"] == 5 and all(len(p["rows"]) == 5 for p in smoke["processes"])
    with pytest.raises(MS.Refused, match="smoke"):
        verdict(world, dict(records, new1=smoke))


def test_worker_log_path_from_router_env():
    assert MS.worker_log_path({"SABLE_MODEL_LOG_DIR": "/x/logs"}, None) == Path("/x/logs") / f"{MS.MODEL}.log"
    assert MS.worker_log_path({"TMPDIR": "/t"}, None) == Path("/t/mlx-manager-logs") / f"{MS.MODEL}.log"


def test_parse_route_and_memory_lines():
    text = ("noise\nSABLE_APC request=r1 route=apc restored_tokens=100 prefill_tokens=20 layers=64 replayed_tokens=3 "
            "reason=none\nSABLE_APC request=r1 memory {\"windows\": []}\n")
    r = MS.parse_routes(text)
    assert r == [{"request_id": "r1", "route": "apc", "restored_tokens": 100, "prefill_tokens": 20, "layers": 64,
                  "replayed_tokens": 3, "reason": "none"}]
    assert MS.parse_memory(text) == {"r1": {"windows": []}}


def test_apc_problems_disk_tier_and_old_serial():
    m = {"server": {"apc": {"enabled": True, "disk_enabled": True, "serial": {"max_hot": 1, "memory_limit_bytes":
                                                                            MS.LIMIT_BYTES, "warm_budget_bytes": 1}}}}
    assert any("disk" in x for x in MS.apc_problems("new1", {"apc_enabled": True}, m))
    assert any("serial pool" in x for x in MS.apc_problems("old", {"apc_enabled": True}, m))
    m4 = {"server": {"apc": {"enabled": True, "serial": {"max_hot": 4, "memory_limit_bytes": MS.LIMIT_BYTES,
                                                         "warm_budget_bytes": 1}}}}
    assert any("not ample" in x for x in MS.apc_problems("new4", {"apc_enabled": True}, m4))


# ================================================================================ compare: offline sensitivity checks
def test_one_digest_changed_fails(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t1"):            # a cold first turn: compared under (a) and (c)
        set_reply(r, "reasoning", "a different thought")     # a different served response (reasoning: never carried)
    v = verdict(world, recs)
    assert v["overall"] == "FAIL"
    assert "alt/A/t1" in v["checks"]["a_new1"]["fail"] and "alt/A/t1" in v["checks"]["c_new1"]["fail"]


def test_a_digest_not_hashing_its_identity_refuses(world, records):
    recs = S.deep(records)
    rows(recs["new4"], "alt/A/t1")[0]["identity"]["content_sha256"] = "1" * 64
    with pytest.raises(MS.Refused, match="does not hash"):
        verdict(world, recs)


def test_repeat_difference_is_inconclusive(world, records):
    recs = S.deep(records)
    r = rows(recs["new1"], "alt/A/t1")[1]
    set_reply(r, "reasoning", "the repeat thought otherwise")
    v = verdict(world, recs)
    assert v["overall"] == "INCONCLUSIVE"
    assert v["checks"]["a_new1"]["items"]["alt/A/t1"]["verdict"] == "INCONCLUSIVE"


def test_required_row_deleted_refuses(world, records):
    recs = S.deep(records)
    recs["new2"]["processes"][1]["rows"].pop(5)
    with pytest.raises(MS.Refused, match="missing"):
        verdict(world, recs)


def test_equal_length_wrong_prefix_fingerprint_refuses(world, records):
    recs = S.deep(records)
    r = rows(recs["new1"], "edit/E/t2")[0]
    b = r["route"]["restored_tokens"]
    wrong = list(world["ids"]["edit/E/t2"][:b])
    wrong[-1] += 1
    r["expected_prefix_sha256"] = MS.sha256_bytes(MS.canon(wrong))
    with pytest.raises(MS.Refused, match="fingerprint"):
        verdict(world, recs)


def test_both_arms_cold_never_pass(world, records):
    recs = S.deep(records)
    for arm in ("new1", "new4"):
        for p in recs[arm]["processes"]:
            for r in p["rows"]:
                set_route(world, r, "cold", 0)
    v = verdict(world, recs)
    assert v["overall"] != "PASS"
    assert v["checks"]["expectations_new1"]["verdict"] == "FAIL"


def test_empty_compared_set_never_passes(world, records):
    sdoc, *_ = ctx(world)
    by = {arm: MS.rows_of(records[arm]) for arm in MS.ARMS}
    none = {r["id"]: False for r in sdoc["requests"]}
    res = MS.rule_a("new1", sdoc, by, by["new4"], none)
    assert res["verdict"] == "INCONCLUSIVE" and res["compared"] == 0
    res = MS.rule_c("new2", {**sdoc, "requests": [r for r in sdoc["requests"] if r["kind"] == "cancel"]}, by["old"],
                    by["new2"])
    assert res["verdict"] == "INCONCLUSIVE" and res["compared"] == 0


def test_no_witness_is_inconclusive(world, records):
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            if r["apc_memory"]:
                r["apc_memory"]["windows"] = [w for w in r["apc_memory"]["windows"] if w["kind"] not in MS.CONVERSIONS]
    sdoc, *_ = ctx(world)
    by = {arm: MS.rows_of(recs[arm]) for arm in MS.ARMS}
    res = MS.rule_a("new1", sdoc, by, by["new4"], MS.control_proven(sdoc, by["new4"]))
    assert res["verdict"] == "INCONCLUSIVE" and any("witness" in x for x in res["inconclusive"])


def test_late_cancel_is_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "cancel/C/t2"):
        r["cancel"].update(finish_seen="length", done_seen=True)
    v = verdict(world, recs)
    assert v["checks"]["cancel_new1"]["verdict"] == "INCONCLUSIVE" and v["overall"] != "PASS"


def test_cancel_cleanup_not_done_fails(world, records):
    recs = S.deep(records)
    rows(recs["new2"], "cancel/C/t2")[0]["cancel"]["cleanup"]["in_flight"] = 1
    v = verdict(world, recs)
    assert v["checks"]["cancel_new2"]["verdict"] == "FAIL"


def test_bypass_is_void(world, records):
    recs = S.deep(records)
    set_route(world, rows(recs["old"], "tool/D/t1")[1], "bypass", 0)
    v = verdict(world, recs)
    assert v["overall"] == "VOID" and v["void"] == ["old p2 tool/D/t1"]


def _shortfall(world, recs):
    for r in rows(recs["new1"], "pressure/P/t2"):
        set_route(world, r, "cold", 0)
    return recs


def test_reuse_shortfall_with_its_loss_is_explained(world, records):
    v = verdict(world, _shortfall(world, S.deep(records)))
    c = v["checks"]["c_new1"]
    assert c["verdict"] == "PASS", (c["fail"], c["inconclusive"])
    assert [s["request"] for s in c["explained_shortfalls"] if s["losses"]] == ["pressure/P/t2", "pressure/P/t2"]


def test_reuse_shortfall_without_a_loss_fails(world, records):
    recs = _shortfall(world, S.deep(records))
    for r in rows(recs["new1"], "pressure/R/t1"):
        r["apc_memory"]["losses"] = []
    v = verdict(world, recs)
    assert v["checks"]["c_new1"]["verdict"] == "FAIL"
    # v0.2.7 (Sol 7): a gated shortfall -- the worker's store event shows the state stored, no loss covers it
    assert any("recorded no loss covering it" in x for x in v["checks"]["c_new1"]["fail"])


def _rebind(world, rec, rid):
    """Re-derive a row's sent body / ids from the record's own (mutated) replies, as a run would have sent it."""
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == rid)
    for p in rec["processes"]:
        replies = {r["id"]: r["reply"] for r in p["rows"] if r.get("reply") is not None}
        row = next(r for r in p["rows"] if r["id"] == rid)
        body = MS.fill_body(f["body"], replies)
        tid = MS.templated_ids(S.FakeTok(), body["messages"], body.get("tools"),
                               world["schedule_doc"].get("template_kwargs"))
        row.update(sent_body_sha256=MS.sha256_bytes(MS.canon(body)), ids_sha256=MS.sha256_bytes(MS.canon(tid)),
                   prompt_tokens_templated=len(tid), prompt_ids_tail=tid[f["fixed_len"]:],
                   expected_prefix_sha256=MS.fingerprint(tid, row["route"]["restored_tokens"]))


def test_rows_carry_their_sent_body_reply_and_rates(world, records):
    for arm, rec in records.items():
        for p in rec["processes"]:
            for r in p["rows"]:
                assert isinstance(r["sent_body_sha256"], str) and isinstance(r["prompt_ids_tail"], list)
                if r["kind"] != "cancel":
                    assert r["reply"]["content"].startswith("answer ") and r["prefill_tok_s"] == 900.0 \
                        and r["decode_tok_s"] == 20.0
    t1 = rows(records["new1"], "alt/A/t1")[0]
    t2 = rows(records["new1"], "alt/A/t2")[0]
    f2 = next(r for r in world["schedule_doc"]["requests"] if r["id"] == "alt/A/t2")
    assert t2["sent_body_sha256"] != f2["body_sha256"]                # the placeholder was filled
    assert t1["reply"]["content"] in S.FakeTok().decode(t2["prompt_ids_tail"])


def test_a_sent_body_not_built_from_the_arm_replies_refuses(world, records):
    recs = S.deep(records)
    rows(recs["new1"], "alt/A/t1")[0]["reply"]["content"] = "something else"
    with pytest.raises(MS.Refused, match="sent body"):
        verdict(world, recs)


def test_a_history_difference_between_arms_is_reported_not_compared(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t1"):
        set_reply(r, "content", "a different served reply")
    _rebind(world, recs["new1"], "alt/A/t2")
    _rebind(world, recs["new1"], "alt/A/t3")           # v0.2.7 (Sol 6): alt/A/t3 carries the same history
    v = verdict(world, recs)
    for check in ("a_new1", "c_new1"):
        item = v["checks"][check]["items"]["alt/A/t2"]
        assert item["verdict"] == "REPORTED" and "history" in item["reason"], item


def test_an_empty_response_on_both_arms_is_not_a_witness(world, records):
    recs = S.deep(records)
    for arm in MS.ARMS:
        for r in rows(recs[arm], "alt/A/t1"):
            set_reply(r, "content", "")
            set_reply(r, "reasoning", "")
        _rebind(world, recs[arm], "alt/A/t2")              # the next turn carried the empty reply
        _rebind(world, recs[arm], "alt/A/t3")              # v0.2.7 (Sol 6): and the turn after it
    v = verdict(world, recs)
    item = v["checks"]["a_new1"]["items"]["alt/A/t1"]
    assert item["verdict"] == "INCONCLUSIVE" and "empty" in item["reason"]
    assert v["overall"] != "PASS"


def test_rates_are_reported_per_arm_never_in_a_check(world, records):
    v = verdict(world, records)
    rt = v["rates"]
    assert sorted(rt["run_order"]) == sorted(MS.ARMS)
    assert rt["new2"]["per_request"]["alt/A/t1"]["p1"]["prefill_tok_s"] == 900.0
    assert rt["old"]["power_start"]["wattage_w"] == 140
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            r["prefill_tok_s"], r["decode_tok_s"] = None, 1e-9
    assert {k: c["verdict"] for k, c in verdict(world, recs)["checks"].items()} == \
        {k: c["verdict"] for k, c in v["checks"].items()}


def test_rule_c_needs_reuse_rows(world, records, monkeypatch):
    recs = S.deep(records)
    for p in recs["new2"]["processes"]:           # every reuse row a different route on new2: only cold rows compare
        for r in p["rows"]:
            if r["route"]["route"] != "cold":
                r["route"]["route"] = "other"
    monkeypatch.setattr(MS, "MIN_C", 1)
    res = MS.rule_c("new2", ctx(world)[0], MS.rows_of(recs["old"]), MS.rows_of(recs["new2"]))
    assert res["verdict"] == "INCONCLUSIVE" and any("reuse a cache" in x for x in res["inconclusive"])


def test_run_aborts_when_the_static_prefix_drifts(world, tmp_path):
    def factory(wt, registry, doc, log_path, extra_env=None):
        return S.FakeLive("new1", wt, world["schedule_doc"])
    out = tmp_path / "drift.json"
    a = S.run_args(world, "new1", out, tokenizer_factory="bench.tests.m87_s1_impl_support:drift_tok")
    assert MS.cmd_run(a, live_factory=factory) == MS.EXIT_ABORT
    assert "drift" in json.loads(out.with_name(out.name + ".aborted.json").read_text())["abort"]


def test_missing_telemetry_is_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new2"], "alt/B/t1"):
        r["apc_memory"], r["telemetry_problems"] = None, ["no apc_memory report"]
    v = verdict(world, recs)
    assert v["checks"]["expectations_new2"]["verdict"] == "INCONCLUSIVE"


def test_new_arm_expectation_violation_fails_old_is_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new2"], "alt/B/t1"):          # new2 must not compact there (max_hot 2)
        ws = r["apc_memory"]["windows"]
        ws.insert(1, S.FakeLive.win("compact"))
        for j, w in enumerate(ws):                    # 9d: renumbered, as the emitting worker reports its windows
            w["ordinal"] = j
        r["apc_memory"]["window_count"] = len(ws)
    assert verdict(world, recs)["checks"]["expectations_new2"]["verdict"] == "FAIL"
    recs = S.deep(records)
    for r in rows(recs["old"], "alt/A/t2"):             # a route outside the old cell's set (bounds only on today's stack)
        set_route(world, r, "disk", r["route"]["restored_tokens"])
    assert verdict(world, recs)["checks"]["expectations_old"]["verdict"] == "INCONCLUSIVE"


def _row1(rec, rid):
    return next(r for r in rec["processes"][0]["rows"] if r["id"] == rid)


def _bound_msgs(v, arm, rid):
    return [x for x in v["checks"][f"expectations_{arm}"]["fail"] if x.startswith(f"p1 {rid}:")
            and ("exact bound" in x or "exact upper bound" in x)]


def test_exact_bound_admits_a_boundary_past_a_carried_reply(world, records):
    """branch/F/t3 carries t1's served reply and shares it with t2 (t2 carries the same reply): it diverges from t2 at its
    own user turn, past the carried reply. The legitimate boundary (the common prefix with t2, beyond the fixed prefix)
    and up to HI_SLACK above it are admitted; one token more is stale KV."""
    recs = S.deep(records)
    f3 = next(r for r in world["schedule_doc"]["requests"] if r["id"] == "branch/F/t3")
    t2, t3 = (_row1(recs["new1"], f"branch/F/t{i}") for i in (2, 3))
    i2, i3 = sent_ids(world, t2), sent_ids(world, t3)
    legit = MS.lcp(i3, i2)
    assert f3["fixed_len"] < legit < len(i2)                 # the match runs through the carried reply, then diverges
    for b in (legit, legit + MS.HI_SLACK):
        rr = S.deep(recs)
        set_route(world, _row1(rr["new1"], "branch/F/t3"), "live", b)
        assert not _bound_msgs(verdict(world, rr), "new1", "branch/F/t3"), b
    rr = S.deep(recs)
    set_route(world, _row1(rr["new1"], "branch/F/t3"), "live", legit + MS.HI_SLACK + 1)
    v = verdict(world, rr)
    assert _bound_msgs(v, "new1", "branch/F/t3") and v["checks"]["expectations_new1"]["verdict"] == "FAIL"


def exact_with_history(sdoc, ids, by):
    """The exact bound `compare` enforces (v0.2.5: always with the worker's retained histories, the fake tokenizer)."""
    return MS.exact_hi(sdoc, ids, by, MS.history_renderings(sdoc, ids, by, S.FakeTok(), sdoc.get("template_kwargs")))


def _synthetic(prompts: dict, gens: dict):
    """A one-case schedule with the given prompt ids (no carries: the whole ids are the fixed prefix) and recorded
    completion_tokens (None: not recorded)."""
    reqs = [{"id": rid, "case": "c", "fixed_len": len(p)} for rid, p in prompts.items()]
    rows_ = {rid: {"id": rid, "prompt_ids_tail": [], "identity": {"completion_tokens": gens.get(rid)}} for rid in prompts}
    return {"requests": reqs}, dict(prompts), rows_


def test_exact_bound_gives_no_credit_for_an_earlier_generated_span():
    """v0.2.5 (replaces the v0.2.4 generated-span test): an earlier request's generated ids are not observed, so a request
    holding the earlier prompt whole gets no credit for its completion_tokens -- the bound is the common prefix with the
    earlier sent ids (or its retained history, when there is one) + HI_SLACK, whatever completion_tokens recorded."""
    j = list(range(100))
    inside = j + [1000 + k for k in range(30)] + [9] * 50          # diverges 30 tokens into j's (unobserved) generation
    edit = j[:60] + [7] * 80                                        # diverges inside j's prompt
    sdoc, ids, rows_ = _synthetic({"j": j, "inside": inside, "edit": edit}, {"j": 200, "inside": 10, "edit": 10})
    his = MS.exact_hi(sdoc, ids, rows_)
    assert his["j"] == (MS.HI_SLACK, None)
    assert his["inside"] == (100 + MS.HI_SLACK, "j")                # was 100 + 200 + HI_SLACK under v0.2.4
    assert his["edit"] == (60 + MS.HI_SLACK, "j")
    sdoc, ids, rows_ = _synthetic({"j": j, "inside": inside}, {"j": None})
    assert MS.exact_hi(sdoc, ids, rows_)["inside"][0] == 100 + MS.HI_SLACK   # nor MAX_TOKENS when not recorded
    req = {"id": "inside", "kind": "normal", "expect": {"new1": {"route": ["live"], "lo": 0, "require_windows": [],
           "require_any_windows": [], "forbid_windows": [], "require_losses": [], "forbid_losses": []}}}
    for b, ok in ((100, True), (100 + MS.HI_SLACK, True), (100 + MS.HI_SLACK + 1, False), (130 + MS.HI_SLACK, False)):
        row = {"route": {"route": "live", "restored_tokens": b}, "cached_tokens": b, "telemetry_problems": [],
               "apc_memory": {"windows": [], "losses": []}}
        v, _ = MS.cell_violations("new1", req, row, his["inside"])
        assert (not v) is ok, (b, v)


def test_exact_bound_is_the_common_prefix_where_the_earlier_prompt_is_not_contained(world, records):
    """edit/E/t3 diverges from every earlier request of its case inside the fixed prefix: its exact bound is the longest
    common prefix + HI_SLACK, with no generated span (whatever completion_tokens the earlier rows recorded)."""
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    recs = S.deep(records)
    by = {r["id"]: r for r in recs["new1"]["processes"][0]["rows"]}
    his = MS.exact_hi(sdoc, ids, by)
    i3 = sent_ids(world, by["edit/E/t3"])
    earlier = [sent_ids(world, by[f"edit/E/t{i}"]) for i in (1, 2)]
    assert all(MS.lcp(i3, g) < len(g) for g in earlier)
    assert his["edit/E/t3"][0] == max(MS.lcp(i3, g) for g in earlier) + MS.HI_SLACK
    assert his["edit/E/t1"] == (MS.HI_SLACK, None)                  # the case's first request: nothing to reuse


def test_exact_bound_is_per_process_and_per_case(world, records):
    """A row's bound comes from its own process's earlier rows of the same case: an earlier case's history never counts
    (the cache is reset between cases)."""
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    recs = S.deep(records)
    by = {r["id"]: r for r in recs["new1"]["processes"][0]["rows"]}
    his = MS.exact_hi(sdoc, ids, by)
    for f in sdoc["requests"]:
        same = [g for g in sdoc["requests"][: sdoc["requests"].index(f)] if g["case"] == f["case"]]
        assert his[f["id"]][1] in {g["id"] for g in same} | {None}


def test_frozen_hi_is_not_enforced_the_exact_bound_is(world, records):
    """A boundary inside the frozen estimate but above the exact bound fails (stale KV, whatever the table says)."""
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    recs = S.deep(records)
    by = {r["id"]: r for r in recs["new1"]["processes"][0]["rows"]}
    rid = "branch/F/t4"
    exact = exact_with_history(sdoc, ids, by)[rid][0]
    frozen = next(r for r in sdoc["requests"] if r["id"] == rid)["expect"]["new1"]["hi"]
    assert frozen > exact
    set_route(world, _row1(recs["new1"], rid), "live", exact + 1)
    v = verdict(world, recs)
    assert _bound_msgs(v, "new1", rid) and v["checks"]["expectations_new1"]["verdict"] == "FAIL"


def test_no_warm_drop_on_the_limited_arm_fails(world, records):
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            if r["case"] == "pressure" and r["apc_memory"]:
                r["apc_memory"]["losses"] = []
    v = verdict(world, recs)
    assert any("warm drop" in x for x in v["checks"]["expectations_new1"]["fail"])


def test_evicted_on_new4_fails(world, records):
    recs = S.deep(records)
    r = rows(recs["new4"], "pressure/R/t1")[0]
    r["apc_memory"]["losses"] = [{"chat_boundary": 10, "reason": "evicted"}]
    assert verdict(world, recs)["checks"]["expectations_new4"]["verdict"] == "FAIL"


def test_a_conversion_on_new4_removes_the_control(world, records):
    recs = S.deep(records)
    rows(recs["new4"], "alt/A/t1")[0]["apc_memory"]["windows"].insert(1, S.FakeLive.win("compact"))
    v = verdict(world, recs)
    assert "alt/A/t1" in v["controls_disproved"]


# ======================================================================================================= capacity
def W_(kind, **kw):
    return S.FakeLive.win(kind, **kw)


def full_set(ws: list) -> list:
    """v0.2.5: a request's window set runs contiguously admission -> retire: wrap the given windows (each starting where
    the one before ended) in an admission window ending where the first starts and a retire window starting where the
    last ends."""
    first, last = ws[0], ws[-1]
    adm = W_("admission", start=first["start_active"], cache=first["start_cache"], peak=first["start_active"])
    ret = W_("retire", start=last["end_active"], cache=last["end_cache"], peak=last["end_active"])
    return [adm, *ws, ret]


def window_facts(ws: list) -> dict:
    """Fix 8b (F16): the route / completion facts a gate row carries, consistent with its windows."""
    kinds = {w.get("kind") for w in ws if isinstance(w, dict)}
    restored = "restore" in kinds
    return {"route": {"route": "apc" if restored else "live", "restored_tokens": 40 if restored else 0,
                      "prefill_tokens": 50 if "prefill" in kinds else 0},
            "identity": {"completion_tokens": 10 if "decode" in kinds else 0}}


def cap_rows(*windows_per_row, limit=MS.LIMIT_BYTES):
    return [{"id": f"r{i}", "prompt_tokens": 100, "frozen_prompt_tokens": 100, **window_facts(list(ws)),
             "apc_memory": {"windows": full_set(list(ws)), "limit_bytes": limit}} for i, ws in enumerate(windows_per_row)]


def gate(rows_, **kw):
    d = dict(limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1}, expected_requests=len(rows_))
    d.update(kw)
    return MS.capacity_gate(rows_, **d)


def test_capacity_gate_at_below_above_the_limit():
    lim = MS.LIMIT_BYTES
    at = W_("prefill", start=lim - (2 << 30), peak=lim - (1 << 30), cache=1 << 30, limit=1 << 30)
    assert MS.window_bound(at) == lim
    assert gate(cap_rows([at]))["verdict"] == "PASS"
    below = W_("prefill", start=1 << 30, peak=2 << 30)
    assert gate(cap_rows([below], [at]))["verdict"] == "PASS"      # v0.2.5: each request's own contiguous set
    above = W_("prefill", start=lim - (2 << 30), peak=lim - (1 << 30) + 1, cache=1 << 30, limit=1 << 30)
    g = gate(cap_rows([below], [above]))
    assert g["verdict"] == "FAIL" and g["max_bound_bytes"] == lim + 1


def test_capacity_gate_recomputes_an_understated_bound():
    w = W_("restore", start=40 << 30, peak=44 << 30, cache=2 << 30, limit=1 << 30, bound=1)
    assert MS.window_bound(w) == 46 << 30
    assert gate(cap_rows([w]))["verdict"] == "FAIL"


def test_capacity_gate_void_inconclusive_fail():
    ok = cap_rows([W_("prefill")])
    assert gate(ok, calibration_ok=False)["verdict"] == "VOID"
    assert gate(ok, transport="OOM")["verdict"] == "FAIL"
    assert gate(ok, pids={1, 2})["verdict"] == "FAIL"
    assert gate(ok, expected_requests=2)["verdict"] == "INCONCLUSIVE"
    fenced = dict(W_("prefill"), fence_failed=True)
    assert gate(cap_rows([fenced]))["verdict"] == "INCONCLUSIVE"
    assert gate(cap_rows([W_("prefill")], limit=1))["verdict"] == "INCONCLUSIVE"
    assert gate([{"id": "x", "apc_memory": None}])["verdict"] == "INCONCLUSIVE"


def passing_calibration(**over):
    from bench.tests.test_m87_s1_impl_transient import calibration as cal
    return cal(**over)


def capacity_doc(template_kwargs=None):
    """A frozen roster in the validated shape (fix round 8, v0.2.6: AT S35-P2's registered sizes, its media-free proof the
    FakeTok re-rendering's own counts / id digests -- the runner re-renders before launch): layout, bodies, one session per
    chat, the template kwargs it was sized with."""
    return S.capacity_doc_rendered(template_kwargs if template_kwargs is not None else {"enable_thinking": True})


def arm_tkw(world, arm):
    return MS.served_template_kwargs(MS.s34.registry_entry(world["arms"][arm] / MS.REGISTRY)[1])


def i1_record(world, arm, cal_doc, **over):
    """The I1 run record the calibration binds to: its MLX version and mlx-vlm fork = the arm's runtime."""
    from bench.tests.test_m87_s1_impl_transient import i1_run
    vlm = MS.s34.arm_pins(world["arms"][arm])["submodules"]["src/mlx-vlm"]["checked_out"]
    return i1_run(cal_doc, **{"mlx": S.FAKE_MLX, "fork": vlm, **over})


def run_capacity(world, tmp_path, arm, cal_doc, cdoc=None, cal_over=None, **knobs):
    cdoc = cdoc if cdoc is not None else capacity_doc(template_kwargs=arm_tkw(world, arm))
    assert MS.capacity_doc_problems(cdoc) == [] or cdoc.get("_bad")
    cdoc.pop("_bad", None)
    cpath = S.dump(tmp_path / "capacity.json", cdoc)
    calp = S.dump(tmp_path / "cal.json", i1_record(world, arm, cal_doc, **(cal_over or {}))) if cal_doc is not None \
        else None
    out = tmp_path / f"cap-{arm}.json"
    fakes = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = S.FakeLive(arm, wt, None, capacity=cdoc)
        for k, v in knobs.items():
            setattr(f, k, v)
        fakes["f"] = f
        return f
    a = argparse.Namespace(arm=arm, arm_worktree=str(world["arms"][arm]), proof=str(world["proof"]), out=str(out),
                           capacity=str(cpath), calibration=str(calp) if calp else "", timeout=60.0, ready_timeout=5.0,
                           worker_log=None)
    rc = MS.cmd_capacity(a, live_factory=factory, **cap_render_inputs())
    return rc, out, fakes.get("f")


def cap_render_inputs() -> dict:
    """v0.2.6: the capacity runner re-renders every body before launch with V's tokenizer and config (here the fakes')."""
    return {"tokenizer": S.FakeTok(), "v_config": S.CAP_CFG}


def test_capacity_new2_runs_both_phases_and_passes(world, tmp_path):
    rc, out, f = run_capacity(world, tmp_path, "new2", passing_calibration())
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_PASS and rec["gate"]["verdict"] == "PASS", rec["gate"]
    assert [r["id"] for r in rec["rows"]] == [MS.cap_rid(*w[:3]) for w in MS.CAP_LAYOUT]
    assert sorted(rec["phase_gates"]) == ["three", "two"]
    assert rec["recorded"]["reuse"]["capacity/two/A/t2"]["status"] == "ok"
    assert rec["recorded"]["per_request"]["capacity/two/A/t1"]["hot_bytes"] == 10 << 30
    assert not out.with_name(out.name + ".partial.json").exists()


def test_capacity_new1_runs_only_the_two_chat_phase(world, tmp_path):
    rc, out, f = run_capacity(world, tmp_path, "new1", passing_calibration())
    assert rc == MS.EXIT_PASS and len(json.loads(out.read_text())["rows"]) == 5


def test_capacity_bound_above_the_limit_fails(world, tmp_path):
    rc, out, f = run_capacity(world, tmp_path, "new2", passing_calibration(), cap_bound_over=6)
    assert rc == MS.EXIT_FAIL and json.loads(out.read_text())["gate"]["verdict"] == "FAIL"


def test_capacity_oom_fails_with_a_record(world, tmp_path):
    # follow-up 9b (C465): FAIL only on an evidenced OOM (here the worker log bracket's Metal OOM line)
    rc, out, f = run_capacity(world, tmp_path, "new2", passing_calibration(), cap_oom_at=3, failure_evidence={"oom_log"})
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_FAIL and any("OOM" in x for x in rec["gate"]["fail"]) and len(rec["rows"]) == 3
    assert f.stopped == 1


def test_capacity_void_without_a_passing_calibration(world, tmp_path):
    bad = passing_calibration(resident_bound_missed=True)
    rc, out, f = run_capacity(world, tmp_path, "new2", bad)
    assert rc == MS.EXIT_VOID and json.loads(out.read_text())["gate"]["verdict"] == "VOID"


def test_capacity_refuses_old_and_a_bad_roster(world, tmp_path):
    a = argparse.Namespace(arm="new4", arm_worktree=str(world["arms"]["new4"]), proof=str(world["proof"]),
                           out=str(tmp_path / "x.json"), capacity=str(S.dump(tmp_path / "c.json", capacity_doc())),
                           calibration="", timeout=1.0, ready_timeout=1.0, worker_log=None)
    assert MS.cmd_capacity(a) == MS.EXIT_REFUSED
    doc = capacity_doc()
    doc["requests"].pop()
    assert MS.capacity_doc_problems(doc)


# REPLACED (fix round 6, spec v0.2.4): `test_freeze_capacity_replays_s35_bodies` asserted that I3 replays S35-P2's
# committed bodies; v0.2.4 builds every chat from a fresh media-free corpus window instead -- see
# `test_m87_s1_impl_v024.py::test_freeze_capacity_builds_fresh_media_free_chats_with_s35_sizes_and_headers`.


# ================================================================================================ token parity (fix 3)
def _skew(rec, rid, d, process=None):
    """The worker reported d more prompt tokens than the driver templated (a tokenization drift in the carried replies)."""
    for p in rec["processes"]:
        if process in (None, p["process"]):
            for r in p["rows"]:
                if r["id"] == rid:
                    r["prompt_tokens"] = r["prompt_tokens_templated"] + d


def test_token_parity_holds_on_the_fake_and_is_reported_empty(world, records):
    for rec in records.values():
        for p in rec["processes"]:
            for r in p["rows"]:
                if r["kind"] != "cancel":
                    assert r["prompt_tokens"] == r["prompt_tokens_templated"], r["id"]
    v = verdict(world, records)
    assert v["token_parity"] == [] and v["overall"] == "PASS"


@pytest.mark.parametrize("d", [3, -3])
def test_a_token_parity_mismatch_is_inconclusive_with_both_numbers(world, records, d):
    recs = S.deep(records)
    _skew(recs["new1"], "edit/E/t2", d, process=1)
    v = verdict(world, recs)
    t = _row1(recs["new1"], "edit/E/t2")["prompt_tokens_templated"]
    assert v["token_parity"] == [{"arm": "new1", "process": 1, "request": "edit/E/t2", "templated": t, "worker": t + d,
                                  "reason": f"token parity: worker prompt_tokens {t + d} != driver templated length {t}"}]
    e = v["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and not e["fail"]
    msgs = [x for x in e["inconclusive"] if "token parity" in x]
    assert any(x.startswith("p1 edit/E/t2:") and str(t) in x and str(t + d) in x for x in msgs)
    assert any(x.startswith("p1 edit/E/t3:") for x in msgs)            # a later cell whose exact_hi scans the row
    assert not any(x.startswith("p2 ") for x in msgs)                   # process 2 is unaffected
    for check in ("a_new1", "c_new1"):
        item = v["checks"][check]["items"]["edit/E/t2"]
        assert item["verdict"] == "INCONCLUSIVE" and "token parity" in item["reason"], (check, item)
        assert item["token_parity"]["new1 p1"] == [t, t + d]
    assert v["checks"]["expectations_new2"]["verdict"] == "PASS"        # other arms' checks untouched
    assert v["overall"] == "INCONCLUSIVE"


def test_a_token_parity_mismatch_never_fails_a_violation(world, records):
    """A boundary above the exact bound FAILs with parity (stale KV); the same row with a parity mismatch is
    INCONCLUSIVE: the bound's coordinates are not the worker's."""
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    recs = S.deep(records)
    rid = "branch/F/t4"
    exact = exact_with_history(sdoc, ids, {r["id"]: r for r in recs["new1"]["processes"][0]["rows"]})[rid][0]
    set_route(world, _row1(recs["new1"], rid), "live", exact + 1)
    assert verdict(world, recs)["checks"]["expectations_new1"]["verdict"] == "FAIL"
    _skew(recs["new1"], rid, 1, process=1)
    e = verdict(world, recs)["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and not e["fail"], e["fail"]


def test_a_token_parity_mismatch_on_old_makes_rule_c_inconclusive(world, records):
    recs = S.deep(records)
    _skew(recs["old"], "alt/A/t2", -1)
    v = verdict(world, recs)
    for arm in MS.NEW_ARMS:
        item = v["checks"][f"c_{arm}"]["items"]["alt/A/t2"]
        t, w = item["token_parity"]["old p1"]
        assert item["verdict"] == "INCONCLUSIVE" and w == t - 1
        assert v["checks"][f"c_{arm}"]["verdict"] != "PASS"
    assert v["overall"] != "PASS"


def test_a_shortfall_on_a_parity_mismatch_is_not_judged(world, records):
    """A reuse shortfall without a loss FAILs with parity; with a mismatch on the new row it is INCONCLUSIVE."""
    recs = _shortfall(world, S.deep(records))
    for r in rows(recs["new1"], "pressure/R/t1"):
        r["apc_memory"]["losses"] = []
    assert verdict(world, recs)["checks"]["c_new1"]["verdict"] == "FAIL"
    _skew(recs["new1"], "pressure/P/t2", 2)
    c = verdict(world, recs)["checks"]["c_new1"]
    assert c["verdict"] == "INCONCLUSIVE" and not c["fail"], c["fail"]
    assert any("shortfall" in x and "token parity" in x for x in c["inconclusive"])


def test_parity_of_a_cancelled_row_comes_from_its_retry():
    def row(rid, kind, ids, t, w):
        return {"id": rid, "kind": kind, "ids_sha256": ids, "prompt_tokens_templated": t, "prompt_tokens": w}
    ok = {"c": row("c", "cancel", "h", 10, None), "r": row("r", "normal", "h", 10, 10)}
    assert MS.parity_index(ok) == {"c": None, "r": None}
    skewed = {"c": row("c", "cancel", "h", 10, None), "r": row("r", "normal", "h", 10, 11)}
    par = MS.parity_index(skewed)
    assert "unverified" in par["c"] and "11" in par["r"] and "10" in par["r"]
    other = {"c": row("c", "cancel", "h", 10, None), "r": row("r", "normal", "g", 10, 10)}
    assert "unverified" in MS.parity_index(other)["c"]


def test_a_row_without_the_workers_prompt_tokens_refuses(world, records):
    recs = S.deep(records)
    rows(recs["new2"], "alt/A/t1")[0]["prompt_tokens"] = None
    with pytest.raises(MS.Refused, match="prompt_tokens missing"):
        verdict(world, recs)


def test_run_records_a_token_parity_mismatch_without_aborting(world, records, tmp_path, monkeypatch):
    """The run side: the worker reports one more prompt token than the driver templated on one request; the run records
    both numbers (no abort: the verdict is compare's) and compare makes the consuming checks INCONCLUSIVE."""
    chat = S.FakeLive.chat

    def skewed(self, rid, headers, body, timeout):
        res = chat(self, rid, headers, body, timeout)
        if self.cap is None and self.request_of(rid, body)[0]["id"] == "alt/A/t2":
            res = dict(res, prompt_tokens=res["prompt_tokens"] + 1)
            self.latest = dict(self.latest, prompt_tokens=res["prompt_tokens"])
        return res
    monkeypatch.setattr(S.FakeLive, "chat", skewed)
    said = []
    monkeypatch.setattr(MS, "say", said.append)
    rc, path, _ = S.run_arm(world, "new2", tmp_path)
    assert rc == MS.EXIT_PASS
    rec = json.loads(path.read_text())
    got = rows(rec, "alt/A/t2")
    assert len(got) == 2 and all(r["prompt_tokens"] == r["prompt_tokens_templated"] + 1 for r in got)
    assert sum("token parity mismatch" in m for m in said) == 2
    v = verdict(world, dict(records, new2=rec))
    assert [(x["arm"], x["request"]) for x in v["token_parity"]] == [("new2", "alt/A/t2")] * 2
    assert v["checks"]["expectations_new2"]["verdict"] == "INCONCLUSIVE" and v["overall"] == "INCONCLUSIVE"
