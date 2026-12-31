"""M87 stage 1 I2, spec v0.2.3 (fix round 5, the L23 smoke on new2): rendering with the worker's template kwargs (the
deployed `reasoning_effort`), carried replies = content + tool calls (never reasoning), converging turns (a continuation
carrying a reply that did not converge is no control: INCONCLUSIVE, counted). Fakes only; V's real template: the
`test_m87_s1_impl_template.py` module."""
from __future__ import annotations

import json

import pytest

from bench import m87_s1_served as MS
from bench.tests import m86_w4_served_impl_support as W4S
from bench.tests import m87_s1_impl_support as S

EFFORT_YAML = W4S.REGISTRY_YAML.replace("      enable_thinking: true\n    draft_kind",
                                        "      thinking_budget: 81920\n      enable_thinking: true\n"
                                        "      reasoning_effort: medium\n    draft_kind")


def _world(tmp_path_factory, name, registry_yaml=None):
    root = tmp_path_factory.mktemp(name)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        if registry_yaml is not None:
            mp.setattr(W4S, "REGISTRY_YAML", registry_yaml)
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return _world(tmp_path_factory, "m87v023")


@pytest.fixture(scope="module")
def eworld(tmp_path_factory):
    """A world whose V entry carries the deployed `reasoning_effort: medium` (as main_models.yaml does)."""
    assert EFFORT_YAML != W4S.REGISTRY_YAML
    return _world(tmp_path_factory, "m87v023e", EFFORT_YAML)


def run_all(w, root, **knobs):
    root.mkdir(exist_ok=True)
    out = {}
    for arm in MS.ARMS:
        rc, path, live = S.run_arm(w, arm, root, **knobs)
        assert rc == MS.EXIT_PASS, arm
        out[arm] = json.loads(path.read_text())
    return out


def verdict(w, recs):
    sdoc, ssha, ids, isha = MS.load_schedule(w["schedule"])[:4]
    proof, psha = MS.load_proof(w["proof"])
    return MS.compare(recs, sdoc, ssha, ids, isha, proof, psha, tokenizer=S.FakeTok(),
                      source_reader=w["source_reader"])   # v0.2.5: no tokenizer -> refused


def all_rows(rec):
    return [r for p in rec["processes"] for r in p["rows"]]


# ============================================================================================ 1. the template kwargs
def test_template_kwargs_follow_the_registry_entry():
    from mlx_vlm.prompt_utils import get_cache_alignment_kwargs
    align = get_cache_alignment_kwargs()
    gd = {"temperature": 0.5, "thinking_budget": 81920, "enable_thinking": True, "reasoning_effort": "medium"}
    kw = MS.served_template_kwargs({"generation_defaults": gd})
    assert kw == {"enable_thinking": True, "reasoning": True, "reasoning_effort": "medium", "reasoning_strength": "medium",
                  "thinking_budget": 81920, **align}
    # no effort in the registry: the worker passes none (the template's own default applies), nor does the driver
    kw0 = MS.served_template_kwargs({"generation_defaults": {"temperature": 0.5}})
    assert "reasoning_effort" not in kw0 and "reasoning_strength" not in kw0 and kw0["enable_thinking"] is True


def test_the_deployed_registry_resolves_medium():
    """The committed main_models.yaml: V's deployed effort is `medium` (registry-reasoning-effort.txt)."""
    entry = MS.s34.registry_entry(MS.paths.registry_path())[1]
    assert MS.served_template_kwargs(entry)["reasoning_effort"] == "medium"


def test_the_fake_template_sees_a_missing_effort():
    """Known positive for the hermetic parity: without the worker's effort the fake template is off by its effort block
    (V: a system block, the L23 smoke's constant 42 tokens)."""
    tok = S.FakeTok()
    msgs = [{"role": "user", "content": "x"}]
    without = MS.templated_ids(tok, msgs)
    with_ = MS.templated_ids(tok, msgs, None, {"enable_thinking": True, "reasoning_effort": "medium"})
    assert len(without) - len(with_) == len(S.FakeTok.EFFORT_BLOCK)


def test_freeze_records_the_template_kwargs(world, eworld):
    assert "reasoning_effort" not in world["schedule_doc"]["template_kwargs"]
    tk = eworld["schedule_doc"]["template_kwargs"]
    assert tk["reasoning_effort"] == "medium" and tk["enable_thinking"] is True
    assert "medium" in eworld["schedule_doc"]["template_kwargs_source"]
    # the frozen ids are templated with them: no effort block in any request's ids
    blk = [ord(c) for c in S.FakeTok.EFFORT_BLOCK]
    assert all(eworld["ids"][r["id"]][: len(blk)] != blk for r in eworld["schedule_doc"]["requests"])
    assert all(world["ids"][r["id"]][: len(blk)] == blk for r in world["schedule_doc"]["requests"])


