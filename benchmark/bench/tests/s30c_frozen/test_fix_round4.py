"""S30 / C397 — sixth delivery: fix round 4 (Sol P10, P11, P13; finding 3 is covered by the two promoted-accounting tests of
`test_fix_round3`, which run in the same directory).

  1  (P10)  ON arm, a candidate whose window holds request lines but no completed request, with a FAILED proof (T < M - I, or no
            `incomplete tool call` failure line): a harness fault (rerun), not an invalidation; with a completed request the
            engagement check still applies; an empty log stays systemic (all through the real `P426Hooks.after_attempt`);
  2  (P11)  signals' `_plain_attempt` reads a slot ending in `harness_fault_dnf` (the discard route's end) and labels it a harness
            DNF, not `transport_dnf`; a transport DNF keeps its label; a tampered sidecar refuses;
  4  (P13)  `runaway_proof` refuses two open requests even when the latest one reaches T >= M - I.
Class of each test in the comment above it: (a) reproduces a failure the fix round repairs, (b) preserves an invariant.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench import chain_rows as cr
from bench import p426_hooks as ph
from bench import p426_reconcile as prc
from bench import p426_signals as sig
from bench import p426_verify as V
from bench.tests import b2_frozen_support as BS
from bench.tests import test_b2_frozen_s4_reconcile as S4
from bench.tests import test_p371_chain_rows as RW
from bench.tests.s30c_frozen import support as S
from bench.tests.s30c_frozen import test_fix_round2 as R2
from bench.tests.s30c_frozen import test_fix_round3 as R3


# ================================================================================================ 1 (P10): the done hook
ORIGINAL_RUNAWAY_LINES = R2.runaway_lines


def other_failure_lines(*, T=S.T_REAL, failure=True):
    """The runaway request's lines, but ended by ANOTHER server error (no `incomplete tool call` failure line)."""
    lines = ORIGINAL_RUNAWAY_LINES(T=T, failure=False)
    lines.append(BS.failed_line(at=BS.ts(200), error="stream_closed_before_completion", in_flight=0))
    return lines


# (a) ON arm, no completed request, the proof FAILED on T < M - I (a settled window: the failure line is there): a rerun.
def test_an_unproven_first_request_candidate_on_the_on_arm_is_a_rerun_not_an_invalidation(tmp_path, monkeypatch):
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[], T=60000)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
        assert rec["verdict"] != "reconciled" and S.KIND not in rec
    finally:
        env["ops"].cancel()


# (a) ... and when the window shows no failure line of the runaway (another server error ended the request).
def test_a_first_request_candidate_without_its_failure_line_on_the_on_arm_is_a_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(R2, "runaway_lines", other_failure_lines)
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[])
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
        assert S.KIND not in rec
    finally:
        env["ops"].cancel()


# (b) the OFF arm reruns too (no engagement to judge): unchanged.
def test_an_unproven_first_request_candidate_on_the_off_arm_is_a_rerun(tmp_path, monkeypatch):
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="off", usage=[], T=60000)
    try:
        assert d.kind == "harness_fault", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (b) with a completed request in the window the engagement check still applies on the ON arm (no drafter counters): the
# leg is invalidated even though the proof failed.
def test_engagement_still_applies_when_the_window_has_a_completed_request(tmp_path, monkeypatch):
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="on", T=60000)
    try:
        assert d.kind == "invalidate", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (b) an EMPTY log (no request line at all) on the ON arm stays the systemic carve-out.
def test_an_empty_log_on_the_on_arm_stays_systemic(tmp_path, monkeypatch):
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[], runaway=False)
    try:
        assert d.kind == "invalidate", (d.kind, d.reason)
    finally:
        env["ops"].cancel()


# (b) the proven first-request candidate is still accepted on the ON arm (finding 2 of round 2, preserved).
def test_a_proven_first_request_candidate_on_the_on_arm_is_still_accepted(tmp_path, monkeypatch):
    env, slot, d, rec, _ = R2.run_candidate_item(tmp_path, monkeypatch, arm="on", usage=[])
    try:
        assert d.kind == "accept" and rec["verdict"] == "reconciled"
    finally:
        env["ops"].cancel()


# ================================================================================================ 2 (P11): signals' reader
def plain(results, root):
    return sig._plain_attempt(R3.AttemptReader(results), root, "s1")


def with_planned(att):
    return dict(att, planned=len(att["planned_ids"]))


# (a) the discard route's terminal state is read by the signals' plain reader and labelled a harness DNF.
@pytest.mark.parametrize("leg", ["discard_hdnf", "plain_hdnf"])
def test_signals_read_a_harness_dnf_slot_and_label_it_a_harness_dnf(tmp_path, leg):
    results, root = R3.make_leg(tmp_path, leg)
    att = plain(results, root)
    assert sorted(att["rows"]) == ["python/a"] and sorted(att["dnf"]) == ["python/b"]
    q = sig._arm_quality(with_planned(att))
    assert q["transport_dnf"] == [], "a harness DNF is not a transport DNF"
    assert q["nonconv_kinds"] == {"harness_fault_dnf": 1}
    assert sig._ending(att, "python/b")["nonconv_kind"] == "harness_fault_dnf"
    assert q["strict"] == 1 and q["planned"] == 2


