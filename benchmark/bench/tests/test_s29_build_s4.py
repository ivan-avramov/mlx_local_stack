"""S29 (C393): the KV lever's build `s4` — the stack after the 2026-11-20 fork sync (mlx-vlm 2e374e05, mlx-serve 0555b2fe), on which
the new-identity A8 rerun runs. The build's pins are recorded facts: they equal the gitlinks of the commit the phase 2 arms were
built from, and the production tree check passes for them; s3 is unchanged."""
import subprocess
from pathlib import Path

from bench import p426_freeze as fz
from bench import p426_plan as plan

REPO = Path(__file__).resolve().parents[3]
ARM_BASE = "096a41a33f26e09bffe76f7810232834928e48d0"     # the phase 2 N16 arm commit (gated, pushed)


def _gitlink(commit, path):
    out = subprocess.run(["git", "-C", str(REPO), "ls-tree", commit, path], capture_output=True, text=True, check=True).stdout
    return out.split()[2]


def test_s4_is_a_kv_build_and_s3_is_unchanged():
    assert "s4" in plan.KV_BUILDS and "s3" in plan.KV_BUILDS
    assert plan.EXPECTED_BUILDS["s3"]["mlx_vlm"] == "34a212080d28953406ae446ab86505a964677a8d"
    assert plan.EXPECTED_BUILDS["s3"]["mlx_serve"] == "3b02e4cbd669b2f4ecb2cb8dabac4ef906e70afc"
    assert plan.BUILD_LABEL.fullmatch("s4")


def test_s4_pins_are_the_arm_base_gitlinks():
    exp = plan.EXPECTED_BUILDS["s4"]
    assert exp["mlx_vlm"] == _gitlink(ARM_BASE, "src/mlx-vlm")
    assert exp["mlx_serve"] == _gitlink(ARM_BASE, "src/mlx-serve")


def test_build_problems_accepts_s4_inputs_on_its_gitlinks_and_refuses_s3_on_them():
    exp = plan.EXPECTED_BUILDS["s4"]
    gitlinks = {"mlx_vlm": exp["mlx_vlm"], "mlx_serve": exp["mlx_serve"]}
    inputs = dict(build="s4", production_ref=exp["production_ref"], frozen_prompt_date="Wed Nov 25 2026",
                  grader_image_id="sha256:" + "0" * 64, stack_suite_receipt_sha256="a" * 64)
    assert fz.build_problems(inputs, gitlinks) == []
    s3 = dict(inputs, build="s3", production_ref=plan.EXPECTED_BUILDS["s3"]["production_ref"])
    assert any("is not build s3" in p for p in fz.build_problems(s3, gitlinks))


def test_s4_production_ref_tree_matches_its_gitlink():
    exp = plan.EXPECTED_BUILDS["s4"]
    fork = REPO / "src" / "mlx-vlm"
    have = subprocess.run(["git", "-C", str(fork), "cat-file", "-e", exp["mlx_vlm"]], capture_output=True).returncode == 0
    if not have:
        import pytest
        pytest.skip("the fork commit is not in this checkout's src/mlx-vlm")
    assert fz.production_tree_problems(REPO, exp["production_ref"], exp["mlx_vlm"]) == []
