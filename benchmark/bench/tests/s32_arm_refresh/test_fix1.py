"""S32-P20, fix round 1 (the designer's dispositions D1 – D4 and the fix report's items 1 – 10), third delivery.

Each test names the report item it covers and where it fails on candidate 1 (baseline + `candidate1-applied.diff`, run in a scratch
copy): "C1: fails" = fails there for the reason the fix repairs; "by inspection" = no behaviour of candidate 1 to fail on (a wiring the
fixtures cannot observe). Classes: [NEW] new behaviour. Where candidate 2 names an interface the spec does not (functions of
`p426_plan`, `BoxOps` seams, record fields), the test uses it and says so.

Item 1  venv manifest: location-independent file content; real package-file edits; the two-distribution overwrite order; the
        ruling that `uv_cache.json` is never hashed.
Item 2  a one-sided plan constant refuses.            Item 3  the clean + env checks before every execution (+ D1 / D4).
Item 4  the rehearsal bound to the refreshed heads.    Item 5  the shipped base.    Item 6  the closed proof schema, no truncation.
Item 7  the plan interpreter.   Item 8  leg rows.   Item 9  tg1 files + the part-2 tg1 v8 binding.   Item 10  schema-driven normalisation.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

import pytest

from bench import p426_freeze as fz
from bench import p426_hooks as ph
from bench import p426_plan as PL
from bench import p426_wave2 as W2
from bench.tests.s32_arm_refresh import support as S
from bench.tests.s32_arm_refresh.test_refresh_a8_v8 import RefreshBox
from bench.tests.s32_part2 import support as T
from bench.tests.s32_part2.test_a8_v8_candidate import sequencer


# ------------------------------------------------------------------------------------------------ fixtures
@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda **mutate: S.RefreshWorld(tmp_path, monkeypatch, mutate=mutate or None)


@pytest.fixture(scope="module")
def accepted(tmp_path_factory):
    """One accepted part-2 freeze, shared by the record-level tests (they only read / copy it): (world, record)."""
    with pytest.MonkeyPatch.context() as mp:
        w = S.RefreshWorld(tmp_path_factory.mktemp("fix1"), mp)
        yield w, w.accepted()


def reference_of(doc, arm):
    return PL.refresh_env_reference(doc, arm)


def refused(w, err, rc, *tokens):
    assert T.real_refusal(rc, err), (rc, err)
    assert not w.out2.exists(), "nothing is written on a refusal"
    assert S.says(err, *tokens), f"the refusal must name {tokens}: {err}"


def venv_pair(tmp_path, launcher=True, **mutate_b):
    """Two venvs of the same content at DIFFERENT paths (each launcher / shebang names its own venv): (manifest A, manifest B)."""
    interp = S.make_interpreter(tmp_path / "interp", "python3.12")
    for side, kw in (("a", {}), ("b", mutate_b)):
        root = tmp_path / side / "wt"
        root.mkdir(parents=True)
        S.make_venv(root, ".venv", interp, launcher=launcher, **kw)
    return PL.venv_manifest(tmp_path / "a" / "wt", ".venv"), PL.venv_manifest(tmp_path / "b" / "wt", ".venv")


# ------------------------------------------------------------------------------------------------ item 1: the venv manifest
def test_item1_two_venvs_at_different_paths_naming_themselves_are_equal(tmp_path):
    """[NEW] item 1 / the ruling: venvs at two paths, each with console-script shebangs and a launcher file naming ITS venv, and
    different `uv_cache.json` timestamps, have equal manifests. C1: fails (it hashed each RECORD, which lists the launcher's sha256,
    so the two RECORDs differ with the path)."""
    a, b = venv_pair(tmp_path)
    site = "lib/python3.12/site-packages"
    launcher = lambda side: (tmp_path / side / "wt/.venv" / site / "zzmarker/_launcher.py").read_text()  # noqa: E731
    assert launcher("a") != launcher("b") and str(tmp_path / "a") in launcher("a"), "fixture: each launcher names its own venv"
    stamp = lambda side: (tmp_path / side / "wt/.venv" / site / f"zzmarker-{S.MARKER_VERSION}.dist-info/uv_cache.json").read_text()  # noqa: E731
    assert stamp("a") != stamp("b"), "fixture: the uv install timestamps differ"
    assert PL.manifest_differences(a, b, "x") == []


def test_item1_an_edit_to_a_hashed_package_file_differs(tmp_path):
    """[NEW] item 1: one byte of a RECORD-listed package file changes under an unchanged version and an unchanged RECORD: the manifest
    differs, naming the distribution. C1: fails (the RECORD file itself was hashed: unchanged, so nothing differed)."""
    a, b = venv_pair(tmp_path, launcher=False, record_flavour={"datasets": "edited"})
    problems = PL.manifest_differences(a, b, "x")
    assert any("datasets" in p for p in problems), problems


def test_item1_two_distributions_overwriting_one_file_in_different_orders_differ(tmp_path):
    """[NEW] item 1: `zzdist-a` and `zzdist-b` both list `zzshared/mod.py`; whichever installed last owns the bytes. The same
    distributions installed in the other order leave other bytes: a real difference, named on both distributions. C1: fails (the two
    RECORDs are identical in either order)."""
    a, b = venv_pair(tmp_path, launcher=False, shared_last="a")
    text = "\n".join(PL.manifest_differences(a, b, "x"))
    assert "zzdist-a" in text and "zzdist-b" in text, text


def test_item1_the_uv_cache_file_is_never_hashed_even_when_listed(tmp_path):
    """[NEW] the designer's ruling: `uv_cache.json` (uv install timestamps, never imported) is excluded, though RECORD lists it. C1:
    fails only through the RECORD-bytes path (covered by the first test); written separately so the ruling has its own failing
    statement: the same venv with ONLY the stamp changed is equal."""
    a, b = venv_pair(tmp_path, launcher=False, uv_stamp=123)
    assert PL.manifest_differences(a, b, "x") == []


def test_item1_a_changed_interpreter_version_is_reported_by_running_it(tmp_path):
    """[NEW] item 1: the interpreter's version is what `bin/python -I -S -c 'import sys;print(sys.version)'` prints (run, not read from
    `pyvenv.cfg`, which says the same on both sides here): a wrapper reporting another version differs. C1: fails (it read the cfg)."""
    a, b = venv_pair(tmp_path, launcher=False, interp_version="other")
    problems = PL.manifest_differences(a, b, "x")
    assert any("interpreter" in p and "version" in p for p in problems), problems


def test_item1_a_manifest_of_an_interpreter_that_cannot_report_refuses(tmp_path):
    """[NEW] item 1: if the version cannot be read on a side, the comparison refuses (both sides unreadable included) rather than
    comparing two `None`s as equal."""
    interp = S.make_interpreter(tmp_path / "interp", "python3.12")
    for side in "ab":
        root = tmp_path / side / "wt"
        root.mkdir(parents=True)
        S.make_venv(root, ".venv", interp)
        (root / ".venv/bin/python").unlink()
        (root / ".venv/bin/python").write_text("#!/bin/sh\nexit 3\n")
        (root / ".venv/bin/python").chmod(0o755)
    a, b = PL.venv_manifest(tmp_path / "a/wt", ".venv"), PL.venv_manifest(tmp_path / "b/wt", ".venv")
    assert any("interpreter" in p for p in PL.manifest_differences(a, b, "x"))


@pytest.mark.parametrize("spec,tokens", [
    (dict(shared_last="a"), ("zzdist-a", "zzdist-b")),
    (dict(record_flavour={"datasets": "edited"}), ("datasets",)),
], ids=["overwrite-order", "package-file-edit"])
def test_item1_the_execution_check_refuses_what_the_manifest_differs_on(world, spec, tokens):
    """[NEW] item 1 through the per-execution check (in place: part 1's venv is the refreshed venv, so the difference arises after
    the freeze): the same two differences, refused, naming the distribution(s); control: unchanged passes. C1: fails (no such check)."""
    w = world()
    doc = w.accepted()
    ref = reference_of(doc, "x")
    assert PL.refresh_execution_problems(w.roots["x"], PL.ST4P2, ref, "x") == []
    w.mutate_venv("x", **spec)
    problems = PL.refresh_execution_problems(w.roots["x"], PL.ST4P2, ref, "x")
    assert problems and all(any(t in p for p in problems) for t in tokens), problems


# ------------------------------------------------------------------------------------------------ item 2: one-sided constants
def test_item2_a_constant_on_one_side_only_refuses(world):
    """[NEW] item 2: the refreshed code turns the leg timeout into a value the extractor does not list (a string): the constant is on
    one side only. The freeze refuses naming the module and the constant. C1: fails (rc 0: reported in `constants_one_side`, never
    refused)."""
    w = world(code={"benchmark/bench/p426_wave1.py": ("LEG_TIMEOUT_S = 6 * 3600 + 5400", "LEG_TIMEOUT_S = str(6 * 3600 + 99999)")})
    rc, _o, err = w.freeze()
    refused(w, err, rc, "LEG_TIMEOUT_S", "only")


def test_item2_the_accepted_record_holds_no_one_sided_constant(accepted):
    """[NEW] item 2: the proof's `constants_one_side` is `{}` (a closed fact, checked by the schema)."""
    _w, doc = accepted
    assert doc["refresh"]["plan"]["constants_one_side"] == {}


