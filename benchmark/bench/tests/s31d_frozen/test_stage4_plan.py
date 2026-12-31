"""S31-P13 acceptance 2 and 5: a stage-4 (x, v) Wave 1 + tg1 plan, built end to end on fixtures, yields the closed artifact list of
constraint 3 — every name distinct from stage 3's and none resolving into a stage-3 path — with stage 3's arm model (same axes, items,
blocks, order, sessions) and no M1.

[INV] passes on the baseline; [NEW] needs the assumed `stage=` surface (see `support`) and fails on the baseline. Names the spec
fixes are asserted verbatim (`m76-st4-<arm>-b1`, `tg1-m76-st4-<arm>-<session>.a<n>`, `wave1.st4`, `wave2.st4`, `panel.st4`,
`$STACK_WORKDIR/m76/p426/st4/…`); every other name is asserted only to differ from stage 3's."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from bench import p426_harvest as H
from bench import p426_plan as PL
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests.test_m76_b3_impl_lever import build_ids

WD = Path("/wd")
OUT_BASE = Path("/wd/m76/p426")
AXES4 = tuple(a for a in W1.KV_AXES if a != "m1")                    # stage 4: M1 dropped by ruling
from bench.tests.s31d_frozen import support as T  # noqa: E402

REPO = T.REPO                                        # amended (delivery 3): the repository root, whose `m76/ids.json` is the real plan


@pytest.fixture
def ids(monkeypatch):
    doc = build_ids()
    monkeypatch.setattr(PL, "load_m76_ids", lambda repo, text=None: doc)
    return doc


def wave1_artifacts(stage, pair, axes, tmp_path):
    """Every Wave 1 name / path a (pair, stage) run produces or reads: leg names, tunes, stems, row files, namespaces."""
    kw = {} if stage == 3 else {"stage": stage}
    build = "s3" if stage == 3 else "s4"
    out = {"legs": set(), "tunes": set(), "stems": set(), "files": set(), "dirs": set()}
    legs = W1.schedule_kv(axes, pair, **kw) + W1.schedule_kv(tuple(a for a in axes if a in PL.KV_TIERED_AXES), pair, tier=2, **kw)
    for leg in legs:
        axis, arm, sel, tier = leg
        out["legs"].add(W1.kv_name(leg, **kw))
        plan = PL.plan_leg(REPO, axis, arm, None if sel == "smoke" else sel, smoke=sel == "smoke", results_root=tmp_path / f"r{stage}",
                           workdir=WD, build=build, lever="kv", tier=tier, **kw)
        out["tunes"].add(plan["tune"])
        out["stems"].update(plan.get("stems") or [plan["stem"]])
        out["dirs"].add(Path(plan["results_dir"]))
        paths = list((plan.get("rows_paths") or {}).values()) or [plan["rows_path"]]
        out["files"].update(Path(p).name for p in paths)
    ns = dict(wave1=H.wave1_dir(build, lever="kv", **kw), wave2=H.namespace_root("wave2", lever="kv", **kw),
              panel=H.panel_dir("kv", **kw), frozen=PL.kv_frozen_path(WD, build, **kw), scratch=PL.kv_scratch(WD, **kw))
    out["ns"] = ns
    return out


def wave2_artifacts(stage, pair):
    kw = {} if stage == 3 else {"stage": stage}
    table = W2.kv_legs(*pair, **kw)
    names = [leg["name"] for part in ("run", "makeup", "rehearsal") for leg in table[part]]
    attempts = [f"{n}.a{k}" for n in names for k in (1, 2)]
    roots = [W2.out_root_of(leg, 1, OUT_BASE) for part in ("run", "makeup", "rehearsal") for leg in table[part]]
    return dict(names=set(names), attempts=set(attempts), roots={p.name for p in roots}, table=table)


def stage3_union(tmp_path):
    a = wave1_artifacts(3, ("x", "v"), AXES4, tmp_path)                # x and v exist at stage 3 as names (only the sequencers refuse V)
    b = wave1_artifacts(3, ("n16", "x"), AXES4, tmp_path)
    return a, b


# ------------------------------------------------------------------------------------------------ constraint 3: the fixed names
def test_new_the_spec_fixed_names_verbatim():
    """[NEW] the names the spec prints: tunes `m76-st4-<arm>-b1`, attempts `tg1-m76-st4-<arm>-<session>.a<n>`, the namespaces, the
    stage-4 scratch."""
    assert PL.kv_tune("x", 1, False, stage=4) == "m76-st4-x-b1" and PL.kv_tune("v", 2, False, stage=4) == "m76-st4-v-b2"
    assert PL.kv_tune("v", None, True, stage=4) == "m76-st4-v-smoke"
    assert PL.kv_leg_name("math500", "v", 1, stage=4) == "math500-m76-st4-v-b1"
    names = [leg["name"] for leg in W2.kv_legs("x", "v", stage=4)["run"]]
    assert "tg1-m76-st4-x-s1" in names and "tg1-m76-st4-v-s1" in names
    s1_x = next(leg for leg in W2.kv_legs("x", "v", stage=4)["run"] if leg["name"] == "tg1-m76-st4-x-s1")
    assert W2.out_root_of(s1_x, 1, OUT_BASE).name == "tg1-m76-st4-x-s1.a1"
    assert H.wave1_dir("s4", lever="kv", stage=4) == Path("benchmark/results/m76/wave1.st4")
    assert H.namespace_root("wave2", lever="kv", stage=4) == Path("benchmark/results/m76/wave2.st4")
    assert H.panel_dir("kv", stage=4) == Path("benchmark/results/m76/panel.st4")
    assert PL.kv_scratch(WD, stage=4) == Path("/wd/m76/p426/st4")
    assert PL.kv_frozen_path(WD, "s4", stage=4).parent == Path("/wd/m76/p426/st4")


@pytest.mark.parametrize("stage", [1, 2, 5, "4"])
def test_new_the_stage_is_3_or_4(stage):
    """[NEW] one definition of the mapping: only 3 and 4 are stages (amended, delivery 3: `None` is the internal default sentinel =
    stage 3, so it is not in the refused set)."""
    with pytest.raises(ValueError):
        PL.kv_tune("x", 1, False, stage=stage)


def test_new_stage4_is_x_v_only_in_the_plan_functions():
    """[NEW] every plan entry point refuses a non-(x, v) pair under stage 4 (ValueError) and `v` / `x` alone are fine as arms."""
    for pair in [("n16", "x"), ("n16", "v"), ("v", "x"), ("x", "n16")]:
        with pytest.raises(ValueError):
            W1.schedule_kv(AXES4, pair, stage=4)
        with pytest.raises(ValueError):
            W2.kv_legs(*pair, stage=4)


# ------------------------------------------------------------------------------------------------ acceptance 2: the closed list
def test_new_wave1_names_are_distinct_from_stage3(tmp_path):
    s4 = wave1_artifacts(4, ("x", "v"), AXES4, tmp_path)
    a, b = stage3_union(tmp_path)
    for key in ("legs", "tunes", "stems", "files"):
        s3 = a[key] | b[key]
        assert s4[key] and not (s4[key] & s3), (key, sorted(s4[key] & s3)[:5])
    assert all("-m76-st4-" in n or n.startswith("m76-st4-") for n in s4["legs"] | s4["tunes"])
    assert all(re.search(r"m76-st4-(x|v)-", n) for n in s4["stems"])
    assert not any(re.search(r"(^|[-.])m1([-.]|$)", n) for n in s4["legs"] | s4["tunes"] | s4["stems"])        # acceptance 5


def test_new_every_stage4_path_differs_from_and_stays_out_of_stage3s(tmp_path):
    """[NEW] the asserted-over-the-full-set clause, on the real plan (`m76/ids.json`): no stage-4 path equals or resolves into a
    stage-3 path. Amended (delivery 3): the results-side namespaces and directories are strictly non-nested; the stage-4 scratch is
    the spec's own layout `<stage-3 scratch>/st4`, so it is asserted to be exactly that child, and the stage-4 frozen record is
    neither stage 3's file nor in stage 3's scratch root (it is in the st4 child)."""
    s4 = wave1_artifacts(4, ("x", "v"), AXES4, tmp_path)
    a, b = stage3_union(tmp_path)
    results = ("wave1", "wave2", "panel")
    s3_paths = [p for d in (a, b) for p in (*[d["ns"][k] for k in results], *d["dirs"])]
    s4_paths = [s4["ns"][k] for k in results]
    assert len(set(s4_paths)) == len(s4_paths)
    for p4 in s4_paths:
        for p3 in s3_paths:
            assert p4 != p3 and p3 not in p4.parents and p4 not in p3.parents, (p4, p3)
    for d in (a, b):
        assert s4["ns"]["scratch"] == d["ns"]["scratch"] / "st4"
        assert s4["ns"]["frozen"] != d["ns"]["frozen"] and s4["ns"]["frozen"].parent == s4["ns"]["scratch"]
        assert d["ns"]["frozen"].parent == d["ns"]["scratch"] != s4["ns"]["scratch"]
    # the shared per-entry rows directory is the same directory, which is why every file NAME inside it must differ (checked above)
    assert {d.name for d in s4["dirs"]} == {d.name for d in a["dirs"]}


def test_new_wave1_plan_is_stage3s_arm_model(tmp_path):
    """[NEW] same axes, blocks, order and arms: block 1 X → V, block 2 V → X, smokes X then V, tier 2 for math500 / longctx — the legs
    equal stage 3's (x, v) legs, name for name once the stage tag is removed; M1 is the only axis dropped."""
    s3 = W1.schedule_kv(AXES4, ("x", "v"))
    assert W1.schedule_kv(AXES4, ("x", "v"), stage=4) == s3
    assert W1.schedule_kv(("math500", "longctx"), ("x", "v"), tier=2, stage=4) == W1.schedule_kv(("math500", "longctx"), ("x", "v"), tier=2)
    legs = W1.schedule_kv(("cjudge",), ("x", "v"), stage=4)
    assert [(l[1], l[2]) for l in legs] == [("x", "smoke"), ("v", "smoke"), ("x", 1), ("v", 1), ("v", 2), ("x", 2)]
    for leg in s3:
        assert W1.kv_name(leg, stage=4).replace("-st4", "", 1) == W1.kv_name(leg)


