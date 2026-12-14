"""M86 W4 C1 (bench/m86_w4_c1.py): freeze / placement, crossed_vt, the served units against a mocked router / worker,
the C1b compare (verdict_a5 wiring with DNF as failure, every floor / coverage / refusal / repeat branch), C1c, and the C1
verdict (every branch, exit codes, binding refusals). No model, no GPU, no router."""
from __future__ import annotations

import argparse
import json

import pytest

from bench import m76_rule
from bench import m86_w4_c1 as C1
from bench.tests import test_m86_w4_c1_impl_support as T

T_ = C1.GATE_T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("c1world"))


@pytest.fixture(scope="module")
def full(world, tmp_path_factory):
    """Every unit recorded (9 block units + the repeat) on well-behaved fakes; the loaded records for compare tests."""
    rd = tmp_path_factory.mktemp("c1run")
    T.run_all(world, rd)
    proof, psha, ids_doc, isha = T.proof_and_ids(world)
    recs, missing = C1.load_units(rd, ids_doc, proof, psha, isha)
    return {"run_dir": rd, "recs": recs, "missing": missing, "proof": proof, "psha": psha, "ids": ids_doc, "isha": isha}


def compare(full, recs=None, missing=None):
    return C1.c1b_compare(full["ids"], full["isha"], full["proof"], full["psha"], recs if recs is not None else full["recs"],
                          full["missing"] if missing is None else missing)


def rows_of(recs, arm):
    for (unit, a), rec in recs.items():
        if a == arm and unit != C1.REPEAT_UNIT:
            for r in rec["rows"]:
                yield r


# ===================================================================================================== placement
@pytest.mark.parametrize("task", C1.TASKS)
def test_placement_window_inside_and_outside(task):
    lo, hi = C1.window(task)
    assert (lo, hi) == (T_ - C1.GAP[task] - 16, T_ - C1.GAP[task])
    assert C1.placement_problem("i", task, lo) is None and C1.placement_problem("i", task, hi) is None
    assert C1.placement_problem("i", task, lo - 1) and C1.placement_problem("i", task, hi + 1)
    assert C1.placement_problem("i", task, None) and C1.placement_problem("i", task, True)


def test_place_finds_the_window_with_a_real_builder():
    it = {"id": "c1-retrieval-00", "task": "retrieval", "task_seed": 5, "request_seed": 6}
    tok = T.StandIn()
    size, n = C1.place(it, lambda m: C1.m76_ids.token_count(tok.apply_chat_template(m)), 4.0)
    lo, hi = C1.window("retrieval")
    assert lo <= n <= hi and n == C1.m76_ids.token_count(tok.apply_chat_template(C1.item_messages_at(it, size, 4.0)))


def test_place_refuses_an_item_it_cannot_place():
    it = {"id": "c1-reasoning-00", "task": "reasoning", "task_seed": 5, "request_seed": 6}
    with pytest.raises(C1.Refused, match="could not place"):
        C1.place(it, lambda m: 10 ** 6, 1.0)                              # a count no builder size can bring down


def test_freeze_record(world):
    doc = world["ids_doc"]
    assert doc["schema"] == C1.SCHEMA_IDS and doc["base"] == world["base"] and doc["gate_t"] == T_
    assert len(doc["items"]) == 72 and sum(i["task"] == "retrieval" for i in doc["items"]) == 36
    for it in doc["items"]:
        lo, hi = C1.window(it["task"])
        assert lo <= it["prompt_tokens"] <= hi and it["window"] == [lo, hi]
        assert it["sampler_seed"] == C1.rowschema.sample_seed(f"{it['task']}:{it['task_seed']}", 0, it["request_seed"])
        assert it["budget"] == C1.m76_ids.item_budget(it["prompt_tokens"], 102400, None)
        assert it["task_seed"] not in T.A5_SEEDS
    assert sorted(doc["blocks"]) == ["b1", "b2", "b3"] and all(len(v) == 24 for v in doc["blocks"].values())
    for v in doc["blocks"].values():          # tasks interleaved, 12 each
        assert sum(x.startswith("c1-retrieval") for x in v) == 12
        assert all(v[k].split("-")[1] != v[k + 1].split("-")[1] for k in range(0, 24, 2))
    assert doc["orders"] == {"b1": ["vt", "v", "x"], "b2": ["v", "x", "vt"], "b3": ["x", "vt", "v"]}
    assert len(doc["repeat_items"]) == 4 and len(doc["c1c_items"]) == 2
    assert doc["sampling"]["temperature"] == 0.5 and doc["calibration"]["template_kwargs"] == {"enable_thinking": True}
    assert not C1.ids_problems(doc)


def test_freeze_refuses_overlapping_a5_seed(world, monkeypatch):
    first = C1.draw_items(set())[0]["task_seed"]
    with pytest.raises(C1.Refused, match="overlap A5"):
        C1.draw_items({first})


def test_freeze_refuses_when_an_item_cannot_be_placed(world, tmp_path, monkeypatch):
    monkeypatch.setattr(C1, "SEARCH_STEPS", 0)
    monkeypatch.setattr(C1, "SEARCH_SCAN", 0)
    monkeypatch.setattr(C1, "TOL", 0)

    class Odd(T.StandIn):          # counts in steps of 2: a zero-width window at an odd target is never hit
        def apply_chat_template(self, messages, **kw):
            n = super().apply_chat_template(messages, **kw)
            return n + [0] if len(n) % 2 else n
    monkeypatch.setattr(C1, "GAP", {"retrieval": 63, "reasoning": 127})
    out = tmp_path / "ids.json"
    a = argparse.Namespace(out=str(out), repo=str(world["repo"]), base="HEAD", tokenizer_factory=None)
    assert C1.cmd_freeze(a, tokenizer=Odd()) == C1.EXIT_REFUSED and not out.exists()


