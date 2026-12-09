"""A8 (tg2) fixture for the S34-P5 W1 A/A panel tests: a small git repository holding what `m76_aa_panel` reads for the A8 members
`AA-A8-x-s1s2` / `AA-A8-v-s1s2` (spec v1.3): `benchmark/results/m76/wave2.tg2.st4/tg2-m76-st4-<x|v>-<s1|s2>.a1/` (the committed tg2
attempt layout of `test_m76_b4b2_fe_support.World`: pinned draw schedule, chain slot inventory, HARVEST, rows, items, final-tree
manifests on `main`), `st4/B8.json` (a stand-in: only its bytes matter to B8-A8), `st4/B8-A8.json` (hand-assembled from the
files as they are: pairs / keys / `inputs` computed with the verifier's own `_a8_load_attempt`, `repo_inputs` = the draw the
fixture repository holds), committed `panel.st4/A8-s1/FROZEN.json` (the V − X panel's judges) and `benchmark/m62/universe.json`; the
final-tree objects / events / session exports live on an evidence commit made with git plumbing.

One target item (a rust exercise of the pinned draw) passes in all four attempts; the other 79 fail in all four (excluded as
"not both pass"). The corpus is a stub (`.universe` / `.prompt` / `.polyglot_root()`, as `test_m76_b4b2_fe_packet`): the CLI
cannot see it, so the A8 tests run `aa_export` in-process with `p426_panel.a8_corpus` replaced.
"""

import json
from pathlib import Path
from unittest import mock

from bench import p426_panel as P
from bench import p426_verify as V
from bench import structured_grade as sg
from bench import tg2_materialize as mat
from bench.tests import test_m76_b4b2_fe_support as SW
from bench.tests.test_m76_b4b2_fe_packet import PROMPT, Corpus
from bench.tests.s34_aa_panel import aa_world as W

NS4 = "wave2.tg2.st4"
ARMS = ("x", "v")
SESSIONS = ("s1", "s2")
MEMBER = "AA-A8-x-s1s2"
REF_LEG, TEST_LEG = "tg2-m76-st4-x-s1.a1", "tg2-m76-st4-x-s2.a1"
BINARY = b"\xff\xfe\x00\x01"                                   # a non-UTF-8 file the test side adds

LIB = {("x", "s1"): b"pub fn f() -> u8 { 1 }\n", ("x", "s2"): b"pub fn f() -> u8 { 2 }\n",
       ("v", "s1"): b"pub fn f() -> u8 { 3 }\n", ("v", "s2"): b"pub fn f() -> u8 { 4 }\n"}


class A8World(SW.World):
    """The tg2 attempts of stage 4 part 1 (arms x / v, sessions s1 / s2) with a real final tree for the target item only."""

    def __init__(self, base, trees, target, root):
        self.trees, self.target = trees, target                  # {(arm, session): {rel: bytes}}
        self.corpus, self.manifest_hook, self.ns, self.sessions = "tg2", None, NS4, SESSIONS
        self.base, self.root = Path(base), Path(root)
        failing = {(arm, s): {i: False for i in SW.schedule_ids(SW.tg2_schedule(s)) if i != target} for arm in ARMS for s in SESSIONS}
        self.outcomes, self.dnf, self.hdnf, self.reruns, self.accounting = failing, {}, {}, {}, {}
        self.identical, self.legs, self.tokens, self.ids, self.runs = set(), {}, {}, {}, {}
        self.recorded_pilot, self.amendment = False, None
        (self.root / NS4).mkdir(parents=True, exist_ok=True)
        self.v8 = self._v8()
        for s in SESSIONS:
            for arm in ARMS:
                self.build_attempt(arm, s)

    def att(self, arm, session, n=1):
        return f"tg2-m76-st4-{arm}-{session}.a{n}"

    def write_dossier(self, session):                            # the sequencer's pair dossier: not read by the A/A panel
        return None

    def _manifest_doc(self, arm, session, rid, **kw):
        tree = (self.trees.get(rid) or {}).get((arm, session))
        if tree:
            return dict(files={rel: W.sha(b) for rel, b in sorted(tree.items())}, item=rid, missing=[], **kw)
        return super()._manifest_doc(arm, session, rid, **kw)

    def build_attempt(self, arm, session):
        orig = SW.pinned_manifest
        pin = {"x": "n16", "v": "x"}[arm]                        # the pinned pilot manifests exist for the stage-3 arms only
        with mock.patch.object(SW, "pinned_manifest", lambda a, lang: orig(pin, lang)), \
                mock.patch.dict(SW.COMMIT, {"v": "c3" * 20}):
            super().build_attempt(arm, session)


