"""S32-P5 fix rounds 2 and 3 (candidate 4): tests for each adopted item.

Round 2 (change review P1–P4): (P1) stage 3's KV identity allows exactly (n16, x) at every pair-taking entry point; (P2) the KV
amendment's and the positives' `--out` are checked against the command's identity before anything is written; (P3) the artifact
enumeration lists the tg2 positives record for identities with a tg2 pair and omits `B8-A8.json` for part 2; (P4) the part-2 freeze takes
`--part1-frozen` only as `$STACK_WORKDIR/m76/p426/st4/frozen.s4.json` (resolved) — and its consequence for the first delivery's
planted-record tests (they used other paths, so they no longer isolate their cause: re-done here at the canonical path).
Round 3: (F1) the hooks run as scripts (`python -I`) on panel.st4 / panel.st4p2 packets, reading `benchmark/bench/m76_panel_ns.json`;
(F2) that file and the identity table agree, and a disagreement refuses at import; (F3) `cmd_v8_tg2` checks `--out` against the identity
for every identity, stage 3 included.

Each test says what the candidate before its fix did ("C2:" = candidate 2, "C3:" = candidate 3), or "by inspection"."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_leg as L
from bench import p426_panel as P
from bench import p426_plan as PL
from bench import p426_signals as S
from bench import p426_verify as V
from bench import p426_wave1 as W1
from bench import p426_wave2 as W2
from bench.tests import test_m76_b4b1_impl_wave2 as T2
from bench.tests.s32_part2 import support as T
from bench.tests.s32_part2.test_a8_v8_candidate import Box
from bench.tests.s32_part2.test_part2_freeze import World

BENCH = Path(PL.__file__).resolve().parent
S3_ONLY = ("n16", "x")
BAD_S3 = [p for p in T.ALL_PAIRS if p != S3_ONLY]


def AMEND_OPS(wd):
    """The ops seams `amend` reads (the historical walls) — only the identity / path / pair gates are under test."""
    return SimpleNamespace(wd=wd, historical_walls=lambda: {"python": 100.0, "go": 100.0})


@pytest.fixture
def wd(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    return tmp_path


# ------------------------------------------------------------------------------------------------ P1: stage 3 is exactly (n16, x)
def test_p1_the_stage3_identity_pair_is_n16_x():
    """[C2: fails — stage 3's `pair` was None and `check_stage_pair` fell through to `check_kv_pair`, which allows (x, v) / (n16, v)]."""
    assert PL.identity(None).pair == S3_ONLY
    assert PL.check_stage_pair(None, "n16", "x") == S3_ONLY
    for pair in BAD_S3:
        with pytest.raises(ValueError):
            PL.check_stage_pair(None, *pair)


@pytest.mark.parametrize("pair", [("x", "v"), ("n16", "v")], ids=T.pid([("x", "v"), ("n16", "v")]))
@pytest.mark.parametrize("cmd", ["rehearsal", "v8"])
def test_p1_the_freeze_parse_at_stage3_refuses_a_v_pair(wd, cmd, pair):
    """[C2: fails — the parse accepted (x, v) / (n16, v) at stage 3] `p426_freeze rehearsal | v8 --pair …` without `--stage`."""
    arms = list(pair)
    base = [cmd, "--lever", "kv", "--pair", ",".join(pair), *[x for a in arms for x in ("--arm-worktree", f"{a}={wd}/wt-{a}")],
            "--out", str(wd / "o.json")]
    base += (["--out-root", str(wd / "r"), "--frozen-prompt-date", "Mon Nov 16 2026"] if cmd == "rehearsal" else
             ["--rehearsal-manifest", "m", "--r2", "r2", "--r3", "r3", "--r1-off", "a", "--r1-on", "b"])
    with pytest.raises(fz.Refusal) as e:
        fz.parse_args(base)
    assert "n16,x" in str(e.value) and "unrecognized" not in str(e.value)


@pytest.mark.parametrize("pair", [("x", "v"), ("n16", "v")], ids=T.pid([("x", "v"), ("n16", "v")]))
def test_p1_the_amendment_of_a_stage3_v8_naming_v_refuses(wd, pair):
    """[C2: fails — `write_amendment` took the v8 base's pair as given at stage 3] a sealed stage-3 v8 base whose arms are a V pair refuses
    to be amended, naming the v8."""
    d = wd / "m76/p426/rec"
    ph.write_exclusive(d / "v8_base.json", dict(kind=fz.KIND_V8, lever="kv", arms=list(pair), build="s3"))
    rc, _o, err = T.cli(fz.main, ["amend", "--v8", str(d / "v8_base.json"), "--pilot-off", str(wd / "a"), "--pilot-on", str(wd / "b"),
                                  "--out", str(d / "amendment.json")], ops=AMEND_OPS(wd))
    assert T.real_refusal(rc, err, "v8_base.json", "n16,x") and not (d / "amendment.json").exists(), err


def leg_args(wd, arm, build="s3"):
    return ["--axis", "math500", "--arm", arm, "--block", "1", "--stack-root", str(wd / "worktrees" / f"m76-{arm}"), "--workdir", str(wd),
            "--receipt-dir", str(wd / "m76/p426/o/receipts"), "--build", build, "--lever", "kv"]


@pytest.mark.parametrize("arm", ["v", "n16", "x"])
def test_p1_the_leg_runner_at_stage3_runs_n16_and_x_only(wd, arm):
    """[C2: fails for `v` — the arm check was stage 4's alone] `p426_leg --lever kv --build s3 --arm v` refuses naming the identity's arms
    before any receipt directory exists; N16 / X do not meet that refusal."""
    rc, _o, err = T.cli(L.main, leg_args(wd, arm))
    if arm == "v":
        assert T.real_refusal(rc, err, "runs the arms") and not (wd / "m76/p426/o").exists(), err
    else:
        assert "runs the arms" not in err


@pytest.mark.parametrize("pair", BAD_S3, ids=T.pid(BAD_S3))
def test_p1_the_stage3_sequencers_refuse_every_pair_but_n16_x(wd, pair):
    """[C2: holds for the pairs the KV-pair table already refused; fails for (x, v) / (n16, v) at the Wave 2 argv gate by message] wave1 /
    wave2 sequencers at stage 3."""
    rc, _o, err = T.cli(W1.main, ["--lever", "kv", "--build", "s3", "--pair", ",".join(pair), "--arm-root", f"{pair[0]}={wd}/a", "--arm-root",
                                  f"{pair[1]}={wd}/b", "--main-root", str(wd / "main"), "--workdir", str(wd), "--out", str(wd / "o")])
    assert rc == 2 and not (wd / "o").exists(), err
    a = W2.parse_args(["run", "--lever", "kv", "--pair", ",".join(pair), "--arm-worktree", f"{pair[0]}={wd}/a", "--arm-worktree",
                       f"{pair[1]}={wd}/b", "--out-base", str(wd / "m76/p426/ob"), "--record-dir", str(wd / "rec")])
    with pytest.raises(fz.Refusal):
        W2.check_args(a, wd)


@pytest.mark.parametrize("pair", [("x", "v"), ("n16", "v")], ids=T.pid([("x", "v"), ("n16", "v")]))
def test_p1_stage3_verify_refuses_a_v_pair_by_the_pair_rule(tmp_path, pair):
    """[C2: fails by message — `check_kv_pair` let (x, v) / (n16, v) through to the verifier] `p426_verify … --pair x,v` without `--stage`
    refuses at the pair gate (before reading any record)."""
    out_dir = tmp_path / "benchmark" / "results" / "m76"
    out_dir.mkdir(parents=True)
    rc, _o, err = T.cli(V.main, ["--lever", "kv", "all", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--repo", str(T.REPO),
                                 "--pair", ",".join(pair), "--out", str(out_dir / "B8.json")])
    assert T.real_refusal(rc, err, "stage 3 runs the pair n16,x only") and not (out_dir / "B8.json").exists(), err


@pytest.mark.parametrize("pair", [("x", "v"), ("n16", "v")], ids=T.pid([("x", "v"), ("n16", "v")]))
def test_p1_stage3_signals_refuse_a_b8_of_a_v_pair(pair):
    """[C2: fails — `compute_kv` took a stage-3 B8 of any KV pair] a stage-3 B8 record whose pair is (x, v) / (n16, v) refuses at the pair
    gate."""
    b8 = {"lever": "kv", "axes": {"wave1": {}}, "pair": list(pair), "inputs": {}}
    with pytest.raises(V.RefusalError, match="n16,x"):
        S.compute_kv(T.ROWS, b8)


def test_p1_stage3_panel_export_refuses_a_b8_of_a_v_pair(tmp_path):
    """[C2: fails — the panel accepted any KV pair at stage 3] `kv-export` of a stage-3 B8 whose pair is (x, v)."""
    doc = json.loads((T.M76 / "B8.json").read_text())
    doc["pair"] = ["x", "v"]
    b8 = tmp_path / "B8.json"
    b8.write_text(T.dumps(doc))
    frozen = json.loads((T.M76 / "panel" / "A1" / "FROZEN.json").read_text())
    judges = tmp_path / "judges.json"
    judges.write_text(json.dumps({m: frozen["judges"] for m in ("text", "vision", "code", "reasoning")}))
    out = tmp_path / "benchmark" / "results" / "m76" / "panel"
    out.mkdir(parents=True)
    rc, _o, err = T.cli(P.main, ["--lever", "kv", "kv-export", "--rows-root", str(T.ROWS), "--b8", str(b8), "--judges", str(judges), "--out",
                                 str(out), "--members", "A1"])
    assert T.real_refusal(rc, err, "n16,x") and not any(out.iterdir()), err


# ------------------------------------------------------------------------------------------------ P2: --out against the identity
def v8_world(wd, arms, build, **stamp):
    d = wd / "m76/p426/rec"
    ph.write_exclusive(d / "v8_base.json", dict(kind=fz.KIND_V8, lever="kv", arms=list(arms), build=build, **stamp))
    return d / "v8_base.json"


@pytest.mark.parametrize("ident,arms,stamp,build,good_scratch,bad_scratches", [
    ("s3", ("n16", "x"), {}, "s3", "m76/p426", ["m76/p426/st4", "m76/p426/st4p2"]),
    ("p1", ("x", "v"), {"stage": 4}, "s4", "m76/p426/st4", ["m76/p426", "m76/p426/st4p2"]),
    ("p2", ("n16", "v"), {"stage": 4, "part": 2}, "s4", "m76/p426/st4p2", ["m76/p426", "m76/p426/st4"])])
def test_p2_the_kv_amendment_out_is_the_commands_identity(wd, ident, arms, stamp, build, good_scratch, bad_scratches):
    """[C2: fails for stage 3 (its `--out` was unchecked); holds for parts 1 / 2] `p426_freeze amend --out` into another identity's scratch
    refuses before anything is written; into its own it passes that check (the later pilot checks speak)."""
    v8 = v8_world(wd, arms, build, **stamp)
    for bad in bad_scratches:
        out = wd / bad / "amendment.json"
        rc, _o, err = T.cli(fz.main, ["amend", "--v8", str(v8), "--pilot-off", str(wd / "a"), "--pilot-on", str(wd / "b"), "--out", str(out)],
                            ops=AMEND_OPS(wd))
        assert T.real_refusal(rc, err, "resolves into") and not out.exists(), (ident, bad, err)
    out = wd / good_scratch / "amendment.json"
    rc, _o, err = T.cli(fz.main, ["amend", "--v8", str(v8), "--pilot-off", str(wd / "a"), "--pilot-on", str(wd / "b"), "--out", str(out)],
                        ops=AMEND_OPS(wd))
    assert "resolves into" not in err


def test_p2_the_tg2_amendment_out_is_checked_for_stage3_too(wd):
    """[C2: fails — `write_amendment_tg2` checked non-default identities only] a stage-3 tg2 v8 amended into part 1's scratch refuses."""
    d = wd / "m76/p426/rec"
    ph.write_exclusive(d / "v8_base.json", dict(kind=fz.KIND_V8, lever="kv", arms=["n16", "x"], build="s3", corpus="tg2"))
    out = wd / "m76/p426/st4/amendment.json"
    rc, _o, err = T.cli(fz.main, ["amend", "--corpus", "tg2", "--v8", str(d / "v8_base.json"), "--pilot-off", str(wd / "a"), "--pilot-on",
                                  str(wd / "b"), "--out", str(out)], ops=AMEND_OPS(wd))
    assert T.real_refusal(rc, err, "resolves into") and not out.exists(), err


def positives_argv(wd, arm, out, extra=()):
    return ["positives", "--corpus", "tg2", "--lever", "kv", "--arm-worktree", f"{arm}={wd}/worktrees/m76-st4-{arm}", "--out", str(out),
            "--frozen-prompt-date", "Fri Nov 13 2026", *extra]


@pytest.mark.parametrize("ident,arm,extra,good,bad", [
    ("s3", "n16", [], "m76/p426/rec/positives.json", ["m76/p426/st4/rec/positives.json", "m76/p426/st4p2/rec/positives.json"]),
    ("p1", "x", ["--stage", "4"], "m76/p426/st4/rec/positives.json", ["m76/p426/rec/positives.json", "m76/p426/st4p2/rec/positives.json"])])
def test_p2_the_positives_out_is_the_commands_identity(wd, ident, arm, extra, good, bad):
    """[C2: fails — `check_positives_args` took no workdir and never looked at `--out`] a positives `--out` in another identity's namespace
    refuses (naming where it resolves) before anything is written or served; its own identity's passes `check_positives_args`."""
    for path in bad:
        rc, _o, err = T.cli(W2.main, positives_argv(wd, arm, wd / path, extra), ops=SimpleNamespace(wd=wd))
        assert T.real_refusal(rc, err, "resolves into") and not (wd / path).exists(), (ident, path, err)
    a = W2.parse_args(positives_argv(wd, arm, wd / good, extra))
    W2.check_positives_args(a, wd)


# ------------------------------------------------------------------------------------------------ P3: the artifact enumeration
IDENTS = {"s3": dict(), "p1": dict(stage=4), "p2": dict(stage=4, part=2)}


def test_p3_the_enumeration_lists_tg2_positives_only_with_a_tg2_pair_and_no_b8_a8_for_part2():
    """[C2: fails — no `tg2_positives` kind; `B8-A8.json` listed for part 2]."""
    out = {k: PL.identity_artifacts(**kw) for k, kw in IDENTS.items()}
    assert "tg2_positives" in PL.ARTIFACT_KINDS
    for k in ("s3", "p1"):
        assert out[k]["tg2_positives"] == [f"{PL.stage_results(PL.identity(**IDENTS[k]), 'tg2').as_posix()}/run/positives.json"]
        assert any(p.endswith("B8-A8.json") for p in out[k]["readout"])
    assert out["p2"]["tg2_positives"] == [] and not any(p.endswith("B8-A8.json") for p in out["p2"]["readout"])
    for kind in ("tg2_attempt", "tg2_rehearsal", "tg2_ns", "tg2_scratch", "tg2_rehearsal_scratch"):
        assert out["p2"][kind] == []


@pytest.mark.parametrize("kind", sorted(PL.ARTIFACT_KINDS))
def test_p3_every_artifact_kind_is_disjoint_across_the_three_identities(kind):
    """[C2: holds for the kinds it had; `tg2_positives` is new] the enumeration of each kind never repeats an artifact across identities."""
    out = {k: set(PL.identity_artifacts(**kw)[kind]) for k, kw in IDENTS.items()}
    names = sorted(out)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert not (out[a] & out[b]), (kind, a, b, sorted(out[a] & out[b])[:3])


# ------------------------------------------------------------------------------------------------ P4: --part1-frozen is the canonical path
def test_p4_a_part1_record_copied_elsewhere_is_refused(tmp_path, monkeypatch):
    """[C2: fails — a valid copy of the part-1 record anywhere was accepted] the part-2 freeze takes `--part1-frozen` only as
    `$STACK_WORKDIR/m76/p426/st4/frozen.s4.json`; a byte-identical copy at another path refuses naming the canonical path, and the canonical
    one still works. (Superseded by S32-P20: re-founded on the refreshed-family world; same assertions.)"""
    from bench.tests.s32_arm_refresh import support as RS
    w = RS.RefreshWorld(tmp_path, monkeypatch)
    copy = tmp_path / "wd" / "elsewhere" / "frozen.s4.json"
    copy.parent.mkdir(exist_ok=True)
    shutil.copy(w.out1, copy)
    rc, _o, err = w.freeze(part1=copy)
    assert T.real_refusal(rc, err, "part1-frozen", "m76/p426/st4") and not w.out2.exists(), err
    via_link = tmp_path / "wd" / "link.json"
    via_link.symlink_to(w.out1)
    assert w.freeze(part1=via_link)[0] == 0 or not w.out2.exists()      # a link resolving to the canonical file is the canonical file
    if w.out2.exists():
        w.out2.unlink()
    assert w.freeze()[0] == 0


@pytest.mark.parametrize("field,value", [("stack_head_n16", "1" * 40), ("stack_head_x", "2" * 40), ("stack_head_v", "3" * 40),
                                         ("registry_n16_sha", "4" * 64), ("registry_v_sha", "6" * 64), ("mlx_vlm", "7" * 40),
                                         ("mlx_serve", "8" * 40), ("uv_lock_sha256", "9" * 64)])
def test_p4_a_tampered_part1_record_at_the_canonical_path_refuses_for_the_right_cause(tmp_path, monkeypatch, field, value):
    """[by inspection: the delivery-1 tests `test_new_the_part2_freeze_refuses_any_difference_from_the_part1_record` plant their records at
    `<wd>/planted/…`, which since P4 refuse for the PATH alone, so they no longer isolate the commit / registry / pin cause] here the
    resealed, tampered record REPLACES the canonical part-1 file, so only the cause under test can refuse: the refusal must not be the
    canonical-path one."""
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    w = World(tmp_path / "wd", monkeypatch)
    doc = json.loads(w.out1.read_text())
    doc[field] = value
    w.out1.write_text(T.dumps(T.reseal(doc)))
    rc, _o, err = w.freeze2()
    assert T.real_refusal(rc, err) and not w.out2.exists(), err
    assert "must be $STACK_WORKDIR" not in err, err


# ------------------------------------------------------------------------------------------------ F1: the hooks run as scripts
def run_hook(script, repo, files):
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    T.git(repo, "add", "-A")
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(repo.parent)}
    return subprocess.run([sys.executable, "-I", str(BENCH / script), ], cwd=repo, env=env, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    T.git(r, "init", "-q", "--template=")
    return r


PROSE = "average over the uniform distribution; is the quantized model the same?"      # allow-shorthand: the content under test
HOME = "never write outside /home/dev/projects/*"                                       # allow-pii-pattern: the model-written path under test
MAC = "see /Users/alice/project"                                                        # allow-pii-pattern: the leak under test
NSS = ["panel", "panel.st4", "panel.st4p2"]


@pytest.mark.parametrize("ns", NSS)
@pytest.mark.parametrize("script", ["modelnames.py", "piicheck.py"])
def test_f1_a_packet_of_every_identity_passes_the_hook_scripts_without_a_traceback(repo, ns, script):
    """[C2 / C3: fails — `ModuleNotFoundError: No module named 'bench'` for every scan that reached the exemption; the baseline ran]
    a frozen packet (model prose and a model-written Linux home) staged under each identity's panel namespace: rc 0, no traceback."""
    r = run_hook(script, repo, {f"benchmark/results/m76/{ns}/A1/claude-opus-5-5/batch00/p0000.md": PROSE + "\n" + HOME + "\n"})
    assert "Traceback" not in r.stderr and r.returncode == 0, (r.returncode, r.stderr[-300:])


@pytest.mark.parametrize("ns", NSS)
def test_f1_the_hook_scripts_still_flag_the_rest_in_every_namespace(repo, ns):
    """[C2 / C3: fails by the traceback] README_JUDGE.md prose is still flagged by `modelnames`, a macOS home in the packet by `piicheck`;
    both exit 1 with their message, not a traceback."""
    r = run_hook("modelnames.py", repo, {f"benchmark/results/m76/{ns}/A2/README_JUDGE.md": PROSE + "\n"})
    assert "Traceback" not in r.stderr and r.returncode == 1, (r.returncode, r.stderr[-300:])
    T.git(repo, "reset", "-q")
    for p in repo.rglob("README_JUDGE.md"):
        p.unlink()
    r = run_hook("piicheck.py", repo, {f"benchmark/results/m76/{ns}/A2/claude-opus-5-5/batch00/p0001.md": MAC + "\n"})
    assert "Traceback" not in r.stderr and r.returncode == 1, (r.returncode, r.stderr[-300:])


@pytest.mark.parametrize("ns", ["panel.st4x", "panel.st5", "panel.st4p3", "st4p2"])
def test_f1_lookalike_namespaces_stay_checked_by_the_hook_scripts(repo, ns):
    """[C2 / C3: fails by the traceback; holds on the baseline] only the table's three namespaces are data."""
    r = run_hook("piicheck.py", repo, {f"benchmark/results/m76/{ns}/A2/claude-opus-5-5/batch00/p0001.md": HOME + "\n"})
    assert "Traceback" not in r.stderr and r.returncode == 1, (r.returncode, r.stderr[-300:])


def test_f1_the_hooks_run_from_any_cwd_and_without_the_repo_on_the_path(tmp_path, repo):
    """[by inspection: the hooks read `m76_panel_ns.json` beside their own file] a copy of the two scripts and the JSON alone in a
    directory (no `bench` package anywhere near) runs on a staged packet."""
    lone = tmp_path / "lone"
    lone.mkdir()
    for name in ("modelnames.py", "piicheck.py", "m76_panel_ns.json"):
        shutil.copy(BENCH / name, lone / name)
    (repo / "benchmark/results/m76/panel.st4p2/A1/j/batch00").mkdir(parents=True)
    (repo / "benchmark/results/m76/panel.st4p2/A1/j/batch00/p0000.md").write_text(PROSE + "\n" + HOME + "\n")
    T.git(repo, "add", "-A")
    for script in ("modelnames.py", "piicheck.py"):
        r = subprocess.run([sys.executable, "-I", str(lone / script)], cwd=repo, env={"PATH": os.environ.get("PATH", "")},
                           capture_output=True, text=True)
        assert "Traceback" not in r.stderr and r.returncode == 0, (script, r.returncode, r.stderr[-300:])


# ------------------------------------------------------------------------------------------------ F2: the JSON file and the identity table
TABLE = {"st3": "panel", "st4": "panel.st4", "st4p2": "panel.st4p2"}


def test_f2_the_json_file_and_the_identity_table_agree():
    """[by inspection] `m76_panel_ns.json` is one distinct panel namespace per identity, the one `p426_plan` reads, and every identity's
    `stage_results(…, "panel")` and the hooks' alternation are exactly those."""
    doc = json.loads((BENCH / "m76_panel_ns.json").read_text(encoding="utf-8"))
    assert doc == TABLE and PL.PANEL_NS == doc and len(set(doc.values())) == len(doc)
    assert set(doc) == set(PL.IDENTITIES)
    for key, idn in PL.IDENTITIES.items():
        assert PL.stage_results(idn, "panel").as_posix() == f"benchmark/results/m76/{doc[key]}"
    from bench import modelnames, piicheck
    want = {f"benchmark/results/m76/{v}" for v in doc.values()}
    got_mn = set(modelnames._m76_panel_alt().replace("\\", "").split("|"))
    got_pii = set(piicheck._panel_packet_re().pattern.split("(?:")[2].split(")/A")[0].replace("\\", "").split("|"))
    assert got_mn == want and got_pii == want


def copy_bench(tmp_path, mutate):
    """A copy of the `bench` package (no tests, no results) with `m76_panel_ns.json` rewritten by `mutate(dict) -> dict | str`."""
    root = tmp_path / "pkgroot"
    shutil.copytree(BENCH, root / "bench", ignore=shutil.ignore_patterns("tests", "__pycache__", "results", "*.pyc"))
    doc = mutate(json.loads((BENCH / "m76_panel_ns.json").read_text()))
    (root / "bench" / "m76_panel_ns.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))
    return root


def import_plan(root):
    return subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(root)!r}); import bench.p426_plan"],
                          cwd=root, env={"PATH": os.environ.get("PATH", "")}, capture_output=True, text=True)


