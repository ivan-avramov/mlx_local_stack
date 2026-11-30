"""S31-P13 acceptance 1 / constraint 4: stage 3 (no `--stage`, or `--stage 3`) behaves byte-for-byte as today, on the committed records
of `benchmark/results/m76` (read-only; every output goes to `tmp_path`).

[INV] = the no-flag path on the baseline (passes there); [NEW] = the same with an explicit `--stage 3` (the flag does not exist on the
baseline). Assumed surface: see `support`."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from bench import p426_harvest as H
from bench import p426_panel as P
from bench import p426_plan as PL
from bench import p426_signals as S
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests import m76_b4b2_frozen_cli
from bench.tests.s31d_frozen import support as T

STAGES = [pytest.param([], id="no-flag"), pytest.param(["--stage", "3"], id="stage-3")]


def _b8(tmp_path, extra):
    out = tmp_path / "B8.json"
    rc = m76_b4b2_frozen_cli.main(["--lever", "kv", "all", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--repo", str(T.REPO),
                                   "--pair", "n16,x", "--out", str(out), *extra])
    return rc, out


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory):
    """One regeneration (it is the slow step): with the explicit `--stage 3`. The no-flag regeneration is pinned by the existing
    `test_m76_b4b2_impl_golden` (same CLI, same committed bytes), so it is not repeated here."""
    rc, out = _b8(tmp_path_factory.mktemp("b8"), ["--stage", "3"])
    return ["--stage", "3"], rc, out


def test_b8_and_b8_a8_regenerate_byte_identically(regenerated):
    """[INV] / [NEW] (`--stage 3`) the committed stage-3 `B8.json` and `B8-A8.json` regenerate byte for byte; no `stage` key appears."""
    extra, rc, out = regenerated
    assert rc == 0, extra
    assert out.read_bytes() == (T.M76 / "B8.json").read_bytes()
    assert out.with_name("B8-A8.json").read_bytes() == (T.M76 / "B8-A8.json").read_bytes()
    assert "stage" not in json.loads(out.read_text())                      # a record without `stage` is stage 3


@pytest.mark.parametrize("partial,name", [(False, "SIGNALS"), (True, "SIGNALS-partial")])
def test_committed_signals_regenerate_byte_identically(tmp_path, partial, name):
    """[NEW] (`--stage 3`; the no-flag regeneration of the same four files is the existing `test_m76_b4b2_impl_golden`'s, ~45 s each,
    not repeated here) the committed signals sheets (`SIGNALS{,-partial}.{json,md}`) regenerate byte for byte."""
    args = ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(T.M76 / "B8.json"),
            "--out-md", str(tmp_path / "S.md"), "--out-json", str(tmp_path / "S.json"), "--panel", str(T.M76 / "panel"),
            "--b8-a8", str(T.M76 / "B8-A8.json"), "--stage", "3", *(["--partial"] if partial else [])]
    rc, _out, err = T.cli(S.main, args)
    assert rc == 0, err
    assert (tmp_path / "S.md").read_text() == (T.M76 / f"{name}.md").read_text()
    assert (tmp_path / "S.json").read_text() == (T.M76 / f"{name}.json").read_text()


MEMBERS = sorted(p.name for p in (T.M76 / "panel").iterdir() if p.is_dir())


@pytest.mark.parametrize("member", MEMBERS)
def test_committed_panel_members_revalidate_unchanged(member):
    """[INV] every committed stage-3 panel member's FROZEN.json re-checks (files unchanged, manifest consistent, bound pair / build)."""
    doc = P.kv_check_frozen(T.M76 / "panel" / member, b8_a8_path=T.M76 / "B8-A8.json")
    assert doc["member"] == member and doc["pair"] == ["n16", "x"] and "stage" not in doc


