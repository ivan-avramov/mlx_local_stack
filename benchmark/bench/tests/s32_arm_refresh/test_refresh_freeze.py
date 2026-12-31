"""S32-P20 acceptance 11, the part-2 freeze (`p426_freeze st4-wave1 --part 2 --part1-frozen F --arm-worktree … --part1-worktree …`)
on fixture repos, IN PLACE (fourth delivery, designer's P13 ruling): part 1's worktrees are the canonical worktrees; the refreshed commits
are checked out in them and their venvs are part 1's own, `--part1-worktree <arm>=<that same canonical path>` (any other path refuses).
A refreshed family whose arms differ from part 1's only in harness code is accepted and every proof field is recorded; each non-venv
difference category refuses at the freeze naming its field; part 1's own record is verified against part 1's commit objects. A venv
difference cannot exist at the freeze by construction (part 1's manifest is read from the same directory): the venv / interpreter /
`.pth` / extra-distribution cases are mutated AFTER the freeze and refused by the per-execution check
(`p426_plan.refresh_execution_problems`, what every leg launch / start and sequencer launch runs), naming the field.

Classes: see `support.py`."""
from __future__ import annotations

import json
import shutil

import pytest

from bench import p426_hooks as ph
from bench.tests.s32_arm_refresh import support as S
from bench.tests.s32_part2 import support as T


@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda **mutate: S.RefreshWorld(tmp_path, monkeypatch, mutate=mutate or None)


def refused(world_, err, rc, *tokens):
    assert T.real_refusal(rc, err), (rc, err)
    assert not world_.out2.exists(), "nothing is written on a refusal"
    assert S.says(err, *tokens), f"the refusal must name {tokens}: {err}"


# ------------------------------------------------------------------------------------------------ the accepted family
def test_a_refreshed_family_differing_only_in_harness_code_is_accepted(world):
    """[NEW-seam] control: the refreshed arms are other commits than part 1's (harness code only); the freeze writes the part-2 record
    stamped `{stage: 4, part: 2}`, sealed, exclusive-created; part 1's record is untouched."""
    w = world()
    assert set(w.new.values()).isdisjoint(w.old.values())
    before = w.out1.read_bytes()
    doc = w.accepted()
    assert doc["stage"] == 4 and doc["part"] == 2 and ph.sealed_ok(doc)
    assert w.out1.read_bytes() == before
    rc, _o, err = w.freeze()
    assert T.real_refusal(rc, err), "exclusive-created: a second freeze refuses"


@pytest.mark.parametrize("needle", ["old_commits", "new_commits", "uv_lock", "bench_lock", "marker_dist", "pth",
                                    "interpreter_version", "plan_item"])
def test_the_accepted_record_holds_every_proof_field(world, needle):
    """[NEW-seam] "the record holds both commit sets and every proof field": part 1's commits, the refreshed commits, both lock
    sha256, the full venv manifest (a distribution beyond the six, its RECORD sha256, the `.pth` file's sha256, the interpreter's
    version) and the plan as data — each found by value (the key names are the implementation's)."""
    w = world()
    doc = w.accepted()
    text = json.dumps(doc)
    values = w.proof_needles()[needle]
    for value in values if isinstance(values, list) else [values]:
        assert value in text, f"{needle}: {value} is not in the record"


def test_the_accepted_record_binds_the_refreshed_commits_as_the_run_commits(world):
    """[NEW-seam] the part-2 record's `stack_head_<arm>` (the commits the run will use; the Wave 1 / tg1 consumers compare live
    worktrees to them) are the REFRESHED commits; part 1's commits are recorded elsewhere, not as the run commits."""
    w = world()
    doc = w.accepted()
    for arm in S.ARMS:
        assert doc[f"stack_head_{arm}"] == w.new[arm] != w.old[arm]
        assert doc[f"registry_{arm}_sha"] == w.doc1[f"registry_{arm}_sha"], "the same served registry bytes"


