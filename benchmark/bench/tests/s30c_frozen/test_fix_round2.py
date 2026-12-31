"""S30 / C397 — fourth delivery: the fix-round-2 findings, each with its reproducible failing case through public interfaces.

  1  (P10)  a discarded candidate + its rerun leave TWO rows for one id: every flat reader takes the authoritative row from the
            slot inventory (`session_rows`, `session_slots`, `load_attempt`, `_kv_load_attempt`, signals' `_plain_attempt`);
  2  (P9)   a proven candidate whose window has no completed request: engagement is not observable, not an invalidation;
  3  (P11)  a proven candidate with an accounting-only fault is promoted with the accounting-fault marking, never rerun;
  4  (P12)  un-charging the errored tool part restores the WHOLE gate state (crossing metadata included);
  5  (GLM)  hook dispositions: no failure line on a settled window -> rerun; an empty worker log on the ON arm -> invalidate.
Findings 2, 3, 5 are driven through the real `P426Hooks` over the fake-ops world of `test_b2_frozen_s4_reconcile` (the done hook's
`after_attempt`); the chain half of 3 through the done barrier. Class of each test in the comment above it:
(a) reproduces a failure the fix round repairs, (b) preserves an invariant, (c) new behaviour.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench import chain_hooks as chm
from bench import chain_rows as cr
from bench import p426_hooks as ph
from bench import p426_reconcile as prc
from bench import p426_signals as sig
from bench import p426_verify as V
from bench import token_turn_gate as tg
from bench.tests import b2_frozen_support as BS
from bench.tests import test_b2_frozen_s4_reconcile as S4
from bench.tests import test_p371_chain_rows as RW
from bench.tests.s30c_frozen import support as S
from bench.tests.s30c_frozen.test_fix_round import FakeReader


# ================================================================================================ findings 2, 3, 5: the done hook
def candidate_row_of(usage):
    r = S4.row(usage)
    r.update(nonconv_kind=S.CANDIDATE, nonconv_flags=[S.CANDIDATE],
             tool_call_runaway_candidate=dict(message_id="msg_x", tool_part_id="p", tool="write", rc=1,
                                              requests_started=len(usage) + 1))
    return r


def runaway_lines(*, T=S.T_REAL, failure=True):
    """The runaway request's lines after the completed ones: started, queued, telemetry (500 .. T), the failure line."""
    fixture = S.real_window_lines()
    queued = next(ln for ln in fixture if "Generation queued" in ln)
    tele = next(ln for ln in fixture if "Stream Telemetry" in ln)
    lines = [BS.started_line(at=BS.ts(100)), queued, tele, tele.replace("tokens=500", f"tokens={T}")]
    if failure:
        lines.append(BS.failed_line(at=BS.ts(200), error=prc.INCOMPLETE_TOOL_CALL, in_flight=0))
    return lines


def run_candidate_item(tmp_path, monkeypatch, *, arm="off", usage=S4.USAGE, served=None, runaway=True, failure=True,
                       draft=None, T=S.T_REAL):
    """One candidate item through the real done hook. `usage`: the client's completed requests; `served`: what the server logged
    for them (default the same); `runaway=False`: the runaway request left no line in the log at all. -> (env, slot, disposition,
    the sealed item record, hooks)."""
    h, env, slot, ctx, _run = S4.hooks(tmp_path, monkeypatch, arm=arm)
    assert h.before_attempt(slot, ctx("ready")).kind == "accept"
    (Path(env["out"]) / ph.RECEIPT).write_text(json.dumps(dict(env=dict(worker={}))))    # I: the fork default 500 (absent key)
    rp = Path(env["out"]) / "items" / (cr.slot_file(slot) + ".ready.json")
    ready = json.loads(rp.read_text())
    served = [list(u) for u in (usage if served is None else served)]
    lines = BS.item_window(S4.SESSION, served, draft=draft) if served else []
    failed = 1 if runaway and failure else 0
    if runaway:
        lines += runaway_lines(T=T, failure=failure)
    with env["log"].open("a") as f:
        f.write(BS.window(lines).decode() if lines else "")
    m = json.loads(env["metrics"].read_text())["summary"] if env["metrics"].exists() else BS.summary()
    env["metrics"].write_text(json.dumps({"summary": BS.counters_after(m, served, failed=failed, decode_s=10.0)}))
    done = dict(id="python/p1", attempt_id="python/p1#1.0", passed=False, nonconv_kind=S.CANDIDATE, evidence={}, receipts=None,
                final_tree=None)
    d = h.after_attempt(slot, done, ctx("done", ready=ready, row_=candidate_row_of(usage)))
    rec_path = Path(env["out"]) / "items" / (cr.slot_file(slot) + ".json")
    rec = json.loads(rec_path.read_text()) if rec_path.exists() else None
    return env, slot, d, rec, h


