"""S32-P5 (M76 stage 4 part 2 + A8 V − X + publication hygiene) frozen-test support. Hermetic: no server, no router, no docker, no GPU;
every temporary repository lives under `tmp_path` with a hermetic git environment.

Classes used in the test docstrings: [FIX] reproduces a failure the spec fixes (fails on the baseline by design); [INV] preserves an
invariant (passes on the baseline); [NEW] new behaviour (fails on the baseline: the interface does not exist yet).

SURFACE ASSUMED (the spec names the CLI flags, not the Python signatures; delivery 1 is written blind to the implementation):
  * CLI: `--part {1,2}` beside `--stage 4` on `p426_wave1`, `p426_wave2 run|rehearsal|positives`, `p426_freeze rehearsal|v8|amend|
    st4-wave1`, `p426_verify all`, `p426_signals all`, `p426_panel kv-*` (spec "Interfaces"); `p426_freeze st4-wave1 --part 2
    --part1-frozen F`. The parsed value is `args.part` (int, or None for "absent = part 1").
  * Python: an optional keyword ``part=2`` (absent / None = part 1 under `stage=4`; only valid with `stage=4`) beside the existing
    ``stage=`` on `p426_plan.kv_tune / kv_leg_name / kv_frozen_path / kv_scratch / kv_rehearsal_scratch / kv_review_scratch /
    kv_wave2_scratch / kv_w1_dropped / kv_w1_kinds / plan_leg / tg1_leg_name / tg1_rehearsal_name`, `p426_wave1.schedule_kv /
    kv_name / preflight_kv`, `p426_wave2.kv_legs / kv_tg2_legs`, `p426_harvest.wave1_dir / panel_dir`, and
    `p426_freeze.st4_v8_wave1_problems(v8, wd)` reading the identity from the v8's own `{stage, part}` stamp.
  * The part-1 SIGNALS.json is read from `<--results-root>/st4/SIGNALS.json` and must be tracked and unmodified in the git
    checkout given by `--repo` (the spec: "tracked and unmodified in the checkout"; it names no flag).
Where the spec fixes a name (constraint 2) the tests assert that name; otherwise they assert only distinctness / shape."""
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
PART2 = ["--stage", "4", "--part", "2"]
PART1 = ["--stage", "4"]
ALL_PAIRS = [("n16", "x"), ("n16", "v"), ("x", "v"), ("v", "x"), ("x", "n16"), ("v", "n16"), ("x", "x"), ("n16", "n16")]
NOT_N16_V = [p for p in ALL_PAIRS if p != ("n16", "v")]
NOT_X_V = [p for p in ALL_PAIRS if p != ("x", "v")]
NOT_N16_X = [p for p in ALL_PAIRS if p != ("n16", "x")]


def pid(pairs):
    return [f"{a},{b}" for a, b in pairs]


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


def real_refusal(rc, err, *needles):
    """True when the refusal is the identity rule's own: rc 2, the text carries every needle, and it is NOT an argparse
    'unrecognized arguments' / 'invalid choice' / usage error about a flag (so the baseline, which has no `--part`, never satisfies
    it by accident)."""
    lowered = err.lower()
    return (rc == 2 and "unrecognized" not in lowered and "invalid choice" not in lowered and "error: argument" not in lowered
            and all(n.lower() in lowered for n in needles))


def fixture_text(arm):
    return (FIXTURES / f"{arm}_main_models.yaml").read_text()


# ------------------------------------------------------------------------------------------------ temporary git repositories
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


def shipped_text():
    """The shipped `main` registry: the N16 text with ONLY the entry's `kv_bits` set to 4 and `tq4_attention: m72_exact` added (the
    shipped entry IS X)."""
    lines = fixture_text("n16").split("\n")
    at = next(i for i, ln in enumerate(lines) if ln.lstrip().startswith("kv_bits: 0  # C81"))
    lines[at] = lines[at].replace("kv_bits: 0", "kv_bits: 4", 1)
    lines.insert(at + 1, "    tq4_attention: m72_exact")
    return "\n".join(lines)


