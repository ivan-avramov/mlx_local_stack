"""`bench.stl_recert` (special-token criterion 2 recertification, spec v0.3) -- acceptance criterion 1, mocked: no model
weights, no real arm subprocess, no network. Verdict rules, the literal scan, export reconstruction, provenance
refusals, exit codes (through `cmd_run` / `cmd_report` with fake workers), the worker's `today` call order and
protocol."""
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import r1_identity as R
from bench import stl_recert as S
from bench import stl_recert_worker as W
from bench.s34_carry_over import Refused, canon, sha256_bytes, sha256_file

OPEN, CLOSE = "<|im_start|>", "<|im_end|>"
MODEL = "Fake-Model-ChatML-4bit"
HEAD_TODAY = S.TODAY_VLM + "0" * 32
HEAD_R1 = S.R1_VLM + "0" * 32


# ============================================================================================ synthetic records
def mode_res(ids=(1, 2, 3), **kw):
    return {"ids": None if ids is None else list(ids), "rejected": None, "unsupported": None, "error": None, **kw}


def r1_res(ids=(1, 2, 3), affected=False, **kw):
    return {"ids": None if ids is None else list(ids), "today_ids": None if ids is None else list(ids),
            "rejected": None, "unsupported": None, "error": None, "affected": affected,
            "identical": True, "thinking_literal": False, **kw}


FREE = S.LiteralScan([OPEN, CLOSE], S.THINKING_MARKERS_FLOOR, []).scan({"messages": [{"role": "user", "content": "x"}]})


def recs_for(spec_item="i1", corpus="text", kind="text:math500", t=None, r=None, scan=FREE, exactness="exact"):
    spec = S.BodySpec(corpus, spec_item, kind, lambda: {}, exactness=exactness)
    tm = {json.dumps(m): (t or mode_res()) for m in S.MODES}
    rm = {json.dumps(m): (r or r1_res()) for m in S.MODES}
    return [S._slim(x) for x in S.make_records(MODEL, spec, "sha", scan, tm, rm)]


def verdict(records, expected=None, problems=(), smoke=False):
    expected = expected if expected is not None else sorted({f"{x['corpus']}|{x['kind']}|{x['item']}" for x in records})
    return S.model_verdict(records, expected, list(problems), smoke=smoke)


def test_all_equal_literal_free_bodies_pass():
    v = verdict(recs_for("a") + recs_for("b"))
    assert v["verdict"] == "PASS" and v["counts"]["text"]["pass"] == 4 and not v["reasons"]
    assert v["claim"]["exact_literal_free_records"] == 4 and v["claim"]["exact_literal_free_identical"] == 4


def test_two_equal_rejections_are_never_a_pass():
    rej = {"status": 400, "detail": "empty"}
    recs = recs_for(t=mode_res(None, rejected=rej), r=r1_res(None, rejected={"today": rej, "new": rej}))
    assert {x["status"] for x in recs} == {"both_reject"}
    v = verdict(recs)
    assert v["verdict"] == "ERROR" and any("never a pass" in x for x in v["reasons"])
    assert len(v["listings"]["both_reject"]) == 2


def test_one_side_rejection_fails():
    rej = {"status": 400, "detail": "x"}
    recs = recs_for(t=mode_res(), r=r1_res(None, rejected={"today": None, "new": rej}))
    assert {x["status"] for x in recs} == {"fail:one_side_reject"}
    assert verdict(recs)["verdict"] == "FAIL"


def test_differing_ids_fail_and_fail_outranks_error():
    bad = recs_for("d", r=r1_res((1, 2, 4)))
    assert {x["status"] for x in bad} == {"fail:ids"} and bad[0]["first_diff"] == 2
    err = recs_for("e", t={"error": "RuntimeError: boom"})
    v = verdict(bad + err, problems=["something else"])
    assert v["verdict"] == "FAIL"
    assert any("errored" in x for x in v["reasons"]) and "something else" in v["reasons"]


def test_affected_literal_free_body_fails():
    assert {x["status"] for x in recs_for(r=r1_res(affected=True))} == {"fail:affected"}


def test_missing_body_or_one_mode_is_error():
    recs = recs_for("a")
    v = verdict(recs, expected=["text|text:math500|a", "text|text:math500|b"])
    assert v["verdict"] == "ERROR" and v["missing"] == ["text|text:math500|b"]
    v = verdict(recs[:1], expected=["text|text:math500|a"])
    assert v["verdict"] == "ERROR" and v["missing_n"] == 1


def test_errored_and_unsupported_bodies_are_error():
    assert verdict(recs_for(t={"error": "boom"}))["verdict"] == "ERROR"
    recs = recs_for(t=mode_res(None, unsupported="media"))
    assert {x["status"] for x in recs} == {"error"} and verdict(recs)["verdict"] == "ERROR"
    recs = recs_for(t=mode_res(None))          # neither ids nor a rejection
    assert {x["status"] for x in recs} == {"error"}


def test_literal_body_is_listed_never_counted():
    scan = S.LiteralScan([OPEN, CLOSE], S.THINKING_MARKERS_FLOOR, []).scan(
        {"messages": [{"role": "user", "content": f"quote {OPEN}"}]})
    recs = recs_for(scan=scan, r=r1_res((1, 9), affected=True))
    assert {x["status"] for x in recs} == {"literal"}
    v = verdict(recs)
    assert v["verdict"] == "PASS" and v["counts"]["text"]["literal_changed"] == 2 and v["counts"]["text"]["pass"] == 0
    assert v["listings"]["literal"][0]["spellings"] == {OPEN: 1}
    assert len(v["listings"]["diff_before_literal"]) == 2          # literal position unknown -> flagged


def test_emulation_disagreement_is_listed():
    r = r1_res()
    r["today_ids"] = [7]
    v = verdict(recs_for(r=r))
    assert v["verdict"] == "PASS" and len(v["listings"]["emulation_disagrees"]) == 2
    assert v["counts"]["text"]["pass"] == 0 and v["counts"]["text"]["emulation_disagrees"] == 2


@pytest.mark.parametrize("vs,smoke,refused,want", [
    (["PASS", "PASS"], False, False, ("PASS", 0)),
    (["PASS", "FAIL", "ERROR"], False, False, ("FAIL", 3)),
    (["PASS", "ERROR"], False, False, ("ERROR", 2)),
    (["PASS"], False, True, ("ERROR", 2)),
    ([], False, False, ("ERROR", 2)),
    (["FAIL"], True, False, ("SMOKE", 7)),
    (["PASS"], True, False, ("SMOKE", 7)),
])
def test_overall_exit_codes(vs, smoke, refused, want):
    assert S.overall({str(i): {"verdict": v} for i, v in enumerate(vs)}, refused, smoke) == want


@pytest.mark.parametrize("vs", [["PASS"], ["FAIL"], ["ERROR"], []])
def test_partial_and_diagnostic_runs_exit_7_whatever_they_show(vs):
    v = {str(i): {"verdict": x} for i, x in enumerate(vs)}
    assert S.overall(v, False, False, True, False) == ("PARTIAL", 7)
    assert S.overall(v, False, False, False, True) == ("DIAGNOSTIC", 7)
    assert S.overall(v, False, True, True, True) == ("SMOKE", 7)


