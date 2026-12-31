"""S37-P36 (designer ruling): `python -m bench.stack_lanes rehash` -- refresh approvals after a change, reviewing only what carries
a host-state signal or is shared. Written against the behaviour `.gate-material/rulings.md` describes; the command, flag, the
refresh marker and the baseline (the toy repository's committed state) are the constants of `conftest.py`."""

import json
import os
import subprocess
import sys

import pytest

from bench import stack_lanes
from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d3.conftest import ACCEPT_FLAG, POLICY, REFRESH_MARKS, REHASH_ARGV, toy_policy

pytestmark = pytest.mark.skip(reason="RETIRED (C443): `rehash`, the changed-line scan, `--accept-shared` and transitive closures are removed "
                                     "(replaced by `approve` / `refresh-shared`; see c432_frozen_d7)")

SHARED = "bench/tests/t_shared.py"       # a test helper imported by two approved modules (relative to benchmark/)
FILES = {
    "t/test_a.py": "from bench.tests.t_shared import V\n\ndef test_a():\n    assert V == 1\n",
    "t/test_b.py": "from bench.tests.t_shared import V\n\ndef test_b():\n    assert V == 1\n",
    "t/test_c.py": "def test_c():\n    assert True\n",
    "t/test_alone.py": "from bench.tests.t_alone import W\n\ndef test_alone():\n    assert W == 1\n",
    "t_shared.py": "V = 1\n", "t_alone.py": "W = 1\n",
    "t/test_unapproved.py": "from bench.tests.t_shared import V\n\ndef test_u():\n    assert V == 1\n",
    "t/test_serialised.py": "from bench.tests.t_shared import V\n\ndef test_s():\n    assert V == 1\n",
}
APPROVED = ["t/test_a.py", "t/test_b.py", "t/test_c.py", "t/test_alone.py"]
POLICY_KEY = "bench/tests/"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    bench = toy.make_tree(tmp_path, {**FILES, "t/__init__.py": ""})
    toy_policy(bench)
    toy.approve(bench, *APPROVED)
    toy.mark_serial(bench, "docker", "t/test_serialised.py")
    rehash(bench)          # delivery 4: records the audited baseline (`audited_blobs`) of the freshly approved closure files
    (tmp_path / ".gitignore").write_text("home/\ntmp/\nwork/\nobservations/\nworkers/\n__pycache__/\n*.pyc\n")
    git(tmp_path, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
        git(tmp_path, "config", k, v)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "approved state")
    return bench


def policy(bench):
    return json.loads((bench / POLICY).read_text())


def entry(bench, rel):
    return policy(bench)["approved"][f"{POLICY_KEY}{rel}"]


def rehash(bench, *extra):
    env = {**toy._tool_env(bench)}
    p = subprocess.run([sys.executable, *REHASH_ARGV, *extra], cwd=bench, env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=300)
    return p.returncode, p.stdout + p.stderr


def lane(bench, rel):
    index = stack_lanes.Index(bench)
    return stack_lanes.classify([f"{POLICY_KEY}{rel}"], stack_lanes.load_policy(bench / POLICY), index)[f"{POLICY_KEY}{rel}"]


def append(bench, rel, text):
    path = bench / rel
    path.write_text(path.read_text() + text)


def blob(bench, rel):
    return git(bench, "hash-object", rel)


def refreshed(e):
    flat = [k.lower() for k in e] + [v.lower() for v in e.values() if isinstance(v, str)]
    return any(m in s for s in flat for m in REFRESH_MARKS)


BENIGN = "\nEXTRA = 1 + 1\n"
SIGNALS = {"ps": "\ndef test_scan():\n    import subprocess\n    subprocess.run(['ps', '-ax'])\n",
           "docker": "\nimport docker\n",
           "port": "\ndef test_bind():\n    import socket\n    s = socket.socket(); s.bind(('127.0.0.1', 8123))\n",
           "workdir": "\nimport os\nWD = os.environ['STACK_WORKDIR']\n",
           "clock": "\nimport time\n\ndef test_fast():\n    t0 = time.time()\n    assert time.time() - t0 < 5\n"}


def test_rehash_documents_itself():
    """[new] S37-P36: committed, documented in the module docstring."""
    doc = stack_lanes.__doc__
    assert "rehash" in doc and ACCEPT_FLAG in doc


