"""Fixture world for the S34-P5 W1 A/A panel tests (spec ``docs/specs/s34-w1-aa-panel.md`` v1.2).

Builds, in a temp dir and with no network / GPU / judge client, a small GIT REPOSITORY holding what ``python -m
bench.m76_aa_panel`` reads (spec v1.2: ``--results-root`` is ``<repo>/benchmark/results/m76`` of the given ``--repo``; the
sources are the attempts the committed B8 record accepted):

* ``benchmark/results/m76/wave2.st4/tg1-m76-st4-<x|v>-<s1|s2>.a1/``: a KV A7 attempt each (layout of
  ``test_m76_b3_impl_a7.KVWorld``, which ``p426_verify._kv_load_attempt`` loads): ``leg.json``, ``chain.json``, ``schedule.json``,
  ``HARVEST.json``, ``receipt.json``, ``items/``, ``<session>/<model>...jsonl`` rows (``id``, ``passed``, ``final_tree``,
  ``evidence_sha256.events``) and ``evidence/<run>/python__<item>.final_tree/manifest.json``;
* a committed ``st4/B8.json`` of the shape ``verify_a7_kv`` emits (``axes.A7``) and ``st4/SIGNALS.json`` (header + panel members),
  both rewritten from the files as they are by ``World.write_b8``;
* committed ``panel.st4/<member>/FROZEN.json`` (the V − X panel's judges) and ``benchmark/m62/universe.json``;
* the ``evidence`` side (final-tree objects named by their sha256, events files) as a commit made with git plumbing, addressed
  by its sha (``--evidence-ref``); a polyglot root and a ``judges.json`` outside the repository.

A8 members need the tg2 corpus / grader and are not in the fixture (the real tree is their only world).

CONTRACT the tests assume where the spec is silent (each is reported as an ambiguity; change here, once, if the designer reads
it otherwise):

C1  ``aa_members()`` yields six records; the id, axis, ref-leg and test-leg fields are found by ``member_fields``.
C2  ``aa_rule`` takes fractions (0.468, not 46.8) and returns ``lean = 0.5 - mean(vx)``, ``drift = mean(|aa - 0.5|)``,
    ``excess = lean - drift`` (lean is NOT folded to its magnitude), label sentences as in the spec.
C3  A member's readout record mirrors the committed V − X member record (``SIGNALS.json`` ``panel.members.<m>``):
    ``length_adjusted{adjusted, ci, gamma, n_items, n_boot, seed, raw}``, ``mean``/``inclusive_mean``, ``judged``, ``identical``;
    the additions (per-judge share, per-verdict agreement, same-slot picks) are found by key-name regex (``dig``).
C4  ``divergence.json``: a record per judged item under ``aa`` with four numbers found by key-name regex: token edit distance
    normalised (tokens = word runs and single symbols of the judged diff text; Levenshtein / max(len)), |log diff-length ratio|
    (diff = ``p426_panel._udiff``), total diff size (len(ref diff) + len(test diff), characters), tool-count difference
    (|total tool calls test - total tool calls ref|).
C5  the member-level readout is exercised through ``m76_aa_panel.aa_member_readout`` (the CLI ``readout`` needs all six members,
    the A8 ones only exist on the real tree); the CLI is exercised for its refusals.
"""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from bench import p426_panel as P

BENCHMARK_DIR = Path(P.__file__).resolve().parents[1]          # cwd of `python -m bench.m76_aa_panel`
REAL_RESULTS = BENCHMARK_DIR / "results"
REAL_M76 = REAL_RESULTS / "m76"

NS = "wave2.st4"
PREFIX = "benchmark/results/m76/"
REF_LEG, TEST_LEG = "tg1-m76-st4-x-s1.a1", "tg1-m76-st4-x-s2.a1"
MEMBER = "AA-A7-x-s1s2"
REF_MARK, TEST_MARK = "REF_SIDE", "TESTSIDE"                    # equal length: the packet length ratio is exactly 1
CLAUDE, CURSOR = "claude-opus-5-5", "cursor:gpt-5.6-sol-high"
JUDGES = {"text": [
    {"label": CLAUDE, "family": "anthropic", "client": "claude-code:blind-judge", "model": CLAUDE},
    {"label": CURSOR, "family": "openai", "client": "cursor-agent", "model": "gpt-5.6-sol-high"}]}