def test_tampered_ids_file_refused(world, tmp_path):
    doc = T.deep(world["ids_doc"])
    doc["items"][3]["size"] += 50
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(doc))
    with pytest.raises(C1.Refused, match="rebuild"):
        C1.load_ids(p)


# ===================================================================================================== crossed_vt
def test_crossed_vt_from_counter_deltas():
    assert C1.crossed_vt({"d2_verify": 3, "mma": 2})
    assert C1.crossed_vt({"per_query:short": 1, "mma": 1})
    assert not C1.crossed_vt({"d2_verify": 3})
    assert not C1.crossed_vt({"mma": 5, "gate:v1": 5})
    assert not C1.crossed_vt({"gate:exact": 3, "gate:v1": 2})        # gate counters alone are not routes
    assert not C1.crossed_vt({})


# ============================================================================================================ run
def test_block_order_enforced(world, tmp_path):
    rc, live = T.run_unit(world, "b1", "v", tmp_path)
    assert rc == C1.EXIT_REFUSED and live is None
    rc, _ = T.run_unit(world, "b1", "vt", tmp_path)
    assert rc == C1.EXIT_PASS
    rc, _ = T.run_unit(world, "b1", "x", tmp_path)
    assert rc == C1.EXIT_REFUSED                         # V before X in b1
    rc, _ = T.run_unit(world, "b1", "vt", tmp_path)
    assert rc == C1.EXIT_REFUSED                         # a unit is recorded once


def test_unit_record_carries_bindings_and_crossed_vt(full, world):
    rec = full["recs"][("b1", "vt")]
    b = rec["bindings"]
    assert b["base"] == world["base"] and b["gate_t"] == T_ and b["proof_sha256"] == full["psha"]
    assert b["ids_sha256"] == full["isha"] and b["gitlinks"] == full["proof"]["gitlinks"]
    assert [r["item"] for r in rec["rows"]] == full["ids"]["blocks"]["b1"]
    assert all(r["crossed_vt"] is True and r["placement"]["refused"] is None for r in rec["rows"])
    assert all(r["crossed_vt"] is None and r["placement"] is None for r in full["recs"][("b1", "v")]["rows"])
    assert len({r["session"] for r in rec["rows"]}) == 24


def test_placement_refusal_on_the_first_arm_skips_later_arms(world, tmp_path):
    iid = world["ids_doc"]["blocks"]["b2"][0]
    for arm in C1.ORDER["b1"]:                                                    # S8: b1 is recorded first
        assert T.run_unit(world, "b1", arm, tmp_path)[0] == C1.EXIT_PASS
    rc, _ = T.run_unit(world, "b2", "v", tmp_path, c1_prompt={iid: T_})          # b2's first arm is V
    assert rc == C1.EXIT_PASS
    rec = json.loads((tmp_path / "b2-v.json").read_text())
    assert rec["rows"][0]["placement"]["refused"]
    rc, live = T.run_unit(world, "b2", "x", tmp_path)
    assert rc == C1.EXIT_PASS and not any(c[0].startswith(iid) for c in live.chats)
    rec = json.loads((tmp_path / "b2-x.json").read_text())
    assert rec["rows"][0]["skipped"]


def test_transport_error_aborts_and_the_unit_reruns(world, tmp_path):
    iid = world["ids_doc"]["blocks"]["b1"][5]
    rc, live = T.run_unit(world, "b1", "vt", tmp_path, transport_item=iid)
    assert rc == C1.EXIT_ABORT and live.stopped == 1
    ab = json.loads((tmp_path / "b1-vt.aborted-1.json").read_text())
    assert ab["status"] == "aborted" and "Transport" in ab["abort"] and not (tmp_path / "b1-vt.json").exists()
    rc, _ = T.run_unit(world, "b1", "vt", tmp_path)
    assert rc == C1.EXIT_PASS and (tmp_path / "b1-vt.json").exists()


def test_wrong_gate_runtime_report_aborts(world, tmp_path):
    rc, _ = T.run_unit(world, "b1", "vt", tmp_path, evb=None)
    assert rc == C1.EXIT_ABORT


def test_s8_schedule_enforced_across_units(world, tmp_path):
    """S8: b1(vt, v, x) -> b2(v, x, vt) -> b3(x, vt, v) -> r; every earlier unit recorded in the run dir first."""
    for unit, arm in (("b2", "v"), ("b3", "x"), ("r", "vt")):
        rc, live = T.run_unit(world, unit, arm, tmp_path)
        assert rc == C1.EXIT_REFUSED and live is None                   # refused before any launch
    for unit, arm in C1.SCHEDULE[:3]:
        assert T.run_unit(world, unit, arm, tmp_path)[0] == C1.EXIT_PASS
    assert T.run_unit(world, "r", "vt", tmp_path)[0] == C1.EXIT_REFUSED   # b2 / b3 not yet recorded
    assert T.run_unit(world, "b3", "x", tmp_path)[0] == C1.EXIT_REFUSED
    for unit, arm in C1.SCHEDULE[3:9]:
        assert T.run_unit(world, unit, arm, tmp_path)[0] == C1.EXIT_PASS
    assert T.run_unit(world, "r", "vt", tmp_path)[0] == C1.EXIT_PASS
    assert C1.SCHEDULE == (("b1", "vt"), ("b1", "v"), ("b1", "x"), ("b2", "v"), ("b2", "x"), ("b2", "vt"),
                           ("b3", "x"), ("b3", "vt"), ("b3", "v"), ("r", "vt"))


