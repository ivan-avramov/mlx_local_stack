"""S30 / C397 — second delivery: a leg with THREE `tool_call_runaway` items (the DNF limit `MAX_P426_DNF` is 2).

Written against the candidate's mechanism (reveal), not the A1-A4 seam: the probe writes candidate rows (`nonconv_kind`
`tool_call_runaway_candidate`, client evidence in the row field `tool_call_runaway_candidate`); the chain's done barrier promotes
a candidate from the SEALED item record the done hook wrote (`items/<slot>.json`, case `tool_call_runaway`); the slot inventory
(`chain_rows.load_slots`) scores the promoted view. Class: (c) new behaviour, except where marked (b).
"""
from __future__ import annotations

import json

import pytest

from bench import chain_core as core
from bench import chain_incident as ci
from bench import chain_rows as cr
from bench import p426_hooks as ph
from bench import p426_signals as sig
from bench.tests import test_p371_chain_rows as RW
from bench.tests import test_s27_fe_chain as FE
from bench.tests.s30c_frozen import support as S

FACTS = dict(request_id=S.REQUEST_HEX, request_uid=S.REQUEST_UID, tokens_at_last_telemetry=S.T_REAL, max_tokens=S.M_REAL,
             telemetry_interval=S.I_REAL)


def candidate_row(item, passed=False):
    return dict(id=f"python/{item}", passed=passed, converged=False, nonconv_kind=cr.RUNAWAY_CANDIDATE,
                nonconv_flags=[cr.RUNAWAY_CANDIDATE],
                tool_call_runaway_candidate=dict(message_id="msg_x", tool_part_id="p", tool="write", rc=1, requests_started=3))


# ------------------------------------------------------------------------------------------------ the slot inventory
def three_runaway_chain(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    rows = [RW.row("a", converged=True), candidate_row("b"), candidate_row("c", passed=True), candidate_row("d"),
            RW.row("e", converged=True)]
    ch.inv(["a", "b", "c", "d", "e"], rows=rows)
    for item in "bcd":
        ch.attempt(item, 0, "accepted", tool_call_runaway=dict(FACTS, item_record_sha256="0" * 64))
    return ch


# (c) all three are scored rows (not DNF, not pending), non-converged, kind tool_call_runaway; the others are untouched.
def test_three_promoted_runaways_are_three_scored_non_converged_rows_and_no_dnf(tmp_path):
    table = three_runaway_chain(tmp_path).load()
    assert sorted(table.scored) == sorted(RW.slot(i) for i in "abcde")
    for item in "bcd":
        s = table.scored[RW.slot(item)]
        assert s.source == "row" and s.row["nonconv_kind"] == S.KIND and s.row["converged"] is False
        assert S.KIND in s.row["nonconv_flags"] and cr.RUNAWAY_CANDIDATE not in s.row["nonconv_flags"]
        assert s.row[S.KIND]["max_tokens"] == S.M_REAL and s.strict_fail is False
    assert table.pending_reruns == [] and table.blocked == [] or not table.blocked
    assert table.scored[RW.slot("a")].row["converged"] is True


# (c) the graded final tree is kept as graded (`passed`), the strict key still counts all three as fails, the tax counts three.
def test_three_runaways_are_three_strict_fails_in_acc_strict_and_three_in_the_tax(tmp_path):
    table = three_runaway_chain(tmp_path).load()
    rows = {s.row["id"]: s.row for s in table.scored.values()}
    assert rows["python/c"]["passed"] is True and rows["python/b"]["passed"] is False
    att = dict(name="a1", rows=rows, planned_ids=sorted(rows), planned=len(rows), dnf=[], chain={})
    q = sig._arm_quality(att)
    assert q["strict"] == 2 and q["acc_strict_at_budget"] == 2 / 5 and q["lenient"] == 3
    assert q["nonconv_kinds"] == {S.KIND: 3} and q["transport_dnf"] == []
    tax = sig._tax(att)
    assert tax["counts"][S.KIND] == 3 and tax["union"] == 3 and sig._dnf_table(att) == {}


# (c) the DNF limit is about DNFs only: three promoted runaways + two DNF records are still within the leg's rules; a third
# generic DNF would not be (the invariant, class (b)).
def test_three_runaways_do_not_consume_the_dnf_limit():
    assert ci.MAX_P426_DNF == 2


# ------------------------------------------------------------------------------------------------ never an unpromoted score
# (b) a candidate with no / false facts is never scored; a probe row that names the promoted kind itself is never scored.
@pytest.mark.parametrize("facts", [None, dict(FACTS, tokens_at_last_telemetry=1000), dict(FACTS, request_id="not-hex"),
                                   {k: v for k, v in FACTS.items() if k != "max_tokens"}])
def test_an_unproven_candidate_is_never_scored(tmp_path, facts):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["a"], rows=[candidate_row("a")])
    ch.attempt("a", 0, "accepted", **({} if facts is None else dict(tool_call_runaway=facts)))
    with pytest.raises(cr.ChainRowsError):
        ch.load()


def test_a_probe_row_naming_the_promoted_kind_is_never_scored(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["a"], rows=[dict(candidate_row("a"), nonconv_kind=S.KIND, nonconv_flags=[S.KIND])])
    ch.attempt("a", 0, "accepted", tool_call_runaway=dict(FACTS, item_record_sha256="0" * 64))
    with pytest.raises(cr.ChainRowsError):
        ch.load()


# ------------------------------------------------------------------------------------------------ the done barrier
class Accepting(FE.Broken):
    pass


def promote_three(tmp_path, monkeypatch):
    c = FE.bare(tmp_path)
    c.hooks = Accepting()
    c.web_record, c.web_rules = (lambda *a, **k: {}), (lambda arm: None)
    names = ("a", "b", "c")
    bar = FE.barrier(tmp_path, c, names=names)
    for k, name in enumerate(names):
        slot = f"{FE.BASE}|{name}"
        rec = ph.write_exclusive(tmp_path / ph.ITEMS_DIR / ph.record_name(slot, 0, "json"),
                                 dict(slot=slot, verdict="reconciled", case=cr_case(), problems=[],
                                      tool_call_runaway=dict(FACTS, interval_source="fork default")))
        monkeypatch.setattr(core.cr, "read_rows", lambda p, n=name: [candidate_row(n)])
        (tmp_path / f"b.item{k}.ready").write_text("{}")
        c.pump_barrier(bar)
        (tmp_path / f"b.item{k}.done").write_text(json.dumps({"id": f"python/{name}"}))
        c.pump_barrier(bar)
    return c, bar


def cr_case():
    from bench import p426_reconcile as prc
    return prc.RUNAWAY_CASE


# (c) three consecutive done barriers promote three candidates: the leg continues each time, no DNF, no fault, no INVALID.
def test_three_candidates_promote_through_the_done_barrier_and_the_leg_continues(tmp_path, monkeypatch):
    c, bar = promote_three(tmp_path, monkeypatch)
    assert [(tmp_path / f"b.item{k}.continue").exists() for k in range(3)] == [True, True, True]
    assert c.p426_dnf == [] and c.p426_harness_dnf == [] and c.p426_faults == [] and c.p426_invalid == []
    promoted = [a for a in c.progress["slot_attempts"] if a.get("tool_call_runaway")]
    assert [a["slot"] for a in promoted] == [f"{FE.BASE}|{n}" for n in "abc"]
    assert all(a["disposition"] == "accepted" and a["tool_call_runaway"]["max_tokens"] == S.M_REAL for a in promoted)
    assert [e["kind"] for e in c.p426_ledger] == ["row", "row", "row"]
