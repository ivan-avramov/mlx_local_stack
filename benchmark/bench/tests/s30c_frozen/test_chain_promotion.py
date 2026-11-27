"""S30 / C397 — the chain side: promotion of the candidate against the server's record (criteria 1, 2, 3, 4, 6).

Third delivery: the candidate's mechanism (see `support.py`): the server's record is judged by `p426_reconcile.runaway_proof`
(interval from `p426_hooks.telemetry_interval`); the chain decides at the DONE barrier from the done hook's disposition and the
sealed item record. Class of each test in the comment above it:
  (a) reproduces a failure the specification fixes, (b) preserves an invariant, (c) new behaviour.
Not observable through a public interface (so not tested here): the real done hook's reconciliation of a live window end to end
(`P426Hooks.after_attempt` needs the whole fake-ops world); the proof is tested directly and the chain with the hook's decision.
"""
from __future__ import annotations

import json

import pytest

from bench import chain_core as core
from bench import chain_incident as ci
from bench import chain_ops as co
from bench import chain_rows as cr
from bench import chain_hooks as chm
from bench import p426_hooks as ph
from bench.tests.s30c_frozen import support as S
from bench.tests.test_b2_s3_core import BASE, GOOD_CLEANUP, bare, scenario

SLOT_A = f"{BASE}|a"


# ------------------------------------------------------------------------------------------------ the proof (criteria 1, 2)
# (a)/(c) the real record: T 102000 >= M 102400 - I 500, the single correlated open request, the one failure line.
@pytest.mark.parametrize("data", [(S.FIX / "worker_log_window.log").read_bytes(), S.build_window()],
                         ids=["real_fixture", "generated"])
def test_the_real_record_proves_the_runaway_with_the_recorded_numbers(data):
    facts, why = S.proof(data)
    assert why is None, why
    assert (facts["tokens_at_last_telemetry"], facts["max_tokens"], facts["telemetry_interval"]) == (102000, 102400, 500)
    assert facts["request_id"] == S.REQUEST_HEX and facts["request_uid"] == S.REQUEST_UID == int(facts["request_id"], 16)


# (c) M is the QUEUED value, never the policy constant 102400; T is the recorded last count.
def test_the_proof_persists_the_queued_budget_not_the_policy_constant():
    facts, why = S.proof(S.build_window(M=50000, T=49600))
    assert why is None and facts["max_tokens"] == 50000 and facts["tokens_at_last_telemetry"] == 49600


# (c) the boundary is inclusive (T == M - I proves) with the interval given.
@pytest.mark.parametrize("T, I, ok", [
    (101900, 500, True), (101899, 500, False), (102400, 500, True), (100400, 2000, True), (100399, 2000, False),
    (101500, 100, False), (102300, 100, True)])
def test_the_proof_boundary_T_ge_M_minus_I(T, I, ok):
    facts, why = S.proof(S.build_window(T=T, I=I), interval=I)
    assert (facts is not None) == ok, why


# (c) I comes from the receipt's worker env, else the fork default 500; an unreadable receipt or a bad value is unknown.
@pytest.mark.parametrize("receipt, want", [
    ({"env": {"worker": {}}}, 500),
    ({"env": {"worker": {"MLX_VLM_STREAM_TELEMETRY_INTERVAL": "2000"}}}, 2000),
    ({"env": {"worker": {"MLX_VLM_STREAM_TELEMETRY_INTERVAL": "0"}}}, None),
    ({"env": {"worker": {"MLX_VLM_STREAM_TELEMETRY_INTERVAL": "x"}}}, None),
    ({"env": {}}, None), (None, None)])
def test_the_telemetry_interval_is_the_receipts_else_the_fork_default(tmp_path, receipt, want):
    if receipt is not None:
        (tmp_path / "receipt.json").write_text(json.dumps(receipt))
    assert ph.telemetry_interval(tmp_path)[0] == want


# (a) criterion 2: every case where the record does not prove the runaway.
NO_PROOF = {
    "T_below_M_minus_I": dict(data=S.build_window(T=60000)),
    "T_just_below_boundary": dict(data=S.build_window(T=101899)),
    "no_correlated_request": dict(data=S.build_window(correlated=False)),
    "two_open_requests": dict(data=S.build_window(open_requests=2)),
    "no_failure_line": dict(data=S.build_window(failed=False)),
    "empty_window": dict(data=b""),
    "repeated_failure_line": dict(data=S.build_window(repeat_failure=2)),
    "interval_unknown": dict(data=S.build_window(), interval=None),
    "window_withheld": dict(data=None),
}


@pytest.mark.parametrize("case", sorted(NO_PROOF))
def test_no_proof_is_never_credited_to_the_model(case):
    kw = dict(NO_PROOF[case])
    data = kw.pop("data")
    interval = kw.pop("interval", S.I_REAL)
    if data is None:
        from bench import p426_reconcile as pr
        facts, why = pr.runaway_proof([], None, interval)
    else:
        facts, why = S.proof(data, interval)
    assert facts is None and why, f"{case}: proven"


