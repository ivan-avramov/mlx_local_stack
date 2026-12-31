"""C147 chain operations: router/worker lifecycle, gates, run log, leg validation, cancellation predicate.

Extracted from the frozen M59 runner (benchmark/chains/m59/run_m59.py) with its tripwires intact; every external
effect (ps/lsof/pmset/vm_stat, HTTP, process spawn, sleep) goes through an injectable callable so the module is
tested on fake outputs. `leg_rate_check` and `mem_watchdog.py` are deliberately NOT carried over (spec 3).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

SCAFFOLD = "opencode-v2-web-tg1"
TG2_SCAFFOLD = "opencode-v2-web-tg2"          # M76 B4b-1: its rows' grade receipts are tg2_grade's
PICK1 = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
PICK2 = "Qwen3.8-27B-mlx-uniform-4bit"
GRADER_IMAGE = "aider-benchmark"     # P290: the Go grader image, as structured_grade/opencode_common run it
BUSY = ("mlx_vlm.server", "mlx_vlm/server", "mlx-serve start", "session_cache_probe", "opencode run",
        "run.py generate", "run_opencode_probe", "run_tg1_probe", "run_oc_probe", "run_agentbench_os", "runserver.sh")
SELF_MARKERS = ("run_tg1_chain.py", "run_m64_chain.py", "run_inject.py", "drive_chain.sh", "drive_inject.sh")
GRADER_TIMEOUT_S = {"python": 300, "go": 180}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
# M87 stage 3 D 3 (`--cache apc`): the APC arm's environment is exactly `bench.m87_s2_served.APC_ENV` (tested equal; not
# imported, so the chain's lifecycle closure stays free of the served instrument); the tenant is only a label. The two registry
# keys an APC entry carries, and the worker flags mlx-serve emits for them.
CACHES = ("shipped", "apc")
APC_ENV = {"APC_ENABLED": "1", "MLX_VLM_SERIAL_TEXT_APC": "1", "APC_DEFAULT_TENANT": "m87s2", "APC_DISK_ENABLED": "0"}
APC_KEYS = ("apc_max_hot", "apc_memory_limit_gb")
APC_FLAGS = {"apc_max_hot": "--apc-max-hot", "apc_memory_limit_gb": "--apc-memory-limit-gb"}
ENV_PAIR = re.compile(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=(\S*)")
# The item's APC bracket (read in the fork, mlx-vlm `apc_serial.py` / `generate/dispatch.py`): `exact_hits` and
# `restored_tokens` move on the serial routes `apc` (a parked chat restored, `move`) and `copy` (another record's prefix);
# route `live` (the chat continued in place, the usual turn of one agent) moves no counter and is seen only in the route line.
APC_COUNTERS = ("exact_hits", "restored_tokens")
APC_RESTORING_ROUTES = ("live", "apc", "copy")
ROUTE_LINE = re.compile(r"SABLE_APC request=\S+ route=(\S+) restored_tokens=(\d+)")
APC_IDLE_POLLS, APC_POLL_S, APC_METRICS_TRIES = 60, 2.0, 12       # in_flight == 0 within 120 s; counters within 22 s


def is_apc_var(name):
    """The APC variable rule of `s34_carry_over.apc_vars`: any `APC_*`, any name containing `SERIAL_TEXT_APC`."""
    return name.startswith("APC_") or "SERIAL_TEXT_APC" in name


def _num_eq(a, b):
    try:
        return a is not None and b is not None and not isinstance(b, bool) and float(a) == float(b)
    except (TypeError, ValueError):
        return False


def apc_key_problems(entry):
    """The two APC keys of a served entry: `apc_max_hot` an int >= 1, `apc_memory_limit_gb` a number > 0."""
    hot, gb = entry.get("apc_max_hot"), entry.get("apc_memory_limit_gb")
    bad = []
    if not (isinstance(hot, int) and not isinstance(hot, bool) and hot >= 1):
        bad.append("apc_max_hot")
    if not (isinstance(gb, (int, float)) and not isinstance(gb, bool) and gb > 0):
        bad.append("apc_memory_limit_gb")
    return bad


def cache_fact_problems(cache, apc_enabled, fingerprint, *, strict):
    """M87 stage 3: a manifest's recorded cache facts (`runtime.apc_enabled`, the router's; `runtime.arm_identity`, the effective
    worker fingerprint: `apc` from the verified router / worker environments, the served `entry`, the output `flags`) against the
    arm's cache. APC: every fact must say APC with the entry's two keys. Shipped: no fact may say APC; `strict` (compare / check)
    also requires the facts to be recorded."""
    fp = fingerprint if isinstance(fingerprint, dict) else {}
    apc, entry, flags = fp.get("apc"), fp.get("entry") or {}, fp.get("flags") or {}
    p = []
    if cache == "apc":
        if apc != {"router": "1", "worker": "1"} or str(apc_enabled) != "1":
            p.append(f"the recorded facts say APC off (router/worker APC_ENABLED {apc!r}, runtime.apc_enabled {apc_enabled!r})")
        missing = apc_key_problems(entry)
        if missing:
            p.append(f"the fingerprint's served entry lacks {missing}")
        for key, flag in APC_FLAGS.items():
            if not _num_eq(flags.get(flag), entry.get(key)):
                p.append(f"the fingerprint's worker {flag} {flags.get(flag)!r} != entry {key} {entry.get(key)!r}")
        return p
    on = ((isinstance(apc, dict) and any(v not in ("0",) for v in apc.values()))
          or apc_enabled not in (None, "0", "unknown")
          or any(entry.get(k) is not None for k in APC_KEYS) or any(f in flags for f in APC_FLAGS.values()))
    if on:
        p.append(f"a shipped arm ran with APC (router/worker APC_ENABLED {apc!r}, runtime.apc_enabled {apc_enabled!r})")
    elif strict and (apc != {"router": "0", "worker": "0"} or str(apc_enabled) != "0"):
        p.append(f"the APC facts are not recorded as off (router/worker {apc!r}, runtime.apc_enabled {apc_enabled!r})")
    return p


class ChainAbort(Exception):
    """A chain-level abort; the runner maps it to its exit code (2 unless stated)."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def utc_stamp(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def file_sha(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


# --------------------------------------------------------------------------- run log
class RunLog:
    """RUNLOG.md append + stdout, UTC timestamps. `out` and `clock` are injectable."""

    def __init__(self, path, out=None, clock=None):
        self.path = Path(path)
        self.out = out or (lambda s: print(s, flush=True))
        self.clock = clock or time.time
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg):
        line = f"{utc_stamp(self.clock())} {msg}"
        self.out(line)
        with self.path.open("a") as f:
            f.write("- " + line + "\n")
        return line


# --------------------------------------------------------------------------- overlay
def overlay_header(predictor, raw):
    """M63 ON overlay header; it names the registry it was generated from (checked for staleness on reuse)."""
    return (f"# M63 BENCH OVERLAY (predictor {predictor}) -- generated from main_models.yaml sha256 "
            f"{hashlib.sha256(raw.encode()).hexdigest()[:16]}; the registry verbatim (shipped draft_*/mtp_verify_scan "
            f"kept). NEVER commit; never point the daily-driver router at it.\n")


def argv_flag(tokens, flag):
    """M63 (M5): every value of `--flag value` / `--flag=value` in argv order (a trailing bare flag gives None)."""
    vals = []
    for i, tok in enumerate(tokens):
        if tok == flag:
            vals.append(tokens[i + 1] if i + 1 < len(tokens) else None)
        elif tok.startswith(flag + "="):
            vals.append(tok[len(flag) + 1:])
    return vals


def require_mtp(registry, names):
    """M63: every named model declares the shipped mtp predictor (draft_kind mtp + a draft_model)."""
    by_name = {m.get("name"): m for m in registry.get("models") or []}
    missing = [n for n in names
               if (by_name.get(n) or {}).get("draft_kind") != "mtp" or not (by_name.get(n) or {}).get("draft_model")]
    if missing:
        raise ChainAbort(f"M63 overlay: registry lacks the mtp predictor for {missing}")


C177_KEYS = ("draft_kind", "draft_model", "mtp_verify_scan")      # the three registry keys an MTP-ON entry carries (B2 spec 6.2)


def require_served_entries(registry, models, predictor, cache="shipped"):
    """C221 (B2 spec 6.1 / 6.2): every model in `models` is a `models:` entry of the served committed registry, and
    `--predictor` is an ASSERTION of that entry's committed state: `mtp` = all three C177 keys (draft_kind mtp, a draft_model,
    an mtp_verify_scan), `off` = none of them. M87 stage 3: `--cache` likewise: `apc` = both APC keys, `shipped` = neither.
    Nothing is generated or rewritten; a mismatch raises ChainAbort."""
    import yaml
    try:
        doc = yaml.safe_load(Path(registry).read_text()) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ChainAbort(f"the served registry {Path(registry).name} is unreadable ({type(e).__name__})") from None
    by_name = {m.get("name"): m for m in doc.get("models") or [] if isinstance(m, dict)}
    unknown = [m for m in models if m not in by_name]
    if unknown:
        raise ChainAbort(f"unknown model(s) {unknown}: not a models: entry of the served registry {Path(registry).name}")
    problems = []
    for model in models:
        entry = by_name[model]
        kind = entry.get("draft_kind")
        have = {"draft_kind": kind not in (None, "", "none", "off"), "draft_model": bool(entry.get("draft_model")),
                "mtp_verify_scan": bool(entry.get("mtp_verify_scan"))}
        if predictor == "mtp" and not (all(have.values()) and kind == "mtp"):
            problems.append(f"{model}: lacks {[k for k in C177_KEYS if not have[k]] or ['draft_kind: mtp']} of the C177 keys")
        elif predictor != "mtp" and any(have.values()):
            problems.append(f"{model}: carries {[k for k in C177_KEYS if have[k]]}")
    if problems:
        raise ChainAbort(f"--predictor {predictor} asserts the committed entry state ("
                         f"{'all three C177 keys' if predictor == 'mtp' else 'none of the C177 keys'}): " + "; ".join(problems))
    for model in models:
        entry = by_name[model]
        if cache == "apc" and apc_key_problems(entry):
            problems.append(f"{model}: lacks a valid {apc_key_problems(entry)}")
        elif cache != "apc" and any(entry.get(k) is not None for k in APC_KEYS):
            problems.append(f"{model}: carries {[k for k in APC_KEYS if entry.get(k) is not None]}")
    if problems:
        raise ChainAbort(f"--cache {cache} asserts the committed entry state ("
                         f"{'both APC keys' if cache == 'apc' else 'no APC key'}): " + "; ".join(problems))


