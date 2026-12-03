"""S32-P5 acceptance 4 (constraints 4, 6, 7): the part-2 freeze `p426_freeze st4-wave1 --part 2 --part1-frozen F …` and the part-2 tg1
v8 binding. Real temporary git repositories (hermetic): main M (the shipped entry = X, branch `main`) -> base B (N16) -> siblings X and
V on B, the worktrees `$STACK_WORKDIR/worktrees/m76-st4-<arm>`; the part-1 record is produced by the real part-1 freeze CLI (`arm_state`
replaced by a clean, correctly pinned stand-in: a bare tmp repo has no submodules / venvs / locks).

The part-2 record's field names are not in the spec ("holds the part-1 record's sha256 and the run pair (n16, v)"): the tests look for
the VALUES (the part-1 sha256; the pair) anywhere among the record's values. [INV] passes on the baseline; [NEW] needs `--part`."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import p426_freeze as fz
from bench import p426_plan as PL
from bench.tests.s32_part2 import support as T

ARMS = ("n16", "x", "v")


class World:
    def __init__(self, wd, monkeypatch):
        self.wd = wd
        (wd / "worktrees").mkdir(parents=True)
        self.w = T.Stage4Repo(wd / "worktrees")
        self.roots = self.w.roots
        self.repo = self.w.repo
        monkeypatch.setattr(PL, "arm_state", T.fake_arm_state(PL))
        self.out1 = wd / "m76/p426/st4/frozen.s4.json"
        self.out2 = wd / "m76/p426/st4p2/frozen.s4.json"
        rc, _o, err = self.freeze1()
        assert rc == 0, err                                            # the fixture is a legal part-1 freeze (an [INV] of its own)
        self.doc1 = json.loads(self.out1.read_text())

    def freeze1(self):
        argv = ["st4-wave1", *[x for a in ARMS for x in ("--arm-worktree", f"{a}={self.roots[a]}")], "--main-root", str(self.repo),
                "--out", str(self.out1)]
        return T.cli(fz.main, argv, ops=SimpleNamespace(wd=self.wd))

    def argv2(self, *, part1=None, out=None, arms=ARMS, main=None, part=("--part", "2"), part1_flag=True):
        return ["st4-wave1", *part, *(["--part1-frozen", str(part1 or self.out1)] if part1_flag else []),
                *[x for a in arms for x in ("--arm-worktree", f"{a}={self.roots[a]}")], "--main-root", str(main or self.repo),
                "--out", str(out or self.out2)]

    def freeze2(self, **kw):
        return T.cli(fz.main, self.argv2(**kw), ops=SimpleNamespace(wd=self.wd))

    def planted(self, name, mutate):
        """A sealed (self-hash valid) copy of the part-1 record with `mutate(doc)` applied."""
        doc = json.loads(self.out1.read_text())
        mutate(doc)
        path = self.wd / "planted" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(T.dumps(T.reseal(doc)))
        return path


@pytest.fixture
def rworld(tmp_path, monkeypatch):
    """S32-P20 (constraint 14): the refreshed-family world (`s32_arm_refresh.support.RefreshWorld`): part 1's family frozen, moved
    away, the refreshed family built at the canonical worktrees; locks, the real benchmark tree and venvs included. The success-path
    tests below were re-founded on it (the old `World` fakes `arm_state` and carries no locks / tree, so the part-2 freeze — which now
    re-verifies part 1's record against its own commit objects and proves the refresh — can no longer succeed on it)."""
    from bench.tests.s32_arm_refresh import support as RS
    return RS.RefreshWorld(tmp_path, monkeypatch)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    return World(tmp_path / "wd", monkeypatch)


def test_inv_the_part1_freeze_is_unchanged_and_carries_no_part(world):
    """[INV] the baseline's part-1 freeze (no `--part`): `stage: 4`, no `part`, three arms, a self-hash that verifies."""
    d = world.doc1
    assert d["stage"] == 4 and "part" not in d and d["arms"] == list(ARMS) and d["kind"] == PL.KIND_ST4_WAVE1
    from bench import p426_hooks as ph
    assert ph.sealed_ok(d)


def test_new_the_part2_freeze_writes_the_bound_record(rworld):
    """[NEW] (superseded by S32-P20, same assertions + the refresh fields) the freeze verifies part 1's record against its own commit
    objects and the refreshed worktrees, and writes `$STACK_WORKDIR/m76/p426/st4p2/frozen.s4.json` (exclusive-created) stamped
    `{stage: 4, part: 2}`, holding the part-1 record's sha256 and the pair (n16, v), the REFRESHED arm commits as the run commits (part
    1's under `part1.heads`), the same registry hashes and pins, and the proof (`refresh`); part 1's record is untouched."""
    world = rworld
    before = world.out1.read_bytes()
    doc = world.accepted()
    assert doc["stage"] == 4 and doc["part"] == 2
    values = [v for v in doc.values()]
    assert world.doc1["sha256"] in json.dumps(doc), "the part-1 record's sha256 is held"
    assert any(v in (["n16", "v"], ("n16", "v"), "n16,v") for v in values) or doc.get("arms") in (["n16", "v"], ["n16", "x", "v"]), doc
    for arm in ARMS:
        assert doc[f"stack_head_{arm}"] == world.new[arm] != world.old[arm] == world.doc1[f"stack_head_{arm}"] == doc["part1"]["heads"][arm]
        assert doc[f"registry_{arm}_sha"] == world.doc1[f"registry_{arm}_sha"]
    assert doc["mlx_vlm"] == world.doc1["mlx_vlm"] and doc["mlx_serve"] == world.doc1["mlx_serve"]
    assert "refresh" in doc
    assert world.out1.read_bytes() == before
    from bench import p426_hooks as ph
    assert ph.sealed_ok(doc)


def test_new_the_part2_record_is_exclusive_created(rworld):
    world = rworld
    world.accepted()
    first = world.out2.read_bytes()
    rc, _o, err = world.freeze()
    assert T.real_refusal(rc, err) and world.out2.read_bytes() == first, err


def test_new_the_part2_freeze_refuses_a_part1_record_whose_hash_does_not_verify(world):
    """[NEW] acceptance 4: a part-1 record edited without re-sealing refuses; nothing is written."""
    doc = dict(world.doc1, venvs={})
    bad = world.wd / "planted" / "bad.json"
    bad.parent.mkdir()
    bad.write_text(T.dumps(doc))
    rc, _o, err = world.freeze2(part1=bad)
    assert T.real_refusal(rc, err) and not world.out2.exists(), err
    doc = dict(world.doc1)
    doc["stack_head_v"] = "e" * 40                             # a field changed, the old self-hash kept
    bad.write_text(T.dumps(doc))
    rc, _o, err = world.freeze2(part1=bad)
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


@pytest.mark.parametrize("field,value", [("stack_head_n16", "1" * 40), ("stack_head_x", "2" * 40), ("stack_head_v", "3" * 40),
                                         ("registry_n16_sha", "4" * 64), ("registry_x_sha", "5" * 64), ("registry_v_sha", "6" * 64),
                                         ("mlx_vlm", "7" * 40), ("mlx_serve", "8" * 40), ("uv_lock_sha256", "9" * 64),
                                         ("bench_lock_sha256", "a" * 64)])
def test_new_the_part2_freeze_refuses_any_difference_from_the_part1_record(world, field, value):
    """[NEW] acceptance 4: every arm commit, registry hash and pin of the live worktrees equals the (validly sealed) part-1 record's;
    a sealed record that differs in any of them refuses, nothing written. (For the pins and locks the live check may refuse first;
    the outcome asserted is the refusal.)"""
    if world.doc1[field] == value:
        pytest.skip("fixture value equals the recorded one")
    path = world.planted(f"{field}.json", lambda d: d.__setitem__(field, value))
    rc, _o, err = world.freeze2(part1=path)
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


def test_new_the_part2_freeze_refuses_when_a_part1_freeze_check_fails_on_the_live_worktrees(world, monkeypatch):
    """[NEW] acceptance 4: part 1's freeze checks (`st4_freeze_problems`: clean arms on the pins, X = the shipped entry, V = X + m72_v1,
    N16 = the base) run on the three live worktrees; a dirty N16 refuses and nothing is written."""
    real = PL.arm_state

    def dirty(root):
        out = real(root)
        return dict(out, stack_clean=False) if Path(root).name == "m76-st4-n16" else out
    monkeypatch.setattr(PL, "arm_state", dirty)
    rc, _o, err = world.freeze2()
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


def test_new_the_part2_freeze_refuses_a_shipped_main_that_moved(world):
    """[NEW] X must re-prove the shipped entry on the live checkout: `main` moved to the base (an entry that is not X) refuses."""
    T.git(world.repo, "update-ref", "refs/heads/main", world.w.base)
    rc, _o, err = world.freeze2()
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


def test_new_the_part2_freeze_needs_all_three_worktrees(world):
    """[NEW] X is needed to re-prove V = X + `m72_v1` and X = the shipped entry: n16 + v alone refuse."""
    rc, _o, err = world.freeze2(arms=("n16", "v"))
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


def test_new_the_part2_freeze_needs_the_part1_record(world):
    rc, _o, err = world.freeze2(part1_flag=False)
    assert T.real_refusal(rc, err) and not world.out2.exists(), err


def test_new_part1_flag_without_part2_is_refused_or_ignored_never_binds(world):
    """[NEW] `--part1-frozen` is part 2's flag: with `--part 1` (or none) the part-1 freeze must not accept it."""
    out = world.wd / "m76/p426/st4/second.json"
    rc, _o, err = T.cli(fz.main, world.argv2(part=("--part", "1"), out=out), ops=SimpleNamespace(wd=world.wd))
    assert T.real_refusal(rc, err) and not out.exists(), err


def test_new_the_typed_foreign_input_is_the_part1_wave1_record_only(rworld):
    """[NEW] constraint 7: only part 1's Wave 1 record enters the part-2 freeze (superseded by S32-P20: on the refreshed world). A
    stage-3-shaped record (no `stage`), a record that already carries `part: 2` (the part-2 record itself) and a record of another
    kind refuse in that role; the genuine record then freezes."""
    world = rworld
    original = world.out1.read_bytes()

    def restore():
        world.out1.write_bytes(original)
    world.plant_part1(lambda d: d.pop("stage"))
    rc, _o, err = world.freeze()
    assert T.real_refusal(rc, err) and not world.out2.exists(), err
    restore()
    world.plant_part1(lambda d: d.__setitem__("kind", "m76_wave1_frozen"))
    rc, _o, err = world.freeze()
    assert T.real_refusal(rc, err) and not world.out2.exists(), err
    restore()
    world.accepted()
    again = world.wd / "m76/p426/st4p2/again.json"
    rc, _o, err = world.freeze(part1=world.out2, out=again)
    assert T.real_refusal(rc, err) and not again.exists(), err


@pytest.mark.parametrize("sub", ["m76/p426/st4/frozen.s4.json", "m76/p426/frozen.s4.json", "m76/p426/frozen.s3.json", "elsewhere/frozen.s4.json"],
                         ids=["part1-path", "stage3-scratch", "stage3-record", "outside"])
def test_new_the_part2_freeze_out_is_the_one_part2_path(world, sub):
    """[NEW] `--out` resolving anywhere but the part-2 record path refuses (never overwrites part 1's record or stage 3's)."""
    before = world.out1.read_bytes()
    target = world.wd / sub
    rc, _o, err = world.freeze2(out=target)
    assert T.real_refusal(rc, err) and (target == world.out1 or not target.exists()), err
    assert world.out1.read_bytes() == before


def test_inv_the_part1_freeze_still_refuses_the_part1_record_flag_semantics(world):
    """[INV] without `--part` the freeze is part 1's (three worktrees, the shipped main) and exclusive-created."""
    rc, _o, err = world.freeze1()
    assert rc == 2 and "exists" in err and "unrecognized" not in err


# ------------------------------------------------------------------------------------------------ the part-2 tg1 v8 binding
def v8(doc2, **over):
    base = dict(kind=fz.KIND_V8, lever="kv", stage=4, part=2, arms=["n16", "v"], build="s4",
                n16_commit=doc2["stack_head_n16"], v_commit=doc2["stack_head_v"])
    base.update(over)
    return base


def frozen2(world):
    rc, _o, err = world.freeze2()
    assert rc == 0, err
    return world, json.loads(world.out2.read_text())


# amended (delivery 3): the candidate takes the consumer identity as `stage=4, part=2` (the spec leaves the signature open)
def test_new_the_part2_v8_names_the_part2_wave1_records_commits(rworld):
    """[NEW] a pair-shaped (n16, v) tg1 v8 naming the part-2 Wave 1 record's (REFRESHED) n16 / v commits and carrying part 1's tg1
    identity binding (`tg1_part1`, S32-P20 item 9): accepted; any other commit, a wrong pair shape, another build, a part-1-shaped or
    stage-3-shaped v8 (no `part` / no `stage`), or no `tg1_part1`: refused (acceptance 4; superseded by S32-P20)."""
    from bench.tests.s32_arm_refresh.test_fix1 import v8_base
    world = rworld
    doc2 = world.accepted()
    wd = world.wd
    ok = v8_base(world, doc2)
    assert fz.st4_v8_wave1_problems(ok, wd, stage=4, part=2) == []
    for over in (dict(n16_commit="3" * 40), dict(v_commit="3" * 40), dict(v_commit=doc2["stack_head_x"]), dict(arms=["x", "v"]),
                 dict(arms=["n16", "x"]), dict(arms=["v", "n16"]), dict(build="s3")):
        assert fz.st4_v8_wave1_problems(dict(ok, **over), wd, stage=4, part=2), over
    assert fz.st4_v8_wave1_problems({k: v for k, v in ok.items() if k != "tg1_part1"}, wd, stage=4, part=2)
    p1_shaped = {k: v for k, v in ok.items() if k != "part"}
    assert fz.st4_v8_wave1_problems(p1_shaped, wd, stage=4, part=2)
    s3_shaped = {k: v for k, v in p1_shaped.items() if k != "stage"}
    assert fz.st4_v8_wave1_problems(s3_shaped, wd, stage=4, part=2)


def test_new_the_part2_v8_refuses_a_wave1_record_of_another_identity(rworld):
    """[NEW] the Wave 1 record the part-2 v8 binds is the part-2 one: with only part 1's record at the part-2 path (no `part`) it
    refuses, and a missing record refuses (superseded by S32-P20: on the refreshed world)."""
    from bench.tests.s32_arm_refresh.test_fix1 import v8_base
    world = rworld
    doc2 = world.accepted()
    ok = v8_base(world, doc2)
    world.out2.write_text(world.out1.read_text())                    # part 1's bytes at the part-2 path
    assert fz.st4_v8_wave1_problems(ok, world.wd, stage=4, part=2)
    world.out2.unlink()
    assert fz.st4_v8_wave1_problems(ok, world.wd, stage=4, part=2)


def test_inv_the_part1_v8_binding_is_unchanged(world):
    """[INV] part 1's (x, v) v8 still binds part 1's record: the same commits pass; part 2's n16 / v naming does not."""
    base = dict(kind=fz.KIND_V8, lever="kv", stage=4, arms=["x", "v"], build="s4", x_commit=world.doc1["stack_head_x"],
                v_commit=world.doc1["stack_head_v"])
    assert fz.st4_v8_wave1_problems(base, world.wd) == []
    assert fz.st4_v8_wave1_problems(dict(base, x_commit="3" * 40), world.wd)


def test_new_a_part2_stamped_v8_is_not_a_part1_v8(world):
    """[NEW] part 1's binding refuses a v8 carrying `part` (a part-1 consumer refuses any record carrying `part`)."""
    base = dict(kind=fz.KIND_V8, lever="kv", stage=4, arms=["x", "v"], build="s4", x_commit=world.doc1["stack_head_x"],
                v_commit=world.doc1["stack_head_v"])
    assert fz.st4_v8_wave1_problems(dict(base, part=2), world.wd)
