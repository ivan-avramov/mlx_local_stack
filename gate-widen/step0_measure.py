"""C432 Step 0: one healthy serial run of the stack suite in a gate-identical clone, keeping JUnit + manifests.

Measurement only: no receipt, no policy digest. Mirrors bench.local_gate steps for repo=stack, sets
MLX_STACK_GATE_WORKERS=1 explicitly, holds the gate RUNNING lock, probes Docker at start and end.
Usage: PYTHONPATH=<stack>/benchmark <stack>/.venv-bench/bin/python step0_measure.py <stack repo> <sha> <out dir>
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

from bench import local_gate as g

live, sha, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=False)
wd = Path(os.environ["STACK_WORKDIR"])
docker = shutil.which("docker") or str(Path.home() / ".orbstack/bin/docker")


def docker_ok():
    r = subprocess.run([docker, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True)
    return r.returncode == 0, (r.stdout or r.stderr).strip()[:200]


log = dict(sha=sha, started=time.strftime("%Y-%m-%d %H:%M:%S"), steps=[], docker_start=docker_ok())
if not log["docker_start"][0]:
    sys.exit(f"refusing: docker unreachable: {log['docker_start'][1]}")
if g._real_busy():
    sys.exit("refusing: box busy: " + "; ".join(g._real_busy()))
lock = g._hold_running(wd)
sha = g._git(live, "rev-parse", f"{sha}^{{commit}}")
base = g.pushed_base(live)
scratch = wd / "gate-widen" / "step0-scratch" / f"stack-{sha[:12]}-{time.time_ns()}"
try:
    for step in g.steps_for("stack", scratch, None, None, pushed_base=base):
        t0 = time.monotonic()
        if step.name == "clone":
            g.clone_scratch(live, sha, scratch)
            g._fetch_pushed_base(scratch, live, base)
            rc, text = 0, ""
        elif step.name == "submodules":
            g._submodules(scratch, live)
            rc, text = 0, ""
        else:
            env = dict(step.env)
            if step.name == "pytest":
                env["MLX_STACK_GATE_WORKERS"] = "1"
            rc, text = g._real_runner(step.argv, step.cwd, env)
        secs = round(time.monotonic() - t0, 1)
        log["steps"].append(dict(name=step.name, rc=rc, seconds=secs, tail=text[-2000:]))
        (out / f"step-{step.name}.log").write_text(text)
        print(f"[step0] {step.name} rc={rc} {secs}s", flush=True)
        if rc != 0 and step.name != "pytest":
            break
finally:
    log["docker_end"] = docker_ok()
    log["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
    junit = scratch / ".gate-junit.xml"
    if junit.exists():
        shutil.copyfile(junit, out / "junit.xml")
    ev = scratch / ".gate-junit.stack-suite"
    if ev.is_dir():
        shutil.copytree(ev, out / "stack-suite", symlinks=True)
    (out / "step0.json").write_text(json.dumps(log, indent=1))
    lock.release() if hasattr(lock, "release") else None
    print(f"[step0] done docker_end={log['docker_end']}", flush=True)
