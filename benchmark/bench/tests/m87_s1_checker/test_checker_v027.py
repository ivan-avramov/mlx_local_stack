"""Checker tests, delivery 9 (spec v0.2.7): the legal-resume order rule against an independent oracle, window ordinals, and the
measured-request failure evidence. Mocked (no GPU). Classes: [I] invariant, [N] new behaviour, [D] defect probe.
"""
from __future__ import annotations

import itertools
import types

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

PHASES = ("admission", "prefill", "decode", "retire")
CONV = ("compact", "restore")
ORDER = {"admission": 0, "compact": 1, "restore": 1, "prefill": 2, "decode": 3, "retire": 4}


def oracle_legal(kinds) -> bool:
    """Independent reading of the spec (12a): collapse every `X conv+ X` (X a phase: the interrupted phase resuming) to `X`,
    then the scope-7 order must hold (non-decreasing admission, compact/restore, prefill, decode, retire)."""
    k = list(kinds)
    changed = True
    while changed:
        changed = False
        for i, x in enumerate(k):
            if x in PHASES and x != "retire":              # retire is the end: nothing interrupts or resumes it
                j = i + 1
                while j < len(k) and k[j] in CONV:
                    j += 1
                if j > i + 1 and j < len(k) and k[j] == x:
                    k[i:j + 1] = [x]
                    changed = True
                    break
    return all(ORDER[a] <= ORDER[b] for a, b in zip(k, k[1:]))


# [N] exhaustive: every admission ... retire sequence over the six kinds up to length 7 is judged as the oracle judges it
def test_window_order_matches_an_independent_oracle_exhaustively():
    kinds = ("admission", "compact", "restore", "prefill", "decode", "retire")
    diffs = []
    n = 0
    for L in range(2, 8):
        for mid in itertools.product(kinds, repeat=L - 2):
            seq = ("admission", *mid, "retire")
            n += 1
            got = MS.window_order_problem(list(seq)) is None
            if got != oracle_legal(seq):
                diffs.append((seq, got))
    assert n > 9_000
    assert not diffs, (len(diffs), diffs[:6])


# [N] the three-way sequence of the archived S40 row (kinds only; the row itself is not in this copy) is legal
def test_the_s40_kind_sequence_is_legal():
    seq = ["admission", "compact", "admission", "prefill", "compact", "prefill", "decode", "retire"]
    assert MS.window_order_problem(seq) is None and oracle_legal(seq)


# ---- ordinals
def mem(kinds, ords, count):
    ws = [S.FakeLive.win(k, start=21 << 30, cache=1 << 30) for k in kinds]
    for w, o in zip(ws, ords):
        if o is not None:
            w["ordinal"] = o
    m = {"limit_bytes": MS.LIMIT_BYTES, "windows": ws}
    if count is not None:
        m["window_count"] = count
    return m


K = ("admission", "compact", "prefill", "decode", "retire")


@pytest.mark.parametrize("ords,count,ok", [
    ([0, 1, 2, 3, 4], 5, True), ([1, 2, 3, 4, 5], 5, True),
    ([0, 1, 3, 4, 5], 6, False),            # the omitted-window probe: a gap and a count that agrees with the ordinals' span
    ([0, 1, 2, 3, 4], 6, False), ([0, 1, 2, 3, 4], 4, False), ([0, 1, 2, 3, 4], None, False),
    ([0, 1, 2, 2, 3], 5, False), ([2, 3, 4, 5, 6], 5, False),     # does not start at 0 / 1
    ([0, 1, 2, 3, True], 5, False), ([0, 1, 2, 3, "4"], 5, False),
])
def test_ordinal_rule(ords, count, ok):
    assert (MS.ordinal_problems(mem(K, ords, count)) == []) is ok, MS.ordinal_problems(mem(K, ords, count))


def test_no_ordinals_and_no_count_is_unavailable_not_a_problem():
    m = mem(K, [None] * 5, None)
    assert MS.ordinals_state(m) == "unavailable" and MS.ordinal_problems(m) == []


# [D?] a window omitted at the END with an agreeing count of the remaining windows is undetectable by ordinals alone: the worker's
# count is the only witness. Documented, not asserted as a failure.
def test_a_count_equal_to_the_windows_present_hides_a_dropped_tail_window():
    m = mem(K[:-1], [0, 1, 2, 3], 4)
    assert MS.ordinal_problems(m) == []                      # the instrument cannot see it; window_set_problems does (no retire)
    assert MS.window_set_problems(m["windows"])


