"""R1 served identity (bench/r1_identity.py): `run` against a mocked router / worker and task server (launch order, M50
before HTTP, the two worker processes, the abort rules, preconditions, refusals, smoke, progress / watch lines) and
`compare` (IDENTICAL / DIFFERENT / INCONCLUSIVE / INVALID / INCOMPLETE, the differing-fixture listing with bench and first
offset, binding refusals). No model, no GPU, no router."""
from __future__ import annotations

import json

import pytest

from bench import r1_identity as R
from bench import s34_carry_over as s34
from bench.tests import test_r1_identity_impl_support as T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("r1run"))


@pytest.fixture(scope="module")
def base_runs(world, tmp_path_factory):
    """Both arms, every model, well-behaved fakes."""
    d = tmp_path_factory.mktemp("base")
    out = {}
    for arm in ("today", "r1"):
        rc, fake = T.run_arm(world, arm, d / f"{arm}.json")
        assert rc == R.EXIT_OK, (d / f"{arm}.json.aborted.json").read_text() if (d / f"{arm}.json.aborted.json").exists() else rc
        rc, tfake = T.run_arm(world, arm, d / f"{arm}-task.json", task=True)
        assert rc == R.EXIT_OK
        out[arm] = {"rec": d / f"{arm}.json", "task": d / f"{arm}-task.json", "fake": fake, "tfake": tfake}
    return out


def compare(world, today, r1, out, smoke=False):
    return R.cmd_compare(T.compare_args(world, today, r1, out, smoke))


def verdict(path):
    return json.loads(path.read_text())


# ---------------------------------------------------------------------------------------------------------------- run
def test_identical_arms_give_identical_and_rc0(world, base_runs, tmp_path):
    b = base_runs
    out = tmp_path / "v.json"
    rc = compare(world, [b["today"]["rec"], b["today"]["task"]], [b["r1"]["rec"], b["r1"]["task"]], out)
    v = verdict(out)
    assert rc == R.EXIT_OK and v["overall"] == "IDENTICAL", v
    assert set(v["models"]) == {T.V, T.TEXT, T.TASK} and v["missing_models"] == []
    assert all(m["verdict"] == "IDENTICAL" for m in v["models"].values())
    assert v["sensitivity"] == {"model": T.V, "status": "PASS", "arms": {"today": "DIFFERS", "r1": "DIFFERS"}}


def test_m50_and_ownership_before_any_http(base_runs):
    order = base_runs["today"]["fake"].order
    first_http = next(i for i, x in enumerate(order) if x.startswith(("http:", "chat:")))
    assert order[:4] == ["launch", "listening", "m50", "descends"] and first_http > 3
    assert order[-1] == "stack_stop" and order.count("m50") == 2


def test_two_worker_processes_per_model_with_the_repeats(world, base_runs):
    rec = json.loads(base_runs["today"]["rec"].read_text())
    assert rec["schema"] == R.SCHEMA_ARM and rec["status"] == "complete" and not rec["smoke"]
    assert [m["model"] for m in rec["models"]] == [T.V, T.TEXT]
    for m in rec["models"]:
        p1, p2 = m["processes"]
        assert p1["worker"]["pid"] != p2["worker"]["pid"]
        frozen = {x["model"]: x for x in world["fixtures_doc"]["models"]}[m["model"]]["fixtures"]
        assert [r["fixture"] for r in p1["rows"]] == [f["id"] for f in frozen]
        assert [r["fixture"] for r in p2["rows"]] == ["math500-1", "math500-2", "math500-3", "humanevalplus-1",
                                                      "humanevalplus-2", "long"]
        assert all(r["preconditions"] == [] and r["cached_tokens"] == 0 for r in p1["rows"] + p2["rows"])
        assert p1["runtime_report"]["kv"]["--max-kv-size"] == "262144"
    assert rec["models"][0]["processes"][0]["runtime_report"]["draft_kind"] == "mtp"
    assert rec["models"][1]["processes"][0]["runtime_report"]["draft_kind"] == "off"
    assert rec["power_start"]["ac_140w"] is True and rec["power_start"]["battery_ok"] is True
    raw = json.loads((base_runs["today"]["rec"].parent / "today.json.raw.json").read_text())
    assert raw["schema"] == R.SCHEMA_RAW and f"{T.V}|2|long" in raw["rows"]
    tool = {r["fixture"]: r for r in rec["models"][0]["processes"][0]["rows"]}["tool"]
    assert tool["identity"]["finish_reason"] == "tool_calls"


