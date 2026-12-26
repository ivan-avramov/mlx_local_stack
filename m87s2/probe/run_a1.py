import subprocess, os, datetime, sys
W = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); c = W + "/impl"
if os.fork(): os._exit(0)
os.setsid()
st = lambda t: open(W + "/a1/real.status", "a").write(f"{datetime.datetime.now(datetime.timezone.utc):%FT%TZ} {t}\n")
V = "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"; O = "caslca/Ornith-1.0-35B-mlx-uniform-4bit"
tq = ["--kv-quant-scheme", "turboquant", "--kv-bits", "4"]
for n, m, s, x in (("v", V, "v", tq), ("v-mma", V, "v-mma", tq), ("ornith", O, "none", [])):
    st("START " + n)
    try:
        r = subprocess.run([c + "/.venv/bin/python", W + "/probe/a1_served.py", "--served", s, "--model", m, "--draft-model", m + "-mtp-drafter", *x, "--capacity", "4096",
            "--out", f"{W}/a1/real-{n}.json"], cwd=c, env=dict(os.environ, PYTHONPATH=c, HF_HUB_OFFLINE="1"), stdout=open(f"{W}/a1/real-{n}.log", "w"), stderr=subprocess.STDOUT, timeout=1500).returncode
    except subprocess.TimeoutExpired: r = "timeout"
    st(f"END {n} rc={r}")
st("ALLDONE")