GOOD = S4.GOOD


# (a) P9 / finding 2: ON arm, the proven runaway was the item's only request (no completed request in the window): engagement is
# not observable and the candidate is accepted for promotion (candidate 2 invalidated the leg here).
def test_a_proven_candidate_with_no_completed_request_is_accepted_on_the_on_arm(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[])
    try:
        assert d.kind == "accept", (d.kind, d.reason)
        assert rec["verdict"] == "reconciled" and rec["case"] == "tool_call_runaway"
        assert rec["checks"]["engagement"]["ok"] is True
        assert rec[S.KIND]["max_tokens"] == S.M_REAL and rec[S.KIND]["tokens_at_last_telemetry"] == S.T_REAL
    finally:
        env["ops"].cancel()


# (b) the engagement check is unchanged when the window HAS completed requests: an ON arm without drafter counters invalidates.
def test_engagement_still_invalidates_an_on_candidate_with_completed_requests_and_no_drafter_counters(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, arm="on")
    try:
        assert d.kind == "invalidate"
    finally:
        env["ops"].cancel()


# (b) ... and an engaged ON arm with completed requests is accepted as before.
def test_an_engaged_on_candidate_with_completed_requests_is_accepted(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, arm="on", draft=lambda i, g: GOOD)
    try:
        assert d.kind == "accept" and rec["verdict"] == "reconciled" and rec["case"] == "tool_call_runaway"
    finally:
        env["ops"].cancel()


# (b) the OFF arm with a proven candidate and completed requests: accepted (the plain case, preserved).
def test_a_proven_candidate_with_completed_requests_is_accepted_on_the_off_arm(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch)
    try:
        assert d.kind == "accept" and rec[S.KIND]["request_id"] == S.REQUEST_HEX
    finally:
        env["ops"].cancel()


# (a) P11 / finding 3: proven, and ONLY an accounting check fails (the server's counts for a completed request differ from the
# client's): the §5.3 accounting-fault path, the outcome kept (candidate 2 reran the item here).
def test_a_proven_candidate_with_an_accounting_only_fault_takes_the_accounting_fault_path(tmp_path, monkeypatch):
    served = [list(u) for u in S4.USAGE]
    served[0][1] += 2
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, served=served)
    try:
        assert d.kind == "accounting_fault", (d.kind, d.reason)
        assert rec["verdict"] == "invalid" and rec["fault_class"] == "accounting" and rec["case"] == "tool_call_runaway"
        assert rec["checks"]["runaway_proof"]["ok"] is True and rec["checks"]["pairing"]["ok"] is False
        side = Path(env["out"]) / "items" / (cr.slot_file(slot) + ".accounting.json")
        assert side.exists() and json.loads(side.read_text())["item_record_sha256"] == rec["sha256"]
    finally:
        env["ops"].cancel()


# (b) an accounting fault whose runaway proof FAILS is never promoted: no accounting-fault disposition, a rerun.
def test_an_accounting_fault_without_a_proof_is_a_rerun_not_a_promotion(tmp_path, monkeypatch):
    served = [list(u) for u in S4.USAGE]
    served[0][1] += 2
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, served=served, T=60000)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (a) finding 5: no failure line on a settled window (completed requests only) -> rerun, never an accept / promotion.
def test_no_failure_line_on_a_settled_window_is_a_rerun(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, runaway=False)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
        assert rec["verdict"] != "reconciled" and S.KIND not in rec
    finally:
        env["ops"].cancel()