CURSOR_VERSION = "cursor-fixture 1.2.3"
CLAUDE_VERSION = "claude-fixture-1"

PLAN = {"alpha": {"claude": "test", "cursor": "test"}, "beta": {"claude": "test", "cursor": "test"},
        "gamma": {"claude": "ref", "cursor": "ref"}, "delta": {"claude": "A", "cursor": "test"},
        "same": {"claude": "tie", "cursor": "tie"}, "fail": {"claude": "tie", "cursor": "tie"}}
SESSIONS = ("s1", "s2")
ALL_SESSIONS = ("s1", "s2", "s3")                                # `build_world(sessions=ALL_SESSIONS)`: the s2s3 members exist too
ARMS = ("x", "v")
LONG_MODEL = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
SEED = {"s1": 1001, "s2": 2002, "s3": 3003}
V_MARKS = {"s1": "V_ONE_SD", "s2": "V_TWO_SD", "s3": "V_TRE_SD"}
THIRD_MARK = "THIRDSID"                                          # arm x, session s3 (8 characters, like the others)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def src(slug, mark):
    return f"def {slug}():\n    return '{mark}'\n"


def leg_name(arm, session):
    return f"tg1-m76-st4-{arm}-{session}.a1"


def item(slug, ref_src=None, test_src=None, ref_pass=True, test_pass=True, ref_tools=("edit",), test_tools=("edit",),
         in_ref=True, in_test=True, v_src=None, v_tools=("edit",), v_pass=True):
    """One exercise. ref = arm x session s1, test = arm x session s2 (the A/A member's legs); v = the V − X partner of each."""
    v1, v2 = (v_src or (src(slug, V_MARKS["s1"]), src(slug, V_MARKS["s2"])))[:2]
    return dict(slug=slug, ref_src=src(slug, REF_MARK) if ref_src is None else ref_src,
                test_src=src(slug, TEST_MARK) if test_src is None else test_src, ref_pass=ref_pass, test_pass=test_pass,
                ref_tools=tuple(ref_tools), test_tools=tuple(test_tools), in_ref=in_ref, in_test=in_test,
                v_src=(v1, v2, src(slug, V_MARKS["s3"])), v_tools=tuple(v_tools), third_src=src(slug, THIRD_MARK), v_pass=v_pass)


def default_items():
    """alpha, beta, gamma, delta: judged (equal-length diffs); same: identical final trees; fail: test leg not passing;
    onlys1 / onlys2: keyed in one session only."""
    same = src("same", "SHARED_00")
    return [item("alpha"), item("beta"), item("gamma"), item("delta"), item("same", same, same),
            item("fail", test_pass=False), item("onlys1", in_test=False), item("onlys2", in_ref=False)]


def _leg_item(it, arm, session):
    """(source text, passed, tools, present) of item ``it`` in the attempt (arm, session)."""
    present = it["in_ref" if session == "s1" else "in_test"]
    if session == "s3":
        return (it["third_src"] if arm == "x" else it["v_src"][2]), True, it["v_tools"], present
    if arm == "x":
        key = "ref" if session == "s1" else "test"
        return it[f"{key}_src"], it[f"{key}_pass"], it[f"{key}_tools"], present
    return it["v_src"][0 if session == "s1" else 1], it.get("v_pass", True), it["v_tools"], present


# ----------------------------------------------------------------------------------------------------------------- git
# L8 (session 38): Apple Git 2.54 under concurrent load occasionally fails to create a loose object's temporary file with
# EINVAL (reproduced 1 in 80 module runs at 16-way; once in the widened gate). Only that exact transient, only on
# `hash-object -w` (it writes nothing before the failure; a replay is identical), is retried; each recovery is reported.
_GIT_TRANSIENT = b"unable to create temporary file: Invalid argument"
GIT_TRANSIENT_RETRIES = 3


