"""M86 W4 served instrument: arms (make / prove), freeze, compare. Mocked; real temporary git repositories only."""
from __future__ import annotations

import argparse
import json

import pytest

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.make_world(tmp_path_factory.mktemp("w4world"))


# ----------------------------------------------------------------------------------------------------- registry text
def test_arm_registry_text_changes_exactly_one_field():
    base = S.REGISTRY_YAML
    assert W.arm_registry_text(base, "v") == base
    x, vt = W.arm_registry_text(base, "x"), W.arm_registry_text(base, "vt")
    assert "    tq4_attention: m72_exact\n" in x and "m72_v1" not in x
    assert f"    tq4_attention: m72_v1\n    {W.GATE_KEY}: 65536\n" in vt
    assert "# comment kept" in x and "# a comment line inside the entry" in vt
    for arm, text in (("x", x), ("v", base), ("vt", vt)):
        assert W.registry_change_problems(base, text, arm) == []


def test_registry_change_problems_flag_extra_changes():
    base = S.REGISTRY_YAML
    x = W.arm_registry_text(base, "x").replace("kv_bits: 4", "kv_bits: 8")
    assert any("beyond the arm field" in p for p in W.registry_change_problems(base, x, "x"))
    vt = W.arm_registry_text(base, "vt").replace(f"{W.GATE_KEY}: 65536", f"{W.GATE_KEY}: '65536'")
    assert any("integer 65536" in p for p in W.registry_change_problems(base, vt, "vt"))
    other = W.arm_registry_text(base, "vt").replace("temperature: 0.7", "temperature: 0.8")
    assert any("another model entry" in p for p in W.registry_change_problems(base, other, "vt"))
    top = W.arm_registry_text(base, "x").replace("mlx_port: 8091", "mlx_port: 8092")
    assert any("outside models" in p for p in W.registry_change_problems(base, top, "x"))


# ----------------------------------------------------------------------------------------------------- make / prove
def test_make_arms_and_prove(world):
    proof = json.loads(world["proof"].read_text())
    assert proof["status"] == "ok" and proof["base"] == world["base"] and proof["gitlinks"] == world["shas"]
    for arm in W.ARMS:
        p = proof["arms"][arm]
        assert p["parents"] == [world["base"]]
        paths_ = sorted(e["path"] for e in p["tree_diff"])
        assert paths_ == sorted(["src/mlx-vlm", "src/mlx-serve"] + (["main_models.yaml"] if arm != "v" else []))
    assert len({proof["arms"][a]["head"] for a in W.ARMS}) == 3


