"""R1 served identity v0.5 (M87 stage 3, D 1): the recorder of where each prefill was cut, loaded into the model worker.

Loaded by `r1_cuts_hook/sitecustomize.py` (only `r1_identity run --apc-candidate` puts that directory on PYTHONPATH, on
both arms); in any other process it does nothing. Once `mlx_vlm.prefill_profile` is imported, its `from_env` is replaced
by one that returns a `CutRecorder`: it has the methods of the fork's `PrefillProfiler` (checked at install: a profiler
method the recorder lacks raises there, so the worker does not start), evaluates nothing, synchronises nothing and
publishes no active handle (the model's layer hooks stay off). It counts the tokens of every chunk the chunked prefill
loop runs (`generate/ar.py`) and, when the loop ends, writes one stderr line (the worker log):

  SABLE_R1_PREFILL {"chunks": [n, ...], "start": <offset before the first chunk>, "end": <offset after the last>,
                    "aborted": <bool>, "pid": <worker pid>}

The final prompt step (the tokens after `end`) is the served prompt length minus `end`.
"""
from __future__ import annotations

import importlib.abc
import json
import os
import sys

PREFIX = "SABLE_R1_PREFILL "
TARGET = "mlx_vlm.prefill_profile"


class CutRecorder:
    """The fork's PrefillProfiler surface; records chunk lengths only."""

    def __init__(self):
        self.chunks, self.start, self.end = [], None, None
        self.broken, self.reason, self.layer_open, self.terminal = False, "", False, False
        self.layers_entered, self.units, self._tokens = 0, 0, 0

    def begin_chunk(self, tokens, live_terminal=False):
        self._tokens = int(tokens)

    def begin_layers(self, n_exec, live_terminal=False):
        pass

    def clear_active(self):
        self.layer_open = False

    def enter_layer(self):
        pass

    def after_forward(self, prompt_cache):
        pass

    def exit_layer(self):
        pass

    def safe_mark(self, phase, *outputs):
        pass

    def layer_mark(self, phase, *outputs, live_if_nonterminal=()):
        pass

    def end_chunk(self, keys):
        if self.start is None:
            self.start = int(keys) - self._tokens
        self.chunks.append(self._tokens)
        self.end = int(keys)
        self.units += 1

    def finish(self, aborted=False):
        try:
            sys.stderr.write(PREFIX + json.dumps({"chunks": self.chunks, "start": self.start, "end": self.end,
                                                  "aborted": bool(aborted), "pid": os.getpid()}, sort_keys=True) + "\n")
            sys.stderr.flush()
        except Exception:  # noqa: BLE001 — reporting never takes generation down
            pass


def install(module) -> None:
    cls = getattr(module, "PrefillProfiler", None)
    if cls is None or not callable(getattr(module, "from_env", None)):
        raise RuntimeError(f"{TARGET}: no PrefillProfiler / from_env (the cuts recorder cannot record)")
    missing = sorted(n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")
                     and not hasattr(CutRecorder, n))
    if missing:
        raise RuntimeError(f"{TARGET}.PrefillProfiler has methods the cuts recorder lacks: {missing}")
    module.from_env = CutRecorder


class _After(importlib.abc.MetaPathFinder):
    """Runs the install right after the module has executed (nothing is imported early)."""

    def find_spec(self, name, path, target=None):
        if name != TARGET:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None and spec.loader is not None:
                real = spec.loader.exec_module

                def exec_module(module, real=real):
                    real(module)
                    sys.meta_path[:] = [f for f in sys.meta_path if f is not self]
                    install(module)
                spec.loader.exec_module = exec_module
                return spec
        return None


def arm() -> None:
    """The start-up hook's entry (the model worker only)."""
    if TARGET in sys.modules:
        install(sys.modules[TARGET])
    else:
        sys.meta_path.insert(0, _After())
    sys.stderr.write(PREFIX + json.dumps({"event": "armed", "pid": os.getpid()}) + "\n")
    sys.stderr.flush()
