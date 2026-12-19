"""Arm construction and proof (spec §Arms). Interfaces: support.py A1, A2."""
import json

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture()
def world(tmp_path):
    w = S.build_world(tmp_path)
    w["arms_dir"] = tmp_path / "workdir" / "arms"
    return w


def _prove(w, out):
    return S.prove_arms(w, w["arms_dir"], out)


def test_make_arms_each_one_commit_on_base_with_only_the_gitlinks(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    for arm in S.ARMS:
        wt = world["arms_dir"] / arm
        assert S.sh(["git", "rev-list", "--parents", "-n1", "HEAD"], wt).split()[1:] == [world["base"]]
        diff = S.sh(["git", "diff", "--raw", "--ignore-submodules=none", world["base"], "HEAD"], wt).splitlines()
        # today = the gitlinks as the base pins them (an empty commit); r1 = exactly the two gitlinks
        assert sorted(l.split("\t")[1] for l in diff) == ([] if arm == "today" else ["src/mlx-serve", "src/mlx-vlm"])
    # registry byte-identical across arms and to the base
    base_reg = S.sh(["git", "show", f"{world['base']}:main_models.yaml"], world["repo"])
    for arm in S.ARMS:
        assert (world["arms_dir"] / arm / "main_models.yaml").read_text().strip() == base_reg.strip()


def test_today_arm_keeps_the_pinned_gitlinks_r1_moves_both(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    def link(wt, sub):
        return S.sh(["git", "rev-parse", f"HEAD:{sub}"], wt)
    for sub, _ in S.SUBMODULES:
        assert link(world["arms_dir"] / "r1", sub) == world["shas"][sub]
        assert link(world["arms_dir"] / "today", sub) == world["old"][sub]   # as the base pins them


def test_prove_arms_passes_on_clean_arms_and_records_facts(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    out = world["root"] / "proof.json"
    assert _prove(world, out) == 0
    text = out.read_text()
    for arm in S.ARMS:
        assert S.sh(["git", "rev-parse", "HEAD"], world["arms_dir"] / arm) in text
    assert world["base"] in text


def test_prove_arms_refuses_an_extra_changed_file(world, capsys):
    assert S.make_arms(world, world["arms_dir"]) == 0
    wt = world["arms_dir"] / "r1"
    (wt / "main_models.yaml").write_text((wt / "main_models.yaml").read_text() + "# tweak\n")
    S.commit_all(wt, "amend")                      # now two commits on the base: also a parent problem
    out = world["root"] / "proof.json"
    assert _prove(world, out) == 2
    assert not out.exists()


def test_prove_arms_refuses_one_commit_with_an_extra_file(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    wt = world["arms_dir"] / "r1"
    (wt / "stray.txt").write_text("x\n")
    S.sh(["git", "add", "stray.txt"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)       # still ONE parent, three paths differ
    assert _prove(world, world["root"] / "proof.json") == 2


def test_prove_arms_refuses_a_registry_difference_between_arms(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    wt = world["arms_dir"] / "today"
    (wt / "main_models.yaml").write_text((wt / "main_models.yaml").read_text() + "# differs\n")
    S.sh(["git", "add", "main_models.yaml"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)
    assert _prove(world, world["root"] / "proof.json") == 2


def test_prove_arms_refuses_two_parents(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    wt = world["arms_dir"] / "r1"
    S.sh(["git", "commit", "-q", "--allow-empty", "-m", "second"], wt)      # head now has the arm commit as parent
    assert _prove(world, world["root"] / "proof.json") == 2


def test_prove_arms_refuses_a_gitlink_not_at_the_candidate(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    wt = world["arms_dir"] / "r1"
    S.sh(["git", "update-index", "--cacheinfo", f"160000,{world['old']['src/mlx-vlm']},src/mlx-vlm"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)
    assert _prove(world, world["root"] / "proof.json") == 2


def test_prove_arms_never_overwrites_a_proof(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    out = world["root"] / "proof.json"
    assert _prove(world, out) == 0
    before = out.read_bytes()
    assert _prove(world, out) == 2
    assert out.read_bytes() == before


def test_make_arms_refuses_an_existing_arm(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    assert S.make_arms(world, world["arms_dir"]) == 2


def _move(wt, sub, sha):
    S.sh(["git", "update-index", "--cacheinfo", f"160000,{sha},{sub}"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)


def test_prove_arms_refuses_a_today_arm_whose_gitlink_moved(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    _move(world["arms_dir"] / "today", "src/mlx-serve", world["shas"]["src/mlx-serve"])
    assert _prove(world, world["root"] / "proof.json") == 2


def test_prove_arms_refuses_an_r1_arm_with_only_one_gitlink_moved(world):
    assert S.make_arms(world, world["arms_dir"]) == 0
    _move(world["arms_dir"] / "r1", "src/mlx-serve", world["old"]["src/mlx-serve"])
    assert _prove(world, world["root"] / "proof.json") == 2


def test_make_arms_refuses_when_the_base_does_not_pin_the_named_today_forks(world):
    bad = dict(world, forks={k: (v[1], v[1]) for k, v in world["forks"].items()})      # "today" named = the candidate
    assert S.make_arms(bad, world["arms_dir"]) == 2
