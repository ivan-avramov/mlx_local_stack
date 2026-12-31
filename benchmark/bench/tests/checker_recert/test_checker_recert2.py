"""Checker's delivery 2 tests for `bench.stl_recert` candidate 2 (fix round 1). Tags as in delivery 1:
[DEFECT] reproduces a defect, [INVARIANT] preserves a specified invariant, [NEW] exercises specified behaviour.
Harness: the implementer's `Rig` (fakes; no subprocess, no model)."""
import json
from pathlib import Path

import pytest

from bench import stl_recert as S
from bench.tests import test_stl_recert as T

MODEL = T.MODEL


# ------------------------------------------------------------------------------------------------------ [DEFECT]
# WITHDRAWN in delivery 3: `test_tg_slots_that_collapse_or_are_absent_are_accounted_per_export_in_the_manifest` encoded
# delivery 2's acceptance of `absent` slots, which fix 1 of round 2 overturns (the sample is drawn only from exports whose
# first turn calls a tool; none eligible is ERROR). Replaced by `test_checker_recert3.py::test_amended_no_eligible_export_is_error`.


# ------------------------------------------------------------------------------------------------------ [INVARIANT]
def test_explicit_full_corpora_list_in_another_order_is_a_certifying_run(tmp_path, monkeypatch):
    """[INVARIANT] naming every corpus (any order) is not PARTIAL."""
    rig = T.Rig(tmp_path, monkeypatch, corpora="vision,tg,identity,c89,a5,a4,text")
    assert rig.run() == S.EXIT_OK
    assert rig.verdict()["overall"] == "PASS"


@pytest.mark.parametrize("corpora", ["text", "tg,identity", "text,a4,a5,c89,identity,tg"])
def test_any_corpora_subset_never_exits_0(tmp_path, monkeypatch, corpora):
    """[INVARIANT] fix 5: a subset is PARTIAL exit 7, labelled, with the verdict file marking it non-certifying."""
    rig = T.Rig(tmp_path, monkeypatch, corpora=corpora)
    assert rig.run() == S.EXIT_PARTIAL
    v = rig.verdict()
    assert v["overall"] == "PARTIAL" and v.get("partial")
    assert "PARTIAL" in (rig.out / "RECERT.md").read_text().upper()


def test_record_stems_are_collision_free_for_nasty_names():
    """[INVARIANT] fix 9: one-to-one, no separators, no hidden / dot files, '%' escaped."""
    names = ["mlx-community/Qwen2.5-1.5B-Instruct-4bit", "mlx-community%2FQwen2.5-1.5B-Instruct-4bit", "a/b", "a%2Fb",
             "a%252Fb", "a b", "a+b", "a\\b", ".hidden", "..", ".", "é", "e\u0301", "a:b", "a\nb", "x" * 200]
    stems = [S.record_stem(n) for n in names]
    assert len(set(stems)) == len(names)
    for s in stems:
        assert "/" not in s and "\\" not in s and "\n" not in s and not s.startswith(".")
    # decode back (percent-encoding is reversible)
    from urllib.parse import unquote
    assert [unquote(s) for s in stems][:4] == names[:4]


def test_record_files_refuse_names_that_collide_with_the_runs_own_files():
    """[INVARIANT] a model whose stem equals a run file stem is refused, not overwritten."""
    for reserved in ("manifest", "verdict", "tg-scan", "RECERT"):
        with pytest.raises(Exception):
            S.record_files([reserved])


def test_worker_argv_carries_no_busy_string_for_either_side():
    """[INVARIANT] fix 8 on the real constants: chain_ops.BUSY vs the argv `worker_argv` builds, and the worker source
    does contain such a string (the reason the source is not passed via -c)."""
    from bench import chain_ops
    for side in S.SIDES:
        argv = S.worker_argv(side, Path("/arms") / side)
        assert not [b for b in chain_ops.BUSY for x in argv if b in x], argv
        assert "-B" in argv
    assert any(b in S.WORKER_FILE.read_text() for b in chain_ops.BUSY)