# (a) finding 5: an EMPTY worker log on the ON arm (no request line at all) is the systemic carve-out: invalidate.
def test_an_empty_worker_log_on_the_on_arm_invalidates(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[], runaway=False)
    try:
        assert d.kind == "invalidate", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (b) the same empty log on the OFF arm has no engagement to judge: the candidate is unproven -> rerun.
def test_an_empty_worker_log_on_the_off_arm_is_a_rerun(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, arm="off", usage=[], runaway=False)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (c) T below M - I on a settled window (with completed requests): unproven -> rerun, through the real hook.
def test_a_runaway_that_did_not_spend_its_budget_is_a_rerun(tmp_path, monkeypatch):
    env, slot, d, rec, _ = run_candidate_item(tmp_path, monkeypatch, T=60000)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
        assert S.KIND not in rec and rec["verdict"] != "reconciled"
    finally:
        env["ops"].cancel()


# ---- finding 3, the chain half: promoted with the §5.3 marking (never rerun), and the slot inventory scores it
def accounting_record(root, slot, rindex=0, *, proof_ok=True, fault_class="accounting", verdict="invalid"):
    return ph.write_exclusive(Path(root) / ph.ITEMS_DIR / ph.record_name(slot, rindex, "json"),
                              dict(slot=slot, verdict=verdict, case=prc.RUNAWAY_CASE, fault_class=fault_class, problems=["pairing"],
                                   checks=dict(runaway_proof=dict(ok=proof_ok), pairing=dict(ok=False)),
                                   tool_call_runaway=dict(S.FACTS, interval_source="fork default")))


def accounting_barrier(tmp_path, monkeypatch, **record_kw):
    from bench.tests import test_s27_fe_chain as FE
    c = FE.bare(tmp_path)
    c.hooks = S.DoneHooks(done=chm.Disposition("accounting_fault", reason="pairing"))
    c.web_record, c.web_rules = (lambda *a, **k: {}), (lambda arm: None)
    c.p426_write_accounting = lambda *a, **k: True          # the hook wrote the sealed sidecar (tested above through the hook)
    bar = FE.barrier(tmp_path, c, names=("a",))
    accounting_record(tmp_path, f"{FE.BASE}|a", **record_kw)
    return S.run_done_barrier(tmp_path, monkeypatch, chain=c, bar=bar, record="none")


# (a) a proven candidate the hook reports as an accounting fault is PROMOTED, marked, the leg continues.
def test_the_chain_promotes_a_proven_candidate_with_an_accounting_fault_and_marks_it(tmp_path, monkeypatch):
    c, _ = accounting_barrier(tmp_path, monkeypatch)
    (att,) = S.promoted_attempts(c)
    assert att["disposition"] == "accepted" and att.get("accounting_fault") is True
    assert (tmp_path / "b.item0.continue").exists() and S.stop_of(tmp_path) is None
    assert c.p426_faults == [] and c.p426_dnf == [] and c.p426_harness_dnf == []


# (b) without a passing runaway proof in the record (or a non-accounting fault class) it is discarded, not promoted.
@pytest.mark.parametrize("kw", [dict(proof_ok=False), dict(fault_class="integrity"), dict(verdict="reconciled")])
def test_an_accounting_disposition_without_a_proven_record_is_discarded(tmp_path, monkeypatch, kw):
    c, _ = accounting_barrier(tmp_path, monkeypatch, **kw)
    assert S.promoted_attempts(c) == [] and S.stop_of(tmp_path) == {"disposition": "harness_fault"}
    assert len(c.p426_faults) == 1


# (a) the slot inventory scores a promoted candidate carrying the accounting marking (candidate 2 refused it).
def test_the_slot_inventory_scores_a_promoted_candidate_with_an_accounting_fault(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["b"], rows=[S.candidate_row("b")])
    ch.attempt("b", 0, "accepted", accounting_fault=True, reason="pairing",
               tool_call_runaway=dict(S.FACTS, item_record_sha256="0" * 64))
    s = ch.load().scored[RW.slot("b")]
    assert s.accounting_fault is True and s.row["nonconv_kind"] == S.KIND and s.row["converged"] is False


