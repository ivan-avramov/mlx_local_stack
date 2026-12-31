"""Checker's tests for `bench.stl_recert` / `bench.stl_recert_worker` (delivery 1). Behaviour only; each test is tagged

  [DEFECT]    reproduces a defect (fails on the candidate until fixed)
  [INVARIANT] preserves a specified invariant the implementer's tests do not assert
  [NEW]       exercises specified behaviour the implementer's tests do not assert

They reuse the implementer's `Rig` (fake workers, no subprocess, no model) only as a harness.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import stl_recert as S
from bench import stl_recert_worker as W
from bench.tests import test_stl_recert as T

MODEL = T.MODEL


def _status(t_modes=None, r_modes=None, scan=T.FREE, item="i"):
    spec = S.BodySpec("text", item, "text:math500", lambda: {}, exactness="exact")
    tm = t_modes or {json.dumps(m): T.mode_res() for m in S.MODES}
    rm = r_modes or {json.dumps(m): T.r1_res() for m in S.MODES}
    return S.make_records(MODEL, spec, "sha", scan, tm, rm)


# ------------------------------------------------------------------------------------------------ [DEFECT]
def test_defect_full_run_where_no_bench_loads_is_not_a_pass(tmp_path, monkeypatch):
    """[DEFECT] spec: a PASS needs every expected body to have run (counts per corpus against its stated size). A FULL
    run (all corpora; amended in delivery 2: `corpora=` subsets are now PARTIAL, exit 7) in which no bench loads must be
    ERROR (exit 2), not exit 0 and not exit 7."""
    rig = T.Rig(tmp_path, monkeypatch)

    def loader(bench):
        raise RuntimeError("offline")
    rig.loader = loader
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_defect_missing_m76_ids_does_not_pass_a4_a5(tmp_path, monkeypatch):
    """[DEFECT] ids.json absent -> A4 / A5 build zero bodies; on a FULL run (amended: not a `corpora=` subset) the model
    is ERROR, exit 2."""
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "M76_IDS", tmp_path / "no-such-ids.json")
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_defect_literal_free_body_without_affected_field_is_not_a_pass():
    """[DEFECT] the encoder's `affected` is the guard that the two literal tests agree; a missing value (None) on a
    literal-free body must not read as 'not affected'."""
    r = T.r1_res()
    r.pop("affected")
    r["affected"] = None
    st = {x["status"] for x in _status(r_modes={json.dumps(m): r for m in S.MODES})}
    assert st != {"pass"}, st


def test_defect_emulation_disagreement_is_never_counted_as_a_pass():
    """[DEFECT vs spec 'Listed per model, never counted as passes: ... emulation_agrees false']."""
    r = T.r1_res()
    r["today_ids"] = [7, 7]
    recs = [S._slim(x) for x in _status(r_modes={json.dumps(m): r for m in S.MODES})]
    v = S.model_verdict(recs, ["text|text:math500|i"], [])
    assert len(v["listings"]["emulation_disagrees"]) == 2
    assert v["counts"]["text"]["pass"] == 0


def _boom_on_m2(monkeypatch):
    from bench import generate
    orig = generate.item_request

    def boom(m, bench, it, s, params=None, seed_base=0):
        if it["id"] == "m2":
            raise RuntimeError("builder bug")
        return orig(m, bench, it, s, params=params, seed_base=seed_base)
    monkeypatch.setattr(generate, "item_request", boom)


def test_defect_a_builder_exception_is_an_error_exit_not_a_traceback(tmp_path, monkeypatch):
    """[DEFECT] AMENDED in delivery 2 (spec v0.3: a subset run is PARTIAL, exit 7, so `corpora="text"` cannot give 2).
    Same target: a body builder that raises must not escape `cmd_run` as a traceback; the model is ERROR, `verdict.json`
    is written, the exit is 2 on a FULL run."""
    rig = T.Rig(tmp_path, monkeypatch)
    _boom_on_m2(monkeypatch)
    try:
        rc = rig.run()
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"cmd_run raised {type(e).__name__}: {e}")
    assert rc == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_builder_exception_on_a_partial_run_is_error_in_the_verdict_exit_7(tmp_path, monkeypatch):
    """[INVARIANT] the same on the PARTIAL run (`corpora="text"`): exit 7, verdict.json written, the model ERROR."""
    rig = T.Rig(tmp_path, monkeypatch, corpora="text")
    _boom_on_m2(monkeypatch)
    assert rig.run() == S.EXIT_PARTIAL
    v = rig.verdict()
    assert v["overall"] == "PARTIAL" and v["models"][MODEL]["verdict"] == "ERROR"
    assert any(e["item"] == "m2" for e in v["models"][MODEL]["listings"]["error"])


# ----------------------------------------------------------------------------------------------- [INVARIANT]
def test_equal_counts_but_different_last_id_fails_both_modes():
    """[INVARIANT] full id sequences, never counts."""
    r = T.r1_res((1, 2, 4))
    recs = _status(r_modes={json.dumps(m): r for m in S.MODES})
    assert {x["status"] for x in recs} == {"fail:ids"} and recs[0]["today"]["n"] == recs[0]["r1"]["n"] == 3


def test_difference_only_in_the_prefix_mode_fails():
    """[INVARIANT] both prefix modes are compared; a change visible only under the cache-alignment kwargs fails."""
    rm = {json.dumps(False): T.r1_res((1, 2, 3)), json.dumps(True): T.r1_res((1, 2, 3, 9))}
    recs = _status(r_modes=rm)
    assert {x["mode"]: x["status"] for x in recs} == {"stateless": "pass", "prefix": "fail:ids"}
    v = S.model_verdict([S._slim(x) for x in recs], ["text|text:math500|i"], [])
    assert v["verdict"] == "FAIL"


def test_r1_longer_than_today_reports_first_diff_at_the_shorter_end():
    """[INVARIANT]"""
    recs = _status(r_modes={json.dumps(m): T.r1_res((1, 2, 3, 4)) for m in S.MODES})
    assert {x["status"] for x in recs} == {"fail:ids"} and recs[0]["first_diff"] == 3


def test_r1_error_alone_is_an_error_and_never_a_pass():
    """[INVARIANT]"""
    recs = _status(r_modes={json.dumps(m): {"error": "RuntimeError: boom"} for m in S.MODES})
    assert {x["status"] for x in recs} == {"error"}
    assert S.model_verdict([S._slim(x) for x in recs], ["text|text:math500|i"], [])["verdict"] == "ERROR"


def test_duplicate_mode_records_do_not_hide_a_missing_mode():
    """[INVARIANT] a body counts only when both prefix modes are present."""
    recs = [S._slim(x) for x in _status() if x["mode"] == "stateless"] * 2
    v = S.model_verdict(recs, ["text|text:math500|i"], [])
    assert v["verdict"] == "ERROR" and v["missing_n"] == 1


def test_unexpected_extra_records_do_not_cover_a_missing_expected_body():
    """[INVARIANT]"""
    recs = [S._slim(x) for x in _status(item="other")]
    v = S.model_verdict(recs, ["text|text:math500|i"], [])
    assert v["verdict"] == "ERROR" and v["missing"] == ["text|text:math500|i"]


def test_thinking_marker_the_strip_removes_is_still_a_source_literal():
    """[INVARIANT] the scan reads the body as the client sent it, before any strip."""
    scan = S.LiteralScan(["<|im_start|>"], S.THINKING_MARKERS_FLOOR, []).scan(
        {"messages": [{"role": "assistant", "content": "<think>x</think>y"}, {"role": "user", "content": "z"}]})
    assert not scan["free"] and scan["thinking"] == ["</think>", "<think>"]


def test_clean_text_with_control_token_looking_words_is_literal_free():
    """[INVARIANT] hand-labelled clean text (no spelling as a substring) stays literal-free."""
    scan = S.LiteralScan(["<|im_start|>", "<|im_end|>"], S.THINKING_MARKERS_FLOOR, []).scan(
        {"messages": [{"role": "user", "content": "im_start im_end |im_start| <im_start> think"}]})
    assert scan["free"]


def test_scan_reports_a_literal_split_across_two_strings_as_clean():
    """[INVARIANT] substring semantics: concatenating parts is the encoder's business, not the scan's (the encoder's
    `affected` / ids guard it); documents the boundary."""
    scan = S.LiteralScan(["<|im_start|>"], [], []).scan(
        {"messages": [{"role": "user", "content": [{"type": "text", "text": "<|im_"}, {"type": "text", "text": "start|>"}]}]})
    assert scan["free"]


# -------------------------------------------------------------------------------------------------- [NEW]
def test_smoke_exits_7_even_when_a_model_fails_and_labels_the_verdict(tmp_path, monkeypatch):
    """[NEW] spec: exit 7 a smoke; the failing body is still recorded."""
    rig = T.Rig(tmp_path, monkeypatch, corpora="text", limit=2, no_anchor=True)
    rig.r1_differs = "2+2"
    assert rig.run() == S.EXIT_SMOKE
    v = rig.verdict()
    assert v["smoke"] and v["overall"] == "SMOKE" and v["models"][MODEL]["verdict"] == "FAIL"
    assert "smoke" in str(rig.out).replace("\\", "/").split("/")[-1] or v["smoke"]


def test_report_refuses_when_a_record_line_was_removed(tmp_path, monkeypatch):
    """[NEW] the generated readout is recomputed from the records; dropped bodies cannot stay a PASS."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    f = rig.out / f"{MODEL}.jsonl"
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[:-1]) + "\n")
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED


