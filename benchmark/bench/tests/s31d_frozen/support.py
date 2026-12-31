"""S31-P13 (M76 stage 4 part 1) frozen-test support. Hermetic: no server, no router, no docker, no GPU; every temporary repository
lives under `tmp_path` with a hermetic git environment.

Classes used in the test docstrings: [FIX] reproduces the failure the spec fixes (fails on the baseline by design); [INV] preserves an
invariant (passes on the baseline); [NEW] new behaviour (fails on the baseline: the interface does not exist yet).

SURFACE ASSUMED (the spec names the CLIs and `--stage {3,4}`, not the Python signatures — as test_m76_b3_fe_kv_lever did for `lever`):
  * an optional keyword ``stage=3|4`` (default 3, ``stage=3`` byte-identical to today) on `p426_plan.kv_tune / kv_leg_name /
    kv_frozen_path / kv_scratch / kv_w1_kinds / kv_w1_dropped / plan_leg / kv_pair_commit_problems / kv_arm_commit_problems`,
    `p426_wave1.schedule_kv / kv_name / leg_argv_kv / preflight_kv`, `p426_wave2.kv_legs / out_root_of`, `p426_harvest.wave1_dir /
    namespace_root / panel_dir`, `p426_signals.kv_a7 / kv_sheet_skeleton`;
  * `--stage {3,4}` (default 3) on `p426_wave1`, `p426_wave2 run|makeup|rehearsal`, `p426_freeze rehearsal|v8|amend`,
    `p426_verify all`, `p426_signals all`, `p426_panel kv-*`; the parsed value is `args.stage` (int);
  * the stage-4 freeze checks take the shipped main checkout as ``main_root=`` (`kv_pair_commit_problems`, `kv_arm_commit_problems`) and
    the tg1 v8 / Wave 1 record cross-check is ``p426_freeze.stage4_v8_problems(v8_doc, wave1_record)`` -> list of problems.
Where the spec fixes a name (constraint 3) the tests assert that name; otherwise they assert only distinctness / shape."""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
from pathlib import Path

BENCH = Path(__file__).resolve().parents[3]
REPO = BENCH.parent
ROWS = BENCH / "results"
M76 = ROWS / "m76"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "m76_b3_fe"
ENTRY = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"

STAGE3_ONLY_REFUSAL = "names V"                      # the baseline's refusal text (S23-P49), kept for stage 3
OTHER_PAIRS = [("n16", "x"), ("n16", "v"), ("v", "x"), ("x", "n16"), ("v", "n16"), ("x", "x")]    # everything but (x, v)


def cli(main, argv, **kw):
    """(rc, stdout, stderr) of `main(argv)`; an argparse exit is rc with its usage text (never an exception)."""
    out, err = io.StringIO(), io.StringIO()
    rc = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = main(argv, **kw)
        except SystemExit as exc:
            rc = exc.code if isinstance(exc.code, int) else 2
    return rc, out.getvalue(), err.getvalue()


def refused_for_stage(rc, err, *needles):
    """True when the refusal is the stage rule's own: rc 2, the text names the stage, and it is NOT merely an argparse
    'unrecognized arguments' / 'invalid choice' (so a baseline without `--stage` never satisfies it)."""
    lowered = err.lower()
    return (rc == 2 and "stage" in lowered and "unrecognized" not in lowered and "invalid choice" not in lowered
            and all(n.lower() in lowered for n in needles))


def accepted_stage_flag(err):
    """False when the CLI rejected `--stage` itself (the baseline)."""
    lowered = err.lower()
    return "unrecognized arguments" not in lowered and "invalid choice" not in lowered and "--stage" not in lowered.split("error")[-1]


def fixture_text(arm):
    return (FIXTURES / f"{arm}_main_models.yaml").read_text()


# ------------------------------------------------------------------------------------------------ temp git repositories
_GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], env={**os.environ, **_GIT_ENV}, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def commit_registry(root, text, message):
    (Path(root) / "main_models.yaml").write_text(text)
    git(root, "add", "main_models.yaml")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def clone_at(src, dst, commit):
    git(src, "worktree", "add", "-q", "--detach", str(dst), commit)
    return Path(dst)