# ------------------------------------------------------------------------------------------------ served configuration
@pytest.mark.parametrize("mutate,tokens", [
    ({"entry": True}, ("registry",)),
    ({"global": True}, ("global|top-level|mlx_port",)),
    ({"gitlink_vlm": True}, ("gitlink|mlx_vlm|mlx-vlm|pin",)),
    ({"gitlink_serve": True}, ("gitlink|mlx_serve|mlx-serve|pin",)),
    ({"uv_lock": "other-uv-lock\n"}, ("uv_lock|uv.lock",)),
    ({"bench_lock": "other-bench-lock\n"}, ("bench_lock|requirements-bench",)),
], ids=["registry-entry", "global-key", "gitlink-vlm", "gitlink-serve", "uv-lock", "bench-lock"])
def test_a_served_configuration_difference_refuses_naming_the_field(world, mutate, tokens):
    """[NEW-seam] constraint 14 (a): registry entry canonical hash, every top-level key other than `models`, the two gitlinks / pins,
    `uv.lock`, `requirements-bench.lock` — one difference on the refreshed side refuses, nothing written."""
    w = world(**mutate)
    rc, _o, err = w.freeze()
    refused(w, err, rc, *tokens)


# ------------------------------------------------------------------------------------------------ venv manifests (per execution)
VENV_CASES = [
    ("version", dict(version_of={"transformers": "1.1"}), ("transformers",)),
    ("package-bytes-same-version", dict(record_flavour={"datasets": "rebuilt"}), ("datasets",)),
    ("marker-distribution-version", dict(version_of={S.MARKER_DIST: "7.8"}), (S.MARKER_DIST,)),
    ("extra-distribution", dict(extra_dists=("zzextra",)), ("zzextra",)),
    ("pth-file", dict(pth={"hook.pth": "import hook\n"}), ("hook.pth",)),
    ("interpreter-version", dict(interp_version="other"), ("interpreter",)),
]


@pytest.mark.parametrize("arm", ["x", "v"])
@pytest.mark.parametrize("spec,tokens", [c[1:] for c in VENV_CASES], ids=[c[0] for c in VENV_CASES])
def test_a_venv_change_after_the_freeze_is_refused_at_the_next_execution(world, spec, tokens, arm):
    """[NEW-seam] constraint 14 (a), in place: the freeze records the arm's venv manifest; a version, package bytes under the same
    version, an extra distribution, a `.pth` file or the interpreter changed AFTERWARDS (in the arm's own venv) is refused by the
    pre-execution check, naming the distribution / file / interpreter; the unchanged venv passes (control, same call)."""
    from bench import p426_plan as PL
    w = world()
    doc = w.accepted()
    ref = PL.refresh_env_reference(doc, arm)
    assert PL.refresh_execution_problems(w.roots[arm], PL.ST4P2, ref, arm) == [], "control"
    w.mutate_venv(arm, **spec)
    problems = PL.refresh_execution_problems(w.roots[arm], PL.ST4P2, ref, arm)
    assert problems and all(any(t in p for p in problems) for t in tokens), problems


@pytest.mark.parametrize("venv", [".venv", ".venv-bench", "src/mlx-vlm/.venv"])
def test_every_venv_the_run_executes_is_checked_per_execution(world, venv):
    """[NEW-seam] every venv a leg executes is manifested and re-checked: `.venv`, `.venv-bench` and the fork's `src/mlx-vlm/.venv`."""
    from bench import p426_plan as PL
    w = world()
    doc = w.accepted()
    w.mutate_venv("v", venvs=(venv,), extra_dists=("zzlate",))
    problems = PL.refresh_execution_problems(w.roots["v"], PL.ST4P2, PL.refresh_env_reference(doc, "v"), "v")
    assert any("zzlate" in p and venv in p for p in problems), problems


def test_the_interpreter_realpath_changed_after_the_freeze_is_refused(world):
    """[NEW-seam] the interpreter's realpath (the link target) changed after the freeze: refused naming the interpreter."""
    from bench import p426_plan as PL
    w = world()
    doc = w.accepted()
    w.swap_interpreter("x")
    problems = PL.refresh_execution_problems(w.roots["x"], PL.ST4P2, PL.refresh_env_reference(doc, "x"), "x")
    assert any("interpreter" in p and "realpath" in p for p in problems), problems