def git(repo, *args, input=None, env=None):
    e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
             GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, **(env or {}))
    for attempt in range(GIT_TRANSIENT_RETRIES):
        r = subprocess.run(["git", *args], cwd=repo, input=input, capture_output=True, check=False, env=e)
        if r.returncode == 0:
            return r.stdout
        retryable = args[:2] == ("hash-object", "-w") and r.returncode == 128 and _GIT_TRANSIENT in r.stderr
        if not retryable or attempt == GIT_TRANSIENT_RETRIES - 1:
            raise subprocess.CalledProcessError(r.returncode, ["git", *args], r.stdout, r.stderr) from RuntimeError(
                f"git {' '.join(args[:3])} failed: {r.stderr.decode(errors='replace').strip()[:300]}")
        print(f"[aa_world] L8: git hash-object EINVAL transient, retry {attempt + 1} of {GIT_TRANSIENT_RETRIES - 1}",
              file=sys.stderr)
    raise AssertionError("unreachable")


def evidence_commit(repo, blobs, base=None):
    """A commit (sha) whose tree = ``base``'s tree (if any) overlaid with ``blobs`` {repo-relative path: bytes}; no branch moves."""
    idx = Path(repo) / ".git" / "fixture-index"
    env = {"GIT_INDEX_FILE": str(idx)}
    if idx.exists():
        idx.unlink()
    if base:
        git(repo, "read-tree", base, env=env)
    for path, data in sorted(blobs.items()):
        oid = git(repo, "hash-object", "-w", "--stdin", input=data).decode().strip()
        git(repo, "update-index", "--add", "--cacheinfo", f"100644,{oid},{path}", env=env)
    tree = git(repo, "write-tree", env=env).decode().strip()
    args = ["commit-tree", tree, "-m", "evidence"] + (["-p", base] if base else [])
    commit = git(repo, *args).decode().strip()
    idx.unlink()
    return commit