# ------------------------------------------------------------------------------------------------ item 3: checks before every execution
def test_item3_the_execution_check_is_clean_on_the_frozen_family(accepted):
    """[NEW-seam] item 3: `refresh_execution_problems(root, identity, the record's manifests, what)` — candidate 2's function, the
    check each Wave 1 launch, `_main_kv` start and sequencer launch runs — is empty on the family as frozen. C1: AttributeError."""
    w, doc = accepted
    for arm in S.PIN_ARMS:
        assert PL.refresh_execution_problems(w.roots[arm], PL.ST4P2, reference_of(doc, arm), arm) == []


@pytest.mark.parametrize("plant,token", [
    ("pth", "hook.pth"), ("dist", "zzlate"), ("edit", "datasets"), ("stray", "late_stray.py"), ("ignored", "late_ignored.py"),
    ("skip-worktree", "harness_stub.py"), ("assume-unchanged", "harness_stub.py")])
def test_item3_a_change_after_the_freeze_refuses_before_execution(accepted, plant, token):
    """[NEW-seam] item 3 / D1: after the freeze, something that executes changes in a refreshed worktree — a `.pth`, an extra
    distribution, a hashed package file, an untracked file, a git-ignored file, a tracked file hidden with skip-worktree /
    assume-unchanged — and the pre-execution check names it. C1: no such function (the clean check never saw the flags; no env
    comparison ran after the freeze). The worktree is restored after each case."""
    w, doc = accepted
    root = w.roots["v"]
    site = root / ".venv/lib/python3.12/site-packages"
    undo = []
    if plant == "pth":
        (site / "hook.pth").write_text("import hook\n")
        undo.append(lambda: (site / "hook.pth").unlink())
    elif plant == "dist":
        S.make_venv(root, ".venv", w.interp, extra_dists=("zzlate",))
        undo.append(lambda: shutil.rmtree(site / "zzlate-0.1.dist-info"))
        undo.append(lambda: shutil.rmtree(site / "zzlate"))
    elif plant == "edit":
        f = site / "datasets/__init__.py"
        old = f.read_text()
        f.write_text(old + "# edited\n")
        undo.append(lambda: f.write_text(old))
    elif plant == "stray":
        S.RefreshWorld._plant(root / "late_stray.py")
        undo.append(lambda: (root / "late_stray.py").unlink())
    elif plant == "ignored":
        exclude = Path(T.git(root, "rev-parse", "--git-common-dir")) / "info" / "exclude"
        exclude = exclude if exclude.is_absolute() else root / exclude
        before = exclude.read_text() if exclude.exists() else ""
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text(before + "/late_ignored.py\n")
        S.RefreshWorld._plant(root / "late_ignored.py")
        undo.append(lambda: (root / "late_ignored.py").unlink())
        undo.append(lambda: exclude.write_text(before))
    else:
        f = root / "benchmark/bench/harness_stub.py"
        old = f.read_text()
        f.write_text("HARNESS = 666  # modified after the freeze\n")
        T.git(root, "update-index", f"--{plant}", "benchmark/bench/harness_stub.py")
        undo.append(lambda: (T.git(root, "update-index", f"--no-{plant}", "benchmark/bench/harness_stub.py"), f.write_text(old)))
    try:
        problems = PL.refresh_execution_problems(root, PL.ST4P2, reference_of(doc, "v"), "v")
        assert any(token in p for p in problems), problems
    finally:
        for fn in reversed(undo):
            fn()
    assert PL.refresh_execution_problems(root, PL.ST4P2, reference_of(doc, "v"), "v") == [], "restored: clean again"


