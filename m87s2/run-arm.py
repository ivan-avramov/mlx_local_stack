# run-arm.py <status-name> <cwd> <args...>: one instrument run in its own session; runs/<name>.log and .status
import subprocess,sys,os,datetime
n,cwd,*a=sys.argv[1:]; base=os.path.dirname(os.path.abspath(__file__))+'/runs/'+n
if os.fork(): os._exit(0)
os.setsid()
st=lambda t: open(base+'.status','a').write(f"{datetime.datetime.now(datetime.timezone.utc):%FT%TZ} {t}\n")
st('START')
r=subprocess.run([os.path.expanduser('~/ws/mlx_local_stack/.venv-bench/bin/python'),'-m','bench.m87_s2_served',*a],cwd=cwd,stdin=subprocess.DEVNULL,stdout=open(base+'.log','a'),stderr=subprocess.STDOUT,env=dict(os.environ,PYTHONPATH=cwd+'/benchmark',PATH=os.environ['PATH']))
st(f'END rc={r.returncode}')
