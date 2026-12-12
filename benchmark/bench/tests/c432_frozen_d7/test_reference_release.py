"""C443 / C439 (simplified): `local_gate reference --sha` compares a COMPLETE serial run with a COMPLETE widened PASS of the same
commit node by node. Match -> a reference receipt. Mismatch -> a finding plus the differing modules on the quarantine list (the
lane policy is never edited). Incomplete -> nothing written, can run again. `release` requires a matching reference for the
exact commit; a serial-mode PASS has no exception. Written from the spec and the ruling; the serial run is a stub (`run_fn`)
that returns a receipt for a manifest this file builds."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from bench import local_gate as G
from bench import stack_lanes

SHA, DIGEST = "b" * 40, "e" * 64
X, Y = "bench/tests/q/test_x.py", "bench/tests/q/test_y.py"


def manifest(mode, *, y_outcome="passed", y_kind=None, selected=None, skip_reason=None, verdict=None):
    lane = "parallel" if mode == "parallel" else "serial"
    reports = []
    for mod in (X, Y):
        for phase in ("setup", "call", "teardown"):
            is_y_call = mod == Y and phase == "call"
            outcome = y_outcome if is_y_call else "passed"
            report = dict(nodeid=f"benchmark/{mod}::test_it", phase=phase, outcome=outcome, kind=(y_kind or outcome) if is_y_call else outcome,
                          lane=lane)
            if is_y_call and skip_reason:
                report["skip_reason"] = skip_reason
            reports.append(report)
    return dict(verdict=verdict or ("FAIL" if y_outcome == "failed" else "PASS"), mode=mode, reports=reports, collection_skips=[],
                selected=selected or [f"benchmark/{m}::test_it" for m in (X, Y)],
                modules={m: dict(lane=lane, reason="r") for m in (X, Y)})


def receipt(directory, mode, doc, *, name=None, derived=None, suite_verdict=None):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name or f"stack-{SHA}-{DIGEST[:12]}-{mode}.json")
    data = json.dumps(doc).encode()
    side = path.with_name(f"{path.stem}.stack-suite.{G.STACK_SUITE_LANES}")
    side.write_bytes(data)
    path.write_text(json.dumps(dict(
        repo="stack", sha=SHA, policy_digest=DIGEST, verdict="PASS" if doc["verdict"] == "PASS" else "FAIL",
        stack_suite=dict(mode=mode, verdict=suite_verdict or doc["verdict"], derived_verdict=derived or doc["verdict"]),
        evidence_artifacts=[dict(name=side.name, sha256=hashlib.sha256(data).hexdigest())])))
    return path


class SerialRun:
    """The serial gate run the reference starts: records its call, returns a receipt for `doc`."""

    def __init__(self, doc, **kw):
        self.doc, self.kw, self.calls = doc, kw, []

    def __call__(self, repo, sha, *, live, gate_dir, baselines, stack_workers, quarantine):
        self.calls.append(dict(repo=repo, sha=sha, stack_workers=stack_workers, quarantine=Path(quarantine), gate_dir=Path(gate_dir)))
        return receipt(Path(gate_dir), self.doc["mode"], self.doc, name=f"stack-{sha}-{DIGEST[:12]}-serial{len(self.calls)}.json", **self.kw)


def reference(tmp_path, run):
    return G.reference(SHA, live=tmp_path, gate_dir=tmp_path / "gate", baselines=tmp_path, digest=DIGEST, run_fn=run)


@pytest.fixture
def gate(tmp_path):
    receipt(tmp_path / "gate", "parallel", manifest("parallel"))
    return tmp_path / "gate"


# --------------------------------------------------------------------------- reference: match
def test_a_match_writes_a_reference_receipt_and_runs_the_serial_gate_once_on_that_commit(tmp_path, gate):
    run = SerialRun(manifest("serial"))
    path, record = reference(tmp_path, run)
    assert [(c["repo"], c["sha"], c["stack_workers"]) for c in run.calls] == [("stack", SHA, 1)]
    assert run.calls[0]["gate_dir"] != gate, "the reference's own run never lands among the push receipts"
    assert record["match"] is True and record["differences"] == 0 and "finding" not in record
    assert path.parent == gate and path.name.startswith(G.REFERENCE_PREFIX) and json.loads(path.read_text())["match"] is True
    assert not (gate / G.STACK_QUARANTINE).exists()
    assert G.require_reference(gate, SHA, DIGEST) == path.name


def test_a_second_reference_of_the_same_widened_receipt_is_refused_never_a_retry(tmp_path, gate):
    reference(tmp_path, SerialRun(manifest("serial")))
    again = SerialRun(manifest("serial"))
    with pytest.raises(G.GateError, match="never a retry"):
        reference(tmp_path, again)
    assert again.calls == []


# --------------------------------------------------------------------------- reference: mismatch
MISMATCHES = {
    "outcome": manifest("serial", y_outcome="failed"),
    "xpass-kind": manifest("serial", y_kind="xpassed"),
    "xfail-kind": manifest("serial", y_kind="xfailed"),
    "skip-reason": manifest("serial", skip_reason="serial-only reason"),
    "selected-set": manifest("serial", selected=[f"benchmark/{X}::test_it"]),
    "extra-node": manifest("serial", selected=[f"benchmark/{X}::test_it", f"benchmark/{Y}::test_it", f"benchmark/{Y}::test_more"]),
}


@pytest.mark.parametrize("name", list(MISMATCHES))
def test_a_mismatch_writes_a_finding_and_quarantines_only_the_differing_module(tmp_path, gate, name):
    doc = MISMATCHES[name]
    policy_before = stack_lanes.POLICY.read_bytes()
    path, record = reference(tmp_path, SerialRun(doc, derived=doc["verdict"]))
    assert record["match"] is False and record["differences"] > 0, name
    assert record["finding"]["modules"] == [Y] and record["finding"]["quarantined"] == [Y]
    assert set(stack_lanes.load_quarantine(gate / G.STACK_QUARANTINE)) == {Y}
    assert stack_lanes.POLICY.read_bytes() == policy_before, "the live lane policy is never edited"
    with pytest.raises(G.GateError, match="disagrees"):
        G.require_reference(gate, SHA, DIGEST)


def test_the_quarantine_a_finding_wrote_is_what_the_next_serial_reference_run_is_handed(tmp_path, gate):
    doc = MISMATCHES["outcome"]
    reference(tmp_path, SerialRun(doc, derived="FAIL"))
    listed = stack_lanes.load_quarantine(gate / G.STACK_QUARANTINE)
    assert Y in listed and listed[Y]["finding"]


def test_normalised_skip_reasons_that_only_differ_in_noise_are_not_a_mismatch(tmp_path, gate):
    """Same skip reason on both sides (the lane manifests carry it as the suite normalised it): no difference."""
    receipt(tmp_path / "gate2", "parallel", manifest("parallel", skip_reason="needs docker"))
    run = SerialRun(manifest("serial", skip_reason="needs docker"))
    path, record = G.reference(SHA, live=tmp_path, gate_dir=tmp_path / "gate2", baselines=tmp_path, digest=DIGEST, run_fn=run)
    assert record["match"] is True


# --------------------------------------------------------------------------- reference: incomplete
@pytest.mark.parametrize("doc, kw, why", [
    (manifest("serial"), dict(derived="INCOMPLETE"), "not complete"),
    (manifest("serial"), dict(suite_verdict="FAIL"), "not complete"),
    (manifest("parallel"), {}, "not a serial run"),
], ids=["derived-incomplete", "verdicts-disagree", "not-serial"])
def test_an_incomplete_serial_run_writes_nothing_and_the_reference_can_be_run_again(tmp_path, gate, doc, kw, why):
    with pytest.raises(G.GateError, match=why):
        reference(tmp_path, SerialRun(doc, **kw))
    assert G.reference_records(gate) == [] and not (gate / G.STACK_QUARANTINE).exists()
    path, record = reference(tmp_path, SerialRun(manifest("serial")))
    assert record["match"] is True


def test_a_serial_manifest_that_is_not_the_one_its_receipt_recorded_is_not_compared(tmp_path, gate):
    def run(repo, sha, *, live, gate_dir, baselines, stack_workers, quarantine):
        p = receipt(Path(gate_dir), "serial", manifest("serial"), name=f"stack-{sha}-{DIGEST[:12]}-tampered.json")
        side = p.with_name(f"{p.stem}.stack-suite.{G.STACK_SUITE_LANES}")
        side.write_text(json.dumps(manifest("serial", y_outcome="failed")))            # bytes differ from the recorded sha256
        return p

    with pytest.raises(G.GateError):
        reference(tmp_path, run)
    assert G.reference_records(gate) == [] and not (gate / G.STACK_QUARANTINE).exists()


@pytest.mark.parametrize("kind", ["none", "serial-mode", "incomplete"])
def test_no_reference_without_a_complete_widened_pass_of_that_commit(tmp_path, kind):
    gate = tmp_path / "gate"
    if kind == "serial-mode":
        receipt(gate, "serial", manifest("serial"))
    elif kind == "incomplete":
        receipt(gate, "parallel", manifest("parallel"), derived="INCOMPLETE")
    with pytest.raises(G.GateError, match="no complete widened PASS"):
        G.reference(SHA, live=tmp_path, gate_dir=gate, baselines=tmp_path, digest=DIGEST, run_fn=pytest.fail)


# --------------------------------------------------------------------------- release requires a matching reference
def test_the_release_check_needs_a_matching_reference_for_the_exact_commit(tmp_path, gate):
    with pytest.raises(G.GateError, match="no reference receipt"):
        G.require_reference(gate, SHA, DIGEST)
    path, _r = reference(tmp_path, SerialRun(manifest("serial")))
    assert G.require_reference(gate, SHA, DIGEST) == path.name
    with pytest.raises(G.GateError):
        G.require_reference(gate, "c" * 40, DIGEST)                    # another commit
    with pytest.raises(G.GateError):
        G.require_reference(gate, SHA, "f" * 64)                       # another policy digest


def test_a_serial_mode_pass_alone_is_never_releasable(tmp_path):
    gate = tmp_path / "gate"
    receipt(gate, "serial", manifest("serial"))
    with pytest.raises(G.GateError):
        G.require_reference(gate, SHA, DIGEST)


def test_a_finding_blocks_the_release(tmp_path, gate):
    reference(tmp_path, SerialRun(MISMATCHES["outcome"], derived="FAIL"))
    with pytest.raises(G.GateError, match="disagrees"):
        G.require_reference(gate, SHA, DIGEST)


# --------------------------------------------------------------------------- the `release` command is wired to it
def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def release_cli(tmp_path, monkeypatch, gate):
    """The real `main(["release", ...])` against a throwaway stack repo with two gitlinks; the gate's own run, the box check and
    the fork reachability are stubs. Returns (calls, sha)."""
    repo = tmp_path / "stack"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
        _git(repo, "config", k, v)
    (repo / "f.txt").write_text("x")
    _git(repo, "add", "f.txt")
    for path in G.GITLINKS:
        (repo / path).mkdir(parents=True)                  # an empty submodule directory is a clean gitlink
        _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},{path}")
    _git(repo, "commit", "-q", "-m", "toy")
    sha = _git(repo, "rev-parse", "HEAD")
    # a widened PASS for exactly this commit
    for p in (tmp_path / "gate").glob("*"):
        p.unlink()
    global SHA
    old, SHA = SHA, sha
    receipt(tmp_path / "work" / "gate", "parallel", manifest("parallel"))
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setattr(G, "_stack_repo", lambda: repo)
    monkeypatch.setattr(G, "_baselines", lambda: tmp_path)
    monkeypatch.setattr(G, "digest_for", lambda repo_name, s, live, baselines: DIGEST)
    monkeypatch.setattr(G, "_real_busy", lambda: [])
    monkeypatch.setattr(G, "_hold_running", lambda wd: type("L", (), {"release": lambda self: None})())
    monkeypatch.setattr(G, "run", lambda *a, **k: pytest.fail("the release never starts a gate run for a commit that holds a PASS"))
    monkeypatch.setattr(G, "has_pass", lambda gate_dir, repo_name, s, digest: True)
    yield repo, sha
    SHA = old


def release_main(repo, monkeypatch):
    real = subprocess.run

    def fake_run(argv, *a, **k):          # fork reachability (`git fetch` / `merge-base` in the fork dirs) is not under test
        if isinstance(argv, list) and "-C" in argv and Path(argv[argv.index("-C") + 1]).name in ("mlx-vlm", "mlx-serve"):
            return subprocess.CompletedProcess(argv, 0, "", "")
        return real(argv, *a, **k)

    monkeypatch.setattr(G.subprocess, "run", fake_run)
    return G.main(["release", "--version", "1.0.0"])


def test_the_release_command_refuses_without_a_reference_and_tags_with_one(release_cli, monkeypatch, tmp_path, capsys):
    repo, sha = release_cli
    assert release_main(repo, monkeypatch) == 1
    assert "no reference receipt" in capsys.readouterr().err
    assert _git(repo, "tag", "-l", "v*") == ""
    gate = tmp_path / "work" / "gate"
    G.reference(sha, live=repo, gate_dir=gate, baselines=tmp_path, digest=DIGEST, run_fn=SerialRun(manifest("serial")))
    assert release_main(repo, monkeypatch) == 0
    assert _git(repo, "tag", "-l", "v*") == "v1.0.0"
