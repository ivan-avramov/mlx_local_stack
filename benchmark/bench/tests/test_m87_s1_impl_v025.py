"""M87 stage 1 instruments, spec `m87-s1 measure` v0.2.5 (panel round 1, fix round 7): one or more tests per rule, each
failing on the v0.2.4 instruments and passing on v0.2.5. Fakes first (no model, no GPU, no router); V's real tokenizer /
config and the stack's mlx-vlm object store where named (skipped with the reason when absent); the committed I1 records
under `benchmark/results/m87/s1/i1/` for the real record shapes."""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import types
from pathlib import Path

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m87_s1_transient as I1  # noqa: E402

s34 = MS.s34
G = 1 << 30
REPO = Path(__file__).resolve().parents[3]
I1_DIR = REPO / "benchmark" / "results" / "m87" / "s1" / "i1"


# ============================================================================================================ fixtures
@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87v025")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def records(world):
    root = world["root"] / "runs"
    root.mkdir()
    out = {}
    for arm in MS.ARMS:
        rc, path, _ = S.run_arm(world, arm, root)
        assert rc == MS.EXIT_PASS, arm
        out[arm] = json.loads(path.read_text())
    return out


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def verdict(world, recs, tok="fake"):
    return MS.compare(recs, *ctx(world), tokenizer=S.FakeTok() if tok == "fake" else tok,
                      source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def set_reply(row, field, text):
    row["reply"][field] = text
    row["identity"][f"{field}_sha256"] = MS.reply_digest(field, text)
    row["identity_sha256"] = MS.sha256_bytes(MS.canon(row["identity"]))


def set_route(world, row, route, b):
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == row["id"])
    tid = list(world["ids"][row["id"]][: f["fixed_len"]]) + row["prompt_ids_tail"]
    row["route"]["route"], row["route"]["restored_tokens"] = route, b
    row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
    row["expected_prefix_sha256"] = MS.fingerprint(tid, b)
    if row.get("cached_tokens") is not None:
        row["cached_tokens"] = b


def run_arm_with(world, arm, root, cls=S.FakeLive, **knobs):
    out = root / f"{arm}.json"
    made = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = cls(arm, wt, world["schedule_doc"])
        for k, v in knobs.items():
            setattr(f, k, v)
        made["live"] = f
        return f
    rc = MS.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, made.get("live")


def aborted(out: Path) -> dict:
    return json.loads(out.with_name(out.name + ".aborted.json").read_text())


# ============================================================ I2. Inputs, not JSON; compare refuses without a tokenizer
def test_bodies_differing_only_in_an_unrendered_field_are_the_same_input():
    """Two repeats whose raw bodies differ (a server-generated tool-call id the template does not render) but whose sent
    token ids and non-rendered controls are equal are the same input; a different control (seed) is a different input."""
    a = {"id": "x", "ids_sha256": "i" * 64, "sent_body_sha256": "a" * 64, "sent_controls_sha256": "c" * 64,
         "identity_sha256": "s", "route": {"route": "apc", "restored_tokens": 5}, "partition": [5, 1, 0],
         "expected_prefix_sha256": "p"}
    b = dict(a, sent_body_sha256="b" * 64)
    assert MS.stability({1: {"x": a}, 2: {"x": b}}, "x")["history"] is True
    assert MS.input_key(a) == MS.input_key(b)
    c = dict(a, sent_controls_sha256="d" * 64)
    assert MS.stability({1: {"x": a}, 2: {"x": c}}, "x")["history"] is False


def test_rows_record_their_non_rendered_controls(records):
    for rec in records.values():
        for p in rec["processes"]:
            for r in p["rows"]:
                assert isinstance(r.get("sent_controls_sha256"), str), r["id"]


def test_library_compare_refuses_without_a_tokenizer(world, records):
    v = MS.compare(S.deep(records), *ctx(world))
    assert v["overall"] == "REFUSED" and v["exact_bound"]["history_rendering"] is False
    assert {c["verdict"] for c in v["checks"].values()} == {"INCONCLUSIVE"}
    assert all(c.get("refused") for c in v["checks"].values())


def test_library_compare_refuses_a_tokenizer_that_does_not_reproduce_the_ids(world, records):
    v = MS.compare(S.deep(records), *ctx(world), tokenizer=S.DriftTok())
    assert v["overall"] == "REFUSED" and "does not reproduce" in v["exact_bound"]["reason"]


def failing_tok(name):
    raise OSError("not in the local cache")


def test_cli_compare_refuses_rc2_and_writes_nothing_without_the_tokenizer(world, records, tmp_path):
    paths = {arm: S.dump(tmp_path / f"{arm}.json", rec) for arm, rec in records.items()}
    out = tmp_path / "v.json"
    a = argparse.Namespace(schedule=str(world["schedule"]), proof=str(world["proof"]), out=str(out),
                           tokenizer_factory="bench.tests.test_m87_s1_impl_v025:failing_tok",
                           **{arm: str(p) for arm, p in paths.items()})
    assert MS.cmd_compare(a) == MS.EXIT_REFUSED and not out.exists()
    a.tokenizer_factory = "bench.tests.m87_s1_impl_support:drift_tok"
    assert MS.cmd_compare(a) == MS.EXIT_REFUSED and not out.exists()


# ===================================================================== I2. The exact bound is the worker's retention
def worker_retained(tok, msgs, tkw, prompt, content, render):
    """The worker's own computation (`mlx_vlm.server.openai`): the boundary, then the canonical assistant suffix."""
    from mlx_vlm.server.openai import _canonical_assistant_suffix, _retention_boundary
    b = _retention_boundary(prompt_ids=prompt, messages=msgs, tokenizer=tok, render=render, template_kwargs=tkw)
    suf = _canonical_assistant_suffix(answer_text=content, prompt_ids=prompt, boundary=b, messages=msgs, tokenizer=tok,
                                      render=render, template_kwargs=tkw, tool_calls_present=False)
    return None if b is None or suf is None else list(prompt[:b]) + list(suf)


def test_retention_is_the_workers_computation_on_the_fake_template():
    tok = S.FakeTok()
    tkw = {"enable_thinking": True}
    msgs = [{"role": "user", "content": "q"}]
    prompt = MS.templated_ids(tok, msgs, None, tkw)

    def render(ms, **kw):
        return tok.apply_chat_template(ms, tokenize=False, **kw)
    reply = {"content": "\n\nans\n", "reasoning": "r", "tool_calls": []}
    got = MS.retention_ids(tok, msgs, None, tkw, prompt, reply)
    assert got == worker_retained(tok, msgs, tkw, prompt, "\n\nans\n", render)
    # sliced at the dummy user turn, content stripped of newlines: the history rendering of "ans"
    assert got == MS.templated_ids(tok, msgs + [{"role": "assistant", "content": "ans"}], None, tkw,
                                   add_generation_prompt=False)


def test_a_tool_call_or_empty_reply_retains_nothing():
    tok = S.FakeTok()
    tkw = {"enable_thinking": True}
    msgs = [{"role": "user", "content": "q"}]
    prompt = MS.templated_ids(tok, msgs, None, tkw)
    calls = [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]
    assert MS.retention_ids(tok, msgs, None, tkw, prompt, {"content": "x", "tool_calls": calls}) is None
    assert MS.retention_ids(tok, msgs, None, tkw, prompt, {"content": "\n\n", "tool_calls": []}) is None