def test_schedule_without_template_kwargs_is_invalid(world):
    doc = S.deep(world["schedule_doc"])
    doc.pop("template_kwargs")
    assert any("template_kwargs" in p for p in MS.schedule_problems(doc, world["ids"]))


def test_a_medium_arm_has_token_parity_on_every_row(eworld):
    """The worker (fake) applies the arm registry's medium effort; the driver templates with the same kwargs: parity on
    every row, the run's records carry the kwargs."""
    rc, path, live = S.run_arm(eworld, "new2", eworld["root"])
    assert rc == MS.EXIT_PASS and live.template_kwargs == {"reasoning_effort": "medium"}
    rec = json.loads(path.read_text())
    assert rec["template_kwargs"]["reasoning_effort"] == "medium"
    rows = [r for r in all_rows(rec) if r["kind"] != "cancel"]
    assert rows and all(r["prompt_tokens"] == r["prompt_tokens_templated"] for r in rows)


def test_a_driver_without_the_workers_kwargs_breaks_parity(eworld, monkeypatch, tmp_path):
    """Known positive end to end: a driver that drops the effort (the defect) is off by the effort block on every row."""
    real = MS.served_template_kwargs

    def no_effort(entry):
        return {k: v for k, v in real(entry).items() if k not in ("reasoning_effort", "reasoning_strength")}
    w = dict(eworld, schedule=tmp_path / "s.json")
    monkeypatch.setattr(MS, "served_template_kwargs", no_effort)
    assert MS.cmd_freeze(S.freeze_args(w, w["schedule"]), tokenizer=S.FakeTok()) == MS.EXIT_PASS
    w["schedule_doc"] = json.loads(w["schedule"].read_text())
    rc, path, _ = S.run_arm(w, "new2", tmp_path)
    assert rc == MS.EXIT_PASS
    rows = [r for r in all_rows(json.loads(path.read_text())) if r["kind"] != "cancel"]
    assert rows and all(r["prompt_tokens_templated"] - r["prompt_tokens"] == len(S.FakeTok.EFFORT_BLOCK) for r in rows)


def test_run_refuses_when_the_arm_entry_gives_other_kwargs(eworld, monkeypatch, tmp_path, capsys):
    real = MS.served_template_kwargs
    monkeypatch.setattr(MS, "served_template_kwargs", lambda e: dict(real(e), reasoning_effort="low"))  # allow-shorthand (a reasoning-effort value, not a model)
    rc, _, live = S.run_arm(eworld, "new1", tmp_path)
    assert rc == MS.EXIT_REFUSED and live is None
    assert "template kwargs" in capsys.readouterr().err


# ================================================================================================= 2. the carry
@pytest.fixture(scope="module")
def runs(world):
    return run_all(world, world["root"] / "runs")


def test_no_sent_body_carries_reasoning(world, runs):
    for arm, rec in runs.items():
        for r in all_rows(rec):
            body = MS.fill_body(next(q for q in world["schedule_doc"]["requests"] if q["id"] == r["id"])["body"],
                                {x["id"]: x["reply"] for x in all_rows(rec) if x.get("reply")})
            assert not any(k.startswith("reasoning") for m in body["messages"] for k in m), (arm, r["id"])
    assert not hasattr(MS, "CARRY_REASONING")
    assert world["schedule_doc"]["carry"]["reasoning_carried"] is False


# ========================================================================================= 3. converging turns
def test_body_budget_timeout_and_rows_record_finish(world, runs, monkeypatch):
    assert MS.MAX_TOKENS == 8192 and all(r["body"]["max_tokens"] == 8192 for r in world["schedule_doc"]["requests"])
    assert MS.REQUEST_TIMEOUT_S == 4424 == world["schedule_doc"]["params"]["timeout"]["default_s"]
    seen = {}
    monkeypatch.setattr(MS, "cmd_run", lambda a: seen.setdefault("run", a.timeout) and 0)
    monkeypatch.setattr(MS, "cmd_capacity", lambda a: seen.setdefault("capacity", a.timeout) and 0)
    MS.main(["run", "--arm", "old", "--arm-worktree", "x", "--proof", "p", "--out", "o", "--schedule", "s"])
    MS.main(["capacity", "--arm", "new2", "--arm-worktree", "x", "--proof", "p", "--out", "o", "--capacity", "c",
             "--calibration", "k"])
    assert seen == {"run": float(MS.REQUEST_TIMEOUT_S), "capacity": 3600.0}      # I3 keeps its own (512-token bodies)
    for r in all_rows(runs["new1"]):
        if r["kind"] == "cancel":
            assert r["finish_reason"] is None
        else:
            assert r["finish_reason"] == r["identity"]["finish_reason"]
    assert runs["new1"]["max_tokens"] == MS.MAX_TOKENS and runs["new1"]["timeout_s"] == 60.0


