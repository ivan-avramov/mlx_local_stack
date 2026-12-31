"""C411 (S33-P2, amends C410): a loop stop with ONE request in flight that completed un-cancelled and unpublished is
PASS_BY_TRANSFER (evidence `rule: "C411"`) when the row shows it and the SAME record's same-language stall PASSes and the
record's one interrupt positive is that language's and PASSes. The real row: stage-4 part-1 positives on X′, 2026-12-04,
rust/say loop attempt 2 (`positives-20261204T142817`), byte-identical in `fixtures/s33_c411/`."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_wave2 as W2
from bench.tests.s26_frozen import s26_support as X

REAL = Path(__file__).with_name("fixtures") / "s33_c411" / "rust_loop.attempt2.jsonl"
REAL_SHA256 = "712e578b8149b1aa1e33acdee9426ed6cfc92a8998fb5eec2dde451887b68a04"
FACT_KEYS = ("gate", "termination", "reconciliation", "stop_reason", "loop_metrics", "cleanup_status", "request_usage")


def real_row():
    (row,) = [json.loads(x) for x in REAL.read_bytes().decode().splitlines() if x.strip()]
    return row


def test_the_fixture_is_the_real_row():
    import hashlib
    assert hashlib.sha256(REAL.read_bytes()).hexdigest() == REAL_SHA256


def test_the_real_row_has_one_request_in_flight_that_completed():
    """The premise C411 rests on (S33-P2), asserted on the recorded facts."""
    t = real_row()["termination"]
    b, a = t["worker_summary_before"], t["worker_summary_after"]
    assert t["reason"] == "looping" and t["in_flight_at_kill"] == 1 and b["in_flight"] == 1 and a["in_flight"] == 0
    assert (a["requests_started"] - b["requests_started"], a["requests_completed"] - b["requests_completed"],
            a["requests_failed"] - b["requests_failed"]) == (0, 1, 0)
    assert real_row()["reconciliation"]["trailing"] == "none"


def test_the_real_row_meets_c411s_row_facts():
    assert fz.c411_row_problems(real_row()) == []


def real_facts(edit=None):
    """A PosOps mutate that writes the real row's stop facts into the fake row; `edit(row)` then changes them."""
    src = real_row()

    def mutate(row, manifest):
        for k in FACT_KEYS:
            row[k] = copy.deepcopy(src[k])
        if edit:
            edit(row)
    return mutate


def run(tmp_path, monkeypatch, world, lang="rust", edit=None, **kw):
    verdicts = dict(kw.pop("verdicts", {}))
    verdicts.setdefault((lang, "loop"), "not_observed:trailing")
    ops = X.PosOps(tmp_path, world, verdicts=verdicts, mutates={(lang, "loop"): real_facts(edit)},
                   shapes={(lang, "loop"): "keep"}, **kw)
    rc, out = X.positives(tmp_path, monkeypatch, ops)
    return rc, X.record(out)


def v8(doc, cancel_path_sha256=fz.CANCEL_PATH_SHA256):
    return fz.positives_problems(doc, arm="n16", commit=X.COMMIT, identity=dict(X.IDENT), frozen_prompt_date=X.DATE,
                                 image_id=doc["image_id"], cancel_path_sha256=cancel_path_sha256)


@pytest.fixture
def world(tmp_path):
    return X.HostWorld(tmp_path / "host")


@pytest.fixture
def no_c366_reference(monkeypatch):
    """C411 needs neither C366's 11-17 reference nor its cancel-path identity: both made unusable."""
    monkeypatch.setattr(W2, "worktree_cancel_path_sha256", lambda wt: "0" * 64)
    monkeypatch.setattr(W2, "TRANSFER_REFERENCE", dict(W2.TRANSFER_REFERENCE, sha256="1" * 64, path="$STACK_WORKDIR/absent.json"))


