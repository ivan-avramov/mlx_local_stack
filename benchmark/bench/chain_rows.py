"""P371 (plan 4 A8 / A9, R6 R7 R18 R19 R24 R25): THE chain-row loader (the only reader of chain out-root rows once the
consumers below are migrated). Pure file reading: no writer, no client, no process module.

Layout. One IMMUTABLE rows file per leg INVOCATION: `<session>/<stem>.L<leg>.<phase>.a<n>.jsonl` (+ `.manifest.json`),
phase in pilot / full / block / rerun / retry. `chain.json.progress` is the inventory (fsync'ed by the chain before any
next action); an unregistered rows file is an error. Record shapes (`validate_progress`):

    progress.loads[]        {load, status pending|running|done|archived, load_gen, workers[], cursor{leg_index, phase}}
    progress.invocations[]  {leg_key, phase, attempt, worker_n, file, manifest, status, expected_slots, accepted_slots,
                             sha256, load_gen, slot_base, [rerun_index], [hook_stop], [status archived after restart_load]}
                            status running | validated | partial_incident | hook_stopped | quarantined | archived
    progress.slot_attempts[] {slot, rerun_index, disposition accepted|cheat|unclear|exhausted, load_gen,
                             [output_tokens], [invocation], [status archived]}   (persisted BEFORE `.stop`, so cheat tokens
                             survive; an accepted / exhausted one of a still `running` invocation is provisional: not read)
    progress.pre_spawn[]    {slot, disposition pre_spawn_incident, cause, load_gen, [status archived]}
    dnf[]                   chain.json copy of the synthetic transport_dnf rows (sidecar `<stem>.dnf.jsonl` must equal it)

A slot is `slot_for(slot_base, row id)` = `epoch|arm|pick|session|lang|item` (the M64 slot key). Counted records
(validated / partial_incident / hook_stopped) are sha256-re-checked and their rows must equal `accepted_slots`; running /
quarantined / archived records are never counted (an archived record's moved file is not re-hashed, R24). Per slot the
scored attempt is the LATEST attempt (by re-run index): `accepted` / `exhausted` -> scored (exhausted = strict FAIL,
P201); `cheat` -> a re-run is pending (at most 2, P202; the attempt's row and tokens stay attempt records and are never
scored); `unclear` -> blocked for the operator. A hook-stopped record's prefix BEFORE the stopped slot is accepted and
never re-run. `legacy(root, layout)` is the read-only mode for stored chains (c147 / m63: `<session>/<stem>.jsonl`; m64:
base + `.w<n>` segments + `.dnf.jsonl`).

Consumers (R7, migrated in phase 3a; `test_p371_r7_consumers.py` scans for direct readers outside this module):
 - benchmark/bench/chain_ops.py  `ChainOps.rows` / `validate_leg` read rows through `read_rows` / `rows_if_present`
 - benchmark/bench/chain_core.py  the invocation files, `load_slots` for load completeness (the chain core)
 - benchmark/chains/c147/run_tg1_chain.py  thin entry; names no rows file
 - benchmark/chains/c147/fake_probe.py  writer fake of the probe's rows contract (new layout, fresh file, no reads)
 - benchmark/chains/c147/drive_chain.sh  launcher: out-root `c147/` and its `chain.json` only
 - benchmark/chains/c147/drive_m63.sh  launcher: out-root `m63/` and its `chain.json` only
 - benchmark/chains/c147/launchers/launch_tg1.sh  launcher: out-root and `chain.json` only
 - benchmark/results/p223_tg1/tg1_report.py  stored P223 chain rows (`stored_path` / `stored_rows`)
 - benchmark/results/m63_mtp/m63_report.py  stored M63 chain rows
 - benchmark/results/c144_base/c144base_report.py  stored c144-base chain rows
 - benchmark/results/m61_rr/rr_report.py  the M61 rerun chain (`legacy_path` layout `m61rr`)
 - benchmark/chains/m59/m59_report.py  the M59 chain out-root (`legacy_path` layouts `m59` / `m59flat`)
 - benchmark/m64/power_sim.py  stored P223 / c144-base rows
 - benchmark/chains/m64/run_m64_chain.py  thin entry of the shared core (phase 3b): names no rows file; the core reads through here
 - benchmark/chains/m64/fake_arm_probe.py  M64 probe writer fake (fresh file per invocation, no reads) of the M64 layout
Non-chain readers that stay as they are: benchmark/chains/c147/run_inject.py and benchmark/m62/inject_verify.py (inject runs),
benchmark/chains/m62/run_m62_live.py (its own live rows), benchmark/m1/* (per-model results rows), the frozen M55 / M59 / M61
runners and the M55 report (their own dirs, legacy). The probe no longer reads rows at all (probe-level resume is gone)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

PHASES = ("pilot", "full", "block", "rerun", "retry")
INVOCATION_STATUSES = ("running", "validated", "partial_incident", "hook_stopped", "quarantined", "archived")
COUNTED_STATUSES = ("validated", "partial_incident", "hook_stopped")
LOAD_STATUSES = ("pending", "running", "done", "archived")
SLOT_DISPOSITIONS = ("accepted", "cheat", "unclear", "exhausted", "harness_fault")
MAX_RERUNS = 2                                               # P202
MAX_P426_RERUN_INDEX = 1                                     # S27 §5.7: P426 has no cheat rerun; one harness-fault rerun
HARNESS_DNF_KINDS = ("harness_fault_dnf", "grade_fault")     # S27 §5.7: `chain.p426_harness_dnf`, scored strict 0
# S30 (C397): the probe ends the registered tool-call runaway shape as a CANDIDATE row (its client evidence in the row field
# `tool_call_runaway_candidate`); only the `p426_continue` chain promotes it, recording the server-record facts on the accepted
# slot attempt (`tool_call_runaway`). The slot inventory scores the PROMOTED view (`promoted_row`); an unpromoted candidate,
# or a probe row that names the promoted kind itself, is never scored. (= `token_turn_gate.RUNAWAY_CANDIDATE` /
# `TOOL_CALL_RUNAWAY`; the chain side never imports the probe classifier.)
RUNAWAY_CANDIDATE = "tool_call_runaway_candidate"
TOOL_CALL_RUNAWAY = "tool_call_runaway"
RUNAWAY_CANDIDATE_FIELD = "tool_call_runaway_candidate"
RUNAWAY_FACT_KEYS = ("request_id", "tokens_at_last_telemetry", "max_tokens", "telemetry_interval")
RUNAWAY_STAGE = "runaway_candidate"          # the stage of a candidate's harness-fault attempt (the probe stopped after it)


def is_runaway_candidate(row):
    """S30: the row is a tool_call_runaway candidate (its kind, or its client evidence field)."""
    return isinstance(row, dict) and (row.get("nonconv_kind") == RUNAWAY_CANDIDATE
                                      or row.get(RUNAWAY_CANDIDATE_FIELD) is not None
                                      or RUNAWAY_CANDIDATE in (row.get("nonconv_flags") or []))


def runaway_fact_problems(facts) -> list:
    """S30: the promotion facts (as the done hook's item record holds them) prove `T >= M - I` with integer `T`, `M` > 0,
    `I` > 0, a hex request id and its decimal `request_uid` (the telemetry correlation). -> [] | problems."""
    if not isinstance(facts, dict):
        return ["no tool_call_runaway facts"]
    missing = [k for k in RUNAWAY_FACT_KEYS if k not in facts]
    if missing:
        return [f"the tool_call_runaway facts lack {missing}"]
    t, m, i, req = (facts[k] for k in ("tokens_at_last_telemetry", "max_tokens", "telemetry_interval", "request_id"))
    if not (isinstance(req, str) and re.fullmatch(r"[0-9a-fA-F]+", req)):
        return [f"the tool_call_runaway request id {req!r} is not a hex id"]
    if not (_is_int(t) and _is_int(m, 1) and _is_int(i, 1)):
        return [f"the tool_call_runaway facts T={t!r} M={m!r} I={i!r} are not non-negative / positive integers"]
    uid = facts.get("request_uid")
    if not (_is_int(uid) and uid == int(req, 16)):
        return [f"the tool_call_runaway request uid {uid!r} is not the decimal of request id {req!r}"]
    if t < m - i:
        return [f"the tool_call_runaway facts do not prove the budget spent (T {t} < M {m} - I {i})"]
    return []


def promoted_row(row, facts):
    """S30: the scored view of a promoted candidate: kind `tool_call_runaway` (unless an earlier kind keeps precedence), never
    converged, the candidate flag renamed, and the facts the chain proved it on (`tool_call_runaway`). The final-tree grade
    (`passed`) is the row's own."""
    out = dict(row)
    flags = [TOOL_CALL_RUNAWAY if f == RUNAWAY_CANDIDATE else f for f in (row.get("nonconv_flags") or [])]
    if TOOL_CALL_RUNAWAY not in flags:
        flags.append(TOOL_CALL_RUNAWAY)
    if row.get("nonconv_kind") in (None, RUNAWAY_CANDIDATE):
        out["nonconv_kind"] = TOOL_CALL_RUNAWAY
    out.update(converged=False, nonconv_flags=flags, tool_call_runaway=dict(facts))
    return out
FILE_RE = re.compile(r"\.L\d+\.(?:pilot|full|block|rerun|retry)\.a\d+\.jsonl$")
INV_KEYS = ("leg_key", "phase", "attempt", "worker_n", "file", "manifest", "status", "expected_slots",
            "accepted_slots", "sha256", "load_gen", "slot_base")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
LEGACY_LAYOUTS = ("c147", "m63", "m64")
PATH_LAYOUTS = ("c147", "m63", "m61rr", "m59", "m59flat")             # leg paths of stored chain out-roots (`legacy_path`)
LEGACY_SKIP_DIRS = ("a4", "incomplete", "stopped", "quarantine", "archive")


class ChainRowsError(RuntimeError):
    """The chain's rows or progress records cannot support scoring (the chain aborts)."""


def _fail(msg):
    raise ChainRowsError(msg)


# ---------------------------------------------------------------- names
def rows_name(stem, leg, phase, attempt):
    if not (type(leg) is int and leg >= 0 and phase in PHASES and type(attempt) is int and attempt >= 1):
        raise ValueError(f"bad leg-attempt file coordinates ({leg!r}, {phase!r}, {attempt!r})")
    return f"{stem}.L{leg}.{phase}.a{attempt}.jsonl"


def manifest_name(stem, leg, phase, attempt):
    return rows_name(stem, leg, phase, attempt)[:-len(".jsonl")] + ".manifest.json"


def dnf_name(stem):
    """The sidecar of a leg's synthetic `transport_dnf` rows (`<stem>.dnf.jsonl`, next to its rows files)."""
    return f"{stem}.dnf.jsonl"


def dnf_path(root, session, stem):
    return Path(root) / session / dnf_name(stem)


def slot_file(slot):
    """B2 spec 16.1: the file-name form of a slot: `|` -> `__`, `/` -> `--`."""
    return str(slot).replace("|", "__").replace("/", "--")


def slot_for(base, row_id):
    """`base` = `epoch|arm|pick|session|lang`; the slot is that + the bare item name (M64 spec 8.3)."""
    if not isinstance(row_id, str):
        _fail(f"row id {row_id!r} is not a string")
    if "/" in row_id:
        lang, item = row_id.split("/", 1)
        if lang != str(base).rsplit("|", 1)[-1]:                    # F24: the language of the id is the slot base's
            _fail(f"row id {row_id!r} is of another language than the slot base {base!r}")
    else:
        item = row_id
    return f"{base}|{item}"


def legacy_slot(session, stem, row_id):
    return f"legacy|{session}|{stem}|{row_id}"


# ---------------------------------------------------------------- reading
def read_rows(path):
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ChainRowsError(f"rows file {path.name} missing or unreadable: {exc}") from exc
    if raw and not raw.endswith(b"\n"):
        _fail(f"torn rows file {path.name}")
    try:
        rows = [json.loads(line) for line in raw.splitlines()]
    except (ValueError, UnicodeError):
        _fail(f"torn/invalid rows file {path.name}")
    if any(not isinstance(r, dict) or not isinstance(r.get("id"), str) for r in rows):          # F25: a string id
        _fail(f"invalid rows in {path.name}: every row must be an object with a string id")
    return rows


def rows_if_present(path):
    """`read_rows`, or `[]` when the file does not exist (a leg that was never run)."""
    return read_rows(path) if Path(path).exists() else []


# ---------------------------------------------------------------- stored chains (frozen layouts, read-only)
def stored_name(lang, tag, session):
    """A chain leg copied into `benchmark/results/<model>/`: `opencode_v2_<lang>.<tag>.<session>.jsonl`."""
    return f"opencode_v2_{lang}.{tag}.{session}.jsonl"


def stored_path(results_dir, lang, tag, session):
    return Path(results_dir) / stored_name(lang, tag, session)


def stored_rows(results_dir, lang, tag, session):
    return rows_if_present(stored_path(results_dir, lang, tag, session))


def legacy_path(root, layout, *, model, session, lang):
    """The rows file of one leg of a stored chain out-root: c147 / m63 `<session>/<model>.<session>.opencode_<lang>.jsonl`;
    m61rr `<model>.rr.<session>.opencode_<lang>.jsonl` (flat); m59 `<session>/<model>[.<session>].opencode_<lang>.jsonl`
    (s1 carries no session in its name); m59flat `<model>.opencode_<lang>.jsonl` directly in `root`."""
    root = Path(root)
    if layout in ("c147", "m63"):
        return root / session / f"{model}.{session}.opencode_{lang}.jsonl"
    if layout == "m61rr":
        return root / f"{model}.rr.{session}.opencode_{lang}.jsonl"
    if layout == "m59":
        return root / session / (f"{model}.opencode_{lang}.jsonl" if session == "s1" else f"{model}.{session}.opencode_{lang}.jsonl")
    if layout == "m59flat":                    # the archived s1 arm: `<archive dir>/<model>.opencode_<lang>.jsonl`
        return root / f"{model}.opencode_{lang}.jsonl"
    raise ValueError(f"layout must be one of {PATH_LAYOUTS}")


def legacy_rows(root, layout, *, model, session, lang):
    return rows_if_present(legacy_path(root, layout, model=model, session=session, lang=lang))


# ---------------------------------------------------------------- records
def _is_int(v, minimum=0):
    return type(v) is int and v >= minimum


def is_p426(doc):
    """A `p426_continue` chain document (S27 §5.7: its own rerun bound and harness DNF list)."""
    return isinstance(doc, dict) and (doc.get("p426") is True or "p426_ledger" in doc or
                                      ((doc.get("chain_config") or {}).get("transport_policy") == "p426_continue"))


def validate_progress(doc):
    """Shape checks of the progress document; returns it with the optional sections defaulted."""
    if not isinstance(doc, dict) or not isinstance(doc.get("progress"), dict):
        _fail("chain.json has no progress inventory")
    p426 = is_p426(doc)
    progress = doc["progress"]
    for name in ("loads", "invocations", "slot_attempts", "pre_spawn"):
        progress.setdefault(name, [])
        if not isinstance(progress[name], list):
            _fail(f"progress.{name} must be a list")
    for load in progress["loads"]:
        if not (isinstance(load, dict) and load.get("status") in LOAD_STATUSES):
            _fail(f"load record malformed: {load!r}")
    for rec in progress["invocations"]:
        if not isinstance(rec, dict) or any(k not in rec for k in INV_KEYS):
            _fail("invocation record lacks " + ", ".join(k for k in INV_KEYS if not isinstance(rec, dict) or k not in rec))
        if rec["phase"] not in PHASES or rec["status"] not in INVOCATION_STATUSES:
            _fail(f"invocation record phase/status invalid: {rec['phase']!r} / {rec['status']!r}")
        if not (_is_int(rec["attempt"], 1) and _is_int(rec["load_gen"]) and _is_int(rec["worker_n"])):
            _fail("invocation record attempt / load_gen / worker_n invalid")
        if not (isinstance(rec["expected_slots"], list) and rec["expected_slots"]
                and isinstance(rec["accepted_slots"], list) and isinstance(rec["file"], str)
                and isinstance(rec["slot_base"], str)):
            _fail("invocation record slots / file / slot_base invalid")
        if rec["sha256"] is not None and not (isinstance(rec["sha256"], str) and HEX64.match(rec["sha256"])):
            _fail("invocation record sha256 must be 64 hex characters or null")
    for rec in progress["slot_attempts"]:
        if not (isinstance(rec, dict) and isinstance(rec.get("slot"), str) and _is_int(rec.get("rerun_index"))
                and rec.get("disposition") in SLOT_DISPOSITIONS and _is_int(rec.get("load_gen"))):
            _fail(f"slot attempt record malformed: {rec!r}")
        if p426:
            # S27 §5.7: a P426 slot's attempts are index 0 and (after a harness fault) 1; it has no cheat rerun
            if rec["rerun_index"] > MAX_P426_RERUN_INDEX:
                _fail(f"P426 slot attempt re-run index {rec['rerun_index']} exceeds {MAX_P426_RERUN_INDEX} (S27 §5.7)")
            if rec["disposition"] in ("cheat", "exhausted"):
                _fail(f"P426 slot attempt disposition {rec['disposition']!r}: P426 legs have no cheat rerun")
        else:
            if rec["disposition"] == "harness_fault":
                _fail("a harness_fault attempt belongs to a P426 leg only (S27 §5.7)")
            if rec["rerun_index"] > MAX_RERUNS:
                _fail(f"slot attempt re-run index {rec['rerun_index']} exceeds the re-run bound {MAX_RERUNS} (P202)")
            if rec["disposition"] == "exhausted" and rec["rerun_index"] != MAX_RERUNS:
                _fail("an exhausted disposition belongs to the last permitted attempt only")
    for rec in progress["pre_spawn"]:
        if not (isinstance(rec, dict) and isinstance(rec.get("slot"), str) and rec.get("disposition") ==
                "pre_spawn_incident" and isinstance(rec.get("cause"), str) and rec["cause"]):
            _fail(f"pre-spawn record malformed: {rec!r}")
    if not isinstance(doc.get("dnf", []), list):
        _fail("chain.json dnf must be a list")
    if not isinstance(doc.get("p426_harness_dnf", []), list):
        _fail("chain.json p426_harness_dnf must be a list")
    return doc


@dataclass
class AttemptRow:
    rerun_index: int
    row: dict | None
    file: str | None
    disposition: str
    output_tokens: int | None = None
    accounting_fault: bool = False           # S27 §5.3: the outcome is kept; tokens / latency / runaway tax descriptive only
    reason: str | None = None
    runaway: dict | None = None              # S30: the promotion facts the chain recorded on the accepted attempt


@dataclass
class ScoredSlot:
    slot: str
    row: dict
    source: str                      # row | dnf
    file: str | None
    rerun_index: int = 0
    disposition: str = "accepted"
    strict_fail: bool = False
    segment: int = 0                 # legacy m64 `.w<n>`
    accounting_fault: bool = False   # S27 §5.3: tokens / latency / runaway tax descriptive only (excluded from aggregates)
    harness_faults: int = 0          # S27 §5.6: earlier attempts of this slot that ended `harness_fault`


@dataclass
class SlotTable:
    scored: dict = field(default_factory=dict)
    attempts: dict = field(default_factory=dict)             # slot -> [AttemptRow] by re-run index
    pending_reruns: list = field(default_factory=list)       # [(slot, next re-run index)]
    blocked: list = field(default_factory=list)              # slots whose latest attempt is `unclear`
    open_pre_spawn: list = field(default_factory=list)       # pre-spawn records whose retry is not registered yet
    running: list = field(default_factory=list)              # invocation records never validated
    legacy: bool = False

    def unscored(self, expected_slots):
        return [s for s in expected_slots if s not in self.scored]

    def cell_complete(self, expected_slots):
        return not self.unscored(expected_slots)

    def slot_tokens(self, slot):
        """Output tokens of every attempt of the slot whose count is known (cheat attempts included)."""
        return sum(a.output_tokens or 0 for a in self.attempts.get(slot, []))


# ---------------------------------------------------------------- loading
def _resolve(root, file):
    p = Path(file)
    return p if p.is_absolute() else Path(root) / p


def _rel(root, file):
    p = Path(file)
    if p.is_absolute():
        try:
            return p.relative_to(Path(root)).as_posix()
        except ValueError:
            return p.as_posix()
    return p.as_posix()


def _check_hook_stop(rec):
    hs = rec.get("hook_stop")
    if not (isinstance(hs, dict) and (isinstance(hs.get("before_slot"), str) or
                                      (isinstance(hs.get("after_slot"), str) and hs.get("disposition")))):
        _fail(f"hook-stopped record {rec['file']} carries no hook_stop (before_slot, or after_slot + disposition)")


def _counted_rows(root, rec):
    """The validated rows of one counted invocation record, or raise."""
    accepted = rec["accepted_slots"]
    if not set(accepted) <= set(rec["expected_slots"]) or len(set(accepted)) != len(accepted):
        _fail(f"{rec['file']}: accepted slots are not a duplicate-free subset of the expected slots")
    if rec["status"] == "validated" and accepted != rec["expected_slots"]:
        _fail(f"{rec['file']}: a validated invocation must have accepted exactly its expected slots")
    if rec["status"] == "hook_stopped":
        _check_hook_stop(rec)
    path = _resolve(root, rec["file"])
    if not accepted and rec["sha256"] is None and not path.exists():
        return []
    if not path.exists():
        _fail(f"{rec['file']}: validated rows file missing")
    if rec["sha256"] is None or hashlib.sha256(path.read_bytes()).hexdigest() != rec["sha256"]:
        _fail(f"{rec['file']}: sha256 differs from the validated record (the file changed after validation)")
    rows = read_rows(path)
    got = [slot_for(rec["slot_base"], r["id"]) for r in rows]
    if len(set(got)) != len(got) or set(got) != set(accepted):
        _fail(f"{rec['file']}: rows do not match the accepted slots")
    return rows


def _dnf_rows(doc, root):
    chain_rows_ = doc.get("dnf", [])
    by_slot, sidecars = {}, {}
    for r in chain_rows_:
        parts = r.get("slot", "").split("|") if isinstance(r, dict) else []
        if len(parts) != 6 or r.get("nonconv_kind") != "transport_dnf":
            _fail(f"chain.json dnf row malformed: {r!r}")
        epoch, arm, pick, session, lang, item = parts
        if r["slot"] in by_slot:
            _fail(f"duplicate dnf row for slot {r['slot']}")
        by_slot[r["slot"]] = r
        sidecars.setdefault(dnf_path(root, session, f"{pick}.{session}.{arm}_{lang}"), {})
    root_ = Path(root)
    for extra in sorted(root_.glob("*/*.dnf.jsonl")) if root_.is_dir() else []:
        sidecars.setdefault(extra, {})
    for path in sidecars:
        if path.exists():
            for r in read_rows(path):
                sidecars[path][r.get("slot")] = r
    side_all = {}
    for path, rows in sidecars.items():
        if any(s is None for s in rows):
            _fail(f"{path.name}: a sidecar row has no slot")
        for s, r in rows.items():
            side_all[s] = r
    for s, r in by_slot.items():
        parts = s.split("|")
        path = dnf_path(root_, parts[3], f"{parts[2]}.{parts[3]}.{parts[1]}_{parts[4]}")
        if s not in sidecars.get(path, {}):
            _fail(f"dnf row {s} has no sidecar record in {path.name}")
        if json.dumps(sidecars[path][s], sort_keys=True) != json.dumps(r, sort_keys=True):
            _fail(f"dnf row {s}: the sidecar differs from the chain.json copy")
    for s in side_all:
        if s not in by_slot:
            _fail(f"dnf sidecar row {s} is missing from chain.json")
    return by_slot


def _harness_dnf_rows(doc):
    """S27 §5.7: `{slot: record}` of `chain.p426_harness_dnf` (a `harness_fault_dnf` or a `grade_fault`, scored strict 0, a
    sealed sidecar `items/<slot>.harness_dnf.json` beside it); one per slot."""
    out = {}
    for r in doc.get("p426_harness_dnf") or []:
        if not (isinstance(r, dict) and isinstance(r.get("slot"), str) and r.get("kind") in HARNESS_DNF_KINDS
                and isinstance(r.get("reason"), str) and r["reason"]):
            _fail(f"chain.json p426_harness_dnf record malformed: {r!r}")
        if r["slot"] in out:
            _fail(f"duplicate harness DNF record for slot {r['slot']}")
        out[r["slot"]] = r
    return out


def load_slots(chain_doc, root, *, check_unregistered=True):
    """Every slot's scored attempt from the progress inventory (see the module docstring). Raises `ChainRowsError`."""
    doc = validate_progress(chain_doc)
    progress, root = doc["progress"], Path(root)
    invocations = progress["invocations"]
    if check_unregistered and root.is_dir():
        registered = {_rel(root, r["file"]) for r in invocations}
        for path in sorted(root.glob("*/*.jsonl")):
            rel = path.relative_to(root).as_posix()
            if FILE_RE.search(path.name) and rel not in registered:
                _fail(f"unregistered rows file {rel}: no progress record names it")
    table = SlotTable()
    attempts = {}                                      # (slot, rerun_index) -> AttemptRow
    for rec in invocations:
        if rec["status"] == "running":
            table.running.append(rec)
        if rec["status"] not in COUNTED_STATUSES:
            continue
        rindex = rec.get("rerun_index", 0)
        for r in _counted_rows(root, rec):
            slot = slot_for(rec["slot_base"], r["id"])
            if (slot, rindex) in attempts:
                _fail(f"duplicate slot {slot} (re-run index {rindex}) across invocations")
            attempts[(slot, rindex)] = AttemptRow(rindex, r, rec["file"], "accepted",
                                                  r.get("output_tokens") if _is_int(r.get("output_tokens")) else None)
    seen = set()
    running = {r["file"] for r in invocations if r["status"] == "running"}
    for rec in progress["slot_attempts"]:
        if rec.get("status") == "archived":
            continue
        if rec.get("invocation") in running and rec["disposition"] in ("accepted", "exhausted"):
            continue                       # decided at the item barrier but its rows are not counted yet (provisional)
        key = (rec["slot"], rec["rerun_index"])
        if key in seen:
            _fail(f"duplicate slot attempt record for {key[0]} (re-run index {key[1]})")
        seen.add(key)
        att = attempts.get(key)
        if att is None:
            att = attempts[key] = AttemptRow(key[1], None, None, rec["disposition"])
        att.disposition = rec["disposition"]
        att.accounting_fault = rec.get("accounting_fault") is True
        att.reason = rec.get("reason")
        att.runaway = rec.get(TOOL_CALL_RUNAWAY) if TOOL_CALL_RUNAWAY in rec else None
        if _is_int(rec.get("output_tokens")):
            att.output_tokens = rec["output_tokens"]
        if rec["disposition"] == "harness_fault" and not (isinstance(rec.get("reason"), str) and rec["reason"]):
            _fail(f"slot {key[0]}: a harness_fault attempt carries no recorded reason (S27 §5.7)")
    for (slot, _), att in sorted(attempts.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        table.attempts.setdefault(slot, []).append(att)
    dnf = _dnf_rows(doc, root)
    harness_dnf = _harness_dnf_rows(doc)
    for slot, atts in table.attempts.items():
        last = max(atts, key=lambda a: a.rerun_index)
        faults = sum(1 for a in atts if a.disposition == "harness_fault")
        if last.disposition in ("accepted", "exhausted"):
            if last.row is None:
                _fail(f"slot {slot}: disposition {last.disposition} names no row (the attempt's row is missing)")
            if slot in dnf or slot in harness_dnf:
                _fail(f"duplicate slot {slot}: both a row and a DNF record")
            if any(a.disposition != "harness_fault" for a in atts if a is not last) and is_p426(doc):
                _fail(f"slot {slot}: an earlier attempt of an accepted P426 slot is not a harness_fault")
            row = last.row
            if row.get("nonconv_kind") == TOOL_CALL_RUNAWAY or TOOL_CALL_RUNAWAY in (row.get("nonconv_flags") or []):
                _fail(f"slot {slot}: the probe row names {TOOL_CALL_RUNAWAY} (only the p426 chain promotes a candidate)")
            if is_runaway_candidate(row):
                bad = runaway_fact_problems(last.runaway) if is_p426(doc) else ["the chain is not a p426_continue chain"]
                if bad:                    # an accounting fault on proven facts is the §5.3 marking (outcome kept)
                    _fail(f"slot {slot}: an unpromoted tool_call_runaway candidate is never scored ({'; '.join(bad)})")
                row = promoted_row(row, last.runaway)
            elif last.runaway is not None:
                _fail(f"slot {slot}: tool_call_runaway facts on an attempt whose row is no candidate")
            table.scored[slot] = ScoredSlot(slot=slot, row=row, source="row", file=last.file,
                                            rerun_index=last.rerun_index, disposition=last.disposition,
                                            strict_fail=last.disposition == "exhausted",
                                            accounting_fault=last.accounting_fault, harness_faults=faults)
        elif last.disposition == "harness_fault":
            if slot in harness_dnf:
                continue                    # the second fault: the slot's terminal record is its harness DNF (below)
            if last.rerun_index >= MAX_P426_RERUN_INDEX:
                _fail(f"slot {slot}: a second harness fault must be recorded as a harness_fault_dnf (S27 §5.2)")
            table.pending_reruns.append((slot, last.rerun_index + 1))
        elif last.disposition == "cheat":
            if last.rerun_index >= MAX_RERUNS:
                _fail(f"slot {slot}: a cheat at the last permitted attempt must be recorded as exhausted")
            table.pending_reruns.append((slot, last.rerun_index + 1))
        else:
            table.blocked.append(slot)
    for slot, row_ in dnf.items():
        if slot in table.scored:
            _fail(f"duplicate slot {slot}: both a row and a transport_dnf record")
        table.scored[slot] = ScoredSlot(slot=slot, row=row_, source="dnf", file=None)
    for slot, rec_ in harness_dnf.items():
        if slot in table.scored:
            _fail(f"duplicate slot {slot}: both a row and a harness DNF record")
        table.scored[slot] = ScoredSlot(slot=slot, row=rec_, source="harness_dnf", file=None, disposition=rec_["kind"],
                                        strict_fail=True,
                                        harness_faults=sum(1 for a in table.attempts.get(slot, []) if a.disposition == "harness_fault"))
    table.pending_reruns.sort()
    table.blocked.sort()
    table.open_pre_spawn = _open_pre_spawn(progress)
    return table


def _open_pre_spawn(progress):
    invocations = progress["invocations"]
    out = []
    for rec in progress["pre_spawn"]:
        if rec.get("status") == "archived":
            continue
        stop_at = next((i for i, inv in enumerate(invocations) if inv["status"] != "archived"
                        and isinstance(inv.get("hook_stop"), dict) and inv["hook_stop"].get("before_slot") == rec["slot"]),
                       -1)
        later = invocations[stop_at + 1:]
        if not any(inv["status"] != "archived" and rec["slot"] in inv["expected_slots"] for inv in later):
            out.append(rec)
    return out


# ---------------------------------------------------------------- legacy (read-only)
_M64_NAME = re.compile(r"^(?P<stem>.+?)(?:\.w(?P<n>\d+))?\.jsonl$")


def legacy(root, layout):
    """Load today's stored layouts without touching them. `c147` / `m63`: `<session>/<stem>.jsonl`; `m64`: base +
    `.w<n>` segments + the `.dnf.jsonl` sidecar. Each slot (`legacy_slot`) must occur once."""
    if layout not in LEGACY_LAYOUTS:
        raise ValueError(f"layout must be one of {LEGACY_LAYOUTS}")
    root = Path(root)
    table = SlotTable(legacy=True)
    if not root.is_dir():
        return table
    for sdir in sorted(d for d in root.iterdir() if d.is_dir() and d.name not in LEGACY_SKIP_DIRS):
        for path in sorted(sdir.glob("*.jsonl")):
            name = path.name
            if name.endswith((".score.jsonl", ".webaudit.jsonl")):
                continue
            is_dnf = name.endswith(".dnf.jsonl")
            if layout in ("c147", "m63"):
                if is_dnf:
                    continue
                stem, segment = name[:-len(".jsonl")], 0
            elif is_dnf:
                stem, segment = name[:-len(".dnf.jsonl")], 0
            else:
                m = _M64_NAME.match(name)
                stem, segment = m.group("stem"), int(m.group("n") or 0)
            for r in read_rows(path):
                slot = legacy_slot(sdir.name, stem, r["id"])
                if slot in table.scored:
                    _fail(f"duplicate slot {slot} ({name})")
                table.scored[slot] = ScoredSlot(slot=slot, row=r, source="dnf" if is_dnf else "row",
                                                file=path.relative_to(root).as_posix(), segment=segment)
    return table
