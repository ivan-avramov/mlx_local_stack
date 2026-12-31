"""C432: the stack gate's lane classification — which test modules may run on parallel workers.

A module runs in the parallel lane only by an explicit, current approval in `stack_gate_lanes.json` (this file's sibling).
Approvals are two-level (C443 / S37-P60):

  1. each approval binds the module's OWN file: `sha256` of its bytes, recorded with its reason, who approved it and when;
     a changed module file makes that approval stale (that module runs serial, reported);
  2. ONE fingerprint binds the shared test inputs (`shared`): the SHARED_INPUTS file set below. Any change there makes every
     approval stale (the whole widened set runs serial) until one reviewed command refreshes the fingerprint.

The shared test inputs are a plain file set, never an import graph (`shared_files`): every `.py` file under
`benchmark/bench/` except the test modules (`bench/tests/**/test_*.py`) — so every `conftest.py`, every non-test module under
`bench/tests/`, the runner files (`local_gate.py`, `stack_suite.py`, `stack_lanes.py`) and every `bench` module a test may
import — plus `benchmark/conftest.py` (pytest's rootdir conftest, when there is one) and the dependency locks
(`benchmark/requirements-*.lock`). It does not cover `benchmark/*.py`, `benchmark/m1/`,
`scripts/` or non-Python test data: a change there reaches an approved module only through the scheduled serial reference.

Everything else runs serially: a recorded serial class (a–f below), a stale approval, a quarantined module (a serial-reference
finding, see below), or no entry at all ("unclassified"). `scan` proposes serial-class candidates; it never approves.

  python -m bench.stack_lanes status                                   # every module's lane and reason under this tree
  python -m bench.stack_lanes scan bench/tests/test_x.py ...           # serial-class candidates in those files
  python -m bench.stack_lanes approve --by ROLE --reason TEXT bench/tests/test_x.py ...   # (re-)approve after an audit
  python -m bench.stack_lanes refresh-shared --by ROLE [--dry-run]     # review + record the shared-input fingerprint
  python -m bench.stack_lanes compare A/lanes.json B/lanes.json         # per-node outcome identity of two lane manifests

`approve` records each module's current sha256, the reason (required) and `approved_by` / `approved_at`; it refuses a module
listed serial (remove its serial entry first, in the same reviewed change). `refresh-shared` prints the diff summary against
the recorded set (files added, removed, changed, with their changed-line counts when git still has the old blob) and records
the new fingerprint with `refreshed_by` / `refreshed_at`. `--by` names a role (designer, operator, implementer), never a
username or an email. Both write the policy for review and commit; neither runs on its own.

An approval may record `split: {chunks, basis}`: only for a module whose tests are independent (no shared module state, order
or module / class / session fixtures across tests); the parallel lane dispatches its items as `chunks` contiguous scheduling
units in canonical order (`basis`: the measured schedule the count was chosen from). Every other module is one unit.

Quarantine (S37-P49 / C439): `python -m bench.local_gate reference --sha SHA` compares a complete serial run with a complete
widened PASS of the same commit; a mismatch adds the differing modules to the quarantine list — a file outside this policy
(`<gate dir>/stack-quarantine.json`, handed to the suite by the gate in `MLX_STACK_GATE_QUARANTINE`). The planner runs every
quarantined module serial. A module leaves the quarantine only by a reviewed edit of that file after its re-audit.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1]          # benchmark/: pytest's rootdir; node ids are relative to it
POLICY_NAME = "stack_gate_lanes.json"
POLICY = Path(__file__).with_name(POLICY_NAME)
TESTS = "bench/tests"
POLICY_VERSION = 2
QUARANTINE_NAME = "stack-quarantine.json"

SERIAL_CLASSES = {
    "a": "Docker (the daemon-wide grader guard)",
    "b": "a test scans or signals host processes, or starts a detached / new-session child",
    "c": "fixed host ports",
    "d": "shared host paths (STACK_WORKDIR outside the test's temp tree, gate lock, global git config, HF cache, launchd / "
         "OrbStack)",
    "e": "assertions on real elapsed time",
    "f": "order- or process-state-dependent in qualification",
}

SHARED_INPUTS = ("bench/**/*.py except bench/tests/**/test_*.py", "conftest.py", "requirements-*.lock")
STALE_OWN = "stale approval: the module file changed since its approval (re-audit, then `approve`)"
STALE_SHARED = ("shared test inputs changed since their last refresh: every approval runs serial until "
                "`python -m bench.stack_lanes refresh-shared` is reviewed and committed")
NOT_READY = "no shared-input fingerprint recorded: every approval runs serial until `refresh-shared`"

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX40 = re.compile(r"[0-9a-f]{40}")


class PolicyError(ValueError):
    pass


# ------------------------------------------------------------------ hashes
def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_blob(data):
    """git's blob id of `data` (what `git hash-object` prints; `git cat-file blob <id>` returns the bytes)."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def is_test_module(rel):
    """A module the policy can approve: `bench/tests/**/test_*.py` (paths relative to `benchmark/`)."""
    parts = Path(rel).parts
    return parts[:2] == ("bench", "tests") and parts[-1].startswith("test_") and parts[-1].endswith(".py")