def test_new_plan_leg_is_stage3s_plan_under_stage4_names(tmp_path, ids):
    """[NEW] the same B7 items, seeds and requests: a stage-4 leg's planned items / seeds / expected requests equal stage 3's for the
    same (axis, arm, block); only the names and the driver's `--tune` / `--out-tag` differ."""
    for axis in AXES4:
        for arm in ("x", "v"):
            kw = dict(results_root=tmp_path, workdir=WD, lever="kv")
            p3 = PL.plan_leg(REPO, axis, arm, 1, build="s3", **kw)
            p4 = PL.plan_leg(REPO, axis, arm, 1, build="s4", stage=4, **kw)
            for k in ("planned", "seeds", "expected_requests", "expected_extra", "row_key", "kind", "entry", "axis", "block"):
                assert p4[k] == p3[k], (axis, arm, k)
            assert p4["tune"] != p3["tune"] and p4["tune"] == PL.kv_tune(arm, 1, False, stage=4, axis=axis)
            flat = " ".join(map(str, p4.get("driver_argv") or [])) + " ".join(" ".join(map(str, a)) for a in p4.get("driver_argvs") or [])
            assert p4["tune"] in flat and p3["tune"] not in flat.replace(p4["tune"], "")


def test_new_wave1_leg_argv_carries_the_stage_and_stage3_is_byte_identical():
    """[NEW] / [INV] a stage-4 leg's argv names its stage for `bench.p426_leg`; stage 3's argv has no `--stage` (byte-identical)."""
    s3 = W1.leg_argv_kv(Path("/wt/x"), WD, Path("/r"), "math500", "x", 1, 1, "s3")
    assert "--stage" not in s3
    assert W1.leg_argv_kv(Path("/wt/x"), WD, Path("/r"), "math500", "x", 1, 1, "s3", stage=3) == s3
    s4 = W1.leg_argv_kv(Path("/wt/v"), WD, Path("/r"), "math500", "v", 1, 1, "s4", stage=4)
    assert s4[s4.index("--stage") + 1] == "4" and s4[s4.index("--arm") + 1] == "v" and s4[s4.index("--build") + 1] == "s4"