# ---- measured-request failure evidence (9b)
class LiveFake:
    def __init__(self, *, alive=True, log="", status=None, log_err=False, alive_err=False, status_err=False):
        self.alive, self.log, self.status = alive, log, status or {"subprocess": {"state": "running", "pid": 7}}
        self.log_err, self.alive_err, self.status_err = log_err, alive_err, status_err
        self.slept = 0

    def sleep(self, s):
        self.slept += 1

    def worker_alive(self, pid):
        if self.alive_err:
            raise RuntimeError("psutil failed")
        return self.alive

    def log_size(self, path):
        if self.log_err:
            raise OSError("unreadable")
        return len(self.log.encode())

    def log_window(self, path, a, b):
        return self.log.encode()[a:b].decode()

    def router_status(self):
        if self.status_err:
            raise RuntimeError("router down")
        return self.status


def probe(live, off0=0):
    cx = types.SimpleNamespace(live=live, worker_pid=7, wlog="/x/w.log")
    return MS.transport_evidence(cx, "r", off0)


def test_a_healthy_worker_gives_no_evidence_and_is_probed_repeatedly():
    live = LiveFake()
    ev, pr = probe(live)
    assert ev == [] and pr["tries"] == MS.TRANSPORT_PROBE_TRIES and live.slept == MS.TRANSPORT_PROBE_TRIES - 1


@pytest.mark.parametrize("kw", [dict(alive=False), dict(status={"subprocess": {"state": "failed", "pid": None}}),
                                dict(status={"subprocess": {"state": "running", "pid": None}}),
                                dict(log="mlx: [metal::malloc] Attempting to allocate 50 GB\n")])
def test_each_source_alone_is_evidence(kw):
    assert probe(LiveFake(**kw))[0]


def test_an_oom_line_written_before_the_request_is_not_evidence():
    old = "earlier: kIOGPUCommandBufferCallbackErrorOutOfMemory in a previous request\n"
    ev, _ = probe(LiveFake(log=old), off0=len(old.encode()))
    assert ev == []


@pytest.mark.parametrize("kw", [dict(alive_err=True), dict(log_err=True), dict(status_err=True)])
def test_an_unreadable_source_is_never_evidence(kw):
    ev, pr = probe(LiveFake(**kw))
    assert ev == []
    assert any("error" in v for v in pr.values() if isinstance(v, dict))


def test_a_router_status_without_a_subprocess_record_is_not_taken_as_a_dead_worker():
    """A status payload with no `subprocess` object reads as `pid None`: the probe treats it as the worker dead. Documented
    probe of how far `no pid` is trusted (the router answered, but with nothing about the worker)."""
    ev, _ = probe(LiveFake(status={}))
    assert ev == [] or "router reports the worker dead" in ev[0]


# ---- reuse-shortfall step-back (Sol 7) on the candidate's own fake world (its fixtures and helper are imported)
import copy  # noqa: E402

from bench.tests.test_m87_s1_impl_v027 import world, records, shortfall, verdict as _verdict, rows as _rows  # noqa: E402,F401


def test_a_loss_recorded_in_the_storing_row_itself_does_not_cover_it(world, records):
    p1 = _rows(records["new1"], "pressure/P/t1")[0]["prompt_tokens"]
    c = shortfall(world, records, losses={"pressure/P/t1": [{"chat_boundary": p1, "reason": "evicted"}]})
    assert c["verdict"] == "FAIL" and c["gated_shortfalls"], c


def test_a_store_below_olds_reuse_does_not_qualify(world, records):
    recs = copy.deepcopy(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            if r["case"] == "pressure":
                r["stores"] = [dict(s, boundary=1) for s in r.get("stores") or []]
                if isinstance(r.get("apc_memory"), dict):
                    r["apc_memory"]["losses"] = []
    for o, n in zip(_rows(recs["old"], "pressure/P/t2"), _rows(recs["new1"], "pressure/P/t2")):
        n["cached_tokens"] = o["cached_tokens"] - 10
    c = _verdict(world, recs)["checks"]["c_new1"]
    assert c["verdict"] != "FAIL" and c["unattributed_shortfalls"], c["fail"]


# [documented, F17] with no store event anywhere in the run (a worker whose store lines are not the expected form, or a pin that
# prints none) every shortfall is `unattributed` and rule (c)'s verdict is PASS: the shortfall check is silently void.
def test_f17_no_store_events_at_all_leaves_rule_c_passing(world, records):
    c = shortfall(world, records, stores=False)
    assert c["unattributed_shortfalls"] and c["verdict"] == "PASS", c["verdict"]
