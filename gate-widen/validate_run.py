"""C432 validation-only run (never a push gate): the stack suite in a gate-identical clone with an explicit worker count and an
optional order seed; keeps the JUnit + stack-suite evidence. Usage:
  PYTHONPATH=<stack>/benchmark <stack>/.venv-bench/bin/python validate_run.py <stack> <sha> <out dir> <workers> [<order seed>]
"""
import json, os, shutil, sys, time
from pathlib import Path

from bench import local_gate as g

live, sha, out, workers = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
seed = sys.argv[5] if len(sys.argv) > 5 else None
out.mkdir(parents=True, exist_ok=False)
wd = Path(os.environ["STACK_WORKDIR"])
if g._real_busy():
    sys.exit("refusing: box busy: " + "; ".join(g._real_busy()))
lock = g._hold_running(wd)
sha = g._git(live, "rev-parse", f"{sha}^{{commit}}")
base = g.pushed_base(live)
scratch = wd / "gate-widen" / "validate-scratch" / f"stack-{sha[:12]}-{time.time_ns()}"
log = dict(sha=sha, workers=workers, order_seed=seed, started=time.strftime("%Y-%m-%d %H:%M:%S"), steps=[])
t_all = time.monotonic()
try:
    for step in g.steps_for("stack", scratch, None, None, pushed_base=base):
        t0 = time.monotonic()
        if step.name == "clone":
            g.clone_scratch(live, sha, scratch); g._fetch_pushed_base(scratch, live, base); rc, text = 0, ""
        elif step.name == "submodules":
            g._submodules(scratch, live); rc, text = 0, ""
        else:
            env, argv = dict(step.env), list(step.argv)
            if step.name == "pytest":
                env["MLX_STACK_GATE_WORKERS"] = workers
                if seed is not None:
                    argv.insert(len(argv) - 1, f"--order-seed={seed}")
            rc, text = g._real_runner(argv, step.cwd, env)
        log["steps"].append(dict(name=step.name, rc=rc, seconds=round(time.monotonic() - t0, 1), tail=text[-3000:]))
        (out / f"step-{step.name}.log").write_text(text)
        print(f"[validate] {step.name} rc={rc} {log['steps'][-1]['seconds']}s", flush=True)
        if rc != 0 and step.name != "pytest":
            break
finally:
    log["wall_s"] = round(time.monotonic() - t_all, 1)
    log["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
    junit = scratch / ".gate-junit.xml"
    if junit.exists():
        shutil.copyfile(junit, out / "junit.xml")
    ev = scratch / ".gate-junit.stack-suite"
    if ev.is_dir():
        shutil.copytree(ev, out / "stack-suite", symlinks=True)
    (out / "validate.json").write_text(json.dumps(log, indent=1))
    lock.release() if hasattr(lock, "release") else None
    shutil.rmtree(scratch, ignore_errors=True)
    print(f"[validate] done wall {log['wall_s']}s", flush=True)
