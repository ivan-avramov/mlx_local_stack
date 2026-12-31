"""S32-P20 (spec v1.7 constraint 14, acceptance 11 — the arm refresh): fixture support. Hermetic: real temporary git repositories, no
server, no router, no docker, no GPU.

Classes used in the test docstrings: [INV] preserves an invariant (passes on the baseline); [NEW] new behaviour (fails on the baseline:
the interface does not exist yet or the baseline refuses the refreshed family); [NEW-seam] new behaviour written against an ASSUMED
interface the specification does not name (see below) — the second delivery adapts these to the implementation.

THE WORLD (`RefreshWorld`). Part 1's family — main M (the shipped entry = X; the branch `main`) -> base B (N16) -> siblings X and V on B —
is built, part 1's real freeze CLI writes its record, then part 1's worktrees are MOVED away (`git worktree move`, part 1's commits stay
reachable on branches `m76-st4-<arm>-part1`) and the REFRESHED family is built at the canonical `$STACK_WORKDIR/worktrees/m76-st4-<arm>`:
M' = M + one harness change (`benchmark/bench/harness_stub.py`), `main` moved to M', N16' = M' + the N16 registry, X' / V' siblings on N16'
with the same registry texts as part 1's. Every worktree carries the two venvs (`.venv`, `.venv-bench`: real dist-info directories with
RECORD files, a `.pth` file, `pyvenv.cfg` and an interpreter symlink), the two locks and the pins file, so the family differs from part 1's
ONLY in harness code. `mutate=` injects exactly one difference into the refreshed side.

ASSUMED INTERFACE (the spec names no flag, signature or field for these; every use is a [NEW-seam] test):
  * `--part1-arm-worktree <arm>=<path>` (repeatable, on `p426_freeze st4-wave1 --part 2` and on `p426_freeze v8 --corpus tg2 --stage 4`):
    part 1's live worktrees, from which the part-1 venv manifests are taken ("recorded at the part-2 freeze from part 1's live worktree
    before it is moved"). `--arm-worktree` names the REFRESHED worktrees.
  * box-ops seams (the freeze's `ops`, beside `worktree_state` / `identity` / `build_inputs`): `ops.derived_plan(root)` — the plan the
    worktree's own code derives, as data `{"units": {<unit>: {"items": [...], "seeds": [...], "timeout_s": n, "budget": n,
    "argv": [...]}}}`; `ops.recorded_plan()` — the plan part 1's records hold for the same units (stage 3's for A8);
    `ops.derived_a8_identity(root)` / `ops.recorded_a8_identity()` — `{"carrier_sha256", "probe_sha256", "plugins_sha256",
    "draw_sha256", "grader_image_id"}` of the refreshed code / of stage 3's C397 decider.
  * Proof fields are located in a record by VALUE (a marker distribution, a marker item id, the old / new commits), never by key name.
  * Refusals name the field: each test lists the token(s) its message must carry; a test never fixes the full wording.
  * `p426_wave1.label_problems_kv(..., stage=4, part=2)` is the Wave 1 leg-start check; `BoxOps(wd).worktree_state(path)["clean"]` is
    the Wave 2 / tg2 leg-start one (what `live_problems` reads); `p426_leg._repo_state_for(root)()["stack_clean"]` is the leg process's
    own start check.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

from bench.tests.s32_part2 import support as T

ARMS = ("n16", "x", "v")
PIN_ARMS = ("n16", "v")
MARKER_DIST = "zzmarker"                    # a distribution beyond the six the baseline reads: only a full manifest sees it
MARKER_VERSION = "7.7"
MARKER_ITEM = "test/algebra/1004.json"        # the first A1 block-1 item of m76/ids.json: locates the plan data inside a record by value
HARNESS_OLD, HARNESS_NEW = "HARNESS = 1\n", "HARNESS = 2  # the build\n"
UV_LOCK, BENCH_LOCK = "uv-lock-bytes\n", "bench-lock-bytes\n"
GITIGNORE = ".venv/\n.venv-bench/\n"
PTH = "import-nothing-path\n"

REFUSAL_FIELDS = {}                          # documentation only


def sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ venvs (real files)
REAL_PYTHON = sys.executable
INTERP_VERSION = sys.version.split()[0]          # ALIGNED (candidate 2): the interpreter's own `sys.version`, run, never read from pyvenv.cfg
FAKE_VERSION = "3.12.1 (fake, other interpreter)"


def make_interpreter(parent, name):
    """A venv's `bin/python` target: a wrapper that runs the real interpreter (the candidate runs `<venv>/bin/python -I` for the plan
    and for `sys.version`); a `<venv>/bin/python.ver` file next to the link makes it report another version (one venv's difference)."""
    path = Path(parent) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/bin/sh\ncase "$*" in *sys.version*) if [ -f "$0.ver" ]; then cat "$0.ver"; exit 0; fi;; esac\n'
                    f'exec {REAL_PYTHON} "$@"\n')
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _record_row(rel, intended: str):
    """A RECORD row as an installer writes it: the sha256 of the bytes INSTALLED (`intended`), whatever the file holds later."""
    data = intended.encode()
    return f"{rel},sha256={hashlib.sha256(data).hexdigest()},{len(data)}\n"