def test_task_model_two_launches_each_stopped(base_runs):
    tf = base_runs["today"]["tfake"]
    assert tf.launches == 2 and tf.stops == 2 and tf.order == ["launch", "stop", "launch", "stop"]
    rec = json.loads(base_runs["today"]["task"].read_text())
    p1, p2 = rec["models"][0]["processes"]
    assert rec["kind"] == "task" and p1["worker"]["pid"] != p2["worker"]["pid"]
    assert "--embedding-model" in p1["worker"]["argv"]


def test_progress_lines_for_a_watcher(world, tmp_path, capsys):
    rc, _ = T.run_arm(world, "today", tmp_path / "a.json", models=T.TEXT)
    assert rc == R.EXIT_OK
    lines = [ln for ln in capsys.readouterr().out.splitlines() if " R1ID PROGRESS " in ln]
    assert len(lines) == 17 + 6               # 12 capped + tool + 2 full + long + quoted (v0.4.1); 5 + long repeated
    last = json.loads(lines[-1].split(" R1ID PROGRESS ", 1)[1])
    assert last["done"] == last["total"] == 23 and last["model"] == T.TEXT and last["fixture"] == "long"


def test_watch_tick_records_eta_estimate_power_and_suites():
    w = R.Watch(10, 600.0, "r1id/today", power_fn=lambda: {"wattage_w": 140}, suites_fn=lambda: [{"pid": 1, "cmd": "pytest"}])
    w.rows += [{"finish_reason": "length", "completion_tokens": 100}, {"finish_reason": "stop", "completion_tokens": 300}]
    t = w.tick()
    assert t["done"] == 2 and t["total"] == 10 and t["finish"] == {"length": 1, "stop": 1}
    assert t["tokens_mean"] == 200 and t["tokens_max"] == 300 and t["estimate_min"] == 10.0
    assert t["test_suites"] == [{"pid": 1, "cmd": "pytest"}] and t["power"] == {"wattage_w": 140}
    assert "projected_vs_estimate" in t and w.ticks == [t]


@pytest.mark.parametrize("knobs, match", [
    ({"transport_at": 3}, "Transport"),
    ({"malformed_at": 2}, "completion_tokens"),
    ({"finish_at": 1}, "finish_reason"),
    ({"pid_change_at": 4}, "worker pid changed"),
    ({"draft_override": "suffix"}, "--draft-kind"),
    ({"reuse_pid": True}, "earlier process"),
])
def test_aborts_write_the_aborted_record_and_stop(world, tmp_path, knobs, match):
    out = tmp_path / "x.json"
    rc, fake = T.run_arm(world, "today", out, knobs=knobs, models=T.V)
    assert rc == R.EXIT_ABORT and not out.exists()
    rec = json.loads((tmp_path / "x.json.aborted.json").read_text())
    assert rec["status"] == "aborted" and match in rec["abort"], rec["abort"]
    assert (tmp_path / "x.json.aborted.raw.json").exists()
    assert fake.order[-1] == "stack_stop"


def test_m50_fault_stops_only_this_launch(world, tmp_path):
    rc, fake = T.run_arm(world, "today", tmp_path / "x.json", knobs={"m50_error": "M50: other config"}, models=T.V)
    assert rc == R.EXIT_ABORT and fake.launch_stops == 1 and "stack_stop" not in fake.order
    assert not any(x.startswith(("http:", "chat:")) for x in fake.order)


def test_a_stop_that_leaves_the_launch_alive_aborts(world, tmp_path):
    rc, _ = T.run_arm(world, "today", tmp_path / "x.json", knobs={"pids_alive_after_stop": [4242]}, models=T.TEXT)
    assert rc == R.EXIT_ABORT
    assert "stop did not free" in json.loads((tmp_path / "x.json.aborted.json").read_text())["abort"]


def test_task_server_with_another_embedding_model_aborts(world, tmp_path):
    rc, tf = T.run_arm(world, "today", tmp_path / "t.json", task=True, knobs={"embedding": "other/embedder"})
    assert rc == R.EXIT_ABORT and tf.stops == 1
    assert "--embedding-model" in json.loads((tmp_path / "t.json.aborted.json").read_text())["abort"]


