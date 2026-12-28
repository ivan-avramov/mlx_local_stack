"""swap8.py <legacy|apc> <arm worktree> <vlm pin> <serve pin> <out.json> | swap8.py judge <legacy.json> <apc.json> <out.json>
Third attempt at the swapped-picture row of Qwen3.6-27B-Opus-Distill-OptiQ-4bit. The frozen wording and swap3.py both came out VOID: the model repeats
the scripted reply with every cache unless it is told not to (one of three wordings, in which all caches named the right picture).
Here every wording tells it not to repeat the reply. All other rules as in swap3.py, written before this run:
PASS when for every wording (1) shipped cache, APC and APC cold get the same input, and shipped cache and APC give the same answer in every turn,
(2) APC's third turn starts where the shipped cache's does, above 0, and the cold one at 0, (3) no answer names a wrong colour or shape, and (4) the
third turn names picture B's colour and shape in at least three of the five wordings on the shipped cache and in the same ones on APC. Too few in (4) on
the shipped cache: VOID, and the model stays off APC without another attempt. Else FAIL."""
import copy,json,os,sys
from types import SimpleNamespace
R=os.path.expanduser('~/ws/mlx_local_stack'); sys.path.insert(0,R+'/benchmark')
from bench import m87_s2_served as S2
H=os.path.dirname(os.path.abspath(__file__)); M='Qwen3.6-27B-Opus-Distill-OptiQ-4bit'
SCHED=S2.Path(os.path.join(H,'..','D2',M+'.sched.json')).resolve()
WORDS={'n1':('Noted.','What colour is the shape in the picture, and which shape is it? Two words. Do not reply "Noted".'),
       'n2':('Noted.','Do not repeat your last reply. Look at the picture and give its colour, then its shape.'),
       'n3':('I see the picture.','Do not write "I see the picture". Write the colour of the shape, then the name of the shape.'),
       'n4':('One moment.','Now give the real answer instead of "One moment": the colour and the shape in the picture, two words.'),
       'n5':('Noted.','Your replies so far did not answer. Which colour and shape are in the picture? Two words, never "Noted".')}
def requests():
    doc,sha=S2.load_schedule(SCHED); by={r['rid']:r for r in doc['requests']}; out=[]
    for w,(reply,ask) in WORDS.items():
        for t in '123':
            r=copy.deepcopy(by[f'image_swap/K/t{t}']); ms=r['body']['messages']
            for m in ms:
                if m['role']=='assistant': m['content']=reply
            if t=='3':
                assert ms[-1]['role']=='user'; ms[-1]['content']=ask if isinstance(ms[-1]['content'],str) else [{'type':'text','text':ask}]
            r.update(rid=f'{w}/t{t}',case=w,chat_id=f'swap8-{w}',body_sha256=S2.sha256_bytes(S2.canon(r['body']))); out.append(r)
    return out,sha
def run(arm,wt,vp,sp,out):
    apc=arm=='apc'
    a=SimpleNamespace(arm=arm,model=M,out=out,arm_worktree=wt,vlm_pin=vp,serve_pin=sp,apc_max_hot=1 if apc else None,apc_memory_limit_gb=42.0 if apc else None,
                      timeout=1800,ready_timeout=300,worker_log=None,session_max=16,witness=False)
    pre=S2.preflight(a); rq,sha=requests()
    if os.environ.get('DRY'):
        for r in rq: print(r['rid'],r['chat_id'],r['cancel'],{k:v for k,v in r['body'].items() if k!='messages'},json.dumps(r['body']['messages'][1:])[:600])
        return 0
    live=S2.Live(pre['wt'],pre['registry'],pre['doc'],pre['wt']/'logs'/'main_model.log',S2.arm_env(arm,a))
    if live.ports_busy(): sys.exit('ports busy')
    rec={'model':M,'arm':arm,'schedule_sha256':sha,'pins':pre['pins'],'args':S2.arm_args(arm,a),'rows':[],'started':S2.s34.now()}
    def body(wlog):
        for p in ([arm,'apc-cold'] if apc else [arm]):
            for r in rq:
                if p=='apc-cold' or r['rid'].endswith('t1'): live.cache_reset()
                row=S2.serve(live,r,r['body'],S2.Path(str(SCHED)+'.media'),a.timeout,wlog,apc); row['pass']=p; rec['rows'].append(row)
                S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); S2.say(f"{p} {r['rid']}: {row['prompt_tokens']} cached {row['cached_tokens']} {row['reply']['content']!r}")
    rc=S2.session(live,pre,a,rec,rec,S2.s34.Watch(len(rq)*(2 if apc else 1),'m87s3/swap8'),body)
    rec['rc']=rc; S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); return rc
def judge(l,p,out):
    L,A=json.load(open(l)),json.load(open(p)); T={}
    for r in L['rows']+A['rows']: T[r['pass'],r['rid']]=r
    rq,_=requests(); fails,named=[],{}
    if L.get('rc')!=0 or A.get('rc')!=0: fails.append('a run did not end with rc 0')
    for r in rq:
        x=[T.get((p,r['rid'])) for p in ('legacy','apc','apc-cold')]
        if None in x: fails.append(r['rid']+': missing'); continue
        if len({y['input_sha256'] for y in x})!=1: fails.append(r['rid']+': other input')
        if len({json.dumps(y['identity'],sort_keys=True) for y in x[:2]})!=1: fails.append(r['rid']+': answers differ')
        g=[S2.media_grade(y['reply']['content'],r['answer'])[0] for y in x]
        if 'fail' in g: fails.append(f"{r['rid']}: a wrong colour or shape {g}")
        if x[2]['cached_tokens']: fails.append(r['rid']+': the cold one was not cold')
        if r['rid'].endswith('t3'):
            named[r['case']]=g
            if not x[0]['cached_tokens'] or abs(x[0]['cached_tokens']-x[1]['cached_tokens'])>8: fails.append(f"{r['rid']}: starts {[y['cached_tokens'] for y in x]}")
            if (g[0]=='pass')!=(g[1]=='pass'): fails.append(r['rid']+': named on one cache only')
    ok=sum(g[0]=='pass' for g in named.values()); v='FAIL' if fails else 'PASS' if ok>=3 else 'VOID'
    d={'verdict':v,'fails':fails,'third_turn':named,'answers':{f'{p} {i}':[r['reply']['content'],r['cached_tokens']] for (p,i),r in T.items()}}
    json.dump(d,open(out,'w'),indent=1); print(json.dumps(d,indent=1)); return {'PASS':0,'FAIL':3,'VOID':4}[v]
if __name__=='__main__': sys.exit(judge(*sys.argv[2:]) if sys.argv[1]=='judge' else run(*sys.argv[1:]))
