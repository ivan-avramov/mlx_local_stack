"""S30-P10 fix round: high multiplicity, f-string fragments, multi-line constants.

Classes: [FIX] reproduces the fixed failure (quadratic containment check); [INV] preserves an invariant; [NEW] new behaviour.
Every test drives the public entry points of the `main`-bound sites (`s30d_support`) against a temp git `main` checkout with the
vector source committed at HEAD (frozen tests unchanged)."""
from __future__ import annotations

import time

import pytest

from bench.tests.s30d_frozen import s30d_support as S
from bench.tests.s30d_frozen.s30d_support import LIST_PATH, VEC, assert_published, assert_refused

TEXT = pytest.mark.parametrize("site", S.TEXT_SITES, ids=S.TEXT_SITE_IDS)
SITES = pytest.mark.parametrize("site", S.SITES, ids=S.SITE_IDS)
NOTE = f"# {S.MARKER}"
N = 100_000
BOUND_S = 10.0                                                # generous: linear work is well under a second; quadratic is minutes


def timed(site, tmp, repo, payload, tag):
    t0 = time.perf_counter()
    r = site.run(tmp, repo, payload, tag)
    return r, time.perf_counter() - t0


# ------------------------------------------------------------------------------------------------ multiplicity
SHAPES = {
    "one_per_line": lambda n: (VEC + "\n") * n,
    "all_on_one_line": lambda n: " | ".join([VEC] * n) + "\n",
    "json_list": lambda n: '{"commands": [' + ", ".join(['"' + VEC + '"'] * n) + "]}\n",
}


@TEXT
@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_fix_a_record_with_100k_exempt_occurrences_publishes_within_the_bound(tmp_path, site, shape):
    """[FIX] Sol P2: the containment check was quadratic in the number of vector occurrences."""
    repo = S.make_repo(tmp_path)
    payload = SHAPES[shape](N).encode()
    assert payload.count(VEC.encode()) == N
    r, took = timed(site, tmp_path, repo, payload, "t1")
    assert_published(site, repo, r, payload)
    assert took < BOUND_S, f"{took:.1f}s"


@TEXT
@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_fix_the_same_record_with_one_stray_name_refuses_exactly_once(tmp_path, site, shape):
    """[FIX] the stray name among 100k exempt occurrences (at the start, middle and end) is the one refusal, within the bound."""
    repo = S.make_repo(tmp_path)
    base = SHAPES[shape](N)
    for i, pos in enumerate((0, len(base) // 2, len(base))):
        payload = (base[:pos] + " " + S.STRAY + " " + base[pos:]).encode()
        r, took = timed(site, tmp_path, repo, payload, f"t{i}")
        assert_refused(r, mdns=1)
        assert took < BOUND_S, f"{took:.1f}s"


@TEXT
def test_fix_many_distinct_exempt_literals_are_linear_too(tmp_path, site):
    """[FIX] multiplicity of DISTINCT marked literals (not only of occurrences): 300 literals, each occurring many times."""
    vecs = ["cat " + S.mdns(f"vhost{i:03d}") for i in range(300)]
    repo = S.make_repo(tmp_path, S.vectors_source(marked=tuple(vecs)))
    payload = ("\n".join(vecs) + "\n").encode() * 300
    r, took = timed(site, tmp_path, repo, payload, "t1")
    assert_published(site, repo, r, payload)
    assert took < BOUND_S, f"{took:.1f}s"


# ------------------------------------------------------------------------------------------------ f-strings
FSTRING_SOURCES = {
    "fragment_with_the_vector_text": f'LOCAL_WORD_COMMANDS = (f"{VEC} {{x}}",)  {NOTE}\n',
    "fragment_before_a_field": f'LOCAL_WORD_COMMANDS = (f"{VEC}{{x}}",)  {NOTE}\n',
    "name_inside_a_replacement_field": f'LOCAL_WORD_COMMANDS = (f"ls {{\'{S.STRAY}\'}}",)  {NOTE}\n',
    "name_in_a_format_spec_fragment": f'LOCAL_WORD_COMMANDS = (f"{{x:{S.STRAY}}}",)  {NOTE}\n',
}


@SITES
@pytest.mark.parametrize("case", sorted(FSTRING_SOURCES))
def test_fix_a_marked_fstring_exempts_nothing_from_the_fstring(tmp_path, site, case):
    """[NEW] only evaluated plain string constants are literals: no part of an f-string on a marked line is one. The payloads are the
    fragment text, the bare name, and the evaluated-looking command; each refuses once. A plain marked constant on the same line is
    still exempt (the control, in the same checkout)."""
    repo = S.make_repo(tmp_path, FSTRING_SOURCES[case] + f"OTHER = ({S.VEC2!r},)  {NOTE}\n")
    for i, text in enumerate((VEC + " ", VEC, S.STRAY, "ls " + S.STRAY)):
        payload = S.jdump(S.doc_with(text, extra={"k": "v"}))
        assert_refused(site.run(tmp_path, repo, payload, f"bad{i}"), mdns=1)
    ok = S.jdump(S.doc_with(S.VEC2))                                          # the plain marked constant elsewhere still exempts
    assert_published(site, repo, site.run(tmp_path, repo, ok, "ok"), ok)


@SITES
def test_fix_an_fstring_does_not_shadow_a_plain_marked_constant_on_the_same_line(tmp_path, site):
    """[INV] the f-string exclusion does not drop its neighbours: `("plain", f"...")` on one marked line, plain still exempt."""
    src = f'LOCAL_WORD_COMMANDS = ({VEC!r}, f"cat {{x}} {S.STRAY}")  {NOTE}\n'
    repo = S.make_repo(tmp_path, src)
    ok = S.jdump(S.doc_with(VEC))
    assert_published(site, repo, site.run(tmp_path, repo, ok, "ok"), ok)
    assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with("cat  " + S.STRAY)), "bad"), mdns=1)


