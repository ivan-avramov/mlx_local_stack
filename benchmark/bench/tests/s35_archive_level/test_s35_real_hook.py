"""C425 through the REAL installed-style shim: `git push` runs the hook (`write_shims`), against a disposable bare remote.

A real push to a `file://` remote never carries the canonical URL, so these tests use pushes the gate must stop or ignore anyway
(update, delete, create to a non-canonical URL) and the same-OID no-op, plus an ordinary push that must still pass."""
import pytest

DEST = "refs/archive/rh/x"


@pytest.fixture
def hooked(world):
    sha = world.clean_tip()
    world.push_to_bare(sha, DEST)            # seeded WITHOUT the hook (it is installed after)
    world.install_shim()
    return world, sha


def test_same_oid_push_to_an_existing_archive_ref_is_a_no_op_and_passes(hooked):
    world, sha = hooked
    res = world.push(f"{sha}:{DEST}")
    assert res.rc == 0, res.err
    assert world.bare_ref(DEST) == sha


def test_forced_update_of_an_archive_ref_is_refused_and_nothing_moves(hooked):
    world, sha = hooked
    other = world.branch_from_main("other", "other: tip", {"o.txt": "o\n"})
    res = world.push(f"{other}:{DEST}", force=True)
    assert res.rc != 0, res.err
    assert world.bare_ref(DEST) == sha


def test_fast_forward_update_of_an_archive_ref_is_refused_and_nothing_moves(hooked):
    world, sha = hooked
    new = world.commit("ctl: more", {"more.txt": "m\n"}, parents=[sha], branch="ctl")
    res = world.push(f"{new}:{DEST}")
    assert res.rc != 0, res.err
    assert world.bare_ref(DEST) == sha


def test_deleting_an_archive_ref_is_refused_and_it_stays(hooked):
    world, sha = hooked
    res = world.push(f":{DEST}")
    assert res.rc != 0, res.err
    assert world.bare_ref(DEST) == sha


def test_creating_an_archive_ref_to_a_non_canonical_url_is_refused(hooked):
    world, _ = hooked
    new = world.branch_from_main("fresh", "fresh: tip", {"f.txt": "f\n"})
    res = world.push(f"{new}:refs/archive/rh/fresh")
    assert res.rc != 0, res.err
    assert world.bare_ref("refs/archive/rh/fresh") is None


def test_an_ordinary_docs_push_still_passes_through_the_hook(hooked):
    world, _ = hooked
    docs = world.branch_from_main("docs1", "docs1: docs", {"docs/d1.md": "d\n"})
    res = world.push(f"{docs}:refs/heads/docs1")
    assert res.rc == 0, res.err
    assert world.bare_ref("refs/heads/docs1") == docs