def test_s8_an_aborted_earlier_unit_does_not_satisfy_the_schedule(world, tmp_path):
    iid = world["ids_doc"]["blocks"]["b1"][2]
    assert T.run_unit(world, "b1", "vt", tmp_path, transport_item=iid)[0] == C1.EXIT_ABORT
    assert T.run_unit(world, "b1", "v", tmp_path)[0] == C1.EXIT_REFUSED


def test_s8_one_run_dir_one_limit(world, tmp_path):
    a = T.run_args(world, "b1", "vt", tmp_path)
    a.limit = 2
    assert C1.cmd_run(a, live_factory=T.factory_for(world, "vt", [])) == C1.EXIT_PASS
    assert T.run_unit(world, "b1", "v", tmp_path)[0] == C1.EXIT_REFUSED   # unlimited after a --limit 2 record
    a = T.run_args(world, "b1", "v", tmp_path)
    a.limit = 2
    assert C1.cmd_run(a, live_factory=T.factory_for(world, "v", [])) == C1.EXIT_PASS


def test_run_dir_never_pools_two_proofs(world, tmp_path):
    rc, _ = T.run_unit(world, "b1", "vt", tmp_path)
    assert rc == C1.EXIT_PASS
    rec = json.loads((tmp_path / "b1-vt.json").read_text())
    rec["bindings"]["proof_sha256"] = "0" * 64
    (tmp_path / "b1-vt.json").write_text(json.dumps(rec))
    rc, _ = T.run_unit(world, "b1", "v", tmp_path)
    assert rc == C1.EXIT_REFUSED


# ======================================================================================================= compare
def test_compare_pass(full):
    r = compare(full)
    assert r["status"] == "PASS" and r["decision"]["verdict"] == "PASS" and r["decision"]["n"] == 72
    assert r["coverage"]["share"] == 1.0 and r["vt_floors_met"] and r["v_floors_met"]
    assert r["repeat_control"]["status"] == "ok" and not r["inconclusive"]
    per = r["descriptive"]["per_arm"]["V_T"]
    assert set(per) == {"all", "retrieval", "chain-4", "crossed_vt"}
    assert per["all"] == {"n": 72, "acc": 1.0, "acc_strict": 1.0, "conv": 1.0, "nonconv_kinds": {}}
    assert r["descriptive"]["vt_vs_x"]["verdict"] == "PASS"


def _mutate(full, arm, items, **fields):
    return _mutate_recs(full["recs"], arm, items, **fields)


def _mutate_recs(recs, arm, items, **fields):
    recs = T.deep(recs)
    for (unit, a), rec in recs.items():
        if a == arm and unit != C1.REPEAT_UNIT:
            for r in rec["rows"]:
                if r["item"] in items:
                    r.update(fields)
    return recs


def test_decision_wired_to_verdict_a5_with_dnf_as_failure(full):
    items = [i["id"] for i in full["ids"]["items"]][:3]
    recs = _mutate(full, "vt", items, finish_reason="length")       # correct content, but DNF
    r = compare(full, recs)
    want = m76_rule.verdict_a5(3, 0, 72)
    assert (r["decision"]["b"], r["decision"]["c"], r["decision"]["n"]) == (3, 0, 72)
    assert r["decision"]["verdict"] == want.verdict and r["decision"]["bound"] == want.bound
    assert all(r["rows"]["V_T"][i]["acc"] == 1 and r["rows"]["V_T"][i]["strict"] == 0 for i in items)
    assert r["descriptive"]["per_arm"]["V_T"]["all"]["nonconv_kinds"] == {"length": 3}


def test_decision_loss_is_quality_non_pass(full):
    items = [i["id"] for i in full["ids"]["items"] if i["task"] == "retrieval"][:4] + \
        [i["id"] for i in full["ids"]["items"] if i["task"] == "reasoning"][:4]
    recs = _mutate(full, "vt", items, content="no idea")
    r = compare(full, recs)
    assert r["decision"]["verdict"] == "LOSS" and r["status"] == "QUALITY_NON_PASS" and r["quality_non_pass"]
    assert r["vt_floors_met"]                                           # 32 / 36 = 0.889 >= 0.85


def test_vt_only_floor_miss_is_quality_non_pass(full):
    items = [i["id"] for i in full["ids"]["items"] if i["task"] == "reasoning"][:6]   # 30 / 36 = 0.833 < 0.85
    recs = _mutate(full, "vt", items, content="no idea")
    r = compare(full, recs)
    assert not r["vt_floors_met"] and r["v_floors_met"] and r["status"] == "QUALITY_NON_PASS"
    assert any("V_T-only floor miss" in x for x in r["quality_non_pass"])


def test_v_floor_miss_is_inconclusive(full):
    items = [i["id"] for i in full["ids"]["items"] if i["task"] == "retrieval"][:6]
    recs = _mutate_recs(_mutate(full, "v", items, content="no idea"), "vt", items, content="no idea")
    r = compare(full, recs)
    assert not r["v_floors_met"] and r["status"] == "INCONCLUSIVE" and any("V floor miss" in x for x in r["inconclusive"])


def test_x_floor_is_descriptive(full):
    items = [i["id"] for i in full["ids"]["items"] if i["task"] == "retrieval"][:10]
    r = compare(full, _mutate(full, "x", items, content="no idea"))
    assert r["status"] == "PASS" and not r["descriptive"]["x_floors"]["retrieval"]["met"]
    assert r["descriptive"]["vt_vs_x"]["c"] == 10


def test_coverage_gate(full):
    ids = [i["id"] for i in full["ids"]["items"]]
    recs = _mutate(full, "vt", ids[:15], crossed_vt=False)                 # 57 / 72 = 79 % < 80 %
    r = compare(full, recs)
    assert not r["coverage"]["met"] and r["status"] == "INCONCLUSIVE"
    r = compare(full, _mutate(full, "vt", ids[:14], crossed_vt=False))     # 58 / 72 = 80.6 %
    assert r["coverage"]["met"] and r["status"] == "PASS"
    assert r["descriptive"]["crossed_subset_vt_vs_v"]["n"] == 58