def test_served_anchor_length_mismatch_makes_the_model_error_and_runs_no_corpus(tmp_path, monkeypatch):
    """[NEW] spec: anchor = id counts equal the served prompt_tokens; a mismatch is a validation failure -> ERROR."""
    rig = T.Rig(tmp_path, monkeypatch)
    body = {"model": MODEL, "messages": [{"role": "user", "content": "identity fixture"}], "stream": False,
            "max_tokens": 10}
    n = len(T.fake_ids(body, True))
    fx = [{"id": "math500-1", "kind": "capped", "bench": "math500", "body": body, "body_sha256": S.body_sha(body)},
          {"id": "visionqa", "kind": "vision", "bench": "visionqa", "body": {}, "body_sha256": "x"}]
    T.write_cert(tmp_path / "cert", MODEL, fx, {"today": {"math500-1": n, "visionqa": 1},
                                                 "r1": {"math500-1": n + 1, "visionqa": 1}})
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "ERROR" and not m["validation"]["anchor"]["ok"] and m["counts"].get("text", {}).get("records", 0) == 0


def test_outputs_carry_no_home_path(tmp_path, monkeypatch):
    """[NEW] spec: no absolute home paths in any record."""
    monkeypatch.setenv("HOME", str(tmp_path))
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    home = str(tmp_path)
    leaks = [p.name for p in rig.out.iterdir() if p.is_file() and home in p.read_text()]
    assert leaks == []


