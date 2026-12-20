"""Checker delivery 4: the designer's rule (a) (recorded-broken exports) and (b) (smoke tg coverage). Harness: `Rig`."""
import json
from types import SimpleNamespace

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL
TG = "opencode_transcripts/M"


def _report(rig):
    return S.cmd_report(SimpleNamespace(out_dir=str(rig.out)))


def _break(tmp_path):
    d = tmp_path / "wd" / TG
    (d / "python__empty.json").write_text("")
    (d / "python__cut.json").write_text(json.dumps(T.export_doc("ses_cut"))[:200])
    (d / "rust__reshaped.json").write_text(json.dumps({"info": {}}))


def test_delivery3_finding1_reshaped_file_is_now_listed(tmp_path, monkeypatch):
    """[INVARIANT] re-check of delivery 3 finding 1 on candidate 4: a parseable non-v2 file named like an export is in
    the outputs (broken_sessions), not dropped; the run is not ERROR."""
    rig = T.Rig(tmp_path, monkeypatch)
    _break(tmp_path)
    assert rig.run() == S.EXIT_OK
    scan = rig.verdict()["tg"]["scan"]
    names = " ".join(x["path"] for x in scan["broken_sessions"])
    assert scan["broken"] == 3 and "rust__reshaped" in names and "python__empty" in names and "python__cut" in names


def test_broken_exports_stay_in_the_totals_and_report_refuses_if_a_row_is_dropped(tmp_path, monkeypatch):
    """[NEW] one scan row per export plus one per broken file; untouched run reports OK; dropping the broken row refuses."""
    rig = T.Rig(tmp_path, monkeypatch)
    _break(tmp_path)
    assert rig.run() == S.EXIT_OK
    f = rig.out / "tg-scan.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    man = json.loads((rig.out / "manifest.json").read_text())
    assert len(rows) == man["tg"]["exports"] + 3
    assert _report(rig) == S.EXIT_OK
    kept = [r for r in rows if "python__cut" not in r["path"]]
    f.write_text("\n".join(json.dumps(r) for r in kept) + "\n")
    assert _report(rig) == S.EXIT_REFUSED


def test_broken_row_hidden_as_clean_makes_report_refuse(tmp_path, monkeypatch):
    """[NEW] a broken row edited into an ordinary clean row changes the recomputed summary."""
    rig = T.Rig(tmp_path, monkeypatch)
    _break(tmp_path)
    assert rig.run() == S.EXIT_OK
    f = rig.out / "tg-scan.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    for r in rows:
        if "python__empty" in r["path"]:
            r.pop("broken", None)
            r["readout"] = "none observed in the export"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert _report(rig) == S.EXIT_REFUSED


def test_os_error_on_read_stays_error(tmp_path, monkeypatch):
    """[INVARIANT] an OSError on read (here: a file with mode 000) is an instrument problem: ERROR."""
    import os
    rig = T.Rig(tmp_path, monkeypatch)
    f = tmp_path / "wd" / TG / "python__locked.json"
    f.write_text("{}")
    os.chmod(f, 0)
    try:
        assert rig.run() == S.EXIT_REFUSED
    finally:
        os.chmod(f, 0o600)
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_empty_evidence_blob_is_broken_missing_blob_is_error(tmp_path, monkeypatch):
    """[NEW] evidence: an empty blob is broken (listed); a missing blob stays ERROR."""
    rig = T.Rig(tmp_path, monkeypatch)
    ev = [("refs/heads/evidence:opencode_transcripts/M/java__e1.json", T.export_doc("ses_ev1")),
          ("refs/heads/evidence:opencode_transcripts/M/java__empty.json",
           S.ExportReadError("JSONDecodeError: empty", broken=True))]
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: ev)
    assert rig.run() == S.EXIT_OK
    assert rig.verdict()["tg"]["scan"]["broken"] == 1
    tmp2 = tmp_path / "second"
    tmp2.mkdir()
    rig2 = T.Rig(tmp2, monkeypatch)
    ev2 = [ev[0], ("refs/heads/evidence:opencode_transcripts/M/java__gone.json",
                   S.ExportReadError("git cat-file: the blob is missing"))]
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: ev2)
    assert rig2.run() == S.EXIT_REFUSED
    assert rig2.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_every_export_reshaped_is_error_not_a_clean_pass(tmp_path, monkeypatch):
    """[NEW] a systematic format change (every file parses but is not v2) must not turn into a quiet PASS: all broken,
    no eligible export -> ERROR."""
    rig = T.Rig(tmp_path, monkeypatch)
    for f in (tmp_path / "wd" / TG).glob("*.json"):
        f.write_text(json.dumps({"info": {}}))
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
        ("refs/heads/evidence:opencode_transcripts/M/java__e1.json", S.ExportReadError("x", broken=True))])
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_smoke_and_partial_runs_with_broken_exports_report_ok(tmp_path, monkeypatch):
    """[NEW] (b): smoke tg scan covers what it samples; `report` accepts the untouched smoke and partial runs."""
    for i, kw in enumerate(({"limit": 2, "no_anchor": True}, {"corpora": "text,tg"}, {"limit": 3, "no_anchor": True,
                                                                                      "corpora": "tg"})):
        sub = tmp_path / f"r{i}"
        sub.mkdir()
        rig = T.Rig(sub, monkeypatch, **kw)
        _break(sub)
        assert rig.run() == S.EXIT_PARTIAL, kw
        assert _report(rig) == S.EXIT_OK, kw
        rows = [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]
        man = json.loads((rig.out / "manifest.json").read_text())
        sampled = {e["session"] for e in man["tg"]["sample"]}
        assert sampled <= {r["session"] for r in rows}, kw


def test_broken_exports_are_not_sampled_and_never_counted_as_bodies(tmp_path, monkeypatch):
    """[INVARIANT] the sample (60 eligible) never contains a broken export; tg stays 180 expected / 360 records."""
    rig = T.Rig(tmp_path, monkeypatch)
    _break(tmp_path)
    assert rig.run() == S.EXIT_OK
    c = rig.verdict()["models"][MODEL]["counts"]["tg"]
    assert c["expected"] == 180 and c["records"] == 360
