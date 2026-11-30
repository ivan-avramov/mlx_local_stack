"""S31-P13 fix round 2 (candidate 3): a failing-case test for each adopted cold-verify finding P3–P8.

P3 `path_stage` classifies only BELOW its explicit roots (`benchmark/results/`, `$STACK_WORKDIR`), never by an `st4` ancestor.
P4 stage-4 `sequence.json` / amendment / host-env records carry `stage: 4`, validated at load and at publish.
P5 a wrong-stage `--receipt-dir` refuses before any receipt is written.
P6 `--shipped-ref` must resolve to `refs/heads/main`.
P7 stage-4 producers enforce `$STACK_WORKDIR/worktrees/m76-st4-<arm>` before any leg.
P8 an explicit `--stage` (3 included) with `--lever mtp` refuses.

Classes: [FIX] reproduces the failure the finding names (red on candidate 2's behaviour where it is reproducible from the code the
finding names; the reasoning is in each docstring); [INV] a positive control that must stay green. Hermetic: temp repositories, no
leg, no server."""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import p426_freeze as fz
from bench import p426_harvest as H
from bench import p426_hooks as ph
from bench import p426_leg as L
from bench import p426_plan as PL
from bench import p426_signals as S
from bench import p426_verify as V
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests.s31d_frozen import support as T
from bench.tests.s31d_frozen.test_stage_binding import check, w1_argv, w2_argv, verify_argv, wd  # noqa: F401  (fixture `wd`)


# ------------------------------------------------------------------------------------------------ P3: classify below the roots
def test_fix_p3_a_stage3_results_path_under_an_unrelated_st4_ancestor_is_stage3(tmp_path):
    """[FIX] candidate 2 called any path with an `st4` component stage 4, so `…/st4/<checkout>/benchmark/results/m76/B8.json`
    (stage 3's file) was stage 4's; classified below `benchmark/results/` only, it is stage 3 and `m76/st4/…` below it is stage 4."""
    base = tmp_path / "st4" / "checkout" / "benchmark" / "results" / "m76"
    s3, s4 = base / "B8.json", base / "st4" / "B8.json"
    s3.parent.mkdir(parents=True)
    s4.parent.mkdir()
    assert PL.path_stage(s3) == 3 and PL.path_stage(s4) == 4
    assert PL.stage_path_problems(3, s3) == [] and PL.stage_path_problems(4, s4) == []
    assert PL.stage_path_problems(4, s3) and PL.stage_path_problems(3, s4)             # a stage-4 output never lands on stage 3's


@pytest.mark.parametrize("rel,stage", [
    ("m76/p426/frozen.s3.json", 3), ("m76/p426/st4/frozen.s4.json", 4), ("m76/p426/rehearsal/st4/r", 4),
    ("m76/p426/rehearsal/r", 3), ("worktrees/m76-st4-x", 4), ("worktrees/m76-x", 3), ("m76/p426/ob", 3),
])
def test_fix_p3_a_workdir_under_an_st4_ancestor_classifies_below_the_workdir(tmp_path, rel, stage):
    """[FIX] the same for `$STACK_WORKDIR`: with the workdir itself under a directory named `st4`, only the part below it counts."""
    workdir = tmp_path / "st4" / "wd"
    path = workdir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    assert PL.path_stage(path, workdir=workdir) == stage, rel


def test_fix_p3_the_stage_markers_above_a_root_do_not_count_for_wave2_scratch(tmp_path):
    """[FIX] a stage-3 `--out-base` under a workdir whose own path holds `st4` is accepted by stage 3 and refused by stage 4."""
    workdir = tmp_path / "st4" / "wd"
    out = workdir / "m76" / "p426" / "ob"
    assert PL.stage_path_problems(3, out, "--out-base", workdir=workdir) == []
    assert PL.stage_path_problems(4, out, "--out-base", workdir=workdir)


