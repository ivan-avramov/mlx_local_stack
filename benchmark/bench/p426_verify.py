"""P613 B8 — the P426 pair verifier (step 1: axis A7, the Wave 2c tg1 pairs).

Decides which ON / OFF attempt pairs under `<results_root>/wave2/` are comparable. Fail closed: a structural problem raises
`RefusalError` (nothing is written); a pair that breaks a rule is listed with `accepted: false` and every reason.

Rules (spec `docs/specs/p613-b8-b6-signals.md` v2 §3, step-1 contract `docs/specs/p613-step1-contract.md`):
  1  `leg.json` state VALID (self-hash, leg name); a deny-listed or missing attempt refuses.
  2  dossier `differences` fields within ALLOWED_DIFFERENCES; `chain.json` campaign_core commit == `v8_base` off / on commit.
  3  pair keys (session, id) present in both arms with equal `sampler_seed` (a DNF slot without a row carries no seed);
     a one-sided or seed-mismatched key is rejected alone; differing schedules (schedule.json sha256 with the
     arm-identity fields ARM_SCHEDULE_FIELDS removed) reject the pair.
  4  `speed_valid` on both legs (a power-invalid pair stays a quality pair, labelled "power-invalid").
  5  dossier present, self-hash OK, verdict PASS, names exactly the two attempts (and their HARVEST / receipt file shas);
     every HARVEST `main` file re-verifies against `results_root`.
  7  identity key = the row's `final_tree.manifest_sha256` when it equals the item's HARVEST "main" final-tree manifest
     published_sha256 (else null); ON == OFF (both non-null) marks the key `identical: true`.
Every row needs exactly one item record (`items/*.json`, not `*.ready.json` / `*.dnf.*`) slotted to it.

CLI: `python -m bench.p426_verify a7 --results-root <dir> --out <B8.json>`; rc 0 written, rc 2 `REFUSED: <reason>`.

Step 2 (`docs/specs/p613-step2-contract.md`): `verify_wave1` (A1 math500, A2 cjudge, A3 vision, A4 reasoning, M1; rules
1-4 and 7 per (kind, block)), `cross_wave` (rule 6) and `verify_all` (one record: A7 + Wave 1 + rule 6).
CLI: `python -m bench.p426_verify all --results-root <p426 dir> --rows-root <results dir> --repo <git top> --out <B8.json>`.

M76 B4b-2 (`docs/specs/m76-b4b2-a8-consumers.md` v1.5): `--lever kv all --pair n16,x` also writes `B8-A8.json` beside `--out`
when `m76/wave2.tg2/run` holds the tg2 KV pair's v8 record (`verify_a8_kv`); `B8.json` never includes A8.
"""
from __future__ import annotations

import argparse
import contextlib
import contextvars
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

from bench import chain_rows as cr
from bench.p426_harvest import _canon_sha

AXIS = "A7"
SESSIONS_PAIRED = ("s1", "s2")
SESSIONS_DIAGNOSTIC = ("pilot", "reload")
SESSIONS = SESSIONS_PAIRED + SESSIONS_DIAGNOSTIC
ALLOWED_DIFFERENCES = ("snapshots.drafter", "argv.worker")
WAVE = "wave2"
REPO_PREFIX = "benchmark/results/p426/"           # HARVEST `published` paths are repo-relative; results_root mirrors this dir
ATTEMPT_RE = re.compile(r"^tg1-p426-(off|on)-(pilot|s1|s2|reload)\.a(\d+)$")
DENY_PATTERNS = (
    (re.compile(r"smoke"), "a smoke member"),
    (re.compile(r"(^|/)archive(/|$)"), "an archive/ member"),
    (re.compile(r"(^|/)wave2\.v8-"), "a superseded wave2.v8-* member"),
    (re.compile(r"(^|/)wave1(/|$)"), "a wave1/ (S build) member"),
    (re.compile(r"(^|[/.])p426-(off|on)-"), "an S-build p426-{off,on}-* tune"),
)
# Fix 12: absolute / home-relative path tokens in a rejection reason are masked (public repo).
PATH_TOKEN_RE = re.compile(r"(?<![\w.\-/~$])(?:~[\w.\-]*|\$\{?HOME\}?)?/[^\s'\"`,;()\[\]{}<>]+")


def mask_paths(text):
    """The one masking helper for Wave 1 rejection reasons: every absolute or home-relative path token → `<path>`."""
    return PATH_TOKEN_RE.sub("<path>", str(text))


class RefusalError(Exception):
    """A structural problem: missing / unreadable required file, duplicate row key, row count != planned slots, deny-listed
    member. A rejected pair is NOT a refusal."""


# ------------------------------------------------------------------------------------------------------------ file access
class Reader:
    """Reads files under `results_root`, recording `{relpath: sha256}` of every byte string read."""

    def __init__(self, results_root, confine=False):
        """`confine` (Wave 1, fix 5): every input must resolve (symlinks followed) under the resolved root, else
        refusal (committed-only inputs). The step-1 A7 reader keeps confine=False (unchanged)."""
        self.root = Path(results_root)
        self.inputs = {}
        self.confine = confine

    def rel(self, path):
        return Path(path).relative_to(self.root).as_posix()

    def check_confined(self, path, what):
        if not self.confine:
            return
        try:
            Path(path).resolve().relative_to(self.root.resolve())
        except (OSError, ValueError, RuntimeError):
            raise RefusalError(f"{what}: input {self._safe_rel(path)} resolves outside rows_root") from None

    def read_bytes(self, path, what):
        path = Path(path)
        self.check_confined(path, what)
        try:
            data = path.read_bytes()
        except (OSError, ValueError) as exc:
            raise RefusalError(f"{what}: required file {self._safe_rel(path)} is missing or unreadable "
                               f"({type(exc).__name__})") from None
        self.inputs[self.rel(path)] = hashlib.sha256(data).hexdigest()
        return data

    def try_read_bytes(self, path):
        """None when the file is absent (a rule, not a refusal, decides what that means)."""
        path = Path(path)
        if not path.is_file():
            return None
        return self.read_bytes(path, self._safe_rel(path))

    def read_json(self, path, what):
        data = self.read_bytes(path, what)
        return _parse_json(data, f"{what} ({self._safe_rel(path)})")

    def _safe_rel(self, path):
        try:
            return self.rel(path)
        except ValueError:
            return Path(path).name


def _parse_json(data, what):
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RefusalError(f"{what}: unreadable JSON") from None


def self_hash_ok(doc):
    return isinstance(doc, dict) and isinstance(doc.get("sha256"), str) and doc["sha256"] == _canon_sha(doc)


# ----------------------------------------------------------------------------------------------------------- members
def check_member_name(name, where):
    """Refuse a pair member that is not a plain Wave 2 attempt name or that matches the deny-list."""
    if not isinstance(name, str) or not name:
        raise RefusalError(f"{where}: attempt name {name!r} is not a string")
    for pattern, what in DENY_PATTERNS:
        if pattern.search(name):
            raise RefusalError(f"{where}: {name} is deny-listed ({what})")
    if "/" in name or "\\" in name or name.startswith(".") or not ATTEMPT_RE.match(name):
        raise RefusalError(f"{where}: {name!r} is not a wave2 tg1-p426-{{off,on}}-<session>.a<k> attempt name")
    return ATTEMPT_RE.match(name)


def attempt_dir(results_root, name, where):
    root = Path(results_root)
    check_member_name(name, where)
    path = root / WAVE / name
    if not path.is_dir():
        raise RefusalError(f"{where}: attempt {WAVE}/{name} is missing")
    try:
        resolved_parent = path.resolve().parent
    except OSError:
        raise RefusalError(f"{where}: attempt {WAVE}/{name} is unreadable") from None
    if resolved_parent != (root / WAVE).resolve():
        raise RefusalError(f"{where}: attempt {WAVE}/{name} resolves outside {WAVE}/ (deny-listed)")
    return path


def leg_name(attempt):
    return attempt.rsplit(".a", 1)[0]


def attempt_no(attempt):
    return int(attempt.rsplit(".a", 1)[1])


# ------------------------------------------------------------------------------------------------------------- loading
def planned_slots(schedule, where):
    """(count, [ids]) — count = Σ len(names) over blocks[].legs[].invocations[]; ids from `expect` (else lang/name).
    An invocation whose `expect` (an id list or a count, when present) disagrees with len(names) refuses."""
    try:
        count, ids = 0, []
        for block in schedule["blocks"]:
            for leg in block["legs"]:
                for inv in leg["invocations"]:
                    names = list(inv["names"])
                    count += len(names)
                    expect = inv.get("expect")
                    if expect is None:
                        ids.extend(f"{leg['lang']}/{n}" for n in names)
                        continue
                    if isinstance(expect, bool) or not isinstance(expect, (int, list)):
                        raise RefusalError(f"{where}: schedule.json invocation expect {expect!r} is neither a count "
                                           f"nor an id list")
                    n_expect = expect if isinstance(expect, int) else len(expect)
                    if n_expect != len(names):
                        raise RefusalError(f"{where}: schedule.json invocation expect {n_expect} != len(names) "
                                           f"{len(names)}")
                    ids.extend(list(expect) if isinstance(expect, list) else [f"{leg['lang']}/{n}" for n in names])
    except (KeyError, TypeError):
        raise RefusalError(f"{where}: schedule.json has no blocks[].legs[].invocations[].names") from None
    return count, ids


def _is_dnf_file(path):
    return ".dnf." in Path(path).name


def session_rows(reader, sdir, session, where, chain=None):
    """{id: row} from `<sdir>/*.jsonl` (excluding `*.dnf.*`), parsed by `bench.chain_rows.read_rows` (the one chain-row reader:
    torn-file and row-shape rules, P617); refuses on a missing directory, a bad row, a duplicate key. S30: an id with a
    tool_call_runaway candidate row or with more than one row is read from the chain's slot inventory (`session_slots`)."""
    return session_slots(reader, sdir, session, where, chain=chain)[0]


def session_slots(reader, sdir, session, where, chain=None):
    """`(rows, slots)`: `rows` as `session_rows`; `slots` {id: {slot, index, reruns}} of every id resolved through the chain's
    slot inventory (`chain_rows.load_slots`, `chain` = the attempt's chain.json, else `<sdir>/../chain.json`). S30: an id is
    resolved there when one of its rows is a tool_call_runaway candidate or it has more than one row (a discarded candidate's
    row beside its rerun's): its row is the scored slot's (the accepted attempt; a promoted candidate as promoted), every
    other row of the id must be the row of a superseded harness-fault attempt of that slot; anything the inventory does not
    explain refuses (a true duplicate, an unpromoted candidate). Ids with one plain row read exactly as before."""
    if not sdir.is_dir():
        raise RefusalError(f"{where}: session directory {reader._safe_rel(sdir)} is missing")
    files = [f for f in sorted(sdir.glob("*.jsonl")) if not _is_dnf_file(f)]
    if not files:
        raise RefusalError(f"{where}: no row files in {reader._safe_rel(sdir)}")
    occurrences = {}
    for f in files:
        rel = reader.rel(f)
        reader.read_bytes(f, f"{where} rows")                 # records the input sha256 (B8 staleness)
        try:
            parsed = cr.read_rows(f)
        except cr.ChainRowsError as exc:
            raise RefusalError(f"{where}: {rel}: {exc}") from None
        for row in parsed:
            rid = row.get("id")
            if not isinstance(rid, str) or "/" not in rid:
                raise RefusalError(f"{where}: {rel}: a row has no `<language>/<item>` id ({rid!r})")
            seed = row.get("sampler_seed")
            if not isinstance(seed, int) or isinstance(seed, bool):
                raise RefusalError(f"{where}: {rel}: row {rid} has no integer sampler_seed")
            occurrences.setdefault(rid, []).append((rel, f, row))
    rows = {rid: occ[0][2] for rid, occ in occurrences.items()}
    hd_ids = set()                                     # S30: the harness_fault_dnf slots chain.json records (when given)
    for r in (chain.get("p426_harness_dnf") or []) if isinstance(chain, dict) else []:
        if isinstance(r, dict) and isinstance(r.get("slot"), str) and _slot_session(r["slot"]) == session:
            hd_ids.add(_slot_iid(r["slot"]))
    resolve = sorted(rid for rid, occ in occurrences.items()
                     if len(occ) > 1 or rid in hd_ids or any(cr.is_runaway_candidate(r) for _rel, _f, r in occ))
    if not resolve:
        return rows, {}
    slots = _inventory_rows(reader, sdir, chain, session, {rid: occurrences[rid] for rid in resolve}, where)
    for rid, s in slots.items():
        row = s.pop("row")
        if row is None:                                # a harness DNF slot: no row (its record is the DNF)
            rows.pop(rid, None)
        else:
            rows[rid] = row
    return rows, slots


def load_dnf(chain, rows, session, where):
    """{id: record} of this session's `chain.json` `p426_dnf` slots that have no row."""
    dnf_records = chain.get("p426_dnf") or []
    if not isinstance(dnf_records, list):
        raise RefusalError(f"{where}: chain.json p426_dnf is not a list")
    dnf = {}
    for rec in dnf_records:
        if not isinstance(rec, dict):
            raise RefusalError(f"{where}: chain.json p426_dnf holds a non-object")
        if rec.get("session", session) != session:
            continue
        did = _dnf_id(rec, where)
        if did not in rows:
            dnf[did] = rec
    return dnf


def check_planned(rows, dnf, schedule, where):
    """(count, ids); refuses unless rows + DNF slots are exactly the planned slots."""
    count, ids = planned_slots(schedule, where)
    if len(set(ids)) != len(ids):
        raise RefusalError(f"{where}: schedule.json plans a slot twice")
    if len(rows) + len(dnf) != count:
        raise RefusalError(f"{where}: row count {len(rows)} (+{len(dnf)} DNF) != planned slots {count}")
    stray = sorted((set(rows) | set(dnf)) - set(ids))
    if stray:
        raise RefusalError(f"{where}: rows outside the planned slots: {stray}")
    return count, ids


_SIDECAR_SUFFIXES = (".harness_dnf.json", ".accounting.json")


def p426_sidecars(reader, path, chain, session, rows, dnf, where):
    """S30: the accounting (`<slot>[.r<i>].accounting.json`) and harness-DNF (`<slot>.harness_dnf.json`) sidecars of an attempt,
    verified exactly as the A8 loader verifies them: the slot inventory (`_a8_inventory`: each harness DNF's sidecar sealed and
    equal to chain.json's record) and the accounting record (`_a8_accounting`: list entry + sidecar, markers, the shared
    validator; an orphan refuses). None when the attempt holds neither (no sidecar file, no `p426_harness_dnf` /
    `p426_accounting_faults` entry): the reader stays as before. Else `dict(harness_dnf {id: record}, accounting {id: {...}})`;
    the flat rows must be the inventory's rows, a harness-DNF sidecar of no harness-DNF slot of this session refuses."""
    idir = path / "items"
    files = sorted(f.name for f in idir.glob("*.json") if f.name.endswith(_SIDECAR_SUFFIXES)) if idir.is_dir() else []
    if not files and not chain.get("p426_harness_dnf") and not chain.get("p426_accounting_faults"):
        return None
    inv_rows, _files, _tdnf, hdnf, slots, reasons = _a8_inventory(reader, path, chain, session, where)
    if reasons:
        raise RefusalError(f"{where}: the chain.json slot inventory: " + "; ".join(reasons))
    if inv_rows != rows:
        diff = sorted(i for i in set(inv_rows) | set(rows) if inv_rows.get(i) != rows.get(i))
        raise RefusalError(f"{where}: the rows on disk are not the chain.json slot inventory's rows: {diff}")
    want = {f"{cr.slot_file(r['slot'])}.harness_dnf.json" for r in hdnf.values()}
    stray = sorted(n for n in files if n.endswith(".harness_dnf.json") and n not in want)
    if stray:
        raise RefusalError(f"{where}: harness DNF sidecar(s) of no harness-DNF slot of session {session}: {stray}")
    accounting = _a8_accounting(reader, path, chain, rows, dict(dnf, **hdnf), slots, where)
    return dict(harness_dnf=hdnf, accounting=accounting)


def load_items(reader, idir, session, rows, dnf, where, slots=None, sidecars=None):
    """{id: item record}. Every row needs exactly one record whose `slot` names (session, language, item) and whose file
    name ends `__<session>__<language>__<item>.json`; a missing, duplicate or mis-slotted record refuses. A DNF slot needs
    none. S30: an id the slot inventory resolved (`slots`, from `session_slots`) takes its accepted attempt's record
    (`<slot>.json` / `<slot>.r<i>.json`); a record of one of its superseded harness-fault attempts is read and ignored.
    `sidecars` (`p426_sidecars`, verified): its accounting / harness-DNF sidecar files are skipped (as the A8 loader skips
    them) and an accounting-fault row whose sidecar stands for it needs no item record; without it a sidecar refuses."""
    from bench import p426_hooks as ph

    slots = slots or {}
    accounting = (sidecars or {}).get("accounting") or {}
    skip = (".ready.json",) + (_SIDECAR_SUFFIXES if sidecars is not None else ())
    items = {}
    files = []
    if idir.is_dir():
        files = [f for f in sorted(idir.glob("*.json")) if not f.name.endswith(skip) and not _is_dnf_file(f)]
    for f in files:
        rel = reader.rel(f)
        rec = reader.read_json(f, f"{where} item record")
        slot = rec.get("slot") if isinstance(rec, dict) else None
        if not isinstance(slot, str) or slot.count("|") < 2:
            raise RefusalError(f"{where}: item record {rel} has no slot")
        s_session, s_lang, s_item = slot.split("|")[-3:]
        iid = f"{s_lang}/{s_item}"
        if s_session != session:
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: slot session {s_session!r} != {session!r}")
        resolved = slots.get(iid)
        if resolved is not None and slot == resolved["slot"]:
            k = next((i for i in [resolved["index"], *resolved["reruns"]]
                      if i is not None and f.name == ph.record_name(slot, i, "json")), None)
            if k is None:
                raise RefusalError(f"{where}: item record {rel} is mis-slotted: file name names no attempt of slot {slot!r}")
            if k != resolved["index"]:
                continue                                 # a superseded harness-fault attempt's record: read, not used
        elif not f.name.endswith(f"__{s_session}__{s_lang}__{s_item}.json"):
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: file name does not match slot {slot!r}")
        if iid not in rows and iid not in dnf:
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: ({session}, {iid}) is not a planned slot")
        if iid in items:
            raise RefusalError(f"{where}: duplicate item record for ({session}, {iid})")
        items[iid] = rec
    missing = sorted(set(rows) - set(items) - set(accounting))
    if missing:
        raise RefusalError(f"{where}: no item record for row(s) {missing}")
    return items


def _dnf_id(rec, where):
    lang, item = rec.get("language"), rec.get("item")
    if isinstance(lang, str) and isinstance(item, str):
        return f"{lang}/{item}"
    slot = rec.get("slot")
    if isinstance(slot, str) and slot.count("|") >= 2:
        parts = slot.split("|")
        return f"{parts[-2]}/{parts[-1]}"
    raise RefusalError(f"{where}: a p426_dnf record names no language / item / slot")


def load_attempt(reader, name, session, where):
    """Read one attempt. Returns a dict with its records, rows by id, DNF-only ids, item records by id. Refuses on a
    missing / unreadable required file, a duplicate row key, or a row set != the planned slots."""
    path = attempt_dir(reader.root, name, where)
    leg = reader.read_json(path / "leg.json", f"{where} leg.json")
    chain = reader.read_json(path / "chain.json", f"{where} chain.json")
    harvest = reader.read_json(path / "HARVEST.json", f"{where} HARVEST.json")
    schedule = reader.read_json(path / "schedule.json", f"{where} schedule.json")
    for doc, what in ((leg, "leg.json"), (chain, "chain.json"), (harvest, "HARVEST.json"), (schedule, "schedule.json")):
        if not isinstance(doc, dict):
            raise RefusalError(f"{where}: {what} is not an object")
    rows, slots = session_slots(reader, path / session, session, where, chain=chain)
    dnf = load_dnf(chain, rows, session, where)
    sidecars = p426_sidecars(reader, path, chain, session, rows, dnf, where)
    dnf.update((sidecars or {}).get("harness_dnf") or {})
    count, ids = check_planned(rows, dnf, schedule, where)
    items = load_items(reader, path / "items", session, rows, dnf, where, slots=slots, sidecars=sidecars)
    _a8_runaway_check(rows, items, where)              # S30: a promoted row stands on its accepted attempt's item record
    schedule_sha = reader.inputs[reader.rel(path / "schedule.json")]
    return dict(name=name, path=path, leg=leg, chain=chain, harvest=harvest, schedule=schedule, rows=rows, dnf=dnf,
                items=items, planned=count, planned_ids=ids, schedule_sha256=schedule_sha,
                **_sidecar_fields(sidecars))


def _sidecar_fields(sidecars):
    """The attempt fields of `p426_sidecars` (absent: as before)."""
    if sidecars is None:
        return {}
    return dict(harness_dnf=sorted(sidecars["harness_dnf"]), accounting=sidecars["accounting"])


ARM_SCHEDULE_FIELDS = ("predictor", "blocks[].legs[].draft_kind")


def schedule_plan_sha(schedule):
    """sha256 of schedule.json with the arm-identity fields (ARM_SCHEDULE_FIELDS) removed; equal plans → equal shas."""
    doc = json.loads(json.dumps(schedule))
    doc.pop("predictor", None)
    for block in doc.get("blocks") or []:
        for leg in (block.get("legs") or []) if isinstance(block, dict) else []:
            if isinstance(leg, dict):
                leg.pop("draft_kind", None)
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def harvest_manifests(att, prefix=REPO_PREFIX, namespace=WAVE):
    """{id: [(run_id, published_sha256)]} of the attempt's HARVEST destination-"main" final-tree manifests
    (`<REPO_PREFIX><namespace>/<attempt>/evidence/<run_id>/<language>__<item>.final_tree/manifest.json`; M76 lever kv:
    `prefix` = `KV_REPO_PREFIX`; B4b-2: `namespace` = the axis' (`KV_AXES`))."""
    pat = re.compile(r"^" + re.escape(f"{prefix}{namespace}/{att['name']}/evidence/")
                     + r"([^/]+)/([^/]+?)__([^/]+)\.final_tree/manifest\.json$")
    out = {}
    files = att["harvest"].get("files") if isinstance(att["harvest"], dict) else None
    for f in files if isinstance(files, list) else []:
        if not isinstance(f, dict) or f.get("destination") != "main" or not isinstance(f.get("published"), str):
            continue
        m = pat.match(f["published"])
        if m:
            out.setdefault(f"{m.group(2)}/{m.group(3)}", []).append((m.group(1), f.get("published_sha256")))
    return out


def manifest_sha(row, rid=None, manifests=None):
    """Rule 7 identity: the row's `final_tree.manifest_sha256`, counted only when it equals the published_sha256 of the
    HARVEST destination-"main" final-tree manifest for that item (the row's run id when its manifest path names one);
    otherwise None. With `manifests` None the raw row value is returned."""
    tree = row.get("final_tree") if row is not None else None
    if not (isinstance(tree, dict) and isinstance(tree.get("manifest_sha256"), str)):
        return None
    sha = tree["manifest_sha256"]
    if manifests is None:
        return sha
    cands = list(manifests.get(rid, []))
    lang, _, item = (rid or "").partition("/")
    mpath = tree.get("manifest")
    if isinstance(mpath, str):
        p = Path(mpath)
        if p.name == "manifest.json" and p.parent.name == f"{lang}__{item}.final_tree" and "." in p.parent.parent.name:
            run_id = p.parent.parent.name.rsplit(".", 1)[1]
            cands = [c for c in cands if c[0] == run_id]
    if len(cands) != 1 or cands[0][1] != sha:
        return None
    return sha


def pair_keys(session, off, on, prefix=REPO_PREFIX, namespace=WAVE):
    """Rule 3 + rule 7. Returns (accepted [{key, identical, off_manifest_sha256, on_manifest_sha256}], rejected)."""
    accepted, rejected = [], []
    man_off, man_on = harvest_manifests(off, prefix, namespace), harvest_manifests(on, prefix, namespace)
    ids = sorted(set(off["rows"]) | set(off["dnf"]) | set(on["rows"]) | set(on["dnf"]))
    for rid in ids:
        key = [session, rid]
        in_off = rid in off["rows"] or rid in off["dnf"]
        in_on = rid in on["rows"] or rid in on["dnf"]
        if not in_off or not in_on:
            rejected.append(dict(key=key, reason=f"missing slot: absent in {'off' if not in_off else 'on'}"))
            continue
        ro, rn = off["rows"].get(rid), on["rows"].get(rid)
        if ro is not None and rn is not None and ro["sampler_seed"] != rn["sampler_seed"]:
            rejected.append(dict(key=key, reason=f"seed mismatch: off {ro['sampler_seed']} on {rn['sampler_seed']}"))
            continue
        mo, mn = manifest_sha(ro, rid, man_off), manifest_sha(rn, rid, man_on)
        accepted.append(dict(key=key, identical=mo is not None and mo == mn, off_manifest_sha256=mo,
                             on_manifest_sha256=mn))
    return accepted, rejected


# --------------------------------------------------------------------------------------------------------------- rules
def _leg_reasons(arm, att):
    leg, name = att["leg"], att["name"]
    reasons = []
    if leg.get("state") != "VALID":
        reasons.append(f"rule 1: {arm} {name} leg.json state {leg.get('state')!r} != 'VALID'")
    if not self_hash_ok(leg):
        reasons.append(f"rule 1: {arm} {name} leg.json self-hash {leg.get('sha256')!r} != {_canon_sha(leg)}")
    if "leg" in leg and leg["leg"] != leg_name(name):
        reasons.append(f"rule 1: {arm} {name} leg.json leg {leg['leg']!r} != {leg_name(name)!r}")
    if "attempt" in leg and leg["attempt"] != attempt_no(name):
        reasons.append(f"rule 1: {arm} {name} leg.json attempt {leg['attempt']!r} != {attempt_no(name)}")
    return reasons


def _harvest_reasons(reader, arm, att):
    h, name = att["harvest"], att["name"]
    reasons = []
    if not self_hash_ok(h):
        reasons.append(f"rule 5: {arm} {name} HARVEST.json self-hash {h.get('sha256')!r} != {_canon_sha(h)}")
    if "leg" in h and h["leg"] != leg_name(name):
        reasons.append(f"rule 5: {arm} {name} HARVEST.json leg {h['leg']!r} != {leg_name(name)!r}")
    files = h.get("files")
    if not isinstance(files, list):
        return reasons + [f"rule 5: {arm} {name} HARVEST.json has no files list"]
    for f in files:
        if not isinstance(f, dict) or f.get("destination") != "main":
            continue
        pub, want = f.get("published"), f.get("published_sha256")
        if not isinstance(pub, str) or not pub.startswith(REPO_PREFIX) or ".." in pub.split("/"):
            reasons.append(f"rule 5: {arm} {name} HARVEST main file {pub!r} is not under {REPO_PREFIX}")
            continue
        data = reader.try_read_bytes(reader.root / pub[len(REPO_PREFIX):])
        if data is None:
            reasons.append(f"rule 5: {arm} {name} HARVEST main file {pub[len(REPO_PREFIX):]} is missing")
            continue
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            reasons.append(f"rule 5: {arm} {name} HARVEST main file {pub[len(REPO_PREFIX):]} sha256 {got} != "
                           f"published_sha256 {want}")
    return reasons