def test_history_renderings_hold_no_entry_for_a_tool_call_reply(world, records):
    sdoc, _, ids, _, _, _ = ctx(world)
    by = MS.rows_of(records["new1"])[1]
    h = MS.history_renderings(sdoc, ids, by, S.FakeTok(), sdoc.get("template_kwargs"))
    assert "tool/D/t1" in by and by["tool/D/t1"]["reply"]["tool_calls"]
    assert "tool/D/t1" not in h
    assert not any(by[rid]["kind"] == "cancel" for rid in h)          # a cancelled request: its sent ids only


@pytest.fixture(scope="module")
def real_tok():
    try:
        from transformers import AutoTokenizer
    except ImportError as e:
        pytest.skip(f"transformers unavailable: {e}")
    try:
        return AutoTokenizer.from_pretrained(MS.W.TOKENIZER, local_files_only=True)
    except (OSError, ValueError) as e:
        pytest.skip(f"V's tokenizer is not in the local HF cache: {type(e).__name__}: {e}")


@pytest.fixture(scope="module")
def v_config():
    try:
        cfg, _ = MS._v_config(None)
    except MS.Refused as e:
        pytest.skip(f"V's config.json is not readable: {e}")
    return cfg


def test_retention_mirror_equals_the_worker_function_on_vs_real_template(real_tok, v_config):
    """The driver's retention (its own render) against the worker's `_canonical_assistant_suffix` with the worker's render
    (`prompt_utils.apply_chat_template(processor, config, ..., num_images=0, num_audios=0)`), V's tokenizer / template."""
    from mlx_vlm.prompt_utils import apply_chat_template
    tkw = MS.served_template_kwargs({"generation_defaults": {"reasoning_effort": "medium", "enable_thinking": True}})
    m1 = [{"role": "user", "content": "Here is some code:\n\ndef f(x):\n    return x + 1\n\nIn one sentence: what does "
                                      "this code do?"}]
    content = "\nIt returns its argument plus one, a small increment helper.\n"

    def wrender(msgs, **kw):
        return apply_chat_template(real_tok, v_config, msgs, num_images=0, num_audios=0, tools=None, **kw)
    prompt = MS.templated_ids(real_tok, m1, None, tkw)
    assert prompt == real_tok.encode(wrender(m1, add_generation_prompt=True, **tkw), add_special_tokens=False)
    mine = MS.retention_ids(real_tok, m1, None, tkw, prompt, {"content": content, "tool_calls": []})
    assert mine is not None and mine == worker_retained(real_tok, m1, tkw, prompt, content, wrender)
    t2 = MS.templated_ids(real_tok, m1 + [{"role": "assistant", "content": content.strip("\n")},
                                          {"role": "user", "content": MS.T2_USER}], None, tkw)
    assert MS.lcp(mine, t2) == len(mine) > MS.lcp(prompt, t2)


def test_no_credit_for_an_earlier_generated_span():
    j = list(range(100))
    inside = j + [1000 + k for k in range(30)] + [9] * 50
    sdoc = {"requests": [{"id": "j", "case": "c", "fixed_len": 100}, {"id": "inside", "case": "c", "fixed_len": 180}]}
    rows_ = {k: {"id": k, "prompt_ids_tail": [], "identity": {"completion_tokens": 200}} for k in ("j", "inside")}
    assert MS.exact_hi(sdoc, {"j": j, "inside": inside}, rows_)["inside"] == (100 + MS.HI_SLACK, "j")


# ==================================================================================== I2. What is observed (the label)
def test_rows_label_the_prefix_hash_expected_and_the_verdict_says_what_is_observed(world, records):
    for rec in records.values():
        for p in rec["processes"]:
            for r in p["rows"]:
                assert "expected_prefix_sha256" in r and "prefix_fingerprint" not in r
    v = verdict(world, records)
    assert "EXPECTED" in v["observed"]["expected_prefix_sha256"] and "I1" in v["observed"]["restored_content_identity"]


def test_a_legacy_prefix_fingerprint_label_is_still_validated(world, records):
    recs = S.deep(records)
    r = rows(recs["new1"], "edit/E/t2")[0]
    r["prefix_fingerprint"] = r.pop("expected_prefix_sha256")
    assert verdict(world, recs)["overall"] == "PASS"
    r["prefix_fingerprint"] = "0" * 64
    with pytest.raises(MS.Refused, match="prefix"):
        verdict(world, recs)


def test_both_prefix_labels_with_different_values_refuse_as_ambiguous(world, records):
    """Follow-up (decision 2 reversed): no preferred label. Both labels with different values: an ambiguous (corrupted)
    record refuses, whichever of the two is right; both labels equal is judged as the single label."""
    for wrong in ("expected_prefix_sha256", "prefix_fingerprint"):
        recs = S.deep(records)
        r = rows(recs["new1"], "edit/E/t2")[0]
        r["prefix_fingerprint"] = r["expected_prefix_sha256"]
        assert verdict(world, recs)["overall"] == "PASS"
        r[wrong] = "0" * 64
        with pytest.raises(MS.Refused, match="ambiguous"):
            verdict(world, recs)


# ======================================================================================= I2. Witnesses (rule (a))
def test_a_compaction_only_request_is_not_a_transparency_witness(world, records):
    v = verdict(world, records)
    wit = v["checks"]["a_new1"]["witnesses"]
    assert wit and set(v["checks"]["a_new1"]["witness_kind"][wit[0]]) <= {"restore", "expanded_slot"}
    recs = S.deep(records)
    for rid in wit:                                    # every witness: its restore replaced by a compaction of another chat
        for r in rows(recs["new1"], rid):
            ws = r["apc_memory"]["windows"]
            r["apc_memory"]["windows"] = [S.FakeLive.win("compact") if w["kind"] == "restore" else w for w in ws]
    a = verdict(world, recs)["checks"]["a_new1"]
    assert not a["witnesses"] and a["verdict"] == "INCONCLUSIVE"
    # v0.2.6 (required windows by route facts): a restoring route whose restore window became a compaction lacks a
    # required window -- its report is unusable, not a compaction-only row
    for rid in wit:
        r = rows(recs["new1"], rid)[0]
        if r["route"]["route"] != "live":
            assert rid in a["compaction_only"] or any("restore" in x for x in MS.required_window_problems(r)), rid


def test_a_required_control_lost_from_the_compared_set_blocks_pass(world, records):
    recs = S.deep(records)
    for r in rows(recs["new4"], "alt/A/t1"):           # it converts on new4: no longer a control
        r["apc_memory"]["windows"].insert(1, S.FakeLive.win("compact"))
    v = verdict(world, recs)
    a = v["checks"]["a_new1"]
    assert "alt/A/t1" in v["controls_disproved"] and "alt/A/t1" in a["lost_controls"]
    assert a["verdict"] == "INCONCLUSIVE" and any("required control not in the compared set" in x for x in a["inconclusive"])
    assert v["overall"] != "PASS"


# ================================================================================================ I2. Loss attribution
def _shortfall(world, recs):
    for r in rows(recs["new1"], "pressure/P/t2"):
        set_route(world, r, "cold", 0)
    return recs


def test_a_loss_recorded_before_the_last_store_does_not_explain_a_shortfall(world, records):
    recs = _shortfall(world, S.deep(records))
    for k, r in enumerate(rows(recs["new1"], "pressure/R/t1")):     # the eviction moved before P's last store
        p1 = rows(recs["new1"], "pressure/P/t1")[k]
        p1["apc_memory"]["losses"] = list(p1["apc_memory"]["losses"]) + list(r["apc_memory"]["losses"])
        r["apc_memory"]["losses"] = []
    c = verdict(world, recs)["checks"]["c_new1"]
    # v0.2.7 (Sol 7): the stored state with no loss recorded after it is a GATED shortfall (FAIL); `unattributed` is now
    # the descriptive no-store case
    assert c["verdict"] == "FAIL" and any("recorded no loss covering it" in x for x in c["fail"])
    assert [u["request"] for u in c["gated_shortfalls"]] == ["pressure/P/t2", "pressure/P/t2"]