def test_fix_p3_a_stage4_verify_output_never_lands_on_stage3s_b8_under_an_st4_ancestor(tmp_path, monkeypatch):
    """[FIX] end to end: the committed stage-3 tree copied below an `st4`-named ancestor; `verify --stage 4 --out <its B8.json>`
    refuses (candidate 2 saw the ancestor and let it through) and the file is untouched."""
    from bench import generate

    rows = T.real_stage3_world(tmp_path / "st4" / "c")
    (rows / "m76" / "st4").mkdir()
    monkeypatch.setattr(generate, "results_root", lambda: rows)
    target = rows / "m76" / "B8.json"
    before = target.read_bytes()
    rc, _o, err = T.cli(V.main, verify_argv(rows, target, 4))
    assert rc == 2 and "stage" in err.lower() and "unrecognized" not in err, err
    assert target.read_bytes() == before


# ------------------------------------------------------------------------------------------------ P4: stage-stamped run records
def seq_args(wd, stage, base):
    argv = w2_argv(wd, "x,v" if stage == 4 else "n16,x", stage=stage, base=base)
    a = W2.parse_args(argv)
    W2.check_args(a, wd)
    return a


def sequencer(wd, stage, base):
    return W2.Sequencer(seq_args(wd, stage, base), SimpleNamespace(), time.time, lambda s: None, wd)


def test_fix_p4_a_stage3_sequence_json_in_the_stage4_scratch_refuses_at_load(wd):
    """[FIX] a `sequence.json` without `stage` (stage 3's) found in a stage-4 out-base refuses when the sequencer loads it."""
    out = wd / "m76/p426/st4/wave2/ob"
    out.mkdir(parents=True)
    W2.write_sequence(out, W2.read_sequence(out))                       # a stage-3-shaped state file
    with pytest.raises(fz.Refusal, match="stage"):
        sequencer(wd, 4, "m76/p426/st4/wave2/ob")


def test_fix_p4_a_stage4_sequence_json_in_the_stage3_scratch_refuses_at_load(wd):
    """[FIX] the reverse: `stage: 4` in a stage-3 out-base."""
    out = wd / "m76/p426/ob"
    out.mkdir(parents=True)
    W2.write_sequence(out, dict(W2.read_sequence(out), stage=4))
    with pytest.raises(fz.Refusal, match="stage"):
        sequencer(wd, 3, "m76/p426/ob")


def test_inv_p4_a_fresh_stage4_sequence_is_stamped_and_resumes(wd):
    """[INV] a new stage-4 sequence carries `stage: 4`; reloading it under stage 4 is fine; stage 3's carries no field."""
    s4 = sequencer(wd, 4, "m76/p426/st4/wave2/ob")
    assert s4.seq["stage"] == 4
    s4.save()
    assert json.loads((wd / "m76/p426/st4/wave2/ob/sequence.json").read_text())["stage"] == 4
    assert sequencer(wd, 4, "m76/p426/st4/wave2/ob").seq["stage"] == 4
    s3 = sequencer(wd, 3, "m76/p426/ob")
    assert "stage" not in s3.seq


@pytest.mark.parametrize("what", ["amendment.json", "host_env.json", "v8_base.json"])
def test_fix_p4_a_wrong_stage_amendment_host_env_or_v8_refuses(wd, what):
    """[FIX] a record of the other stage (no `stage` under stage 4; `stage: 4` under stage 3) refuses at the sequencer's load check
    for amendments, the host-env baseline and v8 alike; the right stage passes."""
    s4, s3 = sequencer(wd, 4, "m76/p426/st4/wave2/ob"), sequencer(wd, 3, "m76/p426/ob")
    with pytest.raises(fz.Refusal):
        s4.check_record_stage({"kind": "x"}, what)
    with pytest.raises(fz.Refusal):
        s4.check_record_stage({"kind": "x", "stage": 3}, what)
    with pytest.raises(fz.Refusal):
        s3.check_record_stage({"kind": "x", "stage": 4}, what)
    s4.check_record_stage({"kind": "x", "stage": 4}, what)
    s3.check_record_stage({"kind": "x"}, what)


def _scrub(tmp_path):
    return H.Scrub(workdir=tmp_path / "wd", repo=tmp_path / "main", home=tmp_path / "home", user="zz-nobody", hosts=())


