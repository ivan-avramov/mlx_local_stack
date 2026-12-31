"""Shared harness for the C432 frozen tests: a toy stack tree, the gate driven as the push gate drives it, observers.

INTERFACES THE SPECIFICATION LEAVES TO THE IMPLEMENTER (every guess is isolated here; adjust only these names):

* ``APPROVE_ARGV`` / ``SERIAL_ARGV`` — the command that records an approval (module -> parallel lane, bound to a content hash of
  the module and its transitive in-repo imports) and that records a module as serial with a reason. Run with ``cwd`` = the toy
  ``benchmark/`` directory, ``PYTHONPATH`` = that directory, the module paths relative to it as trailing arguments.
* ``LANE_MANIFEST_GLOB`` — a file in the gate's evidence directory (``<junit stem>.stack-suite/``) holding the per-module
  lane / worker / outcome manifest.
* ``INCOMPLETE_WORD`` / ``STALE_WORD`` / ``OUTAGE_WORD`` — a lower-case word the gate prints (or keeps in its evidence) for an
  incomplete-run FAIL, a stale approval and a Docker outage window.
* ``FAKE_DOCKER`` — the gate probes the Docker daemon at ``$DOCKER_HOST``; the toy runs point it at an in-test HTTP-over-unix
  server that answers every request 200.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from importlib.util import find_spec
from pathlib import Path

BENCH = Path(__file__).resolve().parents[3]          # .../benchmark
REPO = BENCH.parent

APPROVE_ARGV = ("-m", "bench.stack_lanes", "approve")
SERIAL_ARGV = ("-m", "bench.stack_lanes", "serial")
LANE_MANIFEST_GLOB = "*lane*.json"
INCOMPLETE_WORD = "incomplete"
STALE_WORD = "stale"
OUTAGE_WORD = "outage"
WORKERS_ENV = "MLX_STACK_GATE_WORKERS"
FIXED_PORT = 38417

# --------------------------------------------------------------------------- observers (the toy tree's conftest)
OBSERVER = '''\
import json, os, time
from pathlib import Path
import pytest

root = Path(os.environ["C432_ROOT"])
proof = root / "observations"


def _worker(config):
    return hasattr(config, "workerinput")


def _record(doc):
    proof.mkdir(exist_ok=True)
    with (proof / str(os.getpid())).open("a") as f:
        f.write(json.dumps(doc) + "\\n")


def pytest_sessionstart(session):
    if _worker(session.config):
        (root / "workers").mkdir(exist_ok=True)
        (root / "workers" / str(os.getpid())).touch()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    t0 = time.time()
    wid = item.config.workerinput["workerid"] if _worker(item.config) else None
    yield
    _record(dict(node=item.nodeid, pid=os.getpid(), worker=_worker(item.config), wid=wid, t0=t0, t1=time.time(),
                 wd=os.environ.get("STACK_WORKDIR")))
'''

CLEAN = '''\
import time
import pytest

@pytest.mark.parametrize("v", [1, 2], ids=["one space", "two::parts"])
def test_param(v):
    time.sleep(0.2)
    assert v > 0

@pytest.mark.skip(reason="toy item skip")
def test_skip():
    pass

@pytest.mark.xfail(strict=True, reason="toy expected failure")
def test_xfail():
    assert False

@pytest.mark.xfail(strict=False, reason="toy lax xpass")
def test_xpass_lax():
    pass

def test_runtime_skip():
    pytest.skip("toy runtime skip")

def test_tmp(tmp_path):
    (tmp_path / "f").write_text("x")
'''
MODULE_SKIP = 'import pytest\npytest.skip("toy module skip", allow_module_level=True)\n'
SLOW = "import time\n\ndef test_slow():\n    time.sleep(0.6)\n"
FAILING = '''\
import pytest

def test_fail_assert():
    assert 1 + 1 == 3, "toy assertion"

def test_fail_raise():
    raise ValueError("toy raise")

@pytest.fixture
def broken():
    raise RuntimeError("toy fixture error")

def test_error_in_setup(broken):
    pass

@pytest.mark.xfail(strict=True, reason="toy strict xpass")
def test_strict_xpass():
    pass

def test_still_passes():
    pass
'''

DOCKER_CHILD = (
    "import os, socket\\n"
    "h = os.environ['DOCKER_HOST']\\n"
    "if h.startswith('unix://'):\\n"
    "    s = socket.socket(socket.AF_UNIX); s.settimeout(3); s.connect(h[7:])\\n"
    "else:\\n"
    "    host, _, port = h.split('://', 1)[1].partition(':'); s = socket.create_connection((host, int(port)), timeout=3)\\n"
    "s.sendall(b'GET /_ping HTTP/1.0\\\\r\\\\n\\\\r\\\\n')\\n"
    "assert s.recv(64).startswith(b'HTTP')\\n"
)
VIOLATIONS = {
    "docker_socket": f'''\
import os, subprocess, sys

def test_reach_the_docker_daemon():
    if os.environ.get("DOCKER_HOST"):
        subprocess.run([sys.executable, "-c", "{DOCKER_CHILD}"], check=True)
''',
    "ps_child": "import subprocess\n\ndef test_ps():\n    subprocess.run(['ps', '-ax'], check=True, capture_output=True)\n",
    "ps_via_shell": "import subprocess\n\ndef test_ps_sh():\n    subprocess.run('ps -ax | head -1', shell=True, check=True, capture_output=True)\n",
    "ps_grandchild": ("import subprocess, sys\n\ndef test_ps_grandchild():\n    subprocess.run([sys.executable, '-c', "
                     "\"import subprocess; subprocess.run(['ps', '-ax'], check=True, capture_output=True)\"], check=True)\n"),
    "lsof_child": "import os, subprocess\n\ndef test_lsof():\n    subprocess.run(['lsof', '-p', str(os.getpid())], check=True, capture_output=True)\n",
    # `-a`: macOS pgrep excludes its own ancestors by default, so without it the match needed some OTHER python process on
    # the host (a box-dependent flake, S39); with it the test's own interpreter always matches. The scan itself is unchanged.
    "pgrep_child": "import subprocess\n\ndef test_pgrep():\n    subprocess.run(['pgrep', '-a', 'python'], check=True, capture_output=True)\n",
    "fixed_port_bind": (f"import socket\n\ndef test_bind_fixed_port():\n    s = socket.socket()\n"
                        f"    s.bind(('127.0.0.1', {FIXED_PORT}))\n    s.close()\n"),
    "real_workdir_write": ("import os\nfrom pathlib import Path\n\ndef test_write_real_workdir():\n"
                           "    Path(os.environ['C432_REAL_WD'], 'planted.txt').write_text('x')\n"),
    "real_workdir_read": ("import os\nfrom pathlib import Path\n\ndef test_read_real_workdir():\n"
                          "    assert Path(os.environ['C432_REAL_WD'], 'secret.txt').read_text() == 'real'\n"),
}
# Clean neighbours that must keep passing under every fence (the fences refuse violations, not ordinary work).
FENCE_CONTROLS = '''\
import os, socket, subprocess, sys
from pathlib import Path

def test_private_workdir_is_writable():
    wd = Path(os.environ["STACK_WORKDIR"])
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "mine.txt").write_text("x")
    assert (wd / "mine.txt").read_text() == "x"

def test_ephemeral_port_is_allowed():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.close()

def test_children_run():
    subprocess.run([sys.executable, "-c", "print(1)"], check=True, capture_output=True)
    subprocess.run(["echo", "x"], check=True, capture_output=True)
'''


# --------------------------------------------------------------------------- tree
def write_module(tests, rel, source):
    path = tests / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    for parent in path.parents:
        (parent / "__init__.py").touch()
        if parent == tests:
            break
    path.write_text(source)


def make_tree(root, files, *, conftest_extra=""):
    """A scratch copy of the gate code plus toy tests under ``<root>/benchmark/bench/tests``. Never discovers the outer suite."""
    bench = root / "benchmark"
    shutil.copytree(BENCH / "bench", bench / "bench", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copyfile(REPO / "pyproject.toml", root / "pyproject.toml")
    shutil.copytree(BENCH / "gate", bench / "gate")
    for lock in BENCH.glob("requirements-*.lock"):
        shutil.copyfile(lock, bench / lock.name)
    (bench / "gate/stack.skips.txt").write_text("")
    (bench / "bench/toy_lib.py").write_text("VALUE = 1\n")      # an in-repo `bench.*` import for approval-hash tests
    (bench / "bench/tests").mkdir()
    (bench / "bench/tests/__init__.py").touch()
    (bench / "conftest.py").write_text(OBSERVER + conftest_extra)
    for rel, source in files.items():
        write_module(bench / "bench/tests", rel, source)
    for name in ("home", "tmp", "work", "observations", "workers"):
        (root / name).mkdir(exist_ok=True)
    (root / "work/secret.txt").write_text("real")
    return bench


def module_path(rel):
    return f"bench/tests/{rel}"


# Delivery 4 (interface amendment): the candidate's interfaces, now built in. Approvals are entries of the toy tree's
# `bench/stack_gate_lanes.json` carrying the closure hash `python -m bench.stack_lanes hash` prints; the candidate probes Docker
# with a `docker info` CLI (a fake first on PATH, answering unless `<dirname $DOCKER_HOST>/cli-down` exists); the push gate's step
# sets MLX_STACK_GATE_DOCKER=required, so every toy run does.
POLICY = "bench/stack_gate_lanes.json"
CLASS_OF_REASON = {"docker": "a", "process": "b", "port": "c", "path": "d", "clock": "e"}
FAKEBIN = Path(tempfile.mkdtemp(prefix="c432bin"))
(FAKEBIN / "docker").write_text(
    '#!/bin/sh\nd=$(dirname "${DOCKER_HOST#unix://}")\n'
    'if [ -z "$DOCKER_HOST" ] || [ -e "$d/cli-down" ]; then echo "Cannot connect to the Docker daemon" >&2; exit 1; fi\n'
    'echo 24.0.0\n')
(FAKEBIN / "docker").chmod(0o755)


def _tool_env(bench):
    root = bench.parent
    return {"PATH": os.pathsep.join((str(FAKEBIN), str(Path(sys.executable).parent), os.defpath, "/usr/sbin", "/sbin")),
            "PYTHONPATH": str(bench), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
            "HOME": str(root / "home"), "TMPDIR": str(root / "tmp"), "STACK_WORKDIR": str(root / "work"),
            "C432_ROOT": str(root), "C432_REAL_WD": str(root / "work"), "GIT_CEILING_DIRECTORIES": str(root),
            "MLX_STACK_GATE_DOCKER": "required"}


def toy_policy(bench, **updates):
    path = bench / POLICY
    doc = json.loads(path.read_text())
    if not doc.get("toy"):
        doc = dict(toy=True, version=2, workers=2, max_workers=32, serial_warn_seconds=1800, approved={}, serial={})
    doc.update(updates)
    path.write_text(json.dumps(doc, indent=1))
    return doc


def lanes_cli(bench, *argv):
    """Run `python -m bench.stack_lanes <argv>` in the toy tree (delivery 7: the v2 interface)."""
    return subprocess.run([sys.executable, "-m", "bench.stack_lanes", *argv], cwd=bench, env=_tool_env(bench),
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)


def approve(bench, *modules, refresh=True):
    """Two-level approval through the candidate's CLI: `approve` each module (own hash), then `refresh-shared` (the shared
    fingerprint), unless refresh=False."""
    doc = toy_policy(bench)
    files = [module_path(m) for m in modules if (bench / module_path(m)).is_file()]   # a tree may lack some listed modules
    for file in files:
        doc["serial"].pop(file, None)
    toy_policy(bench, **doc)
    if files:
        out = lanes_cli(bench, "approve", "--by", "tester", "--reason", "toy approval", *files)
        assert out.returncode == 0, out.stderr
    if refresh:
        out = lanes_cli(bench, "refresh-shared", "--by", "tester")
        assert out.returncode == 0, out.stderr


def mark_serial(bench, reason, *modules):
    doc = toy_policy(bench)
    for m in modules:
        file = module_path(m)
        doc["approved"].pop(file, None)
        doc["serial"][file] = {"class": CLASS_OF_REASON[reason], "reason": f"toy {reason}"}
    toy_policy(bench, **doc)


def edit_module(bench, rel, suffix="\n# changed after approval\n"):
    path = bench / "bench/tests" / rel if not rel.startswith("bench/") else bench / rel
    path.write_text(path.read_text() + suffix)


# --------------------------------------------------------------------------- fake Docker daemon
class FakeDocker:
    """HTTP over a unix socket; answers 200 while `down_marker` does not exist, else refuses (closes the socket)."""

    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="c432d"))
        self.path = self.dir / "d.sock"
        self.down_marker = self.dir / "down"
        self.host = f"unix://{self.path}"
        self._server = None
        self._thread = None
        self.start()

    def start(self):
        (self.dir / "cli-down").unlink(missing_ok=True)        # the fake `docker info` answers again
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b"OK" if self.path.endswith("_ping") else b"{}"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_HEAD = do_POST = do_GET

            def log_message(self, *a):
                pass

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self._server = Server(str(self.path), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        (self.dir / "cli-down").touch()                        # the fake `docker info` refuses
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self.path.unlink(missing_ok=True)

    def close(self):
        self.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


def watch_outage(daemon, stop):
    """Take the daemon down while its marker exists. Returns the thread."""
    def loop():
        down = False
        while not stop.is_set():
            wants = daemon.down_marker.exists()
            if wants and not down:
                daemon.stop()
                down = True
            elif down and not wants:
                daemon.start()
                down = False
            time.sleep(0.05)
        if down:
            daemon.start()
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t


# --------------------------------------------------------------------------- running
def scheduler_path(tmp_path_factory):
    """Dependencies of nested coordinators (xdist) when the outer interpreter has none; None when it has them."""
    if all(find_spec(name) is not None for name in ("xdist", "execnet")):
        return None
    target = tmp_path_factory.mktemp("c432-scheduler")
    subprocess.run(["uv", "pip", "install", "--no-deps", "--python", sys.executable, "--target", str(target), "-r",
                    str(BENCH / "requirements-stack-gate.lock")], check=True, timeout=120)
    return target


@dataclass
class Result:
    rc: int
    out: str
    junit: Path
    evidence: Path
    root: Path

    @property
    def evidence_text(self):
        parts = [self.out]
        if self.evidence.is_dir():
            for p in sorted(self.evidence.rglob("*")):
                if p.is_file() and p.stat().st_size < 5_000_000:
                    try:
                        parts.append(p.read_text(errors="replace"))
                    except OSError:
                        pass
        return "\n".join(parts).lower()


def run_gate(bench, workers, *, scheduler=None, daemon=None, extra_env=None, control=False, junit_name=None, timeout=420,
             entry_code=None):
    """The gate exactly as the push gate invokes it (``python -m bench.stack_suite -q -p no:cacheprovider --junitxml=P bench/tests/``);
    ``control=True`` is plain serial pytest on the same tree (the reference)."""
    root = bench.parent
    env = _tool_env(bench)
    if scheduler is not None:
        env["PYTHONPATH"] = os.pathsep.join((str(scheduler), str(bench)))
    if daemon is not None:
        env["DOCKER_HOST"] = daemon.host
    if workers is not None:
        env[WORKERS_ENV] = str(workers)
    env.update(extra_env or {})
    junit = root / (junit_name or ("control.xml" if control else ".gate-junit.xml"))
    entry = ["-m", "pytest", "-p", "no:xdist"] if control else ["-m", "bench.stack_suite"]
    if entry_code is not None:       # delivery 7: the same invocation through a stub that patches the suite first (`sys.argv[1:]`)
        entry = ["-c", entry_code]
    argv = [sys.executable, *entry, "-q", "-p", "no:cacheprovider", f"--junitxml={junit}", "bench/tests/"]
    log = root / (junit.name + ".out")
    with log.open("w") as out, subprocess.Popen(argv, cwd=bench, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                                stderr=subprocess.STDOUT, start_new_session=True) as child:
        try:
            rc = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            raise
    return Result(rc, log.read_text(errors="replace"), junit, junit.with_suffix(".stack-suite"), root)


def reset_observations(root):
    for d in ("observations", "workers"):
        for p in (root / d).iterdir():
            p.unlink()


def items(root):
    """Every executed item (one record per node, per process), ordered by start time."""
    rows = []
    for path in (root / "observations").iterdir():
        rows += [json.loads(line) for line in path.read_text().splitlines()]
    return sorted(rows, key=lambda r: r["t0"])


def file_of(node):
    return node.split("::", 1)[0]


# --------------------------------------------------------------------------- outcomes
def _normal(text):
    import re
    return re.sub(r"^\S+\.py:\d+: ", "", (text or "").strip().splitlines()[0] if (text or "").strip() else "")


def outcomes(junit):
    """node (classname, name) -> multiset of outcome records: (tag, type, normalised first message line)."""
    out = {}
    for case in ET.parse(junit).iter("testcase"):
        kinds = tuple(sorted((c.tag, c.get("type") or "", _normal(c.get("message"))) for c in case
                             if c.tag in {"skipped", "failure", "error"})) or (("passed", "", ""),)
        out.setdefault((case.get("classname"), case.get("name")), []).append(kinds)
    return {k: sorted(v) for k, v in out.items()}


def failing(junit):
    return {k for k, v in outcomes(junit).items() if any(t in ("failure", "error") for kinds in v for t, _, _ in kinds)}


def lane_of(rows, module):
    """Observed lane of a module: {'parallel'} / {'serial'} / both (a bug) — from the observer, not from the gate."""
    return {("parallel" if r["worker"] else "serial") for r in rows if file_of(r["node"]).endswith(module)}


def no_overlap(rows):
    par = [r for r in rows if r["worker"]]
    ser = [r for r in rows if not r["worker"]]
    if not par or not ser:
        return True
    return max(r["t1"] for r in par) <= min(r["t0"] for r in ser) or max(r["t1"] for r in ser) <= min(r["t0"] for r in par)


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_dead(pids, grace=3.0):
    end = time.time() + grace
    while time.time() < end and any(pid_alive(p) for p in pids):
        time.sleep(0.05)
    return [p for p in pids if pid_alive(p)]
