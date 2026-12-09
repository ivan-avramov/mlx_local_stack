"""Child-process bootstrap for the S34-P8 tests (not a test). Seams, all outside the instrument's own code:

  1. HTTP: connects to 127.0.0.1:8000 / :8091 are redirected to the in-process fake servers; every other connect is blocked
     (`HERMETIC-GUARD`).
  2. Process facts: a fake `psutil` module (`process_iter`, `Process.cmdline/cwd/environ/ppid/net_connections`,
     `CONN_LISTEN`, the exception classes) answering from the facts file `$S34_FACTS`, re-read at every call so a test can change
     the box mid-run. `bench.provenance` reads processes through psutil, and `lsof` through `subprocess.run`, both fed by it.
  3. `subprocess.run` for `lsof` (from the same facts) and `pmset` (from the facts' power block); every other command (git, ...)
     runs for real.
  4. `time.sleep` is capped (the idle gap of the continuation fixture is a fixture property, not something to wait for).
"""
import collections
import json
import os
import runpy
import socket
import subprocess
import sys
import time
import types

R = int(os.environ["S34_FAKE_ROUTER_PORT"])
W = int(os.environ["S34_FAKE_WORKER_PORT"])
MAP = {8000: R, 8091: W, 8092: W}      # :8092 (the task model) is answered by the worker fake: /health only
LOOP = {"127.0.0.1", "localhost", "::1", "0.0.0.0", ""}


# ------------------------------------------------------------------------------------------------ 1. HTTP
def _rewrite(addr):
    if isinstance(addr, tuple) and len(addr) >= 2 and isinstance(addr[1], int):
        host, port = addr[0], addr[1]
        if host in LOOP and port in MAP and len(addr) == 2:
            return ("127.0.0.1", MAP[port])
        if host in LOOP and port in (R, W) and port and len(addr) == 2:
            return addr
        print(f"HERMETIC-GUARD blocked connect to {addr}", file=sys.stderr, flush=True)
        raise ConnectionRefusedError(f"blocked {addr}")
    return addr


_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex
socket.socket.connect = lambda self, addr: _connect(self, _rewrite(addr))
socket.socket.connect_ex = lambda self, addr: _connect_ex(self, _rewrite(addr))


# ------------------------------------------------------------------------------------------------ 2. psutil
def _facts():
    p = os.environ.get("S34_FACTS")
    if p and os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return {"procs": {}, "listeners": {}, "power": {}}


psutil = types.ModuleType("psutil")


class Error(Exception):
    pass


class NoSuchProcess(Error):
    pass


class ZombieProcess(NoSuchProcess):
    pass


class AccessDenied(Error):
    pass


_Addr = collections.namedtuple("addr", "ip port")
_Conn = collections.namedtuple("conn", "status laddr")


class Process:
    def __init__(self, pid):
        if str(pid) not in _facts()["procs"]:
            raise NoSuchProcess(pid)
        self.pid = int(pid)
        self.info = {}

    def _p(self):
        p = _facts()["procs"].get(str(self.pid))
        if p is None:
            raise NoSuchProcess(self.pid)
        return p

    def cmdline(self):
        return list(self._p()["argv"])

    def cwd(self):
        return self._p()["cwd"]

    def environ(self):
        env = self._p().get("env")
        if env is None:
            raise AccessDenied(self.pid)
        return dict(env)

    def ppid(self):
        return self._p().get("ppid", 1)

    def net_connections(self, kind="inet"):
        out = []
        for port, pids in _facts().get("listeners", {}).items():
            if self.pid in pids:
                out.append(_Conn("LISTEN", _Addr("127.0.0.1", int(port))))
        return out

    connections = net_connections

    def open_files(self):
        return [_OpenFile(p, 3) for p in self._p().get("open_files", [])]

    def memory_maps(self, grouped=True):
        return [types.SimpleNamespace(path=p, rss=0) for p in self._p().get("open_files", [])]


_OpenFile = collections.namedtuple("openfile", "path fd")


def process_iter(attrs=None):
    for pid, p in list(_facts()["procs"].items()):
        proc = Process(int(pid))
        proc.info = {"pid": int(pid), "cmdline": list(p["argv"])}
        yield proc


psutil.Error, psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied = Error, NoSuchProcess, ZombieProcess, AccessDenied
psutil.Process, psutil.process_iter, psutil.CONN_LISTEN = Process, process_iter, "LISTEN"
sys.modules["psutil"] = psutil

# ------------------------------------------------------------------------------------------------ 3. lsof / pmset
_run = subprocess.run


def _fake_run(args, *a, **kw):
    if isinstance(args, (list, tuple)) and args and os.path.basename(str(args[0])) == "lsof":
        port = next((str(x).split("TCP:")[1] for x in args if str(x).startswith("-iTCP:")), None)
        pids = _facts().get("listeners", {}).get(port, [])
        out = ""
        for pid in pids:
            out += f"p{pid}\n"
            if any(str(x) == "-Fpn" for x in args):
                out += f"n127.0.0.1:{port}\n"
        return subprocess.CompletedProcess(args, 0 if pids else 1, out, "")
    if isinstance(args, (list, tuple)) and args and os.path.basename(str(args[0])) == "pmset":
        pw = _facts().get("power", {})
        if "ac" in args:
            out = f"Wattage = {pw.get('wattage', 140)}W\nCurrent = 4000mA\nVoltage = {pw.get('voltage_mv', 28000)}mV\n"
        else:
            src = "AC Power" if pw.get("on_ac", True) else "Battery Power"
            out = f"Now drawing from '{src}'\n -InternalBattery-0 (id=1)\t{pw.get('battery', 85)}%; charging; 1:00 remaining present: true\n"
        return subprocess.CompletedProcess(args, 0, out, "")
    return _run(args, *a, **kw)


subprocess.run = _fake_run

# ------------------------------------------------------------------------------------------------ 4. sleep
_sleep = time.sleep
time.sleep = lambda s: _sleep(min(float(s), 0.005))

sys.argv = ["s34_carry_over", *sys.argv[1:]]
_diag = os.environ.get("S34_DIAG_REPLACE")
if _diag:
    # DIAGNOSTIC ONLY (off in every verdict run): apply source replacements to the candidate IN MEMORY, to separate failures caused
    # by one known defect from the rest. Nothing is written; the candidate file is untouched.
    _path = os.path.join(os.environ["S34_BENCH"], "bench", "s34_carry_over.py")
    _src = open(_path).read()
    for _old, _new in json.loads(_diag):
        assert _src.count(_old) == 1, f"diagnostic replacement does not match exactly once: {_old[:60]!r}"
        _src = _src.replace(_old, _new)
    _g = {"__name__": "__main__", "__file__": _path, "__package__": "bench"}
    exec(compile(_src, _path, "exec"), _g)
else:
    runpy.run_module("bench.s34_carry_over", run_name="__main__", alter_sys=True)
