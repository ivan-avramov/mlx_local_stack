"""The PII checker must catch the leak that actually happened, and stay quiet on the corpus.

The leak it exists to stop: 11 tracked manifests carried an absolute home path with a real
username into a PUBLIC repo (`benchmark/results/**/*.manifest.json`, introduced by the bulk
results import). AGENTS.md already forbade it in prose; nothing enforced it, and the naming
hook does not look for it.
"""
from bench import piicheck


def _diff(path: str, added: str) -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1 @@\n+{added}\n"


def test_catches_the_leak_that_happened():
    d = _diff("benchmark/results/m/math500.manifest.json",
              '    "hf_path": "/Users/someone/models/Ornith-1.0-35B-mlx-uniform-4bit",')
    found = piicheck.diff_violations(d)
    assert len(found) == 1, found
    assert "someone" in str(found[0])


def test_catches_linux_home_and_tokens_and_hostnames():
    for added in ('path = /home/realuser/ws/stack',
                  'HF_TOKEN=hf_abcdefghijklmnopqrstuvwxyz0123',
                  'ssh mybox.local'):
        assert piicheck.diff_violations(_diff("x.sh", added)), added


def test_placeholders_and_redactions_are_allowed():
    for added in ('export REMOTE_REPO="/home/remoteuser/path/to/mlx_local_stack"',
                  '    "hf_path": "$HOME/models/Ornith-1.0-35B-mlx-uniform-4bit",',
                  'cd $STACK_REPO && ls',
                  'repo at $REMOTE_HOME/ws/stack',
                  # BFCL corpus items ship fictional paths like /user/home/datasets/finance.csv;
                  # result rows quote them verbatim (same class as the corpus's fake emails).
                  '{"dataset_path": "/user/home/datasets/finance.csv"}'):
        assert piicheck.diff_violations(_diff("config.example.sh", added)) == [], added


def test_catches_dash_flattened_home_path():
    """dsh (and similar tools) turn an absolute path into a filename by replacing `/` with `-`,
    e.g. a session-log id derived from `/Users/alice/ws/project`. The slash-based pattern above
    can't see this form at all."""
    for added in ('"log": "--Users-alice-ws-project-session.jsonl.zstd"',
                  'path=--home-bob-ws-project--'):
        found = piicheck.diff_violations(_diff("x.jsonl", added))
        assert found, added
        assert "flattened" in str(found[0]), found


def test_dash_flattened_placeholders_are_allowed():
    for added in ('"log": "--Users-remoteuser-ws-project-session.jsonl.zstd"',
                  '"log": "--home-datasets-ws-project-session.jsonl.zstd"'):
        assert piicheck.diff_violations(_diff("x.jsonl", added)) == [], added


def test_dash_flattened_ordinary_word_is_an_accepted_false_positive():
    """`-home-page-` fits the same shape as a flattened `/home/<name>/` and isn't whitelisted, so
    it DOES flag — same residual risk the slash form already carries for `/home/page/`. Documented
    here rather than silently discovered; a real hit like this uses `allow-pii-pattern`."""
    assert piicheck.diff_violations(_diff("x.sh", "url = site.example/a-home-page-b")), (
        "if this starts passing, the pattern got narrower than the module doc claims")


def test_removed_lines_are_never_flagged():
    """A commit that DELETES a leak must not be blocked, or the scrub itself is unmergeable."""
    d = ("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n"
         '-  "hf_path": "/Users/someone/models/x"\n'
         '+  "hf_path": "$HOME/models/x"\n')
    assert piicheck.diff_violations(d) == []


def test_agentbench_os_corpus_guest_paths_are_exempt():
    """M54: upstream os-std task descriptions quote guest-OS paths like /home/user1/ verbatim
    (Apache-2.0, THUDM/AgentBench) -- fictional accounts inside the task's own docker sandbox,
    never a path on this host. One row per line with no comment syntax to carry an inline marker,
    so the file is exempted by path (same rationale as the BFCL/IFEval corpus exemptions)."""
    d = _diff("benchmark/corpora/agentbench_os_v1.jsonl",
              '{"id": "std-004-0", "description": "look in /home/user1/os/linux"}')
    assert piicheck.diff_violations(d) == []


