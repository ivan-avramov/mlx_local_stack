"""Scope 1 + 2: the one-field arm proof (git facts, before any router) and the exact S34 fixtures, as the runner enforces them.

Through the runner `run_shrink_off_s35.sh <old-wt> <new-wt>` with the REAL candidate module in the hermetic child (sockets blocked, no
process facts): a refused proof exits 10 and no router was ever started; an accepted proof goes on to start a router (what happens
after that point is not these tests' business). Trees are real git (a repo, two worktrees, nested fork repos pinned by gitlinks).

Classes: [positive] the proof accepts the registry change C424 makes; [refuse] every other shape of NEW / OLD refuses with 10 and no
router; [pin] the S34 fixture file is the exact committed bytes.
"""
import subprocess

import pytest

from bench.tests.s35_shrink_off import adapter as A
from bench.tests.s35_shrink_off import support as S


def _refused(tr, cp):
    assert cp.returncode == 10, f"expected rc 10 (proof refused before any router), got {cp.returncode}\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    assert not S.router_started(tr), "a router was started although the proof refuses"


def _proceeds(tr, cp):
    assert cp.returncode != 10, f"the proof refused a valid one-field arm pair:\n{cp.stdout[-1500:]}\n{cp.stderr[-800:]}"
    assert S.router_started(tr), "the proof accepted but the runner never reached a router"


def both(*fns):
    def step(wt):
        for f in fns:
            f(wt)
    return step


def merge_commit(wt):
    """NEW = a merge: the flip on the main line merged with an empty side commit (tree diff to OLD is the flip only)."""
    base = S.git(["rev-parse", "HEAD"], wt)
    S.git(["checkout", "-q", "-b", "side"], wt)
    S.git(["commit", "-q", "--allow-empty", "-m", "side"], wt)
    S.git(["checkout", "-q", base], wt)
    S.flip_shrink(wt)
    S.commit(wt, "flip")
    S.git(["merge", "-q", "--no-ff", "-m", "merge side", "side"], wt)


def second_commit(wt):
    S.flip_shrink(wt)
    S.commit(wt, "flip")
    S.comment_only(wt)           # a second commit on top (committed by build_tree)


def move_checkout(which):
    def post(tr):
        wt = getattr(tr, which) / "src" / "mlx-vlm"
        S.git(["commit", "-q", "--allow-empty", "-m", "moved"], wt)
    return post


def dirty(which):
    def post(tr):
        p = getattr(tr, which) / "scripts" / "stack_stop.sh"
        p.write_text(p.read_text() + "\n# local edit\n")
    return post


# (id, build kwargs factory(forks) , post-build mutation or None)
REFUSE = [
    ("kv_quant_scheme also changed (spec Interfaces)", lambda f: dict(steps=(both(S.flip_shrink, S.v_key("kv_quant_scheme", "uniform")),)), None),
    ("another model's key changed in the same commit", lambda f: dict(steps=(both(S.flip_shrink, S.edit_file("main_models.yaml", S.edit_other_model)),)), None),
    ("another model's key changed in a second commit", lambda f: dict(steps=(S.flip_shrink, S.edit_file("main_models.yaml", S.edit_other_model))), None),
    ("NEW is two commits above OLD", lambda f: dict(steps=(second_commit,)), None),
    ("NEW is a merge commit", lambda f: dict(steps=(merge_commit,)), None),
    ("NEW has no commit above OLD (same head)", lambda f: dict(steps=()), None),
    ("NEW changes only a comment (no registry fact)", lambda f: dict(steps=(S.comment_only,)), None),
    ("reversed: OLD off, NEW on", lambda f: dict(old_edit=lambda t: S.edit_v(t, "cache_session_shrink", "false"),
                                                  steps=(S.v_key("cache_session_shrink", "true"),)), None),
    ("an extra file is added in the same commit", lambda f: dict(steps=(both(S.flip_shrink, S.add_file("extra.txt")),)), None),
    ("a file is deleted in the same commit", lambda f: dict(steps=(both(S.flip_shrink, S.del_file("runserver.sh")),)), None),
    ("mode change of main_models.yaml", lambda f: dict(steps=(both(S.flip_shrink, S.chmod_registry),)), None),
    ("a new key is added to V's entry", lambda f: dict(steps=(S.edit_file("main_models.yaml", lambda t: S.edit_v(S.add_v_key(t, "    foo_bar: 1"), "cache_session_shrink", "false")),)), None),
    ("a fork gitlink differs between the arms", lambda f: dict(steps=(both(S.flip_shrink, S.bump_fork("mlx-vlm", f["B"])),)), None),
    ("NEW's fork checkout is not its gitlink", lambda f: dict(), move_checkout("new")),
    ("OLD's fork checkout is not its gitlink", lambda f: dict(), move_checkout("old")),
    ("NEW has a tracked local change", lambda f: dict(), dirty("new")),
    ("OLD has a tracked local change", lambda f: dict(), dirty("old")),
]