def _dossier_reasons(reader, session, dossier_rel, off, on):
    path = reader.root / WAVE / dossier_rel
    data = reader.try_read_bytes(path)
    if data is None:
        return [f"rule 5: dossier {WAVE}/{dossier_rel} is missing"], None
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return [f"rule 5: dossier {WAVE}/{dossier_rel} is unreadable JSON"], None
    if not isinstance(doc, dict):
        return [f"rule 5: dossier {WAVE}/{dossier_rel} is not an object"], None
    reasons = []
    if not self_hash_ok(doc):
        reasons.append(f"rule 5: dossier self-hash {doc.get('sha256')!r} != {_canon_sha(doc)}")
    if doc.get("verdict") != "PASS":
        reasons.append(f"rule 5: dossier verdict {doc.get('verdict')!r} != 'PASS'")
    if doc.get("pair") != session:
        reasons.append(f"rule 5: dossier pair {doc.get('pair')!r} != {session!r}")
    arms = doc.get("arms") if isinstance(doc.get("arms"), dict) else {}
    if sorted(arms) != ["off", "on"]:
        reasons.append(f"rule 5: dossier arms {sorted(arms)} != ['off', 'on']")
    for arm, att in (("off", off), ("on", on)):
        rec = arms.get(arm) if isinstance(arms.get(arm), dict) else {}
        if rec.get("attempt") != att["name"]:
            reasons.append(f"rule 5: dossier arms.{arm}.attempt {rec.get('attempt')!r} != {att['name']!r}")
        h_sha = reader.inputs.get(reader.rel(att["path"] / "HARVEST.json"))
        if rec.get("harvest_sha256") != h_sha:
            reasons.append(f"rule 5: dossier arms.{arm}.harvest_sha256 {rec.get('harvest_sha256')!r} != "
                           f"{att['name']}/HARVEST.json {h_sha}")
        r_data = reader.try_read_bytes(att["path"] / "receipt.json")
        r_sha = hashlib.sha256(r_data).hexdigest() if r_data is not None else None
        if rec.get("receipt_sha256") != r_sha:
            reasons.append(f"rule 5: dossier arms.{arm}.receipt_sha256 {rec.get('receipt_sha256')!r} != "
                           f"{att['name']}/receipt.json {r_sha}")
    diffs = doc.get("differences")
    if not isinstance(diffs, list):
        reasons.append("rule 2: dossier differences is not a list")
    else:
        fields = [d.get("field") if isinstance(d, dict) else None for d in diffs]
        extra = sorted({str(f) for f in fields if f not in ALLOWED_DIFFERENCES})
        if extra:
            reasons.append(f"rule 2: dossier differences {extra} outside the allowed {list(ALLOWED_DIFFERENCES)}")
    return reasons, doc


def _commit_reasons(v8, arm, att):
    want = v8.get(f"{arm}_commit")
    try:
        got = att["chain"]["artifacts"]["campaign_core"]["commit"]
    except (KeyError, TypeError):
        got = None
    if got is None or got != want:
        return [f"rule 2: {arm} {att['name']} chain.json campaign_core commit {got!r} != v8_base {arm}_commit {want!r}"]
    return []


PAIR_RECORD_META = ("pair", "dossier", "published", "verdict")


def _pair_arms(record):
    """{arm: attempt name} of one sequence.json pair record (every non-meta string field)."""
    return {k: v for k, v in record.items() if k not in PAIR_RECORD_META and isinstance(v, str) and ".a" in v}


def _sequence_pair_and_superseded(seq, session, namespace=WAVE):
    """S26-P15: (the pair record of `session` whose attempts are, per arm, the highest-numbered attempt of that leg in sequence.json's
    legs; the superseded records' arms). A labelled rerun adds a record per attempt; exactly one record must name the latest attempts,
    else refuse (never fall back to an earlier attempt)."""
    pairs = seq.get("pairs") if isinstance(seq, dict) else None
    if not isinstance(pairs, list):
        raise RefusalError(f"{namespace}/run/sequence.json has no pairs list")
    hits = [p for p in pairs if isinstance(p, dict) and p.get("pair") == session]
    if not hits:
        raise RefusalError(f"{namespace}/run/sequence.json names 0 pair records for {session} (need exactly 1)")
    latest = {}
    for leg in seq.get("legs") or []:
        if isinstance(leg, dict) and isinstance(leg.get("leg"), str) and isinstance(leg.get("attempt"), int):
            latest[leg["leg"]] = max(latest.get(leg["leg"], 0), leg["attempt"])

    def is_latest(record):
        arms = _pair_arms(record)
        try:
            return bool(arms) and all(attempt_no(a) == latest.get(leg_name(a)) for a in arms.values())
        except (ValueError, IndexError):
            return False
    chosen = [p for p in hits if is_latest(p)]
    if len(chosen) != 1:
        raise RefusalError(f"{namespace}/run/sequence.json names {len(chosen)} pair records of the latest attempts for {session} "
                           f"(need exactly 1; {len(hits)} record(s) for {session})")
    return chosen[0], [_pair_arms(p) for p in hits if p is not chosen[0]]



def _supersede_reasons(reader, seq, superseded, chosen, where, namespace=WAVE):
    """S26-P15b (r1 Sol P1–P4): for each arm's chosen attempt `<leg>.aN`, every earlier attempt `<leg>.a1 … a(N-1)` must exist with a
    self-hash-verified leg.json that is NOT clean (state not VALID, or speed_valid not True), and sequence.json `reruns` must record a
    non-empty reason for EVERY hop k -> k+1. Anchored on the chosen name (already member-validated), never on which pair records
    survive; anything missing, unreadable or unsealed fails closed. [] when allowed; else rule-3 reasons (the session pair is
    rejected, never silently replaced). `superseded` is reported by the caller; it does not decide."""
    reasons = []
    reruns = [r for r in (seq.get("reruns") or []) if isinstance(r, dict)]
    for arm, name in sorted(chosen.items()):
        leg, n = leg_name(name), attempt_no(name)
        for k in range(1, n):
            old = f"{leg}.a{k}"
            att = reader.root / namespace / old
            if att.is_symlink() or not att.is_dir() or att.resolve().parent != (reader.root / namespace).resolve():
                reasons.append(f"rule 3: {name} replaced {old}, which is missing or outside {namespace}/")
                doc = False
            else:
                try:
                    doc = reader.read_json(att / "leg.json", f"{where} {arm} earlier attempt {old} leg.json")
                except RefusalError:
                    doc = None
            if doc is False:
                pass
            elif not isinstance(doc, dict) or not self_hash_ok(doc):
                reasons.append(f"rule 3: {name} replaced {old}, whose leg.json is missing, unreadable or not self-hash-verified")
            elif doc.get("leg") != leg or doc.get("attempt") != k:
                reasons.append(f"rule 3: {old}/leg.json is not the record of {old} (leg {doc.get('leg')!r}, attempt {doc.get('attempt')!r})")
            elif doc.get("state") == "VALID" and doc.get("speed_valid") is True:
                reasons.append(f"rule 3: {name} superseded a clean attempt {old} (VALID and speed-valid); a rerun may replace only an "
                               "invalid or speed-invalid attempt")
            rec = [r for r in reruns if r.get("leg") == leg and r.get("attempt") == k + 1]
            if not rec or not isinstance(rec[-1].get("reason"), str) or not rec[-1]["reason"].strip():
                reasons.append(f"rule 3: {leg}.a{k + 1} has no recorded rerun reason in sequence.json reruns")
    return reasons


def _sequence_leg_reasons(seq, arm, name):
    reasons = []
    for leg in seq.get("legs") or []:
        if isinstance(leg, dict) and leg.get("leg") == leg_name(name) and leg.get("attempt") == attempt_no(name):
            if leg.get("state") != "VALID":
                reasons.append(f"rule 1: {arm} {name} sequence.json leg state {leg.get('state')!r} != 'VALID'")
    return reasons


def v8_suite_receipt_reasons(v8, repo, arm):
    """S32-P24 (3): the v8's recorded stack suite receipt rule re-applied (`p426_freeze.recorded_suite_receipt_problems`); a v8
    without a rule-(b) binding (rule (a)) gives none, so a record without one verifies as before."""
    from bench.p426_freeze import SUITE_RECEIPT_BINDING, recorded_suite_receipt_problems

    if not isinstance(v8, dict) or SUITE_RECEIPT_BINDING not in v8:
        return []
    return [f"rule 2: v8_base.json stack suite receipt: {p}" for p in recorded_suite_receipt_problems(v8, repo=repo, arm=arm)]


def verify_a7(results_root):
    """B8 for axis A7: one record per session (s1 / s2 paired; pilot / reload diagnostic)."""
    reader = Reader(results_root)
    run = reader.root / WAVE / "run"
    v8 = reader.read_json(run / "v8_base.json", "wave2/run/v8_base.json")
    seq = reader.read_json(run / "sequence.json", "wave2/run/sequence.json")
    if not isinstance(v8, dict) or not isinstance(seq, dict):
        raise RefusalError("wave2/run/v8_base.json or sequence.json is not an object")
    v8_reasons = [] if self_hash_ok(v8) else [f"rule 2: v8_base.json self-hash {v8.get('sha256')!r} != {_canon_sha(v8)}"]
    v8_reasons += v8_suite_receipt_reasons(v8, None, None)        # S32-P24: an MTP pair has no rule (b)
    out_pairs = []
    for session in SESSIONS:
        sp, superseded = _sequence_pair_and_superseded(seq, session)
        names = {}
        for arm in ("off", "on"):
            name = sp.get(arm)
            m = check_member_name(name, f"pair {session} {arm}")
            if m.group(1) != arm or m.group(2) != session:
                raise RefusalError(f"pair {session} {arm}: attempt {name} is not a {arm}-{session} attempt")
            names[arm] = name
        off = load_attempt(reader, names["off"], session, f"pair {session} off {names['off']}")
        on = load_attempt(reader, names["on"], session, f"pair {session} on {names['on']}")
        reasons = list(v8_reasons) + _supersede_reasons(reader, seq, superseded, names, f"pair {session}")
        for arm, att in (("off", off), ("on", on)):
            reasons += _leg_reasons(arm, att) + _sequence_leg_reasons(seq, arm, att["name"])
        for arm, att in (("off", off), ("on", on)):
            reasons += _commit_reasons(v8, arm, att)
        dossier_rel = sp.get("dossier") or f"pairs/{session}__off-a1__on-a1.json"
        if not isinstance(dossier_rel, str) or not dossier_rel.startswith("pairs/") or ".." in dossier_rel.split("/"):
            raise RefusalError(f"pair {session}: sequence dossier path {dossier_rel!r} is not under wave2/pairs/")
        d_reasons, _doc = _dossier_reasons(reader, session, dossier_rel, off, on)
        reasons += d_reasons
        for arm, att in (("off", off), ("on", on)):
            reasons += _harvest_reasons(reader, arm, att)
        plan_off, plan_on = schedule_plan_sha(off["schedule"]), schedule_plan_sha(on["schedule"])
        if plan_off != plan_on:
            reasons.append(f"rule 3: schedules differ (off schedule.json sha256 {off['schedule_sha256']} plan "
                           f"{plan_off}, on sha256 {on['schedule_sha256']} plan {plan_on})")
        keys, keys_rejected = pair_keys(session, off, on)
        speed_valid = off["leg"].get("speed_valid") is True and on["leg"].get("speed_valid") is True
        labels = [] if speed_valid else ["power-invalid"]
        rec = dict(pair=session, off=names["off"], on=names["on"], **({"superseded": superseded} if superseded else {}),
                   accepted=not reasons, reasons=reasons,
                   keys_accepted=len(keys), keys_rejected=keys_rejected, keys=keys,
                   identical=sum(1 for k in keys if k["identical"]), speed_valid=speed_valid, labels=labels,
                   dossier=f"{WAVE}/{dossier_rel}",
                   speed_reason=dict(off=off["leg"].get("speed_reason"), on=on["leg"].get("speed_reason")))
        if session in SESSIONS_DIAGNOSTIC:
            rec["role"] = "diagnostic"
        else:
            rec["role"] = "pair"
        out_pairs.append(rec)
    return dict(axis=AXIS, generator="bench.p426_verify", inputs=dict(sorted(reader.inputs.items())), pairs=out_pairs,
                v8_base=dict(sha256=v8.get("sha256"), off_commit=v8.get("off_commit"), on_commit=v8.get("on_commit"),
                             gitlinks=v8.get("gitlinks")),
                allowed_differences=list(ALLOWED_DIFFERENCES))


# ===================================================================================================== Wave 1 (step 2)
# Contract `docs/specs/p613-step2-contract.md`: Wave 1 adapters (A1 math500, A2 cjudge, A3 vision, A4 reasoning, M1),
# rules 1-4 and 7 per (kind, block) pair, the rule-6 cross-wave code check, and one `all` record (A7 + Wave 1).
ENTRY = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
W1 = "wave1.s2"
W1_KINDS = ("math500", "cjudge", "vision", "reasoning", "m1")
W1_AXIS = {"math500": "A1", "cjudge": "A2", "vision": "A3", "reasoning": "A4", "m1": "M1"}
W1_BLOCKS = ("b1", "b2")
W1_IDS_BLOCK = {"b1": "block1", "b2": "block2"}
W1_ROWS = {"math500": "math500.{tune}.jsonl", "cjudge": "cjudge.{tune}.jsonl", "vision": "vision_gate.{tune}.jsonl",
           "reasoning": "reasoning.{tune}.json"}
W1_MANIFEST = {"math500": "math500.{tune}.manifest.json", "cjudge": "cjudge.{tune}.manifest.json",
               "vision": "vision_gate.{tune}.manifest.json", "reasoning": "reasoning.{tune}.manifest.json"}
RESTORE_DELTA = ("--draft-kind mtp", f"--draft-model caslca/{ENTRY}-mtp-drafter", "--mtp-verify-scan joint_v1")
M1_SERVED_ARM_FIELDS = ("draft_kind", "drafter_loaded", "verify_policy")
M1_REPORT_EQUAL = ("reviewed_head", "production", "versions")
SCRUB_PREFIX = "benchmark/results/"
def _arm_path_re(arm):
    """Fix 3: only the leg's OWN arm worktree component normalises; the other arm's stays and shows in the delta."""
    return re.compile(rf"stack-p426-s2-{re.escape(arm)}(?=/|$)")
CROSS_WAVE_ENTRIES = ("benchmark/run.py", "benchmark/vision_gate.py", "benchmark/bench/run_reasoning.py")
CROSS_WAVE_FIXED = ("main_models.yaml", "src/mlx-vlm", "src/mlx-serve")
GITLINKS = ("src/mlx-vlm", "src/mlx-serve")
QUALIFY_ENTRY = "src/mlx-vlm/dev/p369_phase2/qualify.py"


def leg_of(kind, arm, block):
    return f"{kind}-p426s2-{arm}-{block}"


def tune_of(arm, block):
    return f"p426s2-{arm}-{block}"


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if isinstance(text, str) else None


def check_roots(results_root, rows_root):
    """rows_root must resolve equal to `bench.generate.results_root()` (A1 regrades through `bench.grade`), and
    results_root to `rows_root / "p426"`; else refusal."""
    from bench import generate

    try:
        rr, gr = Path(rows_root).resolve(), Path(generate.results_root()).resolve()
        pr, want = Path(results_root).resolve(), (Path(rows_root) / "p426").resolve()
    except OSError:
        raise RefusalError("rows_root / results_root is unresolvable") from None
    if rr != gr:
        raise RefusalError("rows_root does not resolve to bench.generate.results_root() (A1 regrades through "
                           "bench.grade, which reads generate.results_root())")
    if pr != want:
        raise RefusalError("results_root does not resolve to rows_root/p426")


def _w1_member(rows_root, path, where, want_dir=False):
    """Refuse a Wave 1 pair member path that is missing, resolves outside rows_root, or resolves to a deny-listed
    location (p426/wave1/, S-build p426-* tunes, smokes, archive/, wave2.v8-*)."""
    path = Path(path)
    ok = path.is_dir() if want_dir else path.is_file()
    if not ok:
        raise RefusalError(f"{where}: required {'directory' if want_dir else 'file'} "
                           f"{_rel_or_name(rows_root, path)} is missing")
    try:
        rel = path.resolve().relative_to(Path(rows_root).resolve()).as_posix()
    except (OSError, ValueError):
        raise RefusalError(f"{where}: {path.name} resolves outside rows_root (deny-listed)") from None
    for pattern, what in DENY_PATTERNS:
        if pattern.search(rel):
            raise RefusalError(f"{where}: {rel} is deny-listed ({what})")
    return path


def _rel_or_name(root, path):
    try:
        return Path(path).relative_to(Path(root)).as_posix()
    except ValueError:
        return Path(path).name


# ---------------------------------------------------------------------------------------------- Wave 1 loading
def _w1_rows(reader, kind, path, where):
    """Normalised rows of one leg: [{"id", "seed", "row"}] (A4: id = task seed, seed = sampler_seed)."""
    if kind in ("math500", "cjudge", "vision"):
        reader.read_bytes(path, f"{where} rows")                 # records the input sha256 (B8 staleness)
        try:
            rows = cr.read_rows(path)
        except cr.ChainRowsError as exc:
            raise RefusalError(f"{where}: {reader.rel(path)}: {exc}") from None
        seed_field = "seed" if kind == "vision" else "sampler_seed"
        out = []
        for row in rows:
            seed = row.get(seed_field)
            if not isinstance(seed, int) or isinstance(seed, bool):
                raise RefusalError(f"{where}: {reader.rel(path)}: row {row.get('id')} has no integer {seed_field}")
            out.append(dict(id=row["id"], seed=seed, row=row))
        return out, None, None
    doc = reader.read_json(path, f"{where} reasoning result")
    try:
        rec = doc["records"][0]
        rows = rec["rows"]
    except (KeyError, IndexError, TypeError):
        raise RefusalError(f"{where}: {reader.rel(path)} has no records[0].rows") from None
    if not isinstance(rows, list) or not isinstance(rec, dict):
        raise RefusalError(f"{where}: {reader.rel(path)} records[0].rows is not a list")
    out = []
    for row in rows:
        if not isinstance(row, dict):
            raise RefusalError(f"{where}: {reader.rel(path)} holds a non-object row")
        task, seed = row.get("seed"), row.get("sampler_seed")
        for v, name in ((task, "seed"), (seed, "sampler_seed")):
            if not isinstance(v, int) or isinstance(v, bool):
                raise RefusalError(f"{where}: {reader.rel(path)}: a row has no integer {name}")
        out.append(dict(id=task, seed=seed, row=row))
    return out, rec, doc


def load_w1_leg(reader, kind, arm, block):
    """Read one Wave 1 leg (receipt, SCRUB manifest and its result files). Refuses on a missing / unreadable /
    deny-listed required file."""
    root = reader.root
    leg, tune = leg_of(kind, arm, block), tune_of(arm, block)
    where = f"pair {kind} {block} {arm} {leg}"
    ldir = _w1_member(root, root / "p426" / W1 / leg, where, want_dir=True)
    receipt = reader.read_json(_w1_member(root, ldir / f"{leg}.receipt.json", where), f"{where} receipt")
    scrub = reader.read_json(_w1_member(root, ldir / "SCRUB_MANIFEST.json", where), f"{where} SCRUB_MANIFEST.json")
    for doc, what in ((receipt, "receipt"), (scrub, "SCRUB_MANIFEST.json")):
        if not isinstance(doc, dict):
            raise RefusalError(f"{where}: {what} is not an object")
    out = dict(kind=kind, arm=arm, block=block, leg=leg, tune=tune, dir=ldir, receipt=receipt, scrub=scrub)
    if kind == "m1":
        mdir = ldir / "m1" / ENTRY
        out["result"] = reader.read_json(_w1_member(root, mdir / "result.json", where), f"{where} result.json")
        out["job"] = reader.read_json(_w1_member(root, mdir / "job.json", where), f"{where} job.json")
        out["report"] = reader.read_json(_w1_member(root, ldir / "m1" / "report.json", where), f"{where} report.json")
        for what in ("result", "job", "report"):
            if not isinstance(out[what], dict):
                raise RefusalError(f"{where}: {what}.json is not an object")
        return out
    edir = root / ENTRY
    rows_path = _w1_member(root, edir / W1_ROWS[kind].format(tune=tune), where)
    out["rows_rel"] = reader.rel(rows_path)
    out["rows"], out["record"], out["doc"] = _w1_rows(reader, kind, rows_path, where)
    out["manifest"] = reader.read_json(_w1_member(root, edir / W1_MANIFEST[kind].format(tune=tune), where),
                                       f"{where} manifest")
    if not isinstance(out["manifest"], dict):
        raise RefusalError(f"{where}: manifest is not an object")
    if kind == "math500":
        out["score"] = reader.read_json(_w1_member(root, edir / f"math500.{tune}.score.json", where),
                                        f"{where} score.json")
        if not isinstance(out["score"], dict):
            raise RefusalError(f"{where}: score.json is not an object")
    return out


def load_ids(reader):
    ids = reader.read_json(reader.root / "p426" / "ids.json", "p426/ids.json")
    axes = ids.get("axes") if isinstance(ids, dict) else None
    if not isinstance(axes, dict):
        raise RefusalError("p426/ids.json has no axes")
    out = {}
    for kind in ("math500", "cjudge", "vision", "reasoning"):
        ax = axes.get(kind)
        if not isinstance(ax, dict):
            raise RefusalError(f"p426/ids.json has no axes.{kind}")
        blocks = {}
        for b, key in W1_IDS_BLOCK.items():
            lst = ax.get(key)
            if not isinstance(lst, list) or not lst:
                raise RefusalError(f"p426/ids.json axes.{kind}.{key} is not a non-empty list")
            if len(set(map(json.dumps, lst))) != len(lst):
                raise RefusalError(f"p426/ids.json axes.{kind}.{key} lists an item twice")
            blocks[b] = list(lst)
        overlap = sorted(set(map(json.dumps, blocks["b1"])) & set(map(json.dumps, blocks["b2"])))
        if overlap:
            raise RefusalError(f"p426/ids.json axes.{kind}: blocks overlap ({overlap[:5]})")
        out[kind] = blocks
        if kind == "reasoning":
            rs = ax.get("request_seeds")
            if not isinstance(rs, dict):
                raise RefusalError("p426/ids.json axes.reasoning has no request_seeds")
            out["request_seeds"] = rs
    return out


# ------------------------------------------------------------------------------------------------ Wave 1 rules
def _w1_receipt_reasons(kind, m):
    r, leg, arm = m["receipt"], m["leg"], m["arm"]
    want_kind = "qualify" if kind == "m1" else kind
    reasons = []
    if r.get("verdict") != "VALID":
        reasons.append(f"rule 1: {arm} {leg} receipt verdict {r.get('verdict')!r} != 'VALID'")
    if r.get("problems") != []:
        reasons.append(f"rule 1: {arm} {leg} receipt problems {r.get('problems')!r} != []")
    for field, want in (("name", leg), ("arm", arm), ("kind", want_kind)):
        if r.get(field) != want:
            reasons.append(f"rule 1: {arm} {leg} receipt {field} {r.get(field)!r} != {want!r}")
    if kind == "m1" and m["result"].get("status") != "ok":
        reasons.append(f"rule 1: {arm} {leg} m1 result.json status {m['result'].get('status')!r} != 'ok'")
    return reasons


def _w1_scrub_reasons(reader, m, soft=False):
    """Every SCRUB_MANIFEST path under benchmark/results/ re-verifies against rows_root. Returns (reasons, n_ok, n).
    `soft` (smokes, coverage only): an unreadable / out-of-root file is a recorded problem, not a refusal."""
    files = m["scrub"].get("files")
    leg, arm = m["leg"], m["arm"]
    if not isinstance(files, dict):
        return [f"rule 1: {arm} {leg} SCRUB_MANIFEST.json has no files map"], 0, 0
    reasons, ok, n = [], 0, 0
    for path in sorted(files):
        rec = files[path]
        if not isinstance(path, str) or not path.startswith(SCRUB_PREFIX):
            continue
        n += 1
        rel = path[len(SCRUB_PREFIX):]
        want = rec.get("published_sha256") if isinstance(rec, dict) else None
        if ".." in rel.split("/") or rel.startswith("/"):
            reasons.append(f"rule 1: {arm} {leg} SCRUB path {path!r} is not under {SCRUB_PREFIX}")
            continue
        try:
            data = reader.try_read_bytes(reader.root / rel)
        except RefusalError as exc:
            if not soft:
                raise
            reasons.append(f"rule 1: {arm} {leg} SCRUB file {rel}: {exc}")
            continue
        if data is None:
            reasons.append(f"rule 1: {arm} {leg} SCRUB file {rel} is missing")
            continue
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            reasons.append(f"rule 1: {arm} {leg} SCRUB file {rel} sha256 {got} != published_sha256 {want}")
            continue
        ok += 1
    return reasons, ok, n


def _strip_frozen_sha(pins):
    return {k: v for k, v in pins.items() if k != "frozen_sha"} if isinstance(pins, dict) else pins


