"""5-minute tick for the C1 queues: unit / step progress, last log line, errors, AC / battery. Ends with the watched pid."""
import json, os, subprocess, sys, time
from pathlib import Path
pid, out, logs = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
while True:
    alive = subprocess.run(["ps", "-p", str(pid)], capture_output=True).returncode == 0
    steps, last, errs = [], {}, 0
    for lg in logs:
        if os.path.exists(lg):
            ls = open(lg, errors="replace").read().splitlines()
            steps += [l for l in ls if l.startswith("STEP")]
            errs += sum(1 for l in ls if "Traceback" in l or "ABORT" in l or "REFUSED" in l)
            tail = [l for l in ls if l.strip() and "it/s" not in l]
            last[Path(lg).name] = tail[-1][:240] if tail else None
    ac = subprocess.run(["pmset", "-g", "ac"], capture_output=True, text=True).stdout
    batt = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout.splitlines()[-1].split("\t")[-1]
    open(out, "a").write(json.dumps({"at": time.strftime("%FT%TZ", time.gmtime()), "alive": alive, "steps": steps[-3:],
        "n_steps": len(steps), "errors": errs, "last": last, "ac_140w": "140W" in ac.replace(" ", ""), "batt": batt.strip()}) + "\n")
    if not alive:
        break
    time.sleep(300)
