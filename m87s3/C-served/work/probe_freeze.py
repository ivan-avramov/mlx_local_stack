"""Freeze stage-2's two models with the real tokenizer: base module (HEAD) vs candidate; print the schedule shas."""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["HF_HUB_OFFLINE"] = "1"
ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "benchmark"))
from bench import m87_s2_served as CAND  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402

spec = importlib.util.spec_from_file_location("bench.s2_base", str(ROOT.parent / "C-served" / "work" / "s2_base.py"))
BASE = importlib.util.module_from_spec(spec)
sys.modules["bench.s2_base"] = BASE
spec.loader.exec_module(BASE)

for model in sys.argv[1:]:
    res = {}
    for name, mod in (("base", BASE), ("cand", CAND)):
        d = Path(tempfile.mkdtemp(prefix="ck-freeze-"))
        out = d / "schedule.json"
        rc = mod.cmd_freeze(SimpleNamespace(model=model, out=str(out), registry=None, tokenizer_factory=None))
        res[name] = (rc, s34.sha256_file(out) if out.exists() else None)
    print(model, res, "SAME" if res["base"] == res["cand"] else "DIFFERENT")
