"""`run`: smoke, determinism control, aborts, refusal when :8000 is taken (round 2: candidate's interfaces)."""
import json

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.full_world(tmp_path_factory.mktemp("run"))


def test_full_run_sends_every_fixture_and_repeats_the_control_set_in_a_second_process(world, tmp_path):
    out = tmp_path / "rec.json"
    rc, live = S.run_arm(world, "today", out)
    assert rc == 0 and out.exists()
    for m in S.ROUTER_MODELS:
        fx = S.fixtures_of(world["doc"], m)
        p1 = [f for (mm, f, p) in live.sent if mm == m and p == 1]
        p2 = [f for (mm, f, p) in live.sent if mm == m and p == 2]
        assert p1 == [f["id"] for f in fx]
        assert p2 == [f["id"] for f in fx[:5]] + ["long"]
    assert live.loads.count(S.TEXT_A) == 2 and len(set(live.loads)) == 3


def test_task_model_runs_in_its_own_invocation_and_the_router_run_refuses_to_mix_it(world, tmp_path):
    rc, live = S.run_arm(world, "today", tmp_path / "t.json", task=True)
    assert rc == 0 and live.launches == 2
    rc2, _ = S.run_arm(world, "today", tmp_path / "mix.json", models=f"{S.TEXT_A},{S.TASK}")
    assert rc2 == 2


def test_smoke_takes_one_fixture_of_each_kind_for_one_model(world, tmp_path):
    out = tmp_path / "rec.json"
    rc, live = S.run_arm(world, "today", out, models=S.VISION_B, limit=1)
    assert rc == 0
    ids = [f for (m, f, p) in live.sent if p == 1]
    assert set(ids) >= {"math500-1", "humanevalplus-1", "mbppplus-1", "cjudge-1", "tool", "visionqa", "full-math500", "long",
                        "sensitivity"}
    assert ids.count("math500-1") == 1 and "math500-2" not in ids and "cjudge-2" not in ids
    assert any(i.startswith("full") for i in ids)


def test_smoke_refuses_more_than_one_model(world, tmp_path):
    rc, live = S.run_arm(world, "today", tmp_path / "s.json", limit=1)
    assert rc == 2 and (live is None or live.launched == 0)


def test_run_refuses_before_any_launch_when_port_8000_is_taken(world, tmp_path):
    out = tmp_path / "rec.json"
    rc, live = S.run_arm(world, "today", out, knobs=S.Knobs(busy=[8000]))
    assert rc == 2
    assert live.launched == 0 and not live.sent and not out.exists()


@pytest.mark.parametrize("knob,val", [("transport_at", 4), ("malformed_at", 4), ("pid_change_at", 4)])
def test_abort_nonzero_without_a_verdict_record_to_aborted(world, tmp_path, knob, val):
    out = tmp_path / "rec.json"
    rc, live = S.run_arm(world, "today", out, knobs=S.Knobs(**{knob: val}))
    assert rc == 1 and not out.exists()
    ab = out.with_name(out.name + ".aborted.json")
    assert ab.exists() and json.loads(ab.read_text())["status"] == "aborted"


@pytest.mark.parametrize("knob,val", [("transport_at", 3), ("malformed_at", 3), ("pid_change_at", 3)])
def test_task_server_aborts_the_same_way(world, tmp_path, knob, val):
    out = tmp_path / "rec.json"
    rc, _ = S.run_arm(world, "today", out, knobs=S.Knobs(**{knob: val}), task=True)
    assert rc == 1 and not out.exists() and out.with_name(out.name + ".aborted.json").exists()


def test_cached_tokens_do_not_abort_but_are_recorded(world, tmp_path):
    out = tmp_path / "rec.json"
    rc, _ = S.run_arm(world, "today", out, knobs=S.Knobs(cached_at=2))
    assert rc == 0 and "cached_tokens 64" in out.read_text()


def test_run_refuses_a_worktree_not_at_the_proven_head(world, tmp_path):
    wt = world["arms_dir"] / "today"
    S.sh(["git", "commit", "-q", "--allow-empty", "-m", "moved"], wt)
    try:
        rc, live = S.run_arm(world, "today", tmp_path / "rec.json")
        assert rc == 2 and live is None
    finally:
        S.sh(["git", "reset", "-q", "--hard", "HEAD~1"], wt)


def test_run_never_overwrites_a_record(world, tmp_path):
    out = tmp_path / "rec.json"
    assert S.run_arm(world, "today", out)[0] == 0
    before = out.read_bytes()
    assert S.run_arm(world, "today", out)[0] == 2 and out.read_bytes() == before
