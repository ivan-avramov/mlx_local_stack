"""cmpl.py run <model> <arm worktree> <vlm pin> <serve pin> <out.json> | cmpl.py compare <dir>
A 4's last part: one request alone on /v1/completions, APC off, the released library (today) against the candidate (cand). Two prompts, about 2,000 and
30,000 tokens, temperature 0. PASS for a model when both answers, their token counts and finish reasons are equal and the answers are not empty."""
import glob,json,os,subprocess,sys
from types import SimpleNamespace
R=os.path.expanduser('~/ws/mlx_local_stack'); sys.path.insert(0,R+'/benchmark')
from bench import m87_s2_served as S2
def run(model,wt,vp,sp,out):
    from tokenizers import Tokenizer
    a=SimpleNamespace(arm='legacy',model=model,out=out,arm_worktree=wt,vlm_pin=vp,serve_pin=sp,apc_max_hot=None,apc_memory_limit_gb=None,timeout=1800,ready_timeout=300,worker_log=None,session_max=1,witness=False)
    pre=S2.preflight(a); live=S2.Live(pre['wt'],pre['registry'],pre['doc'],pre['wt']/'logs'/'main_model.log',S2.arm_env('legacy',a))
    if live.ports_busy(): sys.exit('ports busy')
    snap=[d for d in glob.glob(os.path.expanduser('~/.cache/huggingface/hub/models--'+pre['entry']['hf_path'].replace('/','--')+'/snapshots/*')) if os.path.exists(d+'/tokenizer.json')][0]
    fs=subprocess.run(['git','ls-tree','-r','--name-only','3317847f8','benchmark/bench/'],cwd=R,capture_output=True,text=True).stdout.split()
    text='\n'.join(subprocess.run(['git','show','3317847f8:'+f],cwd=R,capture_output=True,text=True).stdout for f in fs if f.endswith('.py'))[:300_000]
    tk=Tokenizer.from_file(snap+'/tokenizer.json'); ids=tk.encode(text,add_special_tokens=False).ids
    rec={'model':model,'pins':pre['pins'],'args':S2.arm_args('legacy',a),'rows':[],'started':S2.s34.now()}
    def body(wlog):
        for n in (2000,30000):
            live.cache_reset(); r=live.completions({'model':model,'prompt':tk.decode(ids[:n])+'\n\n# What the code above does, in plain words:\n#','max_tokens':300,'temperature':0,'seed':1},a.timeout)
            rec['rows'].append({'n':n,'raw':{k:v for k,v in r.items() if k not in('response_id','wall_s')},'wall_s':r.get('wall_s')}); S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); S2.say(f"{model} {n}: {str(r)[:300]}")
    rc=S2.session(live,pre,a,rec,rec,S2.s34.Watch(2,'m87s3/cmpl'),body); rec['rc']=rc; S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); return rc
def compare(d):
    bad=0
    for f in sorted(glob.glob(d+'/cmpl-today-*.json')):
        x,y=json.load(open(f)),json.load(open(f.replace('cmpl-today-','cmpl-cand-')))
        eq=x['rc']==y['rc']==0 and len(x['rows'])==len(y['rows'])==2 and all(p['raw']==q['raw'] and (p['raw'].get('content') or p['raw'].get('text')) for p,q in zip(x['rows'],y['rows']))
        bad+=not eq; print(x['model'],'EQUAL' if eq else 'DIFFERS',[(p['raw'].get('prompt_tokens'),p['raw'].get('completion_tokens'),p['raw'].get('finish_reason')) for p in x['rows']])
    print('FAIL' if bad else 'PASS'); return 3 if bad else 0
if __name__=='__main__': sys.exit({'run':run,'compare':compare}[sys.argv[1]](*sys.argv[2:]))