def shared_files(bench=BENCH):
    """The shared test inputs (module docstring), sorted, relative to `benchmark/`."""
    bench = Path(bench)
    out = [p for p in (bench / "bench").rglob("*.py") if "__pycache__" not in p.parts]
    out += [p for p in bench.glob("requirements-*.lock")] + [bench / "conftest.py"]   # pytest's rootdir conftest, if any
    rels = {p.relative_to(bench).as_posix() for p in out if p.is_file()}
    return sorted(r for r in rels if not is_test_module(r))


def shared_table(bench=BENCH):
    """{file: git blob id} over the shared test inputs at this tree."""
    bench = Path(bench)
    return {rel: git_blob((bench / rel).read_bytes()) for rel in shared_files(bench)}


def fingerprint(table):
    return hashlib.sha256(json.dumps(sorted(table.items())).encode()).hexdigest()


# ------------------------------------------------------------------ policy
def load_policy(path=POLICY):
    return load_policy_text(Path(path).read_text(encoding="utf-8"), Path(path).name)


def load_policy_text(text, name=POLICY_NAME):
    doc = json.loads(text)

    def bad(message):
        raise PolicyError(f"{name}: {message}")

    if not isinstance(doc, dict):
        bad("not a JSON object")
    for key in ("workers", "max_workers", "serial_warn_seconds", "approved", "serial"):
        if key not in doc:
            bad(f"missing {key!r}")
    if doc.get("version") != POLICY_VERSION:
        bad(f"version must be {POLICY_VERSION} (two-level approvals)")
    limit = doc["max_workers"]
    if not (isinstance(limit, int) and not isinstance(limit, bool) and limit >= 1):
        bad("max_workers must be a positive integer")
    if not (isinstance(doc["workers"], int) and not isinstance(doc["workers"], bool) and 1 <= doc["workers"] <= limit):
        bad("workers must be an integer in 1..max_workers")
    if not (isinstance(doc["approved"], dict) and isinstance(doc["serial"], dict)):
        bad("approved and serial must be objects")
    for module, entry in doc["approved"].items():
        if not (is_test_module(module) and isinstance(entry, dict) and isinstance(entry.get("sha256"), str)
                and _HEX64.fullmatch(entry["sha256"]) and isinstance(entry.get("reason"), str) and entry["reason"]
                and isinstance(entry.get("approved_by"), str) and entry["approved_by"]
                and isinstance(entry.get("approved_at"), str) and entry["approved_at"]):
            bad(f"approval {module!r} needs a test module path, its sha256, a reason, approved_by and approved_at")
        if module in doc["serial"]:
            bad(f"{module!r} is both approved and serial")
        split = entry.get("split")
        if split is not None and not (isinstance(split, dict) and isinstance(split.get("chunks"), int)
                                      and not isinstance(split["chunks"], bool) and 2 <= split["chunks"] <= limit
                                      and split.get("basis")):
            bad(f"approval {module!r} split needs integer chunks in 2..max_workers and a basis")
    for module, entry in doc["serial"].items():
        if not (isinstance(entry, dict) and entry.get("class") in SERIAL_CLASSES and entry.get("reason")):
            bad(f"serial {module!r} needs a class in a–f and a reason")
    shared = doc.get("shared")
    if shared is not None:
        files = shared.get("files") if isinstance(shared, dict) else None
        if not (isinstance(files, dict) and all(isinstance(f, str) and isinstance(b, str) and _HEX40.fullmatch(b)
                                                for f, b in files.items())
                and isinstance(shared.get("sha256"), str) and shared["sha256"] == fingerprint(files)
                and shared.get("refreshed_by") and shared.get("refreshed_at")):
            bad("shared needs files {file: git blob}, their sha256 fingerprint, refreshed_by and refreshed_at")
    return doc


