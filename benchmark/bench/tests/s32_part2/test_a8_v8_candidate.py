"""S32-P5 acceptance 7, second delivery (written against the candidate's seams; the first delivery's files are frozen):

(1) the part-1 tg2 v8 — the C404 trigger (part 1's committed, unmodified `st4/SIGNALS.json` shows A7 V − X exactly PASS; recorded as
    `a7_trigger`), the x / v commit binding to the part-1 Wave 1 record, the suite-receipt binding to the X commit, the positives on X —
    through the real `p426_freeze rehearsal | v8` and `p426_wave2 positives` CLIs with the box seams faked, and the resume check
    (`Sequencer.load_records`) on the v8 it wrote;
(2) the candidate's host-environment seam: the corrected `/usr/local/bin` fixture (the first delivery's put both bin directories under one
    prefix; the candidate's rule is "under Homebrew's prefix = the Cellar's parent").

Candidate seams used (named in the candidate, not in the spec): `ops.stack_repo` (the checkout holding part 1's SIGNALS, default the real
repo) for the trigger; `Sequencer(args, ops, clock, sleep, wd).load_records()`; `p426_freeze.st4_v8_wave1_problems(base, wd, stage=,
corpus=)`; `--stage 4` on `positives`.

NOT BUILT, with the reason: B8-A8 / signals / panel on a fixture (x, v) tg2 RECORD. The A8 consumers verify sealed attempt trees, receipts,
exec latency, re-checks and pair dossiers of a whole A8 run (`verify_a8_kv`); no (x, v) run exists and a hand-built world cannot be
validated against the real verifier. What is checked instead: part 1's verify writes no B8-A8 without a part-1 tg2 namespace; the A8
readout states in the part-2 sheet are in test_readout_part2.py.

Each test says whether it passes on the baseline ("baseline: not observable" where the seam does not exist there)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import host_env as he
from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_plan as PL
from bench import p426_verify as V
from bench import p426_wave2 as W2
from bench.tests import test_m76_b4b1_impl_wave2 as T2
from bench.tests.s32_part2 import support as T
from bench.tests.s32_part2.test_part2_freeze import World
from bench.tests.s32_part2.test_readout_part2 import REAL, section

DATE, DIGEST = T2.DATE, "d" * 64
OK = lambda kind, **inputs: []                                         # noqa: E731


class Box:
    """The part-1 (x, v) tg2 freeze chain on a real tmp git world with the box seams faked."""

    def __init__(self, tmp_path, monkeypatch, *, signals=None, track=True, modify=False, receipt_for="x", receipt_verdict="PASS",
                 heads=None):
        self.wd = tmp_path / "wd"
        monkeypatch.setenv("STACK_WORKDIR", str(self.wd))
        self.world = World(self.wd, monkeypatch)
        self.roots = self.world.roots
        self.heads = dict(self.world.w.heads, **(heads or {}))
        exp = PL.EXPECTED_BUILDS["s4"]
        self.gitlinks = {"src/mlx-vlm": exp["mlx_vlm"], "src/mlx-serve": exp["mlx_serve"]}
        for arm in ("x", "v"):
            pins = self.roots[arm] / fz.PINS_RELATIVE
            pins.parent.mkdir(parents=True, exist_ok=True)
            pins.write_text('{"pins": 1}\n')
        self.checkout = self.make_checkout(tmp_path / "chk", signals, track, modify)
        receipt = self.wd / "gate" / "r.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(dict(repo="stack", sha=self.heads[receipt_for], verdict=receipt_verdict, policy_digest=DIGEST)))
        self.receipt = receipt
        self.rec = self.wd / "m76/p426/st4/rec"
        self.manifest = self.rec / "rehearsal_manifest.json"
        self.v8 = self.rec / "v8_base.json"
        self.positives = self.rec / "positives.json"

    @staticmethod
    def make_checkout(root, signals, track, modify):
        rel = root / "benchmark/results/m76/st4"
        rel.mkdir(parents=True)
        (rel / "SIGNALS.json").write_text(T.dumps(signals if signals is not None else REAL))
        T.git(root, "init", "-q", "--template=")
        if track:
            T.git(root, "add", "benchmark/results/m76/st4/SIGNALS.json")
        (root / "README").write_text("x")
        T.git(root, "add", "README")
        T.git(root, "commit", "-q", "-m", "records")
        if modify:
            (rel / "SIGNALS.json").write_text((rel / "SIGNALS.json").read_text() + "\n")
        return root

    def ops(self):
        box = self

        class Ops:
            stack_repo = box.checkout

            def worktree_state(self, path):
                return dict(head=box.heads[Path(path).name.rsplit("-", 1)[1]], clean=True, gitlinks=dict(box.gitlinks))

            def identity(self, path):
                return dict(T2.IDENT)

            def build_inputs(self):
                exp = PL.EXPECTED_BUILDS["s4"]
                raw = box.receipt.read_bytes()
                import hashlib
                return dict(build="s4", production_ref=exp["production_ref"], grader_image_id="sha256:" + "f" * 64,
                            frozen_prompt_date=DATE, stack_suite_receipt=str(box.receipt),
                            stack_suite_receipt_sha256=hashlib.sha256(raw).hexdigest())

            def historical_walls(self):
                raise AssertionError("tg2 takes no historical walls")
        return Ops()

    def checks(self, kind, **inp):
        return [f"stack suite receipt: {p}" for p in fz.suite_receipt_problems(
            receipt=inp["suite_receipt"], receipt_sha256=inp["suite_receipt_sha256"], off_head=inp["off_head"], wd=inp["wd"],
            digest_for=lambda sha: DIGEST)]

    def kv(self):
        return ["--lever", "kv", "--corpus", "tg2", "--pair", "x,v", "--stage", "4", "--arm-worktree", f"x={self.roots['x']}",
                "--arm-worktree", f"v={self.roots['v']}"]

    def freeze(self, argv):
        return T.cli(fz.main, argv, ops=self.ops(), checks=OK if argv[0] == "rehearsal" else self.checks)

    def rehearsal(self):
        return self.freeze(["rehearsal", *self.kv(), "--out-root", str(self.wd / "m76/p426/rehearsal.tg2/st4/r"), "--out",
                            str(self.manifest), "--frozen-prompt-date", DATE])

    def leg(self, name, state, *, inject, elapsed):
        root = self.wd / "m76/p426/rehearsal.tg2/st4" / f"{name}.a1"
        (root / "items").mkdir(parents=True)
        slot = f"tg2-p426|oc|{T2.ENTRY}|s1|rust|{T2.perm('rust')[0].split('/')[1]}"
        rec = ph.seal(dict(slot=slot, verdict="reconciled", case="kill_boundary" if "r3" in name else "completed",
                           requests=[dict(elapsed_s=elapsed, generated_tokens=40)]))
        (root / "items" / "x.json").write_text(json.dumps(rec))
        invalid = [dict(stage="done", slot=slot, reason=fz.R2_REASON)] if state == "INVALID" else []
        (root / "chain.json").write_text(json.dumps(dict(status="finished", p426_invalid=invalid, p426_dnf=[], inject=inject,
                                                         frozen_record=dict(path=fz.portable(self.manifest, self.wd),
                                                                            sha256=json.loads(self.manifest.read_text())["sha256"]))))
        ph.write_exclusive(root / "receipt.json", dict(argv={}, env={}))
        ph.write_exclusive(root / "leg.json", dict(leg=name, attempt=1, state=state, reason=fz.R2_REASON if state == "INVALID" else ""))
        return root

    def make_positives(self):
        box = self

        class Pos(T2.PosOps):
            def worktree_state(self, path):
                return dict(head=box.heads["x"], clean=True, gitlinks=dict(box.gitlinks))
        argv = ["positives", "--corpus", "tg2", "--lever", "kv", "--arm-worktree", f"x={self.roots['x']}", "--out", str(self.positives),
                "--frozen-prompt-date", DATE, "--stage", "4"]
        return T.cli(W2.main, argv, ops=Pos())

    def v8_argv(self, r2, r3):
        return ["v8", *self.kv(), "--rehearsal-manifest", str(self.manifest), "--r2", str(r2), "--r3", str(r3), "--positives",
                str(self.positives), "--out", str(self.v8)]

    def chain(self):
        """rehearsal -> R2 / R3 -> positives -> v8: (rc, err) of the v8 and the steps' rcs."""
        rc, _o, err = self.rehearsal()
        assert rc == 0, ("rehearsal", err)
        r2 = self.leg("tg2-m76-st4-v-rehearsal-r2", "INVALID", inject="reconcile-mismatch", elapsed=300.0)
        r3 = self.leg("tg2-m76-st4-x-rehearsal-r3", "VALID", inject="stall-kill", elapsed=200.0)
        rc, _o, err = self.make_positives()
        assert rc == 0, ("positives", err)
        return self.freeze(self.v8_argv(r2, r3))


