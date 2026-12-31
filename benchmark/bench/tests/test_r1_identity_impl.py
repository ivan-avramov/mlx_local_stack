"""R1 served identity (bench/r1_identity.py): make-arms / prove-arms git facts, freeze (layout, selection, the harness's
own request builder, caps, thinking, the long and sensitivity fixtures, refusals), the smoke selection and the additive
helpers in generate / benchmarks / m86_w4_served. No model, no GPU, no router."""
from __future__ import annotations

import argparse
import json
import random

import pytest

from bench import benchmarks, client, generate, model_params, rowschema
from bench import m86_w4_served as W
from bench import r1_identity as R
from bench.s34_carry_over import canon, sha256_bytes
from bench.tests import m86_w4_served_impl_support as S
from bench.tests import test_r1_identity_impl_support as T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("r1world"))


def models_of(world):
    return {m["model"]: m for m in world["fixtures_doc"]["models"]}


def fx_of(world, model):
    return {f["id"]: f for f in models_of(world)[model]["fixtures"]}


# ------------------------------------------------------------------------------------------------------------- arms
def test_proof_records_one_parent_and_exactly_the_two_gitlinks(world):
    proof = json.loads(world["proof"].read_text())
    base = world["base"]
    assert proof["schema"] == R.SCHEMA_PROOF and proof["status"] == "ok" and proof["base"] == base
    today, r1 = proof["arms"]["today"], proof["arms"]["r1"]
    assert today["parents"] == [base] and r1["parents"] == [base]
    assert today["tree_diff"] == []
    assert sorted(e["path"] for e in r1["tree_diff"]) == ["src/mlx-serve", "src/mlx-vlm"]
    assert sorted(e["path"] for e in proof["cross_diff"]) == ["src/mlx-serve", "src/mlx-vlm"]
    assert today["gitlinks"] == {sub: world["forks"][n][0] for sub, n in W.SUBMODULES}
    assert r1["gitlinks"] == {sub: world["forks"][n][1] for sub, n in W.SUBMODULES}
    assert today["registry_sha256"] == r1["registry_sha256"] == proof["registry_sha256"]


def test_make_arms_command_and_its_refusals(tmp_path, monkeypatch):
    world = T.build_world(tmp_path)
    wd = tmp_path / "wd"
    wd.mkdir()
    monkeypatch.setenv("STACK_WORKDIR", str(wd))
    a = argparse.Namespace(repo=str(world["repo"]), base="HEAD", out_dir=str(tmp_path / "elsewhere"), skip_today=False,
                           no_sync=True, **T.sha_args(world))
    assert R.cmd_make_arms(a) == R.EXIT_REFUSED                       # not under $STACK_WORKDIR
    a.out_dir = str(wd / "arms")
    assert R.cmd_make_arms(a) == R.EXIT_OK
    head = S.sh(["git", "rev-parse", "HEAD"], wd / "arms" / "today")
    assert S.sh(["git", "rev-list", "--parents", "-n", "1", head], wd / "arms" / "today").split()[1:] == [world["base"]]
    assert R.cmd_make_arms(a) == R.EXIT_REFUSED                       # arms are made once
    pa = argparse.Namespace(repo=str(world["repo"]), base="HEAD", arms_dir=str(wd / "arms"), out=str(tmp_path / "p.json"),
                            **T.sha_args(world))
    assert R.cmd_prove_arms(pa) == R.EXIT_OK
    assert R.cmd_prove_arms(pa) == R.EXIT_REFUSED                     # never overwritten
    # a further r1-type arm next to today, proven under its own label
    b = argparse.Namespace(**{**vars(a), "skip_today": True, "r1_label": "r1-st"})
    assert R.cmd_make_arms(b) == R.EXIT_OK
    pb = argparse.Namespace(**{**vars(pa), "r1_label": "r1-st", "out": str(tmp_path / "p2.json")})
    assert R.cmd_prove_arms(pb) == R.EXIT_OK
    assert set(json.loads((tmp_path / "p2.json").read_text())["arms"]) == {"today", "r1-st"}
    bad = argparse.Namespace(**{**vars(pa), "r1_label": "candidate", "out": str(tmp_path / "p3.json")})
    assert R.cmd_prove_arms(bad) == R.EXIT_REFUSED                    # labels are r1*