def dump_policy(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def policy_sha256(path=POLICY):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def configured_workers(path=POLICY):
    return load_policy(path)["workers"]


# ------------------------------------------------------------------ quarantine (outside the policy)
def load_quarantine(path):
    """{module: {finding, sha, at}} from the quarantine list file; a missing file is an empty list. A damaged file raises
    PolicyError (the caller refuses: a quarantine it cannot read is never read as empty)."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PolicyError(f"{path.name}: unreadable quarantine list ({type(exc).__name__})") from None
    modules = doc.get("modules") if isinstance(doc, dict) else None
    if not (isinstance(modules, dict) and all(isinstance(m, str) and isinstance(e, dict) and e.get("finding")
                                              for m, e in modules.items())):
        raise PolicyError(f"{path.name}: the quarantine list needs modules {{module: {{finding, ...}}}}")
    return modules


def add_quarantine(path, modules, finding):
    """Add `modules` to the quarantine list under `finding` ({id, sha, ...}), atomically; returns the modules newly added."""
    path = Path(path)
    current = load_quarantine(path)
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(version=1, modules={}, findings={})
    doc.setdefault("findings", {})[finding["id"]] = finding
    added = []
    for module in modules:
        if module not in current:
            added.append(module)
            doc["modules"][module] = dict(finding=finding["id"], sha=finding.get("sha"), at=finding.get("at"))
    doc["modules"] = dict(sorted(doc["modules"].items()))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    return added


# ------------------------------------------------------------------ classification
def shared_state(policy, bench=BENCH, table=None):
    """(current: bool, reason or None, table) — the shared-input fingerprint against this tree."""
    table = shared_table(bench) if table is None else table
    shared = policy.get("shared")
    if not shared:
        return False, NOT_READY, table
    if shared["sha256"] != fingerprint(table):
        return False, STALE_SHARED, table
    return True, None, table


def classify(files, policy, bench=BENCH, *, quarantine=None, table=None):
    """{file: dict(lane, reason, class?, sha256, seconds?, split?, stale?, shared_stale?, quarantined?)} for each test file
    (paths relative to `benchmark/`)."""
    bench = Path(bench)
    quarantine = quarantine or {}
    shared_ok, shared_why, _table = shared_state(policy, bench, table)
    out = {}
    for file in files:
        approval = policy["approved"].get(file)
        serial = policy["serial"].get(file)
        path = bench / file
        digest = file_sha256(path) if path.is_file() else None
        if approval is not None:
            if file in quarantine:
                out[file] = dict(lane="serial", quarantined=True, sha256=digest,
                                 reason=f"quarantined by serial-reference finding {quarantine[file]['finding']} (C439)")
            elif digest != approval["sha256"]:
                out[file] = dict(lane="serial", reason=STALE_OWN, stale=True, sha256=digest, approved_sha256=approval["sha256"])
            elif not shared_ok:
                out[file] = dict(lane="serial", reason=shared_why, shared_stale=True, sha256=digest)
            else:
                out[file] = dict(lane="parallel", reason=approval["reason"], sha256=digest, seconds=approval.get("seconds"))
                if approval.get("split"):
                    out[file]["split"] = approval["split"]["chunks"]
        elif serial is not None:
            out[file] = dict(lane="serial", reason=serial["reason"], **{"class": serial["class"]}, sha256=digest)
        else:
            out[file] = dict(lane="serial", reason="unclassified", sha256=digest)
    return out


def classification_sha256(rows):
    """The classification hash (module -> lane + reason + class) of a lane plan or of a lane manifest's module rows; the gate
    recomputes it from `lanes.json`."""
    table = {f: [r.get("lane"), r.get("reason"), r.get("class")] for f, r in sorted(rows.items())}
    return hashlib.sha256(json.dumps(table, sort_keys=True).encode()).hexdigest()


# ------------------------------------------------------------------ approve / refresh-shared
def _today():
    return time.strftime("%Y-%m-%d", time.gmtime())


def _check_by(by):
    if not by or not by.strip() or "@" in by:
        raise PolicyError("--by names a role (designer, operator, implementer), never an email")
    return by.strip()


def approve(policy, modules, *, reason, by, bench=BENCH, at=None):
    """Record (or renew) each module's own-file approval: its current sha256, `reason`, `approved_by`, `approved_at`. A
    module listed serial is refused. Returns {module: previous sha256 or None}."""
    bench = Path(bench)
    by = _check_by(by)
    if not reason or not reason.strip():
        raise PolicyError("an approval needs its reason (--reason)")
    out = {}
    for module in modules:
        if not is_test_module(module) or not (bench / module).is_file():
            raise PolicyError(f"{module}: not a test module of this tree (bench/tests/**/test_*.py)")
        if module in policy["serial"]:
            raise PolicyError(f"{module} is serial (class {policy['serial'][module]['class']}): remove its serial entry "
                              f"first, in the same reviewed change")
    for module in modules:
        previous = policy["approved"].get(module, {})
        out[module] = previous.get("sha256")
        entry = dict(previous, sha256=file_sha256(bench / module), reason=reason.strip(), approved_by=by,
                     approved_at=at or _today())
        policy["approved"][module] = entry
    policy["approved"] = dict(sorted(policy["approved"].items()))
    return out


def git_reader(repo):
    def read(blob):
        result = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", blob], capture_output=True,
                                stdin=subprocess.DEVNULL)
        return result.stdout if result.returncode == 0 else None
    return read


def shared_diff(policy, bench=BENCH, *, read_blob=None, table=None):
    """{added: [file], removed: [file], changed: {file: (+lines, -lines) or None}} of the shared inputs against the recorded
    set (None: the old blob is not in git's object store)."""
    bench = Path(bench)
    table = shared_table(bench) if table is None else table
    recorded = (policy.get("shared") or {}).get("files", {})
    read_blob = read_blob or git_reader(bench.parent)
    changed = {}
    for file in sorted(set(table) & set(recorded)):
        if table[file] == recorded[file]:
            continue
        old = read_blob(recorded[file])
        if old is None:
            changed[file] = None
            continue
        plus = minus = 0
        for line in difflib.unified_diff(old.decode(errors="replace").splitlines(),
                                         (bench / file).read_bytes().decode(errors="replace").splitlines(), lineterm="", n=0):
            if line.startswith("+") and not line.startswith("+++"):
                plus += 1
            elif line.startswith("-") and not line.startswith("---"):
                minus += 1
        changed[file] = (plus, minus)
    return dict(added=sorted(set(table) - set(recorded)), removed=sorted(set(recorded) - set(table)), changed=changed)


def refresh_shared(policy, *, by, bench=BENCH, at=None, table=None):
    """Record the shared-input fingerprint at this tree (who / when). Returns the previous fingerprint (None: none)."""
    by = _check_by(by)
    table = shared_table(bench) if table is None else table
    previous = (policy.get("shared") or {}).get("sha256")
    policy["shared"] = dict(sha256=fingerprint(table), refreshed_by=by, refreshed_at=at or _today(),
                            inputs=list(SHARED_INPUTS), files=dict(sorted(table.items())))
    return previous


def print_shared_diff(diff, out=None):
    out = out or sys.stdout
    total = len(diff["added"]) + len(diff["removed"]) + len(diff["changed"])
    print(f"shared test inputs: {total} change(s) since the recorded fingerprint", file=out)
    for file in diff["added"]:
        print(f"  added    {file}", file=out)
    for file in diff["removed"]:
        print(f"  removed  {file}", file=out)
    for file, counts in diff["changed"].items():
        print(f"  changed  {file}  " + (f"+{counts[0]} -{counts[1]}" if counts else "(old blob not in git)"), file=out)


# ------------------------------------------------------------------ scheduled serial reference (S37-P49 / C439)
def finding_modules(node_files, modules):
    """The policy keys (`bench/tests/...`) of the node files named in a comparison (node ids are relative to pytest's
    rootdir, possibly `benchmark/bench/tests/...`)."""
    out = set()
    for node_file in node_files:
        for key in modules:
            if node_file == key or node_file.endswith("/" + key):
                out.add(key)
    return sorted(out)


# ------------------------------------------------------------------ order
def schedule(files, seconds):
    """The parallel lane's dispatch order: longest measured first (xdist `loadfile` with reorder off hands units out in
    argument order), unmeasured last in their given order."""
    measured = [f for f in files if seconds.get(f) is not None]
    rest = [f for f in files if seconds.get(f) is None]
    return sorted(measured, key=lambda f: (-seconds[f], f)) + rest


def package_blocks(order):
    """`order` regrouped so that every directory's files (its subdirectories' included) are one contiguous block.

    pytest given a package's files with a file of a parent package between them builds the package node again and the later
    files lose that package's conftest fixtures ("fixture 'frozen' not found" in `s34_carry_over/test_run.py`) — a false
    failure of the argument order, never of the module. At each directory level its own files and its subdirectory blocks
    keep the rank of their first member in `order` (for `schedule`'s output: blocks longest-first by their longest file),
    and the files inside a block keep their relative order. A directory's own files may sit between its subdirectories'
    blocks (that never splits a subpackage)."""
    order = list(order)

    def arrange(entries, depth):
        units = {}                                   # a file, or a subdirectory's members; dict keeps first-seen (rank) order
        for parts, name in entries:
            key = ("file", name) if len(parts) - 1 == depth else ("dir", parts[depth])
            units.setdefault(key, []).append((parts, name))
        out = []
        for (kind, _key), members in units.items():
            out.extend([name for _parts, name in members] if kind == "file" else arrange(members, depth + 1))
        return out

    return arrange([(Path(f).parts, f) for f in order], 0)


def projected_wall(serial_s, parallel, workers, overhead_s=0.0):
    """`overhead + serial lane + max(parallel / N, largest parallel module)` (spec Design / Step 0)."""
    parallel = list(parallel)
    return overhead_s + serial_s + max(sum(parallel) / workers if parallel else 0.0, max(parallel, default=0.0))


def lpt_wall(seconds, workers):
    """The parallel lane's makespan when units go out longest-first to the first free worker (a lower bound for xdist)."""
    import heapq

    loads = [0.0] * workers
    for s in sorted(seconds, reverse=True):
        heapq.heapreplace(loads, loads[0] + s)
    return max(loads) if loads else 0.0


# ------------------------------------------------------------------ candidate scan (proposes, never approves)
SCAN = {
    "a": [r"\bdocker\b", r"DOCKER_HOST", r"docker\.sock", r"\borb(?:stack|ctl)?\b"],
    "b": [r"[\"']ps[\"']", r"\blsof\b", r"\bpgrep\b", r"\bpkill\b", r"\bkillall\b", r"\blaunchctl\b", r"os\.kill\(",
          r"os\.killpg\(", r"\bpsutil\b", r"start_new_session", r"setsid", r"real_process_scan"],
    "c": [r"(?<![\w.])(?:8000|8092|3000|11434|5000|8080)(?![\w.])", r"\.bind\(\(", r"create_server", r"HTTPServer"],
    "d": [r"STACK_WORKDIR", r"\bHOME\b", r"XDG_", r"expanduser", r"Path\.home", r"huggingface", r"HF_HOME", r"HF_HUB",
          r"config\s+--global", r"RUNNING", r"LaunchAgents", r"\.orbstack"],
    "e": [r"time\.monotonic\(", r"time\.time\(", r"perf_counter", r"\belapsed\b", r"time\.sleep\("],
}

# Lines that name a signal without touching host state (a redirect to the test's own tree, a recorded `$STACK_WORKDIR/...`
# spelling); the scan drops them. Anything else stays a candidate for reading.
BENIGN = [r"(?:monkeypatch|mp)\.(?:setenv|delenv)\(", r"[\"']\$(?:STACK_WORKDIR|HOME)\b"]


def code_lines(source):
    """{line no: code text} with comments and bare string statements (docstrings) removed."""
    import ast
    import io
    import tokenize

    lines = source.splitlines()
    drop = set()
    try:
        for node in ast.walk(ast.parse(source)):
            if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)):
                drop.update(range(node.lineno, node.end_lineno + 1))
    except (SyntaxError, ValueError):
        pass
    text = {i: line for i, line in enumerate(lines, 1) if i not in drop}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT and tok.start[0] in text:
                row = tok.start[0]
                text[row] = text[row][:tok.start[1]]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return {i: t for i, t in text.items() if t.strip()}