@pytest.mark.parametrize("kw, match", [
    ({"models": f"{T.V},{T.TASK}"}, "task model runs alone"),
    ({"models": f"{T.V},{T.TEXT}", "limit": 1}, "exactly one model"),
    ({"models": "Unknown-Test-Model"}, "not frozen"),
    ({"arm": "r2"}, "not a proven arm"),
])
def test_refusals_before_launch(world, tmp_path, kw, match, capsys):
    rc, fake = T.run_arm(world, kw.pop("arm", "today"), tmp_path / "x.json", **kw)
    assert rc == R.EXIT_REFUSED and fake is None and match in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_busy_ports_refuse_before_launch(world, tmp_path):
    rc, fake = T.run_arm(world, "today", tmp_path / "x.json", knobs={"busy": [":8000"]}, models=T.V)
    assert rc == R.EXIT_REFUSED and "launch" not in fake.order and list(tmp_path.iterdir()) == []


def test_wrong_worktree_for_the_arm_refuses(world, tmp_path):
    a = T.run_args(world, "r1", tmp_path / "x.json", arm_worktree=str(world["arms"]["today"]), models=T.V)
    assert R.cmd_run(a, live_factory=lambda pre: pytest.fail("launched")) == R.EXIT_REFUSED


def test_existing_record_refuses(world, base_runs):
    a = T.run_args(world, "today", base_runs["today"]["rec"], models=T.V)
    assert R.cmd_run(a, live_factory=lambda pre: pytest.fail("launched")) == R.EXIT_REFUSED


# ------------------------------------------------------------------------------------------------------------ compare
def test_a_flipped_fixture_is_different_with_its_bench_and_offset(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", knobs={"flip": {(T.TEXT, "mbppplus-2")}})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    rc = compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out)
    v = verdict(out)
    assert rc == R.EXIT_DIFFERENT and v["overall"] == "DIFFERENT"
    m = v["models"][T.TEXT]
    assert m["verdict"] == "DIFFERENT" and m["recertify_axes"] == ["mbppplus"]
    (d,) = m["differing"]
    assert d["fixture"] == "mbppplus-2" and d["bench"] == "mbppplus"
    assert set(d["fields"]) == {"reasoning_sha256", "content_sha256"}
    raw = json.loads((base_runs["today"]["rec"].parent / "today.json.raw.json").read_text())["rows"][f"{T.TEXT}|1|mbppplus-2"]
    # v0.4 (Sol 7): the sidecar keeps each field's representation; the offset is taken over the string value
    assert d["first_differing_offset"]["reasoning"] == len(raw["reasoning"]["value"])   # r1 appends a tag
    assert d["first_differing_offset"]["tool_calls"] is None
    assert v["models"][T.V]["verdict"] == "IDENTICAL"
    assert v["missing_models"] == [T.TASK] and v["sensitivity"]["status"] == "PASS"


def test_a_prompt_token_change_is_different_even_when_a_repeat_is_unstable(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                      knobs={"prompt_shift": {(T.TEXT, "tool"): 1}, "unstable": {(T.TEXT, "math500-2")}})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_DIFFERENT
    m = verdict(out)["models"][T.TEXT]
    assert m["verdict"] == "DIFFERENT" and m["input_changes"] == ["tool"] and m["unstable"] == ["r1 math500-2"]


def test_an_unstable_repeat_is_inconclusive(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", knobs={"unstable": {(T.V, "long")},
                                                               "flip": {(T.V, "cjudge-1")}})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_INCONCLUSIVE
    m = verdict(out)["models"][T.V]
    assert m["verdict"] == "INCONCLUSIVE" and m["stable"]["r1"]["long"] is False
    # listed, never attributed; v0.4 (Sol 9): r1's drifting process-2 `long` differs from today's process 2 and is listed
    assert [(d["fixture"], d["attributed"]) for d in m["differing"]] == [("cjudge-1", False), ("long", False)]
    assert m["differing"][1]["processes"] == [2]
    assert m["recertify_axes"] == []


