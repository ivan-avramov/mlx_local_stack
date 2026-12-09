"""Scope 6: the NEW-only capacity run, and `freeze-capacity`.

`freeze-capacity` writes `capacity.json` (committed before the run): a warm-up, two distinct code prompts from the corpus commit sized
with V's tokenizer + chat template to ~255 000 input tokens each (recorded per prompt), turn-2 bodies = history + a fixed assistant
echo + a short user turn. The run (a fresh lean router at MLX_VLM_CACHE_SESSION_MAX=2): warm-up; A turn 1; B turn 1; a 10 s idle; A
turn 2; B turn 2. Checks: each turn 1's served `prompt_tokens` within 2 % of the frozen count; each turn 2's `cached_tokens` >= 99 % of
its own turn 1's prompt (both sessions survived the other's admission); one worker PID throughout; no shrink line. Recorded:
`timings.peak_memory` after the warm-up and after each request in GB as served; the reported number is the maximum, labelled "process
high-water incl. model load". Any failed check / OOM / lost session / missing telemetry: the attempt is `inconclusive` with its
reason, never a number (and the identity verdict is untouched).

The fake tokenizer is `faketok` (1 token per 4 characters of the rendered template), injected as `transformers` in the child.
Classes: [freeze] [run] [boundary] [inconclusive].
"""
import json
import math

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import faketok
from bench.tests.s35_shrink_off import support as S

PEAKS = [41.0, 90.5, 97.25, 97.25, 97.25]      # a process high-water mark never falls (S35-P3); the falling series is its own case below
FALLING = [41.0, 90.5, 97.25, 96.0, 95.5]
LABEL = A.CAP_LABEL


def _frozen(capacity_frozen):
    r, path, toklog = capacity_frozen
    assert r.rc == 0 and path.exists(), f"freeze-capacity failed (rc {r.rc}):\n{r.out[-1500:]}"
    return path, toklog


@pytest.fixture
def cap(make_tree, make_world, work, capacity_frozen):
    """The capacity run on a fresh NEW fake box: cap.go(**world attrs) -> (result, record or None, world)."""
    tree = make_tree()

    class Cap:
        pass

    c = Cap()
    c.path, c.out, c.sleep_log = None, None, work / "sleep.log"
    n = [0]

    def go(capacity_file=None, **attrs):
        c.path = path = capacity_file or _frozen(capacity_frozen)[0]      # fails the test (not the fixture) when freeze-capacity did not work
        n[0] += 1
        c.out = work / f"capacity-record-{n[0]}.json"
        w = make_world(tree, "new", **attrs)
        w.set_phase("max2")
        r = A.cli(A.capacity_args(w, path, c.out), w, sleep_log=c.sleep_log, timeout=1800)
        rec = A.load(c.out) if c.out.exists() else None
        return r, rec, w
    c.go = go
    return c


# ------------------------------------------------------------------------------------------------------- freeze-capacity
def test_freeze_writes_the_capacity_file(capacity_frozen):
    """[freeze] `freeze-capacity --out <file>` exits 0 and writes valid JSON."""
    path, _ = _frozen(capacity_frozen)
    json.loads(path.read_text())


def test_freeze_never_overwrites_a_frozen_file(capacity_frozen, big_corpus):
    """[freeze] like S34's freeze: an existing capacity.json is refused (rc 2), unchanged."""
    path, _ = _frozen(capacity_frozen)
    before = path.read_bytes()
    root, sha = big_corpus
    r = A.cli(A.freeze_capacity_args(path, root, sha), timeout=600)
    assert r.rc == 2 and path.read_bytes() == before, r.out[-800:]


def test_freeze_refuses_an_unknown_corpus_commit(tmp_path, big_corpus):
    """[freeze] a corpus commit that does not exist: rc 2, nothing written."""
    root, sha = big_corpus
    out = tmp_path / "c.json"
    r = A.cli(A.freeze_capacity_args(out, root, sha, requests=A.requests_with_absent_commit(root, sha)), timeout=600)
    assert r.rc == 2 and not out.exists(), r.out[-800:]
    assert "unrecognized" not in r.out.lower() and ("commit" in r.out.lower() or "corpus" in r.out.lower()), \
        "refused for a reason other than the absent corpus commit:\n" + r.out[-800:]


