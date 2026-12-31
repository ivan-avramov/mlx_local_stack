"""heat.py <arm worktree> <out.json> <vlm pin> <serve pin> [label]: does a long prompt slow down because the GPU gets hot?
Two different 240K prompts read from nothing, one right after the other, after a rest; a 16K prompt before and after them.
Beside it, every 2 s: GPU clock, power, temperature, fans (macmon), and every 20 s the CPU time each process used."""
import glob,json,os,re,subprocess,sys,threading,time
from types import SimpleNamespace
R=os.path.expanduser('~/ws/mlx_local_stack'); H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[R+'/benchmark']
from bench import m87_s2_served as S2
from tokenizers import Tokenizer
model='Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed'; wt,out,vp,sp=sys.argv[1:5]; label=sys.argv[5] if len(sys.argv)>5 else 'auto'
a=SimpleNamespace(arm='legacy',model=model,out=out,arm_worktree=wt,vlm_pin=vp,serve_pin=sp,apc_max_hot=None,apc_memory_limit_gb=None,timeout=5400,ready_timeout=300,worker_log=None,session_max=1,witness=False)
pre=S2.preflight(a); live=S2.Live(pre['wt'],pre['registry'],pre['doc'],pre['wt']/'logs'/'main_model.log',S2.arm_env('legacy',a))
snap=[d for d in glob.glob(os.path.expanduser('~/.cache/huggingface/hub/models--'+pre['entry']['hf_path'].replace('/','--')+'/snapshots/*')) if os.path.exists(d+'/tokenizer.json')][0]
tk=Tokenizer.from_file(snap+'/tokenizer.json')
fs=subprocess.run(['git','ls-tree','-r','--name-only','3317847f8','benchmark/bench/'],cwd=R,capture_output=True,text=True).stdout.split()
ids=tk.encode('\n'.join(subprocess.run(['git','show','3317847f8:'+f],cwd=R,capture_output=True,text=True).stdout for f in fs if f.endswith('.py'))[:4_500_000],add_special_tokens=False).ids
N=240_000; assert len(ids)>=3*N+40_000,len(ids)
if os.environ.get('DRY'): print('ready',len(ids)); sys.exit(0)
if live.ports_busy(): sys.exit('ports busy')
rec={'model':model,'label':label,'pins':pre['pins'],'powermode':subprocess.run('pmset -g | grep powermode',shell=True,capture_output=True,text=True).stdout.split()[-1:],'rows':[],'gpu':[],'cpu':[],'started':S2.s34.now()}
stop=threading.Event()
def gpu():
    p=subprocess.Popen(['macmon','pipe','-i','2000'],stdout=subprocess.PIPE,text=True)
    for l in p.stdout:
        d=json.loads(l); rec['gpu'].append([round(time.time(),1),d['gpu_freq_mhz'],round(d['gpu_active_ratio'],3),round(d['gpu_power'],1),round(d['temp']['gpu_temp_avg'],1),round(d['cpu_power'],1),round(d['sys_power'],1),d['fans'][0]['rpm'],d['memory']['swap_usage']])
        if stop.is_set(): break
    p.terminate(); p.wait()
def secs(t):
    d,_,t=t.rpartition('-'); s=0.0
    for x in t.split(':'): s=s*60+float(x)
    return s+int(d or 0)*86400
def cpu():
    last={}
    while not stop.is_set():
        now={}
        for l in subprocess.run(['ps','-axo','pid=,time=,comm='],capture_output=True,text=True).stdout.splitlines():
            f=l.split(None,2)
            if len(f)==3: now[f[0],os.path.basename(f[2])]=secs(f[1])
        if last: rec['cpu'].append([round(time.time(),1),sorted(((k[1],round(v-last[k],1)) for k,v in now.items() if k in last and v-last[k]>=.2),key=lambda x:-x[1])[:10]])
        last=now; stop.wait(20)
def body(wlog):
    ts=[threading.Thread(target=f,daemon=True) for f in(gpu,cpu)]; [t.start() for t in ts]
    for n,lo,k in(('16k-cool',3*N,16_000),('240k-1',0,N),('240k-2',N,N),('16k-hot',3*N+16_000,16_000)):
        live.cache_reset(); t=time.time()
        r=live.chat(n,{S2.SESSION_HEADER:'heat-'+n},{'model':model,'messages':[{'role':'user','content':tk.decode(ids[lo:lo+k])+'\n\nName one function above.'}],'max_tokens':64,'temperature':0,'seed':1},a.timeout)
        rec['rows'].append({'id':n,'t0':round(t,1),'t1':round(time.time(),1),'prompt_tokens':r.get('prompt_tokens'),'cached':S2.cached_of(r.get('usage') or {}),'wall_s':r.get('wall_s'),'timings':r.get('timings')})
        S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); S2.say(str(rec['rows'][-1])[:300])
    stop.set(); [t.join(10) for t in ts]
rc=S2.session(live,pre,a,rec,rec,S2.s34.Watch(5,'m87s3/heat'),body); stop.set(); rec['rc']=rc; S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); sys.exit(rc)
