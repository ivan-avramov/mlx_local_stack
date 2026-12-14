"""Census plugin (session 38, scratch): log each test module that reaches a real host process scan."""
import os, json, subprocess, threading
_cur = {"node": None}
_out = os.environ["SCAN_CENSUS_OUT"]
_lock = threading.Lock()
import traceback
def _caller():
    for fr in reversed(traceback.extract_stack()[:-3]):
        f = fr.filename
        if "/benchmark/" in f and "/tests/" not in f and "scancensus" not in f:
            return f.split("/benchmark/")[1] + ":" + fr.name
    for fr in reversed(traceback.extract_stack()[:-3]):
        if "/tests/" in fr.filename:
            return "test:" + fr.filename.split("/tests/")[1] + ":" + fr.name
    return "?"
def _log(kind, detail=""):
    detail = (detail + " " if detail else "") + "@" + _caller()
    node = _cur["node"] or os.environ.get("SCAN_CENSUS_NODE") or "<outside-test>"
    with _lock, open(_out, "a") as f:
        f.write(json.dumps({"node": node, "kind": kind, "detail": detail, "pid": os.getpid()}) + "\n")
def _wrap(mod, name, kind):
    real = getattr(mod, name)
    def w(*a, **k):
        _log(kind)
        return real(*a, **k)
    w.__wrapped_census__ = real
    setattr(mod, name, w)
try:
    import psutil
    _wrap(psutil, "pids", "psutil.pids")
    _wrap(psutil, "process_iter", "psutil.process_iter")
except ImportError:
    pass
_SCAN = {"ps", "pgrep", "pkill", "lsof", "killall"}
_real_init = subprocess.Popen.__init__
def _popen_init(self, args, *a, **k):
    try:
        argv0 = args if isinstance(args, str) else (args[0] if args else "")
        base = os.path.basename(str(argv0).split()[0]) if argv0 else ""
        if base in _SCAN:
            _log("exec", base)
    except Exception:
        pass
    return _real_init(self, args, *a, **k)
subprocess.Popen.__init__ = _popen_init
def pytest_runtest_protocol(item, nextitem):
    _cur["node"] = item.nodeid
    os.environ["SCAN_CENSUS_NODE"] = item.nodeid
def pytest_runtest_logfinish(nodeid, location):
    _cur["node"] = None
    os.environ.pop("SCAN_CENSUS_NODE", None)