# (b) an UNPROVEN candidate with an accounting marking is still never scored.
def test_an_unproven_candidate_with_an_accounting_marking_is_still_never_scored(tmp_path):
    ch = RW.Chain(tmp_path)
    ch.doc["p426"] = True
    ch.inv(["b"], rows=[S.candidate_row("b")])
    ch.attempt("b", 0, "accepted", accounting_fault=True, reason="pairing")
    with pytest.raises(cr.ChainRowsError):
        ch.load()


# ================================================================================================ finding 4: the whole gate state
STATE_FIELDS = ("previous_tool", "identical_run", "max_identical_run_live", "stop_reason", "first_crossing_request",
                "output_at_crossing", "decision_backlog_max", "stall_wait", "last_progress_boundary", "best", "requests_at_kill")


def gate_state(gate):
    state = {k: getattr(gate, k) for k in STATE_FIELDS}
    state["flags"] = sorted(gate.flags - {S.CANDIDATE})
    state["report"] = gate.report()
    state["usage"] = dict(gate.usage)
    state["request_usage"] = list(gate.request_usage)
    return state


def prior_steps(n):
    steps, live = [], []
    for i in range(n):
        step, mid, tokens = S.completed_write_step(i)
        steps += step
        live.append((mid, tokens))
    return steps, live


def reference_state(steps, live, policy=None):
    """The gate as the stream left it BEFORE the runaway step: fed only the completed steps."""
    gate = tg.TokenTurnGate(5, **({} if policy is None else dict(policy=policy)))
    stream = tg.EventStream(gate)
    stream.feed(S.as_bytes(steps))
    return gate_state(gate)


def candidate_state(steps, live, policy=None):
    gate = tg.TokenTurnGate(5, **({} if policy is None else dict(policy=policy)))
    stream, result, error = S.replay(steps + S.real_events()[3:], S.export_with_live_steps(live), gate=gate)
    assert error is None, error
    return gate_state(gate), gate


# (a) P12: the errored part would be the 8th identical call: the charge sets looping AND the crossing metadata; after un-charging
# the gate report equals the report before the runaway step (candidate 2 left the crossing metadata set).
def test_uncharging_restores_the_whole_gate_report_including_crossing_metadata():
    steps, live = prior_steps(7)
    after, gate = candidate_state(steps, live)
    before = reference_state(steps, live)
    assert after == before
    assert after["first_crossing_request"] is None and after["output_at_crossing"] is None
    assert after["report"]["first_crossing_request"] is None and after["report"]["decision_backlog_max"] == 0
    assert after["report"]["post_threshold_tokens_known"] == 0 and after["stop_reason"] is None
    assert gate.primary == S.CANDIDATE and "looping" not in gate.flags


# (b) a crossing the gate already had BEFORE the errored part (hard ceiling at 3 requests) is kept exactly, not erased.
def test_a_crossing_decided_before_the_errored_part_is_kept():
    policy = dict(tg.POLICY, requests=3)
    steps, live = prior_steps(3)
    after, gate = candidate_state(steps, live, policy=policy)
    before = reference_state(steps, live, policy=policy)
    assert before["stop_reason"] == "hard_ceiling" and before["first_crossing_request"] == 3
    assert after == before
    assert gate.primary == "hard_ceiling" and S.CANDIDATE in gate.flags              # the earlier kill keeps precedence


# (b) the gate's other accounting is untouched: usage of the completed steps, tool events of the completed calls.
def test_the_completed_steps_stay_charged_and_the_errored_part_is_not_a_tool_event():
    steps, live = prior_steps(4)
    stream, result, error = S.replay(steps + S.real_events()[3:], S.export_with_live_steps(live))
    assert error is None
    assert len(stream.gate.usage) == 4 and len(stream.tool_events) == 4 and stream.gate.max_identical_run_live == 4


# ================================================================================================ finding 1: the flat readers
WAVE_DIR = V.WAVE
ATTEMPT = "tg1-p426-off-s1.a1"
ITEMS = ("a", "b")


def seeded(row):
    return dict(row, sampler_seed=7)