def shipped_text():
    """The shipped `main` registry: the N16 text with ONLY the entry's `kv_bits` set to 4 and `tq4_attention: m72_exact` added (the
    shipped entry IS X; comments are N16's, so the stage-4 base = main with only those two lines changed, comments untouched)."""
    lines = fixture_text("n16").split("\n")
    at = next(i for i, ln in enumerate(lines) if ln.lstrip().startswith("kv_bits: 0  # C81"))
    lines[at] = lines[at].replace("kv_bits: 0", "kv_bits: 4", 1)
    lines.insert(at + 1, "    tq4_attention: m72_exact")
    return "\n".join(lines)


class Stage4Repo:
    """main M (shipped X) -> base B (N16: only the entry's kv_bits 0 / tq4_attention removed) -> siblings X and V on B, each
    one registry commit. `roots[arm]` are worktrees at the arm commits; `main` is a worktree at M."""

    def __init__(self, tmp_path, *, x_text=None, v_text=None, base_text=None, shipped=None):
        self.repo = Path(tmp_path) / "repo"
        self.repo.mkdir(parents=True)
        git(self.repo, "init", "-q", "--template=")
        git(self.repo, "config", "core.autocrlf", "false")
        from bench import p426_plan as _PL
        pins = _PL.EXPECTED_BUILDS["s4"]                         # main's gitlinks = build s4's pins (constraint 2); fixture only
        for path, key in (("src/mlx-vlm", "mlx_vlm"), ("src/mlx-serve", "mlx_serve")):
            git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{pins[key]},{path}")
        self.m = commit_registry(self.repo, shipped_text() if shipped is None else shipped, "shipped main")
        self.base = commit_registry(self.repo, fixture_text("n16") if base_text is None else base_text, "N16 base")
        self.x = commit_registry(self.repo, fixture_text("x") if x_text is None else x_text, "arm X")
        git(self.repo, "reset", "-q", "--hard", self.base)
        self.v = commit_registry(self.repo, fixture_text("v") if v_text is None else v_text, "arm V")
        self.heads = {"n16": self.base, "x": self.x, "v": self.v}
        self.roots = {arm: clone_at(self.repo, Path(tmp_path) / f"m76-st4-{arm}", c) for arm, c in self.heads.items()}
        self.main = clone_at(self.repo, Path(tmp_path) / "wt-main", self.m)


def real_stage3_world(tmp_path):
    """A copy (hard links) of the committed `results/m76` tree under `<tmp>/benchmark/results/m76`: the stage-4 consumers must
    find NO stage-4 records in it."""
    import shutil

    from bench import p426_plan

    # S32: stage-4 records are committed since 2026-11-30; the copy keeps the stage-3 tree only. The excluded namespaces are this
    # fixture's own list (an independent oracle, not the production mapping under test); mapping drift fails the fixture.
    other = {"st4", "wave1.st4", "wave2.st4", "panel.st4"}
    stage3 = {ns for ns in p426_plan.STAGE_NS[p426_plan.DEFAULT_STAGE].values() if ns}
    mapped = {ns for st, d in p426_plan.STAGE_NS.items() if st != p426_plan.DEFAULT_STAGE for ns in d.values() if ns}
    assert other.isdisjoint(stage3), f"the fixture would drop stage-3 namespaces {sorted(other & stage3)}"
    assert mapped <= other, f"non-stage-3 namespaces {sorted(mapped - other)} are not excluded by the fixture; update its list"
    skip = shutil.ignore_patterns("b7-simulation", "matrix", "stage2")

    def ignore(d, names):
        return set(skip(d, names)) | (other & set(names) if Path(d) == Path(M76) else set())

    rows = Path(tmp_path) / "benchmark" / "results"
    shutil.copytree(M76, rows / "m76", copy_function=_link_or_copy, ignore=ignore)
    return rows


def _link_or_copy(src, dst):
    import shutil

    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def dumps(doc):
    return json.dumps(doc, sort_keys=True, indent=1) + "\n"


# delivery-2 adapters (imported last: they import this module)
from bench.tests.s31d_frozen import adapters as _adapters  # noqa: E402

_adapters.install()
