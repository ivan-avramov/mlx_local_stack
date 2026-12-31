"""Checker delivery 5: panel round 3 fixes (1) unreadable directory, (2) non-syntax decoder ValueError. Harness: `Rig`."""
import json
import os
from types import SimpleNamespace

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL
TG = "opencode_transcripts"


def _report(rig):
    return S.cmd_report(SimpleNamespace(out_dir=str(rig.out)))


def test_defect_unreadable_directory_under_transcripts_is_a_scan_error(tmp_path, monkeypatch):
    """[DEFECT, fix 1] a directory holding exports that cannot be listed must not vanish: ERROR (exit 2), the verdict
    written, and the directory named in the tg scan."""
    rig = T.Rig(tmp_path, monkeypatch)
    d = tmp_path / "wd" / TG / "locked"
    d.mkdir()
    (d / "python__hidden.json").write_text(json.dumps(T.export_doc("ses_hidden")))
    os.chmod(d, 0)
    try:
        rc = rig.run()
        assert rc == S.EXIT_REFUSED
        assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"
        assert "locked" in (rig.out / "tg-scan.jsonl").read_text()
        os.chmod(d, 0o700)
        assert _report(rig) == S.EXIT_OK            # the untouched ERROR run still regenerates
    finally:
        os.chmod(d, 0o700)


def test_defect_non_syntax_decoder_valueerror_is_a_scan_error_not_broken(tmp_path, monkeypatch):
    """[DEFECT, fix 2] a JSON file whose parse raises a ValueError that is not a syntax / UTF-8 failure (CPython's
    integer-digit limit) is an instrument problem: ERROR, not recorded-broken."""
    rig = T.Rig(tmp_path, monkeypatch)
    (tmp_path / "wd" / TG / "M" / "python__bigint.json").write_text('{"n": ' + "1" * 6000 + "}")
    rc = rig.run()
    assert rc == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"
    assert rig.verdict()["tg"]["scan"]["broken"] == 0


def test_syntax_and_utf8_failures_remain_broken_not_error(tmp_path, monkeypatch):
    """[INVARIANT] rule (a) kept: invalid JSON syntax and invalid UTF-8 are recorded-broken (exit 0)."""
    rig = T.Rig(tmp_path, monkeypatch)
    d = tmp_path / "wd" / TG / "M"
    (d / "python__syntax.json").write_text("{not json")
    (d / "python__utf8.json").write_bytes(b'{"a": "\xff\xfe"}')
    (d / "python__empty.json").write_text("")
    assert rig.run() == S.EXIT_OK
    assert rig.verdict()["tg"]["scan"]["broken"] == 3
    assert _report(rig) == S.EXIT_OK


def test_readable_nested_directories_are_still_walked(tmp_path, monkeypatch):
    """[INVARIANT] the onerror hook does not disturb ordinary nested directories (no ERROR, exports found)."""
    rig = T.Rig(tmp_path, monkeypatch)
    d = tmp_path / "wd" / TG / "deep" / "er"
    d.mkdir(parents=True)
    (d / "python__nested.json").write_text(json.dumps(T.export_doc("ses_nested")))
    assert rig.run() == S.EXIT_OK
    man = json.loads((rig.out / "manifest.json").read_text())
    assert man["tg"]["exports"] >= 61