@pytest.fixture
def box(tmp_path, monkeypatch):
    return lambda **kw: Box(tmp_path, monkeypatch, **kw)


def sheet(**states):
    doc = json.loads(json.dumps(REAL))
    for axis, state in states.items():
        if state == "absent":
            doc["axes"].pop(axis, None)
        else:
            doc["axes"][axis] = section(axis, state)
    return doc


# ------------------------------------------------------------------------------------------------ the control and the v8's record
def test_a8_part1_v8_chain_succeeds_with_the_committed_signals_and_is_stamped(box):
    """[candidate] control (committed part-1 SIGNALS: A7 PASS): rehearsal -> R2 / R3 -> positives on X -> v8 write the part-1 tg2 v8:
    `corpus tg2`, arms [x, v], `stage: 4` and no `part`, the part-1 Wave 1 record's x / v commits, `a7_trigger` = {path, sha256, a7_verdict
    PASS} of the committed file, positives stamped part 1. Baseline: not observable (it refuses tg2 with V)."""
    b = box()
    rc, _o, err = b.chain()
    assert rc == 0, err
    v8 = json.loads(b.v8.read_text())
    assert v8["corpus"] == "tg2" and v8["arms"] == ["x", "v"] and v8["stage"] == 4 and "part" not in v8
    assert v8["x_commit"] == b.world.doc1["stack_head_x"] and v8["v_commit"] == b.world.doc1["stack_head_v"]
    import hashlib
    sig = (b.checkout / "benchmark/results/m76/st4/SIGNALS.json").read_bytes()
    assert v8["a7_trigger"] == dict(path="benchmark/results/m76/st4/SIGNALS.json", sha256=hashlib.sha256(sig).hexdigest(), a7_verdict="PASS")
    pos = json.loads(b.positives.read_text())
    assert pos["stage"] == 4 and "part" not in pos and pos["verdict"] == "PASS"


