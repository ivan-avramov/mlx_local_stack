"""P8: exact upstream scan exceptions, exercised with local Git and real scanners."""

import hashlib
import inspect
import io
import json
import subprocess
from pathlib import Path

import pytest

from bench import local_gate as G
from bench import modelnames, piicheck


CURRENT_POLICY = "d" * 64
HTTPS_ORIGIN = "https://github.com/ivan-avramov/mlx-vlm.git"
SSH_ORIGIN = "git@github.com:ivan-avramov/mlx-vlm.git"
_UNSET = object()


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _fingerprint(findings):
    payload = json.dumps(findings, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _findings(work, sha):
    """The published ordered format; scanners and Git are deliberately never mocked."""
    diff = _git(work, "show", "--format=", "--unified=0", "--root", sha)
    message = _git(work, "show", "-s", "--format=%B", sha)
    return (
        [f"{sha[:8]} PII: {v}" for v in piicheck.diff_violations(diff)]
        + [f"{sha[:8]} naming: {v}" for v in modelnames.diff_violations(diff)]
        + [f"{sha[:8]} message: {v}" for v in modelnames.message_violations(message)]
    )


def _commit(work, filename, content, message):
    (work / filename).write_text(content)
    _git(work, "add", filename)
    _git(work, "commit", "-q", "-m", message)
    return _git(work, "rev-parse", "HEAD")


def _receipt(case, *, repo="mlx-vlm", sha=None, policy=CURRENT_POLICY, verdict="PASS"):
    sha = sha or case["head"]
    case["gate"].mkdir(exist_ok=True)
    path = case["gate"] / f"{repo}-{sha}-{policy[:12]}.json"
    receipt = dict(repo=repo, sha=sha, policy_digest=policy, verdict=verdict)
    if repo == "stack":
        receipt["pushed_base"] = case["base"]
    path.write_text(json.dumps(receipt))
    return path


def _check(case, *, repo="mlx-vlm", remote="origin", ref="refs/heads/main", url=HTTPS_ORIGIN,
           sha=None, levels=None):
    sha = sha or case["head"]
    kwargs = dict(gate_dir=case["gate"], digest_for=lambda *_: CURRENT_POLICY, levels=levels)
    # Keep preservation tests meaningful on the old baseline, instead of failing at TypeError.
    # The separate interface test below still requires the approved new keyword and default.
    if url is not _UNSET and "remote_url" in inspect.signature(G.check_lines).parameters:
        kwargs["remote_url"] = url
    return G.check_lines(
        repo, case["work"], remote,
        [f"refs/heads/main {sha} {ref} {case['base']}"], **kwargs
    )


@pytest.fixture
def case(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    work = tmp_path / "unrelated-copy-name"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "core.hooksPath", "/dev/null")
    _git(work, "config", "commit.gpgsign", "false")
    _git(work, "config", "user.name", "Fixture")
    _git(work, "config", "user.email", "fixture@example.invalid")
    base = _commit(work, "base.txt", "clean\n", "initial")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "remote", "add", "other", str(remote))
    _git(work, "push", "-q", "origin", "main")
    home = "/".join(("", "Users", "synthetic_fixture_person", "example"))
    content = home + "\nthe 35B model\n"  # allow-shorthand: deliberate scanner input
    message = "document the dense model"  # allow-shorthand: deliberate scanner input
    head = _commit(work, "sample.txt", content, message)
    findings = _findings(work, head)
    assert len(findings) >= 3
    assert all(any(f" {kind}: " in f for f in findings) for kind in ("PII", "naming", "message"))
    approved = {head: _fingerprint(findings)}
    monkeypatch.setattr(G, "MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS", approved, raising=False)
    return dict(work=work, base=base, head=head, gate=tmp_path / "gate", findings=findings,
                approved=approved, content=content, message=message)


def test_supported_interface_has_optional_remote_url():
    parameter = inspect.signature(G.check_lines).parameters.get("remote_url")
    assert parameter is not None and parameter.default is None


@pytest.mark.parametrize("url", [HTTPS_ORIGIN, SSH_ORIGIN])
def test_exact_findings_pass_from_arbitrarily_named_local_copy_with_current_receipt(case, url):
    _receipt(case)
    levels = []
    assert _check(case, url=url, levels=levels) == []
    assert len(levels) == 1 and levels[0].startswith("level: full (receipt ")