# ----------------------------------------------------------------------------------------------------------------- world
class World:
    """Paths + the byte maps needed to tamper with one source. ``blobs`` {repo path: bytes} is the evidence side."""

    def __init__(self, root):
        self.root = Path(root)
        self.repo = self.root / "repo"
        self.rows_root = self.repo / "benchmark" / "results"
        self.m76 = self.rows_root / "m76"
        self.polyglot = self.root / "polyglot"
        self.universe = self.repo / "benchmark" / "m62" / "universe.json"
        self.judges = self.root / "judges.json"
        self.out = self.m76 / "panel.aa"
        self.fakebin = self.root / "fakebin"
        self.calls = self.root / "cursor-calls.log"
        self.plan_file = self.root / "plan.json"
        self.ws_log = self.root / "cursor-workspaces.log"
        self.sessions = SESSIONS
        self.blobs = {}
        self.evidence = None
        self.items = []
        self.legs = {}                    # leg -> {"run", "rows_file", "session", "arm"}

    def leg_dir(self, leg):
        return self.m76 / NS / leg

    def rows_file(self, leg):
        return self.legs[leg]["rows_file"]

    def evidence_stem(self, leg, slug):
        return f"{PREFIX}{NS}/{leg}/evidence/{self.legs[leg]['run']}/python__{slug}"

    def manifest_path(self, leg, slug):
        return self.m76 / NS / leg / "evidence" / self.legs[leg]["run"] / f"python__{slug}.final_tree" / "manifest.json"

    def env(self, plan=None):
        if plan is not None:
            self.plan_file.write_text(json.dumps(plan))
        env = dict(os.environ)
        env.update(MLX_BENCH_RESULTS=str(self.rows_root), PYTHONPATH=str(BENCHMARK_DIR),
                   PATH=f"{self.fakebin}{os.pathsep}{env.get('PATH', '')}", AA_FAKE_PLAN=str(self.plan_file),
                   AA_FAKE_CALLS=str(self.calls), AA_FAKE_WS=str(self.ws_log), STACK_WORKDIR=str(self.root / "workdir"))
        return env

    def refresh_evidence(self, base=None, blobs=None):
        self.evidence = evidence_commit(self.repo, self.blobs if blobs is None else blobs, base)
        return self.evidence

    def commit(self, message="fixture"):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", message)

    def write_b8(self, commit=True):
        """(Re)write the committed `st4/B8.json` + `st4/SIGNALS.json` from the files as they are NOW: the keys' manifest shas
        are the manifests' own sha256, `inputs` = every file `_kv_load_attempt` reads (the verifier's own reader)."""
        from bench import p426_verify as V

        reader = V.Reader(self.m76)
        for leg, rec in self.legs.items():
            V._kv_load_attempt(reader, leg, rec["session"], f"fixture {leg}", namespace=NS)
        pairs = []
        for s in self.sessions:
            keys = []
            for it in self.items:
                if not _leg_item(it, "x", s)[3]:
                    continue
                shas = {a: sha(self.manifest_path(leg_name(a, s), it["slug"]).read_bytes()) for a in ARMS}
                keys.append(dict(key=[s, f"python/{it['slug']}"], identical=shas["x"] == shas["v"], manifest_sha256=shas))
            pairs.append(dict(pair=s, arms=list(ARMS), attempts={a: leg_name(a, s) for a in ARMS}, accepted=True, reasons=[],
                              keys_accepted=len(keys), keys_rejected=[], keys=keys, role="pair"))
        a7 = dict(axis="A7", lever="kv", stage=4, namespace=NS, pair=list(ARMS), sessions=list(self.sessions), pairs=pairs,
                  inputs=dict(sorted(reader.inputs.items())))
        b8 = dict(generator="bench.p426_verify", lever="kv", stage=4, pair=list(ARMS), axes={"A7": a7}, inputs={})
        raw = (json.dumps(b8, sort_keys=True, indent=1) + "\n").encode()
        _write(self.m76 / "st4" / "B8.json", raw)
        shares = {"A7-s1": 0.468, "A7-s2": 0.446, "A7-s3": 0.381, "A8-s1": 0.551, "A8-s2": 0.442}
        sig = dict(header=dict(lever="kv", stage=4, pair=list(ARMS), b8_sha256=sha(raw), b8_a8_sha256="0" * 64),
                   panel=dict(members={k: dict(length_adjusted=dict(adjusted=v)) for k, v in shares.items()}))
        _write(self.m76 / "st4" / "SIGNALS.json", json.dumps(sig, sort_keys=True, indent=1) + "\n")
        if commit:
            self.commit("B8")


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


def _events(tools):
    return "".join(json.dumps({"type": "tool_use", "part": {"tool": t}}) + "\n" for t in tools).encode()


def _dumps(doc):
    return json.dumps(doc, sort_keys=True, indent=1) + "\n"


def _sealed(doc):
    from bench.p426_harvest import _canon_sha

    doc = dict(doc)
    doc.pop("sha256", None)
    doc["sha256"] = _canon_sha(doc)
    return doc


