"""make.py <name> <mlx-vlm source clone> <sha> <limit_gb|off> <max_hot>: one stack arm worktree (a local commit, never main)"""
import subprocess,sys,os,re
H=os.path.expanduser('~'); R=H+'/ws/mlx_local_stack'; name,src,sha,lim,hot=sys.argv[1:]; wt=os.path.dirname(os.path.abspath(__file__))+'/'+name
M='Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed'
def run(c,cwd): 
    r=subprocess.run(c,cwd=cwd,capture_output=True,text=True)
    if r.returncode: sys.exit(f"{c[:4]} rc {r.returncode}: {r.stderr[-600:]}")
    return r.stdout.strip()
run(['git','worktree','add','-q','--detach',wt,'main'],R)
serve=run(['git','rev-parse','main:src/mlx-serve'],R); sha=run(['git','rev-parse',sha],src)
for sub,s,h in (('src/mlx-vlm',src,sha),('src/mlx-serve',H+'/ws/mlx-serve',serve)):
    d=f'{wt}/{sub}'
    if os.path.isdir(d): os.rmdir(d)
    run(['git','clone','-q','--no-checkout',s,d],wt); run(['git','checkout','-q','--detach',h],d); run(['git','update-index','--cacheinfo',f'160000,{h},{sub}'],wt)
if lim!='off':
    p=wt+'/main_models.yaml'; t=open(p).read(); a=f'  - name: {M}\n'; assert t.count(a)==1
    i=t.index(a); j=t.index('    quantized_kv_start: 0\n',i); t=t[:j]+f'    apc_max_hot: {hot}\n    apc_memory_limit_gb: {lim}\n'+t[j:]
    open(p,'w').write(t); run(['git','add','main_models.yaml'],wt)
run(['git','commit','-q','--no-verify','--allow-empty','-m',f'chore(stack): M87 stage 3 arm {name} for {M} (local arm commit, never main)\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>'],wt)
if os.path.exists(R+'/.env'): os.symlink(R+'/.env',wt+'/.env')
os.symlink(R+'/.venv-bench',wt+'/.venv-bench')
run(['uv','sync','--frozen'],wt); print(name,run(['git','rev-parse','--short','HEAD'],wt),sha[:8])
