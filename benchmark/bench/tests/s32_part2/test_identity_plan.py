"""S32-P5 acceptance 2 and 5 (+ constraints 1, 2, 3, 6): the three run identities — stage 3 (N16, X), stage 4 part 1 (X, V), stage 4
part 2 (N16, V) — have names, namespaces and scratch that never coincide; part 2's plan is stage 3's plan with V in X's place
(same axes, items, blocks, order, sessions, no M1); the arm-source worktrees are part 1's.

The identity descriptor's own API is not named by the spec, so the "full enumeration" is built here from the public mapping functions
(see `support` for the assumed `part=` keyword). [INV] passes on the baseline; [NEW] / [FIX] need the part-2 surface."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from bench import p426_harvest as H
from bench import p426_plan as PL
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests.s32_part2 import support as T

WD = Path("/wd")
OUT_BASE = Path("/wd/m76/p426")
AXES = tuple(a for a in W1.KV_AXES if a != "m1")
KINDS = {"s3": dict(pair=("n16", "x"), build="s3", kw={}),
         "s3xv": dict(pair=("x", "v"), build="s3", kw={}),           # x and v exist at stage 3 as names (only the sequencers refuse V)
         "p1": dict(pair=("x", "v"), build="s4", kw={"stage": 4}),
         "p2": dict(pair=("n16", "v"), build="s4", kw={"stage": 4, "part": 2})}


def wave1_artifacts(ident, tmp_path):
    """Every Wave 1 name / path an identity's run produces or reads: leg names, tunes, stems, row files, rows dirs, namespaces."""
    k = KINDS[ident]
    pair, build, kw = k["pair"], k["build"], k["kw"]
    out = {"legs": set(), "tunes": set(), "stems": set(), "files": set(), "dirs": set()}
    legs = W1.schedule_kv(AXES, pair, **kw) + W1.schedule_kv(tuple(a for a in AXES if a in PL.KV_TIERED_AXES), pair, tier=2, **kw)
    for leg in legs:
        axis, arm, sel, tier = leg
        out["legs"].add(PL.kv_leg_name(axis, arm, sel, tier, **kw))
        plan = PL.plan_leg(T.REPO, axis, arm, None if sel == "smoke" else sel, smoke=sel == "smoke", results_root=tmp_path / ident,
                           workdir=WD, build=build, lever="kv", tier=tier, **kw)
        out["tunes"].add(plan["tune"])
        out["stems"].update(plan.get("stems") or [plan["stem"]])
        out["dirs"].add(Path(plan["results_dir"]))
        paths = list((plan.get("rows_paths") or {}).values()) or [plan["rows_path"]]
        out["files"].update(Path(p).name for p in paths)
    st = kw.get("stage", 3)
    nkw = {"part": kw["part"]} if "part" in kw else {}
    out["ns"] = dict(wave1=H.wave1_dir(build, lever="kv", **kw), panel=H.panel_dir("kv", **kw),
                     wave2=PL.stage_results(st, "wave2", **nkw), readout=PL.stage_results(st, "readout", **nkw),
                     frozen=PL.kv_frozen_path(WD, build, **kw), scratch=PL.kv_scratch(WD, **kw),
                     rehearsal=Path(WD) / PL.kv_rehearsal_scratch(**kw), review=Path(WD) / PL.kv_review_scratch(**kw))
    return out


def wave2_artifacts(ident):
    k = KINDS[ident]
    table = W2.kv_legs(*k["pair"], **k["kw"])
    names = [leg["name"] for part in ("run", "makeup", "rehearsal") for leg in table[part]]
    return dict(names=set(names), attempts={f"{n}.a{i}" for n in names for i in (1, 2)},
                roots={W2.out_root_of(leg, 1, OUT_BASE).name for part in ("run", "makeup", "rehearsal") for leg in table[part]},
                dossiers={W2.kv_dossier_name(s, a, 1, b, 1) for s in ("s1", "s2") for a, b in [k["pair"], k["pair"][::-1]]},
                table=table)


