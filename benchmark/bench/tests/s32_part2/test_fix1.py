"""S32-P5 fix round 1 (candidate 2): tests for the adopted fixes and spec v1.5 (constraint 13, AC10).

(A) the identity's pair / reference arm at the signals helpers (`kv_sheet_skeleton`, `kv_panel_section`, `kv_a7`): exactly the identity's
    pair (stage 3 unchanged), per identity;
(B) `run_tg2_chain.record_identity` fails closed: unreadable, unsealed, wrong kind, malformed stage / part, bad arms refuse — never
    stage 3 by default — while argv validation (`parse_args`) still parses;
(C) `a8_trigger` with its DEFAULT checkout (the copy's own committed part-1 SIGNALS.json);
(D) AC10 / constraint 13: the evidence branch's `SCRUB_MANIFEST.json` chain binds a post-harvest scrub (A7 events and A8 session export):
    HARVEST `published_sha256` == the entry's `orig_sha256` and the entry's `sha256` == the bytes read; anything else refuses as before;
(E) the naming / PII hook exemptions for frozen panel packets, verdicts and FROZEN.json / manifest.jsonl cover `m76/panel/`,
    `m76/panel.st4/` and `m76/panel.st4p2/` exactly alike, and nothing else widens.

Each test says whether it fails on candidate 1 ("C1: fails") or why not ("C1: by inspection / holds"). Surface used (named in the
candidate, not the spec): `p426_panel._a7_final_tree / _a8_export / _evidence_bound`, `run_tg2_chain.record_identity`, `p426_plan.
a8_trigger / part1_signals`, `modelnames.diff_violations`, `piicheck.diff_violations`."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import modelnames as MN
from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_panel as P
from bench import p426_plan as PL
from bench import p426_signals as S
from bench import p426_verify as V
from bench.tests import test_m76_b4b1_impl_wave2 as T2
from bench.tests.s32_part2 import support as T
from bench.tests.s32_part2.test_a8_v8_candidate import Box

try:                                   # piicheck lives beside modelnames
    from bench import piicheck
except ImportError:                    # pragma: no cover
    piicheck = None

SIGNALS_ERRORS = (V.RefusalError, ValueError)
IDENTITIES = {"s3": dict(kw={}, pair=("n16", "x")), "p1": dict(kw={"stage": 4}, pair=("x", "v")),
              "p2": dict(kw={"stage": 4, "part": 2}, pair=("n16", "v"))}


# ------------------------------------------------------------------------------------------------ (A) pair / reference arm
@pytest.mark.parametrize("ident", ["p1", "p2"])
@pytest.mark.parametrize("pair", T.ALL_PAIRS, ids=T.pid(T.ALL_PAIRS))
def test_fix_sheet_skeleton_is_the_identitys_pair_only(ident, pair):
    """[C1: fails for every pair but the identity's own — the skeleton accepted any pair] `kv_sheet_skeleton` refuses another identity's
    pair (and part 1's / part 2's own pair in the other part); the identity's own works and is stamped."""
    d = IDENTITIES[ident]
    if pair == d["pair"]:
        h = S.kv_sheet_skeleton(pair, **d["kw"])["header"]
        assert h["stage"] == 4 and ("part" in h) == (ident == "p2")
    else:
        with pytest.raises(SIGNALS_ERRORS):
            S.kv_sheet_skeleton(pair, **d["kw"])


def test_inv_stage3_sheet_skeleton_is_unchanged():
    """[C1: holds] stage 3's skeleton takes the pair as before (its callers gate the pair) and has no stage / part."""
    for pair in (("n16", "x"), ("x", "v")):
        assert "stage" not in S.kv_sheet_skeleton(pair)["header"] and S.kv_sheet_skeleton(pair, stage=3) == S.kv_sheet_skeleton(pair)


@pytest.mark.parametrize("ident", ["p1", "p2"])
@pytest.mark.parametrize("pair", T.ALL_PAIRS, ids=T.pid(T.ALL_PAIRS))
def test_fix_panel_section_refuses_another_identitys_pair_before_reading_anything(tmp_path, ident, pair):
    """[C1: fails — the section went on to read the panel directory] `kv_panel_section` under an identity refuses any pair but its own
    before it touches the panel (a nonexistent panel path and an empty B8 are given: only the pair gate can speak)."""
    d = IDENTITIES[ident]
    if pair == d["pair"]:
        return                                                    # the own pair proceeds to the panel (covered by the readout tests)
    with pytest.raises(SIGNALS_ERRORS) as e:
        S.kv_panel_section(tmp_path / "no-panel", {}, pair[0], pair[1], "0" * 64, **d["kw"])
    assert "pair" in str(e.value).lower()


def a7_maps(n=43):
    ref = {f"py/{k}": {s: 1 for s in ("s1", "s2", "s3")} for k in range(n)}
    return {k: dict(v) for k, v in ref.items()}, ref


@pytest.mark.parametrize("ident,arm,ok", [("p1", "x", True), ("p1", "n16", False), ("p1", "v", False), ("p2", "n16", True),
                                          ("p2", "x", False), ("p2", "v", False)])
def test_fix_a7_reference_arm_is_the_identitys(ident, arm, ok):
    """[C1: fails for the refusals] `kv_a7` under part 1 takes reference X only, under part 2 N16 only; the diagnostic is role-keyed."""
    test, ref = a7_maps()
    kw = IDENTITIES[ident]["kw"]
    if ok:
        nf = S.kv_a7(test, ref, ref_arm=arm, **kw)["noise_floor"]
        assert nf["reference_arm"] == arm and "reference_within" in nf and "n16_within" not in nf
    else:
        with pytest.raises(SIGNALS_ERRORS):
            S.kv_a7(test, ref, ref_arm=arm, **kw)


def test_inv_stage3_a7_reference_arms_are_unchanged():
    """[C1: holds] stage 3: an N16 reference has `n16_within`, an X reference none (the committed SIGNALS bytes depend on it)."""
    test, ref = a7_maps()
    assert "n16_within" in S.kv_a7(test, ref, ref_arm="n16")["noise_floor"]
    assert "noise_floor" not in S.kv_a7(test, ref, ref_arm="x")


# ------------------------------------------------------------------------------------------------ (B) record_identity fails closed
@pytest.fixture
def chain():
    return T2._T()


def sealed(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    return ph.write_exclusive(path, doc)


def amend_pair(tmp_path, name="ok", **base_over):
    """(amendment path, v8 base doc): a sealed v8 base + its timeout amendment (chain mode)."""
    d = tmp_path / name
    base = sealed(d / "v8_base.json", dict(kind=fz.KIND_V8, lever="kv", arms=["n16", "x"], corpus="tg2", **base_over))
    sealed(d / "amendment.json", dict(kind=fz.KIND_AMENDMENT, v8_base_sha256=base["sha256"], corpus="tg2"))
    return d / "amendment.json", base


def args(path, mode="chain", rehearsal=False):
    return SimpleNamespace(frozen_record=str(path), mode=mode, rehearsal=rehearsal)


def test_record_identity_reads_each_identitys_record(tmp_path, chain):
    """[C1: holds] a readable record gives (identity, arms): stage 3 (no stamp), part 1 (`stage: 4`), part 2 (`stage: 4, part: 2`)."""
    for name, over, want, arms in (("s3", {}, PL.ST3, ("n16", "x")), ("p1", {"stage": 4, "arms": ["x", "v"]}, PL.ST4, ("x", "v")),
                                   ("p2", {"stage": 4, "part": 2, "arms": ["n16", "v"]}, PL.ST4P2, ("n16", "v"))):
        path, _ = amend_pair(tmp_path, name, **{k: v for k, v in over.items() if k != "arms"})
        if "arms" in over:                                    # re-seal the base with these arms
            d = tmp_path / f"{name}-arms"
            base = sealed(d / "v8_base.json", dict(kind=fz.KIND_V8, lever="kv", corpus="tg2", arms=over["arms"],
                                                   **{k: v for k, v in over.items() if k != "arms"}))
            sealed(d / "amendment.json", dict(kind=fz.KIND_AMENDMENT, v8_base_sha256=base["sha256"], corpus="tg2"))
            path = d / "amendment.json"
        idn, got = chain.record_identity(args(path))
        assert idn is want and got == arms, name


@pytest.mark.parametrize("how", ["missing", "not-json", "unsealed", "tampered", "wrong-kind", "amendment-without-base",
                                 "stage-3-literal", "stage-5", "stage-str", "part-without-stage", "part-1-literal", "part-3",
                                 "part-bool", "no-arms", "empty-arms", "arms-not-names", "arms-string"])
def test_fix_record_identity_fails_closed(tmp_path, chain, how):
    """[C1: fails — an unreadable / malformed record came back as (stage 3, the B4b-1 pair)] every one refuses with `--frozen-record`."""
    d = tmp_path / "x"
    d.mkdir()
    path, base = amend_pair(tmp_path, "src")
    mode = "chain"
    if how == "missing":
        path = d / "none.json"
    elif how == "not-json":
        path = d / "bad.json"
        path.write_text("{")
    elif how == "unsealed":
        path = d / "bad.json"
        path.write_text(json.dumps({k: v for k, v in json.loads(Path(tmp_path / "src" / "amendment.json").read_text()).items()
                                    if k != "sha256"}))
    elif how == "tampered":
        path = d / "bad.json"
        path.write_text(json.dumps(dict(json.loads((tmp_path / "src" / "amendment.json").read_text()), corpus="tg1")))
    elif how == "wrong-kind":
        path = tmp_path / "src" / "v8_base.json"               # a v8 base given to a chain-mode (amendment) leg
    elif how == "amendment-without-base":
        (tmp_path / "src" / "v8_base.json").unlink()
    else:
        over = {"stage-3-literal": dict(stage=3), "stage-5": dict(stage=5), "stage-str": dict(stage="4"),
                "part-without-stage": dict(part=2), "part-1-literal": dict(stage=4, part=1), "part-3": dict(stage=4, part=3),
                "part-bool": dict(stage=4, part=True), "no-arms": dict(arms=None), "empty-arms": dict(arms=[]),
                "arms-not-names": dict(arms=[1, 2]), "arms-string": dict(arms="x,v")}[how]
        doc = dict(kind=fz.KIND_V8, lever="kv", arms=["n16", "x"], corpus="tg2")
        doc.update(over)
        if doc["arms"] is None:
            del doc["arms"]
        base = sealed(d / "v8_base.json", doc)
        sealed(d / "amendment.json", dict(kind=fz.KIND_AMENDMENT, v8_base_sha256=base["sha256"], corpus="tg2"))
        path = d / "amendment.json"
    with pytest.raises(chain.Refused, match="frozen-record"):
        chain.record_identity(args(path, mode))


def test_fix_record_identity_refusal_reaches_main_before_any_leg(tmp_path, monkeypatch, chain):
    """[C1: fails — main went on under stage 3] `main` with an unreadable `--frozen-record` refuses before it creates the out-root."""
    wd = tmp_path / "wd"
    out = wd / "m76/p426/wave2.tg2/tg2-m76-x-s1.a1"
    argv = ["--leg", "s1", "--p426", "--models", T2.ENTRY, "--predictor", "mtp", "--out-root", str(out), "--campaign-core", "c",
            "--frozen-prompt-date", T2.DATE, "--probe-code-sha", "a" * 64, "--policy-sha", "b" * 64, "--frozen-record",
            str(tmp_path / "missing.json"), "--lever", "kv", "--kv-arm", "x"]
    monkeypatch.setenv("STACK_WORKDIR", str(wd))
    with pytest.raises(chain.Refused):
        chain.main(argv, ops=SimpleNamespace(wd=wd))
    assert not out.exists()


def test_inv_argv_validation_still_parses_with_an_unreadable_record(tmp_path, chain):
    """[C1: holds] `parse_args` is argv validation only (it never decides what a leg runs): an unreadable record still parses."""
    argv = ["--leg", "s1", "--p426", "--models", T2.ENTRY, "--predictor", "mtp", "--out-root", str(tmp_path / "tg2-m76-x-s1.a1"),
            "--campaign-core", "c", "--frozen-prompt-date", T2.DATE, "--probe-code-sha", "a" * 64, "--policy-sha", "b" * 64,
            "--frozen-record", str(tmp_path / "missing.json"), "--lever", "kv", "--kv-arm", "x"]
    assert chain.parse_args(argv).kv_arm == "x"


# ------------------------------------------------------------------------------------------------ (C) a8_trigger, default checkout
def committed(rel):
    return T.git(T.REPO, "show", f"HEAD:{rel}")


def test_a8_trigger_with_its_default_checkout_reads_the_copys_committed_part1_signals():
    """[C1: holds — by inspection, the default is unchanged; added coverage] `a8_trigger()` with no argument reads
    `benchmark/results/m76/st4/SIGNALS.json` of the checkout the code runs from (`STACK_REPO`): committed, unmodified, A7 PASS."""
    rel = "benchmark/results/m76/st4/SIGNALS.json"
    got, problems = PL.a8_trigger()
    assert problems == [] and got["path"] == rel and got["a7_verdict"] == "PASS"
    raw = subprocess_bytes(rel)
    assert got["sha256"] == hashlib.sha256(raw).hexdigest()
    assert PL.STACK_REPO.resolve() == T.REPO.resolve()
    assert PL.part1_signals()["problems"] == [] and PL.part1_signals()["sha256"] == got["sha256"]


def subprocess_bytes(rel):
    import subprocess
    return subprocess.run(["git", "-C", str(T.REPO), "show", f"HEAD:{rel}"], capture_output=True, check=True).stdout


def test_a8_v8_without_an_ops_stack_repo_uses_the_default_checkout(tmp_path, monkeypatch):
    """[C1: holds] a tg2 v8 whose ops carry no `stack_repo` is gated on the default checkout's committed part-1 SIGNALS (A7 PASS):
    it writes, recording that file's path and sha256."""
    class Plain(Box):
        def ops(self):
            ops = super().ops()
            type(ops).stack_repo = None
            del type(ops).stack_repo
            return ops
    b = Plain(tmp_path, monkeypatch)
    rc, _o, err = b.chain()
    assert rc == 0, err
    rec = json.loads(b.v8.read_text())["a7_trigger"]
    assert rec["a7_verdict"] == "PASS" and rec["sha256"] == hashlib.sha256(subprocess_bytes(rec["path"])).hexdigest()


# ------------------------------------------------------------------------------------------------ (D) AC10 / constraint 13
RAW, HARV, SCRUBBED = b'{"type":"x","who":"RAW"}\n', b'{"type":"x","who":"HARVEST"}\n', b'{"type":"x","who":"SCRUBBED"}\n'


def sha(b):
    return hashlib.sha256(b).hexdigest()


class EvidenceWorld:
    """A tmp repo standing for the evidence branch (the events file, the optional SCRUB_MANIFEST.json), a `main`-side final-tree manifest,
    the attempt's HARVEST record and the row — the inputs of `p426_panel._a7_final_tree`."""

    prefix, ns, att_name, rid, run = "ev/", "wave2.test", "att-1", "py/a", "RUN1"

    def __init__(self, tmp_path, *, events=SCRUBBED, manifest=None, raw_in_row=RAW, harvest_pub=HARV, harvest_raw=RAW,
                 destination="evidence", extra_record=False, manifest_text=None):
        lang, _, item = self.rid.partition("/")
        self.stem = f"{self.ns}/{self.att_name}/evidence/{self.run}/{lang}__{item}"
        self.published = f"{self.prefix}{self.stem}.events.jsonl"
        self.top = tmp_path / "evidence-repo"
        (self.top / Path(self.published).parent).mkdir(parents=True)
        (self.top / self.published).write_bytes(events)
        files = [self.published]
        if manifest_text is not None:
            (self.top / "SCRUB_MANIFEST.json").write_text(manifest_text)
            files.append("SCRUB_MANIFEST.json")
        elif manifest is not None:
            (self.top / "SCRUB_MANIFEST.json").write_text(json.dumps(manifest(self)))
            files.append("SCRUB_MANIFEST.json")
        T.git(self.top, "init", "-q", "--template=")
        T.git(self.top, "add", *files)
        T.git(self.top, "commit", "-q", "-m", "evidence")
        self.ref = T.git(self.top, "rev-parse", "HEAD")
        root = tmp_path / "main-results"
        mdir = root / f"{self.stem}.final_tree"
        mdir.mkdir(parents=True)
        mbytes = json.dumps({"files": {}, "missing": []}).encode()
        (mdir / "manifest.json").write_bytes(mbytes)
        self.msha = sha(mbytes)
        rec = dict(published=self.published, destination=destination, sha256=sha(harvest_raw), published_sha256=sha(harvest_pub))
        self.att = dict(name=self.att_name, harvest=dict(files=[rec, dict(rec)] if extra_record else [rec]))
        self.row = dict(final_tree=dict(manifest=f"x/ev.{self.run}/{lang}__{item}.final_tree/manifest.json", manifest_sha256=self.msha),
                        evidence_sha256=dict(events=sha(raw_in_row)))
        self.ctx = dict(root=root, prefix=self.prefix, namespace=self.ns)

    def tree(self):
        return P._a7_final_tree(self.ctx, self.att, self.row, self.rid, self.msha, self.top, self.ref)

    def export_world(self):
        """The A8 form: the same chain for `evidence_sha256.export` at `<prefix><ns>/<att>/evidence/<run>/<lang>__<item>.json`."""
        pub = f"{self.prefix}{self.ns}/{self.att_name}/evidence/{self.run}/py__a.json"
        return pub


def entry(w, **over):
    return {w.published: dict(dict(orig_sha256=sha(HARV), sha256=sha(SCRUBBED)), **over)}


def test_ac10_a_post_harvest_scrub_binds_through_the_scrub_manifest(tmp_path):
    """[C1: fails — refused as "no single HARVEST record binds the published (scrubbed) bytes"] the events file on the evidence ref was
    scrubbed after the harvest: HARVEST published_sha256 == the manifest entry's orig_sha256 and the entry's sha256 == the bytes read, so
    the A7 packet export binds and returns the bytes."""
    w = EvidenceWorld(tmp_path, manifest=entry)
    tree, missing, events = w.tree()
    assert events == SCRUBBED and tree == {} and missing == []


def test_ac10_the_direct_harvest_binding_still_binds_without_a_manifest(tmp_path):
    """[C1: holds] the bytes ARE the harvest-published ones (no later scrub): today's binding, no manifest needed."""
    w = EvidenceWorld(tmp_path, events=HARV)
    assert w.tree()[2] == HARV


def test_ac10_a_row_whose_events_sha_is_the_bytes_needs_no_record(tmp_path):
    w = EvidenceWorld(tmp_path, events=SCRUBBED, raw_in_row=SCRUBBED)
    assert w.tree()[2] == SCRUBBED


@pytest.mark.parametrize("how", ["orig-differs", "sha-differs", "no-entry", "entry-for-another-path", "no-manifest",
                                 "entry-not-an-object", "manifest-not-json", "manifest-not-an-object"])
def test_ac10_a_broken_chain_refuses(tmp_path, how):
    """[C1: refuses too — the cases of the spec: mismatched orig / sha / missing entry / missing manifest] each refuses naming the
    events binding; with no entry or no manifest it is today's refusal (the "no single HARVEST record" text)."""
    kw = {"orig-differs": dict(manifest=lambda w: entry(w, orig_sha256="0" * 64)),
          "sha-differs": dict(manifest=lambda w: entry(w, sha256="1" * 64)),
          "no-entry": dict(manifest=lambda w: {}),
          "entry-for-another-path": dict(manifest=lambda w: {w.published + ".x": entry(w)[w.published]}),
          "no-manifest": {},
          "entry-not-an-object": dict(manifest=lambda w: {w.published: "abc"}),
          "manifest-not-json": dict(manifest_text="{"),
          "manifest-not-an-object": dict(manifest_text="[1]")}[how]
    w = EvidenceWorld(tmp_path, **kw)
    with pytest.raises(V.RefusalError) as e:
        w.tree()
    text = str(e.value)
    if how in ("no-entry", "no-manifest", "entry-for-another-path", "orig-differs", "sha-differs", "entry-not-an-object"):
        assert "events file sha256" in text and "HARVEST" in text
    else:
        assert "SCRUB_MANIFEST" in text or "events file sha256" in text


def test_ac10_the_manifest_never_replaces_the_raw_sha_check(tmp_path):
    """[C1: refuses too] the HARVEST record's raw sha256 must still be the row's `evidence_sha256.events`: a valid manifest chain
    does not bind a record whose raw sha is another file's."""
    w = EvidenceWorld(tmp_path, manifest=entry, harvest_raw=b"another raw file\n")
    with pytest.raises(V.RefusalError, match="events file sha256"):
        w.tree()


def test_ac10_two_harvest_records_for_the_path_refuse_even_with_a_valid_chain(tmp_path):
    w = EvidenceWorld(tmp_path, manifest=entry, extra_record=True)
    with pytest.raises(V.RefusalError, match="events file sha256"):
        w.tree()


def test_ac10_only_an_evidence_record_binds(tmp_path):
    """[C1: refuses too] a `main`-destination HARVEST record for the path is not an evidence record."""
    w = EvidenceWorld(tmp_path, manifest=entry, destination="main")
    with pytest.raises(V.RefusalError, match="events file sha256"):
        w.tree()


@pytest.mark.parametrize("how", ["chain", "direct", "orig-differs", "sha-differs", "no-entry", "no-manifest"])
def test_ac10_the_a8_session_export_binds_the_same_way(tmp_path, how):
    """[C1: `chain` fails; the refusals and `direct` hold] `_a8_export` (the A8 session export) accepts a post-harvest scrub through the
    same manifest chain, and refuses the same broken ones."""
    prefix, ns, name, run = "ev/", "wave2.tg2.test", "att-2", "RUN2"
    pub = f"{prefix}{ns}/{name}/evidence/{run}/py__a.json"
    raw, harv, scrubbed = b'{"raw": 1}\n', b'{"harvest": 1}\n', b'{"scrubbed": 1}\n'
    on_branch = harv if how == "direct" else scrubbed
    top = tmp_path / "evrepo"
    (top / Path(pub).parent).mkdir(parents=True)
    (top / pub).write_bytes(on_branch)
    files = [pub]
    manifest = {"chain": {pub: dict(orig_sha256=sha(harv), sha256=sha(scrubbed))},
                "orig-differs": {pub: dict(orig_sha256="0" * 64, sha256=sha(scrubbed))},
                "sha-differs": {pub: dict(orig_sha256=sha(harv), sha256="1" * 64)}, "no-entry": {}}.get(how)
    if manifest is not None:
        (top / "SCRUB_MANIFEST.json").write_text(json.dumps(manifest))
        files.append("SCRUB_MANIFEST.json")
    T.git(top, "init", "-q", "--template=")
    T.git(top, "add", *files)
    T.git(top, "commit", "-q", "-m", "e")
    ref = T.git(top, "rev-parse", "HEAD")
    rec = dict(published=pub, destination="evidence", sha256=sha(raw), published_sha256=sha(harv))
    att = dict(name=name, harvest=dict(files=[rec]))
    row = dict(final_tree=dict(manifest=f"x/ev.{run}/py__a.final_tree/manifest.json"), evidence_sha256=dict(export=sha(raw)))
    ctx = dict(prefix=prefix, namespace=ns)
    if how in ("chain", "direct"):
        assert P._a8_export(ctx, att, row, "py/a", (top, ref)) == json.loads(on_branch)
    else:
        with pytest.raises(V.RefusalError, match="HARVEST-published bytes"):
            P._a8_export(ctx, att, row, "py/a", (top, ref))


# ------------------------------------------------------------------------------------------------ (E) hook exemptions
NAMESPACES = ["panel", "panel.st4", "panel.st4p2"]
PROSE = "average over the uniform distribution; is the quantized model the same?"      # allow-shorthand: the content under test
HOME = "never write outside /home/dev/projects/*"                                       # allow-pii-pattern: the model-written path under test
MAC = "see /Users/alice/project"                                                        # allow-pii-pattern: the leak under test
EXEMPT_SHAPES = ["A1/claude-opus-5-5/batch00/p0000.md", "A7-s1/claude-opus-5-5/batch03/p0031.verdict.json",
                 "A2/cursor:gpt-5.6-sol-high/batch05/p0233.failed.txt", "A7-s3/FROZEN.json", "A2/manifest.jsonl"]
CHECKED_SHAPES = ["A2/README_JUDGE.md", "A2/notes/extra/batch0/p0.md", "notes/batch00/p0000.md",
                  "A2/claude-opus-5-5/batch00/summary.md"]
PII_CHECKED_SHAPES = CHECKED_SHAPES + ["A2/notes/batch03/p0030.md"]          # a packet-shaped path by a judge named `notes`: data to modelnames


def diff_of(path, line):
    return f"+++ b/{path}\n@@ -0,0 +1 @@\n+{line}\n"


@pytest.mark.parametrize("ns", NAMESPACES)
@pytest.mark.parametrize("shape", EXEMPT_SHAPES)
def test_ac10_modelnames_exempts_the_panel_data_shapes_under_every_identity(ns, shape):
    """[C1: fails for `panel.st4` / `panel.st4p2`] a frozen packet / verdict / failed.txt / FROZEN.json / manifest.jsonl is data under
    every identity's panel namespace (as under `m76/panel/`)."""
    assert MN.diff_violations(diff_of(f"benchmark/results/m76/{ns}/{shape}", PROSE)) == []


@pytest.mark.parametrize("ns", NAMESPACES)
@pytest.mark.parametrize("shape", CHECKED_SHAPES)
def test_ac10_modelnames_still_checks_the_rest_under_every_identity(ns, shape):
    """[C1: holds] README_JUDGE.md and the lookalike paths stay checked in every namespace."""
    path = f"benchmark/results/m76/{ns}/{shape}"
    assert {v.path for v in MN.diff_violations(diff_of(path, PROSE))} == {path}


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/panel.st4x/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel.st5/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel.st4p3/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel.st4p2x/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/st4p2/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/wave1.st4p2/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/p426/panel.st4/A1/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel.st4/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel.st4/../x/A1/claude-opus-5-5/batch00/p0000.md",
    "other/benchmark/results/m76/panel.st4/A1/claude-opus-5-5/batch00/p0000.md",
], ids=lambda p: p.split("results/")[-1][:40])
def test_ac10_nothing_else_widens_modelnames(path):
    """[C1: holds] lookalike namespaces / layouts are not exempted (only the descriptor's three panel namespaces)."""
    assert {v.path for v in MN.diff_violations(diff_of(path, PROSE))} == {path}


