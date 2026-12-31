"""Run the stack gate's pytest suite in two lanes that never overlap and verify per-node outcomes (C432).

  python -m bench.stack_suite -q -p no:cacheprovider --junitxml=PATH bench/tests/

1. A canonical collection (one process) fixes the node ids, their order and the collection skips.
2. The lane plan (`bench.stack_lanes`): a module runs in the parallel lane only by a current two-level approval in
   `stack_gate_lanes.json` (its own file hash, and the shared-input fingerprint) and only when it is not quarantined (the
   gate's `MLX_STACK_GATE_QUARANTINE` list, C439); every other module is serial, with its reason. Every collected node is in
   exactly one lane; the serial lane keeps the canonical relative order, the parallel lane the canonical order within a file.
3. The parallel lane: xdist `--dist=loadfile` (a module is never split unless its approval marks it splittable), reorder off
   (files go out longest-measured first, each directory's files one contiguous block — `parallel_order`: pytest drops a
   subpackage's conftest fixtures for files given after a parent-package file), `--max-worker-restart=0`. Worker setup
   (C443: what tests practically need to run side by side, no run-time refusals): a private `STACK_WORKDIR` and TMPDIR per
   worker, the two C437 shared inputs linked into that workdir for reading, and `DOCKER_HOST` naming a socket that does not
   exist, so a misclassified Docker test cannot reach the daemon-wide grader guard. Serial modules are never given to a
   worker.
4. The serial lane: one process, today's order, the Docker daemon probed before and after each Docker-class module.
5. Both lanes always run to completion. A test failure is an outcome (merged JUnit published, exit 1); a crash, collection
   error, a missing / duplicate / inconsistent report, a damaged manifest, or a lane or worker whose pytest exit status
   disagrees with its reports (exit 1 with no failed report: a session-level failure the serial run reports) is an
   incomplete run (exit 1, JUnit not published). Each lane runs in its own session; when it exits, its process group is
   killed and drained, and surviving processes that carry the run token are swept, until none remains. A drain that
   cannot be verified (a survivor past the drain timeout) ends the run there: the next lane never starts beside it, the
   run is INCOMPLETE and every manifest written so far stays in the evidence. Every killed process is recorded.
   The mode is the executed plan's: "parallel" only when the parallel lane runs (budget > 1 and a current approval); with
   no current approval, or `MLX_STACK_GATE_WORKERS=1`, the run is "serial" (no xdist, no worker setup, reason recorded).
   Docker: a module's failure is attributed to an outage only when the probes before and after it both saw the daemon
   down; a Docker-required run with a recorded outage window is never a PASS (and never retried).
   Validation only (never the push gate's step; the gate refuses such a receipt): `--order-seed=N` (after the gate
   arguments) shuffles both lanes' module order (directories kept as contiguous blocks), and a worker count above the
   policy's oversubscribes; both are recorded.
6. `suite-receipt.json` and `lanes.json` (per module: lane, reason, worker, outcomes; per node: lane and phase outcomes;
   per lane: the exit status, per worker too) are written beside the evidence before the JUnit is published; the gate
   re-derives the verdict from `lanes.json` (`local_gate`), not from the receipt's.
7. C437: a worker's private `STACK_WORKDIR` links the two shared inputs (`SHARED_INPUTS`) to the real roots, so modules whose
   only shared-path access is reading them can run in parallel; nothing enforces read-only (C443: nothing writes them during a
   gate, and a test that did would be misclassified, which the scheduled serial reference catches).
Exceptions before the run starts (policy, worker count, an existing JUnit path, an unreadable quarantine list, the Docker
daemon unreachable at the start) refuse (REFUSED); once the canonical collection has started, any failure is INCOMPLETE.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from bench import stack_lanes

WORKERS_ENV = "MLX_STACK_GATE_WORKERS"
PARALLEL_LOCK_ENV = "MLX_STACK_GATE_PARALLEL_LOCK"
RUN_TOKEN_ENV = "MLX_STACK_GATE_RUN_TOKEN"
DOCKER_ENV = "MLX_STACK_GATE_DOCKER"           # "required" (the gate sets it): an unreachable daemon at the start refuses
QUARANTINE_ENV = "MLX_STACK_GATE_QUARANTINE"   # the gate's quarantine list file (C439); unset: no quarantine (a diagnostic run)
PYTEST_ARGS = ("-q", "-p", "no:cacheprovider")
TESTS = "bench/tests/"
RECEIPT = "suite-receipt.json"
LANES = "lanes.json"
RUNNER_FILES = ("stack_suite.py", "stack_lanes.py", stack_lanes.POLICY_NAME)
# C437: the two shared inputs a parallel worker may READ (names under the real `$STACK_WORKDIR`; nothing writes them during a
# gate): the polyglot corpus and the bench-owned opencode install (`opencode_v2_core.OPENCODE_V2_BIN_RELPATH`'s root). Each
# worker's private workdir links them to the real roots.
SHARED_INPUTS = ("polyglot-benchmark", "opencode-2.0.20")
SHARED_INPUTS_ENV = "MLX_STACK_GATE_SHARED_INPUTS"     # JSON {name: real path}
PARALLEL_TMP_ENV = "MLX_STACK_GATE_PARALLEL_TMP"       # the parallel lane's per-run tmp root (outside the clone and any repo)
REFUSED_DOCKER = "refused-docker/docker.sock"          # under the parallel lane's tmp: never created, so every client fails


def _seed():
    try:
        return tuple(json.loads(stack_lanes.POLICY.read_text(encoding="utf-8")).get("seed", ()))
    except (OSError, ValueError):
        return ()


CPU_FILES = _seed()   # the six pre-C432 allowlisted files: the approvals' seed (each is approved by hash like any other)


class SuiteError(RuntimeError):
    pass


# ------------------------------------------------------------------ host facts
def _sysctl(name):
    if sys.platform != "darwin":
        return None
    try:
        result = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def fast_cores():
    try:
        count = int(_sysctl("hw.perflevel0.physicalcpu"))
    except (TypeError, ValueError):
        return None
    return count if count > 0 else None


def topology():
    out = dict(perflevel0=fast_cores())
    for key, name in (("perflevel1", "hw.perflevel1.physicalcpu"), ("physical", "hw.physicalcpu"),
                      ("memsize", "hw.memsize")):
        try:
            out[key] = int(_sysctl(name))
        except (TypeError, ValueError):
            out[key] = None
    return out


def memory_state():
    """Box memory pressure and swap (descriptive; the worker sweep weighs them)."""
    return dict(t=round(time.time(), 1), swap=_sysctl("vm.swapusage"), memorystatus_level=_sysctl("kern.memorystatus_level"))


def worker_budget(override, policy):
    """The worker count: the configured one unless `MLX_STACK_GATE_WORKERS` names another (a positive integer up to the
    policy's `max_workers`; the gate's step always sets it)."""
    if override is None:
        return policy["workers"]
    if not re.fullmatch(r"[1-9][0-9]*", override):
        raise SuiteError(f"{WORKERS_ENV} must be a positive integer")
    if int(override) > policy["max_workers"]:
        raise SuiteError(f"{WORKERS_ENV} exceeds the configured worker limit of {policy['max_workers']}")
    return int(override)


def _docker_cli():
    return shutil.which("docker") or str(Path.home() / ".orbstack/bin/docker")


def docker_probe(where, timeout=20):
    """One reachability probe of the grader's daemon (`docker info`)."""
    t = time.time()
    try:
        result = subprocess.run([_docker_cli(), "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True,
                                timeout=timeout, stdin=subprocess.DEVNULL)
        ok, detail = result.returncode == 0 and bool(result.stdout.strip()), (result.stdout or result.stderr).strip()[:200]
    except (OSError, subprocess.TimeoutExpired) as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"[:200]
    return dict(where=where, t=round(t, 3), ok=ok, detail=detail)


def outage_windows(probes):
    """[{start, end, probes}] from consecutive failed probes; `end` is the next successful probe's time (None: still down)."""
    windows, current = [], None
    for p in sorted(probes, key=lambda p: p["t"]):
        if not p["ok"]:
            if current is None:
                current = dict(start=p["t"], end=None, failed_probes=[])
                windows.append(current)
            current["failed_probes"].append(p["where"])
        elif current is not None:
            current["end"] = p["t"]
            current = None
    return windows


def attribute(failures, probes, docker_modules):
    """S36-P28 (ledger r2 row 10): a Docker-module failure is attributed to an outage only when the probes bracket it — the
    probe before its module AND the probe after it both saw the daemon down. One-sided evidence (down before and up after, or up
    before and down after: the failure may precede the outage or follow the recovery) and no failed probe are "unknown".
    Never a PASS, never a retry."""
    out = []
    for nodeid in failures:
        file = nodeid.partition("::")[0]
        if file not in docker_modules:
            continue
        before = [p for p in probes if p["where"] == f"before {file}"]
        after = [p for p in probes if p["where"] == f"after {file}"]
        bracketed = bool(before) and bool(after) and not before[-1]["ok"] and not after[0]["ok"]
        out.append(dict(nodeid=nodeid, attribution="outage" if bracketed else "unknown"))
    return out


def _read(fn):
    """One descriptive psutil read; None when it refuses (psutil's macOS proc_cmdline raises SystemError mid-exit, P585 / L5)."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 -- descriptive only; membership and kills never depend on it
        return None


def _record(proc, by, home):
    argv = _read(proc.cmdline)
    cmd = (" ".join(argv) if argv is not None else "<unreadable>")[:300].replace(home, "$HOME")
    started = _read(proc.create_time)
    return dict(pid=proc.pid, name=_read(proc.name), cmdline=cmd, by=by,
                age_s=round(time.time() - (started or time.time()), 1))


def sweep(token, exclude=()):
    """Kill and record every process carrying the run token in its environment (detached / new-session children included)."""
    if not token:
        return []
    try:
        import psutil
    except ImportError:
        return [dict(error="psutil unavailable: survivors not swept")]
    home = str(Path.home())
    found = []
    for proc in psutil.process_iter(["pid"]):         # L5: no cmdline prefetch (it can raise SystemError mid-iteration)
        if proc.info["pid"] in exclude:
            continue
        try:
            if proc.environ().get(RUN_TOKEN_ENV) != token or proc.status() == psutil.STATUS_ZOMBIE:
                continue
            row = _record(proc, "run token", home)
            proc.kill()
            found.append(row)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError, SystemError):
            continue
    return found


def _group_members(pgid, exclude=()):
    """The live (non-zombie) processes of process group `pgid` (psutil, or None when psutil is unavailable)."""
    try:
        import psutil
    except ImportError:
        return None
    out = []
    for proc in psutil.process_iter(["pid"]):         # L5: no cmdline prefetch (it can raise SystemError mid-iteration)
        if proc.info["pid"] in exclude:
            continue
        try:
            if os.getpgid(proc.info["pid"]) != pgid:
                continue
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
        try:
            if proc.status() != psutil.STATUS_ZOMBIE:
                out.append(proc)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except (psutil.AccessDenied, SystemError, OSError):
            out.append(proc)                         # L5: a group member whose state cannot be read counts as alive
    return out


def _group_alive(pgid, exclude=()):
    members = _group_members(pgid, exclude)
    if members is not None:
        return bool(members)
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def drain(pgid, token, label, *, exclude=(), timeout=15.0):
    """Ledger r2 row 9: after a lane's pytest exits, kill its process group (the lane's own group in the gate's session:
    `pgid` is the lane's leader), sweep the run token as the backstop (detached / new-session children escape the group), and verify both are empty
    before anything else starts. (records, problem): `problem` is set when processes survive SIGKILL past `timeout` — the next
    lane would overlap them. A child that cleared its environment and left the group is the recorded residual (3c)."""
    exclude = set(exclude) | {os.getpid()}
    home = str(Path.home())
    records = []
    members = _group_members(pgid, exclude)
    for proc in members or ():
        try:
            records.append(_record(proc, "lane group", home))
        except Exception:  # noqa: BLE001 -- the record is descriptive; the kill below is what matters
            pass
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    deadline = time.monotonic() + timeout
    while True:
        records += sweep(token, exclude=exclude)
        group = _group_alive(pgid, exclude)
        if not group and not sweep_pending(token, exclude):
            return records, None
        if time.monotonic() > deadline:
            return records, (f"{label}: processes survive the lane after SIGKILL (group {pgid}"
                             f"{' and the run token' if sweep_pending(token, exclude) else ''}): the next lane would overlap them")
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        time.sleep(0.1)


def sweep_pending(token, exclude=()):
    """Any live process still carrying the run token (without killing it)."""
    if not token:
        return False
    try:
        import psutil
    except ImportError:
        return False
    for proc in psutil.process_iter(["pid"]):
        if proc.info["pid"] in exclude:
            continue
        try:
            if proc.environ().get(RUN_TOKEN_ENV) != token:
                continue
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
        except SystemError:
            return True             # L5: unreadable mid-exit (psutil macOS) -- unverified, never "empty"; the drain retries
        try:
            if proc.status() != psutil.STATUS_ZOMBIE:
                return True
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except (psutil.AccessDenied, SystemError, OSError):
            return True             # L5: a token carrier whose state cannot be read counts as pending
    return False


# ------------------------------------------------------------------ the pytest plugin (each lane, each worker)
def pytest_addoption(parser):
    parser.addoption("--stack-gate-manifest", type=Path)
    parser.addoption("--stack-gate-docker-modules", type=Path)
    parser.addoption("--stack-gate-split", type=Path)


def split_chunks(nodeids, chunks):
    """A splittable module's items (canonical order) as `chunks` contiguous, near-equal, non-empty scheduling units."""
    n = min(chunks, len(nodeids))
    size, extra = divmod(len(nodeids), n) if n else (0, 0)
    out, at = [], 0
    for i in range(n):
        step = size + (1 if i < extra else 0)
        out.append(nodeids[at:at + step])
        at += step
    return out


class SplitScopes:
    """The xdist controller's scheduler: `loadfile`, except that a module marked splittable is scheduled as its recorded chunks
    (node ids unchanged — xdist's own `loadgroup` would rewrite them)."""

    def __init__(self, scopes):
        self.scopes = scopes

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_make_scheduler(self, config, log):
        if config.getoption("dist") != "loadfile":
            return None
        from xdist.scheduler import LoadFileScheduling

        scopes = self.scopes

        class SplitFileScheduling(LoadFileScheduling):
            def _split_scope(self, nodeid):
                return scopes.get(nodeid) or super()._split_scope(nodeid)

        return SplitFileScheduling(config, log)


def shared_inputs(workdir):
    """{name: real path} of the C437 shared inputs present under the real `workdir`."""
    if not workdir:
        return {}
    root = Path(workdir).expanduser()
    return {name: os.path.realpath(root / name) for name in SHARED_INPUTS if (root / name).exists()}


def pytest_configure(config):
    destination = config.getoption("stack_gate_manifest")
    if destination is None:
        return
    if hasattr(config, "workerinput"):
        worker = config.workerinput["workerid"]
        destination = destination.with_suffix(f".{worker}.json")
        tmp = Path(os.environ[PARALLEL_TMP_ENV]) / worker      # fix round 5: outside the clone and any repository
        tmp.mkdir()
        # Plugins may already have resolved the default tempfile location.
        os.environ["TMPDIR"] = tempfile.tempdir = str(tmp)
        (tmp / "workdir").mkdir()
        for name, real in json.loads(os.environ.get(SHARED_INPUTS_ENV) or "{}").items():
            (tmp / "workdir" / name).symlink_to(real)            # C437: the two shared inputs, for reading
        os.environ["STACK_WORKDIR"] = str(tmp / "workdir")      # private per worker; children inherit it
        # Fix round 5 (Design 6): the scratch dirs above are removed after the lane, so every worker id leaves this start
        # record in the evidence dir even when it is killed before its manifest is written (descriptive only).
        destination.with_suffix(".start.json").write_text(json.dumps(dict(
            worker=worker, pid=os.getpid(), pgrp=os.getpgrp(), tmpdir=str(tmp), workdir=str(tmp / "workdir"),
            t=round(time.time(), 3))) + "\n", encoding="utf-8")
    coverage = Coverage(destination)
    config.pluginmanager.register(coverage)
    modules = config.getoption("stack_gate_docker_modules")
    if modules is not None and not hasattr(config, "workerinput"):
        config.pluginmanager.register(DockerProbes(json.loads(modules.read_text(encoding="utf-8")), coverage))
    split = config.getoption("stack_gate_split")
    if split is not None and not hasattr(config, "workerinput"):
        config.pluginmanager.register(SplitScopes(json.loads(split.read_text(encoding="utf-8"))))


def _kind(report):
    xfail = getattr(report, "wasxfail", None)
    if report.skipped:
        return "xfailed" if xfail is not None else "skipped"
    if report.passed:
        return "xpassed" if xfail is not None else "passed"
    if report.when == "call" and str(report.longrepr).startswith("[XPASS(strict)]"):
        return "xpass_strict"
    return "failed"


def _worker_of(report):
    node = getattr(report, "node", None)
    gateway = getattr(node, "gateway", None)
    return getattr(gateway, "id", None)


class Coverage:
    """Record local collection and reports. The xdist controller also sees forwarded reports."""

    def __init__(self, destination):
        self.destination = destination
        self.selected = None
        self.collection_skips = []
        self.collection_errors = []
        self.reports = []
        self.workers = []
        self.worker_errors = []
        self.docker_probes = []
        self.exitstatus = None

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
        self.selected = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.skipped:
            self.collection_skips.append([report.nodeid, stack_lanes.skip_reason(report.longrepr)])
        if report.failed:
            self.collection_errors.append([report.nodeid, str(report.longrepr)[-2000:]])

    def pytest_runtest_logreport(self, report):
        entry = dict(nodeid=report.nodeid, phase=report.when, outcome=report.outcome, kind=_kind(report),
                     xfail=getattr(report, "wasxfail", None),
                     skip_reason=stack_lanes.skip_reason(report.longrepr) if report.skipped else None,
                     worker=_worker_of(report), duration=round(getattr(report, "duration", 0.0), 4), t=round(time.time(), 3))
        if report.failed:
            entry["longrepr"] = str(report.longrepr)[-2000:]
        self.reports.append(entry)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        self.workers.append(node.gateway.id)
        if error is not None:
            self.worker_errors.append(node.gateway.id)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session):
        result = yield
        self.exitstatus = int(session.exitstatus)
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_unconfigure(self, config):
        result = yield
        if self.exitstatus is not None:
            doc = dict(rootdir=str(config.rootpath), config_file=str(config.inipath),
                       selected=self.selected, reports=self.reports, collection_skips=self.collection_skips,
                       collection_errors=self.collection_errors, exitstatus=self.exitstatus,
                       workers=self.workers, worker_errors=self.worker_errors, docker_probes=self.docker_probes)
            self.destination.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        return result


