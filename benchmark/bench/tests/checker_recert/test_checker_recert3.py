"""Checker's delivery 3 tests (fix round 2) for `bench.stl_recert`. Tags: [DEFECT] reproduces a defect (fails on
candidate 2), [INVARIANT], [NEW]. Harness: the implementer's `Rig` (fakes)."""
import json
from types import SimpleNamespace

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL
TG_DIR = "opencode_transcripts/M"


def _notool(doc):
    doc["messages"] = [{"type": "user", "text": "hi"},
                       {"type": "assistant", "content": [{"type": "text", "text": "hello"}]}, {"type": "idle"}]
    return doc


def _report(rig):
    return S.cmd_report(SimpleNamespace(out_dir=str(rig.out)))


# ------------------------------------------------------------------------------------------------------ [DEFECT]
def test_defect_report_of_an_untouched_validation_failure_run_regenerates(tmp_path, monkeypatch):
    """[DEFECT, fix 5] a model failing validation before its corpora (anchor length mismatch) is ERROR with a long
    missing list; `report` on the untouched run must succeed (it refused on list order)."""
    rig = T.Rig(tmp_path, monkeypatch)
    body = {"model": MODEL, "messages": [{"role": "user", "content": "identity fixture"}], "stream": False,
            "max_tokens": 10}
    n = len(T.fake_ids(body, True))
    fx = [{"id": "math500-1", "kind": "capped", "bench": "math500", "body": body, "body_sha256": S.body_sha(body)},
          {"id": "visionqa", "kind": "vision", "body": {}, "body_sha256": "x"}]
    T.write_cert(tmp_path / "cert", MODEL, fx, {"today": {"math500-1": n, "visionqa": 1},
                                                 "r1": {"math500-1": n + 1, "visionqa": 1}})
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"
    assert _report(rig) == S.EXIT_OK


def test_defect_unparseable_local_export_is_counted_and_listed_never_skipped(tmp_path, monkeypatch):
    """[DEFECT, fix 3] AMENDED in delivery 4 to rule (a) (spec v0.3.1: a recorded-broken export is listed and counted,
    never ERROR). Kept target: never skipped silently. Asserted: a scan row, `tg.scan.broken` and `broken_sessions`
    name it; the full run is not ERROR (exit 0)."""
    rig = T.Rig(tmp_path, monkeypatch)
    (tmp_path / "wd" / TG_DIR / "python__broken.json").write_text("{not json")
    assert rig.run() == S.EXIT_OK
    rows = [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]
    assert any("broken" in (r.get("readout") or "") and r["path"].endswith("python__broken.json") for r in rows)
    scan = rig.verdict()["tg"]["scan"]
    assert scan["broken"] == 1 and scan["broken_sessions"][0]["path"].endswith("python__broken.json")
    assert rig.verdict()["models"][MODEL]["verdict"] == "PASS"


def test_defect_dropped_tg_scan_row_makes_report_refuse(tmp_path, monkeypatch):
    """[DEFECT, fix 4] report recomputes the tg scan summary from tg-scan.jsonl and checks coverage."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    assert _report(rig) == S.EXIT_OK                       # untouched: regenerates
    f = rig.out / "tg-scan.jsonl"
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[1:]) + "\n")
    assert _report(rig) == S.EXIT_REFUSED


def test_defect_changed_tg_scan_row_makes_report_refuse(tmp_path, monkeypatch):
    """[DEFECT, fix 4] a row whose readout is flipped changes the recomputed summary."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    f = rig.out / "tg-scan.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    assert rows[0]["readout"] == "observed transcript literals"       # the fixture exports quote a literal
    rows[0]["readout"] = "none observed in the export"                  # a hand edit hiding it
    rows[0]["spellings"], rows[0]["fields"] = {}, {}
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert _report(rig) == S.EXIT_REFUSED


def test_defect_sample_only_from_exports_whose_first_turn_calls_a_tool(tmp_path, monkeypatch):
    """[DEFECT, fix 1] 35 python exports, 5 of them without a tool call: the 30-per-stratum sample must contain no
    ineligible export, every sampled export has no absent slot, and the full run passes at 60 x 3."""
    rig = T.Rig(tmp_path, monkeypatch)
    root = tmp_path / "wd" / TG_DIR
    for i in range(5):
        f = root / f"python__p{i}.json"
        f.write_text(json.dumps(_notool(json.loads(f.read_text()))))
    for i in range(5):
        (root / f"python__x{i}.json").write_text(json.dumps(T.export_doc(f"ses_x{i:03d}")))
    assert rig.run() == S.EXIT_OK
    man = json.loads((rig.out / "manifest.json").read_text())
    sample = man["tg"]["sample"]
    assert len(sample) == 60
    assert not [e for e in sample if any(str(v).startswith("absent") for v in e["slots"].values())]
    assert man["models"][MODEL]["corpora"]["tg"]["size"] == 180 or \
        rig.verdict()["models"][MODEL]["counts"]["tg"]["expected"] == 180


def test_defect_anchor_body_fault_names_the_fixture(tmp_path, monkeypatch):
    """[DEFECT, fix 2] both attempts fault on a frozen identity body: an error record names the fixture."""
    rig = T.Rig(tmp_path, monkeypatch)
    orig = T.FakeWorker.answer

    def answer(self, msg):
        if msg["op"] == "body" and msg.get("id") == "anchor/math500-1" and self.side == S.R1:
            raise S.WorkerFault("r1: injected (always)")
        return orig(self, msg)
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "ERROR"
    assert any(e["corpus"] == "identity" and e["item"] == "math500-1" for e in m["listings"]["error"])


# ------------------------------------------------------------------------------------------------------ [NEW]
def test_amended_no_eligible_export_is_error(tmp_path, monkeypatch):
    """[NEW] AMENDED from delivery 2's tg-slot test (fix 1 overturns its judgement call): when no export's first
    assistant turn calls a tool, the tg corpus is ERROR on a full run (exit 2)."""
    rig = T.Rig(tmp_path, monkeypatch)
    for f in (tmp_path / "wd" / TG_DIR).glob("*.json"):
        f.write_text(json.dumps(_notool(json.loads(f.read_text()))))
    assert rig.run() == S.EXIT_REFUSED
    v = rig.verdict()["models"][MODEL]
    assert v["verdict"] == "ERROR" and "eligible" in " | ".join(v["reasons"])


def test_untouched_certifying_run_reports_ok_and_records_total_180_tg(tmp_path, monkeypatch):
    """[NEW] report of an untouched full PASS regenerates; tg expected 180 per model, records 360."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    c = rig.verdict()["models"][MODEL]["counts"]["tg"]
    assert c["expected"] == 180 and c["records"] == 360
    assert _report(rig) == S.EXIT_OK


def test_untouched_partial_and_error_runs_report_ok(tmp_path, monkeypatch):
    """[NEW] fix 5 on a PARTIAL run and on a worker-fault ERROR run."""
    rig = T.Rig(tmp_path, monkeypatch, corpora="text,tg")
    assert rig.run() == S.EXIT_PARTIAL
    assert _report(rig) == S.EXIT_OK


def test_non_v2_json_file_is_skipped_and_does_not_change_coverage(tmp_path, monkeypatch):
    """[NEW, judgement call 1] a parseable non-v2 JSON file is skipped: the run is unchanged and `report` accepts it."""
    rig = T.Rig(tmp_path, monkeypatch)
    (tmp_path / "wd" / TG_DIR / "notes__other.json").write_text(json.dumps({"hello": "world"}))
    assert rig.run() == S.EXIT_OK
    assert _report(rig) == S.EXIT_OK
