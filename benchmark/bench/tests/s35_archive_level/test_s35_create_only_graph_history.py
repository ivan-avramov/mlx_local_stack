"""C425 scope 3 (create-only), 4 (object graph as sent), 5 (history: main, the pre-scrub anchor) — spec v1.2."""
import pytest

from bench.tests.s35_archive_level.world import FIXTURE, KNOWN_A, REAL, ZERO, archive_line

DEST = "refs/archive/ctl/x"


# ------------------------------------------------------------------ scope 3
def test_create_is_the_only_admitted_operation(world):
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)


def test_update_fast_forward_refuses(world):
    old = world.clean_tip("old")
    new = world.commit("old: more", {"more.txt": "m\n"}, parents=[old], branch="old")
    world.archive(old, DEST).admitted(DEST, old)
    res = world.run_hook([archive_line(new, DEST, remote_sha=old)])
    res.refused(DEST)


def test_update_forced_refuses(world):
    old = world.clean_tip("old")
    other = world.branch_from_main("other", "other: tip", {"o.txt": "o\n"})
    world.archive(old, DEST).admitted(DEST, old)
    world.archive(other, DEST).admitted(DEST, other)          # the same ref name is fine while it does not exist
    world.run_hook([archive_line(other, DEST, remote_sha=old)]).refused(DEST)


def test_a_remote_sha_equal_to_the_local_one_is_still_an_update_line(world):
    """The hook rejects what it receives (non-zero remote sha); the same-OID no-op never reaches it (tested with a real push)."""
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)
    world.run_hook([archive_line(sha, DEST, remote_sha=sha)]).refused(DEST)


def test_deletion_refuses(world):
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)
    world.run_hook([f"(delete) {ZERO} {DEST} {sha}"]).refused(DEST)


def test_annotated_tag_object_refuses_but_the_commit_it_peels_to_is_fine(world):
    sha = world.clean_tip()
    world.git("tag", "-a", "-m", "tag", "v-ctl", sha, env={"GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": KNOWN_A})
    tag_obj = world.git("rev-parse", "refs/tags/v-ctl")
    assert tag_obj != sha
    world.run_hook([archive_line(tag_obj, DEST, local_ref="refs/tags/v-ctl")]).refused(DEST)
    world.archive(sha, DEST).admitted(DEST, sha)


def test_lightweight_tag_is_a_commit_and_is_admitted(world):
    sha = world.clean_tip()
    world.git("tag", "light", sha)
    world.run_hook([archive_line(sha, DEST, local_ref="refs/tags/light")]).admitted(DEST, sha)


@pytest.mark.parametrize("kind", ["tree", "blob", "missing"])
def test_a_local_object_that_is_not_a_commit_refuses(world, kind):
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)
    bad = {"tree": world.git("rev-parse", f"{sha}^{{tree}}"), "blob": world.git("rev-parse", f"{sha}:ctl.txt"),
           "missing": "1" * 40}[kind]
    world.run_hook([archive_line(bad, DEST)]).refused(DEST)


# ------------------------------------------------------------------ scope 4
def test_grafts_refuse(world):
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)
    (world.work / ".git" / "info").mkdir(exist_ok=True)
    (world.work / ".git" / "info" / "grafts").write_text(f"{sha} {world.main_first}\n")
    world.archive(sha, DEST).refused(DEST)


def test_shallow_boundary_refuses(world):
    sha = world.clean_tip()
    world.archive(sha, DEST).admitted(DEST, sha)
    (world.work / ".git" / "shallow").write_text(f"{world.main}\n")
    world.archive(sha, DEST).refused(DEST)


def test_replacement_ref_cannot_hide_pii_in_a_commit(world):
    from bench.tests.s35_archive_level.world import HOME_PATH
    world.assert_control()
    bad = world.branch_from_main("leaky", "leaky: add", {"leak.txt": HOME_PATH + "\n"})
    clean = world.branch_from_main("cleaned", "leaky: add", {"leak.txt": "nothing\n"})
    world.archive(bad, DEST).refused(DEST)                     # without the replacement the PII is seen
    world.git("replace", bad, clean)
    res = world.archive(bad, DEST)
    res.refused(DEST)                                          # with it, the checks still see the original


