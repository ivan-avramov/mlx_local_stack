"""S31-P13 acceptance 3 (and the refusal half of 1): the pair rule and the stage binding at every producer / consumer entry point.

Stage 3 keeps refusing any pair naming V (S23-P49); stage 4 allows exactly (x, v) and refuses every other pair; `--stage` is 3 or 4 and
a KV-lever flag; a record, B8, output path or namespace of the other stage refuses (never overwrites); A8 / tg2 keeps refusing V.

[INV] passes on the baseline; [NEW] needs `--stage` (fails on the baseline: the flag does not exist); [FIX] the failure the spec fixes.
Every refusal assertion rejects an argparse 'unrecognized arguments' as a stand-in (`support.stage_refusal`), so a baseline never
passes a [NEW] refusal test for the wrong reason."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import p426_freeze as fz
from bench import p426_panel as P
from bench import p426_signals as S
from bench import p426_verify as V
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests.s31d_frozen import support as T

PAIR_IDS = [f"{a},{b}" for a, b in T.OTHER_PAIRS]


def stage_refusal(rc, err):
    lowered = err.lower()
    return (rc == 2 and ("st4" in lowered or "stage" in lowered) and "unrecognized arguments" not in lowered and "invalid choice" not in lowered
            and "error: argument --stage" not in lowered)


@pytest.fixture
def wd(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    return tmp_path


# ------------------------------------------------------------------------------------------------ Wave 1 sequencer
OUT4 = "m76/p426/st4/out"                     # spec v1.2: the stage-4 scratch; stage 3's `--out` is free


def w1_argv(wd, pair, stage=None, build=None, lever="kv", out=None, extra=()):
    """Stage 4 (spec v1.2): the N16 base worktree `--arm-root n16=` is part of the interface, worktrees are `m76-st4-<arm>`, `--out`
    lies under `$STACK_WORKDIR/m76/p426/st4/`."""
    arms = pair.split(",")
    stage_flags = [] if stage is None else ["--stage", str(stage)]
    build = build or ("s4" if stage == 4 else "s3")
    root_arms = list(dict.fromkeys(arms + (["n16"] if stage == 4 else [])))
    roots = [x for a in root_arms for x in ("--arm-root", f"{a}={wd}/worktrees/m76-st4-{a}")]
    return ["--lever", lever, "--build", build, "--pair", pair, *roots, "--main-root", str(wd / "main"), "--workdir", str(wd),
            "--out", str(out or wd / (OUT4 if stage == 4 else "out")), *stage_flags, *extra]


def test_inv_wave1_stage3_refuses_v(wd):
    """[INV] the baseline: a pair naming V refuses before anything runs (S23-P49)."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v"))
    assert rc == 2 and T.STAGE3_ONLY_REFUSAL in err and not (wd / "out").exists()


@pytest.mark.parametrize("pair", ["x,v", "n16,v"])
def test_new_wave1_explicit_stage3_still_refuses_v(wd, pair):
    """[NEW] `--stage 3` is stage 3: V still refuses, nothing is created."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, pair, stage=3))
    assert rc == 2 and T.STAGE3_ONLY_REFUSAL in err and "unrecognized" not in err and not (wd / "out").exists()


def test_new_wave1_stage4_accepts_x_v_and_reads_only_the_stage4_record(wd):
    """[NEW] (x, v) under stage 4 (with the N16 base root, `--out` under the st4 scratch) passes the pair gate and stops at the next
    gate, the missing STAGE-4 frozen record (`$STACK_WORKDIR/m76/p426/st4/…`), logging that path — never stage 3's `frozen.s3.json`."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", stage=4))
    assert rc == 1, err
    log = (wd / OUT4 / "sequence.log").read_text()
    assert "m76/p426/st4/" in log and "frozen.s3.json" not in log and "missing" in log