def _diff_values(a, b, la="off", lb="on"):
    """`field: <la> X <lb> Y` for each top-level field that differs (both values named; fix 13)."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return f"{la} {a!r} {lb} {b!r}"
    missing = object()
    parts = []
    for k in sorted(set(a) | set(b), key=str):
        va, vb = a.get(k, missing), b.get(k, missing)
        if va != vb:
            parts.append(f"{k}: {la} {'(absent)' if va is missing else repr(va)} {lb} "
                         f"{'(absent)' if vb is missing else repr(vb)}")
    return "; ".join(parts)


def _w1_pins_reasons(frozen, frozen_sha, off, on):
    reasons = []
    po, pn = off["receipt"].get("pins"), on["receipt"].get("pins")
    if _strip_frozen_sha(po) != _strip_frozen_sha(pn):
        reasons.append(f"rule 2a: receipt pins (without frozen_sha) differ between "
                       f"off and on: {_diff_values(_strip_frozen_sha(po), _strip_frozen_sha(pn))}")
    for m in (off, on):
        r, arm, leg = m["receipt"], m["arm"], m["leg"]
        pins = r.get("pins") if isinstance(r.get("pins"), dict) else {}
        state = r.get("state") if isinstance(r.get("state"), dict) else {}
        if _strip_frozen_sha(pins) != frozen:
            reasons.append(f"rule 2a: {arm} {leg} receipt pins (without frozen_sha) != run/frozen.s2.json: "
                           f"{_diff_values(_strip_frozen_sha(pins), frozen, arm, 'frozen')}")
        if pins.get("frozen_sha") != frozen_sha:
            reasons.append(f"rule 2a: {arm} {leg} pins.frozen_sha {pins.get('frozen_sha')!r} != sha256 of "
                           f"frozen.s2.json {frozen_sha}")
        if state.get("frozen_sha") != frozen_sha:
            reasons.append(f"rule 2a: {arm} {leg} state.frozen_sha {state.get('frozen_sha')!r} != sha256 of "
                           f"frozen.s2.json {frozen_sha}")
        want = frozen.get(f"stack_head_{arm}")
        if state.get("stack_head") != want:
            reasons.append(f"rule 2a: {arm} {leg} state.stack_head {state.get('stack_head')!r} != "
                           f"frozen stack_head_{arm} {want!r}")
    return reasons


def _w1_registry_reasons(kind, frozen, registry_git, off, on):
    reasons = []
    for m in (off, on):
        arm, leg = m["arm"], m["leg"]
        want = frozen.get(f"registry_{arm}_sha")
        got_git = registry_git[arm]
        if got_git != want:
            reasons.append(f"rule 2b: {arm} sha256 of git show stack_head_{arm}:main_models.yaml {got_git} != "
                           f"frozen registry_{arm}_sha {want!r}")
        if kind == "m1":
            got = m["report"].get("registry_sha256")
            if got != want:
                reasons.append(f"rule 2b: {arm} {leg} m1 report.registry_sha256 {got!r} != registry_{arm}_sha {want!r}")
        else:
            reg = m["manifest"].get("registry")
            got = reg.get("sha256") if isinstance(reg, dict) else None
            if got != want:
                reasons.append(f"rule 2b: {arm} {leg} manifest registry.sha256 {got!r} != registry_{arm}_sha {want!r}")
    return reasons


def worker_argv(cmdline, arm):
    """Receipt `worker.cmdline` → normalised multiset items: split on " --" after dropping the PID token; the leg's
    own arm worktree path component `stack-p426-s2-<arm>` → `stack-p426-s2-ARM` (the other arm's is left as is)."""
    from collections import Counter

    if not isinstance(cmdline, str) or not cmdline.strip():
        return None
    first, _, rest = cmdline.strip().partition(" ")
    if not first.isdigit():
        return None
    parts = rest.split(" --")
    items = [parts[0]] + ["--" + p for p in parts[1:]]
    own = _arm_path_re(arm)
    return Counter(own.sub("stack-p426-s2-ARM", p) for p in items)


def _foreign_arm_items(items, arm):
    """argv items naming the OTHER arm's worktree component (fix 3)."""
    other = _arm_path_re("on" if arm == "off" else "off")
    return sorted(p for p in (items or {}) if other.search(p))


def job_argv(argv, arm):
    """M1 `job.json` argv list → multiset of "flag value" / "flag" items (paths normalised as for the worker)."""
    from collections import Counter

    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        return None
    own = _arm_path_re(arm)
    items, i = [], 0
    while i < len(argv):
        tok = argv[i]
        if tok.startswith("--") and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            items.append(f"{tok} {argv[i + 1]}")
            i += 2
        else:
            items.append(tok)
            i += 1
    return Counter(own.sub("stack-p426-s2-ARM", p) for p in items)


def _w1_argv_reasons(kind, off, on):
    from collections import Counter

    if kind == "m1":
        a, b = job_argv(off["job"].get("argv"), "off"), job_argv(on["job"].get("argv"), "on")
        what = "job.json argv"
    else:
        a = worker_argv((off["receipt"].get("worker") or {}).get("cmdline")
                        if isinstance(off["receipt"].get("worker"), dict) else None, "off")
        b = worker_argv((on["receipt"].get("worker") or {}).get("cmdline")
                        if isinstance(on["receipt"].get("worker"), dict) else None, "on")
        what = "receipt worker.cmdline"
    if a is None or b is None:
        return [f"rule 2c: {what} missing or unparsable ({'off' if a is None else 'on'})"]
    reasons = []
    for arm, items, m in (("off", a, off), ("on", b, on)):
        foreign = _foreign_arm_items(items, arm)
        if foreign:
            reasons.append(f"rule 2c: {arm} {m['leg']} {what} names the other arm's worktree "
                           f"(stack-p426-s2-{'on' if arm == 'off' else 'off'}): {foreign}")
    on_extra, off_extra = sorted((b - a).elements()), sorted((a - b).elements())
    if Counter(on_extra) != Counter(RESTORE_DELTA):
        reasons.append(f"rule 2c: {what} ON − OFF {on_extra} != the restore delta {sorted(RESTORE_DELTA)}")
    if off_extra:
        reasons.append(f"rule 2c: {what} OFF − ON {off_extra} != []")
    return reasons


def _drafts(kind, row):
    """[(label, draft dict)] of one row: turn 1 (and A3 turn 2)."""
    out = [("draft", row.get("draft"))]
    if kind == "vision":
        t2 = row.get("turn2")
        out.append(("turn2.draft", t2.get("draft") if isinstance(t2, dict) else None))
    return out


def _draft_problem(arm, d):
    if arm == "off" and d is None:
        return None                                   # A4 OFF rows carry `draft: null`: every draft value null
    if not isinstance(d, dict):
        return "no draft object"
    if arm == "off":
        bad = sorted(k for k, v in d.items() if v is not None)
        return f"non-null {bad}" if bad else None
    n, a = d.get("draft_n"), d.get("draft_n_accepted")
    if d.get("draft_kind") != "mtp":
        return f"draft_kind {d.get('draft_kind')!r} != 'mtp'"
    if not (isinstance(n, int) and not isinstance(n, bool) and n > 0):
        return f"draft_n {n!r} not > 0"
    if not (isinstance(a, int) and not isinstance(a, bool) and 0 <= a <= n):
        return f"draft_n_accepted {a!r} not in [0, draft_n]"
    return None


def _w1_equal_reasons(kind, off, on):
    """Rule 2d: everything else equal, and the per-row draft state matches the arm."""
    reasons = []
    if kind == "m1":
        ro, rn = off["result"], on["result"]
        so = {k: v for k, v in (ro.get("served") or {}).items() if k not in M1_SERVED_ARM_FIELDS}
        sn = {k: v for k, v in (rn.get("served") or {}).items() if k not in M1_SERVED_ARM_FIELDS}
        if so != sn:
            reasons.append(f"rule 2d: m1 served (except {list(M1_SERVED_ARM_FIELDS)}) differs: off {so} on {sn}")
        po = {k: v for k, v in (ro.get("snapshots") or {}).items() if k != "--draft-model"}
        pn = {k: v for k, v in (rn.get("snapshots") or {}).items() if k != "--draft-model"}
        if po != pn:
            reasons.append(f"rule 2d: m1 snapshots (except --draft-model) differ: off {po} on {pn}")
        for f in M1_REPORT_EQUAL:
            if off["report"].get(f) != on["report"].get(f):
                reasons.append(f"rule 2d: m1 report.{f} differs: off {off['report'].get(f)!r} on "
                               f"{on['report'].get(f)!r}")
        qo, qn = m1_qualify(off), m1_qualify(on)
        for f in ("generate_seed",):
            if qo.get(f) != qn.get(f):
                reasons.append(f"rule 2d: m1 qualify.{f} differs: off {qo.get(f)!r} on {qn.get(f)!r}")
        szo, szn = (qo.get("prompt") or {}).get("sized"), (qn.get("prompt") or {}).get("sized")
        if szo != szn or szo is None:
            reasons.append(f"rule 2d: m1 qualify.prompt.sized differs or is missing: off {szo!r} on {szn!r}")
        return reasons
    for f in ("sampling", "kv"):
        if off["manifest"].get(f) != on["manifest"].get(f):
            reasons.append(f"rule 2d: manifest {f} differs between off and on: "
                           f"{_diff_values(off['manifest'].get(f), on['manifest'].get(f))}")
    reasons += _w1_budget_reasons(kind, off, on)
    for m in (off, on):
        bad = []
        for r in m["rows"]:
            for label, d in _drafts(kind, r["row"]):
                why = _draft_problem(m["arm"], d)
                if why:
                    bad.append(f"{r['id']} {label}: {why}")
        if bad:
            reasons.append(f"rule 2d: {m['arm']} rows' draft state does not match the arm ({len(bad)}): {bad[:5]}")
    return reasons


SHA256_RE = re.compile(r"[0-9a-f]{64}")
THINKING_BUDGET = 81920
BUDGET_ROW_KINDS = ("math500", "cjudge")


def _w1_budget_reasons(kind, off, on):
    """Fix 2: the thinking budget is 81920 everywhere the pair records it — every row manifest's
    `sampling.thinking_budget`, the A4 file's `params.thinking_budget`, and (A1 / A2) every row's `thinking_budget`,
    equal per key across the pair; else the pair is rejected with both values."""
    reasons = []
    for m in (off, on):
        samp = m["manifest"].get("sampling")
        got = samp.get("thinking_budget") if isinstance(samp, dict) else None
        if got != THINKING_BUDGET:
            reasons.append(f"rule 2d: {m['arm']} {m['leg']} manifest sampling.thinking_budget {got!r} != "
                           f"{THINKING_BUDGET}")
        if kind == "reasoning":
            params = (m.get("doc") or {}).get("params")
            got = params.get("thinking_budget") if isinstance(params, dict) else None
            if got != THINKING_BUDGET:
                reasons.append(f"rule 2d: {m['arm']} {m['leg']} reasoning params.thinking_budget {got!r} != "
                               f"{THINKING_BUDGET}")
    if kind in BUDGET_ROW_KINDS:
        bo = {json.dumps(r["id"]): r["row"].get("thinking_budget") for r in off["rows"]}
        bn = {json.dumps(r["id"]): r["row"].get("thinking_budget") for r in on["rows"]}
        bad = []
        for k in sorted(set(bo) | set(bn)):
            vo, vn = bo.get(k), bn.get(k)
            if vo != vn or vo != THINKING_BUDGET:
                bad.append(f"{json.loads(k)}: off {vo!r} on {vn!r}")
        if bad:
            reasons.append(f"rule 2d: row thinking_budget differs across the pair or != {THINKING_BUDGET} per key "
                           f"({len(bad)}): {bad[:5]}")
    return reasons


def m1_qualify(m):
    try:
        q = m["result"]["requests"][0]["qualify"]
    except (KeyError, IndexError, TypeError):
        return {}
    return q if isinstance(q, dict) else {}


def _identity_sha(kind, row):
    """Rule 7 identity value; A1 / A2 recompute `content_sha256` and refuse a mismatch."""
    field = "description" if kind == "vision" else "content"
    text = row.get(field)
    if not isinstance(text, str):                                  # fix 4: identity text must be a string
        raise RefusalError(f"rule 7: {kind} row {row.get('id')}: identity text `{field}` is "
                           f"{type(text).__name__}, not a string")
    got = sha256_text(text)
    if kind in ("math500", "cjudge"):
        want = row.get("content_sha256")
        if not (isinstance(want, str) and SHA256_RE.fullmatch(want)):
            raise RefusalError(f"rule 7: {kind} row {row.get('id')}: content_sha256 {want!r} is not a 64-hex sha256")
        if got != want:
            raise RefusalError(f"rule 7: {kind} row {row.get('id')}: content_sha256 {want!r} != "
                               f"sha256(content) {got}")
    return got


def _w1_keys(kind, block, ids, off, on):
    """Rule 3 + rule 7. Returns (accepted keys, rejected keys, content_sha256 verified count)."""
    planned = ids[kind][block]
    verified = 0
    by_arm = {}
    for m in (off, on):
        where = f"pair {kind} {block} {m['arm']} {m['leg']}"
        rows = m["rows"]
        seen = {}
        for r in rows:
            k = json.dumps(r["id"])
            if k in seen:
                raise RefusalError(f"{where}: duplicate row key ({block}, {r['id']})")
            seen[k] = r
        if len(rows) != len(planned):
            raise RefusalError(f"{where}: row count {len(rows)} != block size {len(planned)}")
        if set(seen) != {json.dumps(x) for x in planned}:
            stray = sorted(set(seen) - {json.dumps(x) for x in planned})
            raise RefusalError(f"{where}: row ids != the ids.json {W1_IDS_BLOCK[block]} list (outside: {stray[:5]})")
        for r in rows:
            r["identity"] = _identity_sha(kind, r["row"])
            if kind in ("math500", "cjudge"):
                verified += 1
        by_arm[m["arm"]] = seen
    accepted, rejected = [], []
    for x in planned:
        k = json.dumps(x)
        ro, rn = by_arm["off"][k], by_arm["on"][k]
        key = [block, x, ro["seed"]]
        if kind == "reasoning":
            want = ids["request_seeds"].get(str(x))
            bad = [f"{arm} sampler_seed {r['seed']} != request_seeds[{x}] {want!r}"
                   for arm, r in (("off", ro), ("on", rn)) if r["seed"] != want]
            if bad:
                rejected.append(dict(key=key, reason="seed mismatch: " + "; ".join(bad)))
                continue
        if ro["seed"] != rn["seed"]:                   # fix 16: one key shape per axis, accepted or rejected
            rejected.append(dict(key=key, reason=f"seed mismatch: off {ro['seed']} on {rn['seed']} "
                                                 f"(the key is in one arm only; key seed = the OFF seed)"))
            continue
        accepted.append(dict(key=key, identical=ro["identity"] is not None and ro["identity"] == rn["identity"],
                             off_sha256=ro["identity"], on_sha256=rn["identity"]))
    return accepted, rejected, verified


SMOKE_LEG_RE = re.compile(r"^(math500|cjudge|vision|reasoning|m1)-p426s2-(off|on)-smoke$")


def _pair_reason(kind, block, off, on, reason):
    """Fixes 12 / 13: every rejection names the pair (`rule N: pair <kind> <block>: …`) and passes `mask_paths`."""
    rule, sep, rest = reason.partition(": ")
    tag = f"pair {kind} {block}"
    if sep and rule.startswith("rule ") and tag not in rest:
        reason = f"{rule}: {tag}: {rest}"
    return mask_paths(reason)


def _w1_smoke_scrub(rows_root):
    """Coverage only (fix 1; never a pair member, never scored, never a refusal): each smoke leg's SCRUB_MANIFEST
    re-verified through its own reader. A missing / unreadable / mismatched smoke file is recorded in `problems`;
    the files read stay out of B8 `inputs` and are listed here with their sha256 (`read`)."""
    base = Path(rows_root) / "p426" / W1
    out = {}
    for d in sorted(p for p in base.iterdir() if p.is_dir() and SMOKE_LEG_RE.match(p.name)):
        sreader = Reader(rows_root, confine=True)
        problems, ok, n = [], 0, 0
        try:
            if not (d / "SCRUB_MANIFEST.json").is_file():
                problems.append(f"smoke {d.name}: SCRUB_MANIFEST.json is missing")
            else:
                scrub = sreader.read_json(d / "SCRUB_MANIFEST.json", f"smoke {d.name} SCRUB_MANIFEST.json")
                if not isinstance(scrub, dict):
                    problems.append(f"smoke {d.name}: SCRUB_MANIFEST.json is not an object")
                else:
                    r, ok, n = _w1_scrub_reasons(sreader, dict(scrub=scrub, leg=d.name,
                                                               arm=SMOKE_LEG_RE.match(d.name).group(2)), soft=True)
                    problems += r
        except RefusalError as exc:
            problems.append(f"smoke {d.name}: {exc}")
        out[d.name] = dict(verified=ok, files=n, problems=[mask_paths(p) for p in problems],
                           read=dict(sorted(sreader.inputs.items())))
    return out


def verify_wave1(results_root, rows_root, repo):
    """B8 for Wave 1: one record per (kind, block), kinds math500 / cjudge / vision / reasoning / m1."""
    check_roots(results_root, rows_root)
    reader = Reader(rows_root, confine=True)
    run = reader.root / "p426" / W1 / "run" / "frozen.s2.json"
    frozen_bytes = reader.read_bytes(_w1_member(reader.root, run, "wave1.s2/run/frozen.s2.json"),
                                     "wave1.s2/run/frozen.s2.json")
    frozen = _parse_json(frozen_bytes, "wave1.s2/run/frozen.s2.json")
    if not isinstance(frozen, dict):
        raise RefusalError("wave1.s2/run/frozen.s2.json is not an object")
    frozen_sha = hashlib.sha256(frozen_bytes).hexdigest()
    ids = load_ids(reader)
    top = repo_top(repo)
    registry_git = {}
    for arm in ("off", "on"):
        head = frozen.get(f"stack_head_{arm}")
        commit = resolve_commit(top, head, f"frozen stack_head_{arm}")
        registry_git[arm] = hashlib.sha256(git_bytes(top, ["show", f"{commit}:main_models.yaml"],
                                                     f"git show stack_head_{arm}:main_models.yaml")).hexdigest()
    pairs = []
    for kind in W1_KINDS:
        for block in W1_BLOCKS:
            off, on = (load_w1_leg(reader, kind, arm, block) for arm in ("off", "on"))
            reasons, scrub_ok, scrub_n = [], 0, 0
            for m in (off, on):
                reasons += _w1_receipt_reasons(kind, m)
            for m in (off, on):
                r, ok, n = _w1_scrub_reasons(reader, m)
                reasons += r
                scrub_ok += ok
                scrub_n += n
            reasons += _w1_pins_reasons(frozen, frozen_sha, off, on)
            reasons += _w1_registry_reasons(kind, frozen, registry_git, off, on)
            reasons += _w1_argv_reasons(kind, off, on)
            reasons += _w1_equal_reasons(kind, off, on)
            reasons = [_pair_reason(kind, block, off, on, r) for r in reasons]
            if kind == "m1":
                keys, rejected, verified = [dict(key=[block], identical=False, identity="none (M1)")], [], 0
            else:
                keys, rejected, verified = _w1_keys(kind, block, ids, off, on)
                rejected = [dict(k, reason=mask_paths(k["reason"])) for k in rejected]
            speed_valid = off["receipt"].get("speed_valid") is True and on["receipt"].get("speed_valid") is True
            n_ident = sum(1 for k in keys if k["identical"])
            pairs.append(dict(
                kind=kind, axis=W1_AXIS[kind], block=block, off=off["leg"], on=on["leg"], tune_off=off["tune"],
                tune_on=on["tune"], accepted=not reasons, reasons=reasons, speed_valid=speed_valid,
                labels=[] if speed_valid else ["power-invalid"], keys_accepted=len(keys), keys_rejected=rejected,
                keys=keys, identical=dict(n=n_ident, of=0 if kind == "m1" else len(keys)),
                identity_basis={"math500": "content_sha256 (recomputed)", "cjudge": "content_sha256 (recomputed)",
                                "vision": "sha256(description)", "reasoning": "sha256(content)",
                                "m1": "none"}[kind],
                scrub=dict(verified=scrub_ok, files=scrub_n), content_sha256_verified=verified,
                speed_problems=dict(off=off["receipt"].get("speed_problems"), on=on["receipt"].get("speed_problems")),
                log=dict(off=off["receipt"].get("log"), on=on["receipt"].get("log"))))
    smokes = _w1_smoke_scrub(rows_root)
    full_ok, full_n = sum(p["scrub"]["verified"] for p in pairs), sum(p["scrub"]["files"] for p in pairs)
    scrub_cov = dict(full_legs=dict(verified=full_ok, files=full_n), smokes=smokes,
                     smoke_total=dict(verified=sum(s["verified"] for s in smokes.values()),
                                      files=sum(s["files"] for s in smokes.values())),
                     note="full legs gate their pair (rule 1); smoke legs are re-verified for coverage only, never "
                          "scored")
    scrub_cov["total"] = dict(verified=full_ok + scrub_cov["smoke_total"]["verified"],
                              files=full_n + scrub_cov["smoke_total"]["files"])
    return dict(axis="wave1", generator="bench.p426_verify", inputs=dict(sorted(reader.inputs.items())), pairs=pairs,
                scrub_coverage=scrub_cov,
                frozen=dict(sha256=frozen_sha, stack_head_off=frozen.get("stack_head_off"),
                            stack_head_on=frozen.get("stack_head_on"), registry_off_sha=frozen.get("registry_off_sha"),
                            registry_on_sha=frozen.get("registry_on_sha")),
                registry_git_sha256=registry_git, restore_delta=sorted(RESTORE_DELTA))


# -------------------------------------------------------------------------------------------------------- git
def repo_top(repo):
    import subprocess

    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, cwd=Path(repo), capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        raise RefusalError("--repo is not a git work tree") from None
    return Path(out.stdout.decode("utf-8").strip())


def git_bytes(top, args, what):
    import subprocess

    try:
        return subprocess.run(["git", *args], check=True, cwd=top, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError):
        raise RefusalError(f"{what}: git {args[0]} failed") from None


def resolve_commit(top, sha, what):
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{7,64}", sha):
        raise RefusalError(f"{what}: {sha!r} is not a commit sha")
    out = git_bytes(top, ["rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"], f"{what} {sha} does not resolve")
    return out.decode("utf-8").strip()


def _closure_at(top, commit, tmp):
    """Repo-relative files of the python_closure of CROSS_WAVE_ENTRIES at `commit` (its `*.py` tree only)."""
    import io
    import tarfile

    from bench.identity_closure import python_closure

    data = git_bytes(top, ["archive", "--format=tar", commit, "--", ":(glob)**/*.py"], f"git archive {commit}")
    dest = Path(tmp) / commit
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")
    dres = dest.resolve()
    files = set()
    for entry in CROSS_WAVE_ENTRIES:
        path = dest / entry
        if not path.is_file():
            raise RefusalError(f"rule 6: {entry} is missing at {commit}")
        try:
            closure = python_closure(path, dest)
        except (SyntaxError, OSError, ValueError) as exc:
            raise RefusalError(f"rule 6: python_closure({entry}) at {commit} failed ({type(exc).__name__})") from None
        files |= {p.resolve().relative_to(dres).as_posix() for p in closure}
    return files


def _registry_doc(top, commit):
    import yaml

    try:
        doc = yaml.safe_load(git_bytes(top, ["show", f"{commit}:main_models.yaml"], f"git show {commit}:main_models.yaml"))
    except yaml.YAMLError:
        raise RefusalError(f"rule 6: main_models.yaml at {commit} is not YAML") from None
    if not isinstance(doc, dict):
        raise RefusalError(f"rule 6: main_models.yaml at {commit} is not a mapping")
    return doc


def _registry_entry(doc):
    models = doc.get("models")
    hits = [m for m in models if isinstance(m, dict) and m.get("name") == ENTRY] if isinstance(models, list) else []
    return hits[0] if len(hits) == 1 else None


def _gitlinks(top, commit):
    out = git_bytes(top, ["ls-tree", commit, "--", *GITLINKS], f"git ls-tree {commit}").decode("utf-8")
    links = {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "commit":
            links[path] = parts[2]
    return dict(sorted(links.items()))


def cross_wave(repo, wave1_off, wave2_off):
    """Rule 6: the generation-path file list of `git diff --name-only <wave1_off> <wave2_off>`; non-empty → flag."""
    import tempfile

    top = repo_top(repo)
    c1 = resolve_commit(top, wave1_off, "rule 6 wave1_off")
    c2 = resolve_commit(top, wave2_off, "rule 6 wave2_off")
    closure = set()
    with tempfile.TemporaryDirectory(prefix="p426-rule6-") as tmp:
        for c in (c1, c2) if c1 != c2 else (c1,):
            closure |= _closure_at(top, c, tmp)
    closure_files = sorted(closure)
    paths = list(CROSS_WAVE_FIXED) + [p for p in closure_files if p not in CROSS_WAVE_FIXED]
    out = git_bytes(top, ["diff", "--name-only", c1, c2, "--", *paths], "rule 6 git diff").decode("utf-8")
    files = sorted(line for line in out.splitlines() if line)
    d1, d2 = _registry_doc(top, c1), _registry_doc(top, c2)
    e1, e2 = _registry_entry(d1), _registry_entry(d2)
    g1, g2 = _gitlinks(top, c1), _gitlinks(top, c2)
    return dict(wave1_off=c1, wave2_off=c2, paths=paths, closure_files=closure_files, files=files, flag=bool(files),
                entry_equal=e1 is not None and e1 == e2, entry_present=dict(wave1_off=e1 is not None,
                                                                            wave2_off=e2 is not None),
                globals_equal={k: v for k, v in d1.items() if k != "models"} == {k: v for k, v in d2.items()
                                                                                 if k != "models"},
                gitlinks=dict(wave1_off=g1, wave2_off=g2), gitlinks_equal=g1 == g2,
                qualify=f"covered by gitlink {GITLINKS[0]}", qualify_entry=QUALIFY_ENTRY)


def verify_all(results_root, rows_root, repo):
    """One B8 record: A7 (step 1, unchanged) + Wave 1 + the rule-6 cross-wave check. `inputs` = the union keyed
    rows_root-relative (A7 inputs are results_root-relative inside `axes.A7` and carry the `p426/` prefix here)."""
    check_roots(results_root, rows_root)
    a7 = verify_a7(results_root)
    w1 = verify_wave1(results_root, rows_root, repo)
    reader = Reader(rows_root, confine=True)
    v8 = reader.read_json(Path(rows_root) / "p426" / WAVE / "run" / "v8_base.json", "wave2/run/v8_base.json")
    if not isinstance(v8, dict):
        raise RefusalError("wave2/run/v8_base.json is not an object")
    cw = cross_wave(repo, w1["frozen"]["stack_head_off"], v8.get("off_commit"))
    union = {f"p426/{k}": v for k, v in a7["inputs"].items()}
    for src in (w1["inputs"], reader.inputs):
        for k, v in src.items():
            if union.get(k, v) != v:
                raise RefusalError(f"input {k} changed while B8 read it")
            union[k] = v
    for k in union:                                   # fix 5: committed-only inputs, A7 included under `all`
        reader.check_confined(Path(rows_root) / k, "B8 all")
    return dict(generator="bench.p426_verify", version="p613-step2", axes=dict(A7=a7, wave1=w1), cross_wave=cw,
                inputs=dict(sorted(union.items())))


# ===================================================================================================== M76 B3: lever kv
# `docs/specs/m76-b3-b5-p426-kv-lever.md`: a pair is two M76 KV arms (`p426_plan.KV_PAIRS`, reference → treatment), both MTP ON,
# whose legs differ ONLY in `{kv_bits, tq4_attention}` (registry), `--kv-bits` / `--tq4-attention` (worker argv) and the KV
# fields of the manifests; everything else (sampling, budgets, items, seeds, box, M50, receipts VALID, drafter) equal.
KV_ROOT = "m76"
KV_REPO_PREFIX = "benchmark/results/m76/"          # the KV lever's HARVEST `published` prefix (results_root = <rows>/m76)
KV_W1 = "m76/wave1"
KV_W2 = "wave2"
from bench.p426_plan import KV_W1_KINDS  # noqa: E402  (v1.1 F5: one definition, in the plan)
KV_ITEM_KINDS = ("math500", "cjudge", "vision", "reasoning", "longctx")     # the kinds with items in m76/ids.json (m1: none)
KV_W1_AXIS = dict(W1_AXIS, longctx="A5")
KV_BLOCKS = {"b1": (1, 1), "b2": (2, 1), "t2-b1": (1, 2), "t2-b2": (2, 2)}      # block label -> (block, tier)
KV_TIER2 = ("t2-b1", "t2-b2")
KV_TIERED_KINDS = ("math500", "longctx")            # v1.4: A5 has a tier 2 (its second look), as Math500
KV_MANIFEST_KV_FIELDS = ("kv_bits", "tq4_attention")
KV_M1_SERVED_FIELDS = ("kv_bits", "tq4_attention", "kv", "kv_arm")
KV_DENY_PATTERNS = (
    (re.compile(r"smoke"), "a smoke member"),
    (re.compile(r"(^|/)archive(/|$)"), "an archive/ member"),
    (re.compile(r"(^|[/.-])p426"), "a P426 (mtp lever) member"),
)
KV_ATTEMPT_RE = re.compile(r"^tg1-m76-(n16|x|v)-(pilot|s1|s2|s3|reload)\.a(\d+)$")
KV_ALLOWED_DIFFERENCES = ("argv.worker",)
# B4b-2 §3.1: the Wave 2 axes of the KV lever — the namespace under `m76/`, the corpus, the attempt names and the arm-worktree
# prefixes of the foreign-worktree guard. A7 calls pass "wave2" (its outputs unchanged).
KV_AXES = {
    "A7": dict(namespace="wave2", corpus="tg1", attempt_re=KV_ATTEMPT_RE, worktrees=("m76-f45", "m76-q")),
    "A8": dict(namespace="wave2.tg2", corpus="tg2", attempt_re=re.compile(r"^tg2-m76-(n16|x)-(pilot|s1|s2|reload)\.a(\d+)$"),
               worktrees=("m76-g2",)),
}
KV_A7_WORKTREES = KV_AXES["A7"]["worktrees"]


def kv_stage(stage, part=None):
    """None (stage 3: every name / namespace above, unchanged) or the stage-4 run identity (`p426_plan.Identity`: part 1 /
    part 2, S32-P5); a refusal otherwise. `stage` may already be an `Identity`."""
    from bench.p426_plan import identity

    if stage is None and part is None:
        return None
    try:
        idn = identity(stage, part)
    except ValueError as exc:
        raise RefusalError(str(exc)) from None
    return None if idn.default else idn


def kv_fields(stage):
    """The identity fields a record of `stage` carries (`{}` | `{stage: 4}` | `{stage: 4, part: 2}`)."""
    idn = kv_stage(stage)
    return {} if idn is None else idn.fields


def kv_w1_ns(stage=None, part=None):
    """`m76/wave1` | (stage 4) `m76/wave1.st4` | (part 2) `m76/wave1.st4p2` — below the rows root."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import stage_ns

    idn = kv_stage(stage)
    return KV_W1 if idn is None else f"{KV_ROOT}/{stage_ns(idn, 'wave1')}"


def kv_a7_axis(stage=None, part=None):
    """The A7 axis record (namespace, attempt names, arm worktrees) of an identity — from the descriptor (`p426_plan`)."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import tg1_attempt_re

    idn = kv_stage(stage)
    if idn is None:
        return KV_AXES["A7"]
    return dict(namespace=idn.ns["wave2"], corpus="tg1", attempt_re=tg1_attempt_re(idn), worktrees=(idn.worktree_prefix,))


def kv_a8_axis(stage=None, part=None):
    """The A8 (tg2) axis record of an identity: stage 3 `KV_AXES["A8"]`; part 1 (C404) `wave2.tg2.st4`, the attempts
    `tg2-m76-st4-(x|v)-…`, the part-1 arm worktrees; part 2 refuses (no tg2)."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import tg2_leg_name

    idn = kv_stage(stage)
    if idn is None:
        return KV_AXES["A8"]
    if idn.tg2_pair is None:
        raise RefusalError(f"{idn.label} has no A8 (C404: A8 is V − X only, under stage 4 part 1)")
    stem = re.escape(tg2_leg_name("ARM", "LEG", idn)).replace("ARM", "(" + "|".join(idn.tg2_pair) + ")").replace(
        "LEG", "(pilot|s1|s2|reload)")
    return dict(namespace=idn.tg2_ns, corpus="tg2", attempt_re=re.compile(rf"^{stem}\.a(\d+)$"), worktrees=(idn.worktree_prefix,),
                pair=idn.tg2_pair, identity=idn)


def kv_w1_worktrees(stage=None, part=None):
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    idn = kv_stage(stage)
    return KV_A7_WORKTREES if idn is None else (idn.worktree_prefix,)


def kv_record_stage_refusal(doc, stage, what):
    """S31-P13 (constraint 8): refuse a record of another identity (absent `stage` = 3; S32-P5: `part`)."""
    from bench.p426_plan import ST3, record_identity_problems

    problems = record_identity_problems(doc if isinstance(doc, dict) else {}, kv_stage(stage) or ST3, what)
    if problems:
        raise RefusalError(problems[0])


def _kv_path_re(arm, worktrees=KV_A7_WORKTREES):
    """The leg's OWN arm worktree component (`m76-f45-<arm>` from `p475_kv prepare`, or `m76-q-<arm>`; A8 `m76-g2-<arm>`)
    normalises."""
    return re.compile(rf"(?:{'|'.join(re.escape(w) for w in worktrees)})-{re.escape(arm)}(?=/|$)")


def _kv_foreign(tokens, arm, worktrees=KV_A7_WORKTREES):
    others = [a for a in ("n16", "x", "v") if a != arm]
    return sorted(t for t in tokens if any(_kv_path_re(o, worktrees).search(t) for o in others))


def kv_leg_of(kind, arm, label, stage=None, part=None):
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    block, tier = KV_BLOCKS[label]
    from bench.p426_plan import kv_leg_name

    return kv_leg_name(kind, arm, block, tier, **({"stage": kv_stage(stage)} if kv_stage(stage) else {}))


def kv_tune_of(arm, label, kind=None, stage=None, part=None):
    """The leg's tune; A5 (`kind="longctx"`) has its own (`m76-<arm>-lc-b<k>`, erratum v1.2); S31-P13 stage 4 `m76-st4-…`."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    block, tier = KV_BLOCKS[label]
    from bench.p426_plan import kv_tune

    return kv_tune(arm, block, False, tier, axis=kind, **({"stage": kv_stage(stage)} if kv_stage(stage) else {}))


def _kv_member(rows_root, path, where, want_dir=False):
    """A KV Wave 1 member path: present, under rows_root, never a smoke / archive / P426 (mtp) location."""
    path = Path(path)
    ok = path.is_dir() if want_dir else path.is_file()
    if not ok:
        raise RefusalError(f"{where}: required {'directory' if want_dir else 'file'} {_rel_or_name(rows_root, path)} is missing")
    try:
        rel = path.resolve().relative_to(Path(rows_root).resolve()).as_posix()
    except (OSError, ValueError):
        raise RefusalError(f"{where}: {path.name} resolves outside rows_root (deny-listed)") from None
    for pattern, what in KV_DENY_PATTERNS:
        if pattern.search(rel):
            raise RefusalError(f"{where}: {rel} is deny-listed ({what})")
    return path


def load_kv_ids(reader):
    """`m76/ids.json` read structurally (the planner rebuilds it; B8 reads the committed file): per kind its block lists, none
    overlapping; A5's items, per-row sampler seeds and token budget; A4's request seeds. v1.4: A5's tier-2 blocks
    (`axes.longctx.tier2`) when the plan has a second look; A5's `items` are tier 1 then tier 2 (nested)."""
    doc = reader.read_json(reader.root / KV_ROOT / "ids.json", "m76/ids.json")
    axes = doc.get("axes") if isinstance(doc, dict) else None
    if not isinstance(axes, dict):
        raise RefusalError("m76/ids.json has no axes")
    out = {}
    for kind in KV_ITEM_KINDS:
        ax = axes.get(kind)
        if not isinstance(ax, dict):
            raise RefusalError(f"m76/ids.json has no axes.{kind}")
        blocks = {"b1": ax.get("block1"), "b2": ax.get("block2")}
        if kind == "math500" or (kind == "longctx" and "tier2" in ax):
            t2 = ax.get("tier2") if isinstance(ax.get("tier2"), dict) else {}
            blocks.update({"t2-b1": t2.get("block1"), "t2-b2": t2.get("block2")})
        seen = set()
        for label, lst in blocks.items():
            if not isinstance(lst, list) or not lst:
                raise RefusalError(f"m76/ids.json axes.{kind}.{label} is not a non-empty list")
            keys = [json.dumps(x) for x in lst]
            if len(set(keys)) != len(keys) or seen & set(keys):
                raise RefusalError(f"m76/ids.json axes.{kind}: {label} repeats an item or overlaps another block")
            seen |= set(keys)
        out[kind] = blocks
    rs = axes["reasoning"].get("request_seeds")
    lc = axes["longctx"]
    if not isinstance(rs, dict) or not isinstance(lc.get("sampler_seeds"), dict) or not isinstance(lc.get("items"), list):
        raise RefusalError("m76/ids.json lacks the A4 request seeds or the A5 items / sampler seeds")
    out["request_seeds"], out["longctx_seeds"] = rs, lc["sampler_seeds"]
    out["longctx_items"] = {i["id"]: i for i in lc["items"]}
    out["longctx_chain_len"] = lc.get("chain_len")
    out["longctx_budget"] = lc.get("budget") or {}
    lc_t1 = sorted(i for label in ("b1", "b2") for i in out["longctx"][label])
    lc_t2 = sorted(i for label in KV_TIER2 for i in out["longctx"].get(label) or [])
    lc_order = [i.get("id") for i in lc["items"] if isinstance(i, dict)]
    if (sorted(lc_order[:len(lc_t1)]) != lc_t1 or sorted(lc_order[len(lc_t1):]) != lc_t2
            or (lc.get("tier1") is not None and sorted(lc["tier1"]) != lc_t1)
            or ("tier2" in lc and sorted((lc["tier2"] or {}).get("items") or []) != lc_t2)):
        raise RefusalError("m76/ids.json axes.longctx.items are not tier 1 then tier 2 (nested) or its tier lists disagree")
    out["longctx_order"] = lc_order
    order = axes["math500"].get("order")
    t1 = [i for label in ("b1", "b2") for i in out["math500"][label]]
    t2 = [i for label in ("t2-b1", "t2-b2") for i in out["math500"][label]]
    if not isinstance(order, list) or sorted(order[:len(t1)]) != sorted(t1) or sorted(order[len(t1):]) != sorted(t2):
        raise RefusalError("m76/ids.json axes.math500.order is not tier 1 then tier 2 (nested)")
    out["math500_order"] = order
    return out


def _kv_longctx(reader, ldir, tune, ids, label, where, entry_dir, result_rels=None):
    """A5's per-item results: `retrieval.<tune>.<id>.json` / `reasoning.<tune>.<id>.json` (records[0].rows, one row) and their
    manifests; rows `{id: item id, seed: sampler_seed, row}`. `result_rels` (v1.1 F1.2) collects {id: the result file read}."""
    rows, manifests = [], {}
    result_rels = {} if result_rels is None else result_rels
    for iid in ids["longctx"][label]:
        item = ids["longctx_items"].get(iid)
        if item is None:
            raise RefusalError(f"{where}: {iid} is not an A5 item")
        stem = f"{'retrieval' if item['task'] == 'retrieval' else 'reasoning'}.{tune}.{iid}"
        doc = reader.read_json(_kv_member(reader.root, entry_dir / f"{stem}.json", where), f"{where} {iid} result")
        result_rels[iid] = reader.rel(entry_dir / f"{stem}.json")
        try:
            got = [r for rec in doc["records"] for r in rec["rows"]]
        except (KeyError, TypeError):
            raise RefusalError(f"{where}: {stem}.json has no records[].rows") from None
        if len(got) != 1 or not isinstance(got[0], dict):
            raise RefusalError(f"{where}: {stem}.json holds {len(got)} rows (one draw per A5 item)")
        seed = got[0].get("sampler_seed")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise RefusalError(f"{where}: {stem}.json: the row has no integer sampler_seed")
        manifests[iid] = reader.read_json(_kv_member(reader.root, entry_dir / f"{stem}.manifest.json", where),
                                          f"{where} {iid} manifest")
        man = manifests[iid] if isinstance(manifests[iid], dict) else {}
        samp = man.get("sampling") if isinstance(man.get("sampling"), dict) else {}
        limit = (man.get("kv") or {}).get("max_kv_cache_size") if isinstance(man.get("kv"), dict) else None
        from bench.m76_ids import resolved_of

        # erratum v1.2: the row's OWN resolved budget — its prompt tokens, the leg's max_tokens / thinking budget, the served cap
        resolved, thinking = resolved_of(got[0], samp.get("max_tokens"), limit, samp.get("thinking_budget"))
        rows.append(dict(id=iid, seed=seed, row=dict(got[0], task=item["task"], rung=item["rung"], resolved_max_tokens=resolved,
                                                    resolved_thinking_budget=thinking,
                                                    thinking_budget=samp.get("thinking_budget"))))
    return rows, manifests


def load_kv_leg(reader, kind, arm, label, ids=None, stage=None, part=None):
    """One KV Wave 1 leg (receipt, SCRUB manifest, its result files) from `m76/wave1/<leg>/` and `<entry>/<stem>…` (S31-P13
    stage 4: `m76/wave1.st4/<leg>/`, the stage-4 names)."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    root = reader.root
    leg, tune = kv_leg_of(kind, arm, label, stage), kv_tune_of(arm, label, kind, stage)
    where = f"pair {kind} {label} {arm} {leg}"
    ldir = _kv_member(root, root / kv_w1_ns(stage) / leg, where, want_dir=True)
    receipt = reader.read_json(_kv_member(root, ldir / f"{leg}.receipt.json", where), f"{where} receipt")
    scrub = reader.read_json(_kv_member(root, ldir / "SCRUB_MANIFEST.json", where), f"{where} SCRUB_MANIFEST.json")
    for doc, what in ((receipt, "receipt"), (scrub, "SCRUB_MANIFEST.json")):
        if not isinstance(doc, dict):
            raise RefusalError(f"{where}: {what} is not an object")
    out = dict(kind=kind, arm=arm, block=label, leg=leg, tune=tune, dir=ldir, receipt=receipt, scrub=scrub)
    if kind == "m1":
        mdir = ldir / "m1" / ENTRY
        for what, path in (("result", mdir / "result.json"), ("job", mdir / "job.json"), ("report", ldir / "m1" / "report.json")):
            out[what] = reader.read_json(_kv_member(root, path, where), f"{where} {what}.json")
            if not isinstance(out[what], dict):
                raise RefusalError(f"{where}: {what}.json is not an object")
        return out
    edir = root / ENTRY
    if kind == "longctx":
        out["result_rels"] = {}
        out["rows"], out["manifests"] = _kv_longctx(reader, ldir, tune, ids, label, where, edir, out["result_rels"])
        out["manifest"] = next(iter(out["manifests"].values()), {})
        return out
    rows_path = _kv_member(root, edir / W1_ROWS[kind].format(tune=tune), where)
    out["rows_rel"] = reader.rel(rows_path)
    out["rows"], out["record"], out["doc"] = _w1_rows(reader, kind, rows_path, where)
    out["manifest"] = reader.read_json(_kv_member(root, edir / W1_MANIFEST[kind].format(tune=tune), where), f"{where} manifest")
    if not isinstance(out["manifest"], dict):
        raise RefusalError(f"{where}: manifest is not an object")
    if kind == "math500":
        out["score"] = reader.read_json(_kv_member(root, edir / f"math500.{tune}.score.json", where), f"{where} score.json")
    return out


def _kv_receipt_reasons(kind, m):
    r, leg, arm = m["receipt"], m["leg"], m["arm"]
    reasons = []
    if r.get("verdict") != "VALID":
        reasons.append(f"rule 1: {arm} {leg} receipt verdict {r.get('verdict')!r} != 'VALID'")
    if r.get("problems") != []:
        reasons.append(f"rule 1: {arm} {leg} receipt problems {r.get('problems')!r} != []")
    for field, want in (("name", leg), ("arm", arm), ("kind", "qualify" if kind == "m1" else kind)):
        if r.get(field) != want:
            reasons.append(f"rule 1: {arm} {leg} receipt {field} {r.get(field)!r} != {want!r}")
    if kind == "m1" and m["result"].get("status") != "ok":
        reasons.append(f"rule 1: {arm} {leg} m1 result.json status {m['result'].get('status')!r} != 'ok'")
    return reasons


def _kv_pins_reasons(frozen, frozen_sha, a, b, label):
    reasons = []
    pa, pb = a["receipt"].get("pins"), b["receipt"].get("pins")
    if _strip_frozen_sha(pa) != _strip_frozen_sha(pb):
        reasons.append(f"rule 2a: receipt pins (without frozen_sha) differ between {a['arm']} and {b['arm']}: "
                       f"{_diff_values(_strip_frozen_sha(pa), _strip_frozen_sha(pb), a['arm'], b['arm'])}")
    for m in (a, b):
        r, arm, leg = m["receipt"], m["arm"], m["leg"]
        pins = r.get("pins") if isinstance(r.get("pins"), dict) else {}
        state = r.get("state") if isinstance(r.get("state"), dict) else {}
        if _strip_frozen_sha(pins) != frozen:
            reasons.append(f"rule 2a: {arm} {leg} receipt pins (without frozen_sha) != run/{label}: "
                           f"{_diff_values(_strip_frozen_sha(pins), frozen, arm, 'frozen')}")
        for what, got in (("pins.frozen_sha", pins.get("frozen_sha")), ("state.frozen_sha", state.get("frozen_sha"))):
            if got != frozen_sha:
                reasons.append(f"rule 2a: {arm} {leg} {what} {got!r} != sha256 of {label} {frozen_sha}")
        if state.get("stack_head") != frozen.get(f"stack_head_{arm}"):
            reasons.append(f"rule 2a: {arm} {leg} state.stack_head {state.get('stack_head')!r} != frozen stack_head_{arm} "
                           f"{frozen.get(f'stack_head_{arm}')!r}")
    return reasons


def _kv_registry_reasons(kind, frozen, registry_git, texts, a, b):
    from bench.p426_plan import kv_registry_delta_problems

    reasons = []
    for m in (a, b):
        arm, leg = m["arm"], m["leg"]
        want = frozen.get(f"registry_{arm}_sha")
        if registry_git[arm] != want:
            reasons.append(f"rule 2b: {arm} sha256 of git show stack_head_{arm}:main_models.yaml {registry_git[arm]} != "
                           f"frozen registry_{arm}_sha {want!r}")
        if kind == "m1":
            got = m["report"].get("registry_sha256")
        elif kind == "longctx":
            got = sorted({(man.get("registry") or {}).get("sha256") for man in m["manifests"].values()}, key=str)
            got = got[0] if len(got) == 1 else got
        else:
            reg = m["manifest"].get("registry")
            got = reg.get("sha256") if isinstance(reg, dict) else None
        if got != want:
            reasons.append(f"rule 2b: {arm} {leg} recorded registry sha256 {got!r} != registry_{arm}_sha {want!r}")
    reasons += [f"rule 2b: {p}" for p in kv_registry_delta_problems(texts[a["arm"]], texts[b["arm"]], ENTRY, a["arm"], b["arm"])]
    return reasons


def _kv_tokens(m, kind, worktrees=KV_A7_WORKTREES):
    """The leg's worker argv tokens (receipt `worker.cmdline`, PID dropped; M1: job.json argv) with its own worktree component
    normalised; None when missing."""
    if kind == "m1":
        argv = m["job"].get("argv")
        toks = list(argv) if isinstance(argv, list) and all(isinstance(t, str) for t in argv) else None
    else:
        w = m["receipt"].get("worker")
        cmd = w.get("cmdline") if isinstance(w, dict) else None
        first, _, rest = (cmd or "").strip().partition(" ")
        toks = rest.split() if cmd and first.isdigit() else None
    if toks is None:
        return None
    own = _kv_path_re(m["arm"], worktrees)
    return [own.sub("m76-ARM", t) for t in toks]


def _kv_argv_reasons(kind, a, b, worktrees=KV_A7_WORKTREES):
    from bench.p426_plan import kv_argv_problems

    what = "job.json argv" if kind == "m1" else "receipt worker.cmdline"
    ta, tb = _kv_tokens(a, kind, worktrees), _kv_tokens(b, kind, worktrees)
    if ta is None or tb is None:
        return [f"rule 2c: {what} missing or unparsable ({a['arm'] if ta is None else b['arm']})"]
    reasons = [f"rule 2c: {m['arm']} {m['leg']} {what} names another arm's worktree: {f}"
               for m, t in ((a, ta), (b, tb)) for f in [_kv_foreign(t, m["arm"], worktrees)] if f]
    return reasons + [f"rule 2c: {what}: {p}" for p in kv_argv_problems(ta, tb, a["arm"], b["arm"], where="worker")]


# volatile per run (timestamp, the router's / its exit block's pids) / checked by rule 2b (registry sha) / the arm's own tune KEY
# (`gather(tune=)`: a key, never provenance) / M72's descriptive TQ4 route counts (present only under a TQ4 mode)
KV_PROVENANCE_EXCLUDED = ("timestamp", "router", "router_exit", "registry", "tune", "tq4_route_counts_at_creation",
                          "tq4_route_counts_at_exit", "result_file", "result_sha256")
KV_RESULT_STAMPS = ("result_file", "result_sha256")    # v1.1 F1.2: per-arm integrity (`_kv_result_reasons`), never cross-arm
KV_STAMPED_KINDS = ("reasoning", "longctx")            # round 2 (R1): run_reasoning / run_retrieval write both stamps
KV_PROVENANCE_WHITELIST = frozenset({                            # the KV / mode keys (+ the arm commit) that may differ
    ("kv", "kv_bits"), ("kv", "tq4_attention"), ("kv", "kv_quant_scheme"),
    ("runtime", "tq4_attention"), ("runtime", "kv_bits"),
    ("fingerprint", "kv_bits"), ("fingerprint", "runtime", "tq4_attention"), ("fingerprint", "kv_extra", "kv_quant_scheme"),
    ("git", "stack_head"),
})


def kv_provenance(manifest):
    """The complete normalized provenance of a manifest (erratum v1.2): every recorded block (sampling profile and sampling,
    kv, quant, runtime controls, git incl. the serving-path hashes, box, model, fingerprint version) plus
    `bench.provenance.config_fingerprint` at the manifest's own version; only the volatile `timestamp` / `router` and the
    rule-2b `registry` block are left out."""
    from bench import provenance

    m = manifest if isinstance(manifest, dict) else {}
    out = {k: v for k, v in m.items() if k not in KV_PROVENANCE_EXCLUDED}
    out["fingerprint"] = provenance.config_fingerprint(m) if m else None
    out["fingerprint_version"] = m.get("fingerprint_version")
    return out


def _leaf_diffs(a, b, path=()):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append((path + (k,), a.get(k, "<absent>"), b.get(k, "<absent>")))
            else:
                out += _leaf_diffs(a[k], b[k], path + (k,))
        return out
    return [] if a == b and type(a) is type(b) else [(path, a, b)]


def _kv_strings(obj):
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _kv_strings(v)]
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _kv_strings(v)]
    return [obj] if isinstance(obj, str) else []


def _kv_own_paths(obj, arm, worktrees=KV_A7_WORKTREES):
    """v1.1 F1.1: every string leaf with the arm's OWN worktree component normalised (`m76-q-ARM` / `m76-f45-ARM`)."""
    if isinstance(obj, dict):
        return {k: _kv_own_paths(v, arm, worktrees) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_kv_own_paths(v, arm, worktrees) for v in obj]
    if isinstance(obj, str):
        return _kv_path_re(arm, worktrees).sub(lambda m: m.group(0)[:m.group(0).rfind("-")] + "-ARM", obj)
    return obj


def kv_provenance_problems(ma, mb, a, b, worktrees=KV_A7_WORKTREES):
    """Every difference between the two arms' normalized provenance outside the whitelist (the KV / mode keys, the arm commit).
    v1.1 F1.1: each arm's own worktree component normalised per arm first; a leaf naming another arm's worktree is a problem.
    Content hashes beside paths stay compared; `result_file` / `result_sha256` are per-arm integrity (`_kv_result_reasons`).
    B4b-2 §3.1: `worktrees` = the axis' arm-worktree prefixes (`KV_AXES`)."""
    pa, pb = kv_provenance(ma), kv_provenance(mb)
    if pa.get("fingerprint_version") is None:
        return [f"{a}: manifest has no fingerprint_version"]
    out = [f"{arm} manifest names another arm's worktree: {foreign[:3]}"
           for arm, prov in ((a, pa), (b, pb)) for foreign in [_kv_foreign(set(_kv_strings(prov)), arm, worktrees)] if foreign]
    pa, pb = _kv_own_paths(pa, a, worktrees), _kv_own_paths(pb, b, worktrees)
    return out + [f"{'.'.join(map(str, p))} differs ({a} {x!r}, {b} {y!r})" for p, x, y in _leaf_diffs(pa, pb)
                  if tuple(p) not in KV_PROVENANCE_WHITELIST]


def _kv_result_reasons(reader, kind, a, b):
    """v1.1 F1.2: per arm (per A5 item), the manifest's `result_file` is the basename of the result file B8 read and its
    `result_sha256` the sha256 of the bytes B8 read; absent or unequal → a rule-2d reason naming the arm. Round 2 (R1): required
    on every manifest of the stamped kinds (`KV_STAMPED_KINDS`: their runners write both); the other kinds stay unstamped."""
    if kind not in KV_STAMPED_KINDS:
        return []
    per = {}
    for m in (a, b):
        if kind == "longctx":
            for iid, man in m["manifests"].items():
                per.setdefault(iid, []).append((m, man, m["result_rels"][iid]))
        else:
            per.setdefault(None, []).append((m, m["manifest"], m["rows_rel"]))
    reasons = []
    for iid, entries in sorted(per.items(), key=lambda kv: str(kv[0])):
        mans = [man if isinstance(man, dict) else {} for _m, man, _rel in entries]
        for (m, _man, rel), man in zip(entries, mans):
            where = f"{m['arm']} {m['leg']}" + (f" {iid}" if iid else "")
            want = dict(result_file=Path(rel).name, result_sha256=reader.inputs.get(rel))
            for k in KV_RESULT_STAMPS:
                if k not in man:
                    reasons.append(f"rule 2d: {where} manifest has no {k} (the result file's integrity stamp)")
                elif man[k] != want[k]:
                    reasons.append(f"rule 2d: {where} manifest {k} {man[k]!r} != the result file B8 read ({want[k]!r})")
    return reasons


# erratum v1.3 (A7): per-invocation identity of a tg1 manifest (the probe run id, the worker process, the chain's binding nonce,
# the stamps written after the run) — never provenance; on top of KV_PROVENANCE_EXCLUDED
KV_A7_INVOCATION_KEYS = ("run_id", "worker", "cleanup_status", "continuation_history", "router_history")
KV_A7_INVOCATION_RUNTIME_KEYS = ("invocation_nonce",)
# fix round 4 (T1): the new identity's per-invocation probe session (S27 §3.1) — run directory, process id, start time; any
# other `probe_session` key stays compared
KV_INVOCATION_PROBE_SESSION_KEYS = ("run_dir", "sid", "started")
# the observed worker fingerprint (`bench.arm_identity`) carries the KV delta: compared with only these removed
KV_A7_ARM_IDENTITY_FLAGS = ("--kv-bits", "--tq4-attention", "--kv-quant-scheme")
KV_A7_ARM_IDENTITY_ENTRY = ("kv_bits", "tq4_attention")


def kv_normalise(manifest):
    """A Wave 2 (tg1 / tg2) invocation manifest with its per-invocation identity removed and its arm fingerprint reduced to the
    non-KV part (`arm_identity_sha256` is that fingerprint's hash, so it is dropped and the reduced fingerprint compared
    instead). Corpus-neutral (B4b-2 §3.4): no key is dropped for one corpus only."""
    m = json.loads(json.dumps(manifest)) if isinstance(manifest, dict) else {}
    for k in KV_A7_INVOCATION_KEYS:
        m.pop(k, None)
    ps = m.get("probe_session")
    if isinstance(ps, dict):
        for k in KV_INVOCATION_PROBE_SESSION_KEYS:
            ps.pop(k, None)
        if not ps:
            m.pop("probe_session")
    rt = m.get("runtime")
    if isinstance(rt, dict):
        for k in KV_A7_INVOCATION_RUNTIME_KEYS:
            rt.pop(k, None)
        rt.pop("arm_identity_sha256", None)
        ident = rt.get("arm_identity")
        if isinstance(ident, dict):
            if isinstance(ident.get("flags"), dict):
                ident["flags"] = {k: v for k, v in ident["flags"].items() if k not in KV_A7_ARM_IDENTITY_FLAGS}
            if isinstance(ident.get("entry"), dict):
                ident["entry"] = {k: v for k, v in ident["entry"].items() if k not in KV_A7_ARM_IDENTITY_ENTRY}
    return m


kv_a7_normalise = kv_normalise        # A7's name (kept)


def _kv_a7_manifests(reader, att, session, where):
    """{rows file name: manifest} of one attempt's session directory (every non-DNF rows file needs its `.manifest.json`;
    None marks a missing / unreadable one)."""
    sdir = att["path"] / session
    out = {}
    for f in sorted(sdir.glob("*.jsonl")):
        if _is_dnf_file(f):
            continue
        mp = f.with_suffix(".manifest.json")
        data = reader.try_read_bytes(mp) if mp.is_file() else None
        try:
            doc = json.loads(data) if data is not None else None
        except ValueError:
            doc = None
        out[f.name] = doc if isinstance(doc, dict) else None
    return out


def kv_provenance_reasons(reader, session, atts, ref, test, worktrees=KV_A7_WORKTREES):
    """Erratum v1.3: both arms' per-invocation provenance manifests, compared per `runtime.lang` with `kv_provenance_problems`
    (the Wave 1 normalisation and whitelist, after `kv_normalise`); any other difference rejects the session pair. B4b-2 §3.4:
    corpus-neutral (A7 and A8); `worktrees` = the axis' arm-worktree prefixes."""
    reasons, by_lang = [], {}
    for arm in (ref, test):
        mans = _kv_a7_manifests(reader, atts[arm], session, f"pair {session} {arm}")
        for name, man in mans.items():
            if man is None:
                reasons.append(f"rule 2d: {arm} {atts[arm]['name']} {session}/{name} has no readable provenance manifest")
                continue
            lang = (man.get("runtime") or {}).get("lang") if isinstance(man.get("runtime"), dict) else None
            by_lang.setdefault(lang, {}).setdefault(arm, []).append((name, man))
    seen = set()
    for lang in sorted(by_lang, key=str):
        cell = by_lang[lang]
        for arm in (ref, test):
            if arm not in cell:
                reasons.append(f"rule 2d: {arm} {session} has no provenance manifest for language {lang!r}")
        for na, ma in cell.get(ref, []):
            for nb, mb in cell.get(test, []):
                for p in kv_provenance_problems(kv_normalise(ma), kv_normalise(mb), ref, test, worktrees):
                    if p not in seen:
                        seen.add(p)
                        reasons.append(f"rule 2d: {session} manifest provenance ({lang}: {na} / {nb}): {p}")
    return reasons


kv_a7_provenance_reasons = kv_provenance_reasons      # A7's name (kept)


def _kv_manifest_reasons(ma, mb, a, b, where="", worktrees=KV_A7_WORKTREES):
    reasons = [f"rule 2d: manifest{where} provenance: {p}" for p in kv_provenance_problems(ma, mb, a, b, worktrees)]
    for m, arm in ((ma, a), (mb, b)):
        samp = m.get("sampling") if isinstance(m.get("sampling"), dict) else {}
        if samp.get("thinking_budget") != THINKING_BUDGET:
            reasons.append(f"rule 2d: {arm} manifest{where} sampling.thinking_budget {samp.get('thinking_budget')!r} != "
                           f"{THINKING_BUDGET}")
    return reasons


def _kv_equal_reasons(kind, a, b, worktrees=KV_A7_WORKTREES):
    """Rule 2d under kv: everything but the KV fields equal (the drafter included: both arms MTP ON), every row of both arms
    engaged. S31-P13: `worktrees` = the stage's arm-worktree prefixes."""
    reasons = []
    if kind == "m1":
        sa = {k: v for k, v in (a["result"].get("served") or {}).items() if k not in KV_M1_SERVED_FIELDS}
        sb = {k: v for k, v in (b["result"].get("served") or {}).items() if k not in KV_M1_SERVED_FIELDS}
        if sa != sb:
            reasons.append(f"rule 2d: m1 served (except {list(KV_M1_SERVED_FIELDS)}) differs: {_diff_values(sa, sb, a['arm'], b['arm'])}")
        if (a["result"].get("snapshots") or {}) != (b["result"].get("snapshots") or {}):
            reasons.append("rule 2d: m1 snapshots differ (target and drafter: both arms MTP ON)")
        for f in M1_REPORT_EQUAL:
            if a["report"].get(f) != b["report"].get(f):
                reasons.append(f"rule 2d: m1 report.{f} differs: {a['arm']} {a['report'].get(f)!r} {b['arm']} {b['report'].get(f)!r}")
        qa, qb = m1_qualify(a), m1_qualify(b)
        if qa.get("generate_seed") != qb.get("generate_seed"):
            reasons.append(f"rule 2d: m1 qualify.generate_seed differs: {qa.get('generate_seed')!r} {qb.get('generate_seed')!r}")
        za, zb = (qa.get("prompt") or {}).get("sized"), (qb.get("prompt") or {}).get("sized")
        if za != zb or za is None:
            reasons.append(f"rule 2d: m1 qualify.prompt.sized differs or is missing: {za!r} {zb!r}")
        return reasons
    if kind == "longctx":
        for iid in sorted(set(a["manifests"]) | set(b["manifests"])):
            reasons += _kv_manifest_reasons(a["manifests"].get(iid) or {}, b["manifests"].get(iid) or {}, a["arm"], b["arm"],
                                            where=f" {iid}", worktrees=worktrees)
    else:
        reasons += _kv_manifest_reasons(a["manifest"], b["manifest"], a["arm"], b["arm"], worktrees=worktrees)
        if kind == "reasoning":
            for m in (a, b):
                params = (m.get("doc") or {}).get("params")
                got = params.get("thinking_budget") if isinstance(params, dict) else None
                if got != THINKING_BUDGET:
                    reasons.append(f"rule 2d: {m['arm']} {m['leg']} reasoning params.thinking_budget {got!r} != {THINKING_BUDGET}")
        if kind in BUDGET_ROW_KINDS:
            ba = {json.dumps(r["id"]): r["row"].get("thinking_budget") for r in a["rows"]}
            bb = {json.dumps(r["id"]): r["row"].get("thinking_budget") for r in b["rows"]}
            bad = [f"{json.loads(k)}: {ba.get(k)!r} / {bb.get(k)!r}" for k in sorted(set(ba) | set(bb))
                   if ba.get(k) != bb.get(k) or ba.get(k) != THINKING_BUDGET]
            if bad:
                reasons.append(f"rule 2d: row thinking_budget differs across the pair or != {THINKING_BUDGET} ({len(bad)}): {bad[:5]}")
    for m in (a, b):
        bad = [f"{r['id']} {label}: {why}" for r in m["rows"] for label, d in _drafts(kind, r["row"])
               for why in [_draft_problem("on", d)] if why]
        if bad:
            reasons.append(f"rule 2d: {m['arm']} rows are not engaged (both KV arms are MTP ON) ({len(bad)}): {bad[:5]}")
    return reasons


def _kv_budget_mismatch(iid, frozen, arm_rows):
    """Erratum v1.2: each arm's A5 row carries the item's frozen prompt token count and its own resolved budget equals the frozen
    one (so both arms are equal); the differences, or [] when they hold."""
    if not isinstance(frozen, dict):
        return [f"{iid} has no frozen budget in m76/ids.json"]
    bad = []
    for arm, row in arm_rows:
        if row.get("prompt_tokens") != frozen.get("prompt_tokens"):
            bad.append(f"{arm} prompt_tokens {row.get('prompt_tokens')!r} != frozen {frozen.get('prompt_tokens')!r}")
        if row.get("resolved_max_tokens") != frozen.get("resolved_max_tokens"):
            bad.append(f"{arm} resolved max_tokens {row.get('resolved_max_tokens')!r} != frozen "
                       f"{frozen.get('resolved_max_tokens')!r}")
        if row.get("resolved_thinking_budget") != frozen.get("resolved_thinking_budget"):
            bad.append(f"{arm} resolved thinking budget {row.get('resolved_thinking_budget')!r} != frozen "
                       f"{frozen.get('resolved_thinking_budget')!r}")
    return bad


def _kv_keys(kind, label, ids, a, b):
    """Rule 3 + rule 7 under kv: the planned items in both arms, equal seeds (A4: the request seeds; A5: the planned per-row
    sampler seeds), the identity hash per arm."""
    planned = ids[kind][label]
    verified, by_arm = 0, {}
    for m in (a, b):
        where = f"pair {kind} {label} {m['arm']} {m['leg']}"
        seen = {}
        for r in m["rows"]:
            k = json.dumps(r["id"])
            if k in seen:
                raise RefusalError(f"{where}: duplicate row key ({label}, {r['id']})")
            seen[k] = r
        if set(seen) != {json.dumps(x) for x in planned} or len(m["rows"]) != len(planned):
            raise RefusalError(f"{where}: row ids != the ids.json {kind} {label} list")
        for r in m["rows"]:
            r["identity"] = _identity_sha(kind, r["row"])
            verified += kind in ("math500", "cjudge")
        by_arm[m["arm"]] = seen
    accepted, rejected = [], []
    for x in planned:
        k = json.dumps(x)
        ra, rb = by_arm[a["arm"]][k], by_arm[b["arm"]][k]
        key = [label, x, ra["seed"]]
        want = (ids["request_seeds"].get(str(x)) if kind == "reasoning" else
                ids["longctx_seeds"].get(x) if kind == "longctx" else None)
        if want is not None or kind in ("reasoning", "longctx"):
            bad = [f"{m['arm']} sampler_seed {r['seed']} != planned {want!r}" for m, r in ((a, ra), (b, rb)) if r["seed"] != want]
            if bad:
                rejected.append(dict(key=key, reason="seed mismatch: " + "; ".join(bad)))
                continue
        if ra["seed"] != rb["seed"]:
            rejected.append(dict(key=key, reason=f"seed mismatch: {a['arm']} {ra['seed']} {b['arm']} {rb['seed']}"))
            continue
        if kind == "longctx":
            bad = _kv_budget_mismatch(x, ids["longctx_budget"].get(x), ((a["arm"], ra["row"]), (b["arm"], rb["row"])))
            if bad:
                rejected.append(dict(key=key, reason="budget mismatch: " + "; ".join(bad)))
                continue
        accepted.append(dict(key=key, identical=ra["identity"] == rb["identity"],
                             sha256={a["arm"]: ra["identity"], b["arm"]: rb["identity"]}))
    return accepted, rejected, verified


def kv_check_roots(rows_root):
    from bench import generate

    try:
        if Path(rows_root).resolve() != Path(generate.results_root()).resolve():
            raise RefusalError("rows_root does not resolve to bench.generate.results_root() (A1 regrades through bench.grade)")
    except OSError:
        raise RefusalError("rows_root is unresolvable") from None


def _kv_frozen(reader, pair, build="s3", stage=None, part=None):
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import kv_record_problems

    rel = f"{kv_w1_ns(stage)}/run/frozen.{build}.json"
    data = reader.read_bytes(_kv_member(reader.root, reader.root / rel, rel), rel)
    frozen = _parse_json(data, rel)
    if not isinstance(frozen, dict):
        raise RefusalError(f"{rel} is not an object")
    kv_record_stage_refusal(frozen, stage, rel)                 # S31-P13: never the other stage's record
    problems = kv_record_problems(frozen, build, pair, **({"stage": kv_stage(stage)} if kv_stage(stage) else {}))
    if problems:
        raise RefusalError(f"{rel}: not the KV record of the pair {list(pair)}: " + "; ".join(problems)[:600])
    return frozen, hashlib.sha256(data).hexdigest(), rel


def kv_st4_shipped_recheck(frozen, texts):
    """S31-P13 constraint 10: from the arm commits B8 read ({x, v: main_models.yaml text}), X's entry hashes to the frozen
    record's `shipped.entry_sha256` (the freeze rule's `canonical_entry_sha256`) and V's entry = X's + `tq4_attention: m72_v1`.
    Returns {entry_sha256, x_entry_sha256, problems}; a problem is a reason, never a pass."""
    from bench.p426_leg import _same
    from bench.p426_plan import STAGE4_V_MODE, canonical_entry, canonical_entry_sha256

    shipped = frozen.get("shipped") if isinstance(frozen.get("shipped"), dict) else {}
    want = shipped.get("entry_sha256")
    got, problems = None, []
    if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
        problems.append(f"the frozen record holds no shipped entry sha256 ({want!r})")
    try:
        got = canonical_entry_sha256(texts["x"], ENTRY)
        x, v = canonical_entry(texts["x"], ENTRY), canonical_entry(texts["v"], ENTRY)
    except (ValueError, KeyError) as exc:
        return dict(entry_sha256=want, x_entry_sha256=got, problems=problems + [f"arm registry: {exc}"])
    if got != want:
        problems.append(f"x: the {ENTRY} entry at stack_head_x hashes {got}, not the shipped entry {want!r}")
    if not _same(v, dict(x, tq4_attention=STAGE4_V_MODE)):
        problems.append(f"v: the {ENTRY} entry at stack_head_v is not X's + `tq4_attention: {STAGE4_V_MODE}`")
    return dict(entry_sha256=want, x_entry_sha256=got, problems=problems)


def kv_shipped_recheck(stage, frozen, texts):
    """The identity's shipped-entry re-check (`Identity.shipped_recheck`): part 1 `kv_st4_shipped_recheck` (X = the shipped
    entry, V = X + `m72_v1`); part 2 `p426_plan.shipped_recheck_problems` (V = the shipped X + `m72_v1`, N16 = the base);
    None under stage 3."""
    from bench.p426_plan import shipped_recheck_problems

    idn = kv_stage(stage)
    if idn is None or idn.shipped_recheck is None:
        return None
    if idn.shipped_recheck == "x":
        return kv_st4_shipped_recheck(frozen, texts)
    return shipped_recheck_problems(idn, frozen, texts, ENTRY)


def verify_wave1_kv(rows_root, repo, pair, kinds=None, build="s3", stage=None, part=None):
    """B8 Wave 1 under kv: one record per (kind, block label) of the pair; Math500's and A5's (v1.4) tier-2 blocks are
    `not_run` (not refused) when neither arm has the leg; an A5 tier-2 leg without a tier 2 in m76/ids.json refuses.
    C354: `kinds=None` = the build's planned kinds (`p426_plan.kv_w1_kinds`); each dropped kind's blocks are `not_run` and
    `dropped` = {kind: ruling}; a missing leg of a verified kind refuses. S31-P13 `stage=4`: the pair (x, v) on build s4, the
    stage-4 record / legs / worktrees (`m76/wave1.st4/`), M1 dropped by the stage-keyed ruling; the record carries `stage: 4`."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import check_stage_build, check_stage_pair, kv_w1_dropped, kv_w1_kinds, pair_label

    stage = kv_stage(stage)
    try:
        ref, test = check_stage_pair(stage, *pair)          # S32-P5 P1: stage 3 (None) exactly (n16, x)
        if stage:
            check_stage_build(stage, build)
    except ValueError as exc:
        raise RefusalError(str(exc)) from None
    worktrees = kv_w1_worktrees(stage)
    dropped = {}
    if kinds is None:
        try:
            kinds, dropped = kv_w1_kinds(build, stage), kv_w1_dropped(build, stage)
        except ValueError as exc:
            raise RefusalError(str(exc)) from None
    kv_check_roots(rows_root)
    reader = Reader(rows_root, confine=True)
    frozen, frozen_sha, frozen_rel = _kv_frozen(reader, (ref, test), build, stage)
    ids = load_kv_ids(reader)
    top = repo_top(repo)
    texts, registry_git = {}, {}
    for arm in (ref, test):
        commit = resolve_commit(top, frozen.get(f"stack_head_{arm}"), f"frozen stack_head_{arm}")
        data = git_bytes(top, ["show", f"{commit}:main_models.yaml"], f"git show stack_head_{arm}:main_models.yaml")
        texts[arm], registry_git[arm] = data.decode("utf-8", errors="replace"), hashlib.sha256(data).hexdigest()
    recheck = kv_shipped_recheck(stage, frozen, texts)                   # S31-P13 constraint 10 (S32-P5: per identity)
    pairs, not_run = [], []
    for kind in kinds:
        if kind not in KV_W1_KINDS:
            raise RefusalError(f"unknown Wave 1 kind {kind!r}")
    for kind in kinds:
        for label in (list(KV_BLOCKS) if kind in KV_TIERED_KINDS else ["b1", "b2"]):
            if label in KV_TIER2 and not any((reader.root / kv_w1_ns(stage) / kv_leg_of(kind, arm, label, stage)).exists()
                                             for arm in (ref, test)):
                not_run.append(f"{kind}/{label}")
                continue
            if kind in KV_ITEM_KINDS and label not in ids[kind]:     # C354: an item-less kind (m1) never indexes ids
                raise RefusalError(f"{kind}/{label}: a tier-2 leg exists but m76/ids.json has no {kind} tier 2")
            a, b = (load_kv_leg(reader, kind, arm, label, ids, stage) for arm in (ref, test))
            reasons, scrub_ok, scrub_n = [], 0, 0
            for m in (a, b):
                reasons += _kv_receipt_reasons(kind, m)
                r, ok, n = _w1_scrub_reasons(reader, m)
                reasons, scrub_ok, scrub_n = reasons + r, scrub_ok + ok, scrub_n + n
            reasons += _kv_pins_reasons(frozen, frozen_sha, a, b, Path(frozen_rel).name)
            reasons += _kv_registry_reasons(kind, frozen, registry_git, texts, a, b)
            reasons += _kv_argv_reasons(kind, a, b, worktrees)
            reasons += _kv_equal_reasons(kind, a, b, worktrees)
            reasons += _kv_result_reasons(reader, kind, a, b)
            if recheck:
                reasons += [f"rule 2b: shipped re-check: {p}" for p in recheck["problems"]]
            reasons = [_pair_reason(kind, label, a, b, r) for r in reasons]
            if kind == "m1":
                keys, rejected, verified = [dict(key=[label], identical=False, identity="none (M1)")], [], 0
            else:
                keys, rejected, verified = _kv_keys(kind, label, ids, a, b)
                rejected = [dict(k, reason=mask_paths(k["reason"])) for k in rejected]
            if rejected:  # erratum v1.2: any rejected planned key rejects the pair (an incomplete pair is never verdicted)
                reasons = reasons + [f"rule 3: {len(rejected)} planned key(s) rejected — the pair is incomplete: "
                                     + "; ".join(f"{k['key'][1]}: {k['reason']}" for k in rejected[:5])]
            speed_valid = a["receipt"].get("speed_valid") is True and b["receipt"].get("speed_valid") is True
            pairs.append(dict(
                kind=kind, axis=KV_W1_AXIS[kind], block=label, tier=KV_BLOCKS[label][1], arms=[ref, test],
                legs={ref: a["leg"], test: b["leg"]}, tunes={ref: a["tune"], test: b["tune"]}, accepted=not reasons,
                reasons=reasons, speed_valid=speed_valid, labels=[] if speed_valid else ["power-invalid"],
                keys_accepted=len(keys), keys_rejected=rejected, keys=keys,
                identical=dict(n=sum(1 for k in keys if k["identical"]), of=0 if kind == "m1" else len(keys)),
                identity_basis={"math500": "content_sha256 (recomputed)", "cjudge": "content_sha256 (recomputed)",
                                "vision": "sha256(description)", "reasoning": "sha256(content)", "longctx": "sha256(content)",
                                "m1": "none"}[kind],
                scrub=dict(verified=scrub_ok, files=scrub_n), content_sha256_verified=verified,
                speed_problems={m["arm"]: m["receipt"].get("speed_problems") for m in (a, b)},
                log={m["arm"]: m["receipt"].get("log") for m in (a, b)}))
    for kind in KV_W1_KINDS:      # C354: the build's dropped kinds, by ruling (never loaded, never refused)
        if kind in dropped and kind not in kinds:
            not_run += [f"{kind}/{label}" for label in (list(KV_BLOCKS) if kind in KV_TIERED_KINDS else ["b1", "b2"])]
    return dict(axis="wave1", lever="kv", **kv_fields(stage), pair=[ref, test], label=pair_label(ref, test),
                generator="bench.p426_verify",
                inputs=dict(sorted(reader.inputs.items())), pairs=pairs, not_run=not_run, dropped=dict(sorted(dropped.items())),
                frozen=dict(sha256=frozen_sha, path=frozen_rel, **{f"stack_head_{a}": frozen.get(f"stack_head_{a}") for a in (ref, test)},
                            **{f"registry_{a}_sha": frozen.get(f"registry_{a}_sha") for a in (ref, test)}),
                registry_git_sha256=registry_git, allowed_delta=dict(registry=["kv_bits", "tq4_attention", "arm note"],
                                                                     argv=["--kv-bits", "--tq4-attention"]),
                **({"shipped_recheck": recheck} if recheck else {}))


# ---------------------------------------------------------------------------------------------------------- A7 (kv)
def kv_sessions():
    """A7's paired sessions (`p426_plan.kv_a7_sessions`, B7's plan), or a refusal."""
    from bench.p426_plan import kv_a7_sessions

    try:
        return kv_a7_sessions()
    except ValueError as exc:
        raise RefusalError(f"A7 plan: {exc}") from None


def _kv_check_member(name, where, arms, axis="A7", spec=None):
    spec = spec if spec is not None else KV_AXES[axis]
    rx = spec["attempt_re"]
    if not isinstance(name, str) or "/" in name or name.startswith(".") or not rx.match(name):
        raise RefusalError(f"{where}: {name!r} is not a {spec['corpus']}-m76-<arm>-<session>.a<k> attempt name")
    for pattern, what in KV_DENY_PATTERNS:
        if pattern.search(name):
            raise RefusalError(f"{where}: {name} is deny-listed ({what})")
    m = rx.match(name)
    if m.group(1) not in arms:
        raise RefusalError(f"{where}: {name} is not an attempt of the pair's arms {list(arms)}")
    return m


def _run_id_of(tree, rid):
    """The run id a row's `final_tree.manifest` path names (`…/<stem>.<run_id>/<lang>__<item>.final_tree/manifest.json`), or None."""
    mpath = tree.get("manifest") if isinstance(tree, dict) else None
    lang, _, item = (rid or "").partition("/")
    if not isinstance(mpath, str):
        return None
    p = Path(mpath)
    if p.name == "manifest.json" and p.parent.name == f"{lang}__{item}.final_tree" and "." in p.parent.parent.name:
        return p.parent.parent.name.rsplit(".", 1)[1] or None
    return None


def discarded_runs(reader, att):
    """r1 B3: {(item id, run id)} of the attempt's discarded slot attempts (`slot_attempts` disposition `harness_fault`, S27
    §5.7), each bound by its own record: the attempt names its invocation, that invocation's provenance manifest names the run
    id, and the chain's `seen_run_ids` holds it. Only that (item, run) may have a published final tree beside the row's."""
    chain = att.get("chain") or {}
    progress = chain.get("progress") if isinstance(chain.get("progress"), dict) else {}
    seen = {r for r in progress.get("seen_run_ids") or [] if isinstance(r, str)}
    invs = {i.get("file"): i for i in progress.get("invocations") or [] if isinstance(i, dict) and isinstance(i.get("file"), str)}
    out = set()
    for a in progress.get("slot_attempts") or []:
        if not (isinstance(a, dict) and a.get("disposition") == "harness_fault" and a.get("status") != "archived"
                and isinstance(a.get("slot"), str) and a["slot"].count("|") >= 2):
            continue
        mrel = (invs.get(a.get("invocation")) or {}).get("manifest")
        if not isinstance(mrel, str) or mrel.startswith("/") or ".." in mrel.split("/"):
            continue
        man = reader.read_json(att["path"] / mrel, f"{att['name']} {mrel}") if (att["path"] / mrel).is_file() else None
        run = man.get("run_id") if isinstance(man, dict) else None
        if isinstance(run, str) and run in seen:
            out.add(("/".join(a["slot"].split("|")[-2:]), run))
    return out


def final_tree_reasons(arm, att, prefix=KV_REPO_PREFIX, namespace=WAVE):
    """B4b-2 §3.3 (both axes, fail-closed): every non-DNF row names its final tree (`final_tree.manifest` and
    `manifest_sha256`), exactly one HARVEST destination-main final-tree manifest exists for that row's run id and item, and its
    `published_sha256` is the row's; a published manifest of a row's item under another run id is an orphan unless it is that
    slot's own discarded attempt (`att["discarded_runs"]`, `discarded_runs`). Each failure is a rule-7 REASON (the session is
    rejected); DNF slots are exempt."""
    man = harvest_manifests(att, prefix, namespace)
    discarded = att.get("discarded_runs") or set()
    reasons = []
    for rid in sorted(att["rows"]):
        tree = att["rows"][rid].get("final_tree")
        where = f"rule 7: {arm} {att['name']} {rid}"
        if not (isinstance(tree, dict) and isinstance(tree.get("manifest"), str) and isinstance(tree.get("manifest_sha256"), str)):
            reasons.append(f"{where}: the row has no final_tree.manifest / manifest_sha256")
            continue
        run_id = _run_id_of(tree, rid)
        if run_id is None:
            reasons.append(f"{where}: final_tree.manifest names no run directory")
            continue
        cands = [c for c in man.get(rid, []) if c[0] == run_id]
        if len(cands) != 1:
            reasons.append(f"{where}: {len(cands)} HARVEST main final-tree manifests for run {run_id} (need exactly 1)")
        elif cands[0][1] != tree["manifest_sha256"]:
            reasons.append(f"{where}: HARVEST final-tree manifest published_sha256 {cands[0][1]} != the row's "
                           f"{tree['manifest_sha256']}")
        for other, _sha in man.get(rid, []):
            if other != run_id and (rid, other) not in discarded:
                reasons.append(f"{where}: an orphan final-tree manifest of run {other} (not the row's run, not this slot's own "
                               "discarded attempt)")
    return reasons


def verify_a7_kv(results_root, pair, stage=None, part=None, repo=None):
    """B8 A7 under kv (`<results_root>` = `benchmark/results/m76`): one record per session of the pair (s1 / s2 paired; pilot /
    reload diagnostic); the attempt names, v8 commits, dossiers, schedules, keys and harvests as `verify_a7`, the arms named by
    their KV label; the dossier's differences only the worker argv (the KV flags) and closed-list volatile keys. S31-P13
    `stage=4`: the pair (x, v), `wave2.st4/`, the stage-4 attempt names / worktrees; a record of the other stage refuses. S32-P24:
    `repo` = the stack repository a recorded rule-(b) suite receipt binding is re-derived in (none: such a binding refuses)."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import check_stage_pair, pair_label

    stage = kv_stage(stage)
    try:
        ref, test = check_stage_pair(stage, *pair)          # S32-P5 P1: stage 3 (None) exactly (n16, x)
    except ValueError as exc:
        raise RefusalError(str(exc)) from None
    spec = kv_a7_axis(stage)
    ns = spec["namespace"]
    reader = Reader(results_root)
    run = reader.root / ns / "run"
    v8 = reader.read_json(run / "v8_base.json", f"{ns}/run/v8_base.json")
    seq = reader.read_json(run / "sequence.json", f"{ns}/run/sequence.json")
    if not isinstance(v8, dict) or not isinstance(seq, dict):
        raise RefusalError(f"{ns}/run/v8_base.json or sequence.json is not an object")
    kv_record_stage_refusal(v8, stage, f"{ns}/run/v8_base.json")       # S31-P13: never the other stage's v8
    kv_record_stage_refusal(seq, stage, f"{ns}/run/sequence.json")     # S31-P13: nor its sequence
    v8_reasons = [] if self_hash_ok(v8) else [f"rule 2: v8_base.json self-hash {v8.get('sha256')!r} != {_canon_sha(v8)}"]
    if v8.get("lever") != "kv":
        v8_reasons.append(f"rule 2: v8_base.json lever {v8.get('lever')!r} != 'kv'")
    if stage and list(v8.get("arms") or []) != [ref, test]:
        v8_reasons.append(f"rule 2: v8_base.json arms {v8.get('arms')!r} != the {stage.hyph} pair {[ref, test]}")
    v8_reasons += v8_suite_receipt_reasons(v8, repo, ref)
    out_pairs = []
    paired = kv_sessions()           # erratum v1.2: the sessions of B7's A7 plan; a missing planned session refuses
    for session in paired + SESSIONS_DIAGNOSTIC:
        sp, superseded = _sequence_pair_and_superseded(seq, session, namespace=ns)
        names, atts = {}, {}
        for arm in (ref, test):
            m = _kv_check_member(sp.get(arm), f"pair {session} {arm}", (ref, test), spec=spec)
            if m.group(1) != arm or m.group(2) != session:
                raise RefusalError(f"pair {session} {arm}: attempt {sp.get(arm)} is not a {arm}-{session} attempt")
            names[arm] = sp[arm]
            path = reader.root / ns / names[arm]
            if not path.is_dir() or path.resolve().parent != (reader.root / ns).resolve():
                raise RefusalError(f"pair {session} {arm}: attempt {ns}/{names[arm]} is missing or outside {ns}/")
            atts[arm] = _kv_load_attempt(reader, names[arm], session, f"pair {session} {arm} {names[arm]}", namespace=ns)
        reasons = list(v8_reasons) + _supersede_reasons(reader, seq, superseded, names, f"pair {session}", namespace=ns)
        for arm in (ref, test):
            reasons += _leg_reasons(arm, atts[arm]) + _sequence_leg_reasons(seq, arm, names[arm])
            reasons += _commit_reasons(v8, arm, atts[arm])
            reasons += _harvest_reasons_kv(reader, arm, atts[arm])
        dossier_rel = sp.get("dossier") or f"pairs/{session}__{ref}-a1__{test}-a1.json"
        if not isinstance(dossier_rel, str) or not dossier_rel.startswith("pairs/") or ".." in dossier_rel.split("/"):
            raise RefusalError(f"pair {session}: sequence dossier path {dossier_rel!r} is not under wave2/pairs/")
        reasons += _kv_dossier_reasons(reader, session, dossier_rel, ref, test, atts, namespace=ns, stage=stage)
        reasons += kv_provenance_reasons(reader, session, atts, ref, test, spec["worktrees"])
        plans ={arm: schedule_plan_sha(atts[arm]["schedule"]) for arm in (ref, test)}
        if plans[ref] != plans[test]:
            reasons.append(f"rule 3: schedules differ ({ref} plan {plans[ref]}, {test} plan {plans[test]})")
        for arm in (ref, test):                     # B4b-2 §3.3: the per-row final-tree identity, fail-closed
            reasons += final_tree_reasons(arm, atts[arm], KV_REPO_PREFIX, ns)
        keys, keys_rejected = pair_keys(session, atts[ref], atts[test], prefix=KV_REPO_PREFIX, namespace=ns)
        keys = [dict(key=k["key"], identical=k["identical"], manifest_sha256={ref: k["off_manifest_sha256"],
                                                                              test: k["on_manifest_sha256"]}) for k in keys]
        keys_rejected = [dict(k, reason=k["reason"].replace("absent in off", f"absent in {ref}")
                              .replace("absent in on", f"absent in {test}")) for k in keys_rejected]
        if keys_rejected:   # erratum v1.2: any rejected planned key rejects the session pair
            reasons.append(f"rule 3: {len(keys_rejected)} planned key(s) rejected — the session pair is incomplete: "
                           + "; ".join(f"{k['key'][1]}: {k['reason']}" for k in keys_rejected[:5]))
        speed_valid = all(atts[a]["leg"].get("speed_valid") is True for a in (ref, test))
        out_pairs.append(dict(pair=session, arms=[ref, test], attempts=names, **({"superseded": superseded} if superseded else {}), accepted=not reasons, reasons=reasons,
                              keys_accepted=len(keys), keys_rejected=keys_rejected, keys=keys,
                              identical=sum(1 for k in keys if k["identical"]), speed_valid=speed_valid,
                              labels=[] if speed_valid else ["power-invalid"], dossier=f"{ns}/{dossier_rel}",
                              role="diagnostic" if session in SESSIONS_DIAGNOSTIC else "pair",
                              speed_reason={a: atts[a]["leg"].get("speed_reason") for a in (ref, test)}))
    return dict(axis=AXIS, lever="kv", **(dict(stage.fields, namespace=ns) if stage else {}), pair=[ref, test],
                label=pair_label(ref, test), generator="bench.p426_verify",
                inputs=dict(sorted(reader.inputs.items())), pairs=out_pairs, sessions=list(paired),
                v8_base=dict(sha256=v8.get("sha256"), **{f"{a}_commit": v8.get(f"{a}_commit") for a in (ref, test)},
                             gitlinks=v8.get("gitlinks")), allowed_differences=list(KV_ALLOWED_DIFFERENCES))


def _kv_load_attempt(reader, name, session, where, namespace=WAVE):
    path = reader.root / namespace / name
    leg = reader.read_json(path / "leg.json", f"{where} leg.json")
    chain = reader.read_json(path / "chain.json", f"{where} chain.json")
    harvest = reader.read_json(path / "HARVEST.json", f"{where} HARVEST.json")
    schedule = reader.read_json(path / "schedule.json", f"{where} schedule.json")
    for doc, what in ((leg, "leg.json"), (chain, "chain.json"), (harvest, "HARVEST.json"), (schedule, "schedule.json")):
        if not isinstance(doc, dict):
            raise RefusalError(f"{where}: {what} is not an object")
    rows, slots = session_slots(reader, path / session, session, where, chain=chain)
    dnf = load_dnf(chain, rows, session, where)
    sidecars = p426_sidecars(reader, path, chain, session, rows, dnf, where)
    dnf.update((sidecars or {}).get("harness_dnf") or {})
    count, ids = check_planned(rows, dnf, schedule, where)
    items = load_items(reader, path / "items", session, rows, dnf, where, slots=slots, sidecars=sidecars)
    _a8_runaway_check(rows, items, where)              # S30: a promoted row stands on its accepted attempt's item record
    att = dict(name=name, path=path, leg=leg, chain=chain, harvest=harvest, schedule=schedule, rows=rows, dnf=dnf, items=items,
               planned=count, planned_ids=ids, schedule_sha256=reader.inputs[reader.rel(path / "schedule.json")],
               **_sidecar_fields(sidecars))
    att["discarded_runs"] = discarded_runs(reader, att)
    return att


def _harvest_reasons_kv(reader, arm, att):
    """Rule 5 under kv: as `_harvest_reasons`, the `main` files published under `benchmark/results/m76/`."""
    h, name = att["harvest"], att["name"]
    prefix = f"benchmark/results/{KV_ROOT}/"
    reasons = [] if self_hash_ok(h) else [f"rule 5: {arm} {name} HARVEST.json self-hash {h.get('sha256')!r} != {_canon_sha(h)}"]
    files = h.get("files")
    if not isinstance(files, list):
        return reasons + [f"rule 5: {arm} {name} HARVEST.json has no files list"]
    for f in files:
        if not isinstance(f, dict) or f.get("destination") != "main":
            continue
        pub = f.get("published")
        if not isinstance(pub, str) or not pub.startswith(prefix) or ".." in pub.split("/"):
            reasons.append(f"rule 5: {arm} {name} HARVEST main file {pub!r} is not under {prefix}")
            continue
        data = reader.try_read_bytes(reader.root / pub[len(prefix):])
        if data is None or hashlib.sha256(data).hexdigest() != f.get("published_sha256"):
            reasons.append(f"rule 5: {arm} {name} HARVEST main file {pub[len(prefix):]} is missing or does not verify")
    return reasons


def _kv_dossier_reasons(reader, session, dossier_rel, ref, test, atts, namespace=WAVE, stage=None, part=None):
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    path = reader.root / namespace / dossier_rel
    data = reader.try_read_bytes(path)
    if data is None:
        return [f"rule 5: dossier {namespace}/{dossier_rel} is missing"]
    doc = _parse_json(data, f"dossier {namespace}/{dossier_rel}")
    if not isinstance(doc, dict):
        return [f"rule 5: dossier {namespace}/{dossier_rel} is not an object"]
    reasons = []
    if not self_hash_ok(doc):
        reasons.append(f"rule 5: dossier self-hash {doc.get('sha256')!r} != {_canon_sha(doc)}")
    for field, want in (("verdict", "PASS"), ("pair", session), ("lever", "kv"), ("ref", ref), ("test", test)):
        if doc.get(field) != want:
            reasons.append(f"rule 5: dossier {field} {doc.get(field)!r} != {want!r}")
    want = kv_fields(stage)                            # S31-P13: the dossier is the verifier's identity (stage 3: no field)
    if doc.get("stage") != want.get("stage"):
        reasons.append(f"rule 5: dossier stage {doc.get('stage')!r} != {want.get('stage')!r} (stages never mix)")
    if doc.get("part") != want.get("part"):             # S32-P5: and its part
        reasons.append(f"rule 5: dossier part {doc.get('part')!r} != {want.get('part')!r} (stages never mix)")
    arms = doc.get("arms") if isinstance(doc.get("arms"), dict) else {}
    if sorted(arms) != sorted((ref, test)):
        reasons.append(f"rule 5: dossier arms {sorted(arms)} != {sorted((ref, test))}")
    for arm in (ref, test):
        rec = arms.get(arm) if isinstance(arms.get(arm), dict) else {}
        att = atts[arm]
        if rec.get("attempt") != att["name"]:
            reasons.append(f"rule 5: dossier arms.{arm}.attempt {rec.get('attempt')!r} != {att['name']!r}")
        if rec.get("harvest_sha256") != reader.inputs.get(reader.rel(att["path"] / "HARVEST.json")):
            reasons.append(f"rule 5: dossier arms.{arm}.harvest_sha256 is not {att['name']}/HARVEST.json's")
        r_data = reader.try_read_bytes(att["path"] / "receipt.json")
        if rec.get("receipt_sha256") != (hashlib.sha256(r_data).hexdigest() if r_data is not None else None):
            reasons.append(f"rule 5: dossier arms.{arm}.receipt_sha256 is not {att['name']}/receipt.json's")
    diffs = doc.get("differences")
    if not isinstance(diffs, list):
        reasons.append("rule 2: dossier differences is not a list")
    else:
        from bench import p426_receipt as pr

        reasons += [f"rule 2: {p}" for p in pr.kv_difference_problems([d for d in diffs if isinstance(d, dict)])]
    return reasons


def verify_all_kv(rows_root, repo, pair, kinds=None, build="s3", stage=None, part=None):
    """One B8 record under kv: Wave 1 (+ A5) and, when `m76/wave2/run/` exists, A7. Erratum v1.1a (F4): `kinds=None` = the
    build's planned kinds (the CLI never passes another set); a subset (tests / fixtures) still records the build's `dropped`,
    and `compute_kv` flags every planned pair it lacks as a blocking `wave1_incomplete` (K2). S31-P13 `stage=4`: the stage-4
    namespaces (`m76/wave1.st4/`, `m76/wave2.st4/`) on build s4; the A7 v8 names the Wave 1 record's x / v commits (else a
    refusal); the record carries `stage: 4`."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    from bench.p426_plan import kv_w1_dropped

    stage = kv_stage(stage)
    w1 = verify_wave1_kv(rows_root, repo, pair, kinds=kinds, build=build, **({"stage": stage} if stage else {}))
    if kinds is not None:
        try:
            w1["dropped"] = dict(sorted(kv_w1_dropped(build, stage).items()))
        except ValueError as exc:
            raise RefusalError(str(exc)) from None
    axes = dict(wave1=w1)
    union = dict(w1["inputs"])
    a7_ns = kv_a7_axis(stage)["namespace"]
    if (Path(rows_root) / KV_ROOT / a7_ns / "run").is_dir():   # B4b-2 §3.5: never A8 (`B8-A8.json`)
        a7 = verify_a7_kv(Path(rows_root) / KV_ROOT, pair, **({"stage": stage} if stage else {}), repo=repo)
        if stage:                                   # S31-P13 (constraint 6): one pair of commits for the stage
            bad = [arm for arm in pair if (a7.get("v8_base") or {}).get(f"{arm}_commit") != w1["frozen"].get(f"stack_head_{arm}")]
            if bad:
                raise RefusalError(f"{stage.label}: the tg1 v8 names other {bad} commits than the Wave 1 record "
                                   f"({w1['frozen'].get('path')})")
            problems = (w1.get("shipped_recheck") or {}).get("problems") or []
            for p in a7["pairs"]:                   # constraint 10: same commits, so the Wave 1 re-check binds A7 too
                p["reasons"] = p["reasons"] + [f"rule 2: shipped re-check: {x}" for x in problems]
                p["accepted"] = not p["reasons"]
        axes["A7"] = a7
        for k, v in a7["inputs"].items():
            key = f"{KV_ROOT}/{k}"
            if union.get(key, v) != v:
                raise RefusalError(f"input {key} changed while B8 read it")
            union[key] = v
    return dict(generator="bench.p426_verify", version="m76-b3", lever="kv", **kv_fields(stage),
                pair=list(pair), label=w1["label"], axes=axes, inputs=dict(sorted(union.items())))