def _build_leg(w, arm, s):
    leg = leg_name(arm, s)
    ldir = w.leg_dir(leg)
    run = f"20261114T000000-{sha(leg.encode())[:12]}"
    ids = [it for it in w.items if _leg_item(it, arm, s)[3]]
    stem_name = f"{LONG_MODEL}.{s}.opencode.L0.full.a1"
    w.legs[leg] = dict(run=run, rows_file=ldir / s / f"{stem_name}.jsonl", session=s, arm=arm)
    names = [it["slug"] for it in ids]
    members = [f"python/{n}" for n in names]
    sched = dict(schema=1, builder="tg1", mode="chain", smoke=False, p426=True, picks=[LONG_MODEL],
                 blocks=[dict(session=s, model=LONG_MODEL, seed_base=SEED[s], pilot_only=False, legs=[dict(
                     session=s, model=LONG_MODEL, lang="python", seed_base=SEED[s],
                     invocations=[dict(phase="full", names=names, limit=None, expect=members)])])])
    _write(ldir / "schedule.json", _dumps(sched))
    files, lines = [], []
    for k, it in enumerate(ids):
        text, passed, tools, _ = _leg_item(it, arm, s)
        body = text.encode()
        slug = it["slug"]
        manifest = (json.dumps({"files": {f"{slug}.py": sha(body)}, "missing": []}, indent=1, sort_keys=True) + "\n").encode()
        events = _events(tools)
        stem = f"evidence/{run}/python__{slug}"
        _write(ldir / f"{stem}.final_tree" / "manifest.json", manifest)
        w.blobs[f"{PREFIX}{NS}/{leg}/{stem}.final_tree/objects/{sha(body)}"] = body
        w.blobs[f"{PREFIX}{NS}/{leg}/{stem}.events.jsonl"] = events
        row = dict(bench="opencode", schema_version=3, id=f"python/{slug}", model=LONG_MODEL, sample=0, passed=passed,
                   acc=1 if passed else 0, converged=True, nonconv_kind=None, nonconv_flags=[], sampler_seed=SEED[s] * 1000 + k,
                   seed_base=SEED[s],
                   final_tree=dict(manifest=f"$STACK_WORKDIR/opencode_transcripts/{LONG_MODEL}/{stem_name}.{run}/python__{slug}.final_tree/manifest.json",
                                   manifest_sha256=sha(manifest), files={}, missing=[]),
                   evidence_sha256=dict(events=sha(events)))
        lines.append(json.dumps(row, sort_keys=True))
        files.append(dict(destination="main", published=f"{PREFIX}{NS}/{leg}/{stem}.final_tree/manifest.json",
                          published_sha256=sha(manifest), sha256=sha(manifest), source="x", compression=None, exclusion_reason=None))
        rec = dict(case="completed", verdict="reconciled", slot=f"tg1-p426|oc|{LONG_MODEL}|{s}|python|{slug}",
                   totals=dict(requests=2, generated_tokens=302, decode_s=10.0, accepted=80, proposed=100, prompt_tokens=1000,
                               decode_rate_source="completed requests (spec 8)"),
                   requests=[dict(generated_tokens=151, decode_tok_s=30.0, error=None)] * 2)
        _write(ldir / "items" / f"tg1-p426__oc__{LONG_MODEL}__{s}__python__{slug}.json", _dumps(rec))
    _write(w.legs[leg]["rows_file"], "".join(x + "\n" for x in lines))
    _write(ldir / "HARVEST.json", _dumps(_sealed(dict(attempt=1, leg=leg[:-3], state="VALID", files=files))))
    _write(ldir / "receipt.json", _dumps(_sealed(dict(argv=[], env={}))))
    _write(ldir / "leg.json", _dumps(_sealed(dict(attempt=1, leg=leg[:-3], state="VALID", speed_valid=True, speed_reason="ok"))))
    _write(ldir / "chain.json", _dumps(dict(status="finished", artifacts=dict(campaign_core=dict(commit="b2" * 20)),
                                            p426_dnf=[], p426_ledger=[])))


def build_world(root, items=None, sessions=SESSIONS):
    """The fixture repository for the A7 members of arm x (`AA-A7-x-s1s2`; with ``sessions=ALL_SESSIONS`` also `AA-A7-x-s2s3`),
    with the V − X partners (arm v) its divergence diagnostics read; ``items`` default :func:`default_items`."""
    w = World(root)
    w.sessions = tuple(sessions)
    w.items = default_items() if items is None else items
    w.repo.mkdir(parents=True)
    git(w.repo, "init", "-q")
    ids = {}
    for it in w.items:
        slug = it["slug"]
        d = w.polyglot / "python" / "exercises" / "practice" / slug
        files = {".docs/instructions.md": f"# Instructions\n\nExercise slug: {slug}\n\nWrite `{slug}()`.\n",
                 f"{slug}.py": "# stub\n", f"{slug}_test.py": f"from {slug} import {slug}\n"}
        for rel, text in files.items():
            _write(d / rel, text)
        ids[f"python/{slug}"] = {"status": "valid", "solution": f"{slug}.py", "test": f"{slug}_test.py",
                                 "prepared": {rel: sha(text.encode()) for rel, text in files.items()}}
    _write(w.universe, json.dumps({"items": ids}, indent=1, sort_keys=True))
    w.judges.write_text(json.dumps(JUDGES))
    for member in ("A7-s1", "A8-s1"):                     # the committed V − X panel members: their frozen judges
        _write(w.m76 / "panel.st4" / member / "FROZEN.json", _dumps(dict(judges=JUDGES["text"])))
    for arm in ARMS:
        for s in w.sessions:
            _build_leg(w, arm, s)
    w.write_b8(commit=False)
    w.commit("fixture: committed records")
    w.refresh_evidence()
    _fake_cursor(w)
    return w