def _put_polyglot(poly, item):
    ex = Path(poly) / "rust" / "exercises" / "practice" / item
    files = {".meta/config.json": json.dumps(dict(files=dict(solution=["src/lib.rs", "Cargo.toml"], test=[f"tests/{item}.rs"],
                                                           example=[".meta/example.rs"]))),
             ".meta/example.rs": "pub fn f() -> u8 { 0 }\n", ".docs/instructions.md": "Do it.\n",
             "Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\nedition = "2021"\n',
             "src/lib.rs": "pub fn f() -> u8 { unimplemented!() }\n", f"tests/{item}.rs": "#[test]\nfn t() { assert_eq!(x::f(), 1); }\n"}
    for rel, text in files.items():
        (ex / rel).parent.mkdir(parents=True, exist_ok=True)
        (ex / rel).write_text(text)


class World8:
    """Paths of the A8 fixture repository (`repo`, `m76`, `rows_root`, `out`) and the pieces `aa_export` needs."""

    def __init__(self, root):
        self.root = Path(root)
        self.repo = self.root / "repo"
        self.rows_root = self.repo / "benchmark" / "results"
        self.m76 = self.rows_root / "m76"
        self.out = self.m76 / "panel.aa"
        self.polyglot = self.root / "polyglot"
        self.universe = self.repo / "benchmark" / "m62" / "universe.json"
        self.judges = self.root / "judges.json"
        self.blobs = {}
        self.evidence = None
        self.member = MEMBER

    def args(self, members=(MEMBER,), judges=None):
        """The positional arguments of `m76_aa_panel.aa_export`."""
        return (list(members), self.m76, self.rows_root, self.repo, self.evidence, self.polyglot, self.universe,
                judges or self.judges, self.out)

    def attempt(self, arm, session):
        return self.m76 / NS4 / f"tg2-m76-st4-{arm}-{session}.a1"

    def manifest_path(self, arm, session):
        w = self.w
        return w.p(*w.manifest_rel(arm, session, self.rid).split("/"))


