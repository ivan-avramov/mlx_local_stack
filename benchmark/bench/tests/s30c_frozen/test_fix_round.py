"""S30 / C397 — third delivery: the fix-round tests (F1, F5) and the discard route end to end at the chain.

Class of each test in the comment above it: (a) reproduces a failure the fix round repairs, (b) preserves an invariant,
(c) new behaviour. Expected on candidate 1: the F1 / F5 (a) tests FAIL (the fix round implements them); everything marked (b)
passes.

F1 interface (assumption, one place: `session_rows_of`): `p426_verify.session_rows(reader, <root>/<session>, session, where)`
with the leg's `chain.json` beside the session directory (`<root>/chain.json`, as `_kv_load_attempt` / the signals load it); the
reader offers `rel`, `_safe_rel`, `read_bytes`, `read_json`, `inputs`. If the fix round changes the signature, only
`session_rows_of` changes. The signals / KV loaders (`p426_signals.py`, `_kv_load_attempt`) delegate to `session_rows` and need
whole harvested attempts (leg.json, HARVEST.json, schedule.json, items); they are not rebuilt here.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench import chain_hooks as chm
from bench import chain_rows as cr
from bench import p426_verify as V
from bench.tests import test_p371_chain_rows as RW
from bench.tests.s30c_frozen import support as S
from bench.tests.test_b2_s3_core import BASE

SLOT_A = f"{BASE}|a"


# ------------------------------------------------------------------------------------------------ F1 / F5: the readout
class FakeReader:
    def __init__(self):
        self.inputs = {}

    def rel(self, f):
        return Path(f).name

    def _safe_rel(self, f):
        return str(f)

    def read_bytes(self, f, label=None):
        if not Path(f).is_file():                       # the real reader refuses a missing input
            raise V.RefusalError(f"{label or 'input'}: {f} is missing")
        data = Path(f).read_bytes()
        self.inputs[str(f)] = len(data)
        return data

    def read_json(self, f, label=None):
        return json.loads(self.read_bytes(f, label))



def seeded(row):
    return dict(row, sampler_seed=7)


def leg_with(tmp_path, *, facts="good", write_chain=True, sealed=None):
    """A tg1-p426 session `s1` on disk: a normal row `a`, the probe's CANDIDATE row `b`, and `chain.json` whose accepted attempt
    for `b` carries `facts` ("good" | None | a dict) the way the chain's promotion records them. The promotion stands on the
    sealed item record the done hook wrote: "good" facts get one (the real facts, the attempt names its sha256); a dict gets
    one only with `sealed=True` (the record holds exactly those facts, so only the fact under test can refuse)."""
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["a", "b"], rows=[seeded(RW.row("a", converged=True)), seeded(S.candidate_row("b"))])
    if facts is not None:
        if facts == "good":
            facts, sealed = dict(S.FACTS), True
        if sealed:
            rec = S.write_item_record(ch.root, RW.slot("b"), 0, facts=facts)
            facts = dict(facts, item_record_sha256=rec["sha256"])
        ch.attempt("b", 0, "accepted", tool_call_runaway=facts)
    if write_chain:
        (ch.root / "chain.json").write_text(json.dumps(ch.doc))
    return ch


def session_rows_of(ch):
    path = ch.root / "chain.json"
    chain = json.loads(path.read_text()) if path.exists() else None      # the leg's chain doc, passed as `chain=`
    return V.session_rows(FakeReader(), ch.root / "s1", "s1", "where", chain=chain)


# (a) F1: the promoted candidate is read as its promoted `tool_call_runaway` row.
def test_a_promoted_candidate_is_read_by_the_readout_as_its_promoted_row(tmp_path):
    rows = session_rows_of(leg_with(tmp_path))
    assert sorted(rows) == ["python/a", "python/b"]
    b = rows["python/b"]
    assert b["nonconv_kind"] == S.KIND and b["converged"] is False
    assert S.CANDIDATE not in (b.get("nonconv_flags") or []) and S.KIND in b["nonconv_flags"]
    assert b[S.KIND]["max_tokens"] == S.M_REAL and b[S.KIND]["tokens_at_last_telemetry"] == S.T_REAL
    assert rows["python/a"]["converged"] is True and rows["python/a"].get("nonconv_kind") is None


# (a) F1: the readout's rows feed the signals' per-attempt quality as a strict fail with the kind.
def test_the_readouts_promoted_row_is_a_strict_fail_by_kind_in_the_signals(tmp_path):
    from bench import p426_signals as sig
    rows = session_rows_of(leg_with(tmp_path))
    att = dict(name="a1", rows=rows, planned_ids=sorted(rows), planned=2, dnf=[], chain={})
    q = sig._arm_quality(att)
    assert q["strict"] == 1 and q["nonconv_kinds"] == {S.KIND: 1} and q["transport_dnf"] == []
    assert sig._tax(att)["counts"][S.KIND] == 1


# (b) F1: an UNPROMOTED candidate row still refuses: no attempt facts / no chain.json / facts that do not prove the budget.
@pytest.mark.parametrize("how", ["no_facts", "no_chain_json", "facts_do_not_prove", "facts_lack_budget"])
def test_an_unpromoted_candidate_row_still_refuses(tmp_path, how):
    if how == "no_facts":
        ch = leg_with(tmp_path, facts=None)
    elif how == "no_chain_json":
        ch = leg_with(tmp_path, write_chain=False)
    elif how == "facts_do_not_prove":
        ch = leg_with(tmp_path, facts=dict(S.FACTS, tokens_at_last_telemetry=1000))
    else:
        ch = leg_with(tmp_path, facts={k: v for k, v in S.FACTS.items() if k != "max_tokens"})
    with pytest.raises(V.RefusalError):
        session_rows_of(ch)


# (b) a probe row that names the promoted kind itself is never read as scored, promotion or not.
def test_a_probe_row_naming_the_promoted_kind_is_refused(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["b"], rows=[seeded(dict(S.candidate_row("b"), nonconv_kind=S.KIND, nonconv_flags=[S.KIND]))])
    ch.attempt("b", 0, "accepted", tool_call_runaway=dict(S.FACTS, item_record_sha256="0" * 64))
    (ch.root / "chain.json").write_text(json.dumps(ch.doc))
    with pytest.raises(V.RefusalError):
        session_rows_of(ch)


# (b) a leg with no candidate reads exactly as before (no chain.json needed).
def test_a_leg_without_a_candidate_reads_unchanged(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.inv(["a", "b"], rows=[seeded(RW.row("a", converged=True)), seeded(RW.row("b", converged=False))])
    rows = session_rows_of(ch)
    assert sorted(rows) == ["python/a", "python/b"] and rows["python/b"]["converged"] is False


# (a) F5: facts whose request_uid is not int(request_id, 16) are not scored (the slot inventory) ...
@pytest.mark.parametrize("uid", [S.REQUEST_UID + 1, 0, S.REQUEST_UID - 1])
def test_facts_with_a_mismatched_request_uid_are_not_scored(tmp_path, uid):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["b"], rows=[S.candidate_row("b")])
    ch.attempt("b", 0, "accepted", tool_call_runaway=dict(S.FACTS, request_uid=uid, item_record_sha256="0" * 64))
    with pytest.raises(cr.ChainRowsError):
        ch.load()


# (a) F5: ... nor read by the readout ...
def test_the_readout_refuses_facts_with_a_mismatched_request_uid(tmp_path):
    ch = leg_with(tmp_path, facts=dict(S.FACTS, request_uid=S.REQUEST_UID + 1), sealed=True)
    with pytest.raises(V.RefusalError):
        session_rows_of(ch)


# (a) F5: ... and a sealed item record with a mismatched uid does not promote at the done barrier (discard, one rerun).
def test_a_sealed_record_with_a_mismatched_request_uid_is_not_promoted(tmp_path, monkeypatch):
    c, _ = S.run_done_barrier(tmp_path, monkeypatch, facts=dict(S.FACTS, request_uid=S.REQUEST_UID + 1))
    assert S.promoted_attempts(c) == [] and not (tmp_path / "b.item0.continue").exists()
    assert [f["slot"] for f in c.p426_faults] == [SLOT_A] and S.stop_of(tmp_path) == {"disposition": "harness_fault"}


# (b) the consistent pair is scored (the invariant the F5 check must not break).
def test_facts_with_the_consistent_request_uid_are_scored(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["b"], rows=[S.candidate_row("b")])
    ch.attempt("b", 0, "accepted", tool_call_runaway=dict(S.FACTS, item_record_sha256="0" * 64))
    assert ch.load().scored[RW.slot("b")].row["nonconv_kind"] == S.KIND


# ------------------------------------------------------------------------------------------------ the discard route, end to end
CAUSES = {
    "hook_harness_fault": dict(done=chm.Disposition.harness_fault("tool_call_runaway candidate not proven: T < M - I"),
                               record="missing"),
    "hook_infrastructure_error": dict(done="window unreadable", record="missing"),
    "record_missing": dict(record="missing"),
    "record_unreconciled": dict(record="unreconciled"),
    "facts_do_not_prove": dict(facts=dict(S.FACTS, tokens_at_last_telemetry=1000)),
}


# (c) criterion 2 end to end: an unproven candidate -> its first fault: the item reruns once (the slot table queues rerun 1); the
# second fault -> the slot's `harness_fault_dnf`, scored strict 0 and nothing pending; neither ever aborts the leg.
@pytest.mark.parametrize("cause", sorted(CAUSES))
def test_an_unproven_candidate_reruns_once_then_is_a_harness_fault_dnf_without_a_leg_abort(tmp_path, monkeypatch, cause):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir(), second.mkdir()
    c1, _ = S.run_done_barrier(first, monkeypatch, rindex=0, **CAUSES[cause])        # ChainAbort would propagate and fail
    assert S.promoted_attempts(c1) == [] and c1.p426_invalid == [] and c1.p426_dnf == [] and c1.p426_harness_dnf == []
    assert S.stop_of(first) == {"disposition": "harness_fault"} and not (first / "b.item0.continue").exists()
    table = cr.load_slots(dict(p426=True, progress=dict(slot_attempts=list(c1.progress["slot_attempts"]))), first)
    assert table.pending_reruns == [(SLOT_A, 1)] and SLOT_A not in table.scored

    c2, _ = S.run_done_barrier(second, monkeypatch, rindex=1, **CAUSES[cause])
    assert S.promoted_attempts(c2) == [] and c2.p426_invalid == [] and c2.p426_dnf == []
    assert [(d["slot"], d["kind"]) for d in c2.p426_harness_dnf] == [(SLOT_A, "harness_fault_dnf")]
    attempts = list(c1.progress["slot_attempts"]) + list(c2.progress["slot_attempts"])
    table = cr.load_slots(dict(p426=True, progress=dict(slot_attempts=attempts), p426_harness_dnf=list(c2.p426_harness_dnf)),
                          second)
    assert SLOT_A in table.scored and table.scored[SLOT_A].strict_fail is True and table.pending_reruns == []


# (b) the discarded attempt keeps the existing fault vocabulary: a pre-outcome `harness_fault` attempt at the candidate stage,
# the same record shape the S27 faults use (so existing readers need no new kind).
def test_the_discarded_attempt_is_an_ordinary_harness_fault_attempt(tmp_path, monkeypatch):
    c, _ = S.run_done_barrier(tmp_path, monkeypatch, record="missing")
    (att,) = [a for a in c.progress["slot_attempts"] if a["slot"] == SLOT_A]
    assert att["disposition"] == "harness_fault" and att["rerun_index"] == 0 and att["reason"]
    assert S.KIND not in att
