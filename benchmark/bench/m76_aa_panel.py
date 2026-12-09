"""S34-P5 W1 (`docs/specs/s34-w1-aa-panel.md` v1.3): the A/A null panel — same-arm, cross-seed pairs of the stage-4 part-1 legs,
judged with the V − X panel's judges, rubric, packet format, eligibility and `length_adjusted`. Descriptive only.

Each side of a pair is one RUN (a named leg of `aa_members()`), never an arm key: the pair keys are `entry@<leg name>::<item>`.
A side is bound to its leg and item through the committed B8 record of the leg's axis (A7: `m76/st4/B8.json` `axes.A7`; A8:
`m76/st4/B8-A8.json`): the leg must be the attempt that record accepted for its session and arm, every leg file read must hash to
the record's `inputs` sha, and the side's final-tree manifest sha must be the record's key sha for (session, item, arm).

CLI (rc 0; rc 2 + `REFUSED: <reason>` on stderr, nothing written):
  python -m bench.m76_aa_panel export --member <id> [--member …] --results-root <m76> --rows-root <results> --repo <repo>
      --evidence-ref <ref> --polyglot-root <dir> --universe <file> --judges <file> --out <panel.aa>
  python -m bench.m76_aa_panel cursor --out <member dir> --judge <label>
  python -m bench.m76_aa_panel stage --out <member dir> --judge <label>     (the Claude judge's opaque packet copies)
  python -m bench.m76_aa_panel seal --out <member dir> --judge <label> --client-version <v>
  python -m bench.m76_aa_panel readout --panel <panel.aa> --vx-signals <m76/st4/SIGNALS.json> --out-json <m76/aa/AA.json>
      --out-md <m76/aa/AA.md>

Judge-facing paths are opaque (v1.3): the cursor judge runs on a one-packet copy under `$STACK_WORKDIR/judge-ws/<opaque>/`;
`stage` copies the Claude judge's open packets to `$STACK_WORKDIR/judge-ws/<opaque>/batchNN/pNNN.md` for the blind-judge agent,
and staging is required: `seal` admits only bare verdicts written there (staged packet bytes verified; a bare verdict in the
member directory that is not a byte-identical copy of the staged one refuses), and keeps the workspace until the seal succeeds.
"""

import hashlib
import json
import math
import os
import re
import shutil
import statistics
import subprocess
from fractions import Fraction
from pathlib import Path

from bench import judge_pairwise as jp
from bench import p426_panel as P

AA_VERSION = "m76-w1-aa"
AA_PANEL_NS = "panel.aa"
AA_READOUT_NS = "aa"
AA_RUBRIC = "code"
AA_SEED = 426
AA_N_BOOT = 10000
AA_MODEL_LABEL = P.KV_MODEL_LABEL
DIVERGENCE_NAME = "divergence.json"
M76_REL = "benchmark/results/m76"
SIGNALS_REL = f"{M76_REL}/st4/SIGNALS.json"
TG2_UNIVERSE_REL = "benchmark/m65/tg2_universe.json"
READOUT_NAMES = ("AA.json", "AA.md")
VX_MEMBERS = ("A7-s1", "A7-s2", "A7-s3", "A8-s1", "A8-s2")       # the pre-registered V − X members the lean is read from
PREREGISTERED_JUDGES = {"claude-opus-5-5": "claude-code:blind-judge", "cursor:gpt-5.6-sol-high": "cursor-agent"}
JUDGE_WS = "judge-ws"
A8_BINARY_HEADER = "### Non-UTF-8 files (path and size; content not shown)\n\n"
AXES = ("A7", "A8")
AXIS_NS = {"A7": "wave2.st4", "A8": "wave2.tg2.st4"}
AXIS_RECORD = {"A7": "B8.json", "A8": "B8-A8.json"}
LEG_RE = {"A7": re.compile(r"^tg1-m76-st4-(x|v)-(s1|s2|s3)\.a(\d+)$"),
          "A8": re.compile(r"^tg2-m76-st4-(x|v)-(s1|s2)\.a(\d+)$")}
VX_PAIR = ("x", "v")
EXCLUDED_NOT_BOTH_PASS = "not both pass"
EXCLUDED_NOT_KEYED = "not a B8-accepted key of both legs"
FEATURES = ("token_edit_distance", "abs_log_len_ratio", "total_diff_size", "tool_count_diff")

_MEMBERS = (
    ("AA-A7-x-s1s2", "A7", "wave2.st4/tg1-m76-st4-x-s1.a1", "wave2.st4/tg1-m76-st4-x-s2.a1"),
    ("AA-A7-x-s2s3", "A7", "wave2.st4/tg1-m76-st4-x-s2.a1", "wave2.st4/tg1-m76-st4-x-s3.a1"),
    ("AA-A7-v-s1s2", "A7", "wave2.st4/tg1-m76-st4-v-s1.a1", "wave2.st4/tg1-m76-st4-v-s2.a1"),
    ("AA-A7-v-s2s3", "A7", "wave2.st4/tg1-m76-st4-v-s2.a1", "wave2.st4/tg1-m76-st4-v-s3.a1"),
    ("AA-A8-x-s1s2", "A8", "wave2.tg2.st4/tg2-m76-st4-x-s1.a1", "wave2.tg2.st4/tg2-m76-st4-x-s2.a1"),
    ("AA-A8-v-s1s2", "A8", "wave2.tg2.st4/tg2-m76-st4-v-s1.a1", "wave2.tg2.st4/tg2-m76-st4-v-s2.a1"),
)


def _refusal(msg):
    return P._refusal(msg)


def _leg(axis, rel, what="leg"):
    """{rel, namespace, name, arm, session} of a table leg `<namespace>/<attempt>`; anything else refuses."""
    ns, _, name = str(rel).partition("/")
    m = LEG_RE[axis].match(name)
    if ns != AXIS_NS[axis] or not m or "/" in name:
        raise _refusal(f"{what} {rel!r} is not a stage-4 part-1 {axis} leg ({AXIS_NS[axis]}/<attempt>)")
    return dict(rel=rel, namespace=ns, name=name, arm=m.group(1), session=m.group(2))


def aa_members():
    """The pre-registered members (spec table): [{member, axis, arm, ref, test}] — `ref` / `test` the leg paths below `m76/`."""
    out = []
    for member, axis, ref, test in _MEMBERS:
        r, t = _leg(axis, ref), _leg(axis, test)
        out.append(dict(member=member, axis=axis, arm=r["arm"], ref=ref, test=test,
                        ref_session=r["session"], test_session=t["session"]))
    return out


def _member(name):
    for m in aa_members():
        if m["member"] == name:
            return m
    raise _refusal(f"unknown member {name!r} (the A/A members: {[m['member'] for m in aa_members()]})")


def _share_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0.0 <= v <= 1.0


def aa_rule(axis, vx_shares, aa_shares):
    """(lean, drift, excess, label) of one axis: lean = 0.5 − mean V − X share; drift = mean |share − 0.5| over the axis's A/A
    members; excess = lean − drift. The label compares exactly (rational arithmetic over the share values; no tolerance band).
    Descriptive; never a p-value or an equivalence claim."""
    if axis not in AXES:
        raise _refusal(f"aa_rule: axis {axis!r} is not one of {list(AXES)}")
    vx, aa = list(vx_shares or ()), list(aa_shares or ())
    if not vx or not aa or not all(_share_ok(v) for v in vx + aa):
        raise _refusal(f"aa_rule {axis}: the V − X and A/A shares must be non-empty lists of numbers in [0, 1]")
    half = Fraction(1, 2)
    lean = _lean(vx)
    drift = sum((abs(Fraction(s) - half) for s in aa), Fraction(0)) / len(aa)
    excess = lean - drift
    if excess > 0:
        label = f"the V − X lean on {axis} exceeds the same-arm drift"
    else:
        label = f"the V − X lean on {axis} is within the same-arm drift"
    return float(lean), float(drift), float(excess), label


def _lean(vx):
    return Fraction(1, 2) - sum((Fraction(v) for v in vx), Fraction(0)) / len(vx)


# ------------------------------------------------------------------------------------------------------------- sources
def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _git_blobs(top, ref, paths):
    """{path: bytes} of `ref:path` for every path (one `git cat-file --batch`); a missing blob refuses."""
    paths = list(dict.fromkeys(paths))
    if not paths:
        return {}
    for p in paths:
        if "\n" in p or not p or p.startswith("/"):
            raise _refusal(f"evidence path {p!r} is not a repo-relative path")
    try:
        res = subprocess.run(["git", "cat-file", "--batch"], input="".join(f"{ref}:{p}\n" for p in paths).encode("utf-8"),
                             cwd=top, capture_output=True, check=False)
    except OSError:
        raise _refusal("evidence: git cat-file failed") from None
    if res.returncode != 0:
        raise _refusal("evidence: git cat-file failed")
    out, pos, data = {}, 0, res.stdout
    for p in paths:
        nl = data.find(b"\n", pos)
        if nl < 0:
            raise _refusal(f"evidence {p}: truncated git cat-file output")
        header = data[pos:nl].decode("utf-8", "replace").split()
        pos = nl + 1
        if len(header) != 3 or header[1] != "blob" or not header[2].isdigit():
            raise _refusal(f"evidence {p} is missing on the evidence ref")
        size = int(header[2])
        out[p] = data[pos:pos + size]
        pos += size + 1
    return out


