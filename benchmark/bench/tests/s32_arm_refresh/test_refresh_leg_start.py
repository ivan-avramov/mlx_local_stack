"""S32-P20 acceptance 11, "an untracked or ignored file outside the allowlist in a refreshed worktree" at every LEG START (constraint 14,
clean worktrees: "at freeze and at every leg start"): the Wave 1 leg-start check (`p426_wave1.label_problems_kv`), the Wave 2 / tg2 one
(`BoxOps.worktree_state(...)["clean"]`, which `live_problems` / `verify_world` read before every launch) and the leg process's own
start state (`p426_leg._repo_state_for`). The worktrees are the refreshed family of `support.RefreshWorld` (real git); the part-2 record is
the accepted freeze's. The leg-start functions are the baseline's: the controls (an allowlisted file; a clean tree) are [INV]-class on the
function alone, the refusals [NEW] (the baseline's checks skip untracked files, ignore ignored ones)."""
from __future__ import annotations

import pytest

from bench import p426_freeze as fz
from bench import p426_plan as PL
from bench import p426_wave1 as W1
from bench.tests.s32_arm_refresh import support as S

BAD = [("untracked", "sitecustomize.py"), ("untracked", "benchmark/bench/import_hook.py"), ("ignored", "planted_ignored.py")]
IDS = ["untracked-root", "untracked-package", "ignored"]


@pytest.fixture
def make(tmp_path, monkeypatch):
    return lambda **mutate: S.RefreshWorld(tmp_path, monkeypatch, mutate=mutate or None)


@pytest.mark.parametrize("how,rel", BAD, ids=IDS)
def test_wave2_leg_start_state_is_not_clean_with_a_stray_file(make, how, rel):
    """the Wave 2 / tg2 leg-start state (`BoxOps.worktree_state`): `clean` is False when the worktree holds an untracked or ignored
    file outside the allowlist — what `live_problems` reports as "the <arm> worktree is not clean" before every launch. Baseline: the
    two `untracked` cases PASS ([INV]: `git status --porcelain` already sees them), the `ignored` case FAILS ([NEW])."""
    w = make(**{how: {"x": rel}})
    ops = fz.BoxOps(str(w.wd))                       # ALIGNED: the candidate's seam is `BoxOps.tree_clean_problems(path, identity)`
    assert ops.tree_clean_problems(w.roots["n16"], PL.ST4P2) == [], "control: an untouched refreshed worktree is clean"
    problems = ops.tree_clean_problems(w.roots["x"], PL.ST4P2)
    assert problems and any(rel.split("/")[-1] in p for p in problems), problems
    assert ops.worktree_state(w.roots["x"])["clean"] is (how == "ignored"), "(the unchanged `clean` flag: sees untracked, not ignored)"


def test_wave2_leg_start_state_allows_the_allowlist(make):
    """[NEW] `.venv/`, `.venv-bench/`, `__pycache__/`, `.pytest_cache/` do not make a worktree unclean (the allowlist). Baseline: FAILS —
    an untracked `__pycache__/` / `.pytest_cache/` makes `git status --porcelain` unclean there (only the git-ignored `.venv*` is
    tolerated), so the allowlist is new behaviour."""
    w = make()
    for rel in ("__pycache__/m.pyc", ".pytest_cache/v/x", "benchmark/bench/__pycache__/y.pyc"):
        S.RefreshWorld._plant(w.roots["v"] / rel)
    assert ".venv/" in S.porcelain(w.roots["v"])
    assert fz.BoxOps(str(w.wd)).tree_clean_problems(w.roots["v"], PL.ST4P2) == []


@pytest.mark.parametrize("how,rel", BAD, ids=IDS)
def test_wave1_leg_start_refuses_a_stray_file(make, how, rel):
    """[NEW-seam] the Wave 1 leg start (`label_problems_kv(..., stage=4, part=2)` against the accepted part-2 record) names the
    stray file in a refreshed worktree. The record comes from the accepted freeze, which would itself refuse the stray file; so the
    file is planted AFTER the freeze (the leg-start window), exactly the case "at every leg start" covers."""
    w = make()
    w.accepted()
    roots = {a: w.roots[a] for a in S.PIN_ARMS}
    assert W1.label_problems_kv("s4", w.wd, roots, stage=4, part=2) == [], "control: the clean refreshed family passes"
    if how == "ignored":
        from bench.tests.s32_part2 import support as T
        exclude = w.repo / ".git" / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a") as fh:
            fh.write(f"/{rel}\n")
    S.RefreshWorld._plant(w.roots["v"] / rel)
    problems = W1.label_problems_kv("s4", w.wd, roots, stage=4, part=2)
    assert any(rel.split("/")[-1] in p for p in problems), problems


@pytest.mark.parametrize("how,rel", BAD, ids=IDS)
def test_the_leg_process_start_state_is_not_clean_with_a_stray_file(make, how, rel):
    """[NEW] `p426_leg._repo_state_for(root)()["stack_clean"]` (the leg process's own K2 pin check, a private function observed for
    its result only): False with a stray untracked / ignored file; True on the untouched tree."""
    w = make(**{how: {"n16": rel}})
    assert PL.tree_clean_problems(w.roots["x"], PL.ST4P2) == []          # ALIGNED: the leg's own start check (`_main_kv`)
    assert PL.tree_clean_problems(w.roots["n16"], PL.ST4P2)


def test_a_tracked_modification_is_still_unclean(make):
    """[INV] the baseline's rule stays: a modified tracked file makes the state unclean (both the Wave 2 and the leg start)."""
    w = make()
    (w.roots["x"] / "benchmark/bench/harness_stub.py").write_text("HARNESS = 3\n")
    assert fz.BoxOps(str(w.wd)).worktree_state(w.roots["x"])["clean"] is False
    assert fz.BoxOps(str(w.wd)).tree_clean_problems(w.roots["x"], PL.ST4P2)