# ------------------------------------------------------------------------------------------------ the C404 trigger
@pytest.mark.parametrize("a7", ["pending", "absent", "UNDECIDED", "LOSS"])
def test_a8_trigger_refuses_the_v8_unless_a7_is_exactly_pass(box, a7):
    """[candidate] the v8 refuses (rc 2, nothing written) when part 1's committed A7 V − X is pending / absent / UNDECIDED / LOSS; the
    positives and rehearsal records may precede it (they were written)."""
    b = box(signals=sheet(A7=a7))
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err) and not b.v8.exists(), err
    assert "A7" in err and ("trigger" in err.lower() or "C404" in err), err
    assert b.manifest.exists() and b.positives.exists()


@pytest.mark.parametrize("how", ["untracked", "modified"])
def test_a8_trigger_needs_the_file_tracked_and_unmodified(box, how):
    b = box(track=how != "untracked", modify=how == "modified")
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err) and not b.v8.exists(), err
    assert any(w in err.lower() for w in ("tracked", "modified", "committed")), err


def test_a8_the_trigger_is_only_part1s_the_stage3_v8_has_none(box, tmp_path):
    """[INV-ish] the trigger is part 1's alone: the baseline-identity (stage 3) tg2 v8 is gated by nothing new (its pair is n16,x, so the part-1
    trigger function is not consulted): `a8_trigger` is a function of the checkout only."""
    b = box()
    got, problems = PL.a8_trigger(b.checkout)
    assert problems == [] and got["a7_verdict"] == "PASS"
    got, problems = PL.a8_trigger(Box.make_checkout(tmp_path / "other", sheet(A7="pending"), True, False))
    assert problems and got["a7_verdict"] != "PASS"


