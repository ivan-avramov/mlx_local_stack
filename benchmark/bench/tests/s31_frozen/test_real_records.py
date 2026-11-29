"""S30-P12 v2 acceptance 1 and the interfaces' success / failure paths: the real tg2 run records pass the hook, a real host in the same
staged diff still does not.

Classes: [FIX] reproduces the failure the spec fixes (fails on the baseline by design); [INV] preserves an invariant / fixture validity
(passes on the baseline); [NEW] new behaviour.

The real files are read from `.s31a-material/reference/` (read-only; skipped with a reason when absent) and are never copied into the
tests. Fixtures are minimal and built by concatenation (`s31_support`)."""
from __future__ import annotations

import hashlib

import pytest

from bench.tests.s31_frozen import s31_support as S


# ------------------------------------------------------------------------------------------------ the real files
def _real_files():
    out = []
    for label, (src, published, _sha) in {"A": S.RUN_A, "B": S.RUN_B}.items():
        if not src.is_dir():
            continue
        for p in sorted(src.glob("*.json")):
            out.append(pytest.param(label, p.name, id=f"{label}/{p.name}"))
    return out or [pytest.param(None, None, id="reference-absent",
                                marks=pytest.mark.skip(reason=f"real run files absent: {S.REFERENCE}"))]


REAL_FILES = _real_files()
RUNS = {"A": S.RUN_A, "B": S.RUN_B}
NEEDS_REFERENCE = pytest.mark.skipif(not (S.RUN_A[0].is_dir() and S.RUN_B[0].is_dir()), reason=f"real run files absent: {S.REFERENCE}")


def _bytes(label, name):
    src, _published, _sha = RUNS[label]
    return (src / name).read_bytes()


def _published(label, name):
    return f"{RUNS[label][1]}/{name}"


def _staged(tmp_path, label, names, extra=None):
    repo = S.GitRepo(tmp_path / "r")
    for n in names:
        data = _bytes(label, n)
        if extra and n in extra:
            data = extra[n](data)
        repo.stage(_published(label, n), data)
    return repo


def _names(label):
    return [p.name for p in sorted(RUNS[label][0].glob("*.json"))]


# ------------------------------------------------------------------------------------------------ fixture validity
@NEEDS_REFERENCE
@pytest.mark.parametrize("label", ["A", "B"])
def test_inv_reference_positives_are_the_named_records(label):
    """[INV] the reference `positives.json` are the two records the specification names (sha256 prefix)."""
    src, _published_dir, sha = RUNS[label]
    digest = hashlib.sha256((src / "positives.json").read_bytes()).hexdigest()
    assert digest.startswith(sha), (label, digest[:16], sha)


@NEEDS_REFERENCE
@pytest.mark.parametrize("label", ["A", "B"])
def test_inv_real_positives_carry_the_two_vector_lines(label):
    """[INV] the fixtures' two lines are what the real file carries: the `ls` vector (baseline match) and the `-D` control (none)."""
    text = (RUNS[label][0] / "positives.json").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert sum(1 for ln in lines if ln == S.VEC_LINE) == 1
    assert sum(1 for ln in lines if ln == S.CTRL_LINE) == 1


@pytest.mark.parametrize("label,name", REAL_FILES)
def test_inv_baseline_reports_exactly_the_one_finding_on_the_real_files(tmp_path, label, name):
    """[INV] designer-checked fact (spec acceptance 1): on the baseline each `positives.json` reports exactly one finding — the mDNS match
    on the `ls` vector line, at its real line number — and every other file reports none."""
    repo = _staged(tmp_path, label, [name])
    found = S.baseline().diff_violations(repo.staged_diff())
    if name == "positives.json":
        lines = _bytes(label, name).decode("utf-8").splitlines()
        at = [i for i, ln in enumerate(lines, 1) if ln == S.VEC_LINE]
        assert S.keys(found) == [(_published(label, name), at[0], S.WHY_MDNS, S.NAME)], found
    else:
        assert found == [], found


def test_inv_minimal_fixture_on_the_baseline():
    """[INV] the minimal fixture reproduces the baseline's single finding: the `ls` line matches, the `-D` control does not."""
    found = S.baseline().diff_violations(S.diff_of("x.json", ["{", S.VEC_LINE, S.CTRL_LINE, "}"]))
    assert S.keys(found) == [("x.json", 2, S.WHY_MDNS, S.NAME)], found


# ------------------------------------------------------------------------------------------------ acceptance 1: the real files pass
@pytest.mark.parametrize("label,name", REAL_FILES)
def test_fix_real_file_staged_under_results_passes_diff_violations(tmp_path, label, name):
    """[FIX] acceptance 1: `diff_violations` on the staged diff of each real run file reports nothing."""
    repo = _staged(tmp_path, label, [name])
    assert S.candidate().diff_violations(repo.staged_diff()) == []