def test_nothing_changed_nothing_refreshed(repo):
    """[invariant] a clean tree: the policy file is byte-identical afterwards."""
    before = (repo / POLICY).read_bytes()
    rehash(repo)
    assert (repo / POLICY).read_bytes() == before


def test_a_change_without_a_host_state_signal_is_refreshed_and_recorded(repo):
    """[new] S37-P36: lists the changed closure file, refreshes the approval automatically, records it as such in the policy."""
    before = entry(repo, "t/test_c.py")
    append(repo, "bench/tests/t/test_c.py", BENIGN)
    assert lane(repo, "t/test_c.py").get("stale")
    rc, out = rehash(repo)
    after = entry(repo, "t/test_c.py")
    assert "test_c.py" in out                                             # the changed closure file is listed
    assert after["closure_sha256"] != before["closure_sha256"]
    assert lane(repo, "t/test_c.py")["lane"] == "parallel"
    assert refreshed(after) and not refreshed(before)
    assert entry(repo, "t/test_a.py") == entry_unchanged(repo, "t/test_a.py")
    stack_lanes.load_policy(repo / POLICY)                                # the rewritten file is still valid


def entry_unchanged(bench, rel):
    """The committed (approved-state) entry."""
    return json.loads(git(bench, "show", f"HEAD:benchmark/{POLICY}"))["approved"][f"{POLICY_KEY}{rel}"]


@pytest.mark.parametrize("signal", list(SIGNALS))
def test_a_changed_line_with_a_signal_stays_serial_until_audited(repo, signal):
    """[new] S37-P36: the source scan runs over the changed lines; a signal means no automatic refresh."""
    before = entry(repo, "t/test_c.py")
    append(repo, "bench/tests/t/test_c.py", SIGNALS[signal])
    rc, out = rehash(repo)
    assert entry(repo, "t/test_c.py") == before
    row = lane(repo, "t/test_c.py")
    assert row["lane"] == "serial" and row.get("stale")
    assert "test_c.py" in out


def test_the_scan_covers_only_the_changed_lines(repo):
    """[new] S37-P36: a module that already carried a signal line before the change is refreshed when only a benign line changed."""
    append(repo, "bench/tests/t/test_c.py", SIGNALS["clock"])
    toy.approve(repo, "t/test_c.py")                                      # audited: approved with the signal line in place
    rehash(repo)                                                          # ... and its files recorded as the audited baseline
    git(repo.parent, "add", "-A")
    git(repo.parent, "commit", "-q", "-m", "audited")
    append(repo, "bench/tests/t/test_c.py", BENIGN)
    rehash(repo)
    assert lane(repo, "t/test_c.py")["lane"] == "parallel"


def test_a_signal_in_a_changed_helper_keeps_every_dependent_serial(repo):
    """[new] S37-P36: the scan follows the closure: a signal in an imported helper's changed lines blocks its dependent."""
    before = entry(repo, "t/test_alone.py")
    append(repo, "bench/tests/t_alone.py", SIGNALS["ps"])
    rehash(repo)
    assert entry(repo, "t/test_alone.py") == before and lane(repo, "t/test_alone.py").get("stale")


def test_a_benign_change_in_a_helper_used_by_one_module_refreshes_it(repo):
    """[new] S37-P36: only shared files need review; a private helper's benign change is automatic."""
    append(repo, "bench/tests/t_alone.py", BENIGN)
    rehash(repo)
    assert lane(repo, "t/test_alone.py")["lane"] == "parallel"


@pytest.mark.parametrize("shared", ["bench/tests/t_shared.py", "conftest.py"], ids=["shared-helper", "root-conftest"])
def test_a_shared_file_change_is_reviewed_once_not_refreshed_automatically(repo, shared):
    """[new] S37-P36: no automatic refresh for any dependent; the one diff is printed once; the accept token is offered."""
    append(repo, shared, BENIGN.replace("EXTRA", "SHARED_EXTRA"))
    rc, out = rehash(repo)
    assert out.count("SHARED_EXTRA") == 1, out                              # the one diff, printed once
    assert blob(repo, shared) in out
    for rel in ("t/test_a.py", "t/test_b.py"):
        assert lane(repo, rel).get("stale") and not refreshed(entry(repo, rel))