class Stage4Repo:
    """main M (shipped X; the branch `main`) -> base B (N16) -> siblings X and V on B, one registry commit each. `roots[arm]` are
    worktrees `<parent>/m76-st4-<arm>` at the arm commits (the part-1 arm sources that part 2 runs, constraint 3)."""

    def __init__(self, parent, *, x_text=None, v_text=None):
        parent = Path(parent)
        self.repo = parent / "repo"
        self.repo.mkdir(parents=True)
        git(self.repo, "init", "-q", "--template=")
        git(self.repo, "config", "core.autocrlf", "false")
        from bench import p426_plan as PL
        pins = PL.EXPECTED_BUILDS["s4"]
        for path, key in (("src/mlx-vlm", "mlx_vlm"), ("src/mlx-serve", "mlx_serve")):
            git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{pins[key]},{path}")
        self.m = commit_registry(self.repo, shipped_text(), "shipped main")
        git(self.repo, "update-ref", "refs/heads/main", self.m)
        self.base = commit_registry(self.repo, fixture_text("n16"), "N16 base")
        self.x = commit_registry(self.repo, fixture_text("x") if x_text is None else x_text, "arm X")
        git(self.repo, "reset", "-q", "--hard", self.base)
        self.v = commit_registry(self.repo, fixture_text("v") if v_text is None else v_text, "arm V")
        git(self.repo, "checkout", "-q", "--detach", self.m)
        self.heads = {"n16": self.base, "x": self.x, "v": self.v}
        self.roots = {}
        for arm, commit in self.heads.items():
            git(self.repo, "worktree", "add", "-q", "--detach", str(parent / f"m76-st4-{arm}"), commit)
            self.roots[arm] = parent / f"m76-st4-{arm}"


def fake_arm_state(PL):
    """A clean, correctly pinned `arm_state` for a fixture worktree (a bare tmp repo has no submodules, venvs or locks); the real
    function is the baseline's and is exercised by its own suites."""
    def arm_state(root):
        root = Path(root)
        pins = PL.EXPECTED_BUILDS["s4"]
        return dict(stack_head=git(root, "rev-parse", "HEAD"), stack_clean=True, mlx_vlm=pins["mlx_vlm"], mlx_serve=pins["mlx_serve"],
                    registry_sha=PL.file_sha256(root / PL.REGISTRY), uv_lock_sha256="a" * 64, bench_lock_sha256="b" * 64,
                    venvs={v: {k: ("0.32.4" if k in ("mlx", "mlx-metal") else "1.0") for k in PL.VENV_PACKAGES} for v in PL.VENVS})
    return arm_state


def reseal(doc):
    from bench import p426_hooks as ph
    return ph.seal({k: v for k, v in doc.items() if k != "sha256"})


def dumps(doc):
    return json.dumps(doc, sort_keys=True, indent=1) + "\n"


# S34-P4 (Sol P2 / P3): part 1's sheet BEFORE its A8 readout — the committed `st4/SIGNALS.{json,md}` at `8fffc3df2^` (the A8 commit's
# parent), read from git history (the gate's scratch is a full clone) and pinned by blob id; never a copied fixture.
PRE_A8_COMMIT = "8fffc3df2"
PRE_A8_BLOBS = {"SIGNALS.json": "ca487bf1c6f3da6354694bdb2af1b58944d81bfd", "SIGNALS.md": "506118130217923bc9ce142f322ded47dee0c928"}


def pre_a8_sheet(name):
    """The bytes of part 1's pre-A8 `st4/<name>`; a blob other than the pinned one fails."""
    spec = f"{PRE_A8_COMMIT}^:benchmark/results/m76/st4/{name}"
    blob = subprocess.run(["git", "-C", str(REPO), "rev-parse", spec], capture_output=True, text=True, check=True).stdout.strip()
    assert blob == PRE_A8_BLOBS[name], f"{spec} is blob {blob}, not the pinned {PRE_A8_BLOBS[name]}"
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "blob", blob], capture_output=True, check=True).stdout