def make_venv(root, venv, interp, *, version_of=None, extra_dists=(), pth=None, record_flavour=None, interp_version=None,
              shared_last="b", uv_stamp=None, launcher_root=None, launcher=True):
    """`<root>/<venv>`: the six packages the baseline reads (mlx at the build's version) + the marker distribution, each a real
    dist-info (METADATA, RECORD listing real files, `uv_cache.json`) and a real package file; the marker also ships a launcher file
    inside site-packages whose first line names THIS venv (`#!<venv>/bin/python`) and a console script in `bin/` (shebang naming the
    venv; listed as `../../../bin/…`, outside site-packages); two distributions `zzdist-a` / `zzdist-b` list ONE shared file whose
    bytes are the last installer's (`shared_last`); `a.pth` (+ `pth` extras); `pyvenv.cfg`; `bin/python` -> `interp`.
    `version_of` / `record_flavour` (the package file's bytes) / `extra_dists` / `pth` / `shared_last` / `interp_version` mutate one
    thing (`launcher=False`: no location-dependent file, so RECORD is the same at any path); `uv_stamp` is written into every `uv_cache.json` (the ruling: never hashed)."""
    from bench import p426_plan as PL
    base = Path(root) / venv
    site = base / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    versions = {p: ("0.32.4" if p in ("mlx", "mlx-metal") else "1.0") for p in PL.VENV_PACKAGES}
    versions[MARKER_DIST] = MARKER_VERSION
    versions["zzdist-a"] = versions["zzdist-b"] = "1.0"
    versions.update(version_of or {})
    for dist in extra_dists:
        versions[dist] = "0.1"
    (site / "zzshared").mkdir(exist_ok=True)
    (site / "zzshared" / "mod.py").write_text(f"LAST_INSTALLER = {shared_last!r}\n")      # the file's bytes: the LAST installer's
    for pkg, version in versions.items():
        mod = pkg.replace("-", "_")
        info = site / f"{mod}-{version}.dist-info"
        info.mkdir(exist_ok=True)
        (info / "METADATA").write_text(f"Name: {pkg}\nVersion: {version}\n")
        (site / mod).mkdir(exist_ok=True)
        intended = f"# {pkg} {version} \n"
        (site / mod / "__init__.py").write_text(f"# {pkg} {version} {(record_flavour or {}).get(pkg, '')}\n")   # a flavour = edited bytes
        text = _record_row(f"{mod}/__init__.py", intended)
        if pkg == MARKER_DIST and launcher:
            launched = f"#!{base}/bin/python\n# generated launcher of {launcher_root or root}\n"
            (site / mod / "_launcher.py").write_text(launched)
            text += _record_row(f"{mod}/_launcher.py", launched)
        if pkg in ("zzdist-a", "zzdist-b"):                    # each lists the bytes ITS install wrote, whoever installed last
            text += _record_row("zzshared/mod.py", f"LAST_INSTALLER = {pkg[-1]!r}\n")
        (info / "uv_cache.json").write_text(json.dumps({"timestamp": uv_stamp or time.time_ns()}))
        if pkg == MARKER_DIST:
            text += "../../../bin/zzmarker-cli,,\n"
        text += f"{info.name}/uv_cache.json,,\n"
        (info / "RECORD").write_text(text)
    (site / "a.pth").write_text(PTH)
    for name, text in (pth or {}).items():
        (site / name).write_text(text)
    (base / "pyvenv.cfg").write_text(f"home = {Path(interp).parent}\nversion = {INTERP_VERSION}\n")
    (base / "bin").mkdir(exist_ok=True)
    (base / "bin" / "zzmarker-cli").write_text(f"#!{base}/bin/python\nprint('cli')\n")
    link = base / "bin" / "python"
    if link.is_symlink() or link.exists():
        link.unlink()
    os.symlink(interp, link)
    ver = base / "bin" / "python.ver"
    if interp_version:
        ver.write_text(FAKE_VERSION + "\n")
    elif ver.exists():
        ver.unlink()
    return base