def test_item3_a_missing_reference_refuses(accepted):
    """[NEW-seam] item 3: an execution with no recorded manifest to compare with refuses (never passes for want of a reference)."""
    w, _doc = accepted
    assert PL.refresh_execution_problems(w.roots["v"], PL.ST4P2, None, "v")


def positives_run(b):
    b.rec.mkdir(parents=True, exist_ok=True)
    rc, _o, err = b.make_positives()
    return rc, err


def test_item3_positives_on_a_refreshed_x_refuse_a_git_ignored_file(tmp_path, monkeypatch):
    """[NEW] D4: `p426_wave2 positives` runs the full clean check (`--ignored`, flags) on the refreshed X' before anything runs;
    control: the same box without the stray file runs. C1: fails (positives checked only `git status --porcelain`)."""
    ok = RefreshBox(tmp_path / "ok", monkeypatch)
    rc, err = positives_run(ok)
    assert rc == 0, err
    b = RefreshBox(tmp_path / "bad", monkeypatch, mutate={"ignored": {"x": "planted_ignored.py"}})
    rc, err = positives_run(b)
    assert T.real_refusal(rc, err) and "planted_ignored.py" in err and not b.positives.exists(), err


def test_item3_a_sequencer_launch_refuses_an_env_change_after_the_v8(tmp_path, monkeypatch):
    """[NEW] item 3: part 1's A8 sequencer (`verify_world`, run before every launch) recomputes the refreshed arms' env manifests and
    compares them with the v8's `refresh.venv`: a `.pth` added to the refreshed X' venv after the v8 stops the run, naming it;
    control: before the change the same call passes. C1: fails (no env comparison; the ignored `.venv` is invisible to its clean check)."""
    b = RefreshBox(tmp_path, monkeypatch)
    assert b.chain()[0] == 0
    seq = sequencer(b)
    seq.verify_world()                                                      # control: no refusal
    site = b.roots["x"] / ".venv/lib/python3.12/site-packages"
    (site / "hook.pth").write_text("import hook\n")
    with pytest.raises(W2.Stop) as exc:
        sequencer(b).verify_world()
    assert "hook.pth" in str(exc.value), exc.value


