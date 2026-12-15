"""5-minute watcher for a C1 leg: item progress, mean-based ETA, errors, AC / battery. Exits when the watched pid ends."""
import json, os, subprocess, sys, time
log, pid, total, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
t0 = time.time()
while True:
    alive = subprocess.run(["ps", "-p", str(pid)], capture_output=True).returncode == 0
    lines = open(log, errors="replace").read().splitlines() if os.path.exists(log) else []
    items = [json.loads(l) for l in lines if l.startswith('{"item"')]
    secs = [i["seconds"] for i in items]
    mean = sum(secs) / len(secs) if secs else None
    errs = [l for l in lines if "Error" in l or "REFUSED" in l or "Traceback" in l]
    ac = subprocess.run(["pmset", "-g", "ac"], capture_output=True, text=True).stdout
    batt = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout.splitlines()[-1].split("\t")[-1]
    rec = {"at": time.strftime("%FT%TZ", time.gmtime()), "alive": alive, "items": len(items), "of": total,
           "mean_s": round(mean, 1) if mean else None, "eta_min": round(mean * (total - len(items)) / 60) if mean else None,
           "max_tokens": max((i["tokens"] for i in items), default=None),
           "terms": {t: sum(1 for i in items if i["termination"] == t) for t in {i["termination"] for i in items}},
           "errors": len(errs), "last_step": next((l for l in reversed(lines) if l.startswith("STEP")), None),
           "ac_140w": "140W" in ac.replace(" ", "") or "Wattage = 140W" in ac, "batt": batt.strip()}
    open(out, "a").write(json.dumps(rec) + "\n")
    if not alive:
        break
    time.sleep(300)
