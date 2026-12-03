"""S32-P20 acceptance 11, part 1's tg2 v8 (A8 V − X) on a refreshed (x, v) family: accepted when the arms differ from part 1's only in
harness code and every proof field is recorded; each category refuses; the A8-specific identity (carrier, probe, plugins, draw, grader
image) is compared to stage 3's C397 decider; the suite receipt binds the refreshed X' commit.

The chain is the second delivery of S32-P5's (`s32_part2/test_a8_v8_candidate.py` `Box`): rehearsal -> R2 / R3 -> positives on X' -> v8,
the box seams faked, the C404 trigger satisfied by the committed part-1 SIGNALS (A7 PASS). The refresh flags / seams are ASSUMED
(`support.py`, ALIGNED to the candidate): `--part1-worktree` on the v8 command. All [NEW-seam]: on the baseline the v8 refuses the refreshed commits (they are not part 1's)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_wave2 as W2
from bench.tests.s32_arm_refresh import support as S
from bench.tests.s32_part2 import support as T
from bench.tests.s32_part2.test_a8_v8_candidate import Box, sequencer

REFRESHED_HEADS = {}


class RefreshBox(Box):
    """`Box` on the refreshed world: the worktrees the v8 sees are X' / V'; part 1's worktrees are named by `--part1-arm-worktree`."""

    def __init__(self, tmp_path, monkeypatch, *, mutate=None, s3_override=None, receipt_for="x", receipt_verdict="PASS",
                 signals=None):
        self.rw = S.RefreshWorld(tmp_path, monkeypatch, mutate=mutate)
        self.wd = self.rw.wd
        self.roots = self.rw.roots
        self.heads = dict(self.rw.new)
        self.world = type("W", (), {"doc1": self.rw.doc1})()
        exp = self.rw.PL.EXPECTED_BUILDS["s4"]
        self.gitlinks = {"src/mlx-vlm": exp["mlx_vlm"], "src/mlx-serve": exp["mlx_serve"]}
        self.checkout = self.make_checkout(tmp_path / "chk", signals, True, False)
        self.add_stage3_v8(s3_override or {})
        sha_for = self.heads.get(receipt_for) or receipt_for                 # an arm name, or a literal commit
        receipt = self.wd / "gate" / "r.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(dict(repo="stack", sha=sha_for, verdict=receipt_verdict, policy_digest="d" * 64)))
        self.receipt = receipt
        self.rec = self.wd / "m76/p426/st4/rec"
        self.manifest = self.rec / "rehearsal_manifest.json"
        self.v8 = self.rec / "v8_base.json"
        self.positives = self.rec / "positives.json"

    def add_stage3_v8(self, override):
        """ALIGNED: the candidate compares part 1's tg2 v8 to stage 3's A8 decider v8 (`benchmark/results/m76/wave2.tg2/run/v8_base.json`
        in `ops.stack_repo`, committed and unmodified). The fixture's is the real one with the box fixtures' identity (T2.IDENT,
        the mocked grader image) and the OLD X commit of the fixture world as its x_commit (the plan reference tree)."""
        from bench.tests import test_m76_b4b1_impl_wave2 as T2
        doc = json.loads((T.REPO / "benchmark/results/m76/wave2.tg2/run/v8_base.json").read_text())
        doc.update(T2.IDENT, grader_image_id="sha256:" + "f" * 64, x_commit=self.rw.old["x"])
        doc.update(override)
        rel = self.checkout / "benchmark/results/m76/wave2.tg2/run/v8_base.json"
        rel.parent.mkdir(parents=True)
        rel.write_text(T.dumps(doc))
        T.git(self.checkout, "add", "-A")
        T.git(self.checkout, "commit", "-q", "-m", "stage 3 A8 v8")

    def seams(self, ops):
        """ALIGNED (candidate 2): the refresh checks run through the ops seams (`BoxOps` always has them; a fake that omits them skips
        the checks), so the fixture's fakes carry the real ones."""
        for name in ("tree_clean_problems", "env_manifest", "refresh_env_problems"):
            setattr(ops, name, getattr(fz.BoxOps, name))
        return ops

    def ops(self):
        return self.seams(super().ops())

    def leg(self, name, state, *, inject, elapsed):
        """`Box.leg` + the refreshed legs' `arm` / `arm_commit` (candidate 2 writes them at launch; the v8 binds them)."""
        root = self.wd / "m76/p426/rehearsal.tg2/st4" / f"{name}.a1"
        (root / "items").mkdir(parents=True)
        from bench.tests import test_m76_b4b1_impl_wave2 as T2
        slot = f"tg2-p426|oc|{T2.ENTRY}|s1|rust|{T2.perm('rust')[0].split('/')[1]}"
        rec = ph.seal(dict(slot=slot, verdict="reconciled", case="kill_boundary" if "r3" in name else "completed",
                           requests=[dict(elapsed_s=elapsed, generated_tokens=40)]))
        (root / "items" / "x.json").write_text(json.dumps(rec))
        invalid = [dict(stage="done", slot=slot, reason=fz.R2_REASON)] if state == "INVALID" else []
        (root / "chain.json").write_text(json.dumps(dict(status="finished", p426_invalid=invalid, p426_dnf=[], inject=inject,
                                                         frozen_record=dict(path=fz.portable(self.manifest, self.wd),
                                                                            sha256=json.loads(self.manifest.read_text())["sha256"]))))
        ph.write_exclusive(root / "receipt.json", dict(argv={}, env={}))
        arm = "v" if "-v-" in name else "x"
        ph.write_exclusive(root / "leg.json", dict(leg=name, attempt=1, state=state, reason=fz.R2_REASON if state == "INVALID" else "",
                                                   arm=arm, arm_commit=self.heads[arm]))
        return root

    def make_positives(self):
        box = self
        from bench import p426_wave2 as W2
        from bench.tests import test_m76_b4b1_impl_wave2 as T2

        class Pos(T2.PosOps):
            def worktree_state(self, path):
                return dict(head=box.heads["x"], clean=True, gitlinks=dict(box.gitlinks))
        pos = box.seams(Pos())
        argv = ["positives", "--corpus", "tg2", "--lever", "kv", "--arm-worktree", f"x={self.roots['x']}", "--out", str(self.positives),
                "--frozen-prompt-date", T2.DATE, "--stage", "4"]
        return T.cli(W2.main, argv, ops=pos)

    def v8_argv(self, r2, r3):
        return super().v8_argv(r2, r3) + [x for a in ("x", "v") for x in ("--part1-worktree", f"{a}={self.rw.p1_roots[a]}")]