def build_world8(root, draw="real", extra_tree=None, tools=None):
    """The A8 fixture. ``draw``: ``real`` (the repository holds the committed pinned draw, B8-A8's `repo_inputs` = its sha) or
    ``stub`` (a different file: only a code checkout that resolves repo inputs against ITS OWN tree refuses it).
    ``extra_tree(arm, session, tree)`` may edit a final tree; ``tools`` {(arm, session): (tool names)}."""
    ww = World8(root)
    ww.repo.mkdir(parents=True)
    W.git(ww.repo, "init", "-q")
    sched = {s: SW.schedule_ids(SW.tg2_schedule(s)) for s in SESSIONS}
    rid = next(i for i in sched["s1"] if i.startswith("rust/") and i in sched["s2"])
    lang, item = rid.split("/", 1)
    ww.rid, ww.lang, ww.item = rid, lang, item
    _put_polyglot(ww.polyglot, item)
    start_dir = Path(root) / "start"
    mat.prepare_tree(ww.polyglot, "rust", item, start_dir)
    prepared = sg.manifest(start_dir)
    start = {rel: (start_dir / rel).read_bytes() for rel in prepared}
    entry = dict(status="valid", prepared=prepared, solutions=["src/lib.rs"], tests=[f"tests/{item}.rs"])
    ww.corpus = Corpus(ww.polyglot, rid, entry)
    trees = {}
    for key, body in LIB.items():
        tree = dict(start)
        tree["src/lib.rs"] = body
        if key == ("x", "s2"):
            tree["data.bin"] = BINARY
        if extra_tree:
            extra_tree(*key, tree)
        trees[key] = tree
    w = A8World(Path(root) / "w", {rid: trees}, rid, ww.m76)
    ww.w = w
    tools = tools or {}
    prefix = V.KV_REPO_PREFIX
    for (arm, s), tree in trees.items():
        run = w.runs[(arm, s, lang)]
        stem = f"{NS4}/{w.att(arm, s)}/evidence/{run}/{lang}__{item}"
        events = b"".join(json.dumps(dict(type="tool_use", part=dict(tool=t))).encode() + b"\n"
                          for t in tools.get((arm, s), ("read", "edit", "read")))
        export = json.dumps(dict(messages=[dict(type="user", text=PROMPT), dict(type="assistant", content=[])])).encode()
        for rel, data in tree.items():
            ww.blobs[f"{prefix}{stem}.final_tree/objects/{W.sha(data)}"] = data
        ww.blobs[f"{prefix}{stem}.events.jsonl"] = events
        ww.blobs[f"{prefix}{stem}.json"] = export
        w.edit_row(arm, s, rid, evidence_sha256=dict(events=W.sha(events), export=W.sha(export)))
        w.edit_harvest(arm, s, lambda d, ev=events, ex=export, st=stem: d["files"].extend([
            dict(destination="evidence", published=f"{prefix}{st}.events.jsonl", sha256=W.sha(ev), published_sha256=W.sha(ev),
                 source="x", compression=None, exclusion_reason=None),
            dict(destination="evidence", published=f"{prefix}{st}.json", sha256=W.sha(ex), published_sha256=W.sha(ex),
                 source="x", compression=None, exclusion_reason=None)]))
    # repository-side records: the draw (real or stub), the universe stub, the V − X freezes' judges, B8 (stand-in)
    draw_bytes = V.TG2_DRAW_PATH.read_bytes() if draw == "real" else b'{"stub": "a draw other than the code checkout\'s"}\n'
    (ww.repo / "benchmark" / "m65").mkdir(parents=True)
    (ww.repo / "benchmark" / "m65" / "tg2_draw.json").write_bytes(draw_bytes)
    ww.universe.parent.mkdir(parents=True, exist_ok=True)
    ww.universe.write_text(json.dumps({"items": {}}))
    ww.judges.write_text(json.dumps(W.JUDGES))
    (ww.repo / "benchmark" / "m65" / "tg2_universe.json").write_text(json.dumps({"items": {}}))     # the corpus pin of `--repo` (v1.3)
    for member in ("A7-s1", "A8-s1"):
        (ww.m76 / "panel.st4" / member).mkdir(parents=True, exist_ok=True)
        (ww.m76 / "panel.st4" / member / "FROZEN.json").write_text(json.dumps(dict(judges=W.JUDGES["text"]), sort_keys=True, indent=1) + "\n")
    (ww.m76 / "st4").mkdir(parents=True, exist_ok=True)
    b8 = b'{"generator": "bench.p426_verify", "stand_in": true}\n'
    (ww.m76 / "st4" / "B8.json").write_bytes(b8)
    write_b8_a8(ww, W.sha(b8), W.sha(draw_bytes), sched)
    ww.draw_bytes = draw_bytes
    ww.commit("fixture: committed A8 records")
    ww.evidence = W.evidence_commit(ww.repo, ww.blobs)
    return ww


def write_b8_a8(ww, b8_sha, draw_sha, sched):
    """`st4/B8-A8.json` from the attempts as they are: the verifier's reader loads each (so `inputs` is every file read)."""
    w = ww.w
    reader = V.Reader(ww.m76)
    with V.a8_identity(4):
        for s in SESSIONS:
            for arm in ARMS:
                V._a8_load_attempt(reader, w.att(arm, s), s, f"fixture {arm} {s}")
    pairs = []
    for s in SESSIONS:
        keys = []
        for rid in sched[s]:
            shas = {arm: W.sha(w.p(*w.manifest_rel(arm, s, rid).split("/")).read_bytes()) for arm in ARMS}
            keys.append(dict(key=[s, rid], identical=shas["x"] == shas["v"], manifest_sha256=shas))
        pairs.append(dict(pair=s, arms=list(ARMS), attempts={arm: w.att(arm, s) for arm in ARMS}, accepted=True, reasons=[],
                          status="accepted", keys_accepted=len(keys), keys_rejected=[], keys=keys, role="pair"))
    doc = dict(axis="A8", lever="kv", stage=4, corpus="tg2", generator="bench.p426_verify", pair=list(ARMS), sessions=list(SESSIONS),
               status="complete", pairs=pairs, base_b8_sha256=b8_sha,
               inputs=dict(sorted({f"{V.KV_ROOT}/{k}": v for k, v in reader.inputs.items()}.items())),
               repo_inputs={V.TG2_DRAW_REL: draw_sha})
    (ww.m76 / "st4" / "B8-A8.json").write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")


def _commit(self, message="fixture"):
    W.git(self.repo, "add", "-A")
    W.git(self.repo, "commit", "-q", "--allow-empty", "-m", message)


World8.commit = _commit