def test_freeze_sizes_with_vs_pinned_tokenizer(capacity_frozen):
    """[freeze] the tokenizer is loaded by V's own name (registry hf_path): the tokenizer log names it."""
    _, toklog = _frozen(capacity_frozen)
    assert toklog.exists(), "the tokenizer was never loaded (counts must come from V's tokenizer + chat template)"
    names = [json.loads(x)["name"] for x in toklog.read_text().splitlines()]
    assert any(A.MODEL in n for n in names), f"V's tokenizer not requested: {names}"


def test_freeze_two_distinct_corpus_prompts_sized_to_about_255k_tokens(capacity_frozen, big_corpus, cap):
    """[freeze] [run] the bodies the run sends: two distinct code prompts taken from the corpus commit, each ~255 000 tokens (in
    [250 000, 259 000]: under the 262 144 cap with room for max_tokens and the continuation); the frozen counts are recorded."""
    r, rec, w = cap.go()
    assert r.rc == 0, r.out[-1500:]
    assert len(w.posts) == 5
    a1, b1 = w.posts[1]["body"], w.posts[2]["body"]
    for b in (a1, b1):
        n = faketok.tokens_of(b)
        assert 250_000 <= n <= 259_000, n
    ta, tb = S.user_text_of(a1), S.user_text_of(b1)
    assert ta != tb, "the two sessions carry the same prompt"
    from bench import s34_carry_over as M
    root, sha = big_corpus
    corpus, _ = M.corpus_text(root, sha)
    for t in (ta, tb):
        for frac in (0.25, 0.5, 0.75):
            i = int(len(t) * frac)
            assert t[i:i + 200] in corpus, "a prompt window is not from the corpus commit"
    frozen = A.load(cap.path)
    for b in (a1, b1):
        n = faketok.tokens_of(b)
        assert any(0.99 * n <= v <= 1.01 * n for v in A.numbers_in(frozen)), f"no recorded count near {n} in capacity.json"


# ------------------------------------------------------------------------------------------------------- the run
def test_run_sequence_sessions_and_turn_2_shape(cap):
    """[run] warm-up, A t1, B t1, A t2, B t2 on two distinct sessions (the warm-up on neither); each turn 2 = its turn 1's messages
    + one assistant echo + one short user turn, the echo the same for both; routed at MLX_VLM_CACHE_SESSION_MAX=2."""
    r, rec, w = cap.go()
    assert r.rc == 0, r.out[-1500:]
    assert len(w.posts) == 5
    warm, a1, b1, a2, b2 = w.posts
    sid = lambda p: p["headers"]["x-session-id"]
    assert sid(a1) != sid(b1) and sid(a2) == sid(a1) and sid(b2) == sid(b1) and sid(warm) not in (sid(a1), sid(b1))
    for t1, t2 in ((a1, a2), (b1, b2)):
        m1, m2 = t1["body"]["messages"], t2["body"]["messages"]
        assert m2[:len(m1)] == m1, "turn 2 is not turn 1's history"
        assert [m["role"] for m in m2[len(m1):]] == ["assistant", "user"]
        assert len(S.user_text_of({"messages": m2[len(m1):]})) < 2000, "the added user turn is not short"
    assert a2["body"]["messages"][-2] == b2["body"]["messages"][-2], "the assistant echo is not fixed"
    assert rec is not None and not A.is_inconclusive(rec)


