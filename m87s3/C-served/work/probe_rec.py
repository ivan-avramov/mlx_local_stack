import ast, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()/"benchmark"/"bench"))
import r1_prefill_cuts as R
t = ast.parse(Path("../impl/mlx_vlm/prefill_profile.py").read_text())
for n in t.body:
    if isinstance(n, ast.ClassDef) and n.name == "PrefillProfiler":
        names = [f.name for f in n.body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")]
        print(names); print("missing", [x for x in names if not hasattr(R.CutRecorder, x)])
        attrs=[a.targets[0].id for a in n.body if isinstance(a, ast.Assign)]; print("class attrs", attrs)