def test_agentbench_os_results_guest_home_paths_are_exempt_P17():
    """M54 result/compare artifacts quote the SAME guest-OS `/home/<name>/` paths verbatim,
    inside model answers and tool output -- fictional container accounts, not a real host path.
    Narrower than the corpus exemption above: ONLY the `/home/` pattern is suppressed in these
    files; a real `/Users/<name>` path must still be caught (see the next test)."""
    for path in ("benchmark/results/some-model/agentbench_os.v1.jsonl",
                 "benchmark/results/agentbench_os_compare_2026-09-29.md",
                 "benchmark/results/agentbench_os_compare.json"):
        d = _diff(path, '{"answer": "cd /home/user1/os/linux && ls /home/jack/"}')
        assert piicheck.diff_violations(d) == [], (path, piicheck.diff_violations(d))


def test_agentbench_os_results_real_home_paths_still_flagged_P17():
    """The SAME files must still catch a REAL `/Users/<name>` path leaking into a transcript --
    the exemption above is scoped to `/home/` only, never a blanket per-file exemption."""
    for path in ("benchmark/results/some-model/agentbench_os.v1.jsonl",
                 "benchmark/results/agentbench_os_compare_2026-09-29.md",
                 "benchmark/results/agentbench_os_compare.json"):
        d = _diff(path, '{"answer": "/Users/someone/ws/project"}')
        found = piicheck.diff_violations(d)
        assert found, (path, "real /Users path must still be flagged")
        assert "someone" in str(found[0])


def test_agentbench_os_results_home_exemption_does_not_leak_to_other_files_P17():
    """A file that merely LOOKS similar (wrong directory, wrong stem) gets no exemption -- the
    glob match is narrow on purpose. (C349 / S24-P17 exempts `/home/` in model-output rows — every `benchmark/results/**.jsonl` —
    so the look-alike here is a non-row results file.)"""
    d = _diff("benchmark/results/some-model/not_agentbench.md", 'cd /home/user1/os/linux')
    assert piicheck.diff_violations(d), "must NOT be exempt outside the narrow glob"


def test_the_committed_corpus_is_clean():
    """Regression: run the checker over every tracked file AS COMMITTED (HEAD content, not
    the working tree). It must be silent — otherwise the scrub was incomplete, or the
    pattern is too broad to live in a blocking hook.

    Committed content is deliberate: the registry carries INTENTIONAL local `hf_path`
    dirt in the working tree by design (swapped out at commit time by
    scripts/registry_commit.sh), so reading the working tree kept this test permanently
    red without guarding anything the pre-commit hook doesn't already guard. What this
    test vouches for is HISTORY: a leak that reached HEAD still fails it."""
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    files = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True,
                           text=True).stdout.split()
    # Only files that differ from HEAD need the (slower) committed-content read; the
    # rest are byte-identical on disk.
    dirty = set(subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=root,
                               capture_output=True, text=True).stdout.split())
    hits = []
    for f in files:
        if piicheck.is_exempt(f):
            continue
        if f in dirty:
            shown = subprocess.run(["git", "show", f"HEAD:{f}"], cwd=root,
                                   capture_output=True, text=True)
            if shown.returncode != 0:
                continue  # tracked but new relative to HEAD — nothing committed to vouch for
            text = shown.stdout
        else:
            try:
                text = (root / f).read_text(errors="replace")
            except (OSError, IsADirectoryError):
                continue
        hits += piicheck.commit_violations(text, path=f)     # S31: the commit hook's rule (one definition)
    assert hits == [], hits[:10]


# ======================================================================================================
# S34-P7 (docs/specs/s34-pii-self-local.md v1.1): `self.local` is exempt as a complete hostname.
# Class per test: [R] reproduces a failure the spec fixes (red on baseline f9d916795);
# [I] preserves an invariant (green on baseline and after); [N] exercises new behaviour.
# ======================================================================================================
import hashlib as _hashlib
import re as _re
import subprocess as _subprocess
from pathlib import Path as _Path

import pytest as _pytest

_S34_COMMIT = "3b9b4c24354321cd142c6bedb4d543ff960b5173"
_S34_PATH = ("benchmark/results/m76/wave2.st4p2/tg1-m76-st4p2-v-s2.a1/evidence/"
             "20261205T054046-5cfbdeee7b28/python__paasio.json")
