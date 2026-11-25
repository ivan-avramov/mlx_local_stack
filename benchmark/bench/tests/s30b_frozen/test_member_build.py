"""S30-P5: a KV panel member's frozen `build` is the build its compared outputs ran on, taken from recorded facts.

A8 members (`A8-<session>`): the build in `p426_plan.KV_BUILDS` whose `EXPECTED_BUILDS` pins (mlx_vlm, mlx_serve) equal
B8-A8.json `v8_base.gitlinks`; no match or several -> refusal (export and validation). Wave 1 (A1-A5) and A7-*: `s3`.

Classes (each test says which): REPRODUCES = fails on the baseline for the reason the specification fixes; INVARIANT = preserves
behaviour that must not change; NEW = behaviour the baseline never had.

Layout the tests use for validation: the committed one, `<results>/B8-A8.json` beside `<results>/panel/<member>/`. The tests
change nothing but B8-A8.json's `v8_base.gitlinks` and FROZEN.json's `build` / `b8_sha256`, always through files on disk.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from bench import p426_panel as P
from bench import p426_plan as PL
from bench import p426_verify as V
from bench.tests.test_m76_b3_impl_panel import Panel
from bench.tests.test_m76_b4b2_impl_panel import _export_setup

REAL_PANEL = Path(__file__).resolve().parents[3] / "results" / "m76" / "panel"
REAL_MEMBERS = ("A1", "A2", "A3", "A4", "A5", "A7-s1", "A7-s2", "A7-s3")
REFREEZABLE = tuple(m for m in REAL_MEMBERS if m != "A3")      # A3 carries the pre-V1 rubric text (S29 V1): not re-frozen here
FREEZE_ADDED = ("version", "lever", "build", "rubric", "rubric_sha256", "judges", "single_family", "files", "counts")


def pins(build):
    return {k: PL.EXPECTED_BUILDS[build][k] for k in ("mlx_vlm", "mlx_serve")}


S3, S4 = pins("s3"), pins("s4")
UNKNOWN = dict(mlx_vlm="a" * 40, mlx_serve="b" * 40)
MIXED = dict(mlx_vlm=S4["mlx_vlm"], mlx_serve=S3["mlx_serve"])   # each pin belongs to a different build


def sha(b):
    return hashlib.sha256(b).hexdigest()


def set_gitlinks(b8_a8_path, gitlinks):
    path = Path(b8_a8_path)
    doc = json.loads(path.read_text())
    doc["v8_base"]["gitlinks"] = gitlinks
    path.write_text(V.dumps(doc))
    return sha(path.read_bytes())


def frozen(member_dir):
    return json.loads((Path(member_dir) / "FROZEN.json").read_text())


def rewrite_frozen(member_dir, **changes):
    doc = frozen(member_dir)
    for k, v in changes.items():
        if v is KeyError:
            doc.pop(k, None)
        else:
            doc[k] = v
    (Path(member_dir) / "FROZEN.json").write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")


def a8_export(tmp_path, monkeypatch, gitlinks):
    """Export `A8-s1` from a B8-A8 whose v8_base.gitlinks are `gitlinks`. Returns (panel dir, B8-A8 path, FROZEN or the refusal)."""
    w, b8_path, _b8_sha, a8_path, judges, out, a8_inputs, _seen = _export_setup(tmp_path, monkeypatch)
    set_gitlinks(a8_path, gitlinks)
    try:
        res = P.kv_export(w.root.parent, b8_path, judges, out, members=("A8-s1",), b8_a8_path=a8_path, a8_inputs=a8_inputs)["A8-s1"]
    except V.RefusalError as exc:
        res = exc
    return out, a8_path, res


# ------------------------------------------------------------------------------------------------ criteria 1 and 2: A8 export
def test_a8_export_from_s4_pins_freezes_s4_and_validates(tmp_path, monkeypatch):
    """REPRODUCES: the baseline stamps `s3` on an A8 member whose outputs ran on s4."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S4)
    assert not isinstance(res, Exception), res
    assert res["build"] == "s4" and frozen(out / "A8-s1")["build"] == "s4"
    assert P.kv_check_frozen(out / "A8-s1")["build"] == "s4"


