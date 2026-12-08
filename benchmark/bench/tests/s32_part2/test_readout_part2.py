"""S32-P5 acceptance 6 and 8 (constraints 8, 10 ¶ readout states, 11): the part-2 readout — "V − N16" with the stage-3 rule, the
role-key noise diagnostic, `part1` / `c396` per axis from part 1's committed SIGNALS.json, A8's `part1.verdict` with `c396 = "V − X only
(C404)"`, and the overall `v_eligible`.

THE WORLD. No harvested part-2 record exists before the build, so the `p426_signals all --stage 4 --part 2` CLI runs on a MINIMAL
world: a tmp git checkout holding `benchmark/results/m76/{ids.json, st4/SIGNALS.json}` (tracked, committed), a minimal part-2 B8 (two
accepted `longctx` pairs, an A7 stub), and the V − N16 axis sections of A1 / A5 / A7 injected at the three baseline functions that
produce them (`kv_a1`, `kv_a5`, `_kv_a7_section`; the leg loader and the decode estimator are stubbed) — canned from the committed
part-1 sections with the verdict changed. The harness is validated on the baseline for part 1 (it runs and reads the same sections).
What the tests assert is the part-2 record the CLI writes. Part 1's SIGNALS.json is read from `<--results-root>/st4/SIGNALS.json`
inside the `--repo` checkout (see `support`: the spec names no flag). The field PLACEMENT of `part1`, `v_eligible` (top level or
`header`) is accepted either way; `c396` / `part1` per axis are as the spec writes them (`axes.<AX>.c396`, `axes.<AX>.part1`).

[NEW] fails on the baseline (no `--part`); [INV] passes on it."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from bench import p426_signals as S
from bench.tests.s32_part2 import support as T

COMMITTED = json.loads((T.M76 / "st4" / "SIGNALS.json").read_text())
# S34-P4 (as S33-P1; Sol P3): these tests model part 1's sheet BEFORE its A8 readout (committed since `8fffc3df2`, S33-P21): the base
# is that historical sheet itself (git, pinned blob), never the current one with sections removed; the premises are asserted.
REAL = json.loads(T.pre_a8_sheet("SIGNALS.json"))
assert "A8" not in REAL["axes"], "the pre-A8 part-1 sheet has an A8 section"
assert COMMITTED["axes"]["A8"]["verdict"] == "PASS", "the committed part-1 sheet's A8 is not the S33-P21 PASS"
AXES = ("A1", "A5", "A7")
STATES = ("PASS", "LOSS", "UNDECIDED")


# ------------------------------------------------------------------------------------------------ canned sections
def section(axis, state):
    """A V − N16 (or part-1) axis section in the committed shape with the given verdict ('pending' = no verdict yet)."""
    sec = copy.deepcopy(REAL["axes"][axis])
    if state == "pending":
        return {"A1": dict(looks=[dict(look=1, status="pending (its items are not all B8-accepted)")], final_look=None),
                "A5": dict(status="incomplete: both A5 tier-1 blocks must be B8-accepted (no verdict on incomplete evidence)"),
                "A7": dict(status="pending (no Wave 2 record)")}[axis]
    label = f"{state} (canned)"
    if axis == "A1":
        sec["looks"][0].update(verdict=state, label=label)
    elif axis == "A5":
        sec["verdict"].update(verdict=state, label=label)
        sec.update(label=label)
    else:
        sec.update(verdict=state, label=label)
    return sec


def a8_section(state):
    if state in ("PASS", "LOSS", "UNDECIDED"):
        return dict(axis="A8", look=1, verdict=state, label=f"{state} (canned)", loss_bound=0.031, alpha=0.001)
    if state == "incomplete":
        return dict(status="incomplete: B8-A8 status 'partial' (no verdict on incomplete evidence)")
    if state == "not run":
        return dict(status="not run (A7 V − X not PASS)")
    raise ValueError(state)


class Readout:
    """One part-2 signals run on the minimal world."""

    def __init__(self, tmp_path, monkeypatch, *, p1=None, p2=None, a8=None, track=True, modify=False, p1_text=None):
        from bench import generate

        self.root = tmp_path / "chk"
        self.rows = self.root / "benchmark" / "results"
        self.m = self.rows / "m76"
        (self.m / "st4").mkdir(parents=True)
        (self.m / "st4p2").mkdir()
        shutil.copy(T.M76 / "ids.json", self.m / "ids.json")
        doc = copy.deepcopy(REAL)
        for axis, state in (p1 or {}).items():
            doc["axes"][axis] = section(axis, state)
        if a8 is not None:
            doc["axes"]["A8"] = a8_section(a8)
        self.p1_path = self.m / "st4" / "SIGNALS.json"
        self.p1_path.write_text(p1_text if p1_text is not None else T.dumps(doc))
        T.git(self.root, "init", "-q", "--template=")
        T.git(self.root, "add", "benchmark/results/m76/ids.json")
        if track:
            T.git(self.root, "add", "benchmark/results/m76/st4/SIGNALS.json")
        T.git(self.root, "commit", "-q", "-m", "records")
        if modify:
            self.p1_path.write_text(self.p1_path.read_text() + "\n")
        p2 = dict({a: "PASS" for a in AXES}, **(p2 or {}))
        sha = hashlib.sha256((self.m / "ids.json").read_bytes()).hexdigest()
        pairs = [dict(kind="longctx", block=b, accepted=True, keys=[], keys_accepted=0, identical={"n": 0}, speed_valid=True)
                 for b in ("b1", "b2")]
        axes = dict(wave1=dict(stage=4, part=2, pairs=pairs, dropped={"m1": "S31-P13 (as C352): M1 dropped"}, not_run=[],
                               frozen=dict(path="m76/wave1.st4p2/run/frozen.s4.json")))
        if p2["A7"] != "pending":
            axes["A7"] = dict(stage=4, part=2)
        self.b8_path = self.m / "st4p2" / "B8.json"
        self.b8_path.write_text(json.dumps(dict(lever="kv", stage=4, part=2, pair=["n16", "v"], axes=axes, inputs={"m76/ids.json": sha})))
        monkeypatch.setattr(generate, "results_root", lambda: self.rows)
        monkeypatch.setattr(S.V, "load_kv_leg", lambda *a, **k: {"rows": [], "result": {}})
        monkeypatch.setattr(S, "_kv_decode_wave1", lambda *a, **k: None)
        monkeypatch.setattr(S, "kv_a1", lambda *a, **k: section("A1", p2["A1"]))
        monkeypatch.setattr(S, "kv_a5", lambda *a, **k: section("A5", p2["A5"]))
        monkeypatch.setattr(S, "_kv_a7_section", lambda *a, **k: (section("A7", p2["A7"]), None))
        self.out_json, self.out_md = self.m / "st4p2" / "SIGNALS.json", self.m / "st4p2" / "SIGNALS.md"

    def run(self, extra=()):
        argv = ["all", "--lever", "kv", "--results-root", str(self.m), "--rows-root", str(self.rows), "--b8", str(self.b8_path),
                "--out-md", str(self.out_md), "--out-json", str(self.out_json), "--repo", str(self.root), *T.PART2, *extra]
        self.rc, _o, self.err = T.cli(S.main, argv)
        self.doc = json.loads(self.out_json.read_text()) if self.out_json.exists() else None
        return self

    def top(self, key):
        d = self.doc or {}
        return d.get(key) if key in d else (d.get("header") or {}).get(key)


def run(tmp_path, monkeypatch, **kw):
    r = Readout(tmp_path, monkeypatch, **kw).run()
    assert r.rc == 0, r.err
    return r


def c396(r, axis):
    return r.doc["axes"][axis]["c396"]


# ------------------------------------------------------------------------------------------------ the readout's labels and part1 record
def test_new_the_readout_is_labelled_v_minus_n16_and_stamped(tmp_path, monkeypatch):
    """[NEW] the header names the pair, the label "V − N16", `stage: 4`, `part: 2`; panel-only axes show `part1.verdict = "panel only"`
    and no `c396`; M1 shows `not_run`; A8 shows `c396 = "V − X only (C404)"`."""
    r = run(tmp_path, monkeypatch)
    h = r.doc["header"]
    assert h["label"] == "V − N16" and h["pair"] == ["n16", "v"] and h["stage"] == 4 and h["part"] == 2
    for ax in ("A2", "A3", "A4"):
        assert r.doc["axes"][ax]["part1"]["verdict"] == "panel only" and "c396" not in r.doc["axes"][ax], ax
    assert all(b["status"] == "not_run" for b in r.doc["axes"]["M1"]["blocks"].values()) and r.doc["axes"]["M1"].get("c396", "not_run") == "not_run"
    assert r.doc["axes"]["A8"]["c396"] == "V − X only (C404)"


def test_new_part1_is_recorded_with_path_sha256_and_label(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch)
    p1 = r.top("part1")
    assert p1["sha256"] == hashlib.sha256(r.p1_path.read_bytes()).hexdigest() and p1["label"] == "V − X"
    assert p1["path"].endswith("benchmark/results/m76/st4/SIGNALS.json") or p1["path"].endswith("st4/SIGNALS.json")
    assert not p1["path"].startswith("/")                                       # a public record: no absolute path


def test_new_each_mechanical_axis_carries_part1s_verdict_loss_bound_and_look(tmp_path, monkeypatch):
    """[NEW] `axes.<AX>.part1 = {verdict, loss_bound_pp, look}` read from the committed part-1 sheet, beside the V − N16 verdict."""
    r = run(tmp_path, monkeypatch)
    for axis in AXES:
        got = r.doc["axes"][axis]["part1"]
        assert set(got) >= {"verdict", "loss_bound_pp", "look"} and got["verdict"] == "PASS", (axis, got)
    assert r.doc["axes"]["A5"]["part1"]["loss_bound_pp"] == pytest.approx(9.2, abs=0.05)
    a1_final = next(lk for lk in REAL["axes"]["A1"]["looks"] if lk["look"] == REAL["axes"]["A1"]["final_look"])
    assert r.doc["axes"]["A1"]["part1"]["loss_bound_pp"] == pytest.approx(100 * a1_final["loss_bound"], abs=0.05)
    assert r.doc["axes"]["A1"]["part1"]["look"] == REAL["axes"]["A1"]["final_look"]


def test_new_the_part2_verdicts_are_stage3s_rule_unaltered_and_part1_is_never_recomputed(tmp_path, monkeypatch):
    """[NEW] the V − N16 sections are what the stage-3 functions produced (the injected ones), untouched by `part1` / `c396`; part 1's
    file is byte-identical afterwards (the part-2 readout never alters part 1)."""
    before = (Readout(tmp_path / "w0", monkeypatch).p1_path.read_bytes())
    r = run(tmp_path / "w1", monkeypatch, p2={"A1": "LOSS", "A7": "UNDECIDED"})
    assert r.p1_path.read_bytes() == before
    assert r.doc["axes"]["A7"]["verdict"] == "UNDECIDED" and r.doc["axes"]["A5"]["verdict"]["verdict"] == "PASS"
    assert r.doc["axes"]["A1"]["looks"][0]["verdict"] == "LOSS"


# ------------------------------------------------------------------------------------------------ c396 (constraint 8)
CASES = [(a, p1, p2) for a in AXES for p1, p2 in [("PASS", "PASS"), ("PASS", "LOSS"), ("LOSS", "PASS"), ("PASS", "UNDECIDED"),
                                                   ("UNDECIDED", "PASS"), ("pending", "PASS"), ("PASS", "pending"), ("LOSS", "LOSS")]]


@pytest.mark.parametrize("axis,p1,p2", CASES, ids=[f"{a}:{p1}/{p2}" for a, p1, p2 in CASES])
def test_new_c396_is_pass_only_when_both_verdicts_are_exactly_pass(tmp_path, monkeypatch, axis, p1, p2):
    """[NEW] `c396` = `PASS` (both verdicts exactly PASS) else `BLOCKED: <reason>` (either side LOSS, UNDECIDED, pending or not a PASS),
    for each mechanical axis, independently of the others."""
    r = run(tmp_path, monkeypatch, p1={axis: p1}, p2={axis: p2})
    got = c396(r, axis)
    if (p1, p2) == ("PASS", "PASS"):
        assert got == "PASS"
    else:
        assert got.startswith("BLOCKED: ") and len(got) > len("BLOCKED: "), got
        wanted = [w for w, st in (("V − X", p1), ("V − N16", p2)) if st != "PASS"]
        assert all(w in got for w in wanted), (wanted, got)
        if "pending" in (p1, p2):
            assert "pending" in got.lower() or (axis == "A5" and "incomplete" in got.lower())     # amended: A5's unfinished state is "incomplete"
    for other in AXES:
        if other != axis:
            assert c396(r, other) == "PASS", other                     # an axis's state is its own


def test_new_a_pending_a7_in_part1_blocks_a7_naming_the_pending_v_minus_x(tmp_path, monkeypatch):
    """[NEW] acceptance 6 as the spec words it ("the committed part-1 SIGNALS (A7 pending)"): with part 1's A7 pending, A7's `c396` is
    BLOCKED naming the pending V − X. NOTE: the committed part-1 SIGNALS.json at this baseline has A7 PASS (data(bench) commit
    9688c2c28), so the pending fixture is a modified copy; see the report."""
    r = run(tmp_path, monkeypatch, p1={"A7": "pending"})
    assert c396(r, "A7").startswith("BLOCKED") and "V − X" in c396(r, "A7") and "pending" in c396(r, "A7").lower()
    assert r.doc["axes"]["A7"]["part1"]["verdict"] != "PASS"


def test_new_a_part1_axis_absent_from_the_sheet_blocks(tmp_path, monkeypatch):
    r = Readout(tmp_path, monkeypatch)
    doc = json.loads(r.p1_path.read_text())
    del doc["axes"]["A5"]
    r2 = run(tmp_path / "w2", monkeypatch, p1_text=T.dumps(doc))
    assert c396(r2, "A5").startswith("BLOCKED") and c396(r2, "A1") == "PASS"


def test_new_with_the_committed_part1_signals_the_pass_axes_pass(tmp_path, monkeypatch):
    """[NEW] with the committed part-1 SIGNALS.json as is (A1 PASS, A5 PASS, A7 PASS) and V − N16 PASS everywhere, every mechanical
    `c396` is PASS."""
    r = run(tmp_path, monkeypatch)
    assert [c396(r, a) for a in AXES] == ["PASS", "PASS", "PASS"]


@pytest.mark.parametrize("how", ["untracked", "modified"])
def test_new_a_modified_or_untracked_part1_signals_is_a_reason(tmp_path, monkeypatch, how):
    """[NEW] part 1's SIGNALS.json must be tracked and unmodified in the checkout; otherwise a reason — the sheet refuses naming it, or
    every mechanical `c396` is BLOCKED with the reason (never a silent PASS)."""
    r = Readout(tmp_path, monkeypatch, track=how != "untracked", modify=how == "modified").run()
    words = ("untracked", "not tracked", "modified", "unmodified", "tracked", "committed")
    if r.rc != 0:
        assert T.real_refusal(r.rc, r.err) and any(w in r.err.lower() for w in words), r.err
        assert not r.out_json.exists()
    else:
        for axis in AXES:
            got = c396(r, axis)
            assert got.startswith("BLOCKED") and any(w in got.lower() for w in words), (axis, got)
        assert str(r.top("v_eligible")).startswith("BLOCKED")


def test_new_the_readout_is_a_pure_function_of_its_inputs(tmp_path, monkeypatch):
    """[NEW] regenerating with the same inputs is byte-identical; a changed part-1 SIGNALS changes the recorded sha256 and the output
    (visible, never silent)."""
    a = run(tmp_path / "a", monkeypatch)
    first_json, first_md = a.out_json.read_bytes(), a.out_md.read_bytes()
    a.out_json.unlink()
    a.out_md.unlink()
    assert a.run().rc == 0 and a.out_json.read_bytes() == first_json and a.out_md.read_bytes() == first_md
    changed = copy.deepcopy(REAL)
    changed["axes"]["A5"]["verdict"]["label"] = "PASS (loss bound 9.2 pp, edited)"
    b = run(tmp_path / "b", monkeypatch, p1_text=T.dumps(changed))
    assert b.top("part1")["sha256"] != a.top("part1")["sha256"] and b.out_json.read_bytes() != first_json


# ------------------------------------------------------------------------------------------------ A8 (constraint 10) and v_eligible (11)
def test_new_a8_in_the_committed_part1_sheet_is_pending(tmp_path, monkeypatch):
    """[NEW] the committed part-1 SIGNALS has no A8 section → `axes.A8.part1.verdict = "pending"`."""
    assert "A8" not in REAL["axes"]
    r = run(tmp_path, monkeypatch)
    assert r.doc["axes"]["A8"]["part1"]["verdict"] == "pending" and r.doc["axes"]["A8"]["c396"] == "V − X only (C404)"


@pytest.mark.parametrize("a8,expect", [("PASS", "PASS"), ("LOSS", "LOSS"), ("UNDECIDED", "UNDECIDED"), ("incomplete", None),
                                       ("not run", None)])
def test_new_a8_part1_verdict_carries_the_part1_state(tmp_path, monkeypatch, a8, expect):
    """[NEW] `axes.A8.part1.verdict` is part 1's A8 state: the B7 verdict, `incomplete` (as stage 3's) or `not run (A7 V − X not PASS)`."""
    if a8 == "not run":          # amended: the candidate derives it — no A8 section in part 1's sheet and A7 V − X not PASS
        r = run(tmp_path, monkeypatch, p1={"A7": "pending"})
    else:
        r = run(tmp_path, monkeypatch, a8=a8)
    got = r.doc["axes"]["A8"]["part1"]["verdict"]
    if expect:
        assert got == expect
    elif a8 == "incomplete":
        assert str(got).startswith("incomplete")
    else:
        assert str(got).startswith("not run")
    assert r.doc["axes"]["A8"]["c396"] == "V − X only (C404)"


@pytest.mark.parametrize("a8", ["LOSS", "UNDECIDED", "pending", "incomplete", "not run", "PASS"])
def test_new_a8_never_blocks_or_passes_a1_a5_a7(tmp_path, monkeypatch, a8):
    """[NEW] A8 never changes an axis's own state: A1 / A5 / A7 `c396` are PASS whatever part 1's A8 says."""
    r = run(tmp_path, monkeypatch, a8=None if a8 == "pending" else a8)
    assert [c396(r, a) for a in AXES] == ["PASS", "PASS", "PASS"]


ELIGIBILITY = [
    ({}, "PASS", True), ({}, "LOSS", False), ({}, "UNDECIDED", False), ({}, "pending", False), ({}, "incomplete", False),
    ({}, "not run", False),
    ({"A1": "LOSS"}, "PASS", False), ({"A5": "UNDECIDED"}, "PASS", False), ({"A7": "pending"}, "PASS", False),
    ({"A1": "LOSS", "A5": "UNDECIDED", "A7": "pending"}, "LOSS", False),
]


@pytest.mark.parametrize("p2,a8,ok", ELIGIBILITY, ids=[f"{'+'.join(f'{k}:{v}' for k, v in p2.items()) or 'axes-pass'}|A8:{a8}" for p2, a8, ok in ELIGIBILITY])
def test_new_v_eligible_is_pass_only_for_all_pass_else_blocked_listing_every_reason(tmp_path, monkeypatch, p2, a8, ok):
    """[NEW] acceptance 8: `v_eligible` = `PASS` only when A1, A5 and A7 each have `c396 = PASS` AND part 1's A8 V − X verdict is exactly
    PASS; else `BLOCKED: <every reason>` (each failing axis named); it never changes an axis's own state."""
    r = run(tmp_path, monkeypatch, p2=p2, a8=None if a8 == "pending" else a8)
    got = r.top("v_eligible")
    if ok:
        assert got == "PASS"
    else:
        assert isinstance(got, str) and got.startswith("BLOCKED: "), got
        failing = [a for a in AXES if a in p2] + (["A8"] if a8 != "PASS" else [])
        assert all(a in got for a in failing), (failing, got)
        if a8 == "pending":
            assert "pending" in got.lower()
    for axis in AXES:                                                   # v_eligible never changes an axis's own state
        assert r.doc["axes"][axis]["c396"] == ("PASS" if axis not in p2 else r.doc["axes"][axis]["c396"])
        assert (axis in p2) == (r.doc["axes"][axis]["c396"] != "PASS")