# ------------------------------------------------------------------------------------------------ constraint 2: the fixed names
def test_new_the_spec_fixed_part2_names_verbatim():
    """[NEW] the names the spec prints: tunes `m76-st4p2-<arm>-…`, attempts `tg1-m76-st4p2-<arm>-<session>.a<n>`, rehearsal legs
    `tg1-m76-st4p2-rehearsal-<role>`, the namespaces, the readout, the scratch, the rehearsal scratch."""
    kw = dict(stage=4, part=2)
    assert PL.kv_tune("n16", 1, False, **kw) == "m76-st4p2-n16-b1" and PL.kv_tune("v", 2, False, **kw) == "m76-st4p2-v-b2"
    assert PL.kv_tune("v", None, True, **kw) == "m76-st4p2-v-smoke"
    assert PL.kv_leg_name("math500", "v", 1, **kw) == "math500-m76-st4p2-v-b1"
    assert PL.tg1_rehearsal_name("kill", **kw) == "tg1-m76-st4p2-rehearsal-kill"
    table = W2.kv_legs("n16", "v", **kw)
    names = [leg["name"] for leg in table["run"]]
    assert "tg1-m76-st4p2-n16-s1" in names and "tg1-m76-st4p2-v-s1" in names
    s1 = next(leg for leg in table["run"] if leg["name"] == "tg1-m76-st4p2-n16-s1")
    assert W2.out_root_of(s1, 1, OUT_BASE).name == "tg1-m76-st4p2-n16-s1.a1"
    assert H.wave1_dir("s4", lever="kv", **kw) == Path("benchmark/results/m76/wave1.st4p2")
    assert H.panel_dir("kv", **kw) == Path("benchmark/results/m76/panel.st4p2")
    assert PL.stage_results(4, "wave2", part=2) == Path("benchmark/results/m76/wave2.st4p2")
    assert PL.stage_results(4, "readout", part=2) == Path("benchmark/results/m76/st4p2")
    assert PL.kv_scratch(WD, **kw) == Path("/wd/m76/p426/st4p2")
    assert PL.kv_frozen_path(WD, "s4", **kw) == Path("/wd/m76/p426/st4p2/frozen.s4.json")
    assert PL.kv_rehearsal_scratch(**kw) == "m76/p426/rehearsal/st4p2"
    assert PL.kv_review_scratch(**kw).startswith("m76/p426/st4p2")


def test_inv_part1_and_stage3_names_are_the_baselines():
    """[INV] without `part` every mapping is what the committed part-1 / stage-3 records were written under (byte-for-byte)."""
    assert PL.kv_tune("x", 1, False, stage=4) == "m76-st4-x-b1" and PL.kv_tune("x", 1, False) == "m76-x-b1"
    assert H.wave1_dir("s4", lever="kv", stage=4) == Path("benchmark/results/m76/wave1.st4")
    assert H.wave1_dir("s3", lever="kv") == Path("benchmark/results/m76/wave1")
    assert PL.kv_scratch(WD, stage=4) == Path("/wd/m76/p426/st4") and PL.kv_scratch(WD) == Path("/wd/m76/p426")
    assert PL.kv_frozen_path(WD, "s4", stage=4) == Path("/wd/m76/p426/st4/frozen.s4.json")
    assert PL.tg1_leg_name("x", "s1", 4) == "tg1-m76-st4-x-s1" and PL.tg1_leg_name("x", "s1") == "tg1-m76-x-s1"
    assert PL.kv_rehearsal_scratch(4) == "m76/p426/rehearsal/st4"


def test_new_part1_explicit_equals_absent():
    """[NEW] `part=1` (the explicit part 1) is the default part: every mapping equals the no-`part` value (`--part 1` = part 1)."""
    assert PL.kv_tune("x", 1, False, stage=4, part=1) == PL.kv_tune("x", 1, False, stage=4)
    assert H.wave1_dir("s4", lever="kv", stage=4, part=1) == H.wave1_dir("s4", lever="kv", stage=4)
    assert PL.kv_scratch(WD, stage=4, part=1) == PL.kv_scratch(WD, stage=4)
    assert W2.kv_legs("x", "v", stage=4, part=1) == W2.kv_legs("x", "v", stage=4)


@pytest.mark.parametrize("kw", [dict(stage=3, part=2), dict(part=2), dict(stage=4, part=3), dict(stage=4, part=0), dict(stage=4, part="2")],
                         ids=["stage3-part2", "no-stage-part2", "part3", "part0", "part-str"])
