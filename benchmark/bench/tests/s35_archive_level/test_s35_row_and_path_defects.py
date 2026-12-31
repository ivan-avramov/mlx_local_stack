"""C425 change-review defects P9 (hook rows that do not split into exactly four single-space fields) and P10 (paths with
whitespace / control / non-ASCII characters), each with a control that the same world admits a clean line."""
import pytest

from bench.tests.s35_archive_level.world import ZERO

DEST = "refs/archive/rw/x"
EM = " "   # a Unicode space: str.split() splits on it, git's protocol never does


def _row(local_ref, sha, remote_ref, remote_sha=ZERO, sep=" "):
    return sep.join([local_ref, sha, remote_ref, remote_sha])


# ------------------------------------------------------------------ P9
@pytest.mark.parametrize("variant", ["unicode-space-in-remote-ref", "double-space", "tab-separated",
                                     "trailing-space", "leading-space", "five-fields"])
def test_p9_an_archive_row_that_is_not_exactly_four_single_space_fields_is_refused_never_skipped(world, variant):
    sha = world.assert_control()
    row = {
        "unicode-space-in-remote-ref": _row("refs/heads/b1", sha, f"{DEST}{EM}y"),
        "double-space": f"refs/heads/b1  {sha} {DEST} {ZERO}",
        "tab-separated": _row("refs/heads/b1", sha, DEST, sep="\t"),
        "trailing-space": _row("refs/heads/b1", sha, DEST) + " ",
        "leading-space": " " + _row("refs/heads/b1", sha, DEST),
        "five-fields": _row("refs/heads/b1", sha, DEST) + " extra",
    }[variant]
    res = world.run_hook([row])
    res.refused()
    assert not any(l.startswith("level: archive") for l in res.lines), res.err
    assert "refs/archive/" in res.err, f"the refusal must name the row's archive ref:\n{res.err}"


def test_p9_a_well_formed_row_is_still_admitted_in_the_same_world(world):
    sha = world.clean_tip()
    world.run_hook([_row("refs/heads/ctl", sha, "refs/archive/ctl/ctl")]).admitted("refs/archive/ctl/ctl", sha)


def test_p9_a_unicode_space_inside_the_local_ref_is_still_four_ascii_space_fields_and_gets_the_full_checks(world):
    """git's protocol splits on single ASCII spaces: this row is well formed, so a clean tip is admitted (not skipped)."""
    sha = world.assert_control()
    world.run_hook([_row(f"refs/heads/b{EM}1", sha, DEST)]).admitted(DEST, sha)


def test_p9_the_same_row_with_a_pii_tip_is_refused_for_pii(world):
    from bench.tests.s35_archive_level.world import HOME_PATH
    world.assert_control()
    bad = world.branch_from_main("leaky", "leaky: add", {"leak.txt": HOME_PATH + "\n"})
    res = world.run_hook([_row(f"refs/heads/b{EM}1", bad, DEST)])
    res.refused(DEST)
    assert "pii" in res.err.lower(), res.err


def test_p9_a_malformed_row_not_naming_the_archive_namespace_is_still_skipped_as_today(world):
    docs = world.branch_from_main("docs9", "docs9: docs", {"docs/d9.md": "d\n"})
    res = world.run_hook([f"refs/heads/d{EM}9 {docs} refs/heads/docs9 {ZERO}"])
    assert res.rc == 0 and res.err.strip() == "", res.err


# ------------------------------------------------------------------ P10
@pytest.mark.parametrize("path", [
    "my file.txt",            # inner space (git does not quote it)
    "trailing.txt ",          # trailing space
    " leading.txt",           # leading space
    "dir name/x.txt",         # space in a directory
    "a\x01b.txt",             # control character
    "del\x7f.txt",            # DEL
    "café.txt",          # non-ASCII
    "em space.txt",      # Unicode whitespace
], ids=["inner-space", "trailing-space", "leading-space", "dir-space", "control", "del", "non-ascii", "unicode-space"])
def test_p10_a_path_with_whitespace_control_or_non_ascii_characters_is_refused(world, path):
    world.assert_control()
    sha = world.branch_from_main("odd", "odd: add a path", {path: "x\n"})
    world.archive(sha, DEST).refused(DEST)


def test_p10_the_unquoted_cases_really_are_unquoted_by_git(world):
    """Instrument check: the whitespace paths above are the ones git does NOT quote, so only the new rule can catch them."""
    for path in ("my file.txt", "trailing.txt ", " leading.txt"):
        sha = world.branch_from_main("odd", "odd", {path: "x\n"})
        shown = world.git("-c", "core.quotePath=true", "diff-tree", "-r", "--root", "--no-commit-id", "--name-only", sha)
        assert not shown.startswith('"'), (path, shown)


def test_p10_a_whitespace_path_in_an_older_commit_is_refused(world):
    world.assert_control()
    c1 = world.branch_from_main("chain", "add", {"my file.txt": "x\n"})
    c2 = world.commit("plain", {"b.txt": "b\n"}, parents=[c1], branch="chain")
    world.archive(c2, DEST).refused(DEST)


def test_p10_plain_ascii_paths_with_dashes_dots_and_dirs_are_admitted(world):
    sha = world.branch_from_main("ok", "ok: plain paths", {"docs/a-b_c.v1/x.md": "x\n", "benchmark/bench/p.py": "y = 1\n"})
    world.archive(sha, DEST).admitted(DEST, sha)
