"""Fixture policy (spec §Models and fixtures). Interfaces: support.py docstring (round 2, candidate's)."""
import random

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture(scope="module")
def frozen(tmp_path_factory):
    root = tmp_path_factory.mktemp("freeze")
    w = S.full_world(root)          # v0.4.1: freeze needs the arms (quoted counts)
    return {"world": w, "doc": S.load(w["fixtures"]), "out": w["fixtures"]}


def kinds(doc, m):
    return [f["id"] for f in S.fixtures_of(doc, m)]


def test_every_registry_model_including_the_task_model_gets_fixtures(frozen):
    assert [m["model"] for m in frozen["doc"]["models"]] == list(S.ALL_MODELS)
    for m in S.ALL_MODELS:
        ids = kinds(frozen["doc"], m)
        for need in ("tool", "long", "full-math500", "full-humanevalplus"):
            assert need in ids, (m, need)


def test_three_items_from_each_certified_bench_per_model_at_4096(frozen):
    for m in S.ALL_MODELS:
        for b in S.KINDS_PLAIN:
            fx = [f for f in S.fixtures_of(frozen["doc"], m) if f["id"].startswith(b + "-")]
            assert len(fx) == 3 and len({f["item_id"] for f in fx}) == 3
            assert all(f["body"]["max_tokens"] == 4096 for f in fx)


def test_vision_fixture_only_for_vision_models(frozen):
    for m in S.ALL_MODELS:
        has = "visionqa" in kinds(frozen["doc"], m)
        assert has == (m == S.VISION_B), m
    f = S.fx(frozen["doc"], S.VISION_B, "visionqa")
    assert f["body"]["max_tokens"] == 4096 and "image" in str(f["body"]["messages"]).lower()


def test_tool_fixture_carries_a_tool_schema_at_4096(frozen):
    for m in S.ALL_MODELS:
        f = S.fx(frozen["doc"], m, "tool")
        assert f["body"].get("tools") and f["body"]["max_tokens"] == 4096


def test_two_full_length_fixtures_are_the_first_items_at_the_deployed_cap(frozen):
    for m in S.ROUTER_MODELS:
        d = S.fx(frozen["doc"], m, "full-math500"), S.fx(frozen["doc"], m, "full-humanevalplus")
        assert d[0]["body"]["max_tokens"] == d[1]["body"]["max_tokens"] == 102400
        assert d[0]["item_id"] == S.fx(frozen["doc"], m, "math500-1")["item_id"]
        assert d[1]["item_id"] == S.fx(frozen["doc"], m, "humanevalplus-1")["item_id"]


def test_long_fixture_within_each_models_cap(frozen):
    for m in frozen["doc"]["models"]:
        f = S.fx(frozen["doc"], m["model"], "long")
        P, cap = f["prompt_tokens_frozen"], m["cap"]
        assert f["body"]["max_tokens"] == 512 and P + 512 < cap
        assert P <= min(72 * 1024, cap - 8192) + 200
        assert P >= 0.9 * min(72 * 1024, cap - 8192) - 100


def test_exactly_one_sensitivity_fixture_math500_1_with_seed_plus_one(frozen):
    all_s = [(m["model"], f) for m in frozen["doc"]["models"] for f in m["fixtures"] if f["kind"] == "sensitivity"]
    assert len(all_s) == 1 and all_s[0][0] == S.SENS
    s = all_s[0][1]["body"]
    m1 = S.fx(frozen["doc"], S.SENS, "math500-1")["body"]
    assert s["seed"] == m1["seed"] + 1 and {**s, "seed": 0} == {**m1, "seed": 0}


def test_bodies_bound_by_sha256_seeds_explicit_thinking_on(frozen):
    for m in frozen["doc"]["models"]:
        for f in m["fixtures"]:
            assert S.sha(S.canon(f["body"])) == f["body_sha256"]
            assert isinstance(f["body"]["seed"], int) and f["body"]["stream"] is False
            if m["kind"] == "router":
                assert f["body"].get("enable_thinking") is True


def test_deployed_sampling_is_carried(frozen):
    for m in S.ROUTER_MODELS:
        for f in S.fixtures_of(frozen["doc"], m):
            b = f["body"]
            assert (b["temperature"], b["top_p"], b["top_k"], b["min_p"], b["presence_penalty"]) == (0.5, 0.95, 20, 0.0, 0.0)


def test_selection_recorded_reproducible_and_outcome_independent(frozen, tmp_path):
    sel = frozen["doc"]["selection"]
    for b in S.KINDS_PLAIN:
        ids = sorted(i["id"] for i in S.loader_factory(b))
        assert sel[b]["ids"] == random.Random(sel[b]["seed"]).sample(ids, 3)          # reproducible from the recorded seed
        assert sel[b]["n"] == len(ids)
    out2 = tmp_path / "again.json"
    assert S.freeze(frozen["world"], out2) == 0
    d2 = S.load(out2)
    assert d2["selection"] == sel
    assert [f["body_sha256"] for m in d2["models"] for f in m["fixtures"]] == \
           [f["body_sha256"] for m in frozen["doc"]["models"] for f in m["fixtures"]]


def test_freeze_never_overwrites(frozen):
    before = frozen["out"].read_bytes()
    assert S.freeze(frozen["world"], frozen["out"]) == 2
    assert frozen["out"].read_bytes() == before


def test_repeat_flags_are_the_first_five_and_long(frozen):
    for m in S.ROUTER_MODELS:
        fx = S.fixtures_of(frozen["doc"], m)
        assert [f["id"] for f in fx if f["repeat"]] == [f["id"] for f in fx[:5]] + ["long"]
