"""S34-P8 spec v1.6: a retire is a GROUP of shrink lines (the fork logs one `Session cache shrink-on-retire: <cls> offset=<n> …
(A -> B MiB)` line per cache layer; `window-fixture.log`, a real committed log, shows the burst, attributed through the next
`Request completed` line). The second retire's per-layer A list (log order, and its sum) must equal the first's on each arm, and
both must equal OLD vs NEW; a group of zero lines refuses.

The fake worker emits N lines per retire (`World.shrink_layers`, default 4 to keep logs short), per-layer A values configurable
(`World.shrink_a`: a number, a list, or callable(session, nth retire) -> either).

Written against candidate 6 (one shrink line per retire): with bursts the whole max2 flow refuses on it, so every max2-dependent
test here fails there; they pass only for a candidate that groups.
"""
import json
import sys

import pytest

from bench.tests.s34_carry_over import support as S

FIXTURE = S.BENCH / "bench" / "tests" / "fixtures" / "p586" / "window.log"      # the committed real worker log
FLOOR = [1024.0, 1024.0, 1024.0, 1024.0]


def _refused_at_exit(w, r, out):
    assert r.rc == 2, f"rc {r.rc}:\n{r.out[-1400:]}"
    assert "REFUSED" in r.out and "usage:" not in r.out
    assert len(w.posts) >= 2, "refused before any fixture: not the case under test"
    assert not out.exists(), "a refused run wrote its output"


def _max2(make_world, frozen, tmp_path, **attrs):
    w = make_world("old")
    for k, v in attrs.items():
        setattr(w, k, v)
    out = tmp_path / "old.json"
    return w, out, S.run_phase(w, frozen, out, "max2")


def test_a_burst_per_retire_with_the_same_per_layer_floor_passes_control_v16(frozen, make_world, tmp_path):
    """[control][v1.6] every retire logs 4 lines (one per layer) and the second retire's per-layer A list equals the first's:
    the healthy phase (rc 0), and the log really holds bursts."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_a=FLOOR)
    assert r.rc == 0, f"rc {r.rc}:\n{r.out[-1500:]}"
    log = w.log_path.read_text()
    assert log.count("shrink-on-retire") % 4 == 0 and log.count("shrink-on-retire") >= 8, "the fake does not emit bursts"


def test_a_second_retire_with_one_layer_of_a_smaller_A_is_refused_v16(frozen, make_world, tmp_path):
    """[v1.6] 'the second retire's per-layer A list equals the first's': one layer (of four) re-reserves only 512 MiB although
    the other three are at the full floor 1024: a restore that failed on one layer: refused at exit, nothing written."""
    w, out, r = _max2(make_world, frozen, tmp_path,
                      shrink_a=lambda sid, nth: list(FLOOR) if nth == 1 else [1024.0, 1024.0, 512.0, 1024.0])
    _refused_at_exit(w, r, out)


def test_a_second_retire_whose_layers_sum_to_the_same_total_but_differ_is_refused_v16(frozen, make_world, tmp_path):
    """[v1.6] the list, not only its sum: the second retire's per-layer A values are a permutation of the first's (equal sum)."""
    w, out, r = _max2(make_world, frozen, tmp_path,
                      shrink_a=lambda sid, nth: [1024.0, 1024.0, 512.0, 512.0] if nth == 1 else [512.0, 512.0, 1024.0, 1024.0])
    _refused_at_exit(w, r, out)


def test_a_burst_with_a_missing_layer_is_refused_v16(frozen, make_world, tmp_path):
    """[v1.6] the second retire logs 3 lines where the first logged 4 (a layer's shrink line is missing): refused."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_a=lambda sid, nth: list(FLOOR) if nth == 1 else FLOOR[:3])
    _refused_at_exit(w, r, out)


def test_a_first_burst_with_a_missing_layer_is_refused_v16(frozen, make_world, tmp_path):
    """[v1.6] the same on the first retire (3 lines, then 4): the groups differ in size: refused."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_a=lambda sid, nth: FLOOR[:3] if nth == 1 else list(FLOOR))
    _refused_at_exit(w, r, out)


def test_old_vs_new_per_layer_lists_that_differ_are_rc_3_v16(frozen, arm):
    """[v1.6] 'both equal OLD vs NEW': each arm is consistent (second retire = first) but OLD's per-layer floor and NEW's differ
    in two layers while their SUMS are equal: compare is rc 3, attributed to the shrink / continuation."""
    old, _ = arm("old", frozen, "A", shrink_a=[1024.0, 1024.0, 512.0, 512.0])
    new, _ = arm("new", frozen, "B", shrink_a=[512.0, 512.0, 1024.0, 1024.0])
    r = S.cli(["compare", old, new, "--requests", frozen])
    assert r.rc == 3, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert "usage:" not in r.out
    out_lc = r.out.lower()
    assert "shrink" in out_lc or "session-continuation" in out_lc, f"not attributed to the shrink / continuation:\n{r.out[-900:]}"


def test_equal_per_layer_lists_on_both_arms_compare_rc_0_control_v16(frozen, arm):
    """[control][v1.6] the same per-layer list on OLD and NEW is not a difference."""
    old, _ = arm("old", frozen, "A", shrink_a=[1024.0, 1024.0, 512.0, 512.0])
    new, _ = arm("new", frozen, "B", shrink_a=[1024.0, 1024.0, 512.0, 512.0])
    assert S.cli(["compare", old, new, "--requests", frozen]).rc == 0


# ------------------------------------------------------------------------------------------------ the real committed fixture
def _events(text, label):
    sys.path.insert(0, str(S.BENCH))
    from bench import s34_carry_over as M
    return M.log_events(text, label)


def test_the_real_window_fixture_groups_into_equal_retire_bursts_v16():
    """[v1.6][fixture] `window-fixture.log` (a real worker log: two retires of one session, each followed by its `Request
    completed` line) parsed through the candidate's own `log_events`, one request window at a time exactly as `run` windows the
    log: every shrink line parses in the fork's format, both retires are attributed to the same session, each retire is ONE group
    of the same number of lines (one per cache layer), the groups' per-layer A lists are equal (the second retire re-reserved the
    full floor on every layer).

    Note for the designer: the committed fixture holds 16 shrink lines per retire (32 in the file, over two retires), not
    '32 per retire': this asserts the data (16 per group, 32 in all)."""
    assert FIXTURE.is_file(), f"{FIXTURE} is not in this copy"
    lines = FIXTURE.read_text().splitlines(keepends=True)
    ends = [i for i, ln in enumerate(lines) if "Request completed" in ln]
    assert len(ends) == 2, f"the fixture holds {len(ends)} completed requests"
    windows = [lines[: ends[0] + 1], lines[ends[0] + 1: ends[1] + 1]]
    groups = []
    for k, win in enumerate(windows):
        ev = [e for e in _events("".join(win), f"fixture-w{k + 1}") if e["kind"] == "shrink"]
        assert ev, f"window {k + 1} holds no shrink event"
        assert all(e.get("shrink") for e in ev), "a shrink line of the fork's own format does not parse"
        assert {e["session"] for e in ev} == {"ses_e69d1f63bffe7ieF7PENCpeugn"}, "the lines are not attributed through the next Request completed"
        groups.append([e["shrink"]["a_mib"] for e in ev])
    assert [len(g) for g in groups] == [16, 16], f"groups of {[len(g) for g in groups]} lines (the file has 32 in all)"
    assert groups[0] == groups[1] == [1024.0] * 16, "the second retire's per-layer A list is not the first's (the full floor)"
    assert sum(len(g) for g in groups) == 32
