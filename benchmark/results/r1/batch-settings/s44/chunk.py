"""LG alone, then beside LS; the text of each goes to a file named by argv[1]."""
import json, re, sys
src = open(__file__.replace("chunk.py", "ask.py")).read()
sys.argv = [sys.argv[0], "Qwen3.8-27B-mlx-uniform-4bit", sys.argv[1]]
exec(src[: src.index('ask("Say hi."')])
exec("\n".join(l for l in src.splitlines() if re.match(r"^(G|LG|LS) = |^ask\(\"Say", l) or l.startswith("LG =") or l.startswith("LS =")))
out = {"LG_alone": ask(**LG)["text"], "LG_again": ask(**LG)["text"]}
if sys.argv[2] == "normal":
    b, a, w = pair(dict(LS, tokens=250), LG)   # LG is read while LS answers: 256-token pieces
    out["LG_beside"] = a["text"]
    print("beside: LS ttft", b["ttft"], "LG ttft", a["ttft"], "wall", w)
json.dump(out, open(__file__.replace("chunk.py", f"text-{sys.argv[2]}.json"), "w"))
print(sys.argv[2], "alone repeats:", out["LG_alone"] == out["LG_again"], flush=True)