def test_a_loss_after_the_last_store_and_before_the_miss_explains_it(world, records):
    c = verdict(world, _shortfall(world, S.deep(records)))["checks"]["c_new1"]
    assert c["verdict"] == "PASS" and not c["unattributed_shortfalls"]
    got = [s for s in c["explained_shortfalls"] if s["losses"]]
    # v0.2.7 (Sol 7): the store is the worker's own store event (was `last_stored_by`, inferred from the rows)
    assert got and all([q["request"] for q in s["qualifying_stores"]] == ["pressure/P/t1"] for s in got)
    assert all({x["recorded_in"] for x in s["losses"]} == {"pressure/R/t1"} for s in got)


# ================================================================================================ I2 / I3. Digests, scrub
def test_a_digest_not_matching_its_stored_reply_is_a_corrupted_record(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t1"):
        r["identity"]["reasoning_sha256"] = "0" * 64
        r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    with pytest.raises(MS.Refused, match="corrupted"):
        verdict(world, recs)


def test_a_differing_response_fails_identity(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t1"):
        set_reply(r, "reasoning", "another thought")
    v = verdict(world, recs)
    assert v["overall"] == "FAIL" and "alt/A/t1" in v["checks"]["c_new1"]["fail"]


def test_a_scrubbed_reply_field_is_flagged_and_keeps_its_capture_digest(world, records):
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    rec = S.deep(records["new1"])
    r = rows(rec, "alt/A/t1")[0]
    captured = "thinking under /fake/home/user/project"        # the digest is the capture's, before the scrub
    r["identity"]["reasoning_sha256"] = MS.reply_digest("reasoning", captured)
    r["identity_sha256"] = MS.sha256_bytes(MS.canon(r["identity"]))
    r["reply"]["reasoning"] = "thinking under $HOME/project"
    r["reply_scrubbed"] = ["reasoning"]
    assert MS.record_problems(rec, "new1", sdoc, ssha, ids, isha, proof, psha) == []
    r["reply_scrubbed"] = []                                     # unflagged: a corrupted record
    assert any("corrupted" in x for x in MS.record_problems(rec, "new1", sdoc, ssha, ids, isha, proof, psha))


def test_the_scrub_flag_is_taken_at_capture():
    home = str(Path.home())
    assert MS.scrubbed_fields({"content": f"see {home}/x", "reasoning": "r", "tool_calls": []}) == ["content"]
    assert MS.scrubbed_fields({"content": "c", "reasoning": "r", "tool_calls": []}) == []


# ===================================================================================== I2 / I3. Attribution, transport
class Resp:
    def __init__(self, lines):
        self.lines = [(x + "\n").encode() for x in lines]
        self.closed = False

    def __iter__(self):
        return iter(self.lines)

    def close(self):
        self.closed = True


def chunk(text="tok", finish=None):
    # v0.2.7 (Sol 9): every data chunk carries the stream's request id (a chunk without one aborts)
    return "data: " + json.dumps({"id": "r", "choices": [{"delta": {"content": text}, "finish_reason": finish}]})


def live_cancel(monkeypatch, lines, after=3):
    monkeypatch.setattr(s34, "post_raw", lambda path, body, headers, timeout: Resp(lines))
    obj = MS.M87Live.__new__(MS.M87Live)
    return obj.chat_cancel("r", {}, {}, after, 5.0)


def test_a_cancel_closed_at_the_cut_is_affirmed(monkeypatch):
    got = live_cancel(monkeypatch, [chunk(), chunk(), chunk(), chunk()])
    assert got["closed_at_cut"] is True and got["ended"] == "cut" and got["chunks_received"] == 3


def test_an_eof_before_the_cut_without_a_finish_is_a_transport_fault(monkeypatch):
    with pytest.raises(MS.Transport, match="EOF"):
        live_cancel(monkeypatch, [chunk(), chunk()])


def test_a_finish_before_the_cut_is_a_late_cancel_not_closed_at_the_cut(monkeypatch):
    got = live_cancel(monkeypatch, [chunk(), chunk(finish="stop")])
    assert got["closed_at_cut"] is False and got["ended"] == "finish"


def test_a_cancel_without_affirmative_cut_evidence_is_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "cancel/C/t2"):
        r["cancel"].update(closed_at_cut=False, ended="finish")
    assert verdict(world, recs)["checks"]["cancel_new1"]["verdict"] == "INCONCLUSIVE"


class StuckCancel(S.FakeLive):
    """A worker that never finishes cleaning up a cancelled request."""

    def chat_cancel(self, *a, **kw):
        out = super().chat_cancel(*a, **kw)
        self.in_flight = 1
        return out


def test_a_cleanup_timeout_aborts_before_any_retry(world, tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "CANCEL_CLEANUP_S", 0.05)
    rc, out, live = run_arm_with(world, "new1", tmp_path, cls=StuckCancel)
    assert rc == MS.EXIT_ABORT
    rec = aborted(out)
    assert "retry is not sent" in rec["abort"]
    served = [r["id"] for p in rec.get("processes") or [] for r in p.get("rows") or []]
    assert "cancel/C/t2r" not in served


class DupTerminal(S.FakeLive):
    """Two terminal memory records carry the cancelled request's id: an ambiguous join."""

    def chat_cancel(self, *a, **kw):
        out = super().chat_cancel(*a, **kw)
        if self.terminal:
            self.terminal.append(json.loads(json.dumps(self.terminal[-1])))
        return out


def test_an_ambiguous_request_id_join_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, cls=DupTerminal)
    assert rc == MS.EXIT_ABORT and "attribution fault" in aborted(out)["abort"]


class OtherLatest(S.FakeLive):
    """/metrics latest names another request than the route line."""

    def worker_metrics(self):
        m = super().worker_metrics()
        if m.get("latest"):
            m["latest"] = dict(m["latest"], request_id="chatcmpl-someone-else")
        return m


def test_a_contradicting_metrics_request_id_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, cls=OtherLatest)
    assert rc == MS.EXIT_ABORT and "attribution fault" in aborted(out)["abort"]


def test_rows_record_how_their_memory_report_was_joined(records):
    joins = {r.get("apc_memory_join") for p in records["new1"]["processes"] for r in p["rows"]}
    assert joins <= {"request_id", "count"} and "request_id" in joins


# ======================================================================================== I2 / I3. Runtime binding
def test_the_runtime_comes_from_the_arms_own_interpreter_and_is_recorded(world, records):
    rt = records["new1"]["runtime"]
    assert rt["resolved_by"].startswith(str(MS.ARM_PYTHON)) and rt["mlx"] == S.FAKE_MLX
    assert rt["expected_worker_argv"] == S.fake_worker_argv("new1")
    assert rt["mlx_vlm"]["revision"] == s34.arm_pins(world["arms"]["new1"])["submodules"]["src/mlx-vlm"]["checked_out"]


