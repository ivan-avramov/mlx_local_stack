import sys, json
sys.path.insert(0, "benchmark")
from bench import m87_s3_tg1 as M
doc = json.load(open("benchmark/bench/tests/fixtures/p586/export.json"))
print(doc.keys() if isinstance(doc, dict) else type(doc))
ms = M.assistant_messages(doc, "x")
print(len(ms), [ (m["id"], (m["tokens"] or {}).get("cache"), m["finish"], len(m["parts"])) for m in ms][:6])
em = M.export_messages(doc, "x")
print(len(em), [ [g[0] for g in e[1]] for e in em][:4])
print(set(type(m).__name__ for m in doc["messages"]), {m.get("type") for m in doc["messages"]})
# tool part shape
for m in doc["messages"]:
    for p in (m.get("content") or []):
        if p.get("type") == "tool":
            print({k: (type(v).__name__) for k, v in p.items()}); print(list((p.get("state") or {}).keys())); break
    else:
        continue
    break
