"""PII checker for ADDED lines of a staged diff — the repo is PUBLIC.

WHY THIS EXISTS, concretely. AGENTS.md forbids absolute home paths, usernames, hostnames and
tokens in committed content, and says to "sanity-check the staged diff before every commit".
That was carried by the author, and it failed: 11 tracked provenance manifests under
`benchmark/results/` reached the public remote with a real username in their `hf_path`, imported
in bulk with 286 other result files where no one reads every line. The naming hook that already
scans the staged diff was not looking for this. Now something is.

SCOPE, and what is deliberately NOT checked. A hook that blocks commits must have a near-zero
false-positive rate or it gets bypassed, so this checks only patterns that are unambiguous:

  * absolute home paths — `/Users/<name>/`, `/home/<name>/`. The placeholder vocabulary
    (`$HOME`, `$STACK_REPO`, `$REMOTE_REPO`, `remoteuser`, …) is allowed by name.
  * dash-flattened absolute home paths — `-Users-<name>-`, `-home-<name>-`. Tools like dsh turn
    an absolute path into a filename/session-log id by replacing every `/` with `-`; same
    username whitelist. An ordinary hyphenated word that happens to fit the shape (`-home-page-`)
    is accepted residual risk, same as the slash form already accepts `/home/page/` — use
    `allow-pii-pattern` for a genuine false positive.
  * secret-shaped tokens — `hf_…`, `sk-…`, `ghp_…`, `AKIA…`.
  * mDNS hostnames — `<host>.local`.

EMAILS ARE NOT CHECKED, on purpose. The benchmark corpus is full of them: IFEval and BFCL items
embed fake addresses in prompts (`alex.chen@email.com`, `firstname.lastname@gmail.com`), and the
committed result rows quote those prompts verbatim. A blocking email rule would flag hundreds of
legitimate data lines, and the first thing a blocked author does to a noisy hook is delete it.
Real addresses in prose remain the author's responsibility, as they were.

Like `bench.modelnames`, this raises the floor rather than implementing the rule.
"""
from __future__ import annotations

import fnmatch
import functools
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# A line whose PURPOSE is to document or test these patterns must be able to contain them.
ALLOW_MARKER = "allow-pii-pattern"

# This module and its test necessarily carry example PII; exempting by path beats inline markers.
EXEMPT_PATHS = (
    "benchmark/bench/piicheck.py",
    "benchmark/bench/tests/test_pii_check.py",
    # M54: THUDM/AgentBench os-std task descriptions are GUEST-OS Linux sysadmin scenarios quoted
    # verbatim from upstream (Apache-2.0) — "/home/user1/", "/home/student/", etc. name fictional
    # accounts INSIDE the task's docker sandbox, never a path on this (or any real) host. One
    # vendored jsonl with no per-line comment syntax available; same class as the BFCL/IFEval
    # corpus exemptions above (`datasets`, fake emails) — exempt the file, not the pattern.
    "benchmark/corpora/agentbench_os_v1.jsonl",
)

# The sanctioned placeholder vocabulary. A path segment from this set is a template, not a person:
# `config.example.sh` ships `/home/remoteuser/...` on purpose, and the scrubbed manifests read
# `$HOME/models/...`. Shell-variable forms never match the path patterns below at all (they do not
# start with /Users or /home); this list covers the LITERAL placeholder usernames.
PLACEHOLDER_USERS = frozenset({"remoteuser", "user", "username", "youruser", "me", "REDACTED",
                               # BFCL corpus fiction (/user/home/datasets/…), quoted verbatim in
                               # committed result rows — a dataset directory, not a person.
                               "datasets"})

# `.local` names that are not hosts. Each is exempt only standing alone as a complete hostname (see
# `_is_exempt_local_name`), only in `commit_violations` / `diff_violations`; `violations` still reports it.
#   * `exercism.local` (S30-P12): an Exercism exercise file name, listed by the tg2 carrier's allowed-command
#     test vector.
#   * `self.local` (S34-P7): a Python attribute (`self.local = local`, from `unittest.mock`) in a recorded tool
#     output on the `evidence` branch; scrubbing it would falsify the recording.
# Residual: a real mDNS host of either name, standing alone, would pass.
#   * `threading.local` (L40): the Python stdlib class (`threading.local()`), in the M87 stage 1 corpus (mlx-vlm source).
EXEMPT_LOCAL_NAMES = frozenset({"exercism.local", "self.local", "threading.local"})
# Exact attribute chains through a `.local` name (L40: `self.local.submit(` and `self.local.wait(` in the M87 corpus): exempt only as that complete
# token standing alone; a longer chain (`self.local.submitter.local`) or any other host stays flagged.
EXEMPT_LOCAL_TOKENS = frozenset({"self.local.submit", "self.local.wait"})
_MDNS_WHY = "mDNS hostname"