def test_run_idles_ten_seconds_between_the_first_turns_and_the_second(cap):
    """[run] a 10 s idle after B turn 1 and before A turn 2 (the child's sleeps are logged and capped)."""
    r, rec, w = cap.go()
    assert r.rc == 0, r.out[-1500:]
    sleeps = [json.loads(x) for x in cap.sleep_log.read_text().splitlines()] if cap.sleep_log.exists() else []
    gaps = [s for s in sleeps if s["s"] >= 10 and w.posts[2]["t"] <= s["t"] <= w.posts[3]["t"]]
    assert gaps, f"no >= 10 s idle between post 3 and post 4: {sleeps}"


def test_run_records_the_baseline_every_peak_and_reports_the_maximum_with_its_label(cap):
    """[run] `timings.peak_memory` after the warm-up and after each request, in GB as served; reported = the maximum, labelled."""
    r, rec, w = cap.go(peak_fn=S.peaks_sequence(PEAKS))
    assert r.rc == 0, r.out[-1500:]
    for v in PEAKS:
        assert A.has_number(rec, v), f"peak {v} (as served) is not recorded"
    assert A.reported_high_water(rec) == 97.25, f"reported {A.reported_high_water(rec)}"
    assert LABEL in " ".join(A.strings_in(rec)).lower() or LABEL in json.dumps(rec).lower()


@pytest.mark.parametrize("seq,top", [([41.0, 99.5, 99.5, 99.5, 99.5], 99.5), ([60.0, 60.0, 60.0, 60.0, 60.0], 60.0),
                                     ([41.0, 70.0, 80.0, 90.0, 100.0], 100.0)])
def test_run_reports_the_maximum_wherever_it_occurs(cap, seq, top):
    """[run] the maximum of the series (first request, flat, last)."""
    r, rec, w = cap.go(peak_fn=S.peaks_sequence(seq))
    assert r.rc == 0, r.out[-1500:]
    assert A.reported_high_water(rec) == top


def test_run_records_one_worker_pid_and_no_shrink_line(cap):
    """[run] the healthy run's record is a pass with no shrink line in its worker log."""
    r, rec, w = cap.go()
    assert r.rc == 0 and S.lines_in(w) == 0
    assert not A.is_inconclusive(rec)


# ------------------------------------------------------------------------------------------------------- boundaries
@pytest.mark.parametrize("which", ["A", "B"])
@pytest.mark.parametrize("scale,ok", [(0.981, True), (1.019, True), (0.979, False), (1.021, False), (0.7059, False)],
                         ids=["-1.9pct", "+1.9pct", "-2.1pct", "+2.1pct", "180000-of-255000"])
def test_boundary_served_prompt_tokens_within_two_percent_of_the_frozen_count(cap, which, scale, ok):
    """[boundary] served turn-1 `prompt_tokens` within 2 % of the frozen count (no truncation): +-1.9 % passes, +-2.1 % is inconclusive,
    and the spec's own 180 000 against 255 000."""
    r, rec, w = cap.go(cap_scale={(which, 1): scale})
    assert (r.rc == 0) == ok, f"rc {r.rc}\n{r.out[-1200:]}"
    assert A.is_inconclusive(rec) != ok


