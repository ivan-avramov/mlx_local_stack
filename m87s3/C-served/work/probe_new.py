import os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, str(Path.cwd() / "benchmark"))
from bench import m87_s2_served as C
for m in C.MODELS[2:]:
    d = Path(tempfile.mkdtemp(prefix="ck-new-")); out = d / "s.json"
    try:
        rc = C.cmd_freeze(SimpleNamespace(model=m, out=str(out), registry=None, tokenizer_factory=None))
    except BaseException as e:
        rc = f"EXC {type(e).__name__}: {str(e)[:200]}"
    print(m, rc, out.exists())