# (a) the harness DNF is a strict fail like any DNF slot: it never counts as a converged or passing slot.
def test_a_harness_dnf_slot_is_a_non_success_in_the_noise_floor_outcomes(tmp_path):
    results, root = R3.make_leg(tmp_path, "discard_hdnf")
    att = plain(results, root)
    assert sig._planned_outcomes(att)["python/b"] == (False, False)


# (b) a transport DNF keeps its label.
def transport_dnf_leg(tmp_path):
    results = tmp_path / "results"
    ch = RW.Chain(tmp_path)
    ch.root = results / R2.WAVE_DIR / R2.ATTEMPT
    ch.doc["p426"] = True
    ch.inv(["a"], rows=[R2.plain_row("a")], attempt=1, expected=["a"])
    root = ch.root
    R3.sealed_item(root, RW.slot("a"))
    ch.doc["p426_dnf"] = [dict(slot=RW.slot("b"), session="s1", language="python", item="b",
                               abort=dict(cause="dropped_stream", error="x"))]
    (root / "chain.json").write_text(json.dumps(ch.doc))
    (root / "schedule.json").write_text(json.dumps(dict(blocks=[dict(legs=[dict(lang="python", invocations=[
        dict(names=["a", "b"])])])])))
    return results, root


def test_a_transport_dnf_keeps_its_transport_label(tmp_path):
    results, root = transport_dnf_leg(tmp_path)
    att = plain(results, root)
    q = sig._arm_quality(with_planned(att))
    assert q["transport_dnf"] == ["python/b"] and q["nonconv_kinds"] == {"transport_dnf": 1}
    assert sig._ending(att, "python/b")["nonconv_kind"] == "transport_dnf"


# (b) a tampered harness-DNF sidecar still refuses (the plain reader validates it like the other loaders).
@pytest.mark.parametrize("leg", ["discard_hdnf", "plain_hdnf"])
def test_a_tampered_harness_dnf_sidecar_refuses_in_the_signals_reader(tmp_path, leg):
    results, root = R3.make_leg(tmp_path, leg)
    R3.tampered_hdnf(root, leg)
    with pytest.raises(V.RefusalError, match="unsealed or not chain.json's record"):
        plain(results, root)


# (b) a stray harness-DNF sidecar (a slot that is no harness DNF) refuses there as well.
def test_a_stray_harness_dnf_sidecar_refuses_in_the_signals_reader(tmp_path):
    results, root = R3.make_leg(tmp_path, "plain_accounting")
    R3.stray_hdnf(root, "plain_accounting")
    with pytest.raises(V.RefusalError):
        plain(results, root)


# (b) a plain leg reads unchanged and labels nothing as a DNF.
def test_a_plain_leg_has_no_dnf_label_in_the_signals_reader(tmp_path):
    results, root = R2.build_leg(tmp_path, "plain")
    att = plain(results, root)
    q = sig._arm_quality(with_planned(att))
    assert q["transport_dnf"] == [] and "harness_fault_dnf" not in q["nonconv_kinds"] and sorted(att["rows"]) == ["python/a", "python/b"]


# ================================================================================================ 4 (P13): two open requests
def two_open_window(*, earlier_terminal=False, T=S.T_REAL, M=S.M_REAL):
    """Two requests open at the failure: an EARLIER one (started, queued, telemetry, never terminated) and the latest, which
    reaches T >= M - I and fails with the incomplete-tool-call error. `earlier_terminal`: the earlier request completed first
    (the ordinary single-open case, the control)."""
    fixture = S.real_window_lines()
    queued = next(ln for ln in fixture if "Generation queued" in ln)
    tele = next(ln for ln in fixture if "Stream Telemetry" in ln)
    first, second = "116fcb470", S.REQUEST_HEX
    lines = [BS.started_line(at=BS.ts(10), in_flight=1), queued.replace(S.REQUEST_HEX, first),
             tele.replace("uid=4680625152", f"uid={int(first, 16)}")]
    if earlier_terminal:
        lines.append(BS.completed_line(at=BS.ts(20), session=S4.SESSION, prompt_tokens=100, generated_tokens=500))
    lines += [BS.started_line(at=BS.ts(100), in_flight=1 if earlier_terminal else 2),
              queued.replace("max_tokens=102400", f"max_tokens={M}")]
    for n in range(500, T + 1, 500):
        lines.append(tele.replace("tokens=500", f"tokens={n}"))
    lines.append(BS.failed_line(at=BS.ts(200), error=prc.INCOMPLETE_TOOL_CALL, in_flight=0))
    return BS.window(lines)


# (a) two open requests at the failure: refused although the latest request reaches T >= M - I.
def test_two_open_requests_are_refused_even_when_the_latest_reaches_the_budget():
    facts, why = S.proof(two_open_window())
    assert facts is None, "the proof accepted a window with two open requests"
    assert why and "open" in why


# (b) the control: the earlier request completed, so exactly one request is open: proven.
def test_one_open_request_after_an_earlier_completed_one_is_proven():
    facts, why = S.proof(two_open_window(earlier_terminal=True))
    assert why is None and facts["tokens_at_last_telemetry"] == S.T_REAL and facts["request_id"] == S.REQUEST_HEX


# (b) the other proof refusals are unchanged (T below M - I with one open request).
def test_the_budget_rule_is_independent_of_the_open_request_rule():
    facts, why = S.proof(two_open_window(earlier_terminal=True, T=60000))
    assert facts is None and "not proven spent" in why
