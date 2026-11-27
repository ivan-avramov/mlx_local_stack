"""S30-P10 acceptance 3 and 4 (spec v1.1): WHICH source literals are exempt, and that the recorded fact is the committed `HEAD` tree.

Classes: [FIX] reproduces the fixed failure; [INV] preserves an invariant; [NEW] new behaviour.
Every test drives the public entry points of every `main`-bound site (`s30d_support.SITES`) against a temp git `main` checkout whose
HEAD and working tree are set up by the test. Where a scenario must REFUSE, a control in the same test shows that the very same
checkout, with the source corrected and committed, DOES exempt (so a blanket refusal cannot satisfy the test).

ASSUMPTIONS (spec silent / mechanism free): the exempt set is read from the `main_root` argument's git HEAD (never cwd, never
`Scrub.repo`); an extraction error is not an exception to the caller: the record is judged as today (`HarvestError`, mDNS refusal
once per match); a linked worktree's HEAD is its own."""
from __future__ import annotations

import pytest

from bench.tests.s30d_frozen import s30d_support as S
from bench.tests.s30d_frozen.s30d_support import LIST_PATH, VEC, assert_published, assert_refused

SITES = pytest.mark.parametrize("site", S.SITES, ids=S.SITE_IDS)
PAYLOAD = S.jdump(S.doc_with(VEC))
NOTE = f"# {S.MARKER}"


def refuses_then_exempts_after(site, tmp, repo, fixed_source, *, path=LIST_PATH):
    """The vector refuses now; after `fixed_source` is committed at `path` the same checkout exempts it."""
    assert_refused(site.run(tmp, repo, PAYLOAD, "before"), mdns=1)
    repo.write(path, fixed_source)
    repo.commit("fix")
    assert_published(site, repo, site.run(tmp, repo, PAYLOAD, "after"), PAYLOAD)


# ------------------------------------------------------------------------------------------------ acceptance 3: which literals
OUT_OF_LIST = ["benchmark/bench/other_vectors.py", "benchmark/bench/tests/tg2_testable.py", "tg2_testable.py",
               "benchmark/bench/sub/tg2_testable.py", "benchmark/results/vectors.py", "benchmark/bench/tg2_testable_copy.py",
               "benchmark/bench/piicheck.py"]


@SITES
@pytest.mark.parametrize("path", OUT_OF_LIST)
def test_3_a_marked_literal_in_a_file_outside_the_closed_list_does_not_exempt(tmp_path, site, path):
    """[NEW] the closed list is code, not a pattern: the vector marked in any other file (a copy included) exempts nothing."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    repo.write(path, S.vectors_source(marked=(VEC,)))
    repo.commit("elsewhere")
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(S.CTRL, VEC)))


@SITES
def test_3_a_marked_literal_in_the_list_file_of_a_non_python_extension_does_not_exempt(tmp_path, site):
    """[NEW] only the closed list's path: a same-stem sibling (`.txt`) with the literal marked is not on the list."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    repo.write(LIST_PATH.replace(".py", ".txt"), S.vectors_source(marked=(VEC,)))
    repo.commit("sibling")
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(S.CTRL, VEC)))


@SITES
def test_3_a_literal_on_an_unmarked_line_does_not_exempt(tmp_path, site):
    """[NEW] the marker authorises its own physical line only."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,), unmarked=(VEC,)))
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(S.CTRL, VEC)))


@SITES
@pytest.mark.parametrize("layout", ["marker_line_above", "marker_line_below", "marker_on_another_statement", "marker_on_next_literal_line"])
def test_3_a_marker_on_a_neighbouring_line_does_not_exempt(tmp_path, site, layout):
    """[NEW] the physical line of the CONSTANT must carry the comment: above / below / another statement's line is not it."""
    v = repr(VEC)
    src = {"marker_line_above": f"{NOTE}\nLOCAL_WORD_COMMANDS = ({v},)\n",
           "marker_line_below": f"LOCAL_WORD_COMMANDS = ({v},)\n{NOTE}\n",
           "marker_on_another_statement": f"LOCAL_WORD_COMMANDS = ({v},)\nOTHER = 1  {NOTE}\n",
           "marker_on_next_literal_line": f"LOCAL_WORD_COMMANDS = (\n    {v},\n    'x',  {NOTE}\n)\n"}[layout]
    repo = S.make_repo(tmp_path, src)
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(VEC,)))