def make_overlay(src, dst, predictor="off", require=()):
    """Draft-OFF bench overlay. Recipe copied from benchmark/chains/m59/make_overlay.py (M59): the registry with
    every draft_*/moe_expand/mtp_verify_scan field removed. NEVER commit; never point the daily driver at it.
    M63 `predictor="mtp"`: the registry VERBATIM (the shipped state) behind a header; every model in `require`
    must declare `draft_kind: mtp` and a `draft_model`."""
    import yaml
    raw = Path(src).read_text()
    d = yaml.safe_load(raw)
    if predictor == "mtp":
        require_mtp(d, require)
        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(overlay_header("mtp", raw) + raw)
        return str(dst)
    for m in d["models"]:
        for k in [k for k in m if k.startswith("draft") or k in ("moe_expand", "mtp_verify_scan")]:
            m.pop(k)
    head = (f"# C147 BENCH OVERLAY (draft-OFF) -- generated from main_models.yaml sha256 "
            f"{hashlib.sha256(raw.encode()).hexdigest()[:16]}; every draft_*/moe_expand/mtp_verify_scan field "
            f"removed (recipe of M59 make_overlay.py). NEVER commit; never point the daily-driver router at it.\n")
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(head + yaml.safe_dump(d, sort_keys=False))
    return str(dst)


