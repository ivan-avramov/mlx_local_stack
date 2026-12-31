"""P426 B10: the leg wrapper — one Wave-1 leg (or smoke) of the Fable MTP re-certification (`docs/specs/p426-fable-mtp-recert.md`
§2), fail closed.

  .venv-bench/bin/python -m bench.p426_leg --spec <leg.json>      (from benchmark/, inside the frozen worktree)

Pre-leg (refuse → NOT_STARTED, nothing started): destinations absent, the ON registry differs from OFF in exactly the entry's MTP
settings (OFF = the committed registry), target / drafter snapshots match the reviewed pins, power + orphan gate, nothing busy.
Leg: the arm's lean router + worker argv checks (`ChainOps.start_router` / `load`), the 5-minute watcher, the driver. Exit:
router / worker identity unchanged, power re-checked, membership == plan, the engagement gate, the leg's own server-log slice
reconciled exactly (non-empty, started == completed == expected, no failure; every ON request `backend=cached_session` — the
serial model-thread path whose drafter counters are exact under any HTTP overlap, B1 D1 / E1), teardown. Any problem → INVALID; a power failure, a
watcher power receipt or an on-battery interval → the leg's SPEED invalid (quality stands). The receipt is written either way.
"""

import argparse
import collections
import dataclasses
import difflib
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from bench.chain_ops import ChainAbort, argv_flag

MTP_KEYS = ("draft_kind", "draft_model", "mtp_verify_scan")
_REQUEST = re.compile(r"Request (started|completed|failed): (.*)$")


@dataclasses.dataclass
class LegSpec:
    name: str
    arm: str  # "on" | "off"
    kind: str  # "rows" | "reasoning" | "vision"
    model: str
    registry_text: str
    off_registry_text: str
    driver_argv: list
    destinations: list
    rows_path: Path
    planned: list
    receipt_dir: Path
    server_log: Path
    timeout_s: float = 6 * 3600
    mtp_keys: tuple = MTP_KEYS
    row_key: str = "id"
    expected_requests: int = 0
    expected_extra: int = 0  # requests with no row (reasoning's chars-per-token calibration)
    seeds: dict = None  # K4: {row key: {field: planned seed}}
    pins: dict = None  # K2: stack_head, stack_clean, mlx_vlm, mlx_serve, registry_off_sha, registry_on_sha
    cwd: str = None
    build: str = "s"  # T3 §4: the build label; != "s" = arms as commits (the ON registry is the ON worktree's committed file)
    # M76 B3: `kv` = an M76 KV arm (`n16` / `x` / `v`, MTP ON); `off_registry_text` is then the recorded N16 base's registry
    lever: str = "mtp"
    driver_argvs: list = None  # A5: one invocation per item, run in order (`driver_argv` is the first)
    rows_paths: dict = None  # A5: {item id: its runner's result file}

    @property
    def role(self):
        """The engagement role the checks apply: the arm itself under `mtp`; `on` for every KV arm (both MTP ON)."""
        return self.arm if self.lever == "mtp" else "on"


P426_ON = {  # the exact settings the ON arm adds (the C177 lines restored), pinned independently of the fork rule (H2)
    "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed": {
        "mtp_verify_scan": "joint_v1",
        "draft_kind": "mtp",
        "draft_model": "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed-mtp-drafter",
    }
}


def _strict(text):
    """Strict parse (B4 code round 2 H2): CR, duplicate keys and non-YAML raise ValueError."""
    import yaml

    if "\r" in text:
        raise ValueError("CR line ending")

    class Strict(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        keys = [loader.construct_object(k, deep=deep) for k, _ in node.value if k.tag != "tag:yaml.org,2002:merge"]
        dupes = sorted({str(k) for k in keys if keys.count(k) > 1})
        if dupes:
            raise ValueError(f"duplicate registry keys {dupes}")
        return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

    Strict.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    try:
        return yaml.load(text, Loader=Strict) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"not YAML: {exc}") from exc


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _models(text):
    doc = _strict(text)
    models = doc.get("models") or []
    names = [m.get("name") for m in models]
    if len(names) != len(set(names)):
        raise ValueError(f"duplicate model names {sorted({n for n in names if names.count(n) > 1}, key=str)}")
    return dict(zip(names, models)), names, {k: v for k, v in doc.items() if k != "models"}


def registry_delta_problems(on_text, off_text, entry, expected=None, allow_added_comments=False, lever="mtp", arms=None):
    """ON == OFF except that ``entry`` gains exactly its pinned MTP settings (``P426_ON``): strict, type-aware, and the text
    delta is exactly those lines added with only comment lines removed (B4 code round 2 H2). ``allow_added_comments``: the
    committed ON registry of T3 §4 also carries its ``PROVISIONAL P426`` note (comment lines only; the sequencer asserts the
    patch itself).

    M76 B3 ``lever="kv"``: the two texts (first, second) are two KV arms' registries whose ``entry`` differs only in
    ``{kv_bits, tq4_attention}`` (+ the arm note), both MTP ON (``p426_plan.kv_registry_delta_problems``); ``arms`` = their
    labels (default: each text's own KV state)."""
    from bench.p426_plan import check_lever

    if check_lever(lever) == "kv":
        return _kv_registry_delta(on_text, off_text, entry, arms)
    expected = expected if expected is not None else P426_ON.get(entry)
    if not expected:
        return [f"{entry}: no pinned ON settings"]
    try:
        on, on_names, on_top = _models(on_text)
        off, off_names, off_top = _models(off_text)
    except ValueError as exc:
        return [f"registry: {exc}"]
    problems = []
    if not _same(on_top, off_top):
        problems.append("top-level registry settings differ")
    if on_names != off_names:
        problems.append("the arms list different models")
    for name in sorted(set(on) | set(off), key=str):
        if name != entry and not _same(on.get(name), off.get(name)):
            problems.append(f"{name}: settings differ between the arms")
    a, b = on.get(entry), off.get(entry)
    if a is None or b is None:
        return problems + [f"{entry}: missing from an arm's registry"]
    if not any(k in a for k in expected):
        return problems + [f"{entry}: the ON registry carries no MTP settings"]
    for key, value in expected.items():
        if not _same(a.get(key), value):
            problems.append(f"{entry}: ON {key} {a.get(key)!r} != pinned {value!r}")
        if key in b:
            problems.append(f"{entry}: OFF carries {key}")
    rest = {k: v for k, v in a.items() if k not in expected}
    for key in sorted(set(rest) | set(b)):
        if not _same(rest.get(key), b.get(key)):
            problems.append(f"{entry}: {key} differs between the arms")
    delta = [d for d in difflib.ndiff(off_text.splitlines(), on_text.splitlines()) if d[:2] in ("- ", "+ ")]
    added = sorted(d[2:].strip() for d in delta if d.startswith("+ ")
                   and not (allow_added_comments and d[2:].lstrip().startswith("#")))
    removed = [d[2:] for d in delta if d.startswith("- ")]
    if added != sorted(f"{k}: {v}" for k, v in expected.items()):
        problems.append(f"{entry}: added lines {added} are not exactly the pinned MTP lines")
    if any(not line.lstrip().startswith("#") for line in removed):
        problems.append(f"{entry}: the ON text removes a non-comment line")
    return problems


