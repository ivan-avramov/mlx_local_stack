"""C425 scope 7 (no receipt, no pairing; fork gitlink warnings) and 8 (report)."""
import re

import pytest

from bench.tests.s35_archive_level.world import ZERO, archive_line

DEST = "refs/archive/gl/x"


def _tip(world, links, name="gl"):
    files = {"main_models.yaml": "models: [g]\n"}
    files.update({path: ("gitlink", sha) for path, sha in links.items()})
    return world.branch_from_main(name, f"{name}: pin forks", files)


def _gitlink_warnings(res):
    return [w for w in res.warnings if "gitlink" in w]


def test_reachable_gitlinks_are_silent_and_need_no_receipt_or_pairing(world):
    _, vlm_p, _ = world.make_fork("mlx-vlm")
    _, serve_p, _ = world.make_fork("mlx-serve")
    sha = _tip(world, {"src/mlx-vlm": vlm_p, "src/mlx-serve": serve_p})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    assert res.warnings == [], res.err
    assert not list((world.root / "wd").rglob("*.json"))


def test_a_gitlink_reachable_from_a_later_public_commit_or_any_origin_ref_is_silent(world):
    path, p, child = world.make_fork("mlx-vlm", public=False)
    world.git("update-ref", "refs/remotes/origin/dev", child, cwd=path)        # P is an ancestor of origin/dev
    sha = _tip(world, {"src/mlx-vlm": p})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    assert res.warnings == [], res.err


def test_an_unreachable_gitlink_warns_and_never_blocks(world):
    _, p, local_only = world.make_fork("mlx-vlm")
    sha = _tip(world, {"src/mlx-vlm": local_only})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    warns = _gitlink_warnings(res)
    assert len(warns) == 1 and re.search(rf"warning: .*gitlink {local_only[:8]} not on its public refs", warns[0]), res.err
    assert "mlx-vlm" in warns[0]
    assert res.lines.index(f"level: archive {DEST} {sha[:8]}") < res.lines.index(warns[0])


def test_a_gitlink_with_no_fork_checkout_cannot_be_verified(world):
    sha = _tip(world, {"src/mlx-vlm": "a" * 40, "src/mlx-serve": "b" * 40})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    warns = _gitlink_warnings(res)
    assert len(warns) == 2, res.err
    assert any(re.search(rf"gitlink {'a' * 8} could not be verified", w) and "mlx-vlm" in w for w in warns), res.err
    assert any(re.search(rf"gitlink {'b' * 8} could not be verified", w) and "mlx-serve" in w for w in warns), res.err


def test_a_fork_directory_that_is_not_a_repository_cannot_be_verified(world):
    (world.root / "mlx-vlm").mkdir()
    sha = _tip(world, {"src/mlx-vlm": "c" * 40})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    assert any(re.search(rf"gitlink {'c' * 8} could not be verified", w) for w in _gitlink_warnings(res)), res.err


def test_each_gitlink_is_judged_on_its_own(world):
    _, vlm_p, _ = world.make_fork("mlx-vlm")
    _, _, serve_local = world.make_fork("mlx-serve")
    sha = _tip(world, {"src/mlx-vlm": vlm_p, "src/mlx-serve": serve_local})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    warns = _gitlink_warnings(res)
    assert len(warns) == 1 and serve_local[:8] in warns[0] and "mlx-serve" in warns[0], res.err
    assert vlm_p[:8] not in res.err


def test_an_absent_gitlink_is_not_a_pin_and_says_nothing(world):
    sha = world.clean_tip()
    res = world.archive(sha, "refs/archive/ctl/ctl")
    res.admitted("refs/archive/ctl/ctl", sha)
    assert "gitlink" not in res.err


def test_the_fork_check_uses_local_refs_only_no_fetch(world):
    """A fork whose `origin` points nowhere: the check must not need the network or the remote (local refs only)."""
    path, p, _ = world.make_fork("mlx-vlm")
    world.git("remote", "add", "origin", "file:///nonexistent/never.git", cwd=path)
    sha = _tip(world, {"src/mlx-vlm": p})
    res = world.archive(sha, DEST)
    res.admitted(DEST, sha)
    assert res.warnings == [], res.err


def test_gitlink_warnings_do_not_mask_other_refusals(world):
    world.assert_control()
    sha = _tip(world, {"src/mlx-vlm": "d" * 40})
    world.archive(sha, "refs/archive/Bad/x").refused("refs/archive/Bad/x")


# ------------------------------------------------------------------ report (scope 8)
def test_report_line_shape_is_exact(world):
    sha = world.clean_tip("m76-st4-v")
    res = world.archive(sha, "refs/archive/m76/m76-st4-v")
    assert res.levels == [f"level: archive refs/archive/m76/m76-st4-v {sha[:8]}"], res.err
    assert re.fullmatch(r"level: archive refs/archive/m76/m76-st4-v [0-9a-f]{8}", res.levels[0])


def test_a_refused_line_prints_no_archive_level_but_a_clean_sibling_does(world):
    good = world.clean_tip("good")
    bad = world.clean_tip("bad")
    res = world.run_hook([archive_line(good, "refs/archive/ctl/good"), archive_line(bad, "refs/archive/CTL/bad")])
    assert res.rc != 0
    assert res.levels == [f"level: archive refs/archive/ctl/good {good[:8]}"], res.err