# --------------------------------------------------------------------------- default effects
class Result:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def default_sh(cmd, *, timeout=120, cwd=None, env=None, shell=False):
    """Run in its OWN session; a timeout signals only that group (ownership by session, never by path)."""
    p = subprocess.Popen(cmd, shell=shell, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL, text=True, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise
    return Result(out, err, p.returncode)


def default_http(base, path, body=None, timeout=900, headers=None):
    req = urllib.request.Request(base + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout).read()


def default_create_time(pid):
    import psutil
    from bench.proc_guard import start_time
    return start_time(psutil.Process(int(pid)))   # C151: never the clock-adjusted create_time()


def default_parents(pid):
    """[{pid, create_time}] of the process itself and every ancestor. psutil's parents() compares its clock-adjusted
    create_time() (C151); this is the same walk with identity = start_time() and parent reuse (a parent younger than
    its child) decided on the monotonic start_order(), wall clock only where an order is unreadable (root-owned
    launchd/kernel_task)."""
    import psutil
    from bench import proc_guard as pg

    def order(proc):
        try:
            return pg.start_order(proc)
        except psutil.AccessDenied:
            return None
    lowest = psutil.pids()[0]
    p = psutil.Process(int(pid))
    chain, p_order = [{"pid": p.pid, "create_time": pg.start_time(p)}], order(p)
    while p.pid != lowest:
        ppid = p.ppid()
        if ppid is None:
            break
        try:
            q = psutil.Process(ppid)
            qt, q_order = pg.start_time(q), order(q)
        except psutil.NoSuchProcess:
            break
        if (q_order > p_order) if None not in (q_order, p_order) else (qt > chain[-1]["create_time"]):
            break
        chain.append({"pid": q.pid, "create_time": qt})
        p, p_order = q, q_order
    return chain


def env_tripwires(env_text, overlay, cache="shipped"):
    """Router/worker environment tripwires over `ps -E` output (spec 3, M59). M87 stage 3 `cache="apc"`: the APC variables
    (by `is_apc_var`) are exactly `APC_ENV` (names only in the message); shipped: no `APC_ENABLED` at all (as before)."""
    probs = []
    if not re.search(rf"(^|\s)MLX_SERVE_CONFIG={re.escape(str(overlay))}(\s|$)", env_text):
        probs.append("MLX_SERVE_CONFIG")
    if not re.search(r"(^|\s)MLX_VLM_CACHE_SESSION_MAX=1(\s|$)", env_text):
        probs.append("SESSION_MAX")
    if cache == "apc":
        got = {k: v for k, v in ENV_PAIR.findall(env_text or "") if is_apc_var(k)}
        if got != APC_ENV:
            wrong = sorted(k for k in set(got) | set(APC_ENV) if got.get(k) != APC_ENV.get(k))
            probs.append(f"APC environment is not exactly the APC arm's (differs in {wrong})")
    elif "APC_ENABLED" in env_text:
        probs.append("APC_ENABLED present")
    return probs


def parse_power(ac_out, batt_out):
    w = re.search(r"Wattage\s*=\s*(\d+)\s*W", ac_out or "")
    v = re.search(r"Voltage\s*=\s*(\d+)\s*(mV|V)", ac_out or "")
    b = re.search(r"(\d+)%", batt_out or "")
    volts = None
    if v:
        volts = int(v.group(1)) / 1000 if v.group(2) == "mV" else int(v.group(1))
    return {"watts": int(w.group(1)) if w else None, "volts": volts, "batt": int(b.group(1)) if b else None}


def parse_free_mb(vm_out):
    ps = re.search(r"page size of (\d+) bytes", vm_out or "")
    free = re.search(r"Pages free:\s+(\d+)\.", vm_out or "")
    spec = re.search(r"Pages speculative:\s+(\d+)\.", vm_out or "")
    if not (ps and free):
        return None
    pages = int(free.group(1)) + (int(spec.group(1)) if spec else 0)
    return pages * int(ps.group(1)) // (1024 * 1024)


class ChainOps:
    """Stack operations with injectable effects. `sh(cmd, timeout=, cwd=, env=, shell=)` returns an object with
    .stdout/.returncode; `http(path, body=None, timeout=)` returns bytes; `popen` spawns the router."""

    def __init__(self, repo, workdir, overlay, log, *, sh=None, http=None, popen=None, sleep=time.sleep,
                 create_time=None, base="http://localhost:8000", registry=None, env_source=None, kill=None, parents=None, killpg=None,
                 predictor="off", out_root=None, cache="shipped"):
        self.repo, self.wd, self.overlay = Path(repo), Path(workdir), str(overlay)
        self.predictor = predictor
        if cache not in CACHES:
            raise ValueError(f"cache must be one of {CACHES}")
        self.cache = cache          # M87 stage 3: `apc` = the router runs with exactly APC_ENV, the worker must show the pool
        # M63: an ON arm keeps its router TMPDIR and A4 logs under its own out-root; P340: so does an OFF arm with a
        # non-default out-root (run_tg1_chain.make_ops); only the default OFF chain (out_root=None) keeps the C147 paths
        self.a4_log_dir = Path(out_root) if out_root else self.wd / "c147"
        self.log = log
        self.sh = sh or default_sh
        self._http = http or (lambda path, body=None, timeout=900: default_http(base, path, body, timeout))
        self.popen = popen or subprocess.Popen
        self.sleep = sleep
        self.create_time = create_time or default_create_time
        self.registry = Path(registry) if registry else self.repo / "main_models.yaml"
        self.env_source = env_source if env_source is not None else os.environ
        self.tmpdir = self.a4_log_dir / "tmp"
        self.py = self.repo / ".venv-bench/bin/python"
        self.receipt = self.wd / "session_gate/a4_v2_latest.json"
        self.loaded = None
        self.kill = kill or os.kill
        self.parents = parents or default_parents
        self.killpg = killpg or os.killpg
        self.router = None          # identities of what THIS process started: {pid, create_time, spawned: {pid, create_time}}
        self.router_config_sha = None
        self.worker_started = None

    # -- environment
    def env_base(self):
        env = {k: v for k, v in self.env_source.items() if k != "APC_ENABLED"}
        dotenv = self.repo / ".env"
        if dotenv.is_file():
            for line in dotenv.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.replace("export ", "").strip()] = v.strip().strip('"').strip("'")
        env.pop("APC_ENABLED", None)
        if self.cache == "apc":                    # exactly the APC arm's variables: none inherited from the shell or .env
            for k in [k for k in env if is_apc_var(k)]:
                env.pop(k)
            env.update(APC_ENV)
        env["STACK_WORKDIR"] = str(self.wd)
        env["MLX_SERVE_CONFIG"] = self.overlay
        env["MLX_VLM_CACHE_SESSION_MAX"] = "1"
        env["MLX_VLM_LOG_FILE"] = "logs/mlx_vlm.log"
        env["MLX_VLM_LOG_LEVEL"] = "INFO"
        env["TMPDIR"] = str(self.tmpdir)
        self.tmpdir.mkdir(parents=True, exist_ok=True)
        return env

    def ensure_overlay(self):
        if self.predictor == "mtp":
            import yaml
            raw = self.registry.read_text()
            require_mtp(yaml.safe_load(raw), (PICK1, PICK2))        # on every use, reused overlay or not
            path = Path(self.overlay)
            if path.is_file():
                if path.read_text() != overlay_header("mtp", raw) + raw:      # the whole file, not just its header
                    raise ChainAbort(f"M63 overlay stale: {path} is not the current registry verbatim")
            else:
                make_overlay(self.registry, self.overlay, predictor="mtp", require=(PICK1, PICK2))
            return self.overlay
        if not Path(self.overlay).is_file():
            make_overlay(self.registry, self.overlay)
        return self.overlay

    def overlay_sha(self):
        return file_sha(self.overlay)

    # -- state
    def power_state(self):
        ac = self.sh(["pmset", "-g", "ac"]).stdout
        batt = self.sh(["pmset", "-g", "batt"]).stdout
        return parse_power(ac, batt)

    def orphans_clean(self):
        o = self.sh([str(self.repo / "scripts/sweep_orphan_shells.sh")]).stdout
        return "no orphaned" in o

    def power_ok(self):
        """140 W AND 28 V adapter, battery strictly > 20 %, orphan-shell sweep clean."""
        s = self.power_state()
        orphans = self.orphans_clean()
        ok = (s["watts"] == 140 and s["volts"] == 28 and s["batt"] is not None and s["batt"] > 20 and orphans)
        self.log(f"GATE adapter={s['watts']}W {s['volts']}V batt={s['batt']}% orphans={'0' if orphans else 'PRESENT'}"
                 f" -> {'ok' if ok else 'FAIL'}")
        return bool(ok)

    def docker_ok(self, images=None):
        """P290: Go grading runs in docker; with the probes' own environment (D1), the daemon must answer `docker info`
        and the grader image must exist (D2). A missing binary, an error or a timeout = down. `images` (M76 B4b-1: the
        corpus's grader images, tg2's `tg2-grader` among them) replaces tg1's one image."""
        env = self.env_base()

        def answer(cmd):
            try:
                r = self.sh(cmd, timeout=30, env=env)
                return (r.stdout or "").strip() if r.returncode == 0 else ""
            except (OSError, subprocess.TimeoutExpired):
                return ""
        version = answer(["docker", "info", "--format", "{{.ServerVersion}}"])
        found = {}
        for image in (tuple(images) if images else (GRADER_IMAGE,)):
            found[image] = answer(["docker", "image", "inspect", image, "--format", "{{.Id}}"]) if version else ""
        ok = bool(version and all(found.values()))
        self.log(f"GATE docker={version or 'DOWN'} " + " ".join(f"{i}={'present' if v else 'MISSING'}" for i, v in found.items())
                 + f" -> {'ok' if ok else 'FAIL'}")
        return ok

    def free_mem_mb(self):
        return parse_free_mb(self.sh(["vm_stat"]).stdout)

    def listeners(self, port=8000):
        out = self.sh(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp"]).stdout
        return sorted({int(line[1:]) for line in out.splitlines() if line.startswith("p") and line[1:].isdigit()})

    def busy_procs(self):
        out = self.sh(["ps", "-axo", "pid=,command="]).stdout
        me = os.getpid()
        res = []
        for line in out.splitlines():
            parts = line.split(None, 1)
            if len(parts) < 2 or not parts[0].isdigit() or int(parts[0]) == me:
                continue
            if any(m in line for m in SELF_MARKERS):
                continue
            if any(b in line for b in BUSY):
                res.append(line.strip())
        return res

    def start_state(self):
        s = self.power_state()
        busy = self.busy_procs()
        return {"watts": s["watts"], "volts": s["volts"], "batt": s["batt"], "free_mem_mb": self.free_mem_mb(),
                "busy": busy, "orphans_clean": self.orphans_clean()}

    def proc_env(self, pid):
        return self.sh(["ps", "-o", "command=", "-E", "-p", str(pid)]).stdout

    # -- router
    def start_router(self):
        if self.listeners():
            raise ChainAbort(f"REFUSED: :8000 already bound by {self.listeners()}")
        busy = self.busy_procs()
        if busy:
            raise ChainAbort("REFUSED: busy processes present: " + "; ".join(busy)[:600])
        env = self.env_base()
        cmd = ["uv", "run", "--frozen", "--no-sync", "mlx-serve", "start"]
        apc = "".join(f"{k}={v} " for k, v in APC_ENV.items()) if self.cache == "apc" else ""
        self.log(f"RUN router: MLX_VLM_CACHE_SESSION_MAX=1 {apc}MLX_SERVE_CONFIG={self.overlay} {' '.join(cmd)} "
                 f"(cwd={self.repo})")
        (self.repo / "logs").mkdir(exist_ok=True)
        with open(self.repo / "logs/main_model.log", "a") as lf:
            proc = self.popen(cmd, cwd=str(self.repo), env=env, stdout=lf, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, start_new_session=True)
        spawned = None
        if getattr(proc, "pid", None):
            try:
                spawned = {"pid": proc.pid, "create_time": self.create_time(proc.pid)}
            except Exception:  # noqa: BLE001
                spawned = {"pid": proc.pid, "create_time": None}
        try:
            for _ in range(120):
                if self.listeners():
                    break
                self.sleep(2)
            ls = self.listeners()
            if len(ls) != 1:
                raise ChainAbort(f"TRIPWIRE: expected one :8000 listener, found {ls}")
            pid = ls[0]
            try:
                chain = self.parents(pid)
            except Exception:  # noqa: BLE001
                chain = []
            if not (spawned and spawned.get("create_time") is not None
                    and any(c["pid"] == spawned["pid"] and c["create_time"] == spawned["create_time"] for c in chain)):
                self.log(f"REFUSED: :8000 listener pid {pid} is neither the spawned router {spawned} nor its "
                         f"descendant; foreign (diagnostic only), nothing recorded as own")
                raise ChainAbort(f"TRIPWIRE: :8000 listener {pid} not owned by the router this process spawned")
            self.router = {"pid": pid, "create_time": self.create_time(pid), "spawned": spawned}    # ours from here on
            self.router_config_sha = file_sha(self.overlay)
            e = self.proc_env(pid)
            probs = (["not mlx-serve"] if "mlx-serve" not in e else []) + env_tripwires(e, self.overlay, self.cache)
            cwd = self.sh(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"]).stdout
            if str(self.repo) not in cwd:
                probs.append("cwd not the stack repo")
            self.log(f"router pid={pid} owns :8000; problems={probs or 'none'}")
            if probs:
                raise ChainAbort("TRIPWIRE: router ownership/environment: " + "; ".join(probs))
            return pid
        except ChainAbort:
            self.router = None
            self._reap_spawned(spawned)
            raise

    def router_ok(self):
        """A6 (P371 3b): the router THIS process started is still the same process (pid + create_time), still the sole owner
        of :8000, and still serves the config it started with (the overlay's sha256). Any doubt is False."""
        if self.router is None or not self._alive(self.router):
            return False
        try:
            if self.listeners() != [self.router["pid"]]:
                return False
        except Exception:  # noqa: BLE001
            return False
        return file_sha(self.overlay) == getattr(self, "router_config_sha", None)

    def worktree_state(self, path):
        """B2 (P426, spec 16.4): the worktree at `path`'s `{head, clean, gitlinks: {path: sha}}`: HEAD, `git status --porcelain`
        empty (submodules included: a submodule off its gitlink shows as modified) and the two fork gitlinks."""
        def git(*args):
            res = self.sh(["git", "-C", str(path), *args], timeout=60)
            if getattr(res, "returncode", 0) != 0:
                raise ChainAbort(f"worktree state: git {args[0]} failed in {Path(path).name}")
            return res.stdout
        gitlinks = {}
        for line in git("ls-tree", "HEAD", "src/mlx-vlm", "src/mlx-serve").splitlines():
            meta, rel = line.split("\t", 1)                          # P578: never rebind `path` (git -C ran in the submodule)
            gitlinks[rel] = meta.split()[2]
        return dict(head=git("rev-parse", "HEAD").strip(), clean=git("status", "--porcelain").strip() == "", gitlinks=gitlinks)

    def last_leg_end(self):
        """B2 (P426, spec 1 / 16.4): the epoch seconds the Wave-2 sequencer recorded for the end of the previous leg in
        `$STACK_WORKDIR/p426/LAST_LEG_END`; None before any leg. An unreadable record is `ChainAbort`, never "no previous leg"."""
        from bench import p426_locks
        try:
            return p426_locks.read_last_leg_end(self.wd)
        except ValueError as exc:
            raise ChainAbort(str(exc)) from None

    def server_log_path(self):
        """B2 (P426): the worker log of the served worktree (`<WT>/logs/mlx_vlm.log`, append-only across legs)."""
        return Path(self.repo) / "logs" / "mlx_vlm.log"

    def read_log(self, path, start, end=None):
        """B2 (P426): the bytes `[start, end)` of the log file (`end=None`: to the end); empty past the end."""
        with open(path, "rb") as f:
            f.seek(start)
            return f.read() if end is None else f.read(max(0, end - start))

    # -- B2 (P426) receipt seams (spec 16.2 / 16.4 / 16.5): what a process IS. Values returned here (an environment) are
    # handed to `p426_receipt`, which records key names and non-secret values only; nothing here logs or writes them.
    def proc_argv(self, pid):
        import psutil
        try:
            return list(psutil.Process(int(pid)).cmdline())
        except psutil.Error as exc:
            raise ChainAbort(f"process {pid}: its command line is unreadable ({type(exc).__name__})") from None

    def proc_environ(self, pid):
        import psutil
        try:
            return dict(psutil.Process(int(pid)).environ())
        except psutil.Error as exc:
            raise ChainAbort(f"process {pid}: its environment is unreadable ({type(exc).__name__})") from None

    def descendants(self, pid):
        """The pids of every (transitive) child of `pid`; empty when it is gone."""
        import psutil
        try:
            return {c.pid for c in psutil.Process(int(pid)).children(recursive=True)}
        except psutil.NoSuchProcess:
            return set()

    def expected_worker_argv(self, registry_path, model):
        """The worker command line mlx-serve builds from `model`'s entry of `registry_path`: mlx-serve's own `_build_command`,
        run in the worktree's serving venv with the router's environment."""
        code = ("import json, sys\nfrom mlx_serve import config, process_manager as pm\n"
                "print(json.dumps(pm._build_command(config._load()[0][sys.argv[1]])))\n")
        env = dict(self.env_base(), MLX_SERVE_CONFIG=str(registry_path))
        try:
            r = self.sh([str(self.repo / ".venv/bin/python"), "-I", "-c", code, model], cwd=str(self.repo), env=env, timeout=120)
            argv = json.loads(r.stdout) if r.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            argv = None
        if not isinstance(argv, list) or not all(isinstance(t, str) for t in argv):
            raise ChainAbort(f"the mlx-serve command builder failed for {model} (the expected worker argv is unknown)")
        return argv

    def interpreter_inventory(self, pid, *, site_packages=None):
        """{path, inventory_sha256, editables} of the interpreter process `pid` runs (spec 16.2: a pid, never a path; an
        interpreter without a process is `interpreter_inventory_at`): for every non-editable distribution its name, version and
        each RECORD entry re-verified against the installed bytes (a mismatch or a missing file is `ChainAbort`, systemic),
        hashed as sorted (path, digest); editable distributions are reported by resolved source tree, gitlink and cleanliness,
        their metadata excluded. `site_packages` is the test seam."""
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise ChainAbort("interpreter_inventory takes a process id (an interpreter path is interpreter_inventory_at)")
        if site_packages is None:
            path = self.proc_argv(pid)[0]
            if not os.path.isabs(path):
                import psutil
                path = psutil.Process(pid).exe()
        return self._inventory(path if site_packages is None else None, site_packages)

    def interpreter_inventory_at(self, exe):
        """The same inventory for the interpreter at `exe`, for a process that does not exist yet (the probe's launch
        interpreter at the after-load checkpoint)."""
        return self._inventory(str(exe), None)

    def _inventory(self, path, site_packages):
        if site_packages is not None:
            site = Path(site_packages)
            path = str(site.parents[2] / "bin" / "python")
        else:
            r = self.sh([path, "-I", "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], timeout=60)
            if r.returncode != 0 or not r.stdout.strip():
                raise ChainAbort(f"interpreter {Path(path).name}: its site-packages cannot be determined")
            site = Path(r.stdout.strip())
        dists, editables, plain = [], {}, []
        for info in sorted(site.glob("*.dist-info")):
            meta = {}
            try:
                for line in (info / "METADATA").read_text(errors="replace").splitlines():
                    k, _, v = line.partition(":")
                    if k in ("Name", "Version") and k not in meta:
                        meta[k] = v.strip()
                    if not line.strip():
                        break
            except OSError:
                raise ChainAbort(f"distribution {info.name}: METADATA unreadable") from None
            name = re.sub(r"[-_.]+", "-", meta.get("Name", info.name.split("-")[0])).lower()
            direct = info / "direct_url.json"
            if direct.is_file() and (json.loads(direct.read_text()).get("dir_info") or {}).get("editable"):
                editables[name] = self._editable_state(name, json.loads(direct.read_text())["url"])
                continue
            plain.append((name, meta.get("Version", ""), self._record_rows(name, info / "RECORD")))
        claims = {}                                         # P579: a file several distributions' RECORDs list (e.g. both opencv wheels' cv2)
        for name, _, rows in plain:
            for rel, digest in rows:
                claims.setdefault(os.path.normpath(site / rel), []).append((name, digest))
        actual = {}                                         # (path, algorithm) -> the installed bytes' digest (review P2)
        for name, version, rows in plain:
            dists.append([name, version, self._verify_record(name, site, rows, claims, actual)])
        shared = [dict(path=os.path.relpath(f, site), claimants=sorted(n for n, _ in c),
                       matches=next(n for n, d in sorted(c) if self._matches(f, d, actual)))
                  for f, c in sorted(claims.items()) if len(c) > 1]
        dists.sort(key=lambda d: (d[0], d[1]))
        digest = hashlib.sha256(json.dumps([dists, shared], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return dict(path=path, inventory_sha256=digest, editables=dict(sorted(editables.items())))   # spec 16.2: shared paths enter the digest only

    @staticmethod
    def _record_rows(name, record):
        import csv
        try:
            rows = list(csv.reader(record.read_text().splitlines()))
        except OSError:
            raise ChainAbort(f"distribution {name}: its RECORD is unreadable") from None
        return [(row[0], row[1]) for row in rows if len(row) >= 2 and row[1]]   # RECORD itself, .pyc files: listed without a hash

    CANON_MAX_BYTES = 1 << 20                               # P580: larger files outside site-packages keep their RECORD digest
    WT_TOKEN = b"\x00<WT>\x00"                             # cannot occur in a text file, so never collides with literal content

    @staticmethod
    def _matches(f, recorded, actual):
        """Does the file at `f` hold the bytes `recorded` (`algo=digest`) names? Digests cached per (path, algorithm)."""
        import base64
        algo, _, want = recorded.partition("=")
        if (f, algo) not in actual:
            h = hashlib.new(algo)
            with open(f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            actual[(f, algo)] = base64.urlsafe_b64encode(h.digest()).rstrip(b"=").decode()
        return actual[(f, algo)] == want

    def _canonical(self, data):
        """`data` with the worktree root replaced only where it is a whole path prefix (followed by `/`, a quote, whitespace,
        NUL or the end), never inside a longer name such as `<WT>-cache` (review P3)."""
        roots = sorted({str(self.repo), str(Path(self.repo).resolve())}, key=len, reverse=True)
        pattern = re.compile(b"(?:" + b"|".join(re.escape(r.encode()) for r in roots) + b")(?=[/\\s'\"\x00]|$)")
        return pattern.sub(lambda m: self.WT_TOKEN, data)

    def _verify_record(self, name, site, rows, claims, actual):
        """Every RECORD entry re-verified against the installed bytes; a file another distribution also lists passes when its
        bytes equal one claimant's digest, each compared with its own algorithm (P579). An entry outside site-packages (a
        console script, whose shebang names the worktree) of at most `CANON_MAX_BYTES` enters the inventory as the sha256 of
        its content with the worktree root canonicalized (P580); a larger one keeps its RECORD digest."""
        entries = []
        for rel, recorded in rows:
            f = os.path.normpath(site / rel)
            try:
                ok = self._matches(f, recorded, actual) or any(self._matches(f, d, actual) for n, d in claims.get(f, ()) if n != name)
            except (OSError, ValueError):
                raise ChainAbort(f"RECORD of {name}: {rel} is missing or unreadable (systemic)") from None
            if not ok:
                raise ChainAbort(f"RECORD of {name}: {rel} differs from its recorded digest (systemic)")
            if rel.startswith("..") and os.path.getsize(f) <= self.CANON_MAX_BYTES:
                entries.append([rel, "wt-canonical-sha256=" + hashlib.sha256(self._canonical(Path(f).read_bytes())).hexdigest()])
            else:
                entries.append([rel, recorded])
        return sorted(entries)

    def _editable_state(self, name, url):
        from urllib.parse import unquote, urlparse
        tree = unquote(urlparse(url).path)

        def git(*args):
            r = self.sh(["git", "-C", tree, *args], timeout=60)
            return r.stdout.strip() if r.returncode == 0 else None
        head, dirty = git("rev-parse", "HEAD"), git("status", "--porcelain")
        clean = head is not None and dirty == ""
        try:                                                # "at the gitlink": the checkout is what the worktree's commit records
            rel = Path(tree).relative_to(self.repo).as_posix()
        except ValueError:
            rel = None
        if clean and rel is not None:
            r = self.sh(["git", "-C", str(self.repo), "rev-parse", f"HEAD:{rel}"], timeout=60)
            clean = r.returncode == 0 and r.stdout.strip() == head
        return dict(tree=tree, gitlink=head, clean=clean)

    def loaded_images(self, pid):
        """[{path, sha256}] of the native libraries the process actually loaded (`vmmap`: `lsof` lists descriptors, not loaded
        images): `libmlx.dylib` and `mlx.metallib`, each hashed."""
        r = self.sh(["vmmap", "-w", str(pid)], timeout=120)
        if r.returncode != 0:
            raise ChainAbort(f"vmmap of process {pid} failed (the loaded images are unknown)")
        paths = {m.group(1) for line in r.stdout.splitlines()
                 if (m := re.search(r"(/\S*(?:libmlx\.dylib|mlx\.metallib))\s*$", line))}
        # P583: Metal reads mlx.metallib through a descriptor it keeps open (never mapped as an image): take it from lsof — a
        # numbered descriptor, opened for reading, of a regular file, exactly one, beside the mapped libmlx.dylib (MLX loads its
        # colocated metallib); anything else is systemic (review: an inherited or unrelated descriptor never counts)
        if any(p.endswith("/mlx.metallib") for p in paths):
            paths = sorted(paths)                           # a mapped metallib (spec 6.4's first source) needs no descriptor
            return [dict(path=p, sha256=self._sha256_file(p)) for p in paths]
        r = self.sh(["lsof", "-Ffatn", "-p", str(pid)], timeout=120)
        if r.returncode != 0:
            raise ChainAbort(f"lsof of process {pid} failed (the loaded metallib is unknown)")
        files, cur = [], None
        for line in r.stdout.splitlines():
            if line[:1] == "f":
                cur = dict(f=line[1:])
                files.append(cur)
            elif cur is not None and line[:1] in "atn":
                cur[line[0]] = line[1:]
        metals = sorted({x["n"] for x in files if x.get("n", "").endswith("/mlx.metallib") and x["f"].isdigit()
                         and x.get("a", "").strip() in ("r", "u") and x.get("t") == "REG"})
        libs = [p for p in paths if p.endswith("/libmlx.dylib")]
        if len(metals) != 1 or len(libs) != 1 or Path(metals[0]).parent != Path(libs[0]).parent:
            raise ChainAbort(f"process {pid}: no single readable mlx.metallib descriptor beside its libmlx.dylib "
                             f"({len(metals)} candidate(s)) — the loaded metallib is unknown")
        return [dict(path=p, sha256=self._sha256_file(p)) for p in sorted(paths | set(metals))]

    @staticmethod
    def _sha256_file(p):
        try:
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
        except OSError:
            raise ChainAbort(f"the loaded image {p} cannot be hashed (systemic)") from None
        return h.hexdigest()

    def snapshot_hashes(self, model):
        """{target, drafter} of the served entry `model`: `{hf_path, revision, files: {rel: sha256}}` (the shape of the fork's
        `pins.json`), the drafter only for an entry that serves one; the revision is the hub cache's `refs/main`."""
        import yaml
        try:
            entry = next(m for m in (yaml.safe_load(Path(self.overlay).read_text()) or {}).get("models") or [] if m.get("name") == model)
        except (OSError, StopIteration, yaml.YAMLError):
            raise ChainAbort(f"snapshot hashes: {model} is not an entry of the served registry") from None
        env = self.env_source
        cache = next((Path(env[k]) for k in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE") if env.get(k)), None)
        if cache is None:
            cache = (Path(env["HF_HOME"]) / "hub" if env.get("HF_HOME") else
                     Path(env["XDG_CACHE_HOME"]) / "huggingface" / "hub" if env.get("XDG_CACHE_HOME") else
                     Path.home() / ".cache" / "huggingface" / "hub")

        def record(hf_path):
            repo = cache / ("models--" + hf_path.replace("/", "--"))
            try:
                rev = (repo / "refs" / "main").read_text().strip()
            except OSError:
                raise ChainAbort(f"snapshot {hf_path}: not in the hub cache (no refs/main)") from None
            snap = repo / "snapshots" / rev
            files = {}
            for p in sorted(snap.rglob("*")):
                rel = p.relative_to(snap).as_posix()
                if not p.is_file() or rel in ("README.md", ".gitattributes") or rel.startswith("evaluation/"):
                    continue
                h = hashlib.sha256()
                with open(p.resolve(), "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 22), b""):
                        h.update(chunk)
                files[rel] = h.hexdigest()
            return dict(hf_path=hf_path, revision=rev, files=files)
        drafter = entry.get("draft_model") if entry.get("draft_kind") == "mtp" else None
        return dict(target=record(entry["hf_path"]), drafter=record(drafter) if drafter else None)

    def _reap_spawned(self, spawned):
        """Refusal path: stop the process WE spawned (own session, start_new_session=True), never a foreign pid."""
        if not spawned or not spawned.get("pid"):
            return
        for sig, wait in ((signal.SIGTERM, 30), (signal.SIGKILL, 10)):
            if not self._alive(spawned):
                break
            self.log(f"refusal: signal {sig.name} -> process group of the spawned router pid {spawned['pid']}")
            try:
                self.killpg(spawned["pid"], sig)
            except ProcessLookupError:
                pass
            for _ in range(wait):
                if not self._alive(spawned):
                    break
                self.sleep(1)
        self.log(f"refusal: spawned pid {spawned['pid']} gone={not self._alive(spawned)}")

    # -- worker
    def worker_cmdlines(self, model):
        """mlx_vlm.server workers whose `--model` names `model` (path's last component; M7: never a substring hit,
        e.g. on a drafter id that contains the model name)."""
        out = self.sh(["ps", "-axo", "pid=,command="]).stdout
        return [ln.strip() for ln in out.splitlines()
                if "mlx_vlm.server" in ln and "uv run" not in ln
                and any((v or "").rstrip("/").split("/")[-1] == model for v in argv_flag(ln.split(), "--model"))]

    def worker_ident(self, model):
        w = self.worker_cmdlines(model)
        if len(w) != 1:
            return None
        pid = int(w[0].split()[0])
        try:
            return {"pid": pid, "create_time": self.create_time(pid)}
        except Exception:  # noqa: BLE001
            return None

    def worker_env_check(self, pid):
        probs = env_tripwires(self.proc_env(pid), self.overlay, self.cache)
        if probs:
            raise ChainAbort("TRIPWIRE: worker environment: " + "; ".join(probs))

    def load(self, model):
        why = self._require_own_router()
        if why:
            self.log(f"load {model} REFUSED (no HTTP sent): {why}")
            raise ChainAbort(f"load refused: {why}")
        self.log(f"RUN load {model}")
        self._http("/v1/models/load", {"model": model, "keep_alive": "240m"})
        w = []
        for _ in range(60):
            w = self.worker_cmdlines(model)
            if w:
                break
            self.sleep(5)
        if len(w) != 1:
            raise ChainAbort(f"TRIPWIRE: expected one worker for {model}, found {len(w)}")
        toks = w[0].split()
        if len(argv_flag(toks, "--model")) != 1:
            raise ChainAbort(f"TRIPWIRE: worker --model is not a single flag: {w[0][:300]}")
        kinds = argv_flag(toks, "--draft-kind")
        if len(kinds) > 1:
            raise ChainAbort(f"TRIPWIRE: worker has a duplicate --draft-kind {kinds}: {w[0][:300]}")
        kind = kinds[0] if kinds else None
        if self.predictor == "mtp":
            self.require_shipped_predictor(model, toks, kind, w[0])
        elif kind is not None and kind not in ("none", "off"):
            raise ChainAbort(f"TRIPWIRE: worker carries a predictor: {w[0][:300]}")
        pid = int(w[0].split()[0])
        self.worker_env_check(pid)
        self.require_cache_state(model, toks, w[0])
        ident = {"pid": pid, "create_time": self.create_time(pid), "cmdline": w[0]}  # P449: full — the receipts re-check it
        self.log(f"worker pid={pid} cmdline: {w[0][:400]}")
        self.loaded = model
        self.worker_started = {"pid": pid, "create_time": ident["create_time"], "model": model}
        return ident

    def require_shipped_predictor(self, model, toks, kind, cmdline):
        """M63 (M4, M7, M8): an ON worker serves exactly the served overlay's entry for `model`: --model its hf_path,
        --draft-kind mtp, its --draft-model, and every other predictor flag exactly as mlx-serve's _build_command
        emits it (--mtp-verify-scan unless unset/per_query, --mtp-verify-ab with it, suffix knobs only when > 0)."""
        import yaml
        try:
            served = yaml.safe_load(Path(self.overlay).read_text()) or {}
        except (OSError, yaml.YAMLError) as e:
            raise ChainAbort(f"TRIPWIRE: served overlay unreadable: {e}") from None
        entry = next((m for m in served.get("models") or [] if m.get("name") == model), None)
        if kind != "mtp" or not entry or entry.get("draft_kind") != "mtp":
            raise ChainAbort(f"TRIPWIRE: worker lacks the mtp predictor: {cmdline[:300]}")
        if argv_flag(toks, "--model") != [entry.get("hf_path")]:
            raise ChainAbort(f"TRIPWIRE: worker --model {argv_flag(toks, '--model')} != registry {entry.get('hf_path')!r}")
        drafters = argv_flag(toks, "--draft-model")
        if drafters != [entry.get("draft_model")]:
            raise ChainAbort(f"TRIPWIRE: worker --draft-model {drafters} != registry {entry.get('draft_model')!r}")
        scan = entry.get("mtp_verify_scan") or ""
        want = [] if scan in ("", "per_query") else [scan]
        scans = argv_flag(toks, "--mtp-verify-scan")
        if scans != want:
            raise ChainAbort(f"TRIPWIRE: worker --mtp-verify-scan {scans} != registry {want}")
        ab = sum(t == "--mtp-verify-ab" or t.startswith("--mtp-verify-ab=") for t in toks)
        if ab != (1 if want and entry.get("mtp_verify_ab") is True else 0):
            raise ChainAbort(f"TRIPWIRE: worker --mtp-verify-ab x{ab} != registry mtp_verify_ab={entry.get('mtp_verify_ab')!r}")
        for key, flag in (("draft_block_size", "--draft-block-size"), ("suffix_min_match", "--suffix-min-match"),
                          ("draft_cooldown", "--draft-cooldown")):
            v = entry.get(key) or 0
            expect = [str(v)] if isinstance(v, int) and v > 0 else []
            got = argv_flag(toks, flag)
            if got != expect:
                raise ChainAbort(f"TRIPWIRE: worker {flag} {got} != registry {key}={v!r}")

    def _served_entry(self, model):
        import yaml
        try:
            served = yaml.safe_load(Path(self.overlay).read_text()) or {}
        except (OSError, yaml.YAMLError) as e:
            raise ChainAbort(f"TRIPWIRE: served registry unreadable: {type(e).__name__}") from None
        entry = next((m for m in served.get("models") or [] if isinstance(m, dict) and m.get("name") == model), None)
        if entry is None:
            raise ChainAbort(f"TRIPWIRE: {model} is not an entry of the served registry")
        return served, entry

    def require_cache_state(self, model, toks, cmdline):
        """M87 stage 3: the loaded worker serves the arm's cache. Shipped: no APC flag in its argv. APC: its argv carries
        exactly the entry's `--apc-max-hot` / `--apc-memory-limit-gb`, and its own /metrics report the serial APC pool with
        that setting (so an arm cannot silently run without APC). Unreadable metrics after a bounded wait refuse."""
        flags = {k: argv_flag(toks, f) for k, f in APC_FLAGS.items()}
        if self.cache != "apc":
            carried = [APC_FLAGS[k] for k, v in flags.items() if v]
            if carried:
                raise ChainAbort(f"TRIPWIRE: --cache shipped: the worker carries {carried}: {cmdline[:300]}")
            return
        _, entry = self._served_entry(model)
        for key, flag in APC_FLAGS.items():
            if len(flags[key]) != 1 or not _num_eq(flags[key][0], entry.get(key)):
                raise ChainAbort(f"TRIPWIRE: worker {flag} {flags[key]} != registry {key}={entry.get(key)!r}")
        metrics = None
        for _ in range(12):
            metrics = self.worker_metrics()
            if metrics is not None:
                break
            self.sleep(5)
        if metrics is None:
            raise ChainAbort("TRIPWIRE: --cache apc: the worker's /metrics are unreadable (the APC pool is not shown)")
        srv = metrics.get("server") if isinstance(metrics, dict) else None
        blk = srv.get("apc") if isinstance(srv, dict) else None
        serial = blk.get("serial") if isinstance(blk, dict) else None
        if not (isinstance(blk, dict) and blk.get("enabled") is True and isinstance(serial, dict)):
            raise ChainAbort("TRIPWIRE: --cache apc: the worker reports no serial APC pool (server.apc.enabled / serial)")
        want = int(float(entry["apc_memory_limit_gb"]) * (1 << 30))
        if serial.get("max_hot") != entry["apc_max_hot"] or serial.get("memory_limit_bytes") != want:
            raise ChainAbort(f"TRIPWIRE: --cache apc: the worker's pool max_hot {serial.get('max_hot')!r} / memory_limit_bytes "
                             f"{serial.get('memory_limit_bytes')!r} != registry {entry['apc_max_hot']} / {want}")
        self.log(f"worker APC pool: max_hot={serial['max_hot']} memory_limit_bytes={serial['memory_limit_bytes']}")

    def worker_post(self, path, body, timeout):
        """POST to the registry's worker port (the bearer key when one is configured); returns the response bytes."""
        import yaml
        served = yaml.safe_load(Path(self.overlay).read_text()) or {}
        headers = {"content-type": "application/json"}
        key = self.env_base().get("MLX_VLM_SERVER_API_KEY")
        if key:
            headers["Authorization"] = "Bearer " + key
        req = urllib.request.Request(f"http://127.0.0.1:{int(served['mlx_port'])}{path}", data=json.dumps(body).encode(),
                                     method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def apc_counters(self, what):
        """M87 stage 3: the worker's APC service counters (`/metrics` `server.apc`: `exact_hits`, `restored_tokens`, moved by
        the serial pool's `move` (route apc) and `copy` routes; a chat continued in place, route `live`, moves neither).
        Unreadable after a bounded wait aborts the chain."""
        for n in range(APC_METRICS_TRIES):
            blk = ((self.worker_metrics() or {}).get("server") or {}).get("apc")
            got = {k: blk.get(k) for k in APC_COUNTERS} if isinstance(blk, dict) else {}
            if all(type(v) is int and v >= 0 for v in got.values()) and len(got) == len(APC_COUNTERS):
                return got
            if n + 1 < APC_METRICS_TRIES:
                self.sleep(APC_POLL_S)
        raise ChainAbort(f"APC counters {what}: the worker's /metrics show no server.apc {list(APC_COUNTERS)}; the chain aborts")

    def apc_log_path(self, model):
        """The worker's stderr log, where its `SABLE_APC` route lines go: mlx-serve writes each worker attempt's stderr to
        `$SABLE_MODEL_LOG_DIR` (else `$TMPDIR/mlx-manager-logs`) / `<model>.log`, from the router's environment (the rule of
        `m87_s1_served.worker_log_path`)."""
        env = self.env_base()
        d = env.get("SABLE_MODEL_LOG_DIR") or os.path.join(env.get("TMPDIR") or str(self.tmpdir), "mlx-manager-logs")
        return Path(d) / f"{model}.log"

    def _log_size(self, model, what):
        try:
            return Path(self.apc_log_path(model)).stat().st_size
        except OSError:
            raise ChainAbort(f"APC bracket {what}: the worker log is unreadable; the chain aborts") from None

    def apc_reset(self, model):
        """M87 stage 3: empty the worker's APC pool before an invocation (one item), so no item starts from another item's (or
        the A4 gate's) stored state, as on the shipped cache, where a new session never reuses another's (C102(b)). First the
        worker must report no request in flight (`/metrics` `summary.in_flight == 0`, a bounded wait, else abort). The worker
        must answer `{"enabled": true, "status": "cleared"}`; anything else, or a transport error, aborts the chain. The record
        opens the item's APC bracket: the counters and the worker log's size right after the reset (`apc_after_item`)."""
        if self.cache != "apc":
            raise ChainAbort("apc_reset on a --cache shipped arm (the shipped arm resets nothing between items)")
        why = self._require_own_router()
        if why:
            raise ChainAbort(f"APC pool reset refused (no HTTP sent): {why}")
        polls, fl = 0, None
        for polls in range(1, APC_IDLE_POLLS + 1):
            fl = in_flight(self.worker_metrics() or {})
            if fl == 0:
                break
            if polls < APC_IDLE_POLLS:
                self.sleep(APC_POLL_S)
        if fl != 0:
            raise ChainAbort(f"APC pool reset refused (no HTTP sent): the worker still reports in_flight={fl} after "
                             f"{APC_IDLE_POLLS * APC_POLL_S:.0f} s")
        try:
            raw = self.worker_post("/v1/cache/reset", {}, timeout=120)
        except Exception as e:  # noqa: BLE001
            raise ChainAbort(f"APC pool reset: transport error ({type(e).__name__}); the chain aborts, nothing is graded") from None
        try:
            doc = json.loads(raw)
        except (TypeError, ValueError):
            doc = None
        if not (isinstance(doc, dict) and doc.get("enabled") is True and doc.get("status") == "cleared"):
            raise ChainAbort(f"APC pool reset: the worker's answer is not cleared ({str(raw)[:200]})")
        rec = {"enabled": True, "status": "cleared", "at": utc_stamp(), "in_flight_polls": polls,
               "counters_after_reset": self.apc_counters("after the reset"), "log_offset": self._log_size(model, "after the reset")}
        self.log(f"APC pool reset ({model}): cleared")
        return rec

    def apc_after_item(self, model, reset):
        """M87 stage 3: close the item's APC bracket. The counters again, and the worker's `SABLE_APC request=<id> route=<r>
        restored_tokens=<n>` lines in the log bytes [the reset's offset, now): only this item's requests (one item per
        invocation, after the A4 gate and the reset). Route `live` (a chat continued in place) moves no counter, so the route
        lines are the evidence for it. Unreadable counters or log abort the chain."""
        after = self.apc_counters("after the item")
        start = reset["log_offset"]
        end = self._log_size(model, "after the item")
        try:
            data = self.read_log(self.apc_log_path(model), start, end) if end >= start else None
        except OSError:
            data = None
        if data is None:
            raise ChainAbort(f"APC bracket after the item: the worker log window [{start}, {end}) is unreadable (the log "
                             "shrank or vanished); the chain aborts")
        routes, restored = {}, 0
        for m in ROUTE_LINE.finditer(data.decode("utf-8", "replace")):
            routes[m.group(1)] = routes.get(m.group(1), 0) + 1
            if m.group(1) in APC_RESTORING_ROUTES:
                restored += int(m.group(2))
        before = reset["counters_after_reset"]
        rec = {"counters_after_item": after, "delta": {k: after[k] - before[k] for k in APC_COUNTERS},
               "log_window": {"start": start, "end": end, "sha256": hashlib.sha256(data).hexdigest()},
               "routes": dict(sorted(routes.items())), "route_restored_tokens": restored}
        self.log(f"APC bracket ({model}): routes {rec['routes']} counters delta {rec['delta']}")
        return rec

    def _require_own_router(self):
        """None when the sole :8000 listener IS the recorded router (pid + create_time); else the refusal reason."""
        if self.router is None or not self.router.get("pid"):
            return "no router recorded as started by this process"
        if self.listeners() != [self.router["pid"]] or not self._alive(self.router):
            return "the :8000 owner is not the recorded router identity"
        return None

    def unload(self, model):
        def refuse(why):
            self.log(f"unload {model} REFUSED (no HTTP sent): {why}")
            return False
        why = self._require_own_router()
        if why:
            return refuse(why)
        w = self.worker_cmdlines(model)                 # the single guarded scan
        if not w:
            self.loaded = None
            return True
        ws = self.worker_started
        if (not ws or ws.get("model") != model or not self._alive(ws) or len(w) != 1
                or int(w[0].split()[0]) != ws["pid"]):
            return refuse("the current worker is not the instance this process loaded")
        why = self._require_own_router()                # re-verify immediately before the send
        if why:
            return refuse(why)
        if self.worker_cmdlines(model) != w:
            return refuse("the worker set changed between the scan and the send")
        try:
            self._http("/v1/models/unload", {"model": model}, timeout=120)
            self.log(f"unload {model} ok")
        except Exception as e:  # noqa: BLE001
            self.log(f"unload {model}: {e}")
        for _ in range(120):
            if not self.worker_cmdlines(model):
                self.loaded = None
                return True
            self.sleep(5)
        self.log("FATAL worker still alive after unload")
        return False

    def worker_metrics(self):
        """GET the worker /metrics; None when unreadable (never counted as idle)."""
        try:
            import yaml
            port = int(yaml.safe_load(Path(self.overlay).read_text())["mlx_port"])
            headers = {}
            key = self.env_base().get("MLX_VLM_SERVER_API_KEY")
            if key:
                headers["Authorization"] = "Bearer " + key
            req = urllib.request.Request(f"http://127.0.0.1:{port}/metrics", headers=headers)
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r)
        except Exception:  # noqa: BLE001
            return None

    # -- A4
    def a4_gate(self, model, tag, scaffold=SCAFFOLD):
        env = self.env_base()
        logf = self.a4_log_dir / f"a4_{tag}.log"
        logf.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.py), str(self.repo / "scripts/session_pinning_gate.py"), "--model", model, "--opencode",
               "v2", "--scaffold", scaffold, "--skip-owui", "--log", str(self.repo / "logs/mlx_vlm.log")]
        self.log(f"RUN A4 v2 gate ({model}) -> {logf.name}")
        t0 = time.time()
        try:
            r = self.sh(cmd, cwd=str(self.repo), env=env, timeout=1800)
        except subprocess.TimeoutExpired:
            raise ChainAbort("A4 gate timeout (chain abort, no restart)") from None
        logf.write_text((r.stdout or "") + (r.stderr or ""))
        try:
            rec = json.loads(self.receipt.read_text())
            fresh = self.receipt.stat().st_mtime >= t0 - 2
        except (OSError, ValueError):
            rec, fresh = {}, False
        self.log(f"A4 v2 rc={r.returncode} pass={rec.get('pass')} fresh={fresh} run_id={rec.get('run_id')}")
        if rec.get("pass") is not True or not fresh:
            raise ChainAbort(f"A4 v2 gate FAILED (rc={r.returncode}, pass={rec.get('pass')}, fresh={fresh})")
        return str(self.receipt)

    def _alive(self, rec):
        """True while the recorded identity (pid + create_time) is still that process."""
        if not rec or not rec.get("pid"):
            return False
        try:
            return self.create_time(rec["pid"]) == rec["create_time"]
        except Exception:  # noqa: BLE001
            return False

    def stop_stack(self):
        """Tear down ONLY what this process started (never scripts/stack_stop.sh, which sweeps by name):
        unload the worker we loaded, SIGTERM the recorded router (create_time verified), wait, SIGKILL only that
        pid if still alive, verify :8000 is free. Nothing started by us -> nothing is touched."""
        if self.router is None:
            self.log("stop_stack: router was not started by this process; tearing down NOTHING")
            return None
        router_ok = self._alive(self.router)
        if not router_ok:
            self.log("stop_stack: recorded router identity changed or gone; no unload, no signal for it")
        if self.loaded and router_ok:
            self.unload(self.loaded)          # guarded: router and worker identities verified inside
        targets = []
        for rec in (self.router, self.router.get("spawned")):
            if rec and rec.get("pid") and rec["pid"] not in [t["pid"] for t in targets]:
                targets.append(rec)
        for sig, wait in ((signal.SIGTERM, 30), (signal.SIGKILL, 10)):
            live = [t for t in targets if self._alive(t)]
            if not live:
                break
            for t in live:
                self.log(f"stop_stack: signal {sig.name} -> own router pid {t['pid']}")
                try:
                    self.kill(t["pid"], sig)
                except ProcessLookupError:
                    pass
            for _ in range(wait):
                if not any(self._alive(t) for t in targets):
                    break
                self.sleep(1)
        free = not self.listeners()
        self.log(f"stop_stack: own router stopped; :8000 free={free}")
        self.router = None
        return 0 if free else 1

    def rows(self, path):
        from bench import chain_rows
        return chain_rows.rows_if_present(path)

    def owned_scan(self, *, sid=None, not_before=None, roots=(), container_prefixes=(), deadline_s=60.0, clock=time.monotonic):
        """S27 §5.8: the chain's second, INDEPENDENT scan after a probe's `cleanup_uncertain`, on the guard's own ownership
        rule (X10: `proc_guard.session_claim` / `env_claim` / `path_claim`). OURS = a same-uid process in the recorded probe
        session (`sid`, given only when the probe led its session) that started at or after the probe (`not_before`, its
        recorded start: a reused session id names someone else; without it a session cannot be bounded and the scan proves
        nothing), or whose readable environment carries a HOME / XDG_* under one of the run's hermetic `roots`; a container
        whose name starts with one of `container_prefixes`. Every OURS process / container is killed (removed) and verified
        gone before the deadline. Every process the scan cannot read is LISTED (`unreadable`); one that is (or may be: an
        unreadable session id) a probe-session member, or anything not verified gone, leaves the scan uncertain. A path-only
        match is listed, never killed (identity only: pid, executable basename, argc).

        Session reuse (Y3 / Z2): the process snapshot is taken FIRST and the session leader (pid == sid) is validated inside
        it, never by an earlier read. A leader in the snapshot whose start is not the recorded probe's (`not_before`) is a
        reused session: no session claim, recorded in `session_reused`, and any other process of that session id left
        unclaimed (or whose session id is unreadable) leaves the scan uncertain; an unreadable leader claims nothing and
        leaves the scan uncertain. A leader absent from the snapshot exited: its session's members stay bounded by the probe's
        start. This rests on the kernel keeping a live session's id from reuse (a pid is not reassigned while a session or
        process group of that id has a member), so a reused leader means the probe's session had emptied. The leader's start
        is compared exactly (no tolerance) to the recorded value: both are the same unadjusted kernel read (`proc_guard.start_time`), so the
        probe's own leader reads back equal, and any tolerance could admit a different process (fails closed on a mismatch).
        Returns {certain, killed, containers, unverified, path_only, unreadable, problems, session_reused}."""
        import psutil
        from bench import proc_guard as pg
        roots = pg.hermetic_homes(str(r) for r in roots if r)
        uid, me = os.getuid(), {os.getpid(), os.getppid()}
        end = clock() + float(deadline_s)
        killed, unverified, path_only, problems, containers, unreadable = [], [], [], [], [], []
        owner = sid
        if sid is not None and type(not_before) not in (int, float):
            problems.append("the probe's start is not recorded: its session's members cannot be bounded (session reuse)")
            owner = None
        denied = (psutil.AccessDenied, SystemError)
        snapshot = []                                              # Z2: [(pid, Process | None when unreadable)], taken first
        for pid in psutil.pids():
            if pid in me:
                continue
            try:
                snapshot.append((pid, psutil.Process(pid)))
            except psutil.NoSuchProcess:
                continue
            except denied:
                snapshot.append((pid, None))
        session_reused, reused_sid = None, None
        if owner is not None:
            entries = [p for pid, p in snapshot if pid == owner]
            lead_start = False                                     # False: the leader is not in the snapshot (it exited)
            if entries and entries[0] is None:
                lead_start = None                                  # None: unreadable
            elif entries:
                try:
                    lead_start = pg.start_time(entries[0])
                except psutil.NoSuchProcess:
                    lead_start = False                             # exited after the snapshot: as if absent
                except (*denied, pg.TransportAbort):
                    lead_start = None
            if lead_start is None:
                problems.append(f"the probe session's leader pid {owner} is unreadable: session reuse cannot be excluded")
                owner = None
            elif lead_start is not False and lead_start != not_before:
                session_reused = dict(pid=owner, create_time=lead_start, probe_started=not_before)
                owner, reused_sid = None, owner

        def listed(pid, reason, member):
            unreadable.append(dict(pid=pid, reason=reason, session_member=member))
            if member is not False and (owner is not None or reused_sid is not None):
                problems.append(f"pid {pid}: {reason} (a possible member of the probe session or of its reused id)")
        for pid, p in snapshot:
            same = True
            if p is not None:
                try:
                    same = p.uids().real == uid
                except psutil.NoSuchProcess:
                    continue
                except denied:
                    same = None
            if same is False:
                continue
            try:
                member = pg.session_claim(pid, owner)
                # Z2 / Z7: True / None = a (possible) member of the reused session id, never claimed by session
                stray = pg.session_claim(pid, reused_sid) if reused_sid is not None and pid != reused_sid else False
            except ProcessLookupError:
                continue
            if p is None or same is None:
                listed(pid, "process unreadable" if p is None else "uid unreadable",
                       member if owner is not None else stray)
                continue
            if member is None or stray is None:
                listed(pid, "session id unreadable", None)
                continue
            if member:
                try:
                    member = pg.start_time(p) >= not_before          # §3.2 (b) bounded by the probe's start (X10 / X22)
                except psutil.NoSuchProcess:
                    continue
                except (*denied, pg.TransportAbort):
                    listed(pid, "start time unreadable", True)
                    continue
            if not member:
                try:
                    member = pg.env_claim(p, roots)
                    if not member and pg.path_claim(p, roots):
                        # Y6 / Z5: identity only — the executable's basename (never argv text), capped, and argc (no
                        # scrubber at this site: the scan result is made portable when the chain persists it)
                        name, argc = pg.exe_identity(p)
                        path_only.append(dict(pid=p.pid, argv=[name], argc=argc))
                except psutil.NoSuchProcess:
                    continue
                except denied:
                    # unclaimed + unreadable: listed, never a refusal (unless a member of the reused session id)
                    listed(pid, "environment / cwd unreadable", stray or False)
                    continue
            if not member:
                if stray:
                    problems.append(f"pid {pid}: a member of the reused session id {reused_sid} left unclaimed")
                continue
            try:
                ident = (p.pid, pg.start_time(p))                    # C151: the unadjusted identity
                p.kill()
                killed.append(dict(pid=ident[0], create_time=ident[1]))
            except psutil.NoSuchProcess:
                continue
            except Exception:  # noqa: BLE001 — AccessDenied / SystemError / an unreadable identity: not proven gone
                problems.append(f"pid {p.pid}: an owned process could not be killed")
        for entry in killed:
            while True:
                try:
                    from bench.proc_guard import start_time
                    occupant = psutil.Process(entry["pid"])
                    gone = start_time(occupant) != entry["create_time"] or occupant.status() == psutil.STATUS_ZOMBIE
                except psutil.NoSuchProcess:
                    gone = True
                except Exception:  # noqa: BLE001 — unreadable: never "gone"
                    gone = False
                if gone or clock() >= end:
                    break
                self.sleep(0.1)
            if not gone:
                unverified.append(entry)
        for prefix in container_prefixes:
            listing = self.sh(["docker", "ps", "-a", "--filter", f"name={prefix}", "--format", "{{.Names}}"])
            if listing.returncode:
                problems.append(f"docker listing for {prefix} failed")
                continue
            for name in [n for n in listing.stdout.split() if n.startswith(prefix)]:
                self.sh(["docker", "rm", "-f", name])
                containers.append(name)
            again = self.sh(["docker", "ps", "-a", "--filter", f"name={prefix}", "--format", "{{.Names}}"])
            left = [n for n in again.stdout.split() if n.startswith(prefix)] if not again.returncode else None
            if left is None or left:
                problems.append(f"containers {prefix}*: not verified removed ({left})")
        if clock() > end:
            problems.append(f"the scan passed its {deadline_s:.0f} s deadline")
        return dict(certain=not (problems or unverified), killed=killed, containers=containers, unverified=unverified,
                    path_only=path_only, unreadable=unreadable, problems=problems, session_reused=session_reused)

    def leftovers(self, roots, run_ids=()):
        """Same-uid processes with a root in their argv and `mlxbench-<run_id>-*` containers: LISTED, never killed."""
        found = []
        uid = os.getuid()
        out = self.sh(["ps", "-axo", "pid=,uid=,command="]).stdout
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[1] == str(uid) and any(str(r) in parts[2] for r in roots if r):
                found.append(f"process {parts[0]}: {parts[2][:200]}")
        for rid in run_ids:
            c = self.sh(["docker", "ps", "-a", "--filter", f"name=mlxbench-{rid}-", "--format", "{{.Names}}"]).stdout
            found += [f"container {n}" for n in c.split()]
        return found


# --------------------------------------------------------------------------- arithmetic
def alarm_s(n_remaining, mean, max_item_wall):
    """expected = n_remaining x mean; alarm = 2 x expected + 3 x max_item_wall, floor 7,200 s."""
    return max(7200.0, 2 * n_remaining * mean + 3 * max_item_wall)


def t_coop(last_prompt_tokens, lang, grader_timeout_s=None):
    """5 drain + grade join + max(300, prompt/300) cancel bound + 120 export + grader timeout + 60 + 20. The grader bounds are
    tg1's table (join 660 = 2 x 300 + 60) unless a corpus gives its own (M76 B4b-1: the corpus identity's
    `grader_timeout_s`, join = 2 x its max + 60)."""
    table = GRADER_TIMEOUT_S if grader_timeout_s is None else dict(grader_timeout_s)
    join = 660 if grader_timeout_s is None else 2 * max(table.values()) + 60
    return (5 + join + max(300, (last_prompt_tokens or 0) / 300) + 120 + table.get(lang, 300)
            + 60 + 20)


def in_flight(metrics):
    try:
        v = metrics["summary"]["in_flight"]
    except (KeyError, TypeError):
        return None
    return v if type(v) is int and v >= 0 else None


class IdlePredicate:
    """Three consecutive samples >= `spacing_s` apart, each with heartbeat age > `hb_age_s`, metrics readable with
    in_flight == 0, and (against the previous sample) events bytes, rows signature and worker identity unchanged.
    Any change or unreadable metrics resets the count. `recheck` re-evaluates immediately before acting."""

    def __init__(self, spacing_s=60, hb_age_s=900, needed=3):
        self.spacing_s, self.hb_age_s, self.needed = spacing_s, hb_age_s, needed
        self.count, self.last_t, self.prev = 0, None, None

    def _idle(self, hb_age, events_bytes, rows_sig, metrics, ident):
        cur = (events_bytes, rows_sig, ident)
        unchanged = self.prev is None or cur == self.prev
        self.prev = cur
        fl = in_flight(metrics) if metrics is not None else None
        return (unchanged and hb_age is not None and hb_age > self.hb_age_s and fl == 0 and ident is not None)

    def sample(self, now, *, hb_age, events_bytes, rows_sig, metrics, ident):
        """Returns True when the predicate is satisfied. Samples closer than `spacing_s` are ignored."""
        if self.last_t is not None and now - self.last_t < self.spacing_s:
            return self.count >= self.needed
        self.last_t = now
        self.count = self.count + 1 if self._idle(hb_age, events_bytes, rows_sig, metrics, ident) else 0
        return self.count >= self.needed

    def recheck(self, *, hb_age, events_bytes, rows_sig, metrics, ident):
        if self.count < self.needed:
            return False
        if self._idle(hb_age, events_bytes, rows_sig, metrics, ident):
            return True
        self.count = 0
        return False


# --------------------------------------------------------------------------- completion = validation
RUNTIME_PINNED = ("scaffold_policy_sha256", "probe_code_sha256", "opencode_version", "opencode_exe_sha256",
                  "opencode_bench_config_sha256", "carrier_source_sha256", "agent_system_sha256", "polyglot_sha",
                  "universe_sha256", "generation_identity_sha256")

# P311-lite (spec 4): the pairing composite shared by every arm. Kept equal to `tg1_runner.GENERATION_FIELDS` (tested);
# chain_ops recomputes it so a manifest whose composite disagrees with its own fields fails closed.
GENERATION_FIELDS = ("probe_code_sha256", "scaffold_policy_sha256", "opencode_version", "opencode_exe_sha256",
                     "opencode_bench_config_sha256", "carrier_source_sha256", "agent_system_sha256", "polyglot_sha",
                     "sampling_profile")


def composite_sha(runtime):
    missing = [k for k in GENERATION_FIELDS if k not in runtime]
    if missing:
        raise ValueError("generation identity field absent: " + ", ".join(missing))
    return hashlib.sha256(json.dumps({k: runtime[k] for k in GENERATION_FIELDS}, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


# P24 (spec 3): the chain's own lifecycle code is frozen at chain creation and re-verified before every launch,
# barrier, validation, resume and at exit. P371 R15: the member set is per chain ENTRY (its static import closure + gate +
# launchers, `chain_core.lifecycle_member_files`); `files` maps member name -> path (tests pass temp copies).
def lifecycle_shas(files):
    return {name: file_sha(path) for name, path in files.items()}


def lifecycle_drift(frozen, files):
    """Names of the lifecycle files whose current sha256 differs from the frozen one (a vanished file differs)."""
    now = lifecycle_shas(files)
    return [name for name in files if not frozen or now[name] is None or now[name] != frozen.get(name)]


SHA_FIELDS = ("scaffold_policy_sha256", "probe_code_sha256", "opencode_exe_sha256", "opencode_bench_config_sha256",
              "carrier_source_sha256", "universe_sha256", "generation_identity_sha256")
# P276: the per-item paired seed field of a real probe row (rowschema.sample_seed value; not `sample_seed`).
ROW_SEED_FIELD = "sampler_seed"
# P276: the real tg1 probe records these pinned fields under `runtime.policy`, the rest at `runtime.*`.
POLICY_HELD = ("universe_sha256",)


def runtime_identity(man, pinned=None):
    """The RUNTIME_PINNED fields where the real probe writes them; an absent key stays absent. `pinned` (an arm spec's
    `runtime_pinned`, M64) replaces the tg1 tuple."""
    rt = man.get("runtime") or {}
    pol = rt.get("policy") or {}
    ident = {}
    for k in (RUNTIME_PINNED if pinned is None else pinned):
        src = pol if k in POLICY_HELD else rt
        if k in src:
            ident[k] = src[k]
    return ident


def _hex(v, *lengths):
    return isinstance(v, str) and len(v) in lengths and re.fullmatch(r"[0-9a-f]+", v) is not None


def malformed_identity(man, spec=None):
    """Mandatory identity fields of a manifest that are absent, null or malformed. Only `agent_system_sha256` may
    be null (no overlay), but when present as a string it must be 64-hex. `spec` (an `arm_specs.ArmSpec`, M64) supplies
    the arm's pinned fields, sha fields, version field and composite; absent, the tg1 constants apply."""
    rt = runtime_identity(man, None if spec is None else spec.runtime_pinned)
    bad = []
    for k in (SHA_FIELDS if spec is None else spec.sha_fields):
        if not _hex(rt.get(k), 64):
            bad.append(f"runtime_{k}")
    if not _hex(rt.get("polyglot_sha"), 40, 64):
        bad.append("runtime_polyglot_sha")
    version_field = "opencode_version" if spec is None else spec.version_field
    v = rt.get(version_field)
    if not (isinstance(v, str) and v.strip()):
        bad.append("runtime_" + version_field)
    if "agent_system_sha256" not in rt or (rt["agent_system_sha256"] is not None and not _hex(rt["agent_system_sha256"], 64)):
        bad.append("runtime_agent_system_sha256")
    full = man.get("runtime") or {}
    if _hex(rt.get("generation_identity_sha256"), 64):
        try:
            fields = {**full, "sampling_profile": full.get("sampling_profile", man.get("sampling_profile"))}
            consistent = (composite_sha(fields) if spec is None else spec.composite(fields)) == \
                rt["generation_identity_sha256"]
        except ValueError:
            consistent = False
        if not consistent:
            bad.append("runtime_generation_identity_sha256_inconsistent")
    if not _hex(full.get("arm_identity_sha256"), 64):
        bad.append("runtime_arm_identity_sha256")
    sp = (man.get("git") or {}).get("serving_path")
    if not (isinstance(sp, dict) and sp and all(_hex(x, 64) for x in sp.values())):
        bad.append("serving_path")
    if not _hex((man.get("registry") or {}).get("sha256"), 64):
        bad.append("registry_sha256")
    return bad


def seed_overlay_sha(model, seed, max_tokens=None):
    """sha256 of the per-item seed overlay; `max_tokens` (S30 R4 rehearsal: the one injected item) adds its lowered budget."""
    body = {"seed": int(seed)}
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)
    overlay = {"providers": {"mlx-local": {"models": {model: {"body": body}}}}}
    return hashlib.sha256(json.dumps(overlay, sort_keys=True).encode()).hexdigest()


def resolve_portable(path, workdir):
    s = str(path)
    if s.startswith("$STACK_WORKDIR"):
        return Path(str(workdir) + s[len("$STACK_WORKDIR"):])
    return Path(s)


def typed_worker(w):
    return (isinstance(w, dict) and type(w.get("pid")) is int and w["pid"] > 0
            and isinstance(w.get("create_time"), (int, float)) and not isinstance(w["create_time"], bool)
            and isinstance(w.get("model_path"), str) and bool(w["model_path"])
            and isinstance(w.get("registry_sha256"), str) and bool(HEX64.match(w["registry_sha256"])))


def validate_leg(leg, pinned, workdir=None, policy_sha=None, frozen_prompt_date=None, spec=None, scaffold=None):
    """Completion = validation (spec 3). Returns a list of `code: detail` failure reasons; [] means complete.

    leg: {session, model, lang, seed_base, expected_ids, out, rc}. pinned: runtime field -> value (None = not yet
    pinned, skipped) plus `serving_path`, `registry_sha256`; scaffold policy hash and probe-code are mandatory.
    `spec` (M64, an `arm_specs.ArmSpec`): the arm's scaffold label, pinned fields and identity rules replace the tg1
    constants; every other check is unchanged. `scaffold` (M76 B4b-1, flat layout): the leg's `ArmBinding.label` (tg2)."""
    scaffold = (scaffold or SCAFFOLD) if spec is None else spec.label
    runtime_pinned = RUNTIME_PINNED if spec is None else spec.runtime_pinned
    from bench import rowschema
    from bench import chain_rows
    why = []
    wd = workdir or os.environ.get("STACK_WORKDIR") or ""
    out = Path(leg["out"])
    if leg.get("rc") != 0:
        why.append(f"rc_nonzero: probe rc {leg.get('rc')}")
    try:
        rows = chain_rows.rows_if_present(out)
    except Exception as e:  # noqa: BLE001
        return why + [f"rows_torn: {e}"]
    ids = [r.get("id") for r in rows]
    if sorted(ids) != sorted(leg["expected_ids"]) or len(set(ids)) != len(ids):
        why.append(f"ids_mismatch: got {sorted(ids)} expected {sorted(leg['expected_ids'])}")
    mp = out.with_suffix(".manifest.json")
    try:
        man = json.loads(mp.read_text())
    except (OSError, ValueError):
        return why + ["manifest_missing: no intact manifest"]
    rt = man.get("runtime") or {}
    if man.get("transport_abort"):
        why.append(f"manifest_abort: {man['transport_abort']}")
    if man.get("served_config_drift"):
        why.append("served_config_drift: manifest records drift")
    if man.get("model") != leg["model"]:
        why.append(f"manifest_model: {man.get('model')} != {leg['model']}")
    if rt.get("seed_base") != leg["seed_base"]:
        why.append(f"runtime_seed_base: {rt.get('seed_base')} != {leg['seed_base']}")
    if rt.get("lang") != leg["lang"]:
        why.append(f"runtime_lang: {rt.get('lang')} != {leg['lang']}")
    if rt.get("scaffold") != scaffold:
        why.append(f"runtime_scaffold: {rt.get('scaffold')}")
    policy_sha = policy_sha or pinned.get("scaffold_policy_sha256")    # P362: derived from the probe, never a constant
    if not policy_sha:
        why.append("pinned_incomplete: scaffold_policy_sha256 not pinned")
    if rt.get("scaffold_policy_sha256") != policy_sha:
        why.append(f"runtime_scaffold_policy_sha256: {rt.get('scaffold_policy_sha256')}")
    if frozen_prompt_date is not None and rt.get("frozen_prompt_date") != frozen_prompt_date:
        why.append(f"runtime_frozen_prompt_date: {rt.get('frozen_prompt_date')} != {frozen_prompt_date}")
    if rt.get("draft_kind") != leg.get("draft_kind", "off"):              # M63: the leg's predictor
        why.append(f"runtime_draft_kind: {rt.get('draft_kind')}")
    if rt.get("sampling_profile", man.get("sampling_profile")) != "deployed":
        why.append("runtime_sampling_profile: not deployed")
    if pinned.get("probe_code_sha256") is None:
        why.append("pinned_incomplete: probe_code_sha256 not pinned")
    ident = runtime_identity(man, runtime_pinned)
    for k in runtime_pinned:
        if k in pinned and (k not in ident or ident[k] != pinned[k]):   # a pinned null is a value; an absent key is not
            why.append(f"runtime_{k}: {ident.get(k, '<absent>')} != pinned {pinned[k]}")
    for f in malformed_identity(man, spec):
        why.append(f"{f}_invalid: absent, null or malformed" if f != "serving_path" else "serving_path_invalid: absent, null or malformed")
    expected_arm = leg.get("arm_identity_sha256")                    # P311-lite: frozen at the arm's first manifest
    if expected_arm is not None and rt.get("arm_identity_sha256") != expected_arm:
        why.append(f"runtime_arm_identity_sha256: {rt.get('arm_identity_sha256')} != frozen {expected_arm}")
    sp = (man.get("git") or {}).get("serving_path")
    if pinned.get("serving_path") is not None and sp != pinned["serving_path"]:
        why.append(f"serving_path: {sp} != pinned {pinned['serving_path']}")
    if pinned.get("registry_sha256") is not None and (man.get("registry") or {}).get("sha256") != pinned["registry_sha256"]:
        why.append("registry_sha256: differs from the overlay the router was started with")
    mw = man.get("worker")
    if not typed_worker(mw):
        why.append(f"worker_untyped: manifest worker {mw}")
    for r in rows:
        rid = r.get("id")
        if r.get("sample") != 0:
            why.append(f"row_sample: {rid} sample {r.get('sample')}")
        exp = rowschema.sample_seed(rid, 0, leg["seed_base"])
        if r.get(ROW_SEED_FIELD) != exp:
            why.append(f"row_sample_seed: {rid} {r.get(ROW_SEED_FIELD)} != {exp}")
        want = seed_overlay_sha(leg["model"], exp, (leg.get("inject_overlay") or {}).get(rid))      # S30 R4: the injected item
        if r.get("generation_identity_sha256") != rt.get("generation_identity_sha256"):
            why.append(f"row_generation_identity: {rid} differs from the manifest")
        if r.get("arm_identity_sha256") != rt.get("arm_identity_sha256") or not _hex(r.get("arm_identity_sha256"), 64):
            why.append(f"row_arm_identity: {rid} differs from the manifest or is malformed")
        if not (isinstance(r.get("prompt_date"), str) and r["prompt_date"].strip()):
            why.append(f"row_prompt_date: {rid} absent or malformed")
        if frozen_prompt_date is not None:                                # P364: the date the model was shown
            if r.get("prompt_date") != frozen_prompt_date:
                why.append(f"row_prompt_date: {rid} {r.get('prompt_date')!r} != frozen {frozen_prompt_date!r}")
            if not (isinstance(r.get("prompt_date_real"), str) and r["prompt_date_real"].strip()
                    and isinstance(r.get("prompt_date_update_removed"), bool)):
                why.append(f"row_prompt_date_real: {rid} prompt_date_real / prompt_date_update_removed absent or malformed")
        if r.get("scaffold") != scaffold:
            why.append(f"row_scaffold: {rid} {r.get('scaffold')}")
        if r.get("model") != leg["model"]:
            why.append(f"row_model: {rid} {r.get('model')} != {leg['model']}")
        if r.get("overlay_sha256") != want:
            why.append(f"row_overlay_sha: {rid} overlay_sha256 missing or wrong")
        for key in ("worker_before", "worker_after"):
            if not typed_worker(r.get(key)):
                why.append(f"worker_untyped: {rid} {key}")
            elif typed_worker(mw) and r[key] != mw:
                why.append(f"worker_mismatch: {rid} {key} != manifest worker")
        ev = r.get("evidence_sha256") or {}
        kinds = [("events", "events_path"), ("stderr", "stderr_path"), ("export", "transcript_path")]
        if frozen_prompt_date is not None:                                # P364: the receipt file is load-bearing evidence
            kinds.append(("datefreeze", "datefreeze_path"))
            if set(ev) != {k for k, _ in kinds}:
                why.append(f"evidence_keys: {rid} {sorted(ev)} != {sorted(k for k, _ in kinds)}")
        for name, pkey in kinds:
            sha = ev.get(name)
            if not isinstance(sha, str) or not HEX64.match(sha):
                why.append(f"evidence_sha_missing: {rid} {name}")
                continue
            if not r.get(pkey) or file_sha(resolve_portable(r[pkey], wd)) != sha:
                why.append(f"evidence_sha_mismatch: {rid} {name}")
        reports = r.get("grade_reports")
        from bench import structured_grade as sg
        for reason in sg.validate_reports(reports, leg["lang"], r.get("test_modified") is True,
                                          **({"grader": "tg2"} if scaffold == TG2_SCAFFOLD else {})):
            why.append(f"grade_reports: {rid} {reason}")
        for g in reports if isinstance(reports, list) else []:
            for aname, art in ((g.get("artifacts") or {}) if isinstance(g, dict) else {}).items():
                sha = (art or {}).get("sha256")
                if not isinstance(sha, str) or not HEX64.match(sha):
                    why.append(f"report_sha_missing: {rid} {aname}")
                elif file_sha(resolve_portable(art.get("path", ""), wd)) != sha:
                    why.append(f"report_sha_mismatch: {rid} {aname}")
    return why


def atomic_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=2, default=str)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