# ------------------------------------------------------------------------------------------------ item 4: the rehearsal bound
def staged(b, *, rehearsal_pth=False, positives_pth=False, old_head_at_rehearsal=False):
    """`RefreshBox.chain()` with one stage altered: rehearsal on the old X commit / with a planted `.pth`; positives with a `.pth`."""
    site = b.roots["x"] / ".venv/lib/python3.12/site-packages"
    hook = site / "hook.pth"
    if rehearsal_pth:
        hook.write_text("import hook\n")
    saved = b.heads["x"]
    if old_head_at_rehearsal:
        b.heads["x"] = b.rw.old["x"]
    rc, _o, err = b.rehearsal()
    b.heads["x"] = saved
    assert rc == 0, ("rehearsal", err)
    if rehearsal_pth:
        hook.unlink()
    r2 = b.leg("tg2-m76-st4-v-rehearsal-r2", "INVALID", inject="reconcile-mismatch", elapsed=300.0)
    r3 = b.leg("tg2-m76-st4-x-rehearsal-r3", "VALID", inject="stall-kill", elapsed=200.0)
    if positives_pth:
        hook.write_text("import hook\n")
    rc, _o, err = b.make_positives()
    assert rc == 0, ("positives", err)
    if positives_pth:
        hook.unlink()
    return b.freeze(b.v8_argv(r2, r3))


def test_item4_a_rehearsal_run_on_other_commits_is_refused(tmp_path, monkeypatch):
    """[NEW] item 4: the rehearsal manifest records the X commit the rehearsal ran on; a v8 on the refreshed X' refuses a manifest
    written at part 1's X, naming `x_commit`. C1: fails (rc 0: the rehearsal was never bound to the heads)."""
    b = RefreshBox(tmp_path, monkeypatch)
    rc, _o, err = staged(b, old_head_at_rehearsal=True)
    assert T.real_refusal(rc, err) and not b.v8.exists() and "rehearsal" in err.lower() and "x_commit" in err, err


def test_item4_a_rehearsal_leg_without_its_arm_and_head_is_refused(tmp_path, monkeypatch):
    """[NEW] item 4: each rehearsal leg's `leg.json` records `arm` and `arm_commit` (written at launch on refreshed arms); a leg that
    records another commit (here: part 1's V) refuses, naming the leg. C1: fails (rc 0)."""
    class Bad(RefreshBox):
        def leg(self, name, state, *, inject, elapsed):
            root = super().leg(name, state, inject=inject, elapsed=elapsed)
            if "-v-" in name:
                doc = json.loads((root / "leg.json").read_text())
                (root / "leg.json").unlink()
                doc.pop("sha256", None), doc.pop("created", None)
                ph.write_exclusive(root / "leg.json", dict(doc, arm_commit=self.rw.old["v"]))
            return root
    b = Bad(tmp_path, monkeypatch)
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err) and not b.v8.exists() and "rehearsal-r2" in err, err