def test_placement_refusal_leaves_fewer_items_inconclusive(full):
    iid = full["ids"]["blocks"]["b1"][0]
    recs = _mutate(full, "vt", [iid], placement={"refused": "outside the window", "prompt_tokens": 1})
    r = compare(full, recs)
    assert r["status"] == "INCONCLUSIVE" and iid in r["refused_items"] and r["n_used"] == 71


def test_prompt_mismatch_across_arms_refuses_the_item(full):
    iid = full["ids"]["blocks"]["b1"][1]
    r = compare(full, _mutate(full, "x", [iid], prompt_vs_first={"first": 1, "this": 2}))
    assert iid in r["refused_items"] and r["status"] == "INCONCLUSIVE"


def test_repeat_mismatch_inconclusive(full):
    recs = T.deep(full["recs"])
    recs[(C1.REPEAT_UNIT, "vt")]["rows"][0]["identity_sha256"] = "f" * 64
    r = compare(full, recs)
    assert r["repeat_control"]["status"] == "mismatch" and r["status"] == "INCONCLUSIVE"


@pytest.mark.parametrize("patch,why", [({"cached_tokens": 512}, "cached_tokens 512"),
                                       ({"route_delta": {"gate:exact": 3}}, "no MTP verify route"),
                                       ({"preconditions": ["recorded at run time"]}, "recorded at run time")])
def test_s7_repeat_row_failed_precondition_is_inconclusive_not_a_match(full, patch, why):
    """S7: the repeat rows get the main rows' preconditions (cold, MTP engaged); the identity still matches, yet the
    control is INCONCLUSIVE, never a match."""
    recs = T.deep(full["recs"])
    row = recs[(C1.REPEAT_UNIT, "vt")]["rows"][1]
    row.update(patch)
    r = compare(full, recs)
    rc = r["repeat_control"]
    assert rc["status"] == "precondition" and row["item"] in rc["preconditions"] and row["item"] not in rc["mismatch"]
    assert any(why in x for x in rc["preconditions"][row["item"]])
    assert r["status"] == "INCONCLUSIVE" and any("repeat control" in x and "precondition" in x for x in r["inconclusive"])


def test_missing_unit_inconclusive(full):
    recs = T.deep(full["recs"])
    del recs[("b3", "v")]
    r = compare(full, recs, missing=["b3-v.json"])
    assert r["status"] == "INCONCLUSIVE" and any("missing" in x for x in r["inconclusive"])


def test_precondition_inconclusive(full):
    iid = full["ids"]["blocks"]["b2"][3]
    r = compare(full, _mutate(full, "v", [iid], preconditions=["cold request reports cached_tokens 5"]))
    assert r["status"] == "INCONCLUSIVE" and iid in r["preconditions"]


def test_grade_nonconv_kinds():
    item = {"task": "reasoning", "expected": {"answer": "12345"}}
    base = {"content": "ANSWER: 12345", "prompt_tokens": 65000, "sent": {"max_tokens": 1000, "thinking_budget": 500},
            "completion_tokens": 300, "finish_reason": "stop"}
    g = C1.grade(item, base)
    assert g["acc"] == g["strict"] == 1 and g["converged"] and g["nonconv_kind"] is None
    g = C1.grade(item, dict(base, completion_tokens=600))
    assert g["acc"] == 1 and g["strict"] == 0 and g["nonconv_kind"] == "thinking_budget"
    g = C1.grade(item, dict(base, finish_reason="length"))
    assert g["strict"] == 0 and g["nonconv_kind"] == "length"
    r = C1.grade({"task": "retrieval", "expected": {"needles": list("ABCDE")}}, dict(base, content="A, B, C, D"))
    assert r["acc"] == 0 and r["hits"] == [True, True, True, True, False]


# =========================================================================================================== C1c
def c1c_args(world, out, **over):
    a = argparse.Namespace(arm_worktree=str(world["arms"]["vt"]), ids=str(world["ids"]), proof=str(world["proof"]),
                           out=str(out), timeout=60.0, ready_timeout=5.0, retention_wait=0.1, c1b_run_dir=None,
                           tokenizer_factory=None)
    for k, v in over.items():
        setattr(a, k, v)
    return a


def run_c1c(world, out, args=None, **knobs):
    lives = []
    rc = C1.cmd_c1c(c1c_args(world, out, **(args or {})), live_factory=T.factory_for(world, "vt", lives, **knobs),
                    tokenizer=T.StandIn())
    if lives:
        lives[0].join_timers()
    return rc, (lives[0] if lives else None)


def test_c1c_as_expected(world, tmp_path):
    out = tmp_path / "c1c.json"
    rc, live = run_c1c(world, out)
    assert rc == C1.EXIT_PASS
    rec = json.loads(out.read_text())
    assert rec["part"] == "C1c" and rec["outcome"]["verdict"] == "AS_EXPECTED", rec["outcome"]
    assert live.extra_env["MLX_VLM_LOG_LEVEL"] == "DEBUG"
    assert [c[0] for c in live.chats] == [f"c1c/{i}/t{t}" for i in world["ids_doc"]["c1c_items"] for t in (1, 2)]
    s = rec["sessions"][0]
    assert len({c[1] for c in live.chats}) == 2 and live.chats[0][1] == live.chats[1][1]
    assert s["check"]["retained_length"] == s["turns"][0]["prompt_tokens"] - 3 + 40
    assert s["check"]["route"]["expected"] == "v1" and rec["bindings"]["ids_sha256"]
    t2 = s["turns"][1]
    assert t2["prompt_tokens"] >= C1.C1C_T2_MIN and t2["sizing"]["filler_units"] > 0           # GLM: sized above T + 64
    assert t2["sizing"]["templated_prompt_tokens"] == t2["prompt_tokens"]
    assert [a["item"] for a in s["attempts"]] == [s["item"]] and s["turns"][0]["crossed_vt"] is True
    assert not rec["attribution_problems"]
    assert s["turns"][0]["log_window"][1] == t2["log_window"][0]                              # contiguous windows


