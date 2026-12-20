"""Designer fixes after fix round 2 (L65): recorded-broken exports are listed, not ERROR; a smoke scans its sample."""
import json
import os

import pytest

from bench import stl_recert as S
from bench.tests import test_stl_recert as T
from bench.tests.test_stl_recert_fix2 import EXPORTS, report


def test_recorded_broken_export_is_listed_not_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    (EXPORTS(tmp_path) / "python__truncated.json").write_text('{"info": {"id": "x"}, "messages": [{"te')
    (EXPORTS(tmp_path) / "go__empty.json").write_text("")
    assert rig.run() == S.EXIT_OK
    sc = rig.verdict()["tg"]["scan"]
    assert sc["errors"] == 0 and sc["broken"] == 2
    assert sorted(p["path"].rsplit("/", 1)[-1] for p in sc["broken_sessions"]) == ["go__empty.json",
                                                                                   "python__truncated.json"]
    assert report(rig) == S.EXIT_OK


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads unreadable files")
def test_unreadable_export_file_is_still_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    f = EXPORTS(tmp_path) / "python__locked.json"
    f.write_text(json.dumps(T.export_doc("ses_locked")))
    f.chmod(0)
    try:
        assert rig.run() == S.EXIT_REFUSED
        assert rig.verdict()["tg"]["scan"]["errors"] == 1
    finally:
        f.chmod(0o644)


def test_broken_evidence_blob_is_listed_missing_blob_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
        (f"{ref}:opencode_transcripts/M/java__e1.json", T.export_doc("ses_ev1")),
        (f"{ref}:opencode_transcripts/M/java__empty.json", S.ExportReadError("JSONDecodeError: empty", broken=True))])
    assert rig.run() == S.EXIT_OK
    assert rig.verdict()["tg"]["scan"]["broken"] == 1


def test_smoke_scan_covers_its_sample():
    ex = [{"session": f"s{i}"} for i in range(50)]
    sample = [ex[3], ex[17], ex[41]]
    got = S.limit_tg_scan(ex, sample, 2)
    sessions = {e["session"] for e in got}
    assert {"s3", "s17", "s41"} <= sessions and len(got) <= 5
    assert S.limit_tg_scan(ex, sample, None) == ex


def test_parseable_non_v2_file_named_like_an_export_is_listed(tmp_path, monkeypatch):
    """Checker delivery 3 finding 1: never dropped without a trace; listed and counted with the broken exports."""
    rig = T.Rig(tmp_path, monkeypatch)
    (EXPORTS(tmp_path) / "python__reshaped.json").write_text(json.dumps({"something": "else"}))
    assert rig.run() == S.EXIT_OK
    sc = rig.verdict()["tg"]["scan"]
    assert sc["broken"] == 1 and "python__reshaped.json" in sc["broken_sessions"][0]["path"]
    assert "not an opencode v2 export" in sc["broken_sessions"][0]["broken"]
    assert report(rig) == S.EXIT_OK


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads unreadable directories")
def test_unreadable_directory_is_a_scan_error_never_skipped(tmp_path):
    """Sol round 3 blocker: os.walk skips an unreadable directory silently; it is a scan error naming the directory."""
    root = tmp_path / "wd" / "opencode_transcripts"
    (root / "A").mkdir(parents=True)
    (root / "A" / "rust__ok.json").write_text(json.dumps(T.export_doc("ses_a")))
    locked = root / "B"
    locked.mkdir()
    (locked / "rust__hidden.json").write_text(json.dumps(T.export_doc("ses_b")))
    locked.chmod(0)
    try:
        got = S.discover_workdir_exports(tmp_path / "wd")
    finally:
        locked.chmod(0o755)
    errs = [(p, d) for p, d in got if isinstance(d, S.ExportReadError)]
    assert len(errs) == 1 and not errs[0][1].broken and str(errs[0][0]).endswith("/B")


def test_a_non_syntax_decoder_failure_is_a_scan_error_not_broken(tmp_path):
    """Sol round 3 major: only JSON syntax / UTF-8 failures mean the recorded export is broken; another ValueError
    (e.g. CPython's integer-digit limit on a valid export) is a scan error."""
    root = tmp_path / "wd" / "opencode_transcripts" / "M"
    root.mkdir(parents=True)
    doc = T.export_doc("ses_big")
    text = json.dumps(doc)[:-1] + ', "n": ' + "9" * 5000 + "}"
    (root / "python__big.json").write_text(text)
    (root / "python__syntax.json").write_text("{bad")
    got = dict((p.name, d) for p, d in S.discover_workdir_exports(tmp_path / "wd"))
    assert isinstance(got["python__big.json"], S.ExportReadError) and not got["python__big.json"].broken
    assert got["python__syntax.json"].broken