class DockerProbes:
    """S36-P28: probe the daemon before and after each Docker-class module of the serial lane."""

    def __init__(self, modules, coverage):
        self.modules = set(modules)
        self.coverage = coverage

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        file = item.nodeid.partition("::")[0]
        if file in self.modules and not any(p["where"] == f"before {file}" for p in self.coverage.docker_probes):
            self.coverage.docker_probes.append(docker_probe(f"before {file}"))
        result = yield
        if file in self.modules and (nextitem is None or nextitem.nodeid.partition("::")[0] != file):
            self.coverage.docker_probes.append(docker_probe(f"after {file}"))
        return result


# ------------------------------------------------------------------ lanes
def _install_parallel_packages(evidence, tmp_root):
    """The lane's xdist / execnet from the lock, installed under `tmp_root` (fix round 5: never inside the clone, where
    tests measuring repo-local module closures count them); the install log stays in the evidence dir."""
    env = os.environ.copy()
    lock_value = env.pop(PARALLEL_LOCK_ENV, None)
    if lock_value is None:
        return None
    lock = Path(lock_value)
    if not lock.is_absolute() or not lock.is_file():
        raise SuiteError(f"{PARALLEL_LOCK_ENV} must name an existing absolute lockfile")

    target = tmp_root / "packages"
    log_path = evidence / "parallel-install.log"
    argv = ["uv", "pip", "install", "--python", sys.executable, "--target", str(target), "--no-deps", "-r", str(lock)]
    with log_path.open("w", encoding="utf-8") as log:
        try:
            result = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            log.write(f"{exc}\n")
            raise SuiteError(f"parallel dependency installer could not start: {exc} (see {log_path})") from exc
    if result.returncode:
        raise SuiteError(f"parallel dependency installer exited with status {result.returncode} (see {log_path})")
    return target