# ------------------------------------------------------------------------------------------------ promotion at the barrier
# (a)/(c) criterion 1: a candidate the done hook accepts, with its sealed record, is promoted; the leg continues.
def test_a_proven_candidate_is_promoted_at_the_done_barrier_and_the_leg_continues(tmp_path, monkeypatch):
    c, bar = S.run_done_barrier(tmp_path, monkeypatch)
    assert (tmp_path / "b.item0.continue").exists() and S.stop_of(tmp_path) is None
    assert c.p426_dnf == [] and c.p426_faults == [] and c.p426_harness_dnf == [] and c.p426_invalid == []
    (att,) = S.promoted_attempts(c)
    assert att["slot"] == SLOT_A and att["disposition"] == "accepted"
    f = att[S.KIND]
    assert (f["tokens_at_last_telemetry"], f["max_tokens"], f["telemetry_interval"], f["request_id"]) == (
        102000, 102400, 500, S.REQUEST_HEX)
    assert [e["kind"] for e in c.p426_ledger] == ["row"]


# (c) the persisted facts are the sealed record's recorded ones (M the queued value), carrying the record's own hash.
def test_the_promotion_persists_the_recorded_facts_and_the_record_hash(tmp_path, monkeypatch):
    facts = dict(S.FACTS, max_tokens=50000, tokens_at_last_telemetry=49600)
    c, _ = S.run_done_barrier(tmp_path, monkeypatch, facts=facts)
    (att,) = S.promoted_attempts(c)
    assert att[S.KIND]["max_tokens"] == 50000 and att[S.KIND]["tokens_at_last_telemetry"] == 49600
    assert 102400 not in [v for d in S.walk(att[S.KIND]) for v in d.values()]
    rec = json.loads(next((tmp_path / "items").glob("*.json")).read_text())
    assert att[S.KIND]["item_record_sha256"] == rec["sha256"] and ph.sealed_ok(rec)


# (c) criterion 4: promoted, not a DNF: it does not count toward MAX_P426_DNF (the leg already holds the limit).
def test_a_promoted_row_does_not_count_toward_the_dnf_limit(tmp_path, monkeypatch):
    c, _ = S.run_done_barrier(tmp_path, monkeypatch, prior_dnf=ci.MAX_P426_DNF)
    assert (tmp_path / "b.item0.continue").exists() and len(c.p426_dnf) == ci.MAX_P426_DNF
    assert S.promoted_attempts(c)


# ------------------------------------------------------------------------------------------------ criterion 2 at the chain
# Every discard route: an unproven candidate is discarded and the item reruns once; a second fault is its harness_fault_dnf;
# never a leg abort, never a DNF of the transport kind, never a promotion. (The end-to-end discard tests are in test_fix_round.)
DISCARDS = {
    "hook_harness_fault": dict(done=chm.Disposition.harness_fault("tool_call_runaway candidate not proven: T < M - I"),
                               record="missing"),
    "hook_infrastructure_error": dict(done="window unreadable", record="missing"),
    "accepted_but_no_item_record": dict(record="missing"),
    "accepted_but_record_not_reconciled": dict(record="unreconciled"),
}


@pytest.mark.parametrize("case", sorted(DISCARDS))
def test_an_unproven_candidate_is_discarded_and_the_item_reruns_once(tmp_path, monkeypatch, case):
    c, bar = S.run_done_barrier(tmp_path, monkeypatch, **DISCARDS[case])
    assert S.promoted_attempts(c) == [] and not (tmp_path / "b.item0.continue").exists()
    assert S.stop_of(tmp_path) == {"disposition": "harness_fault"}
    assert [(f["slot"], f["rerun_index"]) for f in c.p426_faults] == [(SLOT_A, 0)]
    assert c.p426_dnf == [] and c.p426_harness_dnf == [] and c.p426_invalid == []
    assert not any(e.get("kind") == "row" for e in c.p426_ledger)


@pytest.mark.parametrize("case", sorted(DISCARDS))
def test_a_second_unproven_candidate_is_the_harness_fault_dnf_and_the_leg_continues(tmp_path, monkeypatch, case):
    c, bar = S.run_done_barrier(tmp_path, monkeypatch, rindex=1, **DISCARDS[case])
    assert S.promoted_attempts(c) == []
    assert [(d["slot"], d["kind"]) for d in c.p426_harness_dnf] == [(SLOT_A, "harness_fault_dnf")]
    assert c.p426_dnf == [] and c.p426_invalid == []


# ------------------------------------------------------------------------------------------------ criterion 3: systemic
# (b) an integrity invalidation by the hook at done stays an INVALID leg: the candidate is not promoted.
def test_an_invalidating_done_hook_still_invalidates_the_leg(tmp_path, monkeypatch):
    c, _ = S.run_done_barrier(tmp_path, monkeypatch, done=chm.Disposition.invalidate("owned worker identity changed"))
    assert c.p426_invalid and S.promoted_attempts(c) == [] and not (tmp_path / "b.item0.continue").exists()