def install_venvs(root, interp, **kw):
    for venv in (".venv", ".venv-bench", "src/mlx-vlm/.venv"):         # ALIGNED: the candidate manifests the fork's venv too
        make_venv(root, venv, interp, **kw)


# ------------------------------------------------------------------------------------------------ the pinned arm_state
def pinned_arm_state(PL):
    """The baseline's real `arm_state` (heads, tracked cleanliness, registry, locks, the venvs' versions — and whatever the
    implementation adds), with only the submodule HEADs read from the committed gitlinks (a bare tmp repo has no submodule checkouts)."""
    real = PL.arm_state

    def arm_state(root):
        state = real(root)
        links = {}
        for line in T.git(root, "ls-tree", "HEAD", "src/mlx-vlm", "src/mlx-serve").splitlines():
            meta, rel = line.split("\t", 1)
            links[rel] = meta.split()[2]
        return dict(state, mlx_vlm=links.get("src/mlx-vlm", ""), mlx_serve=links.get("src/mlx-serve", ""))
    return arm_state


# ------------------------------------------------------------------------------------------------ the family builder
_TREE = None


def real_tree():
    """{relative path: bytes} of the candidate's working tree a plan extraction needs (`p426_plan.materialize_commit`: `benchmark/`
    outside `benchmark/results/` and the tests, the committed id sets and their sources) — the commits of the fixture world carry the
    real code, so the plan the refreshed commit's own code derives is the real one (ALIGNED: the candidate runs each commit's code)."""
    global _TREE
    if _TREE is None:
        from bench import p426_plan as PL
        keep = tuple(PL.PLAN_TREE_RESULTS)
        out = {}
        names = subprocess.run(["git", "-C", str(T.REPO), "ls-files", "-z", "benchmark"], capture_output=True, text=True,
                               timeout=60).stdout.split("\0")
        for rel in names:
            if not rel or rel.startswith("benchmark/bench/tests/") or rel == "benchmark/requirements-bench.lock":
                continue
            if rel.startswith("benchmark/results/"):
                if not any(rel == k or rel.startswith(k + "/") for k in keep):
                    continue
                if rel.startswith(f"benchmark/results/{PL.p426_ids.ENTRY}/") and not rel.endswith(".m40on.jsonl"):
                    continue
            p = T.REPO / rel
            if p.is_file() and not p.is_symlink():
                out[rel] = p.read_bytes()
        _TREE = out
    return _TREE