@pytest.mark.parametrize("knobs,why", [({"c1c_no_line": True}, "canonical assistant turn prefilled"),
                                       ({"c1c_bad_line": "Prompt-end retention: canonical prefill failed (X: y); retiring "
                                                         "at prompt_end 5."}, "retention warning"),
                                       ({"c1c_cached_delta": -20}, "cached_tokens"),
                                       ({"c1c_cached_delta": 1}, "cached_tokens"),
                                       ({"c1c_t2_gates": {"mma": 3, "gate:v1": 2, "gate:exact": 1}}, "should be V"),
                                       ({"c1c_t2_gates": {"gate:v1": 20, "d2_verify": 20}}, "should be V"),
                                       ({"c1c_t2_gates": {"gate:v1": 20}}, "should be V"),
                                       ({"c1c_no_t2_line": True}, "turn 2: 0 INFO retired"),
                                       ({"c1c_pt_delta": -200}, "T + 64")])
def test_c1c_not_as_expected(world, tmp_path, knobs, why):
    out = tmp_path / "c1c.json"
    rc, _ = run_c1c(world, out, **knobs)
    assert rc == C1.EXIT_INCONCLUSIVE
    rec = json.loads(out.read_text())
    assert rec["outcome"]["verdict"] == "NOT_AS_EXPECTED" and any(why in x for x in rec["outcome"]["reasons"]), \
        rec["outcome"]["reasons"]


# --- F2: the INFO retirement line is required
LOG_OK = ("Prompt-end retention: canonical assistant turn prefilled (40 tokens); retiring at 137.\n"
          "Prompt-end retention: retired at 137 (boundary 97, prompt_end 100, canonical 40, anchor None).\n")
T1 = {"prompt_tokens": 100, "cached_tokens": 0, "crossed_vt": True}
T2_ABOVE = {"prompt_tokens": C1.C1C_T2_MIN + 10, "cached_tokens": 135, "route_delta": {"gate:v1": 5, "mma": 5}}


def test_f2_session_check_as_expected_baseline():
    r = C1.c1c_session_check(T1, T2_ABOVE, LOG_OK)
    assert r["as_expected"] and r["retained_length"] == 137, r["problems"]


@pytest.mark.parametrize("log,why", [
    (LOG_OK.splitlines(keepends=True)[0], "INFO 'Prompt-end retention: retired at'"),                 # DEBUG only
    (LOG_OK.splitlines(keepends=True)[1], "canonical assistant turn prefilled"),                       # INFO only
    (LOG_OK.replace("retired at 137", "retired at 138").replace("canonical 40", "canonical 41"), "disagrees"),
    (LOG_OK.replace("boundary 97", "boundary 96"), "R != boundary + canonical"),
    (LOG_OK.replace("boundary 97, prompt_end 100", "boundary 101, prompt_end 100").replace("retired at 137",
                                                                                            "retired at 141")
     .replace("retiring at 137", "retiring at 141"), "generated token retained"),
    (LOG_OK + LOG_OK.splitlines(keepends=True)[1], "2 INFO"),
])
def test_f2_retirement_line_rules(log, why):
    r = C1.c1c_session_check(T1, T2_ABOVE, log)
    assert not r["as_expected"] and any(why in x for x in r["problems"]), r["problems"]


# --- S1: the route counters, not only the gate counters
@pytest.mark.parametrize("d,ok", [
    ({"gate:v1": 5, "mma": 5, "native:verify": 1}, True),
    ({"gate:v1": 5, "d2_verify": 5}, False),                  # gate says V, the route taken was exact
    ({"gate:v1": 5}, False),                                  # gate counter only: no route shown
    ({"gate:v1": 5, "mma": 5, "per_query:short": 1}, False),  # an exact verify route counted
    ({"gate:v1": 5, "mma": 5, "gate:exact": 1}, False),
    ({"mma": 5}, False),
])
def test_s1_route_above_t(d, ok):
    exp, p = C1.turn2_route_problems(C1.C1C_T2_MIN + 1, d)
    assert exp == "v1" and (not p) is ok


@pytest.mark.parametrize("d,ok", [
    ({"gate:exact": 5, "d2_verify": 5}, True),
    ({"gate:exact": 5, "per_query:short": 5}, True),
    ({"gate:exact": 5, "d2_verify": 4, "gate:v1": 1, "mma": 1}, True),     # later blocks may cross T
    ({"gate:exact": 5}, False),                                            # gate counter only
    ({"d2_verify": 5}, False),
    ({"gate:exact": 5, "d2_verify": 4, "mma": 1}, False),                  # mma without the gate counting it
    ({"gate:v1": 3, "mma": 3}, False),
])
def test_s1_route_below_t_mirror(d, ok):
    exp, p = C1.turn2_route_problems(T_ - 500, d)
    assert exp == "exact" and (not p) is ok


def test_s1_route_edge_undecidable():
    for first in (T_ - 1, T_, T_ + 1):
        assert C1.turn2_route_problems(first, {"gate:v1": 5, "mma": 5})[1]