def test_new_part_is_1_or_2_and_only_with_stage_4(kw):
    """[NEW] one definition: `part` is 1 or 2 and valid only under stage 4 (an internal absent / None sentinel is allowed)."""
    with pytest.raises(ValueError):
        PL.kv_tune("v", 1, False, **kw)


# ------------------------------------------------------------------------------------------------ constraint 2 / acceptance 2
def test_new_name_classification_is_per_whole_component():
    """[NEW] `m76-st4-` never matches `m76-st4p2-` and the reverse (the stage-of-name classifier of every consumer): a part-1 leg root
    harvested into the part-2 namespace, and a part-2 one into part 1's, both refuse (see also test_hygiene_harvest.py)."""
    p1 = {PL.kv_tune(a, 1, False, stage=4) for a in ("x", "v")}
    p2 = {PL.kv_tune(a, 1, False, stage=4, part=2) for a in ("n16", "v")}
    assert not any("m76-st4p2-" in n for n in p1) and not any(n.startswith("m76-st4-") or "-m76-st4-" in n for n in p2)
    assert all(re.fullmatch(r"m76-st4p2-(n16|v)-b1", n) for n in p2)


def test_new_a_part2_plan_artifacts_never_equal_or_resolve_into_stage3_or_part1s(tmp_path):
    """[NEW] acceptance 2: a part-2 Wave 1 + tg1 plan built end to end on fixtures; over the full enumeration (leg names, tunes, row
    stems / files, attempts, rehearsal legs, out roots, dossiers, namespaces, frozen path, scratch, rehearsal and review scratch)
    nothing of part 2 equals or resolves into a stage-3 or part-1 artifact, and the reverse."""
    mine = wave1_artifacts("p2", tmp_path)
    others = [wave1_artifacts(k, tmp_path) for k in ("s3", "s3xv", "p1")]
    for key in ("legs", "tunes", "stems", "files"):
        assert mine[key], key
        for other in others:
            assert not (mine[key] & other[key]), (key, sorted(mine[key] & other[key])[:5])
            assert not (other[key] & mine[key])
    assert all("m76-st4p2-" in n for n in mine["tunes"])
    assert not any(re.search(r"(^|[-.])m1([-.]|$)", n) for n in mine["legs"] | mine["tunes"] | mine["stems"])      # M1 dropped
    # paths: the results-side namespaces and the scratch roots are pairwise distinct and never nested in each other
    for key in ("wave1", "panel", "wave2", "readout", "frozen", "rehearsal", "review"):
        p2 = mine["ns"][key]
        for other in others:
            q = other["ns"][key]
            assert p2 != q, (key, p2, q)
            if key in ("wave1", "panel", "wave2", "frozen"):              # stage 3's readout / rehearsal roots are parents by layout
                assert p2 not in q.parents and q not in p2.parents, (key, p2, q)
    p1_ns, p2_ns = wave1_artifacts("p1", tmp_path)["ns"], mine["ns"]
    for key in ("scratch", "rehearsal", "review"):
        assert p2_ns[key] != p1_ns[key] and p2_ns[key] not in p1_ns[key].parents and p1_ns[key] not in p2_ns[key].parents, key
    assert p2_ns["scratch"] == wave1_artifacts("s3", tmp_path)["ns"]["scratch"] / "st4p2"          # the spec's layout, as part 1's `st4`
    assert p2_ns["frozen"].parent == p2_ns["scratch"] and p2_ns["frozen"] != p1_ns["frozen"]
    # the per-entry rows directory is shared by every identity, which is why every file NAME inside it must differ (checked above)
    assert {d.name for d in mine["dirs"]} == {d.name for d in others[0]["dirs"]}


def test_new_a_part2_tg1_table_never_collides_with_stage3s_or_part1s():
    mine = wave2_artifacts("p2")
    for ident in ("s3", "s3xv", "p1"):
        other = wave2_artifacts(ident)
        for key in ("names", "attempts", "roots", "dossiers"):
            assert mine[key] and not (mine[key] & other[key]), (ident, key)
    assert all(re.fullmatch(r"tg1-m76-st4p2-(n16|v)-[a-z0-9]+(\.a\d+)?", n) or "rehearsal" in n for n in mine["names"] | mine["attempts"])