def _prepend(env, key, value):
    inherited = env.get(key)
    env[key] = str(value) + (os.pathsep + inherited if inherited else "")


def _inside_a_repository(path):
    return any((p / ".git").exists() for p in (path, *path.parents))


def parallel_tmp_root(evidence):
    """Fix round 5: a fresh per-run directory for the parallel lane's basetemp and private worker dirs, outside the clone and
    outside any repository — under the process's TMPDIR, else beside the clone. Neither available: refused (fail closed)."""
    clone = Path.cwd().resolve().parent             # `benchmark/`'s parent: the clone root
    forbidden = (clone, evidence.resolve().parent)
    for base in (Path(tempfile.gettempdir()), clone.parent):
        base = Path(os.path.realpath(base))
        if base.is_dir() and not any(base.is_relative_to(f) for f in forbidden) and not _inside_a_repository(base):
            return Path(tempfile.mkdtemp(prefix="stack-gate-parallel-", dir=base))
    raise SuiteError("no directory outside the clone and outside any repository for the parallel lane's tmp")


def _run_phase(name, evidence, targets, options, *, env_extra=None, pythonpath=()):
    manifest = evidence / f"{name}.json"
    junit = evidence / f"{name}.xml"
    env = os.environ.copy()
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", PARALLEL_LOCK_ENV):
        env.pop(key, None)
    env.update(env_extra or {})
    for entry in reversed(pythonpath):
        _prepend(env, "PYTHONPATH", entry)
    if name == "parallel":
        tmp = Path(env[PARALLEL_TMP_ENV])      # fix round 5: outside the clone and any repository (parallel_tmp_root)
        (tmp / "controller").mkdir()
        env["TMPDIR"] = str(tmp / "controller")
        _prepend(env, "GIT_CEILING_DIRECTORIES", tmp)
    argv = [sys.executable, "-m", "pytest", *PYTEST_ARGS, "-p", "bench.stack_suite",
            f"--stack-gate-manifest={manifest}", f"--junitxml={junit}", *options, *targets]
    print(f"[stack_suite] {name}", flush=True)
    t0 = time.monotonic()
    # Its own process group, in the gate's session (fix round 5: a session leader breaks tests that inspect orphans and
    # detached shells): the lane's processes never share a group with the gate. xdist tears down its worker gateways
    # before the pytest controller exits; whatever is left of the lane's group (and the run token) is killed and verified
    # gone before the next lane starts (ledger r2 row 9).
    child = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, process_group=0)
    rc = child.wait()
    wall = round(time.monotonic() - t0, 1)
    swept, problem = drain(child.pid, env.get(RUN_TOKEN_ENV), f"{name} lane")
    return rc, wall, swept, problem