def test_arm_shas_refuse_equal_gitlinks_and_foreign_base_pins(tmp_path):
    world = T.build_world(tmp_path)
    same = argparse.Namespace(**T.sha_args(world, r1_vlm_sha=world["forks"]["mlx-vlm"][0],
                                              r1_serve_sha=world["forks"]["mlx-serve"][0]))
    with pytest.raises(R.Refused, match="equal today"):
        R.arm_shas(world["repo"], world["base"], same)
    foreign = argparse.Namespace(**T.sha_args(world, today_vlm_sha=world["forks"]["mlx-vlm"][1]))
    with pytest.raises(R.Refused, match="the base pins"):
        R.arm_shas(world["repo"], world["base"], foreign)


def test_prove_refuses_a_registry_change_and_a_dirty_arm(tmp_path):
    world = T.build_world(tmp_path)
    today = {sub: world["forks"][n][0] for sub, n in W.SUBMODULES}
    r1 = {sub: world["forks"][n][1] for sub, n in W.SUBMODULES}
    arms = tmp_path / "arms"
    for arm, shas in (("today", today), ("r1", r1)):
        W.make_arm(world["repo"], world["base"], arms / arm, "v", shas, sync=False, message=R.arm_message(arm, shas),
                   allow_empty=True)
    reg = arms / "r1" / "main_models.yaml"
    reg.write_text(reg.read_text() + "# edited\n")
    with pytest.raises(R.Refused, match="tracked changes"):
        R.prove(world["repo"], arms, world["base"], today, r1, "r1")
    S.sh(["git", "commit", "-q", "--amend", "-a", "--no-edit"], arms / "r1")
    with pytest.raises(R.Refused, match="tree diff|byte-identical"):
        R.prove(world["repo"], arms, world["base"], today, r1, "r1")


def test_make_arm_defaults_are_the_w4_arms(tmp_path):
    """The additive kwargs leave m86_w4_served.make_arm's default commit (message, no empty commit) as it was."""
    world = S.build_world(tmp_path)
    shas = {sub: world["forks"][n][1] for sub, n in W.SUBMODULES}
    head = W.make_arm(world["repo"], world["base"], tmp_path / "v", "v", shas, sync=False)
    msg = S.sh(["git", "log", "-1", "--format=%s", head], tmp_path / "v")
    assert msg.startswith("chore(stack): M86 W4 served arm V for ")
    with pytest.raises(Exception):     # nothing to commit without allow_empty (gitlinks as the base pins them)
        W.make_arm(world["repo"], world["base"], tmp_path / "v0", "v",
                   {sub: world["forks"][n][0] for sub, n in W.SUBMODULES}, sync=False)


# ----------------------------------------------------------------------------------------------------------- freeze
def test_every_registry_model_frozen_with_its_layout(world):
    doc = world["fixtures_doc"]
    assert [m["model"] for m in doc["models"]] == [T.TEXT, T.V, T.TASK]
    ids = {m["model"]: [f["id"] for f in m["fixtures"]] for m in doc["models"]}
    capped = [f"{b}-{i}" for b in R.CAPPED_BENCHES for i in (1, 2, 3)]
    tail = ["full-math500", "full-humanevalplus", "long"]
    # v0.4.1: every model ends with its `quoted` fixture
    assert ids[T.V] == capped + ["tool", "visionqa"] + tail + ["sensitivity", "quoted"]
    assert ids[T.TEXT] == capped + ["tool"] + tail + ["quoted"]        # text-only: no vision fixture
    assert ids[T.TASK] == capped + ["tool"] + tail + ["quoted"]
    assert models_of(world)[T.TASK]["kind"] == "task" and models_of(world)[T.V]["kind"] == "router"
    assert doc["sensitivity_model"] == T.V and doc["registry"]["sha256"] == sha256_bytes(T.REGISTRY_YAML.encode())
    assert R.fixtures_problems(doc) == []