def _committed(top, results_root, name, flag):
    """`<results_root>/st4/<name>` as committed at HEAD (`p426_panel._committed_input`): (doc, bytes sha256)."""
    rel = f"benchmark/results/m76/st4/{name}"
    path = P._committed_input(top, Path(results_root) / "st4" / name, rel, flag)
    data = path.read_bytes()
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _refusal(f"{flag} {rel} is unreadable JSON") from None
    if not isinstance(doc, dict):
        raise _refusal(f"{flag} {rel} is not an object")
    return doc, _sha(data)


def _record_pairs(axis, rec):
    """{session: pair record} of the axis's B8 record (A7: `axes.A7`; A8: B8-A8), stage 4 part 1, pair (x, v)."""
    body = (rec.get("axes") or {}).get("A7") if axis == "A7" else rec
    if not isinstance(body, dict) or body.get("lever") != "kv" or list(body.get("pair") or ()) != list(VX_PAIR) \
            or body.get("stage") != 4 or body.get("part") not in (None, 1):
        raise _refusal(f"{AXIS_RECORD[axis]} is not the stage-4 part-1 V − X {axis} record")
    out = {}
    for p in body.get("pairs") or []:
        if isinstance(p, dict) and isinstance(p.get("pair"), str):
            out[p["pair"]] = p
    return body, out


def _bind_leg(axis, body, pairs, leg):
    """The B8 pair record that accepted `leg` for its session and arm (A7: a planned session; A8: a confirmatory one)."""
    p = pairs.get(leg["session"])
    planned = body.get("sessions") or []
    if p is None or not p.get("accepted") or leg["session"] not in planned:
        raise _refusal(f"{leg['rel']}: session {leg['session']} is not a {AXIS_RECORD[axis]}-accepted paired session")
    if (p.get("attempts") or {}).get(leg["arm"]) != leg["name"]:
        raise _refusal(f"{leg['rel']}: not the attempt {AXIS_RECORD[axis]} accepted for {leg['session']} arm {leg['arm']} "
                       f"({(p.get('attempts') or {}).get(leg['arm'])!r})")
    keys = {}
    for k in p.get("keys") or []:
        key = k.get("key") if isinstance(k, dict) else None
        if not (isinstance(key, list) and len(key) == 2 and key[0] == leg["session"] and isinstance(key[1], str)):
            raise _refusal(f"{AXIS_RECORD[axis]} {leg['session']}: key {key!r} is not [{leg['session']!r}, <id>]")
        if key[1] in keys:
            raise _refusal(f"{AXIS_RECORD[axis]} {leg['session']}: key {key[1]} listed twice")
        keys[key[1]] = (k.get("manifest_sha256") or {}).get(leg["arm"])
    return keys


def _covered(axis, reader, body, b8_a8=None):
    """Every leg file read hashes to the axis record's `inputs` sha (A7: `axes.A7.inputs`, A8: B8-A8 `inputs` under `m76/`)."""
    from bench import p426_verify as V

    table = body.get("inputs") if axis == "A7" else b8_a8.get("inputs")
    if not isinstance(table, dict):
        raise _refusal(f"{AXIS_RECORD[axis]} has no inputs map")
    for rel, sha in sorted(reader.inputs.items()):
        key = rel if axis == "A7" else f"{V.KV_ROOT}/{rel}"
        if table.get(key) != sha:
            raise _refusal(f"source {rel} is not the bytes {AXIS_RECORD[axis]} verified (sha256 {sha[:16]} != "
                           f"{str(table.get(key))[:16]})")


class _Axis:
    """The verified legs of one axis: B8 records, per-leg attempts and keys, the evidence ref, the start-tree / prompt inputs.
    Shared across the members of one export (cached); `begin` / `end` track the dependencies of ONE member (v1.3: each member
    freezes only its own sources, manifests and evidence)."""

    def __init__(self, axis, results_root, rows_root, top, evidence_ref, polyglot_root, universe):
        from bench import p426_verify as V

        self.axis, self.root, self.top, self.ref = axis, Path(results_root), top, evidence_ref
        self.polyglot_root, self.universe = polyglot_root, universe
        b8, self.b8_sha = _committed(top, results_root, "B8.json", "B8.json")
        self.b8_a8 = None
        if axis == "A8":
            self.b8_a8, self.b8_a8_sha = _committed(top, results_root, "B8-A8.json", "B8-A8.json")
            V.check_b8_a8(Path(rows_root), self.b8_a8, self.b8_sha, Path(top))      # repo inputs against --repo (v1.3)
            self.record, self.record_sha = self.b8_a8, self.b8_a8_sha
        else:
            self.record, self.record_sha = b8, self.b8_sha
        self.body, self.pairs = _record_pairs(axis, self.record)
        self.atts, self.keys, self.legs, self.leg_inputs = {}, {}, {}, {}
        self.ctx = dict(root=self.root, prefix=V.KV_REPO_PREFIX, namespace=AXIS_NS[axis])
        self.side_cache, self.side_deps, self.blob_sha = {}, {}, {}
        self._start, self._entry, self.corpus, self.universe_sha256 = {}, {}, None, None
        self.tg2_universe, self.dep = None, None
        if axis == "A7":
            try:
                self.universe_sha256 = _sha(Path(universe).read_bytes())
            except OSError:
                raise _refusal("universe file is missing or unreadable") from None
        else:
            self.tg2_universe = P._committed_input(top, Path(top) / TG2_UNIVERSE_REL, TG2_UNIVERSE_REL, "the tg2 universe")
            self.universe_sha256 = _sha(self.tg2_universe.read_bytes())

    # -- one member's dependencies
    def begin(self):
        self.dep = dict(inputs={}, manifests={}, evidence={})

    def end(self):
        dep, self.dep = self.dep, None
        return dep

    def _use(self, inputs=None, manifests=None, evidence=None):
        if self.dep is None:
            return
        for k, v in (("inputs", inputs), ("manifests", manifests), ("evidence", evidence)):
            if v:
                self.dep[k].update(v)

    def load(self, rel):
        """The verified attempt of the leg `rel` (cached) + its B8 keys {item: manifest sha of the leg's arm}."""
        from bench import p426_verify as V

        if rel not in self.atts:
            leg = _leg(self.axis, rel)
            keys = _bind_leg(self.axis, self.body, self.pairs, leg)
            where = f"{self.axis} {leg['name']}"
            reader = V.Reader(self.root)                # one reader per leg: the leg's own inputs
            if self.axis == "A7":
                att = V._kv_load_attempt(reader, leg["name"], leg["session"], where, namespace=AXIS_NS["A7"])
            else:
                with V.a8_identity(4):
                    att = V._a8_load_attempt(reader, leg["name"], leg["session"], where)
            _covered(self.axis, reader, self.body, self.b8_a8)
            self.atts[rel], self.keys[rel], self.legs[rel], self.leg_inputs[rel] = att, keys, leg, dict(reader.inputs)
        self._use(inputs=self.leg_inputs[rel])
        return self.atts[rel], self.keys[rel]

    def vx_leg(self, session, arm):
        p = self.pairs.get(session) or {}
        name = (p.get("attempts") or {}).get(arm)
        return f"{AXIS_NS[self.axis]}/{name}"

    # -- per-item inputs
    def a8_corpus(self):
        if self.corpus is None:
            self.corpus = P.a8_corpus(self.polyglot_root, None, self.tg2_universe)     # the pin of --repo, explicit
        return self.corpus

    def start(self, rid):
        if rid not in self._start:
            if self.axis == "A7":
                entry = P._load_universe(self.universe).get(rid)
                if not isinstance(entry, dict) or not all(isinstance(entry.get(f), str) for f in ("solution", "test")):
                    raise _refusal(f"universe has no entry (solution / test) for {rid}")
                self._entry[rid], self._start[rid] = entry, P._StartTree(self.polyglot_root, rid, entry)
            else:
                _prompt, entry = P.a8_prompt(self.a8_corpus(), rid)
                self._entry[rid], self._start[rid] = entry, P._a8_start_tree(self.a8_corpus(), rid, entry)
        return self._entry[rid], self._start[rid]

    # -- one side (a leg's final tree of an item): judge-visible response, diff text, judged length, tool calls; evidence
    def side(self, rel, rid):
        key = (rel, rid)
        if key not in self.side_cache:
            att, keys = self.load(rel)
            row = att["rows"].get(rid)
            where = f"{att['name']} {rid}"
            if row is None or row.get("passed") is not True:
                raise _refusal(f"{where}: not a passing row")
            entry, start = self.start(rid)
            tree, missing, events = P._a7_final_tree(self.ctx, att, row, rid, keys.get(rid), self.top, self.ref)
            tools_text = P._a7_tools(events, where)
            if self.axis == "A7":
                diff = P._a7_diff(entry, tree, missing, start, where)
                text, length, response = diff, len(diff), P._a7_response(diff, tools_text)
            else:
                diff, binary = P._a8_diff(entry, tree, missing, start, where)
                shown = (A8_BINARY_HEADER + "".join(f"- {b}\n" for b in binary)) if binary else ""
                response = P._a8_response(diff, binary, tools_text)
                if shown and shown not in response:
                    raise _refusal(f"{where}: the non-UTF-8 entries are not shown as the packet shows them")
                text, length = diff + shown, len(diff) + sum(len(b) for b in binary)     # v1.3: the judge-visible body
            self.side_deps[key] = self._record_evidence(att, row, rid)
            self.side_cache[key] = dict(text=text, length=length, response=response, tools=_tool_total(events, where),
                                        manifest_sha256=keys.get(rid), run=P._run_id(row, rid))
        self._use(**self.side_deps[key])
        return self.side_cache[key]

    def _record_evidence(self, att, row, rid):
        """{manifests: {rel: sha}, evidence: {repo path: sha}} of one side: the final-tree manifest under the results root; the
        objects, events and (A8) export on the evidence ref."""
        from bench import p426_verify as V

        lang, _, item = rid.partition("/")
        stem = f"{AXIS_NS[self.axis]}/{att['name']}/evidence/{P._run_id(row, rid)}/{lang}__{item}"
        mrel = f"{stem}.final_tree/manifest.json"
        mbytes = (self.root / mrel).read_bytes()
        files = json.loads(mbytes.decode("utf-8")).get("files") or {}
        paths = [f"{V.KV_REPO_PREFIX}{stem}.final_tree/objects/{sha}" for sha in sorted(set(files.values()))]
        paths.append(f"{V.KV_REPO_PREFIX}{stem}.events.jsonl")
        if self.axis == "A8":
            paths.append(f"{V.KV_REPO_PREFIX}{stem}.json")
        for p, data in _git_blobs(self.top, self.ref, [p for p in paths if p not in self.blob_sha]).items():
            self.blob_sha[p] = _sha(data)
        return dict(manifests={mrel: _sha(mbytes)}, evidence={p: self.blob_sha[p] for p in paths})

    def bind_manifest(self, rel, rid):
        """An identical item's side: its final-tree manifest read, its sha the row's and the B8 key's (v1.3: verified and bound
        before the item counts 0.5). Returns {leg, run, manifest, manifest_sha256}."""
        att, keys = self.load(rel)
        row = att["rows"].get(rid)
        where = f"{att['name']} {rid}"
        if row is None or row.get("passed") is not True:
            raise _refusal(f"{where}: not a passing row")
        run = P._run_id(row, rid)
        if not re.fullmatch(r"[A-Za-z0-9_\-]+", run):
            raise _refusal(f"{where}: run id {run!r} is not a plain name")
        lang, _, item = rid.partition("/")
        mrel = f"{AXIS_NS[self.axis]}/{att['name']}/evidence/{run}/{lang}__{item}.final_tree/manifest.json"
        try:
            msha = _sha((self.root / mrel).read_bytes())
        except OSError:
            raise _refusal(f"{where}: final-tree manifest is missing") from None
        row_sha = (row.get("final_tree") or {}).get("manifest_sha256")
        if msha != keys.get(rid) or msha != row_sha:
            raise _refusal(f"{where}: final-tree manifest sha256 {msha[:16]} != row {str(row_sha)[:16]} / "
                           f"{AXIS_RECORD[self.axis]} {str(keys.get(rid))[:16]}")
        self._use(manifests={mrel: msha})
        return dict(leg=rel, run=run, manifest=mrel, manifest_sha256=msha)

    def packet(self, ref_rel, test_rel, rid):
        """The V − X members' packet content of one A/A item (`_a7_packet` / `_a8_packet`): reference in the `off` slot, test
        in `on`, each bound to its own leg's B8 key sha."""
        ref_att, ref_keys = self.load(ref_rel)
        test_att, test_keys = self.load(test_rel)
        ctx = dict(self.ctx, by_session={"aa": {"keys": [dict(key=["aa", rid], off_manifest_sha256=ref_keys.get(rid),
                                                               on_manifest_sha256=test_keys.get(rid))]}},
                   atts={"aa": {"off": ref_att, "on": test_att}})
        top_ref = (self.top, self.ref)
        if self.axis == "A7":
            return P._a7_packet(ctx, ("aa", rid), self.polyglot_root, self.universe, top_ref)
        return P._a8_packet(ctx, ("aa", rid), self.a8_corpus(), top_ref)