_MANIFEST_SHAPE = dict(rootdir=str, config_file=str, reports=list, collection_skips=list, collection_errors=list,
                       exitstatus=int, workers=list, worker_errors=list)
_OPTIONAL_STR = (str, type(None))
_REPORT_SHAPE = dict(nodeid=str, phase=str, outcome=str, kind=_OPTIONAL_STR, xfail=_OPTIONAL_STR, skip_reason=_OPTIONAL_STR,
                     worker=_OPTIONAL_STR, longrepr=_OPTIONAL_STR)


def _pair(entry, second):
    return isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str) and isinstance(entry[1], second)


def manifest_damage(doc):
    """Why `doc` is not the plugin's manifest shape, down to its nested entries (None: intact). Every reader below indexes,
    hashes and compares those entries; a damaged one is an incomplete-run finding, never an exception (fix round 4)."""
    if not isinstance(doc, dict):
        return "not a JSON object"
    for key, kind in _MANIFEST_SHAPE.items():
        if not isinstance(doc.get(key), kind) or (kind is int and isinstance(doc[key], bool)):
            return f"{key} is not a {kind.__name__}"
    selected = doc.get("selected")
    if selected is not None and not (isinstance(selected, list) and all(isinstance(n, str) for n in selected)):
        return "selected is not a list of node ids"
    for i, report in enumerate(doc["reports"]):
        if not isinstance(report, dict) or any(not isinstance(report.get(k), t) for k, t in _REPORT_SHAPE.items()
                                               if k in ("nodeid", "phase", "outcome") or k in report):
            return f"reports[{i}] is not a report"
    if not all(_pair(e, _OPTIONAL_STR) for e in doc["collection_skips"]):
        return "collection_skips holds an entry that is not [node id, reason]"
    if not all(_pair(e, str) for e in doc["collection_errors"]):
        return "collection_errors holds an entry that is not [node id, text]"
    for key in ("workers", "worker_errors"):
        if not all(isinstance(w, str) for w in doc[key]):
            return f"{key} holds an entry that is not a worker id"
    probes = doc.get("docker_probes", [])
    if not (isinstance(probes, list) and all(isinstance(p, dict) and isinstance(p.get("where"), str)
                                             and isinstance(p.get("ok"), bool) and isinstance(p.get("t"), (int, float))
                                             for p in probes)):
        return "docker_probes holds an entry that is not a probe"
    return None


def _read_manifest(path, statuses, canonical=None, problems=None):
    """The lane's manifest, or None with the reason appended to `problems` (raises when `problems` is None)."""
    def fail(message):
        if problems is None:
            raise SuiteError(message)
        problems.append(message)

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"{path.name}: manifest unreadable ({type(exc).__name__}): pytest did not finish")
        return None
    # Ledger r2 row 8 / fix round 4: a damaged manifest (valid JSON of the wrong shape, at the top or in a nested entry) is an
    # incomplete-run finding like an unreadable one, never an exception that would stop the run before the serial lane.
    damage = manifest_damage(doc)
    if damage:
        fail(f"{path.name}: manifest damaged ({damage}): pytest did not finish cleanly")
        return None
    doc.setdefault("selected", None)
    if doc["exitstatus"] not in statuses:
        fail(f"{path.name}: pytest exit status {doc['exitstatus']}")
    if doc["collection_errors"]:
        fail(f"{path.name}: collection errors {[e[0] for e in doc['collection_errors']][:3]}")
    if doc["worker_errors"]:
        fail(f"{path.name}: worker(s) {doc['worker_errors']} went down with an error")
    if canonical is not None and (doc["rootdir"], doc["config_file"]) != (canonical["rootdir"], canonical["config_file"]):
        fail(f"{path.name}: pytest root or config changed")
    return doc


def _counts_problem(expected, observed, label):
    want, got = Counter(expected), Counter(observed)
    if want != got:
        missing = list((want - got).elements())[:3]
        extra = list((got - want).elements())[:3]
        return f"{label}: missing {missing!r}, unexpected or duplicated {extra!r}"
    return None


def _check_counts(expected, observed, label):
    problem = _counts_problem(expected, observed, label)
    if problem:
        raise SuiteError(problem)


def _by_file(nodeids):
    out = defaultdict(list)
    for nodeid in nodeids:
        out[nodeid.partition("::")[0]].append(nodeid)
    return out


def _collection_problems(doc, selected, skips, label, *, exact_order):
    problems = []
    observed = doc["selected"] or []
    if exact_order:
        if observed != list(selected):
            problems.append(_counts_problem(selected, observed, f"{label} selected IDs")
                            or f"{label}: selected IDs out of the canonical order")
    else:
        problems.append(_counts_problem(selected, observed, f"{label} selected IDs"))
        if _by_file(observed) != _by_file(selected) and not problems[-1]:
            problems.append(f"{label}: the order within a file differs from the canonical collection")
    problems.append(_counts_problem(map(tuple, skips), map(tuple, doc["collection_skips"]), f"{label} collection skips"))
    return [p for p in problems if p]


VALID_PHASES = (["setup", "call", "teardown"], ["setup", "teardown"])


def _executions(reports, selected, label, problems):
    by_id = defaultdict(list)
    for report in reports:
        by_id[report["nodeid"]].append(report)
    problem = _counts_problem(selected, by_id.keys(), f"{label} executed IDs")
    if problem:
        problems.append(problem)
    for nodeid, phases in by_id.items():
        shape = [r["phase"] for r in phases]
        if shape not in VALID_PHASES or (shape == VALID_PHASES[1] and phases[0]["outcome"] == "passed"):
            problems.append(f"{label}: incomplete or duplicate execution for {nodeid} ({shape})")
    return by_id


def _junit_id(nodeid):
    # Use pytest's own JUnit spelling, including parametrized names.
    from _pytest.junitxml import bin_xml_escape, mangle_test_address

    *prefix, name = mangle_test_address(nodeid)
    return ".".join(prefix), bin_xml_escape(name)


