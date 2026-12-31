"""S32-P24 (a suite receipt binds the code that runs) frozen-test support. Hermetic: real tmp git repositories, no server, no docker.

Classes used in the test docstrings: [INV] passes on the baseline (today's rule, unchanged); [NEW] new behaviour (fails on the baseline: the
interface or the rule does not exist there).

SURFACE ASSUMED (the spec fixes the rule, not the Python signature; delivery 1 is written blind to the implementation):
  * `p426_freeze.suite_receipt_problems(receipt=, receipt_sha256=, off_head=, wd=, digest_for=, repo=<git checkout holding C and the
    reference head>, entry=<registry entry whose arm delta is allowed>)` returns the list of problems ([] = accepted). Under (b) the
    refusals name the differing path (as `git diff --name-only` prints it) or, for a receipt problem, say FAIL / policy / sha256 /
    the commit. `repo` / `entry` are keyword names ASSUMED here; a different spelling fails every [NEW] function test the same way.
  * The v8 command (`p426_freeze v8`, tg1 world of test_b2_s8_freeze) finds the checkout through `ops.stack_repo` (as a8_trigger does)
    AND the off arm's worktree is a real `git worktree` of that checkout at the reference head, so either source works.
  * The v8 record's field names for (b) are not in the spec: the tests look for the VALUES (C, the reference head, every differing
    path) anywhere in the written record (the same stance as s32_part2)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bench.tests.s32_part2 import support as P2
from bench.tests.s32_part2.support import git

ENTRY = P2.ENTRY
DIGEST = "d" * 64
TEST_PATH = "benchmark/bench/tests/test_new_thing.py"
DOC_PATH = "docs/handoff.md"
HARNESS = "benchmark/bench/p426_leg.py"


def registry(arm):
    """`shipped` = the registry of `main` (the shipped X entry, no arm note: what the receipt commit C really is)."""
    return P2.shipped_text() if arm == "shipped" else P2.fixture_text(arm)


def other_entry_changed(text):
    """The registry with a line of ANOTHER entry (Ornith-1.0-35B-mlx-uniform-4bit) changed."""
    lines = text.split("\n")
    at = next(i for i, ln in enumerate(lines) if ln.startswith("  - name: Ornith-1.0-35B-mlx-uniform-4bit")) + 1
    lines.insert(at, "    on_demand_x: true")
    return "\n".join(lines)


def global_changed(text):
    assert "mlx_port: 8091" in text
    return text.replace("mlx_port: 8091", "mlx_port: 8099", 1)


def entry_beyond_kv(text):
    lines = text.split("\n")
    at = next(i for i, ln in enumerate(lines) if ln.startswith("    prefill_step_size:") and i > 350)
    lines[at] = "    prefill_step_size: 1024"
    return "\n".join(lines)


class Repo:
    """A stack-like repo: `main` carries C (registry `c_arm`); the reference head H sits on branch `arm` = C + `h_arm`'s registry
    (the entry's arm delta) + `extra` file changes ({path: text}). The receipt is for C."""

    def __init__(self, root, *, c_arm="shipped", h_arm="v", h_text=None, extra=None, c_on_main=True):
        self.arm = h_arm                                 # the reference arm's KV label (candidate: keyword `arm=`)
        self.root = Path(root) / "stack"
        self.root.mkdir(parents=True)
        git(self.root, "init", "-q", "--template=")
        git(self.root, "config", "core.autocrlf", "false")
        self.write("main_models.yaml", registry(c_arm))
        self.write(HARNESS, "# leg\n")
        self.write("benchmark/bench/p426_plan.py", "# plan\n")
        self.write("benchmark/bench/tests/test_a.py", "def test_a():\n    pass\n")
        self.write(DOC_PATH, "handoff\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "C")
        self.c = git(self.root, "rev-parse", "HEAD")
        if c_on_main:
            git(self.root, "branch", "-M", "main")
            git(self.root, "checkout", "-q", "-b", "arm")
        else:                                            # C only on a side branch; `main` is an earlier unrelated tip
            git(self.root, "branch", "-M", "side")
            git(self.root, "checkout", "-q", "--orphan", "main")
            git(self.root, "rm", "-rfq", ".")
            self.write("README", "main\n")
            git(self.root, "add", "-A")
            git(self.root, "commit", "-q", "-m", "main tip")
            git(self.root, "checkout", "-q", "side")
            git(self.root, "checkout", "-q", "-b", "arm")
        self.write("main_models.yaml", registry(h_arm) if h_text is None else h_text)
        self.write(TEST_PATH, "def test_new():\n    pass\n")
        self.write(DOC_PATH, "handoff v2\n")
        for path, text in (extra or {}).items():
            self.write(path, text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "reference head")
        self.head = git(self.root, "rev-parse", "HEAD")

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def receipt(wd, sha, *, verdict="PASS", receipt_repo="stack", digest=DIGEST, name="stack-receipt.json"):
    path = Path(wd) / "gate" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(dict(repo=receipt_repo, sha=sha, verdict=verdict, policy_digest=digest, problems=[])).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def problems(fz, repo, wd, *, rec_sha=None, stated_sha=None, current=DIGEST, **receipt_kw):
    """`suite_receipt_problems` for a receipt on `rec_sha` (default C) judged against the reference head."""
    path, sha = receipt(wd, repo.c if rec_sha is None else rec_sha, **receipt_kw)
    return fz.suite_receipt_problems(receipt=str(path), receipt_sha256=stated_sha or sha, off_head=repo.head, wd=wd,
                                     digest_for=lambda s: current, repo=repo.root, arm=repo.arm, entry=ENTRY)
