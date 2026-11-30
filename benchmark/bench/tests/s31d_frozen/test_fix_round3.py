"""S31-P13 fix round 3 (candidate 4): root-spoofing of the stage classifier through `p426_leg --workdir`.

Finding: `--workdir` was trusted as the classification root. A false `--workdir` — an ancestor of a stage-3 path that contains
`m76/p426/st4` — made a stage-3 receipt directory classify as stage 4, and the later workdir guard then wrote a NOT_STARTED receipt
into the stage-3 namespace. Candidate 4 checks `--workdir` against `$STACK_WORKDIR` (resolved) first and classifies against
`$STACK_WORKDIR`; a mismatch or an unset variable refuses (rc 2) with nothing written.

[FIX] = the spoof / unset cases (a candidate that trusts `--workdir` lets them reach the receipt writer); [INV] = the honest case
still reaches the stage refusal, and a same-stage honest call is not refused by the new check."""
from __future__ import annotations

import pytest

from bench import p426_leg as L
from bench.tests.s31d_frozen import support as T
from bench.tests.s31d_frozen.test_stage_binding import wd  # noqa: F401  (fixture: STACK_WORKDIR = tmp_path)


def argv(workdir, receipts, stage, arm=None):
    arm = arm or ("v" if stage == 4 else "x")
    return ["--axis", "math500", "--arm", arm, "--block", "1", "--stack-root", str(workdir / "worktrees" / f"m76-st4-{arm}"),
            "--workdir", str(workdir), "--receipt-dir", str(receipts), "--build", "s4" if stage == 4 else "s3", "--lever", "kv",
            "--stage", str(stage)]


def untouched(*paths):
    return all(not p.exists() for p in paths)


def test_fix_a_spoofed_workdir_cannot_make_a_stage3_receipt_dir_stage4(wd):
    """[FIX] the finding: real `$STACK_WORKDIR` = wd; `--workdir wd/sub` makes `wd/sub/m76/p426/st4/r` look like stage 4's scratch,
    though under the real root it is a stage-3 (unrooted) path. The leg refuses (rc 2, naming the workdir) and writes nothing —
    no receipt directory, no NOT_STARTED receipt."""
    spoof = wd / "sub"
    receipts = spoof / "m76" / "p426" / "st4" / "r"
    rc, _o, err = T.cli(L.main, argv(spoof, receipts, 4))
    assert rc == 2 and "workdir" in err.lower() and "unrecognized" not in err, err
    assert untouched(spoof, receipts)


def test_fix_a_spoofed_workdir_cannot_make_a_stage4_receipt_dir_stage3(wd):
    """[FIX] the mirror: `--workdir wd/m76/p426` makes the REAL stage-4 scratch `wd/m76/p426/st4/r` classify as stage 3, so a
    stage-3 leg would write into stage 4's namespace. It refuses and the stage-4 scratch is not created."""
    spoof = wd / "m76" / "p426"
    receipts = wd / "m76" / "p426" / "st4" / "r"
    rc, _o, err = T.cli(L.main, argv(spoof, receipts, 3))
    assert rc == 2 and "workdir" in err.lower() and "unrecognized" not in err, err
    assert untouched(wd / "m76", receipts)


@pytest.mark.parametrize("stage,sub", [(4, "m76/p426/st4/r"), (3, "m76/p426/r")], ids=["stage-4", "stage-3"])
def test_fix_an_unset_stack_workdir_refuses_with_nothing_written(wd, monkeypatch, stage, sub):
    """[FIX] without `$STACK_WORKDIR` there is no classification root: even honest-looking paths refuse (rc 2), nothing written."""
    monkeypatch.delenv("STACK_WORKDIR", raising=False)
    receipts = wd / sub
    rc, _o, err = T.cli(L.main, argv(wd, receipts, stage))
    assert rc == 2 and "unrecognized" not in err and ("stack_workdir" in err.lower() or "workdir" in err.lower()), err
    assert untouched(wd / "m76", receipts)


@pytest.mark.parametrize("stage,sub", [(4, "m76/p426/o3/receipts"), (3, "m76/p426/st4/o4/receipts")], ids=["st4-into-st3", "st3-into-st4"])
def test_inv_the_correct_workdir_still_reaches_the_cross_stage_refusal(wd, stage, sub):
    """[INV] with `--workdir` = `$STACK_WORKDIR` the new check passes and the existing stage refusal is what stops the leg (the message
    is the stage rule's, not a workdir mismatch), writing nothing."""
    receipts = wd / sub
    rc, _o, err = T.cli(L.main, argv(wd, receipts, stage))
    assert rc == 2 and "stage" in err.lower() and "unrecognized" not in err, err
    assert "$stack_workdir" not in err.lower() and untouched(wd / "m76", receipts)


def test_inv_a_symlinked_spelling_of_the_real_workdir_is_the_same_workdir(wd, tmp_path_factory):
    """[INV] the comparison is on resolved paths: a link to `$STACK_WORKDIR` passed as `--workdir` is not a mismatch (it still hits the
    stage refusal for a cross-stage receipt dir, and writes nothing)."""
    link = tmp_path_factory.mktemp("lnk") / "wd-link"
    link.symlink_to(wd, target_is_directory=True)
    receipts = wd / "m76" / "p426" / "o3" / "receipts"
    rc, _o, err = T.cli(L.main, argv(link, receipts, 4))
    assert rc == 2 and "stage" in err.lower() and untouched(wd / "m76", receipts), err