def test_the_freeze_records_the_in_place_manifest_once_and_equal(world):
    """[NEW-seam] in place the part-1 and refreshed manifests are the same venv: the proof records them equal (`venv.<arm>`:
    part1 == refreshed sha256 and the manifest itself)."""
    w = world()
    doc = w.accepted()
    for arm in S.ARMS:
        v = doc["refresh"]["venv"][arm]
        assert v["part1"] == v["refreshed"] and v["manifest"], arm


# ------------------------------------------------------------------------------------------------ the part-1 manifest source (P13)
def test_the_part1_manifest_source_is_required(world):
    """[NEW-seam] without `--part1-worktree` the proof cannot be made and the freeze refuses, naming what is missing."""
    w = world()
    rc, _o, err = w.freeze(with_part1_arms=False)
    refused(w, err, rc, "manifest|part1-worktree")


@pytest.mark.parametrize("how", ["other-parent", "other-arm", "moved-aside-copy"])
def test_a_non_canonical_part1_worktree_refuses_naming_the_flag(world, how):
    """[NEW-seam] P13: `--part1-worktree <arm>=<path>` must be that arm's canonical `$STACK_WORKDIR/worktrees/m76-st4-<arm>`: a
    directory of the right name under another parent, another arm's canonical worktree, and a moved-aside copy all refuse, naming
    `--part1-worktree`; nothing is written. (Control: the canonical path is the accepted freeze above.)"""
    w = world()
    if how == "other-parent":
        other = w.elsewhere / "m76-st4-x"
        shutil.copytree(w.roots["x"], other, symlinks=True)
        paths = {"x": other}
    elif how == "other-arm":
        paths = {"x": w.roots["v"]}
    else:
        other = w.elsewhere / "moved" / "m76-st4-x"
        other.parent.mkdir()
        shutil.copytree(w.roots["x"] / ".venv", other / ".venv", symlinks=True)
        paths = {"x": other}
    rc, _o, err = w.freeze(part1_paths=paths)
    refused(w, err, rc, "--part1-worktree")


# ------------------------------------------------------------------------------------------------ root logs/ (P14)
@pytest.mark.parametrize("how", ["untracked", "ignored"])
def test_a_root_logs_directory_is_accepted_at_freeze_and_execution(world, how):
    """[NEW-seam] P14: the worktree root's `logs/` (the leg logs), untracked (`??`) or ignored (`!!`), and anything inside it, is on
    the allowlist at the freeze and at the pre-execution check; the proof records it among the allowed entries."""
    from bench import p426_plan as PL
    w = world()
    for arm in S.ARMS:
        if how == "ignored":
            w.plant_ignored(arm, "logs/mlx_vlm.log")
        else:
            S.RefreshWorld._plant(w.roots[arm] / "logs/mlx_vlm.log")
    assert "logs/" in S.porcelain(w.roots["v"]), "fixture: git reports the directory"
    doc = w.accepted()
    assert any("logs/" in e for e in doc["refresh"]["clean"]["v"]["allowed"])
    for arm in S.PIN_ARMS:
        assert PL.refresh_execution_problems(w.roots[arm], PL.ST4P2, PL.refresh_env_reference(doc, arm), arm) == []


@pytest.mark.parametrize("how,token", [("nested", "sub/"), ("root-file", "logs"), ("nested-benchmark", "benchmark/logs")],
                         ids=["nested-logs-dir", "root-file-named-logs", "benchmark-logs-dir"])
@pytest.mark.parametrize("state", ["untracked", "ignored"])
def test_only_the_root_logs_directory_is_allowed(world, how, token, state):
    """[NEW-seam] P14: a `logs/` that is not at the worktree root (`sub/logs/x.log`, `benchmark/logs/x.log`) and a root FILE named
    `logs` are outside the allowlist: refused at the freeze, naming it (git reports a new nested directory as `sub/`)."""
    w = world()
    rel = {"nested": "sub/logs/x.log", "root-file": "logs", "nested-benchmark": "benchmark/logs/x.log"}[how]
    if state == "ignored":
        w.plant_ignored("x", rel)
    else:
        S.RefreshWorld._plant(w.roots["x"] / rel)
    rc, _o, err = w.freeze()
    refused(w, err, rc, token)