def _expected_entries(phases):
    """The JUnit testcases pytest writes for one node, each as its flattened child tags (ledger r2 row 7: pytest's own
    `LogXML.pytest_runtest_logreport` encoding, compound cases included). Every report of the node lands in one open testcase
    — a skip (`skipped` + type), a failed call (`failure`), a failed setup / teardown (`error`) — except that a teardown error
    after a failed call closes the call's testcase and opens a second one. The teardown report always finalizes the open one
    (a passing node: one testcase without children). So a skip + teardown error is ONE testcase holding both."""
    cases, current, call_failed = [], None, False
    for report in phases:
        tag = None
        if report["outcome"] == "failed":
            if report["phase"] == "teardown" and call_failed:
                cases.append(tuple(current or ()))
                current = None
            tag = ("failure",) if report["phase"] == "call" else ("error",)
            call_failed = call_failed or report["phase"] == "call"
        elif report["outcome"] == "skipped":
            tag = ("skipped", "pytest.xfail" if report.get("xfail") is not None else "pytest.skip")
        if tag is not None or (report["outcome"] == "passed" and report["phase"] == "call"):
            current = (current or []) + list(tag or ())
        if report["phase"] == "teardown":
            cases.append(tuple(current or ()))
            current = None
    if current is not None:
        cases.append(tuple(current))
    return cases


def _read_junit(path, by_id, skips, problems, *, distributed=False):
    root = ET.parse(path).getroot()
    if root.tag != "testsuites" or len(root) != 1 or root[0].tag != "testsuite":
        problems.append(f"{path.name}: incomplete pytest JUnit")
        return None, []
    suite = root[0]
    collection_cases, test_cases, observed = [], [], []
    for case in suite.findall("testcase"):
        key = case.get("classname"), case.get("name")
        skipped = case.findall("skipped")
        if any(node.get("message") == "collection skipped" and node.get("type") is None for node in skipped):
            collection_cases.append(key)
            continue
        test_cases.append(case)
        tags = [child for child in case if child.tag in ("failure", "error", "skipped")]
        entry = tuple(x for child in tags for x in ((child.tag, child.get("type")) if child.tag == "skipped" else (child.tag,)))
        observed.append((key, entry))
    expected = [(_junit_id(nodeid), entry) for nodeid, phases in by_id.items() for entry in _expected_entries(phases)]
    problem = _counts_problem(expected, observed, f"{path.name} per-test JUnit outcomes")
    if problem:
        problems.append(problem)
    expected_skips = [_junit_id(nodeid) for nodeid, _reason in skips]
    if distributed:
        # Worker manifests carry the authoritative skips. The controller can coalesce their reports.
        if set(collection_cases) - set(expected_skips):
            problems.append(f"{path.name}: unexpected collection skip in distributed JUnit")
    else:
        problem = _counts_problem(expected_skips, collection_cases, f"{path.name} JUnit collection skips")
        if problem:
            problems.append(problem)
    return suite, test_cases


REPORT_KEY = ("nodeid", "phase", "outcome", "kind", "xfail", "skip_reason")


def exit_problem(label, status, reports):
    """Ledger row 1: pytest's exit status must agree with its reports. A nonzero exit with no failed report is a failure
    the serial run reports (a session-level `exitstatus`, an orphan sweep, an internal error) that no per-test outcome
    carries: an incomplete run, never a PASS. A zero exit with a failed report is inconsistent too."""
    failed = any(r["outcome"] == "failed" for r in reports)
    if status == 1 and not failed:
        return f"{label} exited 1 with no failed report (a session-level failure the serial run reports)"
    if status == 0 and failed:
        return f"{label} exited 0 with a failed report"
    if status == 5 and reports:
        return f"{label} exited 5 (no tests) with reports"
    return None


def _verify_lane(name, evidence, rc, selected, skips, canonical, problems, workers=0, scopes=None):
    """(manifest, JUnit suite, JUnit cases, executions by id); incomplete-run findings go to `problems`. The manifest gains
    `worker_exitstatus` ({worker: pytest exit status}) for a distributed lane. `scopes`: {nodeid: chunk} of the modules marked
    splittable (every other module is one scheduling unit, which must never be split across workers)."""
    scopes = scopes or {}
    statuses = (0, 1) if selected else (0, 1, 5)
    if rc not in statuses:
        problems.append(f"{name}: pytest exited with status {rc}")
    doc = _read_manifest(evidence / f"{name}.json", statuses, canonical, problems)
    if doc is None:
        return None, None, [], {}
    for problem in (exit_problem(f"{name} lane", rc, doc["reports"]),
                    None if doc["exitstatus"] == rc else f"{name}: manifest exit status {doc['exitstatus']} != process {rc}"):
        if problem:
            problems.append(problem)
    doc["worker_exitstatus"] = {}
    if workers:
        expected_workers = [f"gw{i}" for i in range(workers)]
        problem = _counts_problem(expected_workers, doc["workers"], "xdist workers that shut down")
        if problem:
            problems.append(problem)
        worker_reports, file_workers, unit_workers = [], {}, {}
        for worker in sorted(set(doc["workers"]) | set(expected_workers)):
            entry = _read_manifest(evidence / f"{name}.{worker}.json", statuses + (5,), canonical, problems)
            if entry is None:
                continue
            doc["worker_exitstatus"][worker] = entry["exitstatus"]
            problem = exit_problem(f"{name} worker {worker}", entry["exitstatus"], entry["reports"])
            if problem:
                problems.append(problem)
            problems.extend(_collection_problems(entry, selected, skips, worker, exact_order=False))
            for report in entry["reports"]:
                file = report["nodeid"].partition("::")[0]
                unit = scopes.get(report["nodeid"], file)
                if unit_workers.setdefault(unit, worker) != worker:
                    problems.append(f"{name}: xdist split {unit} across workers")
                file_workers.setdefault(file, set()).add(worker)
            worker_reports.extend(entry["reports"])
        # Forwarded reports keep identity, outcome, kind and the normalised skip reason.
        problem = _counts_problem([tuple(r.get(k) for k in REPORT_KEY) for r in worker_reports],
                                  [tuple(r.get(k) for k in REPORT_KEY) for r in doc["reports"]], "xdist forwarded reports")
        if problem:
            problems.append(problem)
        doc["file_workers"] = {f: (sorted(w) if len(w) > 1 else next(iter(w))) for f, w in file_workers.items()}
    else:
        problems.extend(_collection_problems(doc, selected, skips, name, exact_order=True))
    executed = _executions(doc["reports"], selected, name, problems)
    try:
        suite, cases = _read_junit(evidence / f"{name}.xml", executed, skips, problems, distributed=bool(workers))
    except (OSError, ET.ParseError) as exc:
        problems.append(f"{name}.xml: unreadable JUnit ({type(exc).__name__})")
        suite, cases = None, []
    return doc, suite, cases, executed


