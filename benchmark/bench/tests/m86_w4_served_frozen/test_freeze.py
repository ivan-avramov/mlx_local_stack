"""freeze (spec §Fixtures: frozen before any router, hashed, explicit per-fixture seeds, max_tokens 512). Classes in brackets."""
import hashlib
import json

import pytest

from . import support as S


def guess_freeze_argv(corpus, out):
    """GUESS: `freeze --corpus TEXTFILE --out FILE --chars-per-token 4`; the fixtures file's hash is printed on stdout or written
    to `<out>.sha256` (either is accepted below)."""
    return ["freeze", "--corpus", corpus, "--out", out, "--chars-per-token", S.CHARS_PER_TOKEN]


def freeze(tmp_path, name, corpus):
    out = tmp_path / name
    r = S.run_module(guess_freeze_argv(corpus, out))
    return r, out


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--corpus text file; the real freeze reads git commits); covered by candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_freeze_is_deterministic_and_hashed(tmp_path):  # [new] [inv]
    corpus = S.make_corpus(tmp_path / "c.txt")
    r1, o1 = freeze(tmp_path, "f1.json", corpus)
    r2, o2 = freeze(tmp_path, "f2.json", corpus)
    assert r1.returncode == 0 and r2.returncode == 0, r1.stderr + r2.stderr
    assert o1.read_bytes() == o2.read_bytes()
    h = hashlib.sha256(o1.read_bytes()).hexdigest()
    side = o1.with_name(o1.name + ".sha256")
    assert h in r1.stdout or (side.exists() and h in side.read_text())


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--corpus text file; the real freeze reads git commits); covered by candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_freeze_depends_on_the_corpus(tmp_path):  # [inv] the hash covers the content
    c1 = S.make_corpus(tmp_path / "c1.txt")
    c2 = tmp_path / "c2.txt"
    c2.write_text(c1.read_text()[::-1])
    _, o1 = freeze(tmp_path, "a.json", c1)
    _, o2 = freeze(tmp_path, "b.json", c2)
    assert o1.read_bytes() != o2.read_bytes()


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--corpus text file; the real freeze reads git commits); covered by candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_freeze_content_follows_the_spec(tmp_path):  # [new]
    corpus = S.make_corpus(tmp_path / "c.txt")
    r, out = freeze(tmp_path, "f.json", corpus)
    assert r.returncode == 0, r.stderr
    doc = json.loads(out.read_text())
    seeds = [v for k, v in walk(doc) if k == "seed"]
    assert len(seeds) >= 8, "six cold fixtures + the two A4 requests, each with an explicit seed"
    assert all(isinstance(s, int) for s in seeds)
    assert len(set(seeds)) >= 7, "per-fixture seeds are distinct (A4's two requests may share)"
    assert {v for k, v in walk(doc) if k == "max_tokens"} == {512}
    # sizes: the six cold prompts land near 1.5K / 8K / 32K / T-8K / T+4K / 128K tokens (chars/4), within 10%
    sizes = sorted(len(json.dumps(v)) // S.CHARS_PER_TOKEN for k, v in walk(doc) if k == "messages")
    assert len(sizes) >= 8
    for want in S.TARGETS.values():
        assert any(abs(sz - want) <= 0.1 * want for sz in sizes), (want, sizes)


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--corpus text file; the real freeze reads git commits); covered by candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_freeze_refuses_a_corpus_too_small_for_128k(tmp_path):  # [inv] fail closed, no partial file
    corpus = S.make_corpus(tmp_path / "tiny.txt", 20_000)
    r, out = freeze(tmp_path, "f.json", corpus)
    assert r.returncode != 0 and not out.exists()


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--corpus text file; the real freeze reads git commits); covered by candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_freeze_refuses_to_overwrite(tmp_path):  # [inv] a frozen file is never rewritten (m86_w4_identity's convention)
    corpus = S.make_corpus(tmp_path / "c.txt")
    _, out = freeze(tmp_path, "f.json", corpus)
    before = out.read_bytes()
    r, _ = freeze(tmp_path, "f.json", corpus)
    assert r.returncode != 0 and out.read_bytes() == before