# ------------------------------------------------------------------------------------------------ the pre-registered plan
IDS = "benchmark/results/m76/ids.json"
PLAN_CASES = [
    ("item", {IDS: ('"block1": [\n    "dom-01",', '"block1": [\n    "dom-99",')}, "ids.json|cjudge"),
    ("seed", {IDS: ('"math500": 7601,', '"math500": 7699,')}, "seed|7601|7699"),
    ("timeout", {"benchmark/bench/p426_wave1.py": ("LEG_TIMEOUT_S = 6 * 3600 + 5400", "LEG_TIMEOUT_S = 6 * 3600 + 5401")},
     "timeout|LEG_TIMEOUT_S"),
    ("budget", {"benchmark/bench/chain_core.py": ("INJECT_RUNAWAY_MAX_TOKENS = 560", "INJECT_RUNAWAY_MAX_TOKENS = 561")},
     "max_tokens|budget|INJECT_RUNAWAY"),
    ("argv", {"benchmark/bench/p426_plan.py": ('"--seed-base", "0", "--samples", "1"]', '"--seed-base", "0", "--samples", "2"]', 1)},
     "argv|samples"),
    ("tg1-session-seed", {"benchmark/bench/schedules.py": ("TG1_SEEDS_M76 = dict(TG1_SEEDS, s3=3003)", "TG1_SEEDS_M76 = dict(TG1_SEEDS, s3=3004)")},
     "seed|3003|3004"),
]


@pytest.mark.parametrize("code,token", [c[1:] for c in PLAN_CASES], ids=[c[0] for c in PLAN_CASES])
def test_a_plan_difference_refuses_naming_it(world, code, token):
    """[NEW-seam, ALIGNED] constraint 14 (b): the plan the refreshed code derives (item ids, seeds, request argv apart from
    identity-named paths, timeouts, budgets) equals what part 1's commit derives, as data: one difference in the REFRESHED commit's
    code / committed id sets refuses, naming the plan path. (The candidate runs each commit's own code; the seam of the first
    delivery, `ops.derived_plan`, does not exist: the difference is now an edit of the refreshed commit's files.)"""
    w = world(code=code)
    rc, _o, err = w.freeze()
    refused(w, err, rc, "plan", token)


def test_identity_named_paths_in_the_plan_are_not_a_difference(world):
    """[NEW-seam] control of the plan cases: the refreshed commit differs from part 1's in a harness file only, the plan names other
    worktrees / tags (identity-named) and is equal: accepted; the record's plan data is held."""
    w = world()
    doc = w.accepted()
    assert doc["refresh"]["plan"]["reference_sha256"] == doc["refresh"]["plan"]["refreshed_sha256"]


# ------------------------------------------------------------------------------------------------ clean worktrees
@pytest.mark.parametrize("how,rel", [("untracked", "sitecustomize.py"), ("untracked", "benchmark/bench/import_hook.py"),
                                     ("ignored", "planted_ignored.py")], ids=["untracked-root", "untracked-package", "ignored"])
@pytest.mark.parametrize("arm", ["n16", "x", "v"])
def test_an_untracked_or_ignored_file_in_a_refreshed_worktree_refuses(world, how, rel, arm):
    """[NEW-seam] constraint 14 (clean worktrees): `git status --porcelain --ignored` is empty except the allowlist; an untracked
    import hook (or a git-ignored file) in ANY refreshed worktree refuses at the freeze, naming the file."""
    w = world(**{how: {arm: rel}})
    assert rel.split("/")[-1] in S.porcelain(w.roots[arm]), "fixture: git sees the planted file"
    rc, _o, err = w.freeze()
    refused(w, err, rc, rel.split("/")[-1])


def test_the_allowlist_is_accepted(world):
    """[NEW-seam] `.venv/`, `.venv-bench/`, `__pycache__/` and `.pytest_cache/` are the explicit allowlist: their presence (untracked,
    or ignored) in a refreshed worktree does not refuse."""
    w = world()
    for arm in S.ARMS:
        for rel in ("__pycache__/m.cpython-312.pyc", ".pytest_cache/v/cache/lastfailed", "benchmark/bench/__pycache__/x.pyc"):
            S.RefreshWorld._plant(w.roots[arm] / rel)
    assert ".venv/" in S.porcelain(w.roots["x"]) and "__pycache__" in S.porcelain(w.roots["x"])
    w.accepted()


