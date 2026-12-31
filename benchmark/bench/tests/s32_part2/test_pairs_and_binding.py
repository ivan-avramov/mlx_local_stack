"""S32-P5 acceptance 3 (constraints 1, 5, 7, 10 ¶ tg2 pairs): the pair rule and the identity binding at every producer / consumer entry
point. Part 2 allows exactly (n16, v); part 1 keeps exactly (x, v); stage 3 keeps refusing V; tg2 pairs per identity (stage 3
(n16, x), part 1 (x, v), part 2 none); a record, B8, output path or namespace of another identity refuses in both directions, never
overwrites; `--part` is valid only with `--stage 4` and a KV-lever flag.

[INV] passes on the baseline; [NEW] / [FIX] need `--part` (fail on the baseline: the flag does not exist). Every refusal assertion
rejects an argparse 'unrecognized arguments' as a stand-in (`support.real_refusal`), so a baseline never passes a refusal test for the
wrong reason."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import p426_freeze as fz
from bench import p426_panel as P
from bench import p426_signals as S
from bench import p426_verify as V
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests.s32_part2 import support as T

PAIR = "n16,v"


@pytest.fixture
def wd(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    return tmp_path


def refusal_text(rc, err):
    return T.real_refusal(rc, err)


# ------------------------------------------------------------------------------------------------ Wave 1 sequencer
SCRATCH = {"p2": "m76/p426/st4p2", "p1": "m76/p426/st4", "s3": "m76/p426"}


def w1_argv(wd, pair, ident, *, build=None, out=None, extra=(), roots=None):
    """Sequencer argv of identity `ident`. Worktrees are the part-1 arm sources `worktrees/m76-st4-<arm>` for both parts."""
    arms = pair.split(",")
    flags = {"p2": T.PART2, "p1": T.PART1, "s3": []}[ident]
    root_arms = list(dict.fromkeys(arms + (["n16"] if ident == "p1" else [])))
    roots = roots or {a: f"{wd}/worktrees/m76-st4-{a}" for a in root_arms}
    rootflags = [x for a, r in roots.items() for x in ("--arm-root", f"{a}={r}")]
    return ["--lever", "kv", "--build", build or ("s3" if ident == "s3" else "s4"), "--pair", pair, *rootflags, "--main-root",
            str(wd / "main"), "--workdir", str(wd), "--out", str(out or wd / SCRATCH[ident] / "out"), *flags, *extra]


def test_inv_wave1_stage3_and_part1_pair_gates(wd):
    """[INV] the baseline: stage 3 refuses a pair naming V (S23-P49); part 1 refuses (n16, v)."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", "s3"))
    assert rc == 2 and "names V" in err
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "n16,v", "p1"))
    assert rc == 2 and "pair" in err.lower() and not (wd / SCRATCH["p1"] / "out").exists()


def test_new_wave1_part2_accepts_n16_v_and_reads_only_the_part2_record(wd):
    """[NEW] (n16, v) under part 2 passes the pair gate and the worktree guard (the part-1 arm sources `m76-st4-<arm>`) and stops at the
    next gate, the missing part-2 frozen record, logging that path — never stage 3's or part 1's."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, PAIR, "p2"))
    assert rc == 1, err
    log = (wd / SCRATCH["p2"] / "out" / "sequence.log").read_text()
    assert "m76/p426/st4p2/" in log and "frozen.s3.json" not in log and "m76/p426/st4/frozen" not in log and "missing" in log
    stop = [ln for ln in log.splitlines() if "STOP:" in ln]
    assert stop and "worktree" not in stop[0].lower().split("frozen record")[0], stop         # amended: only the STOP line, not the path


@pytest.mark.parametrize("a,b", T.NOT_N16_V, ids=T.pid(T.NOT_N16_V))
def test_new_wave1_part2_refuses_every_other_pair(wd, a, b):
    """[NEW] part 2 allows exactly (n16, v): every other pair refuses at preflight as a PAIR refusal; nothing is created."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, f"{a},{b}", "p2"))
    assert real_refusal_pair(rc, err) and not (wd / SCRATCH["p2"]).exists(), err


def real_refusal_pair(rc, err):
    return T.real_refusal(rc, err, "pair")


@pytest.mark.parametrize("flags", [["--part", "2"], ["--stage", "3", "--part", "2"], ["--stage", "4", "--part", "3"],
                                   ["--stage", "4", "--part", "0"], ["--stage", "4", "--part", "x"]],
                         ids=["part-only", "stage3-part2", "part3", "part0", "part-x"])
