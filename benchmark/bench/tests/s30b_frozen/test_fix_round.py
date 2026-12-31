"""S30-P5 fix round: the default B8-A8 lookup of an A8 member is independent of how the member directory is spelled, and the
B8-A8 binding (absent / explicit path / different record) behaves as the spec's validation contract says.

Classes: REPRODUCES = fails on the first candidate for the adopted defect (a bare relative member directory); INVARIANT =
behaviour that must hold on every candidate.
"""
from __future__ import annotations

import shutil

import pytest

from bench import p426_panel as P
from bench import p426_verify as V
from bench.tests.s30b_frozen.test_member_build import S3, S4, a8_export, set_gitlinks


def exported(tmp_path, monkeypatch, gitlinks=S4):
    out, a8_path, res = a8_export(tmp_path, monkeypatch, gitlinks)
    assert not isinstance(res, Exception), res
    return out, a8_path


# ------------------------------------------------------------------------------------------------ (a) the spelling of the directory
def test_a_bare_relative_member_directory_finds_the_b8_a8_beside_the_panel_root(tmp_path, monkeypatch):
    """REPRODUCES: `A8-s1` with the working directory inside the panel root (`Path('A8-s1').parent.parent` is `.`, not the
    panel root's parent)."""
    out, _a8 = exported(tmp_path, monkeypatch)
    monkeypatch.chdir(out)
    assert P.kv_check_frozen("A8-s1")["build"] == "s4"


def test_a_dot_relative_member_directory_finds_the_b8_a8_beside_the_panel_root(tmp_path, monkeypatch):
    """REPRODUCES: `./A8-s1` from inside the panel root."""
    out, _a8 = exported(tmp_path, monkeypatch)
    monkeypatch.chdir(out)
    assert P.kv_check_frozen("./A8-s1")["build"] == "s4"


@pytest.mark.parametrize("where, spelling", [("root", "panel/A8-s1"), ("root", "./panel/A8-s1"), ("panel", "../panel/A8-s1")],
                         ids=["from-parent", "dot-from-parent", "dotdot-from-panel"])
def test_other_relative_spellings_find_the_same_b8_a8(tmp_path, monkeypatch, where, spelling):
    """INVARIANT: from the panel root's parent (and via `..`), the relative path finds the same B8-A8."""
    out, _a8 = exported(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path if where == "root" else out)
    assert P.kv_check_frozen(spelling)["build"] == "s4"


def test_a_symlinked_member_directory_still_finds_a_b8_a8_beside_the_real_panel_root(tmp_path, monkeypatch):
    """INVARIANT: the lookup is relative to the directory's real location (stated by `resolve()`); a link elsewhere validates."""
    out, _a8 = exported(tmp_path, monkeypatch)
    (tmp_path / "links").mkdir()
    (tmp_path / "links" / "A8-s1").symlink_to(out / "A8-s1", target_is_directory=True)
    assert P.kv_check_frozen(tmp_path / "links" / "A8-s1")["build"] == "s4"


def test_the_relative_lookup_is_still_bound_by_sha(tmp_path, monkeypatch):
    """INVARIANT: a bare relative directory does not loosen the binding: a different B8-A8 beside the panel refuses."""
    out, a8_path = exported(tmp_path, monkeypatch)
    set_gitlinks(a8_path, S3)                                          # another record (other bytes) in the same place
    monkeypatch.chdir(out)
    with pytest.raises(V.RefusalError, match="is not the record"):
        P.kv_check_frozen("A8-s1")


# ------------------------------------------------------------------------------------------------ (b) absent / explicit / different
def test_an_a8_member_without_its_b8_a8_beside_the_panel_root_refuses(tmp_path, monkeypatch):
    """INVARIANT: no B8-A8 -> no derivable build -> refuse, naming the missing record."""
    out, a8_path = exported(tmp_path, monkeypatch)
    a8_path.unlink()
    with pytest.raises(V.RefusalError, match="missing or unreadable"):
        P.kv_check_frozen(out / "A8-s1")


def test_an_explicit_b8_a8_path_elsewhere_validates(tmp_path, monkeypatch):
    """INVARIANT: the record the member is bound to may be stored anywhere when its path is given."""
    out, a8_path = exported(tmp_path, monkeypatch)
    elsewhere = tmp_path / "elsewhere" / "record.json"
    elsewhere.parent.mkdir()
    shutil.move(a8_path, elsewhere)
    with pytest.raises(V.RefusalError, match="missing or unreadable"):
        P.kv_check_frozen(out / "A8-s1")                               # the default place is empty now
    assert P.kv_check_frozen(out / "A8-s1", b8_a8_path=elsewhere)["build"] == "s4"


def test_an_explicit_path_to_a_different_record_refuses(tmp_path, monkeypatch):
    """INVARIANT: an explicit B8-A8 whose sha is not FROZEN's `b8_sha256` refuses (even when its gitlinks match a KV build)."""
    out, a8_path = exported(tmp_path, monkeypatch)
    other = tmp_path / "other.json"
    shutil.copy(a8_path, other)
    set_gitlinks(other, S3)
    with pytest.raises(V.RefusalError, match="is not the record"):
        P.kv_check_frozen(out / "A8-s1", b8_a8_path=other)
    assert P.kv_check_frozen(out / "A8-s1", b8_a8_path=a8_path)["build"] == "s4"      # the bound record still validates


def test_an_explicit_path_to_a_missing_file_refuses(tmp_path, monkeypatch):
    """INVARIANT: an explicit path that does not exist refuses, never falling back to the default place."""
    out, _a8 = exported(tmp_path, monkeypatch)
    with pytest.raises(V.RefusalError, match="missing or unreadable"):
        P.kv_check_frozen(out / "A8-s1", b8_a8_path=tmp_path / "nowhere.json")
