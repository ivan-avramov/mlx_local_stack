"""C432: the gate's stack step through the real `local_gate.run` (ledger r2 row 4: the worker count is the TARGET clone's; the
quarantine list goes to the suite), and the scheduled serial reference (S37-P49 / C439, simplified in fix round 4 per C443:
`reference` compares a complete serial run with a complete widened PASS; a match writes a reference receipt, a mismatch a
finding plus the quarantine list; `release` requires a reference receipt for its exact commit; the lane policy is never
edited)."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from bench import local_gate as G, stack_lanes as L


def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout.strip()


# ------------------------------------------------------------------ row 4: the count is decided from the checked-out target
class Recording:
    """Every step succeeds; the stack pytest step's environment is recorded (no venv, no network, no pytest)."""

    def __init__(self):
        self.pytest_env = None

    def __call__(self, argv, cwd, env):
        joined = " ".join(argv)
        if "import mlx_vlm, mlx_serve" in joined:
            return 0, f"{cwd}/src/mlx-vlm/mlx_vlm/__init__.py {cwd}/src/mlx-serve/src/mlx_serve/__init__.py"
        if "bench.stack_suite" in argv or ("pytest" in joined and "bench/tests/" in argv):   # never the BFCL modules' step
            self.pytest_env = dict(env)
        return 0, ""


def _live(tmp_path, *, c432, workers=3):
    live = tmp_path / "live"
    bench = live / "benchmark" / "bench"
    (bench / "tests").mkdir(parents=True)
    (bench / "__init__.py").write_text("")
    (bench / "tests" / "test_t.py").write_text("def test_t():\n    pass\n")
    if c432:
        (bench / "stack_lanes.py").write_text("# the target's own C432 runner\n")
        (bench / L.POLICY_NAME).write_text(json.dumps(dict(workers=workers, max_workers=32, serial_warn_seconds=1,
                                                           approved={}, serial={})))
    (live / "pyproject.toml").write_text("[project]\nname = 'toy'\n")
    _git(live.parent, "init", "-q", "-b", "main", str(live))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("core.hooksPath", "/dev/null")):
        _git(live, "config", k, v)
    _git(live, "remote", "add", "origin", "git@github.com:ivan-avramov/mlx_local_stack")
    _git(live, "add", "-A")
    _git(live, "commit", "-q", "-m", "toy")
    _git(live, "update-ref", "refs/remotes/origin/main", "HEAD")
    baselines = tmp_path / "baselines"
    baselines.mkdir()
    (baselines / "stack.skips.txt").write_text("")
    return live, _git(live, "rev-parse", "HEAD"), baselines


@pytest.mark.parametrize("c432, want, source", [(True, "3", "the target's"), (False, "1", "pre-C432")])
def test_the_stack_steps_worker_count_is_the_target_clones(tmp_path, monkeypatch, c432, want, source):
    """Ledger r2 row 4, failing case on the candidate (the step carried the live gate's own count, 12, for both targets:
    a pre-C432 runner asked for 12 parallel workers it cannot run, a C432 target for a count its policy never set)."""
    live, sha, baselines = _live(tmp_path, c432=c432)
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setattr(G, "_submodules", lambda scratch, live: None)
    runner = Recording()
    path = G.run("stack", sha, live=live, gate_dir=tmp_path / "gate", baselines=baselines, runner=runner, busy=lambda: [],
                 dirty=lambda s, a: False, artifacts=lambda d: True, sweep=lambda token: [])
    doc = json.loads(Path(path).read_text())
    assert runner.pytest_env is not None, doc["problems"]
    assert runner.pytest_env[G.STACK_WORKERS_ENV] == want
    assert doc["stack_workers"]["count"] == int(want) and source in doc["stack_workers"]["source"]
    # C439: the suite reads the gate dir's quarantine list (outside the lane policy).
    assert runner.pytest_env[G.STACK_QUARANTINE_ENV] == str((tmp_path / "gate" / G.STACK_QUARANTINE).resolve())


