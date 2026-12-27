"""M87 stage 3, A3: requests on /v1/completions decoded together, served. Usage: client.py <out.json> <text file> <worker log>.
Groups of two and three. Each next request is sent when the one before it has streamed its 5th token, so the overlap is by events, not by time.
Prompts of fixed character lengths, fixed seeds. Never graded."""
import json,sys,time,threading,http.client,os,re
M="Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"; OUT,SRC,LOG=sys.argv[1],open(sys.argv[2],encoding="utf-8",errors="ignore").read(),sys.argv[3]
STOP=threading.Event()
def job(name,ctx,gen,off,row,fifth,last=False):
    p=f"Notes {name}.\n"+SRC[off:off+int(ctx*3.2)]+"\n\nWrite a long, detailed essay about the material above, section by section.\n\nEssay:\n"
    b=dict(model=M,prompt=p,stream=True,stream_options={"include_usage":True},max_tokens=gen,temperature=0.5,top_p=0.95,top_k=20,seed=870+off%97)
    c=http.client.HTTPConnection("127.0.0.1",8000,timeout=2400); row.update(name=name,ctx=ctx,gen=gen,sent=time.time(),t=[])
    try:
        c.request("POST","/v1/completions",json.dumps(b),{"Content-Type":"application/json"}); r=c.getresponse(); row["status"]=r.status
        if r.status!=200: row["error"]=r.read()[:400].decode(); return
        for line in r:
            if not line.startswith(b"data: ") or b"[DONE]" in line: continue
            d=json.loads(line[6:]); row["id"]=d.get("id") or row.get("id"); row["usage"]=d.get("usage") or row.get("usage"); ch=(d.get("choices") or [{}])[0]
            if "error" in d: row["error"]=str(d["error"])[:400]
            if ch.get("text"): row["t"].append(time.time()); row["text"]=row.get("text","")+ch["text"]
            if ch.get("finish_reason"): row["finish"]=ch["finish_reason"]
            if len(row["t"])>=5: fifth.set()
            if STOP.is_set() and not last: row["finish"]="stopped by the client"; break
    except Exception as e: row["error"]=repr(e)
    finally:
        row["end"]=time.time(); fifth.set(); c.close()
        if last: STOP.set()
def group(tag,jobs,stop=False):
    STOP.clear(); o0=os.path.getsize(LOG); rows=[]; th=[]
    for name,ctx,gen,off in jobs:
        row,ev={},threading.Event(); rows.append(row); t=threading.Thread(target=job,args=(name,ctx,gen,off,row,ev,stop and name==jobs[-1][0])); t.start(); th.append(t); ev.wait(2400)
    [t.join() for t in th]; time.sleep(3)
    with open(LOG,"rb") as f: f.seek(o0); text=f.read().decode(errors="ignore")
    for r in rows:
        m=re.search(r"request="+re.escape(r.get("id") or "?")+r" memory (\{.*\})",text); r["memory"]=json.loads(m.group(1)) if m else None
    lo,hi=max(r["t"][0] for r in rows if r["t"]),min(r["t"][-1] for r in rows if r["t"])
    n=[sum(lo<=x<=hi for x in r["t"]) for r in rows]
    peak=max((w["peak"] for r in rows if r["memory"] for w in r["memory"]["windows"]),default=0)
    res=dict(tag=tag,all_streaming_s=round(hi-lo,1),events_while_all_stream=n,peak_gb=round(peak/1e9,2),makespan=round(max(r["end"] for r in rows)-rows[0]["sent"],1),errors=[r.get("error") for r in rows],rows=rows)
    print({k:v for k,v in res.items() if k!="rows"},[(r["name"],(r.get("usage") or {}).get("prompt_tokens"),(r.get("usage") or {}).get("completion_tokens"),r.get("finish")) for r in rows],flush=True); return res
out=[group("warm-up",[("w",500,40,0)]),
     group("two",[("a",8000,700,5000),("b",2000,120,90000)]),
     group("three",[("a",8000,1100,5000),("b",2000,600,90000),("c",32000,60,200000)])]
if "wide" in sys.argv[4:]:   # about 100K tokens of width each; a and b are stopped once c has ended
    out.append(group("three-wide",[("a",83000,8000,0),("b",83000,6000,70000),("c",83000,200,150000)],stop=True))
json.dump(out,open(OUT,"w"),indent=1); print("CLIENT DONE",flush=True); sys.exit(0 if not any(e for g in out for e in g["errors"]) else 1)
