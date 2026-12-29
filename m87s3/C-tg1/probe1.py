import sys
sys.path.insert(0, "benchmark")
from bench import m87_s3_tg1 as M

items = [f"m::python/p{i}" for i in range(40)]
ship = {s: {i: 1 for i in items} for s in ("s1", "s2")}
ship["s2"] = {i: int(n >= 20) for n, i in enumerate(items)}
apc = {"s1": {i: int(n >= 20) for n, i in enumerate(items)}, "s2": {i: 1 for i in items}}
for ss in (["s1"], ["s2"], ["s1", "s2"]):
    r = M.paired(ship, apc, ss)
    print(ss, r["delta"], r["verdict"]["verdict"], r["verdict"].get("loss_bound_pp"))
