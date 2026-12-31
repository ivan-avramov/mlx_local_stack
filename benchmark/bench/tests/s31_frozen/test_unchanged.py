"""S30-P12 v2: everything but the one exemption stays exactly as the baseline had it — the module's public surface, the marker, the exempt
paths, the path-scoped home exemptions, the diff parser's line numbering and the hook's output format (spec scope and acceptance 4's intent).

Classes: [INV] preserves an invariant (passes on the baseline); [FIX] unchanged-except-the-name (fails on the baseline by design); [NEW] new behaviour (fails on the baseline by design).
Existing suites (`test_pii_check`, `s30d_frozen`, every suite importing `piicheck`) are run by the operator / verifier, not re-stated here."""
from __future__ import annotations

import inspect

import pytest

from bench.tests.s31_frozen import s31_support as S


@pytest.mark.parametrize("attr", ["ALLOW_MARKER", "EXEMPT_PATHS", "PLACEHOLDER_USERS"])
def test_inv_public_constants_are_unchanged(attr):
    """[INV] the marker, the whole-file exempt paths and the placeholder vocabulary are the baseline's, value for value."""
    assert getattr(S.candidate(), attr) == getattr(S.baseline(), attr)


@pytest.mark.parametrize("fn", ["violations", "violation_spans", "diff_violations", "is_exempt", "_main"])
def test_inv_entry_point_signatures_are_unchanged(fn):
    """[INV] the entry points keep their signatures (the hook and the harvest gate call them as before)."""
    def shape(mod):
        return [(p.name, p.kind, p.default) for p in inspect.signature(getattr(mod, fn)).parameters.values()]
    assert shape(S.candidate()) == shape(S.baseline())


def test_inv_violation_record_is_unchanged():
    """[INV] `Violation` keeps its fields and its printed form (the hook's message and the harvest gate's refusal parse it)."""
    c, b = S.candidate().Violation, S.baseline().Violation
    assert [f for f in c.__dataclass_fields__] == [f for f in b.__dataclass_fields__]
    assert str(c("p", 3, "why", "m")) == str(b("p", 3, "why", "m"))
    assert c.__dataclass_params__.frozen is True


@pytest.mark.parametrize("path", ["benchmark/bench/piicheck.py", "benchmark/bench/tests/test_pii_check.py", "x/benchmark/bench/piicheck.py",
                                  "benchmark/corpora/agentbench_os_v1.jsonl", "benchmark/bench/tests/s31_frozen/test_unchanged.py",
                                  "benchmark/results/m76/positives.json", "other.py"])
def test_inv_is_exempt_is_unchanged(path):
    """[INV] whole-file exemption is still by path only (the name's exemption is not a path exemption)."""
    assert S.candidate().is_exempt(path) == S.baseline().is_exempt(path)


GUEST = ["benchmark/results/m/agentbench_os.v1.jsonl", "benchmark/results/agentbench_os_compare_x.md", "benchmark/results/m/a.jsonl",
         "benchmark/results/p426/wave2.a/b/s1/m.s1.opencode_rust.L1.x.a1.jsonl", "leg:s1/m.s1.opencode_rust.L1.x.a1.jsonl",
         "benchmark/results/m/not.md", "benchmark/results/p426/panel/m/batch01/p0001.md", "x.sh"]


@pytest.mark.parametrize("path", GUEST)
def test_fix_path_scoped_home_exemptions_are_unchanged(path):
    """The `/home/` exemption by path and the always-enforced `/Users/`, dash-flattened and token patterns, with the exempt name on
    the same line. [INV] whole-file scan (v2.2): exactly the baseline's, name finding included. [FIX] staged diff of the same lines
    at that path: the baseline's findings minus the name's mDNS finding."""
    lines = [S.NAME + " " + S.HOME_LINUX, S.NAME + " " + S.HOME_PATH, S.NAME + " " + S.HOME_DASH, S.NAME + " " + S.HF, S.NAME + " " + S.OTHER]
    for text in ["\n".join(lines), *lines]:
        assert S.keys(S.candidate().violations(text, path=path)) == S.keys(S.baseline().violations(text, path=path))
    diff = S.diff_of(path, lines)
    want = [k for k in S.keys(S.baseline().diff_violations(diff)) if not (k[2] == S.WHY_MDNS and k[3] == S.NAME)]
    assert S.keys(S.candidate().diff_violations(diff)) == want
    assert S.keys(S.oracle().diff_violations(diff)) == want


def test_inv_hook_message_for_a_real_host_is_the_baselines_exactly(tmp_path):
    """[INV] a staged real-shaped host refuses with the baseline's exit code and byte-identical stderr."""
    repo = S.GitRepo(tmp_path / "r")
    repo.stage("x/y.json", '{\n' + S.OTHER_LINE + '\n}\n')
    base = repo.run_main(S.baseline())
    assert base[0] == 1
    assert repo.run_main(S.candidate()) == base


def test_inv_marker_and_removed_lines_behave_as_before():
    """[INV] a marked line is never scanned and a removed line never blocks, whatever it carries."""
    c = S.candidate()
    assert c.violations(S.OTHER + " # " + S.MARKER) == []
    d = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-" + S.OTHER + "\n+ok\n"
    assert c.diff_violations(d) == []


def test_new_the_exempt_name_is_one_frozenset_constant():
    """[NEW] spec: one named constant, a frozenset of the exempt names, next to `PLACEHOLDER_USERS` (its identifier is the
    implementer's: found by value). The baseline has none. S34-P7 (C417) adds the second name; the constant stays one frozenset."""
    def holders(mod, names):
        return [n for n in dir(mod) if isinstance(getattr(mod, n), frozenset) and getattr(mod, n) == names]
    assert holders(S.baseline(), frozenset({S.NAME})) == [] and holders(S.baseline(), S.NAMES) == []   # still pre-exemption
    assert len(holders(S.candidate(), S.NAMES)) == 1, holders(S.candidate(), S.NAMES)
