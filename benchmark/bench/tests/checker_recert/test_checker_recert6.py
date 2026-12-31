"""Checker delivery 6 (C480): recorded-broken exports recovered from their event streams. Harness: `Rig`."""
import json
from types import SimpleNamespace

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL
TG = "opencode_transcripts/M"
OPEN = "<|im_start|>"
SECRET = "ZZ-TRANSCRIPT-SECRET-TEXT"


def _ev(*events):
    return "\n".join(json.dumps(e) for e in events) + "\n"


def tool(output=None, error=None, status="completed", inp=None, name="shell"):
    st = {"status": status, "input": inp or {"command": "ls"}}
    if output is not None:
        st["output"] = output
    if error is not None:
        st["error"] = error
    return {"type": "tool_use", "part": {"type": "tool", "tool": name, "state": st}}


def text(t):
    return {"type": "text", "part": {"type": "text", "text": t}}


def _broken(tmp_path, stream, name="python__broken", empty=True):
    d = tmp_path / "wd" / TG
    (d / f"{name}.json").write_text("" if empty else "{not json")
    if stream is not None:
        (d / f"{name}.events.jsonl").write_text(stream)


def _report(rig):
    return S.cmd_report(SimpleNamespace(out_dir=str(rig.out)))


def _rows(rig):
    return [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]


def _row(rig, name="python__broken"):
    return next(r for r in _rows(rig) if name in r["path"])


def test_recovered_literal_is_observed_labelled_and_counted_recovered_not_broken(tmp_path, monkeypatch):
    """[NEW] a literal in a tool result of the stream is observed; the row carries its label; counts: recovered 1,
    broken 0; the run is exit 0; report accepts it."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("hello"), tool(output=f"line {OPEN}")))
    assert rig.run() == S.EXIT_OK
    r = _row(rig)
    assert r["readout"] == "observed transcript literals" and r["recovered_from"] == "events.jsonl"
    assert r["reasoning_recorded"] is False and OPEN in r["spellings"]
    sc = rig.verdict()["tg"]["scan"]
    assert sc["recovered"] == 1 and sc["broken"] == 0
    assert "reasoning not recorded" in (rig.out / "RECERT.md").read_text()
    assert _report(rig) == S.EXIT_OK


def test_no_transcript_string_reaches_the_committed_records(tmp_path, monkeypatch):
    """[NEW] the distinctive text of the stream appears in no output file (only the spellings found)."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text(f"say {SECRET}"), tool(output=f"{SECRET} {OPEN}", inp={"command": f"echo {SECRET}"})))
    assert rig.run() == S.EXIT_OK
    for f in rig.out.iterdir():
        if f.is_file():
            assert SECRET not in f.read_text(), f.name
    assert SECRET not in json.dumps(json.loads((rig.out / "manifest.json").read_text()))


def test_export_without_a_stream_stays_listed_broken_with_the_reason(tmp_path, monkeypatch):
    """[NEW]"""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, None)
    assert rig.run() == S.EXIT_OK
    r = _row(rig)
    assert r["readout"] == S.TG_SCAN_BROKEN and r.get("recovered_from") is None and r["recovery"]
    sc = rig.verdict()["tg"]["scan"]
    assert sc["broken"] == 1 and sc["recovered"] == 0


def test_defect_garbage_or_empty_stream_is_not_a_clean_recovery(tmp_path, monkeypatch):
    """[DEFECT] a stream that yields no transcript string (empty file, or every line unparseable) recovered nothing;
    it must stay listed broken, not become 'none observed in the export' labelled recovered."""
    for i, stream in enumerate(("", "not json at all\nstill not json\n")):
        sub = tmp_path / f"r{i}"
        sub.mkdir()
        rig = T.Rig(sub, monkeypatch)
        _broken(sub, stream)
        assert rig.run() == S.EXIT_OK
        r = _row(rig)
        assert r.get("recovered_from") is None, f"stream {stream!r} counted as recovered: {r['readout']}"


def test_defect_failed_tool_error_text_is_scanned(tmp_path, monkeypatch):
    """[DEFECT] a tool that failed carries its message in `state.error` (the v2 export reconstruction reads it as the
    tool result); a literal there must be observed."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("x"), tool(error=f"failed: {OPEN}", status="error")))
    assert rig.run() == S.EXIT_OK
    assert _row(rig)["readout"] == "observed transcript literals"


def test_defect_session_error_event_text_is_scanned(tmp_path, monkeypatch):
    """[DEFECT, minor] the stream's top-level `error` event carries model/transport text; a literal there is part of
    the transcript the scan is meant to list."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("x"), {"type": "error", "error": f"boom {OPEN}"}))
    assert rig.run() == S.EXIT_OK
    assert _row(rig)["readout"] == "observed transcript literals"


