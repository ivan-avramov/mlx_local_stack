"""Scope 4: `max2` (and the shrink-related facts of `max1`) read from the arm's own recorded facts.

Shrink ON (OLD): S34's checks, plus every retire group has the same number of per-layer lines as S34's record for V (16: identical
omissions on both groups would otherwise compare equal). Shrink OFF (NEW): NO `shrink-on-retire` line anywhere in the phase's
complete worker-log windows (warm-up, idle gap and fixtures alike), the restore floor recorded as an explicit not-applicable marker
(never a number). Both arms: the continuation's turn 2 reuses its session, `cached_tokens` >= 99 % of turn 1's `prompt_tokens`; the
two arms' `cached_tokens` equal per request.

Posts in a phase (1 = warm-up): max1 1..29; max2: 1 warm-up, 2 continuation t1, 3 tool t1, 4 continuation t2, 5 tool t2, 6..9 repeat.
Classes: [ON] [OFF] [reuse] [equal-cached].
"""
import json

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S


def _run(healthy, make_world, work, arm, phase, **attrs):
    w = make_world(healthy.tree, arm, **attrs)
    out = work / f"{arm}-{phase}.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, phase)
    return r, out, w


# ------------------------------------------------------------------------------------------------------- shrink ON (OLD)
def test_on_old_records_the_restore_floor_as_numbers_and_16_lines_per_group(healthy):
    """[ON] S34's shape on OLD: both retire groups carry V's 16 per-layer lines, floor 4924 MiB (15 x 260 + 1024), equal."""
    rf = A.restore_floor_of(healthy.record("old"))
    for role in ("first", "repeat"):
        assert rf[role]["lines"] == [A.V_SHRINK_LINES_PER_GROUP] * 2 and rf[role]["a1_mib"] == rf[role]["a2_mib"] == 4924.0, rf[role]


@pytest.mark.parametrize("lines", [15, 17, 4, 1])
def test_on_old_with_a_different_number_of_lines_per_group_than_s34_refuses(healthy, make_world, work, lines):
    """[ON] both groups omit (or add) the same layers: the floors are equal, so only the count against S34's record can see it."""
    a = ([260.0] * (lines - 1) + [1024.0]) if lines > 1 else [1024.0]
    r, out, _ = _run(healthy, make_world, work, "old", "max2", shrink_a=a)
    assert r.rc == 2 and not out.exists(), r.out[-1500:]
    assert "lines" in r.out.lower() or "layer" in r.out.lower() or "16" in r.out, r.out[-800:]


def test_on_old_with_no_shrink_lines_at_all_refuses(healthy, make_world, work):
    """[ON] a shrink-ON arm whose worker never logs a shrink (the premise of its restore floor is absent)."""
    r, out, _ = _run(healthy, make_world, work, "old", "max2", shrink_enabled=False)
    assert r.rc == 2 and not out.exists(), r.out[-1500:]


# ------------------------------------------------------------------------------------------------------- shrink OFF (NEW)
def test_off_new_has_no_shrink_line_in_any_window_and_records_the_floor_as_not_applicable(healthy):
    """[OFF] NEW's record: no shrink event on any row, and `restore_floor_mib` holds an explicit marker and no number."""
    new = healthy.record("new")
    for ph in ("max1", "max2"):
        ev = [e for r in A.phase_of(new, ph)["rows"] for e in (r.get("log") or {}).get("events", []) if e["kind"] == "shrink"]
        assert ev == [], (ph, ev[:2])
    rf = A.restore_floor_of(new)
    assert rf is not None, "no restore-floor entry: the not-applicable marker must be recorded explicitly"
    assert A.numbers_in(rf) == [], f"a number in the NEW restore floor: {rf}"
    assert any(A.NA_RE.search(s) for s in A.strings_in(rf)), f"no explicit not-applicable marker in {rf}"


def test_off_the_restore_floor_is_never_compared_across_arms(healthy):
    """[OFF] OLD has numbers, NEW the marker; compare still carries (a cross-arm floor comparison would never be equal)."""
    assert A.numbers_in(A.restore_floor_of(healthy.record("old"))) != []
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert r.rc == 0, r.out[-1500:]
    dec, rec, i = json.JSONDecoder(), None, r.out.find("{")
    while i != -1 and rec is None:
        try:
            cand, _ = dec.raw_decode(r.out[i:])
            rec = cand if isinstance(cand, dict) and "restore_floor_equal" in cand else None
        except ValueError:
            pass
        i = r.out.find("{", i + 1)
    assert rec is not None, "the compare record has no restore_floor_equal field\n" + r.out[-1500:]
    assert str(rec["restore_floor_equal"]).lower().startswith("not compared"), rec["restore_floor_equal"]
    assert str(rec.get("verdict", "")).lower().startswith("carries"), rec.get("verdict")


