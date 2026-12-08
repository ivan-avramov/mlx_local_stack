"""S34-P7 (docs/specs/s34-pii-self-local.md v1.1), acceptance 4 and 5: the pre-push gate (`local_gate.check_lines`, the function
`bench.local_gate check` calls) on the `evidence` branch passes the recorded `self.local` line and still refuses a real host.

Class per test: [R] reproduces a failure the spec fixes; [I] preserves an invariant; [N] new behaviour.
Every literal `.local` vector below sits on a line carrying the allow marker; none is inside a payload under test.
Acceptance 5 never fetches the real remote nor writes the shared repository: the real commits are reached through a scratch
repository's `objects/info/alternates` (read-only), with scratch remote-tracking refs.
"""

import subprocess
from pathlib import Path

import pytest

from bench import local_gate as G
from bench.tests.test_local_gate import ZERO, _check, _git, pushed  # noqa: F401  (`pushed` is a fixture)
from bench.tests.test_pii_check import _S34_PATH, _s34_fixture_line

REPO_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = "refs/heads/evidence"
BAD_HOST = "myhost.local"  # allow-pii-pattern  (a real-looking host: must stay refused)

# acceptance 5: the real local refs (S34-P6): candidate over the published evidence head
REAL_CANDIDATE = "ac1e46a3bf16e117c9933c2d21d3e66bb886bfaa"
REAL_REMOTE_HEAD = "d8e25a592fe2a6f7ca4e80a813a7fc6ef68612f9"
REAL_BLOB_COMMIT = "3b9b4c24354321cd142c6bedb4d543ff960b5173"


def _evidence_candidate(p, payload_lines):
    """An orphan `evidence` base pushed to the remote, then an UNPUSHED candidate commit carrying `payload_lines`. Returns sha."""
    w = p["work"]
    _git(w, "checkout", "-q", "--orphan", "evidence")
    _git(w, "rm", "-rq", "--cached", ".")
    (w / "base.log").write_text("base\n")
    _git(w, "add", "base.log")
    _git(w, "commit", "-q", "-m", "data(bench): evidence base")
    _git(w, "push", "-q", "origin", "evidence")
    (w / "rec.json").write_text("\n".join(payload_lines) + "\n")
    _git(w, "add", "rec.json")
    _git(w, "commit", "-q", "-m", "data(bench): evidence candidate")
    sha = _git(w, "rev-parse", "HEAD")
    assert G.introduced(w, "origin", sha) == [sha], "the candidate must be the one unpushed commit (in the introduced set)"
    return sha


def _evidence_check(p, sha):
    return _check(p, [f"{EVIDENCE} {sha} {EVIDENCE} {ZERO}"], repo="stack")


# ---------------------------------------------------------------- acceptance 4
def test_s34_gate_passes_the_recorded_line_on_an_unpushed_evidence_candidate(pushed):
    """[R] acceptance 4: the fixture line (from git, sha pinned in test_pii_check) passes the PII step."""
    sha = _evidence_candidate(pushed, [_s34_fixture_line()])
    assert _evidence_check(pushed, sha) == []


def test_s34_gate_refuses_the_same_candidate_with_a_real_host_added(pushed):
    """[I] acceptance 4: the fixture line plus a host line refuses, with a PII finding naming the host and not the exempt name."""
    sha = _evidence_candidate(pushed, [_s34_fixture_line(), f"ssh {BAD_HOST}"])
    out = _evidence_check(pushed, sha)
    assert any("PII" in o and BAD_HOST in o for o in out), out
    assert not any("self.local" in o for o in out), out


def test_s34_gate_refuses_a_host_alone_on_an_evidence_candidate(pushed):
    """[I] control: without the fixture line the host is still refused (the harness detects a finding at all)."""
    sha = _evidence_candidate(pushed, [f"ssh {BAD_HOST}"])
    out = _evidence_check(pushed, sha)
    assert any("PII" in o and BAD_HOST in o for o in out), out