# --- GLM: turn 2 placement
def test_glm_turn2_below_t_plus_64_is_not_as_expected():
    r = C1.c1c_session_check(T1, dict(T2_ABOVE, prompt_tokens=C1.C1C_T2_MIN - 1), LOG_OK)
    assert not r["as_expected"] and any("T + 64" in x for x in r["problems"])
    assert C1.c1c_session_check(T1, dict(T2_ABOVE, prompt_tokens=C1.C1C_T2_MIN), LOG_OK)["as_expected"]


def test_glm_size_turn2_is_deterministic_and_minimal(world):
    tok = T.StandIn()
    doc = world["ids_doc"]
    it = C1.items_by_id(doc)[doc["c1c_items"][1]]
    msgs = C1.item_messages(doc, it)
    kw = doc["calibration"]["template_kwargs"]
    m2, info = C1.size_turn2(tok, kw, msgs, "ANSWER: 1")
    target = C1.C1C_T2_MIN + C1.C1C_T2_SLACK
    count = C1.m76_ids.token_count(tok.apply_chat_template(m2))
    assert count == info["templated_prompt_tokens"] >= target and info["filler_units"] > 0
    shorter = msgs + [m2[-2], {"role": "user", "content": C1.followup_text(info["filler_units"] - 1)}]
    assert C1.m76_ids.token_count(tok.apply_chat_template(shorter)) < target                 # the least filler
    assert C1.size_turn2(tok, kw, msgs, "ANSWER: 1") == (m2, info)
    assert m2[:len(msgs)] == msgs and m2[-2] == {"role": "assistant", "content": "ANSWER: 1"}
    assert m2[-1]["content"].endswith(C1.C1C_FOLLOWUP)


# --- S2: turn 1 must cross; candidates from C1b's crossed rows
def test_s2_turn1_not_crossed_is_not_as_expected():
    r = C1.c1c_session_check(dict(T1, crossed_vt=False), T2_ABOVE, LOG_OK)
    assert not r["as_expected"] and any("did not cross" in x for x in r["problems"])


def test_s2_non_crossing_turn1_is_replaced_by_the_next_candidate(world, tmp_path):
    first = world["ids_doc"]["c1c_items"][0]
    out = tmp_path / "c1c.json"
    rc, live = run_c1c(world, out, no_cross={first})
    assert rc == C1.EXIT_PASS
    rec = json.loads(out.read_text())
    s = rec["sessions"][0]
    assert [a["item"] for a in s["attempts"]][0] == first and len(s["attempts"]) == 2
    assert s["item"] == s["attempts"][1]["item"] != first and s["attempts"][0]["crossed_vt"] is False
    assert C1.c1c_candidates(world["ids_doc"], None)[0]["candidates"][1] == s["item"]
    assert [c[0] for c in live.chats][:3] == [f"c1c/{first}/t1", f"c1c/{s['item']}/t1", f"c1c/{s['item']}/t2"]


def test_s2_too_few_crossing_sessions_is_not_as_expected(world, tmp_path):
    task = C1.items_by_id(world["ids_doc"])[world["ids_doc"]["c1c_items"][1]]["task"]
    never = {i["id"] for i in world["ids_doc"]["items"] if i["task"] == task}
    out = tmp_path / "c1c.json"
    rc, live = run_c1c(world, out, no_cross=never)
    assert rc == C1.EXIT_INCONCLUSIVE
    rec = json.loads(out.read_text())
    s = rec["sessions"][1]
    assert len(s["attempts"]) == C1.C1C_MAX_TRIES and s["item"] is None and not s["turns"]
    assert any("no crossing turn 1" in x for x in rec["outcome"]["reasons"])
    assert sum(c[0].endswith("/t1") for c in live.chats) == 1 + C1.C1C_MAX_TRIES


def _c1b_dir_with(full, tmp_path, not_crossed):
    rd = tmp_path / "c1b"
    rd.mkdir()
    for f in full["run_dir"].glob("*.json"):
        rec = json.loads(f.read_text())
        for r in rec.get("rows") or []:
            if r["item"] in not_crossed and rec["arm"] == "vt":
                r["crossed_vt"] = False
        (rd / f.name).write_text(json.dumps(rec))
    return rd


def test_s2_candidates_from_c1b_crossed_rows(full, world, tmp_path):
    doc = world["ids_doc"]
    skip = set(doc["c1c_items"])                                    # C1b shows the frozen c1c items not crossed
    rd = _c1b_dir_with(full, tmp_path, skip)
    out = tmp_path / "c1c.json"
    rc, live = run_c1c(world, out, args={"c1b_run_dir": str(rd)})
    assert rc == C1.EXIT_PASS
    rec = json.loads(out.read_text())
    assert not skip & {s["item"] for s in rec["sessions"]} and not any(c[0].split("/")[1] in skip for c in live.chats)
    assert sorted(rec["c1b_records"]) == ["b1-vt.json", "b2-vt.json", "b3-vt.json"]
    crossed, _ = C1.c1b_crossed_items(rd, doc, full["proof"], full["psha"], full["isha"])
    assert crossed == {i["id"] for i in doc["items"]} - skip


def test_s2_c1b_run_dir_incomplete_refuses(full, world, tmp_path):
    rd = _c1b_dir_with(full, tmp_path, set())
    (rd / "b2-vt.json").unlink()
    rc, live = run_c1c(world, tmp_path / "c1c.json", args={"c1b_run_dir": str(rd)})
    assert rc == C1.EXIT_REFUSED and live is None


def test_c1c_tokenizer_template_must_be_the_frozen_one(world, tmp_path):
    class Other(T.StandIn):
        chat_template = "another template"
    lives = []
    rc = C1.cmd_c1c(c1c_args(world, tmp_path / "c1c.json"), live_factory=T.factory_for(world, "vt", lives),
                    tokenizer=Other())
    assert rc == C1.EXIT_REFUSED and not lives