@pytest.mark.parametrize("extra", STAGES)
def test_fresh_directory_export_of_a_stage3_member_matches_the_committed_one(tmp_path, extra):
    """[INV] / [NEW] a fresh-directory `kv-export` of member A1 reproduces the committed packet files and FROZEN.json byte for byte
    (no judge is rerun: verdict directories are not exported)."""
    frozen = json.loads((T.M76 / "panel" / "A1" / "FROZEN.json").read_text())
    judges = tmp_path / "judges.json"
    judges.write_text(json.dumps({m: frozen["judges"] for m in ("text", "vision", "code", "reasoning")}))
    out = tmp_path / "panel"
    out.mkdir()
    rc, _o, err = T.cli(P.main, ["--lever", "kv", "kv-export", "--rows-root", str(T.ROWS), "--b8", str(T.M76 / "B8.json"), "--judges",
                                 str(judges), "--out", str(out), "--members", "A1", *extra])
    assert rc == 0, err
    for rel in sorted(frozen["files"]) + ["FROZEN.json"]:
        assert (out / "A1" / rel).read_bytes() == (T.M76 / "panel" / "A1" / rel).read_bytes(), rel


# ------------------------------------------------------------------------------------------------ stage-3 names unchanged
def test_stage3_names_and_paths_are_the_baselines():
    """[INV] the stage-3 name / namespace mapping the committed records were written under."""
    assert PL.kv_tune("x", 1, False) == "m76-x-b1" and PL.kv_leg_name("math500", "x", 1) == "math500-m76-x-b1"
    assert PL.kv_leg_name("longctx", "n16", 2, tier=2) == "longctx-m76-n16-lc-t2-b2"
    assert PL.kv_frozen_path(Path("/wd"), "s3") == Path("/wd/m76/p426/frozen.s3.json")
    assert H.wave1_dir("s3", lever="kv") == Path("benchmark/results/m76/wave1")
    assert H.namespace_root("wave2", lever="kv") == Path("benchmark/results/m76/wave2")
    assert H.panel_dir("kv") == Path("benchmark/results/m76/panel")
    assert [leg["name"] for leg in W2.kv_legs("n16", "x")["run"]][:4] == ["tg1-m76-n16-pilot", "tg1-m76-x-pilot", "tg1-m76-n16-s1",
                                                                         "tg1-m76-x-s1"]


def test_explicit_stage3_equals_the_default():
    """[NEW] `stage=3` is the default: every mapping function returns the same value with it."""
    assert PL.kv_tune("x", 1, False, stage=3) == PL.kv_tune("x", 1, False)
    assert PL.kv_leg_name("cjudge", "v", "smoke", stage=3) == PL.kv_leg_name("cjudge", "v", "smoke")
    assert PL.kv_frozen_path(Path("/wd"), "s3", stage=3) == PL.kv_frozen_path(Path("/wd"), "s3")
    assert H.wave1_dir("s3", lever="kv", stage=3) == H.wave1_dir("s3", lever="kv")
    assert H.namespace_root("wave2", lever="kv", stage=3) == H.namespace_root("wave2", lever="kv")
    assert H.panel_dir("kv", stage=3) == H.panel_dir("kv")
    assert W1.schedule_kv(W1.KV_AXES, ("n16", "x"), stage=3) == W1.schedule_kv(W1.KV_AXES, ("n16", "x"))
    assert W2.kv_legs("n16", "x", stage=3) == W2.kv_legs("n16", "x")
    assert PL.kv_w1_kinds("s3", stage=3) == PL.kv_w1_kinds("s3") and "m1" not in PL.kv_w1_kinds("s3")


def test_stage3_a7_reference_x_has_no_noise_floor_and_n16_keeps_its_key():
    """[INV] the stage-3 readout shape: a reference that is X carries no noise floor (pinned by test_m76_b3_impl_signals), an N16
    reference keeps `n16_within` under that exact key (the committed SIGNALS.json bytes depend on it)."""
    sessions = ("s1", "s2", "s3")
    ref = {f"py/{k}": {s: int(k % 5 != 0 or s != "s1") for s in sessions} for k in range(43)}
    test = {k: dict(v) for k, v in ref.items()}
    assert "noise_floor" not in S.kv_a7(test, ref, ref_arm="x")
    assert set(S.kv_a7(test, ref, ref_arm="n16")["noise_floor"]) == {"n16_within", "test_vs_ref", "note"}