# ----------------------------------------------------------------------------------------------------------------- judges
FAKE_JUDGE = r'''#!{python}
import json, os, re, sys
args = sys.argv[1:]
with open(os.environ["AA_FAKE_CALLS"], "a") as f:
    f.write(" ".join(args[:1]) + "\n")
if args[:1] == ["--version"]:
    print("{version}")
    sys.exit(0)
ws = args[args.index("--workspace") + 1]
with open(os.environ["AA_FAKE_WS"], "a") as f:
    f.write(ws + "\n")
pkt = re.search(r"file (p\d+)\.md", args[-1]).group(1)
text = open(os.path.join(ws, pkt + ".md")).read()
from bench.tests.s34_aa_panel.aa_world import decide
print(json.dumps(decide(text, "cursor")))
'''


def _fake_cursor(w):
    w.fakebin.mkdir(parents=True, exist_ok=True)
    f = w.fakebin / "cursor-agent"
    f.write_text(FAKE_JUDGE.format(python=sys.executable, version=CURSOR_VERSION))
    f.chmod(f.stat().st_mode | stat.S_IXUSR)


def decide(packet_text, judge, plan=None):
    """The fixture judge: content-based, so the verdict is the same in both orders unless the plan says ``A`` (always slot A).
    plan (default: env AA_FAKE_PLAN json) {slug: {"claude": want, "cursor": want}} with want in test / ref / tie / A."""
    plan = plan if plan is not None else json.loads(Path(os.environ["AA_FAKE_PLAN"]).read_text())
    slug = re.search(r"Exercise slug: (\w+)", packet_text).group(1)
    want = plan[slug][judge]
    a_part = packet_text.split("## Response A", 1)[1].split("## Response B", 1)[0]
    test_is_a = TEST_MARK in a_part
    if want == "tie":
        return {"choice": "tie", "rationale": "fixture"}
    if want == "A":
        return {"choice": "A", "rationale": "fixture"}
    return {"choice": "A" if (want == "test") == test_is_a else "B", "rationale": "fixture"}


def packets(member_dir, judge):
    return sorted((Path(member_dir) / judge).glob("batch*/p*.md"))


def write_claude_verdicts(member_dir, plan):
    """The blind-judge agent's bare verdict files (the tests stand in for the agent), content-based, per the plan."""
    for p in packets(member_dir, CLAUDE):
        p.with_name(p.stem + ".verdict.json").write_text(json.dumps(decide(p.read_text(), "claude", plan)) + "\n")


# ----------------------------------------------------------------------------------------------------------------- CLI
def run_cli(world, *args, plan=None):
    return subprocess.run([sys.executable, "-m", "bench.m76_aa_panel", *map(str, args)], cwd=BENCHMARK_DIR, env=world.env(plan),
                          capture_output=True, text=True, timeout=600)


def export_args(world, members=(MEMBER,), out=None, judges=None, evidence=None):
    a = ["export"]
    for m in members:
        a += ["--member", m]
    return a + ["--results-root", world.m76, "--rows-root", world.rows_root, "--repo", world.repo, "--evidence-ref",
                evidence or world.evidence, "--polyglot-root", world.polyglot, "--universe", world.universe,
                "--judges", judges or world.judges, "--out", out or world.out]


def export(world, **kw):
    return run_cli(world, *export_args(world, **kw))