def test_a_c432_target_without_a_valid_worker_count_refuses(tmp_path, monkeypatch):
    live, _sha, baselines = _live(tmp_path, c432=True)
    (live / "benchmark/bench" / L.POLICY_NAME).write_text(json.dumps(dict(workers=0, max_workers=32)))
    _git(live, "commit", "-q", "-am", "bad count")
    _git(live, "update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setattr(G, "_submodules", lambda scratch, live: None)
    runner = Recording()
    path = G.run("stack", _git(live, "rev-parse", "HEAD"), live=live, gate_dir=tmp_path / "gate", baselines=baselines,
                 runner=runner, busy=lambda: [], dirty=lambda s, a: False, artifacts=lambda d: True, sweep=lambda t: [])
    doc = json.loads(Path(path).read_text())
    assert runner.pytest_env is None and doc["verdict"] == "FAIL"
    assert any("no valid worker count" in p for p in doc["problems"]), doc["problems"]


# ------------------------------------------------------------------ the scheduled serial reference (C439, fix round 4)
SHA, DIGEST = "a" * 40, "d" * 64
MODS = ("bench/tests/test_x.py", "bench/tests/test_y.py")


def _manifest(mode, *, y_call="passed", verdict="PASS", y_kind=None):
    reports = []
    for mod in MODS:
        for phase in ("setup", "call", "teardown"):
            y = mod.endswith("test_y.py") and phase == "call"
            outcome = y_call if y else "passed"
            reports.append(dict(nodeid=f"benchmark/{mod}::test_it", phase=phase, outcome=outcome,
                                kind=(y_kind or outcome) if y else outcome,
                                lane="parallel" if mode == "parallel" else "serial"))
    return dict(verdict=verdict, mode=mode, reports=reports, collection_skips=[],
                selected=[f"benchmark/{m}::test_it" for m in MODS],
                modules={m: dict(lane="parallel" if mode == "parallel" else "serial", reason="r") for m in MODS})


def _receipt(directory, mode, manifest, *, name=None, derived=None, suite_verdict=None):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name or f"stack-{SHA}-{DIGEST[:12]}-{mode}.json")
    data = json.dumps(manifest).encode()
    side = path.with_name(f"{path.stem}.stack-suite.{G.STACK_SUITE_LANES}")
    side.write_bytes(data)
    verdict = manifest["verdict"]
    path.write_text(json.dumps(dict(
        repo="stack", sha=SHA, policy_digest=DIGEST, verdict="PASS" if verdict == "PASS" else "FAIL",
        stack_suite=dict(mode=mode, verdict=suite_verdict or verdict, derived_verdict=derived or verdict),
        evidence_artifacts=[dict(name=side.name, sha256=hashlib.sha256(data).hexdigest())])))
    return path


def _serial_run(manifest, calls, **receipt_kw):
    def run_fn(repo, sha, *, live, gate_dir, baselines, stack_workers, quarantine):
        calls.append(dict(repo=repo, sha=sha, gate_dir=Path(gate_dir), stack_workers=stack_workers, quarantine=quarantine))
        return _receipt(Path(gate_dir), manifest["mode"], manifest, name=f"stack-{sha}-{DIGEST[:12]}-ref{len(calls)}.json",
                        **receipt_kw)
    return run_fn


def _reference(tmp_path, serial_manifest, calls, **receipt_kw):
    return G.reference(SHA, live=tmp_path, gate_dir=tmp_path / "gate", baselines=tmp_path, digest=DIGEST,
                       run_fn=_serial_run(serial_manifest, calls, **receipt_kw))


def _policy_bytes():
    return L.POLICY.read_bytes()


