"""run: one arm against one router (spec §Mechanics, §Measurements). Fake router + worker from `support.FakeStack`.

Classes in brackets: [fix] failure the spec fixes, [inv] invariant, [new] new behaviour.
"""
import json
from collections import Counter

import pytest

from . import support as S

OK_ENV = {S.SKIP_OWNERSHIP_ENV: "1"}


def guess_run_argv(arm, stack, frozen, out, sha=None):
    """GUESS: `run --arm X|V|VT --fixtures F --fixtures-sha256 H --router-url U --worker-url U --out FILE`. The run preloads
    (POST /v1/models/load), drives every fixture, unloads / reloads (a second worker process) and repeats every fixture; it
    writes FILE with a top-level `"complete": true` only after all of that. The M50 ownership check is skipped only when
    `S.SKIP_OWNERSHIP_ENV` is set (the one seam the tests need; a real run never sets it)."""
    fx, h = frozen
    return ["run", "--arm", arm, "--fixtures", fx, "--fixtures-sha256", sha or h, "--router-url", stack.router_url,
            "--worker-url", stack.worker_url, "--out", out]


def go(arm, stack, frozen, tmp_path, env=OK_ENV, sha=None, name="receipt.json"):
    out = tmp_path / name
    r = S.run_module(guess_run_argv(arm, stack, frozen, out, sha), env_extra=env)
    return r, out


def complete(out):
    return out.exists() and json.loads(out.read_text()).get("complete") is True


@pytest.mark.parametrize("arm", ["X", "V", "VT"])
@pytest.mark.skip(reason="RETIRED (delivery 3): real router launch, not an HTTP fake; replaced by d3 test_clean_run_shape_sessions_pids_and_budget")
def test_clean_run_shape(arm, frozen, stacks, tmp_path):  # [new]
    st = stacks(arm)
    r, out = go(arm, st, frozen, tmp_path)
    assert r.returncode == 0, r.stderr
    assert complete(out)
    log = st.chat_log
    assert len(log) == 16, "6 cold fixtures + the 2-request A4 session, each run in two worker processes"
    assert st.loads == 2, "preload, then exactly one second worker process"
    gens = Counter(e["generation"] for e in log)
    assert gens == {1: 8, 2: 8}
    seeds = {g: sorted(e["seed"] for e in log if e["generation"] == g) for g in (1, 2)}
    assert seeds[1] == seeds[2] and all(isinstance(s, int) for s in seeds[1]), "explicit seeds, same in the repeat"
    assert {e["max_tokens"] for e in log} == {512}
    for g in (1, 2):
        sids = Counter(e["sid"] for e in log if e["generation"] == g)
        assert None not in sids, "every request carries a session id"
        assert sorted(sids.values()) == [1] * 6 + [2], "fresh session id per request; only the A4 pair shares one"


@pytest.mark.skip(reason="RETIRED (delivery 3): env-var seam withdrawn (clarification 1); replaced by d2 test_ownership_fault_sends_no_request / test_no_production_ownership_bypass")
def test_unmocked_router_is_refused_by_ownership(frozen, stacks, tmp_path):  # [inv] M50: no bypass; nothing is sent
    st = stacks("VT")
    r, out = go("VT", st, frozen, tmp_path, env={})
    assert r.returncode != 0 and not complete(out)
    assert st.http_hits == 0, "ownership is verified before any request"


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; replaced by d3 test_tampered_fixtures_file_is_refused_before_any_launch")
def test_tampered_fixtures_are_refused(frozen, stacks, tmp_path):  # [inv] frozen means hashed
    st = stacks("VT")
    r, out = go("VT", st, frozen, tmp_path, sha="0" * 64)
    assert r.returncode != 0 and not complete(out) and st.http_hits == 0


# --- §Mechanics aborts: nonzero exit, no complete receipt, nothing retried, the run stops at the failing request
ABORTS = [
    ("pid_change_on", 2), ("pid_change_on", 11),
    ("regress_on", 2), ("regress_on", 11),
    ("malformed_on", 3), ("malformed_on", 12),
    ("no_choices_on", 3),
    ("drop_on", 3), ("drop_on", 12),
    ("http500_on", 4),
    ("cached_on_cold", 2),
    ("mtp_zero", True),
    ("no_short_route", True),
]


@pytest.mark.parametrize("knob,val", ABORTS, ids=[f"{k}={v}" for k, v in ABORTS])
@pytest.mark.skip(reason="RETIRED (delivery 3): precondition cases are INCONCLUSIVE now (clarification 2); aborts replaced by d2 test_abort_is_nonzero_records_aborted_and_stops_router")
def test_abort_without_verdict(knob, val, frozen, stacks, tmp_path):  # [fix] aborts instead of grading a faulty attempt
    st = stacks("VT", **{knob: val})
    r, out = go("VT", st, frozen, tmp_path)
    assert r.returncode != 0, r.stdout[-400:]
    assert not complete(out)
    if isinstance(val, int) and not isinstance(val, bool):
        assert len(st.chat_log) <= val,"no further request after the faulty one, and no retry of it"


@pytest.mark.skip(reason="RETIRED (delivery 3): replaced by d2 test_missing_health_baseline_aborts_before_any_generation")
def test_missing_health_baseline_aborts_before_any_generation(frozen, stacks, tmp_path):  # [fix] never a zero baseline
    st = stacks("VT", health_503=True)
    r, out = go("VT", st, frozen, tmp_path)
    assert r.returncode != 0 and not complete(out)
    assert st.chat_log == []


@pytest.mark.skip(reason="RETIRED (delivery 3): real-router seam; pid bracketing is covered by d2 pid-change abort, no exact twin")
def test_router_status_pid_disagreeing_with_worker_health_aborts(frozen, stacks, tmp_path):  # [fix] bracketed identity
    st = stacks("VT")
    orig = st._get

    def lying(h):
        if h.server is st.router:
            return h._send(200, {"data": [{"id": S.MODEL, "status": "ready", "pid": st.pid + 777}]})
        return orig(h)
    st._get = lying
    r, out = go("VT", st, frozen, tmp_path)
    assert r.returncode != 0 and not complete(out)


@pytest.mark.skip(reason="RETIRED (delivery 3): replaced by d2 abort case same-worker-pid-on-reload")
def test_second_process_repeat_requires_a_new_pid(frozen, stacks, tmp_path):  # [fix] a repeat in the SAME process is no control
    st = stacks("VT")
    orig = st._post

    def sticky(h, body):
        if h.path == "/v1/models/load" and st.loaded is False and st.loads:
            st.loaded = True                                       # "reload" that keeps the old process (same pid)
            return h._send(200, {"status": "ready", "pid": st.pid})
        return orig(h, body)
    st._post = sticky
    r, out = go("VT", st, frozen, tmp_path)
    assert r.returncode != 0 and not complete(out)


@pytest.mark.skip(reason="RETIRED (delivery 3): guessed an abort; clarification 2 makes it INCONCLUSIVE, replaced by d2 test_precondition_failure_is_inconclusive_not_an_abort[a4-turn2-not-cached]")
def test_a4_second_turn_must_report_a_cached_prefix_longer_than_T(frozen, stacks, tmp_path):  # [fix] the precondition of A4
    st = stacks("VT", a4_cached=1000)
    r, out = go("VT", st, frozen, tmp_path)
    # GUESS: a failed precondition is an abort (like `cached_tokens == 0` on cold fixtures), not an A4 FAIL
    assert r.returncode != 0 and not complete(out)