def destination_problems(paths):
    return [f"destination exists: {p}" for p in paths if Path(p).exists()]


def read_rows(path):
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if isinstance(row, dict) and isinstance(row.get("record"), dict):  # a reasoning journal rung
            rows.extend(row["record"].get("rows") or [])
        else:
            rows.append(row)
    return rows


def membership_problems(planned, rows, key="id"):
    got = [r.get(key) for r in rows]
    problems = []
    if len(got) != len(set(got)):
        problems.append(f"duplicate rows {sorted({g for g in got if got.count(g) > 1}, key=str)}")
    if set(got) != set(planned):
        problems.append(
            f"rows != plan: missing {sorted(set(planned) - set(got), key=str)}, extra {sorted(set(got) - set(planned), key=str)}"
        )
    return problems


def _draft_problem(arm, d):
    if arm == "on":
        if not isinstance(d, dict):
            return "missing draft telemetry"
        n, acc = d.get("draft_n"), d.get("draft_n_accepted")
        if d.get("draft_kind") != "mtp":
            return f"draft_kind {d.get('draft_kind')!r}"
        if not (isinstance(d.get("draft_rounds"), int) and d["draft_rounds"] > 0):
            return f"draft_rounds {d.get('draft_rounds')!r}"
        if not (isinstance(n, int) and n > 0 and isinstance(acc, int) and 0 <= acc <= n):
            return f"draft_n {n!r} / accepted {acc!r}"
        return None
    if isinstance(d, dict) and any(v is not None for v in d.values()):
        return f"OFF row carries draft activity {d}"
    return None


def engagement_problems(arm, rows, key="id"):
    """S3: ON — every row (and a vision row's second turn) engaged with sane counters; OFF — no draft activity."""
    problems = []
    for row in rows:
        for label, d in (("", row.get("draft")), (" turn2", (row.get("turn2") or {}).get("draft", None))):
            if label and "turn2" not in row:
                continue
            why = _draft_problem(arm, d)
            if why:
                problems.append(f"{row.get(key)}{label}: {why}")
    return problems


def log_problems(lines, arm, expected):
    """B1 code round 2 E1: the leg's own server-log slice, fail closed — ``(problems, stats)``."""
    stats = dict(started=0, completed=0, failed=0, overlapping=0)
    not_cached = 0
    for line in lines:
        m = _REQUEST.search(line)
        if not m:
            continue
        kind, rest = m.groups()
        stats[kind] += 1
        flight = re.search(r"in_flight=(\d+)", rest)
        if kind == "started" and flight and int(flight.group(1)) > 1:
            stats["overlapping"] += 1
        if kind == "completed" and "backend=cached_session" not in rest:
            not_cached += 1
    problems = []
    if not any(stats.values()):
        return ["no server log records in the leg window"], stats
    if stats["started"] != stats["completed"]:
        problems.append(f"{stats['started']} started != {stats['completed']} completed")
    if stats["failed"]:
        problems.append(f"{stats['failed']} failed request(s)")
    if stats["started"] != expected:
        problems.append(f"{stats['started']} requests, expected {expected}")
    if arm == "on" and not_cached:
        problems.append(f"{not_cached} ON request(s) not backend=cached_session (drafter counters not exact)")
    return problems, stats


TICK_S = 300
STAMP_FMT = "%Y-%m-%dT%H:%M:%SZ"


def utc_stamp(t=None):
    """P590 / X6: a leg's start / end stamp, `YYYY-MM-DDTHH:MM:SSZ` in UTC (never the box's local time, which repeats an hour at
    the fall-back); the `Z` marks the meaning, so no committed receipt mixes UTC and local text in one format."""
    return time.strftime(STAMP_FMT, time.gmtime(t))


def stamp_epoch(stamp):
    """P590 / X6: the epoch seconds of a leg stamp: an epoch number as is, a `YYYY-MM-DDTHH:MM:SSZ` text as UTC (`calendar.timegm`,
    no zone database, so no ambiguous or skipped local hour). Any other text (an unmarked `YYYY-MM-DD HH:MM:SS` included) is a
    `ValueError`: never guessed."""
    import calendar
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
        return float(stamp)
    if not isinstance(stamp, str):
        raise ValueError(f"not a leg stamp: {stamp!r}")
    return float(calendar.timegm(time.strptime(stamp, STAMP_FMT)))