def test_a_match_writes_a_reference_receipt_that_release_requires(tmp_path):
    gate = tmp_path / "gate"
    _receipt(gate, "parallel", _manifest("parallel"))
    with pytest.raises(G.GateError, match="no reference receipt"):
        G.require_reference(gate, SHA, DIGEST)
    calls = []
    path, record = _reference(tmp_path, _manifest("serial"), calls)
    assert calls == [dict(repo="stack", sha=SHA, gate_dir=gate / G.REFERENCE_DIR, stack_workers=1,
                          quarantine=gate / G.STACK_QUARANTINE)]
    assert record["match"] is True and record["differences"] == 0 and "finding" not in record
    assert path.parent == gate and path.name.startswith(G.REFERENCE_PREFIX)
    assert G.pass_receipt(gate, "stack", SHA, DIGEST) == f"stack-{SHA}-{DIGEST[:12]}-parallel.json"   # never a push receipt
    assert G.require_reference(gate, SHA, DIGEST) == path.name
    assert not (gate / G.STACK_QUARANTINE).exists()
    with pytest.raises(G.GateError, match="never a retry"):
        _reference(tmp_path, _manifest("serial"), calls)


@pytest.mark.parametrize("serial_manifest", [
    _manifest("serial", y_call="failed", verdict="FAIL"),                     # an outcome differs (and the verdict)
    _manifest("serial", y_call="passed", y_kind="xpassed"),                   # an xfail / XPASS kind differs
    dict(_manifest("serial"), selected=[f"benchmark/{MODS[0]}::test_it"]),    # the selected set differs
], ids=["outcome", "kind", "selected"])
def test_a_mismatch_writes_a_finding_and_quarantines_the_differing_modules_never_the_policy(tmp_path, serial_manifest):
    gate = tmp_path / "gate"
    _receipt(gate, "parallel", _manifest("parallel"))
    before = _policy_bytes()
    _path, record = _reference(tmp_path, serial_manifest, [], derived=serial_manifest["verdict"])
    assert record["match"] is False and record["finding"]["modules"] == ["bench/tests/test_y.py"]
    assert record["finding"]["quarantined"] == ["bench/tests/test_y.py"]
    assert set(L.load_quarantine(gate / G.STACK_QUARANTINE)) == {"bench/tests/test_y.py"}
    assert _policy_bytes() == before                                        # the live lane policy is never edited
    with pytest.raises(G.GateError, match="disagrees"):
        G.require_reference(gate, SHA, DIGEST)
    with pytest.raises(G.GateError, match="never a retry"):
        _reference(tmp_path, _manifest("serial"), [])


@pytest.mark.parametrize("serial_manifest, receipt_kw, why", [
    (_manifest("serial"), dict(derived="INCOMPLETE"), "not complete"),
    (_manifest("serial"), dict(suite_verdict="FAIL"), "not complete"),
    (_manifest("parallel"), {}, "not a serial run"),
], ids=["incomplete", "verdicts-disagree", "widened"])
def test_a_serial_run_that_is_not_complete_writes_nothing(tmp_path, serial_manifest, receipt_kw, why):
    gate = tmp_path / "gate"
    _receipt(gate, "parallel", _manifest("parallel"))
    with pytest.raises(G.GateError, match=why):
        _reference(tmp_path, serial_manifest, [], **receipt_kw)
    assert G.reference_records(gate) == [] and not (gate / G.STACK_QUARANTINE).exists()
    _path, record = _reference(tmp_path, _manifest("serial"), [])          # nothing was compared: it can run again
    assert record["match"] is True


def test_release_requires_a_reference_receipt_and_a_serial_mode_pass_has_no_exception(tmp_path):
    other = tmp_path / "other"
    _receipt(other, "serial", _manifest("serial"))
    with pytest.raises(G.GateError, match="no complete widened PASS"):
        G.require_reference(other, SHA, DIGEST)
    with pytest.raises(G.GateError, match="no complete widened PASS"):
        G.reference(SHA, live=tmp_path, gate_dir=other, baselines=tmp_path, digest=DIGEST, run_fn=pytest.fail)
    incomplete = tmp_path / "incomplete"
    _receipt(incomplete, "parallel", _manifest("parallel"), derived="INCOMPLETE")
    with pytest.raises(G.GateError, match="no complete widened PASS"):
        G.reference(SHA, live=tmp_path, gate_dir=incomplete, baselines=tmp_path, digest=DIGEST, run_fn=pytest.fail)
    with pytest.raises(G.GateError, match="no complete widened PASS"):
        G.require_reference(tmp_path / "none", SHA, DIGEST)