# --- S3: log windows; retirement may land after the response
def test_s3_late_retirement_waited_for_and_attributed(world, tmp_path):
    out = tmp_path / "c1c.json"
    rc, _ = run_c1c(world, out, args={"retention_wait": 5.0}, c1c_delay=0.3)
    assert rc == C1.EXIT_PASS
    rec = json.loads(out.read_text())
    assert rec["outcome"]["verdict"] == "AS_EXPECTED", rec["outcome"]
    assert all(t["retirement_landed"] for s in rec["sessions"] for t in s["turns"])


def test_s3_retirement_later_than_the_wait_is_not_attributable(world, tmp_path):
    out = tmp_path / "c1c.json"
    rc, _ = run_c1c(world, out, args={"retention_wait": 0.05}, c1c_delay=0.4)
    assert rc == C1.EXIT_INCONCLUSIVE
    rec = json.loads(out.read_text())
    assert rec["outcome"]["verdict"] == "NOT_AS_EXPECTED"
    assert any("INFO retired line" in x for x in rec["outcome"]["reasons"])


def test_s3_attribution_and_stray_rules():
    one = LOG_OK
    assert C1.attribution_problems("t", one) == []
    assert C1.attribution_problems("t", "")
    assert C1.attribution_problems("t", one + one)
    assert C1.stray_problems("x", "unrelated\n") == []
    assert C1.stray_problems("x", one)
    assert C1.retirement_seen(one.splitlines()[1]) and not C1.retirement_seen(one.splitlines()[0])
    assert C1.retirement_seen("Prompt-end retention: session dropped (see above).")


def test_s3_retention_line_before_the_first_request_is_unattributable(world, tmp_path):
    lives = []

    def factory(wt, registry, doc, log, extra_env=None):
        live = T.FakeC1Live("vt", world["ids_doc"], wt, extra_env=extra_env)
        orig = live.worker_health

        def health():
            with open(live.extra_env["MLX_VLM_LOG_FILE"], "a") as f:
                if not getattr(live, "_stray", False):
                    f.write(LOG_OK.splitlines(keepends=True)[1])
                    live._stray = True
            return orig()
        live.worker_health = health
        lives.append(live)
        return live
    out = tmp_path / "c1c.json"
    rc = C1.cmd_c1c(c1c_args(world, out), live_factory=factory, tokenizer=T.StandIn())
    assert rc == C1.EXIT_INCONCLUSIVE
    rec = json.loads(out.read_text())
    assert any("before the first request" in x for x in rec["outcome"]["reasons"])


def test_c1c_worker_without_debug_aborts(world, tmp_path):
    out = tmp_path / "c1c.json"
    lives = []

    def factory(wt, registry, doc, log, extra_env=None):
        live = T.FakeC1Live("vt", world["ids_doc"], wt, extra_env=dict(extra_env, MLX_VLM_LOG_LEVEL="INFO"))
        lives.append(live)
        return live
    rc = C1.cmd_c1c(c1c_args(world, out), live_factory=factory, tokenizer=T.StandIn())
    assert rc == C1.EXIT_ABORT and (tmp_path / "c1c.json.aborted.json").exists()


def test_live_extra_env_is_additive(tmp_path):
    live = C1.W.Live.__new__(C1.W.Live)
    assert C1.W.Live.extra_env == {} and getattr(live, "extra_env") == {}


# ======================================================================================================= verdict
def parts_pass():
    return {"C1a": {"verdict": "PASS", "fail": [], "inconclusive": []},
            "C1b": {"status": "PASS", "fail": [], "inconclusive": [], "quality_non_pass": [], "decision_pass": True,
                    "vt_floors_met": True, "decision": {"verdict": "PASS"}, "descriptive": {}},
            "C1c": {"outcome": {"verdict": "AS_EXPECTED", "reasons": []}},
            "C1d": {"verdict": "PASS", "fail": [], "inconclusive": [], "descriptive": {}}}


def test_verdict_pass():
    v = C1.c1_verdict(parts_pass())
    assert v["overall"] == "PASS" and not v["fail"] and not v["inconclusive"] and "M87 stage 3" in v["meaning"]


@pytest.mark.parametrize("part,patch,overall", [
    ("C1a", {"verdict": "FAIL", "fail": ["(1) c1-x: off route"]}, "FAIL"),
    ("C1a", {"verdict": "FAIL", "fail": ["(3) c1-x: no mma"]}, "FAIL"),
    ("C1a", {"verdict": "FAIL", "fail": ["(2) c1-x: reproduced on the rerun"]}, "FAIL"),
    ("C1d", {"verdict": "FAIL", "fail": ["f0: below-T bit inequality"]}, "FAIL"),
    ("C1a", {"verdict": "INCONCLUSIVE", "inconclusive": ["(2) c1-x: not reproduced"]}, "INCONCLUSIVE"),
    ("C1a", {"verdict": "INCONCLUSIVE", "inconclusive": ["repeat control differs"]}, "INCONCLUSIVE"),
    ("C1a", {"verdict": "RERUN_REQUIRED", "inconclusive": ["(2) violated: rerun"]}, "INCONCLUSIVE"),
    ("C1b", {"status": "INCONCLUSIVE", "inconclusive": ["coverage 50 / 72"]}, "INCONCLUSIVE"),
    ("C1b", {"status": "INCONCLUSIVE", "inconclusive": ["placement refusal leaves 71"]}, "INCONCLUSIVE"),
    ("C1b", {"status": "INCONCLUSIVE", "inconclusive": ["V floor miss"]}, "INCONCLUSIVE"),
    ("C1b", {"status": "INCONCLUSIVE", "inconclusive": ["repeat mismatch"]}, "INCONCLUSIVE"),
    ("C1c", {"outcome": {"verdict": "NOT_AS_EXPECTED", "reasons": ["no line"]}}, "INCONCLUSIVE"),
    ("C1c", {"outcome": {"verdict": "INCOMPLETE", "reasons": ["aborted"]}}, "INCONCLUSIVE"),
    ("C1d", {"verdict": "INCONCLUSIVE", "inconclusive": ["below-T rows missing after one replacement"]}, "INCONCLUSIVE"),
    ("C1b", {"status": "QUALITY_NON_PASS", "quality_non_pass": ["LOSS"], "decision_pass": False,
             "decision": {"verdict": "LOSS"}}, "QUALITY_NON_PASS"),
    ("C1b", {"status": "QUALITY_NON_PASS", "quality_non_pass": ["UNDECIDED"], "decision_pass": False,
             "decision": {"verdict": "UNDECIDED"}}, "QUALITY_NON_PASS"),
    ("C1b", {"status": "QUALITY_NON_PASS", "quality_non_pass": ["V_T-only floor miss"], "vt_floors_met": False},
     "QUALITY_NON_PASS"),
])
def test_verdict_branches(part, patch, overall):
    parts = parts_pass()
    parts[part] = dict(parts[part], **patch)
    v = C1.c1_verdict(parts)
    assert v["overall"] == overall
    assert v["fail"] or v["inconclusive"] or v["quality_non_pass"]