# ===================================================================================================== M76 B4b-2: A8 (tg2)
# `docs/specs/m76-b4b2-a8-consumers.md` v1.5 (§3 as amended by §9): a separate record `B8-A8.json` beside `B8.json` (which never
# includes A8). Per session the A7 rules on the `wave2.tg2` namespace, the per-row final-tree identity, the plan binding to the
# pinned tg2 draw, the S27 slot records (harness DNFs, reruns, accounting faults), PAUSED legs; the runner's re-checks are labels.
A8_AXIS = "A8"
A8_NS = KV_AXES["A8"]["namespace"]                     # stage 3's; the active identity's is `a8_ns()` (S32-P5 / C404)
_A8_AXIS = contextvars.ContextVar("p426_verify_a8_axis", default=None)


def a8_axis():
    """The A8 axis record the current A8 computation reads (`a8_identity`); stage 3's by default."""
    return _A8_AXIS.get() or KV_AXES["A8"]


def a8_ns():
    return a8_axis()["namespace"]


def a8_amendment_rel():
    return f"{a8_ns()}/run/amendment.json"


def a8_erratum_rel():
    return f"{a8_ns()}/run/v8_erratum.json"


@contextlib.contextmanager
def a8_identity(stage=None, part=None):
    """Run an A8 computation (B8-A8, its signals section, the panel's A8 packets) under an identity's A8 axis (`kv_a8_axis`):
    stage 3 `wave2.tg2`, part 1 `wave2.tg2.st4`."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    token = _A8_AXIS.set(kv_a8_axis(stage))
    try:
        yield a8_axis()
    finally:
        _A8_AXIS.reset(token)
A8_DIAGNOSTIC = ("pilot", "reload")
A8_VERSION = "m76-b4b2"
A8_RECHECK_GATES = {"s1": ("s1",), "s2": ("s1", "s2")}        # `p426_wave2.RECHECK_GATES` (the runner's; never edited)
A8_LATENCY_FIELDS = ("t", "fresh_ms", "repeat_ms", "true_ms", "threatlocker_cpu")
A8_RECHECK_LABEL = "the runner's interim re-check (descriptive, never a verdict)"
TG2_DRAW_REL = "benchmark/m65/tg2_draw.json"
TG2_DRAW_PATH = Path(__file__).resolve().parents[1] / "m65" / "tg2_draw.json"


def kv_a8_sessions():
    """A8's confirmatory sessions from B7's plan (`m76_rule.axis_plan("A8")`: one look, `sessions` paired sessions) —
    `("s1", "s2")` today; any other count refuses (the tg2 runner has no third session)."""
    from bench import m76_rule

    try:
        plan = m76_rule.axis_plan("A8")
    except ValueError as exc:
        raise RefusalError(f"A8 plan: {exc}") from None
    n = plan.get("sessions")
    if n != 2 or len(plan.get("looks") or ()) != 1:
        raise RefusalError(f"A8 plan: {n!r} sessions / {len(plan.get('looks') or ())} look(s); the tg2 runner has s1, s2 and one look")
    return ("s1", "s2")


def a8_applies(results_root, stage=None, part=None):
    """§3.2: B8-A8 is built only when `m76/wave2.tg2/run` exists and its v8 record is a tg2 KV record (lever kv, corpus tg2).
    r1 B15: the arms are not an applicability test — `v8.arms != ["n16", "x"]` is a REASON on the record (§3.6). An absent v8
    record → False; an unreadable one refuses. S32-P5 (C404): `stage` = the identity's A8 namespace (part 1 `wave2.tg2.st4`)."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    if stage is not None:
        with a8_identity(stage):
            return a8_applies(results_root)
    path = Path(results_root) / a8_ns() / "run" / "v8_base.json"
    if not (Path(results_root) / a8_ns() / "run").is_dir() or not path.is_file():
        return False
    try:
        v8 = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise RefusalError(f"{a8_ns()}/run/v8_base.json is unreadable") from None
    return isinstance(v8, dict) and v8.get("lever") == "kv" and v8.get("corpus") == "tg2"