_S34_LINE_SHA256 = "96944da3295f35b13e3e4fd67aecdbc16ba8425621b26b69cddc1a6839dc6e05"          # sha256 of the fixture line (utf-8, no line terminator)
_S34_EXEMPT = "self.local"
_S34_ROOT = _Path(__file__).resolve().parents[3]


def _s34_fixture_line() -> str:
    """The complete added line of 3b9b4c24 holding `self.local`, read from the object store (never retyped)."""
    r = _subprocess.run(["git", "cat-file", "blob", f"{_S34_COMMIT}:{_S34_PATH}"], cwd=_S34_ROOT, capture_output=True)
    if r.returncode != 0:
        _pytest.skip(f"object {_S34_COMMIT[:8]}:{_S34_PATH} is not in this clone's object store; "
                     "the S34-P7 acceptance-1 fixture cannot be built (skipped, not passed)")
    lines = [ln for ln in r.stdout.decode("utf-8").split("\n") if _S34_EXEMPT in ln]
    assert len(lines) == 1, f"expected exactly one line holding {_S34_EXEMPT!r}, found {len(lines)}"
    return lines[0]


def _s34_found(added: str, path: str = "x.txt") -> list[str]:
    return [v.match for v in piicheck.diff_violations(_diff(path, added))]


# ---- acceptance 1: the fixture line --------------------------------------------------------------------
def test_s34_fixture_line_is_the_pinned_line_from_git():
    """[I] acceptance 1: the fixture is the recorded line (sha256 pinned), not a retyped lookalike."""
    assert _hashlib.sha256(_s34_fixture_line().encode("utf-8")).hexdigest() == _S34_LINE_SHA256


def test_s34_diff_of_the_fixture_line_reports_nothing():
    """[R] acceptance 1: a one-file diff adding the complete line is clean."""
    found = piicheck.diff_violations(_diff(_S34_PATH, _s34_fixture_line()))
    assert found == [], [str(v) for v in found]


def test_s34_strict_reader_still_reports_the_fixture_line_exactly_once():
    """[I] acceptance 1: `violations` (not a diff) of the line text: exactly one mDNS finding = the exempt name."""
    found = piicheck.violations(_s34_fixture_line(), path=_S34_PATH)
    assert [(v.why, v.match) for v in found] == [("mDNS hostname", _S34_EXEMPT)], [str(v) for v in found]


def test_s34_commit_violations_of_the_fixture_line_reports_nothing():
    """[R] acceptance 1: the commit-time reader (`commit_violations`) agrees with `diff_violations`."""
    assert piicheck.commit_violations(_s34_fixture_line(), path=_S34_PATH) == []


# ---- acceptance 2: still reported, with the reported match ----------------------------------------------
@_pytest.mark.parametrize("added, match", [
    ("myhost.local", "myhost.local"),
    ("ssh myhost.local", "myhost.local"),
    ("xself.local", "xself.local"),
    ("my-self.local", "my-self.local"),
    ("host-self.local", "host-self.local"),
    ("self2.local", "self2.local"),
    ("selfie.local", "selfie.local"),
    ("model-metadata.local", "model-metadata.local"),
])
def test_s34_other_local_names_are_reported_with_the_whole_name(added, match):
    """[I] acceptance 2: a longer / different name is a hostname, not the exempt name; the match is the whole name."""
    assert _s34_found(added) == [match]


@_pytest.mark.parametrize("added", [
    "a.self.local",                  # `.` continues the hostname
    "self.local.example",            # trailing `.`
    "self.local-x",                  # trailing `-`
    "x-.self.local",
    "a。self.local",             # IDEOGRAPHIC FULL STOP before (r1 amendment)
    "a．self.local",             # FULLWIDTH FULL STOP before
    "a｡self.local",             # HALFWIDTH IDEOGRAPHIC FULL STOP before
    "self.local。example",       # ... and after
    "self.local．example",
    "self.local｡example",
    "self.local\\u002elocal",        # JSON-escaped full stop continuation (r1 amendment)
    "self.local\\u002eexample",
    "self.local\\x2eexample",        # any backslash neighbour, not only .
    "\\self.local",                  # backslash before
    "self.local\\",                  # backslash after
])
def test_s34_the_exempt_name_with_a_continuing_or_escape_neighbour_is_still_reported(added):
    """[N] acceptance 2 + r1 amendment: the exemption is withheld; the finding is the exempt name itself."""
    assert _s34_found(added) == [_S34_EXEMPT], added


