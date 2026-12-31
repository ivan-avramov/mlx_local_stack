"""`bench.stl_recert` fix round 2 (Sol round 2 items 1, 4, 12, 14 and the new `report` order finding): one or more tests
per adopted finding, mocked (no model, no subprocess). Reuses `test_stl_recert`'s `Rig` (a full run on fakes)."""
import json
from types import SimpleNamespace

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL


def reasons(rig, model=MODEL):
    return " | ".join(rig.verdict()["models"][model]["reasons"])


def report(rig):
    return S.cmd_report(SimpleNamespace(out_dir=str(rig.out)))


def no_tool_doc(sid):
    """An export whose first assistant turn calls no tool (ineligible for the shape sample)."""
    return {"info": {"id": sid, "model": {"id": "Qwen3.8-27B-mlx-uniform-4bit"}}, "messages": [
        {"type": "user", "text": "hi"}, {"type": "assistant", "content": [{"type": "text", "text": "hello"}]},
        {"type": "idle"}]}


def one_call_doc(sid):
    """The first (and only) assistant turn calls a tool: the final request equals the first (`same_as:first`)."""
    return {"info": {"id": sid, "model": {"id": "Qwen3.8-27B-mlx-uniform-4bit"}}, "messages": [
        {"type": "user", "text": "read it"},
        {"type": "assistant", "content": [{"type": "tool", "id": "c1", "name": "read", "state": {
            "status": "completed", "input": {"filePath": "a.py"}, "content": [{"type": "text", "text": "x = 1"}]}}]},
        {"type": "idle"}]}


EXPORTS = lambda tmp_path: tmp_path / "wd" / "opencode_transcripts" / "M"  # noqa: E731


# ====================================================== 1. the tg sample: only exports whose first turn calls a tool
def test_export_eligible():
    assert S.export_eligible(T.export_doc()) and S.export_eligible(one_call_doc("ses_1"))
    assert not S.export_eligible(no_tool_doc("ses_2"))
    assert not S.export_eligible({"info": {"id": "ses_3"}, "messages": [{"type": "user", "text": "x"}]})


def test_tg_sample_draws_only_eligible_exports():
    ex = [{"session": f"ses_{i:03d}", "stratum": "tg2" if i % 2 else "tg1",
           "doc": T.export_doc() if i % 3 else no_tool_doc("x")} for i in range(200)]
    got = S.tg_sample(ex)
    assert len(got) == 60 and all(S.export_eligible(e["doc"]) for e in got)
    assert S.tg_eligible_counts(ex)["tg1"] == sum(1 for e in ex if e["stratum"] == "tg1" and S.export_eligible(e["doc"]))


def test_full_run_skips_ineligible_exports_in_the_sample_and_scans_them(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    for i in range(5):
        (EXPORTS(tmp_path) / f"python__n{i}.json").write_text(json.dumps(no_tool_doc(f"ses_n{i:03d}")))
    assert rig.run() == S.EXIT_OK, reasons(rig)
    v = rig.verdict()
    assert not {e["session"] for e in v["tg"]["sample"]} & {f"ses_n{i:03d}" for i in range(5)}
    assert v["tg"]["scan"]["exports"] == 66 and v["tg"]["eligible"] == {"tg1": 30, "tg2": 31}
    assert v["models"][MODEL]["counts"]["tg"]["expected"] == 180


def test_fewer_than_30_eligible_in_a_stratum_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    for f in sorted(EXPORTS(tmp_path).glob("python__*.json"))[:4]:
        f.write_text(json.dumps(no_tool_doc(json.loads(f.read_text())["info"]["id"])))
    assert rig.run() == S.EXIT_REFUSED
    r = reasons(rig)
    assert "tg: stratum tg1 has 26 eligible exports" in r and "tg: the sample has 56 of 60 exports" in r


def test_same_as_slot_is_its_own_slot_reusing_the_comparison(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    for f in EXPORTS(tmp_path).glob("*.json"):
        f.write_text(json.dumps(one_call_doc(json.loads(f.read_text())["info"]["id"])))
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
        (f"{ref}:opencode_transcripts/M/java__e1.json", one_call_doc("ses_ev1"))])
    tg_bodies = []
    orig = T.FakeWorker.answer

    def answer(self, msg):
        if msg["op"] == "body" and str(msg.get("id", "")).startswith("tg|") and self.side == S.R1:
            tg_bodies.append(msg["id"])
        return orig(self, msg)
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    assert rig.run() == S.EXIT_OK, reasons(rig)
    m = rig.verdict()["models"][MODEL]
    assert m["counts"]["tg"]["expected"] == 180 and m["counts"]["tg"]["records"] == 360
    assert len(tg_bodies) == 120                             # 60 first + 60 continuation; final reuses first
    recs = [json.loads(x) for x in rig.record_file().read_text().splitlines()]
    finals = [r for r in recs if r["corpus"] == "tg" and r["kind"].endswith(":final")]
    assert len(finals) == 120 and all(r["same_as"] == "first" and r["status"] == "pass" for r in finals)
    assert rig.verdict()["tg"]["slot_counts"]["tg1"] == {"exports": 30, "body": 60, "same_as": 30, "absent": 0,
                                                          "error": 0}
    assert report(rig) == S.EXIT_OK


def test_an_absent_slot_in_the_sample_is_missing_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    victim = sorted(EXPORTS(tmp_path).glob("python__*.json"))[0]
    sid = json.loads(victim.read_text())["info"]["id"]
    victim.write_text(json.dumps(no_tool_doc(sid)))
    monkeypatch.setattr(S, "export_eligible", lambda doc: True)     # the eligibility filter bypassed
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["counts"]["tg"]["expected"] == 180
    assert f"tg|tg:tg1:continuation|{sid}" in m["missing"]
    assert f"tg: export {sid} slot continuation absent" in reasons(rig)
    assert report(rig) == S.EXIT_OK