# ------------------------------------------------------------------------------------------------------ [NEW]
def test_emulation_disagreement_on_a_full_run_is_listed_in_verdict_and_readout_not_counted(tmp_path, monkeypatch):
    """[NEW, judgement call 3] one body whose r1 `today_ids` differ from the extractor's: the model still PASSes (the
    spec's PASS rule does not mention emulation), the body is listed, never in the pass count, and the readout shows it."""
    rig = T.Rig(tmp_path, monkeypatch)
    orig = T.FakeWorker.answer

    def answer(self, msg):
        out = orig(self, msg)
        if msg["op"] == "body" and self.side == S.R1 and "2+2" in json.dumps(msg["body"]):
            for m in out["modes"].values():
                m["today_ids"] = list(m["today_ids"]) + [123456]
        return out
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    rc = rig.run()
    m = rig.verdict()["models"][MODEL]
    assert rc == S.EXIT_OK and m["verdict"] == "PASS"
    assert len(m["listings"]["emulation_disagrees"]) >= 2
    assert m["counts"]["text"]["emulation_disagrees"] >= 2
    n_text = m["counts"]["text"]["records"]
    assert m["counts"]["text"]["pass"] == n_text - m["counts"]["text"]["emulation_disagrees"]
    assert "emulation_agrees false" in (rig.out / "RECERT.md").read_text()


def test_full_run_total_equals_manifest_total_for_every_corpus(tmp_path, monkeypatch):
    """[NEW] no body missing from the totals: records per corpus (both modes) == 2 x manifest items, per model."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    man = json.loads((rig.out / "manifest.json").read_text())
    v = rig.verdict()["models"][MODEL]
    for corpus, c in man["models"][MODEL]["corpora"].items():
        assert v["counts"][corpus]["expected"] == c["size"] == len(c["items"])
        assert v["counts"][corpus]["records"] == 2 * c["size"], corpus
    lines = rig.record_file().read_text().splitlines()
    assert len(lines) == sum(2 * c["size"] for c in man["models"][MODEL]["corpora"].values())


def test_one_dropped_record_line_makes_report_refuse_on_a_full_run(tmp_path, monkeypatch):
    """[NEW] fix 14 with a body removed from the record file of a certifying run."""
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    f = rig.record_file()
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[2:]) + "\n")
    from types import SimpleNamespace
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED


def test_affected_none_from_r1_on_a_full_run_is_error_exit_2(tmp_path, monkeypatch):
    """[NEW] fix 2 end to end: r1 omits `affected` for one body."""
    rig = T.Rig(tmp_path, monkeypatch)
    orig = T.FakeWorker.answer

    def answer(self, msg):
        out = orig(self, msg)
        if msg["op"] == "body" and self.side == S.R1 and "2+2" in json.dumps(msg["body"]):
            for m in out["modes"].values():
                m["affected"] = None
        return out
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR"


def test_hello_markers_reach_the_scan_and_make_a_marker_body_literal(tmp_path, monkeypatch):
    """[NEW] fix 6 end to end: a marker only a side reports at hello makes a body quoting it a literal body."""
    rig = T.Rig(tmp_path, monkeypatch)
    orig = T.FakeWorker.answer

    def answer(self, msg):
        out = orig(self, msg)
        if msg["op"] == "hello":
            out["thinking_markers"] = ["<think>", "[[ZZ-THINK]]"]
        return out
    monkeypatch.setattr(T.FakeWorker, "answer", answer)
    from bench import generate
    prev = generate.item_request

    def quoting(m, bench, it, s, params=None, seed_base=0):
        r = prev(m, bench, it, s, params=params, seed_base=seed_base)
        if it["id"] == "m2":
            r[2]["messages"][0]["content"] = "quote [[ZZ-THINK]] here"
        return r
    monkeypatch.setattr(generate, "item_request", quoting)
    rig.run()
    lit = rig.verdict()["models"][MODEL]["listings"]["literal"]
    assert any(x["item"] == "m2" and "[[ZZ-THINK]]" in x["spellings"] for x in lit)