@SITES
def test_3_a_marker_inside_a_string_does_not_exempt(tmp_path, site):
    """[NEW] the marker must be a COMMENT token: the same physical line with the marker only inside a string exempts nothing."""
    src = f"LOCAL_WORD_COMMANDS = ({VEC!r}, 'note {NOTE}')\n"
    repo = S.make_repo(tmp_path, src)
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(VEC,)))


@SITES
@pytest.mark.parametrize("layout", ["marker_string_on_previous_line", "marker_in_docstring", "marker_in_triple_quoted_text"])
def test_3_a_marker_text_elsewhere_in_a_string_does_not_exempt(tmp_path, site, layout):
    v = repr(VEC)
    src = {"marker_string_on_previous_line": f"NOTE = '{S.MARKER}'\nLOCAL_WORD_COMMANDS = ({v},)\n",
           "marker_in_docstring": f'"""vectors; {S.MARKER}"""\nLOCAL_WORD_COMMANDS = ({v},)\n',
           "marker_in_triple_quoted_text": f'DOC = """\n{S.MARKER}\n"""\nLOCAL_WORD_COMMANDS = ({v},)\n'}[layout]
    repo = S.make_repo(tmp_path, src)
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(VEC,)))


@SITES
def test_3_vector_text_inside_a_comment_is_not_a_literal(tmp_path, site):
    """[NEW] a comment that merely CONTAINS the vector text and the marker defines no string constant."""
    repo = S.make_repo(tmp_path, f"X = 1  # {VEC} {S.MARKER}\nLOCAL_WORD_COMMANDS = ('cat exercism.log',)  {NOTE}\n")
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(VEC,)))


@SITES
def test_3_a_marker_in_a_string_with_a_hash_before_it_is_still_not_a_comment(tmp_path, site):
    """[NEW] tokenisation, not text search: `#` and the marker inside strings never make a comment."""
    src = f"LOCAL_WORD_COMMANDS = ({VEC!r}, 'a # b', 'c # {S.MARKER}')\n"
    repo = S.make_repo(tmp_path, src)
    refuses_then_exempts_after(site, tmp_path, repo, S.vectors_source(marked=(VEC,)))


@SITES
@pytest.mark.parametrize("comment", [f"#{S.MARKER}", f"#   {S.MARKER}   ", f"# noqa: X1 {S.MARKER} (reviewed)", f"# {S.MARKER}"])
def test_3_every_comment_containing_the_marker_authorises_its_line(tmp_path, site, comment):
    """[NEW] "a comment token containing `allow-pii-pattern`" — whatever else the comment says."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(VEC,), comment=comment))
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "t1"), PAYLOAD)


@SITES
def test_3_a_hash_inside_an_earlier_string_does_not_hide_the_real_comment(tmp_path, site):
    """[NEW] tokenisation: `'a # b'` earlier on the line, the real marker comment at its end."""
    src = f"LOCAL_WORD_COMMANDS = ('a # b', {VEC!r})  {NOTE}\n"
    repo = S.make_repo(tmp_path, src)
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "t1"), PAYLOAD)


@SITES
def test_3_the_literal_is_the_evaluated_value_not_the_source_text(tmp_path, site):
    """[NEW] "evaluated values of the string constants": an escaped spelling and an implicit concatenation exempt the same vector."""
    for i, spelled in enumerate(('"ls exercism\\x2elocal"', '"ls " "' + S.mdns("exercism") + '"', "'ls exercism\\u002elocal'")):
        repo = S.make_repo(tmp_path, f"LOCAL_WORD_COMMANDS = ({spelled},)  {NOTE}\n", name=f"main{i}")
        assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, f"t{i}"), PAYLOAD)


@SITES
def test_3_all_literals_of_one_marked_line_are_exempt(tmp_path, site):
    """[INV] as the real source line does: three literals, one marker."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL, "cat exercism.log", VEC, S.VEC2)))
    for i, v in enumerate((VEC, S.VEC2)):
        payload = S.jdump(S.doc_with(v))
        assert_published(site, repo, site.run(tmp_path, repo, payload, f"t{i}"), payload)