@pytest.mark.parametrize("name,kw,post", REFUSE, ids=[r[0] for r in REFUSE])
def test_refuse_a_pair_that_is_not_exactly_the_one_field_change(make_tree, forks, name, kw, post):
    """[refuse] spec scope 1: any shape other than 'NEW = single-parent child of OLD, tree diff = main_models.yaml (same mode), only
    V's cache_session_shrink true -> false, equal gitlinks equal to the checkouts, both clean' exits 10 before any router."""
    tr = make_tree(instrument="real", **kw(forks))
    if post:
        post(tr)
    _refused(tr, S.run_runner(tr))


def test_refuse_swapped_arguments_new_is_the_parent_of_old(make_tree):
    """[refuse] the arms in the wrong order (NEW would be OLD's parent) refuse."""
    tr = make_tree(instrument="real")
    _refused(tr, S.run_runner(tr, old=tr.new, new=tr.old))


def test_refuse_the_same_worktree_twice(make_tree):
    """[refuse] OLD = NEW refuses."""
    tr = make_tree(instrument="real")
    _refused(tr, S.run_runner(tr, old=tr.old, new=tr.old))


def test_positive_the_c424_change_is_accepted(make_tree):
    """[positive] OLD = main (shrink true); NEW = a single child commit flipping V's cache_session_shrink to false: accepted, the
    runner goes on to a router (the control for every refusal above)."""
    tr = make_tree(instrument="real")
    _proceeds(tr, S.run_runner(tr))


def test_positive_a_reworded_comment_next_to_the_flip_is_not_a_registry_fact(make_tree):
    """[positive] spec: 'parsing both committed blobs': a comment edited in the same commit changes no parsed value."""
    tr = make_tree(instrument="real", steps=(S.flip_shrink_and_comment,))
    _proceeds(tr, S.run_runner(tr))


# ------------------------------------------------------------------------------------------------------- scope 2: the pin
def test_the_s34_fixture_file_is_the_recorded_one():
    """[pin] the suite itself is bound to the S34 record: the committed requests.json is the file S34's compare recorded."""
    sha = A.sha256_file(A.S34_REQUESTS)
    assert sha in (A.S34_DIR / "compare.txt").read_text(), "tests are not bound to the S34 requests.json (sha256 differs from S34's compare.txt)"


def _flip_one_byte(b: bytes) -> bytes:
    i = b.index(b"max_tokens") + len(b"max_tokens\": ")
    assert chr(b[i]).isdigit()
    return b[:i] + (b"2" if b[i:i + 1] != b"2" else b"3") + b[i + 1:]


def test_pin_a_requests_file_with_one_byte_changed_refuses_even_when_committed(make_tree):
    """[pin] scope 2: 'the runner refuses a different file or bytes'. One byte differs and the change IS committed (so a bare
    'committed and unmodified' check passes): rc 10, no router."""
    tr = make_tree(instrument="real", requests_bytes=_flip_one_byte(A.S34_REQUESTS.read_bytes()))
    _refused(tr, S.run_runner(tr))


def test_pin_an_uncommitted_edit_of_the_requests_file_refuses(make_tree):
    """[pin] the committed file edited afterwards (tracked change): rc 10."""
    tr = make_tree(instrument="real")
    p = tr.s34 / "requests.json"
    p.write_bytes(_flip_one_byte(p.read_bytes()))
    _refused(tr, S.run_runner(tr))


def test_pin_a_missing_requests_file_refuses(make_tree):
    """[pin] no requests.json: rc 10."""
    tr = make_tree(instrument="real")
    (tr.s34 / "requests.json").unlink()
    _refused(tr, S.run_runner(tr))


def test_pin_an_appended_newline_refuses(make_tree):
    """[pin] bytes, not parsed JSON: a trailing newline more is a different file."""
    tr = make_tree(instrument="real", requests_bytes=A.S34_REQUESTS.read_bytes() + b"\n")
    _refused(tr, S.run_runner(tr))


def test_pin_the_capacity_file_must_be_committed_and_unmodified(make_tree):
    """[pin] spec scope 6: `capacity.json` is 'committed before the run'. Missing, modified after its commit: rc 10, no router."""
    tr = make_tree(instrument="real")
    p = tr.here / "capacity.json"
    p.write_text('{"frozen": "edited"}\n')
    _refused(tr, S.run_runner(tr))
    # untracked: remove it from the index, keep the file
    p.write_text('{"frozen": true}\n')
    S.git(["rm", "-q", "--cached", str(p.relative_to(tr.R))], tr.R)
    _refused(tr, S.run_runner(tr))
    p.unlink()
    _refused(tr, S.run_runner(tr))
