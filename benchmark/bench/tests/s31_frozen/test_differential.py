"""S30-P12 v2.2 acceptance 3: the differential invariant. Over generated inputs (seeded, deterministic) the candidate's `diff_violations`
(and the hook's `_main`) findings equal the baseline's (`piicheck.py` at the recorded baseline commit, read from git) minus EXACTLY the mDNS
findings the specification's rule exempts; `violations` / `violation_spans` equal the baseline's exactly (the harvest gate's whole-file scan).

Two independent checks per diff input:
  * equality with the ORACLE (the baseline's own code, its `diff_violations` filtered by the rule restated from the spec in `s31_support`);
  * a rule-free bound: nothing is added to the baseline's findings, and everything the baseline reports that the candidate drops is an
    mDNS match of the exempt name (the threat: a real host, home path or token committed through the exemption).

Classes: [FIX] the candidate equals the oracle, which exempts the name in diffs — fails on the baseline by design; [INV] passes on the
baseline (whole-file scans unchanged; the instrument's known positives, the pinned baseline, non-vacuous generators).
The inputs mix the name in and out of boundary context, other `.local` names, home paths, dash-flattened home paths, tokens, Unicode,
marks, every line separator, CR / CRLF, combined-diff headers and exempt / guest-OS / model-output paths."""
from __future__ import annotations

import random
from collections import Counter

from bench.tests.s31_frozen import s31_support as S

N_TEXTS = 700
N_DIFFS = 500
N_FILES = 60
MARK = chr(0x301)
E_ACUTE = chr(0xE9)


def _assert_no_loss_no_gain(base_keys, cand_keys, what):
    b, c = Counter(base_keys), Counter(cand_keys)
    gained = c - b
    lost = b - c
    assert not gained, (what, "candidate reports something the baseline does not", list(gained)[:5])
    bad = [k for k in lost if not (k[2] == S.WHY_MDNS and k[3] == S.NAME)]
    assert not bad, (what, "candidate stops reporting something other than the exempt name", bad[:5])


# ------------------------------------------------------------------------------------------------ the instrument
def test_inv_oracle_is_a_known_positive_instrument():
    """[INV] the oracle's `diff_violations` exempts the standalone name (the baseline's does not) and nothing else on hand cases
    (spec acceptance 2); its whole-file functions ARE the baseline's (v2.2)."""
    b, o = S.baseline(), S.oracle()
    for text in (S.VEC, S.VEC_LINE, '"' + S.NAME + '"', S.NAME + ":8080"):
        assert len(b.diff_violations(S.diff_of("p", [text]))) == 1 and o.diff_violations(S.diff_of("p", [text])) == [], text
    for text in ("corp." + S.NAME, "my-" + S.NAME, "-" + S.NAME, S.NAME + ".example", S.NAME + "-x", S.NAME + MARK, MARK + S.NAME,
                 S.OTHER, S.HOME_PATH, S.HF, S.CTRL_LINE, S.NAME + "_x", E_ACUTE + S.NAME):
        d = S.diff_of("p", [text])
        assert S.keys(o.diff_violations(d)) == S.keys(b.diff_violations(d)), text
    for text in (S.VEC, "corp." + S.NAME, S.OTHER, S.NAME + "\n" + S.OTHER):
        assert S.span_keys(o.violation_spans(text)) == S.span_keys(b.violation_spans(text)), text
        assert S.keys(o.violations(text)) == S.keys(b.violations(text)), text


def test_inv_baseline_is_the_recorded_commit():
    """[INV] the loaded baseline is the module at the pinned commit (its mDNS rule matches the exempt name, no exemption constant)."""
    b = S.baseline()
    assert len(b.violations(S.VEC)) == 1
    assert not [n for n in dir(b) if isinstance(getattr(b, n), frozenset) and getattr(b, n) == frozenset({S.NAME})]