def test_new_v_eligible_with_the_committed_part1_signals_names_a8_pending(tmp_path, monkeypatch):
    """[NEW] the committed part-1 SIGNALS (A8 absent): BLOCKED naming A8 pending (and A7 too when part 1's A7 is pending — the spec's
    premise, a modified copy here; the committed file has A7 PASS, see the report)."""
    r = run(tmp_path, monkeypatch)
    got = r.top("v_eligible")
    assert got.startswith("BLOCKED: ") and "A8" in got and "pending" in got.lower() and "A7" not in got
    r2 = run(tmp_path / "w2", monkeypatch, p1={"A7": "pending"})
    got2 = r2.top("v_eligible")
    assert got2.startswith("BLOCKED: ") and "A7" in got2 and "A8" in got2 and "pending" in got2.lower()


def test_new_v_eligible_is_blocked_by_a_part1_sheet_that_is_not_a_trusted_input(tmp_path, monkeypatch):
    r = Readout(tmp_path, monkeypatch, track=False).run()
    if r.rc == 0:
        assert str(r.top("v_eligible")).startswith("BLOCKED")
    else:
        assert T.real_refusal(r.rc, r.err)


# ------------------------------------------------------------------------------------------------ the stage-3 rule, the A7 session set, the role-key noise
SESSIONS = ("s1", "s2", "s3")