# ------------------------------------------------------------------------------------------------ multi-line constants
MULTILINE_SOURCES = {
    "triple_quoted_comment_on_last_line": f'LOCAL_WORD_COMMANDS = ("""{VEC}\nrest""",)  {NOTE}\n',
    "triple_quoted_comment_on_first_line": f'LOCAL_WORD_COMMANDS = (  {NOTE}\n"""{VEC}\nrest""",)\n',
    "triple_quoted_comment_on_every_line": f'LOCAL_WORD_COMMANDS = (  {NOTE}\n"""{VEC}  \nrest""",  {NOTE}\n)\n',
    "implicit_concatenation_across_lines": f'LOCAL_WORD_COMMANDS = ("ls "  {NOTE}\n"{S.STRAY}")  {NOTE}\n',
    "backslash_continued_string": f'LOCAL_WORD_COMMANDS = ("ls \\\n{S.STRAY}")  {NOTE}\n',
}
MULTILINE_VALUES = {
    "triple_quoted_comment_on_last_line": (VEC + "\nrest", VEC),
    "triple_quoted_comment_on_first_line": (VEC + "\nrest", VEC),
    "triple_quoted_comment_on_every_line": (VEC + "  \nrest", VEC),
    "implicit_concatenation_across_lines": (VEC,),
    "backslash_continued_string": (VEC,),
}


@SITES
@pytest.mark.parametrize("case", sorted(MULTILINE_SOURCES))
def test_fix_a_marked_multiline_constant_exempts_nothing(tmp_path, site, case):
    """[NEW] single-line constants only: neither the constant's value (JSON-escaped, newline and all) nor the vector text inside it is
    exempt, however many of its lines carry the marker. The same checkout with the vector marked on ONE line then exempts it."""
    repo = S.make_repo(tmp_path, MULTILINE_SOURCES[case])
    for i, value in enumerate(MULTILINE_VALUES[case]):
        assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(value)), f"bad{i}"), mdns=1)
    repo.write(LIST_PATH, S.vectors_source(marked=(VEC,)))
    repo.commit("single line")
    ok = S.jdump(S.doc_with(VEC))
    assert_published(site, repo, site.run(tmp_path, repo, ok, "ok"), ok)