# =================================================================================================== literal scan
SCAN = S.LiteralScan([OPEN, CLOSE, "<tool_call>"], S.THINKING_MARKERS_FLOOR, ["<|image_pad|>"])


@pytest.mark.parametrize("body,field", [
    ({"messages": [{"role": "user", "content": f"a {OPEN} b"}]}, "messages[0].content"),
    ({"messages": [{"role": "user", "content": [{"type": "text", "text": f"x{CLOSE}"}]}]}, "messages[0].content[0].text"),
    ({"messages": [{"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {
        "name": "write", "arguments": json.dumps({"text": f"{OPEN}x"})}}]}]}, "messages[0].tool_calls[0].function.arguments"),
    ({"messages": [{"role": "user", "content": "hi"}], "tools": [{"type": "function", "function": {
        "name": "f", "description": f"emit {CLOSE}", "parameters": {}}}]}, "tools[0].function.description"),
    ({"messages": [{"role": "assistant", "content": "ok", "reasoning_content": "a </think> b"}]},
     "messages[0].reasoning_content"),
    ({"messages": [{"role": "user", "content": "hi"}], "chat_template_kwargs": {"x": "<think>"}}, "chat_template_kwargs.x"),
    ({"messages": [{"role": "user", "content": "see <|image_pad|>"}]}, "messages[0].content"),
])
def test_literal_scan_finds_spellings_in_every_client_field(body, field):
    s = SCAN.scan(body)
    assert not s["free"] and field in s["fields"]


def test_literal_scan_parses_tool_call_arguments_keys():
    body = {"messages": [{"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {
        "name": "w", "arguments": json.dumps({OPEN: 1})}}]}]}
    s = SCAN.scan(body)
    assert any(p.endswith("{parsed}.<key>") for p in s["fields"])


def test_literal_scan_categories_and_probes():
    s = SCAN.scan({"messages": [{"role": "user", "content": f"{OPEN} and <think> and {OPEN}"}]})
    assert s["spellings"] == {OPEN: 2, "<think>": 1} and s["added"] == [OPEN] and s["thinking"] == ["<think>"]
    p = s["probes"][0]
    assert p["window"][p["at"]:p["at"] + len(p["spelling"])] == p["spelling"]


def test_template_only_text_is_not_a_literal():
    """What only the chat template adds (turn markers, generation prompt) is never in a client string."""
    body = {"model": MODEL, "messages": [{"role": "system", "content": "be brief"}, {"role": "user", "content": "2+3?"},
                                         {"role": "assistant", "content": "5", "reasoning_content": "add"}],
            "tools": [{"type": "function", "function": {"name": "f", "parameters": {"type": "object"}}}],
            "max_tokens": 10, "stream": False}
    assert SCAN.scan(body)["free"]


def test_media_part_url_is_exempt_but_its_text_is_not():
    body = {"messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{OPEN}"}},
        {"type": "text", "text": "plain"}]}]}
    assert SCAN.scan(body)["free"]
    body["messages"][0]["content"][1]["text"] = CLOSE
    assert not SCAN.scan(body)["free"]