# ------------------------------------------------------------------------------------------------ the writer
def test_the_real_row_passes_by_transfer_under_c411(tmp_path, monkeypatch, world, no_c366_reference):
    rc, doc = run(tmp_path, monkeypatch, world)
    e = X.inject_of(doc, "rust", "loop")
    assert e["verdict"] == "PASS_BY_TRANSFER", e
    ev = e["transfer_evidence"]
    assert ev["rule"] == "C411" and ev["verify_verdict"] == "not_observed:trailing" and ev["in_flight_at_kill"] == 1
    assert ev["worker_delta"] == dict(requests_started=0, requests_completed=1, requests_failed=0)
    assert ev["stall_row_sha256"] == X.inject_of(doc, "rust", "stall")["row_sha256"]
    assert ev["interrupt_row_sha256"] == X.inject_of(doc, "rust", fz.INTERRUPT_KIND)["row_sha256"]
    assert "not_declined" not in e
    assert rc == 0 and doc["verdict"] == "PASS" and doc["problems"] == [], doc["problems"]
    assert doc["proofs"]["rust/loop"] == "transfer"
    assert v8(doc) == [] and v8(doc, cancel_path_sha256="0" * 64) == []


@pytest.mark.parametrize("why, edit", [
    ("nothing in flight (that is S27 §4.3's PASS_NO_INFLIGHT, not C411)", lambda r: (
        r["termination"].update(in_flight_at_kill=0), r["termination"]["worker_summary_before"].update(in_flight=0))),
    ("two in flight", lambda r: r["termination"].update(in_flight_at_kill=2)),
    ("the worker saw none in flight before", lambda r: r["termination"]["worker_summary_before"].update(in_flight=0)),
    ("still in flight after", lambda r: r["termination"]["worker_summary_after"].update(in_flight=1)),
    ("the request did not complete", lambda r: r["termination"]["worker_summary_after"].update(
        requests_completed=r["termination"]["worker_summary_before"]["requests_completed"])),
    ("the request failed (it was cancelled: the in-flight link ran)", lambda r: r["termination"]["worker_summary_after"].update(
        requests_failed=r["termination"]["worker_summary_before"]["requests_failed"] + 1)),
    ("a new request started", lambda r: r["termination"]["worker_summary_after"].update(
        requests_started=r["termination"]["worker_summary_before"]["requests_started"] + 1)),
    ("the trailing message was published", lambda r: r["reconciliation"].update(trailing="complete")),
    ("the trailing message was interrupted", lambda r: r["reconciliation"].update(trailing="interrupted")),
    ("no descendant kill", lambda r: r["termination"].update(
        killed=[k for k in r["termination"]["killed"] if k["role"] == "client"])),
    ("no client kill", lambda r: r["termination"].update(
        killed=[k for k in r["termination"]["killed"] if k["role"] != "client"])),
    ("the kill is not verified", lambda r: r["termination"].update(killed_verified=False)),
    ("the cancel wait is over the bound", lambda r: r["termination"].update(cancel_wait_s=301.0)),
    ("the cancel wait is not a number", lambda r: r["termination"].update(cancel_wait_s="0.01")),
    ("a descendant survived", lambda r: r["cleanup_status"].update(survivors=[dict(pid=9, argv=["sleep", "600"])])),
    ("an orphan", lambda r: r["cleanup_status"].update(orphans_unattributed=[dict(pid=9)])),
    ("the cleanup is uncertain", lambda r: r["cleanup_status"].update(uncertain=True)),
    ("the cleanup did not complete", lambda r: r["cleanup_status"].update(completed=False)),
    ("no cleanup record", lambda r: r.pop("cleanup_status")),
    ("a cancel counter rose (Sol P6)", lambda r: (r["termination"]["worker_summary_before"].update(requests_cancelled=0),
                                                  r["termination"]["worker_summary_after"].update(requests_cancelled=1))),
    ("an abort counter rose", lambda r: r["termination"]["worker_summary_after"].update(requests_aborted=1)),
    ("a counter is a float", lambda r: r["termination"]["worker_summary_after"].update(
        requests_completed=float(r["termination"]["worker_summary_after"]["requests_completed"]))),
    ("another stop", lambda r: (r.update(stop_reason="stalled"), r["gate"].update(stop_reason="stalled"),
                                r["termination"].update(reason="stalled"))),
    ("worker counters missing", lambda r: r["termination"].pop("worker_summary_after")),
])
def test_anything_else_is_not_transferred(tmp_path, monkeypatch, world, no_c366_reference, why, edit):
    rc, doc = run(tmp_path, monkeypatch, world, edit=edit)
    assert X.inject_of(doc, "rust", "loop")["verdict"] == "not_observed:trailing", why
    assert rc == 1 and doc["verdict"] == "FAIL" and "rust loop: not_observed:trailing" in doc["problems"]