@NEEDS_REFERENCE
@pytest.mark.parametrize("label", ["A", "B"])
def test_fix_whole_run_staged_together_passes_the_hook(tmp_path, label):
    """[FIX] acceptance 1 through the hook's entry point: staging every file of a run, `_main` exits 0 and prints nothing."""
    repo = _staged(tmp_path, label, _names(label))
    code, err = repo.run_main(S.candidate())
    assert (code, err) == (0, ""), (code, err[:500])


@NEEDS_REFERENCE
@pytest.mark.parametrize("label", ["A", "B"])
def test_fix_both_runs_staged_in_one_commit_pass_the_hook(tmp_path, label):
    """[FIX] the two runs in one staged commit (what a harvest of both would stage): no finding."""
    repo = S.GitRepo(tmp_path / "r")
    for lab in ("A", "B"):
        for n in _names(lab):
            repo.stage(_published(lab, n), _bytes(lab, n))
    code, err = repo.run_main(S.candidate())
    assert (code, err) == (0, ""), (code, err[:500])


@pytest.mark.parametrize("label,name", REAL_FILES)
def test_inv_real_file_scanned_whole_is_exactly_the_baselines(label, name):
    """[INV] v2.2: the whole-file entry points (`violations`, `violation_spans`; the harvest gate's scan) are unchanged — on every real
    run file they return exactly what the baseline returns (for `positives.json`, its one mDNS finding: the gate keeps refusing it)."""
    text = _bytes(label, name).decode("utf-8")
    path = _published(label, name)
    c, b = S.candidate(), S.baseline()
    assert S.keys(c.violations(text, path=path)) == S.keys(b.violations(text, path=path))
    assert S.span_keys(c.violation_spans(text, path=path)) == S.span_keys(b.violation_spans(text, path=path))
    assert bool(S.keys(c.violations(text, path=path))) == (name == "positives.json")


# ------------------------------------------------------------------------------------------------ interfaces: success / failure path
@NEEDS_REFERENCE
@pytest.mark.parametrize("label", ["A", "B"])
def test_fix_real_positives_plus_a_real_host_reports_exactly_that_line(tmp_path, label):
    """[FIX] failure path of the interface: the real `positives.json` with one added line `"host": "<real-shaped>.local"` reports
    exactly that line's mDNS violation, at its real line number — through `diff_violations` and through `_main`."""
    insert_after = 5

    def add_host(data: bytes) -> bytes:
        lines = data.decode("utf-8").split("\n")
        lines.insert(insert_after, S.OTHER_LINE)
        return "\n".join(lines).encode("utf-8")

    repo = _staged(tmp_path, label, ["positives.json"], extra={"positives.json": add_host})
    path = _published(label, "positives.json")
    want = [(path, insert_after + 1, S.WHY_MDNS, S.OTHER)]
    assert S.keys(S.candidate().diff_violations(repo.staged_diff())) == want
    code, err = repo.run_main(S.candidate())
    assert code == 1
    assert S.parse_main_stderr(err) == {path: [(insert_after + 1, S.WHY_MDNS, S.OTHER)]}, err[:500]
    assert "1 in staged changes" in err


def test_fix_minimal_fixture_success_and_failure_paths_all_entry_points():
    """[FIX] the minimal fixture through `diff_violations`: the vector lines are clean; with the real-shaped host added, exactly that
    line is reported at its real number. v2.2: the whole-file `violations` / `violation_spans` return the baseline's answer exactly
    (the vector line still reported there), and the real-shaped host with its exact span."""
    c, b = S.candidate(), S.baseline()
    clean = ["{", S.VEC_LINE, S.CTRL_LINE, "}"]
    assert c.diff_violations(S.diff_of("p.json", clean)) == []

    dirty = ["{", S.VEC_LINE, S.CTRL_LINE, S.OTHER_LINE, "}"]
    text = "\n".join(dirty)
    want = [("p.json", 4, S.WHY_MDNS, S.OTHER)]
    assert S.keys(c.diff_violations(S.diff_of("p.json", dirty))) == want
    for src in (clean, dirty):
        t = "\n".join(src)
        assert S.keys(c.violations(t, path="p.json", line=1)) == S.keys(b.violations(t, path="p.json", line=1))
        assert S.span_keys(c.violation_spans(t, path="p.json", line=1)) == S.span_keys(b.violation_spans(t, path="p.json", line=1))
    assert S.keys(c.violations(text, path="p.json", line=1)) == [("p.json", 2, S.WHY_MDNS, S.NAME), ("p.json", 4, S.WHY_MDNS, S.OTHER)]


@pytest.mark.parametrize("path", ["x.sh", "docs/notes.md", "benchmark/results/m/a.jsonl", "benchmark/results/m76/wave2.x/run/positives.json",
                                  "benchmark/bench/some_module.py", "<unknown>"])
def test_new_the_name_is_safe_on_every_path(path):
    """[NEW] no path scoping: in a staged diff the standalone name is not a finding anywhere (spec: all paths). v2.2: the whole-file
    `violations` is unchanged and still reports it."""
    assert S.candidate().diff_violations(S.diff_of(path, [S.VEC_LINE])) == []
    assert S.keys(S.candidate().violations(S.VEC_LINE, path=path)) == [(path, 0, S.WHY_MDNS, S.NAME)]