def watch_problems(watch, start, end):
    """G3: the watcher's own report — absent, exited early, a power failure, or fewer ticks than the leg's span minus 10 min
    allows — invalidates the leg's speed (a crashed watcher never reads as 'no power failure'). `start` / `end` are UTC stamps
    or epoch seconds (P590)."""
    if not watch:
        return ["no watcher report"]
    problems = []
    if watch.get("power_failure"):
        problems.append(f"watcher power failure at {watch['power_failure'].get('first_failure_at')}")
    if watch.get("exited_early"):
        problems.append("watcher exited early")
    span = (stamp_epoch(end) - stamp_epoch(start)) if start and end else 0
    need = max(0, int((span - 2 * TICK_S) // TICK_S))
    if (watch.get("ticks") or 0) < need:
        problems.append(f"watcher ticks {watch.get('ticks')} < {need} for a {span:.0f} s leg")
    return problems


def _kv_registry_delta(a_text, b_text, entry, arms=None):
    from bench.p426_plan import kv_arm_of_entry, kv_registry_delta_problems

    if arms is None:
        try:
            arms = tuple(kv_arm_of_entry(_models(t)[0].get(entry)) for t in (a_text, b_text))
        except ValueError as exc:
            return [f"registry: {exc}"]
        if None in arms:
            return [f"{entry}: a registry's KV state is no M76 arm (n16 / x / v): {list(arms)}"]
    return kv_registry_delta_problems(a_text, b_text, entry, *arms)


def model_argv_problems(cmdline, registry_text, model, lever="mtp", arm=None):
    """``--model`` is the registry's; M2: the predictor flags are EXACTLY the arm's (ON: --draft-kind mtp, the entry's
    --draft-model and --mtp-verify-scan; OFF: none of them, --draft-kind at most none / off). M76 B3 ``lever="kv"``: the
    ``--model`` as above and the KV arm's flags (``kv_worker_problems``: its ``--kv-bits`` / ``--tq4-attention``, MTP ON);
    ``arm`` = the KV label (default: the registry entry's own KV state)."""
    from bench.p426_plan import check_lever, kv_arm_of_entry

    if check_lever(lever) == "kv":
        entry = _models(registry_text)[0].get(model) or {}
        arm = arm or kv_arm_of_entry(entry)
        if arm is None:
            return [f"{model}: the registry's KV state is no M76 arm (n16 / x / v)"]
        got = argv_flag((cmdline or "").split(), "--model")
        problems = [] if got == [entry.get("hf_path")] else [f"worker --model {got} != registry {entry.get('hf_path')!r}"]
        return problems + kv_worker_problems(cmdline, arm)
    entry = _models(registry_text)[0].get(model) or {}
    toks = (cmdline or "").split()
    problems = []
    got = argv_flag(toks, "--model")
    if got != [entry.get("hf_path")]:
        problems.append(f"worker --model {got} != registry {entry.get('hf_path')!r}")
    if entry.get("draft_kind") == "mtp":
        scan = entry.get("mtp_verify_scan") or ""
        want = {"--draft-kind": ["mtp"], "--draft-model": [entry.get("draft_model")],
                "--mtp-verify-scan": [] if scan in ("", "per_query") else [scan]}
    else:
        want = {"--draft-model": [], "--mtp-verify-scan": []}
        kinds = argv_flag(toks, "--draft-kind")
        if kinds not in ([], ["none"], ["off"]):
            problems.append(f"OFF worker --draft-kind {kinds}")
    for flag, value in want.items():
        if argv_flag(toks, flag) != value:
            problems.append(f"worker {flag} {argv_flag(toks, flag)} != the arm's {value}")
    return problems


def kv_worker_problems(cmdline, arm):
    """M76 B3: the worker argv carries exactly the KV arm's `--kv-bits` / `--tq4-attention` and MTP ON (`p426_plan`)."""
    from bench.p426_plan import kv_arm_argv_problems

    toks = (cmdline or "").split()
    return kv_arm_argv_problems(toks[1:] if toks and toks[0].isdigit() else toks, arm)


def kv_registry_leg_problems(spec):
    """M76 B3: the KV arm serves its committed registry; against the recorded N16 base (`off_registry_text`) it differs in
    exactly the KV delta (`p426_plan.kv_registry_delta_problems`); the N16 leg serves the base itself."""
    from bench.p426_plan import KV_REF, kv_registry_delta_problems, kv_registry_problems

    if spec.arm == KV_REF:
        problems = kv_registry_problems(spec.registry_text, spec.model, spec.arm)
        if spec.registry_text != spec.off_registry_text:
            problems.append(f"the {KV_REF} arm must serve the recorded base registry verbatim")
        return problems
    return kv_registry_delta_problems(spec.off_registry_text, spec.registry_text, spec.model, KV_REF, spec.arm)


def longctx_rows(spec):
    """M76 A5: (rows, calibration session ids, problems) of the per-item result files — a retrieval result's `records[0].rows`
    and `calibration_session_id`, a reasoning journal's rows and its sidecar's `calibration_session_id`; each item exactly one
    row, keyed by the item id."""
    rows, extras, problems = [], [], []
    for iid in spec.planned:
        path = Path((spec.rows_paths or {}).get(iid, ""))
        if not path.is_file():
            problems.append(f"{iid}: its result file {path.name} is missing")
            continue
        try:
            if path.name.startswith("retrieval."):
                doc = json.loads(path.read_text())
                got = [r for rec in doc.get("records") or [] for r in rec.get("rows") or []]
                cal = doc.get("calibration_session_id")
            else:
                got = read_rows(path)
                cal = json.loads(Path(f"{path}.provenance.json").read_text()).get("calibration_session_id")
        except (OSError, ValueError, AttributeError) as exc:
            problems.append(f"{iid}: {path.name} unreadable ({type(exc).__name__})")
            continue
        if len(got) != 1:
            problems.append(f"{iid}: {len(got)} rows in {path.name} (one draw per item)")
        rows += [dict(r, id=iid) for r in got]
        if cal:
            extras.append(cal)
        else:
            problems.append(f"{iid}: no calibration_session_id beside {path.name}")
    return rows, extras, problems


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


PIN_KEYS = ("stack_head", "stack_clean", "mlx_vlm", "mlx_serve", "frozen_sha")


def pin_problems(state, spec):
    """K2: the frozen build (stack HEAD + clean tracked tree + both submodules) and both registry texts, before anything
    starts."""
    pins = spec.pins or {}
    if spec.build != "s":  # T3 §4: the arm's own worktree against ITS recorded head, locks and venv versions
        from bench.p426_plan import build_pins

        want = dict(build_pins(pins, spec.arm), frozen_sha=pins.get("frozen_sha"))
        problems = [f"{k}: {state.get(k)!r} != pinned {want.get(k)!r}" for k in want if k != "registry_sha" and state.get(k) != want.get(k)]
    else:
        problems = [f"{k}: {state.get(k)!r} != pinned {pins.get(k)!r}" for k in PIN_KEYS if state.get(k) != pins.get(k)]
    if spec.lever == "kv":  # M76 B3: the arm's committed registry and the N16 base's, both as recorded
        from bench.p426_plan import KV_REF

        if sha256_text(spec.registry_text) != pins.get(f"registry_{spec.arm}_sha"):
            problems.append(f"registry_{spec.arm}_sha: the {spec.arm} worktree's registry is not the recorded one")
        if sha256_text(spec.off_registry_text) != pins.get(f"registry_{KV_REF}_sha"):
            problems.append(f"registry_{KV_REF}_sha: the base registry is not the recorded {KV_REF} one")
        return problems
    if sha256_text(spec.off_registry_text) != pins.get("registry_off_sha"):
        problems.append("registry_off_sha: the committed registry is not the pinned one")
    if spec.arm == "on" and sha256_text(spec.registry_text) != pins.get("registry_on_sha"):
        problems.append("registry_on_sha: the ON overlay is not the pinned one")
    return problems


_COMPLETED = re.compile(r"Request completed: .*?prompt_tokens=(\d+)")
_DRAFT = re.compile(r"draft_n=(\d+) draft_n_accepted=(\d+)")


def _row_records(rows):
    recs = []
    for r in rows:
        for part in (r, r.get("turn2")) if "turn2" in r else (r,):
            d = (part or {}).get("draft") or {}
            recs.append((part.get("prompt_tokens"), d.get("draft_n"), d.get("draft_n_accepted")))
    return recs


_SESSION = re.compile(r"Request completed: .*? session=(\S+) .*?prompt_tokens=(\d+)")


def request_match_problems(rows, lines, extra_ids):
    """K5: every row's request(s) carry a session id (MLX_BENCH_SESSION_PREFIX) that appears on exactly one completed log
    record whose prompt tokens and draft counters equal the row's; the logged ids without a row are exactly ``extra_ids``
    (the reasoning calibration request, named in its journal sidecar)."""
    logged, problems = {}, []
    for line in lines:
        m = _SESSION.search(line)
        if not m:
            continue
        d = _DRAFT.search(line)
        rec = (int(m.group(2)), *((int(d.group(1)), int(d.group(2))) if d else (None, None)))
        if m.group(1) in logged:
            problems.append(f"session {m.group(1)} logged twice")
        logged[m.group(1)] = rec
    seen = set()
    for r in rows:
        for part in (r, r.get("turn2")) if "turn2" in r else (r,):
            part = part or {}
            sid = part.get("session_id")
            d = part.get("draft") or {}
            want = (part.get("prompt_tokens"), d.get("draft_n"), d.get("draft_n_accepted"))
            if not sid:
                problems.append(f"{r.get('id', r.get('seed'))}: a request without a session id")
                continue
            if sid in seen:
                problems.append(f"session {sid} on two rows")
            seen.add(sid)
            if sid not in logged:
                problems.append(f"{sid}: no log record")
            elif logged[sid] != want:
                problems.append(f"{sid}: log record {logged[sid]} differs from the row {want}")
    leftover = set(logged) - seen
    if leftover != set(extra_ids):
        problems.append(f"logged request(s) without a row {sorted(leftover)} != the named extras {sorted(extra_ids)}")
    return problems


def extra_ids_for(spec):
    """The named row-less requests of a leg: for reasoning, the calibration request recorded in the journal sidecar."""
    if not spec.expected_extra:
        return [], []
    sidecar = Path(f"{spec.rows_path}.provenance.json")
    try:
        sid = json.loads(sidecar.read_text()).get("calibration_session_id")
    except (OSError, ValueError) as exc:
        return [], [f"extra requests: {sidecar.name} unreadable ({type(exc).__name__})"]
    if not sid:
        return [], [f"extra requests: no calibration_session_id in {sidecar.name}"]
    return [sid], []


_POWER_EVENT = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4} .*Using (AC|Batt)\b")


def power_history_problems(returncode, text):
    """K6: the ``pmset -g log`` history must be read, contain at least one well-formed power-source event and no malformed
    one (a line naming a source without the full timestamp grammar)."""
    if returncode != 0:
        return [f"pmset -g log exited {returncode}"]
    events = bad = 0
    for line in (text or "").splitlines():
        if "Using AC" in line or "Using Batt" in line:
            if _POWER_EVENT.match(line):
                events += 1
            else:
                bad += 1
    problems = []
    if not events:
        problems.append("pmset -g log: no well-formed power-source event")
    if bad:
        problems.append(f"pmset -g log: {bad} malformed power-source line(s)")
    return problems


def battery_window(start, end, *, qualify, run=None):
    """The qualify leg's battery intervals over `[start, end]` (UTC stamps or epoch seconds, P590) from `pmset -g log`.
    `run` defaults to `subprocess.run` resolved at call time (X5), so a monkeypatch of it reaches this function."""
    out = (run or subprocess.run)(["pmset", "-g", "log"], capture_output=True, text=True, timeout=120)
    problems = power_history_problems(out.returncode, out.stdout)  # K6: strict grammar
    epoch = [stamp_epoch(x) for x in (start, end)]
    return (qualify.battery_intervals(out.stdout, *epoch) if not problems else []), problems


def _receipt_path(spec):
    return Path(spec.receipt_dir) / f"{spec.name}.receipt.json"


def _write(spec, receipt):
    """L1: atomic, and never over an existing receipt (a refusal / rerun goes beside it as ``.refused-<epoch>``)."""
    import os
    import time

    d = Path(spec.receipt_dir)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{spec.name}.{os.getpid()}.{time.time_ns()}.tmp"
    tmp.write_text(json.dumps(receipt, indent=1, default=str) + "\n")
    path = _receipt_path(spec)
    try:
        while True:
            try:
                os.link(tmp, path)  # atomic, and fails if the name exists (never replaces a published receipt)
                break
            except FileExistsError:
                path = d / f"{spec.name}.refused-{time.time_ns()}.receipt.json"
    finally:
        tmp.unlink(missing_ok=True)
    return dict(receipt, _path=str(path))


def _guard_pre(spec, ops, repo_state, pins_check):
    pre = []
    if _receipt_path(spec).exists():
        pre.append(f"receipt exists: {_receipt_path(spec)} (a leg is run once)")
    state = repo_state()
    pre += pin_problems(state, spec) + destination_problems(spec.destinations)
    if spec.lever == "kv":
        pre += kv_registry_leg_problems(spec)
    elif spec.arm == "on":
        pre += registry_delta_problems(spec.registry_text, spec.off_registry_text, spec.model,
                                       allow_added_comments=spec.build != "s")
    elif spec.registry_text != spec.off_registry_text:
        pre.append("the OFF arm must serve the committed registry verbatim")
    pre += pins_check(spec.model, spec.role)
    if not ops.power_ok():
        pre.append("power / orphan gate failed at entry")
    busy = ops.busy_procs()
    if busy:
        pre.append("busy processes: " + "; ".join(busy)[:400])
    return pre, state


def _refuse(spec, receipt, exc):
    """K1: an exception or interrupt before the leg started is a receipted refusal (interrupts re-raised by the caller)."""
    return _write(spec, dict(receipt, verdict="NOT_STARTED", problems=[f"pre-check failed: {type(exc).__name__}: {exc}"],
                             speed_valid=False))


def _speed_from_power(battery_intervals, start, end):
    try:
        intervals, power_problems = battery_intervals(start, end)
    except Exception as exc:  # noqa: BLE001 — K6: an unreadable power history is a speed problem
        intervals, power_problems = [], [f"pmset -g log failed: {type(exc).__name__}: {exc}"]
    return [f"battery interval {a} -> {b}" for a, b in intervals] + list(power_problems)


def run_leg(spec, ops, *, run_driver, pins_check, watcher, battery_intervals, clock, repo_state):
    """One leg, fail closed; a receipt is written on EVERY path (K1) and an interrupt is re-raised after it."""
    from bench.p426_plan import seed_problems

    receipt = dict(name=spec.name, arm=spec.arm, kind=spec.kind, model=spec.model, problems=[], speed_problems=[],
                   pins=spec.pins)
    try:
        pre, receipt["state"] = _guard_pre(spec, ops, repo_state, pins_check)
        receipt["pre_state"] = ops.start_state()
    except BaseException as exc:  # noqa: BLE001
        refused = _refuse(spec, receipt, exc)
        if not isinstance(exc, Exception):
            raise
        return refused
    if pre:
        return _write(spec, dict(receipt, verdict="NOT_STARTED", problems=pre, speed_valid=False))
    problems, speed = [], []
    start = clock()
    receipt["started"] = start
    stop_watch, interrupted, watch = None, None, None
    served = sha256_text(spec.registry_text)
    try:
        receipt["router_pid"] = ops.start_router()
        if getattr(ops, "router_config_sha", None) != served:  # K2: the router started on the pinned file
            problems.append(f"served config {getattr(ops, 'router_config_sha', None)} != pinned {served}")
        ident = ops.load(spec.model)
        receipt["worker"] = ident
        problems += model_argv_problems(ident.get("cmdline"), spec.registry_text, spec.model)
        if spec.lever == "kv":
            problems += kv_worker_problems(ident.get("cmdline"), spec.arm)
        stop_watch = watcher(spec)
        log = Path(spec.server_log)
        offset = log.stat().st_size if log.exists() else 0  # E1: only this leg's records count
        prefix = f"p426-{spec.name}" if spec.lever == "mtp" else spec.name  # M76: the leg name is already `m76`-namespaced
        env = dict(ops.env_base(), MLX_BENCH_SESSION_PREFIX=prefix)  # K5: per-request identity
        rc = 0
        for argv in spec.driver_argvs or [spec.driver_argv]:  # A5: the per-item invocations in order, the first failure stops
            try:
                rc = run_driver(argv, env, spec.timeout_s, spec.cwd)
            except subprocess.TimeoutExpired as exc:  # G1: receipted, and every post-driver check still runs
                rc = None
                problems.append(f"driver timed out after {exc.timeout} s")
            if rc != 0:
                break
        tail = log.read_bytes()[offset:].decode("utf-8", errors="replace") if log.exists() else ""
        lines = tail.splitlines()
        log_found, receipt["log"] = log_problems(lines, spec.role, spec.expected_requests)
        problems += log_found
        if rc not in (0, None):
            problems.append(f"driver exit {rc}")
        if not ops.router_ok():
            problems.append("router identity / served config changed during the leg")
        now = ops.worker_ident(spec.model)
        if not now or (now["pid"], now["create_time"]) != (ident["pid"], ident["create_time"]):
            problems.append(f"worker identity changed: {ident.get('pid')} -> {now}")
        if spec.rows_paths is not None:
            rows, a5_extras, a5_problems = longctx_rows(spec)
            problems += a5_problems
        else:
            rows = read_rows(spec.rows_path)
        problems += membership_problems(spec.planned, rows, spec.row_key)
        problems += engagement_problems(spec.role, rows, spec.row_key)
        problems += seed_problems(spec.seeds or {}, rows, spec.row_key)
        extras, extra_problems = (a5_extras, []) if spec.rows_paths is not None else extra_ids_for(spec)
        problems += extra_problems + request_match_problems(rows, lines, extras)
        if not ops.power_ok():
            speed.append("power / orphan gate failed at exit")
    except BaseException as exc:  # noqa: BLE001 — K1: everything is receipted; interrupts re-raised below
        problems.append(f"{type(exc).__name__}: {exc}")
        if not isinstance(exc, Exception):
            interrupted = exc
    finally:
        if stop_watch:
            try:
                watch = stop_watch()
            except BaseException as exc:  # noqa: BLE001
                problems.append(f"watcher stop failed: {type(exc).__name__}: {exc}")
                interrupted = interrupted or (exc if not isinstance(exc, Exception) else None)
        try:  # G2: a teardown that fails or leaves :8000 bound invalidates the leg
            torn = ops.stop_stack()
            if torn not in (0, None):
                problems.append(f"teardown failed: stop_stack rc {torn}")
        except BaseException as exc:  # noqa: BLE001
            problems.append(f"teardown failed: {type(exc).__name__}: {exc}")
            interrupted = interrupted or (exc if not isinstance(exc, Exception) else None)
        end = clock()
        receipt.update(ended=end, watch=watch)
        try:  # K2: the frozen build must still be the one the leg started on
            exit_state = repo_state()
            if exit_state != receipt.get("state"):
                problems.append(f"build drift during the leg: {receipt.get('state')} -> {exit_state}")
        except BaseException as exc:  # noqa: BLE001
            problems.append(f"exit build check failed: {type(exc).__name__}: {exc}")
            interrupted = interrupted or (exc if not isinstance(exc, Exception) else None)
        try:  # K1: an interrupt during the power inspection still leads to the receipt
            speed += watch_problems(watch, start, end) + _speed_from_power(battery_intervals, start, end)
        except BaseException as exc:  # noqa: BLE001
            speed.append(f"power inspection failed: {type(exc).__name__}: {exc}")
            interrupted = interrupted or (exc if not isinstance(exc, Exception) else None)
        verdict = "INVALID" if problems else "VALID"
        final = _write(spec, dict(receipt, verdict=verdict, problems=problems, speed_problems=speed,
                                  speed_valid=verdict == "VALID" and not speed))
    if interrupted is not None:
        raise interrupted
    return final


def run_qualify_leg(spec, ops, *, run_driver, pins_check, battery_intervals, clock, repo_state, out_dir):
    """K3: the M1 leg — qualify runs in-process (its own worker, no router); the same pre-check, power and receipt rules,
    evidence = its report (the planned arm COMPLETED)."""
    from bench.p426_plan import qualify_problems

    receipt = dict(name=spec.name, arm=spec.arm, kind="qualify", model=spec.model, problems=[], speed_problems=[],
                   pins=spec.pins)
    try:
        pre, receipt["state"] = _guard_pre(spec, ops, repo_state, pins_check)
    except BaseException as exc:  # noqa: BLE001
        refused = _refuse(spec, receipt, exc)
        if not isinstance(exc, Exception):
            raise
        return refused
    if pre:
        return _write(spec, dict(receipt, verdict="NOT_STARTED", problems=pre, speed_valid=False))
    problems, speed, interrupted = [], [], None
    start = clock()
    try:
        rc = run_driver(spec.driver_argv, dict(ops.env_base()), spec.timeout_s, spec.cwd)
        if rc != 0:
            problems.append(f"qualify exit {rc}")
        report_path = Path(out_dir) / "report.json"
        report = json.loads(report_path.read_text()) if report_path.exists() else {}
        receipt["report"] = {k: report.get(k) for k in ("predictor", "entries", "reviewed_head", "registry_sha256",
                                                        "production") + (("certified_by",) if spec.lever == "kv" else ())}
        problems += qualify_problems(report, spec.model, spec.arm, (spec.pins or {}).get("production_ref"), lever=spec.lever)
        overlay = Path(out_dir) / f"overlay-{spec.model}.yaml"
        if spec.lever == "kv" and spec.arm != "n16" and not overlay.exists():
            receipt["overlay"] = dict(file=None, note="qualify --kv-arm --predictor on serves the arm registry without an overlay")
        elif spec.lever == "kv" or (spec.build != "s" and spec.arm == "on"):
            # T3 §4 (P504): qualify's own copy of the ON registry is the committed one (M76: every arm is MTP ON)
            served, committed = (hashlib.sha256(overlay.read_bytes()).hexdigest() if overlay.is_file() else None), sha256_text(spec.registry_text)
            receipt["overlay"] = dict(file=overlay.name, sha256=served, registry_on_sha256=committed)
            if served != committed:
                problems.append(f"{overlay.name} sha256 {served} != the ON worktree's main_models.yaml {committed}")
        if ops.busy_procs():
            speed.append("busy processes at exit")
    except BaseException as exc:  # noqa: BLE001
        problems.append(f"{type(exc).__name__}: {exc}")
        if not isinstance(exc, Exception):
            interrupted = exc
    finally:
        end = clock()
        try:
            if repo_state() != receipt.get("state"):
                problems.append("build drift during the leg")
            speed += _speed_from_power(battery_intervals, start, end)
        except BaseException as exc:  # noqa: BLE001
            problems.append(f"exit checks failed: {type(exc).__name__}: {exc}")
            interrupted = interrupted or (exc if not isinstance(exc, Exception) else None)
        verdict = "INVALID" if problems else "VALID"
        final = _write(spec, dict(receipt, started=start, ended=end, verdict=verdict, problems=problems,
                                  speed_problems=speed, speed_valid=verdict == "VALID" and not speed))
    if interrupted is not None:
        raise interrupted
    return final


# ------------------------------------------------------------------ the real effects (CLI)
def _real_driver(argv, env, timeout, cwd=None):
    return subprocess.run(argv, env=env, timeout=timeout, stdin=subprocess.DEVNULL, cwd=cwd).returncode


def _repo_state_for(repo):
    def git(*a, cwd=repo):
        return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, timeout=60).stdout.strip()

    def state():
        return dict(
            stack_head=git("rev-parse", "HEAD"),
            stack_clean=git("status", "--porcelain", "--untracked-files=no") == "",
            mlx_vlm=git("rev-parse", "HEAD", cwd=Path(repo) / "src" / "mlx-vlm"),
            mlx_serve=git("rev-parse", "HEAD", cwd=Path(repo) / "src" / "mlx-serve"),
        )

    return state