def _slot_iid(slot):
    parts = str(slot).split("|")
    return f"{parts[-2]}/{parts[-1]}" if len(parts) >= 3 else None


def _slot_session(slot):
    parts = str(slot).split("|")
    return parts[-3] if len(parts) >= 3 else None


def _a8_inventory(reader, path, chain, session, where):
    """r1 B2: the attempt's slots from the ONE inventory authority, `chain_rows.load_slots` (`validate_progress`: dispositions,
    rerun indices ≤ 1, a reason on every `harness_fault`; the rows of each counted invocation re-hashed against its record;
    `_harness_dnf_rows`: one record per slot, kind and reason; an accepted slot whose earlier attempt is not a harness fault or
    a slot with both a row and a DNF refuses). On top: an unregistered rows file holding rows refuses (an empty one carries no
    slot); every slot is this session's; each harness DNF's sealed sidecar `items/<slot>.harness_dnf.json` equals chain.json's
    record exactly; a transport DNF (`chain.p426_dnf`) beside a row or a harness DNF refuses.
    Returns (rows {id: row}, files {id: rows file}, transport DNF {id: record}, harness DNF {id: record}, slots
    {id: {slot, index, accounting_fault, reruns}}, reasons)."""
    from bench import p426_hooks as ph

    try:
        table = cr.load_slots(chain, path, check_unregistered=False)
    except cr.ChainRowsError as exc:
        raise RefusalError(f"{where}: chain.json slot inventory: {exc}") from None
    registered = {cr._rel(path, i["file"]) for i in chain["progress"]["invocations"]}
    for f in sorted(path.glob("*/*.jsonl")):
        rel = f.relative_to(path).as_posix()
        if cr.FILE_RE.search(f.name) and rel not in registered and f.read_bytes().strip():
            raise RefusalError(f"{where}: unregistered rows file {rel} holds rows no progress record names")
    rows, files, hdnf, tdnf, slots, reasons = {}, {}, {}, {}, {}, []
    for slot, s in sorted(table.scored.items()):
        if _slot_session(slot) != session:
            raise RefusalError(f"{where}: chain.json scores slot {slot} of another session (not {session})")
        iid = _slot_iid(slot)
        faults = sorted((a for a in table.attempts.get(slot, []) if a.disposition == "harness_fault"),
                        key=lambda a: a.rerun_index)
        rec = dict(slot=slot, index=s.rerun_index, accounting_fault=s.accounting_fault,
                   reruns=[dict(index=a.rerun_index, reason=a.reason) for a in faults])
        if s.source == "row":
            row = s.row
            if row.get("id") != iid:
                raise RefusalError(f"{where}: slot {slot} holds the row of {row.get('id')!r}")
            seed = row.get("sampler_seed")
            if not isinstance(seed, int) or isinstance(seed, bool):
                raise RefusalError(f"{where}: {s.file}: row {iid} has no integer sampler_seed")
            reader.read_bytes(path / s.file, f"{where} rows")          # the input sha (load_slots re-hashed it already)
            if [a.rerun_index for a in faults] != list(range(s.rerun_index)):
                reasons.append(f"rule 9.3: {iid}: accepted at rerun index {s.rerun_index} with harness-fault attempts "
                               f"{[a.rerun_index for a in faults]} (each earlier attempt one harness_fault)")
            rows[iid], files[iid] = row, cr._rel(path, s.file)
        elif s.source == "harness_dnf":
            data = reader.try_read_bytes(path / "items" / f"{cr.slot_file(slot)}.harness_dnf.json")
            try:
                doc = json.loads(data.decode("utf-8")) if data is not None else None
            except (UnicodeDecodeError, ValueError):
                doc = None
            if not (ph.sealed_ok(doc) and doc == s.row):
                raise RefusalError(f"{where}: {iid}: the harness DNF sidecar is missing, unsealed or not chain.json's record")
            hdnf[iid] = dict(s.row, harness_dnf=True)
        else:
            tdnf[iid] = s.row
        slots[iid] = rec
    for iid, drec in load_dnf(dict(p426_dnf=chain.get("p426_dnf")), {}, session, where).items():
        if iid in rows or iid in hdnf:
            raise RefusalError(f"{where}: {iid} has a transport DNF record beside its {'row' if iid in rows else 'harness DNF'}")
        tdnf[iid] = drec
        faults = [a for a in table.attempts.get(drec.get("slot"), []) if a.disposition == "harness_fault"]
        slots.setdefault(iid, dict(slot=drec.get("slot"), index=0, accounting_fault=False,
                                   reruns=[dict(index=a.rerun_index, reason=a.reason) for a in faults]))
    return rows, files, tdnf, hdnf, slots, reasons


