"""Overlapping requests with mixed settings, compared with the same requests alone."""
import json, sys, threading, time, urllib.request
MODEL = sys.argv[1]
STORY = "Write a short story about a lighthouse keeper who finds a letter."
LONG = " ".join(f"Item {i}: the {('red','blue','green')[i%3]} crate holds {i*7%101} bolts." for i in range(1500)) + " "
def ask(prompt, tokens=300, started=None, **settings):
    body = {"model": MODEL, "stream": True, "stream_options": {"include_usage": True}, "max_tokens": tokens,
            "enable_thinking": False, "messages": [{"role": "user", "content": prompt}], **settings}
    req = urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    text, first, n, t0 = "", None, 0, time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        for line in r:
            if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]": continue
            d = json.loads(line[6:])
            if d.get("error"): raise RuntimeError(str(d["error"])[:300])
            n = (d.get("usage") or {}).get("completion_tokens", n) or n
            for c in d.get("choices") or []:
                delta = c.get("delta") or {}
                piece = (delta.get("content") or "") + (delta.get("reasoning") or delta.get("reasoning_content") or "")
                if piece:
                    if first is None:
                        first = time.time()
                        if started: started.set()
                    text += piece
    end = time.time()
    return dict(text=text, n=n, ttft=round(first - t0, 2), tps=round((n - 1) / (end - first), 1), wall=round(end - t0, 1))
def pair(a, b, wait_first=True):
    """Start b once a has begun to answer (or at once), so that they overlap."""
    out, ev = {}, threading.Event()
    def go(name, spec, started=None):
        try: out[name] = ask(started=started, **spec)
        except Exception as e: out[name] = dict(text=f"ERROR {type(e).__name__}: {e}", n=0, tps=0, ttft=0, wall=0)
        ev.set()
    t = time.time(); ta = threading.Thread(target=go, args=("a", a, ev)); ta.start()
    if wait_first: ev.wait(600)
    tb = threading.Thread(target=go, args=("b", b)); tb.start(); ta.join(); tb.join()
    return out["a"], out["b"], round(time.time() - t, 1)
ask("Say hi.", 4, temperature=0.0)
G = dict(prompt=STORY, temperature=0.0); S = dict(prompt=STORY, temperature=0.9, top_p=0.95, seed=7); S2 = dict(S, seed=8)
LG = dict(prompt=LONG + "Which item has the most bolts? Explain.", temperature=0.0, tokens=120)
LS = dict(prompt=LONG + "Describe the crates as a poem.", temperature=0.9, seed=7, tokens=120)
ref = {k: ask(**v) for k, v in dict(G=G, S=S, S2=S2, LG=LG, LS=LS).items()}
print("alone:", {k: (v["n"], v["ttft"], v["tps"]) for k, v in ref.items()}, flush=True)
print("alone, repeated: greedy same", ask(**G)["text"] == ref["G"]["text"], "sampled same", ask(**S)["text"] == ref["S"]["text"], flush=True)
def show(name, a, b, ra, rb, wall):
    print(f"{name}: first==alone {a['text']==ra['text']}  second==alone {b['text']==rb['text']}  second==greedy {b['text']==ref['G']['text']}  tps {a['tps']}/{b['tps']} ttft {a['ttft']}/{b['ttft']} wall {wall}", flush=True)
    for x in (a, b):
        if x["text"].startswith("ERROR"): print("   ", x["text"], flush=True)
a, b, w = pair(G, S); show("greedy then sampled", a, b, ref["G"], ref["S"], w)
a, b, w = pair(S, G); show("sampled then greedy", a, b, ref["S"], ref["G"], w)
a, b, w = pair(LG, LS, False); show("two long prompts, mixed", a, b, ref["LG"], ref["LS"], w)
for i in range(3):
    a, b, w = pair(S, S2, False)
    print(f"equal settings, two seeds: differ {a['text']!=b['text']}  n {a['n']}/{b['n']} tps {a['tps']}/{b['tps']} wall {w}", flush=True)
