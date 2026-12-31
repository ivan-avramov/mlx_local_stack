"""C425 test world — temporary git repositories, a disposable bare remote (`file://`), and ONE adapter that drives the gate.

THE ADAPTER (every binding the tests rely on lives here, nowhere else):

  * Driver. `World.run_hook` runs `python <runner> … check --repo-dir <stack> gate <push url>` as a subprocess with git's pre-push
    lines on stdin: exactly what the installed shim runs (`bench.local_gate check`). The result is (exit code, stderr); the
    `[pre-push] ` prefix `main` adds is stripped for matching. Warnings are read from stderr lines containing `warning:`.
  * Remote. The pushed-to remote is named `gate` (a `file://` bare repository, fetched by the hook as `gate/main`), while the
    stack repository's `origin` is the canonical GitHub URL (never contacted): `main` needs `origin` to be canonical to run at
    all, and a `file://` remote can never carry a canonical push URL. The push URL the hook is told (its second argument) is a
    parameter of `run_hook` — the canonical-URL rule (scope 1) is tested by varying it.
  * Anchor. The pre-scrub anchor sha is a constant inside `bench/local_gate.py`. The runner loads that source with every
    occurrence of the real anchor sha replaced by the fixture's orphan tip (`anchor=FIXTURE`), by value and not by name, so
    the binding holds wherever in the file the implementation keeps it. `anchor=REAL` runs the unmodified constant (the real
    anchor is not an object of any fixture repository: the "anchor absent" case). `anchor=<sha>` points it at that commit.
  * Fork checkouts. The gate looks for `../mlx-vlm` and `../mlx-serve` beside the stack repository: `World.make_fork` makes them.
  * Real shim. `World.install_shim` writes the real `write_shims` hooks into a hooks directory and points the work repository's
    `core.hooksPath` at it (STACK_REPO is a stub that links the real `benchmark/` and a python launcher), so `git push` runs the
    real hook. A real push to `file://` is never canonical, so real pushes of archive refs are refused by the URL rule; they are
    used for the mutations (update / delete) and the same-OID no-op.

PII / naming trigger strings are assembled at run time so this source carries no literal pattern for the repository's own hooks.
"""
import dataclasses
import itertools
import os
import re
import subprocess
import sys
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[3]      # …/benchmark
ANCHOR = "c4291ea6630c2814d8765c5931af611e3fa3138f"   # the spec's pre-scrub anchor
ZERO = "0" * 40
CANON_HTTPS = "https://github.com/ivan-avramov/mlx_local_stack.git"
CANON_FORMS = ("git@github.com:ivan-avramov/mlx_local_stack.git", "git@github.com:ivan-avramov/mlx_local_stack",
               "https://github.com/ivan-avramov/mlx_local_stack.git", "https://github.com/ivan-avramov/mlx_local_stack")
FIXTURE = "fixture"   # anchor = the world's orphan pre-scrub-like tip
REAL = "real"         # anchor = the unmodified constant (absent from every fixture repository)

KNOWN_A, KNOWN_C = "maint@example.test", "bot@example.test"   # identities on main's history (author / committer)
STRANGER = "stranger@elsewhere.test"

# assembled at run time
HOME_PATH = "/" + "Users" + "/" + "jdoe" + "/proj/run.py"
FLAT_PATH = "-" + "Users" + "-" + "jdoe" + "-proj-run"
TOKEN = "hf" + "_" + "A" * 24
NAMING_TEXT = "we compare " + "the " + "MoE" + " variant here"

RUNNER = r'''
import pathlib, sys, types
bench_root, old, new = sys.argv[1:4]
sys.path.insert(0, bench_root)
import bench
path = pathlib.Path(bench_root) / "bench" / "local_gate.py"
src = path.read_text()
if new != "-":
    src = src.replace(old, new)
mod = types.ModuleType("bench.local_gate")
mod.__file__ = str(path)
mod.__package__ = "bench"
sys.modules["bench.local_gate"] = mod
bench.local_gate = mod
exec(compile(src, str(path), "exec"), mod.__dict__)
sys.exit(mod.main(sys.argv[4:]))
'''


@dataclasses.dataclass
class Result:
    rc: int
    err: str
    out: str = ""

    @property
    def lines(self):
        return [l.removeprefix("[pre-push] ").strip() for l in self.err.splitlines() if l.strip()]

    @property
    def levels(self):
        return [l for l in self.lines if l.startswith("level: ")]

    @property
    def warnings(self):
        return [l for l in self.lines if "warning:" in l]

    def no_crash(self):
        assert "Traceback" not in self.err, self.err

    def admitted(self, dest, sha):
        self.no_crash()
        want = f"level: archive {dest} {sha[:8]}"
        assert self.rc == 0 and want in self.lines, f"want exit 0 and {want!r}; got rc={self.rc}\n{self.err}"
        return self

    def refused(self, dest=None, *, reason=None):
        self.no_crash()
        assert self.rc != 0, f"want a refusal; got exit 0\n{self.err}"
        assert self.err.strip(), "a refusal must say why (stderr is empty)"
        if dest is not None:
            assert not any(l.startswith(f"level: archive {dest} ") for l in self.lines), self.err
        if reason is not None:
            assert reason.lower() in self.err.lower(), f"want {reason!r} in:\n{self.err}"
        return self


