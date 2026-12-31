"""Check the scheduling-only dependency boundary using isolated toy pytest processes."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import venv

import pytest

from bench import local_gate, stack_suite
from bench.tests.test_parallel_stack_gate import BENCH, SERIAL, WORKERS, approve, events, make_tree


LOCK = "requirements-stack-gate.lock"
SETTING = "MLX_STACK_GATE_PARALLEL_LOCK"
PINS = {"execnet==2.1.2", "pytest-xdist==3.8.0"}


def test_lock_identities():
    # The general benchmark lock follows the serving lock here, so its bytes move with every lock refresh: the boundary is
    # that it never pins a scheduling package, and that the archived S′ lock the published records name keeps its identity.
    from bench.tests import published_runtime

    pinned = {line.split("==", 1)[0].strip().lower() for line in (BENCH / "requirements-bench.lock").read_text().splitlines()
              if "==" in line and not line.lstrip().startswith("#")}
    assert not pinned & {pin.split("==", 1)[0] for pin in PINS}
    assert hashlib.sha256(published_runtime.archived_lock().read_bytes()).hexdigest() == (
        "46612efe44cdbf4563479cfedadcd943d2320a97a7c4fe2801d253335adfb380"
    )
    lines = [line.strip() for line in (BENCH / LOCK).read_text().splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    assert sorted(lines) == sorted(PINS)


def test_only_stack_policy_tracks_lock(tmp_path, monkeypatch):
    bench = tmp_path / "benchmark"
    shutil.copytree(BENCH / "bench", bench / "bench", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    monkeypatch.setattr(local_gate, "__file__", str(bench / "bench/local_gate.py"))

    def digests():
        return {repo: local_gate.policy_digest(repo, local_gate._gate_source(repo), "", None)
                for repo in ("stack", "mlx-vlm", "mlx-serve")}

    (bench / LOCK).write_text("a")
    before = digests()
    (bench / LOCK).write_text("b")
    after = digests()
    assert {repo for repo in before if before[repo] != after[repo]} == {"stack"}


def test_official_env_is_stack_pytest_only(tmp_path, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "work"))
    for repo in ("stack", "mlx-vlm", "mlx-serve"):
        steps = local_gate.steps_for(repo, tmp_path, None)
        assert [(s.name, s.env[SETTING]) for s in steps if SETTING in s.env] == (
            [("pytest", str(tmp_path / "benchmark" / LOCK))] if repo == "stack" else []
        )


# Fabricate the install locally by copying the real pinned Python distributions.
# Its inputs and target are observed independently of the gate's own diagnostics.
INSTALLER = '''
import json
from pathlib import Path
import shutil
import sys

root = Path(__file__).parent.parent
args = sys.argv[1:]
with (root / "installer.jsonl").open("a") as stream:
    print(json.dumps(args), file=stream)
if (root / "fail").exists():
    print("synthetic-install-failure", file=sys.stderr)
    sys.exit(17)
target = Path(args[args.index("--target") + 1])
target.mkdir(parents=True, exist_ok=True)
for entry in (root / "donor").iterdir():
    shutil.copytree(entry, target / entry.name)
'''

OBSERVE_PATHS = '''
def pytest_configure(config):
    import importlib.util
    phase = "worker" if hasattr(config, "workerinput") else (
        "canonical" if config.option.collectonly else (
            "parallel" if getattr(config.option, "numprocesses", None) else "serial"))
    if "MLX_STACK_GATE_PARALLEL_LOCK" in os.environ:
        raise AssertionError("private gate setting reached pytest")
    locations = []
    for name in ("xdist", "execnet"):
        spec = importlib.util.find_spec(name)
        locations.append(spec.origin if spec else None)
    record("discovery", [phase, locations, os.environ["PYTHONPATH"].split(os.pathsep)])
'''


@pytest.mark.parametrize("mode", ["serial", "parallel", "failed", "missing-uv"])
def test_child_dependencies(tmp_path, mode):
    # C432: the six seed modules' names, approved in the toy policy (file hash + shared fingerprint) once the conftest is final.
    files = {Path(name).relative_to("bench/tests"): "def test_ok(): pass\n" for name in stack_suite.CPU_FILES}
    files[SERIAL] = "def test_serial(): pass\n"
    bench = make_tree(tmp_path, files)
    with (bench / "conftest.py").open("a") as stream:
        stream.write(OBSERVE_PATHS)
    approve(bench, [rel for rel in files if rel != SERIAL])

    venv.EnvBuilder(with_pip=False, symlinks=True).create(tmp_path / "base")
    py = tmp_path / "base/bin/python"
    site = Path(sysconfig.get_path("purelib"))
    to_site = next((tmp_path / "base/lib").glob("python*/site-packages"))
    donor = tmp_path / "donor"
    donor.mkdir()
    for entry in site.iterdir():
        if entry.name in {"xdist", "execnet", "pytest_xdist-3.8.0.dist-info", "execnet-2.1.2.dist-info"}:
            (donor / entry.name).symlink_to(entry)
        elif entry.name not in {"__pycache__", "xdist", "execnet"} and not entry.name.startswith(("pytest_xdist-", "execnet-")):
            (to_site / entry.name).symlink_to(entry)
    have_scheduler = len(list(donor.iterdir())) == 4
    # A serial-only developer installation has no offline donor. Exercise
    # installer success followed by pytest refusing the missing plugin there.
    lock = tmp_path / "explicit.lock"
    if mode != "serial":
        lock.write_text("\n".join(sorted(PINS)) + "\n")
    if mode == "failed":
        (tmp_path / "fail").touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if mode != "missing-uv":
        installer = bin_dir / "uv"
        installer.write_text(f"#!{sys.executable}\n" + INSTALLER)
        installer.chmod(0o755)
    inherited = [str(bench), str(tmp_path / "unrelated")]
    env = {"HOME": str(tmp_path / "home"), "TMPDIR": str(tmp_path / "tmp"),
           "PATH": str(bin_dir), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
           "PYTHONPATH": os.pathsep.join(inherited), SETTING: str(lock),
           WORKERS: "1" if mode == "serial" else "2"}
    report = tmp_path / "report.xml"
    entry = "from bench import stack_suite as s; raise SystemExit(s.main())"
    result = subprocess.run([py, "-c", entry, "-q", "-p", "no:cacheprovider",
                             f"--junitxml={report}", "bench/tests/"], cwd=bench,
                            env=env, capture_output=True, text=True, timeout=60)
    evidence = report.with_suffix(".stack-suite")
    calls = tmp_path / "installer.jsonl"
    if mode in {"failed", "missing-uv"}:
        assert result.returncode != 0
        assert not report.exists()
        assert evidence.is_dir()
        assert calls.exists() == (mode == "failed")
        diagnostics = result.stdout + result.stderr
        if mode == "failed":
            assert "synthetic-install-failure" in diagnostics or any(
                b"synthetic-install-failure" in p.read_bytes() for p in evidence.rglob("*") if p.is_file())
        else:
            assert "uv" in diagnostics and ("No such file" in diagnostics or "not found" in diagnostics)
        return
    if mode == "parallel" and not have_scheduler:
        assert calls.is_file()
        assert result.returncode != 0 and not report.exists()
        assert "-n" in result.stdout and "unrecognized arguments" in result.stdout
        return
    assert result.returncode == 0, result.stdout + result.stderr
    assert report.is_file()
    discovery = events(bench, "discovery")
    phases = {p for p, _, _ in discovery}
    if mode == "serial":
        assert not calls.exists()
        assert phases <= {"canonical", "serial"} and "serial" in phases
    else:
        assert phases == {"canonical", "parallel", "worker", "serial"}
        (args,) = [json.loads(line) for line in calls.read_text().splitlines()]
        assert args[:2] == ["pip", "install"] and "--no-deps" in args
        assert args[args.index("--python") + 1] == str(py)
        flag = "--requirement" if "--requirement" in args else "-r"
        assert args[args.index(flag) + 1] == str(lock)
        target = Path(args[args.index("--target") + 1]).resolve()
        assert target.is_relative_to(evidence)
    for phase, origins, paths in discovery:
        if phase in {"parallel", "worker"}:
            assert paths == [str(target), *inherited]
            assert all(Path(origin).resolve().is_relative_to(target) for origin in origins)
        else:
            assert origins == [None, None]
            assert paths == inherited