@pytest.mark.parametrize("verdict", ["not_observed:cancellation", "not_observed:descendant", "FAIL:causal:cancel_wait_s"])
def test_only_the_trailing_label_is_c411s(tmp_path, monkeypatch, world, no_c366_reference, verdict):
    rc, doc = run(tmp_path, monkeypatch, world, verdicts={("rust", "loop"): verdict})
    assert X.inject_of(doc, "rust", "loop")["verdict"] == verdict and rc == 1


def test_the_cancel_wait_bound_is_inject_verifys(tmp_path, monkeypatch, world, no_c366_reference):
    """Sol P4: max(300, context / 300) — a 350 s wait on a 120 000-token context (bound 400 s) is within it."""
    def edit(r):
        r["termination"].update(cancel_wait_s=350.0)
        r["request_usage"][-1][2] = 120_000
    rc, doc = run(tmp_path, monkeypatch, world, edit=edit)
    e = X.inject_of(doc, "rust", "loop")
    assert e["verdict"] == "PASS_BY_TRANSFER" and e["transfer_evidence"]["cancel_wait_bound_s"] == 400, e
    assert rc == 0 and v8(doc) == []


def test_a_nonzero_probe_exit_is_never_transferred(tmp_path, monkeypatch, world, no_c366_reference):
    rc, doc = run(tmp_path, monkeypatch, world, probe_rc={("rust", "loop"): 3})
    assert X.inject_of(doc, "rust", "loop")["verdict"].startswith("FAIL:probe_rc") and rc == 1


@pytest.mark.parametrize("stall", ["PASS_NO_INFLIGHT", "not_observed:trailing", "FAIL:stall_threshold"])
def test_the_same_languages_stall_must_pass_in_flight(tmp_path, monkeypatch, world, no_c366_reference, stall):
    rc, doc = run(tmp_path, monkeypatch, world, verdicts={("rust", "stall"): stall})
    assert X.inject_of(doc, "rust", "loop")["verdict"] == "not_observed:trailing" and rc == 1


def test_the_interrupt_must_be_the_loops_language(tmp_path, monkeypatch, world, no_c366_reference):
    """java's loop with the real facts: java's stall PASSes, but the record's interrupt is rust's -> no transfer."""
    rc, doc = run(tmp_path, monkeypatch, world, lang="java")
    assert X.inject_of(doc, "java", "loop")["verdict"] == "not_observed:trailing" and rc == 1


def test_the_interrupt_must_pass(tmp_path, monkeypatch, world, no_c366_reference):
    rc, doc = run(tmp_path, monkeypatch, world, verdicts={("rust", fz.INTERRUPT_KIND): "not_observed:trailing"})
    assert X.inject_of(doc, "rust", "loop")["verdict"] == "not_observed:trailing" and rc == 1


def test_a_stall_is_never_c411(tmp_path, monkeypatch, world, no_c366_reference):
    ops = X.PosOps(tmp_path, world, verdicts={("rust", "stall"): "not_observed:trailing"},
                   mutates={("rust", "stall"): real_facts(lambda r: (r.update(stop_reason="stalled"),
                                                                     r["gate"].update(stop_reason="stalled"),
                                                                     r["termination"].update(reason="stalled")))})
    rc, out = X.positives(tmp_path, monkeypatch, ops)
    doc = X.record(out)
    assert X.inject_of(doc, "rust", "stall")["verdict"] == "not_observed:trailing" and rc == 1


# ------------------------------------------------------------------------------------------------ the consumer (v8)
def reseal(doc, edit):
    body = json.loads(json.dumps({k: v for k, v in doc.items() if k != "sha256"}))
    edit(body)
    return ph.seal(body)


