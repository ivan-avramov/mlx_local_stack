"""C450: the serial reference compares an xfailed node by its kind and the marker's recorded reason (`xfail`, pytest's
`wasxfail`), never by its traceback — the traceback embeds each run's own temp paths, so two identical outcomes differed
(L10). Real skips keep comparing their normalised skip reason."""

from __future__ import annotations

from bench import stack_lanes as L

TB = ("probe = <module 'run_opencode_probe_v2' from '{root}/benchmark/run_opencode_probe_v2.py'>\ntmp_path = PosixPath('{root}/t0')"
      "\n\nbench/tests/test_m61_round7.py:184: {exc}")


def _doc(*reports):
    return dict(reports=list(reports), verdict="PASS", selected=[r["nodeid"] for r in reports], collection_skips=[])


def _xfail(root, reason="Operator decision: '?' matches one character", kind="xfailed", exc="AssertionError"):
    return dict(nodeid="t.py::a", phase="call", outcome="skipped", kind=kind, xfail=reason,
                skip_reason=TB.format(root=root, exc=exc))


def _skip(reason):
    return dict(nodeid="t.py::s", phase="call", outcome="skipped", kind="skipped", xfail=None, skip_reason=reason)


def test_an_xfail_whose_traceback_holds_run_specific_paths_matches():
    widened, serial = _doc(_xfail("/tmp/stack-gate-parallel-x/popen-gw5")), _doc(_xfail("/tmp/pytest-of-u/pytest-6095"))
    assert L.compare(widened, serial) == [] and L.differing_node_files(widened, serial) == []


def test_a_different_xfail_reason_still_differs():
    assert L.compare(_doc(_xfail("/a")), _doc(_xfail("/a", reason="another decision")))


def test_an_xfail_and_a_plain_skip_still_differ():
    skip = dict(_xfail("/a"), kind="skipped", xfail=None)
    assert L.compare(_doc(_xfail("/a")), _doc(skip))


def test_real_skips_still_compare_their_reason():
    assert L.compare(_doc(_skip("POLYGLOT_DIR not set")), _doc(_skip("POLYGLOT_DIR not set"))) == []
    assert L.compare(_doc(_skip("POLYGLOT_DIR not set")), _doc(_skip("nltk corpora absent")))


def test_a_wrong_reason_xfail_still_differs():
    """Cold read R1: the same marker reason, but one lane failed with a different exception -> a difference."""
    assert L.compare(_doc(_xfail("/a")), _doc(_xfail("/b", exc="FileNotFoundError")))


def test_the_crash_line_is_read_from_the_recorded_traceback():
    assert L._crash_line(TB.format(root="/x", exc="AssertionError")) == "bench/tests/test_m61_round7.py:184: AssertionError"
    assert L._crash_line("no crash line here") is None and L._crash_line(None) is None