def test_s34_gate_refuses_an_escape_continued_exempt_name(pushed):
    """[N] r1 amendment at gate level: the exempt name followed by a JSON-escaped full stop is refused."""
    sha = _evidence_candidate(pushed, ["x self.local\\u002eexample"])  # allow-pii-pattern
    out = _evidence_check(pushed, sha)
    assert any("PII" in o and "self.local" in o for o in out), out  # allow-pii-pattern


def test_s34_the_exemption_is_not_branch_scoped(pushed):
    """[R] Residual: on a code branch the recorded line raises no PII finding (other findings, e.g. the receipt, remain);
    the same branch with the host line does."""
    w = pushed["work"]
    _git(w, "checkout", "-q", "-b", "topic")
    (w / "rec.json").write_text(_s34_fixture_line() + "\n")
    _git(w, "add", "rec.json")
    _git(w, "commit", "-q", "-m", "fixture")
    clean = _git(w, "rev-parse", "HEAD")
    out = _check(pushed, [f"refs/heads/topic {clean} refs/heads/topic {ZERO}"], repo="stack")
    assert not any("PII" in o for o in out), out
    (w / "rec2.txt").write_text(f"ssh {BAD_HOST}\n")
    _git(w, "add", "rec2.txt")
    _git(w, "commit", "-q", "-m", "host")
    dirty = _git(w, "rev-parse", "HEAD")
    out = _check(pushed, [f"refs/heads/topic {dirty} refs/heads/topic {ZERO}"], repo="stack")
    assert any("PII" in o and BAD_HOST in o for o in out), out


# ---------------------------------------------------------------- acceptance 5
def _common_objects():
    r = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True, check=True)
    return Path(r.stdout.strip()) / "objects"


def _has(obj):
    return subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", obj], capture_output=True).returncode == 0


def _scratch(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    return d


def test_s34_real_evidence_push_reports_no_pii_finding(tmp_path):
    """[R] acceptance 5: the pre-push line for local `evidence` ac1e46a3b over origin/evidence d8e25a592 — every introduced
    commit scanned, nothing pushed, no PII finding; the recorded blob is the one of 3b9b4c24 (bytes unchanged).
    Scratch repositories borrow the real object store read-only; the real remote is never contacted."""
    for obj in (REAL_CANDIDATE, REAL_REMOTE_HEAD):
        if not _has(obj):
            pytest.skip(f"{obj[:8]} is not in this clone's object store (skipped, not passed)")
    objects = _common_objects()
    remote, work = _scratch(tmp_path, "remote.git"), _scratch(tmp_path, "work")
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    _git(work, "init", "-q", "-b", "main")
    for repo_git in (remote, work / ".git"):
        (repo_git / "objects" / "info").mkdir(parents=True, exist_ok=True)
        (repo_git / "objects" / "info" / "alternates").write_text(f"{objects}\n")
    _git(remote, "update-ref", EVIDENCE, REAL_REMOTE_HEAD)
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "fetch", "-q", "origin")
    _git(work, "update-ref", EVIDENCE, REAL_CANDIDATE)

    real_new = set(subprocess.run(["git", "-C", str(REPO_ROOT), "rev-list", REAL_CANDIDATE, f"^{REAL_REMOTE_HEAD}"],
                                  capture_output=True, text=True, check=True).stdout.split())
    new = set(G.introduced(work, "origin", REAL_CANDIDATE))
    assert REAL_CANDIDATE in new and new == real_new, (len(new), len(real_new))

    out = G.check_lines("stack", work, "origin", [f"{EVIDENCE} {REAL_CANDIDATE} {EVIDENCE} {REAL_REMOTE_HEAD}"],
                        gate_dir=tmp_path / "gate", digest_for=lambda repo, sha: "d" * 64)
    assert not any("PII" in o for o in out), out
    assert out == [], out

    def blob(commit):
        return subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", f"{commit}:{_S34_PATH}"],
                              capture_output=True, text=True, check=True).stdout.strip()

    assert blob(REAL_CANDIDATE) == blob(REAL_BLOB_COMMIT), "the recorded evidence bytes changed between 3b9b4c24 and the candidate"
