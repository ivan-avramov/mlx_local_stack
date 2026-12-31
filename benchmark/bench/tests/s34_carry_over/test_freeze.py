"""S34-P8 `freeze` (spec v1.2 Interfaces, bullet 1): every fixture's exact request body and its sha256; refuses an existing out.

No test assumes a requests.json schema: bodies are found by scanning for dicts that hold `messages`; the sha binding is tested by
tampering a body and watching `run` refuse it.

Classes: [contract] stated behaviour; [binding] a body is bound to its sha; [determinism]; [fail-closed] a refusal that writes
nothing; [P4] fix-round-1 defect (a roster guard).
"""
import json

from bench.tests.s34_carry_over import support as S
from bench.tests.s34_carry_over.conftest import freeze as do_freeze


def _user(b):
    c = [m.get("content") for m in b.get("messages", []) if m.get("role") == "user"]
    return " ".join(x if isinstance(x, str) else json.dumps(x) for x in c)


def test_freeze_roster_covers_the_pre_registered_fixtures(frozen):
    """[contract] spec Fixtures: the A1 and A7 prompts, A5 at 30 000 / 120 000 / 500 000 characters, a streamed tool-call ->
    tool-result -> assistant replay, and a same-session continuation (an assistant turn after the user turn)."""
    bodies = S.bodies_in(frozen)
    assert bodies, "no request body (a dict holding `messages`) found in requests.json"
    users = [_user(b) for b in bodies]
    for p in S.PROMPTS:
        assert any(p["text"] in u for u in users), f"prompt {p['id']} is not in any frozen body"
    for want in (30_000, 120_000, 500_000):
        assert any(want <= S.user_chars(b) <= want + 200 for b in bodies), f"no A5 body of about {want} characters"
    assert any(b.get("stream") is True and any(m.get("role") == "tool" for m in b["messages"]) for b in bodies), \
        "no streamed tool-result replay body"
    assert any(b.get("stream") is True and b.get("tools") for b in bodies), "no streamed tool-call turn"
    assert any(any(m.get("role") == "assistant" for m in b["messages"]) and not b.get("stream") for b in bodies), \
        "no same-session continuation body (a second turn carrying an assistant message)"


def test_freeze_pins_sampling_and_seed_on_every_body(frozen):
    """[contract] spec Interfaces/freeze: sampling and seed are part of the frozen request (seeded greedy)."""
    for b in S.bodies_in(frozen):
        assert b.get("temperature") == 0 and "seed" in b and b.get("max_tokens"), "a body is not seeded greedy with a cap"
    assert "session" in Path_text(frozen).lower(), "no session id recorded anywhere in requests.json"


def Path_text(p):
    from pathlib import Path
    return Path(p).read_text()


def test_freeze_is_deterministic(tmp_path, corpus, frozen):
    """[determinism] the same inputs freeze to the same set of bodies (frozen before any arm runs)."""
    r, out = do_freeze(tmp_path, corpus, S.PROMPTS, "again")
    assert r.rc == 0, r.out[-800:]
    canon = lambda p: sorted(json.dumps(b, sort_keys=True) for b in S.bodies_in(p))
    assert canon(frozen) == canon(out)


def test_a_tampered_body_is_refused_by_run_before_any_request(frozen, make_world, tmp_path):
    """[binding] spec: 'every fixture's exact request body ... and its sha256'. One body is changed in place (schema-free: the
    first dict holding `messages`); `run` must refuse the file (rc 2, REFUSED, the hash named) and send nothing. The same file
    untampered is accepted by the other tests, so this is not an unrelated refusal."""
    doc = json.loads(frozen.read_text())

    def tamper(o):
        if isinstance(o, dict):
            if "messages" in o:
                o["messages"][0]["content"] = str(o["messages"][0]["content"]) + " TAMPERED"
                return True
            return any(tamper(v) for v in o.values())
        if isinstance(o, list):
            return any(tamper(v) for v in o)
        return False

    assert tamper(doc)
    bad = tmp_path / "tampered-requests.json"
    bad.write_text(json.dumps(doc))
    w = make_world("old")
    out = tmp_path / "old.json"
    r = S.run_phase(w, bad, out, "max1")
    assert r.rc == 2 and "REFUSED:" in r.out and "usage:" not in r.out, r.out[-900:]
    assert "hash" in r.out.lower() or "sha" in r.out.lower(), f"the refusal does not name the hash mismatch:\n{r.out[-900:]}"
    assert w.posts == [] and not out.exists()


def test_freeze_refuses_an_existing_out_and_leaves_it_untouched(tmp_path, corpus):
    """[fail-closed] spec: 'refuses an existing out'. REFUSED, not an argument error; the file is byte-identical afterwards."""
    out = tmp_path / "requests.json"
    out.write_text('{"precious": true}')
    pf = tmp_path / "p.json"
    pf.write_text(json.dumps(S.PROMPTS))
    root, sha = corpus
    r = S.cli(["freeze", "--prompts-file", pf, "--corpus-root", root, "--corpus-commit", sha, "--out", out])
    assert r.rc == 2 and "REFUSED:" in r.out and "usage:" not in r.out, r.out[-600:]
    assert out.read_text() == '{"precious": true}'


def test_freeze_refuses_a_corpus_too_small_for_a5_and_writes_nothing(tmp_path):
    """[fail-closed] a corpus that cannot supply the 500 000-character A5 body must not yield a shorter requests.json."""
    small = tmp_path / "small"
    small.mkdir()
    (small / "a.py").write_text("x = 1\n" * 1000)
    S.git(["init", "-q"], small)
    S.git(["add", "."], small)
    S.git(["commit", "-q", "-m", "c"], small)
    pf = tmp_path / "p.json"
    pf.write_text(json.dumps(S.PROMPTS))
    out = tmp_path / "requests.json"
    r = S.cli(["freeze", "--prompts-file", pf, "--corpus-root", small, "--corpus-commit", S.git(["rev-parse", "HEAD"], small),
               "--out", out])
    assert r.rc == 2 and "REFUSED:" in r.out and "usage:" not in r.out, r.out[-600:]
    assert not out.exists()


def test_freeze_refuses_a_missing_prompts_file_and_writes_nothing(tmp_path, corpus):
    """[fail-closed] a missing input is a REFUSED (not an argument error, not a crash), and no out."""
    root, sha = corpus
    out = tmp_path / "requests.json"
    r = S.cli(["freeze", "--prompts-file", tmp_path / "nope.json", "--corpus-root", root, "--corpus-commit", sha, "--out", out])
    assert r.rc == 2 and "REFUSED:" in r.out and "usage:" not in r.out, r.out[-600:]
    assert not out.exists()


def test_freeze_refuses_zero_prompts_per_length_P4(tmp_path, corpus):
    """[P4] spec: `--prompts 2` is pre-registered; `--prompts 0` would silently drop every A5 fixture. freeze refuses (rc 2,
    REFUSED, no out)."""
    r, out = do_freeze(tmp_path, corpus, S.PROMPTS, "zero", extra=("--prompts", "0"))
    assert r.rc == 2 and "REFUSED:" in r.out and "usage:" not in r.out, f"rc {r.rc}:\n{r.out[-600:]}"
    assert not out.exists()


def test_freeze_refuses_negative_prompts_per_length_P4(tmp_path, corpus):
    """[P4] a negative count is as bad as zero."""
    r, out = do_freeze(tmp_path, corpus, S.PROMPTS, "neg", extra=("--prompts", "-1"))
    assert r.rc == 2 and "REFUSED:" in r.out, f"rc {r.rc}:\n{r.out[-600:]}"
    assert not out.exists()