def _merge_junit(destination, suites, cases):
    root = ET.Element("testsuites")
    attributes = suites[-1].attrib.copy()
    attributes.update(tests=str(len(cases)), skipped=str(sum(case.find("skipped") is not None for case in cases)),
                      errors=str(sum(case.find("error") is not None for case in cases)),
                      failures=str(sum(case.find("failure") is not None for case in cases)),
                      time=f"{sum(float(s.get('time', 0)) for s in suites):.3f}")
    suite = ET.SubElement(root, "testsuite", attributes)
    for source in suites:
        suite.extend(source.findall("properties"))
    suite.extend(cases)
    ET.ElementTree(root).write(destination, encoding="utf-8", xml_declaration=True)


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runner_hashes():
    """The executed runner (this clone's files): each file's sha256 and their combined digest."""
    here = Path(__file__).resolve().parent
    files = {name: _sha256(here / name) for name in RUNNER_FILES if (here / name).is_file()}
    return dict(files=files, sha256=hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest())


def classification_sha256(plan):
    return stack_lanes.classification_sha256(plan)


def _module_rows(plan, reports, file_workers, key_of):
    rows = {}
    counts = defaultdict(Counter)
    for report in reports:
        if report["phase"] == "call" or report["outcome"] != "passed":
            counts[key_of.get(report["nodeid"].partition("::")[0])][report["kind"]] += 1
    workers = {key_of.get(f): w for f, w in file_workers.items()}
    for file, row in plan.items():
        rows[file] = dict(lane=row["lane"], reason=row["reason"], **({"class": row["class"]} if row.get("class") else {}),
                          **({"split": row["split"]} if row.get("split") and row["lane"] == "parallel" else {}),
                          stale=bool(row.get("stale")), shared_stale=bool(row.get("shared_stale")),
                          quarantined=bool(row.get("quarantined")), worker=workers.get(file),
                          outcomes=dict(counts.get(file, {})))
    return rows


def permuted(files, seed):
    """Ledger r2 row 14 (AC3, validation only): the module order shuffled by `seed` (None: unchanged).

    The shuffle is tree-wise: in each directory, its own files (one block, shuffled within) and its subdirectories (each
    one block) are shuffled as blocks, so no directory's files are ever split by another directory's. pytest given a
    package's files as non-contiguous arguments builds the package node twice and the later files lose that package's
    conftest fixtures ("fixture 'frozen' not found" in `s34_carry_over/test_run.py`), a false failure of the ordering,
    never of the module."""
    files = list(files)
    if seed is None:
        return files
    rng = random.Random(seed)

    def order(entries, depth):
        groups, here = {}, []
        for parts, name in entries:
            if len(parts) - 1 == depth:
                here.append(name)
            else:
                groups.setdefault(parts[depth], []).append((parts, name))
        rng.shuffle(here)      # the directory's own files: one block, shuffled within
        blocks = ([here] if here else []) + [order(sub, depth + 1) for _key, sub in sorted(groups.items())]
        rng.shuffle(blocks)
        return [name for block in blocks for name in block]

    return order([(Path(f).parts, f) for f in files], 0)


def parallel_order(files, seconds, order_seed=None):
    """The parallel lane's argument order: longest-first by directory block (`stack_lanes.package_blocks` over
    `stack_lanes.schedule`, so no subpackage's files are ever split by a parent package's file), or under a validation
    `order_seed` the tree-wise shuffle (`permuted`), which keeps every directory a block too."""
    files = stack_lanes.package_blocks(stack_lanes.schedule(files, seconds))
    return permuted(files, order_seed) if order_seed is not None else files