# A line whose PURPOSE is this check's own pattern name, kept separate from the `why` string a
# reader sees — used ONLY to selectively suppress the `/home/` pattern (and no other) in the
# narrow set of files matched by `_GUEST_OS_HOME_EXEMPT_GLOBS` below.
_HOME_PATH_WHY = "absolute home path with a username (/home/)"

_PATTERNS: tuple[tuple[str, str], ...] = (
    # Split from a single `(?:Users|home)` alternation (pre-17th-round) so `/home/` can be
    # exempted PATH-SCOPED without also exempting `/Users/` in the same files — see
    # `_GUEST_OS_HOME_EXEMPT_GLOBS`. The username is captured so the message can name what leaked.
    (r"/Users/([A-Za-z0-9_][A-Za-z0-9_.-]*)/", "absolute home path with a username"),
    (r"/home/([A-Za-z0-9_][A-Za-z0-9_.-]*)/", _HOME_PATH_WHY),
    # The flattened form uses `-` as the (former) path separator, so the username capture must
    # stop at the next `-` rather than allowing one through, unlike the slash form above.
    (r"-(?:Users|home)-([A-Za-z0-9_.]+)-", "dash-flattened absolute home path with a username"),
    (r"\bhf_[A-Za-z0-9]{20,}", "Hugging Face token"),
    (r"\bsk-[A-Za-z0-9_-]{20,}", "API key"),
    (r"\bghp_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"\bAKIA[A-Z0-9]{16}\b", "AWS access key id"),
    (r"\b[a-z0-9][a-z0-9-]{2,}\.local\b", _MDNS_WHY),
)
_COMPILED = tuple((re.compile(p), why) for p, why in _PATTERNS)

# 17th cold review round: AgentBench os-std RESULT/compare artifacts (model answers and tool
# output from a Linux guest-OS sandbox, THUDM/AgentBench corpus, Apache-2.0) quote the SAME
# fictional `/home/<name>/` guest accounts as the corpus itself (e.g. `/home/user1/`,
# `/home/jack/`) — never a path on this or any real host. Unlike `EXEMPT_PATHS` (a WHOLE-FILE
# exemption, right for the corpus's own one-row-per-line jsonl with no comment syntax), these
# files are expected to otherwise carry genuine content worth checking — a REAL `/Users/<name>`
# path leaking into a transcript must still be flagged — so only the `/home/` pattern is
# suppressed here, by path glob, never the whole file.
_GUEST_OS_HOME_EXEMPT_GLOBS = (
    "benchmark/results/*/agentbench_os*.jsonl",
    "benchmark/results/agentbench_os_compare*.md",
    "benchmark/results/agentbench_os_compare*.json",
)


# S24-P17 / C349: MODEL OUTPUT harvested by the benchmark as result rows quotes
# model-written `/home/<name>/` paths (e.g. a code answer that `cd`s into a made-up Linux home). Both boxes are macOS: a real
# home path here is `/Users/<name>/`, which stays enforced, as do the dash-flattened forms, tokens and hostnames. Only the
# `/home/` pattern is suppressed, and only on these exact path forms (anchored regexes, path components bounded):
#   * a per-model / judge row file: `benchmark/results/<dir>/<name>.jsonl` (depth 2 only; receipts, watch journals and logs
#     live deeper or are not `.jsonl`);
#   * a P426 Wave 2 row, published (`benchmark/results/{p426,m76}/wave2…/<attempt>/<session>/<stem>.jsonl`) or as the
#     harvest's leg-relative source (`leg:<session>/<stem>.jsonl`), stem `<model>.<session>.opencode_<lang>.L<n>.<phase>.a<n>`;
# Transcripts and final trees are evidence, gated by `p426_secrets` and the scrub, not by this check (verify round 2: an
# unanchored component exemption would have reached any same-named directory); none is exempt here.
_W2_SESSION = r"(?:pilot|reload|makeup|s[0-9]+)"
_W2_STEM = r"[^/]+\.opencode_[a-z0-9]+\.L[0-9]+\.[a-z]+\.a[0-9]+\.jsonl"
_MODEL_OUTPUT_HOME_EXEMPT_RES = tuple(re.compile(r) for r in (
    r"^benchmark/results/[^/]+/[^/]+\.jsonl$",
    rf"^benchmark/results/(?:p426|m76)/wave2[^/]*/[^/]+/{_W2_SESSION}/{_W2_STEM}$",
    rf"^leg:{_W2_SESSION}/{_W2_STEM}$",
))


# S26-P16c: a frozen panel packet (the verbatim answers a judge sees), the writer's anchored layout only. S32-P5 constraint 13: the
# same shape under every run identity's panel namespace (`m76/panel/`, `m76/panel.st4/`, `m76/panel.st4p2/`), read on first use
# from `m76_panel_ns.json` beside this file, the one table the identity descriptor (`p426_plan.PANEL_NS`) also reads (no repo
# import: the hook runs as `python -I piicheck.py`).
@functools.lru_cache(maxsize=None)
def _panel_packet_re() -> re.Pattern:
    table = json.loads(Path(__file__).with_name("m76_panel_ns.json").read_text(encoding="utf-8"))
    alt = "|".join(re.escape(p) for p in sorted({f"benchmark/results/m76/{ns}" for ns in table.values()}))
    aa = r"benchmark/results/m76/panel\.aa/(?:AA-A7-[xv]-s(?:1s2|2s3)|AA-A8-[xv]-s1s2)"   # S35-P9: the A/A panel's six members
    return re.compile(
        rf"^(?:benchmark/results/p426/panel|(?:{alt})/A[0-9](?:-s[0-9])?|{aa})/[A-Za-z0-9:._-]+/batch[0-9]{{2,}}/p[0-9]{{4,}}\.md$")


def _is_guest_os_home_exempt(path: str) -> bool:
    return (any(fnmatch.fnmatchcase(path, g) for g in _GUEST_OS_HOME_EXEMPT_GLOBS)
            or any(rx.search(path) for rx in _MODEL_OUTPUT_HOME_EXEMPT_RES)
            or bool(_panel_packet_re().search(path)))


def _hostname_continues(ch: str) -> bool:
    """True if `ch`, adjacent to a match, would make it part of a longer hostname-like token."""
    return ch in ".-_" or unicodedata.category(ch)[0] in "LM" or unicodedata.category(ch) == "Nd"


# S34-P7: neighbours that also deny an exempt name standing alone — a backslash (a JSON / string escape such as
# backslash-u-002e, which may encode a continuing `.`), `%` (percent-encoding, e.g. %2e), the IDNA full stop variants
# (U+3002, U+FF0E, U+FF61) and the dot look-alikes U+2024, U+FE52 (r1, r2). Unicode format characters (Cf) also deny it.
# Holds only neighbours that `_hostname_continues` does not already cover.
_EXEMPT_NAME_BREAKERS = frozenset({chr(0x5C), chr(0x25), chr(0x3002), chr(0xFF0E), chr(0xFF61), chr(0x2024), chr(0xFE52)})


def _denies_standalone(ch: str) -> bool:
    return _hostname_continues(ch) or ch in _EXEMPT_NAME_BREAKERS or unicodedata.category(ch) == "Cf"


def _is_exempt_local_name(s: str, start: int, end: int) -> bool:
    """True if `s[start:end]` is an `EXEMPT_LOCAL_NAMES` name standing alone in `s` as a complete hostname."""
    tok_end = end
    while tok_end < len(s) and (s[tok_end].isalnum() or s[tok_end] in "._"):
        tok_end += 1
    if s[start:tok_end] in EXEMPT_LOCAL_TOKENS:
        return not ((start > 0 and _denies_standalone(s[start - 1]))
                    or (tok_end < len(s) and _denies_standalone(s[tok_end])))
    if s[start:end] not in EXEMPT_LOCAL_NAMES:
        return False
    return not ((start > 0 and _denies_standalone(s[start - 1]))
                or (end < len(s) and _denies_standalone(s[end])))


def is_exempt(path: str) -> bool:
    """True for a file whose PURPOSE is to define or test these patterns. Callers that scan whole
    files (the corpus regression test) must consult this, exactly as `diff_violations` does —
    otherwise this module and its test flag themselves."""
    return path.endswith(EXEMPT_PATHS)


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    why: str
    match: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.why} — {self.match}"