def archive_line(sha, dest="refs/archive/c1/b1", remote_sha=ZERO, local_ref="refs/heads/b1"):
    return f"{local_ref} {sha} {dest} {remote_sha}"


class World:
    def __init__(self, root):
        self.root = Path(root)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bare = self.root / "bare.git"
        self.work = self.root / "mlx_local_stack"
        (self.root / "wd").mkdir()
        self._n = itertools.count(1)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "STACK_WORKDIR": str(self.root / "wd"),
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.runner = self.root / "run_gate.py"
        self.runner.write_text(RUNNER)
        self._sh(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], cwd=self.root)
        self._sh(["git", "init", "-q", "-b", "main", str(self.work)], cwd=self.root)
        self.git("remote", "add", "origin", "git@github.com:ivan-avramov/mlx_local_stack.git")
        self.git("remote", "add", "gate", str(self.bare))
        # main: two commits; identities on its history = {KNOWN_A, KNOWN_C}
        c1 = self.commit("main: first", {"README.md": "hello\n", "main_models.yaml": "models: []\n"}, branch="main",
                         author=KNOWN_A, committer=KNOWN_C)
        self.main = self.commit("main: second", {"docs/intro.md": "intro\n"}, branch="main", author=KNOWN_C, committer=KNOWN_A)
        self.main_first = c1
        self.git("push", "-q", "gate", "main")
        self.git("fetch", "-q", "gate")
        # an orphan lineage shaped like the pre-scrub archive (never pushed)
        self.anchor = self.commit("pre-scrub: tip", {"old/log.txt": "old\n"}, parents=[], branch="prescrub", author=KNOWN_A)

    # ---------------------------------------------------------------- git plumbing
    def _sh(self, argv, *, cwd, env=None, input=None, check=True):
        r = subprocess.run(argv, cwd=cwd, env=env or self.env, input=input, capture_output=True, timeout=120)
        if check and r.returncode:
            raise AssertionError(f"{argv} failed ({r.returncode}): {r.stderr.decode(errors='replace')[:400]}")
        return r

    def git(self, *args, cwd=None, input=None, env=None, check=True):
        r = self._sh(["git", *args], cwd=cwd or self.work, env={**self.env, **(env or {})}, input=input, check=check)
        return r.stdout.decode("utf-8", "surrogateescape").strip()

    def rc(self, *args, cwd=None):
        return self._sh(["git", *args], cwd=cwd or self.work, check=False).returncode

    def commit(self, msg, files=None, *, parents=None, branch=None, author=KNOWN_A, committer=None, repo=None):
        """A commit by plumbing. `files`: path -> str | bytes | None (delete) | ("gitlink", sha). `parents`: default = the
        branch tip when it exists, else a root commit. The tree starts from the first parent's."""
        repo = Path(repo or self.work)
        n = next(self._n)
        if parents is None:
            parents = [self.git("rev-parse", f"refs/heads/{branch}", cwd=repo)] if branch and self.rc(
                "rev-parse", "--verify", "-q", f"refs/heads/{branch}", cwd=repo) == 0 else []
        idx = self.root / f"index-{n}"
        stamp = f"{1700000000 + n * 60} +0000"
        committer = committer or author
        env = {"GIT_INDEX_FILE": str(idx), "GIT_AUTHOR_NAME": "Test Author", "GIT_AUTHOR_EMAIL": author, "GIT_AUTHOR_DATE": stamp,
               "GIT_COMMITTER_NAME": "Test Committer", "GIT_COMMITTER_EMAIL": committer, "GIT_COMMITTER_DATE": stamp}
        try:
            if parents:
                self.git("read-tree", parents[0], cwd=repo, env=env)
            else:
                self.git("read-tree", "--empty", cwd=repo, env=env)
            for path, val in (files or {}).items():
                if val is None:
                    self.git("update-index", "--force-remove", "--", path, cwd=repo, env=env)
                elif isinstance(val, tuple):
                    self.git("update-index", "--add", "--cacheinfo", f"160000,{val[1]},{path}", cwd=repo, env=env)
                else:
                    data = val if isinstance(val, bytes) else val.encode()
                    blob = self.git("hash-object", "-w", "--stdin", cwd=repo, input=data, env=env)
                    self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", cwd=repo, env=env)
            tree = self.git("write-tree", cwd=repo, env=env)
            argv = ["commit-tree", tree]
            for p in parents:
                argv += ["-p", p]
            sha = self.git(*argv, cwd=repo, input=(msg + "\n").encode(), env=env)
        finally:
            idx.unlink(missing_ok=True)
        if branch:
            self.git("update-ref", f"refs/heads/{branch}", sha, cwd=repo)
        return sha

    def branch_from_main(self, name, msg, files, **kw):
        """A one-commit branch on top of main."""
        return self.commit(msg, files, parents=[self.main], branch=name, **kw)

    def clean_tip(self, name="ctl"):
        """The control: a clean one-commit branch that touches non-data paths (so the baseline would demand a gate receipt)."""
        return self.branch_from_main(name, f"{name}: add a file", {"main_models.yaml": f"models: [{name}]\n", f"{name}.txt": "x\n"})

    def push_to_bare(self, sha, ref):
        """Seed the disposable remote directly (no hook is installed in this repository unless `install_shim` ran)."""
        self.git("push", "-q", "--no-verify", "gate", f"{sha}:{ref}")
        self.git("fetch", "-q", "--prune", "gate")

    def bare_ref(self, ref):
        r = self._sh(["git", "rev-parse", "--verify", "-q", ref], cwd=self.bare, check=False)
        return r.stdout.decode().strip() or None

    # ---------------------------------------------------------------- the driver
    def anchor_arg(self, anchor):
        if anchor == FIXTURE:
            return self.anchor
        if anchor == REAL:
            return "-"
        return anchor

    def run_hook(self, lines, *, url=CANON_HTTPS, anchor=FIXTURE):
        """git's pre-push lines → `bench.local_gate check` (see the module docstring). `lines`: strings or 4-tuples."""
        text = "".join((l if isinstance(l, str) else " ".join(l)) + "\n" for l in lines)
        argv = [sys.executable, str(self.runner), str(BENCH_ROOT), ANCHOR, self.anchor_arg(anchor), "check", "--repo-dir",
                str(self.work), "gate"]
        if url is not None:
            argv.append(url)
        r = self._sh(argv, cwd=self.work, input=text.encode(), check=False)
        return Result(r.returncode, r.stderr.decode("utf-8", "replace"), r.stdout.decode("utf-8", "replace"))

    def archive(self, sha, dest="refs/archive/c1/b1", **kw):
        return self.run_hook([archive_line(sha, dest)], **kw)

    def assert_control(self, name="ctl", dest="refs/archive/ctl/ctl", **kw):
        """The same world admits a clean archive tip: a refusal below is then about the variant, not the world (and on a
        gate without the archive level this control is what fails)."""
        sha = self.clean_tip(name)
        res = self.archive(sha, dest, **kw)
        res.admitted(dest, sha)
        assert not res.warnings, res.err
        return sha

    # ---------------------------------------------------------------- forks
    def make_fork(self, name, *, public=True):
        """`../<name>` beside the stack repository: a root commit P (on `refs/remotes/origin/main` when `public`) and a child L
        that lives on a local branch only. Returns (path, P, L)."""
        path = self.root / name
        self._sh(["git", "init", "-q", "-b", "main", str(path)], cwd=self.root)
        p = self.commit(f"{name}: root", {"a.txt": "a\n"}, parents=[], repo=path, author=KNOWN_A)
        child = self.commit(f"{name}: local", {"b.txt": "b\n"}, parents=[p], branch="local", repo=path, author=KNOWN_A)
        if public:
            self.git("update-ref", "refs/remotes/origin/main", p, cwd=path)
        return path, p, child

    # ---------------------------------------------------------------- the real shim
    def install_shim(self):
        stub = self.root / "stackstub"
        (stub / ".venv-bench" / "bin").mkdir(parents=True)
        py = stub / ".venv-bench" / "bin" / "python"
        py.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        py.chmod(0o755)
        (stub / "benchmark").symlink_to(BENCH_ROOT)
        self._sh(["git", "init", "-q", "-b", "main", str(stub)], cwd=self.root)
        head = self.commit("stub", {"stub.txt": "stub\n"}, parents=[], branch="main", repo=stub)
        sys.path.insert(0, str(BENCH_ROOT))
        from bench import local_gate
        hooks = local_gate.write_shims(self.root / "hooks", stack_repo=stub, min_commit=head)
        self.git("config", "core.hooksPath", str(hooks))
        self.env["STACK_REPO"] = str(stub)
        return hooks

    def push(self, *refspecs, force=False):
        argv = ["git", "push", "-q"] + (["--force"] if force else []) + ["gate", *refspecs]
        r = self._sh(argv, cwd=self.work, check=False)
        return Result(r.returncode, r.stderr.decode("utf-8", "replace"))


def sha8(sha):
    return sha[:8]


VALID_SHA = re.compile(r"^[0-9a-f]{40}$")
