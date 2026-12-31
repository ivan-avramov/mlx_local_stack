"""S34-P5 W1, change review r1: the A8 (tg2) members — export, packets, divergence text, repo inputs (Sol P8, GLM F3).

The A8 fixture (`aa_world_a8`) is a tiny stub corpus as in `test_m76_b4b2_fe_packet.py`: one rust target item passes in the four
stage-4 attempts (x / v × s1 / s2), the other 79 draw items fail in all four. The corpus is a stub the CLI cannot see, so these
tests call `m76_aa_panel.aa_export` in-process with `p426_panel.a8_corpus` replaced.

Class: [new] new behaviour · [repro] reproduces a defect the spec v1.3 fixes (expected to FAIL on the pre-fix candidate) · [inv].
"""

import json
import math
import re

import pytest

from bench import p426_panel as P
from bench.p426_verify import RefusalError
from bench.tests.s34_aa_panel import aa_world as W
from bench.tests.s34_aa_panel import aa_world_a8 as A8


def _mod():
    from bench import m76_aa_panel
    return m76_aa_panel


@pytest.fixture(scope="module")
def world8(tmp_path_factory):
    return A8.build_world8(tmp_path_factory.mktemp("a8"))


def export8(ww, monkeypatch, members=(A8.MEMBER,), **kw):
    monkeypatch.setattr(P, "a8_corpus", lambda *a, **k: ww.corpus)
    return _mod().aa_export(*ww.args(members, **kw))


@pytest.fixture
def exported(tmp_path, monkeypatch):
    ww = A8.build_world8(tmp_path)
    done = export8(ww, monkeypatch)
    return ww, done[A8.MEMBER]


# ---------------------------------------------------------------------------------------------------- F3: the export works
def test_an_a8_cross_seed_member_exports_and_freezes(exported):
    """[new] GLM F3: the A8 path (`AA-A8-x-s1s2`: legs x s1 / x s2 of `wave2.tg2.st4`) freezes: one judged item (the target),
    79 excluded as not both pass, FROZEN bound to B8-A8's bytes and to B8's, 1 item × 2 judges × 2 orders = 4 packets."""
    ww, doc = exported
    m = ww.out / A8.MEMBER
    assert doc["axis"] == "A8" and doc["ref_leg"].endswith(A8.REF_LEG) and doc["test_leg"].endswith(A8.TEST_LEG)
    assert doc["record"] == "st4/B8-A8.json"
    assert doc["b8_sha256"] == W.sha((ww.m76 / "st4" / "B8-A8.json").read_bytes())
    assert doc["base_b8_sha256"] == W.sha((ww.m76 / "st4" / "B8.json").read_bytes())
    assert [i["item"] for i in doc["items"]] == [ww.rid] and doc["counts"]["packet_files"] == 4
    assert doc["counts"]["excluded"] == {"not both pass": 79}
    assert len(list(m.rglob("p*.md"))) == 4 and not list(ww.out.glob(".*.partial"))


def test_an_a8_packet_shows_the_diffs_and_no_run_identity(exported):
    """[new] The packet is the V − X members' A8 packet: both final-tree diffs, the non-UTF-8 entry as shown, tool use."""
    ww, doc = exported
    text = "\n".join(p.read_text() for p in sorted((ww.out / A8.MEMBER / W.CLAUDE).glob("batch*/p*.md")))
    assert "{ 1 }" in text and "{ 2 }" in text and "data.bin (4 bytes)" in text and "Tool use" in text
    assert "{ 3 }" not in text and "{ 4 }" not in text                    # the V − X partners are never in an A/A packet


def test_the_a8_divergence_is_in_the_export_with_its_v_x_half(exported):
    """[new] divergence.json of an A8 member: one A/A record, the V − X records of both sessions (x vs v of the same session)."""
    ww, _ = exported
    d = json.loads((ww.out / A8.MEMBER / "divergence.json").read_text())
    assert [r["item"] for r in d["aa"]["items"]] == [ww.rid]
    assert sorted(r["session"] for r in d["vx"]["items"]) == ["s1", "s2"]
    assert d["counts"]["judged"] == 1 and d["vx"]["sessions"] == ["s1", "s2"]


# ---------------------------------------------------------------------------------------------------- F3 text: judge-visible body
def _levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _bodies(packet_text):
    """(Response A body, Response B body) of a packet file, as the judge reads them."""
    a = packet_text.split("## Response A", 1)[1]
    a, b = a.split("## Response B", 1)
    return a, b.split("Which response is better?", 1)[0]


def _judged_text(body):
    """The judged diff text of a response body as the packet shows it: the diff (fence content) plus the non-UTF-8 block with its
    heading and bullets; not the solution heading, the fence marker or the tool-use section (A7's judged text is the diff alone)."""
    diff = re.search(r"```diff\n(.*?)```\n", body, re.S).group(1)
    binary = re.search(r"(### Non-UTF-8 files[^\n]*\n\n(?:- [^\n]*\n)+)", body)
    return diff + (binary.group(1) if binary else "")