@pytest.mark.parametrize("over,needle", [
    ({"mlx_vlm": "/elsewhere/site-packages/mlx_vlm/__init__.py"}, "mlx_vlm resolves"),
    ({"mlx_serve": "/elsewhere/site-packages/mlx_serve/__init__.py"}, "mlx_serve resolves"),
    ({"python": "/usr/bin/python3"}, "interpreter"),
    ({"argv": None}, "no worker argv"),
])
def test_a_runtime_outside_the_arm_worktree_refuses(world, tmp_path, capsys, over, needle):
    wt = world["arms"]["new1"]
    S.write_arm_python(wt, "new1", **over)
    try:
        rc = MS.cmd_run(S.run_args(world, "new1", tmp_path / "x.json"),
                        live_factory=lambda *a, **k: pytest.fail("launched despite a refused runtime"))
    finally:
        S.write_arm_python(wt, "new1")
    assert rc == MS.EXIT_REFUSED and needle in capsys.readouterr().err
    assert not list(tmp_path.glob("*.json"))


def test_a_missing_arm_interpreter_refuses(world, tmp_path, capsys):
    wt = world["arms"]["new2"]
    py = wt / MS.ARM_PYTHON
    keep = py.read_text()
    py.unlink()
    try:
        rc = MS.cmd_run(S.run_args(world, "new2", tmp_path / "x.json"),
                        live_factory=lambda *a, **k: pytest.fail("launched"))
    finally:
        py.write_text(keep)
        py.chmod(0o755)
    assert rc == MS.EXIT_REFUSED and "interpreter" in capsys.readouterr().err


def test_the_runtime_probe_is_never_an_import_in_the_driver(world, monkeypatch):
    """The probe runs the arm's interpreter in a subprocess (`-I -c`): the driver's own mlx_vlm is irrelevant."""
    seen = {}
    real = MS.subprocess.run

    def spy(cmd, **kw):
        seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
        return real(cmd, **kw)
    monkeypatch.setattr(MS.subprocess, "run", spy)
    rt = MS.probe_arm_runtime(world["arms"]["new1"], world["arms"]["new1"] / MS.REGISTRY)
    assert seen["cmd"][0] == str(world["arms"]["new1"] / MS.ARM_PYTHON) and seen["cmd"][1:3] == ["-I", "-c"]
    assert seen["cwd"] == str(world["arms"]["new1"]) and rt["argv"] == S.fake_worker_argv("new1")


def test_a_worker_argv_other_than_the_registry_derived_one_aborts(world, tmp_path):
    argv = S.fake_worker_argv("new2") + ["--prefill-step-size", "1024"]
    rc, out, live = run_arm_with(world, "new2", tmp_path, worker_argv=argv)
    assert rc == MS.EXIT_ABORT and "registry-derived" in aborted(out)["abort"] and live.requests == 0


def test_worker_argv_problems_cover_the_entry_point_and_every_flag(tmp_path):
    exp = ["python", "-m", "mlx_vlm.server", "--model", "m", "--kv-bits", "4"]
    assert MS.worker_argv_problems(exp, exp, tmp_path) == []
    assert MS.worker_argv_problems(exp[:-1] + ["8"], exp, tmp_path)
    outside = ["/elsewhere/bin/mlx_vlm.server", "--model", "m", "--kv-bits", "4"]
    assert any("outside the arm worktree" in x for x in MS.worker_argv_problems(outside, exp, tmp_path))


# ================================================================================================= I3. capacity
def W_(kind, **kw):
    return S.FakeLive.win(kind, **kw)


def contiguous(*kinds, start=21 << 30, cache=1 << 30):
    return [W_(k, start=start, cache=cache) for k in kinds]


def cap_row(ws, **over):
    kinds = {w.get("kind") for w in ws if isinstance(w, dict)}
    r = {"id": "r0", "prompt_tokens": 100, "frozen_prompt_tokens": 100,
         # fix 8b (F16): the facts the required-window rule needs, consistent with the windows
         "route": {"route": "apc" if "restore" in kinds else "live", "restored_tokens": 40 if "restore" in kinds else 0,
                   "prefill_tokens": 50 if "prefill" in kinds else 0},
         "identity": {"completion_tokens": 10 if "decode" in kinds else 0},
         "apc_memory": {"windows": ws, "limit_bytes": MS.LIMIT_BYTES}}
    r.update(over)
    return r


def gate(rows_, **kw):
    d = dict(limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1}, expected_requests=len(rows_))
    d.update(kw)
    return MS.capacity_gate(rows_, **d)


def test_a_contiguous_admission_to_retire_set_passes():
    assert gate([cap_row(contiguous("admission", "prefill", "decode", "retire"))])["verdict"] == "PASS"


def test_a_gap_in_the_window_set_is_inconclusive():
    ws = contiguous("admission", "prefill", "decode", "retire")
    ws[2] = W_("decode", start=22 << 30)                       # starts where prefill did not end
    g = gate([cap_row(ws)])
    assert g["verdict"] == "INCONCLUSIVE" and any("gap" in x for x in g["inconclusive"])


def test_a_set_not_running_admission_to_retire_is_inconclusive():
    g = gate([cap_row(contiguous("prefill", "decode"))])
    assert g["verdict"] == "INCONCLUSIVE" and any("admission to retire" in x for x in g["inconclusive"])


def test_a_window_without_cache_limit_is_inconclusive():
    ws = contiguous("admission", "prefill", "retire")
    del ws[1]["cache_limit"]
    g = gate([cap_row(ws)])
    assert g["verdict"] == "INCONCLUSIVE" and any("cache_limit" in x for x in g["inconclusive"])
    assert MS.window_bound(ws[1]) is None


def test_served_prompt_tokens_other_than_the_frozen_count_are_inconclusive():
    g = gate([cap_row(contiguous("admission", "prefill", "retire"), prompt_tokens=101)])
    assert g["verdict"] == "INCONCLUSIVE" and any("frozen count" in x for x in g["inconclusive"])


def test_a_bound_over_the_limit_still_fails_with_a_gap():
    ws = contiguous("admission", "prefill", "retire")
    ws[1] = W_("prefill", start=MS.LIMIT_BYTES, cache=1 << 30)
    assert gate([cap_row(ws)])["verdict"] == "FAIL"


def test_capacity_numbers_report_peak_allowance_bound_and_switch_cost_separately():
    ws = contiguous("admission", "restore", "prefill", "retire")
    ws[1]["elapsed_s"] = 0.75
    rows_ = [dict(cap_row(ws), id="capacity/two/A/t2", ttft_s=2.0, wall_s=3.0, cached_tokens=99)]
    doc = {"requests": [{"id": "capacity/two/A/t2", "chat": "A", "turn": 2}]}
    per = MS.capacity_numbers(doc, rows_)["per_request"]["capacity/two/A/t2"]
    w = per["windows"][1]
    assert (w["active_peak"], w["cache_allowance"], w["bound"]) == (ws[1]["peak"], 1 << 30, MS.window_bound(ws[1]))
    assert per["switch_cost"] == 0.75 and per["request_times"]["ttft_s"] == 2.0
    ws[1].pop("elapsed_s")
    ws[1].update(start_s=10.0, end_s=10.5)
    assert MS.capacity_numbers(doc, rows_)["per_request"]["capacity/two/A/t2"]["switch_cost"] == 0.5
    ws[1].pop("start_s")
    assert MS.capacity_numbers(doc, rows_)["per_request"]["capacity/two/A/t2"]["switch_cost"] == \
        "unavailable (no window durations)"


def cap_doc(world, arm, **over):
    from bench.tests.test_m87_s1_impl import capacity_doc, arm_tkw
    d = capacity_doc(template_kwargs=arm_tkw(world, arm))
    d.update(over)
    return d