_ITEM_SUFFIXES_SKIPPED = (".ready.json", ".harness_dnf.json", ".accounting.json")


def _a8_load_items(reader, idir, session, rows, dnf, slots, where):
    """{id: item record} of the accepted attempt (records keyed by rerun index: `<slot>.json`, `<slot>.r<i>.json`, S27 §5.7);
    a record of a discarded (harness-fault) attempt is read and ignored; a missing record of a row refuses unless the row is an
    accounting fault whose sidecar stands for it (S27 Z3: checked by `_a8_accounting`, which runs first and records the slot's
    `accounting_fault` as the chain's accounting record says)."""
    found = {}
    files = sorted(idir.glob("*.json")) if idir.is_dir() else []
    for f in files:
        if f.name.endswith(_ITEM_SUFFIXES_SKIPPED) or _is_dnf_file(f):
            continue
        rel = reader.rel(f)
        rec = reader.read_json(f, f"{where} item record")
        slot = rec.get("slot") if isinstance(rec, dict) else None
        if not isinstance(slot, str) or slot.count("|") < 2:
            raise RefusalError(f"{where}: item record {rel} has no slot")
        base = cr.slot_file(slot)
        m = re.fullmatch(re.escape(base) + r"(?:\.r(\d+))?\.json", f.name)
        if m is None:
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: file name does not match slot {slot!r}")
        if _slot_session(slot) != session:
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: slot session {_slot_session(slot)!r} != {session!r}")
        iid, k = _slot_iid(slot), int(m.group(1) or 0)
        if iid not in rows and iid not in dnf:
            raise RefusalError(f"{where}: item record {rel} is mis-slotted: ({session}, {iid}) is not a planned slot")
        if (iid, k) in found:
            raise RefusalError(f"{where}: duplicate item record for ({session}, {iid}, rerun {k})")
        found[(iid, k)] = rec
    items = {}
    for (iid, k), rec in found.items():
        want = (slots.get(iid) or {}).get("index", 0)
        if k == want:
            items[iid] = rec
        elif k not in [r.get("index") for r in (slots.get(iid) or {}).get("reruns") or []]:
            raise RefusalError(f"{where}: item record of {iid} at rerun index {k} names no attempt of the slot")
    missing = sorted(i for i in rows if i not in items and not (slots.get(i) or {}).get("accounting_fault"))
    if missing:
        raise RefusalError(f"{where}: no item record for row(s) {missing}")
    return items


def _a8_rerun_index(x, what):
    """r2 D4: a recorded rerun index is a non-negative int (`type(x) is int`); anything else refuses."""
    if type(x) is not int or x < 0:
        raise RefusalError(f"{what}: rerun_index {x!r} is not a non-negative integer")
    return x


_LEDGER_KIND = dict(row="row", harness_dnf="dnf", transport_dnf="dnf")


def _a8_ledger(chain, rows, dnf, slots, where):
    """r3 E1: {slot: ledger entry}. Every `p426_ledger` entry is an object with a string slot, a kind `row` | `dnf` and, when
    present, a valid rerun index; counted over ALL entries before any filtering, each scored slot of the attempt has exactly
    one entry (the runner writes one per slot: `check_p426_ledger`), its kind the slot's scored source (a row: `row`, a
    transport / harness DNF: `dnf`) and its rerun index (absent: 0) the scored attempt's (a DNF entry carries none: when
    present it must match)."""
    entries = chain.get("p426_ledger")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise RefusalError(f"{where}: chain.json p426_ledger is not a list")
    by_slot = {}
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or not isinstance(e.get("slot"), str):
            raise RefusalError(f"{where}: p426_ledger entry {i} is not a {{slot, kind}} object")
        if e.get("kind") not in ("row", "dnf"):
            raise RefusalError(f"{where}: p426_ledger entry {i} ({e['slot']}) has kind {e.get('kind')!r} (row | dnf)")
        if "rerun_index" in e:
            _a8_rerun_index(e["rerun_index"], f"{where}: p426_ledger entry of {e['slot']}")
        by_slot.setdefault(e["slot"], []).append(e)
    out = {}
    for iid, s in sorted(slots.items()):
        source = "row" if iid in rows else ("harness_dnf" if (dnf.get(iid) or {}).get("harness_dnf") else "transport_dnf")
        slot, k = s["slot"], s["index"]
        got = by_slot.get(slot, [])
        if len(got) != 1:
            raise RefusalError(f"{where}: {iid}: {len(got)} p426_ledger entries for the slot (exactly one, rerun {k})")
        e = got[0]
        if e["kind"] != _LEDGER_KIND[source]:
            raise RefusalError(f"{where}: {iid}: the p426_ledger entry has kind {e['kind']!r}, the slot is scored by a "
                               f"{source.replace('_', ' ')} ({_LEDGER_KIND[source]!r})")
        if (e["kind"] == "row" or "rerun_index" in e) and e.get("rerun_index", 0) != k:
            raise RefusalError(f"{where}: {iid}: the p426_ledger entry names rerun {e.get('rerun_index', 0)}, the scored "
                               f"attempt is rerun {k} (exactly one entry per slot and rerun index)")
        out[slot] = e
    return out


def _a8_accounting(reader, path, chain, rows, dnf, slots, where):
    """§9.4 (r1 B5, r3 E2): {id: {rerun_index, failed_checks}} of the accounting-fault rows. When the chain carries the
    `p426_accounting_faults` list (the runner always does), the chain's accounting record is the recorded fact: a row is an
    accounting fault iff its list entry AND its sealed sidecar `items/<slot>[.r<i>].accounting.json` exist; a list entry
    without its sidecar or a sidecar without its list entry refuses; the markers (the slot attempt's, the ledger entry's, the
    row's `accounting_fault`), where present, must be True for an accounting fault and a True marker without the record
    refuses (the runner's abort route records the fault on a slot already ledgered without marking the attempt or the ledger
    entry: `chain_core.p426_abort_route`). A chain without the list: the slot state, the ledger entry and the sidecar (plus the
    row's marker where present) must agree exactly. The sidecar passes the shared validator (`p426_hooks.accounting_problems`);
    a sidecar that does not stand, or a record of no accounting-fault row (an orphan), refuses."""
    from bench import p426_hooks as ph

    ledger = _a8_ledger(chain, rows, dnf, slots, where)
    raw_attempts = {}
    for a in (chain.get("progress") or {}).get("slot_attempts") or []:
        if isinstance(a, dict) and a.get("status") != "archived":
            raw_attempts[(a.get("slot"), a.get("rerun_index"))] = a
    listed = None
    if "p426_accounting_faults" in chain:              # r2 D1: every entry an object, unique, naming its expected sidecar
        entries = chain.get("p426_accounting_faults")
        if not isinstance(entries, list):
            raise RefusalError(f"{where}: chain.json p426_accounting_faults is not a list")
        listed = set()
        for i, a in enumerate(entries):
            if not isinstance(a, dict) or not isinstance(a.get("slot"), str) or "rerun_index" not in a:
                raise RefusalError(f"{where}: p426_accounting_faults entry {i} is not a {{slot, rerun_index, sidecar}} object")
            k = _a8_rerun_index(a["rerun_index"], f"{where}: p426_accounting_faults entry {i}")
            want = f"items/{ph.record_name(a['slot'], k, 'accounting.json')}"
            if a.get("sidecar") != want:
                raise RefusalError(f"{where}: p426_accounting_faults entry {i} names sidecar {a.get('sidecar')!r}, not {want!r}")
            if (a["slot"], k) in listed:
                raise RefusalError(f"{where}: p426_accounting_faults lists {a['slot']} (rerun {k}) more than once")
            listed.add((a["slot"], k))
    out, expected = {}, set()
    for iid, s in sorted(slots.items()):
        if iid not in rows:
            continue
        slot, k = s["slot"], s["index"]
        side = path / "items" / ph.record_name(slot, k, "accounting.json")
        has_side = os.path.lexists(side)
        if listed is not None:                          # r3 E2: the chain's accounting record (list entry + sidecar) decides
            in_list = (slot, k) in listed
            if in_list != has_side:
                raise RefusalError(f"{where}: {iid}: the accounting record is incomplete (p426_accounting_faults entry: "
                                   f"{in_list}, sidecar: {has_side}; both or neither)")
            fault = in_list
            marks = {}
            att = raw_attempts.get((slot, k)) or {}
            for name, rec in (("slot_attempt", att), ("ledger", ledger[slot]), ("row", rows[iid])):
                if "accounting_fault" in rec:
                    marks[name] = rec["accounting_fault"] is True
            if any(v != fault for v in marks.values()):
                raise RefusalError(f"{where}: {iid}: an accounting_fault marker disagrees with the chain's accounting record "
                                   f"(record: {fault}; markers {json.dumps(marks, sort_keys=True)})")
        else:
            marks = dict(slot_state=s["accounting_fault"] is True, ledger=ledger[slot].get("accounting_fault") is True,
                         sidecar=has_side)
            if "accounting_fault" in rows[iid]:
                marks["row"] = rows[iid]["accounting_fault"] is True
            if len(set(marks.values())) != 1:
                raise RefusalError(f"{where}: {iid}: the accounting-fault records disagree ({json.dumps(marks, sort_keys=True)})")
            fault = marks["slot_state"]
        s["accounting_fault"] = fault                   # the recorded fact, for every later consumer of the slot table
        if not fault:
            continue
        expected.add(side.name)
        data = reader.try_read_bytes(side) if not side.is_symlink() else None
        try:
            doc = json.loads(data.decode("utf-8")) if data is not None else None
        except (UnicodeDecodeError, ValueError):
            doc = None
        ipath = path / "items" / ph.record_name(slot, k, "json")
        item = ph.read_item_record(ipath)
        row = rows.get(iid)
        if isinstance(row, dict) and _is_promoted_runaway(row):
            row = _probe_row(chain, path, slot, k, where)   # S30: the hook sealed the sidecar on the probe's (candidate) row
        problems = ph.accounting_problems(doc, slot, k, row=row, item_record=item)
        if problems:
            raise RefusalError(f"{where}: {iid}: the accounting-fault sidecar does not stand: " + "; ".join(problems))
        out[iid] = dict(rerun_index=k, failed_checks=list(doc.get("failed_checks") or []))
    orphans = sorted(p.name for p in (path / "items").glob("*.accounting.json") if p.name not in expected)
    orphans += sorted(f"p426_accounting_faults {s} (rerun {k})" for s, k in listed or ()
                      if not isinstance(s, str) or ph.record_name(s, k, "accounting.json") not in expected)
    if orphans:
        raise RefusalError(f"{where}: accounting record(s) of no accounting-fault row: {orphans}")
    return out


