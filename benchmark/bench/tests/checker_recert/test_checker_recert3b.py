"""Checker delivery 3: observations on new paths (tagged in each docstring)."""
import json

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL


def test_a_parseable_non_v2_file_with_an_export_name_is_listed_somewhere(tmp_path, monkeypatch):
    """[DEFECT, minor; judgement call 1 judged] a parseable file named like an export (`lang__item.json`) but not v2 is
    skipped (accepted: not an export), yet a truncated / reshaped real export would vanish from the scan coverage with no
    trace. Expect its name in manifest / verdict / readout / tg-scan."""
    rig = T.Rig(tmp_path, monkeypatch)
    (tmp_path / "wd" / "opencode_transcripts" / "M" / "python__reshaped.json").write_text(json.dumps({"info": {}}))
    assert rig.run() == S.EXIT_OK
    out = " ".join((rig.out / n).read_text() for n in ("manifest.json", "verdict.json", "RECERT.md", "tg-scan.jsonl"))
    assert "python__reshaped" in out


def _single_turn(doc):
    doc["messages"] = doc["messages"][:2] + [{"type": "idle"}]
    return doc


def test_same_as_slots_are_counted_and_a_failure_fails_both_slots(tmp_path, monkeypatch):
    """[NEW] fix 1: single-assistant-turn exports make `final` byte-identical to `first` (`same_as`); the tg total stays
    60 x 3 with 360 records, and an r1 difference on that shared body is a FAIL on both slots."""
    rig = T.Rig(tmp_path, monkeypatch)
    for f in (tmp_path / "wd" / "opencode_transcripts" / "M").glob("*.json"):
        f.write_text(json.dumps(_single_turn(json.loads(f.read_text()))))
    rig.r1_differs = "fix the bug"
    rc = rig.run()
    v = rig.verdict()["models"][MODEL]
    assert v["counts"]["tg"]["expected"] == 180 and v["counts"]["tg"]["records"] == 360
    fails = [x for x in v["listings"]["fail"] if x["corpus"] == "tg"]
    kinds = {x["kind"].rsplit(":", 1)[1] for x in fails}
    assert rc == S.EXIT_FAIL and v["verdict"] == "FAIL" and {"first", "final"} <= kinds