def _qualify(evidence, junit, budget, policy, summary, order_seed=None, quarantine=None):
    serial_options = ["-p", "no:xdist"]
    rc, _wall, swept, drained = _run_phase("canonical", evidence, [TESTS], [*serial_options, "--collect-only"])
    summary["swept"]["canonical"] = swept
    if drained:
        raise SuiteError(f"{drained}: no lane starts beside them")
    if rc != 0:
        raise SuiteError(f"canonical collection: pytest exited with status {rc}")
    canonical = _read_manifest(evidence / "canonical.json", (0,))
    selected, skips = canonical["selected"], canonical["collection_skips"]
    if (not selected or len(set(selected)) != len(selected) or canonical["reports"]
            or len({nodeid for nodeid, _reason in skips}) != len(skips)):
        raise SuiteError("canonical collection is empty, duplicated, or contains executions")
    collect_problems = []
    collect_xml, _ = _read_junit(evidence / "canonical.xml", {}, skips, collect_problems)
    if collect_problems:
        raise SuiteError("; ".join(collect_problems))

    # The lane plan: every collected module (collection skips included) in exactly one lane. Node ids are relative to
    # pytest's rootdir; policy keys and lane arguments are relative to `benchmark/` (this process's cwd).
    rootdir = Path(canonical["rootdir"])
    node_files = list(dict.fromkeys([n.partition("::")[0] for n in selected] + [s[0].partition("::")[0] for s in skips]))
    key_of = {}
    for node_file in node_files:
        try:
            key_of[node_file] = (rootdir / node_file).resolve().relative_to(stack_lanes.BENCH).as_posix()
        except ValueError:
            raise SuiteError(f"collected module {node_file} lies outside this runner's benchmark directory") from None
    files = [key_of[f] for f in node_files]
    table = stack_lanes.shared_table(stack_lanes.BENCH)
    plan = stack_lanes.classify(files, policy, stack_lanes.BENCH, quarantine=quarantine, table=table)
    shared_ok, shared_why, _ = stack_lanes.shared_state(policy, stack_lanes.BENCH, table)
    summary["shared_inputs"] = dict(current=shared_ok, files=len(table), fingerprint=stack_lanes.fingerprint(table),
                                    recorded=(policy.get("shared") or {}).get("sha256"))
    if not shared_ok and policy["approved"]:
        summary["warnings"].append(shared_why)
    summary["quarantined"] = sorted(f for f, r in plan.items() if r.get("quarantined"))
    if budget == 1:
        for row in plan.values():
            if row["lane"] == "parallel":
                row.update(lane="serial", reason=f"serial mode ({WORKERS_ENV}=1); approved: {row['reason']}")
    parallel_files = parallel_order([f for f in files if plan[f]["lane"] == "parallel"],
                                    {f: plan[f].get("seconds") for f in files}, order_seed)
    in_parallel = {f for f in node_files if key_of[f] in set(parallel_files)}
    parallel_ids = [n for n in selected if n.partition("::")[0] in in_parallel]
    serial_ids = [n for n in selected if n.partition("::")[0] not in in_parallel]
    # The serial lane runs today's order (`bench/tests/` minus the parallel modules); an order-perturbed validation run gives
    # it its modules explicitly, shuffled, and expects the canonical order within each module.
    serial_node_files = [f for f in node_files if f not in in_parallel]
    serial_order = permuted(serial_node_files, order_seed) if order_seed is not None else None
    if serial_order is not None:
        rank = {f: i for i, f in enumerate(serial_order)}
        serial_ids = sorted(serial_ids, key=lambda n: rank[n.partition("::")[0]])
    parallel_skips = [s for s in skips if s[0].partition("::")[0] in in_parallel]
    serial_skips = [s for s in skips if s[0].partition("::")[0] not in in_parallel]
    if (sorted(parallel_ids + serial_ids) != sorted(selected) or set(parallel_ids) & set(serial_ids)
            or len(parallel_skips) + len(serial_skips) != len(skips) or set(plan) != set(files)
            or len(set(files)) != len(files)):
        raise SuiteError("lane plan does not place every collected node in exactly one lane")
    docker_modules = sorted(f for f in node_files if plan[key_of[f]]["lane"] == "serial" and plan[key_of[f]].get("class") == "a")
    (evidence / "docker-modules.json").write_text(json.dumps(docker_modules) + "\n", encoding="utf-8")
    summary.update(classification_sha256=classification_sha256(plan), policy_sha256=stack_lanes.policy_sha256(),
                   lanes=dict(parallel=dict(modules=len(parallel_files), tests=len(parallel_ids)),
                              serial=dict(modules=len(files) - len(parallel_files), tests=len(serial_ids))),
                   stale_approvals=sorted(f for f, r in plan.items() if r.get("stale")),
                   unclassified=sum(r["reason"] == "unclassified" for r in plan.values()))
    if summary["stale_approvals"]:
        summary["warnings"].append(f"{len(summary['stale_approvals'])} stale approval(s) ran serially: "
                                   f"{summary['stale_approvals'][:5]}")

    problems, failures, reports, suites, cases = [], [], [], [], []
    file_workers = {}
    lane_exits = {}
    scopes = {}
    summary["split"] = {}
    summary["split_landed"] = {}
    # Ledger r2 row 5: the mode is what the executed plan runs — a parallel lane only when some module is currently approved
    # and the budget allows workers; with none (every approval stale, e.g. after a shared-input change) the run is a serial
    # run: no xdist setup, no worker setup, a valid serial reference.
    summary["mode"] = "parallel" if budget > 1 and parallel_files else "serial"
    summary["mode_reason"] = (f"{len(parallel_files)} approved module(s) on {budget} workers" if summary["mode"] == "parallel"
                              else f"serial mode ({WORKERS_ENV}=1)" if budget == 1
                              else "no current approval: every module runs in the serial lane")
    stopped = None      # an unverified drain: no later lane starts beside the survivors
    if budget > 1 and parallel_files:
        # Fix round 5: the lane's packages, basetemp and private worker dirs live under one per-run root outside the clone and
        # any repository, removed when the lane is done (scratch only: the kept diagnostics are in the evidence dir).
        tmp_root = parallel_tmp_root(evidence)
        try:
            parallel_packages = _install_parallel_packages(evidence, tmp_root)
            summary["xdist_workers"] = None
            inputs = shared_inputs(os.environ.get("STACK_WORKDIR"))
            docker_host = "unix://" + str(tmp_root / REFUSED_DOCKER)
            summary["worker_setup"] = dict(
                parallel_tmp="per run, outside the clone and any repository (TMPDIR, else beside the clone); removed after the lane",
                workdir="private per worker (<parallel-tmp>/<worker>/workdir)", tmpdir="private per worker (<parallel-tmp>/<worker>)",
                docker_host=f"<parallel-tmp>/{REFUSED_DOCKER} (never created: every Docker client fails)",
                shared_inputs=sorted(inputs), enforcement="none at run time (C443)")
            parallel_options = ["-n", str(budget), "--dist=loadfile", "--no-loadscope-reorder", "--max-worker-restart=0",
                                f"--basetemp={tmp_root / 'pytest'}"]
            # rulings.md: a module marked splittable goes out as its recorded contiguous chunks; every other one stays whole.
            for f in sorted(in_parallel):
                if plan[key_of[f]].get("split"):
                    chunks = split_chunks([n for n in parallel_ids if n.partition("::")[0] == f], plan[key_of[f]]["split"])
                    summary["split"][key_of[f]] = chunks
                    scopes.update({n: f"{f}::<chunk {i + 1} of {len(chunks)}>" for i, chunk in enumerate(chunks) for n in chunk})
            if scopes:
                (evidence / "split-scopes.json").write_text(json.dumps(scopes, indent=1) + "\n", encoding="utf-8")
                parallel_options.append(f"--stack-gate-split={evidence / 'split-scopes.json'}")
            summary["memory"].append(dict(memory_state(), at="parallel start"))
            env_extra = {"DOCKER_HOST": docker_host, SHARED_INPUTS_ENV: json.dumps(inputs), PARALLEL_TMP_ENV: str(tmp_root)}
            rc, wall, swept, drained = _run_phase(
                "parallel", evidence, parallel_files, parallel_options, env_extra=env_extra,
                pythonpath=[parallel_packages] if parallel_packages else [])
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
        summary["memory"].append(dict(memory_state(), at="parallel end"))
        summary["swept"]["parallel"] = swept
        if drained:
            # Fix round 4: the serial lane never starts beside a survivor the drain could not verify gone.
            stopped = f"{drained}: the serial lane was not started"
            problems.append(stopped)
        summary["lanes"]["parallel"].update(rc=rc, wall_s=wall)
        doc, suite, lane_cases, executed = _verify_lane("parallel", evidence, rc, parallel_ids, parallel_skips,
                                                        canonical, problems, budget, scopes)
        lane_exits["parallel"] = dict(rc=rc, workers=doc["worker_exitstatus"] if doc is not None else {})
        if doc is not None:
            # The observed worker count: the xdist nodes the controller saw shut down (ledger r2 row 8: read through the
            # guarded reader, never parsed on the side).
            summary["xdist_workers"] = len(set(doc["workers"]))
            reports.extend(dict(r, lane="parallel") for r in doc["reports"])
            file_workers = doc.get("file_workers", {})
            failures += [n for n, ph in executed.items() if any(r["outcome"] == "failed" for r in ph)]
        # Ledger r2 row 13: whether each split module really went out to two or more workers (timing, never the verdict;
        # a no-op split — e.g. xdist's private scheduler hook changed — is a warning).
        landed = {}
        for f in sorted(in_parallel):
            if key_of[f] in summary["split"]:
                seen = file_workers.get(f)
                landed[key_of[f]] = sorted(seen) if isinstance(seen, list) else ([seen] if seen else [])
                if len(landed[key_of[f]]) < 2:
                    summary["warnings"].append(f"split module {key_of[f]} ran on {len(landed[key_of[f]])} worker(s): the "
                                               f"split did not land (timing only)")
        summary["split_landed"] = landed
        if suite is not None:
            suites.append(suite)
            cases += lane_cases
        serial_options.extend(f"--ignore={file}" for file in parallel_files)

    serial_options.append(f"--stack-gate-docker-modules={evidence / 'docker-modules.json'}")
    serial_targets = [TESTS]
    if serial_order is not None:
        serial_targets = [key_of[f] for f in serial_order]
        serial_options = [o for o in serial_options if not o.startswith("--ignore=")]
    probes = [dict(summary["docker"]["probes"][0])] if summary["docker"]["probes"] else []
    serial_cases = []
    if stopped is None:
        summary["memory"].append(dict(memory_state(), at="serial start"))
        rc, wall, swept, drained = _run_phase("serial", evidence, serial_targets, serial_options)
        summary["memory"].append(dict(memory_state(), at="serial end"))
        summary["swept"]["serial"] = swept
        if drained:
            problems.append(drained)
        summary["lanes"]["serial"].update(rc=rc, wall_s=wall)
        if wall > policy["serial_warn_seconds"]:
            summary["warnings"].append(f"serial lane took {wall:.0f} s (> {policy['serial_warn_seconds']} s configured)")
        doc, suite, serial_cases, executed = _verify_lane("serial", evidence, rc, serial_ids, serial_skips, canonical,
                                                          problems)
        lane_exits["serial"] = dict(rc=rc)
        if doc is not None:
            reports.extend(dict(r, lane="serial") for r in doc["reports"])
            probes += doc.get("docker_probes", [])
            failures += [n for n, ph in executed.items() if any(r["outcome"] == "failed" for r in ph)]
        if suite is not None:
            suites.append(suite)
    else:
        summary["lanes"]["serial"].update(rc=None, wall_s=None, skipped=stopped)
    probes.append(docker_probe("end"))
    summary["docker"].update(probes=probes, outages=outage_windows(probes),
                             failures=attribute(failures, probes, set(docker_modules)))

    combined = defaultdict(list)
    for report in reports:
        combined[report["nodeid"]].append(report)
    problem = _counts_problem(selected, combined.keys(), "combined suite executed IDs")
    if problem:
        problems.append(problem)
    summary["failed_tests"] = sorted(failures)
    # Ledger r2 row 10: a Docker-required run with a recorded outage window is never a PASS (and never retried): green tests
    # beside a daemon that went away prove nothing about the Docker-lane modules.
    docker = dict(required=summary["docker"]["required"], outages=summary["docker"]["outages"])
    if docker["required"] and docker["outages"] and not problems and not failures:
        problems.append(f"a Docker outage was recorded during a Docker-required run ({len(docker['outages'])} window(s)): "
                        f"never a PASS, never a retry")
    summary["problems"] = problems
    verdict = "INCOMPLETE" if problems else ("FAIL" if failures else "PASS")
    summary["verdict"] = verdict
    # `lane_exits` + each report's `lane`: what the gate re-derives the verdict from (ledger row 2), never this one.
    lanes_doc = dict(verdict=verdict, mode=summary["mode"], workers=budget, order_seed=order_seed, docker=docker,
                     selected=selected, collection_skips=skips, lane_exits=lane_exits,
                     modules=_module_rows(plan, reports, file_workers, key_of), reports=reports, parallel_order=parallel_files,
                     serial_order=[key_of[f] for f in serial_order] if serial_order is not None else None)
    (evidence / LANES).write_text(json.dumps(lanes_doc, indent=1) + "\n", encoding="utf-8")
    summary["evidence"] = {LANES: _sha256(evidence / LANES)}
    if problems:
        return None
    final_xml = evidence / "merged.xml"
    _merge_junit(final_xml, suites, cases + serial_cases + collect_xml.findall("testcase"))
    merge_problems = []
    _read_junit(final_xml, combined, skips, merge_problems)
    if merge_problems:
        problems += merge_problems
        summary["verdict"] = "INCOMPLETE"
        return None
    return final_xml