# ------------------------------------------------------------------------------------------------ commit binding
@pytest.mark.parametrize("arm", ["x", "v"])
def test_a8_v8_refuses_commits_other_than_the_part1_wave1_records(box, arm):
    """[candidate] the v8's x / v commits equal the part-1 Wave 1 record's: a live arm at another commit refuses, naming it."""
    b = box(heads={arm: "3" * 40})
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err) and not b.v8.exists(), err
    assert f"{arm}_commit" in err or "Wave 1" in err, err


def test_a8_st4_v8_wave1_problems_binds_part1s_pair(box):
    """[candidate] the function directly: part 1's tg2 v8 (x, v) accepted against the part-1 record; n16 in x's slot, another build, a
    part-2 stamp refused."""
    b = box()
    d = b.world.doc1
    base = dict(stage=4, arms=["x", "v"], build="s4", x_commit=d["stack_head_x"], v_commit=d["stack_head_v"])
    assert fz.st4_v8_wave1_problems(base, b.wd, stage=4, corpus="tg2") == []
    assert fz.st4_v8_wave1_problems(dict(base, x_commit=d["stack_head_n16"]), b.wd, stage=4, corpus="tg2")
    assert fz.st4_v8_wave1_problems(dict(base, build="s3"), b.wd, stage=4, corpus="tg2")
    assert fz.st4_v8_wave1_problems(dict(base, arms=["n16", "v"]), b.wd, stage=4, corpus="tg2")
    assert fz.st4_v8_wave1_problems(dict(base, part=2), b.wd, stage=4, corpus="tg2")
    assert fz.st4_v8_wave1_problems(base, b.wd, stage=4, part=2, corpus="tg2"), "part 2 has no tg2 v8"


# ------------------------------------------------------------------------------------------------ suite receipt
@pytest.mark.parametrize("receipt_for,verdict", [("n16", "PASS"), ("v", "PASS"), ("x", "FAIL")], ids=["n16-commit", "v-commit", "fail-verdict"])
def test_a8_v8_needs_a_pass_suite_receipt_for_the_x_commit(box, receipt_for, verdict):
    """[candidate] the suite receipt is the X arm's (reference): a PASS receipt for the base or V's commit, or a non-PASS one for X,
    refuses; the v8 is not written."""
    b = box(receipt_for=receipt_for, receipt_verdict=verdict)
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err, "receipt") and not b.v8.exists(), err


# ------------------------------------------------------------------------------------------------ resume (Sequencer.load_records)
def sequencer(b, ops=None):
    wd = b.wd
    argv = ["run", "--lever", "kv", "--pair", "x,v", "--arm-worktree", f"x={b.roots['x']}", "--arm-worktree", f"v={b.roots['v']}",
            "--corpus", "tg2", "--out-base", str(wd / "m76/p426/st4/wave2/tg2ob"), "--record-dir", str(b.rec), "--stage", "4"]
    a = W2.parse_args(argv)
    W2.check_args(a, wd)
    return W2.Sequencer(a, ops or b.ops(), time.time, lambda s: None, wd)