def violation_spans(text: str, *, path: str = "<text>", line: int = 0) -> list[tuple[Violation, int, int]]:
    """`violations`, each with the [start, end) span of its match in `text`."""
    out: list[tuple[Violation, int, int]] = []
    home_exempt = _is_guest_os_home_exempt(path)
    lines = text.splitlines() or [text]
    starts, pos = [], 0
    for kept in text.splitlines(keepends=True) or [text]:
        starts.append(pos)
        pos += len(kept)
    for offset, (raw, base) in enumerate(zip(lines, starts)):
        if ALLOW_MARKER in raw:
            continue
        for rx, why in _COMPILED:
            if home_exempt and why == _HOME_PATH_WHY:
                continue
            for m in rx.finditer(raw):
                if m.groups() and m.group(1) in PLACEHOLDER_USERS:
                    continue
                out.append((Violation(path, line + offset, why, m.group(0)), base + m.start(), base + m.end()))
    return out


def violations(text: str, *, path: str = "<text>", line: int = 0) -> list[Violation]:
    """PII findings in `text`. `line` is the number of its FIRST line (0 for a bare string)."""
    return [v for v, _, _ in violation_spans(text, path=path, line=line)]


def commit_violations(text: str, *, path: str = "<text>", line: int = 0) -> list[Violation]:
    """What the commit-time scan reports for committed `text`: `violations` less each mDNS match that is an
    `EXEMPT_LOCAL_NAMES` name standing alone as a complete hostname (S30-P12, S34-P7). One definition for the commit hook
    (`diff_violations`, per added line) and the repository-wide regression over committed files."""
    return [v for v, start, end in violation_spans(text, path=path, line=line)
            if not (v.why == _MDNS_WHY and _is_exempt_local_name(text, start, end))]


