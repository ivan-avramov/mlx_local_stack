"""Token recertification of a candidate mlx-vlm against the committed records of the fork in service (C484).

  run:     bench.stl_recert unchanged, its r1 side = the candidate arm. Only the check that the L62 served records NAME
           the r1 side's forks is off (they name the fork in service, by design here); their served counts are still
           compared. The sha overrides make the driver label the run DIAGNOSTIC (exit 7).
  compare: every record's candidate ids digest (`r1.sha256`) must equal the committed record's, over the same bodies.
"""
import json, sys
from pathlib import Path


def rows(d):
    out = {}
    for f in sorted(Path(d).glob("*.jsonl")):
        if f.name == "tg-scan.jsonl":
            continue
        for line in f.open():
            r = json.loads(line)
            k = (r["model"], r["corpus"], r["kind"], str(r["item"]), r["mode"], r["body_sha256"])
            v = r.get("r1") or {}
            out[k] = (v.get("sha256"), v.get("n"), json.dumps(v.get("rejected"), sort_keys=True), r["status"])
    return out


if sys.argv[1] == "run":
    from bench import stl_recert as S
    S.anchor_pin_problems = lambda *a, **k: []
    sys.exit(S.main(["run", *sys.argv[2:]]))
base, cand, out = sys.argv[2:5]
b, c = rows(base), rows(cand)
diff = [k for k in b.keys() & c.keys() if b[k][:3] != c[k][:3]]
models = {}
for k in b.keys() | c.keys():
    m = models.setdefault(k[0], dict(records=0, equal=0, different=0, only_base=0, only_candidate=0, no_ids=0))
    m["records"] += 1
    if k not in c: m["only_base"] += 1
    elif k not in b: m["only_candidate"] += 1
    elif b[k][:3] != c[k][:3]: m["different"] += 1
    else:
        m["equal"] += 1
        m["no_ids"] += b[k][0] is None
ok = bool(models) and all(m["equal"] == m["records"] for m in models.values())
doc = dict(schema="recert-candidate/1", verdict="IDENTICAL" if ok else "DIFFERENT", models=models,
           examples=[list(k) for k in sorted(diff)[:20]])
Path(out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
print(json.dumps(doc, indent=1, sort_keys=True))
sys.exit(0 if ok else 3)