MAX1_POSTS, MAX2_POSTS = [1, 2, 15, 29], [1, 2, 3, 4, 5, 9]


@pytest.mark.parametrize("phase,idx", [("max1", i) for i in MAX1_POSTS] + [("max2", i) for i in MAX2_POSTS])
def test_off_a_shrink_line_anywhere_in_the_phase_refuses(healthy, make_world, work, phase, idx):
    """[OFF] spec scope 4 + Interfaces ('NEW's worker logs a shrink line -> run rc 2'): the line sits in the warm-up window (1), a
    fixture window, a turn-2 window (4) or the last one; nothing is recorded as passed."""
    r, out, w = _run(healthy, make_world, work, "new", phase, force_shrink_at={idx})
    assert r.rc == 2, f"post {idx} of {phase}: rc {r.rc}\n{r.out[-1500:]}"
    assert not out.exists(), "a phase with a shrink line on a shrink-OFF arm was recorded as passed"
    assert "shrink" in r.out.lower()
    assert S.lines_in(w) > 0, "the fake did not log the line (test harness)"


def test_off_an_unparsable_shrink_line_still_refuses(healthy, make_world, work):
    """[OFF] 'no `shrink-on-retire` line anywhere': a malformed one (not the fork's format) counts too."""
    w = make_world(healthy.tree, "new")
    w.on_post = lambda idx: w.log("WARNING mlx_vlm - shrink-on-retire: something odd") if idx == 3 else None
    out = work / "o.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max2")
    assert r.rc == 2 and not out.exists(), r.out[-1500:]


def test_off_the_expectation_is_the_arms_own_registry_value(healthy, make_world, work):
    """[OFF] the same worker behaviour (no shrink lines) is a PASS on NEW and a refusal on OLD: the expectation is the arm's own."""
    r_new, out_new, _ = _run(healthy, make_world, work, "new", "max2")
    r_old, out_old, _ = _run(healthy, make_world, work, "old", "max2", shrink_enabled=False)
    assert r_new.rc == 0 and out_new.exists(), r_new.out[-1200:]
    assert r_old.rc == 2 and not out_old.exists(), r_old.out[-1200:]


# ------------------------------------------------------------------------------------------------------- reuse >= 99 %
REUSE = [
    ("old", "first", 9900, 0), ("new", "first", 9900, 0), ("new", "repeat", 9900, 0), ("old", "repeat", 9900, 0),
    ("old", "repeat", 9899, 2), ("new", "first", 9899, 2), ("new", "repeat", 9899, 2), ("old", "first", 9899, 2),
    ("new", "first", 12, 2), ("new", "repeat", 12, 2), ("old", "first", 0, 2),
]


@pytest.mark.parametrize("arm,role,cached,rc", REUSE, ids=[f"{a}-{r}-{c}" for a, r, c, _ in REUSE])
def test_reuse_turn_2_cached_tokens_at_least_99_percent_of_turn_1_prompt(healthy, make_world, work, arm, role, cached, rc):
    """[reuse] turn 1's prompt is 10 000 tokens: 9 900 (exactly 99 %) passes, 9 899 refuses, as does 12 (the spec's own example) or 0."""
    w = make_world(healthy.tree, arm, cached_by_sid={f"s34-continuation-{role}": lambda prev, c=cached: c})
    out = work / "o.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, "max2")
    assert r.rc == rc, f"rc {r.rc}\n{r.out[-1500:]}"
    assert out.exists() == (rc == 0)
    if rc:
        assert "reuse" in r.out.lower() or "cached" in r.out.lower()


def test_reuse_s34s_own_shape_7548_of_7549_passes_on_both_arms(healthy, make_world, work):
    """[reuse] S34 recorded 7 548 cached of 7 549: well above 99 %."""
    for arm in ("old", "new"):
        w = make_world(healthy.tree, arm, cont_t1_tokens=7549)
        r = A.run_phase(w, A.S34_REQUESTS, work / f"{arm}.json", "max2")
        assert r.rc == 0, f"{arm}: {r.out[-1200:]}"


# ------------------------------------------------------------------------------------------------------- equal cached
def test_equal_cached_tokens_differing_between_arms_is_not_a_carry(healthy, rerun):
    """[equal-cached] both arms >= 99 % but unequal (9 950 vs 9 999 on one request): compare does not carry, and names the request."""
    res, out, w = rerun("new", "max2", cached_by_sid={"s34-continuation-first": lambda prev: 9950})
    assert res.rc == 0, res.out[-1500:]
    r = A.compare(healthy.out["old"], out)
    assert r.rc in (2, 3), r.out[-1500:]
    assert "continuation/first/t2" in r.out, r.out[-1500:]
