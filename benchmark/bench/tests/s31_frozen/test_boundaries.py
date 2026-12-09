"""S30-P12 v2 acceptance 2: what the exemption covers (the name standing alone as a complete hostname) and what stays reported exactly as
before — checked by hand-stated expectations through EVERY entry point (`violations`, `violation_spans`, `diff_violations`, and the
hook's `_main` over a staged diff of a temp git repository).

Classes (in the case id): FIX = the line holds an occurrence the rule exempts, so the baseline reports MORE than the candidate must
(fails on the baseline by design); INV = the baseline's answer must be preserved exactly (passes on the baseline).

Expectations are hand-written from the specification and cross-checked against the baseline by running them there (INV cases).
Every PII-shaped string is built by concatenation, so this file passes the hook it tests."""
from __future__ import annotations

import pytest

from bench.tests.s31_frozen import s31_support as S

N, O = S.NAME, S.OTHER
MD = S.WHY_MDNS
W_HOME = "absolute home path with a username"
W_LINUX = "absolute home path with a username (/home/)"
W_DASH = "dash-flattened absolute home path with a username"
MARKS = ["́", "ः", "⃝"]            # Mn, Mc, Me


def f(why, match):
    return (why, match)


# (id, line text — one physical line, expected findings in order [(why, match)], expected start offsets or None)
CASES: list[tuple[str, str, list[tuple[str, str]], list[int] | None]] = []


def case(cid, text, expected, starts=None):
    CASES.append((cid, text, expected, starts))