def test_a_stable_difference_is_different_whatever_another_fixtures_repeat_shows(world, base_runs, tmp_path):
    """v0.3, judged per fixture: math500-1 (repeated, stable) differs while math500-2's repeat is unstable -> DIFFERENT,
    with math500-1 attributed and the unstable repeat listed; an unrepeated differing fixture is not attributed then."""
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                      knobs={"flip": {(T.TEXT, "math500-1"), (T.TEXT, "cjudge-2")}, "unstable": {(T.TEXT, "math500-2")}})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_DIFFERENT
    m = verdict(out)["models"][T.TEXT]
    assert m["verdict"] == "DIFFERENT" and m["recertify_axes"] == ["math500"]
    # v0.4 (Sol 9): math500-2's drifting process 2 on r1 is a listed, unattributed cross-arm difference
    assert [(d["fixture"], d["attributed"]) for d in m["differing"]] == [("math500-1", True), ("math500-2", False),
                                                                          ("cjudge-2", False)]
    assert m["unstable"] == ["r1 math500-2"]


def test_an_unrepeated_difference_is_different_when_determinism_is_shown(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={"flip": {(T.TEXT, "full-math500")}})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_DIFFERENT
    m = verdict(out)["models"][T.TEXT]
    assert [(d["fixture"], d["attributed"]) for d in m["differing"]] == [("full-math500", True)]
    assert m["recertify_axes"] == ["math500"] and m["unstable"] == []


@pytest.mark.parametrize("knob", ["cached_at", "no_cached_at"])
def test_a_failed_precondition_is_recorded_and_makes_the_model_inconclusive(world, base_runs, tmp_path, knob):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={knob: 2})
    assert rc == R.EXIT_OK
    rec = json.loads((tmp_path / "r1.json").read_text())
    row = rec["models"][0]["processes"][0]["rows"][2]
    assert row["preconditions"] and ("cached_tokens" in row["preconditions"][0])
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_INCONCLUSIVE
    assert verdict(out)["models"][T.TEXT]["verdict"] == "INCONCLUSIVE"


def test_a_blind_sensitivity_fixture_makes_the_run_invalid(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.V, knobs={"ignore_seed": True})
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_INVALID
    v = verdict(out)
    assert v["overall"] == "INVALID" and v["sensitivity"]["arms"]["r1"] == "EQUAL"


def test_without_the_sensitivity_model_the_verdict_is_incomplete(world, base_runs, tmp_path):
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT)
    assert rc == R.EXIT_OK
    out = tmp_path / "v.json"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], out) == R.EXIT_INCOMPLETE
    v = verdict(out)
    assert v["overall"] == "INCOMPLETE" and v["sensitivity"]["status"] == "NOT_RUN"
    assert v["models"][T.TEXT]["verdict"] == "IDENTICAL" and v["only_in"]["today"] == [T.V]


def test_compare_refuses_inconsistent_inputs(world, base_runs, tmp_path):
    b = base_runs
    assert compare(world, [b["today"]["rec"]], [b["today"]["rec"]], tmp_path / "1.json") == R.EXIT_REFUSED   # arm label
    assert compare(world, [b["today"]["rec"], b["today"]["rec"]], [b["r1"]["rec"]], tmp_path / "2.json") == R.EXIT_REFUSED
    rec = json.loads(b["r1"]["rec"].read_text())
    rec["models"][0]["processes"][0]["rows"][0]["body_sha256"] = "0" * 64
    bad = T.dump(tmp_path / "bad.json", rec)
    assert compare(world, [b["today"]["rec"]], [bad], tmp_path / "3.json") == R.EXIT_REFUSED
    rec = json.loads(b["r1"]["rec"].read_text())
    rec["models"][0]["processes"][1]["rows"].pop()
    bad2 = T.dump(tmp_path / "bad2.json", rec)
    assert compare(world, [b["today"]["rec"]], [bad2], tmp_path / "4.json") == R.EXIT_REFUSED
    T.dump(tmp_path / "ok.json", json.loads(b["r1"]["rec"].read_text()))
    raw = json.loads((b["r1"]["rec"].parent / "r1.json.raw.json").read_text())
    raw["rows"][f"{T.V}|1|tool"]["content"] = "tampered"
    T.dump(tmp_path / "ok.json.raw.json", raw)
    assert compare(world, [b["today"]["rec"]], [tmp_path / "ok.json"], tmp_path / "5.json") == R.EXIT_REFUSED
    assert not any((tmp_path / f"{i}.json").exists() for i in range(1, 6))


