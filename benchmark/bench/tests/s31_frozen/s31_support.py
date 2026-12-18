"""S30-P12 v2 frozen-test support: the commit-time PII hook exempts exactly one name, standing alone as a complete hostname.

Hermetic: no docker, no model server, no network. Every temp git repository lives under `tmp_path` with a hermetic git environment;
the live hooks of any repository are never installed or changed. Nothing here is a real name, host, path or token.

PII-shaped test data is BUILT by concatenation (`mdns(...)`, `HOME_PATH`, ...) so this package never carries a pattern the commit
hook would flag.

What it provides
  * `candidate`   the scanner under test (`bench.piicheck`, resolved at call time).
  * `baseline`    `piicheck.py` at the recorded baseline commit, loaded from git into a separate module.
  * `oracle`      the baseline whose `diff_violations` additionally drops exactly the mDNS findings the SPEC's rule exempts (v2.2: the rule
                  lives in `diff_violations` and the hook's `_main` only). The rule is restated here from the specification (not from
                  any implementation); the oracle's `diff_violations` / `_main` are the baseline's own code over that filtered scan, and
                  its `violations` / `violation_spans` ARE the baseline's. The candidate must equal the oracle everywhere.
  * generators    seeded, deterministic input shapes for the differential invariant.
  * `GitRepo`     a temp repository to stage content in and run the hook's `_main` over.

ASSUMPTIONS (spec silent): the rule's boundary is evaluated on the whole scanned string; this equals the per-line reading because every
line separator `str.splitlines` splits on is neither `.`, `-`, `_`, a letter, a mark nor a decimal digit."""
from __future__ import annotations

import contextlib
import io
import os
import random
import subprocess
import sys
import types
import unicodedata
from pathlib import Path

BASELINE_COMMIT = "ab202f84ff54af9d6f26950366261961b759964e"
SEED = 3_1_12
REPO_ROOT = Path(__file__).resolve().parents[4]
REFERENCE = REPO_ROOT / ".s31a-material" / "reference"
_HAVE_SCRATCH = (REFERENCE / "positives.json").is_file()      # S31: else the same run files as committed under benchmark/results

# the two real run records of the specification (criterion 1): directory, published path, positives.json sha256 prefix
RUN_A = (REFERENCE if _HAVE_SCRATCH else REPO_ROOT / "benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/run",
         "benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/run", "aaba61b2577e9dc9")
RUN_B = (REFERENCE / "c397" if _HAVE_SCRATCH else REPO_ROOT / "benchmark/results/m76/wave2.tg2/run",
         "benchmark/results/p426/wave2.tg2/run", "e80cc8a8f61c48f4")


# ------------------------------------------------------------------------------------------------ PII-shaped data, built not written
def mdns(name: str) -> str:
    return f"{name}.local"


NAME = mdns("exercism")                                  # the one exempt name
VEC = "ls " + NAME                                       # the real vector line's command (allowed-command test vector)
CTRL = "./gradlew test -D" + NAME + "=true"              # the real no-match control (no word boundary before the name)
VEC_LINE = '    "' + VEC + '": "allow",'                 # the real line, indentation included
CTRL_LINE = '    "' + CTRL + '": "allow",'
OTHER = mdns("my-laptop")                                # a real-shaped host: always reported
OTHER_LINE = '    "host": "' + OTHER + '"'
HOME_PATH = "/" + "Users" + "/" + "jdoe123" + "/work"
HOME_LINUX = "/" + "home" + "/" + "jdoe123" + "/work"
HOME_DASH = "-" + "Users" + "-" + "jdoe123" + "-" + "work"
HF = "hf" + "_" + "A" * 30
SK = "sk" + "-" + "b" * 30
GHP = "ghp" + "_" + "C" * 30
AKIA = "AKIA" + "D" * 16
MARKER = "allow-pii" + "-pattern"
WHY_MDNS = "mDNS hostname"

