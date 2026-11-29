"""S31: the commit-time PII rule has ONE definition (`piicheck.commit_violations`), used by the commit hook's `diff_violations`
and by the repository-wide regression (`test_pii_check.test_the_committed_corpus_is_clean`), so the two cannot drift apart."""
import random

from bench import piicheck

NAME = "exercism" + ".local"          # the exempt Exercism file-name vector, built by concatenation
HOST = "my-" + "laptop" + ".local"


def _diff(lines, path="benchmark/results/x/y.json"):
    body = "".join(f"+{t}\n" for t in lines)
    return f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}"


def test_commit_violations_exempts_the_exact_name_and_keeps_everything_else():
    text = f'"ls {NAME}": "allow",\n"host": "{HOST}",\ncorp.{NAME}\n'
    got = [(v.line, v.match) for v in piicheck.commit_violations(text, path="f.json", line=1)]
    assert got == [(2, HOST), (3, NAME)]
    assert [(v.line, v.match) for v in piicheck.violations(text, path="f.json", line=1)] == [(1, NAME), (2, HOST), (3, NAME)]


def test_diff_violations_equals_commit_violations_per_added_line():
    rng = random.Random(3101)
    parts = [NAME, f"corp.{NAME}", f"-{NAME}", f"{NAME}.x", HOST, "/Users/" + "someone" + "/x", " ", '"', ":", "́", "a", "."]   # no line separators: the diff parser splits on them (baseline, unchanged)
    for _ in range(400):
        lines = ["".join(rng.choice(parts) for _ in range(rng.randint(1, 5))) for _ in range(rng.randint(1, 4))]
        want = []
        for i, t in enumerate(lines, start=1):
            want += piicheck.commit_violations(t, path="benchmark/results/x/y.json", line=i)
        assert piicheck.diff_violations(_diff(lines)) == want, lines


def test_commit_violations_over_a_whole_file_equals_its_lines():
    rng = random.Random(3102)
    parts = [NAME, f"corp.{NAME}", HOST, " ", "x", "\n", ".", "-"]
    for _ in range(300):
        text = "".join(rng.choice(parts) for _ in range(rng.randint(1, 12)))
        per_line = []
        for i, t in enumerate(text.split("\n")):
            per_line += piicheck.commit_violations(t, path="p", line=i)
        assert piicheck.commit_violations(text, path="p", line=0) == per_line, repr(text)


def test_commit_violations_differs_from_violations_only_by_the_standalone_name():
    """Independent of `commit_violations` itself (Sol cold read): every pattern stays reported; the only findings it may drop are
    mDNS matches whose text is the exempt name with neither neighbour a hostname character."""
    rng = random.Random(3103)
    parts = [NAME, f"corp.{NAME}", f"{NAME}-x", HOST, "/Users/" + "someone" + "/a", "/home/" + "someone" + "/a",
             "-Users-" + "someone" + "-", "hf_" + "A" * 24, "sk-" + "B" * 24, "ghp_" + "C" * 24, "AKIA" + "D" * 16,
             " ", '"', ":", "x", ".", "-", "́", "\n"]
    cont = set(".-_")
    for _ in range(500):
        text = "".join(rng.choice(parts) for _ in range(rng.randint(1, 10)))
        full = piicheck.violation_spans(text, path="p", line=0)
        kept = piicheck.commit_violations(text, path="p", line=0)
        import collections
        import unicodedata
        ok = lambda ch: not (ch in cont or ch.isalnum() or unicodedata.category(ch)[0] == "M")    # noqa: E731
        whole, part = collections.Counter(v for v, _, _ in full), collections.Counter(kept)
        assert not (part - whole), text                      # never a finding the full scan lacks
        for v, n in (whole - part).items():                  # each dropped value: an exempt, standalone name, at most as often
            standalone = sum(1 for w, s, e in full if w == v
                             and ok(text[s - 1] if s else " ") and ok(text[e] if e < len(text) else " "))
            assert v.why == "mDNS hostname" and v.match == NAME and n <= standalone, (text, v)