def _pins_check_for(fork_dev):
    sys.path.insert(0, str(fork_dev))
    from p369_phase2 import orchestrate

    pins = orchestrate.load_pins()

    def check(model, arm):
        entry = pins.get(model)
        if entry is None:
            return [f"{model}: no reviewed pins"]
        target = orchestrate.weights_record(entry["target"]["hf_path"])
        drafter = orchestrate.weights_record(entry["drafter"]["hf_path"]) if arm == "on" else entry["drafter"]
        return orchestrate.pins_problems(pins, model, target, drafter)

    return check


def _watcher_for(repo, total, out_dir, interval_s=None, startup_s=10.0):
    """P444: the watcher runs as a script from `benchmark/m1/`, so `bench` is importable only via PYTHONPATH; it tracks THIS
    leg process by pid (it is the watcher's parent, and macOS `pgrep` excludes ancestors); one that exits within `startup_s`
    raises — the leg is receipted INVALID before the driver runs."""
    import os

    def start(spec):
        receipt = Path(out_dir) / f"{spec.name}.power.json"
        bench_dir = str(Path(repo) / "benchmark")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in (bench_dir, os.environ.get("PYTHONPATH")) if p))
        proc = subprocess.Popen(
            [str(Path(repo) / ".venv-bench/bin/python"), str(Path(repo) / "benchmark/m1/bench_watch.py"),
             "--models", spec.model, "--bench", spec.kind, "--total", str(total),
             "--driver-pid", str(os.getpid()), "--out", str(Path(out_dir) / f"{spec.name}.watch.log"),
             "--rows-file", str(spec.rows_path), "--power-receipt", str(receipt), "--flat-escalate", "8",
             *(["--interval", str(interval_s)] if interval_s else [])],
            stdin=subprocess.DEVNULL, start_new_session=True, env=env, cwd=bench_dir,
        )
        deadline = time.monotonic() + startup_s
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"watcher exited at start (rc {proc.returncode})")
            time.sleep(0.25)

        def stop():
            exited_early = proc.poll() is not None
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
            log = Path(out_dir) / f"{spec.name}.watch.log"
            ticks = sum(1 for line in log.read_text().splitlines() if line.startswith("===== ") and "driver=" in line) if log.exists() else 0
            return dict(
                power_failure=json.loads(receipt.read_text()) if receipt.exists() else None,
                exited_early=exited_early,
                ticks=ticks,
            )

        return stop

    return start


