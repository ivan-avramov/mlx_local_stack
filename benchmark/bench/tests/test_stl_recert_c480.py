"""C480: a recorded-broken export is recovered for the transcript scan from its session's own event stream."""
import json

from bench import stl_recert as S
from bench.tests import test_stl_recert as T
from bench.tests.test_stl_recert_fix2 import EXPORTS, report


def _events(*parts):
    return "".join(json.dumps({"type": t, "part": p}) + "\n" for t, p in parts)


TOOL = ("tool_use", {"type": "tool", "tool": "read",
                     "state": {"status": "completed", "input": {"path": "a.py"}, "output": "x = '<|im_end|>'"}})
TEXT = ("text", {"type": "text", "text": "I'll implement it."})


def test_broken_export_recovered_from_its_event_stream(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    (EXPORTS(tmp_path) / "python__cut.json").write_text('{"info": {"id": "x"}, "mess')
    (EXPORTS(tmp_path) / "python__cut.events.jsonl").write_text(_events(TEXT, TOOL) + "not json\n")
    assert rig.run() == S.EXIT_OK
    sc = rig.verdict()["tg"]["scan"]
    assert sc["recovered"] == 1 and sc["broken"] == 0 and sc["errors"] == 0
    row = [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()
           if "python__cut" in x][0]
    assert row["recovered_from"] == "events.jsonl" and row["reasoning_recorded"] is False
    assert row["readout"] == "observed transcript literals" and row["spellings"] == {"<|im_end|>": 1}
    assert row["events_unparsed_lines"] == 1
    assert report(rig) == S.EXIT_OK


def test_broken_export_without_an_event_stream_stays_listed_broken(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    (EXPORTS(tmp_path) / "go__empty.json").write_text("")
    assert rig.run() == S.EXIT_OK
    sc = rig.verdict()["tg"]["scan"]
    assert sc["broken"] == 1 and sc["recovered"] == 0
    assert "no event stream" in sc["broken_sessions"][0]["recovery"]


def test_broken_evidence_blob_recovered_from_its_event_blob(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
        (f"{ref}:opencode_transcripts/M/java__e1.json", T.export_doc("ses_ev1")),
        (f"{ref}:opencode_transcripts/M/java__empty.json", S.ExportReadError("JSONDecodeError: empty", broken=True))])
    seen = []

    def fake_blob(repo, spec):
        seen.append(spec)
        return _events(TEXT).encode() if spec.endswith("java__empty.events.jsonl") else None
    monkeypatch.setattr(S, "read_git_blob", fake_blob)
    assert rig.run() == S.EXIT_OK
    sc = rig.verdict()["tg"]["scan"]
    assert sc["recovered"] == 1 and sc["broken"] == 0
    assert seen == ["refs/heads/evidence:opencode_transcripts/M/java__empty.events.jsonl"]


def test_event_strings_cover_text_tool_inputs_outputs():
    got = S.event_stream_strings(_events(TEXT, TOOL, ("error", {"message": "Transport closed"})))
    fields = {f for f, _ in got["strings"]}
    assert ("assistant", "I'll implement it.") in got["strings"]
    assert ("tool.result", "x = '<|im_end|>'") in got["strings"]
    assert "tool.input.path" in fields and "tool.name" in fields
    assert got["unparsed"] == 0
    assert ("session.error", "Transport closed") not in got["strings"]  # an error event carries "error", not "part"