def run_cap(world, tmp_path, arm, *, cdoc=None, cal=None, cal_over=None, pins_patch=None, monkeypatch=None, **knobs):
    from bench.tests.test_m87_s1_impl import i1_record, passing_calibration
    cdoc = cdoc if cdoc is not None else cap_doc(world, arm)
    cpath = S.dump(tmp_path / "capacity.json", cdoc)
    calp = S.dump(tmp_path / "cal.json", cal if cal is not None else
                  i1_record(world, arm, passing_calibration(), **(cal_over or {})))
    if pins_patch is not None:
        real, n = s34.arm_pins, {"k": 0}

        def pins(wt):
            n["k"] += 1
            p = real(wt)
            return pins_patch(p) if n["k"] > 1 else p
        monkeypatch.setattr(s34, "arm_pins", pins)
    out = tmp_path / f"cap-{arm}.json"

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = S.FakeLive(arm, wt, None, capacity=cdoc)
        for k, v in knobs.items():
            setattr(f, k, v)
        return f
    a = argparse.Namespace(arm=arm, arm_worktree=str(world["arms"][arm]), proof=str(world["proof"]), out=str(out),
                           capacity=str(cpath), calibration=str(calp), timeout=60.0, ready_timeout=5.0, worker_log=None)
    from bench.tests.test_m87_s1_impl import cap_render_inputs
    return MS.cmd_capacity(a, live_factory=factory, **cap_render_inputs()), out


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: d["media_check"].update(media_free=False), "media-free"),
    (lambda d: d["media_check"]["requests"].pop("capacity/two/A/t2"), "media-free"),
    (lambda d: [r["headers"].update({"x-session-id": "shared"}) for r in d["requests"]], "session"),
    (lambda d: d["sizes"].update(target_tokens=5000), "registered"),     # fix round 8: never self-declared sizes
    (lambda d: d.update(template_kwargs={"enable_thinking": True, "reasoning_effort": "high"}), "template kwargs"),
])
def test_the_capacity_runner_validates_the_roster_before_gating(world, tmp_path, capsys, mutate, needle):
    d = cap_doc(world, "new2")
    mutate(d)
    rc, out = run_cap(world, tmp_path, "new2", cdoc=d)
    assert rc == MS.EXIT_REFUSED and not out.exists() and needle in capsys.readouterr().err


@pytest.mark.parametrize("cal_over,needle", [({"mlx": "0.32.3"}, "MLX"), ({"fork": "0" * 40}, "mlx-vlm")])
def test_the_calibration_is_bound_to_the_tested_runtime(world, tmp_path, cal_over, needle):
    rc, out = run_cap(world, tmp_path, "new1", cal_over=cal_over)
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_VOID and rec["gate"]["verdict"] == "VOID"
    assert rec["calibration"]["ok"] is False and any(needle in x for x in rec["calibration"]["ref"]["problems"])


def test_a_calibration_record_that_is_not_the_i1_run_voids_the_gate(world, tmp_path):
    from bench.tests.test_m87_s1_impl import passing_calibration
    rc, out = run_cap(world, tmp_path, "new1", cal={"calibration": passing_calibration()})
    assert rc == MS.EXIT_VOID and "schema" in " ".join(json.loads(out.read_text())["calibration"]["ref"]["problems"])


def test_the_capacity_record_binds_the_i1_run_and_the_runtime(world, tmp_path):
    rc, out = run_cap(world, tmp_path, "new1")
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_PASS and rec["calibration"]["ref"]["sha256"] and rec["calibration"]["ref"]["i1_script_sha256"]
    assert rec["runtime"]["mlx"] == S.FAKE_MLX
    assert all(isinstance(r["frozen_prompt_tokens"], int) for r in rec["rows"])


def test_capacity_rechecks_the_pins_at_exit(world, tmp_path, monkeypatch):
    def moved(p):
        q = json.loads(json.dumps(p))
        q["submodules"]["src/mlx-vlm"]["checked_out"] = "1" * 40
        return q
    rc, out = run_cap(world, tmp_path, "new1", pins_patch=moved, monkeypatch=monkeypatch)
    assert rc == MS.EXIT_ABORT and "changed during the run" in aborted(out)["abort"]


# ======================================================================================================= I1
def real_run() -> dict:
    p = I1_DIR / "i1-run.json"
    if not p.is_file():
        pytest.skip(f"the committed I1 run record is absent ({p.name})")
    return json.loads(p.read_text())


def test_the_real_calibration_passes_the_cache_limit_rule():
    cal = real_run()["calibration"]
    w = cal["spike"]["window"]
    assert isinstance(w["cache_limit"], int)
    assert I1.calibration_verdict(cal)["verdict"] == "PASS"


def test_a_readout_carried_by_the_cache_limit_alone_fails_the_calibration():
    """The real spike window with its resident_bound reduced to start total + cache limit (the peak term dropped): the
    v0.2.4 check (start + spike - tol) still passes it, the v0.2.5 rule does not."""
    cal = json.loads(json.dumps(real_run()["calibration"]))
    w = cal["spike"]["window"]
    w["resident_bound"] = w["start_active"] + w["start_cache"] + w["cache_limit"]
    v = I1.calibration_verdict(cal)
    assert v["verdict"] == "FAIL" and any("cache limit" in x for x in v["fail"])


def test_the_real_known_positives_count_only_with_release_evidence():
    """The committed run predates `source_released`: every known positive is a measurement without release evidence --
    inconclusive, the cells' trials not judged, never a pass."""
    run = real_run()
    for c in run["cells"]:
        kp = I1.known_positive_verdict(c["known_positive"])
        assert kp["inconclusive"] is True and "source_released" in kp["reason"] and kp["void"] is False
    v = I1.analyze(run)
    assert v["verdict"] == "INCONCLUSIVE" and all(not cell["trials"] for cell in v["cells"].values())
    kp = json.loads(json.dumps(run["cells"][0]["known_positive"]))
    kp["source_released"] = True
    assert I1.known_positive_verdict(kp)["inconclusive"] is False


def fenced(w: dict) -> dict:
    """The worker's real fence-failure envelope (`MemoryWindows`): numbers kept, `fence_failed`, outcome failed."""
    return dict(w, fence_failed=True, outcome="failed", reason="fence_failed")


def test_a_fenced_known_positive_is_inconclusive_not_a_pass():
    kp = json.loads(json.dumps(real_run()["cells"][0]["known_positive"]))
    kp["source_released"] = True
    kp["window"] = fenced(kp["window"])
    kp["window"]["peak"] += 100 * G                       # a large but invalid peak
    r = I1.known_positive_verdict(kp)
    assert r["inconclusive"] is True and r["void"] is False and "fence" in r["reason"]


def test_a_not_completed_known_positive_is_inconclusive():
    kp = json.loads(json.dumps(real_run()["cells"][0]["known_positive"]))
    kp.update(source_released=True)
    kp["window"]["outcome"] = "cancelled"
    assert I1.known_positive_verdict(kp)["inconclusive"] is True


def test_a_fenced_trial_window_is_inconclusive_not_a_candidate_fail():
    run = real_run()
    t = json.loads(json.dumps(run["cells"][0]["trials"]["expand_parked"]))
    assert I1.trial_checks("expand_parked", t)["verdict"] == "PASS"
    t["window"] = fenced(t["window"])
    r = I1.trial_checks("expand_parked", t)
    assert r["verdict"] == "INCONCLUSIVE" and not r["fail"] and r["unjudged"]