def _tool_total(events, where):
    n = 0                                           # (`side` ran `_a7_tools` first: a malformed tool_use refused there)
    for line in P._text(events, f"{where} events").split("\n"):
        if line.strip():
            ev = json.loads(line)
            n += int(isinstance(ev, dict) and ev.get("type") == "tool_use")
    return n


# ------------------------------------------------------------------------------------------------------------- leaks
def _leak_terms(ax, m, judged):
    """(literal names, aliases, run ids) a judge must never see for member `m` (v1.3): the member id, both legs' names (with and
    without the attempt suffix), the leg aliases (`x-s2` …) and every run id of the member's judged sides."""
    names = [m["member"]]
    for side in ("ref", "test"):
        name = _leg(m["axis"], m[side])["name"]
        names += [name, name.rsplit(".", 1)[0]]
    aliases = sorted({f"{m['arm']}-{m['ref_session']}", f"{m['arm']}-{m['test_session']}"})
    runs = set()
    for side in ("ref", "test"):
        att, _keys = ax.load(m[side])
        for rid in judged:
            run = P._run_id(att["rows"][rid], rid)
            if len(run) >= 4:
                runs.add(run)
    return names, aliases, sorted(runs)


def aa_leaks(text, names, aliases, runs):
    """The A/A identity hits of a judge-visible text (kinds only, never the matched text)."""
    folded = text.lower()
    hits = set()
    if any(n.lower() in folded for n in names):
        hits.add("member-or-leg-name")
    if any(r.lower() in folded for r in runs):
        hits.add("run-id")
    if any(re.search(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![0-9])", text, re.I) for a in aliases):
        hits.add("leg-alias")
    return sorted(hits)


# --------------------------------------------------------------------------------------------------------- divergence
_TOKEN_RE = re.compile(r"\w+|[^\w\s]")


def tokens(text):
    """The diagnostic tokenisation: word runs (`\\w+`) and single non-space symbols."""
    return _TOKEN_RE.findall(text or "")


def token_edit_distance(a, b):
    """Levenshtein distance over `tokens` (unit insert / delete / substitute) / max(token counts); 0.0 when both are empty."""
    import numpy as np

    ta, tb = tokens(a), tokens(b)
    if not ta and not tb:
        return 0.0
    if not ta or not tb:
        return 1.0
    vocab = {}
    xa = np.array([vocab.setdefault(t, len(vocab)) for t in ta], dtype=np.int64)
    xb = np.array([vocab.setdefault(t, len(vocab)) for t in tb], dtype=np.int64)
    ar = np.arange(len(xb) + 1, dtype=np.int64)
    prev = ar.copy()
    for i in range(1, len(xa) + 1):
        cur = np.empty_like(prev)
        cur[0] = i
        cur[1:] = np.minimum(prev[1:] + 1, prev[:-1] + (xb != xa[i - 1]))
        cur = np.minimum.accumulate(cur - ar) + ar
        prev = cur
    return float(prev[-1]) / max(len(xa), len(xb))


def pair_features(ref_side, test_side):
    """The four divergence features of one judged pair (sides: {text, length, tools})."""
    lr, lt = ref_side["length"], test_side["length"]
    return dict(token_edit_distance=token_edit_distance(ref_side["text"], test_side["text"]),
                abs_log_len_ratio=abs(math.log(lt / lr)) if lr > 0 and lt > 0 else None,
                total_diff_size=lr + lt, tool_count_diff=abs(ref_side["tools"] - test_side["tools"]))


def _summary(rows):
    out = dict(n=len(rows))
    for f in FEATURES:
        vals = [r[f] for r in rows if r.get(f) is not None]
        out[f] = dict(mean=sum(vals) / len(vals), median=statistics.median(vals), n=len(vals)) if vals else None
    return out


def _by_language(rows):
    langs = sorted({r["language"] for r in rows})
    return dict(all=_summary(rows), by_language={lang: _summary([r for r in rows if r["language"] == lang]) for lang in langs})


def _divergence(ax, m, judged):
    """The member's diagnostics: its judged pairs' features beside the V − X pairs' (x vs v of the same session) on the same
    items, in each of the member's two sessions. Descriptive; no trimming."""
    aa_rows = []
    for rid in judged:
        rs, ts = ax.side(m["ref"], rid), ax.side(m["test"], rid)
        aa_rows.append(dict(item=rid, language=rid.split("/", 1)[0], len_ref=rs["length"], len_test=ts["length"],
                            **pair_features(rs, ts)))
    vx_rows, vx_skipped = [], {}
    for session in (m["ref_session"], m["test_session"]):
        x_rel, v_rel = ax.vx_leg(session, "x"), ax.vx_leg(session, "v")
        x_att, x_keys = ax.load(x_rel)
        v_att, v_keys = ax.load(v_rel)
        for rid in judged:
            both = all(P._passed(a, rid) for a in (x_att, v_att)) and rid in x_keys and rid in v_keys
            if not both:
                vx_skipped.setdefault(f"{session}: {EXCLUDED_NOT_BOTH_PASS} or not keyed", []).append(rid)
                continue
            if x_keys[rid] is not None and x_keys[rid] == v_keys[rid]:
                vx_skipped.setdefault(f"{session}: identical", []).append(rid)
                continue
            f = pair_features(ax.side(x_rel, rid), ax.side(v_rel, rid))
            vx_rows.append(dict(item=rid, session=session, language=rid.split("/", 1)[0], **f))
    return dict(member=m["member"], axis=m["axis"], features=list(FEATURES),
                definitions=dict(token_edit_distance="Levenshtein over word / symbol tokens of the two judged diffs / max "
                                 "token count", abs_log_len_ratio="|log(len_test / len_ref)|, len = the packet length "
                                 "(diff characters + non-UTF-8 entries)", total_diff_size="len_ref + len_test (characters)",
                                 tool_count_diff="|tool_use events ref − test|"),
                aa=dict(_by_language(aa_rows), items=aa_rows),
                vx=dict(_by_language(vx_rows), items=vx_rows, sessions=[m["ref_session"], m["test_session"]],
                        skipped={k: sorted(v) for k, v in sorted(vx_skipped.items())}))


# ------------------------------------------------------------------------------------------------------------- export
def _keys(m):
    ref_name, test_name = m["ref"].split("/", 1)[1], m["test"].split("/", 1)[1]
    return f"{AA_MODEL_LABEL}@{ref_name}", f"{AA_MODEL_LABEL}@{test_name}"


def aa_make_pairs(m, items, seed=AA_SEED):
    """`kv_make_pairs` for two runs of one arm: keys `entry@<leg>`, slots balanced per member (seeded on the two run keys)."""
    key_ref, key_test = _keys(m)
    flags = jp._balanced_flags(len(items), jp._sub_rng(seed, key_ref, key_test))
    out = []
    for (item_id, ref_text, test_text), test_first in zip(items, flags):
        (ka, ta), (kb, tb) = ((key_test, test_text), (key_ref, ref_text)) if test_first else ((key_ref, ref_text), (key_test, test_text))
        out.append({"pair_id": f"aa-{item_id}", "anchor_type": None, "item_id": item_id, "a_key": f"{ka}::{item_id}",
                    "b_key": f"{kb}::{item_id}", "a_text": ta, "b_text": tb, "expected": None})
    return out


def vx_judges(results_root, axis):
    """The judge records ({label, family, client, model}, in order) every committed V − X member of `axis` froze."""
    from bench import p426_verify as V
    from bench.p426_plan import stage_ns

    results_root = Path(results_root)
    root = results_root / stage_ns(4, "panel")
    top = V.repo_top(results_root)
    if results_root.resolve() != (Path(top) / M76_REL).resolve():
        raise _refusal(f"the A/A panel's results root is not the committed {M76_REL} of its repository")
    seen = []
    for d in sorted(root.glob(f"{axis}-*")):
        rel = f"{M76_REL}/{root.name}/{d.name}/{P.FROZEN_NAME}"
        path = P._committed_input(top, d / P.FROZEN_NAME, rel, f"V − X member {d.name} {P.FROZEN_NAME}")
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            raise _refusal(f"V − X member {d.name}: FROZEN.json is missing or unreadable") from None
        seen.append([{k: j.get(k) for k in ("label", "family", "client", "model")} for j in doc.get("judges") or []
                     if isinstance(j, dict)])
    if not seen:
        raise _refusal(f"no committed V − X {axis} member under {root.name}/ (the judges are that panel's)")
    if any(s != seen[0] for s in seen):
        raise _refusal(f"the V − X {axis} members froze different judges")
    if sorted((j["label"], j["client"]) for j in seen[0]) != sorted(PREREGISTERED_JUDGES.items()):
        raise _refusal(f"the committed V − X {axis} judges are not the pre-registered pair {sorted(PREREGISTERED_JUDGES)}")
    return seen[0]


def _judges(path, results_root, axis):
    judges, single = P.kv_judges(path, "text")
    if single is not None:
        raise _refusal("judges: the A/A panel uses the V − X panel's two-family pair (no single-family set)")
    got = [{k: j.get(k) for k in ("label", "family", "client", "model")} for j in judges]
    want = vx_judges(results_root, axis)
    def key(js):
        return sorted(json.dumps(j, sort_keys=True) for j in js)
    if key(got) != key(want):
        raise _refusal(f"judges: {[j['label'] for j in got]} are not exactly the V − X {axis} panel's pre-registered pair")
    return want                                     # the V − X record's order (the packet numbering follows it)


def _member_meta(ax, m, judges_rec):
    """(meta, pairs, prompts, divergence, sides, dependencies) of one member — everything verified and derived before a file
    is written; the dependencies are this member's own (sources, manifests, evidence)."""
    ax.begin()
    try:
        return _member_meta_body(ax, m, judges_rec) + (ax.end(),)
    finally:
        ax.dep = None


def _member_meta_body(ax, m, judges_rec):
    ref_att, ref_keys = ax.load(m["ref"])
    test_att, test_keys = ax.load(m["test"])
    if ax.legs[m["ref"]]["arm"] != m["arm"] or ax.legs[m["test"]]["arm"] != m["arm"] or m["ref_session"] == m["test_session"]:
        raise _refusal(f"{m['member']}: the two legs are not two sessions of arm {m['arm']}")
    excluded, identical, judged = {}, [], []
    for rid in sorted(set(ref_keys) | set(test_keys)):
        if rid not in ref_keys or rid not in test_keys:
            excluded.setdefault(EXCLUDED_NOT_KEYED, []).append(rid)
        elif not (P._passed(ref_att, rid) and P._passed(test_att, rid)):
            excluded.setdefault(EXCLUDED_NOT_BOTH_PASS, []).append(rid)
        elif ref_keys[rid] is not None and ref_keys[rid] == test_keys[rid]:
            identical.append(rid)
        else:
            judged.append(rid)
    identical_manifests = {rid: dict(ref=ax.bind_manifest(m["ref"], rid), test=ax.bind_manifest(m["test"], rid))
                           for rid in identical}
    packets = {rid: ax.packet(m["ref"], m["test"], rid) for rid in judged}
    if ax.axis == "A8":
        leaks = P.a8_leak_report(packets)
        if leaks:
            raise _refusal(f"{m['member']}: packet export refused: packet leak (identity visible to a judge) per item: "
                           + "; ".join(f"{i}: {', '.join(p)}" for i, p in sorted(leaks.items())))
    names, aliases, runs = _leak_terms(ax, m, judged)
    leaks = {}
    for rid in judged:
        hits = sorted({h for part in ("task", "off", "on") for h in aa_leaks(packets[rid][part], names, aliases, runs)})
        if hits:
            leaks[rid] = hits
    if leaks:
        raise _refusal(f"{m['member']}: packet export refused: packet leak (A/A run identity visible to a judge) per item: "
                       + "; ".join(f"{i}: {', '.join(p)}" for i, p in sorted(leaks.items())))
    sides = {}
    for rid in judged:
        rs, ts = ax.side(m["ref"], rid), ax.side(m["test"], rid)
        if (packets[rid]["off"], packets[rid]["on"]) != (rs["response"], ts["response"]):
            raise _refusal(f"{m['member']} {rid}: the packet's responses are not the verified ref / test sides (in that order)")
        if (rs["length"], ts["length"]) != (packets[rid]["len_off"], packets[rid]["len_on"]):
            raise _refusal(f"{m['member']} {rid}: the packet lengths != the verified sides' lengths")
        sides[rid] = (rs, ts)
    items = [(rid, sides[rid][0]["response"], sides[rid][1]["response"]) for rid in judged]     # (ref text, test text)
    pairs = aa_make_pairs(m, items)
    key_test = _keys(m)[1]
    src = P.KV_INPUT_SOURCE[ax.axis]
    inputs = {rid: P._input_record(m["member"], rid, packets[rid]["task"], src) for rid in judged}
    meta_items = []
    for p in pairs:
        rid = p["item_id"]
        rs, ts = sides[rid]
        test_a = p["a_key"].startswith(f"{key_test}::")
        if (p["a_text"], p["b_text"]) != ((ts["response"], rs["response"]) if test_a else (rs["response"], ts["response"])):
            raise _refusal(f"{m['member']} {rid}: the pair's slot texts are not its keys' verified sides")
        meta_items.append(dict(item=rid, test_slot="A" if test_a else "B", len_ref=rs["length"], len_test=ts["length"],
                               ref=dict(leg=m["ref"], run=rs["run"], manifest_sha256=rs["manifest_sha256"]),
                               test=dict(leg=m["test"], run=ts["run"], manifest_sha256=ts["manifest_sha256"])))
    divergence = _divergence(ax, m, judged)
    counts_pre = dict(eligible=len(judged) + len(identical), judged=len(judged), identical=len(identical),
                      excluded={k: len(v) for k, v in sorted(excluded.items())})
    divergence["counts"] = counts_pre
    divergence["identical"] = sorted(identical)
    divergence["excluded"] = {k: sorted(v) for k, v in sorted(excluded.items())}
    meta = dict(member=m["member"], axis=m["axis"], arm=m["arm"], ref_leg=m["ref"], test_leg=m["test"],
                ref_session=m["ref_session"], test_session=m["test_session"], pair_keys=dict(zip(("ref", "test"), _keys(m))),
                record=f"st4/{AXIS_RECORD[ax.axis]}", b8_sha256=ax.record_sha, base_b8_sha256=ax.b8_sha,
                evidence_ref=ax.ref, universe_sha256=ax.universe_sha256, seed=AA_SEED, judges=judges_rec,
                identical=sorted(identical), identical_manifests=identical_manifests,
                excluded={k: sorted(v) for k, v in sorted(excluded.items())},
                items=meta_items, inputs={i: inputs[i] for i in sorted(inputs)})
    return meta, pairs, {rid: packets[rid]["task"] for rid in judged}, divergence, sides


def _check_rendered(out, m, pairs, prompts, sides):
    """Before freezing: every written packet is exactly the protocol's rendering of its item's verified sides in the slot and
    order the manifest gives (the ordered response bodies are the sources', not only the bound shas)."""
    system = P.RUBRICS[AA_RUBRIC]
    key_test = _keys(m)[1]
    by_item = {p["item_id"]: p for p in pairs}
    for r in P._read_manifest(out):
        rid = r.get("item_id")
        if rid not in sides or rid not in by_item:
            raise _refusal(f"{m['member']}: manifest packet {r.get('pkt')!r} names no judged item")
        rs, ts = sides[rid]
        test_a = str(r.get("a_key")).startswith(f"{key_test}::")
        a, b = (ts["response"], rs["response"]) if test_a else (rs["response"], ts["response"])
        first, second = (a, b) if r.get("order") == "AB" else (b, a)
        want = jp.build_packet_markdown(system, jp.build_user_prompt(prompts[rid], first, second), r["pkt"])
        if (out / r["path"]).read_text(encoding="utf-8") != want:
            raise _refusal(f"{m['member']} {rid}: packet {r['pkt']} is not the rendering of its verified sides")


def _freeze(out, meta, sources, evidence, divergence_sha):
    rows = P._read_manifest(out)
    files = {rel: P._sha(out / rel) for rel in P._kv_frozen_set(out, rows)}
    items = meta["items"]
    counts = dict(items=len(items), packet_files=len(rows), planned_verdicts=len(items) * len(meta["judges"]) * len(jp.ORDERS),
                  identical=len(meta["identical"]), eligible=len(items) + len(meta["identical"]),
                  excluded={k: len(v) for k, v in meta["excluded"].items()}, sources=len(sources), evidence=len(evidence))
    doc = dict(meta, version=AA_VERSION, lever="kv", stage=4, build="s4", rubric=AA_RUBRIC, rubric_sha256=P.rubric_sha(AA_RUBRIC),
               single_family=None, sources=dict(sorted(sources.items())), evidence=dict(sorted(evidence.items())),
               divergence_sha256=divergence_sha, files=files, counts=counts)
    (out / P.FROZEN_NAME).write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def aa_export(members, results_root, rows_root, repo, evidence_ref, polyglot_root, universe, judges_path, out_dir):
    """Freeze every named member under `<out_dir>/<member>/` (all built as `.<member>.partial`, renamed only when every member
    verified; any refusal leaves nothing). Returns {member: FROZEN}."""
    from bench import p426_verify as V

    names = list(members or [])
    if not names:
        raise _refusal("export needs at least one --member")
    if len(set(names)) != len(names):
        raise _refusal("a --member is named twice")
    table = [_member(n) for n in names]
    top = V.repo_top(repo)
    results_root = Path(results_root)
    if results_root.resolve() != (top / "benchmark" / "results" / "m76").resolve():
        raise _refusal("--results-root must be the committed benchmark/results/m76 of --repo")
    if (Path(rows_root) / V.KV_ROOT).resolve() != results_root.resolve():
        raise _refusal("--rows-root must be the parent of --results-root")
    out = Path(out_dir)
    if out.resolve() != (results_root / AA_PANEL_NS).resolve():
        raise _refusal(f"--out must be {AA_PANEL_NS}/ below --results-root")
    for m in table:
        if (out / m["member"]).exists() or (out / f".{m['member']}.partial").exists():
            raise _refusal(f"{m['member']} exists (or a partial export): members are exported once into a fresh directory")
    universe = P._committed_input(top, universe, P.UNIVERSE_REL, "--universe")
    ref = V.resolve_commit(top, evidence_ref, "--evidence-ref")
    axes, built = {}, []
    for m in table:
        if m["axis"] not in axes:
            axes[m["axis"]] = _Axis(m["axis"], results_root, rows_root, top, ref, polyglot_root, universe)
        ax = axes[m["axis"]]
        judges = _judges(judges_path, results_root, m["axis"])
        built.append((m, *_member_meta(ax, m, judges)))
    made_root = not out.exists()
    partials = []
    try:
        out.mkdir(exist_ok=True)
        for m, meta, pairs, prompts, divergence, sides, dep in built:
            partial = out / f".{m['member']}.partial"
            partial.mkdir()
            partials.append(partial)
            P._kv_write_packets(pairs, [j["label"] for j in meta["judges"]], prompts, partial, AA_RUBRIC)
            _check_rendered(partial, m, pairs, prompts, sides)
            dtext = json.dumps(divergence, sort_keys=True, indent=1) + "\n"
            (partial / DIVERGENCE_NAME).write_text(dtext, encoding="utf-8")
            sources = dict(dep["inputs"])
            sources.update(dep["manifests"])
            _freeze(partial, meta, sources, dep["evidence"], _sha(dtext.encode("utf-8")))
        docs = {m["member"]: _check_frozen_dir(partial, m["member"], deep=True)
                for (m, *_rest), partial in zip(built, partials)}
        for (m, *_rest), partial in zip(built, partials):
            os.rename(partial, out / m["member"])
    except BaseException:
        for partial in partials:
            if partial.exists():
                shutil.rmtree(partial)
        if made_root and out.exists() and not any(out.iterdir()):
            out.rmdir()
        raise
    return docs


# -------------------------------------------------------------------------------------------------------- verification
def _check_manifest(doc, rows, m):
    def bad(msg):
        return _refusal(f"panel {m['member']}: {P.FROZEN_NAME} and manifest.jsonl disagree: {msg}")

    labels = [j["label"] for j in doc["judges"]]
    key_ref, key_test = _keys(m)
    if doc.get("pair_keys") != {"ref": key_ref, "test": key_test}:
        raise bad("pair_keys are not the member's two legs")
    meta = {}
    for it in doc.get("items") or []:
        if not (isinstance(it, dict) and isinstance(it.get("item"), str) and it.get("test_slot") in ("A", "B")
                and all(isinstance(it.get(f), int) and not isinstance(it.get(f), bool) and it[f] > 0 for f in ("len_ref", "len_test"))):
            raise bad(f"item {it!r} is malformed")
        for side, leg in (("ref", m["ref"]), ("test", m["test"])):
            s = it.get(side)
            if not (isinstance(s, dict) and s.get("leg") == leg and isinstance(s.get("run"), str)
                    and re.fullmatch(r"[0-9a-f]{64}", str(s.get("manifest_sha256")))):
                raise bad(f"item {it['item']}: its {side} side is not bound to the leg {leg}")
        if it["item"] in meta:
            raise bad(f"item {it['item']} is listed twice")
        meta[it["item"]] = it
    if set(doc.get("identical") or []) & set(meta) or any(set(v) & set(meta) for v in (doc.get("excluded") or {}).values()):
        raise bad("a judged item is also listed identical / excluded")
    im = doc.get("identical_manifests")
    if not isinstance(im, dict) or set(im) != set(doc.get("identical") or []):
        raise bad("identical_manifests does not bind exactly the identical items")
    for rid, rec in im.items():
        for side, leg in (("ref", m["ref"]), ("test", m["test"])):
            s = rec.get(side) if isinstance(rec, dict) else None
            if not (isinstance(s, dict) and s.get("leg") == leg and isinstance(s.get("manifest"), str)
                    and re.fullmatch(r"[0-9a-f]{64}", str(s.get("manifest_sha256")))):
                raise bad(f"identical item {rid}: its {side} manifest is not bound to the leg {leg}")
        if rec["ref"]["manifest_sha256"] != rec["test"]["manifest_sha256"]:
            raise bad(f"identical item {rid}: the two final-tree manifests differ")
    seen, pkts = {}, set()
    for r in rows:
        item = r.get("item_id")
        if item not in meta or r.get("judge") not in labels or r.get("order") not in jp.ORDERS:
            raise bad(f"manifest row {r.get('pkt')!r}: item / judge / order")
        pkt = r.get("pkt")
        if not (isinstance(pkt, str) and re.fullmatch(r"p\d+", pkt)) or pkt in pkts:
            raise bad(f"manifest packet id {pkt!r} is malformed or repeated")
        pkts.add(pkt)
        if not (isinstance(r.get("path"), str) and re.fullmatch(re.escape(r["judge"]) + r"/batch\d{2}/" + pkt + r"\.md", r["path"])):
            raise bad(f"manifest packet {pkt}: path {r.get('path')!r}")
        if r.get("prompt_sha") != doc["rubric_sha256"]:
            raise bad(f"manifest packet {pkt}: prompt_sha != the frozen rubric sha")
        kt, kr = f"{key_test}::{item}", f"{key_ref}::{item}"
        want = (kt, kr) if meta[item]["test_slot"] == "A" else (kr, kt)
        if (r.get("a_key"), r.get("b_key")) != want or r.get("pair_id") != f"aa-{item}":
            raise bad(f"manifest packet {pkt}: its two sides are not the member's legs on item {item} (slot {meta[item]['test_slot']})")
        slot = (r["judge"], r["order"])
        if slot in seen.setdefault(item, set()):
            raise bad(f"item {item}: judge x order {slot} is listed twice")
        seen[item].add(slot)
    need = {(j, o) for j in labels for o in jp.ORDERS}
    for item in meta:
        if seen.get(item, set()) != need:
            raise bad(f"item {item}: manifest judge x order slots != every frozen judge x both orders")
    counts = doc.get("counts") if isinstance(doc.get("counts"), dict) else {}
    if counts.get("items") != len(meta) or counts.get("packet_files") != len(rows) or counts.get("planned_verdicts") != len(rows):
        raise bad("counts (items / packet files / planned verdicts) != the manifest")


def _check_frozen_dir(out, name, deep=True):
    """An A/A member's FROZEN.json: the member is the table's (legs, arm, axis), the frozen set unchanged and exactly README +
    manifest + packets, the manifest's sides the member's legs, the inputs, divergence.json; `deep` re-verifies every source row
    (sha), the B8 record(s), every evidence blob at the frozen evidence ref and each side's manifest sha against B8."""
    m = _member(name)
    out = Path(out)
    try:
        doc = json.loads((out / P.FROZEN_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} is missing or unreadable") from None
    if not isinstance(doc, dict):
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} is not an object")
    want = dict(version=AA_VERSION, lever="kv", stage=4, member=name, axis=m["axis"], arm=m["arm"], ref_leg=m["ref"],
                test_leg=m["test"], ref_session=m["ref_session"], test_session=m["test_session"], rubric=AA_RUBRIC,
                rubric_sha256=P.rubric_sha(AA_RUBRIC), record=f"st4/{AXIS_RECORD[m['axis']]}", seed=AA_SEED)
    wrong = sorted(k for k, v in want.items() if doc.get(k) != v)
    if wrong:
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} is not this member's record ({wrong})")
    judges = doc.get("judges")
    if not (isinstance(judges, list) and len(judges) == 2 and all(isinstance(j, dict) and all(
            isinstance(j.get(k), str) and j.get(k) for k in ("label", "family", "client", "model")) for j in judges)
            and len({j["family"] for j in judges}) == 2 and len({j["label"] for j in judges}) == 2):
        raise _refusal(f"panel {name}: judges are not two {{label, family, client, model}} of two families")
    want_judges = vx_judges(out.resolve().parent.parent, m["axis"])
    if [{k: j.get(k) for k in ("label", "family", "client", "model")} for j in judges] != want_judges:
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} judges are not the pre-registered V − X {m['axis']} pair (as committed)")
    files = doc.get("files")
    if not isinstance(files, dict) or "manifest.jsonl" not in files:
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} lists no frozen files / manifest")
    for rel, sha in sorted(files.items()):
        P._safe_rel(rel, "panel frozen file")
        if not (out / rel).is_file():
            raise _refusal(f"panel {name}: frozen file {rel} is missing")
        if P._sha(out / rel) != sha:
            raise _refusal(f"panel {name}: frozen file {rel} changed")
    rows = P._read_manifest(out)
    if sorted(files) != P._kv_frozen_set(out, rows):
        raise _refusal(f"panel {name}: the frozen file set != README + manifest + the manifest packets")
    _check_manifest(doc, rows, m)
    P._kv_check_inputs(doc, rows, out, name)
    try:
        dsha = P._sha(out / DIVERGENCE_NAME)
    except OSError:
        raise _refusal(f"panel {name}: {DIVERGENCE_NAME} is missing") from None
    if dsha != doc.get("divergence_sha256"):
        raise _refusal(f"panel {name}: {DIVERGENCE_NAME} changed")
    try:
        div_rows = json.loads((out / DIVERGENCE_NAME).read_text(encoding="utf-8"))["aa"]["items"]
        div_len = {r["item"]: (r["len_ref"], r["len_test"]) for r in div_rows}
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError):
        raise _refusal(f"panel {name}: {DIVERGENCE_NAME} has no per-item lengths") from None
    if div_len != {it["item"]: (it["len_ref"], it["len_test"]) for it in doc["items"]}:
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} item lengths != the export's ({DIVERGENCE_NAME})")
    if deep:
        _check_sources(out, doc, m)
    return doc