def _probe_row(chain, path, slot, k, where):
    """S30: the probe's own row (the raw candidate, before promotion) of `slot`'s attempt `k`, from the chain's slot inventory;
    None when the inventory holds no candidate row for it."""
    try:
        table = cr.load_slots(chain, path, check_unregistered=False)
    except cr.ChainRowsError as exc:
        raise RefusalError(f"{where}: chain.json slot inventory: {exc}") from None
    att = next((a for a in table.attempts.get(slot, []) if a.rerun_index == k), None)
    raw = att.row if att is not None else None
    return raw if cr.is_runaway_candidate(raw) else None


def _a8_tampered(rows):
    """§9.1: {id: tamper receipt} of the rows whose final grade (`grade_reports[-1]`, final) is `tampered` — an outcome like any
    other, listed with its receipt (the final report's phase and its artifact names / sha256s)."""
    out = {}
    for rid, row in sorted(rows.items()):
        reports = row.get("grade_reports")
        last = reports[-1] if isinstance(reports, list) and reports and isinstance(reports[-1], dict) else None
        if last and last.get("final") is True and last.get("outcome") == "tampered":
            arts = last.get("artifacts") if isinstance(last.get("artifacts"), dict) else {}
            out[rid] = dict({k: last.get(k) for k in ("seq", "boundary", "final", "outcome")},
                            artifacts={n: (a or {}).get("sha256") for n, a in sorted(arts.items()) if isinstance(a, dict)})
    return out


_RUNAWAY_RECORD_KEYS = ("request_id", "request_uid", "tokens_at_last_telemetry", "max_tokens", "telemetry_interval")


def _is_promoted_runaway(row):
    return row.get("nonconv_kind") == cr.TOOL_CALL_RUNAWAY or isinstance(row.get(cr.TOOL_CALL_RUNAWAY), dict)


def _runaway_promotion_check(iid, row, rec, where):
    """S30: one promoted `tool_call_runaway` row (the slot inventory's view) is non-converged and stands on its accepted
    attempt's sealed item record `rec` — case `tool_call_runaway`, the same request id / uid / T / M / I; else refuses."""
    from bench import p426_hooks as ph

    facts = row.get(cr.TOOL_CALL_RUNAWAY)
    if row.get("converged") is not False or not isinstance(facts, dict):
        raise RefusalError(f"{where}: {iid}: a tool_call_runaway row that is converged or carries no promotion facts")
    if not (isinstance(rec, dict) and ph.sealed_ok(rec) and rec.get("case") == cr.TOOL_CALL_RUNAWAY
            and isinstance(rec.get(cr.TOOL_CALL_RUNAWAY), dict)
            and all(rec[cr.TOOL_CALL_RUNAWAY].get(k) == facts.get(k) for k in _RUNAWAY_RECORD_KEYS)
            and facts.get("item_record_sha256") == rec.get("sha256")):
        raise RefusalError(f"{where}: {iid}: the tool_call_runaway promotion does not stand on its sealed item record")


def _a8_runaway_check(rows, items, where):
    """S30: every promoted `tool_call_runaway` row stands on its accepted attempt's sealed item record."""
    for iid, row in sorted(rows.items()):
        if _is_promoted_runaway(row):
            _runaway_promotion_check(iid, row, items.get(iid), where)


def _what_of(rid, occ, session):
    """The refusal wording of an id the flat read cannot take as one row: a candidate, else a duplicate (today's text)."""
    if any(cr.is_runaway_candidate(r) for _rel, _f, r in occ):
        return f"{occ[0][0]}: row {rid} is a tool_call_runaway candidate"
    return f"duplicate row key ({session}, {rid})"


def _inventory_rows(reader, sdir, chain, session, occurrences, where):
    """S30 (F1, Sol P10): {id: {row, slot, index, reruns}} of the ids `occurrences` {id: [(rel, row file, row)]} the flat read
    could not take as one plain row, from the chain's slot inventory (`chain_rows.load_slots`: the accepted attempt; a promoted
    candidate as promoted). Each id's scored slot is a row slot of this session whose rows file holds exactly one of the id's
    rows (the probe's row, or the candidate it promoted); every other row of the id is the row of one of that slot's superseded
    harness-fault attempts (the inventory's own attempt row, from its own file). Anything else refuses."""
    attempt = sdir.parent
    first = sorted(occurrences)[0]
    if chain is None and (attempt / "chain.json").is_file():
        chain = reader.read_json(attempt / "chain.json", f"{where} chain.json")
    if not isinstance(chain, dict):
        raise RefusalError(f"{where}: " + _what_of(first, occurrences[first], session)
                           + " and no chain.json slot inventory explains it")
    try:
        table = cr.load_slots(chain, attempt, check_unregistered=False)
    except cr.ChainRowsError as exc:
        raise RefusalError(f"{where}: " + _what_of(first, occurrences[first], session)
                           + f" the chain.json slot inventory does not explain: {exc}") from None

    def same(file, f):
        return file is not None and cr._resolve(attempt, file).resolve() == Path(f).resolve()

    out = {}
    for rid, occ in sorted(occurrences.items()):
        what = _what_of(rid, occ, session)
        hits = [s for slot, s in table.scored.items() if s.source == "row" and _slot_session(slot) == session
                and _slot_iid(slot) == rid]
        hdnf = [s for slot, s in table.scored.items() if s.source == "harness_dnf" and _slot_session(slot) == session
                and _slot_iid(slot) == rid]
        if not hits and len(hdnf) == 1:                 # a harness_fault_dnf slot: every row is one of its harness faults'
            s = hdnf[0]
            faults = [a for a in table.attempts.get(s.slot, []) if a.disposition == "harness_fault"]
            for o in occ:
                if not any(same(a.file, o[1]) and a.row == o[2] for a in faults):
                    raise RefusalError(f"{where}: {o[0]}: row {rid} is no harness-fault attempt's row of the harness DNF slot "
                                       f"{s.slot}")
            out[rid] = dict(row=None, slot=s.slot, index=None, reruns=sorted(a.rerun_index for a in faults), harness_dnf=True)
            continue
        if len(hits) != 1:
            raise RefusalError(f"{where}: {what} and the chain.json slot inventory scores no row slot of it")
        s = hits[0]
        mine = [o for o in occ if same(s.file, o[1])]
        if len(mine) != 1:
            raise RefusalError(f"{where}: {what}: the scored slot's rows file holds {len(mine)} row(s) of it")
        raw = mine[0][2]
        facts = s.row.get(cr.TOOL_CALL_RUNAWAY) if cr.is_runaway_candidate(raw) else None
        if cr.is_runaway_candidate(raw):
            if not (isinstance(facts, dict) and s.row == cr.promoted_row(raw, facts)):
                raise RefusalError(f"{where}: {mine[0][0]}: row {rid} is a tool_call_runaway candidate the chain did not "
                                   f"promote")
        elif s.row != raw:
            raise RefusalError(f"{where}: {what}: the row on disk is not the slot inventory's row")
        faults = [a for a in table.attempts.get(s.slot, []) if a.disposition == "harness_fault"
                  and a.rerun_index < s.rerun_index]
        for o in occ:
            if o is mine[0]:
                continue
            if not any(same(a.file, o[1]) and a.row == o[2] for a in faults):
                raise RefusalError(f"{where}: duplicate row key ({session}, {rid}): {o[0]} holds a row of no superseded "
                                   f"harness-fault attempt of {s.slot}")
        out[rid] = dict(row=s.row, slot=s.slot, index=s.rerun_index, reruns=sorted(a.rerun_index for a in faults))
    return out


def promoted_records_check(reader, attempt, rows, slots, where):
    """S30: every promoted `tool_call_runaway` row (`session_slots`) stands on its accepted attempt's sealed item record
    (`<attempt>/items/<slot>[.r<i>].json`); for readers that do not load the item records themselves."""
    from bench import p426_hooks as ph

    for rid, row in sorted(rows.items()):
        if _is_promoted_runaway(row):
            s = slots.get(rid)
            if s is None:
                raise RefusalError(f"{where}: {rid}: a tool_call_runaway row the slot inventory did not resolve")
            rec = reader.read_json(Path(attempt) / ph.ITEMS_DIR / ph.record_name(s["slot"], s["index"], "json"),
                                   f"{where} item record")
            _runaway_promotion_check(rid, row, rec, where)


def a8_runaway_items(atts):
    """S30: {arm: {id: kind}} of the promoted `tool_call_runaway` rows (B8-A8's per-item kinds of the new outcome)."""
    return {arm: {i: r.get("nonconv_kind") for i, r in sorted(a["rows"].items()) if r.get("nonconv_kind") == cr.TOOL_CALL_RUNAWAY}
            for arm, a in sorted(atts.items())}


def _a8_load_attempt(reader, name, session, where):
    """One harvested A8 attempt: its records, rows (+ source files), DNF slots (transport `p426_dnf` + S27 harness DNFs),
    accepted-attempt item records, slot table, accounting faults and the slot REASONS (`slot_reasons`). A missing
    leg / chain / HARVEST / schedule record refuses (contradictory)."""
    path = reader.root / a8_ns() / name
    docs = {}
    for what in ("leg", "chain", "HARVEST", "schedule"):
        docs[what] = reader.read_json(path / f"{what}.json", f"{where} {what}.json")
        if not isinstance(docs[what], dict):
            raise RefusalError(f"{where}: {what}.json is not an object")
    chain = docs["chain"]
    if not (path / session).is_dir():
        raise RefusalError(f"{where}: session directory {reader._safe_rel(path / session)} is missing")
    rows, files, dnf, hdnf, slots, slot_reasons = _a8_inventory(reader, path, chain, session, where)
    all_dnf = dict(dnf, **hdnf)
    count, ids = check_planned(rows, all_dnf, docs["schedule"], where)
    accounting = _a8_accounting(reader, path, chain, rows, all_dnf, slots, where)     # r3 E2: sets each slot's recorded fact
    items = _a8_load_items(reader, path / "items", session, rows, all_dnf, slots, where)
    _a8_runaway_check(rows, items, where)
    att = dict(name=name, path=path, leg=docs["leg"], chain=chain, harvest=docs["HARVEST"], schedule=docs["schedule"], rows=rows,
               row_files=files, dnf=all_dnf, transport_dnf=sorted(dnf), harness_dnf=sorted(hdnf), items=items, planned=count,
               planned_ids=ids, slots=slots, slot_reasons=slot_reasons, accounting=accounting,
               reruns=sorted(i for i, s in slots.items() if s.get("reruns")),
               schedule_sha256=reader.inputs[reader.rel(path / "schedule.json")])
    att["discarded_runs"] = discarded_runs(reader, att)
    return att


A8_AMENDMENT_REL = f"{A8_NS}/run/amendment.json"


def _a8_amendment(reader, run):
    """S29 R3: the published post-pilot amendment (`run/amendment.json`), a hashed B8-A8 input when present; None when absent.
    Unreadable JSON is returned as a non-object (rule 3.6 rejects it; never a refusal)."""
    data = reader.try_read_bytes(run / "amendment.json")
    if data is None:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "<unreadable>"


A8_ERRATUM_REL = f"{A8_NS}/run/v8_erratum.json"
A8_ERRATUM_KIND = "v8_erratum"
A8_ERRATUM_FIELDS = ("grader_image_id",)                 # S31-P6: the only correctable v8 field
A8_ERRATUM_KEYS = ("kind", "v8_sha256", "field", "declared", "corrected", "reason", "ruling", "evidence", "sha256")
A8_ERRATUM_IMAGE_RE = re.compile(r"sha256:[0-9a-f]{64}")


def _nonempty_str(v):
    return isinstance(v, str) and bool(v.strip())


def a8_v8_erratum_problems(doc, v8):
    """S31-P6: why `doc` is not a valid sealed erratum of the v8 record `v8` — [] when it is."""
    from bench import p426_hooks as ph

    if not isinstance(doc, dict):
        return ["is not a JSON object"]
    problems = []
    missing = [k for k in A8_ERRATUM_KEYS if k not in doc]
    extra = sorted(k for k in doc if k not in A8_ERRATUM_KEYS)
    if missing:
        problems.append(f"missing key(s) {missing}")
    if extra:
        problems.append(f"extra key(s) {extra}")
    if not ph.sealed_ok(doc):
        problems.append("does not verify as a sealed record (sha256)")
    if doc.get("kind") != A8_ERRATUM_KIND:
        problems.append(f"kind {doc.get('kind')!r} != {A8_ERRATUM_KIND!r}")
    v8_sha = v8.get("sha256") if isinstance(v8, dict) else None
    if not (isinstance(v8_sha, str) and doc.get("v8_sha256") == v8_sha):
        problems.append(f"v8_sha256 {str(doc.get('v8_sha256'))[:16]!r} != the v8 record's sha256 {str(v8_sha)[:16]!r}")
    field = doc.get("field")
    if field not in A8_ERRATUM_FIELDS:
        problems.append(f"field {field!r} is not correctable (only {list(A8_ERRATUM_FIELDS)})")
    declared, corrected = doc.get("declared"), doc.get("corrected")
    for key, val in (("declared", declared), ("corrected", corrected)):
        if not (isinstance(val, str) and A8_ERRATUM_IMAGE_RE.fullmatch(val)):
            problems.append(f"{key} {str(val)[:80]!r} is not a full lowercase sha256:<64 hex>")
    if field in A8_ERRATUM_FIELDS and isinstance(v8, dict) and declared != v8.get(field):
        problems.append(f"declared {str(declared)[:24]!r} != the v8 record's {field} {str(v8.get(field))[:24]!r}")
    if corrected == declared:
        problems.append("corrected == declared")
    for key in ("reason", "ruling"):
        if not _nonempty_str(doc.get(key)):
            problems.append(f"{key} is not a non-empty string")
    ev = doc.get("evidence")
    if not (isinstance(ev, list) and ev and all(_nonempty_str(e) for e in ev)):
        problems.append("evidence is not a non-empty list of non-empty strings")
    return problems


def _a8_v8_erratum(reader, run, v8):
    """S31-P6: the designer's sealed erratum (`run/v8_erratum.json`), a hashed B8-A8 input when present; None when absent.
    Any deviation refuses, naming it (never silently ignored). Returns (doc, file_sha256) or (None, None)."""
    path = run / "v8_erratum.json"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise RefusalError(f"{a8_erratum_rel()} is not a regular file")
    data = reader.try_read_bytes(path)
    if data is None:
        return None, None
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RefusalError(f"{a8_erratum_rel()} is not readable JSON") from None
    problems = a8_v8_erratum_problems(doc, v8)
    if problems:
        raise RefusalError(f"{a8_erratum_rel()} is not a valid erratum of {a8_ns()}/run/v8_base.json: " + "; ".join(problems))
    return doc, hashlib.sha256(data).hexdigest()


def a8_recorded_pilot_dossier_sha256(reader, seq, ref, test):
    """S29 v1.1 R1: (byte sha256 of the pilot pair's dossier file the sequencer recorded in `sequence.json`, read through `reader`
    so it is a hashed input; None) — or (None, why) when the pilot record or its dossier is missing. Independent of B8-A8's own
    pilot verdict."""
    try:
        sp, _ = _sequence_pair_and_superseded(seq, "pilot", namespace=a8_ns())
    except RefusalError as exc:
        return None, f"no single pilot pair record in {a8_ns()}/run/sequence.json ({exc})"
    dossier_rel = sp.get("dossier") or f"pairs/pilot__{ref}-a1__{test}-a1.json"
    if not isinstance(dossier_rel, str) or not dossier_rel.startswith("pairs/") or ".." in dossier_rel.split("/"):
        return None, f"the recorded pilot dossier path {dossier_rel!r} is not under {a8_ns()}/pairs/"
    path = reader.root / a8_ns() / dossier_rel
    if path.is_symlink() or (path.exists() and path.resolve().parent != (reader.root / a8_ns() / "pairs").resolve()):
        return None, f"the recorded pilot dossier {a8_ns()}/{dossier_rel} resolves outside {a8_ns()}/pairs/"
    data = reader.try_read_bytes(path)
    if data is None:
        return None, f"the recorded pilot dossier {a8_ns()}/{dossier_rel} is missing"
    return hashlib.sha256(data).hexdigest(), None


def a8_amendment_problems(amendment, v8, pilot_dossier_sha256, pilot_dossier_problem=None):
    """S29 R1 / R2: why `amendment` is not this campaign's sealed post-pilot record — absent, not a sealed object, another kind or
    corpus, another v8 base, or not the pilot dossier the sequencer recorded (`pilot_dossier_sha256`, None with
    `pilot_dossier_problem` when that record / dossier is missing). [] when it is."""
    from bench import p426_freeze as fz
    from bench import p426_hooks as ph

    if amendment is None:
        return [f"no amendment is published ({a8_amendment_rel()})"]
    if not isinstance(amendment, dict) or not ph.sealed_ok(amendment):
        return [f"{a8_amendment_rel()} does not verify as a sealed record"]
    problems = []
    if amendment.get("kind") != fz.KIND_AMENDMENT:
        problems.append(f"amendment kind {amendment.get('kind')!r} != {fz.KIND_AMENDMENT!r}")
    if amendment.get("corpus") != "tg2":
        problems.append(f"amendment corpus {amendment.get('corpus')!r} != 'tg2'")
    if not isinstance(v8.get("sha256"), str) or amendment.get("v8_base_sha256") != v8.get("sha256"):
        problems.append(f"amendment v8_base_sha256 {str(amendment.get('v8_base_sha256'))[:16]} != v8_base sha256 "
                        f"{str(v8.get('sha256'))[:16]}")
    if pilot_dossier_sha256 is None:
        problems.append(pilot_dossier_problem or "no recorded pilot dossier the amendment could name")
    elif amendment.get("pilot_dossier_sha256") != pilot_dossier_sha256:
        problems.append(f"amendment pilot_dossier_sha256 {str(amendment.get('pilot_dossier_sha256'))[:16]} != the recorded pilot "
                        f"dossier's {pilot_dossier_sha256[:16]}")
    return problems


def a8_frozen_record_reasons(arm, att, session, v8, amendment, pilot_dossier_sha256, pilot_dossier_problem=None):
    """§3.6 as amended by S29 (v1.2): `chain.frozen_record.sha256` is this campaign's frozen identity — the pilot: the v8 base's
    sha256 only; a decider session (s1, s2, reload): the amendment's only, when `a8_amendment_problems` finds none (naming the v8
    base is a reason: the leg would have run without the pilot gate's amendment). Anything else is a REASON."""
    name = att["name"]
    fr = att["chain"].get("frozen_record")
    got = fr.get("sha256") if isinstance(fr, dict) else None
    want = v8.get("sha256")
    head = f"rule 3.6: {arm} {name} chain.json frozen_record.sha256 {got!r}"
    named_v8 = isinstance(got, str) and isinstance(want, str) and got == want
    am_sha = amendment.get("sha256") if isinstance(amendment, dict) else None
    named_amendment = isinstance(got, str) and isinstance(am_sha, str) and got == am_sha
    if session == "pilot":
        if named_v8:
            return []
        if named_amendment:
            return [f"{head} is the amendment's: the pilot runs on the v8 base (sha256 {want!r})"]
        return [f"{head} != v8_base sha256 {want!r}"]
    if named_v8:
        return [f"{head} is the v8 base's: a {session} leg runs on the amendment ({a8_amendment_rel()}), never on the v8 base"]
    if amendment is None:
        return [f"{head} names no published amendment ({a8_amendment_rel()} is absent)"]
    if not isinstance(amendment, dict):
        return [f"{head}: {a8_amendment_rel()} does not verify as a sealed record"]
    if not named_amendment:
        return [f"{head} != the amendment sha256 {am_sha!r}"]
    return [f"{head} names the amendment, which is not this campaign's: {p}"
            for p in a8_amendment_problems(amendment, v8, pilot_dossier_sha256, pilot_dossier_problem)]


def _a8_plan_reasons(arm, att, session, v8, draw, amendment=None, pilot_dossier_sha256=None, pilot_dossier_problem=None):
    """§3.6 (C368 S1): the attempt's schedule is the pinned draw's leg (`schedules.check_tg2_p426`; its `TransportAbort` is a
    REASON), `chain.tg2_leg` is the session, `chain.frozen_record.sha256` is this campaign's frozen identity
    (`a8_frozen_record_reasons`, S29)."""
    from bench import schedules
    from bench.token_turn_gate import TransportAbort

    reasons, name = [], att["name"]
    try:
        schedules.check_tg2_p426(att["schedule"], draw, session)
    except TransportAbort as exc:
        reasons.append(f"rule 3.6: {arm} {name} schedule.json is not the pinned tg2 draw's {session} leg: {exc}")
    except (KeyError, TypeError, ValueError) as exc:
        reasons.append(f"rule 3.6: {arm} {name} schedule.json cannot be checked against the pinned draw ({type(exc).__name__})")
    if att["chain"].get("tg2_leg") != session:
        reasons.append(f"rule 3.6: {arm} {name} chain.json tg2_leg {att['chain'].get('tg2_leg')!r} != {session!r}")
    reasons += a8_frozen_record_reasons(arm, att, session, v8, amendment, pilot_dossier_sha256, pilot_dossier_problem)
    return reasons


# r1 B4: the v8 identity each invocation manifest must carry — (v8 key, the manifest's value at that path)
A8_V8_IDENTITY = (
    ("probe_code_sha256", ("runtime", "probe_code_sha256")),
    ("scaffold_policy_sha256", ("runtime", "scaffold_policy_sha256")),
    ("generation_identity_sha256", ("runtime", "generation_identity_sha256")),
    ("tg2_draw_sha256", ("runtime", "policy", "corpus_identity", "draw_sha256")),
    ("tg2_universe_sha256", ("runtime", "policy", "corpus_identity", "universe_sha256")),
    ("tg2_image_id", ("runtime", "policy", "corpus_identity", "image")),
    ("grader_image_id", ("runtime", "policy", "toolchain", "grader_image_id")),
)


def _get(doc, path):
    for k in path:
        doc = doc.get(k) if isinstance(doc, dict) else None
    return doc


def a8_v8_pin_reasons(v8, draw_sha256):
    """r1 B4: the v8 record's tg2 pins are the committed ones — its draw sha is `schedules.TG2_DRAW_SHA256` and the sha of the
    draw file B8-A8 read, its universe sha `schedules.TG2_UNIVERSE_SHA256`."""
    from bench import schedules

    reasons = []
    if not (v8.get("tg2_draw_sha256") == schedules.TG2_DRAW_SHA256 == draw_sha256):
        reasons.append(f"rule 3.6: v8_base.json tg2_draw_sha256 {str(v8.get('tg2_draw_sha256'))[:16]} is not the pinned draw "
                       f"(TG2_DRAW_SHA256 {schedules.TG2_DRAW_SHA256[:16]}, file {str(draw_sha256)[:16]})")
    if v8.get("tg2_universe_sha256") != schedules.TG2_UNIVERSE_SHA256:
        reasons.append(f"rule 3.6: v8_base.json tg2_universe_sha256 {str(v8.get('tg2_universe_sha256'))[:16]} != "
                       f"TG2_UNIVERSE_SHA256 {schedules.TG2_UNIVERSE_SHA256[:16]}")
    return reasons


def a8_v8_identity_reasons(reader, arm, att, session, v8, erratum=None):
    """r1 B4 (one v8-binding validator per attempt): every invocation manifest of the attempt carries v8's identity
    (`A8_V8_IDENTITY`: probe code, scaffold policy, generation identity, draw / universe / grader-image pins) and names the
    registry pick `ENTRY` (r2 D3), as does every row and the schedule's first pick; a missing value on either side is a
    mismatch. Each mismatch is a REASON. S31-P6: a validated `erratum` replaces v8's value of its `field` here only."""
    name, want_model = att["name"], ENTRY                # r2 D3: the registry pick, not the attempt's own schedule
    corrected_key = None
    if erratum is not None:
        if erratum.get("field") not in A8_ERRATUM_FIELDS or erratum.get("declared") != v8.get(erratum.get("field")):
            raise RefusalError(f"{a8_erratum_rel()} does not correct this v8 record")
        corrected_key = erratum["field"]
        v8 = dict(v8, **{corrected_key: erratum["corrected"]})
    reasons = []
    picks = att["schedule"].get("picks")
    if not (isinstance(picks, list) and picks and picks[0] == ENTRY):
        reasons.append(f"rule 3.6: {arm} {name} schedule.json picks {picks!r} do not name the registry pick {ENTRY!r} first")
    for fname, man in sorted(_kv_a7_manifests(reader, att, session, f"A8 {session} {arm}").items()):
        if not isinstance(man, dict):
            continue                                    # a missing manifest is provenance's reason (rule 2d)
        for key, path in A8_V8_IDENTITY:
            got, want = _get(man, path), v8.get(key)
            if want is None or got != want:
                src = f"v8_erratum corrected {key}" if key == corrected_key else f"v8_base {key}"
                reasons.append(f"rule 3.6: {arm} {name} {fname}: {'.'.join(path)} {str(got)[:24]!r} != {src} "
                               f"{str(want)[:24]!r}")
        if man.get("model") != want_model:
            reasons.append(f"rule 3.6: {arm} {name} {fname}: model {man.get('model')!r} != the registry pick {want_model!r}")
    bad = sorted(rid for rid, row in att["rows"].items() if row.get("model") != want_model)
    if bad:
        reasons.append(f"rule 3.6: {arm} {name}: {len(bad)} row(s) name another model than the registry pick {want_model!r}: "
                       f"{bad[:5]}")
    return reasons


def a8_seed_reasons(arm, att, session):
    """r1 B10: every row's `sampler_seed` is the plan's — `rowschema.sample_seed(id, 0, TG2_P426_LEGS[session] seed)` — one
    REASON per attempt listing the rows that differ."""
    from bench import schedules
    from bench.rowschema import sample_seed

    base = schedules.TG2_P426_LEGS[session][1]
    bad = sorted(rid for rid, row in att["rows"].items() if row.get("sampler_seed") != sample_seed(rid, 0, base))
    if not bad:
        return []
    return [f"rule 3.6: {arm} {att['name']}: {len(bad)} row(s) whose sampler_seed is not the plan's "
            f"(rowschema.sample_seed(id, 0, {base})): {bad[:5]}"]


def _a8_reload_reasons(atts_reload, draw):
    """§3.6 (C368 S2): the reload's key set = the first 5 items per language of s1 (the pinned draw's s1 leg)."""
    from bench import schedules

    try:
        want = sorted(i for lang in schedules.TG2_LANGS for i in
                      draw["languages"][lang]["permutation"][:schedules.TG2_P426_LEGS["s1"][3]][:schedules.TG2_RELOAD_ITEMS])
    except (KeyError, TypeError):
        return ["rule 3.6: the pinned draw has no per-language permutation"]
    reasons = []
    for arm, att in atts_reload.items():
        got = sorted(att["planned_ids"])
        if got != want:
            reasons.append(f"rule 3.6: {arm} {att['name']} reload keys are not the first {schedules.TG2_RELOAD_ITEMS} items per "
                           f"language of s1 ({len(got)} keys, {len(set(got) - set(want))} outside)")
    return reasons