@pytest.mark.parametrize("a,b", T.OTHER_PAIRS, ids=PAIR_IDS)
def test_new_wave1_stage4_refuses_every_other_pair(wd, a, b):
    """[NEW] stage 4 allows exactly (x, v): every other pair refuses at preflight as a PAIR refusal (the text names the pair rule —
    stage 4's own or the KV-pair table's), nothing is created."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, f"{a},{b}", stage=4))
    assert rc == 2 and "pair" in err.lower() and "unrecognized" not in err and not (wd / OUT4).exists(), err


@pytest.mark.parametrize("stage", ["5", "0", "x"])
def test_new_wave1_stage_is_3_or_4(wd, stage):
    """[NEW] `--stage` takes 3 or 4 only."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "n16,x") + ["--stage", stage])
    assert rc == 2 and not (wd / "out").exists() and "unrecognized" not in err


def test_new_wave1_stage4_is_a_kv_lever_flag(wd):
    """[NEW] `--lever mtp` has no stage: `--stage 4` under it refuses (and `--stage 3` is the only value `mtp` could take)."""
    argv = ["--build", "s2", "--stack-root-off", str(wd / "a"), "--stack-root-on", str(wd / "b"), "--main-root", str(wd / "main"),
            "--workdir", str(wd), "--out", str(wd / "out"), "--stage", "4"]
    rc, _o, err = T.cli(W1.main, argv)
    assert stage_refusal(rc, err) and not (wd / "out").exists(), err