def test_replacement_ref_cannot_make_an_unknown_author_look_known(world):
    from bench.tests.s35_archive_level.world import STRANGER
    world.assert_control()
    bad = world.branch_from_main("stranger", "stranger: add", {"s.txt": "s\n"}, author=STRANGER)
    clean = world.branch_from_main("known", "stranger: add", {"s.txt": "s\n"})
    world.archive(bad, DEST).refused(DEST)
    world.git("replace", bad, clean)
    world.archive(bad, DEST).refused(DEST)


def test_replacement_ref_cannot_hide_a_merge(world):
    world.assert_control()
    a = world.branch_from_main("ma", "a", {"a.txt": "a\n"})
    b = world.branch_from_main("mb", "b", {"b.txt": "b\n"})
    merge = world.commit("merge", {"b.txt": "b\n"}, parents=[a, b], branch="mm")
    plain = world.commit("not a merge", {"b.txt": "b\n", "a.txt": "a\n"}, parents=[a])
    world.archive(merge, DEST).refused(DEST)
    world.git("replace", merge, plain)
    world.archive(merge, DEST).refused(DEST)


# ------------------------------------------------------------------ scope 5
def test_a_tip_with_no_history_with_main_refuses(world):
    world.assert_control()
    orphan = world.commit("orphan: tip", {"o.txt": "o\n"}, parents=[], branch="orph")
    world.archive(orphan, DEST).refused(DEST, reason="no history with gate/main")


def test_the_pre_scrub_tip_itself_refuses(world):
    world.assert_control()
    world.archive(world.anchor, "refs/archive/ev/x").refused("refs/archive/ev/x", reason="no history with gate/main")


def test_main_absent_on_the_remote_refuses(world):
    sha = world.assert_control()
    world._sh(["git", "update-ref", "-d", "refs/heads/main"], cwd=world.bare)
    world.archive(sha, DEST).refused(DEST)


def test_anchor_absent_refuses_with_its_reason(world):
    world.assert_control()
    sha = world.clean_tip("noanchor")
    world.archive(sha, DEST, anchor=REAL).refused(DEST, reason="pre-scrub anchor absent")


def test_anchor_that_is_not_a_commit_object_refuses(world):
    world.assert_control()
    sha = world.clean_tip("treeanchor")
    tree = world.git("rev-parse", f"{sha}^{{tree}}")
    world.archive(sha, DEST, anchor=tree).refused(DEST)


def test_a_tip_that_descends_from_the_anchor_refuses(world):
    """Linear history: main <- b1 <- b2, anchor = b1. The tip has history with main AND shares the anchor's lineage."""
    world.assert_control()
    b1 = world.branch_from_main("b1", "b1: first", {"b1.txt": "1\n"})
    b2 = world.commit("b2: second", {"b2.txt": "2\n"}, parents=[b1], branch="b2")
    world.archive(b2, DEST, anchor=FIXTURE).admitted(DEST, b2)          # disjoint from the fixture orphan: fine
    world.archive(b2, DEST, anchor=b1).refused(DEST, reason="shares history with the pre-scrub lineage")


def test_the_tip_being_the_anchor_refuses(world):
    world.assert_control()
    b1 = world.branch_from_main("b1", "b1: first", {"b1.txt": "1\n"})
    world.archive(b1, DEST, anchor=b1).refused(DEST, reason="shares history with the pre-scrub lineage")


def test_a_tip_that_is_an_ancestor_of_the_anchor_refuses(world):
    """A tip that is an ANCESTOR of the anchor shares its lineage too (merge-base = the tip, exit 0)."""
    world.assert_control()
    b1 = world.branch_from_main("b1", "b1: first", {"b1.txt": "1\n"})
    b2 = world.commit("b2: second", {"b2.txt": "2\n"}, parents=[b1], branch="b2")
    world.archive(b1, DEST, anchor=b2).refused(DEST, reason="shares history with the pre-scrub lineage")


def test_a_merge_of_main_into_the_pre_scrub_lineage_is_refused(world):
    """The pre-scrub-like orphan lineage with main merged in: it has history with main AND with the anchor."""
    world.assert_control()
    merged = world.commit("pre-scrub + main", {"m.txt": "m\n"}, parents=[world.anchor, world.main], branch="mix")
    world.archive(merged, DEST).refused(DEST)


def test_a_commit_on_top_of_the_pre_scrub_lineage_refuses(world):
    world.assert_control()
    child = world.commit("on top of the pre-scrub lineage", {"c.txt": "c\n"}, parents=[world.anchor], branch="onold")
    world.archive(child, DEST).refused(DEST)
