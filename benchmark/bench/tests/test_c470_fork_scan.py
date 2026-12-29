"""C470: sha-bound scanner exceptions for the fork's own commits, applied to every canonical `origin` ref of mlx-vlm.

Exercised with local Git and the real scanners (as test_p8_upstream_scan.py); one recorded-fact test re-derives the shipped
table from the real fork commits when they are present."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from bench import local_gate as G
from bench import modelnames, piicheck


CURRENT_POLICY = "d" * 64
SSH_ORIGIN = "git@github.com:ivan-avramov/mlx-vlm"
APPROVED_FORK_COMMITS = {  # C470 + C477 + the C484 sync + M87 stages 2 and 3: exactly these eleven, nothing else
    "274a5fe0c2944f1549af219836809e2eaeb8e627",
    "f98644e5668d8721523d43b23a997117f2eed024",
    "df2439f0bc85a304746d9cc0468272e358cfc307",
    "24bf78bd32bea5cf6897a38c7a7973e2427c3104",  # C477: the R1 merge of m87/s1 (one finding)
    "7aae7987bfb3549d89d95a2bfeae8a1325c4c0f4",  # C484 sync: the v0.8.5 merge (seven findings)
    "3f57bddf35941c19143fb7599690535cd1888858",  # C484 sync: the v0.8.6 merge (five)
    "ac0df5cf8c7862c6c5b74d5456d99309467f5580",  # C484 sync: review fixes (four)
    "b96f5430fc84e7b47a8d87dc5cfabe403383f9d3",  # C484 sync: review fixes (two)
    "0ccda400b2b60dd7f02c5996dccfd71560b07d74",  # M87 stage 2: a variable in a checker's test (two)
    "2ade551b400e22e04d269cf0130652ff731989a6",  # M87 stage 2: the same variable (three)
    "334da3431c4f77cf0958b8b150ba67aba0a9ce30",  # M87 stage 3: test ids in two parameter lists (two)
}
APPROVED_STACK_COMMITS = {"25d8a52e97af7839336e6ca0734136aa93651993"}  # M87 stage 2: a constant in a test (one)


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def _fingerprint(findings):
    return hashlib.sha256(json.dumps(findings, ensure_ascii=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _findings(work, sha):
    diff = _git(work, "show", "--format=", "--unified=0", "--root", sha)
    message = _git(work, "show", "-s", "--format=%B", sha)
    return ([f"{sha[:8]} PII: {v}" for v in piicheck.diff_violations(diff)]
            + [f"{sha[:8]} naming: {v}" for v in modelnames.diff_violations(diff)]
            + [f"{sha[:8]} message: {v}" for v in modelnames.message_violations(message)])


def _commit(work, filename, content, message):
    (work / filename).write_text(content)
    _git(work, "add", filename)
    _git(work, "commit", "-q", "-m", message)
    return _git(work, "rev-parse", "HEAD")


def _receipt(case, sha, repo="mlx-vlm"):
    case["gate"].mkdir(exist_ok=True)
    doc = dict(repo=repo, sha=sha, policy_digest=CURRENT_POLICY, verdict="PASS")
    if repo == "stack":
        doc["pushed_base"] = case["base"]
    (case["gate"] / f"{repo}-{sha}-{CURRENT_POLICY[:12]}.json").write_text(json.dumps(doc))


def _check(case, sha, *, ref="refs/heads/m87/s1", repo="mlx-vlm", remote="origin", url=SSH_ORIGIN):
    return G.check_lines(repo, case["work"], remote, [f"refs/heads/x {sha} {ref} {case['base']}"],
                         gate_dir=case["gate"], digest_for=lambda *_: CURRENT_POLICY, remote_url=url)


@pytest.fixture
def case(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    work = tmp_path / "fork-copy"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for k, v in (("core.hooksPath", "/dev/null"), ("commit.gpgsign", "false"), ("user.name", "Fixture"),
                 ("user.email", "fixture@example.invalid")):
        _git(work, "config", k, v)
    base = _commit(work, "base.txt", "clean\n", "initial")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "remote", "add", "other", str(remote))
    _git(work, "push", "-q", "origin", "main")
    ours = _commit(work, "ours.py", "lo, hi = 0, 1  # the 35B model\n", "bisection helper")  # allow-shorthand: scanner input
    findings = _findings(work, ours)
    assert findings and all(" naming: " in f for f in findings)
    monkeypatch.setattr(G, "MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS", {}, raising=False)
    monkeypatch.setattr(G, "MLX_VLM_FORK_SCAN_EXCEPTIONS", {ours: _fingerprint(findings)}, raising=False)
    return dict(work=work, base=base, ours=ours, findings=findings, gate=tmp_path / "gate")


def test_shipped_fork_table_is_exactly_the_approved_commits():
    table = getattr(G, "MLX_VLM_FORK_SCAN_EXCEPTIONS")
    assert set(table) == APPROVED_FORK_COMMITS
    assert all(re.fullmatch(r"[0-9a-f]{64}", v) for v in table.values())
    assert not set(table) & set(G.MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS)


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/heads/m87/s1", "refs/heads/stl/v", "refs/tags/v0.8.4-fork"])
def test_fork_exception_applies_on_every_canonical_origin_ref(case, ref):
    _receipt(case, case["ours"])
    assert _check(case, case["ours"], ref=ref) == []


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/heads/m87/s1"])
def test_upstream_exception_scope_is_widened_to_every_origin_ref(case, monkeypatch, ref):
    monkeypatch.setattr(G, "MLX_VLM_FORK_SCAN_EXCEPTIONS", {}, raising=False)
    monkeypatch.setattr(G, "MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS", {case["ours"]: _fingerprint(case["findings"])})
    _receipt(case, case["ours"])
    assert _check(case, case["ours"], ref=ref) == []


@pytest.mark.parametrize("overrides", [
    {"remote": "other"},
    {"url": None},
    {"url": "https://github.com/Blaizzy/mlx-vlm.git"},
    {"url": "https://example.invalid/ivan-avramov/mlx-vlm.git"},
    {"repo": "mlx-serve"},
    {"repo": "stack"},
])
def test_fork_exception_outside_the_canonical_mlx_vlm_origin_keeps_every_finding(case, overrides):
    _receipt(case, case["ours"], repo=overrides.get("repo", "mlx-vlm"))
    assert _check(case, case["ours"], **overrides) == case["findings"]


def test_a_new_finding_in_an_excepted_commit_still_blocks_with_the_whole_list(case, monkeypatch):
    real = modelnames.diff_violations
    monkeypatch.setattr(modelnames, "diff_violations", lambda diff: real(diff) + ["ours.py:1: a newly reported finding"])
    now = _findings(case["work"], case["ours"])
    assert now[:-1] == case["findings"]  # the approved list is a prefix of today's scan
    _receipt(case, case["ours"])
    assert _check(case, case["ours"]) == now


@pytest.mark.parametrize("mutation", ["reordered", "under_another_sha"])
def test_the_fingerprint_must_match_in_order_and_under_the_commit_sha(case, monkeypatch, mutation):
    if mutation == "reordered":
        more = _commit(case["work"], "more.py", "lo = 0  # the 35B model\nthe dense model\n", "x")  # allow-shorthand: input
        found = _findings(case["work"], more)
        assert len(found) >= 2
        table = {case["ours"]: _fingerprint(case["findings"]), more: _fingerprint(list(reversed(found)))}
    else:
        more = _commit(case["work"], "more.py", "the dense model\n", "x")  # allow-shorthand: scanner input
        found = _findings(case["work"], more)
        table = {case["ours"]: _fingerprint(found), more: _fingerprint(case["findings"])}
    monkeypatch.setattr(G, "MLX_VLM_FORK_SCAN_EXCEPTIONS", table)
    _receipt(case, more)
    out = _check(case, more)
    assert set(found) <= set(out) and out, out


def test_an_annotated_tag_on_an_excepted_commit_passes_with_the_peeled_commits_receipt(case):
    _git(case["work"], "tag", "-a", "-m", "release", "fork-tag", case["ours"])
    tag = _git(case["work"], "rev-parse", "fork-tag")
    assert tag != case["ours"]
    _receipt(case, case["ours"])
    assert _check(case, tag, ref="refs/tags/fork-tag") == []


def test_a_non_excepted_commit_still_blocks_beside_an_excepted_one(case):
    tip = _commit(case["work"], "more.py", "the 35B model again\n", "second helper")  # allow-shorthand: scanner input
    new = _findings(case["work"], tip)
    assert new
    _receipt(case, tip)
    assert _check(case, tip) == new


def test_an_excepted_commit_still_needs_the_exact_tip_receipt(case):
    out = _check(case, case["ours"])
    assert len(out) == 1 and "no PASS gate receipt" in out[0], out


def test_the_excepted_ancestors_receipt_does_not_authorize_a_clean_descendant(case):
    tip = _commit(case["work"], "clean.txt", "clean\n", "clean follow-up")
    _receipt(case, case["ours"])
    out = _check(case, tip)
    assert len(out) == 1 and "no PASS gate receipt" in out[0], out
    _receipt(case, tip)
    assert _check(case, tip) == []


def _real_fork():
    root = Path(G.__file__).resolve().parents[2]
    for cand in (root.parent / "mlx-vlm", root / "src" / "mlx-vlm"):
        if cand.exists() and all(subprocess.run(["git", "-C", str(cand), "cat-file", "-e", f"{s}^{{commit}}"],
                                                capture_output=True).returncode == 0 for s in APPROVED_FORK_COMMITS):
            return cand
    return None


def test_shipped_fingerprints_match_the_real_commits_findings_today():
    """Recorded fact: the table equals the scanners' current output on the real commits (a scanner change shows here)."""
    fork = _real_fork()
    if fork is None:
        pytest.skip("the three approved fork commits are not present in ../mlx-vlm or src/mlx-vlm")
    for sha in sorted(APPROVED_FORK_COMMITS):
        findings = _findings(fork, sha)
        assert findings, sha
        assert G.MLX_VLM_FORK_SCAN_EXCEPTIONS[sha] == _fingerprint(findings), sha