FROZEN = "p426/frozen.json"  # K2: S's frozen-build record, under $STACK_WORKDIR (a label's: `p426_plan.frozen_path`)


def _cross_stage_problems(args, *, workdir):
    """S31-P13 (constraint 8): every path a KV leg writes or serves from (`--receipt-dir`, `--stack-root`, `--stack-root-off`)
    lies in the leg's stage (`p426_plan.stage_path_problems`, classified below `workdir` — the verified $STACK_WORKDIR);
    [] when all do."""
    from bench import p426_plan

    idn = p426_plan.identity(args.stage, getattr(args, "part", None))
    problems = []
    for flag in ("receipt_dir", "stack_root", "stack_root_off"):
        value = getattr(args, flag, None)
        if value:
            problems += p426_plan.identity_path_problems(idn, Path(value), "--" + flag.replace("_", "-"), workdir=workdir)
    return problems


def _main_kv(args, build, name):
    """M76 B3 (lever kv): the arm's own worktree serves its committed registry; the record is
    `$STACK_WORKDIR/m76/p426/frozen.<label>.json` (`p426_plan.kv_record_problems`); the delta's base is the recorded N16
    commit's registry (`git show` in the arm worktree); the same pre-leg, leg and receipt rules as under `mtp`."""
    import os

    from bench import p426_plan

    stub = LegSpec(name=name, arm=args.arm, kind=args.axis, model=None, registry_text="", off_registry_text="",
                   driver_argv=[], destinations=[], rows_path=None, planned=[], receipt_dir=Path(args.receipt_dir),
                   server_log=None, lever="kv")
    try:
        from bench.chain_ops import ChainOps

        if args.registry_on or args.stack_root_off:
            raise ValueError("--registry-on / --stack-root-off are retired under lever kv: each arm serves its worktree's "
                             "committed registry; the base is the recorded n16 commit")
        configured = os.environ.get("STACK_WORKDIR")
        if not configured or Path(configured).resolve() != Path(args.workdir).resolve():
            raise ValueError(f"--workdir {args.workdir} is not $STACK_WORKDIR ({configured})")
        repo = Path(args.stack_root).resolve()
        idn = p426_plan.identity(getattr(args, "stage", None), getattr(args, "part", None))
        stage = None if idn.default else idn                 # S31-P13: None = stage 3 (unchanged); else the stage-4 identity
        frozen_path = p426_plan.kv_frozen_path(Path(args.workdir).resolve(), build,
                                               **({"stage": stage} if stage is not None else {}))
        if not frozen_path.is_file():
            raise FileNotFoundError(f"frozen record {frozen_path} is missing")
        frozen_bytes = frozen_path.read_bytes()
        pins = dict(json.loads(frozen_bytes), frozen_sha=hashlib.sha256(frozen_bytes).hexdigest())
        refused = p426_plan.kv_record_problems(pins, build, (args.arm,), **({"stage": stage} if stage is not None else {}))
        if refused:
            raise ValueError(f"frozen record {frozen_path.name} is not build {build}'s: {'; '.join(refused)[:600]}")
        if idn is p426_plan.ST4P2:                        # S32-P20 constraint 14 / item 3: the refreshed worktree at the leg's
            dirty = p426_plan.refresh_execution_problems(  # start — clean, and its env manifests the frozen record's
                repo, idn, p426_plan.refresh_env_reference(pins, args.arm), f"the {args.arm} worktree")
            if dirty:
                raise ValueError("the arm worktree is not clean but for the allowlist or its env differs from the frozen "
                                 "record's (constraint 14): " + "; ".join(dirty))
        plan =p426_plan.plan_leg(repo, args.axis, args.arm, args.block, smoke=args.smoke, workdir=args.workdir,
                                  reviewed_head=pins.get("mlx_vlm"), production_ref=pins.get("production_ref"), build=build,
                                  lever="kv", tier=args.tier, certified_by=args.certified_by,
                                  **({"stage": stage} if stage is not None else {}))
        own_path = repo / "main_models.yaml"
        own_text = own_path.read_bytes().decode("utf-8")
        base = subprocess.run(["git", "-C", str(repo), "show", f"{pins[f'stack_head_{p426_plan.KV_REF}']}:main_models.yaml"],
                              capture_output=True, timeout=60)
        if base.returncode != 0:
            raise ValueError(f"the recorded {p426_plan.KV_REF} commit's main_models.yaml cannot be read in the arm worktree")
        rows_paths = plan.get("rows_paths")
        spec = LegSpec(
            name=name, arm=args.arm, kind=args.axis, model=plan["entry"], registry_text=own_text,
            off_registry_text=base.stdout.decode("utf-8"), driver_argv=plan["driver_argv"], build=build, lever="kv",
            destinations=p426_plan.existing_outputs(plan) + ([plan["rows_path"]] if plan.get("rows_path") else [])
            + list((rows_paths or {}).values()),
            rows_path=plan.get("rows_path"), planned=plan["planned"], receipt_dir=Path(args.receipt_dir),
            server_log=repo / "logs/mlx_vlm.log", timeout_s=args.timeout_s, row_key=plan["row_key"],
            expected_requests=plan["expected_requests"], expected_extra=plan["expected_extra"], seeds=plan["seeds"],
            pins=pins, cwd=plan["cwd"], driver_argvs=plan.get("driver_argvs"), rows_paths=rows_paths,
        )
        log_path = Path(args.receipt_dir) / f"{name}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)

        def log(msg):
            with log_path.open("a") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")

        ops = ChainOps(repo, Path(args.workdir), str(own_path), log, predictor="mtp", out_root=Path(args.receipt_dir))
        fork_dev = repo / "src" / "mlx-vlm" / "dev"
        sys.path.insert(0, str(fork_dev))
        from p369_phase2 import qualify

        def battery(start, end):
            return battery_window(start, end, qualify=qualify)

        base_state = _repo_state_for(repo)

        def repo_state():
            state = dict(base_state(), frozen_sha=hashlib.sha256(frozen_path.read_bytes()).hexdigest())
            live = p426_plan.arm_state(repo)
            state.update({k: live[k] for k in ("uv_lock_sha256", "bench_lock_sha256", "venvs")})
            return state

        common = dict(run_driver=_real_driver, pins_check=_pins_check_for(fork_dev), battery_intervals=battery,
                      clock=utc_stamp, repo_state=repo_state)
    except BaseException as exc:  # noqa: BLE001 — K1: planning / loading failures are receipted too
        _refuse(stub, dict(name=name, arm=args.arm, kind=args.axis, problems=[], speed_problems=[]), exc)
        if not isinstance(exc, Exception):
            raise
        print(f"[p426_leg] NOT_STARTED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if plan["kind"] == "qualify":
        receipt = run_qualify_leg(spec, ops, out_dir=plan["out_dir"], **common)
    else:
        receipt = run_leg(spec, ops, watcher=_watcher_for(repo, len(spec.planned), args.receipt_dir), **common)
    print(json.dumps({k: receipt.get(k) for k in ("name", "verdict", "speed_valid", "problems", "speed_problems")}, indent=1))
    return 0 if receipt["verdict"] == "VALID" else 1


def main(argv=None):
    """``--axis --arm (--block N | --smoke) --stack-root <frozen worktree> --workdir <STACK_WORKDIR> --registry-on <overlay>
    --receipt-dir <dir>``: the leg is PLANNED from ids.json (K3) and pinned to ``<workdir>/p426/frozen.json`` (K2); a failure
    before the leg starts still leaves a NOT_STARTED receipt (K1). ``--build <label>`` (T3 §4): the label's names, its
    ``frozen.<label>.json`` and its expected build; the arm is its own worktree (``--stack-root``; an ON leg also
    ``--stack-root-off``) and serves that worktree's committed registry — no ``--registry-on``."""
    import os
    import time

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--axis", required=True)
    ap.add_argument("--arm", required=True, choices=("off", "on", "n16", "x", "v"),
                    help="off / on (lever mtp); n16 / x / v (lever kv, M76)")
    sel = ap.add_mutually_exclusive_group(required=True)
    sel.add_argument("--block", type=int)
    sel.add_argument("--smoke", action="store_true")
    ap.add_argument("--stack-root", required=True, help="the arm's worktree (under a build label: its committed registry is served)")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--registry-on", help="build s only: the ON overlay written by bench.p426_overlay")
    ap.add_argument("--receipt-dir", required=True)
    ap.add_argument("--timeout-s", type=float, default=6 * 3600)
    ap.add_argument("--build", default="s", help="T3 §4: the build label (default s = S); S′ runs use s2")
    ap.add_argument("--stack-root-off", help="a label's ON leg: the OFF worktree whose committed registry is the delta's base")
    ap.add_argument("--lever", default="mtp", choices=("mtp", "kv"),
                    help="M76 B3: kv = an M76 KV arm (n16 / x / v, MTP ON) on build s3; the base is the recorded n16 commit")
    ap.add_argument("--tier", type=int, default=1, choices=(1, 2), help="lever kv, math500 / longctx: the tier")
    ap.add_argument("--certified-by", default=None, help="lever kv, a TQ4 arm's m1 leg: the stage-2 record (M76 B2)")
    ap.add_argument("--stage", type=int, default=None, choices=(3, 4),
                    help="lever kv, S31-P13: the M76 stage (default 3); 4 = an x / v leg on build s4 under the stage-4 names")
    ap.add_argument("--part", type=int, default=None, choices=(1, 2),
                    help="lever kv, S32-P5: with --stage 4, the part (default 1; 2 = an n16 / v leg under `m76-st4p2-…`)")
    args = ap.parse_args(argv)
    from bench import p426_plan

    try:
        build = p426_plan.check_build(args.build)
        lever = p426_plan.check_lever(args.lever)
        p426_plan.check_arm(lever, args.arm)
        if (args.stage is not None or args.part is not None) and lever != "kv":
            raise ValueError("--stage / --part are lever kv flags (M76)")   # S31-P13: any explicit value, before normalising
        idn = p426_plan.identity(args.stage, args.part)                   # S32-P5: `--part` only with `--stage 4`
        if args.stage == 3:
            args.stage = None                        # S31-P13: `--stage 3` is the default (stage 3, unchanged)
        if args.part == 1:
            args.part = None                         # S32-P5: `--part 1` is part 1
        if lever == "kv":
            p426_plan.check_kv_build(build)
            if not idn.default:
                p426_plan.check_stage_build(idn, build)
            if args.arm not in idn.pair:                 # S32-P5 P1: every identity's pair (stage 3: n16, x)
                raise ValueError(f"{idn.label} runs the arms {list(idn.pair)}, not {args.arm}")
        elif args.tier != 1 or args.certified_by:
            raise ValueError("--tier / --certified-by are lever kv flags")
    except ValueError as exc:
        print(f"[p426_leg] refused: {exc}", file=sys.stderr)
        return 2
    sel_ = "smoke" if args.smoke else args.block
    if lever == "kv":
        try:
            name = p426_plan.kv_leg_name(args.axis, args.arm, sel_, args.tier, **p426_plan.identity_kw(idn))
        except ValueError as exc:
            print(f"[p426_leg] refused: {exc}", file=sys.stderr)
            return 2
        configured = os.environ.get("STACK_WORKDIR")      # S31-P13: --workdir is verified before it classifies any path
        if not configured or Path(configured).resolve() != Path(args.workdir).resolve():
            print(f"[p426_leg] refused: --workdir {args.workdir} is not $STACK_WORKDIR", file=sys.stderr)
            return 2
        problems = _cross_stage_problems(args, workdir=Path(configured).resolve())  # before the receipted path
        if problems:
            print(f"[p426_leg] refused: {problems[0]}", file=sys.stderr)
            return 2
        return _main_kv(args, build, name)
    name = p426_plan.leg_name(args.axis, args.arm, sel_, build)
    stub = LegSpec(name=name, arm=args.arm, kind=args.axis, model=None, registry_text="", off_registry_text="",
                   driver_argv=[], destinations=[], rows_path=None, planned=[], receipt_dir=Path(args.receipt_dir),
                   server_log=None)
    try:
        from bench.chain_ops import ChainOps

        under_label = build != "s"
        if under_label and args.registry_on:
            raise ValueError(f"--registry-on is retired under build {build}: each arm serves its worktree's committed registry")
        if not under_label and not args.registry_on:
            raise ValueError("--registry-on is required under build s")
        if not under_label and args.stack_root_off:
            raise ValueError("--stack-root-off is for a build label")
        configured = os.environ.get("STACK_WORKDIR")
        if not configured or Path(configured).resolve() != Path(args.workdir).resolve():
            raise ValueError(f"--workdir {args.workdir} is not $STACK_WORKDIR ({configured})")
        repo = Path(args.stack_root).resolve()
        frozen_path = p426_plan.frozen_path(Path(args.workdir).resolve(), build)  # the label's one record, no other path
        if not frozen_path.is_file():
            raise FileNotFoundError(f"frozen record {frozen_path} is missing")
        frozen_bytes = frozen_path.read_bytes()  # K2: ONE snapshot, parsed and hashed
        pins = dict(json.loads(frozen_bytes), frozen_sha=hashlib.sha256(frozen_bytes).hexdigest())
        if under_label:
            refused = p426_plan.record_problems(pins, build)
            if refused:
                raise ValueError(f"frozen record {frozen_path.name} is not build {build}'s: {'; '.join(refused)[:600]}")
        plan = p426_plan.plan_leg(repo, args.axis, args.arm, args.block, smoke=args.smoke, workdir=args.workdir,
                                  reviewed_head=pins.get("mlx_vlm"), production_ref=pins.get("production_ref"), build=build)
        if under_label:
            off_root = Path(args.stack_root_off).resolve() if args.stack_root_off else None
            if args.arm == "off" and off_root not in (None, repo):
                raise ValueError("an OFF leg runs from the OFF worktree: --stack-root-off must be --stack-root")
            if args.arm == "on" and off_root is None:
                raise ValueError("an ON leg needs --stack-root-off (the OFF worktree's committed registry)")
            off_text = ((off_root or repo) / "main_models.yaml").read_bytes().decode("utf-8")
            on_path, own_text = repo / "main_models.yaml", (repo / "main_models.yaml").read_bytes().decode("utf-8")
        else:
            off_text = (repo / "main_models.yaml").read_bytes().decode("utf-8")
            on_path = Path(args.registry_on)
            own_text = on_path.read_bytes().decode("utf-8") if args.arm == "on" else off_text
        spec = LegSpec(
            name=name, arm=args.arm, kind=args.axis, model=plan["entry"],
            registry_text=own_text,
            off_registry_text=off_text, driver_argv=plan["driver_argv"], build=build,
            destinations=p426_plan.existing_outputs(plan) + ([plan["rows_path"]] if plan["rows_path"] else []),
            rows_path=plan["rows_path"], planned=plan["planned"], receipt_dir=Path(args.receipt_dir),
            server_log=repo / "logs/mlx_vlm.log", timeout_s=args.timeout_s, row_key=plan["row_key"],
            expected_requests=plan["expected_requests"], expected_extra=plan["expected_extra"], seeds=plan["seeds"],
            pins=pins, cwd=plan["cwd"],
        )
        log_path = Path(args.receipt_dir) / f"{name}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)

        def log(msg):
            with log_path.open("a") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")

        registry = str(on_path) if args.arm == "on" else str(repo / "main_models.yaml")
        ops = ChainOps(repo, Path(args.workdir), registry, log, predictor="mtp" if args.arm == "on" else "off",
                       out_root=Path(args.receipt_dir))
        fork_dev = repo / "src" / "mlx-vlm" / "dev"  # K2: the frozen build's own harness, never a sibling checkout
        sys.path.insert(0, str(fork_dev))
        from p369_phase2 import qualify

        def battery(start, end):
            return battery_window(start, end, qualify=qualify)

        base_state = _repo_state_for(repo)

        def repo_state():  # K2: the frozen record's current bytes are part of the build identity, at entry and exit
            state = dict(base_state(), frozen_sha=hashlib.sha256(frozen_path.read_bytes()).hexdigest())
            if under_label:  # T3 §4: the arm's locks and both venvs' versions are part of the identity too
                live = p426_plan.arm_state(repo)
                state.update({k: live[k] for k in ("uv_lock_sha256", "bench_lock_sha256", "venvs")})
            return state

        common = dict(run_driver=_real_driver, pins_check=_pins_check_for(fork_dev), battery_intervals=battery,
                      clock=utc_stamp, repo_state=repo_state)             # P590: the leg's stamps are UTC
    except BaseException as exc:  # noqa: BLE001 — K1: planning / loading failures are receipted too
        _refuse(stub, dict(name=name, arm=args.arm, kind=args.axis, problems=[], speed_problems=[]), exc)
        if not isinstance(exc, Exception):
            raise
        print(f"[p426_leg] NOT_STARTED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if plan["kind"] == "qualify":
        receipt = run_qualify_leg(spec, ops, out_dir=plan["out_dir"], **common)
    else:
        receipt = run_leg(spec, ops, watcher=_watcher_for(repo, len(spec.planned), args.receipt_dir), **common)
    print(json.dumps({k: receipt.get(k) for k in ("name", "verdict", "speed_valid", "problems", "speed_problems")}, indent=1))
    return 0 if receipt["verdict"] == "VALID" else 1


if __name__ == "__main__":
    sys.exit(main())