def test_a8_resume_loads_the_records_when_the_gating_file_is_unchanged(box):
    b = box()
    rc, _o, err = b.chain()
    assert rc == 0, err
    sequencer(b).load_records()                                           # no refusal


def test_a8_resume_refuses_when_part1s_signals_changed_since_the_v8(box):
    """[candidate] nothing after the v8 runs without the trigger, resume included: the gating file modified, un-tracked or replaced by
    another committed version (even one still showing A7 PASS) refuses."""
    b = box()
    assert b.chain()[0] == 0
    path = b.checkout / "benchmark/results/m76/st4/SIGNALS.json"
    original = path.read_text()
    path.write_text(original + "\n")                                      # modified
    with pytest.raises(fz.Refusal, match="A8 trigger"):
        sequencer(b).load_records()
    other = json.loads(original)
    other["axes"]["A7"]["label"] = "PASS (edited label)"
    path.write_text(T.dumps(other))
    T.git(b.checkout, "commit", "-aq", "-m", "another committed version")   # committed, unmodified, A7 still PASS — not the gated bytes
    with pytest.raises(fz.Refusal, match="A8 trigger"):
        sequencer(b).load_records()
    path.write_text(T.dumps(sheet(A7="LOSS")))
    T.git(b.checkout, "commit", "-aq", "-m", "A7 LOSS")
    with pytest.raises(fz.Refusal, match="A8 trigger"):
        sequencer(b).load_records()


def test_a8_resume_refuses_a_v8_without_the_recorded_trigger(box):
    b = box()
    assert b.chain()[0] == 0
    doc = json.loads(b.v8.read_text())
    doc.pop("a7_trigger")
    b.v8.unlink()
    ph.write_exclusive(b.v8, {k: v for k, v in doc.items() if k not in ("sha256", "created")})
    with pytest.raises(fz.Refusal, match="a7_trigger|trigger"):
        sequencer(b).load_records()


# ------------------------------------------------------------------------------------------------ B8-A8 absence
def _part1_verify(rows, out_dir):
    return T.cli(V.main, ["--lever", "kv", "all", "--results-root", str(rows / "m76"), "--rows-root", str(rows), "--repo", str(T.REPO),
                          "--pair", "x,v", "--out", str(out_dir / "B8.json"), *T.PART1])


def test_a8_part1_verify_writes_no_b8_a8_without_a_part1_tg2_namespace(tmp_path, monkeypatch):
    """[candidate; baseline passes too] `verify all --stage 4 --pair x,v` on rows with no `wave2.tg2.st4/` writes B8.json only.
    S34-P4 (as S33-P1): part 1's A8 rows are committed since `8fffc3df2`; the world is a hard-linked copy of the committed rows
    (`benchmark/results/`) without that namespace (the premise asserted)."""
    import shutil

    tg2 = PL.ST4.tg2_ns
    assert tg2 == "wave2.tg2.st4" and (T.M76 / tg2).is_dir()
    rows = tmp_path / "world" / "benchmark" / "results"

    def link(src, dst):
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    shutil.copytree(T.ROWS, rows, copy_function=link,            # the whole results tree: model rows live beside m76/
                    ignore=lambda d, names: {tg2} & set(names) if Path(d) == T.M76 else set())
    assert not (rows / "m76" / tg2).exists() and (rows / "m76" / "st4" / "B8.json").exists()
    from bench import generate

    monkeypatch.setattr(generate, "results_root", lambda: rows)   # the copy is the A1 regrade's results root
    out_dir = tmp_path / "out" / "benchmark" / "results" / "m76" / "st4"
    out_dir.mkdir(parents=True)
    rc, _o, err = _part1_verify(rows, out_dir)
    assert rc == 0, err
    assert [p.name for p in out_dir.iterdir()] == ["B8.json"]
    assert (out_dir / "B8.json").read_bytes() == (T.M76 / "st4" / "B8.json").read_bytes()   # Sol P1: B8 never reads the tg2 rows