def test_selection_is_seeded_outcome_independent_and_recorded(world):
    doc = world["fixtures_doc"]
    loader = T.FakeLoader(world["root"])
    for b in R.CAPPED_BENCHES:
        ids = sorted(str(it["id"]) for it in loader(b))
        want = random.Random(R.SELECT_SEED).sample(ids, 3)
        assert doc["selection"][b]["ids"] == want
        assert doc["selection"][b]["sorted_ids_sha256"] == sha256_bytes(canon(ids))
        for m in doc["models"]:        # the same items for every model
            assert [f["item_id"] for f in m["fixtures"] if f["kind"] == "capped" and f["bench"] == b] == want
    vids = sorted(r["id"] for r in loader("visionqa-meta"))
    assert doc["selection"]["visionqa"]["ids"] == random.Random(R.SELECT_SEED).sample(vids, 1)
    assert fx_of(world, T.V)["visionqa"]["item_id"] == doc["selection"]["visionqa"]["ids"][0]
    for m in doc["models"]:
        for f in m["fixtures"]:
            assert f["body_sha256"] == sha256_bytes(canon(f["body"]))


def test_capped_bodies_are_exactly_what_the_harness_sends(world, monkeypatch):
    """A frozen body == the payload `client.probe` posts for the same draw in `generate.run` (deployed params, the
    run's max_tokens override, the explicit per-item seed)."""
    posted = []

    def fake_post(path, payload, timeout=3600, headers=None):
        posted.append(payload)
        return {"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    monkeypatch.setattr(client, "_post", fake_post)
    monkeypatch.delenv("MLX_BENCH_SESSION_PREFIX", raising=False)
    reg = world["root"] / "reg-copy.yaml"
    reg.write_text(T.REGISTRY_YAML)
    loader = T.FakeLoader(world["root"])
    items = {str(it["id"]): it for it in loader("math500")}
    f = fx_of(world, T.V)["math500-2"]
    params = model_params.params_for(T.V, profile="deployed", registry_path=str(reg))
    params.update({"max_tokens": 4096})                               # the run's override (generate.run: params.update)
    params["seed"] = rowschema.sample_seed(f["item_id"], 0, base=0)
    msgs = generate._wrap_for_generation("math500", benchmarks.build_messages("math500", items[f["item_id"]]), None,
                                         f["item_id"])
    client.probe(T.V, msgs, params)
    assert posted[0] == f["body"]
    assert f["body"]["reasoning_effort"] == "medium"  # allow-shorthand (deployed generation_defaults carried whole)


def test_caps_thinking_and_seeds(world):
    v = fx_of(world, T.V)
    for fid in ("math500-1", "cjudge-3", "tool", "visionqa", "sensitivity"):
        assert v[fid]["body"]["max_tokens"] == 4096
        assert v[fid]["body"]["thinking_budget"] == 81920               # deployed budget sent; the server clamps
        assert v[fid]["resolved_thinking_budget"] == int(4096 * 0.8)
        assert v[fid]["body"]["enable_thinking"] is True
    for fid in ("full-math500", "full-humanevalplus"):
        assert v[fid]["body"]["max_tokens"] == 102400 and v[fid]["resolved_thinking_budget"] == 81920
    assert v["full-math500"]["item_id"] == v["math500-1"]["item_id"]
    assert v["full-humanevalplus"]["item_id"] == v["humanevalplus-1"]["item_id"]
    assert v["long"]["body"]["max_tokens"] == 512
    assert v["math500-1"]["seed"] == rowschema.sample_seed(v["math500-1"]["item_id"], 0, base=R.SEED_BASE)
    assert v["tool"]["body"]["tools"][0]["function"]["name"] == "get_weather"
    assert v["tool"]["body"]["messages"] == [{"role": "user", "content": R.TOOL_USER}]
    img = v["visionqa"]["body"]["messages"][0]["content"][1]["image_url"]["url"]
    assert img.startswith("data:image/png;base64,")
    t = fx_of(world, T.TASK)
    assert t["math500-1"]["body"]["max_tokens"] == 4096 and "thinking_budget" not in t["math500-1"]["body"]
    assert t["full-math500"]["body"]["max_tokens"] == 512                # the task model's deployed max_tokens
    assert t["math500-1"]["body"]["seed"] == v["math500-1"]["body"]["seed"]


def test_long_fixture_sized_to_the_cap(world):
    v, t = fx_of(world, T.V)["long"], fx_of(world, T.TASK)["long"]
    assert v["ctx"] == 72 * 1024 and t["ctx"] == 30000 - 8192
    for f in (v, t):
        assert f["ctx"] - 64 <= f["prompt_tokens_frozen"] <= f["ctx"] + 64
        assert f["seed"] == rowschema.sample_seed("long", 0, base=R.SEED_BASE)
        assert f["body"]["messages"][0]["content"].startswith(W.PREFIX)


def test_sensitivity_is_math500_1_with_seed_plus_one(world):
    v = fx_of(world, T.V)
    s, m1 = v["sensitivity"]["body"], v["math500-1"]["body"]
    assert s["seed"] == m1["seed"] + 1 and {**s, "seed": 0} == {**m1, "seed": 0}
    assert v["sensitivity"]["of"] == "math500-1" and not v["sensitivity"]["repeat"]


def test_repeats_are_the_first_five_and_long(world):
    for m in world["fixtures_doc"]["models"]:
        assert [f["id"] for f in m["fixtures"] if f["repeat"]] == [
            "math500-1", "math500-2", "math500-3", "humanevalplus-1", "humanevalplus-2", "long"]


def test_fixture_timeouts_from_the_floor_rate(world):
    v = fx_of(world, T.V)
    assert v["math500-1"]["timeout_s"] == round(1.5 * (4096 / 4.0 + 1200), 1)
    assert v["full-math500"]["timeout_s"] == round(1.5 * (102400 / 4.0 + 1200), 1)


@pytest.mark.parametrize("mut, match", [
    (lambda d: d["models"][1]["fixtures"][0]["body"].update(temperature=0.9), "hash"),
    (lambda d: d["models"][0]["fixtures"].pop(), "layout"),
    (lambda d: d["models"][0]["fixtures"][0].update(repeat=False), "repeat"),
    (lambda d: d.update(sensitivity_model="Other-Model"), "sensitivity model"),
])
def test_fixtures_problems_catch_tampering(world, mut, match):
    doc = T.deep(world["fixtures_doc"])
    mut(doc)
    assert any(match in p for p in R.fixtures_problems(doc)), R.fixtures_problems(doc)


def test_fixtures_problems_catch_a_sensitivity_body_that_is_not_seed_plus_one(world):
    doc = T.deep(world["fixtures_doc"])
    f = {x["id"]: x for x in doc["models"][1]["fixtures"]}["sensitivity"]
    f["body"]["seed"] += 1
    f["seed"] = f["body"]["seed"]
    f["body_sha256"] = sha256_bytes(canon(f["body"]))
    assert any("seed + 1" in p for p in R.fixtures_problems(doc))


def test_freeze_refusals(world, tmp_path, monkeypatch):
    kw = {"tokenizer_for": T.FakeTokenizer, "loader": T.FakeLoader(tmp_path)}
    assert R.cmd_freeze(T.freeze_args(world, world["fixtures"]), **kw) == R.EXIT_REFUSED      # never overwritten
    assert R.cmd_freeze(T.freeze_args(world, tmp_path / "a.json", sensitivity_model="Other-Model"), **kw) == R.EXIT_REFUSED
    assert R.cmd_freeze(T.freeze_args(world, tmp_path / "b.json", models="Nope"), **kw) == R.EXIT_REFUSED
    monkeypatch.setenv("VISIONQA_TEXT_ONLY", "1")
    assert R.cmd_freeze(T.freeze_args(world, tmp_path / "c.json"), **kw) == R.EXIT_REFUSED
    assert not any((tmp_path / n).exists() for n in ("a.json", "b.json", "c.json"))


def test_freeze_subset_of_models(world, tmp_path):
    out = tmp_path / "sub.json"
    assert R.cmd_freeze(T.freeze_args(world, out, models=f"{T.V}"), tokenizer_for=T.FakeTokenizer,
                        loader=T.FakeLoader(tmp_path)) == R.EXIT_OK
    doc = json.loads(out.read_text())
    assert [m["model"] for m in doc["models"]] == [T.V]
    assert {f["body_sha256"] for f in doc["models"][0]["fixtures"]} == {f["body_sha256"] for f in fx_of(world, T.V).values()}


def test_select_limit_takes_one_fixture_of_every_kind(world):
    sel = R.select(models_of(world)[T.V]["fixtures"], 1)
    assert [f["id"] for f in sel] == ["math500-1", "humanevalplus-1", "mbppplus-1", "cjudge-1", "tool", "visionqa",
                                      "full-math500", "long", "sensitivity", "quoted"]      # v0.4.1: + quoted
    assert [f["id"] for f in R.repeats(sel)] == ["math500-1", "humanevalplus-1", "long"]
    assert R.select(models_of(world)[T.V]["fixtures"], None) == models_of(world)[T.V]["fixtures"]


def test_registry_models_refuse_a_model_without_a_cap():
    doc = {"models": [{"name": "Example-Test-Model", "hf_path": "x/a"}]}
    with pytest.raises(R.Refused, match="cap"):
        R.registry_models(doc)


# ------------------------------------------------------------------------------------------------ additive helpers
def test_item_request_matches_run_and_accepts_a_seed_override():
    item = {"id": "test/1", "prompt": "Add 1 and 2."}
    msgs, sent, body = generate.item_request("Example-Test-Model", "math500", item, 2, params={"temperature": 0.5,
                                                                                         "depth_tokens": None},
                                             seed_base=7)
    assert sent == {"temperature": 0.5, "seed": rowschema.sample_seed("test/1", 2, base=7)}
    assert body == {"model": "Example-Test-Model", "messages": msgs, "stream": False, **sent}
    assert msgs == benchmarks.build_messages("math500", item)
    _, sent2, body2 = generate.item_request("Example-Test-Model", "math500", item, params={}, seed=99, tools=[{"t": 1}])
    assert sent2["seed"] == 99 and body2["tools"] == [{"t": 1}]


def test_load_visionqa_by_ids_resolves_only_the_named_rows(monkeypatch, tmp_path):
    rows = [{"id": f"v{i}", "question": f"q{i}", "answer": "a", "choices": None, "source": "s", "source_kind": "chartqa",
             "source_id": i, "meta": {"image_format": "PNG"}} for i in range(3)]
    monkeypatch.setattr(benchmarks, "_read_visionqa_rows", lambda: json.loads(json.dumps(rows)))
    resolved = []

    def fake_resolve(rs):
        resolved.extend(r["id"] for r in rs)
        for r in rs:
            r["meta"]["image_path"] = str(tmp_path / f"{r['id']}.png")
    monkeypatch.setattr(benchmarks, "_resolve_visionqa_images", fake_resolve)
    items = benchmarks.load_visionqa_by_ids(["v2", "v0"])
    assert [i["id"] for i in items] == ["v2", "v0"] and resolved == ["v2", "v0"]
    assert items[0]["prompt"] == "q2" and items[0]["meta"]["image_path"].endswith("v2.png")
    with pytest.raises(KeyError):
        benchmarks.load_visionqa_by_ids(["nope"])