@pytest.mark.parametrize("ns,doc,ok", [
    ("wave2.st4", dict(kind="k", n=1), False),                    # a stage-3-shaped record into the stage-4 namespace
    ("wave2", dict(kind="k", n=1, stage=4), False),               # a stage-4 record into stage 3's
    ("wave2.st4", dict(kind="k", n=1, stage=4), True),
    ("wave2", dict(kind="k", n=1), True),
])
def test_fix_p4_publish_binds_a_record_to_its_namespaces_stage(tmp_path, ns, doc, ok):
    """[FIX] publication is stage-bound: a record of the other stage raises and writes nothing; the right one publishes."""
    src = tmp_path / "src" / "host_env.json"
    src.parent.mkdir()
    src.write_text(json.dumps(ph.seal(doc)))
    main = tmp_path / "main"
    main.mkdir()
    dest = main / "benchmark" / "results" / "m76" / ns / "run" / "host_env.json"
    if ok:
        H.publish_run_files_kv([src], main_root=main, scrub=_scrub(tmp_path), namespace=ns)
        assert dest.is_file()
    else:
        with pytest.raises(H.HarvestError, match="stage"):
            H.publish_run_files_kv([src], main_root=main, scrub=_scrub(tmp_path), namespace=ns)
        assert not dest.exists()
        assert not list(main.rglob("*.stage")) and not list(main.rglob("host_env.json"))


# ------------------------------------------------------------------------------------------------ P5: receipt dir
def leg_argv(wd, stage, receipts, arm="v"):
    argv = ["--axis", "math500", "--arm", arm, "--block", "1", "--stack-root", str(wd / "worktrees" / f"m76-st4-{arm}"), "--workdir", str(wd),
            "--receipt-dir", str(receipts), "--build", "s4" if stage == 4 else "s3", "--lever", "kv"]
    return argv + (["--stage", str(stage)] if stage else [])


@pytest.mark.parametrize("stage,sub", [(4, "m76/p426/o3/receipts"), (3, "m76/p426/st4/o4/receipts")], ids=["st4-into-st3", "st3-into-st4"])
def test_fix_p5_a_wrong_stage_receipt_dir_refuses_and_writes_nothing(wd, stage, sub):
    """[FIX] `p426_leg` refuses a receipt directory of the other stage before any receipt, log or directory is written."""
    receipts = wd / sub
    arm = "v" if stage == 4 else "x"
    rc, _o, err = T.cli(L.main, leg_argv(wd, stage, receipts, arm))
    assert rc == 2 and "stage" in err.lower() and "unrecognized" not in err, err
    assert not receipts.exists() and not receipts.parent.exists()


def test_inv_p5_a_same_stage_receipt_dir_passes_the_cross_stage_check(wd):
    """[INV] positive control on the check itself (the leg would go on to its own pre-checks)."""
    for stage, sub in ((4, "m76/p426/st4/o/receipts"), (3, "m76/p426/o/receipts")):
        args = SimpleNamespace(stage=stage, receipt_dir=str(wd / sub), stack_root=None, stack_root_off=None, workdir=str(wd))
        assert L._cross_stage_problems(args, workdir=wd) == []            # round 3: the verified $STACK_WORKDIR is passed in
        other = SimpleNamespace(**dict(vars(args), stage=3 if stage == 4 else 4))
        assert L._cross_stage_problems(other, workdir=wd)


# ------------------------------------------------------------------------------------------------ P6: --shipped-ref
def main_branch_world(tmp_path):
    w = T.Stage4Repo(tmp_path)
    T.git(w.repo, "update-ref", "refs/heads/main", w.m)                    # `main` = the shipped commit; X, V and the base are elsewhere
    return w


def frozen_record(w, ref):
    roots = {a: w.roots[a] for a in ("n16", "x", "v")}
    return PL.st4_frozen_record(roots, w.repo, PL.p426_ids.ENTRY, ref)


@pytest.mark.parametrize("which", ["x-sha", "v-sha", "base-sha", "x-branch", "nonexistent", "head-parent"])
def test_fix_p6_an_arbitrary_shipped_ref_refuses(tmp_path, which):
    """[FIX] "shipped" is what `refs/heads/main` points to: any ref resolving elsewhere (an arm commit, the base, a branch at an arm,
    nothing) refuses, naming `--shipped-ref`."""
    w = main_branch_world(tmp_path)
    T.git(w.repo, "branch", "x-branch", w.x)
    ref = dict({"x-sha": w.x, "v-sha": w.v, "base-sha": w.base, "x-branch": "x-branch", "nonexistent": "no-such-ref",
                "head-parent": f"{w.x}^"})[which]
    with pytest.raises(ValueError, match="shipped"):
        frozen_record(w, ref)


