# helper.py <name> <cwd> <model> <brief> [session to resume]: one claude -p helper in its own session; <name>.json, .err, .status
import subprocess,sys,os,datetime
n,cwd,model,brief=sys.argv[1:5]; base=os.path.dirname(os.path.abspath(__file__))
if os.fork(): os._exit(0)
os.setsid()
st=lambda t: open(f'{base}/{n}.status','a').write(f"{datetime.datetime.now(datetime.timezone.utc):%FT%TZ} {t}\n")
cmd=['claude','-p','--model',model,'--setting-sources','project,local','--strict-mcp-config','--tools','Read,Edit,Write,Grep,Glob,Bash','--permission-mode','acceptEdits',
 '--add-dir',base,'--allowedTools','Bash(.venv/bin/python:*)','Bash(PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python:*)','Bash(PYTHONPATH=benchmark ../impl/.venv/bin/python:*)','Bash(git -C ../impl show:*)','Bash(git -C ../impl grep:*)','Bash(git apply:*)','Bash(git diff:*)','Bash(git status:*)','Bash(git log:*)','Bash(git show:*)','Bash(ls:*)','Bash(grep:*)','Bash(rg:*)','Bash(sed -n:*)','Bash(cat:*)','Bash(wc:*)','--output-format','json']
if len(sys.argv)>5: cmd+=['--resume',sys.argv[5]]
env=dict(os.environ,PYTHONPATH=cwd+'/benchmark')
st('START')
r=subprocess.run(cmd,cwd=cwd,stdin=open(brief),stdout=open(f'{base}/{n}.json','w'),stderr=open(f'{base}/{n}.err','w'),env=env)
st(f'END rc={r.returncode}')