def plain_row(item, converged=True):
    return seeded(RW.row(item, converged=converged))


def item_record(root, slot, rindex=0, *, facts=None, unproven=False):
    path = Path(root) / ph.ITEMS_DIR / ph.record_name(slot, rindex, "json")
    if facts is not None:
        return S.write_item_record(root, slot, rindex, facts=facts)
    body = dict(slot=slot, verdict="invalid" if unproven else "reconciled", case="tool_call_runaway_unproven" if unproven
                else "completed", problems=["runaway_proof"] if unproven else [])
    return ph.write_exclusive(path, body)


def build_leg(tmp_path, scenario):
    """A tg1-p426 attempt `s1` on disk (the layout the readers load): leg.json, chain.json, HARVEST.json, schedule.json, the rows
    files, the item records. `scenario`: "normal_rerun" (item b: a discarded candidate, then a normal rerun), "promoted_rerun"
    (a discarded candidate, then a promoted candidate), "duplicate" (two accepted rows of b, no harness fault), "plain"."""
    results = tmp_path / "results"
    ch = RW.Chain(tmp_path)
    ch.root = results / WAVE_DIR / ATTEMPT
    ch.doc["p426"] = True
    slot_b = RW.slot("b")
    if scenario == "plain":
        ch.inv(["a", "b"], rows=[plain_row("a"), plain_row("b", converged=False)], attempt=1)
    elif scenario == "duplicate":
        ch.inv(["a", "b"], rows=[plain_row("a"), plain_row("b")], attempt=1)
        ch.inv(["b"], rows=[plain_row("b")], attempt=2, phase="rerun", rerun_index=1)
    else:
        ch.inv(["a", "b"], rows=[plain_row("a"), seeded(S.candidate_row("b"))], attempt=1)
        ch.attempt("b", 0, "harness_fault", reason="tool_call_runaway candidate not proven: x", stage=cr.RUNAWAY_STAGE)
        if scenario == "normal_rerun":
            ch.inv(["b"], rows=[plain_row("b", converged=False)], attempt=2, phase="rerun", rerun_index=1)
        else:
            ch.inv(["b"], rows=[seeded(S.candidate_row("b"))], attempt=2, phase="rerun", rerun_index=1)
    root = ch.root
    item_record(root, RW.slot("a"))
    if scenario == "plain":
        item_record(root, slot_b)
    elif scenario == "duplicate":
        item_record(root, slot_b)
    else:
        item_record(root, slot_b, 0, unproven=True)                                  # the discarded attempt's record
        if scenario == "normal_rerun":
            item_record(root, slot_b, 1)
        else:
            rec = item_record(root, slot_b, 1, facts=dict(S.FACTS))
            ch.attempt("b", 1, "accepted", tool_call_runaway=dict(S.FACTS, item_record_sha256=rec["sha256"]))
    (root / "chain.json").write_text(json.dumps(ch.doc))
    (root / "leg.json").write_text(json.dumps(dict(session="s1")))
    (root / "HARVEST.json").write_text(json.dumps(dict(files=[])))
    (root / "schedule.json").write_text(json.dumps(dict(blocks=[dict(legs=[dict(lang="python", invocations=[
        dict(names=list(ITEMS))])])])))
    return results, root


class AttemptReader(FakeReader):
    def __init__(self, results):
        super().__init__()
        self.root = Path(results)

    def read_bytes(self, f, label=None):
        data = super().read_bytes(f, label)
        self.inputs[self.rel(f)] = len(data)                 # the real reader keys its recorded inputs by the relative name
        return data


def read_all(results, root):
    """Every flat reader's view of the leg: {reader: {id: row}}. A reader that refuses raises (the caller compares)."""
    rd = AttemptReader(results)
    out = {}
    out["session_rows"] = V.session_rows(rd, root / "s1", "s1", "w")
    out["session_slots"] = V.session_slots(AttemptReader(results), root / "s1", "s1", "w")[0]
    out["load_attempt"] = V.load_attempt(AttemptReader(results), ATTEMPT, "s1", "w")["rows"]
    out["kv_load_attempt"] = V._kv_load_attempt(AttemptReader(results), ATTEMPT, "s1", "w")["rows"]
    out["signals_plain_attempt"] = sig._plain_attempt(AttemptReader(results), root, "s1")["rows"]
    return out