def line_classes(line, *, benign=True):
    """The serial classes whose scan patterns one code line matches (none for a benign redirect when `benign`)."""
    if benign and any(re.search(p, line) for p in BENIGN):
        return []
    return [cls for cls, patterns in SCAN.items() if any(re.search(p, line) for p in patterns)]


def scan_file(path):
    """{class: [(line no, text)]} for one Python file (code only, benign redirects dropped)."""
    hits = {}
    for no, line in code_lines(Path(path).read_text(errors="replace")).items():
        for cls in line_classes(line):
            hits.setdefault(cls, []).append((no, line.strip()[:160]))
    return hits


# ------------------------------------------------------------------ outcomes (C432 Design 6)
def skip_reason(longrepr):
    """The skip message without pytest's `file:line` prefix; local tuples and xdist's JSON lists normalise alike."""
    if longrepr is None:
        return None
    if isinstance(longrepr, (tuple, list)) and len(longrepr) == 3:
        return str(longrepr[2])
    text = str(longrepr)
    match = re.fullmatch(r"\(['\"].*?['\"], \d+, (['\"])(.*)\1\)", text, re.DOTALL)
    return match.group(2) if match else text


_CRASH_LINE = re.compile(r"^(\S+:\d+: [A-Za-z_][\w.]*)$")


