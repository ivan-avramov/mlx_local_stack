"""M87 stage 2, Part S: the start-up hook that loads the witness (`../m87_s2_witness.py`) into the model worker.

Only `m87_s2_served run --arm apc --witness` puts this directory on PYTHONPATH, which the router passes to every process
it starts. Here nothing happens unless the process is the model worker (`mlx_vlm.server`, as a script or `-m`); there
the witness is loaded by path (nothing of this repository joins sys.path) and armed: it wraps the pool once the fork's
modules are imported, and a missing function or another signature raises there, so the worker does not start. Any other
`sitecustomize` on the path is run after this one, as it would have been without it.
"""
import importlib.machinery
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


_VALUED = ("-X", "-W", "--check-hash-based-pycs")     # interpreter options whose value is the next word


def _is_worker(argv) -> bool:
    skip = False
    for i, a in enumerate(argv[1:], 1):
        if skip:
            skip = False
            continue
        if a == "-m":
            return i + 1 < len(argv) and argv[i + 1] == "mlx_vlm.server"
        if a == "-c":                   # a command, not the worker
            return False
        if a in _VALUED:
            skip = True
            continue
        if a.startswith("-"):
            continue
        return os.path.basename(a) == "mlx_vlm.server"
    return False


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


if _is_worker(list(getattr(sys, "orig_argv", None) or sys.argv)):
    _load("m87_s2_witness", os.path.join(os.path.dirname(_HERE), "m87_s2_witness.py")).arm()

_other = importlib.machinery.PathFinder.find_spec("sitecustomize", [p for p in sys.path
                                                                    if os.path.abspath(p or ".") != _HERE])
if _other is not None and _other.origin and os.path.dirname(os.path.abspath(_other.origin)) != _HERE:
    _load("_sitecustomize_next", _other.origin)
