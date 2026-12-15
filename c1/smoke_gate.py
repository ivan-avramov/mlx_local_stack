"""Mechanical gate on the C1b smoke (b1 V_T --limit 5): complete, 5 rows, no placement refusal, no precondition problem,
>= 4 crossed_vt, >= 4 finish_reason stop. Exit 0 pass, 1 fail (prints why)."""
import json, sys
from pathlib import Path
sys.path.insert(0, "$STACK_REPO/benchmark")
from bench import m86_w4_c1 as C
rec = json.loads(Path(sys.argv[1]).read_text())
rows = rec.get("rows") or []
why = []
if rec.get("status") != "complete": why.append(f"status {rec.get('status')} {rec.get('abort')}")
if len(rows) != 5: why.append(f"{len(rows)} rows")
ref = [r.get("item") for r in rows if (r.get("placement") or {}).get("refused")]
if ref: why.append(f"placement refused {ref}")
pre = [r.get("item") for r in rows if "route_delta" in r and C.row_preconditions(r)]
if pre: why.append(f"preconditions {pre}")
if sum(1 for r in rows if r.get("crossed_vt") is True) < 4: why.append("crossed_vt < 4 / 5")
if sum(1 for r in rows if r.get("finish_reason") == "stop") < 4: why.append("stop < 4 / 5")
print(json.dumps({"rows": [{k: r.get(k) for k in ("item", "prompt_tokens", "completion_tokens", "finish_reason", "crossed_vt")} for r in rows], "why": why}))
sys.exit(1 if why else 0)
