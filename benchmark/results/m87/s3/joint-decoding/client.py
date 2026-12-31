"""Diagnostic, never graded: what do N requests at once cost on the shipped stack, as chats and as requests that can be decoded together?
Makespan of N jobs of equal size (own prompts), streamed; N = 1,2,3,3,2,1 per kind and context."""
import json,sys,time,threading,http.client
M="Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"; OUT=sys.argv[1]; GEN=400
SRC=open(sys.argv[2],encoding="utf-8",errors="ignore").read()
def text(ctx,salt):
    n=int(ctx*3.2); off=(salt*7919*13)%max(1,len(SRC)-n); return f"Notes {salt}.\n"+SRC[off:off+n]
def job(kind,ctx,salt,rec):
    ask="\n\nWrite a long, detailed essay about the material above, section by section."
    b=dict(model=M,stream=True,stream_options={"include_usage":True},max_tokens=GEN,temperature=0.5,top_p=0.95,top_k=20,seed=1000+salt)
    if kind=="chat": path="/v1/chat/completions"; b["messages"]=[{"role":"user","content":text(ctx,salt)+ask}]; hdr={"X-Chat-Id":f"par-{salt}"}
    else: path="/v1/completions"; b["prompt"]=text(ctx,salt)+ask+"\n\nEssay:\n"; hdr={}
    c=http.client.HTTPConnection("127.0.0.1",8000,timeout=1500); t0=time.time(); c.request("POST",path,json.dumps(b),{"Content-Type":"application/json",**hdr}); r=c.getresponse()
    if r.status!=200: rec.append(dict(error=r.status,body=r.read()[:300].decode())); return
    first=None; use={}
    for line in r:
        if not line.startswith(b"data: ") or b"[DONE]" in line: continue
        d=json.loads(line[6:]); use=d.get("usage") or use; ch=(d.get("choices") or [{}])[0]; dl=ch.get("delta") or {}
        if first is None and (ch.get("text") or dl.get("content") or dl.get("reasoning_content") or dl.get("reasoning")): first=time.time()
    rec.append(dict(salt=salt,t0=t0,first=first,end=time.time(),prompt=use.get("prompt_tokens"),gen=use.get("completion_tokens")))
salt=0
def group(kind,ctx,n):
    global salt; rec=[]; ts=[]
    for _ in range(n): salt+=1; ts.append(threading.Thread(target=job,args=(kind,ctx,salt,rec)))
    t=time.time(); [x.start() for x in ts]; [x.join() for x in ts]
    row=dict(kind=kind,ctx=ctx,n=n,makespan=round(time.time()-t,2),rows=rec); open(OUT,"a").write(json.dumps(row)+"\n")
    if any("error" in r for r in rec) or len(rec)!=n: print("ABORT",row,flush=True); sys.exit(1)
    print(kind,ctx,n,"makespan",row["makespan"],"first",[round((r["first"] or r["end"])-t,1) for r in rec],"end",[round(r["end"]-t,1) for r in rec],"gen",[r["gen"] for r in rec],"prompt",[r["prompt"] for r in rec],flush=True)
group("chat",500,1); group("raw",500,1); print("warm-up done",flush=True)
for ctx in (2000,16000):
    for kind in ("raw","chat"):
        for n in (1,2,3,3,2,1): group(kind,ctx,n)
print("CLIENT DONE",flush=True)