@pytest.mark.parametrize("overrides", [
    {"url": _UNSET},
    {"url": None},
    {"url": ""},
    {"url": "https://github.com/Blaizzy/mlx-vlm.git"},
    {"url": "https://github.com/ivan-avramov/mlx-serve.git"},
    {"url": "https://example.invalid/ivan-avramov/mlx-vlm.git"},
    {"url": "https://github.com.example.invalid/ivan-avramov/mlx-vlm.git"},
    {"url": "file:///ivan-avramov/mlx-vlm.git"},
    {"url": "/scratch/mirror/github.com:ivan-avramov/mlx-vlm.git"},
    {"url": "https://example.invalid/mirror/github.com:ivan-avramov/mlx-vlm.git"},
    {"remote": "other"},
    {"repo": "mlx-serve"},
    {"repo": "stack"},
])  # C470: refs/heads/topic and refs/tags/* are in scope now (test_c470_fork_scan.py)
def test_exception_scope_mismatch_preserves_every_original_finding(case, overrides):
    _receipt(case, repo=overrides.get("repo", "mlx-vlm"))
    assert _check(case, **overrides) == case["findings"]


@pytest.mark.parametrize("mutation", ["missing", "extra", "changed", "reordered"])
def test_fingerprint_difference_reports_the_entire_current_finding_set(case, mutation):
    approved_findings = list(case["findings"])
    if mutation == "missing":
        # The approved set had one more finding than the current scan; remaining ones still refuse.
        approved_findings.append(case["findings"][0] + " previously present")
    elif mutation == "extra":
        approved_findings.pop()
    elif mutation == "changed":
        approved_findings[0] += " changed"
    else:
        approved_findings.reverse()
    case["approved"][case["head"]] = _fingerprint(approved_findings)
    _receipt(case)
    assert _check(case) == case["findings"]


@pytest.mark.parametrize("key_kind", ["abbreviated", "different_full_sha"])
def test_exception_requires_the_matching_full_commit_sha(case, key_kind):
    fingerprint = case["approved"].pop(case["head"])
    key = case["head"][:8] if key_kind == "abbreviated" else case["head"][:8] + "0" * 32
    assert key != case["head"]
    case["approved"][key] = fingerprint
    _receipt(case)
    assert _check(case) == case["findings"]


def test_a_different_commit_with_the_same_added_content_and_message_is_not_approved(case):
    original = case["head"]
    _git(case["work"], "checkout", "-q", "--detach", case["base"])
    _commit(case["work"], "other.txt", "clean change\n", "prepare alternate parent")
    alternate = _commit(case["work"], "sample.txt", case["content"], case["message"])
    alternate_findings = _findings(case["work"], alternate)
    assert alternate != original
    assert [f[8:] for f in alternate_findings] == [f[8:] for f in case["findings"]]
    # Even the exact current fingerprint under another full SHA must not waive this commit.
    case["approved"][original] = _fingerprint(alternate_findings)
    _receipt(case, sha=alternate)
    assert _check(case, sha=alternate) == alternate_findings


@pytest.mark.parametrize("receipt_kind", ["absent", "ancestor", "old_policy", "fail"])
def test_exact_scan_exception_still_needs_current_exact_tip_pass_receipt(case, receipt_kind):
    if receipt_kind == "ancestor":
        _receipt(case, sha=case["base"])
    elif receipt_kind == "old_policy":
        _receipt(case, policy="e" * 64)
    elif receipt_kind == "fail":
        _receipt(case, verdict="FAIL")
    out = _check(case)
    assert len(out) == 1 and "no PASS gate receipt" in out[0], out


def test_an_unapproved_descendant_is_still_scanned_and_exact_tip_receipted(case):
    token = "hf_" + "A" * 24
    descendant = _commit(case["work"], "new.txt", token + "\n", "new violation")
    findings = _findings(case["work"], descendant)
    assert len(findings) == 1 and "Hugging Face token" in findings[0]
    _receipt(case, sha=descendant)
    assert _check(case, sha=descendant) == findings
    case["gate"].joinpath(f"mlx-vlm-{descendant}-{CURRENT_POLICY[:12]}.json").unlink()
    _receipt(case)  # A receipt for the approved parent cannot authorize the new tip.
    out = _check(case, sha=descendant)
    assert out[0] == findings[0]
    assert len(out) == 2 and "no PASS gate receipt" in out[1]


def test_an_unapproved_commit_that_introduces_then_removes_a_violation_still_refuses(case):
    descendant = _commit(case["work"], "new.txt", "hf_" + "A" * 24 + "\n", "new violation")
    tip = _commit(case["work"], "new.txt", "clean\n", "remove violation")
    _receipt(case, sha=tip)
    assert _check(case, sha=tip) == _findings(case["work"], descendant)


def test_fetch_failure_still_refuses_before_applying_approved_scans(case):
    _receipt(case)
    _git(case["work"], "remote", "set-url", "origin", str(case["work"].parent / "missing.git"))
    out = _check(case)
    assert len(out) == 1 and "fetch" in out[0] and "refused" in out[0]