def test_new_wave2_tg1_plan_is_stage3s_under_stage4_names():
    """[NEW] the tg1 table (x, v): same legs, order, roles, sessions (s1, s2, s3 from B7's plan) and make-up / rehearsals as stage
    3's (x, v) table; every name carries the stage tag; attempts `.a<n>`."""
    t3, t4 = W2.kv_legs("x", "v"), W2.kv_legs("x", "v", stage=4)
    assert set(t3) == set(t4) == {"run", "makeup", "rehearsal"}
    for part in t3:
        assert len(t3[part]) == len(t4[part])
        for l3, l4 in zip(t3[part], t4[part]):
            assert l4["name"] != l3["name"] and "m76-st4-" in l4["name"], (l3["name"], l4["name"])
            assert l4["name"].replace("m76-st4-", "m76-", 1) == l3["name"]
            for k in ("n", "arm", "role", "pair", "kind", "head", "record", "expect", "extra"):
                assert l4.get(k) == l3.get(k), (l3["name"], k)
    assert [leg["name"] for leg in t4["run"]][-2:] == ["tg1-m76-st4-v-reload", "tg1-m76-st4-x-reload"]


def test_new_wave2_names_and_attempts_are_distinct_from_stage3():
    s4 = wave2_artifacts(4, ("x", "v"))
    s3 = wave2_artifacts(3, ("x", "v"))
    s3b = wave2_artifacts(3, ("n16", "x"))
    for key in ("names", "attempts", "roots"):
        assert s4[key] and not (s4[key] & (s3[key] | s3b[key])), key
    assert all(re.fullmatch(r"tg1-m76-st4-(x|v)-[a-z0-9]+(\.a\d+)?", n) or "rehearsal" in n for n in s4["names"] | s4["attempts"])


