"""Every 5 s: macOS's own memory charge (physical footprint, now and lifetime peak) of whatever listens on the stack's ports, by proc_pid_rusage.
Appends one JSON line whenever a peak rises or a process is new; reads only."""
import ctypes,json,subprocess,sys,time
from datetime import datetime,timezone
lib=ctypes.CDLL('/usr/lib/libproc.dylib',use_errno=True)
F=['user','system','pkg_idle','intr','pageins','wired','resident','phys','start','exit','c_user','c_system','c_pkg','c_intr','c_pageins','c_elapsed','d_read','d_write','q_def','q_maint','q_bg','q_util','q_legacy','q_init','q_inter','billed','serviced','logical_w','life_max','instr','cycles','billed_e','serviced_e','interval_max','runnable']
class R(ctypes.Structure): _fields_=[('uuid',ctypes.c_uint8*16)]+[(f,ctypes.c_uint64) for f in F]
def usage(pid):
    r=R(); return r if lib.proc_pid_rusage(pid,4,ctypes.byref(r))==0 else None
def owners():
    d={}
    for p in (8000,8091,8092):
        o=subprocess.run(['/usr/sbin/lsof','-t','-nP',f'-iTCP:{p}','-sTCP:LISTEN'],capture_output=True,text=True).stdout.split()
        for x in o: d[int(x)]=p
    return d
if __name__=='__main__':
    if sys.argv[1]=='once':
        for pid,p in owners().items():
            r=usage(pid); print(p,pid,'now %.2f GB peak %.2f GB'%(r.phys/1e9,r.life_max/1e9))
        sys.exit()
    seen={}
    with open(sys.argv[1],'a',buffering=1) as f:
        while True:
            for pid,p in owners().items():
                r=usage(pid)
                if r and r.life_max>seen.get((pid,r.start),0)+50_000_000:
                    seen[pid,r.start]=r.life_max
                    m=subprocess.run(['ps','-o','command=','-p',str(pid)],capture_output=True,text=True).stdout.split()
                    i=m.index('--model')+1 if '--model' in m else None
                    f.write(json.dumps({'t':datetime.now(timezone.utc).strftime('%FT%TZ'),'port':p,'pid':pid,'model':m[i].split('/')[-1] if i else None,'gb':round(r.phys/1e9,3),'peak_gb':round(r.life_max/1e9,3)})+'\n')
            time.sleep(5)
