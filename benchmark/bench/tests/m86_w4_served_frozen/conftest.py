import hashlib

import pytest

from . import support as S


@pytest.fixture(scope="session")
def frozen(tmp_path_factory):
    """Fixtures frozen once through the real `freeze` CLI (guessed argv; see test_freeze.guess_freeze_argv)."""
    from .test_freeze import guess_freeze_argv
    d = tmp_path_factory.mktemp("frozen")
    corpus = S.make_corpus(d / "corpus.txt")
    out = d / "fixtures.json"
    r = S.run_module(guess_freeze_argv(corpus, out))
    assert r.returncode == 0, f"freeze must work for any run test: {r.stderr}"
    return out, hashlib.sha256(out.read_bytes()).hexdigest()


@pytest.fixture
def stacks():
    made = []

    def make(arm, **knobs):
        s = S.FakeStack(arm, **knobs)
        made.append(s)
        return s
    yield make
    for s in made:
        s.close()
