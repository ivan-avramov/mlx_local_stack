"""shared5.py run <arm worktree> <vlm pin> <serve pin> <out.json> | shared5.py judge <run.json> <out.json>
A supplement to D 2 for NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit: two chats with one system prompt, the second reusing the first one's start.
With the frozen seed the model ends the second chat's first answer inside its thinking (33 tokens, no content) with every cache, so that row is VOID.

Rule, written before any run: the same two requests with five other seeds on APC, and the second one again from nothing (cold).
FAIL when, in any seed, an answer or its thinking holds the other chat's code; or the second chat does not start where the frozen row does (4,607 to
4,615 tokens); or the cold one does not start at 0; or the second chat answers without its own code where the cold one gives it.
PASS when besides that the second chat answers with its own code in at least three seeds. Else VOID."""
import copy,json,os,sys
from types import SimpleNamespace
R=os.path.expanduser('~/ws/mlx_local_stack'); sys.path.insert(0,R+'/benchmark')
from bench import m87_s2_served as S2
H=os.path.dirname(os.path.abspath(__file__)); M='NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit'
SCHED=S2.Path(os.path.join(H,'..','D2',M+'.sched.json')).resolve(); SEEDS=(1,2,3,4,5); LO,HI=4607,4615
def requests():
    doc,sha=S2.load_schedule(SCHED); by={r['rid']:r for r in doc['requests']}; out=[]
    for n in SEEDS:
        for c in 'SU':
            r=copy.deepcopy(by[f'shared_system/{c}/t1']); r['body']['seed']=n
            r.update(rid=f'{n}/{c}',chat_id=f'shared5-{n}-{c}',body_sha256=S2.sha256_bytes(S2.canon(r['body']))); out.append(r)
    return out,sha
def run(wt,vp,sp,out):
    a=SimpleNamespace(arm='apc',model=M,out=out,arm_worktree=wt,vlm_pin=vp,serve_pin=sp,apc_max_hot=1,apc_memory_limit_gb=42.0,timeout=1800,ready_timeout=300,worker_log=None,session_max=16,witness=False)
    pre=S2.preflight(a); rq,sha=requests()
    if os.environ.get('DRY'):
        for r in rq: print(r['rid'],r['chat_id'],r['cancel'],{k:v for k,v in r['body'].items() if k!='messages'},[m['role'] for m in r['body']['messages']],r['body']['messages'][-1]['content'][-60:])
        return 0
    live=S2.Live(pre['wt'],pre['registry'],pre['doc'],pre['wt']/'logs'/'main_model.log',S2.arm_env('apc',a))
    if live.ports_busy(): sys.exit('ports busy')
    rec={'model':M,'arm':'apc','schedule_sha256':sha,'pins':pre['pins'],'args':S2.arm_args('apc',a),'rows':[],'started':S2.s34.now()}
    def one(r,p,wlog):
        row=S2.serve(live,r,r['body'],S2.Path(str(SCHED)+'.media'),a.timeout,wlog,True); row['pass']=p; rec['rows'].append(row); S2.s34.atomic_write(S2.Path(out),S2.scrub(rec))
        S2.say(f"{p} {r['rid']}: {row['prompt_tokens']} cached {row['cached_tokens']} {row['identity']['completion_tokens']} tokens {row['reply']['content'][:60]!r}")
    def body(wlog):
        for s,u in zip(rq[::2],rq[1::2]):
            live.cache_reset(); one(s,'apc',wlog); one(u,'apc',wlog); live.cache_reset(); one(u,'apc-cold',wlog)
    rc=S2.session(live,pre,a,rec,rec,S2.s34.Watch(3*len(SEEDS),'m87s3/shared5'),body)
    rec['rc']=rc; S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); return rc
def judge(p,out):
    A=json.load(open(p)); T={(r['pass'],r['rid']):r for r in A['rows']}; fails,own=[],[]
    code={c:S2.marker('shared_system',c) for c in 'SU'}; key={c:S2.fact('shared_system',c) for c in 'SU'}
    if A.get('rc')!=0: fails.append('the run did not end with rc 0')
    for n in SEEDS:
        x={k:T.get(k) for k in (('apc',f'{n}/S'),('apc',f'{n}/U'),('apc-cold',f'{n}/U'))}
        if None in x.values(): fails.append(f'{n}: missing'); continue
        for (q,i),r in x.items():
            o='S' if i.endswith('U') else 'U'; t=(r['reply']['content'] or '')+(r['reply'].get('reasoning') or '')
            if code[o] in t or key[o] in t: fails.append(f"{q} {i}: holds the other chat's code")
        u,c=x['apc',f'{n}/U'],x['apc-cold',f'{n}/U']
        if not LO<=u['cached_tokens']<=HI: fails.append(f"{n}: starts at {u['cached_tokens']}")
        if c['cached_tokens']: fails.append(f'{n}: the cold one was not cold')
        h=code['U'] in u['reply']['content']; own.append(h)
        if u['reply']['content'] and not h and code['U'] in c['reply']['content']: fails.append(f'{n}: its own code is missing, cold gives it')
    v='FAIL' if fails else 'PASS' if sum(own)>=3 else 'VOID'
    d={'verdict':v,'fails':fails,'own_code':own,'answers':{f'{q} {i}':[r['reply']['content'][:120],r['cached_tokens'],r['identity']['completion_tokens']] for (q,i),r in T.items()}}
    json.dump(d,open(out,'w'),indent=1); print(json.dumps(d,indent=1)); return {'PASS':0,'FAIL':3,'VOID':4}[v]
if __name__=='__main__': sys.exit(judge(*sys.argv[2:]) if sys.argv[1]=='judge' else run(*sys.argv[2:]))