@SITES
def test_3_an_unmarked_neighbour_of_a_marked_literal_is_not_exempt(tmp_path, site):
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(VEC,), unmarked=(S.VEC2,)))
    ok = S.jdump(S.doc_with(VEC))
    assert_published(site, repo, site.run(tmp_path, repo, ok, "ok"), ok)
    assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(S.VEC2)), "bad"), mdns=1)


# ------------------------------------------------------------------------------------------------ acceptance 4: HEAD only
@SITES
def test_4_a_marked_literal_added_in_the_working_tree_but_not_committed_does_not_exempt(tmp_path, site):
    """[NEW]"""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))             # edited, NOT committed
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("now committed")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


@SITES
def test_4_a_marked_literal_staged_but_not_committed_does_not_exempt(tmp_path, site):
    """[NEW] the index is not HEAD."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))
    repo.git("add", LIST_PATH)
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("now committed")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


@SITES
def test_4_a_marker_added_to_an_existing_literal_in_the_working_tree_does_not_exempt(tmp_path, site):
    """[INV] (passes on the baseline; guards the implementation) HEAD has the literal UNMARKED; the working tree marks it (a
    self-service exemption) — not exempt."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,), unmarked=(VEC,)))
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "t1"), mdns=1)


@SITES
def test_4_a_new_untracked_list_file_does_not_exempt(tmp_path, site):
    """[NEW] a source absent at HEAD (untracked in the working tree) fails closed."""
    repo = Repo_without_list(tmp_path)
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("add the source")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


def Repo_without_list(tmp):
    r = S.Repo(tmp / "main")
    r.write("README.md", "x\n")
    r.commit("init")
    return r


@SITES
def test_4_head_is_authoritative_when_the_working_tree_unmarks_the_literal(tmp_path, site):
    """[NEW] recorded fact = the committed tree: an uncommitted edit that removes the literal / marker / file changes nothing."""
    repo = S.make_repo(tmp_path)
    for i, tree in enumerate((S.vectors_source(marked=(S.CTRL,), unmarked=(VEC,)), "LOCAL_WORD_COMMANDS = ()\n", None)):
        if tree is None:
            (repo.path / LIST_PATH).unlink()
        else:
            repo.write(LIST_PATH, tree)
        assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, f"t{i}"), PAYLOAD)


