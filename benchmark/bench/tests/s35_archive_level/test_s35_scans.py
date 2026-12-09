"""C425 scope 6 — the scans of the commits an archive ref exposes (PII blocking, identities, binary / quoted / merge, naming warnings)."""
import pytest

from bench.tests.s35_archive_level.world import (FLAT_PATH, HOME_PATH, KNOWN_A, KNOWN_C, NAMING_TEXT, STRANGER, TOKEN)

DEST = "refs/archive/scan/x"


def _tip(world, msg, files, name="t", **kw):
    return world.branch_from_main(name, msg, files, **kw)


# ------------------------------------------------------------------ PII in the patch
@pytest.mark.parametrize("text", [HOME_PATH, FLAT_PATH, TOKEN, "see " + HOME_PATH + " now"], ids=["home", "flat", "token", "inline"])
def test_pii_in_an_added_line_blocks(world, text):
    world.assert_control()
    sha = _tip(world, "add a file", {"data.txt": f"first\n{text}\nlast\n"})
    res = world.archive(sha, DEST)
    res.refused(DEST)
    assert "pii" in res.err.lower(), res.err


def test_a_placeholder_user_is_not_pii(world):
    sha = _tip(world, "add a file", {"data.txt": "/" + "Users" + "/user/run.py\n"})
    world.archive(sha, DEST).admitted(DEST, sha)


def test_pii_in_an_earlier_commit_blocks_even_when_a_later_commit_removes_it(world):
    world.assert_control()
    c1 = _tip(world, "add", {"data.txt": HOME_PATH + "\n"}, name="chain")
    c2 = world.commit("remove", {"data.txt": "clean\n"}, parents=[c1], branch="chain")
    world.archive(c2, DEST).refused(DEST)


def test_pii_in_the_middle_commit_of_three_blocks(world):
    world.assert_control()
    c1 = _tip(world, "one", {"a.txt": "a\n"}, name="chain")
    c2 = world.commit("two", {"b.txt": TOKEN + "\n"}, parents=[c1], branch="chain")
    c3 = world.commit("three", {"c.txt": "c\n"}, parents=[c2], branch="chain")
    world.archive(c3, DEST).refused(DEST)


# ------------------------------------------------------------------ PII in the message (the same per-line rule)
@pytest.mark.parametrize("msg", [
    "fix: ran in " + HOME_PATH,
    "fix: harmless subject\n\nbody line one\nbody with " + TOKEN + "\nlast line",
    "fix: harmless subject\n\n" + FLAT_PATH,
], ids=["subject", "body-token", "body-flat"])
def test_pii_in_a_commit_message_blocks(world, msg):
    world.assert_control()
    sha = _tip(world, msg, {"data.txt": "clean\n"})
    res = world.archive(sha, DEST)
    res.refused(DEST)
    assert "pii" in res.err.lower(), res.err


def test_pii_in_the_message_of_an_older_commit_blocks(world):
    world.assert_control()
    c1 = _tip(world, "old " + HOME_PATH, {"a.txt": "a\n"}, name="chain")
    c2 = world.commit("clean", {"b.txt": "b\n"}, parents=[c1], branch="chain")
    world.archive(c2, DEST).refused(DEST)


# ------------------------------------------------------------------ binary, quoted, merge
def test_a_binary_file_added_blocks_even_when_it_carries_pii_bytes(world):
    world.assert_control()
    sha = _tip(world, "add binary", {"blob.bin": b"\x00\x01\x02" + HOME_PATH.encode() + b"\x00"})
    world.archive(sha, DEST).refused(DEST)


def test_a_binary_file_added_without_pii_blocks(world):
    world.assert_control()
    sha = _tip(world, "add binary", {"blob.bin": b"\x00\x01\x02\x03\xff"})
    world.archive(sha, DEST).refused(DEST)


def test_a_binary_file_modified_in_a_later_commit_blocks(world):
    world.assert_control()
    c1 = _tip(world, "add binary", {"blob.bin": b"\x00\x01"}, name="chain")
    c2 = world.commit("modify", {"blob.bin": b"\x00\x02"}, parents=[c1], branch="chain")
    world.archive(c1, DEST).refused(DEST)
    world.archive(c2, DEST).refused(DEST)


def test_a_path_git_would_quote_blocks(world):
    world.assert_control()
    sha = _tip(world, "add a non-ascii path", {"café.txt": "x\n"})
    world.archive(sha, DEST).refused(DEST)


def test_a_quoted_path_in_an_older_commit_blocks(world):
    world.assert_control()
    c1 = _tip(world, "add", {"café.txt": "x\n"}, name="chain")
    c2 = world.commit("plain", {"b.txt": "b\n"}, parents=[c1], branch="chain")
    world.archive(c2, DEST).refused(DEST)


def test_a_merge_commit_blocks(world):
    world.assert_control()
    a = _tip(world, "a", {"a.txt": "a\n"}, name="ma")
    b = _tip(world, "b", {"b.txt": "b\n"}, name="mb")
    merge = world.commit("merge", {"a.txt": "a\n", "b.txt": "b\n"}, parents=[a, b], branch="mm")
    world.archive(merge, DEST).refused(DEST)