# (a) P10: a discarded candidate + its NORMAL rerun: every flat reader reads the rerun's row, no duplicate refusal.
def test_a_discarded_candidate_and_its_normal_rerun_are_read_as_the_rerun_by_every_flat_reader(tmp_path):
    results, root = build_leg(tmp_path, "normal_rerun")
    views = read_all(results, root)
    for name, rows in views.items():
        assert sorted(rows) == ["python/a", "python/b"], name
        b = rows["python/b"]
        assert b.get("nonconv_kind") is None and b["converged"] is False and not b.get("tool_call_runaway_candidate"), name


# (a) P10: a discarded candidate + a PROMOTED rerun: every flat reader reads the promoted `tool_call_runaway` row.
def test_a_discarded_candidate_and_its_promoted_rerun_are_read_as_the_promoted_row_by_every_flat_reader(tmp_path):
    results, root = build_leg(tmp_path, "promoted_rerun")
    views = read_all(results, root)
    for name, rows in views.items():
        b = rows["python/b"]
        assert b["nonconv_kind"] == S.KIND and b["converged"] is False, name
        assert b[S.KIND]["max_tokens"] == S.M_REAL and S.CANDIDATE not in (b.get("nonconv_flags") or []), name


# (b) a true duplicate (two rows of one id that no harness-fault attempt explains) is still refused by every flat reader.
@pytest.mark.parametrize("reader", ["session_rows", "session_slots", "load_attempt", "kv_load_attempt", "signals_plain_attempt"])
def test_a_true_duplicate_is_still_refused(tmp_path, reader):
    results, root = build_leg(tmp_path, "duplicate")
    calls = dict(
        session_rows=lambda: V.session_rows(AttemptReader(results), root / "s1", "s1", "w"),
        session_slots=lambda: V.session_slots(AttemptReader(results), root / "s1", "s1", "w"),
        load_attempt=lambda: V.load_attempt(AttemptReader(results), ATTEMPT, "s1", "w"),
        kv_load_attempt=lambda: V._kv_load_attempt(AttemptReader(results), ATTEMPT, "s1", "w"),
        signals_plain_attempt=lambda: sig._plain_attempt(AttemptReader(results), root, "s1"))
    with pytest.raises(V.RefusalError):
        calls[reader]()


# (b) a plain leg (no candidate, no rerun) reads exactly as before through every flat reader.
def test_a_plain_leg_reads_unchanged_through_every_flat_reader(tmp_path):
    results, root = build_leg(tmp_path, "plain")
    for name, rows in read_all(results, root).items():
        assert sorted(rows) == ["python/a", "python/b"] and rows["python/b"]["converged"] is False, name


# (b) the discarded attempt's item record is read and ignored (the accepted attempt's record is the one used): a sealed
# record for the superseded attempt must not become the rerun's record.
def test_the_item_records_of_a_rerun_slot_are_the_accepted_attempts(tmp_path):
    results, root = build_leg(tmp_path, "promoted_rerun")
    att = V.load_attempt(AttemptReader(results), ATTEMPT, "s1", "w")
    assert att["items"]["python/b"]["case"] == "tool_call_runaway" and att["items"]["python/b"]["verdict"] == "reconciled"
    assert att["items"]["python/b"]["slot"] == RW.slot("b")


# (a) a promoted rerun whose accepted record does not match its facts is refused by the loaders that check records.
def test_a_promoted_rerun_not_standing_on_its_record_is_refused(tmp_path):
    results, root = build_leg(tmp_path, "promoted_rerun")
    rec_path = root / "items" / ph.record_name(RW.slot("b"), 1, "json")
    doc = json.loads(rec_path.read_text())
    doc["tool_call_runaway"]["max_tokens"] = 1
    rec_path.write_text(json.dumps(doc))
    with pytest.raises(V.RefusalError):
        V.load_attempt(AttemptReader(results), ATTEMPT, "s1", "w")