def test_inv_generators_exercise_both_sides_of_the_rule():
    """[INV] the seeded diffs are not vacuous: they contain exempted findings, not-exempted mDNS findings of the same name, other
    mDNS hosts, home paths, dash-flattened paths and every token class (counted on the baseline / oracle, never the candidate)."""
    rng = random.Random(S.SEED)
    b, o = S.baseline(), S.oracle()
    exempted, kept_name, classes = 0, 0, Counter()
    for _ in range(N_DIFFS):
        diff = S.gen_diff(rng)
        base, orc = Counter(S.keys(b.diff_violations(diff))), Counter(S.keys(o.diff_violations(diff)))
        exempted += sum((base - orc).values())
        kept_name += sum(n for k, n in orc.items() if k[3] == S.NAME)
        classes.update(k[2] for k in orc)
    assert exempted >= 100 and kept_name >= 100, (exempted, kept_name)
    for why in (S.WHY_MDNS, "absolute home path with a username", "dash-flattened absolute home path with a username",
                "Hugging Face token", "API key", "GitHub token", "AWS access key id"):
        assert classes[why] >= 10, (why, classes)


# ------------------------------------------------------------------------------------------------ whole-file scans: unchanged
def test_inv_context_grid_whole_file_scans_equal_the_baseline():
    """[INV] v2.2: every (left, right) pair of boundary contexts around the name, in the middle of a line and on its own, with the
    name's neighbours and a home path: `violations` and `violation_spans` (spans included) equal the baseline's exactly."""
    c, b = S.candidate(), S.baseline()
    bad = []
    for left in S.LEFT_RIGHT_CTX:
        for right in S.LEFT_RIGHT_CTX:
            for text in (left + S.NAME + right, "ls " + left + S.NAME + right + " x", S.OTHER + left + S.NAME + right + S.HOME_PATH):
                got = S.span_keys(c.violation_spans(text, path="p", line=2))
                want = S.span_keys(b.violation_spans(text, path="p", line=2))
                if got != want or S.keys(c.violations(text, path="p", line=2)) != S.keys(b.violations(text, path="p", line=2)):
                    bad.append((text, got, want))
    assert not bad, (len(bad), bad[:3])


def test_inv_random_texts_whole_file_scans_equal_the_baseline():
    """[INV] v2.2: seeded random texts (the name in and out of context, other hosts, secrets, Unicode, every separator, the allow
    marker), random `path` and `line`: `violations` and `violation_spans` equal the baseline's exactly (so the harvest gate's
    S30-P10 filter sees what it saw)."""
    rng = random.Random(S.SEED + 1)
    c, b = S.candidate(), S.baseline()
    paths = S.DIFF_PATHS + ["<text>"]
    bad = []
    for _ in range(N_TEXTS):
        text, path, line = S.gen_text(rng), rng.choice(paths), rng.randint(0, 50)
        if (S.span_keys(c.violation_spans(text, path=path, line=line)) != S.span_keys(b.violation_spans(text, path=path, line=line))
                or S.keys(c.violations(text, path=path, line=line)) != S.keys(b.violations(text, path=path, line=line))):
            bad.append((text, path, line))
    assert not bad, (len(bad), bad[:3])


# ------------------------------------------------------------------------------------------------ diff_violations: the rule
def test_fix_context_grid_matches_the_oracle_for_diff_violations():
    """[FIX] every (left, right) pair of boundary contexts as added lines of a staged diff (the line's boundary is the line without
    its leading `+`), alone and in the middle of a line, with neighbours: `diff_violations` equals the oracle's finding for finding."""
    c, o, b = S.candidate(), S.oracle(), S.baseline()
    sep = "\r\n\x0b\x0c\x1c\x85" + chr(0x2028) + chr(0x2029)
    pairs = [(left, right) for left in S.LEFT_RIGHT_CTX for right in S.LEFT_RIGHT_CTX if not any(ch in left + right for ch in sep)]
    lines = []
    for left, right in pairs:
        lines += [left + S.NAME + right, "ls " + left + S.NAME + right + " x", S.OTHER + left + S.NAME + right + S.HOME_PATH]
    diff = S.diff_of("p.txt", lines)
    assert S.keys(c.diff_violations(diff)) == S.keys(o.diff_violations(diff))
    _assert_no_loss_no_gain(S.keys(b.diff_violations(diff)), S.keys(c.diff_violations(diff)), "grid diff")
    for ln in lines[::3]:
        d1 = S.diff_of("q/r.txt", ["pre", ln, "post"], start=9)
        assert S.keys(c.diff_violations(d1)) == S.keys(o.diff_violations(d1)), ln