def test_a_merge_below_the_tip_blocks(world):
    world.assert_control()
    a = _tip(world, "a", {"a.txt": "a\n"}, name="ma")
    b = _tip(world, "b", {"b.txt": "b\n"}, name="mb")
    merge = world.commit("merge", {"a.txt": "a\n", "b.txt": "b\n"}, parents=[a, b], branch="mm")
    top = world.commit("top", {"t.txt": "t\n"}, parents=[merge], branch="mm")
    world.archive(top, DEST).refused(DEST)


# ------------------------------------------------------------------ identities
def test_an_unknown_author_email_blocks(world):
    world.assert_control()
    sha = _tip(world, "by a stranger", {"a.txt": "a\n"}, author=STRANGER, committer=KNOWN_A)
    world.archive(sha, DEST).refused(DEST)


def test_an_unknown_committer_email_blocks(world):
    world.assert_control()
    sha = _tip(world, "committed by a stranger", {"a.txt": "a\n"}, author=KNOWN_A, committer=STRANGER)
    world.archive(sha, DEST).refused(DEST)


def test_an_unknown_email_in_an_older_commit_blocks(world):
    world.assert_control()
    c1 = _tip(world, "stranger", {"a.txt": "a\n"}, name="chain", author=STRANGER)
    c2 = world.commit("known", {"b.txt": "b\n"}, parents=[c1], branch="chain", author=KNOWN_A)
    world.archive(c2, DEST).refused(DEST)


def test_both_identities_of_mains_history_are_known(world):
    sha = _tip(world, "c", {"a.txt": "a\n"}, author=KNOWN_C, committer=KNOWN_A)
    world.archive(sha, DEST).admitted(DEST, sha)


def test_an_email_that_is_only_a_committer_on_main_is_known(world):
    ci = "ci@example.test"
    new_main = world.commit("main: third", {"docs/third.md": "3\n"}, branch="main", author=KNOWN_A, committer=ci)
    world.git("push", "-q", "gate", "main")
    sha = world.commit("by the ci identity", {"a.txt": "a\n"}, parents=[new_main], branch="t", author=ci)
    world.archive(sha, DEST).admitted(DEST, sha)


# ------------------------------------------------------------------ only `main` is subtracted
def test_commits_already_on_another_public_branch_are_still_scanned_for_pii(world):
    world.assert_control()
    pub = _tip(world, "pub: add", {"leak.txt": HOME_PATH + "\n"}, name="pub")
    world.push_to_bare(pub, "refs/heads/pub")
    top = world.commit("on top of pub", {"t.txt": "t\n"}, parents=[pub], branch="top")
    world.archive(top, DEST).refused(DEST)


def test_an_email_known_only_from_another_public_branch_is_not_known(world):
    world.assert_control()
    pubonly = "pubonly@example.test"
    pub = _tip(world, "pub: add", {"a.txt": "a\n"}, name="pub", author=pubonly)
    world.push_to_bare(pub, "refs/heads/pub")
    top = world.commit("on top of pub", {"t.txt": "t\n"}, parents=[pub], branch="top", author=KNOWN_A)
    world.archive(top, DEST).refused(DEST)


def test_a_clean_branch_on_top_of_another_public_branch_is_admitted(world):
    pub = _tip(world, "pub: add", {"a.txt": "a\n"}, name="pub")
    world.push_to_bare(pub, "refs/heads/pub")
    top = world.commit("on top of pub", {"t.txt": "t\n"}, parents=[pub], branch="top")
    world.archive(top, DEST).admitted(DEST, top)


# ------------------------------------------------------------------ naming: warnings, never blocking
def _warn_after_level(res, dest, sha):
    level = f"level: archive {dest} {sha[:8]}"
    assert res.rc == 0 and level in res.lines, res.err
    assert res.warnings, f"want at least one warning:\n{res.err}"
    first = min(i for i, l in enumerate(res.lines) if "warning:" in l)
    assert res.lines.index(level) < first, res.err


def test_a_naming_finding_in_the_patch_warns_and_does_not_block(world):
    sha = _tip(world, "add a note", {"docs/notes.md": NAMING_TEXT + "\n"})
    _warn_after_level(world.archive(sha, DEST), DEST, sha)


def test_a_naming_finding_in_the_message_warns_and_does_not_block(world):
    sha = _tip(world, NAMING_TEXT, {"a.txt": "a\n"})
    _warn_after_level(world.archive(sha, DEST), DEST, sha)


def test_naming_findings_in_patch_and_message_each_warn(world):
    sha = _tip(world, NAMING_TEXT, {"docs/notes.md": NAMING_TEXT + "\n"})
    res = world.archive(sha, DEST)
    _warn_after_level(res, DEST, sha)
    assert len(res.warnings) >= 2, res.err


def test_a_clean_tip_has_no_warning_at_all(world):
    sha = world.clean_tip()
    res = world.archive(sha, "refs/archive/ctl/ctl")
    res.admitted("refs/archive/ctl/ctl", sha)
    assert res.warnings == [], res.err


def test_naming_warnings_do_not_hide_a_pii_refusal(world):
    world.assert_control()
    sha = _tip(world, NAMING_TEXT, {"docs/notes.md": NAMING_TEXT + "\n" + HOME_PATH + "\n"})
    world.archive(sha, DEST).refused(DEST)