def a7_maps(n=43, fail_test=(), fail_ref=()):
    ref = {f"py/{k}": {s: int((k, s) not in fail_ref) for s in SESSIONS} for k in range(n)}
    test = {f"py/{k}": {s: int((k, s) not in fail_test) for s in SESSIONS} for k in range(n)}
    return test, ref


def test_new_a7_vs_n16_is_stage3s_rule_on_the_same_sessions_with_the_role_key_noise_diagnostic():
    """[NEW] acceptance 6: V − N16 at A7 is B7's `axis_verdict("A7", look, test, ref)` (the stage-3 rule: same α*, loss bound, verdict,
    per-session results) over the A7 session set (s1, s2, s3); the reference within-arm diagnostic is under the role key
    (`reference_arm`, `reference_within`) — never `n16_within` (stage 3 keeps that for its N16 reference); same numbers as stage 3's."""
    test, ref = a7_maps(fail_test=[(k, "s2") for k in range(0, 43, 7)], fail_ref=[(k, "s1") for k in range(0, 43, 9)])
    p2 = S.kv_a7(test, ref, ref_arm="n16", stage=4, part=2)
    s3 = S.kv_a7(test, ref, ref_arm="n16")
    for k in ("verdict", "alpha", "loss_bound", "lo", "hi", "per_session", "interaction_flag", "size_warnings", "descriptive"):
        assert p2[k] == s3[k], k
    assert sorted(p2["per_session"]) == list(SESSIONS)
    nf = p2["noise_floor"]
    assert "n16_within" not in nf and nf["reference_arm"] == "n16" and nf["reference_within"] == s3["noise_floor"]["n16_within"]
    assert nf["test_vs_ref"] == s3["noise_floor"]["test_vs_ref"] and "diagnostic only" in nf["note"]
    assert set(nf["reference_within"]) == {"s1-s2", "s1-s3", "s2-s3"}