def test_fix_p6_a_missing_main_branch_refuses(tmp_path):
    """[FIX] with no `refs/heads/main` there is no shipped commit, whatever ref is named."""
    w = main_branch_world(tmp_path)
    T.git(w.repo, "branch", "-m", "main", "trunk")
    with pytest.raises(ValueError, match="main"):
        frozen_record(w, w.m)


@pytest.mark.parametrize("ref", ["main", "refs/heads/main"])
def test_inv_p6_the_main_branch_passes_the_ref_check(tmp_path, ref):
    """[INV] naming `main` is accepted by the ref check: whatever the record build then does, it is not a `--shipped-ref` refusal."""
    w = main_branch_world(tmp_path)
    try:
        record, _states = frozen_record(w, ref)
    except ValueError as exc:
        assert "--shipped-ref" not in str(exc), exc
    except Exception:                                   # noqa: BLE001 — a later, unrelated failure of the fixture's arm states
        pass
    else:
        assert record["shipped"]["main_commit"] == w.m and record["shipped"]["ref"] == "main"


# ------------------------------------------------------------------------------------------------ P7: worktrees/m76-st4-<arm>
BAD_TREES = {
    "wrong-basename": lambda wd, arm: wd / "worktrees" / f"stage4-{arm}",
    "outside-worktrees": lambda wd, arm: wd / "elsewhere" / f"m76-st4-{arm}",
    "stage3-name": lambda wd, arm: wd / "worktrees" / f"m76-{arm}",
    "nested": lambda wd, arm: wd / "worktrees" / "sub" / f"m76-st4-{arm}",
}


@pytest.mark.parametrize("bad", sorted(BAD_TREES))
def test_fix_p7_wave1_refuses_a_wrongly_placed_stage4_worktree_before_any_leg(wd, bad):
    """[FIX] stage 4 on worktrees that are not `$STACK_WORKDIR/worktrees/m76-st4-<arm>` stops before any leg, whatever the record says
    (no leg, no receipt, `nothing launched`)."""
    argv = w1_argv(wd, "x,v", stage=4)
    argv = [a.replace(f"{wd}/worktrees/m76-st4-x", str(BAD_TREES[bad](wd, "x"))) if a.startswith("x=") else a for a in argv]
    rc, _o, err = T.cli(W1.main, argv)
    log = (wd / "m76/p426/st4/out/sequence.log").read_text() if (wd / "m76/p426/st4/out/sequence.log").exists() else ""
    assert (rc == 2 and "worktree" in err.lower()) or (rc == 1 and "worktree" in log and "nothing launched" in log), (rc, err, log[-300:])
    assert not list((wd / "m76/p426/st4/out").rglob("*.receipt.json")) and not list((wd / "m76/p426/st4/out").glob("*.stdout"))


def test_fix_p7_the_worktree_rule_itself(wd):
    """[FIX] `stage_worktree_problems`: exactly `<workdir>/worktrees/m76-st4-<arm>` passes; every other placement is a problem naming it."""
    good = {a: wd / "worktrees" / f"m76-st4-{a}" for a in ("n16", "x", "v")}
    assert PL.stage_worktree_problems(4, good, wd) == []
    assert PL.stage_worktree_problems(3, {"x": wd / "anything"}, wd) == []             # stage 3: no rule
    for name, make in BAD_TREES.items():
        bad = dict(good, x=make(wd, "x"))
        problems = PL.stage_worktree_problems(4, bad, wd)
        assert problems and any("m76-st4-x" in p for p in problems), (name, problems)
    swapped = dict(good, x=good["v"], v=good["x"])
    assert PL.stage_worktree_problems(4, swapped, wd), "the arm names its own basename"


def test_fix_p7_a_symlink_into_worktrees_is_resolved(wd):
    """[FIX] the rule is on the resolved path: a link named `m76-st4-x` elsewhere that points outside `worktrees/` refuses."""
    (wd / "worktrees").mkdir()
    real = wd / "elsewhere" / "tree"
    real.mkdir(parents=True)
    (wd / "worktrees" / "m76-st4-x").symlink_to(real, target_is_directory=True)
    assert PL.stage_worktree_problems(4, {"x": wd / "worktrees" / "m76-st4-x"}, wd)