def test_the_stacks_own_exceptions_are_exactly_the_approved_commits_and_match_todays_scan():
    assert set(G.STACK_SCAN_EXCEPTIONS) == APPROVED_STACK_COMMITS
    root = Path(G.__file__).resolve().parents[2]
    for sha in sorted(APPROVED_STACK_COMMITS):
        findings = _findings(root, sha)
        assert findings and all(" naming: " in f for f in findings), sha
        assert G.STACK_SCAN_EXCEPTIONS[sha] == _fingerprint(findings), sha


STACK_ORIGIN = "git@github.com:ivan-avramov/mlx_local_stack.git"


@pytest.mark.parametrize("overrides, passes", [
    ({"repo": "stack", "url": STACK_ORIGIN}, True),
    ({"repo": "stack", "url": STACK_ORIGIN, "remote": "other"}, False),
    ({"repo": "stack", "url": "https://example.invalid/ivan-avramov/mlx_local_stack.git"}, False),
    ({"repo": "stack", "url": None}, False),
    ({"repo": "mlx-vlm"}, False),
])
def test_a_stack_exception_applies_to_the_stacks_canonical_origin_only(case, monkeypatch, overrides, passes):
    monkeypatch.setattr(G, "MLX_VLM_FORK_SCAN_EXCEPTIONS", {}, raising=False)
    monkeypatch.setattr(G, "STACK_SCAN_EXCEPTIONS", {case["ours"]: _fingerprint(case["findings"])}, raising=False)
    _receipt(case, case["ours"], repo=overrides["repo"])
    left = [x for x in _check(case, case["ours"], **overrides) if " naming: " in x]
    assert left == ([] if passes else case["findings"])