def test_tampered_recovered_rows_make_report_refuse(tmp_path, monkeypatch):
    """[NEW] hiding the literal, or dropping the label, of a recovered row changes the recomputed summary."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(tool(output=f"line {OPEN}")))
    assert rig.run() == S.EXIT_OK
    f = rig.out / "tg-scan.jsonl"
    orig = f.read_text()
    for edit in ("hide", "unlabel"):
        rows = [json.loads(x) for x in orig.splitlines()]
        for r in rows:
            if "python__broken" in r["path"]:
                if edit == "hide":
                    r["readout"], r["spellings"], r["fields"] = "none observed in the export", {}, {}
                else:
                    r.pop("recovered_from")
        f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        assert _report(rig) == S.EXIT_REFUSED, edit
    f.write_text(orig)
    assert _report(rig) == S.EXIT_OK


def test_recovery_in_smoke_and_partial_runs_reports_ok(tmp_path, monkeypatch):
    """[NEW]"""
    for i, kw in enumerate(({"limit": 2, "no_anchor": True}, {"corpora": "text,tg"})):
        sub = tmp_path / f"r{i}"
        sub.mkdir()
        rig = T.Rig(sub, monkeypatch, **kw)
        _broken(sub, _ev(tool(output=f"line {OPEN}")))
        assert rig.run() == S.EXIT_PARTIAL, kw
        assert _report(rig) == S.EXIT_OK, kw


def test_evidence_blob_recovery_uses_the_sibling_stream_and_keeps_the_label(tmp_path, monkeypatch):
    """[NEW] a broken evidence blob is recovered from `<ref>:<path>.events.jsonl` via git; nothing read -> still broken."""
    rig = T.Rig(tmp_path, monkeypatch)
    ev = [("refs/heads/evidence:opencode_transcripts/M/java__e1.json", T.export_doc("ses_ev1")),
          ("refs/heads/evidence:opencode_transcripts/M/java__cut.json", S.ExportReadError("JSONDecodeError", broken=True)),
          ("refs/heads/evidence:opencode_transcripts/M/java__nostream.json", S.ExportReadError("x", broken=True))]
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: ev)
    asked = []

    def blob(repo, spec):
        asked.append(spec)
        return _ev(tool(output=f"x {OPEN}")).encode() if "java__cut" in spec else None
    monkeypatch.setattr(S, "read_git_blob", blob)
    assert rig.run() == S.EXIT_OK
    assert "refs/heads/evidence:opencode_transcripts/M/java__cut.events.jsonl" in asked
    sc = rig.verdict()["tg"]["scan"]
    assert sc["recovered"] == 1 and sc["broken"] == 1
    assert _report(rig) == S.EXIT_OK


def test_a_scan_error_is_never_classed_recovered(tmp_path, monkeypatch):
    """[INVARIANT] a non-syntax decoder failure (instrument problem) stays ERROR even when a stream sits beside it."""
    rig = T.Rig(tmp_path, monkeypatch)
    d = tmp_path / "wd" / TG
    (d / "python__bigint.json").write_text('{"n": ' + "1" * 6000 + "}")
    (d / "python__bigint.events.jsonl").write_text(_ev(text("ok")))
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["tg"]["scan"]["recovered"] == 0


def test_real_stream_shape_is_recovered_in_full():
    """[NEW] the committed-shape fixture of a real stream: text event, tool_use with state.input / output."""
    stream = _ev({"type": "step_start", "part": {"type": "step-start"}},
                 {"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {
                     "status": "completed", "input": {"path": "a.py"}, "output": "<content>", "title": "t",
                     "metadata": {"content": "dup"}}}},
                 {"type": "text", "part": {"type": "text", "text": "done"}}, {"type": "step_finish", "part": {}})
    r = S.event_stream_strings(stream)
    fields = [f for f, _ in r["strings"]]
    assert ("tool.name", "read") in r["strings"] and ("tool.result", "<content>") in r["strings"]
    assert ("assistant", "done") in r["strings"] and "tool.input.path" in fields and r["unparsed"] == 0