def test_inv_part1_and_stage3_noise_floor_shapes_are_untouched():
    """[INV] part 1 (X reference): `reference_arm` = x + `reference_within`; stage 3: N16 reference keeps `n16_within`, X reference none."""
    test, ref = a7_maps()
    nf1 = S.kv_a7(test, ref, ref_arm="x", stage=4)["noise_floor"]
    assert nf1["reference_arm"] == "x" and "reference_within" in nf1 and "n16_within" not in nf1
    assert set(S.kv_a7(test, ref, ref_arm="n16")["noise_floor"]) == {"n16_within", "test_vs_ref", "note"}
    assert "noise_floor" not in S.kv_a7(test, ref, ref_arm="x")


def test_new_the_part2_sheet_skeleton_is_labelled_and_stamped():
    """[NEW] the part-2 header: label "V − N16", `stage: 4`, `part: 2`; part 1's header keeps `stage: 4` and has no `part`; stage 3's has
    neither."""
    h = S.kv_sheet_skeleton(("n16", "v"), stage=4, part=2)["header"]
    assert h["label"] == "V − N16" and h["stage"] == 4 and h["part"] == 2
    h1 = S.kv_sheet_skeleton(("x", "v"), stage=4)["header"]
    assert h1["label"] == "V − X" and h1["stage"] == 4 and "part" not in h1
    h3 = S.kv_sheet_skeleton(("n16", "x"))["header"]
    assert "stage" not in h3 and "part" not in h3
    with pytest.raises(Exception):
        S.kv_sheet_skeleton(("x", "v"), stage=4, part=2)                     # part 2 is (n16, v) only


def test_new_the_part2_markdown_sheet_names_v_minus_n16(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch)
    assert "V − N16" in r.out_md.read_text()


def test_s34_the_committed_part1_sheet_with_its_a8_pass_makes_v_eligible_pass(tmp_path, monkeypatch):
    """S34-P4: the committed part-1 SIGNALS as it is (A8 V − X PASS, S33-P21) → `axes.A8.part1.verdict` PASS and `v_eligible` PASS
    (S33-P22's reading)."""
    r = Readout(tmp_path, monkeypatch, p1_text=T.dumps(COMMITTED)).run()
    assert r.rc == 0, r.err
    assert r.doc["axes"]["A8"]["part1"]["verdict"] == "PASS" and r.top("v_eligible") == "PASS"