# ===================================================================================================== snapshots
def make_snapshot(d: Path, *, added=(OPEN, CLOSE, "<think>", "</think>"), template=None, media=None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text(json.dumps({"model_type": "qwen2"}))
    (d / "tokenizer.json").write_text(json.dumps({"added_tokens": [{"id": i, "content": a} for i, a in
                                                                   enumerate(added[:2])]}))
    tc = {"added_tokens_decoder": {str(10 + i): {"content": a} for i, a in enumerate(added[2:])}}
    if media:
        tc.update(media)
    (d / "tokenizer_config.json").write_text(json.dumps(tc))
    (d / "chat_template.jinja").write_text(template if template is not None else
                                           f"{{% for m in messages %}}{OPEN}{{{{m.role}}}}\n{{{{m.content}}}}{CLOSE}\n"
                                           f"{{% endfor %}}")
    return d


def test_snapshot_spellings_read_from_files(tmp_path):
    d = make_snapshot(tmp_path / "snap", media={"image_token": "<|image_pad|>",
                                                 "extra_special_tokens": {"video_token": "<|video_pad|>"}})
    (d / "added_tokens.json").write_text(json.dumps({"<extra>": 99}))
    sp = S.snapshot_spellings(d)
    assert set(sp["added"]) == {OPEN, CLOSE, "<think>", "</think>", "<extra>"}
    assert sp["media"] == ["<|image_pad|>", "<|video_pad|>"]
    assert S.turn_pair(sp, S.template_text(d)) == (OPEN, CLOSE)


def test_turn_pair_needs_the_template(tmp_path):
    d = make_snapshot(tmp_path / "snap", template="{{ messages }}")
    assert S.turn_pair(S.snapshot_spellings(d), S.template_text(d)) is None


@pytest.mark.parametrize("drop,why", [("config.json", "config.json"), ("tokenizer.json", "tokenizer"),
                                      ("chat_template.jinja", "chat template")])
def test_snapshot_problems(tmp_path, drop, why):
    d = make_snapshot(tmp_path / "snap")
    assert S.snapshot_problems(d) == []
    (d / drop).unlink()
    assert any(why in p for p in S.snapshot_problems(d))


def test_missing_snapshot_refuses():
    assert S.snapshot_problems(None) == ["no local snapshot"]
    assert S.snapshot_problems("/nonexistent/snapshot/dir")


def test_template_from_tokenizer_config(tmp_path):
    d = make_snapshot(tmp_path / "s")
    (d / "chat_template.jinja").unlink()
    (d / "tokenizer_config.json").write_text(json.dumps({"chat_template": f"{OPEN}x{CLOSE}"}))
    assert S.template_text(d) == f"{OPEN}x{CLOSE}" and S.snapshot_problems(d) == []


# ======================================================================================================== exports
def export_doc(sid="ses_abc", model="Qwen3.8-27B-mlx-uniform-4bit"):
    return {"info": {"id": sid, "model": {"id": model}}, "messages": [
        {"type": "user", "text": "fix the bug"},
        {"type": "assistant", "content": [
            {"type": "reasoning", "text": "think a"}, {"type": "text", "text": "I will read"},
            {"type": "tool", "id": "call_1", "name": "read", "state": {
                "status": "completed", "input": {"filePath": "a.rs"},
                "content": [{"type": "text", "text": "line 1"}, {"type": "text", "text": f"line {OPEN}"}]}}]},
        {"type": "assistant", "content": [
            {"type": "tool", "id": "call_2", "name": "edit", "state": {
                "status": "error", "input": {"oldString": "a", "newString": "b"}, "error": "no match"}}]},
        {"type": "assistant", "content": [{"type": "text", "text": "done"}]},
        {"type": "idle"}]}


def test_export_turns_reconstruct_messages():
    turns = [m for m, _ in S.export_turns(export_doc())]
    assert [m["role"] for m in turns] == ["user", "assistant", "tool", "assistant", "tool", "assistant"]
    a = turns[1]
    assert a["content"] == "I will read" and a["reasoning_content"] == "think a"
    assert a["tool_calls"][0]["function"] == {"name": "read", "arguments": json.dumps({"filePath": "a.rs"})}
    assert turns[2] == {"role": "tool", "tool_call_id": "call_1", "content": f"line 1\nline {OPEN}"}
    assert turns[4]["content"] == "no match" and turns[5] == {"role": "assistant", "content": "done"}


def test_export_shapes_first_continuation_final():
    shapes = dict(S.export_shapes(export_doc()))
    assert list(shapes) == ["first", "continuation", "final"]
    assert [m["role"] for m in shapes["first"]] == ["user"]
    assert [m["role"] for m in shapes["continuation"]] == ["user", "assistant", "tool"]
    assert [m["role"] for m in shapes["final"]] == ["user", "assistant", "tool", "assistant", "tool"]


def test_export_shapes_collapse_duplicates():
    doc = {"info": {"id": "ses_x"}, "messages": [{"type": "user", "text": "hi"},
                                                 {"type": "assistant", "content": [{"type": "text", "text": "yo"}]}]}
    assert [k for k, _ in S.export_shapes(doc)] == ["first"]


def test_export_strings_and_scan_fields():
    strings = S.export_strings(export_doc())
    kinds = {k.split(".", 1)[0] for k, _ in strings}
    assert {"user", "reasoning", "assistant_text", "tool_name", "tool_input", "tool_result"} <= kinds
    res = SCAN.scan_strings(strings)
    assert res["fields"] == {"tool_result": [OPEN]}


def test_discover_workdir_exports_and_strata(tmp_path):
    root = tmp_path / "wd" / "opencode_transcripts" / "M"
    root.mkdir(parents=True)
    (root / "rust__item1.json").write_text(json.dumps(export_doc("ses_1")))
    (root / "python__item2.json").write_text(json.dumps(export_doc("ses_2")))
    (root / "notes.json").write_text("{}")
    (root / "go__bad.json").write_text(json.dumps({"info": {"id": "nope"}, "messages": []}))
    found = S.discover_workdir_exports(tmp_path / "wd")
    # amended (Sol round 3 minor; checker delivery 3 finding 1): a parseable non-v2 file named like an export is
    # returned as a recorded-broken export; a file not named like an export (notes.json) is still ignored
    assert [p.name for p, _ in found] == ["go__bad.json", "python__item2.json", "rust__item1.json"]
    assert isinstance(found[0][1], S.ExportReadError) and found[0][1].broken
    assert S.stratum_of("rust__x.json") == ("tg2", "rust") and S.stratum_of("python__x.json") == ("tg1", "python")
    assert S.export_model(export_doc(model="")) is None
    assert S.export_model({"info": {"id": "ses_q"}, "messages": []},
                          "x/opencode_transcripts/Some-Model/rust__a.json") == "Some-Model"


def test_discover_tg_dedups_and_lists_missing_evidence(tmp_path, monkeypatch):
    root = tmp_path / "wd" / "opencode_transcripts" / "M"
    root.mkdir(parents=True)
    (root / "rust__a.json").write_text(json.dumps(export_doc("ses_1")))
    (root / "cpp__b.json").write_text(json.dumps(export_doc("ses_1")))
    monkeypatch.setattr(S, "evidence_ref", lambda repo: None)
    tg = S.discover_tg(tmp_path / "wd", tmp_path)
    assert len(tg["exports"]) == 1 and tg["exports"][0]["path"].startswith("$STACK_WORKDIR/")
    assert any("no `evidence` ref" in n and "required source" in n for n in tg["problems"])


def test_tg_sample_is_stratified_and_seeded():
    ex = [{"session": f"ses_{i:03d}", "stratum": "tg2" if i % 3 == 0 else "tg1", "doc": export_doc()}
          for i in range(200)]
    a, b = S.tg_sample(ex), S.tg_sample(list(reversed(ex)))
    assert [e["session"] for e in a] == [e["session"] for e in b]
    assert sum(e["stratum"] == "tg1" for e in a) == 30 and sum(e["stratum"] == "tg2" for e in a) == 30


def test_discover_evidence_exports_reads_blobs(tmp_path, monkeypatch):
    """git ls-tree + git cat-file --batch output parsed (git faked: no repository is created)."""
    good = json.dumps(export_doc("ses_e")).encode()
    bad = b"{not json"
    names = ["opencode_transcripts/M/java__x.json", "opencode_transcripts/M/java__broken.json",
             "opencode_transcripts/M/java__gone.json", "other/rust__y.json", "opencode_transcripts/M/README.md"]
    calls = []

    def fake_git(repo, *args, input_bytes=None, timeout=600):
        calls.append(args[0])
        if args[0] == "rev-parse":
            ok = args[-1] == "refs/heads/evidence"
            return SimpleNamespace(returncode=0 if ok else 1, stdout=b"abc\n" if ok else b"")
        if args[0] == "ls-tree":
            return SimpleNamespace(returncode=0, stdout="\0".join(names).encode() + b"\0")
        assert args[0] == "cat-file"
        req = input_bytes.decode().splitlines()
        assert req == [f"refs/heads/evidence:{n}" for n in names[:3]]
        out = (b"1 blob %d\n" % len(good) + good + b"\n" + b"2 blob %d\n" % len(bad) + bad + b"\n"
               + f"{req[2]} missing\n".encode())
        return SimpleNamespace(returncode=0, stdout=out)
    monkeypatch.setattr(S, "_git", fake_git)
    ref = S.evidence_ref(tmp_path)
    assert ref == "refs/heads/evidence"
    got = S.discover_evidence_exports(tmp_path, ref)
    assert [n for n, _ in got] == [f"refs/heads/evidence:{n}" for n in names[:3]]
    assert got[0][1]["info"]["id"] == "ses_e"          # the unparseable and the missing blob: read errors (fix 2, 3)
    assert isinstance(got[1][1], S.ExportReadError) and "JSONDecodeError" in got[1][1].error
    assert isinstance(got[2][1], S.ExportReadError) and "missing" in got[2][1].error
    assert "checkout" not in calls


def test_tg_scan_uses_union_when_session_snapshot_absent(tmp_path):
    ctx = {"spellings": {MODEL: {"added": [OPEN], "media": []}}, "scans": {},
           "tg": {"exports": [{"session": "ses_1", "source": "workdir", "path": "p", "stratum": "tg1", "lang": "python",
                               "model": "Unknown-Model", "doc": export_doc()}]}}

    def resolver(_, hub=None):
        raise FileNotFoundError("absent")
    rows = S.tg_scan(ctx, resolver=resolver)
    assert rows[0]["scan_basis"].startswith("union") and rows[0]["readout"] == "observed transcript literals"
    assert rows[0]["fields"] == {"tool_result": [OPEN]}


# ===================================================================================================== provenance
def arm(tmp_path, side):
    wt = tmp_path / "arms" / side
    (wt / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
    (wt / "src" / "mlx-vlm" / "mlx_vlm").mkdir(parents=True, exist_ok=True)
    (wt / "src" / "mlx-serve").mkdir(parents=True, exist_ok=True)
    return wt


def good_hello(wt):
    return {"ok": True, "prefix": str(wt / ".venv"), "executable": str(wt / ".venv/bin/python"), "python": "3.12",
            "mlx_vlm_file": str(wt / "src/mlx-vlm/mlx_vlm/__init__.py"), "thinking_markers": ["<think>"]}


def good_loaded(wt, snap, side):
    mod = str(wt / "src/mlx-vlm/mlx_vlm/utils.py")
    out = {"ok": True, "model_dir": os.path.realpath(snap), "snapshot": W.snapshot_shas(os.path.realpath(snap)),
           "modules": [mod]}
    if side == S.R1:
        out["recertify"] = {"module": "mlx_vlm.prompt_provenance",
                            "file": str(wt / "src/mlx-vlm/mlx_vlm/prompt_provenance.py"),
                            "fn_file": str(wt / "src/mlx-vlm/mlx_vlm/prompt_provenance.py")}
    return out


def test_side_problems_clean(tmp_path):
    wt, snap = arm(tmp_path, "r1"), make_snapshot(tmp_path / "snap")
    shas = W.snapshot_shas(str(snap.resolve()))
    assert S.side_problems(S.R1, good_hello(wt), good_loaded(wt, snap, S.R1), wt, snap, shas) == []


@pytest.mark.parametrize("break_it,needle", [
    (lambda h, l, wt, o: h.update(prefix=str(o / ".venv")), "not the arm's .venv"),
    (lambda h, l, wt, o: h.update(mlx_vlm_file=str(o / "site-packages/mlx_vlm/__init__.py")), "outside the arm's src"),
    (lambda h, l, wt, o: l.update(modules=[str(o / "site-packages/mlx_vlm/x.py")]), "module(s) outside"),
    (lambda h, l, wt, o: l.update(modules=[]), "no imported mlx_vlm module"),
    (lambda h, l, wt, o: l.update(model_dir=str(o)), "not the snapshot"),
    (lambda h, l, wt, o: l["snapshot"].update({"tokenizer.json": "0" * 64}), "snapshot files differ"),
    (lambda h, l, wt, o: l["recertify"].update(file=str(o / "pp.py")), "recertify_request's file"),
])
def test_side_problems_refusals(tmp_path, break_it, needle):
    wt, snap = arm(tmp_path, "r1"), make_snapshot(tmp_path / "snap")
    other = tmp_path / "elsewhere"
    shas = W.snapshot_shas(str(snap.resolve()))
    h, l = good_hello(wt), good_loaded(wt, snap, S.R1)
    break_it(h, l, wt, other)
    probs = S.side_problems(S.R1, h, l, wt, snap, shas)
    assert any(needle in p for p in probs), probs


def test_snapshot_files_differing_between_sides_refuse(tmp_path):
    """Each side must report the driver's hashes; a side whose snapshot differs is refused."""
    wt, snap = arm(tmp_path, "today"), make_snapshot(tmp_path / "snap")
    shas = W.snapshot_shas(str(snap.resolve()))
    loaded = good_loaded(wt, snap, S.TODAY)
    (snap / "tokenizer_config.json").write_text("{}")             # the side sees a changed file
    loaded["snapshot"] = W.snapshot_shas(str(snap.resolve()))
    assert any("tokenizer_config.json" in p for p in S.side_problems(S.TODAY, good_hello(wt), loaded, wt, snap, shas))


@pytest.mark.parametrize("facts,want,needle", [
    ({"head": "deadbeef" + "0" * 32, "dirty": False}, S.TODAY_VLM, "is not the stated"),
    ({"head": HEAD_TODAY, "dirty": True, "dirty_entries": 2}, S.TODAY_VLM, "uncommitted changes"),
    ({"head": None, "dirty": None, "error": "git rc 128/128"}, S.TODAY_VLM, "HEAD unreadable"),
])
def test_checkout_problems(facts, want, needle):
    assert any(needle in p for p in S.checkout_problems(S.TODAY, facts, want))
    assert S.checkout_problems(S.TODAY, {"head": HEAD_TODAY, "dirty": False}, S.TODAY_VLM) == []


def test_checkout_facts_reads_head_and_porcelain(tmp_path, monkeypatch):
    """git faked (no repository is created): untracked entries (`??`) count as dirty; git failures are unreadable."""
    state = {"status": "", "rc": 0}

    def fake_run(cmd, cwd=None, capture_output=True, text=True, timeout=None):
        if cmd[1] == "rev-parse":
            return SimpleNamespace(returncode=state["rc"], stdout=HEAD_TODAY + "\n")
        assert cmd[1:] == ["status", "--porcelain"]
        return SimpleNamespace(returncode=0, stdout=state["status"])
    monkeypatch.setattr(S.subprocess, "run", fake_run)
    f = S.checkout_facts(tmp_path)
    assert f == {"head": HEAD_TODAY, "dirty": False, "dirty_entries": 0}
    state["status"] = "?? untracked\n"
    assert S.checkout_facts(tmp_path)["dirty"] is True
    state["rc"] = 128
    assert S.checkout_facts(tmp_path)["head"] is None


def test_module_problems(tmp_path):
    wt = arm(tmp_path, "today")
    assert S.module_problems(S.TODAY, [str(wt / "src/mlx-vlm/mlx_vlm/a.py")], wt) == []
    assert S.module_problems(S.TODAY, [str(tmp_path / "other/mlx_vlm/a.py")], wt)


# ====================================================================================================== C89 / misc
def test_c89_match_finds_the_recorded_serialisation():
    msgs = [{"role": "user", "content": "ctx"}]
    params = {"temperature": 0.6, "max_tokens": 10}
    b = S.c89_orders("M", msgs, params, 5)["probe+seed"]
    want = sha256_bytes(json.dumps(b, separators=(",", ":")).encode())
    body, how = S.c89_match("M", msgs, params, 5, want)
    assert how == "probe+seed/compact" and body == b
    assert S.c89_match("M", msgs, params, 5, "0" * 64)[1] is None


def test_c89_resolution_is_shared_across_models(monkeypatch):
    calls = []

    def fake_match(model, messages, params, seed, want):
        calls.append(model)
        return {"model": model, "messages": messages, "stream": False, **params, "seed": seed}, None
    monkeypatch.setattr(S, "c89_match", fake_match)
    c = {"protocol": {"params": {"max_tokens": 5}, "axes": {}, "calibration": {"text": "hi", "params": {"max_tokens": 5},
                                                                               "seed": 1}},
         "model": "A", "shas": {"calibration": "0" * 64}, "cpt": 4.6, "captured": {}, "workdir": None}
    a, b = S.c89_corpus("A", c)[0], S.c89_corpus("B", c)[0]
    assert a.make()["model"] == "A" and b.make()["model"] == "B" and calls == ["A"]
    assert b.meta["model_substituted"] and not a.meta["model_substituted"]
    S.c89_resolve_exactness(a)
    assert a.exactness == "approximate"


def test_c89_captured_request_file_makes_it_exact(tmp_path):
    body = {"model": "A", "messages": [{"role": "user", "content": "x"}], "odd": True}
    raw = json.dumps(body, indent=3).encode()
    root = tmp_path / "wd" / "cap"
    (root / "retrieval").mkdir(parents=True)
    (root / "retrieval" / "req.json").write_bytes(raw)
    c = {"captured": {"lbl": [{"axis": "retrieval", "source_root": "$STACK_WORKDIR/cap", "request_path": "req.json"}]}}
    assert S._captured_body("lbl", sha256_bytes(raw), c, tmp_path / "wd") == body
    assert S._captured_body("lbl", "0" * 64, c, tmp_path / "wd") is None


def test_select_limit_is_seeded():
    specs = list(range(50))
    assert S.select_limit(specs, 5) == S.select_limit(specs, 5) and len(S.select_limit(specs, 5)) == 5
    assert S.select_limit(specs, None) == specs and S.select_limit(specs, 99) == specs


SERVE_TODAY = S.TODAY_SERVE + "0" * 33
SERVE_R1 = S.R1_SERVE + "0" * 33
PINS = {S.TODAY: (HEAD_TODAY, SERVE_TODAY), S.R1: (HEAD_R1, SERVE_R1)}


def write_cert(cert: Path, model: str, fixtures: list, counts: dict, *, smoke=False, differ=False, pins=None):
    cert.mkdir(parents=True, exist_ok=True)
    (cert / "fixtures.json").write_text(json.dumps({"models": [{"model": model, "fixtures": fixtures}]}))
    fsha = sha256_file(cert / "fixtures.json")
    pins = pins or PINS
    for arm_ in S.SIDES:
        rows = [{"fixture": f["id"], "identity": {"prompt_tokens": counts[arm_][f["id"]]}} for f in fixtures]
        rows2 = [{"fixture": f["id"], "identity": {"prompt_tokens": counts[arm_][f["id"]] + (1 if differ else 0)}}
                 for f in fixtures]
        vlm, serve = pins[arm_]
        doc = {"schema": R.SCHEMA_ARM, "status": "complete", "arm": arm_, "smoke": smoke, "fixtures_sha256": fsha,
               "pins": {"head": "a" * 40, "submodules": {"src/mlx-vlm": {"gitlink": vlm, "checked_out": vlm},
                                                         "src/mlx-serve": {"gitlink": serve, "checked_out": serve}}},
               "models": [{"model": model, "processes": [{"rows": rows}, {"rows": rows2}]}]}
        (cert / f"full-{arm_}-20261219.json").write_text(json.dumps(doc))


def test_anchor_counts(tmp_path):
    fx = [{"id": "f1", "kind": "capped", "body": {}}]
    write_cert(tmp_path / "c", MODEL, fx, {"today": {"f1": 10}, "r1": {"f1": 10}})
    out, facts, probs = S.anchor_counts(tmp_path / "c")
    assert out[("today", MODEL, "f1")] == 10 and probs == [] and set(facts) == {"today", "r1"}
    write_cert(tmp_path / "d", MODEL, fx, {"today": {"f1": 10}, "r1": {"f1": 10}}, differ=True)
    assert any("differ between processes" in p for p in S.anchor_counts(tmp_path / "d")[2])
    write_cert(tmp_path / "e", MODEL, fx, {"today": {"f1": 10}, "r1": {"f1": 10}}, smoke=True)
    assert any("need the full" in p for p in S.anchor_counts(tmp_path / "e")[2])
    assert any("no served identity record" in p for p in S.anchor_counts(tmp_path / "none")[2])


# ============================================================================================ cmd_run end to end
def fake_ids(body, prefix):
    n = len(json.dumps(body.get("messages"), sort_keys=True)) % 37 + 3
    return list(range(n + int(prefix)))


class FakeWorker:
    """In-process stand-in for `ArmWorker` (no subprocess): answers the worker protocol."""

    def __init__(self, side, wt, t):
        self.side, self.wt, self.t = side, Path(wt), t
        self.pending: list = []
        self.closed = self.killed = False
        t.spawned.append(side)

    def answer(self, msg):
        op = msg["op"]
        if op == "hello":
            h = good_hello(self.wt)
            if self.side in self.t.bad_prefix:
                h["prefix"] = "/usr"
            if self.side in self.t.markers:
                h["thinking_markers"] = self.t.markers[self.side]
            return h
        if op == "load":
            return good_loaded(self.wt, msg["model_dir"], self.side)
        if op == "modules":
            return {"ok": True, "modules": [str(self.wt / "src/mlx-vlm/mlx_vlm/utils.py")]}
        if op == "close":
            return {"ok": True, "closed": True}
        body = msg["body"]
        if self.t.fault_once.get(self.side):
            self.t.fault_once[self.side] -= 1
            raise S.WorkerFault(f"{self.side}: injected")
        modes = {}
        text = json.dumps(body.get("messages"))
        quoting = OPEN in text
        for p in msg["prefix_policies"]:
            ids = fake_ids(body, p)
            if self.side == S.TODAY:
                modes[json.dumps(p)] = mode_res(ids, literal_token_index=None)
            else:
                new = ids + [999] if quoting else list(ids)
                if self.t.r1_differs and self.t.r1_differs in text:
                    new = ids + [5]
                modes[json.dumps(p)] = r1_res(new, affected=quoting)
                modes[json.dumps(p)]["today_ids"] = ids
        return {"ok": True, "id": msg.get("id"), "modes": modes}

    def send(self, msg):
        try:
            self.pending.append(self.answer(msg))
        except S.WorkerFault as e:
            self.pending.append(e)

    def recv(self, timeout):
        x = self.pending.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def request(self, msg, timeout):
        self.send(msg)
        return self.recv(timeout)

    def close(self):
        self.closed = True

    def kill(self):
        self.killed = True


REQUIRED_BENCHES = ("aime", "humanevalplus", "mbppplus", "livecodebench", "ifeval", "cjudge")
# text items: m1 is the only one without "2+2" (r1_differs = "2+2" fails every other text body)
TEXT_FAIL_ITEMS = {"m2", *(f"{b}-1" for b in REQUIRED_BENCHES)}


def fake_ids_doc(model):
    return {"entry": model,
            "axes": {"reasoning": {"request_seeds": {str(128000 * 1000 + t): 100 + t for t in range(7)}},
                     "longctx": {"items": [{"id": f"lc{i}", "task": "retrieval"} for i in range(120)],
                                 "smoke_items": [{"id": f"lcs{i}", "task": "reasoning"} for i in range(2)],
                                 "budget_inputs": {"counter": {"chars_per_token": 4.0}, "prompt_tokens": {}}},
                     "math500": {"order": ["m1"]}, "vision": {"block1": ["v1", "v2"]}}}


def fake_c89(model):
    items = {ax: [{"id": f"{ax}-{i}", "ctx": 1000 + i, "prompt_seed": i, "sampler_seed": 50 + i} for i in range(n)]
             for ax, n in (("retrieval", 25), ("reasoning", 39))}
    return {"record": {}, "model": model, "shas": {}, "cpt": 4.0, "captured": {}, "workdir": None,
            "protocol": {"params": {"max_tokens": 10, "temperature": 0.6},
                         "axes": {ax: {"items": v} for ax, v in items.items()},
                         "calibration": {"text": "calibrate", "params": {"max_tokens": 5}, "seed": 1}}}


def write_exports(wd: Path, n_per_stratum=30):
    root = wd / "opencode_transcripts" / "M"
    root.mkdir(parents=True, exist_ok=True)
    for i in range(n_per_stratum):
        (root / f"rust__r{i}.json").write_text(json.dumps(export_doc(f"ses_r{i:03d}")))
        (root / f"python__p{i}.json").write_text(json.dumps(export_doc(f"ses_p{i:03d}")))


class Rig:
    """A full run (every corpus at its stated size) on fakes: no subprocess, no model, no network."""

    def __init__(self, tmp_path, monkeypatch, *, corpora=None, limit=None, heads=(HEAD_TODAY, HEAD_R1),
                 snapshot=True, no_anchor=False, model=MODEL, evidence=True):
        from bench import generate, m76_ids, reasoning, retrieval
        self.tmp, self.model = tmp_path, model
        self.spawned, self.bad_prefix, self.fault_once, self.r1_differs = [], set(), {}, None
        self.markers, self.hubs = {}, []
        monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
        monkeypatch.setattr(S, "served_models", lambda reg: ([{"model": model, "kind": "router", "hf_path": "fake/repo",
                                                                "cap": 262144, "vision": False, "draft_kind": "off"}],
                                                              {}))
        monkeypatch.setattr(S, "deployed", lambda doc, spec, reg: {"temperature": 0.6, "max_tokens": 1000,
                                                                   "enable_thinking": True})
        monkeypatch.setattr(S, "instrument_record", lambda: {"commit": "test", "dirty": False})
        # the harness builders, faked small (the driver's own corpus code runs on them)
        monkeypatch.setattr(generate, "item_request", lambda m, bench, it, s, params=None, seed_base=0: (
            None, None, {"model": m, "messages": [{"role": "user", "content": it["prompt"]}], "stream": False,
                         **(params or {}), "seed": 7}))
        monkeypatch.setattr(reasoning, "build_vartrack", lambda ctx, cpt, chain_len=4, seed=0: (
            f"vars {ctx} {seed}", None, "which value?"))
        monkeypatch.setattr(retrieval, "build_context", lambda ctx, cpt, seed=0: (f"haystack {ctx} {seed}", ["n"]))
        monkeypatch.setattr(retrieval, "make_question", lambda needles: "where is the needle?")
        monkeypatch.setattr(m76_ids, "prompt_messages", lambda item, cpt, chain_len=None: [
            {"role": "user", "content": f"long context {item['id']}"}])
        monkeypatch.setattr(m76_ids, "row_sampler_seed", lambda item: 11)
        (tmp_path / "ids.json").write_text(json.dumps(fake_ids_doc(model)))
        monkeypatch.setattr(S, "M76_IDS", tmp_path / "ids.json")
        monkeypatch.setattr(S, "c89_inputs", lambda root=None, workdir=None: fake_c89(model))
        write_exports(tmp_path / "wd")
        self.evidence = evidence
        monkeypatch.setattr(S, "evidence_ref", lambda repo: "refs/heads/evidence" if self.evidence else None)
        monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: [
            (f"{ref}:opencode_transcripts/M/java__e1.json", export_doc("ses_ev1"))])
        self.snap = make_snapshot(tmp_path / "snap")
        self.registry = tmp_path / "main_models.yaml"
        self.registry.write_text("models: []\n")
        self.arms = {s: arm(tmp_path, s) for s in S.SIDES}
        fx_body = {"model": model, "messages": [{"role": "user", "content": "identity fixture"}], "stream": False,
                   "max_tokens": 10}
        fx = [{"id": "math500-1", "kind": "capped", "bench": "math500", "body": fx_body, "body_sha256": S.body_sha(fx_body)},
              {"id": "visionqa", "kind": "vision", "bench": "visionqa", "body": {}, "body_sha256": "x"}]
        n = len(fake_ids(fx_body, True))
        write_cert(tmp_path / "cert", model, fx, {"today": {"math500-1": n, "visionqa": 1},
                                                  "r1": {"math500-1": n, "visionqa": 1}})
        self.heads = dict(zip(S.SIDES, heads))
        self.serve_heads = {S.TODAY: SERVE_TODAY, S.R1: SERVE_R1}
        self.snapshot_ok = snapshot
        self.args = SimpleNamespace(models=None, corpora=corpora, limit=limit, out_dir=str(tmp_path / "out"),
                                    registry=str(self.registry), cert_dir=str(tmp_path / "cert"), jobs=1,
                                    today_arm=str(self.arms["today"]), r1_arm=str(self.arms["r1"]),
                                    today_vlm_sha=S.TODAY_VLM, r1_vlm_sha=S.R1_VLM, today_serve_sha=S.TODAY_SERVE,
                                    r1_serve_sha=S.R1_SERVE, no_served_anchor=no_anchor,
                                    body_timeout=None, estimate_h=None)

    def loader(self, bench):
        if bench == "math500":
            return [{"id": "m1", "prompt": "What is 1+1?"}, {"id": "m2", "prompt": "What is 2+2?"}]
        if bench in REQUIRED_BENCHES:
            return [{"id": f"{bench}-1", "prompt": f"{bench}: what is 2+2?"}]
        raise RuntimeError("offline in tests")          # gpqa: gated, optional

    def resolver(self, hf, hub=None):
        self.hubs.append(hub)
        if not self.snapshot_ok:
            raise FileNotFoundError("not cached")
        return str(self.snap)

    def checkout(self, path):
        side = Path(path).parent.parent.name
        if Path(path).name == "mlx-serve":
            return {"head": self.serve_heads.get(side), "dirty": False, "dirty_entries": 0}
        return {"head": self.heads.get(side, HEAD_TODAY), "dirty": False, "dirty_entries": 0}

    def record_file(self):
        return self.out / S.record_files([self.model])[self.model]

    def run(self):
        return S.cmd_run(self.args, spawn=lambda side, wt: FakeWorker(side, wt, self), checkout=self.checkout,
                         loader=self.loader, resolver=self.resolver)

    @property
    def out(self):
        return Path(self.args.out_dir)

    def verdict(self):
        return json.loads((self.out / "verdict.json").read_text())


def test_run_pass_exit_0_and_report(tmp_path, monkeypatch, capsys):
    """A full run: every corpus at its stated size (only the gated gpqa does not load) -> PASS, exit 0."""
    rig = Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    v = rig.verdict()
    m = v["models"][MODEL]
    assert v["overall"] == "PASS" and m["verdict"] == "PASS", m["reasons"]
    assert v["certifying"] and v["claim_models"] == [MODEL]
    assert m["counts"]["text"]["pass"] == 16 and m["counts"]["identity"]["pass"] == 2
    assert {c: m["counts"][c]["expected"] for c in ("text", "a4", "a5", "c89", "identity")} == {
        "text": 8, "a4": 7, "a5": 122, "c89": 65, "identity": 1}
    assert m["counts"]["tg"]["expected"] == 180 and m["counts"]["tg"]["records"] == 360
    assert m["validation"]["negative"]["ok"] and m["validation"]["positive"]["ok"] and m["validation"]["anchor"]["ok"]
    assert list(v["corpus_notes"][MODEL]["text"]["not_loaded"]) == ["gpqa"]
    assert v["vision"][MODEL]["identity_visionqa"] == ["visionqa"]
    assert v["tg"]["read"] == {"workdir": 60, "evidence": 1} and v["tg"]["problems"] == []
    lines = (rig.out / f"{MODEL}.jsonl").read_text().splitlines()
    rec = json.loads(lines[0])
    assert rec["schema"] == S.SCHEMA_RECORD and "ids" not in rec["today"] and len(rec["today"]["sha256"]) == 64
    assert (rig.out / "RECERT.md").read_text().startswith("# Special-token criterion 2 recertification")
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_OK
    # a verdict.json that disagrees with its records refuses the report
    doc = rig.verdict()
    doc["models"][MODEL]["verdict"] = "FAIL"
    (rig.out / "verdict.json").write_text(json.dumps(doc))
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED


def test_run_fail_exit_3(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.r1_differs = "2+2"
    assert rig.run() == S.EXIT_FAIL
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "FAIL" and {f["item"] for f in m["listings"]["fail"]} == TEXT_FAIL_ITEMS


def test_run_provenance_fault_is_model_error_exit_2(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.bad_prefix = {S.R1}
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "ERROR" and any("not the arm's .venv" in r for r in m["reasons"])
    assert m["counts"]["text"]["records"] == 0            # its corpora were not run


def test_run_missing_snapshot_refuses_model_without_spawning(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch, snapshot=False)
    assert rig.run() == S.EXIT_REFUSED
    assert rig.spawned == [] and rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_run_smoke_exit_7(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch, limit=1, no_anchor=True)
    assert rig.run() == S.EXIT_SMOKE
    v = rig.verdict()
    assert v["smoke"] and v["overall"] == "SMOKE" and v["models"][MODEL]["counts"]["text"]["expected"] == 1


def test_no_served_anchor_outside_smoke_refuses(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch, no_anchor=True)
    assert rig.run() == S.EXIT_REFUSED and not (rig.out / "verdict.json").exists()


def test_wrong_head_refuses_before_any_worker(tmp_path, monkeypatch, capsys):
    rig = Rig(tmp_path, monkeypatch, heads=(HEAD_TODAY, "deadbeef" + "0" * 32))
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []
    assert "is not the stated" in capsys.readouterr().err


def test_existing_outputs_refuse(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.out.mkdir(parents=True)
    (rig.out / "manifest.json").write_text("{}")
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []


def test_missing_anchor_records_refuse(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    for f in (tmp_path / "cert").glob("full-*.json"):
        f.unlink()
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []


def test_worker_fault_restarts_and_retries_once(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.fault_once = {S.R1: 1}
    assert rig.run() == S.EXIT_OK
    prov = rig.verdict()["models"][MODEL]["provenance"]
    assert prov["retried"][0]["side"] == S.R1 and len(prov["restarts"]) == 1
    assert rig.spawned.count(S.R1) == 2


def test_body_fault_twice_is_the_bodys_error(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    orig = FakeWorker.answer

    def answer(self, msg):
        if msg["op"] == "body" and "2+2" in json.dumps(msg["body"]) and self.side == S.R1:
            raise S.WorkerFault("r1: injected (always)")
        return orig(self, msg)
    monkeypatch.setattr(FakeWorker, "answer", answer)
    assert rig.run() == S.EXIT_REFUSED
    m = rig.verdict()["models"][MODEL]
    assert m["verdict"] == "ERROR" and {e["item"] for e in m["listings"]["error"]} == TEXT_FAIL_ITEMS


def test_build_writes_manifest_only(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rc = S.cmd_build(rig.args, loader=rig.loader, resolver=rig.resolver)
    assert rc == S.EXIT_OK and rig.spawned == []
    man = json.loads((rig.out / "manifest.json").read_text())
    assert man["schema"] == S.SCHEMA_MANIFEST and man["models"][MODEL]["corpora"]["text"]["size"] == 8
    assert man["models"][MODEL]["corpus_problems"] == []
    assert S.cmd_build(rig.args, loader=rig.loader, resolver=rig.resolver) == S.EXIT_REFUSED


def test_unknown_model_or_corpus_refuses(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.args.models = "Not-A-Model"
    assert rig.run() == S.EXIT_REFUSED
    rig.args.models, rig.args.corpora = None, "text,bogus"
    assert rig.run() == S.EXIT_REFUSED


# ============================================================================================ worker (today side)
class FakeHTTP(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status_code, self.detail = status, detail


class ValidationError(Exception):
    def json(self, include_url=False):
        return json.dumps([{"loc": ["messages"], "msg": "bad"}])


def fake_fns(calls, *, compaction=False, raise_at=None):
    class Msg:
        def __init__(self, d):
            self.d = d

        def model_dump(self, exclude_none=False):
            return dict(self.d)

    class Req:
        def __init__(self, b):
            self.messages = [Msg(m) for m in b["messages"]]
            self.tools, self.tool_choice = b.get("tools"), b.get("tool_choice")

    class CR:
        @staticmethod
        def model_validate(b):
            calls.append("validate")
            if raise_at == "validate":
                raise ValidationError("bad")
            return Req(b)

    class GA:
        def to_template_kwargs(self):
            return {"enable_thinking": True}

    def step(name, ret=None, exc=None):
        def f(*a, **k):
            calls.append(name)
            if raise_at == name:
                raise exc or FakeHTTP(400, f"{name} refused")
            return ret(*a, **k) if callable(ret) else ret
        return f

    return {
        "ChatRequest": CR, "chat_compaction_enabled": lambda: compaction,
        "chat_message_to_prompt": step("to_prompt", lambda m: dict(m, normalised=True)),
        "with_transient_context": step("transient", lambda p, r, include_suffix=True: list(p)),
        "normalize_instruction_messages": step("normalize"),
        "ensure_effective_input": step("effective"),
        "prepare_chat_tool_choice": step("tool_choice", lambda p, t, c: (p, t, c)),
        "build_gen_args": step("gen_args", lambda r, p, tenant_id=None: GA(), exc=ValueError("bad sampling")),
        "get_cache_alignment_kwargs": lambda: {"preserve_thinking": True},
        "render_prompt": lambda *a, **k: calls.append(("render", a[3], k)) or "PROMPT",
        "apply_chat_template": object(), "prepare_inputs": lambda *a, **k: calls.append(("prep", k)) or
        {"input_ids": [[5, 6, 7]]}}


def test_today_render_follows_the_endpoint_order():
    calls = []
    body = {"messages": [{"role": "user", "content": "hi"}], "tool_choice": "auto"}
    out = W.today_render(body, "PROC", {"model_type": "qwen2"}, False, fake_fns(calls))
    assert out == "PROMPT"
    names = [c if isinstance(c, str) else c[0] for c in calls]
    assert names == ["validate", "to_prompt", "transient", "transient", "normalize", "effective", "tool_choice",
                     "gen_args", "render"]
    msgs, kw = calls[-1][1], calls[-1][2]
    assert msgs[0]["normalised"] and kw["tool_choice"] == "auto" and "preserve_thinking" not in kw
    assert kw["num_images"] == 0 and kw["video"] is None and kw["enable_thinking"] is True


def test_today_render_prefix_mode_adds_alignment_kwargs():
    calls = []
    W.today_render({"messages": [{"role": "user", "content": "hi"}]}, "P", {}, True, fake_fns(calls))
    assert calls[-1][2]["preserve_thinking"] is True


@pytest.mark.parametrize("raise_at,status", [("validate", 422), ("effective", 400), ("tool_choice", 400),
                                             ("gen_args", 400)])
def test_today_render_rejections(raise_at, status):
    with pytest.raises(W.Rejected) as e:
        W.today_render({"messages": [{"role": "user", "content": "hi"}]}, "P", {}, False, fake_fns([], raise_at=raise_at))
    assert e.value.status == status


def test_today_render_unsupported():
    with pytest.raises(W.Unsupported):
        W.today_render({"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "u"}}]}]},
                       "P", {}, False, fake_fns([]))
    with pytest.raises(W.Unsupported):
        W.today_render({"messages": [{"role": "user", "content": "x"}]}, "P", {}, False, fake_fns([], compaction=True))


def test_today_ids_flatten_and_add_special():
    calls = []
    ids, prompt = W.today_ids({"messages": [{"role": "user", "content": "x"}]}, "P", {"image_token_index": 9}, False,
                              True, fake_fns(calls))
    assert ids == [5, 6, 7] and prompt == "PROMPT"
    prep = [c for c in calls if isinstance(c, tuple) and c[0] == "prep"][0][1]
    assert prep["add_special_tokens"] is True and prep["image_token_index"] == 9 and prep["prompts"] == "PROMPT"


def test_literal_token_index():
    class Tok:
        def __call__(self, text, add_special_tokens=False, return_offsets_mapping=False):
            return {"input_ids": [1, 2, 3, 4], "offset_mapping": [(0, 3), (3, 6), (6, 9), (9, 12)]}
    prompt = "abcdefXYZjkl"
    assert W.literal_token_index(prompt, [1, 2, 3, 4], Tok(), [{"window": "efXY", "at": 2}], False) == 2
    assert W.literal_token_index(prompt, [1, 2, 3], Tok(), [{"window": "efXY", "at": 2}], False) is None
    assert W.literal_token_index(prompt, [1, 2, 3, 4], Tok(), [{"window": "nope", "at": 0}], False) is None


def test_worker_one_mode_today_and_r1(monkeypatch):
    w = W.Worker("today", fake_fns([]))
    w.model_dir, w.processor, w.config, w.add_special, w.tokenizer = "/m", "P", {}, False, None
    r = w.one_mode({"messages": [{"role": "user", "content": "x"}]}, False, None)
    assert r["ids"] == [5, 6, 7] and r["rejected"] is None
    w.fns = fake_fns([], raise_at="effective")
    assert w.one_mode({"messages": [{"role": "user", "content": "x"}]}, False, None)["rejected"]["status"] == 400

    class Unsup(Exception):
        pass
    seen = []

    def recertify(body, model_dir, prefix_policy):
        seen.append(prefix_policy)
        if body.get("unsupported"):
            raise Unsup("media")
        if body.get("http"):
            raise FakeHTTP(400, "nope")
        return {"today_ids": [1, 2], "new_ids": [1, 3], "identical": False, "affected": True, "rejected": None,
                "normalisation_differs": False, "thinking_literal": False, "profile": "p", "model": "m"}
    monkeypatch.setattr(W, "r1_function", lambda: (SimpleNamespace(RecertificationUnsupported=Unsup), recertify))
    w = W.Worker("r1")
    w.model_dir = "/m"
    r = w.one_mode({"messages": []}, True, None)
    assert r["ids"] == [1, 3] and r["today_ids"] == [1, 2] and r["affected"] is True and seen == [True]
    assert w.one_mode({"unsupported": 1}, False, None)["unsupported"] == "media"
    assert w.one_mode({"http": 1}, False, None)["rejected"]["new"]["status"] == 400


def test_worker_serve_protocol():
    out = io.StringIO()
    lines = io.StringIO('not json\n{"op": "body", "id": 1, "body": {}}\n{"op": "modules"}\n{"op": "close"}\n'
                        '{"op": "modules"}\n')
    assert W.serve("today", lines, out) == 0
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert len(replies) == 4
    assert replies[0]["ok"] is False and "JSONDecodeError" in replies[0]["error"]
    assert replies[1]["ok"] is False and replies[1]["id"] == 1 and "body before load" in replies[1]["error"]
    assert replies[2]["ok"] and isinstance(replies[2]["modules"], list)
    assert replies[3] == {"ok": True, "closed": True}


def test_worker_snapshot_shas_and_media_part(tmp_path):
    d = make_snapshot(tmp_path / "s")
    shas = W.snapshot_shas(str(d))
    assert set(shas) == {"config.json", "tokenizer.json", "tokenizer_config.json", "chat_template.jinja"}
    assert W.media_part({"messages": [{"content": [{"type": "text", "text": "a"}]}]}) is None
    assert "input_audio" in W.media_part({"messages": [{"content": [{"type": "input_audio"}]}]})


def test_arm_worker_protocol_channel_in_a_temporary_interpreter(tmp_path):
    """The worker source runs under `-c` with its replies on the original stdout even when libraries print (a
    throwaway 'arm' under tmp_path whose interpreter is this one -- never an arm worktree)."""
    wt = tmp_path / "fakearm"
    (wt / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, wt / ".venv" / "bin" / "python")
    w = S.ArmWorker("today", wt)
    try:
        rep = w.request({"op": "modules"}, 60)
        assert rep["ok"] and rep["modules"] == []
        assert w.request({"op": "close"}, 60) == {"ok": True, "closed": True}
    finally:
        w.kill()


def test_arm_worker_refuses_without_interpreter(tmp_path):
    with pytest.raises(Refused):
        S.ArmWorker("today", tmp_path / "noarm")


def test_digest_and_canon_agree():
    assert S.digest([1, 2]) == sha256_bytes(canon([1, 2])) and S.digest(None) is None
