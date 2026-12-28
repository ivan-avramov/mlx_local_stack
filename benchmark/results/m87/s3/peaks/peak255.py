"""peak255.py <model> <arm worktree> <limit> <out.json> <vlm pin> <serve pin>: the real memory peak of one 255K chat (read, left, resumed) on APC,
by the worker's own report and by macOS's charge of the process. Launch, ownership and stop are bench.m87_s2_served's. Diagnostic."""
import glob,json,os,subprocess,sys
from types import SimpleNamespace
R=os.path.expanduser('~/ws/mlx_local_stack'); H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[R+'/benchmark',H]
import ledger
from bench import m87_s2_served as S2
from tokenizers import Tokenizer
model,wt,lim,out,vp,sp=sys.argv[1:7]
a=SimpleNamespace(arm='apc',model=model,out=out,arm_worktree=wt,vlm_pin=vp,serve_pin=sp,apc_max_hot=1,apc_memory_limit_gb=float(lim),timeout=5400,ready_timeout=300,worker_log=None,session_max=1,witness=False)
pre=S2.preflight(a); live=S2.Live(pre['wt'],pre['registry'],pre['doc'],pre['wt']/'logs'/'main_model.log',dict(S2.APC_ENV))
if live.ports_busy() and not os.environ.get('PEAK_DRY'): sys.exit('ports busy')
snap=[d for d in glob.glob(os.path.expanduser('~/.cache/huggingface/hub/models--'+pre['entry']['hf_path'].replace('/','--')+'/snapshots/*')) if os.path.exists(d+'/tokenizer.json')][0]
tk=Tokenizer.from_file(snap+'/tokenizer.json')
fs=subprocess.run(['git','ls-files','benchmark/bench/*.py'],cwd=R,capture_output=True,text=True).stdout.split()
ids=tk.encode('\n'.join(open(R+'/'+f,encoding='utf-8').read() for f in fs)[:1_600_000],add_special_tokens=False).ids
text=tk.decode(ids[:254_000]); small=tk.decode(ids[260_000:262_000]); assert len(ids)>262_000,len(ids)
if os.environ.get('PEAK_DRY'): print(model,'ready: long',len(tk.encode(text,add_special_tokens=False).ids),'small',len(tk.encode(small,add_special_tokens=False).ids)); sys.exit(0)
rec={'model':model,'limit_gib':float(lim),'pins':pre['pins'],'rows':[],'started':S2.s34.now()}
def footprint():
    return {p:{'now_gb':round((u:=ledger.usage(pid)).phys/1e9,2),'peak_gb':round(u.life_max/1e9,2)} for pid,p in ledger.owners().items()}
def body(wlog):
    ask='\n\nWhich module above starts the router? Answer in two sentences.'
    first=[{'role':'user','content':text+ask}]
    def one(name,chat,msgs,n):
        off=live.log_size(wlog)
        r=live.chat(name,{S2.SESSION_HEADER:chat},{'model':model,'messages':msgs,'max_tokens':n,'temperature':0,'seed':1},a.timeout)
        t=live.log_window(wlog,off,live.log_size(wlog))
        rec['rows'].append({'id':name,'prompt_tokens':r.get('prompt_tokens'),'cached_tokens':S2.cached_of(r.get('usage') or {}) if r.get('cached_tokens') is None else r['cached_tokens'],'finish':r.get('finish_reason'),'completion_tokens':r.get('completion_tokens'),'wall_s':r.get('wall_s'),
            'memory':S2.S1.parse_memory(t).get(r.get('response_id')),'macos':footprint(),'serial':(S2.S1.apc_block_of(live.worker_metrics()).get('serial'))})
        S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); S2.say(f"{name}: {r.get('prompt_tokens')} cached {rec['rows'][-1]['cached_tokens']} macos {rec['rows'][-1]['macos']}"); return r
    r=one('long-cold','peak-A',first,512)
    one('other-2k','peak-B',[{'role':'user','content':small+ask}],256)
    one('long-back','peak-A',first+[{'role':'assistant','content':r.get('content') or 'The router module.'},{'role':'user','content':'Name one more file above that it uses.'}],512)
    rec['mlx_peak_gb']=(live.worker_metrics().get('latest') or {}).get('peak_memory_gb')
watch=S2.s34.Watch(3,'m87s3/peak255'); rc=S2.session(live,pre,a,rec,rec,watch,body)
rec['rc']=rc; S2.s34.atomic_write(S2.Path(out),S2.scrub(rec)); sys.exit(rc)