@pytest.mark.parametrize("bad", ["wrong-basename", "outside-worktrees"])
def test_fix_p7_wave2_refuses_a_wrongly_placed_stage4_worktree_before_any_leg(wd, bad):
    """[FIX] the tg1 sequencer's load refuses it before a leg (`Sequencer.load_records`)."""
    seq = sequencer(wd, 4, "m76/p426/st4/wave2/ob")
    seq.worktrees = dict(seq.worktrees, x=BAD_TREES[bad](wd, "x"))
    with pytest.raises(fz.Refusal, match="worktree"):
        seq.load_records()


def test_inv_p7_wave2_accepts_the_canonical_worktrees_up_to_the_records(wd):
    """[INV] with canonical worktrees the worktree rule passes and the load goes on to the records (missing here: a different refusal)."""
    seq = sequencer(wd, 4, "m76/p426/st4/wave2/ob")
    with pytest.raises(fz.Refusal) as e:
        seq.load_records()
    assert "worktree" not in str(e.value).lower()


# ------------------------------------------------------------------------------------------------ P8: --lever mtp with --stage
@pytest.mark.parametrize("stage", ["3", "4"])
def test_fix_p8_an_explicit_stage_with_lever_mtp_refuses_everywhere(wd, stage):
    """[FIX] `--stage 3` is a stage too: under `--lever mtp` every producer / consumer refuses an explicit value (candidate 2
    normalised 3 to the default first and let it through)."""
    lever_flag = "kv flag"
    rc, _o, err = T.cli(W1.main, ["--build", "s2", "--stack-root-off", str(wd / "a"), "--stack-root-on", str(wd / "b"), "--main-root",
                                  str(wd / "main"), "--workdir", str(wd), "--out", str(wd / "out"), "--stage", stage])
    assert rc == 2 and lever_flag in err and not (wd / "out").exists(), err
    with pytest.raises(fz.Refusal, match=lever_flag):
        check(wd, ["run", "--lever", "mtp", "--worktree-off", str(wd / "a"), "--worktree-on", str(wd / "b"), "--out-base",
                   str(wd / "p426" / "ob"), "--record-dir", str(wd / "rec"), "--stage", stage])
    with pytest.raises(fz.Refusal, match=lever_flag):
        fz.parse_args(["v8", "--off-worktree", "a", "--on-worktree", "b", "--out", "o", "--rehearsal-manifest", "m", "--r2", "r2",
                       "--r3", "r3", "--r1-off", "a", "--r1-on", "b", "--stage", stage])
    rc, _o, err = T.cli(L.main, ["--axis", "math500", "--arm", "on", "--block", "1", "--stack-root", str(wd / "t"), "--workdir", str(wd),
                                 "--receipt-dir", str(wd / "r"), "--stage", stage])
    assert rc == 2 and lever_flag in err and not (wd / "r").exists(), err
    rc, _o, err = T.cli(V.main, ["--lever", "mtp", "all", "--results-root", str(wd), "--rows-root", str(wd), "--repo", str(T.REPO), "--out",
                                 str(wd / "B8.json"), "--stage", stage])
    assert rc == 2 and lever_flag in err and not (wd / "B8.json").exists(), err
    rc, _o, err = T.cli(S.main, ["all", "--lever", "mtp", "--results-root", str(wd), "--rows-root", str(wd), "--b8",
                                 str(T.M76 / "B8.json"), "--out-md", str(wd / "S.md"), "--out-json", str(wd / "S.json"), "--stage", stage])
    assert rc == 2 and "--stage" in err and "kv" in err and not (wd / "S.md").exists(), err      # signals words it "the lever-kv sheet's"


def test_inv_p8_no_stage_with_lever_mtp_is_unchanged(wd):
    """[INV] without `--stage`, `--lever mtp` still parses (the P426 path is untouched)."""
    a = fz.parse_args(["v8", "--off-worktree", "a", "--on-worktree", "b", "--out", "o", "--rehearsal-manifest", "m", "--r2", "r2",
                       "--r3", "r3", "--r1-off", "a", "--r1-on", "b"])
    assert a.lever == "mtp" and a.stage is None