@pytest.fixture
def box(tmp_path, monkeypatch):
    return lambda **kw: RefreshBox(tmp_path, monkeypatch, **kw)


def chain_stages(b):
    """`Box.chain()` without its success asserts: (rc, err) of the first stage that refuses, else the v8's. ALIGNED (candidate 2): the
    clean / env checks also run when the rehearsal manifest and the positives are made, so a tree difference refuses there, earlier
    than the v8."""
    rc, _o, err = b.rehearsal()
    if rc:
        return rc, err
    r2 = b.leg("tg2-m76-st4-v-rehearsal-r2", "INVALID", inject="reconcile-mismatch", elapsed=300.0)
    r3 = b.leg("tg2-m76-st4-x-rehearsal-r3", "VALID", inject="stall-kill", elapsed=200.0)
    rc, _o, err = b.make_positives()
    if rc:
        return rc, err
    rc, _o, err = b.freeze(b.v8_argv(r2, r3))
    return rc, err


def refused(b, rc, err, *tokens):
    assert T.real_refusal(rc, err), (rc, err)
    assert not b.v8.exists(), "no v8 is written on a refusal"
    assert S.says(err, *tokens), f"the refusal must name {tokens}: {err}"


# ------------------------------------------------------------------------------------------------ accepted
def test_the_part1_tg2_v8_accepts_a_refreshed_family_and_records_every_proof_field(box):
    """[NEW-seam] the chain (rehearsal -> R2 / R3 -> positives on X' -> v8) succeeds on the refreshed X' / V'; the v8 is stamped part 1
    (`stage: 4`, no `part`, `corpus tg2`, arms [x, v]), carries the REFRESHED commits as `x_commit` / `v_commit`, still records
    `a7_trigger`, and holds every proof field (part 1's commits, locks, the venv manifest, the plan, the A8 identity), found by value."""
    b = box()
    rc, _o, err = b.chain()
    assert rc == 0, err
    v8 = json.loads(b.v8.read_text())
    assert v8["corpus"] == "tg2" and v8["arms"] == ["x", "v"] and v8["stage"] == 4 and "part" not in v8 and "a7_trigger" in v8
    assert v8["x_commit"] == b.rw.new["x"] != b.rw.old["x"] and v8["v_commit"] == b.rw.new["v"] != b.rw.old["v"]
    text = json.dumps(v8)
    needles = b.rw.proof_needles()
    for key in ("old_commits", "uv_lock", "bench_lock", "marker_dist", "pth"):
        for value in needles[key] if isinstance(needles[key], list) else [needles[key]]:
            assert value in text, f"{key}: {value} is not in the v8"
    assert "refresh" in v8 and "a8" in v8["refresh"], "the A8 identity proof is held"
    assert "tg2" in v8["refresh"]["plan"]["data"], "the tg2 plan is held as data (the Wave 1 items are the part-2 freeze's)"