def test_item4_a_rehearsal_manifest_with_another_env_is_refused(tmp_path, monkeypatch):
    """[NEW] item 4: the manifest records the env manifests (`refresh_env`) the rehearsal ran under; a `.pth` present during the
    rehearsal only (removed before the v8) differs from the proof's: refused, naming it. C1: fails (rc 0)."""
    b = RefreshBox(tmp_path, monkeypatch)
    rc, _o, err = staged(b, rehearsal_pth=True)
    assert T.real_refusal(rc, err) and not b.v8.exists() and "hook.pth" in err and "rehearsal" in err.lower(), err


def test_item4_positives_run_under_another_env_are_refused(tmp_path, monkeypatch):
    """[NEW] item 4: the positives record `refresh_env`; the tg2 v8 requires it equal to the proof's: a `.pth` during the positives
    only is refused, naming it. C1: fails (rc 0)."""
    b = RefreshBox(tmp_path, monkeypatch)
    rc, _o, err = staged(b, positives_pth=True)
    assert T.real_refusal(rc, err) and not b.v8.exists() and "hook.pth" in err and "positives" in err.lower(), err


def test_item4_the_aligned_chain_is_accepted(tmp_path, monkeypatch):
    """[NEW] control of the item-4 cases: the same staged helper with nothing altered writes the v8."""
    b = RefreshBox(tmp_path, monkeypatch)
    rc, _o, err = staged(b)
    assert rc == 0, err
    assert set(json.loads(b.manifest.read_text())["refresh_env"]) == {"x", "v"}


# ------------------------------------------------------------------------------------------------ item 5: the shipped base
def test_item5_a_tg2_v8_on_a_family_whose_base_is_not_on_main_is_refused(tmp_path, monkeypatch):
    """[NEW] item 5: N16' must be the shipped main plus the KV delta, and the shipped main an ancestor of `refs/heads/main`: with
    `main` moved back to part 1's shipped commit (the refreshed base is not on it) the v8 refuses, naming `main`. C1: fails (it took
    the shipped main from the family itself, X'^^, and never looked at `main`)."""
    b = RefreshBox(tmp_path, monkeypatch, mutate={"main_to": "old"})
    rc, _o, err = b.chain()
    assert T.real_refusal(rc, err) and not b.v8.exists() and S.says(err, "ancestor|shipped", "main"), err


@pytest.mark.parametrize("main_to", ["old", "descendant"])
def test_item5_the_part2_freeze_refuses_a_base_that_is_not_main(world, main_to):
    """[NEW] item 5 at the part-2 freeze: `main` moved to part 1's shipped commit or on past the refreshed base: refused, naming the
    shipped base / `main`. (C1 also refused here, through the stage-4 base rule; the case guards the new `shipped` check.)"""
    w = world(main_to=main_to)
    rc, _o, err = w.freeze()
    refused(w, err, rc, "shipped|main")


def test_item5_the_record_holds_the_shipped_base(accepted):
    """[NEW] item 5: `refresh.shipped` is recorded (its fields are the implementation's; the value is the shipped main commit)."""
    w, doc = accepted
    assert w.m2 in json.dumps(doc["refresh"]["shipped"])


# ------------------------------------------------------------------------------------------------ item 6: the closed proof schema
def mutate_refresh(doc, fn):
    d = copy.deepcopy(doc)
    fn(d["refresh"])
    return d


def first_leaf_dict(d, depth):
    for _ in range(depth):
        d = d[next(iter(d))]
    return d


SCHEMA_CASES = [
    ("extra-top-field", lambda r: r.__setitem__("zz_extra", 1), "zz_extra"),
    ("extra-served-field", lambda r: r["served"]["v"]["part1"].__setitem__("zz_extra", 1), "zz_extra"),
    ("extra-venv-field", lambda r: r["venv"]["v"].__setitem__("zz_extra", 1), "zz_extra"),
    ("extra-plan-field", lambda r: r["plan"].__setitem__("zz_extra", 1), "zz_extra"),
    ("missing-pins", lambda r: r.pop("pins"), "pins"),
    ("missing-shipped", lambda r: r.pop("shipped"), "shipped"),
    ("missing-plan-reference", lambda r: r["plan"].pop("reference"), "reference"),
    ("wrong-plan-pair", lambda r: r["plan"]["refreshed"].__setitem__("pair", ["x", "v"]), "pair"),
    ("a-one-sided-constant", lambda r: r["plan"].__setitem__("constants_one_side", {"plan.wave1.constants.p426_wave1": ["X_S"]}),
     "constants_one_side"),
    ("part1-gitlink-off-the-pin", lambda r: r["served"]["n16"]["part1"]["gitlinks"].__setitem__("src/mlx-vlm", "5" * 40),
     "gitlinks"),
    ("a-refused-clean-entry", lambda r: r["clean"]["v"]["refused"].append("?? sitecustomize.py"), "sitecustomize.py"),
]