def diff_violations(diff: str) -> list[Violation]:
    """Findings on ADDED lines of a unified diff, at their NEW-file line number.

    Only `+` content is scanned. A commit that REMOVES a leak must never be blocked — otherwise
    the scrub commit is itself unmergeable. `+++` headers begin with `+` but are not content.

    S30-P12: unlike `violations`, an mDNS match that is an `EXEMPT_LOCAL_NAMES` name standing alone
    as a complete hostname on the added line is not reported (`commit_violations`).
    """
    out: list[Violation] = []
    path, new_line = "<unknown>", 0
    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:].strip()
            continue
        if raw.startswith(("--- ", "+++ ", "diff --git", "index ", "similarity ", "rename ",
                           "new file", "deleted file", "old mode", "new mode", "Binary ")):
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_line = int(m.group(1)) if m else 0
            continue
        if raw.startswith("+"):
            if not is_exempt(path):
                out.extend(commit_violations(raw[1:], path=path, line=new_line))
            new_line += 1
        elif raw.startswith("-"):
            continue
        else:
            new_line += 1
    return out


def _main(argv: list[str]) -> int:
    import subprocess
    import sys

    diff = subprocess.run(["git", "diff", "--cached", "--unified=0"],
                          capture_output=True, text=True).stdout
    found = diff_violations(diff)
    if not found:
        return 0
    print(f"\nAGENTS.md: the repo is PUBLIC — no absolute home paths, usernames, hostnames or "
          f"tokens. {len(found)} in staged changes:\n", file=sys.stderr)
    for v in found:
        print(f"  {v}", file=sys.stderr)
    print("\nUse a placeholder ($HOME, $STACK_REPO, $REMOTE_REPO, $REMOTE_HOST, $REMOTE_HOME) or a "
          f"relative path. A line that must SHOW a pattern may carry '{ALLOW_MARKER}'. "
          f"Bypass once: git commit --no-verify\n", file=sys.stderr)
    return 1


if __name__ == "__main__":
    import sys
    raise SystemExit(_main(sys.argv[1:]))