def _check_sources(out, doc, m):
    """Every frozen source file under the results root and every evidence blob re-hash to FROZEN; the B8 record(s) are the
    frozen bytes; each judged side's manifest sha is the B8 key sha of (its leg's session, item, arm)."""
    from bench import p426_verify as V

    name = m["member"]
    results_root = out.resolve().parent.parent
    sources, evidence = doc.get("sources"), doc.get("evidence")
    if not (isinstance(sources, dict) and sources and isinstance(evidence, dict) and (evidence or not doc["items"])):
        raise _refusal(f"panel {name}: {P.FROZEN_NAME} binds no sources / evidence")
    for rel, sha in sorted(sources.items()):
        P._safe_rel(rel, f"panel {name} source")
        try:
            got = _sha((results_root / rel).read_bytes())
        except OSError:
            raise _refusal(f"panel {name}: source {rel} is missing") from None
        if got != sha:
            raise _refusal(f"panel {name}: source {rel} changed (sha256 {got[:16]} != frozen {str(sha)[:16]})")
    recs = {}
    for fname, key in ((AXIS_RECORD[m["axis"]], "b8_sha256"), ("B8.json", "base_b8_sha256")):
        try:
            data = (results_root / "st4" / fname).read_bytes()
        except OSError:
            raise _refusal(f"panel {name}: st4/{fname} is missing") from None
        if _sha(data) != doc.get(key):
            raise _refusal(f"panel {name}: st4/{fname} is not the record {P.FROZEN_NAME} is bound to")
        recs[fname] = json.loads(data.decode("utf-8"))
    top = V.repo_top(results_root)
    ref = V.resolve_commit(top, doc.get("evidence_ref"), "evidence_ref")
    for p, data in _git_blobs(top, ref, sorted(evidence)).items():
        if _sha(data) != evidence[p]:
            raise _refusal(f"panel {name}: evidence {p} changed at {ref[:12]}")
    body, pairs = _record_pairs(m["axis"], recs[AXIS_RECORD[m["axis"]]])
    legs = {}
    for side in ("ref", "test"):
        leg = _leg(m["axis"], m[side])
        legs[side] = _bind_leg(m["axis"], body, pairs, leg)
    for it in doc["items"]:
        for side in ("ref", "test"):
            if legs[side].get(it["item"]) != it[side]["manifest_sha256"]:
                raise _refusal(f"panel {name}: item {it['item']} {side} manifest sha != {AXIS_RECORD[m['axis']]}'s key of "
                               f"{m[side]}")
    for rid, rec in sorted((doc.get("identical_manifests") or {}).items()):
        for side in ("ref", "test"):
            s = rec[side]
            if sources.get(s["manifest"]) != s["manifest_sha256"] or legs[side].get(rid) != s["manifest_sha256"]:
                raise _refusal(f"panel {name}: identical item {rid} {side} manifest is not the frozen bytes / "
                               f"{AXIS_RECORD[m['axis']]}'s key of {m[side]}")