# ============================================================================== 2. anchor failures name the fixture
def test_anchor_fault_on_both_attempts_is_an_error_record_naming_the_fixture(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    orig = T.FakeWorker.answer

    def answer(self, msg):
        if msg["op"] == "body" and str(msg.get("id")) == "anchor/math500-1" and self.side == S.R1:
            raise S.WorkerFault("r1: injected timeout (always)")
        return orig(self, msg)
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    errs = m["listings"]["error"]
    assert [(e["corpus"], e["item"]) for e in errs] == [("identity", "math500-1")] * 2
    assert "served anchor" in errs[0]["errors"][0] and "math500-1" in errs[0]["errors"][0]
    assert m["validation"]["anchor"]["ok"] is False
    assert m["validation"]["anchor"]["fixtures"][0]["fixture"] == "math500-1"
    assert report(rig) == S.EXIT_OK


# ====================================================================== 3. unreadable exports are scan errors
def test_unreadable_workdir_export_is_a_scan_error(tmp_path, monkeypatch):
    """Amended by the designer (L65): an export whose bytes read but do not parse is a recorded-broken export -- listed
    and counted, never ERROR (real data: two empty exports and one truncated at 64 KiB); an OSError stays ERROR
    (`test_stl_recert_designer.test_unreadable_export_file_is_still_error`)."""
    rig = T.Rig(tmp_path, monkeypatch)
    (EXPORTS(tmp_path) / "python__broken.json").write_text("{not json")
    assert rig.run() == S.EXIT_OK
    v = rig.verdict()
    assert v["tg"]["scan"]["errors"] == 0 and v["tg"]["scan"]["broken"] == 1
    assert "python__broken.json" in v["tg"]["scan"]["broken_sessions"][0]["path"]
    rows = [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]
    assert [r["path"] for r in rows if r["readout"] == S.TG_SCAN_BROKEN] == ["$STACK_WORKDIR/opencode_transcripts/M/"
                                                                            "python__broken.json"]
    assert report(rig) == S.EXIT_OK


def test_unreadable_evidence_blob_is_a_scan_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
        (f"{ref}:opencode_transcripts/M/java__e1.json", T.export_doc("ses_ev1")),
        (f"{ref}:opencode_transcripts/M/java__gone.json", S.ExportReadError("the blob is missing"))])
    assert rig.run() == S.EXIT_REFUSED
    es = rig.verdict()["tg"]["scan"]["error_sessions"]
    assert [e["path"] for e in es] == ["refs/heads/evidence:opencode_transcripts/M/java__gone.json"]
    assert "the blob is missing" in es[0]["error"]


def test_discover_workdir_exports_returns_unreadable_files(tmp_path):
    root = tmp_path / "wd" / "opencode_transcripts" / "M"
    root.mkdir(parents=True)
    (root / "rust__ok.json").write_text(json.dumps(T.export_doc("ses_1")))
    (root / "rust__bad.json").write_bytes(b"\xff\xfe{")
    got = S.discover_workdir_exports(tmp_path / "wd")
    assert [p.name for p, _ in got] == ["rust__bad.json", "rust__ok.json"]
    assert isinstance(got[0][1], S.ExportReadError) and "UnicodeDecodeError" in got[0][1].error


# ======================================================================= 4. report recomputes the tg scan
def _scan_rows(rig):
    return [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]


def _write_rows(rig, rows):
    (rig.out / "tg-scan.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_report_refuses_a_dropped_tg_scan_row(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK and report(rig) == S.EXIT_OK
    _write_rows(rig, _scan_rows(rig)[1:])
    assert report(rig) == S.EXIT_REFUSED


def test_report_refuses_a_changed_tg_scan_row(tmp_path, monkeypatch, capsys):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    rows = _scan_rows(rig)
    rows[0]["readout"] = "none observed in the export"
    rows[0]["spellings"] = {}
    _write_rows(rig, rows)
    assert report(rig) == S.EXIT_REFUSED
    assert "tg.scan" in capsys.readouterr().err


def test_report_refuses_a_duplicated_row_replacing_a_dropped_one(tmp_path, monkeypatch, capsys):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    rows = _scan_rows(rig)
    _write_rows(rig, rows[1:] + [rows[-1]])
    assert report(rig) == S.EXIT_REFUSED
    assert "tg-scan.jsonl" in capsys.readouterr().err


def test_report_refuses_a_tg_scan_whose_coverage_differs_from_the_manifest(tmp_path, monkeypatch, capsys):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    man = json.loads((rig.out / "manifest.json").read_text())
    man["tg"]["exports"] += 1
    (rig.out / "manifest.json").write_text(json.dumps(man))
    assert report(rig) == S.EXIT_REFUSED
    assert "coverage" in capsys.readouterr().err


# ============================================================================== 5. one canonical order run / report
def test_report_succeeds_after_a_full_run_with_a_validation_failure(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    fx = json.loads((tmp_path / "cert" / "fixtures.json").read_text())["models"][0]["fixtures"]
    T.write_cert(tmp_path / "cert", MODEL, fx, {a: {"math500-1": 1, "visionqa": 1} for a in S.SIDES})
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "ERROR" and m["validation"]["anchor"]["ok"] is False and m["missing_n"] > 3
    assert m["missing"] == sorted(m["missing"])
    assert report(rig) == S.EXIT_OK


def test_model_verdict_lists_are_order_independent():
    exp = ["text|text:math500|m1", "a4|a4:x|1", "c89|c89:y|2"]
    a = S.model_verdict([], exp, [])
    b = S.model_verdict([], list(reversed(exp)), [])
    assert a == b and a["missing"] == sorted(exp)
