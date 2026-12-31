"""agents.py <out.json>: the frozen subagent load (a parent of 102K tokens and three subagents, eight turns, four requests at once) against the running router."""
import json,os,sys,threading,time,urllib.request
R=os.path.expanduser('~/ws/mlx_local_stack'); sys.path.insert(0,R+'/benchmark')
from bench import m87_s3_speed as S
doc=json.load(open(os.path.expanduser('~/ws/mlx_local_stack_workdir/m87s3/B2/inputs.json'))); rows=[]
def one(r,b,k):
    t=time.time(); q=urllib.request.Request('http://localhost:8000/v1/chat/completions',json.dumps(b).encode(),{'Content-Type':'application/json',S.SESSION_HEADER:r['session']}); u=None; err=None
    try:
        for l in urllib.request.urlopen(q,timeout=1800):
            if l.startswith(b'data: {'):
                d=json.loads(l[6:]); u=d.get('usage') or u; err=d.get('error') or err
    except Exception as e: err=repr(e)
    rows.append(dict(rid=r['rid'],s=round(time.time()-t,1),usage=u,error=err))
for k,turn in enumerate(doc['agents']['turns'],1):
    th=[threading.Thread(target=one,args=(r,S.body(doc,r),k)) for r in turn]; t=time.time(); [x.start() for x in th]; [x.join() for x in th]
    print('turn',k,round(time.time()-t),'s errors',[r['error'] for r in rows if r['error']],flush=True); json.dump(rows,open(sys.argv[1],'w'),indent=1)