class FakeMx:
    """numpy behind MLX's names: `view(uint8)` byte views, `array_equal` numerical equality."""

    def __init__(self):
        import numpy as np
        self.np = np
        self.uint8 = np.uint8
        self.array_equal = lambda a, b, equal_nan=False: bool(np.array_equal(a, b, equal_nan=equal_nan))
        self.contiguous = np.ascontiguousarray


def test_3b_compares_tensors_bitwise_through_byte_views():
    import numpy as np
    mx = FakeMx()
    eq, used = I1.byte_equal(mx)
    a = np.zeros((1, 1, 4), dtype=np.float16)
    assert eq(a, a.copy())
    neg = a.copy()
    neg[0, 0, 1] = -0.0                                    # numerically equal, bitwise different
    assert np.array_equal(a, neg) and not eq(a, neg)
    n1 = np.frombuffer(np.array([0x7E00], dtype=np.uint16).tobytes(), dtype=np.float16).reshape(1, 1, 1)
    n2 = np.frombuffer(np.array([0x7E01], dtype=np.uint16).tobytes(), dtype=np.float16).reshape(1, 1, 1)
    assert np.array_equal(n1, n2, equal_nan=True) and not eq(n1, n2)     # different NaN payloads
    tail = np.concatenate([a, neg], axis=2)
    assert used(tail, np.concatenate([a, a], axis=2), 4)                   # equal over the used rows, a tail differs


def ident(**over) -> dict:
    gen = {"function": "mlx_vlm.generate.ar.generate_step", "source_sha256": "ab" * 32, "draft_kind": "mtp",
           "drafter": "D"}
    d = {"structure": [], "ids": {"old": [1, 2], "new": [1, 2]}, "compare": I1.BYTE_COMPARE,
         "generator": {"old": dict(gen), "new": dict(gen)}}
    d.update(over)
    return d


def proof_ok() -> dict:
    items = [{"name": "mlx_vlm.apc:_clone_prompt_cache_for_apc", "new_sha256": "c" * 64, "old_sha256": "c" * 64}]
    return {"items": items, "digest": I1.source_digest(items), "identical": True, "unresolved": []}   # v0.2.6: recorded


def test_3b_without_the_old_reference_proof_is_inconclusive():
    assert I1.identity_verdict(ident(), old_reference=proof_ok(), require_reference=True)["verdict"] == "PASS"
    assert I1.identity_verdict(ident(), old_reference=None, require_reference=True)["verdict"] == "INCONCLUSIVE"
    bad = proof_ok()
    bad["items"][0]["old_sha256"] = "d" * 64
    assert I1.identity_verdict(ident(), old_reference=bad, require_reference=True)["verdict"] == "INCONCLUSIVE"
    forged = proof_ok()
    forged["digest"] = "0" * 64
    assert I1.identity_verdict(ident(), old_reference=forged, require_reference=True)["verdict"] == "INCONCLUSIVE"
    # fix round 8 (v0.2.6): the proof is checked before 3(b) is graded -- a structural difference without it is not
    # graded (INCONCLUSIVE); with the proof it FAILs (`test_m87_s1_impl_v026.py::test_the_proof_is_checked_before_3b_is_graded`)
    s = ident(structure=[{"path": "/0", "what": "tensor bytes"}])
    assert I1.identity_verdict(s, old_reference=None, require_reference=True)["verdict"] == "INCONCLUSIVE"
    assert I1.identity_verdict(s, old_reference=proof_ok(), require_reference=True)["verdict"] == "FAIL"


def test_3b_needs_the_same_shipped_generator_on_both_legs_and_byte_views():
    g = ident()
    g["generator"]["new"] = dict(g["generator"]["new"], source_sha256="ff" * 32)
    assert I1.identity_verdict(g, old_reference=proof_ok(), require_reference=True)["verdict"] == "INCONCLUSIVE"
    assert I1.identity_verdict(ident(generator=None), old_reference=proof_ok(),
                               require_reference=True)["verdict"] == "INCONCLUSIVE"
    nomtp = ident()
    for leg in ("old", "new"):
        nomtp["generator"][leg]["draft_kind"] = None
    assert I1.identity_verdict(nomtp, old_reference=proof_ok(), require_reference=True)["verdict"] == "INCONCLUSIVE"
    assert I1.identity_verdict(ident(compare="array_equal(equal_nan)"), old_reference=proof_ok(),
                               require_reference=True)["verdict"] == "INCONCLUSIVE"


def test_the_real_3b_record_is_inconclusive_without_its_proof():
    v = I1.analyze(real_run())
    assert v["identity_3b"]["verdict"] == "INCONCLUSIVE" and "OLD-reference" in v["identity_3b"]["reason"]


# ---- the OLD reference's source identity
PKG = {
    "__init__.py": "",
    "a.py": "from .b import helper\nCONST = 3\n\n\ndef start(x):\n    from .c import Klass\n"
            "    return helper(x) + CONST + Klass().m()\n",
    "b.py": "def helper(x):\n    return _inner(x)\n\n\ndef _inner(x):\n    return x\n\n\ndef unrelated():\n    return 0\n",
    "c.py": "class Klass:\n    def m(self):\n        return _k()\n\n\ndef _k():\n    return 1\n",
}


@pytest.fixture()
def fakepkg(tmp_path, monkeypatch):
    name = "m87v025fakepkg"
    d = tmp_path / name
    d.mkdir()
    for f, src in PKG.items():
        (d / f).write_text(src)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield name
    for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[k]


def test_source_identity_walks_everything_the_start_reaches(fakepkg):
    mod = importlib.import_module(f"{fakepkg}.a")
    old = {f"{fakepkg}/{f}": src for f, src in PKG.items()}
    r = I1.source_identity(mod.start, old.get, package=fakepkg, old_pin="0ld")
    want = {f"{fakepkg}.a:start", f"{fakepkg}.a:CONST", f"{fakepkg}.b:helper", f"{fakepkg}.b:_inner",
            f"{fakepkg}.c:Klass", f"{fakepkg}.c:_k"}
    assert set(r["compared"]) == want and r["identical"] is True and not r["differ"]
    assert r["digest"] == I1.source_digest(r["items"]) and r["old_pin"] == "0ld"


def test_source_identity_names_a_reached_function_that_differs_at_the_old_pin(fakepkg):
    mod = importlib.import_module(f"{fakepkg}.a")
    old = {f"{fakepkg}/{f}": src for f, src in PKG.items()}
    old[f"{fakepkg}/b.py"] = old[f"{fakepkg}/b.py"].replace("return x\n", "return x + 0\n")
    r = I1.source_identity(mod.start, old.get, package=fakepkg)
    assert r["identical"] is False and r["differ"] == [f"{fakepkg}.b:_inner"]
    old[f"{fakepkg}/b.py"] = PKG["b.py"].replace("return 0", "return 1")        # an unreached function: no difference
    assert I1.source_identity(mod.start, old.get, package=fakepkg)["identical"] is True
    old.pop(f"{fakepkg}/c.py")                                                     # absent at the old pin
    r = I1.source_identity(mod.start, old.get, package=fakepkg)
    assert r["identical"] is False and f"{fakepkg}.c:Klass" in r["differ"]


PKG2 = {
    "__init__.py": "",
    "marks.py": "MARKERS = ('<u>',)\n",
    "a.py": "from .marks import MARKERS as TOP\n\n\ndef start(s):\n    from .marks import MARKERS\n"
            "    return [m for m in MARKERS if m in s] + list(TOP)\n",
}