def test_resume_accepts_the_refreshed_v8(box):
    """[NEW-seam] the sequencer's v8 load (resume) on the record the refreshed chain wrote: no refusal (the commit-equality binding to
    part 1's Wave 1 record is replaced by the proof, on resume too)."""
    b = box()
    assert b.chain()[0] == 0
    sequencer(b).load_records()


def test_the_c404_trigger_still_gates_the_refreshed_v8(box):
    """[NEW-seam] the refresh relaxes commit equality only: part 1's A7 pending still refuses the v8 (the committed readout's state),
    the refreshed family notwithstanding."""
    from bench.tests.s32_part2.test_a8_v8_candidate import sheet
    b = box(signals=sheet(A7="pending"))
    rc, _o, err = b.chain()
    refused(b, rc, err, "A7")


# ------------------------------------------------------------------------------------------------ refusals
@pytest.mark.parametrize("mutate,tokens", [
    ({"entry": True}, ("registry",)),
    ({"global": True}, ("global|top-level|mlx_port",)),
    ({"gitlink_vlm": True}, ("gitlink|mlx_vlm|mlx-vlm|pin",)),
    ({"uv_lock": "other-uv-lock\n"}, ("uv_lock|uv.lock",)),
    ({"bench_lock": "other-bench-lock\n"}, ("bench_lock|requirements-bench",)),
    ({"untracked": {"x": "sitecustomize.py"}}, ("sitecustomize.py",)),
    ({"ignored": {"v": "planted_ignored.py"}}, ("planted_ignored.py",)),
], ids=["registry-entry", "global", "gitlink", "uv-lock", "bench-lock", "untracked-file", "ignored-file"])
def test_the_v8_refuses_a_served_configuration_or_tree_difference_naming_the_field(box, mutate, tokens):
    """[NEW-seam] constraint 14 at part 1's tg2 v8: the same served-configuration and clean-tree bindings as the part-2 freeze (the v8
    is where part 1's A8 chain freezes its refreshed arms). The venv cases moved to the per-execution test below: in place a venv
    difference cannot exist at the v8."""
    b = box(mutate=mutate)
    rc, err = chain_stages(b)
    refused(b, rc, err, *tokens)


@pytest.mark.parametrize("spec,tokens", [
    (dict(version_of={"transformers": "1.1"}), ("transformers",)),
    (dict(record_flavour={"datasets": "rebuilt"}), ("datasets",)),
    (dict(extra_dists=("zzextra",)), ("zzextra",)),
    (dict(pth={"hook.pth": "import hook\n"}), ("hook.pth",)),
    (dict(interp_version="other"), ("interpreter",)),
], ids=["version", "package-bytes", "extra-distribution", "pth", "interpreter-version"])
@pytest.mark.parametrize("arm", ["x", "v"])
def test_a_venv_change_after_the_v8_stops_the_next_launch(box, spec, tokens, arm):
    """[NEW-seam] in place the venv is part 1's own: the v8 records its manifest; a change afterwards (a version, package bytes, an
    extra distribution, a `.pth`, the interpreter) stops the sequencer's next launch (`verify_world`), naming the field; control: the
    unchanged venv passes. (Replaces the freeze-time venv cases of the moved-aside flow.)"""
    b = box()
    assert b.chain()[0] == 0
    sequencer(b).verify_world()
    b.rw.mutate_venv(arm, **spec)
    with pytest.raises(W2.Stop) as exc:
        sequencer(b).verify_world()
    assert all(t in str(exc.value) for t in tokens), exc.value


def test_a_root_logs_directory_does_not_stop_the_a8_chain_or_a_launch(box):
    """[NEW-seam] P14 at part 1's A8: a root `logs/` (untracked in one refreshed worktree, ignored in the other) is accepted at the
    rehearsal / positives / v8 and at the sequencer's launch check; a nested `logs/` stops the launch."""
    b = box()
    S.RefreshWorld._plant(b.roots["x"] / "logs/mlx_vlm.log")
    b.rw.plant_ignored("v", "logs/main_model.log")
    assert b.chain()[0] == 0
    sequencer(b).verify_world()
    S.RefreshWorld._plant(b.roots["x"] / "sub/logs/x.log")
    with pytest.raises(W2.Stop) as exc:
        sequencer(b).verify_world()
    assert "sub/" in str(exc.value), exc.value


def test_a_non_canonical_part1_worktree_refuses_the_v8(box, tmp_path):
    """[NEW-seam] P13 at part 1's tg2 v8: `--part1-worktree x=<another path>` refuses naming the flag; nothing is written."""
    b = box()
    rc, _o, err = b.rehearsal()
    assert rc == 0, err
    r2 = b.leg("tg2-m76-st4-v-rehearsal-r2", "INVALID", inject="reconcile-mismatch", elapsed=300.0)
    r3 = b.leg("tg2-m76-st4-x-rehearsal-r3", "VALID", inject="stall-kill", elapsed=200.0)
    assert b.make_positives()[0] == 0
    other = b.rw.elsewhere / "m76-st4-x"
    shutil.copytree(b.roots["x"] / ".venv", other / ".venv", symlinks=True)
    argv = b.v8_argv(r2, r3)
    argv[argv.index(f"x={b.roots['x']}", argv.index("--part1-worktree"))] = f"x={other}"
    rc, _o, err = b.freeze(argv)
    refused(b, rc, err, "--part1-worktree")