def write_tree(repo, edits=None):
    """Write `real_tree()` under `repo` (with `edits` {rel: (old, new)} applied to the text of those files); the relative paths."""
    paths = []
    for rel, data in real_tree().items():
        if edits and rel in edits:
            old, new, *nth = edits[rel]                      # `nth` (optional): the 0-based occurrence to replace
            text = data.decode()
            at = -1
            for _ in range((nth[0] if nth else 0) + 1):
                at = text.index(old, at + 1)
            data = (text[:at] + new + text[at + len(old):]).encode()
        p = Path(repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        paths.append(rel)
    return paths


def _seed_main(repo, *, gitlinks, harness, uv_lock, bench_lock, shipped):
    for path, commit in gitlinks.items():
        T.git(repo, "update-index", "--add", "--cacheinfo", f"160000,{commit},{path}")
    files = {".gitignore": GITIGNORE, "uv.lock": uv_lock, "benchmark/requirements-bench.lock": bench_lock,
             "benchmark/bench/harness_stub.py": harness, "main_models.yaml": shipped}
    for rel, text in files.items():
        p = Path(repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    files = list(files) + write_tree(repo)
    subprocess.run(["git", "-C", str(repo), "add", "--", *files], env={**os.environ, **T._GIT_ENV}, check=True, capture_output=True)
    T.git(repo, "commit", "-q", "-m", "main")
    return T.git(repo, "rev-parse", "HEAD")


def edit(text, old, new):
    assert old in text, old
    return text.replace(old, new)


class RefreshWorld:
    """See the module docstring. `mutate` keys (one difference on the REFRESHED side unless stated):
      entry            x' / v' / the shipped entry carry `kv_bits: 8` instead of 4 (the registry entry differs from part 1's)
      global           every arm's registry and the shipped one: `mlx_port: 8099` (a top-level key other than `models`)
      gitlink_vlm / gitlink_serve   M' points that gitlink at another commit
      uv_lock / bench_lock          M' carries other lock bytes
      venv             dict(arms=(...), venvs=(...), **make_venv kwargs): rebuild those refreshed venvs with the difference
      interp_realpath  those refreshed venvs' `bin/python` link to a copy of the interpreter at another path
      untracked / ignored   {arm: relative path}: an untracked / git-ignored file in that refreshed worktree
      harness_only     (the default; nothing to inject)"""

    def __init__(self, tmp_path, monkeypatch, *, mutate=None):
        from bench import p426_freeze as fz
        from bench import p426_plan as PL
        self.PL, self.fz = PL, fz
        mutate = mutate or {}
        self.mutate = mutate
        self.wd = Path(tmp_path) / "wd"
        monkeypatch.setenv("STACK_WORKDIR", str(self.wd))
        monkeypatch.setattr(PL, "arm_state", pinned_arm_state(PL))
        self.parent = self.wd / "worktrees"
        self.parent.mkdir(parents=True)
        self.elsewhere = self.wd / "elsewhere"                 # a non-canonical home for a `--part1-worktree` that must refuse
        self.elsewhere.mkdir()
        self.interp = make_interpreter(Path(tmp_path) / "interp", "python3.12")
        self.interp2 = make_interpreter(Path(tmp_path) / "interp-other", "python3.12")
        pins = PL.EXPECTED_BUILDS["s4"]
        links = {"src/mlx-vlm": pins["mlx_vlm"], "src/mlx-serve": pins["mlx_serve"]}
        self.repo = self.parent / "repo"
        self.repo.mkdir()
        T.git(self.repo, "init", "-q", "--template=")
        T.git(self.repo, "config", "core.autocrlf", "false")
        T.git(self.repo, "config", "gc.auto", "0")              # the fixture commits ~560 files per commit: a background `git gc --auto`
        T.git(self.repo, "config", "maintenance.auto", "false")  # raced the next commit under load (a missing object, seen once in 16-way runs)
        # ---- part 1's family
        self.m1 = _seed_main(self.repo, gitlinks=links, harness=HARNESS_OLD, uv_lock=UV_LOCK, bench_lock=BENCH_LOCK,
                             shipped=T.shipped_text())
        T.git(self.repo, "update-ref", "refs/heads/main", self.m1)
        self.old = self._siblings(T.fixture_text("n16"), T.fixture_text("x"), T.fixture_text("v"))
        T.git(self.repo, "checkout", "-q", "--detach", self.m1)
        self.old_roots = {}
        for arm, commit in self.old.items():
            root = self.parent / f"m76-st4-{arm}"
            T.git(self.repo, "worktree", "add", "-q", "--detach", str(root), commit)
            self._pins_file(root)
            install_venvs(root, self.interp)
            self.old_roots[arm] = root
        self.out1 = self.wd / "m76/p426/st4/frozen.s4.json"
        rc, _o, err = T.cli(fz.main, ["st4-wave1", *[x for a in ARMS for x in ("--arm-worktree", f"{a}={self.old_roots[a]}")],
                                      "--main-root", str(self.repo), "--out", str(self.out1)], ops=SimpleNamespace(wd=self.wd))
        assert rc == 0, ("the part-1 freeze fixture", err)
        self.doc1 = json.loads(self.out1.read_text())
        # ---- IN PLACE (S32-P20 r3 P13): the canonical worktrees stay; part 1's commits stay reachable on renamed branches
        for arm, commit in self.old.items():
            T.git(self.repo, "branch", f"m76-st4-{arm}-part1", commit)
        # ---- the refreshed family
        t_n16, t_x, t_v, shipped = (T.fixture_text("n16"), T.fixture_text("x"), T.fixture_text("v"), T.shipped_text())
        if mutate.get("entry"):
            t_x, t_v, shipped = (edit(t, "kv_bits: 4", "kv_bits: 8") for t in (t_x, t_v, shipped))
        if mutate.get("global"):
            t_n16, t_x, t_v, shipped = (edit(t, "mlx_port: 8091", "mlx_port: 8099") for t in (t_n16, t_x, t_v, shipped))
        new_links = dict(links)
        if mutate.get("gitlink_vlm"):
            new_links["src/mlx-vlm"] = "5" * 40
        if mutate.get("gitlink_serve"):
            new_links["src/mlx-serve"] = "6" * 40
        T.git(self.repo, "checkout", "-q", "--detach", self.m1)
        T.git(self.repo, "reset", "-q", "--hard", self.m1)
        for path, commit in new_links.items():
            T.git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{commit},{path}")
        files = {"benchmark/bench/harness_stub.py": HARNESS_NEW, "main_models.yaml": shipped,
                 "uv.lock": mutate.get("uv_lock", UV_LOCK), "benchmark/requirements-bench.lock": mutate.get("bench_lock", BENCH_LOCK)}
        for rel, text in files.items():
            (self.repo / rel).write_text(text)
        edited = write_tree(self.repo, mutate.get("code"))          # `code`: {rel: (old, new)} — the refreshed code derives another plan
        T.git(self.repo, "add", "--", *files, *edited)
        T.git(self.repo, "commit", "-q", "-m", "main with the build")
        self.m2 = T.git(self.repo, "rev-parse", "HEAD")
        T.git(self.repo, "update-ref", "refs/heads/main", self.m2)
        self.new = self._siblings(t_n16, t_x, t_v)
        T.git(self.repo, "checkout", "-q", "--detach", self.m2)
        self.roots = self.p1_roots = self.old_roots          # the SAME canonical worktrees, venvs and all (the part-1 manifest source)
        for arm, commit in self.new.items():
            T.git(self.roots[arm], "checkout", "-q", "--detach", commit)    # refreshed in place; untracked `.venv*` kept
        self._apply_venv_mutation(mutate)
        for arm, rel in (mutate.get("untracked") or {}).items():
            self._plant(self.roots[arm] / rel)
        for arm, rel in (mutate.get("ignored") or {}).items():
            exclude = Path(T.git(self.roots[arm], "rev-parse", "--git-common-dir")) / "info" / "exclude"
            exclude = exclude if exclude.is_absolute() else self.roots[arm] / exclude
            exclude.parent.mkdir(exist_ok=True)
            with exclude.open("a") as fh:
                fh.write(f"/{rel}\n")
            self._plant(self.roots[arm] / rel)
        if mutate.get("main_to") == "old":                      # `main` back on part 1's shipped commit: the refreshed base is not on it
            T.git(self.repo, "update-ref", "refs/heads/main", self.m1)
        elif mutate.get("main_to") == "descendant":             # `main` moved on past the refreshed base
            tree = T.git(self.repo, "rev-parse", f"{self.m2}^{{tree}}")
            T.git(self.repo, "update-ref", "refs/heads/main", T.git(self.repo, "commit-tree", tree, "-p", self.m2, "-m", "main moves on"))
        self.out2 = self.wd / "m76/p426/st4p2/frozen.s4.json"

    # -- builders
    def _siblings(self, n16, x, v):
        base = T.commit_registry(self.repo, n16, "N16 base")
        cx = T.commit_registry(self.repo, x, "arm X")
        T.git(self.repo, "reset", "-q", "--hard", base)
        cv = T.commit_registry(self.repo, v, "arm V")
        return {"n16": base, "x": cx, "v": cv}

    @staticmethod
    def _plant(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import os  # planted\n")

    def _pins_file(self, root):
        pins = Path(root) / self.fz.PINS_RELATIVE
        pins.parent.mkdir(parents=True, exist_ok=True)
        pins.write_text('{"pins": 1}\n')

    def mutate_venv(self, arm="x", venvs=(".venv",), **spec):
        """A difference in a refreshed arm's venv AFTER the freeze (in place, none can exist at the freeze: part 1's manifest is taken
        from the same directory) — the next execution check must refuse it."""
        for venv in venvs:
            make_venv(self.roots[arm], venv, self.interp, **spec)

    def swap_interpreter(self, arm="x", venv=".venv"):
        link = self.roots[arm] / venv / "bin" / "python"
        link.unlink()
        os.symlink(self.interp2, link)

    def plant_ignored(self, arm, rel):
        root = self.roots[arm]
        exclude = Path(T.git(root, "rev-parse", "--git-common-dir")) / "info" / "exclude"
        exclude = exclude if exclude.is_absolute() else root / exclude
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a") as fh:
            fh.write(f"/{rel}\n")
        self._plant(root / rel)

    def _apply_venv_mutation(self, mutate):
        spec = mutate.get("venv")
        if spec:
            spec = dict(spec)
            arms, venvs = spec.pop("arms", ("x",)), spec.pop("venvs", (".venv",))
            for arm in arms:
                for venv in venvs:
                    make_venv(self.roots[arm], venv, self.interp, **spec)
        if mutate.get("interp_realpath"):
            for arm in mutate.get("arms", ("x",)):
                link = self.roots[arm] / ".venv" / "bin" / "python"
                link.unlink()
                os.symlink(self.interp2, link)

    # -- the freeze CLI
    def argv(self, *, out=None, part1=None, arms=ARMS, with_part1_arms=True, part1_arms=ARMS, part1_paths=None):
        argv = ["st4-wave1", "--part", "2", "--part1-frozen", str(part1 or self.out1),
                *[x for a in arms for x in ("--arm-worktree", f"{a}={self.roots[a]}")], "--main-root", str(self.repo),
                "--out", str(out or self.out2)]
        if with_part1_arms:
            paths = dict(self.p1_roots, **(part1_paths or {}))
            argv += [x for a in part1_arms for x in ("--part1-worktree", f"{a}={paths[a]}")]
        return argv

    def ops(self, **seams):
        return refresh_ops(self.wd, **seams)

    def freeze(self, ops=None, **kw):
        return T.cli(self.fz.main, self.argv(**kw), ops=ops or self.ops())

    def accepted(self, ops=None):
        rc, _o, err = self.freeze(ops)
        assert rc == 0, err
        return json.loads(self.out2.read_text())

    def plant_part1(self, mutate):
        """Replace part 1's record at its one canonical path by a SEALED copy with `mutate(doc)` applied (the self-hash verifies)."""
        doc = json.loads(self.out1.read_text())
        mutate(doc)
        self.out1.write_text(T.dumps(T.reseal(doc)))

    def proof_needles(self):
        return dict(old_commits=list(self.old.values()), new_commits=list(self.new.values()), uv_lock=sha(UV_LOCK),
                    bench_lock=sha(BENCH_LOCK), marker_dist=MARKER_DIST, pth=sha(PTH), interpreter_version=INTERP_VERSION, plan_item=MARKER_ITEM)


# ------------------------------------------------------------------------------------------------ the box ops
def refresh_ops(wd, **extra):
    """The freeze's `ops` (ALIGNED: the candidate derives the plan by running each commit's own code, so there is no plan seam)."""
    return SimpleNamespace(wd=wd, **extra)


# ------------------------------------------------------------------------------------------------ record helpers
def drop_keys_containing(doc, needle):
    """(doc without every TOP-LEVEL key whose JSON holds `needle`, the dropped keys) — a proof field located by value."""
    dropped = [k for k, v in doc.items() if k not in ("sha256", "created") and needle in json.dumps(v)]
    return {k: v for k, v in doc.items() if k not in dropped}, dropped


def says(err, *tokens):
    """The refusal (lower-cased) carries every token (case-insensitive substring; a token with `|` is an alternation)."""
    lowered = err.lower()
    return all(any(alt.lower() in lowered for alt in tok.split("|")) for tok in tokens)


def porcelain(root):
    return T.git(root, "status", "--porcelain", "--ignored")


RE_HEX40 = re.compile(r"[0-9a-f]{40}")
