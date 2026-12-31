"""S32-P5 acceptance 7 (constraint 10, C404): the A8 (tg2) decider V − X runs under part 1's identity — the pair (x, v) on tg2 with attempts
`tg2-m76-st4-<arm>-<session>.a<n>`, namespace `benchmark/results/m76/wave2.tg2.st4/`, scratch below `$STACK_WORKDIR/m76/p426/st4/`,
readout `benchmark/results/m76/st4/B8-A8.json`, panel members in `panel.st4` — all distinct from stage 3's tg2 and part 1's tg1 (asserted
over the enumeration). The tg2 pair gates per identity are in test_pairs_and_binding.py; the part-2 readout's A8 section is in
test_readout_part2.py.

NOT COVERED IN DELIVERY 1 (see the report): the part-1 tg2 v8's A7-PASS trigger (incl. resume), its x / v commit binding and its
suite-receipt binding, and the B8-A8 / signals / panel A8 V − X section on a fixture (x, v) tg2 record. The trigger's input is "part
1's committed, unmodified `benchmark/results/m76/st4/SIGNALS.json`" with no flag, ops seam or checkout argument named; a full tg2
round trip (rehearsal manifest, R2 / R3 legs, positives, v8) needs names the spec leaves open (the rehearsal scratch component, the
R2 / R3 leg names); no A8 fixture world exists for (x, v). These need the implementation's seams (delivery 2).

[INV] passes on the baseline; [NEW] / [FIX] need the part-1 tg2 surface."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from bench import p426_harvest as H
from bench import p426_signals as S
from bench import p426_wave2 as W2
from bench.tests.s32_part2 import support as T

OUT_BASE = Path("/wd/m76/p426/st4")


def tables():
    return {"s3-tg2": W2.kv_tg2_legs("n16", "x"), "p1-tg2": W2.kv_tg2_legs("x", "v", stage=4),
            "s3-tg1": W2.kv_legs("n16", "x"), "p1-tg1": W2.kv_legs("x", "v", stage=4), "p2-tg1": W2.kv_legs("n16", "v", stage=4, part=2)}


def names_of(table):
    return [leg["name"] for part in ("run", "makeup", "rehearsal") for leg in table[part]]


def test_new_the_part1_tg2_table_is_stage3s_decider_with_x_the_reference():
    """[NEW] (x, v) on tg2 as stage 3's decider ran (N16, X): pilot pair (v8 base; ref → test), s1 (ref → test), s2 (test → ref), the
    reload (test → ref), R2 on the treatment (INVALID expected), R3 on the reference; no make-up legs; names `tg2-m76-st4-<arm>-…`."""
    t = W2.kv_tg2_legs("x", "v", stage=4)
    assert [s["name"] for s in t["run"]] == ["tg2-m76-st4-x-pilot", "tg2-m76-st4-v-pilot", "tg2-m76-st4-x-s1", "tg2-m76-st4-v-s1",
                                             "tg2-m76-st4-v-s2", "tg2-m76-st4-x-s2", "tg2-m76-st4-v-reload", "tg2-m76-st4-x-reload"]
    assert [s["role"] for s in t["run"]] == ["first", "second"] * 4
    assert [s["record"] for s in t["run"]] == ["v8", "v8"] + ["amendment"] * 6
    assert [s["name"] for s in t["rehearsal"]] == ["tg2-m76-st4-v-rehearsal-r2", "tg2-m76-st4-x-rehearsal-r3"]
    assert [s["expect"] for s in t["rehearsal"]] == ["INVALID", "VALID"] and t["makeup"] == ()
    s3 = W2.kv_tg2_legs("n16", "x")
    for part in ("run", "makeup", "rehearsal"):
        for l3, l4 in zip(s3[part], t[part]):
            for k in ("n", "role", "pair", "kind", "record", "expect", "corpus", "mode"):
                assert l4.get(k) == l3.get(k), (l3["name"], k)


def test_inv_the_stage3_tg2_table_and_refusal_of_other_pairs_are_the_baselines():
    t = W2.kv_tg2_legs("n16", "x")
    assert [s["name"] for s in t["run"]][:4] == ["tg2-m76-n16-pilot", "tg2-m76-x-pilot", "tg2-m76-n16-s1", "tg2-m76-x-s1"]
    for pair in [("x", "n16"), ("n16", "v"), ("x", "v")]:
        with pytest.raises(ValueError):
            W2.kv_tg2_legs(*pair)


@pytest.mark.parametrize("a,b", T.NOT_X_V, ids=T.pid(T.NOT_X_V))
def test_new_part1_tg2_table_refuses_every_other_pair_and_part2_has_none(a, b):
    """[NEW] the tg2 table under part 1 is (x, v) only; under part 2 there is no tg2 table at all."""
    with pytest.raises(ValueError):
        W2.kv_tg2_legs(a, b, stage=4)
    with pytest.raises(ValueError):
        W2.kv_tg2_legs(a, b, stage=4, part=2)
    with pytest.raises(ValueError):
        W2.kv_tg2_legs("x", "v", stage=4, part=2)


def test_new_the_part1_tg2_enumeration_is_disjoint_from_every_other_identitys():
    """[NEW] acceptance 7: attempts, records and paths of the part-1 tg2 plan are distinct from stage 3's tg2, part 1's tg1 and part 2's
    tg1 (asserted over the leg names, attempts, out roots and dossier names)."""
    t = tables()

    def enum(table, pair):
        names = names_of(table)
        return dict(names=set(names), attempts={f"{n}.a{i}" for n in names for i in (1, 2)},
                    roots={W2.out_root_of(leg, 1, OUT_BASE).name for part in ("run", "makeup", "rehearsal") for leg in table[part]},
                    dossiers={W2.kv_dossier_name(s, a, 1, b, 1) for s in ("s1", "s2", "pilot", "reload") for a, b in [pair, pair[::-1]]})
    mine = enum(t["p1-tg2"], ("x", "v"))
    assert mine["names"] and all(re.fullmatch(r"tg2-m76-st4-(x|v)-[a-z0-9-]+", n) for n in mine["names"]), sorted(mine["names"])
    for other, pair in (("s3-tg2", ("n16", "x")), ("p1-tg1", ("x", "v")), ("p2-tg1", ("n16", "v")), ("s3-tg1", ("n16", "x"))):
        theirs = enum(t[other], pair)
        for key in ("names", "attempts", "roots"):
            assert not (mine[key] & theirs[key]), (other, key, sorted(mine[key] & theirs[key])[:3])


def test_new_the_part1_tg2_namespace_is_its_own():
    """[NEW] a part-1 tg2 attempt publishes below `benchmark/results/m76/wave2.tg2.st4/` — distinct from part 1's tg1 `wave2.st4/` and
    stage 3's tg2 `wave2.tg2/`."""
    ops = W2.BoxSeqOps(Path("/wd"), main_root=Path("/main"), evidence_stage=Path("/ev"), lever="kv", corpus="tg2", stage=4)
    assert ops.harvest_path("tg2-m76-st4-x-s1.a1") == Path("/main/benchmark/results/m76/wave2.tg2.st4/tg2-m76-st4-x-s1.a1")
    tg1 = W2.BoxSeqOps(Path("/wd"), main_root=Path("/main"), evidence_stage=Path("/ev"), lever="kv", stage=4)
    assert tg1.harvest_path("tg1-m76-st4-x-s1.a1") == Path("/main/benchmark/results/m76/wave2.st4/tg1-m76-st4-x-s1.a1")
    s3 = W2.BoxSeqOps(Path("/wd"), main_root=Path("/main"), evidence_stage=Path("/ev"), lever="kv", corpus="tg2")
    assert s3.harvest_path("tg2-m76-x-s1.a1") == Path("/main/benchmark/results/m76/wave2.tg2/tg2-m76-x-s1.a1")