def _crash_line(text):
    """The last line of a pytest traceback when it is the crash location + exception type (run-independent), else None."""
    lines = [l.strip() for l in str(text or "").splitlines() if l.strip()]
    match = _CRASH_LINE.match(lines[-1]) if lines else None
    return match.group(1) if match else None


def outcomes(doc):
    """{nodeid: [(phase, outcome, kind, skip reason)]} from a lane manifest (`lanes.json`)."""
    out = {}
    for report in doc["reports"]:
        # C450: an xfailed / xpassed node is identified by its marker's reason (`xfail`, pytest's `wasxfail`) and, for an
        # xfail, the traceback's crash line (`<rel path>:<line>: <ExceptionType>`: a wrong-reason xfail still differs);
        # the rest of the traceback embeds each run's own temp paths (L10). Real skips keep their reason.
        xfail = report.get("xfail") if report.get("kind") in ("xfailed", "xpassed", "xpass_strict") else None
        reason = ("xfail", xfail, _crash_line(report.get("skip_reason"))) if xfail is not None else report.get("skip_reason")
        out.setdefault(report["nodeid"], []).append((report["phase"], report["outcome"], report.get("kind"), reason))
    for nodeid, reason in doc.get("collection_skips", []):
        out.setdefault(nodeid, []).append(("collect", "skipped", None, skip_reason(reason)))
    return out