# ------------------------------------------------------------------------------------------------ the module under test and the baseline
_cache: dict[str, types.ModuleType] = {}


def candidate() -> types.ModuleType:
    from bench import piicheck
    return piicheck


def _baseline_source() -> str:
    r = subprocess.run(["git", "show", f"{BASELINE_COMMIT}:benchmark/bench/piicheck.py"], cwd=REPO_ROOT,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise LookupError(f"baseline commit {BASELINE_COMMIT} not readable from git: {r.stderr.strip()[:200]}")
    return r.stdout


def _load(modname: str, source: str, patch=None) -> types.ModuleType:
    mod = types.ModuleType(modname)
    mod.__file__ = f"<{modname}>"
    sys.modules[modname] = mod          # dataclasses resolve string annotations through sys.modules
    exec(compile(source, mod.__file__, "exec"), mod.__dict__)
    if patch:
        patch(mod)
    return mod


def baseline() -> types.ModuleType:
    if "baseline" not in _cache:
        _cache["baseline"] = _load("_s31_piicheck_baseline", _baseline_source())
    return _cache["baseline"]


# The spec's rule, restated: a character that makes the name part of a LONGER hostname (or word).
_JOINERS = ".-_"
# S34-P7 (C417, spec s34-pii-self-local v1.2): the exempt names, and the neighbours that also withhold the exemption (a backslash,
# `%`, the IDNA full stops, the dot look-alikes U+2024 / U+FE52, any Unicode format character). Test-only update (S34-P20).
NAMES = frozenset({NAME, mdns("self"), mdns("threading")})   # L40: `threading.local` (the M87 corpus) — test-only update
# L40: exact attribute chains through an exempt name, exempt only as that complete token standing alone.
TOKENS = frozenset({mdns("self") + ".submit", mdns("self") + ".wait"})
_BREAKERS = "\\%\u3002\uff0e\uff61\u2024\ufe52"


def _joins(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return ch in _JOINERS or cat[0] in "LM" or cat == "Nd" or ch in _BREAKERS or cat == "Cf"


def rule_exempts(scanned: str, start: int, end: int, why: str) -> bool:
    """The specification's rule on a match `scanned[start:end]` of class `why`."""
    if why != WHY_MDNS:
        return False
    tok_end = end
    while tok_end < len(scanned) and (scanned[tok_end].isalnum() or scanned[tok_end] in "._"):
        tok_end += 1
    if scanned[start:tok_end] in TOKENS:   # L40
        before = scanned[start - 1] if start > 0 else ""
        after = scanned[tok_end] if tok_end < len(scanned) else ""
        return not (before and _joins(before)) and not (after and _joins(after))
    if scanned[start:end] not in NAMES:
        return False
    before = scanned[start - 1] if start > 0 else ""
    after = scanned[end] if end < len(scanned) else ""
    return not (before and _joins(before)) and not (after and _joins(after))


def _patch_oracle(mod: types.ModuleType) -> None:
    """v2.2: the rule applies in `diff_violations` (and so `_main`) only. `violations` / `violation_spans` stay the baseline's own."""
    orig_spans, orig_diff = mod.violation_spans, mod.diff_violations

    def filtered_violations(text, *, path="<text>", line=0):
        return [v for v, s, e in orig_spans(text, path=path, line=line) if not rule_exempts(text, s, e, v.why)]

    def diff_violations(diff):
        saved = mod.violations
        mod.violations = filtered_violations          # the baseline's diff parser calls `violations` through the module globals
        try:
            return orig_diff(diff)
        finally:
            mod.violations = saved
    mod.diff_violations = diff_violations
    mod.EXEMPT_MDNS_NAMES = NAMES


def oracle() -> types.ModuleType:
    if "oracle" not in _cache:
        _cache["oracle"] = _load("_s31_piicheck_oracle", _baseline_source(), _patch_oracle)
    return _cache["oracle"]


# ------------------------------------------------------------------------------------------------ comparable findings
def key(v) -> tuple:
    return (v.path, v.line, v.why, v.match)


def keys(vs) -> list[tuple]:
    return [key(v) for v in vs]


def span_keys(spans) -> list[tuple]:
    return [(*key(v), s, e) for v, s, e in spans]


# ------------------------------------------------------------------------------------------------ diffs
def diff_of(path: str, lines: list[str], start: int = 1) -> str:
    """The unified diff (zero context) of a new file at `path`, as `git diff --cached --unified=0` writes it."""
    body = "".join(f"+{ln}\n" for ln in lines)
    return (f"diff --git a/{path} b/{path}\nnew file mode 100644\nindex 0000000..1111111\n--- /dev/null\n+++ b/{path}\n"
            f"@@ -0,0 +{start},{len(lines)} @@\n{body}")


# ------------------------------------------------------------------------------------------------ a temp repository and the hook's entry point
_GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class GitRepo:
    """A temp git repository (hermetic git environment, no hooks, no templates) whose staged content `_main` is run over."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self._git("init", "-q", "--template=")
        self._git("config", "core.autocrlf", "false")
        self._git("config", "core.hooksPath", os.devnull)

    def _git(self, *args: str) -> str:
        env = {**os.environ, **_GIT_ENV}
        r = subprocess.run(["git", *args], cwd=self.path, env=env, capture_output=True, text=True, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()[:300]}")
        return r.stdout

    def stage(self, relpath: str, data: bytes | str) -> None:
        p = self.path / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        self._git("add", "--", relpath)

    def staged_diff(self) -> str:
        return self._git("diff", "--cached", "--unified=0")

    def run_main(self, module: types.ModuleType) -> tuple[int, str]:
        """`module._main([])` with this repository as the working directory: (exit code, stderr text)."""
        err = io.StringIO()
        env_before = {k: os.environ.get(k) for k in _GIT_ENV}
        cwd = os.getcwd()
        os.environ.update(_GIT_ENV)
        try:
            os.chdir(self.path)
            with contextlib.redirect_stderr(err):
                code = module._main([])
        finally:
            os.chdir(cwd)
            for k, v in env_before.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return code, err.getvalue()


def parse_main_stderr(text: str) -> dict[str, list[tuple[int, str, str]]]:
    """The finding lines of the hook's stderr (`  path:line: why — match`), per path, in order."""
    out: dict[str, list[tuple[int, str, str]]] = {}
    for ln in text.splitlines():
        if not ln.startswith("  ") or " — " not in ln:
            continue
        head, match = ln[2:].split(" — ", 1)
        loc, why = head.split(": ", 1)
        path, lineno = loc.rsplit(":", 1)
        out.setdefault(path, []).append((int(lineno), why, match))
    return out


# ------------------------------------------------------------------------------------------------ generators (seeded, deterministic)
# characters set directly before / after the name; each is paired with whether it is a boundary under the spec (documentation only —
# the differential compares against the oracle, the explicit tables in test_boundaries state expectations by hand)
LEFT_RIGHT_CTX = [
    "", " ", "\t", '"', "'", ":", "/", "\\", "=", "(", ")", "[", "]", "{", "}", ",", ";", "@", "$", "#", "~", "<", ">", "|", "&", "!", "?",
    "*", "+", "%", "^", "`",
    "-", ".", "_", "a", "Z", "0", "9", "é", "ß", "Ω", "中", "٣", "\U0001d7d8", "²",
    "́", "ः", "⃝",                      # marks: Mn, Mc, Me
    "‍", "​", " ", " ", "\x85", "\x0c", "\x0b", "\x1c", "\r", "\n", "\r\n",
]
OTHER_FRAGMENTS = [
    mdns("my-laptop"), mdns("corp.exercism"), mdns("my-exercism"), mdns("exercism") + "s", "-D" + mdns("exercism"), mdns("abc"),
    mdns("ab"), mdns("EXERCISM"), mdns("Exercism"), mdns("exercism-1"), mdns("0exercism"), mdns("exercism") + ".example", mdns("exercism").upper(),
    "host" + mdns("x1y"), mdns("a-b-c"),
]
SECRET_FRAGMENTS = [HOME_PATH, HOME_LINUX, HOME_DASH, "/" + "home" + "/remoteuser/x", "/" + "Users" + "/" + NAME + "/x",
                    "-" + "Users" + "-" + NAME + "-x", HF, SK, GHP, AKIA, "sk" + "-short", "hf" + "_short",
                    "/" + "home" + "/" + "datasets" + "/x", "--" + "home" + "-bob-ws-"]
SEPARATORS = ["\n", "\r\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " ", "\n\n", ""]
PLAIN = ["ls ", "cat ", "ssh ", "x = ", '"k": "', "echo ", "é ", "中文 ", "́", "  ", "# ", "- ", "+ ", "@@ ", "diff --git ", "++ ", "-- "]


def name_in_context(rng: random.Random) -> str:
    return rng.choice(LEFT_RIGHT_CTX) + NAME + rng.choice(LEFT_RIGHT_CTX)


def gen_line(rng: random.Random) -> str:
    parts = []
    for _ in range(rng.randint(1, 5)):
        kind = rng.random()
        if kind < 0.45:
            parts.append(name_in_context(rng))
        elif kind < 0.60:
            parts.append(rng.choice(OTHER_FRAGMENTS))
        elif kind < 0.75:
            parts.append(rng.choice(SECRET_FRAGMENTS))
        elif kind < 0.78:
            parts.append(MARKER)
        else:
            parts.append(rng.choice(PLAIN))
        parts.append(rng.choice(["", " ", " ", ",", " && "]))
    return "".join(parts)


def gen_text(rng: random.Random) -> str:
    out = []
    for _ in range(rng.randint(1, 4)):
        out.append(gen_line(rng))
        out.append(rng.choice(SEPARATORS))
    return "".join(out)


DIFF_PATHS = ["benchmark/results/m76/run/positives.json", "x.sh", "benchmark/bench/piicheck.py", "benchmark/results/m/agentbench_os.v1.jsonl",
              "benchmark/results/m/a.jsonl", "benchmark/results/p426/wave2.a/b1/s1/m.s1.opencode_rust.L1.x.a1.jsonl", "docs/n.md",
              "weird name.txt"]
HEADERS = ["index 0000000..1111111 100644", "new file mode 100644", "deleted file mode 100644", "similarity index 90%", "rename from a",
           "rename to b", "old mode 100644", "new mode 100755", "Binary files a/x and b/x differ", "\\ No newline at end of file",
           "diff --cc x", "index 1111111,2222222..3333333", "--- a/x", "--- /dev/null", "+++ /dev/null", "+++ b/x\x0cy", "+++ b/x\ry", ""]


def gen_diff(rng: random.Random) -> str:
    out: list[str] = []
    for _ in range(rng.randint(1, 3)):
        path = rng.choice(DIFF_PATHS)
        out += [f"diff --git a/{path} b/{path}", rng.choice(HEADERS), f"--- a/{path}", f"+++ b/{path}"]
        for _ in range(rng.randint(1, 3)):
            combined = rng.random() < 0.2
            out.append("@@@ -1,2 -1,2 +1,3 @@@" if combined else f"@@ -{rng.randint(0, 5)},0 +{rng.randint(1, 40)},3 @@")
            for _ in range(rng.randint(1, 5)):
                content = gen_line(rng)
                for sep in ("\r\n", "\r", "\x0c"):
                    if rng.random() < 0.05:
                        content = content.replace(" ", sep, 1)
                pre = rng.choice(["+", "+", "+", "+", "-", " ", "++", "+ ", "--", "\\"])
                out.append(pre + content)
            if rng.random() < 0.3:
                out.append(rng.choice(HEADERS))
    return rng.choice(["\n", "\r\n"]).join(out) + "\n"