# --- the name standing alone: not a finding (the exemption) -------------------------------------------------------------------
case("FIX-bare", N, [])
case("FIX-ls-vector", S.VEC, [])
case("FIX-real-vector-line", S.VEC_LINE, [])
case("FIX-double-quoted", '"' + N + '"', [])
case("FIX-single-quoted", "'" + N + "'", [])
case("FIX-port-colon", N + ":8080", [])
case("FIX-parens", "(" + N + ")", [])
case("FIX-slashes-both", "/" + N + "/", [])
case("FIX-slash-right", N + "/index", [])
case("FIX-equals-right", N + "=true", [])
case("FIX-equals-left", "x=" + N, [])
case("FIX-user-at", "user@" + N, [])
case("FIX-comma-space", N + ", x", [])
case("FIX-semicolon", N + ";", [])
case("FIX-tab", "ls\t" + N + "\t", [])
case("FIX-zero-width-space-right", N + "​", [f(MD, N)])          # S34-P7 r2: a format character withholds the exemption
case("FIX-zero-width-joiner-left", "‍" + N, [f(MD, N)])          # S34-P7 r2
case("FIX-nbsp-left", " " + N, [])
case("FIX-twice", N + " " + N, [])
case("FIX-thrice-commas", N + "," + N + "," + N, [])
case("FIX-with-marker-elsewhere-on-no-marker-line", "ls " + N + " # not-a-marker", [])
# --- the exempt name AND something reported on the same line ------------------------------------------------------------------
case("FIX-exempt-then-other-host", "ls " + N + " && ssh " + O, [f(MD, O)], [len("ls " + N + " && ssh ")])
case("FIX-other-host-then-exempt", "ssh " + O + " && ls " + N, [f(MD, O)], [len("ssh ")])
case("FIX-other-exempt-other", O + " " + N + " " + O, [f(MD, O), f(MD, O)], [0, len(O + " " + N + " ")])
case("FIX-exempt-then-longer-name", N + " " + N + ".example", [f(MD, N)], [len(N + " ")])
case("FIX-exempt-then-corp-prefixed", N + " corp." + N, [f(MD, N)], [len(N + " corp.")])
case("FIX-exempt-then-home-path", N + " " + S.HOME_PATH, [f(W_HOME, "/" + "Users" + "/jdoe123/")])
case("FIX-exempt-then-linux-home", N + " " + S.HOME_LINUX, [f(W_LINUX, "/" + "home" + "/jdoe123/")])
case("FIX-exempt-then-dash-home", N + " " + S.HOME_DASH, [f(W_DASH, "-" + "Users" + "-jdoe123-")])
case("FIX-path-before-exempt", S.HOME_PATH + " " + N, [f(W_HOME, "/" + "Users" + "/jdoe123/")])
case("FIX-exempt-then-hf-token", N + " " + S.HF, [f("Hugging Face token", S.HF)])
case("FIX-exempt-then-sk-key", N + " " + S.SK, [f("API key", S.SK)])
case("FIX-exempt-then-ghp-token", N + " " + S.GHP, [f("GitHub token", S.GHP)])
case("FIX-exempt-then-aws-key", N + " " + S.AKIA, [f("AWS access key id", S.AKIA)])
case("FIX-token-then-exempt", S.SK + " " + N, [f("API key", S.SK)])
# the name used as a home-path user: the HOME finding stays, the mDNS finding (the name between `/`) is exempt
case("FIX-name-as-users-home-user", "/" + "Users" + "/" + N + "/x", [f(W_HOME, "/" + "Users" + "/" + N + "/")])
case("FIX-name-as-linux-home-user", "/" + "home" + "/" + N + "/x", [f(W_LINUX, "/" + "home" + "/" + N + "/")])
# --- still reported: the name is part of a longer hostname / not complete ----------------------------------------------------
case("INV-corp-prefixed", "corp." + N, [f(MD, N)], [len("corp.")])
case("INV-dash-prefixed-host", "my-" + N, [f(MD, "my-" + N)], [0])
case("INV-dash-before", "-" + N, [f(MD, N)], [1])
case("INV-dot-before", "." + N, [f(MD, N)], [1])
case("INV-digit-before-longer-match", "0" + N, [f(MD, "0" + N)], [0])
case("INV-letter-before-longer-match", "a" + N, [f(MD, "a" + N)], [0])
case("INV-dot-after-end", N + ".", [f(MD, N)], [0])
case("INV-dot-after-example", N + ".example", [f(MD, N)], [0])
case("INV-dot-after-local", N + ".local", [f(MD, N)], [0])
case("INV-dash-after", N + "-x", [f(MD, N)], [0])
case("INV-dash-after-end", N + "-", [f(MD, N)], [0])
for _i, _m in enumerate(MARKS):
    case(f"INV-mark{_i}-before", _m + N, [f(MD, N)], [1])
    case(f"INV-mark{_i}-after", N + _m, [f(MD, N)], [0])
    case(f"INV-mark{_i}-both-sides", _m + N + _m, [f(MD, N)], [1])
case("INV-other-host", O, [f(MD, O)])
case("INV-other-host-quoted", S.OTHER_LINE, [f(MD, O)])
case("INV-other-host-twice", O + " " + O, [f(MD, O), f(MD, O)], [0, len(O + " ")])
case("INV-home-path", S.HOME_PATH, [f(W_HOME, "/" + "Users" + "/jdoe123/")])
case("INV-hf-token", S.HF, [f("Hugging Face token", S.HF)])
case("INV-dash-users-name-user", "-" + "Users" + "-" + N + "-x", [f(W_DASH, "-" + "Users" + "-" + N + "-"), f(MD, N)], None)
case("INV-marker-line-exempts-everything", S.VEC + " # " + S.MARKER, [])
case("INV-marker-line-hides-other-host", O + " " + S.MARKER, [])
case("INV-marker-line-hides-token", S.HF + " " + S.MARKER, [])
# --- never matched by the baseline pattern (so never reported) ---------------------------------------------------------------
case("INV-underscore-after", N + "_x", [])
case("INV-underscore-before", "_" + N, [])
case("INV-letter-glued-after", N + "é", [])
case("INV-letter-glued-before", "é" + N, [])
case("INV-greek-before", "Ω" + N, [])
case("INV-cjk-after", N + "中", [])
case("INV-arabic-digit-after", N + "٣", [])
case("INV-arabic-digit-before", "٣" + N, [])
case("INV-ascii-digit-after", N + "9", [])
case("INV-locals", N + "s", [])
case("INV-localhost", N + "host", [])
case("INV-dash-D-define", "-D" + N, [])
case("INV-real-control-line", S.CTRL_LINE, [])
case("INV-uppercase-first", "Exercism.local", [])
case("INV-uppercase-all", N.upper(), [])
case("INV-uppercase-tld", "exercism.LOCAL", [])