def test_new_wave1_part_is_1_or_2_and_only_with_stage_4(wd, flags):
    """[NEW] `--part` takes 1 or 2 and only under `--stage 4`; nothing is created."""
    argv = w1_argv(wd, PAIR, "s3", build="s4", out=wd / "out")
    rc, _o, err = T.cli(W1.main, argv + flags)
    assert rc == 2 and "unrecognized" not in err and not (wd / "out").exists()
    assert "part" in err.lower()


def test_new_wave1_part_is_a_kv_lever_flag(wd):
    """[NEW] `--lever mtp` has no part: any explicit `--part` refuses."""
    argv = ["--build", "s2", "--stack-root-off", str(wd / "a"), "--stack-root-on", str(wd / "b"), "--main-root", str(wd / "main"),
            "--workdir", str(wd), "--out", str(wd / "out"), "--stage", "4", "--part", "2"]
    rc, _o, err = T.cli(W1.main, argv)
    assert T.real_refusal(rc, err) and not (wd / "out").exists(), err


def test_new_wave1_explicit_part1_is_part1(wd):
    """[NEW] `--part 1` = part 1: (x, v) is accepted and reads part 1's record; (n16, v) refuses."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", "p1", extra=["--part", "1"]))
    assert rc == 1, err
    log = (wd / SCRATCH["p1"] / "out" / "sequence.log").read_text()
    assert "m76/p426/st4/" in log and "st4p2" not in log
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "n16,v", "p1", extra=["--part", "1"], out=wd / SCRATCH["p1"] / "o2"))
    assert real_refusal_pair(rc, err)


def _record(arms=("n16", "x", "v"), build="s4", **over):
    """A COMPLETE, valid-shaped Wave 1 frozen record (so the only refusal left is the identity binding)."""
    from bench import p426_plan as PL
    from bench.tests.test_m76_b3_impl_lever import kv_record

    rec = kv_record(arms, build=build, **{k: PL.EXPECTED_BUILDS[build][k] for k in ("mlx_vlm", "mlx_serve", "production_ref")})
    rec.update(over)
    return rec


def _plant(wd, ident, doc):
    name = "frozen.s4.json" if ident != "s3" else "frozen.s3.json"
    path = wd / SCRATCH[ident] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))


def _trees(wd, arms=("n16", "x", "v")):
    """Bare arm worktree directories (the sequencer reads each registry file before it reads a record's identity)."""
    for a in arms:
        d = wd / "worktrees" / f"m76-st4-{a}"
        (d / "benchmark").mkdir(parents=True, exist_ok=True)
        (d / "main_models.yaml").write_text("models: []\n")
        (d / "uv.lock").write_text("")
        (d / "benchmark" / "requirements-bench.lock").write_text("")


def _stop_line(wd, ident):
    """The sequencer's `STOP:` line (the header line also names the identity, so it cannot count as the refusal)."""
    log = wd / SCRATCH[ident] / "out" / "sequence.log"
    text = log.read_text() if log.exists() else ""
    return "\n".join(ln for ln in text.splitlines() if "STOP:" in ln)


@pytest.mark.parametrize("stamp", [{}, {"stage": 3}, {"stage": 4}], ids=["no-stage", "stage-3", "part1-shaped"])
def test_new_wave1_part2_refuses_a_stage3_or_part1_frozen_record(wd, stamp):
    """[NEW] a complete frozen record without `stage`, stamped 3, or part 1's shape (`stage: 4`, no `part`) at the part-2 path refuses
    on the identity binding (the STOP line names the `part` / `stage` stamp) before anything launches."""
    _trees(wd)
    _plant(wd, "p2", _record(**stamp))
    rc, _o, err = T.cli(W1.main, w1_argv(wd, PAIR, "p2"))
    stop = _stop_line(wd, "p2")
    assert rc == 1 and "nothing launched" in stop and re.search(r"\b(part|stage)\b", stop), (rc, stop[-400:])


@pytest.mark.parametrize("ident,pair,doc,word", [("p1", "x,v", dict(stage=4, part=2), "part"), ("s3", "n16,x", dict(stage=4), "stage")],
                         ids=["part1-consumer", "stage3-consumer"])
def test_fix_wave1_part1_and_stage3_refuse_a_record_stamped_for_another_identity(wd, ident, pair, doc, word):
    """[FIX] (part 1) a part-1 consumer refuses any record carrying `part`; [INV] (stage 3) stage 3 refuses a stage-4 record. The STOP
    line names the stamp."""
    _trees(wd)
    _plant(wd, ident, _record(build="s3" if ident == "s3" else "s4", **doc))
    rc, _o, err = T.cli(W1.main, w1_argv(wd, pair, ident))
    stop = _stop_line(wd, ident)
    assert rc == 1 and "nothing launched" in stop and re.search(rf"\b{word}\b", stop), (rc, stop[-400:])


@pytest.mark.parametrize("sub", ["m76/p426/st4/out", "m76/p426/out", "m76/p426/rehearsal/st4p2/out"],
                         ids=["part1-scratch", "stage3-scratch", "rehearsal-scratch"])
def test_new_wave1_part2_out_in_another_identitys_scratch_refuses(wd, sub):
    """[NEW] `--out` under part 1's, stage 3's, or the rehearsal scratch refuses under part 2 (never overwrites); nothing is created."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, PAIR, "p2", out=wd / sub))
    assert T.real_refusal(rc, err) and not (wd / sub).exists(), err


def test_new_wave1_part1_out_in_part2_scratch_refuses(wd):
    """[NEW] the reverse: part 1's `--out` in the part-2 scratch refuses."""
    out = wd / "m76/p426/st4p2/out"
    rc, _o, err = T.cli(W1.main, w1_argv(wd, "x,v", "p1", out=out))
    assert T.real_refusal(rc, err) and not out.exists(), err


@pytest.mark.parametrize("bad", ["m76-st4p2-v", "m76-v"], ids=["part2-named", "stage3-named"])
def test_new_wave1_part2_refuses_a_worktree_that_is_not_an_arm_source_root(wd, bad):
    """[NEW] the guard accepts exactly `worktrees/m76-st4-<arm>`: another name refuses before any leg (no leg, no receipt)."""
    roots = {"n16": f"{wd}/worktrees/m76-st4-n16", "v": f"{wd}/worktrees/{bad}"}
    rc, _o, err = T.cli(W1.main, w1_argv(wd, PAIR, "p2", roots=roots))
    log_path = wd / SCRATCH["p2"] / "out" / "sequence.log"
    log = log_path.read_text() if log_path.exists() else ""
    assert (rc == 2 and "worktree" in err.lower()) or (rc == 1 and "worktree" in log and "nothing launched" in log), (rc, err, log[-300:])
    assert not list((wd / SCRATCH["p2"]).rglob("*.receipt.json"))


def test_new_wave1_part2_runs_on_build_s4_only(wd):
    """[NEW] part 2 on the stage-3 build label refuses."""
    rc, _o, err = T.cli(W1.main, w1_argv(wd, PAIR, "p2", build="s3"))
    assert T.real_refusal(rc, err) and not (wd / SCRATCH["p2"]).exists(), err


# ------------------------------------------------------------------------------------------------ Wave 2 sequencer
def w2_argv(wd, pair, ident, *, corpus="tg1", base=None, cmd="run", extra=()):
    arms = pair.split(",")
    flags = {"p2": T.PART2, "p1": T.PART1, "s3": []}[ident]
    default = {"p2": "m76/p426/st4p2/wave2/ob", "p1": "m76/p426/st4/wave2/ob", "s3": "m76/p426/ob"}[ident]
    if corpus == "tg2":
        default = default.replace("/ob", "/tg2ob")
    arm_flags = [x for a in arms for x in ("--arm-worktree", f"{a}={wd}/worktrees/m76-st4-{a}")]
    return [cmd, "--lever", "kv", "--pair", pair, *arm_flags, "--corpus", corpus, "--out-base", str(wd / (base or default)),
            "--record-dir", str(wd / SCRATCH[ident] / "rec"), *flags, *extra]


def check(wd, argv):
    a = W2.parse_args(argv)
    W2.check_args(a, wd)
    return a


def refuses(wd, argv):
    with pytest.raises(fz.Refusal) as e:
        check(wd, argv)
    text = str(e.value)
    assert "unrecognized" not in text and "invalid choice" not in text, text
    return text


def test_new_wave2_part2_accepts_n16_v_on_tg1(wd):
    """[NEW] (n16, v) tg1 under part 2 passes parse + preflight with identity recorded as stage 4, part 2."""
    a = check(wd, w2_argv(wd, PAIR, "p2"))
    assert a.stage == 4 and a.part == 2 and a.arms == ("n16", "v")


@pytest.mark.parametrize("a_,b_", T.NOT_N16_V, ids=T.pid(T.NOT_N16_V))
def test_new_wave2_part2_refuses_every_other_pair_on_tg1(wd, a_, b_):
    assert "pair" in refuses(wd, w2_argv(wd, f"{a_},{b_}", "p2")).lower()


@pytest.mark.parametrize("a_,b_", T.NOT_X_V, ids=T.pid(T.NOT_X_V))
def test_inv_wave2_part1_keeps_x_v_only_on_tg1(wd, a_, b_):
    """[INV] part 1 still refuses every pair but (x, v) — (n16, v) included."""
    assert "pair" in refuses(wd, w2_argv(wd, f"{a_},{b_}", "p1")).lower()


def test_inv_wave2_stage3_refuses_v(wd):
    with pytest.raises(fz.Refusal, match="names V"):
        check(wd, w2_argv(wd, "x,v", "s3"))
    with pytest.raises(fz.Refusal, match="names V"):
        check(wd, w2_argv(wd, "n16,v", "s3"))


@pytest.mark.parametrize("ident", ["p2", "p1"])
@pytest.mark.parametrize("base", ["m76/p426/ob", "m76/p426/st4/wave2/ob", "m76/p426/st4p2/wave2/ob"])
def test_new_wave2_out_base_must_be_the_identitys_own_scratch(wd, ident, base):
    """[NEW] a part's `--out-base` in stage 3's scratch or the other part's refuses (never overwrites); its own passes."""
    own = {"p2": "m76/p426/st4p2/wave2/ob", "p1": "m76/p426/st4/wave2/ob"}[ident]
    pair = PAIR if ident == "p2" else "x,v"
    if base == own:
        assert check(wd, w2_argv(wd, pair, ident, base=base))
    else:
        refuses(wd, w2_argv(wd, pair, ident, base=base))


def test_new_wave2_stage3_out_base_in_a_part_scratch_refuses(wd):
    refuses(wd, w2_argv(wd, "n16,x", "s3", base="m76/p426/st4p2/ob"))
    refuses(wd, w2_argv(wd, "n16,x", "s3", base="m76/p426/st4/ob"))
    assert check(wd, w2_argv(wd, "n16,x", "s3"))


@pytest.mark.parametrize("a_,b_", ALL := T.ALL_PAIRS, ids=T.pid(T.ALL_PAIRS))
def test_new_wave2_tg2_pairs_per_identity(wd, a_, b_):
    """[NEW] constraint 5 (and C404): tg2 pairs — stage 3 exactly (n16, x); part 1 exactly (x, v) (reversing part 1's original tg2 refusal
    of V); part 2 refuses tg2 outright, whatever the pair. Every other combination refuses."""
    pair = f"{a_},{b_}"
    for ident, allowed in (("s3", ("n16", "x")), ("p1", ("x", "v"))):
        argv = w2_argv(wd, pair, ident, corpus="tg2")
        if (a_, b_) == allowed:
            assert check(wd, argv).arms == allowed, (ident, pair)
        else:
            refuses(wd, argv)
    text = refuses(wd, w2_argv(wd, pair, "p2", corpus="tg2"))
    assert text and (pair != "n16,v" or "tg2" in text.lower())         # amended: another pair is refused by the pair rule first


def test_new_wave2_part2_tg2_refusal_is_the_a8_rule_not_a_pair_typo(wd):
    """[NEW] (C404) tg2 under part 2 refuses even for (n16, v), the pair part 2 runs on tg1: no V − N16 on A8."""
    text = refuses(wd, w2_argv(wd, PAIR, "p2", corpus="tg2"))
    assert "tg2" in text.lower() and ("part" in text.lower() or "c404" in text.lower() or "n16" in text.lower())


def test_new_wave2_part2_main_refuses_through_main(wd, capsys):
    """[NEW] through `main`: rc 2, REFUSED, nothing created."""
    rc = W2.main(w2_argv(wd, PAIR, "p2", corpus="tg2"), ops=SimpleNamespace(wd=wd))
    err = capsys.readouterr().err
    assert rc == 2 and err.startswith("REFUSED") and "unrecognized" not in err
    assert not (wd / "m76/p426/st4p2/wave2/tg2ob").exists()


@pytest.mark.parametrize("flags", [["--part", "2"], ["--stage", "3", "--part", "2"], ["--stage", "4", "--part", "3"]],
                         ids=["part-only", "stage3-part2", "part3"])
def test_new_wave2_part_needs_stage_4_and_a_valid_value(wd, flags):
    argv = [x for x in w2_argv(wd, PAIR, "s3", base="m76/p426/st4p2/wave2/ob")]
    with pytest.raises(fz.Refusal) as e:
        check(wd, argv + flags)
    assert "unrecognized" not in str(e.value) and "part" in str(e.value).lower()


def test_new_wave2_part_is_a_kv_lever_flag(wd):
    refuses(wd, ["run", "--lever", "mtp", "--worktree-off", str(wd / "a"), "--worktree-on", str(wd / "b"), "--out-base",
                 str(wd / "p426" / "ob"), "--record-dir", str(wd / "rec"), *T.PART2])


def positives_argv(wd, arm, ident):
    flags = {"p2": T.PART2, "p1": T.PART1, "s3": []}[ident]
    return ["positives", "--corpus", "tg2", "--lever", "kv", "--arm-worktree", f"{arm}={wd}/worktrees/m76-st4-{arm}", "--out",
            str(wd / ("m76/p426/st4/rec" if ident == "p1" else "run") / "positives.json"), "--frozen-prompt-date", "Fri Nov 13 2026", *flags]   # amended: part 1's --out lies in its own namespace


@pytest.mark.parametrize("arm", ["n16", "x", "v"])
def test_new_positives_run_on_the_identitys_reference_arm_only(wd, arm):
    """[NEW] constraint 10: positives run on the identity's reference arm — N16 under stage 3 (unchanged), X under part 1; any other
    arm refuses; part 2 has no tg2 and refuses all."""
    for ident, ref in (("s3", "n16"), ("p1", "x")):
        a = W2.parse_args(positives_argv(wd, arm, ident))
        if arm == ref:
            W2.check_positives_args(a)
            assert a.worktrees == {ref: Path(f"{wd}/worktrees/m76-st4-{ref}")}
        else:
            with pytest.raises(fz.Refusal):
                W2.check_positives_args(a)
    with pytest.raises(fz.Refusal):
        W2.check_positives_args(W2.parse_args(positives_argv(wd, arm, "p2")))


# ------------------------------------------------------------------------------------------------ freeze CLI (parse level)
def fz_argv(wd, cmd, pair, ident, *, corpus="tg1", lever="kv"):
    arms = pair.split(",")
    flags = {"p2": T.PART2, "p1": T.PART1, "s3": []}[ident]
    base = [cmd, "--lever", lever, "--pair", pair, *[x for a in arms for x in ("--arm-worktree", f"{a}={wd}/worktrees/m76-st4-{a}")],
            "--out", str(wd / "o.json"), *flags]
    if corpus == "tg2":
        base += ["--corpus", "tg2"]
    if cmd == "rehearsal":
        return base + ["--out-root", str(wd / "r"), "--frozen-prompt-date", "Mon Nov 16 2026"]
    base += ["--rehearsal-manifest", "m", "--r2", "r2", "--r3", "r3"]
    return base + (["--positives", "p"] if corpus == "tg2" else ["--r1-off", "a", "--r1-on", "b"])


@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_new_freeze_part2_accepts_n16_v_only(wd, cmd):
    """[NEW] the tg1 freeze parses (n16, v) under part 2 and refuses every other pair."""
    assert fz.parse_args(fz_argv(wd, cmd, PAIR, "p2")).part == 2
    for a, b in T.NOT_N16_V:
        with pytest.raises(fz.Refusal) as e:
            fz.parse_args(fz_argv(wd, cmd, f"{a},{b}", "p2"))
        assert "unrecognized" not in str(e.value), (a, b)


@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_new_freeze_records_carry_the_identity_stamp_and_old_ones_keep_theirs(wd, cmd):
    """[NEW] a part-2 record carries `{stage: 4, part: 2}`; a part-1 record keeps its bytes (`stage: 4`, no `part`); a stage-3 record
    no `stage`."""
    p2 = fz._kv_fields(fz.parse_args(fz_argv(wd, cmd, PAIR, "p2")))[1]
    p1 = fz._kv_fields(fz.parse_args(fz_argv(wd, cmd, "x,v", "p1")))[1]
    s3 = fz._kv_fields(fz.parse_args(fz_argv(wd, cmd, "n16,x", "s3")))[1]
    assert p2["stage"] == 4 and p2["part"] == 2
    assert p1["stage"] == 4 and "part" not in p1
    assert "stage" not in s3 and "part" not in s3


@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_new_freeze_part_is_a_kv_stage_4_flag(wd, cmd):
    argv = fz_argv(wd, cmd, PAIR, "s3") + ["--part", "2"]
    with pytest.raises(fz.Refusal) as e:
        fz.parse_args(argv)
    assert "unrecognized" not in str(e.value) and "part" in str(e.value).lower()
    with pytest.raises(fz.Refusal) as e:
        fz.parse_args(fz_argv(wd, cmd, PAIR, "s3", lever="mtp") + T.PART2)
    assert "unrecognized" not in str(e.value)


@pytest.mark.parametrize("a_,b_", T.ALL_PAIRS, ids=T.pid(T.ALL_PAIRS))
def test_new_freeze_tg2_v8_pairs_per_identity(wd, a_, b_):
    """[NEW] constraint 5 at the tg2 v8 writer: stage 3 (n16, x), part 1 (x, v), part 2 none."""
    pair = f"{a_},{b_}"
    for ident, allowed in (("s3", ("n16", "x")), ("p1", ("x", "v"))):
        if (a_, b_) == allowed:
            assert fz.parse_args(fz_argv(wd, "v8", pair, ident, corpus="tg2")).arms == allowed
        else:
            with pytest.raises(fz.Refusal) as e:
                fz.parse_args(fz_argv(wd, "v8", pair, ident, corpus="tg2"))
            assert "unrecognized" not in str(e.value)
    with pytest.raises(fz.Refusal) as e:
        fz.parse_args(fz_argv(wd, "v8", pair, "p2", corpus="tg2"))
    assert "unrecognized" not in str(e.value) and (pair != "n16,v" or "tg2" in str(e.value).lower())


# ------------------------------------------------------------------------------------------------ consumers: records and paths
@pytest.fixture(scope="module")
def world_tree(tmp_path_factory):
    """A copy of the committed `results/m76` tree (stage 3 AND part 1; no part-2 record exists) under `<tmp>/benchmark/results/m76`
    (hard links; built once per module: it is the slow step)."""
    from bench import p426_plan

    # S33-P1 (as S32-P12): part-2 records are committed since `049e91867`; the copy leaves out the part-2 namespaces directly below
    # `m76/`. The list is this fixture's own (an independent oracle); mapping drift fails the fixture.
    part2 = {"st4p2", "wave1.st4p2", "wave2.st4p2", "panel.st4p2"}
    others = {ns for i in (p426_plan.ST3, p426_plan.ST4) for ns in (*i.ns.values(), i.tg2_ns) if ns}
    mapped = {ns for ns in (*p426_plan.ST4P2.ns.values(), p426_plan.ST4P2.tg2_ns) if ns}
    assert part2.isdisjoint(others), f"the fixture would drop stage-3 / part-1 namespaces {sorted(part2 & others)}"
    assert mapped <= part2, f"part-2 namespaces {sorted(mapped - part2)} are not excluded by the fixture; update its list"
    skip = shutil.ignore_patterns("b7-simulation", "matrix", "stage2")

    def ignore(d, names):
        return set(skip(d, names)) | (part2 & set(names) if Path(d) == Path(T.M76) else set())

    rows = tmp_path_factory.mktemp("world") / "benchmark" / "results"
    shutil.copytree(T.M76, rows / "m76", copy_function=_link_or_copy, ignore=ignore)
    assert not any((rows / "m76" / ns).exists() for ns in part2), "the world must hold no part-2 record"
    assert (rows / "m76" / "B8.json").exists() and (rows / "m76" / "st4" / "B8.json").exists(), "stage-3 / part-1 records missing"
    return rows


@pytest.fixture
def world(world_tree, monkeypatch):
    """The copy, made the A1 regrade's results root."""
    from bench import generate

    monkeypatch.setattr(generate, "results_root", lambda: world_tree)
    return world_tree


def _link_or_copy(src, dst):
    import os
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def verify_argv(rows, out, *, pair=PAIR, flags=tuple(T.PART2)):
    return ["--lever", "kv", "all", "--results-root", str(rows / "m76"), "--rows-root", str(rows), "--repo", str(T.REPO), "--pair", pair,
            "--out", str(out), *flags]


def test_new_verify_part2_never_reads_stage3_or_part1_records_as_its_own(world):
    """[NEW] a rows root holding the committed stage-3 and part-1 records only: the part-2 verifier finds no part-2 records and
    refuses (rc 2, naming the part-2 namespace `wave1.st4p2`); it writes nothing, not even into the other identities' B8.json."""
    before = {p: (world / "m76" / p).read_bytes() for p in ("B8.json", "st4/B8.json")}
    out = world / "m76" / "st4p2" / "B8.json"
    out.parent.mkdir(exist_ok=True)                 # S33-P1 (Sol P3): order-independent; the premise is asserted, not assumed
    assert not out.exists()
    rc, _o, err = T.cli(V.main, verify_argv(world, out))
    assert T.real_refusal(rc, err, "wave1.st4p2") and not out.exists(), err
    assert {p: (world / "m76" / p).read_bytes() for p in before} == before


@pytest.mark.parametrize("target,flags,pair", [("B8.json", T.PART2, PAIR), ("st4/B8.json", T.PART2, PAIR),
                                               ("st4p2/B8.json", T.PART1, "x,v"), ("st4p2/B8.json", [], "n16,x")],
                         ids=["p2-into-stage3", "p2-into-part1", "p1-into-part2", "stage3-into-part2"])
def test_new_verify_out_path_in_another_identity_refuses(world, target, flags, pair):
    """[NEW] an `--out` that resolves into another identity's namespace refuses (rc 2, the namespace rule's own refusal), the
    existing file untouched. S33-P1 (Sol P2): the target is a PRIVATE copy (never a hard link into the repo) of that identity's
    committed B8.json, seeded for the test and removed after it, so a refusal that truncates an existing file fails."""
    path = world / "m76" / target
    path.parent.mkdir(parents=True, exist_ok=True)
    committed = (T.M76 / target).read_bytes()
    linked = path.exists()
    path.unlink(missing_ok=True)
    path.write_bytes(committed)
    try:
        rc, _o, err = T.cli(V.main, verify_argv(world, path, pair=pair, flags=flags))
        assert T.real_refusal(rc, err, "stages never mix"), err
        assert path.read_bytes() == committed
    finally:
        if not linked:
            path.unlink(missing_ok=True)


def test_new_verify_out_path_through_a_symlink_into_another_identity_refuses(world):
    """[NEW] resolution, not spelling: a link under the part-2 directory that points at part 1's namespace refuses."""
    (world / "m76" / "st4p2").mkdir(exist_ok=True)
    link = world / "m76" / "st4p2" / "alias"
    link.symlink_to(world / "m76" / "st4", target_is_directory=True)
    before = (world / "m76" / "st4" / "B8.json").read_bytes()
    rc, _o, err = T.cli(V.main, verify_argv(world, link / "B8.json"))
    assert T.real_refusal(rc, err, "stages never mix") and (world / "m76" / "st4" / "B8.json").read_bytes() == before, err


@pytest.mark.parametrize("a,b", T.NOT_N16_V, ids=T.pid(T.NOT_N16_V))
def test_new_verify_part2_refuses_every_other_pair(world, a, b):
    out = world / "m76" / "st4p2" / "B8.json"
    out.parent.mkdir(exist_ok=True)
    rc, _o, err = T.cli(V.main, verify_argv(world, out, pair=f"{a},{b}"))
    assert T.real_refusal(rc, err, "runs the pair n16,v only"), (a, b, err)    # S33-P1 (Sol P1): the pair rule's refusal
    assert not out.exists()


def test_new_verify_part_needs_stage_4_and_kv(world):
    out = world / "m76" / "st4p2" / "B8.json"
    rc, _o, err = T.cli(V.main, verify_argv(world, out, flags=["--part", "2"]))
    assert T.real_refusal(rc, err, "part"), err
    rc, _o, err = T.cli(V.main, ["--lever", "mtp", "all", "--results-root", str(world), "--rows-root", str(world), "--repo", str(T.REPO),
                                 "--out", str(out), *T.PART2])
    assert T.real_refusal(rc, err), err


@pytest.fixture(scope="module")
def stamped(tmp_path_factory):
    """The committed part-1 B8.json re-stamped `part: 2` (pair n16,v): a part-2 record as the consumers will see it, content aside; and
    the committed part-1 B8 re-stamped with only `part: 2` (a part-1 consumer must refuse any record carrying `part`)."""
    d = tmp_path_factory.mktemp("stamped")
    doc = json.loads((T.M76 / "st4" / "B8.json").read_text())
    p2 = dict(doc, part=2, pair=["n16", "v"])
    (d / "p2.json").write_text(T.dumps(p2))
    (d / "p1_with_part.json").write_text(T.dumps(dict(doc, part=2)))
    return d


def signals_argv(out, b8, flags, *, results=T.M76, rows=T.ROWS, panel=T.M76 / "panel"):
    return ["all", "--lever", "kv", "--results-root", str(results), "--rows-root", str(rows), "--b8", str(b8), "--out-md",
            str(out / "S.md"), "--out-json", str(out / "S.json"), "--panel", str(panel), *flags]


@pytest.mark.parametrize("b8", [T.M76 / "st4" / "B8.json", T.M76 / "B8.json"], ids=["part1-b8", "stage3-b8"])
def test_new_signals_part2_refuses_a_foreign_b8_naming_the_identity(tmp_path, b8):
    """[NEW] (failure path) a part-1 (or stage-3) B8 passed as `--b8` to the part-2 signals refuses naming the identity; nothing is written."""
    rc, _o, err = T.cli(S.main, signals_argv(tmp_path, b8, T.PART2))
    assert T.real_refusal(rc, err) and not (tmp_path / "S.md").exists() and not (tmp_path / "S.json").exists(), err
    assert "part" in err.lower() or "stage" in err.lower()


def test_new_signals_part2_refuses_the_part1_signals_as_its_b8(tmp_path):
    """[NEW] constraint 7: part 1's SIGNALS.json is a typed foreign input in ONE role (the part-2 signals' part-1 source); given as `--b8`
    it refuses."""
    rc, _o, err = T.cli(S.main, signals_argv(tmp_path, T.M76 / "st4" / "SIGNALS.json", T.PART2))
    assert T.real_refusal(rc, err) and not (tmp_path / "S.json").exists(), err


@pytest.mark.parametrize("flags", [[], T.PART1, ["--stage", "3"]], ids=["no-flag", "part1", "stage3"])
def test_fix_signals_other_identities_refuse_a_part2_b8(tmp_path, stamped, flags):
    """[FIX] a B8 stamped `part: 2` given to a stage-3 or part-1 sheet refuses; nothing is written."""
    b8 = stamped / "p1_with_part.json" if flags == T.PART1 else stamped / "p2.json"
    out = tmp_path
    if flags == T.PART1:                                   # amended: the outputs lie in part 1's own namespace, so only the binding can refuse
        out = tmp_path / "benchmark" / "results" / "m76" / "st4"
        out.mkdir(parents=True)
    rc, _o, err = T.cli(S.main, signals_argv(out, b8, flags))
    assert T.real_refusal(rc, err) and not (out / "S.md").exists(), err
    if flags == T.PART1:
        assert "part" in err.lower()


@pytest.mark.parametrize("target", ["m76", "m76/st4"], ids=["stage3-ns", "part1-ns"])
def test_new_signals_part2_out_paths_in_another_identity_refuse(world, stamped, target):
    rc, _o, err = T.cli(S.main, signals_argv(world / target, stamped / "p2.json", T.PART2, results=world / "m76", rows=world,
                                             panel=world / "m76" / "panel"))
    assert T.real_refusal(rc, err), err
    assert not (world / target / "S.md").exists()


def test_new_signals_part_needs_stage_4_and_kv(tmp_path, stamped):
    rc, _o, err = T.cli(S.main, signals_argv(tmp_path, stamped / "p2.json", ["--part", "2"]))
    assert T.real_refusal(rc, err, "part"), err
    rc, _o, err = T.cli(S.main, ["all", "--lever", "mtp", "--results-root", str(tmp_path), "--rows-root", str(tmp_path), "--b8",
                                 str(stamped / "p2.json"), "--out-md", str(tmp_path / "S.md"), "--out-json", str(tmp_path / "S.json"),
                                 *T.PART2])
    assert T.real_refusal(rc, err), err


def judges_file(tmp_path):
    frozen = json.loads((T.M76 / "panel" / "A1" / "FROZEN.json").read_text())
    path = tmp_path / "judges.json"
    path.write_text(json.dumps({m: frozen["judges"] for m in ("text", "vision", "code", "reasoning")}))
    return path


def export_argv(tmp_path, b8, out, flags):
    return ["--lever", "kv", "kv-export", "--rows-root", str(T.ROWS), "--b8", str(b8), "--judges", str(judges_file(tmp_path)), "--out",
            str(out), "--members", "A1", *flags]


@pytest.mark.parametrize("b8", [T.M76 / "st4" / "B8.json", T.M76 / "B8.json"], ids=["part1-b8", "stage3-b8"])
def test_new_panel_part2_refuses_a_foreign_b8(tmp_path, b8):
    out = tmp_path / "panel.st4p2"
    out.mkdir()
    rc, _o, err = T.cli(P.main, export_argv(tmp_path, b8, out, T.PART2))
    assert T.real_refusal(rc, err) and not any(out.iterdir()), err


@pytest.mark.parametrize("flags,sub", [(T.PART2, "panel.st4"), (T.PART2, "panel"), (T.PART1, "panel.st4p2"), ([], "panel.st4p2")],
                         ids=["p2-into-part1", "p2-into-stage3", "p1-into-part2", "stage3-into-part2"])
def test_new_panel_export_out_in_another_identity_refuses(tmp_path, stamped, flags, sub):
    """[NEW] an export into another identity's panel directory refuses, whatever B8 it is given."""
    out = tmp_path / "benchmark" / "results" / "m76" / sub
    out.mkdir(parents=True)
    b8 = {"": T.M76 / "B8.json"}.get(" ".join(flags)) or (stamped / "p2.json" if flags == T.PART2 else T.M76 / "st4" / "B8.json")
    rc, _o, err = T.cli(P.main, export_argv(tmp_path, b8, out, flags))
    assert T.real_refusal(rc, err) and not any(out.iterdir()), err


@pytest.mark.parametrize("cmd", ["kv-cursor", "kv-seal"])
def test_new_panel_member_commands_refuse_another_identitys_directory(tmp_path, monkeypatch, cmd):
    """[NEW] `kv-cursor` / `kv-seal --stage 4 --part 2` on a stage-3 member directory refuse before any judge is touched."""
    import subprocess
    calls = []

    def blocked(*a, **k):
        calls.append("subprocess")
        raise AssertionError("a judge subprocess was started")
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    argv = ["--lever", "kv", cmd, "--out", str(T.M76 / "panel" / "A1"), "--judge", "claude-opus-5-5", *T.PART2]
    if cmd == "kv-seal":
        argv += ["--client-version", "0"]
    rc, _o, err = T.cli(P.main, argv)
    assert T.real_refusal(rc, err) and calls == [], err