def aa_check_frozen(member_dir):
    """`_check_frozen_dir` (deep) of a member directory `<panel.aa>/<member>`; returns FROZEN."""
    d = Path(member_dir)
    if d.resolve().parent.name != AA_PANEL_NS:
        raise _refusal(f"{d.name}: an A/A member lives under {AA_PANEL_NS}/")
    return _check_frozen_dir(d, d.name, deep=True)


def _judge_ws_root():
    """`$STACK_WORKDIR/judge-ws`: where judge-facing packet copies live under an opaque name (never the member, arm, session
    or run); a missing redirection refuses."""
    w = os.environ.get("STACK_WORKDIR")
    if not w:
        raise _refusal("STACK_WORKDIR is not set: the judges' opaque packet workspaces live under it")
    return Path(w) / JUDGE_WS


def _opaque(*parts):
    return hashlib.sha256(":".join(parts).encode("utf-8")).hexdigest()[:20]


def _opaque_runner(frozen_sha, label, runner):
    """`runner` for `run_cursor_judge`: each judge call's `--workspace` becomes a fresh opaque directory holding a byte-identical
    copy of that one packet, removed after the call; every other call (`--version`) passes through."""
    root = _judge_ws_root()

    def run(cmd, **kw):
        if "--workspace" not in cmd:
            return runner(cmd, **kw)
        i = cmd.index("--workspace")
        found = re.search(r"file (p\d+)\.md", str(cmd[-1]))
        if not found:
            raise _refusal("cursor: the judge prompt names no packet")
        src = Path(cmd[i + 1]) / f"{found.group(1)}.md"
        ws = root / _opaque(frozen_sha, label, found.group(1))
        if ws.exists():
            shutil.rmtree(ws)
        ws.mkdir(parents=True)
        try:
            shutil.copyfile(src, ws / src.name)
            if P._sha(ws / src.name) != P._sha(src):
                raise _refusal(f"cursor: the opaque copy of {src.name} differs from the packet")
            return runner([*cmd[:i + 1], str(ws), *cmd[i + 2:]], **kw)
        finally:
            shutil.rmtree(ws, ignore_errors=True)
    return run