def test_hook_facing_cli_forwards_the_supplied_push_url(tmp_path, monkeypatch):
    """Only this wiring test spies on calls; behavior tests above use real Git and scans."""
    captured = {}

    def check_spy(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return []

    monkeypatch.setattr(G, "_git", lambda *_args, **_kwargs: HTTPS_ORIGIN)
    monkeypatch.setattr(G, "_workdir", lambda: tmp_path)
    monkeypatch.setattr(G, "check_lines", check_spy)
    monkeypatch.setattr(G.sys, "stdin", io.StringIO("push input\n"))
    assert G.main(["check", "--repo-dir", str(tmp_path), "origin", SSH_ORIGIN]) == 0
    assert captured["args"] == ("mlx-vlm", str(tmp_path), "origin", ["push input"])
    assert captured["kwargs"].get("remote_url") == SSH_ORIGIN


# C484: the upstream sync through v0.8.6, exactly these commits (42 naming findings, no PII).
SYNC_086_COMMITS = {
    "0461fe4c22d45c222b0cab956ad358cb55e04ce2",
    "06f2e5c58aac23989f971854bdb700ac733e9dfc",
    "0b074ab8cd56fa225feccf091392448561081edd",
    "1f3c3454488b1a6c00ebc1e2d83bdb92497282c5",
    "20801f90804b2d63eac53e685504a9badf924d38",
    "38a6d811d28a00681bf021d21252c2e77e260833",
    "4a59281a189a9c01ca8c4570436bbb8881829ff7",
    "4e44426e9265cc0fd0eda516a8abf97393e9e681",
    "68b45bb3143b187566697586c571caa54a0a52c5",
    "7073a62e8aef0905e583c79ced56c70bb18ebf75",
    "7ff7aa923531d96a40e059ca5c120e2d59dc8b07",
    "860cad5cb5ca9986cb0032fc50c805d223e1cf9b",
    "86a43824160c2871c5cffa1c5586760dfa6fd729",
    "8f41a4fc42acb55e4f6eb9251cdd3ade69661cd6",
    "a2301acb35e488bb565178b3715c849bf7aa8b98",
    "b4accdb49b2887a091768151e5ee1d230ac29a2a",
    "c5d28325547428fd7c202af0d65c2e61c8d386ea",
    "c8f608d13a37ce60ede55361431c615815c04fac",
    "d91816244e7abc2d081fa9389e4dc8f5e33749e9",
    "ebaf9a7232c3324b2331fdb6fd07b763e332f6dd",
    "f1d0ecf4b0368104c8c6e15e35a5cbedd4a555b4",
}


def test_the_086_sync_exceptions_are_shipped():
    assert len(SYNC_086_COMMITS) == 21
    assert not SYNC_086_COMMITS - set(G.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS)


def test_the_086_sync_fingerprints_match_the_real_commits_and_cover_no_pii():
    """Recorded fact: a scanner change, or a fingerprint for other findings, shows here."""
    root = Path(G.__file__).resolve().parents[2]
    fork = next((c for c in (root.parent / "mlx-vlm", root / "src" / "mlx-vlm") if c.exists() and all(
        subprocess.run(["git", "-C", str(c), "cat-file", "-e", f"{s}^{{commit}}"], capture_output=True).returncode == 0
        for s in SYNC_086_COMMITS)), None)
    if fork is None:
        pytest.skip("the upstream sync's commits are not present in ../mlx-vlm or src/mlx-vlm")
    total = 0
    for sha in sorted(SYNC_086_COMMITS):
        findings = _findings(fork, sha)
        assert findings and not [f for f in findings if " PII: " in f], sha
        assert G.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS[sha] == _fingerprint(findings), sha
        total += len(findings)
    assert total == 42


# The upstream sync through d2fb697a (2026-12-30): exactly this commit (2 naming findings, no PII).
SYNC_D2FB697A_COMMITS = {"89e59162ea40b4a400f1bc90759b374b43bc12e5"}


def test_the_d2fb697a_sync_exception_is_shipped():
    assert not SYNC_D2FB697A_COMMITS - set(G.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS)


def test_the_d2fb697a_sync_fingerprint_matches_the_real_commit_and_covers_no_pii():
    """Recorded fact: a scanner change, or a fingerprint for other findings, shows here."""
    root = Path(G.__file__).resolve().parents[2]
    fork = next((c for c in (root.parent / "mlx-vlm", root / "src" / "mlx-vlm") if c.exists() and all(
        subprocess.run(["git", "-C", str(c), "cat-file", "-e", f"{s}^{{commit}}"], capture_output=True).returncode == 0
        for s in SYNC_D2FB697A_COMMITS)), None)
    if fork is None:
        pytest.skip("the upstream sync's commit is not present in ../mlx-vlm or src/mlx-vlm")
    for sha in sorted(SYNC_D2FB697A_COMMITS):
        findings = _findings(fork, sha)
        assert len(findings) == 2 and not [f for f in findings if " PII: " in f], sha
        assert all(" naming: " in f and "model shorthand" in f for f in findings), sha
        assert G.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS[sha] == _fingerprint(findings), sha