def test_s34_part1_verify_on_the_committed_rows_regenerates_b8_a8_byte_identically(tmp_path):
    """S34-P4: on the committed rows (with `wave2.tg2.st4/`) the same invocation writes B8.json and B8-A8.json, both byte-identical
    to the committed `st4/` records."""
    out_dir = tmp_path / "benchmark" / "results" / "m76" / "st4"
    out_dir.mkdir(parents=True)
    rc, _o, err = _part1_verify(T.ROWS, out_dir)
    assert rc == 0, err
    assert sorted(p.name for p in out_dir.iterdir()) == ["B8-A8.json", "B8.json"]
    for name in ("B8.json", "B8-A8.json"):
        assert (out_dir / name).read_bytes() == (T.M76 / "st4" / name).read_bytes(), name


# ------------------------------------------------------------------------------------------------ host_env, the candidate's seam
@pytest.fixture
def host(tmp_path):
    t = SimpleNamespace()
    brew = tmp_path / "opt" / "homebrew"                                   # Homebrew's prefix = the Cellar's parent
    t.cellar = brew / "Cellar"
    (t.cellar / "rust" / "1.80.0").mkdir(parents=True)
    t.b1 = brew / "bin"
    t.b2 = tmp_path / "usr" / "local" / "bin"                              # outside the prefix
    t.b1.mkdir()
    t.b2.mkdir(parents=True)
    os.symlink("../Cellar/rust/1.80.0/bin/cargo", t.b1 / "cargo")
    os.symlink("/usr/local/jamf/bin/jamf", t.b2 / "jamf")
    (t.b2 / "plain").write_text("x")
    t.bin = tmp_path / "agentbin"
    t.bin.mkdir()
    t.npm = tmp_path / "node_modules"
    t.npm.mkdir()
    t.home = tmp_path / "home"
    t.home.mkdir()
    return t


def fp(t):
    return he.fingerprint(path=str(t.bin), cellar=t.cellar, bin_dirs=(t.b1, t.b2), npm_global=t.npm, home=t.home)


def test_host_env_usr_local_bin_is_count_and_digest_and_brew_stays_listed(host):
    out = fp(host)
    assert out["bin_dirs"][he.portable(host.b1, host.home)] == ["cargo -> ../Cellar/rust/1.80.0/bin/cargo"]
    rec = out["bin_dirs"][he.portable(host.b2, host.home)]
    assert set(rec) == {"count", "sha256"} and rec["count"] == 2 and len(rec["sha256"]) == 64
    text = json.dumps(out)
    assert "jamf" not in text and "plain" not in text and fp(host) == out


def test_host_env_diff_names_the_directory_and_counts_never_an_entry(host):
    before = fp(host)
    (host.b2 / "newtool").write_text("y")
    rows = he.diff(before, fp(host))
    text = "\n".join(rows)
    label = he.portable(host.b2, host.home)
    assert rows and label in text and "newtool" not in text and "jamf" not in text and "2" in text and "3" in text
    before = fp(host)
    os.unlink(host.b2 / "jamf")
    os.symlink("/usr/local/jamf/bin/other", host.b2 / "jamf")              # same count, another target
    rows = he.diff(before, fp(host))
    assert rows and not any(w in "\n".join(rows) for w in ("jamf", "other", "plain"))


def test_host_env_an_old_shape_baseline_is_a_shape_change(host):
    new = fp(host)
    old = json.loads(json.dumps(new))
    old["bin_dirs"][he.portable(host.b2, host.home)] = ["jamf -> /usr/local/jamf/bin/jamf", "plain"]
    rows = he.diff(old, new)
    assert rows and any("shape" in r.lower() for r in rows) and not any(w in "\n".join(rows) for w in ("jamf", "plain"))