def stage(world, member_dir, label=CLAUDE, plan=None):
    """``stage`` the Claude judge's open packets: the printed opaque workspace (a real session hands this to the blind-judge)."""
    r = run_cli(world, "stage", "--out", member_dir, "--judge", label, plan=plan)
    assert r.returncode == 0, r.stderr
    return Path(json.loads(r.stdout)["workspace"])


def write_staged_verdicts(workspace, plan):
    """The blind-judge agent's bare verdict files written beside the staged packet copies, content-based, per the plan."""
    for p in sorted(Path(workspace).glob("batch*/p*.md")):
        p.with_name(p.stem + ".verdict.json").write_text(json.dumps(decide(p.read_text(), "claude", plan)) + "\n")


def judge_all(world, member_dir, plan):
    """Claude as a real session does (``stage`` -> bare verdicts in the printed workspace -> ``seal``); Cursor via the ``cursor``
    command (fake cursor-agent on PATH). Returns both results."""
    write_staged_verdicts(stage(world, member_dir, plan=plan), plan)
    seal = run_cli(world, "seal", "--out", member_dir, "--judge", CLAUDE, "--client-version", CLAUDE_VERSION, plan=plan)
    cur = run_cli(world, "cursor", "--out", member_dir, "--judge", CURSOR, plan=plan)
    return seal, cur


# ----------------------------------------------------------------------------------------------------------------- readers
def read_json(path):
    return json.loads(Path(path).read_text())


def walk(doc, path=()):
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield from walk(v, path + (str(k),))
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from walk(v, path + (str(i),))
    else:
        yield path, doc


def dig(doc, *patterns):
    """Every (path, scalar) whose '/'-joined key path matches ALL regexes (case-insensitive)."""
    out = []
    for path, v in walk(doc):
        joined = "/".join(path)
        if all(re.search(p, joined, re.I) for p in patterns):
            out.append((joined, v))
    return out


def member_fields(rec):
    """(id, axis, ref_leg, test_leg) of one ``aa_members()`` element (dict or object; names tolerated, see C1)."""
    def get(*names):
        for n in names:
            v = rec.get(n) if isinstance(rec, dict) else getattr(rec, n, None)
            if v is not None:
                return v
        raise AssertionError(f"member record has none of {names}: {rec!r}")
    return get("member", "id", "name"), get("axis"), get("ref", "ref_leg"), get("test", "test_leg")


def members_by_id(raw):
    """{id: (id, axis, ref, test)} of ``aa_members()`` (a list of records, or {id: record})."""
    recs = [dict(v, member=k) if isinstance(v, dict) and not any(n in v for n in ("member", "id", "name")) else v
            for k, v in raw.items()] if isinstance(raw, dict) else list(raw)
    return {member_fields(r)[0]: member_fields(r) for r in recs}


def item_record(doc, slug):
    """The record of item ``slug`` (``python/<slug>`` or ``<slug>``): the smallest dict under ``doc['aa']`` (else ``doc``) that
    names it as a value or key."""
    best = None
    root = doc.get("aa", doc) if isinstance(doc, dict) else doc

    def visit(node):
        nonlocal best
        if isinstance(node, dict):
            if any(isinstance(v, str) and v in (slug, f"python/{slug}") for v in node.values()):
                best = node if best is None or len(json.dumps(node)) < len(json.dumps(best)) else best
            for k, v in node.items():
                if k in (slug, f"python/{slug}") and isinstance(v, dict):
                    best = v
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)
    visit(root)
    return best


def flip_byte(path, offset=-2):
    """Change exactly one byte of ``path`` (to a different one)."""
    b = bytearray(Path(path).read_bytes())
    b[offset] = (b[offset] + 1) % 256
    Path(path).write_bytes(bytes(b))


def tree_digest(root, skip=()):
    """sha256 over (relative path, bytes) of every file under ``root`` (excluding .git and paths starting with ``skip``)."""
    h = hashlib.sha256()
    root = Path(root)
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and ".git" not in rel.parts and not any(str(rel).startswith(str(s)) for s in skip):
            h.update(str(rel).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()
