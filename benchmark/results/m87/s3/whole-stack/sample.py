"""sample.py <out.jsonl>: every 2 s macOS's own charge (physical footprint now / lifetime peak) of every process of the stack: router, worker, title model
(with their helper processes) and the container runtime; plus the sum of the 'now' values. Reads only."""
import json,os,subprocess,sys,time
sys.path.insert(0,os.path.expanduser('~/ws/mlx_local_stack_workdir/m87s3/C42')); import ledger
from datetime import datetime,timezone
def table():
    o=subprocess.run(['ps','-axo','pid=,ppid=,command='],capture_output=True,text=True,errors='replace').stdout; d={}
    for l in o.splitlines():
        a=l.split(None,2)
        if len(a)==3: d[int(a[0])]=(int(a[1]),a[2])
    return d
def kids(t,r):
    out=[r]; 
    for p in out: out+= [k for k,(pp,_) in t.items() if pp==p and k not in out]
    return out
with open(sys.argv[1],'a',buffering=1) as f:
    while True:
        t=table(); own=ledger.owners(); role={}
        for pid,p in own.items(): role[pid]={8000:'router',8091:'worker',8092:'title'}[p]
        for pid,(pp,c) in t.items():
            if 'OrbStack' in c and pid not in role and 'sample.py' not in c: role[pid]='containers'
        for pid in list(role):
            if role[pid] in('worker','title'):
                for k in kids(t,pid): role.setdefault(k,role[pid])
        now,peak={}, {}
        for pid,r in role.items():
            u=ledger.usage(pid)
            if u: now[r]=now.get(r,0)+u.phys/1e9; peak[r]=peak.get(r,0)+u.life_max/1e9
        f.write(json.dumps({'t':datetime.now(timezone.utc).strftime('%FT%TZ'),'now':{k:round(v,3) for k,v in now.items()},'peak':{k:round(v,3) for k,v in peak.items()},'sum':round(sum(now.values()),3)})+'\n'); time.sleep(2)