def test_a8_divergence_tokens_are_the_judge_visible_response_bodies(exported):
    """[repro] GLM F3 / spec v1.3 ('the divergence text is the judge-visible response body, binary entries as shown'): the token
    edit distance of the A8 pair = normalised Levenshtein over the word / symbol tokens of the two response bodies as the packet
    shows them (including the `### Non-UTF-8 files` heading and bullet the test side's `data.bin` has)."""
    ww, _ = exported
    pkt = sorted((ww.out / A8.MEMBER / W.CLAUDE).glob("batch*/p*.md"))[0]
    a, b = _bodies(pkt.read_text())
    assert "Non-UTF-8 files" in a + b
    ta, tb = re.findall(r"\w+|[^\w\s]", _judged_text(a)), re.findall(r"\w+|[^\w\s]", _judged_text(b))
    want = _levenshtein(ta, tb) / max(len(ta), len(tb))
    d = json.loads((ww.out / A8.MEMBER / "divergence.json").read_text())
    got = d["aa"]["items"][0]["token_edit_distance"]
    assert got == pytest.approx(want), f"{got} != {want} (the packet's bodies, {len(ta)} / {len(tb)} tokens)"


def test_a8_length_definition_counts_the_binary_entries(exported):
    """[inv] The packet length = diff characters + the binary entries' text: the frozen len_test is the one the V − X members use."""
    ww, doc = exported
    it = doc["items"][0]
    entry = ww.corpus.universe["items"][ww.rid]
    lib_diff = P._udiff("src/lib.rs", b"pub fn f() -> u8 { unimplemented!() }\n", A8.LIB[("x", "s2")])
    assert it["len_test"] == len(lib_diff) + len("data.bin (4 bytes)")
    assert it["len_ref"] == len(P._udiff("src/lib.rs", b"pub fn f() -> u8 { unimplemented!() }\n", A8.LIB[("x", "s1")]))
    assert entry["status"] == "valid"


# ---------------------------------------------------------------------------------------------------- P8: repo inputs
def test_a8_repo_inputs_resolve_against_the_given_repo_not_the_code_checkout(tmp_path, monkeypatch):
    """[repro] Sol P8: B8-A8's `repo_inputs` (the pinned draw) are verified against `--repo`. A fixture repository whose committed
    draw has other bytes than the code checkout's, and a B8-A8 recorded over THAT draw, exports."""
    ww = A8.build_world8(tmp_path, draw="stub")
    done = export8(ww, monkeypatch)
    assert done[A8.MEMBER]["counts"]["items"] == 1


def test_a8_a_changed_draw_in_the_given_repo_refuses(tmp_path, monkeypatch):
    """[repro] Sol P8: a draw of the given repository that changed after B8-A8 recorded it refuses. (The fixture's draw is the
    committed real one, so a candidate that checks the code checkout instead of `--repo` sees no change.)"""
    ww = A8.build_world8(tmp_path, draw="real")
    (ww.repo / "benchmark" / "m65" / "tg2_draw.json").write_text('{"stub": "changed"}\n')
    with pytest.raises(RefusalError):
        export8(ww, monkeypatch)
    assert not ww.out.exists() or not any(ww.out.iterdir())


# ---------------------------------------------------------------------------------------------------- A8 sources are bound
def test_a8_a_changed_final_tree_object_refuses(tmp_path, monkeypatch):
    """[new] An A8 evidence object that is not what its name says (the final tree changed on the evidence ref) refuses."""
    ww = A8.build_world8(tmp_path)
    key = next(k for k in ww.blobs if k.endswith(W.sha(A8.LIB[("x", "s2")])))
    blobs = dict(ww.blobs, **{key: b"pub fn f() -> u8 { 9 }\n"})
    ww.evidence = W.evidence_commit(ww.repo, blobs)
    with pytest.raises(RefusalError):
        export8(ww, monkeypatch)


def test_a8_a_leg_that_is_not_the_attempt_b8_a8_accepted_refuses(tmp_path, monkeypatch):
    """[new] AC1: a B8-A8 whose accepted attempt for x s2 is another attempt than the leg of the table refuses."""
    ww = A8.build_world8(tmp_path)
    path = ww.m76 / "st4" / "B8-A8.json"
    doc = json.loads(path.read_text())
    next(p for p in doc["pairs"] if p["pair"] == "s2")["attempts"]["x"] = "tg2-m76-st4-x-s2.a2"
    path.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")
    ww.commit("B8-A8 names another attempt")
    with pytest.raises(RefusalError):
        export8(ww, monkeypatch)


def test_a8_the_member_table_is_not_exported_for_other_legs(tmp_path, monkeypatch):
    """[inv] An unknown member name refuses, nothing written."""
    ww = A8.build_world8(tmp_path)
    with pytest.raises(RefusalError):
        export8(ww, monkeypatch, members=("AA-A8-n16-s1s2",))
    assert not ww.out.exists() or not any(ww.out.iterdir())