@_pytest.mark.parametrize("name", ["exercism.local", "self.local"])
@_pytest.mark.parametrize("neighbour", ["。", "．", "｡", "\\"])
@_pytest.mark.parametrize("side", ["before", "after"])
def test_s34_escape_and_idna_neighbours_withhold_every_exempt_name(name, neighbour, side):
    """[N] r1 amendment: 'applies to every exempt name' (red on baseline for both names)."""
    added = f"{neighbour}{name}" if side == "before" else f"{name}{neighbour}"
    assert _s34_found(added) == [name], added


@_pytest.mark.parametrize("added", [
    "self.local",
    "    self.local = local",
    '"self.local"',
    "'self.local'",
    "(self.local)",
    "x = self.local, y",
    "ssh self.local",                # residual named in the spec: a real host of this name would pass
    "self.local self.local",         # twice, both standing alone
])
def test_s34_the_exempt_name_standing_alone_is_not_reported(added):
    """[R] acceptance 1 / Goal: standing alone as a complete hostname, `self.local` is not reported."""
    assert _s34_found(added) == [], added


@_pytest.mark.parametrize("path", ["x.sh", "benchmark/results/m/a.jsonl", "docs/a.md", "src/mlx-vlm/a.py"])
def test_s34_the_exemption_is_not_path_scoped(path):
    """[R] constraint 'no path-scoped rule' / Residual: any file of any branch."""
    assert _s34_found("self.local", path=path) == [], path


def test_s34_other_findings_on_the_same_line_are_kept():
    """[I] acceptance 2: only the exempt name is dropped; a neighbouring real finding on the line stays."""
    assert _s34_found("self.local myhost.local") == ["myhost.local"]
    assert _s34_found("myhost.local self.local") == ["myhost.local"]
    assert _s34_found("self.local xself.local") == ["xself.local"]
    found = _s34_found("self.local at /Users/someone/ws")
    assert len(found) == 1 and "someone" in found[0], found


def test_s34_each_added_line_is_judged_alone():
    """[I] acceptance 2: in a multi-line diff the exempt lines pass; the other keeps its new-file line number."""
    d = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -0,0 +1,3 @@\n+self.local\n+myhost.local\n+self.local\n"
    found = piicheck.diff_violations(d)
    assert [(v.line, v.match) for v in found] == [(2, "myhost.local")], [str(v) for v in found]


def test_s34_the_strict_reader_still_reports_both_exempt_names():
    """[I] constraint: `violations` (the strict reader) is not exempted."""
    for name in ("exercism.local", "self.local"):
        assert [v.match for v in piicheck.violations(f"x {name} y")] == [name]


def test_s34_removed_lines_and_the_allow_marker_still_suppress():
    """[I] baseline mechanics around the change: deletions free, `allow-pii-pattern` free."""
    d = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-myhost.local\n+clean\n"
    assert piicheck.diff_violations(d) == []
    assert _s34_found("myhost.local  # allow-pii-pattern") == []


# ---- acceptance 3: unchanged from baseline -------------------------------------------------------------
def test_s34_exercism_local_standing_alone_is_not_reported():
    """[I] acceptance 3 (`/` is not a hostname continuation, as on baseline)."""
    for added in ("exercism.local", "x/exercism.local", "'exercism.local'", "cat exercism.local"):
        assert _s34_found(added) == [], added


@_pytest.mark.parametrize("added, match", [
    ("a.exercism.local", "exercism.local"),
    ("xexercism.local", "xexercism.local"),
    ("exercism.local.example", "exercism.local"),
])
def test_s34_exercism_local_with_neighbours_is_reported_as_on_baseline(added, match):
    """[I] acceptance 3."""
    assert _s34_found(added) == [match]


@_pytest.mark.parametrize("added, fragment", [
    ("path = /home/realuser/ws/stack", "realuser"),
    ("path = /Users/someone/ws", "someone"),
    ("HF_TOKEN=hf_abcdefghijklmnopqrstuvwxyz0123", "hf_abcdefghijklmnopqrstuvwxyz0123"),
    ("log = --Users-alice-ws-project-session.jsonl", "alice"),
    ("ssh mybox.local", "mybox.local"),
])
def test_s34_every_other_pattern_reports_as_before(added, fragment):
    """[I] acceptance 3: the other patterns are untouched; the report still names the offender."""
    found = _s34_found(added)
    assert len(found) == 1 and fragment in found[0], found