@SITES
def test_4_the_exempt_set_is_recomputed_for_every_harvest(tmp_path, site):
    """[NEW] never cached across runs (same process): grant -> revoke -> grant, each through a new commit."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "a"), mdns=1)
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))
    repo.commit("grant")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "b"), PAYLOAD)
    repo.write(LIST_PATH, S.vectors_source(marked=(S.CTRL,)))
    repo.commit("revoke")
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "c"), mdns=1)
    repo.write(LIST_PATH, S.vectors_source(marked=(VEC,)))
    repo.commit("grant again")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "d"), PAYLOAD)


@SITES
def test_4_two_checkouts_in_one_process_are_judged_by_their_own_head(tmp_path, site):
    """[NEW] no state shared between main roots."""
    yes = S.make_repo(tmp_path, name="yes")
    no = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)), name="no")
    for i, (repo, ok) in enumerate(((yes, True), (no, False), (yes, True), (no, False))):
        r = site.run(tmp_path, repo, PAYLOAD, f"t{i}")
        assert_published(site, repo, r, PAYLOAD) if ok else assert_refused(r, mdns=1)


# ------------------------------------------------------------------------------------------------ acceptance 4: fail closed
BROKEN = {
    "syntax_error": "LOCAL_WORD_COMMANDS = (\n" + repr(VEC) + ",  " + NOTE + "\n",           # unclosed tuple
    "invalid_python": "def (:\n" + repr(VEC) + f"  {NOTE}\n",
    "nul_byte": "X = 1\x00\n" + f"Y = ({VEC!r},)  {NOTE}\n",
    "empty_file": "",
    "no_literals": f"X = 1  {NOTE}\n",
}


@SITES
@pytest.mark.parametrize("kind", sorted(BROKEN))
def test_4_an_unparseable_or_empty_source_at_head_fails_closed(tmp_path, site, kind):
    """[NEW] extraction error -> no exemption (the record is judged as today); fixed and committed -> exempt."""
    repo = S.make_repo(tmp_path, BROKEN[kind])
    repo.write(LIST_PATH, S.vectors_source(marked=(VEC,)))                      # a VALID working tree does not rescue a broken HEAD
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("fix")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


@SITES
def test_4_a_source_that_is_not_utf8_fails_closed(tmp_path, site):
    """[NEW] undecodable bytes at HEAD: no exemption, and a refusal (never a crash)."""
    bad = f"X = ({VEC!r},)  {NOTE}\n".encode() + b"# \xff\xfe\n"
    repo = S.make_repo(tmp_path, bad)
    repo.write(LIST_PATH, S.vectors_source(marked=(VEC,)))
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("fix")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


@SITES
def test_4_a_main_root_that_is_not_a_git_checkout_fails_closed(tmp_path, site):
    """[INV] (passes on the baseline; guards the implementation) no HEAD: no exemption, however valid the files on disk are."""
    plain = S.Repo(tmp_path / "plain", init=False)
    plain.write(LIST_PATH, S.vectors_source())
    assert_refused(site.run(tmp_path, plain, PAYLOAD, "t1"), mdns=1)


@SITES
def test_4_a_repository_without_a_commit_fails_closed(tmp_path, site):
    """[NEW] unborn HEAD (everything staged, nothing committed)."""
    repo = S.Repo(tmp_path / "unborn")
    repo.write(LIST_PATH, S.vectors_source())
    repo.git("add", "-A")
    assert_refused(site.run(tmp_path, repo, PAYLOAD, "before"), mdns=1)
    repo.commit("first")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "after"), PAYLOAD)


@SITES
def test_4_the_checkout_is_named_by_main_root_not_by_the_cwd(tmp_path, site, monkeypatch):
    """[NEW] a cwd inside ANOTHER repository whose HEAD holds the vector exempts nothing; a non-git cwd does not break a good checkout."""
    mine = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)), name="mine")
    other = S.make_repo(tmp_path, name="other")                               # HEAD carries the marked vector
    monkeypatch.chdir(other.path)
    assert_refused(site.run(tmp_path, mine, PAYLOAD, "a"), mdns=1)
    good = S.make_repo(tmp_path, name="good")
    plain = tmp_path / "plain-cwd"
    plain.mkdir()
    monkeypatch.chdir(plain)
    assert_published(site, good, site.run(tmp_path, good, PAYLOAD, "b"), PAYLOAD)


@SITES
def test_4_the_scrub_repo_does_not_name_the_checkout(tmp_path, site, monkeypatch):
    """[INV] (passes on the baseline; guards the implementation) the harvest's `main` checkout is `main_root`: another repo named by `Scrub.repo` (a path-token field) exempts nothing."""
    import dataclasses
    mine = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)), name="mine")
    other = S.make_repo(tmp_path, name="other")                               # HEAD carries the marked vector
    orig = S.scrub_for
    monkeypatch.setattr(S, "scrub_for",
                        lambda tmp, repo, emails=(), secrets=None: dataclasses.replace(orig(tmp, repo, emails, secrets), repo=other.path))
    assert_refused(site.run(tmp_path, mine, PAYLOAD, "a"), mdns=1)


@SITES
def test_4_a_linked_worktree_is_judged_by_its_own_head(tmp_path, site):
    """[NEW] (assumption) the harvest runs in a worktree of the stack repository: the HEAD of THAT checkout is the fact."""
    base = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)), name="base")
    wt = tmp_path / "wt"
    base.git("worktree", "add", "-q", "-b", "arm", str(wt))
    wtr = S.Repo(wt, init=False)
    assert_refused(site.run(tmp_path, wtr, PAYLOAD, "a"), mdns=1)
    wtr.write(LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC)))
    wtr.commit("in the worktree")
    assert_published(site, wtr, site.run(tmp_path, wtr, PAYLOAD, "b"), PAYLOAD)
    assert_refused(site.run(tmp_path, base, PAYLOAD, "c"), mdns=1)              # the base checkout's HEAD is unchanged


@SITES
def test_4_a_main_root_path_with_a_space_works(tmp_path, site):
    """[NEW] boundary: no shell word-splitting of the checkout path."""
    repo = S.make_repo(tmp_path, name="main with space")
    assert_published(site, repo, site.run(tmp_path, repo, PAYLOAD, "t1"), PAYLOAD)
