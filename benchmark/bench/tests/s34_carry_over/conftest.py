"""Fixtures for the S34-P8 carry-over tests: a git corpus (A5 needs 500 000 characters), frozen request files, real-git fake arms."""
from __future__ import annotations

import json
import random
import subprocess

import pytest

from bench.tests.s34_carry_over import support as S


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("corpus")
    rng = random.Random(34)
    words = ["def", "return", "value", "self", "import", "class", "yield", "lambda", "result", "index", "items", "count"]
    for i in range(6):
        lines, size = [], 0
        while size < 110_000:
            ln = " ".join(rng.choice(words) for _ in range(rng.randint(4, 10)))
            lines.append(ln)
            size += len(ln) + 1
        (root / f"mod{i}.py").write_text("\n".join(lines))
    S.git(["init", "-q"], root)
    S.git(["add", "."], root)
    S.git(["commit", "-q", "-m", "c"], root)
    return root, S.git(["rev-parse", "HEAD"], root)


def freeze(tmp, corpus, prompts, name, extra=()):
    root, sha = corpus
    pf = tmp / f"{name}-prompts.json"
    pf.write_text(json.dumps(prompts))
    out = tmp / f"{name}-requests.json"
    r = S.cli(["freeze", "--prompts-file", pf, "--corpus-root", root, "--corpus-commit", sha, "--out", out, *extra])
    return r, out


def _frozen(tmp, corpus, prompts, name):
    r, out = freeze(tmp, corpus, prompts, name)
    assert r.rc == 0 and out.exists(), f"freeze failed (rc {r.rc}):\n{r.out[-1500:]}"
    return out


@pytest.fixture(scope="session")
def frozen(tmp_path_factory, corpus):
    """requests.json frozen from the two standard prompts (A1 math, A7 tg1)."""
    return _frozen(tmp_path_factory.mktemp("frozen"), corpus, S.PROMPTS, "full")


@pytest.fixture(scope="session")
def frozen_no_a7(tmp_path_factory, corpus):
    """A roster frozen from a prompts file with no A7 prompt (a pre-registered fixture kind missing)."""
    return _frozen(tmp_path_factory.mktemp("frozen-no-a7"), corpus, S.PROMPTS[:1], "noa7")


@pytest.fixture(scope="session")
def frozen_edited(tmp_path_factory, corpus):
    """Same ids as `frozen`, but A1's prompt text differs: same roster, a different request sha for A1."""
    edited = [dict(S.PROMPTS[0], text=S.PROMPTS[0]["text"] + " Be brief."), S.PROMPTS[1]]
    return _frozen(tmp_path_factory.mktemp("frozen-edited"), corpus, edited, "edited")


@pytest.fixture(scope="session")
def forks(tmp_path_factory):
    root = tmp_path_factory.mktemp("forks")
    return {"A": S.make_forks(root, "A"), "B": S.make_forks(root, "B")}


@pytest.fixture
def make_world(tmp_path, forks):
    made = []

    def make(name="old", fork="A", **kw):
        w = S.World(tmp_path, name, forks[fork], **kw)
        made.append(w)
        return w

    yield make
    for w in made:
        w.close()


@pytest.fixture
def arm(make_world, tmp_path):
    """arm(name, requests, fork='A', prompts=..., **world_attrs) -> (arm file, world): a successful two-phase run on a fake arm."""
    def go(name, requests, fork="A", prompts=S.PROMPTS, **attrs):
        w = make_world(name, fork, prompts=prompts)
        for k, v in attrs.items():
            setattr(w, k, v)
        out = tmp_path / f"{name}.json"
        res = S.run_arm(w, requests, out)
        assert [r.rc for r in res] == [0, 0] and out.exists(), \
            f"fake arm {name} did not run: {[(r.rc, r.out[-900:]) for r in res]}"
        return out, w
    return go


@pytest.fixture(scope="session")
def base_arms(tmp_path_factory, forks, frozen):
    """OLD (forks A) and NEW (forks B), both identical in behaviour: the standard passing pair, built once."""
    root = tmp_path_factory.mktemp("base-arms")
    arms = {}
    for name, fork in (("old", "A"), ("new", "B")):
        w = S.World(root, name, forks[fork])
        out = root / f"{name}.json"
        res = S.run_arm(w, frozen, out)
        w.close()
        assert [r.rc for r in res] == [0, 0], f"base arm {name}: {[(r.rc, r.out[-1200:]) for r in res]}"
        arms[name] = out
    return arms