def test_a8_export_from_s3_pins_freezes_s3_and_validates(tmp_path, monkeypatch):
    """INVARIANT: an A8 member whose B8-A8 is on the s3 pins is frozen on s3."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S3)
    assert not isinstance(res, Exception), res
    assert res["build"] == "s3" and frozen(out / "A8-s1")["build"] == "s3"
    assert P.kv_check_frozen(out / "A8-s1")["build"] == "s3"


def test_the_build_is_the_only_thing_the_b8_a8_pins_change_in_the_frozen_record(tmp_path, monkeypatch):
    """INVARIANT: same world on s3 pins and on s4 pins -> the frozen records differ in `build` and `b8_sha256` (the B8-A8 file's
    sha) only; same keys, items, inputs, counts, judges, rubric, packet shas."""
    out3, _a, r3 = a8_export(tmp_path / "s3", monkeypatch, S3)
    out4, _b, r4 = a8_export(tmp_path / "s4", monkeypatch, S4)
    assert not isinstance(r3, Exception) and not isinstance(r4, Exception), (r3, r4)
    d3, d4 = frozen(out3 / "A8-s1"), frozen(out4 / "A8-s1")
    assert set(d3) == set(d4)
    assert {k for k in d3 if d3[k] != d4[k]} <= {"build", "b8_sha256"}


# ------------------------------------------------------------------------------------------------ criterion 3: no / several matches
@pytest.mark.parametrize("gitlinks", [UNKNOWN, MIXED, {}, dict(mlx_vlm=S4["mlx_vlm"])], ids=["unknown", "mixed-builds", "empty", "one-pin"])
def test_a8_export_refuses_gitlinks_matching_no_kv_build(tmp_path, monkeypatch, gitlinks):
    """REPRODUCES: the baseline freezes any A8 member as s3 whatever the gitlinks. Nothing is frozen; the refusal names the gitlinks."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, gitlinks)
    assert isinstance(res, V.RefusalError), "export did not refuse"
    assert not (out / "A8-s1").exists() and not (out / ".A8-s1.partial").exists()
    assert "gitlink" in str(res).lower()
    for pin in gitlinks.values():
        assert pin in str(res)


def test_a8_export_refuses_gitlinks_matching_two_kv_builds(tmp_path, monkeypatch):
    """NEW: two builds pinning the same (mlx_vlm, mlx_serve) -> ambiguous -> refuse (the s4 pins made equal to s3's)."""
    monkeypatch.setitem(PL.EXPECTED_BUILDS, "s4", dict(PL.EXPECTED_BUILDS["s4"], **S3))
    out, _a8, res = a8_export(tmp_path, monkeypatch, S3)
    assert isinstance(res, V.RefusalError), "export did not refuse an ambiguous match"
    assert not (out / "A8-s1").exists() and not (out / ".A8-s1.partial").exists()
    assert "gitlink" in str(res).lower()


@pytest.mark.parametrize("gitlinks", [UNKNOWN, MIXED], ids=["unknown", "mixed-builds"])
def test_validation_refuses_a_member_whose_b8_a8_gitlinks_match_no_kv_build(tmp_path, monkeypatch, gitlinks):
    """REPRODUCES: the baseline validates the member whatever B8-A8 says. The B8-A8 beside the panel is changed and the member's
    recorded `b8_sha256` follows it, so the only thing wrong is the gitlinks."""
    out, a8_path, res = a8_export(tmp_path, monkeypatch, S3)
    assert not isinstance(res, Exception), res
    P.kv_check_frozen(out / "A8-s1")                                    # valid before the change
    new_sha = set_gitlinks(a8_path, gitlinks)
    rewrite_frozen(out / "A8-s1", b8_sha256=new_sha)
    with pytest.raises(V.RefusalError):
        P.kv_check_frozen(out / "A8-s1")


# ------------------------------------------------------------------------------------------------ criterion 4: build vs derived build
def test_validation_refuses_an_s3_label_on_an_s4_a8_member(tmp_path, monkeypatch):
    """REPRODUCES: the baseline accepts exactly `s3`, so the false label is accepted."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S4)
    assert not isinstance(res, Exception), res
    rewrite_frozen(out / "A8-s1", build="s3")
    with pytest.raises(V.RefusalError):
        P.kv_check_frozen(out / "A8-s1")


def test_validation_refuses_an_s4_label_on_an_s3_a8_member(tmp_path, monkeypatch):
    """INVARIANT: the label must be the member's own build in both directions."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S3)
    assert not isinstance(res, Exception), res
    rewrite_frozen(out / "A8-s1", build="s4")
    with pytest.raises(V.RefusalError):
        P.kv_check_frozen(out / "A8-s1")