# ------------------------------------------------------------------------------------------------ two validations, never mixed
def test_part1_is_verified_against_its_own_commit_objects_not_the_live_worktrees(world):
    """[NEW-seam] constraint 14 (two validations): the live worktrees are NOT part 1's commits, yet part 1's sealed record verifies
    (against the commit objects, by git) and the refreshed family is validated against its own base. With part 1's commit objects
    unreachable-by-name nothing else changes: the branches renamed away are not what the check reads."""
    w = world()
    for arm in S.ARMS:
        assert S.T.git(w.roots[arm], "rev-parse", "HEAD") == w.new[arm] != w.old[arm]
    w.accepted()


@pytest.mark.parametrize("field,make", [
    ("registry_x_sha", lambda d: d.__setitem__("registry_x_sha", "4" * 64)),
    ("registry_n16_sha", lambda d: d.__setitem__("registry_n16_sha", "5" * 64)),
    ("not a commit object", lambda d: d.__setitem__("stack_head_v", "e" * 40)),
    ("stack_head_n16-not-the-base-of-the-siblings", None),
], ids=["registry-x", "registry-n16", "commit-object-absent", "arm-swapped"])
def test_a_part1_record_failing_against_its_own_commits_refuses(world, field, make):
    """[NEW-seam] a validly SEALED part-1 record that does not match its own commit objects (the registry bytes at the commit it names;
    a commit that does not exist; two arms' commits swapped) refuses, naming the field; nothing written. (The baseline never reads
    part 1's commit objects: it compares to live worktrees.)"""
    w = world()
    if make is None:
        def make(d):
            d["stack_head_x"], d["stack_head_v"] = d["stack_head_v"], d["stack_head_x"]
        field = "registry"
    w.plant_part1(make)
    rc, _o, err = w.freeze()
    refused(w, err, rc, field)


def test_a_part1_record_whose_self_hash_does_not_verify_still_refuses(world):
    """[NEW-seam] constraint 4 stays: an edited, un-resealed part-1 record refuses (the refresh does not weaken it); written with the
    refresh flag so the baseline refuses it only as an unknown flag, which `real_refusal` does not accept."""
    w = world()
    doc = json.loads(w.out1.read_text())
    doc["mlx_vlm"] = "7" * 40
    w.out1.write_text(T.dumps(doc))
    rc, _o, err = w.freeze()
    assert T.real_refusal(rc, err) and not w.out2.exists(), err


# ------------------------------------------------------------------------------------------------ a missing proof field
@pytest.mark.parametrize("needle", ["old_commits", "uv_lock", "bench_lock", "marker_dist", "plan_item"])
def test_a_missing_proof_field_refuses_at_the_wave1_leg_start(world, needle, monkeypatch):
    """[NEW-seam] "any missing or unequal field refuses, naming it": a validly resealed part-2 record with the top-level field(s)
    holding part 1's commits / a lock sha / the venv manifest / the plan removed refuses at the Wave 1 leg start
    (`label_problems_kv(..., stage=4, part=2)`); the intact record passes (control, same call)."""
    from bench import p426_wave1 as W1
    w = world()
    doc = w.accepted()
    roots = {a: w.roots[a] for a in S.PIN_ARMS}
    assert W1.label_problems_kv("s4", w.wd, roots, stage=4, part=2) == [], "control: the intact record passes the leg start"
    value = w.proof_needles()[needle]
    value = value[0] if isinstance(value, list) else value
    cut, dropped = S.drop_keys_containing(doc, value)
    assert dropped, f"fixture: {value} is held by some top-level field"
    if set(dropped) <= {"stack_head_n16", "stack_head_x", "stack_head_v"}:
        pytest.skip("the old commits are held under a key shared with the run commits")
    w.out2.write_text(T.dumps(T.reseal(cut)))
    problems = W1.label_problems_kv("s4", w.wd, roots, stage=4, part=2)
    assert problems, f"removing {dropped} must refuse at the leg start"