def aa_cursor(member_dir, label, runner=subprocess.run):
    out = Path(member_dir)
    judge = P.frozen_judge(aa_check_frozen(out), label)
    if judge.get("client") != "cursor-agent":
        raise _refusal(f"judge {label!r} is not a cursor-agent judge")
    fsha = P._sha(out / P.FROZEN_NAME)
    return P.run_cursor_judge(out.resolve(), judge, runner=_opaque_runner(fsha, label, runner), frozen_sha=fsha)


def _claude_judge(out, label):
    frozen = aa_check_frozen(out)
    judge = P.frozen_judge(frozen, label)
    if judge.get("client") != P.CLAUDE_JUDGE_CLIENT:
        raise _refusal(f"judge {label!r} is not the {P.CLAUDE_JUDGE_CLIENT} judge")
    return frozen, P._sha(out / P.FROZEN_NAME)


def aa_stage(member_dir, label):
    """Copy the Claude judge's open packets (no verdict, no failed marker) to `$STACK_WORKDIR/judge-ws/<opaque>/batchNN/pNNN.md`
    for the blind-judge agent (its bare verdicts go beside each copy); `seal` collects them. Returns {workspace, packets}."""
    out = Path(member_dir)
    _frozen, fsha = _claude_judge(out, label)
    ws = _judge_ws_root() / _opaque(fsha, label)
    if ws.exists():
        raise _refusal(f"the judge workspace of {label!r} is already staged (seal collects and removes it)")
    copies = []
    for r in P._read_manifest(out):
        if r["judge"] != label:
            continue
        packet = out / r["path"]
        if packet.with_name(f"{r['pkt']}.verdict.json").exists() or packet.with_name(f"{r['pkt']}.failed.txt").exists():
            continue
        copies.append((packet, ws / Path(r["path"]).relative_to(label)))
    try:
        for src, dst in copies:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    except BaseException:
        shutil.rmtree(ws, ignore_errors=True)
        raise
    return dict(workspace=str(ws), packets=len(copies))