def test_make_arms_refuses_outside_stack_workdir(world, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    a = argparse.Namespace(repo=str(world["repo"]), base="HEAD", vlm_sha="x", serve_sha="y", out_dir=str(tmp_path / "elsewhere"),
                           no_sync=True)
    assert W.cmd_make_arms(a) == W.EXIT_REFUSED
    assert "not under $STACK_WORKDIR" in capsys.readouterr().err


def test_make_arms_cli_builds_three_arms(tmp_path, monkeypatch):
    w = S.build_world(tmp_path / "w")
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    shas = {n: w["forks"][n][1] for n in ("mlx-vlm", "mlx-serve")}
    out = tmp_path / "wd" / "arms"
    a = argparse.Namespace(repo=str(w["repo"]), base="HEAD", vlm_sha=shas["mlx-vlm"], serve_sha=shas["mlx-serve"],
                           out_dir=str(out), no_sync=True)
    assert W.cmd_make_arms(a) == W.EXIT_PASS
    pa = argparse.Namespace(repo=str(w["repo"]), base="HEAD", vlm_sha=shas["mlx-vlm"], serve_sha=shas["mlx-serve"],
                            arms_dir=str(out), out=str(tmp_path / "proof.json"))
    assert W.cmd_prove_arms(pa) == W.EXIT_PASS
    assert W.cmd_prove_arms(pa) == W.EXIT_REFUSED           # never overwritten
    assert W.cmd_make_arms(a) == W.EXIT_REFUSED             # arms are made once


def _fresh_arms(tmp_path):
    w = S.build_world(tmp_path / "w")
    shas = {sub: w["forks"][name][1] for sub, name in W.SUBMODULES}
    for arm in W.ARMS:
        W.make_arm(w["repo"], w["base"], tmp_path / "arms" / arm, arm, shas, sync=False)
    return w, shas


def test_prove_refuses_second_commit(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    wt = tmp_path / "arms" / "vt"
    (wt / "benchmark" / "tool.py").write_text("print('changed')\n")
    S.commit_all(wt, "extra")
    with pytest.raises(W.Refused, match="parents"):
        W.prove(tmp_path / "arms", w["base"], shas)


def test_prove_refuses_extra_file_in_the_arm_commit(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    wt = tmp_path / "arms" / "v"
    (wt / "benchmark" / "tool.py").write_text("print('changed')\n")
    S.sh(["git", "add", "-A"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)
    with pytest.raises(W.Refused, match="tree diff"):
        W.prove(tmp_path / "arms", w["base"], shas)


def test_prove_refuses_wrong_gitlink(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    bad = dict(shas, **{"src/mlx-vlm": w["forks"]["mlx-vlm"][0]})
    with pytest.raises(W.Refused, match="gitlinks"):
        W.prove(tmp_path / "arms", w["base"], bad)


def test_prove_refuses_extra_registry_field(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    wt = tmp_path / "arms" / "x"
    (wt / "main_models.yaml").write_text((wt / "main_models.yaml").read_text().replace("kv_bits: 4", "kv_bits: 8"))
    S.sh(["git", "add", "-A"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)
    with pytest.raises(W.Refused, match="beyond the arm field"):
        W.prove(tmp_path / "arms", w["base"], shas)


def test_prove_refuses_dirty_worktree(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    wt = tmp_path / "arms" / "v"
    (wt / "main_models.yaml").write_text(S.REGISTRY_YAML + "# dirty\n")
    with pytest.raises(W.Refused, match="tracked changes"):
        W.prove(tmp_path / "arms", w["base"], shas)


def test_prove_refuses_fork_checkout_off_its_gitlink(tmp_path):
    w, shas = _fresh_arms(tmp_path)
    S.sh(["git", "checkout", "-q", "--detach", w["forks"]["mlx-serve"][0]], tmp_path / "arms" / "x" / "src" / "mlx-serve")
    with pytest.raises(W.Refused, match="checked out"):
        W.prove(tmp_path / "arms", w["base"], shas)


# ------------------------------------------------------------------------------------------------------------ freeze
def test_freeze_layout_and_placement(world):
    doc = world["fixtures_doc"]
    assert W.fixtures_problems(doc) == []
    assert [f["id"] for f in doc["fixtures"]] == list(W.FIXTURE_IDS)
    by = {f["id"]: f for f in doc["fixtures"]}
    assert by["c1536"]["turns"][0]["prompt_tokens_frozen"] < W.SHORT_MAX
    assert by["cT-8k"]["turns"][0]["prompt_tokens_frozen"] + W.MAX_TOKENS + W.LOOKAHEAD < W.GATE_T
    assert by["cT+4k"]["turns"][0]["prompt_tokens_frozen"] >= W.GATE_T
    t1, t2 = by["a4"]["turns"]
    assert t2["body"]["messages"][: len(t1["body"]["messages"])] == t1["body"]["messages"]
    assert t2["body"]["messages"][-2]["role"] == "assistant"
    for f in doc["fixtures"]:
        for t in f["turns"]:
            b = t["body"]
            assert b["max_tokens"] == 512 and b["seed"] == t["seed"]
            assert t["seed"] == W.rowschema.sample_seed(f["id"], t["turn"] - 1, base=W.SEED_BASE)
            assert {k: b[k] for k in W.SAMPLING_KEYS} == {"temperature": 0.5, "top_p": 0.95, "top_k": 20, "min_p": 0.0,
                                                          "presence_penalty": 0.0}
    assert len({t["seed"] for f in doc["fixtures"] for t in f["turns"]}) == 8
    assert doc["corpus"]["files"] >= 2 and doc["base"] == world["base"]


def test_freeze_is_deterministic(world, tmp_path):
    a = argparse.Namespace(out=str(tmp_path / "again.json"), repo=str(world["repo"]), base="HEAD",
                           vlm_sha=world["shas"]["src/mlx-vlm"], tokenizer_factory=None)
    assert W.cmd_freeze(a, tokenizer=S.FakeTokenizer()) == 0
    again = json.loads((tmp_path / "again.json").read_text())
    assert again["fixtures"] == world["fixtures_doc"]["fixtures"]
    assert again["corpus"] == world["fixtures_doc"]["corpus"]
    assert W.cmd_freeze(a, tokenizer=S.FakeTokenizer()) == W.EXIT_REFUSED      # never overwritten


def test_freeze_tokenizer_factory_seam(world, tmp_path):
    a = argparse.Namespace(out=str(tmp_path / "f.json"), repo=str(world["repo"]), base="HEAD",
                           vlm_sha=world["shas"]["src/mlx-vlm"],
                           tokenizer_factory="bench.tests.m86_w4_served_impl_support:fake_tokenizer")
    assert W.cmd_freeze(a) == 0
    assert json.loads((tmp_path / "f.json").read_text())["fixtures"] == world["fixtures_doc"]["fixtures"]


def test_freeze_refuses_thinking_off(tmp_path):
    w = S.build_world(tmp_path / "w")
    reg = w["repo"] / "main_models.yaml"
    reg.write_text(reg.read_text().replace("enable_thinking: true", "enable_thinking: false"))
    S.commit_all(w["repo"], "thinking off")
    a = argparse.Namespace(out=str(tmp_path / "f.json"), repo=str(w["repo"]), base="HEAD", vlm_sha=w["forks"]["mlx-vlm"][1],
                           tokenizer_factory=None)
    assert W.cmd_freeze(a, tokenizer=S.FakeTokenizer()) == W.EXIT_REFUSED
    assert not (tmp_path / "f.json").exists()


def test_freeze_refuses_short_corpus(tmp_path):
    w = S.build_world(tmp_path / "w")
    a = argparse.Namespace(out=str(tmp_path / "f.json"), repo=str(w["repo"]), base="HEAD", vlm_sha=w["forks"]["mlx-vlm"][0],
                           tokenizer_factory=None)      # the old fork commit: a tiny corpus
    assert W.cmd_freeze(a, tokenizer=S.FakeTokenizer()) == W.EXIT_REFUSED


def test_placement_problems():
    assert W.placement_problems("s", "short", 2048)
    assert not W.placement_problems("s", "short", 2047)
    assert W.placement_problems("b", "below", W.GATE_T - W.MAX_TOKENS - W.LOOKAHEAD)
    assert not W.placement_problems("b", "below", W.GATE_T - W.MAX_TOKENS - W.LOOKAHEAD - 1)
    assert W.placement_problems("a", "above", W.GATE_T - 1)
    assert not W.placement_problems("a", "above", W.GATE_T)


def test_load_fixtures_refuses_a_tampered_body(world, tmp_path):
    doc = S.deep(world["fixtures_doc"])
    doc["fixtures"][1]["turns"][0]["body"]["temperature"] = 0.0
    with pytest.raises(W.Refused, match="does not hash"):
        W.load_fixtures(S.dump(tmp_path / "t.json", doc))