# ------------------------------------------------------------------------------------------------ acceptance 5: block order, arm model
def test_new_block_order_n16_then_v_in_block_1_and_v_then_n16_in_block_2():
    """[NEW] acceptance 5: block 1 N16 → V, block 2 V → N16 on every Wave 1 axis, smokes N16 then V, tier 2 for math500 / longctx in
    the same order; the legs equal stage 3's (n16, x) legs with V in X's place."""
    s3 = W1.schedule_kv(AXES, ("n16", "x"))
    p2 = W1.schedule_kv(AXES, ("n16", "v"), stage=4, part=2)
    assert p2 == [(a, "v" if arm == "x" else arm, sel, tier) for a, arm, sel, tier in s3]
    for axis in AXES:
        legs = [(arm, sel) for a, arm, sel, _t in p2 if a == axis]
        assert legs == [("n16", "smoke"), ("v", "smoke"), ("n16", 1), ("v", 1), ("v", 2), ("n16", 2)], axis
    t2 = W1.schedule_kv(("math500", "longctx"), ("n16", "v"), tier=2, stage=4, part=2)
    assert t2 == [(a, "v" if arm == "x" else arm, s, t) for a, arm, s, t in W1.schedule_kv(("math500", "longctx"), ("n16", "x"), tier=2)]
    for leg in p2:
        assert W1.kv_name(leg, stage=4, part=2).replace("m76-st4p2-", "m76-", 1) == PL.kv_leg_name(*leg)


def test_new_tg1_table_is_stage3s_with_n16_the_reference():
    """[NEW] acceptance 5: tg1 sessions as stage 3's, N16 the reference: same legs, order, roles, sessions (pilot, s1, s2, s3, reload,
    make-up, rehearsals R1–R3) as stage 3's (n16, x) table; every name carries the part-2 tag; V reloads first, N16 second."""
    t3, t4 = W2.kv_legs("n16", "x"), W2.kv_legs("n16", "v", stage=4, part=2)
    assert set(t3) == set(t4) == {"run", "makeup", "rehearsal"}
    for part in t3:
        assert len(t3[part]) == len(t4[part])
        for l3, l4 in zip(t3[part], t4[part]):
            assert "m76-st4p2-" in l4["name"], l4["name"]
            assert l4["name"].replace("m76-st4p2-", "m76-", 1).replace("-v-", "-x-") == l3["name"] or "rehearsal" in l3["name"]
            for k in ("n", "role", "kind", "head", "record", "expect", "extra"):
                assert l4.get(k) == l3.get(k), (l3["name"], k)
            assert l4["arm"] == ("v" if l3["arm"] == "x" else l3["arm"])
    order = [leg["name"] for leg in t4["run"]]
    assert order[:4] == ["tg1-m76-st4p2-n16-pilot", "tg1-m76-st4p2-v-pilot", "tg1-m76-st4p2-n16-s1", "tg1-m76-st4p2-v-s1"]
    assert order[-2:] == ["tg1-m76-st4p2-v-reload", "tg1-m76-st4p2-n16-reload"]


def test_new_plan_leg_is_stage3s_plan_with_v_in_xs_place(tmp_path):
    """[NEW] the same B7 items, seeds and requests: part 2's leg (axis, v, block) plans what stage 3's (axis, x, block) plans; only the
    names and the driver's `--tune` / `--out-tag` differ."""
    for axis in AXES:
        kw = dict(results_root=tmp_path, workdir=WD, lever="kv")
        p3 = PL.plan_leg(T.REPO, axis, "x", 1, build="s3", **kw)
        p2 = PL.plan_leg(T.REPO, axis, "v", 1, build="s4", stage=4, part=2, **kw)
        for k in ("planned", "seeds", "expected_requests", "expected_extra", "row_key", "kind", "entry", "axis", "block"):
            assert p2[k] == p3[k], (axis, k)
        assert p2["tune"] != p3["tune"] and p2["tune"] == PL.kv_tune("v", 1, False, stage=4, part=2, axis=axis)