def _is_sealed(raw):
    """`_seal_frozen`'s test: a sealed verdict is a JSON object carrying `packet_sha`; anything else is bare."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    return isinstance(doc, dict) and "packet_sha" in doc


def _collect_staged(out, fsha, label):
    """The blind-judge's bare verdicts from the staged workspace (if any) into the member directory. Every staged verdict's
    packet copy must still be its packet's bytes; every bare verdict of `label` in the member directory (a packet without a
    failed marker) must be a byte-identical copy of the staged verdict of the same packet (blinding: only verdicts written on
    the opaque copies are admitted). All checked before any copy. Returns the workspace (None if not staged); the caller
    removes it only after the seal succeeds, so a refused or failed seal can be retried."""
    ws = _judge_ws_root() / _opaque(fsha, label) if os.environ.get("STACK_WORKDIR") else None
    if ws is not None and not ws.is_dir():
        ws = None
    rows = [r for r in P._read_manifest(out) if r["judge"] == label]
    paths = {r["path"] for r in rows}
    staged_bytes = {}
    if ws is not None:
        for v in sorted(ws.glob("batch*/p*.verdict.json")):
            pkt = v.name[:-len(".verdict.json")]
            rel = f"{label}/{v.parent.name}/{pkt}.md"
            staged, real = v.with_name(f"{pkt}.md"), out / rel
            if rel not in paths or not staged.is_file() or P._sha(staged) != P._sha(real):
                raise _refusal(f"seal: staged verdict {v.parent.name}/{v.name} is not bound to an unchanged packet of {label!r}")
            staged_bytes[rel] = v.read_bytes()
    todo = []
    for r in rows:
        packet = out / r["path"]
        dest = packet.with_name(f"{r['pkt']}.verdict.json")
        if packet.with_name(f"{r['pkt']}.failed.txt").exists():
            continue
        want = staged_bytes.get(r["path"])
        if dest.exists():
            raw = dest.read_bytes()
            if _is_sealed(raw):
                continue
            if want is None:
                raise _refusal(f"seal: bare verdict {r['path']} of {label!r} was not written on the staged opaque copy "
                               f"(run `stage` and judge the copies under {JUDGE_WS}/)")
            if raw != want:
                raise _refusal(f"seal: bare verdict {r['path']} of {label!r} differs from the staged verdict of that packet")
            continue
        if want is not None:
            todo.append((want, dest))
    for data, dest in todo:
        dest.write_bytes(data)
    return ws


def aa_seal(member_dir, label, client_version):
    out = Path(member_dir)
    frozen, fsha = _claude_judge(out, label)
    ws = _collect_staged(out, fsha, label)
    res = P._seal_frozen(out, frozen, label, client_version)
    if ws is not None:
        shutil.rmtree(ws)
    return res


# ------------------------------------------------------------------------------------------------------------- readout
def _verdict_score(r, test_key):
    """Test 1 / tie 0.5 / reference 0 of one verdict (choices in the SHOWN order)."""
    if r["choice"] == "tie":
        return 0.5
    shown = (r["a_key"], r["b_key"]) if r["order"] == "AB" else (r["b_key"], r["a_key"])
    return 1.0 if (shown[0] if r["choice"] == "A" else shown[1]).startswith(f"{test_key}::") else 0.0


def _la(rows, meta, test_key, n_boot=AA_N_BOOT, seed=AA_SEED):
    """`length_adjusted` on the judged verdicts, data filtered as the V − X members' (both lengths > 0)."""
    data = [dict(item=r["item_id"], score=_verdict_score(r, test_key),
                 log_len_ratio=math.log(meta[r["item_id"]]["len_test"] / meta[r["item_id"]]["len_ref"])) for r in rows
            if meta[r["item_id"]]["len_ref"] > 0 and meta[r["item_id"]]["len_test"] > 0]
    if not data:
        return None
    res = P.length_adjusted(data, n_boot=n_boot, seed=seed)
    return dict(res, ci=list(res["ci"]))


def aa_member_readout(member_dir, n_boot=AA_N_BOOT):
    """One complete, verified member: counts, length-adjusted test share (+ interval, slope), inclusive mean, per-judge shares,
    per-verdict judge agreement, same-slot picks per judge. Incomplete (any packet x judge not admitted) refuses."""
    d = Path(member_dir)
    frozen = aa_check_frozen(d)
    rows, report = P._ingest_frozen(d, frozen)
    labels = [j["label"] for j in frozen["judges"]]
    admitted, excluded = P.admit(rows, labels)
    planned = len(P._read_manifest(d))
    n_admitted = sum(len(v) for v in admitted.values())
    meta = {it["item"]: it for it in frozen["items"]}
    if any(report.values()) or excluded or n_admitted != planned or set(admitted) != set(meta):
        raise _refusal(f"panel {d.name}: not complete (every packet x judge sealed): report {report}, excluded "
                       f"{ {k: len(v) for k, v in excluded.items()} }, admitted {n_admitted} / {planned}")
    test_key = frozen["pair_keys"]["test"]
    flat = [r for it in sorted(admitted) for r in admitted[it]]
    item_score = {it: sum(_verdict_score(r, test_key) for r in admitted[it]) / len(admitted[it]) for it in admitted}
    identical = frozen.get("identical") or []
    vector = [item_score[it] - 0.5 for it in sorted(admitted)] + [0.0] * len(identical)
    la = _la(flat, meta, test_key, n_boot)
    per_judge, position = {}, {}
    for lab in labels:
        jr = [r for r in flat if r["judge"] == lab]
        per_judge[lab] = dict(raw=(sum(_verdict_score(r, test_key) for r in jr) / len(jr)) if jr else None,
                              length_adjusted=_la(jr, meta, test_key, n_boot), verdicts=len(jr))
        by_item = {}
        for r in jr:
            by_item.setdefault(r["item_id"], {})[r["order"]] = r["choice"]
        decisive = [c for r in jr for c in (r["choice"],) if c in ("A", "B")]
        both = [v for v in by_item.values() if v.get("AB") in ("A", "B") and v.get("BA") in ("A", "B")]
        same = sum(1 for v in both if v["AB"] == v["BA"])
        position[lab] = dict(items_decisive_both_orders=len(both), same_slot=same,
                             same_slot_rate=same / len(both) if both else None, decisive=len(decisive),
                             first_shown_rate=(sum(1 for c in decisive if c == "A") / len(decisive)) if decisive else None)
    agree = total = 0
    for it in sorted(admitted):
        for o in jp.ORDERS:
            s = [_verdict_score(r, test_key) for r in admitted[it] if r["order"] == o]
            if len(s) == 2:
                total += 1
                agree += int(s[0] == s[1])
    return dict(member=d.name, axis=frozen["axis"], arm=frozen["arm"], ref_leg=frozen["ref_leg"], test_leg=frozen["test_leg"],
                frozen_sha256=P._sha(d / P.FROZEN_NAME), counts=dict(frozen["counts"], judged=len(admitted)),
                excluded={k: list(v) for k, v in (frozen.get("excluded") or {}).items()},
                length_adjusted=la, test_share=la["adjusted"] if la else None, length_slope=la["gamma"] if la else None,
                inclusive_mean=(0.5 + sum(vector) / len(vector)) if vector else None, per_judge=per_judge,
                agreement=dict(pairs=total, agree=agree, rate=agree / total if total else None), position=position,
                b8_sha256=frozen["b8_sha256"], base_b8_sha256=frozen["base_b8_sha256"])


def _panel_root(panel_dir):
    """(results root, repo top) of `--panel`, which must be `<repo>/benchmark/results/m76/panel.aa`."""
    from bench import p426_verify as V

    panel = Path(panel_dir).resolve()
    if panel.name != AA_PANEL_NS:
        raise _refusal(f"--panel must be the {AA_PANEL_NS}/ directory")
    top = V.repo_top(panel.parent)
    if panel.parent != (Path(top) / M76_REL).resolve():
        raise _refusal(f"--panel must be {M76_REL}/{AA_PANEL_NS} of its repository")
    return panel.parent, top