@pytest.mark.parametrize("fn,token", [c[1:] for c in SCHEMA_CASES], ids=[c[0] for c in SCHEMA_CASES])
def test_item6_the_proof_schema_is_closed_and_complete(accepted, fn, token):
    """[NEW] item 6: `refresh` is a closed schema at every level, bound to the enclosing record: an unexpected field and a missing
    one are both refused, each naming its field; the wrong pair, a part-1 gitlink off the s4 pin, a one-sided constant and a recorded
    refused clean entry too. Control: the intact record passes. C1: fails for every case (its check was `.get()`-based and open)."""
    _w, doc = accepted
    assert PL.st4p2_refresh_problems(doc) == [], "control"
    problems = PL.st4p2_refresh_problems(mutate_refresh(doc, fn))
    assert any(token in p for p in problems), problems


def test_item6_no_refusal_list_is_truncated(tmp_path):
    """[NEW] item 6 / P16: 25 stray files in a refreshed worktree are all named (C1 stopped at 20 and said "N more"); 30 plan
    differences are all listed (C1: `limit=12`)."""
    root = tmp_path / "wt"
    T.git(tmp_path, "init", "-q", "--template=", "wt") if False else None
    root.mkdir()
    T.git(root, "init", "-q", "--template=")
    (root / "t").write_text("x")
    T.git(root, "add", "t")
    T.git(root, "commit", "-q", "-m", "t")
    for i in range(25):
        (root / f"stray_{i:02d}.py").write_text("x")
    problems = PL.tree_clean_problems(root, PL.ST4P2)
    assert all(any(f"stray_{i:02d}.py" in p for p in problems) for i in range(25)), problems
    a, b = {f"k{i}": i for i in range(30)}, {f"k{i}": i + 1 for i in range(30)}
    assert len(PL.plan_differences(a, b)) == 30


# ------------------------------------------------------------------------------------------------ item 7: the plan interpreter
def test_item7_the_plan_runs_the_arms_own_interpreter(accepted):
    """[NEW-seam] item 7: `plan_interpreter(worktree)` is the refreshed V worktree's `.venv-bench/bin/python`, and the proof records
    which interpreter ran (`refresh.plan.interpreter`: arm, python, realpath, version) — never the host's. C1: no such function; the
    plan ran under `sys.executable`."""
    w, doc = accepted
    py, problems = PL.plan_interpreter(w.roots["v"])
    assert problems == [] and Path(py) == w.roots["v"] / ".venv-bench/bin/python"
    rec = doc["refresh"]["plan"]["interpreter"]
    assert rec["arm"] == "v" and "m76-st4-v" in json.dumps(rec) and rec["version"]


def test_item7_an_absent_or_non_executable_interpreter_refuses(tmp_path):
    """[NEW-seam] item 7: no `.venv-bench/bin/python`, or one that is not executable, refuses naming it (the host interpreter is never
    the fallback)."""
    root = tmp_path / "wt"
    (root / ".venv-bench/bin").mkdir(parents=True)
    assert PL.plan_interpreter(root)[1]
    (root / ".venv-bench/bin/python").write_text("#!/bin/sh\n")
    (root / ".venv-bench/bin/python").chmod(0o644)
    py, problems = PL.plan_interpreter(root)
    assert py is None and any("python" in p for p in problems)


def test_item7_the_freeze_refuses_without_the_arms_interpreter(world):
    """[NEW] item 7 through the freeze: the refreshed V worktree without its `.venv-bench/bin/python` refuses (naming it); nothing is
    planned under the host's interpreter."""
    w = world()
    (w.roots["v"] / ".venv-bench/bin/python").unlink()
    rc, _o, err = w.freeze()
    refused(w, err, rc, "python|interpreter")


# ------------------------------------------------------------------------------------------------ item 8: leg rows
def leg_row(idn, name_of=None):
    """A leg-row file name of identity `idn` (a Wave 1 math500 row: `math500.<tune>.jsonl`)."""
    tune = PL.kv_tune("v", 1, False, 1, axis="math500", stage=idn)
    return f"math500.{tune}.jsonl"