def entry_of(body, lang, kind):
    (e,) = [i for i in body["injects"] if i["language"] == lang and i["kind"] == kind]
    return e


@pytest.fixture
def transferred(tmp_path, monkeypatch, world, no_c366_reference):
    rc, doc = run(tmp_path, monkeypatch, world)
    assert rc == 0 and v8(doc) == []
    return doc


def _ev(field, value):
    return lambda b: entry_of(b, "rust", "loop")["transfer_evidence"].update({field: value})


@pytest.mark.parametrize("why, edit", [
    ("in flight edited", _ev("in_flight_at_kill", 2)),
    ("trailing edited", _ev("trailing", "complete")),
    ("worker delta edited", _ev("worker_delta", dict(requests_started=0, requests_completed=1, requests_failed=1))),
    ("verify label edited", _ev("verify_verdict", "not_observed:cancellation")),
    ("probe rc edited", _ev("probe_rc", 1)),
    ("row sha edited", _ev("row_sha256", "a" * 64)),
    ("stall row is another row", _ev("stall_row_sha256", "b" * 64)),
    ("interrupt row is another row", _ev("interrupt_row_sha256", "c" * 64)),
    ("the rule removed (C366's path refuses it)", lambda b: entry_of(b, "rust", "loop")["transfer_evidence"].pop("rule")),
    ("the stall no longer PASS", lambda b: entry_of(b, "rust", "stall").update(verdict="PASS_NO_INFLIGHT")),
    ("the interrupt is another language's", lambda b: entry_of(b, "rust", fz.INTERRUPT_KIND).update(language="java")),
    ("the wait over its bound", _ev("cancel_wait_s", 301.0)),
    ("the wait missing", _ev("cancel_wait_s", None)),
    ("the wait not a number", _ev("cancel_wait_s", "invalid")),
    ("the bound below inject_verify's floor", lambda b: entry_of(b, "rust", "loop")["transfer_evidence"].update(
        cancel_wait_bound_s=0.001, cancel_wait_s=0.0)),
    ("in flight before not 1", _ev("worker_in_flight_before", 0)),
    ("in flight after not 0", _ev("worker_in_flight_after", 1)),
    ("in flight evidence missing", lambda b: entry_of(b, "rust", "loop")["transfer_evidence"].pop("worker_in_flight_before")),
    ("worker delta as booleans", _ev("worker_delta", dict(requests_started=False, requests_completed=True, requests_failed=False))),
    ("worker delta as floats", _ev("worker_delta", dict(requests_started=0.0, requests_completed=1.0, requests_failed=0.0))),
    ("a cancel counter rose", _ev("cancel_counters_rose", True)),
    ("cleanup not clean", _ev("cleanup_clean", False)),
    ("the stall's verifier did not PASS (Sol P2)", lambda b: entry_of(b, "rust", "stall").update(verify_verdict="FAIL:stall_threshold")),
    ("the stall's probe failed", lambda b: entry_of(b, "rust", "stall").update(probe_rc=3)),
])
def test_the_v8_rechecks_the_evidence_and_the_record(transferred, why, edit):
    problems = v8(reseal(transferred, edit))
    assert any(p.startswith("rust loop") or "C411" in p for p in problems), (why, problems)


def test_c411_is_loop_only(transferred):
    """Sol P7: the kind guard alone — the same valid evidence on an entry that differs only in its kind."""
    loop = X.inject_of(transferred, "rust", "loop")
    assert fz.transfer_c411_ok(loop) and fz.transfer_ok(loop)
    for kind in ("stall", "alloc", fz.INTERRUPT_KIND):
        assert not fz.transfer_c411_ok(dict(loop, kind=kind)) and not fz.transfer_ok(dict(loop, kind=kind)), kind


def test_an_unknown_rule_is_never_accepted(transferred):
    loop = X.inject_of(transferred, "rust", "loop")
    other = dict(loop, transfer_evidence=dict(loop["transfer_evidence"], rule="C999"))
    assert not fz.transfer_ok(other)