@pytest.mark.parametrize("name,arm", [("tg1-m76-st4p2-v-s1", "v"), ("tg1-m76-st4p2-n16-pilot", "n16"), ("tg1-m76-st4p2-v-reload", "v"),
                                      ("tg2-m76-st4-x-reload", "x"), ("tg2-m76-st4-v-rehearsal-r2", "v"), ("tg2-m76-st4-x-rehearsal-r3", "x"),
                                      ("tg1-m76-st4-x-s2", "x")])
def test_new_arm_of_reads_every_identitys_names(name, arm):
    """[NEW] `p426_harvest._arm_of` (a spec-listed hard-coded site) classifies the arm of every identity's attempt names."""
    assert H._arm_of(name) == arm


@pytest.mark.parametrize("name,arm", [("tg1-m76-n16-s1", "n16"), ("tg1-m76-x-pilot", "x"), ("tg2-m76-n16-rehearsal-r3", "n16"),
                                      ("tg2-m76-x-reload", "x")])
def test_inv_arm_of_reads_stage3_names(name, arm):
    assert H._arm_of(name) == arm


def test_new_the_part1_signals_accepts_the_a8_flag_but_never_a_stage3_b8_a8(tmp_path):
    """[NEW] (C404) `p426_signals all --stage 4 --b8-a8 …` is no longer refused for the stage as such ("never runs V"); a stage-3 B8-A8.json
    is still not part 1's and refuses on the binding; under part 2 there is no B8-A8 at all."""
    argv = ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(T.M76 / "st4" / "B8.json"),
            "--out-md", str(tmp_path / "S.md"), "--out-json", str(tmp_path / "S.json"), "--panel", str(T.M76 / "panel"),
            "--b8-a8", str(T.M76 / "B8-A8.json")]
    rc, _o, err = T.cli(S.main, [*argv, *T.PART1])
    assert rc == 2 and "never runs V" not in err and "unrecognized" not in err and not (tmp_path / "S.json").exists(), err
    rc, _o, err = T.cli(S.main, [*argv, *T.PART2])
    assert T.real_refusal(rc, err) and not (tmp_path / "S.json").exists(), err


def test_inv_the_stage3_b8_a8_signals_still_refuse_a_stage4_b8(tmp_path):
    """[INV] stage 3 with the committed B8-A8 and the committed stage-3 B8 is the committed sheet's input: it is accepted by the
    argument parser (the golden regeneration itself is in test_unchanged_goldens.py)."""
    argv = ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(T.M76 / "st4" / "B8.json"),
            "--out-md", str(tmp_path / "S.md"), "--out-json", str(tmp_path / "S.json"), "--b8-a8", str(T.M76 / "B8-A8.json")]
    rc, _o, err = T.cli(S.main, argv)
    assert rc == 2 and not (tmp_path / "S.json").exists(), err                 # a part-1 B8 given to a stage-3 sheet