@pytest.mark.parametrize("how", ["untracked", "ignored"])
def test_item8_an_identity_named_leg_row_directly_in_the_row_directory_is_allowed(accepted, how):
    """[NEW] item 8: the harvest moves leg rows out; untracked (`??`) or ignored (`!!`) rows of THIS identity, one file directly in
    `benchmark/results/<entry>/`, are on the allowlist. C1: fails for `ignored` (only `??` was allowed)."""
    w, _doc = accepted
    root = w.roots["v"]
    rel = f"benchmark/results/{PL.p426_ids.ENTRY}/{leg_row(PL.ST4P2)}"
    assert PL.identity_of_name(Path(rel).name) is PL.ST4P2, "fixture: the name is part 2's"
    exclude = None
    if how == "ignored":
        exclude = Path(T.git(root, "rev-parse", "--git-common-dir")) / "info" / "exclude"
        exclude = exclude if exclude.is_absolute() else root / exclude
        before = exclude.read_text() if exclude.exists() else ""
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text(before + f"/{rel}\n")
    S.RefreshWorld._plant(root / rel)
    try:
        assert PL.tree_clean_problems(root, PL.ST4P2) == []
    finally:
        (root / rel).unlink()
        if exclude is not None:
            exclude.write_text(before)


@pytest.mark.parametrize("rel_of,token", [
    (lambda: f"benchmark/results/{PL.p426_ids.ENTRY}/{leg_row(PL.ST4)}", "m76-st4-"),
    (lambda: f"benchmark/results/{PL.p426_ids.ENTRY}/sub/{leg_row(PL.ST4P2)}", "sub/"),          # git collapses a new directory
    (lambda: f"benchmark/results/elsewhere/{leg_row(PL.ST4P2)}", "elsewhere/"),
    (lambda: f"benchmark/{leg_row(PL.ST4P2)}", "math500."),
], ids=["other-identity", "nested", "other-directory", "above"])
def test_item8_a_row_of_another_identity_or_place_is_refused(accepted, rel_of, token):
    """[NEW] item 8: a part-1 (or stage-3) named row, a row below another directory or one level deeper / higher, is outside the
    allowlist and named."""
    w, _doc = accepted
    root = w.roots["v"]
    rel = rel_of()
    S.RefreshWorld._plant(root / rel)
    try:
        assert any(token in p for p in PL.tree_clean_problems(root, PL.ST4P2)), PL.tree_clean_problems(root, PL.ST4P2)
    finally:
        (root / rel).unlink()
        shutil.rmtree(root / "benchmark/results/elsewhere", ignore_errors=True)
        shutil.rmtree(root / f"benchmark/results/{PL.p426_ids.ENTRY}/sub", ignore_errors=True)


# ------------------------------------------------------------------------------------------------ item 9: tg1 binding
@pytest.mark.parametrize("rel,token", [
    ("benchmark/run_tg1_probe.py", "run_tg1_probe"),
    ("benchmark/opencode_plugins/noretry.js", "noretry"),
    ("benchmark/opencode_plugins/toolbounds.js", "toolbounds"),
], ids=["probe", "plugin-noretry", "plugin-toolbounds"])
def test_item9_a_changed_tg1_probe_or_plugin_refuses_the_part2_freeze(world, rel, token):
    """[NEW] item 9 (D3): part 2's tg1 plan includes the probe entry, the plugins and the carrier as files; a refreshed commit whose
    probe / plugin bytes differ from part 1's refuses, naming the file. C1: fails (rc 0: the tg1 section carried no file shas)."""
    w = world(code={rel: ("\n", "\n// changed\n")})
    rc, _o, err = w.freeze()
    refused(w, err, rc, token)


def part1_v8():
    doc = json.loads((T.REPO / PL.PART1_TG1_V8_REL).read_text())
    return doc, T.REPO / PL.PART1_TG1_V8_REL


def v8_base(w, doc2, **over):
    p1, path = part1_v8()
    ident = {k: p1[k] for k in PL.TG1_IDENTITY_FIELDS}
    base = dict(kind=fz.KIND_V8, lever="kv", stage=4, part=2, arms=["n16", "v"], build="s4",
                n16_commit=doc2["stack_head_n16"], v_commit=doc2["stack_head_v"], **ident,
                tg1_part1=dict(path=PL.PART1_TG1_V8_REL.as_posix(), sha256=S.sha(path.read_bytes()),
                               fields={k: dict(part1=p1[k], refreshed=p1[k]) for k in PL.TG1_IDENTITY_FIELDS}))
    base.update(over)
    return base