def test_fix_random_staged_diffs_match_the_oracle():
    """[FIX] seeded random diffs (headers, hunks, combined-diff headers, form feed / lone CR / CRLF in lines and headers, context and
    removed lines, exempt and model-output paths): `diff_violations` equals the oracle's finding for finding, line number for line number."""
    rng = random.Random(S.SEED + 2)
    c, o, b = S.candidate(), S.oracle(), S.baseline()
    bad = []
    for _ in range(N_DIFFS):
        diff = S.gen_diff(rng)
        got = S.keys(c.diff_violations(diff))
        if got != S.keys(o.diff_violations(diff)):
            bad.append(diff)
        _assert_no_loss_no_gain(S.keys(b.diff_violations(diff)), got, diff)
    assert not bad, (len(bad), bad[:2])


def test_fix_random_texts_as_added_lines_match_the_oracle():
    """[FIX] the random texts of the whole-file test, each line added in a staged diff of a random path: `diff_violations` equals the
    oracle's (line numbering and path-scoped exemptions included)."""
    rng = random.Random(S.SEED + 4)
    c, o, b = S.candidate(), S.oracle(), S.baseline()
    bad = []
    for _ in range(N_TEXTS):
        lines = [S.gen_line(rng) for _ in range(rng.randint(1, 5))]
        diff = S.diff_of(rng.choice(S.DIFF_PATHS[:-1]), lines, start=rng.randint(1, 30))
        got = S.keys(c.diff_violations(diff))
        if got != S.keys(o.diff_violations(diff)):
            bad.append(diff)
        _assert_no_loss_no_gain(S.keys(b.diff_violations(diff)), got, diff)
    assert not bad, (len(bad), bad[:2])


def test_fix_removed_and_context_lines_are_still_never_scanned():
    """[FIX] only added lines count: the name next to a real host on removed / context lines changes nothing, and the parser's line
    numbering is the baseline's."""
    d = ("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -3,3 +3,3 @@\n-" + S.OTHER + "\n " + S.OTHER + "\n+" + S.NAME + "\n+" + S.OTHER + "\n")
    assert S.keys(S.candidate().diff_violations(d)) == S.keys(S.oracle().diff_violations(d)) == [("x", 5, S.WHY_MDNS, S.OTHER)]


# ------------------------------------------------------------------------------------------------ the hook's entry point
def test_fix_random_staged_files_hook_output_equals_the_oracle_hook(tmp_path):
    """[FIX] the hook's `_main` over ONE staged diff of many generated files (every separator, CR / CRLF, Unicode, exempt paths):
    exit code and the whole stderr equal those of the oracle's `_main` run over the same staged diff; and nothing is gained / lost
    beyond the exempt name relative to the baseline's own `_main`."""
    rng = random.Random(S.SEED + 3)
    repo = S.GitRepo(tmp_path / "r")
    fixed = [p for p in S.DIFF_PATHS if " " not in p]
    for i in range(N_FILES):
        path = fixed[i] if i < len(fixed) else f"g/{i:03d}.txt"
        repo.stage(path, S.gen_text(rng).encode("utf-8"))
    cand = repo.run_main(S.candidate())
    orc = repo.run_main(S.oracle())
    base = repo.run_main(S.baseline())
    assert cand == orc, (cand[0], orc[0], cand[1][:600], orc[1][:600])
    b = S.parse_main_stderr(base[1])
    c = S.parse_main_stderr(cand[1])
    assert base[0] == 1                       # the generated files carry findings: the instrument is not silent
    bk = [(p, ln, why, m) for p, rows in b.items() for ln, why, m in rows]
    ck = [(p, ln, why, m) for p, rows in c.items() for ln, why, m in rows]
    _assert_no_loss_no_gain(bk, ck, "main")


def test_fix_hook_prints_nothing_and_exits_zero_when_every_finding_is_exempt(tmp_path):
    """[FIX] when the oracle (and so the candidate) finds nothing in a staged diff the baseline refuses, the hook exits 0 and is silent."""
    repo = S.GitRepo(tmp_path / "r")
    repo.stage("a.txt", S.VEC_LINE + "\n" + '"' + S.NAME + '"\n' + S.NAME + ":1\n")
    assert repo.run_main(S.baseline())[0] == 1
    assert repo.run_main(S.candidate()) == (0, "")