def compare(a, b):
    """Differences between two lane manifests: the selected sets, node-id sets, per-node outcomes (setup / call / teardown,
    xfail / XPASS kinds, normalised skip reasons, collection skips), verdicts."""
    diffs = []
    sa, sb = set(a.get("selected") or ()), set(b.get("selected") or ())
    diffs += [f"selected only in A: {n}" for n in sorted(sa - sb)] + [f"selected only in B: {n}" for n in sorted(sb - sa)]
    oa, ob = outcomes(a), outcomes(b)
    diffs += [f"only in A: {n}" for n in sorted(set(oa) - set(ob))] + [f"only in B: {n}" for n in sorted(set(ob) - set(oa))]
    diffs += [f"{n}: {oa[n]!r} != {ob[n]!r}" for n in sorted(set(oa) & set(ob)) if oa[n] != ob[n]]
    if a.get("verdict") != b.get("verdict"):
        diffs.append(f"verdict: {a.get('verdict')!r} != {b.get('verdict')!r}")
    return diffs


def differing_node_files(a, b):
    """The node files (`nodeid` before `::`) any difference of `compare` names."""
    oa, ob = outcomes(a), outcomes(b)
    nodes = (set(oa) ^ set(ob)) | {n for n in set(oa) & set(ob) if oa[n] != ob[n]}
    nodes |= set(a.get("selected") or ()) ^ set(b.get("selected") or ())
    return sorted({n.partition("::")[0] for n in nodes})