ORDER_SEED_FLAG = "--order-seed="


def main(argv=None):
    """`python -m bench.stack_suite -q -p no:cacheprovider --junitxml=PATH bench/tests/` (the push gate's exact argv).
    Validation only (ledger r2 row 14, AC3): `--order-seed=N` before `bench/tests/` shuffles the module order of both lanes
    (seed recorded); an oversubscribed run sets `MLX_STACK_GATE_WORKERS` above the policy's count (up to `max_workers`). The
    gate never passes either: it re-checks the receipt (`local_gate._stack_suite_facts`)."""
    args = list(sys.argv[1:] if argv is None else argv)
    order_seed = None
    if len(args) == 6 and args[4].startswith(ORDER_SEED_FLAG):
        if not re.fullmatch(r"[0-9]+", args[4][len(ORDER_SEED_FLAG):]):
            print(f"{ORDER_SEED_FLAG}N: N must be a non-negative integer")
            return 2
        order_seed = int(args.pop(4)[len(ORDER_SEED_FLAG):])
    if (len(args) != 5 or tuple(args[:3]) != PYTEST_ARGS or args[-1] != TESTS
            or not args[3].startswith("--junitxml=") or not args[3].split("=", 1)[1]):
        print(f"usage: python -m bench.stack_suite {' '.join(PYTEST_ARGS)} --junitxml=PATH [{ORDER_SEED_FLAG}N] {TESTS}")
        return 2
    junit = Path(args[3].split("=", 1)[1]).resolve()
    evidence = junit.with_suffix(".stack-suite")
    summary = dict(mode="refused", verdict="REFUSED", topology=topology(), worker_budget=None, xdist_workers=0,
                   runner=runner_hashes(), lanes={}, warnings=[], problems=[], memory=[], swept={},
                   docker=dict(required=os.environ.get(DOCKER_ENV) == "required", probes=[]), order_seed=order_seed)
    if order_seed is not None:
        summary["warnings"].append(f"validation run: module order shuffled with seed {order_seed} (never a push-gate run)")
    if not os.environ.get(RUN_TOKEN_ENV):
        os.environ[RUN_TOKEN_ENV] = uuid.uuid4().hex   # children inherit it: the survivor sweep finds them by it
    t0 = time.monotonic()
    final = None
    started = False
    try:
        policy = stack_lanes.load_policy()
        quarantine = {}
        if os.environ.get(QUARANTINE_ENV):
            path = Path(os.environ[QUARANTINE_ENV])
            quarantine = stack_lanes.load_quarantine(path)
            summary["quarantine"] = dict(present=path.is_file(), modules=sorted(quarantine),
                                         sha256=_sha256(path) if path.is_file() else None)
        budget = worker_budget(os.environ.get(WORKERS_ENV), policy)
        summary.update(mode="parallel" if budget > 1 else "serial", worker_budget=budget,
                       workers_configured=policy["workers"], workers_source="env" if os.environ.get(WORKERS_ENV) else "policy")
        if budget > policy["workers"]:
            summary["warnings"].append(f"validation run: {budget} workers, above the configured {policy['workers']} "
                                       f"(oversubscribed; never a push-gate run)")
        if junit.exists():
            raise SuiteError("the official JUnit path already exists")
        evidence.mkdir()
        start = docker_probe("start")
        summary["docker"]["probes"].append(start)
        if summary["docker"]["required"] and not start["ok"]:
            raise SuiteError(f"the Docker daemon is unreachable at the start ({start['detail']}): refused")
        started = True
        final = _qualify(evidence, junit, budget, policy, summary, order_seed, quarantine)
    except (SuiteError, stack_lanes.PolicyError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            ET.ParseError) as exc:
        summary["problems"].append(f"{type(exc).__name__}: {exc}")
        if started or summary["verdict"] in ("PASS", "FAIL"):
            summary["verdict"] = "INCOMPLETE"      # the run had started: a failure from here on is never a refusal
        print(f"[stack_suite] FAIL: {exc}", flush=True)
        final = None
    summary["wall_s"] = round(time.monotonic() - t0, 1)
    try:
        if evidence.is_dir():
            (evidence / RECEIPT).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[stack_suite] FAIL: suite receipt not written: {exc}", flush=True)
        final = None
        summary["verdict"] = "INCOMPLETE"
    for problem in summary["problems"][:20]:
        print(f"[stack_suite] incomplete run: {problem}", flush=True)
    brief = {k: summary.get(k) for k in ("verdict", "mode", "worker_budget", "xdist_workers", "lanes", "wall_s", "warnings")}
    brief["failed_tests"] = len(summary.get("failed_tests", []))
    print("[stack_suite] " + json.dumps(brief), flush=True)
    if final is not None:
        # Publish the validated JUnit last. Keep the copy in evidence for qualification.
        pending = evidence / "publish.xml"
        shutil.copyfile(final, pending)
        pending.replace(junit)
    return 0 if summary["verdict"] == "PASS" and final is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