# ------------------------------------------------------------------------------------------------ acceptance 5: M1
def test_new_m1_is_dropped_by_a_stage_keyed_ruling():
    """[NEW] stage 4 plans no M1 leg: the build's kinds exclude it and the dropped table carries the ruling ("stage 1's matrix certifies
    memory", as C352); stage 3's table is unchanged."""
    assert "m1" not in PL.kv_w1_kinds("s4", stage=4)
    dropped = PL.kv_w1_dropped("s4", stage=4)
    assert set(dropped) == {"m1"} and "stage 1's matrix certifies memory" in dropped["m1"]
    assert PL.kv_w1_dropped("s3") == PL.kv_w1_dropped("s3", stage=3) and "m1" in PL.kv_w1_dropped("s3")
    assert PL.kv_w1_kinds("s3") == tuple(k for k in PL.KV_W1_KINDS if k != "m1")


def test_new_an_m1_request_under_stage4_plans_nothing():
    """[NEW] asking the stage-4 scheduler for the m1 axis refuses or returns no leg; the default plan needs no `--certified-by`."""
    try:
        legs = W1.schedule_kv(("m1",), ("x", "v"), stage=4)
    except ValueError:
        legs = []
    assert legs == []
    plan = W1.schedule_kv(AXES4, ("x", "v"), stage=4)
    assert all(leg[0] != "m1" for leg in plan)
    assert W1.preflight_kv(("x", "v"), plan, {}, stage=4) == []


def test_inv_stage3_preflight_still_refuses_v_and_demands_the_m1_record():
    """[INV] the baseline's `preflight_kv` is unchanged for stage 3."""
    assert any("names V" in p for p in W1.preflight_kv(("x", "v"), W1.schedule_kv(AXES4, ("x", "v")), {}))
    assert any("stage-2 record" in p for p in W1.preflight_kv(("n16", "x"), W1.schedule_kv(W1.KV_AXES, ("n16", "x")), {}))