@pytest.mark.parametrize("label", ["s2", "s9", "", None, 4, ["s4"], KeyError], ids=["s2", "s9", "empty", "null", "int", "list", "missing"])
def test_validation_refuses_a_build_that_is_not_the_members(tmp_path, monkeypatch, label):
    """INVARIANT: any other build value (a known but unrelated build, an unknown one, a non-string, absent) refuses. The member is
    exported on s3 so this holds on the baseline too (its export succeeds there)."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S3)
    assert not isinstance(res, Exception), res
    rewrite_frozen(out / "A8-s1", build=label)
    with pytest.raises(V.RefusalError):
        P.kv_check_frozen(out / "A8-s1")


def test_validation_accepts_the_derived_build_not_a_constant(tmp_path, monkeypatch):
    """REPRODUCES: s4 member validated while `p426_panel.KV_PANEL_BUILD` (the old constant, if kept) stays `s3`."""
    out, _a8, res = a8_export(tmp_path, monkeypatch, S4)
    assert not isinstance(res, Exception), res
    monkeypatch.setattr(P, "KV_PANEL_BUILD", "s3", raising=False)
    assert P.kv_check_frozen(out / "A8-s1")["build"] == "s4"


# ------------------------------------------------------------------------------------------------ criterion 5: Wave 1 / A7 stay s3
@pytest.fixture
def panel(tmp_path, monkeypatch):
    return Panel(tmp_path, monkeypatch)


def test_wave1_export_freezes_s3_and_validates(panel):
    """INVARIANT (A2 and A5 through `kv_export`)."""
    done = panel.export()
    for member in ("A2", "A5"):
        assert done[member]["build"] == "s3" and frozen(panel.out / member)["build"] == "s3"
        assert P.kv_check_frozen(panel.out / member)["build"] == "s3"


@pytest.mark.parametrize("member", REAL_MEMBERS)
def test_the_committed_frozen_records_validate_unchanged_in_place(member):
    """INVARIANT: the real records under benchmark/results/m76/panel/ validate, on s3, with no change to them."""
    before = (REAL_PANEL / member / "FROZEN.json").read_bytes()
    assert P.kv_check_frozen(REAL_PANEL / member)["build"] == "s3"
    assert (REAL_PANEL / member / "FROZEN.json").read_bytes() == before


@pytest.mark.parametrize("member", REAL_MEMBERS)
def test_a_committed_member_copy_validates_with_no_b8_a8_anywhere(tmp_path, member):
    """INVARIANT: A1-A5 and A7-* need no B8-A8 (a copy in a directory with none beside it)."""
    shutil.copytree(REAL_PANEL / member, tmp_path / "panel" / member)
    assert not list(tmp_path.glob("B8-A8.json"))
    assert P.kv_check_frozen(tmp_path / "panel" / member)["build"] == "s3"


@pytest.mark.parametrize("member", REFREEZABLE)
@pytest.mark.parametrize("s4_b8_a8_beside", [False, True], ids=["no-b8-a8", "s4-b8-a8-beside"])
def test_refreezing_a_committed_member_reproduces_its_frozen_record_exactly(tmp_path, member, s4_b8_a8_beside):
    """INVARIANT: `kv_freeze` over the committed member's own packets and metadata writes the committed FROZEN.json byte for byte
    (build `s3`), also when an s4 B8-A8 sits beside the panel: only A8 members follow B8-A8."""
    dest = tmp_path / "panel" / member
    # the frozen set precedes every verdict: copy the packets, not the verdicts / failure markers / seals judged afterwards
    shutil.copytree(REAL_PANEL / member, dest, ignore=shutil.ignore_patterns("*.verdict.json", "*.failed.txt"))
    if s4_b8_a8_beside:
        shutil.copy(REAL_PANEL.parent / "B8-A8.json", tmp_path / "B8-A8.json")
        set_gitlinks(tmp_path / "B8-A8.json", S4)
    old = frozen(dest)
    original = (dest / "FROZEN.json").read_bytes()
    (dest / "FROZEN.json").unlink()
    meta = {k: copy.deepcopy(v) for k, v in old.items() if k not in FREEZE_ADDED}
    P.kv_freeze(dest, meta, old["judges"], old["rubric"], single_family=old["single_family"])
    assert (dest / "FROZEN.json").read_bytes() == original
    assert P.kv_check_frozen(dest)["build"] == "s3"


@pytest.mark.parametrize("member", ["A1", "A4", "A7-s1", "A7-s3"])
@pytest.mark.parametrize("label", ["s4", "s2", None, KeyError], ids=["s4", "s2", "null", "missing"])
def test_wave1_and_a7_refuse_any_build_but_s3(tmp_path, member, label):
    """INVARIANT: A1-A5 and A7-* accept `s3` only (their source records predate any other build)."""
    dest = tmp_path / "panel" / member
    shutil.copytree(REAL_PANEL / member, dest)
    rewrite_frozen(dest, build=label)
    with pytest.raises(V.RefusalError):
        P.kv_check_frozen(dest)