@pytest.mark.parametrize("part", C1.PARTS)
def test_verdict_missing_part_inconclusive(part):
    parts = parts_pass()
    parts[part] = None
    assert C1.c1_verdict(parts)["overall"] == "INCONCLUSIVE"


def test_verdict_fail_outranks_and_lists_every_reason():
    parts = parts_pass()
    parts["C1a"] = dict(parts["C1a"], verdict="FAIL", fail=["(1) a"])
    parts["C1b"] = dict(parts["C1b"], inconclusive=["coverage"])
    parts["C1d"] = dict(parts["C1d"], verdict="INCONCLUSIVE", inconclusive=["below missing"])
    v = C1.c1_verdict(parts)
    assert v["overall"] == "FAIL" and len(v["fail"]) == 1 and len(v["inconclusive"]) == 2


def _part_file(tmp_path, name, rec, b):
    p = tmp_path / f"{name}-{len(list(tmp_path.glob(name + '-*.json')))}.json"
    p.write_text(json.dumps(dict(rec, part=name, bindings=b)))
    return str(p)


def test_cmd_verdict_exit_codes_and_binding_refusal(full, world, tmp_path):
    b = C1.bindings(full["proof"], full["psha"], full["isha"])
    parts = parts_pass()
    parts["C1c"] = {"status": "complete", "sessions": [{"item": "a", "check": {"problems": []}},
                                                         {"item": "b", "check": {"problems": []}}]}
    args = {n.lower(): _part_file(tmp_path, n, parts[n], b) for n in C1.PARTS}
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), out=str(tmp_path / "v.json"), **args)
    assert C1.cmd_verdict(a) == C1.EXIT_PASS
    doc = json.loads((tmp_path / "v.json").read_text())
    assert doc["overall"] == "PASS" and doc["bindings"]["ids_sha256"] == full["isha"] and set(doc["part_sha256"]) == set(C1.PARTS)
    bad = dict(b, gate_t=32768)
    args2 = dict(args, c1d=_part_file(tmp_path, "C1d", parts["C1d"], bad))
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), out=str(tmp_path / "v2.json"), **args2)
    assert C1.cmd_verdict(a) == C1.EXIT_REFUSED and not (tmp_path / "v2.json").exists()
    args3 = dict(args, c1a=_part_file(tmp_path, "C1a", dict(parts["C1a"], verdict="FAIL", fail=["(1) x"]), b))
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), out=str(tmp_path / "v3.json"), **args3)
    assert C1.cmd_verdict(a) == C1.EXIT_FAIL
    args4 = dict(args, c1b=None)
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), out=str(tmp_path / "v4.json"), **args4)
    assert C1.cmd_verdict(a) == C1.EXIT_INCONCLUSIVE
    args5 = dict(args, c1b=_part_file(tmp_path, "C1b", dict(parts["C1b"], quality_non_pass=["LOSS"], decision_pass=False), b))
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), out=str(tmp_path / "v5.json"), **args5)
    assert C1.cmd_verdict(a) == C1.EXIT_QUALITY


def test_cmd_compare_end_to_end(full, world, tmp_path):
    out = tmp_path / "c1b.json"
    a = argparse.Namespace(ids=str(world["ids"]), proof=str(world["proof"]), run_dir=str(full["run_dir"]), out=str(out))
    assert C1.cmd_compare(a) == C1.EXIT_PASS
    doc = json.loads(out.read_text())
    assert doc["part"] == "C1b" and doc["bindings"]["proof_sha256"] == full["psha"]
    assert C1.cmd_compare(a) == C1.EXIT_REFUSED                         # never overwritten


def test_limit_smoke_record_is_never_compared(world, tmp_path):
    a = T.run_args(world, "b1", "vt", tmp_path)
    a.limit = 2
    lives = []
    assert C1.cmd_run(a, live_factory=T.factory_for(world, "vt", lives)) == C1.EXIT_PASS
    rec = json.loads((tmp_path / "b1-vt.json").read_text())
    assert rec["limit"] == 2 and len(rec["rows"]) == 2 and len(lives[0].chats) == 2
    proof, psha, ids_doc, isha = T.proof_and_ids(world)
    with pytest.raises(C1.Refused, match="not the unit's items"):
        C1.load_units(tmp_path, ids_doc, proof, psha, isha)
