import subprocess,os,sys,glob,datetime
H=os.path.expanduser('~'); W=H+'/ws/mlx_local_stack_workdir/m87s3'; O=W+'/A2'
if os.fork(): os._exit(0)
os.setsid()
st=lambda t: open(O+'/status.txt','a').write(f"{datetime.datetime.now(datetime.timezone.utc):%FT%TZ} {t}\n")
M=H+'/.cache/huggingface/hub/models--caslca--Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed'; snap=M+'/snapshots/'+open(M+'/refs/main').read().strip()
py=H+'/ws/mlx-vlm/.venv/bin/python'; drv=W+'/impl/dev/m87s3_join_check.py'
args=['--model',snap,'--kv-bits','4','--kv-prealloc-tokens','262144','--max-kv-size','262144','--prefill-step-size','512','--attention-policy','fused_v1','--tq4-attention','m72_v1']
rc=0
for name,src in (('base',H+'/ws/mlx-vlm'),('repair',W+'/impl')):
    st(name+' START'); env=dict(os.environ,PYTHONPATH=src,HF_HUB_OFFLINE='1')
    r=subprocess.run([py,drv,*args,'--out',f'{O}/{name}.json'],cwd=O,env=env,stdout=open(f'{O}/{name}.log','w'),stderr=subprocess.STDOUT,timeout=5400).returncode
    st(f'{name} END rc={r}'); rc|=r
    if r: break
if not rc:
    r=subprocess.run([py,drv,'--compare',O+'/base.json',O+'/repair.json'],cwd=O,env=dict(os.environ,PYTHONPATH=W+'/impl'),stdout=open(O+'/compare.txt','w'),stderr=subprocess.STDOUT).returncode; st(f'compare rc={r}')
st('ALLDONE')