@pytest.mark.skipif(piicheck is None, reason="bench.piicheck not importable")
@pytest.mark.parametrize("ns", NAMESPACES)
def test_ac10_piicheck_exempts_only_the_packet_home_under_every_identity(ns):
    """[C1: fails for `panel.st4` / `panel.st4p2`] a frozen packet quoting a model-written Linux home is not flagged under any
    identity's namespace; a macOS home in the packet, and the home line in any other panel file, stay flagged — exactly as under
    `m76/panel/`."""
    base = f"benchmark/results/m76/{ns}"
    assert piicheck.diff_violations(diff_of(f"{base}/A2/claude-opus-5-5/batch03/p0030.md", HOME)) == []
    assert [v.why for v in piicheck.diff_violations(diff_of(f"{base}/A2/claude-opus-5-5/batch03/p0030.md", MAC))]
    for other in ("A2/README_JUDGE.md", "A2/notes/batch03/p0030.md"):
        assert piicheck.diff_violations(diff_of(f"{base}/{other}", MAC))


@pytest.mark.skipif(piicheck is None, reason="bench.piicheck not importable")
@pytest.mark.parametrize("ns", NAMESPACES[1:])
@pytest.mark.parametrize("shape", EXEMPT_SHAPES + PII_CHECKED_SHAPES)
def test_ac10_piicheck_behaves_in_every_namespace_exactly_as_in_panel(ns, shape):
    """[C1: differs for the packet shape] for every shape and both contents, the flagged-or-not outcome under `panel.st4` /
    `panel.st4p2` equals the outcome under `panel` (the exemption is exactly the packet-home one; nothing widens or narrows)."""
    for line in (HOME, MAC):
        want = bool(piicheck.diff_violations(diff_of(f"benchmark/results/m76/panel/{shape}", line)))
        got = bool(piicheck.diff_violations(diff_of(f"benchmark/results/m76/{ns}/{shape}", line)))
        assert got == want, (ns, shape, line)