def test_smoke_takes_one_fixture_of_every_kind_and_compares_only_as_smoke(world, base_runs, tmp_path):
    for arm in ("today", "r1"):
        rc, fake = T.run_arm(world, arm, tmp_path / f"{arm}.json", models=T.V, limit=1)
        assert rc == R.EXIT_OK
    rec = json.loads((tmp_path / "today.json").read_text())
    assert rec["smoke"] is True and rec["limit"] == 1
    p1, p2 = rec["models"][0]["processes"]
    assert [r["fixture"] for r in p1["rows"]] == ["math500-1", "humanevalplus-1", "mbppplus-1", "cjudge-1", "tool",
                                                  "visionqa", "full-math500", "long", "sensitivity", "quoted"]
    assert [r["fixture"] for r in p2["rows"]] == ["math500-1", "humanevalplus-1", "long"]
    assert compare(world, [tmp_path / "today.json"], [tmp_path / "r1.json"], tmp_path / "v.json") == R.EXIT_REFUSED
    rc = compare(world, [tmp_path / "today.json"], [tmp_path / "r1.json"], tmp_path / "v.json", smoke=True)
    v = verdict(tmp_path / "v.json")
    # v0.4 (Sol 4 / GLM 4): a smoke compare is overall SMOKE, exit 7 (was INCOMPLETE, exit 6, in v0.3)
    assert rc == R.EXIT_SMOKE and v["smoke"] is True and v["models"][T.V]["verdict"] == "IDENTICAL"
    assert v["overall"] == "SMOKE" and v["overall_if_certifying"] == "INCOMPLETE"
    assert v["sensitivity"]["status"] == "PASS"
    assert compare(world, [base_runs["today"]["rec"]], [tmp_path / "r1.json"], tmp_path / "w.json") == R.EXIT_REFUSED


# ------------------------------------------------------------------------------------------------------------ helpers
def test_parse_completion_keeps_the_fields_s34_send_reads(monkeypatch):
    """v0.4 (Sol 7) replaces the v0.3 equivalence with `s34.send` (which collapses null / absent to ""): the shared parser
    reads the same fields, token counts and finish reason; its digests cover each field's presence and value, the
    tool-call ids excluded."""
    doc = {"choices": [{"message": {"role": "assistant", "reasoning": "think ✓", "content": "ans",
                                    "tool_calls": [{"id": "c", "function": {"name": "f", "arguments": "{}"}}]},
                        "finish_reason": "tool_calls"}],
           "usage": {"prompt_tokens": 12, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 0}}}

    class Resp:
        headers = {}

        def read(self):
            return json.dumps(doc).encode()

        def close(self):
            pass
    monkeypatch.setattr(s34, "post_raw", lambda path, b, headers, timeout: Resp())
    a = s34.send({"id": "x", "headers": {}, "stream": False}, {}, 5, capture_ids=True)
    b = R.parse_completion(doc, "x", 0.1)
    for k in ("reasoning", "content", "text", "finish_reason", "completion_tokens", "prompt_tokens"):
        assert a[k] == b[k]
    assert R.raw_fields(b)["tool_calls"] == {"present": True, "key": "tool_calls",
                                             "value": [{"function": {"name": "f", "arguments": "{}"}}]}
    assert R.identity(b)["content_sha256"] == R.rep_sha({"present": True, "key": "content", "value": "ans"})
    assert b["cached_tokens"] == 0 and R.bracket_problems(b, [1, 1], 1) == []


def test_bracket_and_precondition_rules():
    ok = R.parse_completion({"choices": [{"message": {"content": "a"}, "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": 3, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 0}}},
                            "x", 0.1)
    assert R.bracket_problems(ok, [1, 1], 1) == [] and R.precondition_problems(ok) == []
    assert "pid changed" in R.bracket_problems(ok, [1, 2], 1)[0]
    assert R.bracket_problems({**ok, "prompt_tokens": None}, [1, 1], 1)
    assert R.precondition_problems({**ok, "cached_tokens": 5})[0].startswith("cached_tokens 5")
    assert R.precondition_problems({**ok, "cached_tokens": None})[0].startswith("missing field")