@pytest.mark.parametrize("shared", ["bench/tests/t_shared.py", "conftest.py"], ids=["shared-helper", "root-conftest"])
def test_accept_shared_re_approves_every_dependent_with_one_recorded_blob(repo, shared):
    """[new] S37-P36: `--accept-shared <file>@<blob>` refreshes every dependent approval and records it; the unrelated
    approvals are unchanged; unapproved and serial-class dependents are not approved by it."""
    append(repo, shared, BENIGN)
    rehash(repo)
    rc, out = rehash(repo, ACCEPT_FLAG, f"{shared}@{blob(repo, shared)}")
    for rel in ("t/test_a.py", "t/test_b.py") if shared.endswith("t_shared.py") else tuple(APPROVED):
        assert lane(repo, rel)["lane"] == "parallel", (rel, out)
        assert refreshed(entry(repo, rel))
    if shared.endswith("t_shared.py"):
        assert entry(repo, "t/test_c.py") == entry_unchanged(repo, "t/test_c.py")
    doc = policy(repo)
    assert f"{POLICY_KEY}t/test_unapproved.py" not in doc["approved"]
    assert f"{POLICY_KEY}t/test_serialised.py" not in doc["approved"] and f"{POLICY_KEY}t/test_serialised.py" in doc["serial"]
    assert blob(repo, shared) in json.dumps(doc)                           # the single recorded acceptance


def test_accept_shared_with_the_wrong_blob_refreshes_nothing(repo):
    """[new] S37-P36: the acceptance is bound to the reviewed content; a blob that is not the file's refuses."""
    append(repo, SHARED, BENIGN)
    rehash(repo)
    before = (repo / POLICY).read_bytes()
    rehash(repo, ACCEPT_FLAG, f"{SHARED}@{'0' * 40}")
    assert (repo / POLICY).read_bytes() == before


def test_a_shared_file_edited_again_after_review_is_not_covered_by_the_old_blob(repo):
    """[new] S37-P36: accept binds to the blob that was printed; a later edit needs a new review."""
    append(repo, SHARED, BENIGN)
    rehash(repo)
    reviewed = blob(repo, SHARED)
    append(repo, SHARED, "\nLATER = 2\n")
    before = (repo / POLICY).read_bytes()
    rehash(repo, ACCEPT_FLAG, f"{SHARED}@{reviewed}")
    assert (repo / POLICY).read_bytes() == before


def test_a_dependent_with_its_own_signal_stays_serial_even_after_accept_shared(repo):
    """[new] S37-P36: accepting a shared file never overrides a dependent's own host-state signal."""
    append(repo, SHARED, BENIGN)
    append(repo, "bench/tests/t/test_b.py", SIGNALS["ps"])
    rehash(repo)
    rehash(repo, ACCEPT_FLAG, f"{SHARED}@{blob(repo, SHARED)}")
    assert lane(repo, "t/test_a.py")["lane"] == "parallel"
    assert lane(repo, "t/test_b.py")["lane"] == "serial" and lane(repo, "t/test_b.py").get("stale")


def test_rehash_never_creates_an_approval_or_changes_a_serial_entry(repo):
    """[new] S37-P36: it refreshes existing approvals only."""
    for rel in ("bench/tests/t/test_unapproved.py", "bench/tests/t/test_serialised.py"):
        append(repo, rel, BENIGN)
    rehash(repo)
    doc = policy(repo)
    assert set(doc["approved"]) == {f"{POLICY_KEY}{m}" for m in APPROVED}
    assert doc["serial"] == json.loads(git(repo, "show", f"HEAD:benchmark/{POLICY}"))["serial"]


def test_a_refreshed_approval_runs_in_the_parallel_lane_and_a_signal_one_runs_serial(tmp_path_factory, repo):
    """[new] end to end: after `rehash` the gate runs the benign module on workers and the signal module serially, stale reported."""
    scheduler = toy.scheduler_path(tmp_path_factory)
    daemon = toy.FakeDocker()
    try:
        append(repo, "bench/tests/t/test_c.py", BENIGN)
        append(repo, "bench/tests/t/test_alone.py", SIGNALS["ps"])
        rehash(repo)
        res = toy.run_gate(repo, 2, scheduler=scheduler, daemon=daemon)
        rows = toy.items(repo.parent)
        assert toy.lane_of(rows, "test_c.py") == {"parallel"}
        assert toy.lane_of(rows, "test_alone.py") == {"serial"}
        receipt = json.loads((res.evidence / "suite-receipt.json").read_text())
        assert any("test_alone.py" in f for f in receipt["stale_approvals"])
    finally:
        daemon.close()