def test_s34_no_other_name_became_exempt():
    """[I] 'no finding the baseline scan reports is lost except that exact name': look-alikes report as the bare regex does."""
    rx = _re.compile(r"\b[a-z0-9][a-z0-9-]{2,}\.local\b")
    for name in ("localhost.local", "mac.local", "exercises.local", "selfself.local", "self-.local", "-self.local",
                 "elf.local", "SELF.local", "Self.local", "self.LOCAL", "self.locale"):
        assert _s34_found(name) == [m.group(0) for m in rx.finditer(name)], name


# ---- spec v1.2 (change review r2, Sol P8): `%`, format characters (Cf) and dot look-alikes withhold the exemption ----
_S34_R2_NEIGHBOURS = {
    "percent": "%",
    "soft-hyphen U+00AD": "­",
    "zero-width-space U+200B": "​",
    "zero-width-joiner U+200D": "‍",
    "word-joiner U+2060": "⁠",
    "bom U+FEFF": "﻿",
    "one-dot-leader U+2024": "․",
    "small-full-stop U+FE52": "﹒",
}


@_pytest.mark.parametrize("name", ["exercism.local", "self.local"])
@_pytest.mark.parametrize("label", sorted(_S34_R2_NEIGHBOURS))
@_pytest.mark.parametrize("side", ["before", "after"])
def test_s34_r2_encoded_or_hidden_dot_neighbours_withhold_every_exempt_name(name, label, side):
    """[N] r2 defect: a neighbour that can encode or hide a continuing label (percent, Cf, dot look-alike) is not 'alone'."""
    ch = _S34_R2_NEIGHBOURS[label]
    added = f"{ch}{name}" if side == "before" else f"{name}{ch}"
    assert _s34_found(added) == [name], (label, side, added)


@_pytest.mark.parametrize("name", ["exercism.local", "self.local"])
def test_s34_r2_the_reproduced_cases_report_the_exempt_name(name):
    """[N] r2 defect, the reproducible cases verbatim in shape: a percent-encoded URL tail; a soft hyphen then a label."""
    assert _s34_found(f"https://{name}%2eexample%2elocal/") == [name]
    assert _s34_found(f"{name}­.ab.local") == [name]
    assert _s34_found(f"{name}​.ab.local") == [name]
    assert _s34_found(f"{name}․ab.local") == [name]
    assert _s34_found(f"{name}﹒ab.local") == [name]


@_pytest.mark.parametrize("name", ["exercism.local", "self.local"])
@_pytest.mark.parametrize("added", ["({n})", '"{n}"', "'{n}'", "{n},", "{n};", "{n}:", "x {n} y", "{n}/", "[{n}]", "{n}\t"])
def test_s34_r2_ordinary_punctuation_still_leaves_the_name_standing_alone(name, added):
    """[I] r2 must not over-widen: quotes, brackets, commas, whitespace, `/` keep the exemption."""
    assert _s34_found(added.format(n=name)) == [], added


# ---- L40: the M87 stage 1 corpus (mlx-vlm source quoted verbatim in the I2 schedule / I3 roster) holds two Python forms the
# mDNS pattern matches: `threading.local()` and `self.local.submit(`. Exactly those literals are exempt; hosts stay flagged.
import pytest as _pytest  # noqa: E402


@_pytest.mark.parametrize("line,flagged", [
    ("        self._local = threading.local()  # suspended", False),
    ('first = self.local.submit("in', False),
    ("        self.local.wait(", False),
    ("ping myhost.local now", True),
    ("ssh threading.local.example now", True),
    ("x = self.local.submitter.local", True),
])
def test_the_m87_corpus_python_local_names_are_not_hosts_L40(line, flagged):
    diff = f"+++ b/benchmark/results/m87/s1/s40/i2-schedule.json\n@@ -0,0 +1 @@\n+{line}\n"
    assert bool([v for v in piicheck.diff_violations(diff) if v.why == piicheck._MDNS_WHY]) is flagged