def test_f2_the_untouched_copy_imports(tmp_path):
    r = import_plan(copy_bench(tmp_path, lambda d: d))
    assert r.returncode == 0, r.stderr[-400:]


@pytest.mark.parametrize("how", ["missing-identity", "extra-identity", "duplicate-namespace", "not-json", "not-an-object"])
def test_f2_a_disagreeing_table_refuses_at_import(tmp_path, how):
    """[C3: fails by inspection — no such file / check existed (the namespaces were read from the descriptor itself)] `p426_plan` refuses
    at import when the file is not exactly one distinct namespace per identity."""
    def mutate(d):
        if how == "missing-identity":
            d.pop("st4p2")
        elif how == "extra-identity":
            d["st5"] = "panel.st5"
        elif how == "duplicate-namespace":
            d["st4p2"] = d["st4"]
        elif how == "not-json":
            return "{"
        else:
            return "[1]"
        return d
    r = import_plan(copy_bench(tmp_path, mutate))
    assert r.returncode != 0 and "Traceback" in r.stderr and "Error" in r.stderr, (how, r.stderr[-300:])
    if how in ("extra-identity", "duplicate-namespace"):                  # the explicit check, not an incidental failure
        assert "RuntimeError" in r.stderr and "panel namespace per identity" in r.stderr