@pytest.mark.parametrize("which", ["A", "B"])
def test_boundary_turn_2_cached_exactly_99_percent_passes_one_token_less_does_not(cap, which):
    """[boundary] `cached_tokens` >= 99 % of that session's turn-1 prompt."""
    r, rec, w = cap.go(cap_cached={which: lambda p: -(-99 * p // 100)})
    assert r.rc == 0, r.out[-1200:]
    r2, rec2, w2 = cap.go(cap_cached={which: lambda p: -(-99 * p // 100) - 1})
    assert r2.rc != 0 and A.is_inconclusive(rec2), r2.out[-1200:]


# ------------------------------------------------------------------------------------------------------- inconclusive
def _lose(name):
    return dict(cap_lose={name})


FAILURES = [
    ("session A lost", _lose("A")),
    ("session B lost", _lose("B")),
    ("worker pid changes after B turn 1", dict(reload_after={3})),
    ("OOM (HTTP 500) on A turn 1", dict(http_error_at=2)),
    ("OOM (HTTP 500) on B turn 2", dict(http_error_at=5)),
    ("connection dropped on A turn 2", dict(drop_at=4)),
    ("telemetry missing after the warm-up (baseline)", dict(peak_fn=lambda i: S.MISSING if i == 1 else 40.0 + i)),
    ("telemetry missing after one request", dict(peak_fn=lambda i: S.MISSING if i == 3 else 40.0 + i)),
    ("telemetry not a number", dict(peak_fn=lambda i: "n/a" if i == 4 else 40.0 + i)),
    ("telemetry null", dict(peak_fn=lambda i: None if i == 2 else 40.0 + i)),
    ("a shrink line on a capacity request", dict(force_shrink_at={3})),
    # review round 1 (Sol P7): the metric is monotone for one process, so a falling series is a telemetry anomaly, never a pass
    ("peak_memory falls within one worker pid (Sol P7)", dict(peak_fn=S.peaks_sequence(FALLING))),
]


@pytest.mark.parametrize("name,attrs", FAILURES, ids=[f[0] for f in FAILURES])
def test_inconclusive_any_failed_check_records_inconclusive_with_a_reason_and_no_number(cap, name, attrs):
    """[inconclusive] spec scope 6 + Interfaces: the attempt is recorded `inconclusive` with its reason, nonzero exit, never a
    number; the record says the identity verdict stands."""
    r, rec, w = cap.go(**attrs)
    assert r.rc != 0, f"rc 0 although {name}\n{r.out[-1200:]}"
    assert rec is not None, f"no record written\n{r.out[-1200:]}"
    assert A.is_inconclusive(rec), f"not recorded as inconclusive: {json.dumps(rec)[:600]}"
    assert A.reason_of(rec).strip(), "no reason recorded"
    assert A.reported_high_water(rec) is None and not A.high_water_keys_with_numbers(rec), "a high-water number on a failed attempt"
    assert any("identity" in s.lower() for s in A.strings_in(rec)), "the record does not say the identity verdict stands"


def test_inconclusive_when_the_router_is_not_at_session_max_2(cap):
    """[inconclusive] the capacity router is fresh at MLX_VLM_CACHE_SESSION_MAX=2: another value refuses before any request."""
    r, rec, w = cap.go(router_session_max="1")
    assert r.rc != 0 and w.posts == [], r.out[-1000:]


# ------------------------------------------------------------------------------------------------------- review round 1
# Each fails on candidate 1 (see the docstrings); none changes an assertion above.
_FROZEN_AT: dict = {}


@pytest.fixture
def frozen_at(tmp_path_factory, big_corpus):
    """frozen_at(target) -> a committed-style capacity.json frozen at that per-prompt token target (harness-only; cached)."""
    def go(target):
        if target not in _FROZEN_AT:
            d = tmp_path_factory.mktemp(f"capfrozen{target}")
            root, sha = big_corpus
            out = d / "capacity.json"
            _FROZEN_AT[target] = (A.cli(A.freeze_capacity_at_args(out, root, sha, target), tok_log=d / "tok.log", timeout=1800), out)
        r, out = _FROZEN_AT[target]
        assert r.rc == 0 and out.exists(), f"the harness could not freeze a {target}-token workload (rc {r.rc}):\n{r.out[-1200:]}"
        return out
    return go


@pytest.mark.parametrize("target", [10_000, 240_000, 257_000], ids=["10k", "240k-below", "257k-above"])
def test_review_sol_p3_a_capacity_file_off_the_registered_size_is_refused_before_any_request(cap, frozen_at, target):
    """Sol P3. A committed capacity.json whose turn-1 counts are not in [250 000, 255 000] (frozen at 10 000, 240 000 and 257 000
    tokens): the run refuses / is inconclusive before sending anything. (Candidate 1 compares served counts with the artifact's
    OWN counts, so the small or oversize workload runs and reports a 'capacity' number: rc 0.)"""
    r, rec, w = cap.go(capacity_file=frozen_at(target))
    assert r.rc != 0, f"the {target}-token workload was accepted as the near-capacity run\n{r.out[-800:]}"
    assert w.posts == [], f"{len(w.posts)} request(s) were sent before the workload was refused"
    assert rec is None or (A.is_inconclusive(rec) and A.reported_high_water(rec) is None)


P4 = [("warm-up answered HTTP 500 (model-load OOM)", dict(http_error_at=1)),
      ("response body cut after the warm-up (IncompleteRead)", dict(truncate_at={2}))]


@pytest.mark.parametrize("name,attrs", P4, ids=[p[0] for p in P4])
def test_review_sol_p4_an_interrupted_capacity_attempt_is_an_inconclusive_record_never_a_number(cap, name, attrs):
    """Sol P4. Once the attempt has started, a warm-up HTTP 500 or a body that ends before its Content-Length is recorded as
    `inconclusive` (reason, no number) in the capacity record and exits with the inconclusive code (4), which the runner maps to 18
    and still runs the smoke. (Candidate 1: the 500 writes `.failed.json` and exits 1 (the runner then dies 13 without the smoke);
    the cut body escapes as an uncaught `http.client.IncompleteRead` traceback.)"""
    r, rec, w = cap.go(**attrs)
    assert r.rc == A.CAPACITY_FAIL_INSTRUMENT_RC, f"rc {r.rc} (the inconclusive code is {A.CAPACITY_FAIL_INSTRUMENT_RC})\n{r.out[-1200:]}"
    assert rec is not None and A.is_inconclusive(rec), f"no inconclusive record: {rec!r}"[:600]
    assert A.reason_of(rec).strip(), "no reason recorded"
    assert A.reported_high_water(rec) is None and not A.high_water_keys_with_numbers(rec), "a number on a failed attempt"
    assert any("identity" in s.lower() for s in A.strings_in(rec)), "the record does not say the identity verdict stands"


@pytest.mark.parametrize("fault", ["delete", "truncate"])
def test_review_sol_p5_a_worker_log_lost_during_capacity_is_never_a_pass(cap, fault):
    """Sol P5. The capacity worker log is deleted / emptied after post 3: the shrink scan has nothing to read, which must not mean
    'no shrink lines': rc != 0 and the record (if any) is inconclusive, never a number. (Candidate 1: a pass.)"""
    r, rec, w = cap.go(log_fault={3: fault})
    assert r.rc != 0, f"a pass although the worker log was lost\n{r.out[-800:]}"
    assert rec is None or (A.is_inconclusive(rec) and A.reported_high_water(rec) is None), json.dumps(rec)[:500]


def test_review_sol_p7_a_start_line_alone_is_not_the_capacity_warm_up_witness(cap):
    """Sol P7. As for a phase: a worker log with the warm-up's `session=` start line but no `Request completed` line for it does not
    witness the warm-up: rc != 0, no pass. (Candidate 1 accepts any line carrying `session=`.)"""
    r, rec, w = cap.go(start_line35=True, no_completion_at={1})
    assert r.rc != 0, f"accepted on a start line alone\n{r.out[-800:]}"
    assert rec is None or (A.is_inconclusive(rec) and A.reported_high_water(rec) is None)


def test_review_glm_f1_a_worker_pid_change_after_the_last_request_is_inconclusive(cap):
    """GLM F1 (as worded: a pid change between the capacity entry and its exit). The worker is replaced after the last request;
    whichever of the per-row probe or the exit check sees it first, the attempt is inconclusive with no number. NOTE: this passes on
    candidate 1 (the exit `check_arm` is given `worker_entry`, `_check_arm` refuses a changed pid; the F1 premise 'exit check
    without worker_entry' does not hold for the applied code). The warm-up-to-entry window F1 is really about cannot be driven
    deterministically through the seams (the reload would race the client's entry check), so no test is written for it."""
    r, rec, w = cap.go(reload_after={5})
    assert r.rc != 0 and rec is not None and A.is_inconclusive(rec), r.out[-800:]
    assert A.reported_high_water(rec) is None and A.reason_of(rec).strip()