def test_source_identity_follows_a_constant_imported_from_another_module_and_an_unparsable_old_file(tmp_path,
                                                                                                    monkeypatch):
    """Follow-up: `from ..x import CONST` (inside the function or at module level) reaches x's CONST; an OLD file that
    does not parse is not identical (its items differ), never a crash."""
    name = "m87v025fakepkg2"
    d = tmp_path / name
    d.mkdir()
    for f, src in PKG2.items():
        (d / f).write_text(src)
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        mod = importlib.import_module(f"{name}.a")
        old = {f"{name}/{f}": src for f, src in PKG2.items()}
        r = I1.source_identity(mod.start, old.get, package=name)
        assert f"{name}.marks:MARKERS" in r["compared"] and r["identical"] is True
        old[f"{name}/marks.py"] = "MARKERS = ('<v>',)\n"
        r = I1.source_identity(mod.start, old.get, package=name)
        # v0.2.7 (Sol 1): module-level assignments of reached names are compared at both pins through re-exports, so
        # start's import of MARKERS (as TOP and MARKERS) now also differs, beside the constant itself
        assert r["identical"] is False and r["differ"] == [f"{name}.a:start", f"{name}.marks:MARKERS"]
        old[f"{name}/a.py"] = "def start(s:\n"
        r = I1.source_identity(mod.start, old.get, package=name)
        assert r["identical"] is False and f"{name}.a:start" in r["differ"]
    finally:
        for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            del sys.modules[k]


def test_the_real_clone_reference_against_the_submodule_object_store(tmp_path):
    """`_clone_prompt_cache_for_apc` as stage 1's new arms loaded it against `git show <OLD pin>` from the submodule's
    object store (read-only): the proof I1 rests on (C481: on stage 1's code, not the stack's pin)."""
    proof = json.loads((I1_DIR / "proof.json").read_text()) if (I1_DIR / "proof.json").is_file() else None
    pin = I1.proof_old_pin(proof or {}) or "4cd6fd40dc154103c837381f478a19bb10d7d4a3"
    I1.git_show_reader(I1.OLD_REPO, pin)      # fix 8b: an absent pin object raises (named), never skips
    r = S.run_on_stage1(tmp_path, "from mlx_vlm import apc as A\n"
                        f"r = I1.source_identity(A._clone_prompt_cache_for_apc, I1.git_show_reader(I1.OLD_REPO, {pin!r}), "
                        f"old_pin={pin!r})\nout = {{k: r[k] for k in ('compared', 'identical', 'differ')}}")
    assert "mlx_vlm.apc:_clone_prompt_cache_for_apc" in r["compared"] and len(r["compared"]) > 10
    assert r["identical"] is True, r["differ"][:5]


def i1_world(tmp_path, monkeypatch, *, old_pin="a" * 40):
    """Fixtures + proof for `cmd_run`, every GPU step a tripwire."""
    from bench.tests.test_m87_s1_impl_transient import corpus_fn
    gl = {"new": {"src/mlx-vlm": "f" * 40}, **({"old": {"src/mlx-vlm": old_pin}} if old_pin else {})}
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": gl})
    fx = tmp_path / "fx.json"
    assert I1.cmd_freeze(argparse.Namespace(proof=str(proof), out=str(fx)), tokenizer=S.FakeTok(), corpus_fn=corpus_fn,
                         fork_sha_fn=lambda: "f" * 40) == I1.EXIT_PASS
    monkeypatch.setattr(I1, "_fork_sha", lambda: "f" * 40)
    monkeypatch.setattr(I1, "calibrate", lambda: pytest.fail("calibrated despite an unproven OLD reference"))
    monkeypatch.setitem(sys.modules, "m86_w2_teacher_forced", types.SimpleNamespace(deployed_params=lambda: {}))
    monkeypatch.setitem(sys.modules, "m86_w4_c1_identity", types.SimpleNamespace(eos_ids=lambda tok: []))
    out = tmp_path / "run.json"
    return argparse.Namespace(proof=str(proof), fixtures=str(fx), out=str(out), layouts="tq4", boundaries="32k",
                              old_repo=str(tmp_path)), out


def test_run_refuses_before_any_gpu_work_when_the_old_reference_differs(tmp_path, monkeypatch, capsys):
    a, out = i1_world(tmp_path, monkeypatch)
    rc = I1.cmd_run(a, reference_fn=lambda pin, repo: {"identical": False, "differ": ["mlx_vlm.apc:x"], "compared": ["x"]})
    assert rc == I1.EXIT_REFUSED and not out.exists() and "not source-identical" in capsys.readouterr().err


def test_run_refuses_without_an_old_pin(tmp_path, monkeypatch, capsys):
    a, out = i1_world(tmp_path, monkeypatch, old_pin=None)
    rc = I1.cmd_run(a, reference_fn=lambda pin, repo: pytest.fail("no pin to prove against"))
    assert rc == I1.EXIT_REFUSED and "OLD src/mlx-vlm pin" in capsys.readouterr().err


def test_run_records_the_old_reference_proof(tmp_path, monkeypatch):
    a, out = i1_world(tmp_path, monkeypatch)
    from bench.tests.test_m87_s1_impl_transient import calibration
    bad = calibration(resident_bound_missed=True)
    monkeypatch.setattr(I1, "calibrate", lambda: dict(bad, verdict=I1.calibration_verdict(bad)))
    assert I1.cmd_run(a, reference_fn=lambda pin, repo: dict(proof_ok(), old_pin=pin)) == I1.EXIT_VOID
    rec = json.loads(out.read_text())
    assert rec["old_reference"]["identical"] is True and rec["old_reference"]["old_pin"] == "a" * 40


def test_generator_records_are_taken_per_leg():
    def fn():
        return None
    g = I1.generator_record(fn, "mtp", object())
    assert g["function"].endswith(".fn") and g["source_sha256"] and g["draft_kind"] == "mtp"


# ====================================================================================================== reproducibility
def test_the_i1_verdict_records_its_script_the_judged_records_and_the_run_instrument(tmp_path):
    from bench.tests.test_m87_s1_impl_transient import corpus_fn, run_record
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}}})
    fx = tmp_path / "fx.json"
    I1.cmd_freeze(argparse.Namespace(proof=str(proof), out=str(fx)), tokenizer=S.FakeTok(), corpus_fn=corpus_fn,
                  fork_sha_fn=lambda: "f" * 40)
    rec = run_record()
    rec.update(bindings={"fixtures_sha256": I1.sha256_file(fx)}, script_sha256="9" * 64)
    run = S.dump(tmp_path / "run.json", rec)
    out = tmp_path / "v.json"
    assert I1.cmd_analyze(argparse.Namespace(fixtures=str(fx), run=str(run), out=str(out))) == I1.EXIT_PASS
    v = json.loads(out.read_text())
    # follow-up 9b: the script's sha is the loaded code's (hashed at import), never the file re-read at assertion time
    assert v["script_sha256"] == I1.SCRIPT_SHA256 and v["records"]["run"] == I1.sha256_file(run)
    assert v["instrument_sha256"]["run"] == "9" * 64 and "run" in v["other_instrument"]


def test_the_served_verdict_records_its_script_the_records_and_other_instruments(world, records):
    recs = S.deep(records)
    recs["new2"]["instrument_sha256"] = "8" * 64
    v = verdict(world, recs)
    # follow-up 9b: the loaded code's sha (hashed at import); re-reading the file here raced edits during a run
    assert v["script_sha256"] == MS.SCRIPT_SHA256
    assert set(v["records"]) == set(MS.ARMS) and all(x["sha256"] for x in v["records"].values())
    assert v["other_instrument"] == ["new2"]