IDS = [c[0] for c in CASES]


def _want(expected):
    return [(why, match) for why, match in expected]


# ------------------------------------------------------------------------------------------------ entry points
@pytest.mark.parametrize("cid,text,expected,starts", CASES, ids=IDS)
def test_violations_entry_point(cid, text, expected, starts):
    """v2.2: the whole-file `violations` is UNCHANGED — exactly the baseline's findings (the exempt name still reported here, for the
    harvest gate). Where the case holds no exempt occurrence (`INV-`), the hand-stated expectation must hold as well. [INV]"""
    got = S.candidate().violations(text, path="p.txt", line=7)
    assert S.keys(got) == S.keys(S.baseline().violations(text, path="p.txt", line=7)), got
    if cid.startswith("INV-"):
        assert [(v.why, v.match) for v in got] == _want(expected), got
    assert all((v.path, v.line) == ("p.txt", 7) for v in got)


@pytest.mark.parametrize("cid,text,expected,starts", CASES, ids=IDS)
def test_violation_spans_entry_point(cid, text, expected, starts):
    """v2.2: `violation_spans` is UNCHANGED too — finding for finding and span for span the baseline's. [INV]"""
    got = S.candidate().violation_spans(text, path="p.txt", line=7)
    assert S.span_keys(got) == S.span_keys(S.baseline().violation_spans(text, path="p.txt", line=7)), got
    for v, s, e in got:
        assert text[s:e] == v.match, (v, s, e)
    if cid.startswith("INV-"):
        assert [(v.why, v.match) for v, _, _ in got] == _want(expected), got
        if starts is not None:
            assert [s for _, s, _ in got] == starts, got


@pytest.mark.parametrize("cid,text,expected,starts", CASES, ids=IDS)
def test_diff_violations_entry_point(cid, text, expected, starts):
    got = S.candidate().diff_violations(S.diff_of("p.txt", ["first", text, "last"], start=5))
    assert S.keys(got) == [("p.txt", 6, why, match) for why, match in expected], got


@pytest.fixture(scope="module")
def staged_cases(tmp_path_factory):
    repo = S.GitRepo(tmp_path_factory.mktemp("s31_main") / "r")
    for i, (_cid, text, _e, _s) in enumerate(CASES):
        repo.stage(f"c/c{i:03d}.txt", text + "\n")
    code, err = repo.run_main(S.candidate())
    return code, S.parse_main_stderr(err), err


@pytest.mark.parametrize("i", range(len(CASES)), ids=IDS)
def test_hook_main_over_a_staged_diff(staged_cases, i):
    """The hook's own entry point over the staged diff of a real temp repository: the case's file reports exactly the expected findings
    at line 1 (the overall exit code is checked once, below)."""
    _code, parsed, err = staged_cases
    _cid, _text, expected, _starts = CASES[i]
    assert parsed.get(f"c/c{i:03d}.txt", []) == [(1, why, match) for why, match in expected], err[:800]


def test_hook_main_exit_code_follows_the_findings(staged_cases):
    """Exit 1 exactly when some staged line carries a finding (the table has both kinds)."""
    code, parsed, err = staged_cases
    assert code == (1 if any(c[2] for c in CASES) else 0)
    assert sum(len(v) for v in parsed.values()) == sum(len(c[2]) for c in CASES), err[:800]