# ------------------------------------------------------------------ CLI
def _test_files(bench):
    tests = Path(bench) / TESTS
    return sorted(p.relative_to(bench).as_posix() for p in tests.rglob("test_*.py") if "__pycache__" not in p.parts)


def _write_policy(path, policy, dry_run):
    text = dump_policy(policy)
    load_policy_text(text, path.name)
    if dry_run:
        print("dry run: the policy is unchanged")
    elif text != path.read_text(encoding="utf-8"):
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.name}: review and commit it")


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(prog="python -m bench.stack_lanes", description=__doc__.splitlines()[0])
    ap.add_argument("--bench", type=Path, default=BENCH, help="the benchmark/ directory (default: this one)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sc = sub.add_parser("scan")
    sc.add_argument("files", nargs="+")
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("a")
    cmp_.add_argument("b")
    ap_ = sub.add_parser("approve")
    ap_.add_argument("--by", required=True)
    ap_.add_argument("--reason", required=True)
    ap_.add_argument("--dry-run", action="store_true")
    ap_.add_argument("files", nargs="+")
    rs = sub.add_parser("refresh-shared")
    rs.add_argument("--by", required=True)
    rs.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    bench = args.bench.resolve()
    path = bench / "bench" / POLICY_NAME
    try:
        if args.cmd == "scan":
            for file in args.files:
                print(json.dumps({file: scan_file(bench / file)}, indent=1))
            return 0
        if args.cmd == "compare":
            a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.a, args.b))
            diffs = compare(a, b)
            print("\n".join(diffs) or "identical")
            return 1 if diffs else 0
        policy = load_policy(path)
        if args.cmd == "approve":
            previous = approve(policy, args.files, reason=args.reason, by=args.by, bench=bench)
            for module, old in previous.items():
                print(f"approved {module}" + (f" (was {old[:12]})" if old else " (new)"))
            _write_policy(path, policy, args.dry_run)
            return 0
        if args.cmd == "refresh-shared":
            table = shared_table(bench)
            print_shared_diff(shared_diff(policy, bench, table=table))
            previous = refresh_shared(policy, by=args.by, bench=bench, table=table)
            print(f"fingerprint {(previous or 'none')[:12]} -> {policy['shared']['sha256'][:12]} over {len(table)} files")
            _write_policy(path, policy, args.dry_run)
            return 0
    except PolicyError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    rows = classify(_test_files(bench), policy, bench)
    for file, row in rows.items():
        print(f"{row['lane']:8} {file}  {row['reason'][:100]}")
    ok, why, _table = shared_state(policy, bench)
    print(f"parallel={sum(r['lane'] == 'parallel' for r in rows.values())} serial={sum(r['lane'] == 'serial' for r in rows.values())}"
          f" stale={sum(bool(r.get('stale')) for r in rows.values())} shared={'current' if ok else why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