def test_the_cli_verdict_records_the_artifacts_and_whether_they_sit_beside_the_records(world, records, tmp_path):
    d = tmp_path / "beside"
    d.mkdir()
    sched = d / world["schedule"].name
    sched.write_bytes(world["schedule"].read_bytes())
    MS.ids_path(sched).write_bytes(MS.ids_path(world["schedule"]).read_bytes())
    paths = {arm: S.dump(d / f"{arm}.json", rec) for arm, rec in records.items()}
    out = tmp_path / "v.json"
    a = argparse.Namespace(schedule=str(sched), proof=str(world["proof"]), out=str(out),
                           tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok",
                           **{arm: str(p) for arm, p in paths.items()})
    assert MS.cmd_compare(a, source_reader=world["source_reader"]) == MS.EXIT_PASS
    v = json.loads(out.read_text())
    assert v["artifacts"]["beside_records"] is True and v["artifacts"]["schedule"]["sha256"]
    assert v["records"]["new1"]["sha256"] == MS.sha256_file(paths["new1"]) and v["records"]["new1"]["sha256_of"] == "file"


# ============================================ follow-up (decision 5 tightened): the retention rendering is the arms'
def pin_recs(pins: dict) -> dict:
    return {arm: {"pins": {"submodules": {"src/mlx-vlm": {"checked_out": pins[arm]}} if pins.get(arm) else {}}}
            for arm in MS.ARMS}


REAL_ARM_PINS = {"old": S.REAL_VLM_OLD, "new1": S.REAL_VLM_NEW, "new2": S.REAL_VLM_NEW, "new4": S.REAL_VLM_NEW}


def test_the_retention_rendering_is_source_identical_at_the_real_arm_pins(tmp_path):
    """The designer-checked fact: the rendering functions are source-identical between stage 1's OLD and NEW pins, so
    records of the real arms pass where the arms' own code is imported (C481: on stage 1's code, not the stack's pin)."""
    # fix 8b: no skip on an absent pin object -- its problem names the pin, the store and the fetch
    r = S.run_on_stage1(tmp_path, f"out = MS.retention_render_identity({pin_recs(REAL_ARM_PINS)!r})")
    assert r["problems"] == [] and r["identical"] is True, r["problems"]
    assert set(r["per_pin"]) == {S.REAL_VLM_OLD, S.REAL_VLM_NEW}
    assert r["per_pin"][S.REAL_VLM_NEW]["arms"] == ["new1", "new2", "new4"]
    for s in MS.RENDER_STARTS:
        assert s in r["compared"], s
    assert len(r["compared"]) > len(MS.RENDER_STARTS)                 # what they reach inside mlx_vlm is compared too
    assert r["digest"] and "revision" in r["mlx_vlm"] and r["mlx_vlm"]["path"]


def test_a_release_with_another_rendering_refuses_the_stage_1_arms():
    """C481: the gate's finding as a rule -- release R1 encodes prompts by provenance (`mlx_vlm.prompt_provenance`), so
    stage 1's records cannot be judged by importing it; the refusal names both real pins."""
    import importlib.util
    if importlib.util.find_spec("mlx_vlm.prompt_provenance") is None:      # found, not imported: a broken import still fails
        pytest.skip("the installed mlx-vlm predates release R1")
    r = MS.retention_render_identity(pin_recs(REAL_ARM_PINS))
    assert r["identical"] is False
    for pin in (S.REAL_VLM_OLD, S.REAL_VLM_NEW):                           # a source difference, never a missing pin object
        p = r["per_pin"][pin]
        assert "missing_object" not in p and "mlx_vlm.prompt_utils:apply_chat_template" in p["differ"], p


def test_compare_records_the_rendering_revision_and_source_digest(world, records):
    v = verdict(world, S.deep(records))
    assert v["overall"] == "PASS"
    ident = v["exact_bound"]["retention_identity"]
    assert ident["identical"] is True and ident["digest"] and set(ident["starts"]) == set(MS.RENDER_STARTS)
    assert "revision" in ident["mlx_vlm"]
    assert sorted(a for p in ident["per_pin"].values() for a in p["arms"]) == sorted(MS.ARMS)


def edited_reader(world, target_pin, old, new):
    """The world's reader, except that at `target_pin` the source text has `old` replaced by `new` (first occurrence)."""
    base = world["source_reader"]

    def reader(pin):
        read = base(pin)
        if pin != target_pin:
            return read

        def r(rel):
            text = read(rel)
            return None if text is None else text.replace(old, new, 1)
        return r
    return reader


def edit_def(fn_name):
    return f"def {fn_name}(", f"def {fn_name}(  # edited at this pin\n"


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("fn_name", ["_canonical_assistant_suffix", "_compute_anchor_before_latest_user_offset",
                                     "apply_chat_template"])
def test_compare_refuses_when_the_rendering_differs_at_a_judged_arms_pin(world, records, side, fn_name):
    pin = world["forks"]["mlx-vlm"][side]                 # 0: the old arm's pin, 1: the new arms'
    v = MS.compare(S.deep(records), *ctx(world), tokenizer=S.FakeTok(),
                   source_reader=edited_reader(world, pin, *edit_def(fn_name)))
    assert v["overall"] == "REFUSED" and "not the arms'" in v["refused"] and fn_name in v["refused"], v.get("refused")
    assert all(c["verdict"] == "INCONCLUSIVE" for c in v["checks"].values())


def test_a_reached_definition_that_differs_also_refuses(world, records):
    """Not only the start functions: what they reach inside mlx_vlm (here the anchor's marker constant)."""
    v = MS.compare(S.deep(records), *ctx(world), tokenizer=S.FakeTok(),
                   source_reader=edited_reader(world, world["forks"]["mlx-vlm"][1],
                                               "USER_TURN_OPEN_MARKERS: Tuple[str, ...] = (",
                                               "USER_TURN_OPEN_MARKERS: Tuple[str, ...] = () + ("))
    assert v["overall"] == "REFUSED" and "USER_TURN_OPEN_MARKERS" in v["refused"], v.get("refused")


def test_the_cli_refuses_rc2_and_writes_nothing_when_the_rendering_is_not_the_arms(world, records, tmp_path):
    paths = {arm: S.dump(tmp_path / f"{arm}.json", rec) for arm, rec in records.items()}
    out = tmp_path / "v.json"
    a = argparse.Namespace(schedule=str(world["schedule"]), proof=str(world["proof"]), out=str(out),
                           tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok",
                           **{arm: str(p) for arm, p in paths.items()})
    sr = edited_reader(world, world["forks"]["mlx-vlm"][1], *edit_def("_retention_boundary"))
    assert MS.cmd_compare(a, source_reader=sr) == MS.EXIT_REFUSED and not out.exists()


def test_a_record_without_an_mlx_vlm_pin_or_an_unreadable_pin_refuses(world, records):
    recs = S.deep(records)
    recs["new2"]["pins"]["submodules"] = {}
    # v0.2.6 (record pins equal the proof's pins): an empty pin set refuses already at the record check
    with pytest.raises(MS.Refused, match="new2: the record's fork pins are not the arm proof's"):
        verdict(world, recs)
    r = MS.retention_render_identity(pin_recs({**REAL_ARM_PINS, "new4": "0" * 40}))
    assert r["identical"] is False and any("new4" in p and "000000000000" in p for p in r["problems"])