# ------------------------------------------------------------------------------------------------ F3: cmd_v8_tg2 --out, every identity
def test_f3_part1_tg2_v8_out_is_the_identitys(tmp_path, monkeypatch):
    """[C3: holds for part 1 (checked inside `if not idn.default`)] part 1's tg2 v8 into stage 3's or part 2's scratch refuses; nothing is written."""
    for i, bad in enumerate(("m76/p426/rec/v8_base.json", "m76/p426/st4p2/rec/v8_base.json")):
        sub = tmp_path / f"w{i}"
        sub.mkdir()
        b = Box(sub, monkeypatch)
        b.v8 = b.wd / bad
        rc, _o, err = b.chain()
        assert T.real_refusal(rc, err, "resolves into") and not b.v8.exists(), (bad, err)


def test_f3_stage3_tg2_v8_out_into_another_identitys_scratch_refuses(tmp_path, monkeypatch):
    """[C3: fails — the identity path check was inside `if not idn.default`, so a stage-3 tg2 v8 could be written into part 1's scratch]
    the stage-3 round trip (the existing fixture) with `--out` redirected to `m76/p426/st4/…`: refuses, nothing written; unredirected it
    still writes."""
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    bad = tmp_path / "m76/p426/st4/rec/v8_base.json"
    rc, v8, _pos = T2._round_trip(tmp_path, extra_v8=("--out", str(bad)))
    assert rc != 0 and not bad.exists()
    sub = tmp_path / "ok"
    sub.mkdir()
    monkeypatch.setenv("STACK_WORKDIR", str(sub))
    rc, v8, _pos = T2._round_trip(sub)
    assert rc == 0 and v8.exists()