def test_turns_ask_for_short_answers(world):
    for r in world["schedule_doc"]["requests"]:
        last = r["body"]["messages"][-1]
        if last["role"] == "user":
            short = ("one sentence", "one-sentence", "name only", "yes or no", "\"none\"")
            assert any(q in last["content"] for q in short), r["id"]


@pytest.mark.parametrize("fin,content,calls,want", [
    ("stop", "An answer.", [], None), ("tool_calls", "", [{"id": "x"}], None), ("stop", "  \n", [], "empty content"),
    ("length", "partial", [], "'length'"), ("length", "", [], "empty content"), ("tool_calls", "", [], "empty content"),
    (None, "x", [], "None")])
def test_reply_convergence(fin, content, calls, want):
    why = MS.reply_unconverged({"identity": {"finish_reason": fin},
                                "reply": {"content": content, "reasoning": "r", "tool_calls": calls}})
    assert (why is None) if want is None else (want in why)


def test_clean_runs_have_no_non_control(world, runs):
    v = verdict(world, runs)
    assert v["overall"] == "PASS"
    assert v["non_controls"]["count"] == 0 and v["non_controls"]["inconclusive_comparisons"] == 0


@pytest.mark.parametrize("knob", ["length_ids", "empty_ids"])
def test_a_continuation_of_an_unconverged_reply_is_no_control(world, tmp_path, knob):
    """alt/A/t1 served by length (or with an empty content) on every arm: alt/A/t2 is no control -- its comparisons and
    cells are INCONCLUSIVE with that reason, never PASS / FAIL; compare reports how many."""
    recs = run_all(world, tmp_path / knob, **{knob: {"alt/A/t1"}})
    v = verdict(world, recs)
    nc = v["non_controls"]
    # v0.2.7 (Sol 6): alt/A/t3 continues alt/A/t2 (which carries the unconverged alt/A/t1): no control either
    assert {(r["request"]) for r in nc["rows"]} == {"alt/A/t2", "alt/A/t3"} and nc["count"] == 16  # 2 x 4 arms x 2 procs
    assert {r["request"] for r in nc["unconverged_replies"]} >= {"alt/A/t1"}
    for name in ("a_new1", "a_new2", "c_new1", "c_new2", "c_new4"):
        item = v["checks"][name]["items"]["alt/A/t2"]
        assert item["verdict"] == "INCONCLUSIVE" and "no control" in item["reason"] and item.get("non_control"), name
        assert "alt/A/t2" not in v["checks"][name]["fail"]
    for arm in MS.ARMS:
        inc = v["checks"][f"expectations_{arm}"]["inconclusive"]
        assert any("alt/A/t2" in s and "no control" in s for s in inc), arm
    assert nc["inconclusive_comparisons"] >= 5 + 2 * len(MS.ARMS)
    assert v["overall"] == "INCONCLUSIVE"


def test_an_unconverged_reply_nobody_carries_changes_nothing(world, tmp_path):
    """edit/E/t2 is carried by no turn: its own finish is an identity field like any other, no control is lost."""
    recs = run_all(world, tmp_path / "uncarried", length_ids={"edit/E/t2"})
    v = verdict(world, recs)
    assert v["non_controls"]["count"] == 0 and v["overall"] == "PASS"


def test_a_fail_elsewhere_still_stands_with_a_non_control(world, tmp_path):
    recs = run_all(world, tmp_path / "failtoo", length_ids={"alt/A/t1"})
    for r in all_rows(recs["new2"]):
        if r["id"] == "tool/D/t1":             # v0.2.5: a different response = stored reply + its digest (reasoning)
            r["reply"]["reasoning"] = "another thought"
            r["identity"]["reasoning_sha256"] = MS.reply_digest("reasoning", "another thought")
            r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    assert verdict(world, recs)["overall"] == "FAIL"
