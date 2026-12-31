"""Fixtures for the S35-P2 tests. The expensive ones (the healthy OLD / NEW pair on the S34 fixtures) are built once per session; a
failure to build them FAILS the tests that use them (never an ERROR that hides the reason)."""
from __future__ import annotations

import itertools
import json
import random
import shutil
from pathlib import Path

import pytest

from bench.tests.s34_carry_over import support as S34
from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S


@pytest.fixture(scope="session")
def forks(tmp_path_factory):
    root = tmp_path_factory.mktemp("forks")
    return {"A": S34.make_forks(root, "A"), "B": S34.make_forks(root, "B")}


@pytest.fixture
def make_tree(tmp_path, forks):
    """make_tree(**build_tree kwargs) -> Tree (one per test); a router stand-in left by a runner test is killed afterwards."""
    made = []

    def make(**kw):
        tr = S.build_tree(tmp_path, forks, **kw)
        made.append(tr)
        return tr
    yield make
    for tr in made:
        S.kill_marked(tr)


_WORLD_SEQ = itertools.count()


@pytest.fixture
def make_world():
    made = []

    def make(tree, which, **attrs):
        root = Path(tree.tmp)
        w = S.World35(root, f"{which}-{next(_WORLD_SEQ)}", getattr(tree, which))
        for k, v in attrs.items():
            setattr(w, k, v)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()


class Healthy:
    """OLD (shrink ON) and NEW (shrink OFF) on the S34 fixtures, both arms through both phases."""

    def __init__(self, tmp, forks):
        self.tmp = tmp
        self.tree = S.build_tree(tmp, forks)
        self._out = {n: tmp / f"{n}.json" for n in ("old", "new")}
        self.results = {}
        self.worlds = {}
        for n in ("old", "new"):
            w = S.World35(tmp, n, getattr(self.tree, n))
            self.worlds[n] = w
            self.results[n] = A.run_arm(w, A.S34_REQUESTS, self._out[n])
            w.close()

    @property
    def out(self):
        return self.require()._out

    def require(self):
        for n, res in self.results.items():
            assert [r.rc for r in res] == [0, 0] and self._out[n].exists(), \
                f"the healthy {n.upper()} arm did not run: {[(r.rc, r.out[-1200:]) for r in res]}"
        return self

    def record(self, n):
        return A.load(self.out[n])


@pytest.fixture(scope="session")
def _healthy(tmp_path_factory, forks):
    return Healthy(tmp_path_factory.mktemp("healthy"), forks)


@pytest.fixture
def healthy(_healthy):
    """The healthy pair; its records are read through `.out` / `.record()`, which FAIL (not ERROR) when the arms did not run."""
    return _healthy


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


@pytest.fixture
def mutable(healthy, work):
    """mutable() -> (old_rec, new_rec, write): deep copies of the healthy records and a writer returning the file paths."""
    def go():
        old, new = healthy.record("old"), healthy.record("new")

        def write(o=None, n=None):
            po, pn = work / "o.json", work / "n.json"
            po.write_text(json.dumps(o if o is not None else old))
            pn.write_text(json.dumps(n if n is not None else new))
            return po, pn
        return old, new, write
    return go


@pytest.fixture
def rerun(healthy, work, make_world):
    """rerun(arm, phase, **world_attrs) -> (rc, out path): the healthy arm's record minus `phase`, that phase run again on a fresh
    world with the given knobs (an arm that differs in exactly that phase), so `compare` sees real records."""
    def go(arm, phase, **attrs):
        rec = healthy.record(arm)
        rec["phases"].pop(phase)
        out = work / f"{arm}-{phase}.json"
        out.write_text(json.dumps(rec))
        w = make_world(healthy.tree, arm, **attrs)
        res = A.run_phase(w, A.S34_REQUESTS, out, phase)
        return res, out, w
    return go


@pytest.fixture(scope="session")
def big_corpus(tmp_path_factory):
    """A git corpus of ~3.3 MB of code-like text (two ~1.02 MB prompts fit): the stand-in for the S34 corpus commit."""
    root = tmp_path_factory.mktemp("bigcorpus")
    rng = random.Random(35)
    words = ["def", "return", "value", "self", "import", "class", "yield", "lambda", "result", "index", "items", "count"]
    for i in range(30):
        lines, size = [], 0
        while size < 110_000:
            ln = " ".join(rng.choice(words) for _ in range(rng.randint(4, 10))) + f"  # {rng.randint(0, 10**9)}"
            lines.append(ln)
            size += len(ln) + 1
        (root / f"mod{i:02d}.py").write_text("\n".join(lines))
    S34.git(["init", "-q"], root)
    S34.git(["add", "."], root)
    S34.git(["commit", "-q", "-m", "c"], root)
    return root, S34.git(["rev-parse", "HEAD"], root)


@pytest.fixture(scope="session")
def capacity_frozen(tmp_path_factory, big_corpus):
    """`freeze-capacity` run once (hermetic tokenizer): (result, capacity.json path, tokenizer log path)."""
    d = tmp_path_factory.mktemp("capfrozen")
    root, sha = big_corpus
    out, toklog = d / "capacity.json", d / "tok.log"
    r = A.cli(A.freeze_capacity_args(out, root, sha), tok_log=toklog, timeout=1800)
    return r, out, toklog
