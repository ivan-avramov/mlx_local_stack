"""r1_identity v0.4.4: a change of one fork alone is a candidate too; an arm that moves nothing is not."""
import json

from bench.tests.r1_identity_frozen import support as S


def _world(tmp_path, *moved):
    w = S.build_world(tmp_path)
    w["arms_dir"] = tmp_path / "workdir" / "arms"
    w["forks"] = {k: v if k in moved else (v[0], v[0]) for k, v in w["forks"].items()}
    return w


def test_an_arm_that_moves_one_fork_is_made_and_proven(tmp_path):
    probe = S.build_world(tmp_path / "keys")
    vlm = next(k for k in probe["forks"] if "vlm" in k)
    w = _world(tmp_path / "w", vlm)
    assert S.make_arms(w, w["arms_dir"]) == 0
    out = w["root"] / "proof.json"
    assert S.prove_arms(w, w["arms_dir"], out) == 0
    assert [e["path"] for e in json.loads(out.read_text())["cross_diff"]] == ["src/mlx-vlm"]


def test_arms_with_the_same_forks_are_refused(tmp_path):
    w = _world(tmp_path)
    assert S.make_arms(w, w["arms_dir"]) == 2