def _a8_leg_state(seq, arm, session):
    """The latest sequence.json state of `tg2-m76-<arm>-<session>` (None when the sequencer has not started it)."""
    leg = f"tg2-m76-{arm}-{session}"
    entries = [e for e in seq.get("legs") or [] if isinstance(e, dict) and e.get("leg") == leg and isinstance(e.get("attempt"), int)]
    return max(entries, key=lambda e: e["attempt"]).get("state") if entries else None


def _a8_incomplete(session, reasons, ref, test):
    return dict(pair=session, arms=[ref, test], status="incomplete", accepted=False, reasons=list(reasons), keys_accepted=0,
                keys_rejected=[], keys=[], identical=0, role="diagnostic" if session in A8_DIAGNOSTIC else "pair")


def _a8_session(reader, seq, v8, v8_reasons, session, draw, ref, test, amendment=None, pilot_dossier_sha256=None,
                pilot_dossier_problem=None, erratum=None):
    """One A8 session record: `incomplete` (no pair record, a leg not harvested, a PAUSED leg) or the A7 rules + §3.3 / §3.6 /
    §9 on its two attempts (`accepted` / `rejected` with every reason). Returns (record, {arm: attempt} | None)."""
    for arm in (ref, test):
        if _a8_leg_state(seq, arm, session) == "PAUSED":
            return _a8_incomplete(session, [f"tg2-m76-{arm}-{session} is PAUSED (held for the designer; never a result)"],
                                  ref, test), None
    pairs = seq.get("pairs") if isinstance(seq.get("pairs"), list) else None
    if pairs is None:
        raise RefusalError(f"{a8_ns()}/run/sequence.json has no pairs list")
    if not any(isinstance(p, dict) and p.get("pair") == session for p in pairs):
        return _a8_incomplete(session, [f"no pair record for {session} in {a8_ns()}/run/sequence.json (the decider has not "
                                        "reached it, or stopped)"], ref, test), None
    sp, superseded = _sequence_pair_and_superseded(seq, session, namespace=a8_ns())
    names, atts = {}, {}
    for arm in (ref, test):
        m = _kv_check_member(sp.get(arm), f"A8 pair {session} {arm}", (ref, test), spec=a8_axis())
        if m.group(1) != arm or m.group(2) != session:
            raise RefusalError(f"A8 pair {session} {arm}: attempt {sp.get(arm)} is not a {arm}-{session} attempt")
        names[arm] = sp[arm]
    for arm in (ref, test):
        path = reader.root / a8_ns() / names[arm]
        if path.is_symlink() or (path.exists() and path.resolve().parent != (reader.root / a8_ns()).resolve()):
            raise RefusalError(f"A8 pair {session} {arm}: attempt {a8_ns()}/{names[arm]} resolves outside {a8_ns()}/")
        if not path.is_dir():
            return _a8_incomplete(session, [f"{names[arm]} is not harvested (no {a8_ns()}/{names[arm]}/)"], ref, test), None
    for arm in (ref, test):
        leg = reader.read_json(reader.root / a8_ns() / names[arm] / "leg.json", f"A8 pair {session} {arm} leg.json")
        if isinstance(leg, dict) and leg.get("state") == "PAUSED":
            return _a8_incomplete(session, [f"{names[arm]} is PAUSED (held for the designer; never a result)"], ref, test), None
    for arm in (ref, test):
        atts[arm] = _a8_load_attempt(reader, names[arm], session, f"A8 pair {session} {arm} {names[arm]}")
    reasons = list(v8_reasons) + _supersede_reasons(reader, seq, superseded, names, f"A8 pair {session}", namespace=a8_ns())
    for arm in (ref, test):
        a = atts[arm]
        reasons += _leg_reasons(arm, a) + _sequence_leg_reasons(seq, arm, names[arm]) + _commit_reasons(v8, arm, a)
        reasons += _harvest_reasons_kv(reader, arm, a)
        reasons += _a8_plan_reasons(arm, a, session, v8, draw, amendment, pilot_dossier_sha256, pilot_dossier_problem)
        reasons += a8_v8_identity_reasons(reader, arm, a, session, v8, erratum) + a8_seed_reasons(arm, a, session)
        reasons += [f"{arm} {a['name']} {r}" for r in a["slot_reasons"]]
        reasons += final_tree_reasons(arm, a, KV_REPO_PREFIX, a8_ns())
    dossier_rel = sp.get("dossier") or f"pairs/{session}__{ref}-a1__{test}-a1.json"
    if not isinstance(dossier_rel, str) or not dossier_rel.startswith("pairs/") or ".." in dossier_rel.split("/"):
        raise RefusalError(f"A8 pair {session}: sequence dossier path {dossier_rel!r} is not under {a8_ns()}/pairs/")
    reasons += _kv_dossier_reasons(reader, session, dossier_rel, ref, test, atts, namespace=a8_ns(),
                                   stage=a8_axis().get("identity"))      # S32-P5: the dossier is the A8 identity's
    reasons += kv_provenance_reasons(reader, session, atts, ref, test, a8_axis()["worktrees"])
    plans = {arm: schedule_plan_sha(atts[arm]["schedule"]) for arm in (ref, test)}
    if plans[ref] != plans[test]:
        reasons.append(f"rule 3: schedules differ ({ref} plan {plans[ref]}, {test} plan {plans[test]})")
    keys, keys_rejected = pair_keys(session, atts[ref], atts[test], prefix=KV_REPO_PREFIX, namespace=a8_ns())
    keys = [dict(key=k["key"], identical=k["identical"], manifest_sha256={ref: k["off_manifest_sha256"],
                                                                          test: k["on_manifest_sha256"]}) for k in keys]
    keys_rejected = [dict(k, reason=k["reason"].replace("absent in off", f"absent in {ref}")
                          .replace("absent in on", f"absent in {test}")) for k in keys_rejected]
    if keys_rejected:
        reasons.append(f"rule 3: {len(keys_rejected)} planned key(s) rejected — the session pair is incomplete: "
                       + "; ".join(f"{k['key'][1]}: {k['reason']}" for k in keys_rejected[:5]))
    speed_valid = all(atts[a]["leg"].get("speed_valid") is True for a in (ref, test))
    holds = {a: len(atts[a]["chain"].get("p426_holds") or []) for a in (ref, test)}
    rec = dict(pair=session, arms=[ref, test], attempts=names, **({"superseded": superseded} if superseded else {}),
               status="accepted" if not reasons else "rejected", accepted=not reasons, reasons=reasons,
               keys_accepted=len(keys), keys_rejected=keys_rejected, keys=keys, identical=sum(1 for k in keys if k["identical"]),
               speed_valid=speed_valid, labels=[] if speed_valid else ["power-invalid"], dossier=f"{a8_ns()}/{dossier_rel}",
               role="diagnostic" if session in A8_DIAGNOSTIC else "pair",
               speed_reason={a: atts[a]["leg"].get("speed_reason") for a in (ref, test)},
               legs={a: dict(started=atts[a]["leg"].get("started"), ended=atts[a]["leg"].get("ended"), holds=holds[a])
                     for a in (ref, test)},
               faults={a: dict(transport_dnf=atts[a]["transport_dnf"], harness_dnf=atts[a]["harness_dnf"],
                               reruns=atts[a]["reruns"], accounting_faults=sorted(atts[a]["accounting"]))
                       for a in (ref, test)},
               tampered={a: _a8_tampered(atts[a]["rows"]) for a in (ref, test)})
    runaways = a8_runaway_items(atts)
    if any(runaways.values()):                 # S30: listed by kind when the pair holds one (other records stay byte-identical)
        rec["nonconv_kinds"] = runaways
    return rec, atts


def _a8_recheck(reader, seq, pairs, ref, test):
    """§5: the runner's sealed re-checks (`run/recheck-s1.json`, `run/recheck-s2.json`) as LABELS. Each is checked with the
    sequencer's own field comparison (`p426_wave2.Sequencer.check_recheck_doc`: gate, axis, sessions, ref, test, attempts =
    B8-A8's selected attempts), its seal, the sha `sequence.json` records, the committed simulation report's sha, and for s1 the
    ack rule; a record that fails any refuses (contradictory). A missing record, or a gate whose sessions B8-A8 has not
    selected, labels only that re-check `incomplete`."""
    from bench import m76_rule
    from bench import p426_hooks as ph

    _rep, report_sha = m76_rule.load_report()
    recorded = seq.get("rechecks") if isinstance(seq.get("rechecks"), dict) else {}
    out = {}
    for gate, sessions in A8_RECHECK_GATES.items():
        path = reader.root / a8_ns() / "run" / f"recheck-{gate}.json"
        data = reader.try_read_bytes(path)
        label = dict(gate=gate, label=A8_RECHECK_LABEL)
        if data is None:
            out[gate] = dict(label, status="incomplete", reason=f"run/recheck-{gate}.json is not sealed yet")
            continue
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RefusalError(f"{a8_ns()}/run/recheck-{gate}.json is unreadable") from None
        if not ph.sealed_ok(doc):
            raise RefusalError(f"{a8_ns()}/run/recheck-{gate}.json does not verify as a sealed re-check record")
        missing = [s for s in sessions if not (pairs.get(s) or {}).get("attempts")]
        if missing:
            out[gate] = dict(label, status="incomplete", sha256=doc["sha256"],
                             reason=f"session(s) {missing} have no selected attempts to bind the re-check to")
            continue
        want = dict(gate=gate, axis=A8_AXIS, sessions=list(sessions), ref=ref, test=test,
                    attempts={arm: [pairs[s]["attempts"][arm] for s in sessions] for arm in (ref, test)})
        bad = [k for k, v in want.items() if doc.get(k) != v]
        if bad or not isinstance(doc.get("recheck"), dict):
            raise RefusalError(f"{a8_ns()}/run/recheck-{gate}.json: its {', '.join(bad) or 'recheck'} is not this re-check's over "
                               "B8-A8's selected attempts (a rerun since?)")
        rec = recorded.get(gate) if isinstance(recorded.get(gate), dict) else {}
        if rec.get("sha256") != doc["sha256"]:
            raise RefusalError(f"{a8_ns()}/run/recheck-{gate}.json is not the sealed re-check sequence.json records "
                               f"(rechecks.{gate}.sha256 {str(rec.get('sha256'))[:16]})")
        result = doc["recheck"]
        if result.get("report_sha256") != report_sha:
            raise RefusalError(f"{a8_ns()}/run/recheck-{gate}.json was computed on another simulation report "
                               f"({str(result.get('report_sha256'))[:16]} != the committed {str(report_sha)[:16]})")
        inside, review = bool(result.get("inside")), bool(result.get("operator_review"))
        if gate == "s1" and (not inside or review) and not (isinstance(rec.get("ack"), dict) and rec["ack"].get("sha256") == doc["sha256"]):
            raise RefusalError(f"{a8_ns()}/run/recheck-s1.json is outside the committed grid or needs operator review and "
                               "sequence.json records no operator ack (rechecks.s1.ack)")
        out[gate] = dict(label, status="ok", sha256=doc["sha256"], inside=inside, operator_review=review,
                         alpha_star_applied=result.get("alpha_star_applied"), report_sha256=report_sha,
                         acknowledged=bool(rec.get("ack")))
    return out


def _a8_latency(reader):
    """§4.2: the sealed launch-latency record `run/exec_latency.json` (rows `{t, fresh_ms, repeat_ms, true_ms,
    threatlocker_cpu}`, published by the designer after the decider); absent → `incomplete` (descriptive only, never a
    refusal); present but unsealed or malformed refuses."""
    from bench import p426_hooks as ph

    path = reader.root / a8_ns() / "run" / "exec_latency.json"
    data = reader.try_read_bytes(path)
    if data is None:
        return dict(status="incomplete", reason="run/exec_latency.json is not published yet")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RefusalError(f"{a8_ns()}/run/exec_latency.json is unreadable") from None
    if not ph.sealed_ok(doc):
        raise RefusalError(f"{a8_ns()}/run/exec_latency.json does not verify as a sealed record")
    rows = doc.get("rows")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and all(k in r for k in A8_LATENCY_FIELDS) for r in rows):
        raise RefusalError(f"{a8_ns()}/run/exec_latency.json: rows are not {{{', '.join(A8_LATENCY_FIELDS)}}} records")
    for i, r in enumerate(rows):                         # r1 B7: t a UTC time, every figure a finite non-negative number
        bad = ([] if a8_utc_seconds(r["t"]) is not None else ["t"]) + [
            k for k in A8_LATENCY_FIELDS[1:] if not (isinstance(r[k], (int, float)) and not isinstance(r[k], bool)
                                                     and math.isfinite(r[k]) and r[k] >= 0)]
        if bad:
            raise RefusalError(f"{a8_ns()}/run/exec_latency.json row {i}: {', '.join(bad)} not a UTC time / finite non-negative "
                               "number")
    return dict(status="present", sha256=doc["sha256"], path=f"{a8_ns()}/run/exec_latency.json",
                rows=[{k: r[k] for k in A8_LATENCY_FIELDS} for r in rows])


def a8_utc_seconds(t):
    """r1 B7: a latency-row / leg time as UTC epoch seconds — a finite non-negative number, or an ISO-8601 string ending `Z` or
    carrying its offset (a naive time has no zone and is None); anything else None."""
    from datetime import datetime

    if isinstance(t, (int, float)) and not isinstance(t, bool):
        return float(t) if math.isfinite(t) and t >= 0 else None
    if not isinstance(t, str):
        return None
    try:
        d = datetime.fromisoformat(t[:-1] + "+00:00" if t.endswith("Z") else t)
        s = d.timestamp() if d.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None
    return s if s is not None and math.isfinite(s) and s >= 0 else None       # r2 D2: the numeric `t` rule


def verify_a8_kv(results_root, base_b8_sha256=None, draw_path=None, stage=None, part=None, repo=None):
    """B8-A8 of an identity (`stage`: stage 3 (N16, X) on `wave2.tg2`, unchanged; S32-P5 / C404 part 1 (X, V) on
    `wave2.tg2.st4`, its B8-A8 beside `m76/st4/B8.json`; part 2 refuses) — `_verify_a8_kv` under `a8_identity`. S32-P24: `repo`
    as `verify_a7_kv`'s."""
    stage = _with_part(stage, part)                    # S32-P5: `stage=4, part=2` = part 2
    idn = kv_stage(stage)
    with a8_identity(idn):
        return _verify_a8_kv(results_root, base_b8_sha256, draw_path, idn, repo=repo)


def _verify_a8_kv(results_root, base_b8_sha256, draw_path, idn, repo=None):
    """B8-A8 (`<results_root>` = `benchmark/results/m76`): one record per A8 session (B7's confirmatory sessions, then pilot /
    reload, diagnostic) of the tg2 pair (N16, X); `status` complete only when every confirmatory session is accepted (r1 B9);
    `recheck` labels, `latency`, `base_b8_sha256` (the B8.json it accompanies: r1 B1 — the sha of `<results_root>/B8.json`,
    absent refuses; an explicit value is the CLI's seam, the sha of the B8.json it writes) and `inputs` (every file read,
    rows-root relative, with its sha) + `repo_inputs` (the pinned draw)."""
    from bench import p426_freeze as fz
    from bench.p426_plan import ST3, pair_label, stage_ns

    ref, test = a8_axis()["pair"] if idn is not None else fz.TG2_PAIR
    readout = stage_ns(idn or ST3, "readout")
    if base_b8_sha256 is None:
        try:
            base_b8_sha256 = hashlib.sha256((Path(results_root) / readout / "B8.json").read_bytes()).hexdigest()
        except OSError:
            raise RefusalError("B8-A8 needs the B8.json it accompanies: B8.json is missing beside the results root") from None
    if not (isinstance(base_b8_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", base_b8_sha256)):
        raise RefusalError("B8-A8 needs the sha256 of the B8.json it accompanies")
    if not a8_applies(results_root):
        raise RefusalError(f"{a8_ns()}/run/v8_base.json is not the tg2 KV pair's record (no A8 to verify)")
    reader = Reader(results_root)
    run = reader.root / a8_ns() / "run"
    v8 = reader.read_json(run / "v8_base.json", f"{a8_ns()}/run/v8_base.json")
    seq = reader.read_json(run / "sequence.json", f"{a8_ns()}/run/sequence.json")
    if not isinstance(seq, dict):
        raise RefusalError(f"{a8_ns()}/run/sequence.json is not an object")
    if idn is not None:                                  # S32-P5 (constraint 7): never another identity's v8 / sequence
        kv_record_stage_refusal(v8, idn, f"{a8_ns()}/run/v8_base.json")
        kv_record_stage_refusal(seq, idn, f"{a8_ns()}/run/sequence.json")
    v8_reasons = [] if self_hash_ok(v8) else [f"rule 2: v8_base.json self-hash {v8.get('sha256')!r} != {_canon_sha(v8)}"]
    if v8.get("arms") != [ref, test]:
        v8_reasons.append(f"rule 3.6: v8_base.json arms {v8.get('arms')!r} != {[ref, test]}")
    v8_reasons += v8_suite_receipt_reasons(v8, repo, ref)          # S32-P24 (3)
    draw_file = Path(draw_path) if draw_path is not None else TG2_DRAW_PATH
    try:
        draw_bytes = draw_file.read_bytes()
        draw = json.loads(draw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise RefusalError(f"the pinned tg2 draw ({TG2_DRAW_REL}) is missing or unreadable") from None
    v8_reasons += a8_v8_pin_reasons(v8, hashlib.sha256(draw_bytes).hexdigest())
    amendment = _a8_amendment(reader, run)               # S29 R3: a hashed input when published
    erratum, erratum_file_sha256 = _a8_v8_erratum(reader, run, v8)     # S31-P6: a hashed input when published
    confirm = kv_a8_sessions()
    # S29 v1.1 R1: a decider attempt's amendment must name the pilot dossier the sequencer recorded (its byte sha, a hashed
    # input), whether or not B8-A8 accepts the pilot pair
    pilot_dossier_sha256, pilot_dossier_problem = (a8_recorded_pilot_dossier_sha256(reader, seq, ref, test)
                                                   if amendment is not None else (None, None))
    out_pairs, atts = [], {}
    for session in confirm + A8_DIAGNOSTIC:
        rec, a = _a8_session(reader, seq, v8, v8_reasons, session, draw, ref, test, amendment, pilot_dossier_sha256,
                             pilot_dossier_problem, erratum)
        out_pairs.append(rec)
        if a is not None:
            atts[session] = a
    if "reload" in atts and atts["reload"] is not None:
        extra = _a8_reload_reasons(atts["reload"], draw)
        if extra:
            rec = next(p for p in out_pairs if p["pair"] == "reload")
            rec["reasons"] += extra
            rec["accepted"], rec["status"] = False, "rejected"
    by = {p["pair"]: p for p in out_pairs}
    recheck = _a8_recheck(reader, seq, by, ref, test)
    latency = _a8_latency(reader)
    status = "complete" if all(by[s]["accepted"] is True for s in confirm) else "incomplete"
    inputs = {f"{KV_ROOT}/{k}": v for k, v in reader.inputs.items()}
    extra = {}
    if erratum is not None:                              # S31-P6: reported only when present (absent: byte-identical)
        extra["v8_erratum"] = dict(file_sha256=erratum_file_sha256, sha256=erratum["sha256"], field=erratum["field"],
                                   declared=erratum["declared"], corrected=erratum["corrected"], ruling=erratum["ruling"])
    return dict(**extra, **kv_fields(idn), axis=A8_AXIS, lever="kv", corpus="tg2", version=A8_VERSION, pair=[ref, test],
                label=pair_label(ref, test),
                generator="bench.p426_verify", status=status, sessions=list(confirm), pairs=out_pairs, recheck=recheck,
                latency=latency, base_b8_sha256=base_b8_sha256, inputs=dict(sorted(inputs.items())),
                repo_inputs={TG2_DRAW_REL: hashlib.sha256(draw_bytes).hexdigest()},
                v8_base=dict(sha256=v8.get("sha256"), **{f"{a}_commit": v8.get(f"{a}_commit") for a in (ref, test)},
                             gitlinks=v8.get("gitlinks")), allowed_differences=list(KV_ALLOWED_DIFFERENCES))


STACK_REPO = Path(__file__).resolve().parents[2]        # the repo whose committed draw B8-A8 reads (`TG2_DRAW_PATH`)


def check_b8_a8(rows_root, b8_a8, b8_sha256, repo_root):
    """§4.4 / §6.1: a consumer's check of B8-A8 before using it — its `base_b8_sha256` is the B8.json it accompanies and every
    `inputs` (rows-root relative) / `repo_inputs` (relative to `repo_root`, passed explicitly: r1 B14; the producer reads the
    draw from `STACK_REPO`) file re-hashes to its recorded sha; else refused, naming the input and its root."""
    if not isinstance(b8_a8, dict) or b8_a8.get("axis") != A8_AXIS or b8_a8.get("lever") != "kv":
        raise RefusalError("B8-A8.json is not an A8 verifier record")
    if b8_a8.get("base_b8_sha256") != b8_sha256:
        raise RefusalError(f"B8-A8.json accompanies another B8.json (base_b8_sha256 {str(b8_a8.get('base_b8_sha256'))[:16]} != "
                           f"{str(b8_sha256)[:16]})")
    inputs, repo_inputs = b8_a8.get("inputs"), b8_a8.get("repo_inputs")
    if not isinstance(inputs, dict) or not inputs or not isinstance(repo_inputs, dict):
        raise RefusalError("B8-A8.json has no inputs map")
    for root, table, what in ((Path(rows_root), inputs, "rows_root"), (Path(repo_root), repo_inputs, "repo")):
        for rel, sha in sorted(table.items()):
            if not isinstance(rel, str) or rel.startswith("/") or ".." in rel.split("/"):
                raise RefusalError(f"B8-A8.json input {rel!r} is not a {what}-relative path")
            try:
                got = hashlib.sha256((root / rel).read_bytes()).hexdigest()
            except OSError:
                raise RefusalError(f"B8-A8 {what} input {rel} is missing under the {what} root passed to the check") from None
            if got != sha:
                raise RefusalError(f"B8-A8 input {rel} changed: sha256 {got} != B8-A8 {sha}")
    return b8_a8


def dumps(doc):
    return json.dumps(doc, sort_keys=True, indent=1) + "\n"


def _one_line(text):
    return " ".join(str(text).split())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bench.p426_verify")
    ap.add_argument("--lever", default="mtp", choices=("mtp", "kv"),
                    help="M76 B3: mtp (default) = P426; kv = an M76 KV pair (`all --pair <ref>,<test>`; --results-root <rows>/m76)")
    sub = ap.add_subparsers(dest="axis", required=True)
    a7 = sub.add_parser("a7")
    a7.add_argument("--results-root", required=True, type=Path)
    a7.add_argument("--out", required=True, type=Path)
    al = sub.add_parser("all")
    al.add_argument("--results-root", required=True, type=Path)
    al.add_argument("--rows-root", required=True, type=Path)
    al.add_argument("--repo", required=True, type=Path)
    al.add_argument("--out", required=True, type=Path)
    al.add_argument("--lever", default=argparse.SUPPRESS, choices=("mtp", "kv"),
                    help="M76 B3: as the top-level --lever (either place)")
    al.add_argument("--pair", default=None, help="lever kv: <reference>,<treatment> (n16,x | x,v | n16,v)")
    al.add_argument("--stage", type=int, default=None, choices=(3, 4),
                    help="lever kv, S31-P13: the M76 stage (default 3); 4 = the pair x,v on build s4 (--out under m76/st4/)")
    al.add_argument("--part", type=int, default=None, choices=(1, 2),
                    help="lever kv, S32-P5: with --stage 4, the part (default 1 = x,v; 2 = n16,v, --out under m76/st4p2/)")
    args = ap.parse_args(argv)
    try:
        check_out_dirs([args.out])
        if args.axis == "a7" and args.lever == "kv":
            raise RefusalError("lever kv verifies A7 through `all --pair <ref>,<test>` (one record per KV pair)")
        if args.axis == "all" and args.lever == "kv":
            from bench.p426_plan import ST3, check_stage_pair, identity_path_problems

            stage = kv_stage(getattr(args, "stage", None), getattr(args, "part", None))
            if not args.pair or "," not in args.pair:
                raise RefusalError("--lever kv needs --pair <reference>,<treatment>")
            if Path(args.results_root).resolve() != (Path(args.rows_root) / KV_ROOT).resolve():
                raise RefusalError("results_root does not resolve to rows_root/m76 (lever kv)")
            try:
                pair = tuple(args.pair.split(",", 1))
                check_stage_pair(stage, *pair)                      # S32-P5 P1: stage 3 (None) exactly (n16, x)
            except ValueError as exc:
                raise RefusalError(str(exc)) from None
            wrong = identity_path_problems(stage or ST3, args.out, "--out")     # S31-P13: never another identity's B8
            if wrong:
                raise RefusalError(wrong[0])
            if stage:
                doc = verify_all_kv(args.rows_root, args.repo, pair, build=stage.build, stage=stage)
                text = dumps(doc)
                write_atomic({args.out: text})                # B8.json first (it never includes A8)
                results_root = Path(args.rows_root) / KV_ROOT
                if stage.tg2_pair == tuple(pair) and a8_applies(results_root, stage):    # C404: part 1's B8-A8 beside it
                    a8 = verify_a8_kv(results_root, hashlib.sha256(text.encode("utf-8")).hexdigest(), stage=stage,
                                      repo=args.repo)
                    write_atomic({Path(args.out).with_name("B8-A8.json"): dumps(a8)})
                return 0
            doc = verify_all_kv(args.rows_root, args.repo, pair)
            text = dumps(doc)
            write_atomic({args.out: text})          # r1 B6 (§3.5 / L2): B8.json first; a B8-A8 refusal leaves it written
            from bench import p426_freeze as fz
            results_root = Path(args.rows_root) / KV_ROOT
            if tuple(pair) == tuple(fz.TG2_PAIR) and a8_applies(results_root):     # B4b-2 §3.5: B8-A8.json beside B8.json
                a8 = verify_a8_kv(results_root, hashlib.sha256(text.encode("utf-8")).hexdigest(), repo=args.repo)
                write_atomic({Path(args.out).with_name("B8-A8.json"): dumps(a8)})
            return 0
        elif getattr(args, "stage", None) is not None or getattr(args, "part", None) is not None:
            raise RefusalError("--stage / --part are lever kv flags (M76)")
        elif args.axis == "all" and args.pair:
            raise RefusalError("--pair is a lever kv flag")
        elif args.axis == "all":
            doc = verify_all(args.results_root, args.rows_root, args.repo)
        else:
            doc = verify_a7(args.results_root)
        write_atomic({args.out: dumps(doc)})
    except RefusalError as exc:
        print(f"REFUSED: {_one_line(exc)}", file=sys.stderr)
        return 2
    return 0


def check_out_dirs(paths):
    for p in paths:
        if not Path(p).parent.is_dir():
            raise RefusalError(f"output directory for {Path(p).name} is missing")


def write_atomic(texts):
    """Write every {path: text} to a temporary in its destination directory, then rename all; nothing is left behind
    on failure."""
    import os
    import tempfile

    check_out_dirs(list(texts))
    tmps = []
    try:
        for path, text in texts.items():
            path = Path(path)
            fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
            tmps.append((tmp, path))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
        for tmp, path in tmps:
            os.replace(tmp, path)
    except OSError as exc:
        for tmp, _ in tmps:
            if os.path.exists(tmp):
                os.unlink(tmp)
        raise RefusalError(f"cannot write outputs ({type(exc).__name__})") from None


def _with_part(stage, part):
    """S32-P5: (`stage`, `part`) as the one identity argument the stage-aware helpers take (`part` absent: `stage` unchanged)."""
    if part is None:
        return stage
    from bench.p426_plan import identity

    return identity(stage, part)


if __name__ == "__main__":
    sys.exit(main())