def test_new_m1_is_dropped_under_part2_and_reported_not_run():
    """[NEW] M1 dropped as part 1 (a stage-keyed ruling), reported `not_run`; nothing M1 is planned; no `--certified-by` is needed."""
    assert "m1" not in PL.kv_w1_kinds("s4", stage=4, part=2)
    dropped = PL.kv_w1_dropped("s4", stage=4, part=2)
    assert list(dropped) == ["m1"] and "stage 1's matrix certifies memory" in dropped["m1"]
    try:
        legs = W1.schedule_kv(("m1",), ("n16", "v"), stage=4, part=2)
    except ValueError:
        legs = []
    assert legs == []
    assert W1.preflight_kv(("n16", "v"), W1.schedule_kv(AXES, ("n16", "v"), stage=4, part=2), {}, stage=4, part=2) == []


# ------------------------------------------------------------------------------------------------ constraint 5: pairs in the plan functions
@pytest.mark.parametrize("a,b", T.NOT_N16_V, ids=T.pid(T.NOT_N16_V))
def test_new_part2_plan_functions_refuse_every_pair_but_n16_v(a, b):
    """[NEW] exactly (n16, v) at every plan entry point (ValueError)."""
    with pytest.raises(ValueError):
        W1.schedule_kv(AXES, (a, b), stage=4, part=2)
    with pytest.raises(ValueError):
        W2.kv_legs(a, b, stage=4, part=2)
    assert W1.preflight_kv((a, b), [], {}, stage=4, part=2) != []


@pytest.mark.parametrize("a,b", T.NOT_X_V, ids=T.pid(T.NOT_X_V))
def test_inv_part1_plan_functions_refuse_every_pair_but_x_v(a, b):
    """[INV] part 1 keeps allowing only (x, v) — (n16, v) included (the pair part 2 runs)."""
    with pytest.raises(ValueError):
        W1.schedule_kv(AXES, (a, b), stage=4)
    with pytest.raises(ValueError):
        W2.kv_legs(a, b, stage=4)


def test_inv_stage3_plan_functions_keep_the_baseline_pair_gate():
    """[INV] stage 3's preflight still refuses V (S23-P49) and demands the stage-2 M1 record."""
    assert any("names V" in p for p in W1.preflight_kv(("n16", "v"), W1.schedule_kv(AXES, ("n16", "v")), {}))
    assert any("names V" in p for p in W1.preflight_kv(("x", "v"), W1.schedule_kv(AXES, ("x", "v")), {}))


# ------------------------------------------------------------------------------------------------ constraint 3: arm-source worktrees
def test_new_the_worktree_guard_accepts_exactly_the_arm_source_roots(tmp_path):
    """[NEW] part 2 runs the part-1 arm worktrees `$STACK_WORKDIR/worktrees/m76-st4-<arm>`: they pass the guard under part 2 (and part
    1); `m76-st4p2-<arm>`, stage-3's `m76-<arm>`, a nested or an outside path refuse. A worktree path is never an artifact identity."""
    good = {a: tmp_path / "worktrees" / f"m76-st4-{a}" for a in ("n16", "v")}
    assert PL.stage_worktree_problems(4, good, tmp_path, part=2) == []
    assert PL.stage_worktree_problems(4, good, tmp_path) == []
    for name, make in {"part2-named": lambda a: tmp_path / "worktrees" / f"m76-st4p2-{a}",
                       "stage3-named": lambda a: tmp_path / "worktrees" / f"m76-{a}",
                       "nested": lambda a: tmp_path / "worktrees" / "sub" / f"m76-st4-{a}",
                       "outside": lambda a: tmp_path / "elsewhere" / f"m76-st4-{a}"}.items():
        problems = PL.stage_worktree_problems(4, dict(good, v=make("v")), tmp_path, part=2)
        assert problems and any("m76-st4-v" in p for p in problems), (name, problems)
    swapped = dict(good, n16=good["v"], v=good["n16"])
    assert PL.stage_worktree_problems(4, swapped, tmp_path, part=2)


def test_new_a_row_inside_an_arm_worktree_is_identified_by_its_part2_tune_names():
    """[NEW] rows written inside a `m76-st4-v` worktree carry part-2 tune names, and classification looks at the names, not the worktree:
    the part-2 tune is not a part-1 name even though the worktree path is part 1's."""
    tune = PL.kv_tune("v", 1, False, stage=4, part=2)
    assert tune.startswith("m76-st4p2-") and tune != PL.kv_tune("v", 1, False, stage=4)