def test_worker_runs_both_prefix_modes_by_default_and_passes_the_flag(monkeypatch):
    """[NEW] r1 side: omitted `prefix_policies` -> both modes; the flag reaches recertify_request as a keyword bool."""
    calls = []

    def fn(body, model_dir, *, prefix_policy=False):
        calls.append(prefix_policy)
        return {"new_ids": [1], "today_ids": [1], "identical": True, "affected": False, "rejected": None,
                "normalisation_differs": False, "thinking_literal": False, "profile": "p", "model": "m"}
    pp = SimpleNamespace(RecertificationUnsupported=type("U", (Exception,), {}), __name__="pp")
    monkeypatch.setattr(W, "r1_function", lambda: (pp, fn))
    w = W.Worker("r1")
    w.model_dir = "/x"
    out = w.handle({"op": "body", "id": 1, "body": {"messages": []}})
    assert sorted(out["modes"]) == ["false", "true"] and sorted(calls) == [False, True]
    assert all(m["ids"] == [1] and m["affected"] is False for m in out["modes"].values())


def test_today_extractor_references_no_r1_code():
    """[NEW] spec: nothing on the `today` side imports or executes the r1 release's recertification code."""
    import inspect
    src = "".join(inspect.getsource(f) for f in (W.today_functions, W.load_today, W.today_render, W.today_ids,
                                                  W.ids_of, W.literal_token_index))
    assert "prompt_provenance" not in src and "recertify" not in src


def test_media_body_is_not_a_pass_on_either_side():
    """[NEW] media bodies are refused by recertify_request; an `unsupported` side is an ERROR record, never a pass."""
    r = T.r1_res(None)
    r["unsupported"] = "media"
    recs = _status(t_modes={json.dumps(m): T.mode_res(None, unsupported="media") for m in S.MODES},
                   r_modes={json.dumps(m): r for m in S.MODES})
    assert {x["status"] for x in recs} == {"error"}


def test_scan_disagreement_is_listed_but_does_not_change_the_status():
    """[NEW] thinking_literal reported by r1 on a body the scan calls free is listed (scan_disagrees)."""
    r = T.r1_res()
    r["thinking_literal"] = True
    recs = [S._slim(x) for x in _status(r_modes={json.dumps(m): r for m in S.MODES})]
    v = S.model_verdict(recs, ["text|text:math500|i"], [])
    assert len(v["listings"]["scan_disagrees"]) == 2