@pytest.mark.parametrize("code,token", [
    ({"benchmark/bench/p426_wave2.py": ("POSITIVE_TIMEOUT_S = 2 * 3660.0", "POSITIVE_TIMEOUT_S = 2 * 3661.0")}, "timeout|POSITIVE"),
    ({"benchmark/bench/chain_core.py": ("INJECT_RUNAWAY_MAX_TOKENS = 560", "INJECT_RUNAWAY_MAX_TOKENS = 561")}, "max_tokens|budget|INJECT"),
    ({"benchmark/bench/schedules.py": ("TG2_SEED = 6501", "TG2_SEED = 6502")}, "seed|6501|6502|draw"),
], ids=["timeout", "budget", "seed"])
def test_the_v8_refuses_a_plan_difference(box, code, token):
    """[NEW-seam, ALIGNED] the sessions' plan the refreshed code derives equals the reference's (stage 3's A8 decider commit). The
    difference is an edit of the refreshed commit's code (the candidate runs each commit's own code; no ops seam)."""
    b = box(mutate={"code": code})
    rc, _o, err = b.chain()
    refused(b, rc, err, "plan", token)


@pytest.mark.parametrize("code,token", [
    ({"benchmark/run_tg2_probe.py": ("\n", "\n# changed\n")}, "run_tg2_probe"),
    ({"benchmark/opencode_plugins/toolbounds.js": ("\n", "\n// changed\n")}, "toolbounds"),
    ({"benchmark/opencode_plugins/noretry.js": ("\n", "\n// changed\n")}, "noretry"),
    ({"benchmark/opencode_bench_v2_web_tg2.json": ("{", "{\"zz\": 1,")}, "opencode_bench_v2_web_tg2"),
    ({"benchmark/m65/tg2_draw.json": ("{", "{\"zz\": 1,")}, "draw"),
], ids=["probe", "plugin-toolbounds", "plugin-noretry", "carrier", "draw"])
def test_the_v8_refuses_an_a8_file_difference_naming_it(box, code, token):
    """[NEW-seam, ALIGNED] for A8 the tg2 carrier, probe code, plugins and draw files of the refreshed commit equal the reference's
    (the candidate compares their shas as plan data, `plan.tg2.files` / `pins`), each refusal naming the file."""
    b = box(mutate={"code": code})
    rc, _o, err = b.chain()
    refused(b, rc, err, token)


@pytest.mark.parametrize("key,value", [("probe_code_sha256", "e" * 64), ("scaffold_policy_sha256", "e" * 64),
                                       ("generation_identity_sha256", "e" * 64), ("grader_image_id", "sha256:" + "e" * 64)])
def test_the_v8_refuses_an_a8_identity_field_difference_naming_it(box, key, value):
    """[NEW-seam, ALIGNED] the C397 identity fields (probe / scaffold / generation identity, grader image) equal what stage 3's A8
    decider recorded: the fixture's stage-3 v8 holds another value for ONE field; the refusal names it (`refresh.a8.<key>`)."""
    b = box(s3_override={key: value})
    rc, _o, err = b.chain()
    refused(b, rc, err, key)


def test_the_suite_receipt_binds_the_refreshed_x_commit(box, tmp_path):
    """[NEW-seam] "Suite receipts bind the refreshed commits (the X' gate for part 1's tg2 v8)": a PASS receipt for part 1's X commit
    (not the live X') refuses; control: the receipt for X' is the accepted chain above."""
    b = box()
    b.receipt.write_text(json.dumps(dict(repo="stack", sha=b.rw.old["x"], verdict="PASS", policy_digest="d" * 64)))
    rc, _o, err = b.chain()
    refused(b, rc, err, "receipt")


def test_resume_refuses_a_v8_missing_a_proof_field(box):
    """[NEW-seam] "any missing field refuses, naming it": the v8 re-sealed without the field(s) holding part 1's venv manifest is
    refused when the sequencer loads it (nothing runs from it)."""
    b = box()
    assert b.chain()[0] == 0
    doc = json.loads(b.v8.read_text())
    cut, dropped = S.drop_keys_containing(doc, S.MARKER_DIST)
    assert dropped
    b.v8.unlink()
    ph.write_exclusive(b.v8, {k: v for k, v in cut.items() if k not in ("sha256", "created")})
    with pytest.raises(fz.Refusal):
        sequencer(b).load_records()
