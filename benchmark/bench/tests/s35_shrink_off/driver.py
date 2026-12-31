"""Child-process bootstrap for the S35-P2 tests (not a test).

It is the S34 bootstrap (`../s34_carry_over/driver.py`: socket redirect to the fake router / worker, fake `psutil` / `lsof` /
`pmset` fed from a facts file, capped sleep), executed unchanged except for three substitutions, plus three extra seams:

  - the module run is `$S35_MODULE` (default: the adapter's), not `bench.s34_carry_over`;
  - `time.sleep` is still capped, but every requested duration is appended (with `time.monotonic()`) to `$S35_SLEEP_LOG`;
  - a fake `transformers` (AutoTokenizer / AutoProcessor -> `faketok.FakeTokenizer`; each `from_pretrained` argument is appended to
    `$S35_TOK_LOG`), so tokenizer sizing needs no HF cache or network;
  - when `benchmark/spikes/m72_13_served_smoke.py` is absent (a sparse checkout), a fake of that TQ4 route-counter reader (reads the
    fake worker's /health) is registered, so the hermetic `run` can load it. When the file exists the real one is used.
"""
import json
import os
import sys
import time
import types
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
S34_DRIVER = HERE.parent / "s34_carry_over" / "driver.py"
BENCH = Path(os.environ["S34_BENCH"])

# --- fake transformers
from bench.tests.s35_shrink_off.faketok import FakeTokenizer  # noqa: E402

_tok_log = os.environ.get("S35_TOK_LOG")


def _loader(name, *a, **kw):
    if _tok_log:
        with open(_tok_log, "a") as f:
            f.write(json.dumps({"name": str(name), "args": [str(x) for x in a], "kwargs": {k: str(v) for k, v in kw.items()}}) + "\n")
    return FakeTokenizer(str(name))


_tf = types.ModuleType("transformers")
for _cls in ("AutoTokenizer", "AutoProcessor", "PreTrainedTokenizerFast", "PreTrainedTokenizer"):
    _o = types.SimpleNamespace(from_pretrained=staticmethod(_loader))
    setattr(_tf, _cls, _o)
sys.modules["transformers"] = _tf

# --- fake TQ4 route-counter reader when the real one is not checked out
if not (BENCH / "spikes" / "m72_13_served_smoke.py").exists():
    _m = types.ModuleType("m72_13_served_smoke")

    def worker_counts():
        with urllib.request.urlopen("http://127.0.0.1:8091/health", timeout=30) as r:
            d = json.load(r)
        t = d.get("tq4_attention") or {}
        return t.get("route_counts"), t.get("mode")

    def delta(a, b):
        a, b = a or {}, b or {}
        return {k: (b.get(k) or 0) - (a.get(k) or 0) for k in set(a) | set(b)}

    _m.worker_counts, _m.delta = worker_counts, delta
    sys.modules["m72_13_served_smoke"] = _m

# --- the S34 bootstrap, substituted
src = S34_DRIVER.read_text()
mod = os.environ["S35_MODULE"]
old_run = 'runpy.run_module("bench.s34_carry_over", run_name="__main__", alter_sys=True)'
old_sleep = "time.sleep = lambda s: _sleep(min(float(s), 0.005))"
assert src.count(old_run) == 1 and src.count(old_sleep) == 1, "the S34 driver changed shape: update this wrapper"
src = src.replace(old_run, f"runpy.run_module({mod!r}, run_name='__main__', alter_sys=True)")
sl = os.environ.get("S35_SLEEP_LOG")
new_sleep = ("def _logged_sleep(s):\n"
             "    import json as _j, time as _t\n"
             "    t0 = _t.monotonic()\n"
             f"    if {sl!r}:\n"
             f"        open({sl!r}, 'a').write(_j.dumps({{'s': float(s), 't': t0}}) + '\\n')\n"
             "    _sleep(min(float(s), 0.005))\n"
             "time.sleep = _logged_sleep")
src = src.replace(old_sleep, new_sleep)
exec(compile(src, str(S34_DRIVER), "exec"), {"__name__": "__main__", "__file__": str(S34_DRIVER)})