def test_hook_main_exit_zero_when_only_the_exempt_name(tmp_path):
    """[FIX] a staged diff carrying only the exempt name: exit 0, no output."""
    repo = S.GitRepo(tmp_path / "r")
    repo.stage("benchmark/results/x/run/positives.json", "{\n" + S.VEC_LINE + "\n" + S.CTRL_LINE + "\n}\n")
    assert repo.run_main(S.candidate()) == (0, "")


# ------------------------------------------------------------------------------------------------ line numbers and separators
def test_line_numbers_and_spans_in_a_multiline_text():
    """[FIX] In a staged diff the reported lines keep their real numbers around exempt lines. v2.2: the whole-file `violations` /
    `violation_spans` still report the vector lines, exactly as the baseline."""
    lines = ["a", S.VEC_LINE, S.OTHER_LINE, S.VEC_LINE, "b " + S.HOME_PATH]
    text = "\n".join(lines)
    c, b = S.candidate(), S.baseline()
    home = "/" + "Users" + "/jdoe123/"
    want = [("p", 12, MD, O), ("p", 14, W_HOME, home)]
    assert S.keys(c.diff_violations(S.diff_of("p", lines, start=10))) == want
    whole = [("p", 11, MD, N), ("p", 12, MD, O), ("p", 13, MD, N), ("p", 14, W_HOME, home)]
    assert S.keys(c.violations(text, path="p", line=10)) == S.keys(b.violations(text, path="p", line=10))
    assert sorted(S.keys(c.violations(text, path="p", line=10))) == sorted(whole)
    spans = c.violation_spans(text, path="p", line=10)
    assert S.span_keys(spans) == S.span_keys(b.violation_spans(text, path="p", line=10))
    assert all(text[s:e] == v.match for v, s, e in spans)


@pytest.mark.parametrize("sep", ["\n", "\r\n", "\r", "\x0b", "\x0c", "\x1c", "\x85", " ", " "])
def test_line_separators_are_boundaries_and_keep_line_numbers(sep):
    """[INV] v2.2: the whole-file scan is unchanged by any line separator — the baseline's findings, lines and spans exactly (the
    name's two lines and the real host's line, in baseline order)."""
    text = N + sep + O + sep + N
    c, b = S.candidate(), S.baseline()
    got = c.violation_spans(text, path="p", line=3)
    assert S.span_keys(got) == S.span_keys(b.violation_spans(text, path="p", line=3)), got
    assert sorted((v.line, s) for v, s, _ in got) == [(3, 0), (4, len(N + sep)), (5, len(N + sep + O + sep))]
    assert S.keys(c.violations(text, path="p", line=3)) == S.keys(b.violations(text, path="p", line=3))


def test_fix_name_at_line_edges_of_a_staged_diff_is_exempt_and_the_host_between_is_not():
    """[FIX] the separator cases in diff form: the name on the first and last added lines (start / end of the scanned line), a real
    host between them keeps its real line number; CRLF-ended and LF-ended diffs alike."""
    for eol in ("\n", "\r\n"):
        diff = S.diff_of("p", [N, O, N], start=3).replace("\n", eol)
        assert S.keys(S.candidate().diff_violations(diff)) == [("p", 4, MD, O)], repr(eol)


@pytest.mark.parametrize("sep", ["\n", "\r\n", "\r", "\x0b", "\x0c", "\x1c", "\x85", " ", " "])
def test_name_at_a_line_separator_edge_is_exempt_and_longer_hostname_is_not(sep):
    """[INV] v2.2: whole-file scan unchanged at line-separator edges — still the baseline's findings exactly."""
    c, b = S.candidate(), S.baseline()
    for text in (N + sep, sep + N, N + sep + "corp." + N):
        assert S.span_keys(c.violation_spans(text)) == S.span_keys(b.violation_spans(text)), repr(text)
    assert len(c.violations(N + sep)) == 1