def test_item9_the_part2_tg1_v8_binds_part1s_probe_identity(accepted):
    """[NEW-seam] item 9 (D3): a part-2 tg1 v8 carries `tg1_part1 = {path, sha256, fields}` — part 1's committed tg1 v8's probe,
    scaffold and generation identity beside the refreshed ones, equal and equal to the v8's own; without it, or with a field that
    differs, `st4_v8_wave1_problems(.., stage=4, part=2)` refuses naming `tg1_part1`. C1: fails (no binding; the missing-field
    case is accepted)."""
    w, doc2 = accepted
    ok = v8_base(w, doc2)
    assert fz.st4_v8_wave1_problems(ok, w.wd, stage=4, part=2) == [], "control"
    missing = {k: v for k, v in ok.items() if k != "tg1_part1"}
    assert any("tg1_part1" in p for p in fz.st4_v8_wave1_problems(missing, w.wd, stage=4, part=2))
    for key in PL.TG1_IDENTITY_FIELDS:
        changed = copy.deepcopy(ok)
        changed["tg1_part1"]["fields"][key]["refreshed"] = "e" * 64
        changed[key] = "e" * 64
        assert any(f"tg1_part1.fields.{key}" in p for p in fz.st4_v8_wave1_problems(changed, w.wd, stage=4, part=2)), key
        own = copy.deepcopy(ok)
        own[key] = "d" * 64                                           # the v8's own field not the bound one
        assert any(f"tg1_part1.fields.{key}" in p for p in fz.st4_v8_wave1_problems(own, w.wd, stage=4, part=2)), key
    extra = copy.deepcopy(ok)
    extra["tg1_part1"]["zz_extra"] = 1
    assert any("zz_extra" in p for p in fz.st4_v8_wave1_problems(extra, w.wd, stage=4, part=2))


def test_item9_part1s_own_tg1_v8_binding_is_unchanged(accepted):
    """[INV] the binding is part 2's: part 1's (x, v) tg1 v8 neither needs nor is checked for `tg1_part1`."""
    w, _doc = accepted
    base = dict(kind=fz.KIND_V8, lever="kv", stage=4, arms=["x", "v"], build="s4", x_commit=w.doc1["stack_head_x"],
                v_commit=w.doc1["stack_head_v"])
    assert fz.st4_v8_wave1_problems(base, w.wd) == []


# ------------------------------------------------------------------------------------------------ item 10: normalisation
def plan_with(items, ids_value, tune):
    leg = dict(arm="x", tune=tune, items=items, seeds=[1, 2],
               driver_argv=["python", "-m", "bench.run", "--ids", ids_value, "--tune", tune, "--out", "<WT>/out/x"])
    return {"wave1": {"legs": {"math500|1|t1|x": leg}}}


def test_item10_only_the_schema_fields_are_normalised():
    """[NEW] item 10: an arm label where an item id, a seed list or an argv VALUE (not a name / path option's value) stands is
    compared verbatim — an `x` that became `n16` there is a plan difference — while the schema's fields (the leg's arm, tune, the
    values after `--tune` / `--out`) are normalised to roles. C1: fails (every string equal to an arm label became a role)."""
    a = PL.normalize_plan(plan_with(["x", "v", "n16"], "v", "m76-st4-x-b1"), tree="/t/a", pair=("x", "v"))
    leg = a["wave1"]["legs"]["math500|1|t1|x"]
    assert leg["items"] == ["x", "v", "n16"], "item ids are data"
    assert leg["driver_argv"][4] == "v", "an argv value after `--ids` is data"
    assert leg["arm"] == "REF" and "REF" in leg["tune"] and "st4" not in leg["tune"], leg


def test_item10_identities_compare_equal_through_their_role_names():
    """[NEW] item 10: part 1's (x, v) leg and part 2's (n16, v) leg of the same plan normalise equal; a data difference (an item id
    that is `x` on one side and `n16` on the other) does not."""
    p1 = PL.normalize_plan(plan_with(["x"], "v", "m76-st4-x-b1"), tree="/t/a", pair=("x", "v"))
    p2 = PL.normalize_plan(plan_with(["x"], "v", "m76-st4p2-n16-b1"), tree="/t/b", pair=("n16", "v"))
    p2["wave1"]["legs"]["math500|1|t1|x"]["arm"] = "n16"
    p2 = PL.normalize_plan(p2, tree="/t/b", pair=("n16", "v"))
    assert PL.plan_differences(p1, p2) == [], PL.plan_differences(p1, p2)
    q = PL.normalize_plan(plan_with(["n16"], "v", "m76-st4p2-n16-b1"), tree="/t/b", pair=("n16", "v"))
    assert PL.plan_differences(p1, q), "an item id that changed from `x` to `n16` is a difference"