# (b) the typed harness-fault stamps keep their route (not candidates).
@pytest.mark.parametrize("cause", ["cleanup_uncertain", "grader_infra", "hook_infra"])
def test_the_typed_harness_fault_stamps_keep_their_route(tmp_path, cause):
    c = bare(tmp_path)
    load, leg, inv, rec, att, ids = scenario(tmp_path)
    att["transport_abort"] = dict(cause=cause, error="x", stage="ready", cleanup_status=GOOD_CLEANUP)
    c.partial_ids = lambda out: ids
    c.validate_partial = lambda *a, **k: None
    c.after_invocation = lambda *a, **k: None
    c.progress["invocations"].append(rec)
    c.p426_settle_problems = lambda load: []
    c.p426_second_scan = lambda *a, **k: dict(certain=True)
    c.p426_faults_evidence = lambda *a, **k: None
    out = c.handle_incomplete(load, leg, inv, rec, att, ["rc"], sup=dict(state="exited"), view=leg)
    assert out in ("harness_fault", "paused", "dnf") and c.p426_dnf == []


# (b) systemic aborts: a DNF-class abort on a changed identity / uncertain cleanup still aborts the chain.
@pytest.mark.parametrize("kw, ctor", [
    ({}, dict(worker=dict(pid=2, create_time=10))), ({}, dict(worker=None)), ({}, dict(router_ok=False)),
    (dict(cleanup=dict(GOOD_CLEANUP, survivors=["p"])), {}), (dict(cleanup=None), {})])
def test_systemic_faults_still_abort_a_generic_dnf(tmp_path, kw, ctor):
    c = bare(tmp_path, **ctor)
    load, leg, inv, rec, att, ids = scenario(tmp_path, **kw)
    c.partial_ids = lambda out: ids
    c.validate_partial = lambda *a, **k: None
    c.after_invocation = lambda *a, **k: None
    c.progress["invocations"].append(rec)
    with pytest.raises(co.ChainAbort):
        c.handle_incomplete(load, leg, inv, rec, att, ["rc"], sup=dict(state="exited"), view=leg)


# (b) the existing DNF causes still go through §4.3 eligibility.
@pytest.mark.parametrize("cause", list(ci.P426_DNF_CAUSES))
def test_a_generic_dropped_stream_dnf_still_enters_the_dnf_route(tmp_path, cause):
    c = bare(tmp_path)
    load, leg, inv, rec, att, ids = scenario(tmp_path, cause=cause)
    c.partial_ids = lambda out: ids
    c.validate_partial = lambda *a, **k: None
    c.after_invocation = lambda *a, **k: None
    c.progress["invocations"].append(rec)
    seen = []
    c.p426_dnf_eligible = lambda *a, **k: seen.append(1)
    assert c.handle_incomplete(load, leg, inv, rec, att, ["rc"], sup=dict(state="exited"), view=leg) == "dnf"
    assert seen and len(c.p426_dnf) == 1 and c.p426_harness_dnf == []


# (b) the limit still bites for a generic DNF.
def test_the_dnf_limit_still_aborts_a_generic_dnf(tmp_path):
    c = bare(tmp_path)
    c.p426_dnf = [dict(slot=f"{BASE}|old{n}", session="s1", language="python", arm="A") for n in range(ci.MAX_P426_DNF)]
    load, leg, inv, rec, att, ids = scenario(tmp_path)
    c.partial_ids = lambda out: ids
    c.validate_partial = lambda *a, **k: None
    c.progress["invocations"].append(rec)
    with pytest.raises(co.ChainAbort, match="DNF"):
        c.handle_incomplete(load, leg, inv, rec, att, ["rc"], sup=dict(state="exited"), view=leg)


# ------------------------------------------------------------------------------------------------ criterion 6: non-p426
# (b) a chain without the p426_continue policy that reaches a candidate row refuses it (a ChainAbort), never promotes.
@pytest.mark.parametrize("policy", ["abort_restart", "incident_retry"])
def test_a_non_p426_chain_refuses_a_candidate_row(tmp_path, monkeypatch, policy):
    from bench.tests import test_s27_fe_chain as FE
    c = FE.bare(tmp_path, policy=policy)
    c.hooks = S.DoneHooks()
    c.web_record, c.web_rules = (lambda *a, **k: {}), (lambda arm: None)
    bar = FE.barrier(tmp_path, c, names=("a",))
    S.write_item_record(tmp_path, f"{FE.BASE}|a")
    monkeypatch.setattr(core.cr, "read_rows", lambda p: [S.candidate_row("a")])
    (tmp_path / "b.item0.ready").write_text("{}")
    c.pump_barrier(bar)
    (tmp_path / "b.item0.done").write_text(json.dumps({"id": "python/a"}))
    with pytest.raises(co.ChainAbort, match="candidate"):
        c.pump_barrier(bar)
    assert S.promoted_attempts(c) == [] and c.p426_dnf == []