def _vx_signals(path, top):
    """(header, {axis: {member: share}}, sha256): the bytes must be the committed `st4/SIGNALS.json` (HEAD of the panel's
    repository); the shares are exactly the pre-registered V − X members' (`VX_MEMBERS`)."""
    from bench import p426_verify as V

    try:
        data = Path(path).read_bytes()
        doc = json.loads(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise _refusal("--vx-signals is missing or unreadable") from None
    if data != V.git_bytes(top, ["show", f"HEAD:{SIGNALS_REL}"], f"the committed {SIGNALS_REL}"):
        raise _refusal(f"--vx-signals is not the bytes of the committed {SIGNALS_REL}")
    head = doc.get("header") if isinstance(doc, dict) else None
    if not isinstance(head, dict) or head.get("lever") != "kv" or head.get("stage") != 4 or list(head.get("pair") or ()) != list(VX_PAIR):
        raise _refusal("--vx-signals is not the stage-4 V − X SIGNALS.json")
    members = ((doc.get("panel") or {}).get("members")) or {}
    shares = {}
    for axis in AXES:
        want = [k for k in VX_MEMBERS if k.startswith(f"{axis}-")]
        got = sorted(k for k in members if str(k).startswith(f"{axis}-"))
        if got != sorted(want):
            raise _refusal(f"--vx-signals V − X {axis} members {got} are not exactly the pre-registered {want}")
        vals = {k: ((members[k] if isinstance(members[k], dict) else {}).get("length_adjusted") or {}).get("adjusted")
                for k in want}
        if not all(_share_ok(s) for s in vals.values()):
            raise _refusal(f"--vx-signals has no length-adjusted share for every V − X {axis} member")
        shares[axis] = vals
    return head, shares, _sha(data)


def aa_readout(panel_dir, vx_signals, n_boot=AA_N_BOOT):
    """AA.json content: every pre-registered member complete and verified; per member the judged readout and its export
    diagnostics; per axis the rule (`aa_rule`) on the length-adjusted shares (an axis with a member that has no judged pair:
    "cannot be computed under the rule")."""
    panel = Path(panel_dir)
    _root, top = _panel_root(panel)
    head, vx, vx_sha = _vx_signals(vx_signals, top)
    members, divergence = {}, {}
    for m in aa_members():
        d = panel / m["member"]
        if not d.is_dir():
            raise _refusal(f"member {m['member']} is missing under {AA_PANEL_NS}/ (every pre-registered member is read)")
        rec = aa_member_readout(d, n_boot)
        want = head.get("b8_sha256") if m["axis"] == "A7" else head.get("b8_a8_sha256")
        if rec["b8_sha256"] != want or rec["base_b8_sha256"] != head.get("b8_sha256"):
            raise _refusal(f"{m['member']}: bound to another B8 record than --vx-signals")
        members[m["member"]] = rec
        divergence[m["member"]] = json.loads((d / DIVERGENCE_NAME).read_text(encoding="utf-8"))
    axes = {}
    for axis in AXES:
        aa_shares = {k: r["test_share"] for k, r in members.items() if r["axis"] == axis}
        unjudged = sorted(k for k, v in aa_shares.items() if v is None)
        if unjudged:
            lean, drift, excess = float(_lean(list(vx[axis].values()))), None, None
            label = (f"the V − X lean on {axis} vs the same-arm drift cannot be computed under the rule (no judged pair: "
                     f"{', '.join(unjudged)})")
        else:
            lean, drift, excess, label = aa_rule(axis, list(vx[axis].values()), list(aa_shares.values()))
        axes[axis] = dict(vx_shares=vx[axis], vx_mean=sum(vx[axis].values()) / len(vx[axis]), lean=lean,
                          aa_shares=aa_shares, drift=drift, excess=excess, label=label)
    return dict(generator="bench.m76_aa_panel", version=AA_VERSION, seed=AA_SEED, n_boot=n_boot,
                note=("Descriptive only: calibrates the V − X panel reading; changes no pick, certification or "
                      "pre-registered readout. Never a p-value or an equivalence claim: the members share items, seed blocks "
                      "and judges (no independence)."),
                vx_signals=dict(sha256=vx_sha, b8_sha256=head.get("b8_sha256"), b8_a8_sha256=head.get("b8_a8_sha256")),
                members=members, axes=axes, divergence=divergence)


def _f(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


def _pp(v):
    return "—" if v is None else f"{100 * v:+.1f} pp"


def aa_markdown(doc):
    lines = ["# W1 — the A/A null panel (generated by `bench.m76_aa_panel readout`; never hand-edited)", "", doc["note"], "",
             "## Rule (per axis, length-adjusted shares)", "",
             "| axis | V − X shares | lean (0.5 − mean) | A/A shares | drift (mean abs(share − 0.5)) | excess | reading |",
             "|---|---|---|---|---|---|---|"]
    for axis, a in doc["axes"].items():
        lines.append(f"| {axis} | {', '.join(f'{k} {_f(v)}' for k, v in a['vx_shares'].items())} | {_pp(a['lean'])} | "
                     f"{', '.join(f'{k} {_f(v)}' for k, v in a['aa_shares'].items())} | {_pp(a['drift'])} | {_pp(a['excess'])} | "
                     f"**{a['label']}** |")
    lines += ["", "## Members", "",
              "| member | eligible | judged | identical | excluded | test share (95 % CI) | inclusive mean | length slope | "
              "per judge (adjusted) | judge agreement | same-slot picks per judge |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in doc["members"].items():
        c, la = r["counts"], r["length_adjusted"] or {}
        ci = la.get("ci") or [None, None]
        pj = "; ".join(f"{k} {_f((v['length_adjusted'] or {}).get('adjusted'))}" for k, v in r["per_judge"].items())
        pos = "; ".join(f"{k} {v['same_slot']}/{v['items_decisive_both_orders']}" for k, v in r["position"].items())
        ex = ", ".join(f"{k} {v}" for k, v in (c.get("excluded") or {}).items()) or "0"
        lines.append(f"| {name} | {c.get('eligible')} | {c.get('judged')} | {c.get('identical')} | {ex} | {_f(r['test_share'])} "
                     f"({_f(ci[0])}–{_f(ci[1])}) | {_f(r['inclusive_mean'])} | {_f(r['length_slope'], 2)} | {pj} | "
                     f"{r['agreement']['agree']}/{r['agreement']['pairs']} | {pos} |")
    lines += ["", "## Divergence of the judged pairs (export diagnostics; A/A beside V − X on the same items and sessions)", "",
              "| member | language | n A/A | n V − X | " + " | ".join(f"{f} A/A / V − X (mean)" for f in FEATURES) + " |",
              "|---|---|---|---|" + "---|" * len(FEATURES)]
    for name, dv in doc["divergence"].items():
        langs = ["all"] + sorted(set(dv["aa"]["by_language"]) | set(dv["vx"]["by_language"]))
        for lang in langs:
            a = dv["aa"]["all"] if lang == "all" else dv["aa"]["by_language"].get(lang)
            v = dv["vx"]["all"] if lang == "all" else dv["vx"]["by_language"].get(lang)
            cells = []
            for f in FEATURES:
                fa = ((a or {}).get(f) or {}).get("mean")
                fv = ((v or {}).get(f) or {}).get("mean")
                nd = 0 if f in ("total_diff_size",) else 3
                cells.append(f"{_f(fa, nd)} / {_f(fv, nd)}")
            lines.append(f"| {name} | {lang} | {(a or {}).get('n', 0)} | {(v or {}).get('n', 0)} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def aa_write_readout(doc, panel_dir, out_json, out_md):
    """Write AA.json / AA.md only to `<results root>/aa/` (the `--panel`'s results root; v1.3): the two destinations are the
    canonical pair, `aa/` is created after verification, both are staged before either replaces its target."""
    results_root, _top = _panel_root(panel_dir)
    dest = results_root / AA_READOUT_NS
    for p, want, flag in ((out_json, READOUT_NAMES[0], "--out-json"), (out_md, READOUT_NAMES[1], "--out-md")):
        if Path(p).resolve(strict=False) != dest / want:
            raise _refusal(f"{flag} must be {M76_REL}/{AA_READOUT_NS}/{want}")
    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
        raise _refusal(f"{M76_REL}/{AA_READOUT_NS} is not a directory")
    dest.mkdir(exist_ok=True)
    texts = ((READOUT_NAMES[0], json.dumps(doc, sort_keys=True, indent=1) + "\n"), (READOUT_NAMES[1], aa_markdown(doc)))
    staged = []
    try:
        for name, text in texts:
            tmp = dest / f".{name}.partial"
            tmp.write_text(text, encoding="utf-8")
            staged.append((tmp, dest / name))
        for tmp, final in staged:
            os.replace(tmp, final)
    finally:
        for tmp, _final in staged:
            if tmp.exists():
                tmp.unlink()


# ----------------------------------------------------------------------------------------------------------------- CLI
def main(argv=None):
    import argparse
    import sys

    from bench import p426_verify as V

    ap = argparse.ArgumentParser(prog="python -m bench.m76_aa_panel")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="freeze A/A members (packets, manifest, README_JUDGE.md, FROZEN.json, divergence.json)")
    ex.add_argument("--member", action="append", required=True)
    for flag in ("--results-root", "--rows-root", "--repo", "--evidence-ref", "--polyglot-root", "--universe", "--judges",
                 "--out"):
        ex.add_argument(flag, required=True)
    cu = sub.add_parser("cursor", help="the frozen cursor-agent judge of one A/A member directory")
    cu.add_argument("--out", required=True)
    cu.add_argument("--judge", required=True)
    st = sub.add_parser("stage", help="opaque copies of the Claude judge's open packets for the blind-judge agent")
    st.add_argument("--out", required=True)
    st.add_argument("--judge", required=True)
    se = sub.add_parser("seal", help="seal the Claude blind-judge verdicts of one A/A member directory")
    se.add_argument("--out", required=True)
    se.add_argument("--judge", required=True)
    se.add_argument("--client-version", required=True)
    ro = sub.add_parser("readout", help="AA.json / AA.md from the complete, verified members")
    for flag in ("--panel", "--vx-signals", "--out-json", "--out-md"):
        ro.add_argument(flag, required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "export":
            done = aa_export(args.member, args.results_root, args.rows_root, args.repo, args.evidence_ref, args.polyglot_root,
                             args.universe, args.judges, args.out)
            print(json.dumps({m: f["counts"] for m, f in done.items()}, sort_keys=True))
        elif args.cmd == "cursor":
            print(json.dumps(aa_cursor(args.out, args.judge), sort_keys=True))
        elif args.cmd == "stage":
            print(json.dumps(aa_stage(args.out, args.judge), sort_keys=True))
        elif args.cmd == "seal":
            print(json.dumps(aa_seal(args.out, args.judge, args.client_version), sort_keys=True))
        else:
            doc = aa_readout(args.panel, args.vx_signals)
            aa_write_readout(doc, args.panel, args.out_json, args.out_md)
            print(json.dumps({a: dict(excess=r["excess"], label=r["label"]) for a, r in doc["axes"].items()}, sort_keys=True))
    except V.RefusalError as exc:
        print(f"REFUSED: {V._one_line(exc)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    import sys as _sys

    _sys.exit(main())