@pytest.mark.skipif(piicheck is None, reason="bench.piicheck not importable")
@pytest.mark.parametrize("path", [
    "benchmark/results/m76/panel.st4x/A2/claude-opus-5-5/batch03/p0030.md",
    "benchmark/results/m76/st4p2/A2/claude-opus-5-5/batch03/p0030.md",
    "benchmark/results/p426/panel.st4/A2/claude-opus-5-5/batch03/p0030.md",
    "benchmark/results/m76/panel.st4p3/A2/claude-opus-5-5/batch03/p0030.md",
], ids=lambda p: p.split("results/")[-1][:36])
def test_ac10_nothing_else_widens_piicheck(path):
    """[C1: holds] a lookalike namespace's packet still trips the `/home/<name>/` rule."""
    assert piicheck.diff_violations(diff_of(path, HOME))


# ------------------------------------------------------------------------------------------------ (F) the hooks run as scripts
@pytest.mark.parametrize("script", ["piicheck.py", "modelnames.py"])
def test_ac10_the_hook_scripts_run_standalone_with_an_identity_panel_path_staged(tmp_path, script):
    """[C2: fails — NEW FINDING; baseline: holds] the pre-commit hooks run `piicheck.py` / `modelnames.py` as scripts (`python -I <file>`,
    the way `s30d_frozen/test_unchanged.py::hook` does), where `import bench` is not importable: the candidate's lazy `from bench import
    p426_plan` in `_panel_packet_re` / `_m76_panel_alt` then crashes every scan that reaches it. The hook must run (rc 0 or 1, no
    traceback), and a part-1 panel packet of model prose must pass `modelnames`."""
    import subprocess
    repo = tmp_path / "r"
    packet = repo / "benchmark/results/m76/panel.st4/A1/claude-opus-5-5/batch00"
    packet.mkdir(parents=True)
    (packet / "p0000.md").write_text(PROSE + "\n")
    (repo / "notes.txt").write_text("plain note\n")
    T.git(repo, "init", "-q", "--template=")
    T.git(repo, "add", "-A")
    import os
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, "-I", str(Path(MN.__file__).with_name(script))], cwd=repo, env=env, capture_output=True, text=True)
    assert "Traceback" not in r.stderr and r.returncode == 0, (r.returncode, r.stderr[-400:])
