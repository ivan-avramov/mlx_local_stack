"""S30 / C397 — the server's record (spec 'The server's record'): the REAL worker-log window of the failed item, read with the
baseline's own parsers. Class (b) preserves an invariant: the facts the promotion proof reads are in the lines the fork writes
today, and the parameterised windows the chain tests use are valid input for the baseline parsers (a variant that the real parser
rejects would prove nothing about the chain)."""
from __future__ import annotations

import re

import pytest

from bench import p426_reconcile as pr
from bench.tests.s30c_frozen import support as S

QUEUED = re.compile(r"Generation queued: request=(?P<id>[0-9a-f]+) prompt_tokens=\d+ max_tokens=(?P<m>\d+)")


def real_window():
    return (S.FIX / "worker_log_window.log").read_bytes()


# (b) the request id in `Generation queued` is the hex of the decimal `uid` the telemetry lines carry, and M is the QUEUED value.
def test_the_queued_hex_id_correlates_with_the_telemetry_decimal_uid_in_the_real_window():
    text = real_window().decode()
    queued = QUEUED.findall(text)
    assert len(queued) == 1
    request, budget = queued[0]
    tele = pr.parse_telemetry(real_window())
    assert tele and {t.uid for t in tele} == {int(request, 16)} == {S.REQUEST_UID}
    assert int(budget) == S.M_REAL
    assert tele[-1].tokens == S.T_REAL and S.T_REAL >= S.M_REAL - S.I_REAL


# (b) exactly one `Request failed` line, with the registered error text and in_flight 0; the baseline parser reads it.
def test_the_real_window_has_the_one_failure_line_the_proof_reads():
    lines = pr.parse_log(real_window())
    failed = [ln for ln in lines if ln.kind == "failed"]
    assert len(failed) == 1
    assert failed[0].fields["error"] == "Generation ended with an incomplete tool call."
    assert failed[0].fields["in_flight"] == "0"
    assert [ln.kind for ln in lines].count("started") == 1 and [ln.kind for ln in lines].count("completed") == 1


# (b) the telemetry cadence of the real stream is the fork default (I = 500).
def test_the_real_telemetry_interval_is_the_fork_default():
    assert pr.TELEMETRY_INTERVAL_TOKENS == S.I_REAL
    tele = pr.parse_telemetry(real_window())
    steps = {b.tokens - a.tokens for a, b in zip(tele, tele[1:])}
    assert S.I_REAL in steps


# (b) every variant the chain tests feed is something the baseline parsers accept (so a discard is the proof's decision, never
# a parse error).
@pytest.mark.parametrize("kw", [
    dict(), dict(T=101899), dict(T=101900), dict(T=50000), dict(failed=False), dict(correlated=False), dict(open_requests=2),
    dict(repeat_failure=2), dict(M=2000, T=1500), dict(M=102400, T=102000, I=100),
])
def test_the_window_variants_are_valid_input_for_the_baseline_parsers(kw):
    data = S.build_window(**kw)
    pr.parse_log(data)
    uid = S.REQUEST_UID if kw.get("correlated", True) else S.REQUEST_UID + 4096
    tele = [t for t in pr.parse_telemetry(data) if t.uid == uid]
    assert tele[-1].tokens == kw.get("T", S.T_REAL)
    failed = [ln for ln in pr.parse_log(data) if ln.kind == "failed"]
    assert len(failed) == (0 if kw.get("failed") is False else kw.get("repeat_failure", 1))