def test_new_wave1_stage4_runs_on_build_s4_only(wd):
    """[NEW] (inferred from constraint 2, see report) stage 4 on the stage-3 build label refuses; stage 3 on `s4` is the A8 rerun
    build's and stays as today (not asserted here)."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", stage=4, build="s3"))
    assert stage_refusal(rc, err) and not (wd / "out").exists(), err


def _record(**over):
    return dict({"build": "s4", "lever": "kv", "arms": ["n16", "x", "v"]}, **over)


@pytest.mark.parametrize("stamp", [{}, {"stage": 3}], ids=["no-stage", "stage-3"])
def test_new_wave1_stage4_refuses_a_stage3_frozen_record(wd, stamp):
    """[NEW] a frozen record without `stage` (= stage 3) or stamped 3 at the stage-4 record path refuses on the stage binding."""
    path = wd / "m76" / "p426" / "st4" / "frozen.s4.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_record(**stamp)))
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", stage=4))
    log = (wd / OUT4 / "sequence.log").read_text() if (wd / OUT4 / "sequence.log").exists() else ""
    assert rc == 1 and "stage" in (log + err).lower() and "nothing launched" in log


def test_new_wave1_stage3_refuses_a_stage4_frozen_record(wd):
    """[NEW] the reverse: a record stamped `stage: 4` where stage 3 reads refuses."""
    path = wd / "m76" / "p426" / "frozen.s3.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_record(build="s3", stage=4)))
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "n16,x", stage=3))
    log = (wd / "out" / "sequence.log").read_text() if (wd / "out" / "sequence.log").exists() else ""
    assert rc == 1 and "stage" in (log + err).lower() and "nothing launched" in log


def test_new_wave1_one_out_directory_belongs_to_one_stage(wd):
    """[NEW] stage is an identity separate from build: an `--out` claimed by a stage-3 run on build s4 (the A8 rerun build, marker
    `kv:s4`) refuses a stage-4 run on the same build."""
    out = wd / "m76" / "p426" / "st4" / "claimed"             # inside the stage-4 scratch: only the claim can refuse it
    assert W1.claim_out(out, "kv:s4") is None
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", stage=4, out=out))
    assert rc == 2 and "unrecognized" not in err and not (out / "sequence.log").exists(), err


# ------------------------------------------------------------------------------------------------ Wave 2 (tg1) sequencer
def w2_argv(wd, pair, stage=None, corpus="tg1", lever="kv", base=None, cmd="run"):
    """Stage 4 (spec v1.2): worktrees `m76-st4-<arm>`, `--out-base` under `$STACK_WORKDIR/m76/p426/st4/wave2/`, the record directory
    in the stage-4 scratch."""
    arms = pair.split(",")
    base = base or ("m76/p426/st4/wave2/ob" if stage == 4 else "m76/p426/ob")
    arm_flags = [x for a in arms for x in ("--arm-worktree", f"{a}={wd}/worktrees/m76-st4-{a}")]
    return [cmd, "--lever", lever, "--pair", pair, *arm_flags, "--corpus", corpus, "--out-base", str(wd / base),
            "--record-dir", str(wd / ("m76/p426/st4/rec" if stage == 4 else "rec")), *([] if stage is None else ["--stage", str(stage)])]


def check(wd, argv):
    a = W2.parse_args(argv)
    W2.check_args(a, wd)
    return a


def refuses(wd, argv):
    """The Refusal text of `check` (a baseline's argparse 'unrecognized arguments' is not accepted as the refusal)."""
    with pytest.raises(fz.Refusal) as e:
        check(wd, argv)
    assert "unrecognized" not in str(e.value) and "invalid choice" not in str(e.value), str(e.value)
    return str(e.value)


def test_inv_wave2_stage3_refuses_v(wd):
    """[INV] the baseline's S23-P49 refusal at the tg1 sequencer's preflight."""
    with pytest.raises(fz.Refusal, match="names V"):
        check(wd, w2_argv(wd, "x,v"))


def test_new_wave2_explicit_stage3_still_refuses_v(wd):
    """[NEW] `--stage 3` is stage 3."""
    with pytest.raises(fz.Refusal, match="names V"):
        check(wd, w2_argv(wd, "x,v", stage=3))


def test_new_wave2_stage4_accepts_x_v_on_tg1(wd):
    """[NEW] stage 4 (x, v) tg1 passes parse + preflight with the stage recorded as an int."""
    a = check(wd, w2_argv(wd, "x,v", stage=4))
    assert a.stage == 4 and a.arms == ("x", "v")


@pytest.mark.parametrize("a_,b_", T.OTHER_PAIRS, ids=PAIR_IDS)
def test_new_wave2_stage4_refuses_every_other_pair(wd, a_, b_):
    """[NEW] stage 4 allows exactly (x, v) at the tg1 sequencer; with correct paths the refusal is the pair rule's."""
    assert "pair" in refuses(wd, w2_argv(wd, f"{a_},{b_}", stage=4)).lower()


def test_new_wave2_stage4_corpus_tg2_with_v_refuses(wd):
    """SUPERSEDED (S32-P5 constraint 10 / C404 reverses S31-P13's "tg2 with V refuses under stage 4"). The new rule: under stage 4 part 1,
    tg2 runs exactly (x, v) (accepted at the sequencer's preflight); every other tg2 pair refuses as a pair refusal; stage 3 still refuses
    V on tg2 (its tg2 pair is (n16, x) only); part 2 refuses tg2 outright (no V − N16 on A8)."""
    base = "m76/p426/st4/wave2/tg2ob"
    a = check(wd, w2_argv(wd, "x,v", stage=4, corpus="tg2", base=base))
    assert a.stage == 4 and a.arms == ("x", "v") and a.corpus == "tg2"
    for pair in ("n16,x", "n16,v", "v,x", "x,n16", "v,n16"):
        assert "pair" in refuses(wd, w2_argv(wd, pair, stage=4, corpus="tg2", base=base)).lower(), pair
    assert "pair" in refuses(wd, w2_argv(wd, "x,v", corpus="tg2", base="m76/p426/ob")).lower()          # stage 3 still refuses V
    check(wd, w2_argv(wd, "n16,x", corpus="tg2", base="m76/p426/ob"))
    msg = refuses(wd, [*w2_argv(wd, "n16,v", stage=4, corpus="tg2", base="m76/p426/st4p2/wave2/tg2ob"), "--part", "2"])
    assert "tg2" in msg.lower()                                                                         # part 2: no tg2 at all


def test_inv_wave2_tg2_with_v_refuses_at_stage3(wd):
    """[INV] the baseline: tg2 with V refuses (stage 3 / no flag)."""
    with pytest.raises(fz.Refusal):
        check(wd, w2_argv(wd, "x,v", corpus="tg2", base="m76/p426/wave2.tg2/ob"))


def test_new_wave2_stage4_scratch_is_the_stage4_one(wd):
    """[NEW] the stage-4 `--out-base` lies under `$STACK_WORKDIR/m76/p426/st4/`; stage 3's scratch refuses under stage 4 and the
    stage-4 scratch refuses under stage 3 (never overwrites); stage 3 under its own scratch is as before."""
    refuses(wd, w2_argv(wd, "x,v", stage=4, base="m76/p426/ob"))
    refuses(wd, w2_argv(wd, "n16,x", stage=3, base="m76/p426/st4/ob"))
    check(wd, w2_argv(wd, "n16,x", stage=3, base="m76/p426/ob"))


def test_new_wave2_stage4_is_a_kv_lever_flag(wd):
    refuses(wd, ["run", "--lever", "mtp", "--worktree-off", str(wd / "a"), "--worktree-on", str(wd / "b"), "--out-base",
                 str(wd / "p426" / "ob"), "--record-dir", str(wd / "rec"), "--stage", "4"])


def test_new_wave2_main_refuses_v_under_stage4_tg2(wd, capsys):
    """SUPERSEDED (S32-P5 constraint 10 / C404). Through `main`: stage 3 refuses V on tg2 (rc 2, REFUSED, nothing created) and part 2
    refuses tg2 outright (rc 2, REFUSED, nothing created); part 1's (x, v) tg2 is no longer refused at the pair gate (it proceeds to the
    sequencer's later gates, e.g. the missing v8 — not an argparse or pair refusal)."""
    out3 = wd / "m76/p426/ob"
    rc = W2.main(w2_argv(wd, "x,v", corpus="tg2", base="m76/p426/ob"), ops=SimpleNamespace(wd=wd))
    err = capsys.readouterr().err
    assert rc == 2 and err.startswith("REFUSED") and "pair" in err.lower() and "unrecognized" not in err and not out3.exists()
    out2 = wd / "m76/p426/st4p2/wave2/tg2ob"
    rc = W2.main([*w2_argv(wd, "n16,v", stage=4, corpus="tg2", base="m76/p426/st4p2/wave2/tg2ob"), "--part", "2"], ops=SimpleNamespace(wd=wd))
    err = capsys.readouterr().err
    assert rc == 2 and err.startswith("REFUSED") and "tg2" in err.lower() and "unrecognized" not in err and not out2.exists()
    rc = W2.main(w2_argv(wd, "x,v", stage=4, corpus="tg2", base="m76/p426/st4/wave2/tg2ob"), ops=SimpleNamespace(wd=wd))
    err = capsys.readouterr().err
    assert "unrecognized" not in err and "pair" not in err.lower()


# ------------------------------------------------------------------------------------------------ freeze CLI
def fz_argv(wd, cmd, pair, stage=None, lever="kv"):
    arms = pair.split(",")
    return [cmd, "--lever", lever, "--pair", pair, *[x for a in arms for x in ("--arm-worktree", f"{a}={wd}/wt-{a}")],
            "--out", str(wd / "o.json"), *([] if stage is None else ["--stage", str(stage)]),
            *(["--out-root", str(wd / "r"), "--frozen-prompt-date", "Mon Nov 16 2026"] if cmd == "rehearsal" else
              ["--rehearsal-manifest", "m", "--r2", "r2", "--r3", "r3", "--r1-off", "a", "--r1-on", "b"])]


@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_new_freeze_stage4_accepts_x_v_only(wd, cmd):
    """[NEW] the tg1 freeze parses (x, v) under stage 4 and refuses every other pair and `--lever mtp`."""
    assert fz.parse_args(fz_argv(wd, cmd, "x,v", stage=4)).stage == 4
    for a, b in T.OTHER_PAIRS:
        with pytest.raises(fz.Refusal) as e:
            fz.parse_args(fz_argv(wd, cmd, f"{a},{b}", stage=4))
        assert "unrecognized" not in str(e.value), (a, b)


@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_new_freeze_stage_defaults_to_3(wd, cmd):
    """[NEW] the default is behavioural (spec v1.2; an internal `None` sentinel is allowed): without `--stage` and with `--stage 3`
    the parser accepts, the stage reads as 3 (None or 3) and the record's stage fields are NONE (a stage-3 record has no `stage`);
    `--stage 4` stamps `stage: 4`."""
    plain, three = fz.parse_args(fz_argv(wd, cmd, "n16,x")), fz.parse_args(fz_argv(wd, cmd, "n16,x", stage=3))
    assert getattr(plain, "stage", None) in (None, 3) and getattr(three, "stage", None) in (None, 3)
    assert "stage" not in fz._kv_fields(plain)[1] and "stage" not in fz._kv_fields(three)[1]
    assert fz._kv_fields(fz.parse_args(fz_argv(wd, cmd, "x,v", stage=4)))[1]["stage"] == 4


def test_new_freeze_stage4_is_a_kv_lever_flag(wd):
    with pytest.raises(fz.Refusal) as e:
        fz.parse_args(["v8", "--off-worktree", "a", "--on-worktree", "b", "--out", "o", "--rehearsal-manifest", "m", "--r2", "r2",
                       "--r3", "r3", "--r1-off", "a", "--r1-on", "b", "--stage", "4"])
    assert "unrecognized" not in str(e.value) and "invalid choice" not in str(e.value)


# ------------------------------------------------------------------------------------------------ consumers: output paths and records
def consumer_world(tmp_path):
    rows = T.real_stage3_world(tmp_path)
    (rows / "m76" / "st4").mkdir()
    return rows


def verify_argv(rows, out, stage, pair="x,v"):
    return ["--lever", "kv", "all", "--results-root", str(rows / "m76"), "--rows-root", str(rows), "--repo", str(T.REPO), "--pair", pair,
            "--out", str(out), *(["--stage", str(stage)] if stage is not None else [])]


def test_new_verify_stage4_never_reads_stage3_records_as_stage4(tmp_path, monkeypatch):
    """[NEW] a rows root holding only stage-3 records (made the A1 regrade's results root, so the verifier gets past that guard):
    the stage-4 verifier finds no stage-4 records and refuses (rc 2, naming the stage-4 namespace `wave1.st4`); it writes nothing —
    not even into stage 3's `B8.json`."""
    from bench import generate

    rows = consumer_world(tmp_path)
    monkeypatch.setattr(generate, "results_root", lambda: rows)
    sentinel = (rows / "m76" / "B8.json").read_bytes()
    out = rows / "m76" / "st4" / "B8.json"
    rc, _o, err = T.cli(V.main, verify_argv(rows, out, 4))
    assert stage_refusal(rc, err) and "wave1.st4" in err and not out.exists(), err
    assert (rows / "m76" / "B8.json").read_bytes() == sentinel


@pytest.mark.parametrize("stage", [3, 4])
def test_new_verify_out_path_in_the_other_stage_refuses(tmp_path, stage):
    """[NEW] an `--out` that resolves into the other stage's namespace refuses (rc 2), the existing file untouched."""
    rows = consumer_world(tmp_path)
    mine, other = ("m76", "m76/st4") if stage == 3 else ("m76/st4", "m76")
    target = rows / other / "B8.json"
    before = target.read_bytes() if target.exists() else None
    rc, _o, err = T.cli(V.main, verify_argv(rows, target, stage, pair="n16,x" if stage == 3 else "x,v"))
    assert stage_refusal(rc, err), err
    assert (target.read_bytes() if target.exists() else None) == before


def test_new_verify_out_path_through_a_symlink_into_the_other_stage_refuses(tmp_path):
    """[NEW] resolution, not spelling: a symlink under the stage-4 directory that points at stage 3's namespace refuses."""
    rows = consumer_world(tmp_path)
    link = rows / "m76" / "st4" / "alias"
    link.symlink_to(rows / "m76", target_is_directory=True)
    before = (rows / "m76" / "B8.json").read_bytes()
    rc, _o, err = T.cli(V.main, verify_argv(rows, link / "B8.json", 4))
    assert stage_refusal(rc, err) and (rows / "m76" / "B8.json").read_bytes() == before, err


def test_new_verify_stage4_refuses_other_pairs_and_mtp(tmp_path):
    rows = consumer_world(tmp_path)
    for a, b in T.OTHER_PAIRS:
        rc, _o, err = T.cli(V.main, verify_argv(rows, rows / "m76" / "st4" / "B8.json", 4, pair=f"{a},{b}"))
        assert stage_refusal(rc, err), (a, b, err)
    rc, _o, err = T.cli(V.main, ["--lever", "mtp", "all", "--results-root", str(rows / "m76"), "--rows-root", str(rows), "--repo",
                                 str(T.REPO), "--out", str(rows / "m76" / "st4" / "B8.json"), "--stage", "4"])
    assert stage_refusal(rc, err), err


@pytest.fixture(scope="module")
def stamped_b8(tmp_path_factory):
    """The real stage-3 B8.json re-stamped `stage: 4` (a stage-4 record as the consumers will see it, content aside)."""
    d = tmp_path_factory.mktemp("stamped")
    doc = json.loads((T.M76 / "B8.json").read_text())
    doc["stage"] = 4
    (d / "B8.json").write_text(T.dumps(doc))
    return d / "B8.json"


def signals_argv(out, b8, stage, results=T.M76, rows=T.ROWS, panel=T.M76 / "panel"):
    return ["all", "--lever", "kv", "--results-root", str(results), "--rows-root", str(rows), "--b8", str(b8), "--out-md",
            str(out / "S.md"), "--out-json", str(out / "S.json"), "--panel", str(panel), *(["--stage", str(stage)] if stage else [])]


def test_new_signals_stage4_refuses_the_stage3_b8(tmp_path):
    """[NEW] the committed stage-3 B8.json given to the stage-4 sheet refuses on the binding; nothing is written."""
    rc, _o, err = T.cli(S.main, signals_argv(tmp_path, T.M76 / "B8.json", 4))
    assert stage_refusal(rc, err) and not (tmp_path / "S.md").exists() and not (tmp_path / "S.json").exists(), err


@pytest.mark.parametrize("stage", [None, 3], ids=["no-flag", "stage-3"])
def test_fix_signals_stage3_refuses_a_stage4_b8(tmp_path, stage, stamped_b8):
    """[FIX] a B8 stamped `stage: 4` given to a stage-3 sheet (with or without the flag) refuses; nothing is written."""
    rc, _o, err = T.cli(S.main, signals_argv(tmp_path, stamped_b8, stage))
    assert stage_refusal(rc, err) and not (tmp_path / "S.md").exists(), err


def test_new_signals_out_paths_in_the_other_stage_refuse(tmp_path):
    """[NEW] the sheet's `--out-md` / `--out-json` inside stage 3's namespace under stage 4 refuse (and stage 4's under stage 3)."""
    rows = consumer_world(tmp_path)
    for stage, target in ((4, rows / "m76"), (3, rows / "m76" / "st4")):
        b8 = T.M76 / "B8.json" if stage == 3 else tmp_path / "st4b8.json"
        if stage == 4:
            doc = json.loads((T.M76 / "B8.json").read_text())
            doc["stage"] = 4
            b8.write_text(T.dumps(doc))
        argv = signals_argv(target, b8, stage, results=rows / "m76", rows=rows, panel=rows / "m76" / "panel")
        rc, _o, err = T.cli(S.main, argv)
        assert stage_refusal(rc, err), (stage, err)
        assert not (target / "S.md").exists()


def test_new_signals_stage4_is_a_kv_lever_flag(tmp_path):
    rc, _o, err = T.cli(S.main, ["all", "--lever", "mtp", "--results-root", str(tmp_path), "--rows-root", str(tmp_path), "--b8",
                                 str(T.M76 / "B8.json"), "--out-md", str(tmp_path / "S.md"), "--out-json", str(tmp_path / "S.json"),
                                 "--stage", "4"])
    assert stage_refusal(rc, err), err


def judges_file(tmp_path):
    frozen = json.loads((T.M76 / "panel" / "A1" / "FROZEN.json").read_text())
    path = tmp_path / "judges.json"
    path.write_text(json.dumps({m: frozen["judges"] for m in ("text", "vision", "code", "reasoning")}))
    return path


def export_argv(tmp_path, b8, out, stage):
    return ["--lever", "kv", "kv-export", "--rows-root", str(T.ROWS), "--b8", str(b8), "--judges", str(judges_file(tmp_path)), "--out",
            str(out), "--members", "A1", "--stage", str(stage)]


def test_new_panel_stage4_refuses_the_stage3_b8(tmp_path):
    out = tmp_path / "panel.st4"
    out.mkdir()
    rc, _o, err = T.cli(P.main, export_argv(tmp_path, T.M76 / "B8.json", out, 4))
    assert stage_refusal(rc, err) and not any(out.iterdir()), err


def test_fix_panel_stage3_refuses_a_stage4_b8(tmp_path, stamped_b8):
    out = tmp_path / "panel"
    out.mkdir()
    rc, _o, err = T.cli(P.main, export_argv(tmp_path, stamped_b8, out, 3))
    assert stage_refusal(rc, err) and not any(out.iterdir()), err


@pytest.mark.parametrize("stage,sub", [(4, "panel"), (3, "panel.st4")])
def test_new_panel_export_out_in_the_other_stage_refuses(tmp_path, stage, sub, stamped_b8):
    """[NEW] a stage-4 export into stage 3's `panel/` (and stage 3's into `panel.st4/`) refuses, whatever B8 it is given."""
    out = tmp_path / "benchmark" / "results" / "m76" / sub
    out.mkdir(parents=True)
    b8 = stamped_b8 if stage == 4 else T.M76 / "B8.json"
    rc, _o, err = T.cli(P.main, export_argv(tmp_path, b8, out, stage))
    assert stage_refusal(rc, err) and not any(out.iterdir()), err


@pytest.mark.parametrize("cmd", ["kv-cursor", "kv-seal"])
def test_new_panel_member_commands_refuse_the_other_stage_directory(tmp_path, monkeypatch, cmd):
    """[NEW] `kv-cursor` / `kv-seal --stage 4` on a stage-3 member directory refuse before any judge or verdict is touched. The real
    commands run (the binding lives inside them); only the judge subprocess is blocked, and any call fails the test."""
    calls = []
    import subprocess

    def blocked(*a, **k):
        calls.append("subprocess")
        raise AssertionError("a judge subprocess was started")
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    argv = ["--lever", "kv", cmd, "--out", str(T.M76 / "panel" / "A1"), "--judge", "claude-opus-5-5", "--stage", "4"]
    if cmd == "kv-seal":
        argv += ["--client-version", "0"]
    rc, _o, err = T.cli(P.main, argv)
    assert stage_refusal(rc, err) and calls == [], err
