"""Checker delivery 7: re-check of the C480 fix (delivery 6 findings). Reuses delivery 6's helpers."""
import json

from bench import stl_recert as S
from bench.tests import test_stl_recert as T
from bench.tests.checker_recert.test_checker_recert6 import OPEN, _broken, _ev, _report, _row, text, tool

MODEL = T.MODEL


def test_recovered_clean_row_reads_distinct_from_a_clean_export_and_is_counted_once(tmp_path, monkeypatch):
    """[NEW] a recovered row with nothing found has its own readout, is `recovered` (not broken / observed / error), and
    editing the readout back to the clean-export text makes report refuse."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("hello"), tool(output="fine")))
    assert rig.run() == S.EXIT_OK
    r = _row(rig)
    assert r["readout"] != "none observed in the export" and "recovered event stream" in r["readout"]
    sc = rig.verdict()["tg"]["scan"]
    assert sc["recovered"] == 1 and sc["broken"] == 0 and sc["errors"] == 0
    assert _report(rig) == S.EXIT_OK
    f = rig.out / "tg-scan.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    for x in rows:
        if "python__broken" in x["path"]:
            x["readout"] = "none observed in the export"
    f.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    assert _report(rig) == S.EXIT_REFUSED


def test_stream_with_only_step_events_stays_broken_with_the_reason(tmp_path, monkeypatch):
    """[NEW] valid JSON lines that carry no transcript string are not a recovery."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev({"type": "step_start", "part": {"type": "step-start"}}, {"type": "step_finish", "part": {}}))
    assert rig.run() == S.EXIT_OK
    r = _row(rig)
    assert r.get("recovered_from") is None and "no recoverable string" in r["recovery"]


def test_structured_error_event_is_walked(tmp_path, monkeypatch):
    """[NEW] dict-shaped `error` payloads are scanned (keys and values)."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("x"), {"type": "error", "error": {"name": "E", "data": {"message": f"m {OPEN}"}}}))
    assert rig.run() == S.EXIT_OK
    assert _row(rig)["readout"] == "observed transcript literals"


def test_partially_unparseable_stream_lists_its_unparsed_line_count(tmp_path, monkeypatch):
    """[NEW] recovery from a stream with unparseable lines keeps the count visible in the summary."""
    rig = T.Rig(tmp_path, monkeypatch)
    _broken(tmp_path, _ev(text("hello")) + "garbage\ngarbage\n")
    assert rig.run() == S.EXIT_OK
    rec = rig.verdict()["tg"]["scan"]["recovered_sessions"]
    assert len(rec) == 1 and rec[0]["events_unparsed_lines"] == 2
