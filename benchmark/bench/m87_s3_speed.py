"""M87 stage 3 timing driver: parts B (speed), C 1 (switch cost) and C 4 (subagents) of `docs/specs/s46-m87-s3-certify.md`
v0.2, on `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`. It reuses the stage 2 instrument (`bench.m87_s2_served`) for the arm,
the launch, the ownership (M50) and exit checks, the worker log, the route and memory lines; it adds the frozen inputs, a
streamed request timed at the client, the box gate and sampler, and the paired report.

  freeze  --out <inputs.json> [--registry <main_models.yaml>] [--tokenizer-factory m:c] [--repo <stack>]
          prompts of exact token lengths (the model's tokenizer through the served chat template) cut from the repository's
          own text (`benchmark/` at the repository's HEAD, `m86_w4_served.git_corpus`), seeds and fixed decode lengths; the
          same inputs give the same bytes; every record carries the file's sha256
  run     --part speed|switch|agents --arm shipped|apc --arm-worktree <dir> --inputs <inputs.json> --out <run.json>
          --vlm-pin P --serve-pin P [--block N (speed)] [--reps R] [--apc-max-hot N --apc-memory-limit-gb G (apc)]
          [--control NAME (speed)] [--pause-s S (switch)] [--timeout S] [--ready-timeout S] [--worker-log P]
          speed: part B's cells for one arm and one block (refused while the other arm's last record in the same
          directory finished less than 10 minutes ago); switch (apc only): part C 1's schedule; agents: part C 4 (the
          shipped arm with MLX_VLM_CACHE_SESSION_MAX=2, the daily setting; every other run with 1). `--control NAME`
          marks a control comparison's record (e.g. the shipped cache started with another `cache_limit_gb`, from its
          own worktree): it is reported only under `report --control`, apart from the verdict
  report  --run <run.json> [--run ...] [--control <run.json> ...] --out <report.json>
          part B: repetitions paired by (block, cell, rep), per cell the median of the paired ratios apc / shipped with a
          bootstrap interval (blocks resampled), the rule read at 5 and at 10 complete pairs only: PASS, SLOWER, MORE
          RUNS, TO OPERATOR (any other number: "NOT A DECISION LOOK"); one setting per arm; parts C 1 and C 4: tables

Part C 1 costs about 47 GPU minutes per leg (three cold prefills, 255K about 16 min of it; nine returns with 256 decoded
tokens each; eleven pauses of 60 s), so about 1.6 h for the two legs (`--apc-max-hot 1` and `2`).

Exit codes. freeze: 0 written, 2 refused. run: 0 recorded; 2 refused (before launch, or the box gate before the first
request: power, battery, a busy GPU; the launch is stopped); 1 aborted after launch (transport, ownership, a changed
worker, a harness fault twice on one item): <out>.aborted.json, never reported. report: 0 PASS (or parts C only), 3 SLOWER,
4 MORE RUNS / TO OPERATOR, 2 refused (records inconsistent).

What is a row. A timed request becomes a row only when it is what it claims: its served prompt has the frozen length, it
decoded exactly the fixed number of tokens (finish `length`), and it started where the cell says -- cold: 0 tokens reused;
warm / a later turn: the intended boundary (the common prefix with the request it continues, tolerance `tol` below it);
on APC the worker's route line agrees with the usage. Anything else is kept under `rejected` with its reason, never timed.
Part C 1 is the exception: a row there is classed by the way the worker's route line names (`live` hot, `apc` parked,
`copy`, `cold`), with the intended way beside it; a row that took another way, or another boundary, stays in the table
under its real way, marked.

What is timed. At the client, every request asks for the usage chunk; the first and the last streamed event that carries
generated output (reasoning, content, a tool call) give the first-token and last-token times; the terminal chunk (the one
with the finish reason) never sets the last-token time, and its own time and that of `[DONE]` are kept beside them. The
server's prefill and decode times (`timings.prompt_ms` / `predicted_ms` of the usage chunk) stay in each row; the report
shows the ratio by both clocks, the rule reads the client's.

Same starting state. Before every cold repetition (a cold cell, the warm cell's history write) both arms serve the same
FLUSH_N short untimed requests on fresh session ids (enough to push every earlier session out of the shipped cache, whose
session maximum is at most 2), then the APC pool is emptied (`/v1/cache/reset`; the shipped worker has no pool).
"""
from __future__ import annotations

import argparse
import calendar
import json
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import m86_w4_served as W  # noqa: E402
from bench import m87_s1_served as S1  # noqa: E402
from bench import m87_s2_served as S2  # noqa: E402
from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes  # noqa: E402

SCRIPT_SHA256 = sha256_bytes(Path(__file__).read_bytes())
Abort = W.Abort
MODEL = S2.CAP_MODEL
ARMS = ("shipped", "apc")
S2_ARM = {"shipped": "legacy", "apc": "apc"}       # stage 2's names for the same two caches
PARTS = ("speed", "switch", "agents")
SCHEMA_INPUTS, SCHEMA_RUN, SCHEMA_REPORT = "m87-s3-inputs/1", "m87-s3-run/1", "m87-s3-report/1"
EXIT_OK, EXIT_ABORT, EXIT_REFUSED, EXIT_SLOWER, EXIT_MORE = 0, 1, 2, 3, 4
SEED_BASE = 8730
TOL = S2.TOL
DECODE_TIMED = 256           # tokens decoded after every timed prefill (part B, C 1)
DECODE_WRITE = 16            # an untimed write (the warm turn's history)
DECODE_AGENT = 64            # part C 4
COLD = {"cold16k": 16384, "cold240k": 245760}
WARM_HISTORY, WARM_NEW = 102400, 2048
SWITCH_CHATS = (("S32", 32768), ("S128", 131072), ("S255", 255000))
SWITCH_NEW = 1024
# every size returns once immediately (no other chat between its turns), once after one other chat, once after two
SWITCH_ORDER = (("S32", 1), ("S32", 2), ("S128", 1), ("S128", 2), ("S255", 1), ("S255", 2), ("S128", 3), ("S32", 3),
                ("S255", 3), ("S32", 4), ("S255", 4), ("S128", 4))
SWITCH_ROUTE_WAIT_S = 600    # part C 1 never sends a row twice: late log lines are waited for, then the leg aborts
WAY_OF_ROUTE = {"live": "hot", "apc": "parked", "copy": "copy", "cold": "cold"}
FLUSH_N, FLUSH_TOKENS = 2, 256   # short untimed requests before every cold repetition (both arms)
STREAM_OPTIONS = {"include_usage": True}
AGENT_PARENT, AGENT_PARENT_STEP = 102400, 1024
AGENT_SHARED, AGENT_FROM, AGENT_TO, AGENT_TURNS, AGENT_SUBS = 12288, 16384, 40960, 8, 3
CORPUS_CHARS = 8_000_000     # the part of the corpus that is tokenized (about 2M tokens; the inputs need about 1.3M)
WINDOW_GAP = 1000
GPU_IDLE_MAX_PCT, GPU_IDLE_S, GPU_STEP_S = 5, 20, 1.0
POWER_W, BATTERY_MIN_PCT = 140, 20
SAMPLE_EVERY_S, POWER_EVERY_S = 2.0, 30.0
IDLE_BETWEEN_ARMS_S = 600
SLOWER_BOUND, MIN_BLOCKS, MORE_BLOCKS = 1.05, 5, 10
BOOT_N, BOOT_SEED = 2000, 8731
CELLS = ("cold16k", "cold240k", "warm")
METRICS = (("prefill", "ttft_s", "prompt_ms"), ("decode", "decode_s", "predicted_ms"))   # client clock, server clock
NOT_A_LOOK = "NOT A DECISION LOOK"
PREFIX, SUFFIX = W.PREFIX, W.SUFFIX
MORE, ASK = "More code from the same project:\n\n", "\n\nIn one sentence: what does this part add?"
ANSWER = s34.CAP_ECHO
SESSION_HEADER = S2.SESSION_HEADER
ALLOCATOR_NOTE = (
    "R6: during a request APC holds MLX's allocator cache at 2 GiB; the shipped cache leaves it at the worker's own setting. "
    "The closest existing setting is the registry key `cache_limit_gb` (worker flag `--cache-limit-gb`): `cache_limit_gb: 2` "
    "on the shipped arm's entry caps the allocator cache at 2 GiB for the whole process, not only during a request as APC "
    "does; it is a registry change, so it is its own worktree (a stack commit). Such a run is a control: `run --control "
    "NAME` on both arms of that comparison, reported only under `report --control`, apart from the verdict. Each row holds "
    "the allocator's limit, cached and active bytes at the request's start as far as the worker reports them (APC's memory "
    "line); what the worker does not report is null and named per arm (`allocator_not_reported`).")


# ================================================================================================================ freeze
def user(text: str) -> dict:
    return {"role": "user", "content": text}


def asst(text: str = ANSWER) -> dict:
    return {"role": "assistant", "content": text}


class Cutter:
    """Cuts windows of the corpus into messages of an exact rendered length; windows never overlap (a cursor)."""

    def __init__(self, tok, render, corpus: str, spellings=()):
        self.spellings = [s for s in spellings if s]
        self.blanked = 0                      # our own text quotes special tokens often: a long window without one is rare
        for s in self.spellings:
            self.blanked += corpus.count(s)
            corpus = corpus.replace(s, " ")
        self.tok, self.render, self.ids, self.cursor = tok, render, W.encode(tok, corpus), 0

    def tokens(self, msgs: list, tools=None) -> list:
        return self.render(msgs, tools, True, True)

    def sized(self, head: list, wrap, target: int, tools=None) -> tuple:
        """head + [wrap(text)] rendering to exactly `target` tokens (generation prompt included)."""
        need = target - len(self.tokens(head + [wrap("")], tools))
        if need <= 0:
            raise Refused(f"no room for a window: the head alone renders to {target - need} >= {target} tokens")
        for _ in range(40):
            o, n_ids = self.cursor, need
            for _ in range(12):
                if n_ids <= 0 or o + n_ids > len(self.ids):
                    raise Refused(f"the corpus ({len(self.ids)} tokens) has no window of {need} tokens at {o}")
                text = self.tok.decode(self.ids[o: o + n_ids])
                if any(s in text for s in self.spellings):       # a quoted special token stays text on the server
                    break
                msgs = head + [wrap(text)]
                got = len(self.tokens(msgs, tools))
                if got == target:
                    self.cursor = o + n_ids + WINDOW_GAP
                    return msgs, {"offset": o, "tokens": n_ids}
                n_ids += target - got
            self.cursor = o + 997
        raise Refused(f"no window renders to exactly {target} tokens")


def body_of(msgs: list, rid: str, sampling: dict, max_tokens: int, tools=None) -> dict:
    b = {"model": MODEL, "messages": msgs, "max_tokens": max_tokens, "stream": True, "stream_options": dict(STREAM_OPTIONS),
         "seed": rowschema.sample_seed(rid, 0, SEED_BASE), "enable_thinking": True,
         **{k: sampling[k] for k in W.SAMPLING_KEYS}}
    if tools:
        b["tools"] = tools
    return b


class Book:
    """The frozen requests; messages are kept once in a pool (later turns repeat the earlier ones)."""

    def __init__(self, cut: Cutter, sampling: dict):
        self.cut, self.sampling, self.pool = cut, sampling, {}

    def req(self, rid: str, chat: str, turn: int, msgs: list, max_tokens: int, tools=None, prev: list | None = None,
            window=None) -> dict:
        ids = self.cut.tokens(msgs, tools)
        shas = []
        for m in msgs:
            h = sha256_bytes(canon(m))
            self.pool[h] = m
            shas.append(h)
        body = body_of(msgs, rid, self.sampling, max_tokens, tools)
        reuse = S1.lcp(ids, self.cut.tokens(prev, tools)) if prev else 0
        return {"rid": rid, "chat": chat, "turn": turn, "session": f"m87s3-{chat}", "messages": shas,
                "body": {k: v for k, v in body.items() if k != "messages"}, "body_sha256": sha256_bytes(canon(body)),
                "tokens": len(ids), "expect_reuse": reuse, "window": window}


def intended_ways(order: list, max_hot: int) -> dict:
    """cold (a chat's first turn), hot (still in one of the `max_hot` most recently used slots) or parked."""
    out, hot = {}, []
    for chat, turn in order:
        rid = f"switch/{chat}/t{turn}"
        out[rid] = "cold" if turn == 1 else "hot" if chat in hot else "parked"
        hot = ([c for c in hot if c != chat] + [chat])[-max_hot:]
    return out


def others_between(order: list) -> dict:
    """{rid: how many other chats were served since this chat's previous turn} (None: a first turn)."""
    out, seen = {}, []
    for chat, turn in order:
        rid = f"switch/{chat}/t{turn}"
        if chat in seen:
            out[rid] = len(set(seen[len(seen) - seen[::-1].index(chat):]))
        else:
            out[rid] = None
        seen.append(chat)
    return out


def build_inputs(cut: Cutter, sampling: dict) -> dict:
    book = Book(cut, sampling)
    speed = {}
    for cell, n in COLD.items():
        msgs, win = cut.sized([], lambda t: user(PREFIX + t + SUFFIX), n)
        speed[cell] = book.req(f"speed/{cell}", cell, 1, msgs, DECODE_TIMED, window=win)
    hist, win = cut.sized([], lambda t: user(PREFIX + t + SUFFIX), WARM_HISTORY)
    speed["warm_history"] = book.req("speed/warm_history", "warm", 1, hist, DECODE_WRITE, window=win)
    probe = hist + [asst(), user(MORE + "x" + ASK)]
    at = S1.lcp(cut.tokens(hist), cut.tokens(probe))
    msgs, win = cut.sized(hist + [asst()], lambda t: user(MORE + t + ASK), at + WARM_NEW)
    speed["warm"] = book.req("speed/warm", "warm", 2, msgs, DECODE_TIMED, prev=hist, window=win)
    fmsgs, win = cut.sized([], lambda t: user(PREFIX + t + SUFFIX), FLUSH_TOKENS)
    flush = book.req("speed/flush", "flush", 1, fmsgs, DECODE_WRITE, window=win)
    switch, last = [], {}
    for chat, turn in SWITCH_ORDER:
        rid = f"switch/{chat}/t{turn}"
        if turn == 1:
            msgs, win = cut.sized([], lambda t: user(PREFIX + t + SUFFIX), dict(SWITCH_CHATS)[chat])
            switch.append(book.req(rid, chat, turn, msgs, DECODE_TIMED, window=win))
        else:
            prev = last[chat]
            msgs, win = cut.sized(prev + [asst()], lambda t: user(MORE + t + ASK), len(cut.tokens(prev)) + SWITCH_NEW)
            switch.append(book.req(rid, chat, turn, msgs, DECODE_TIMED, prev=prev, window=win))
        last[chat] = msgs
    tools = s34.TOOLS
    shared, win = cut.sized([], lambda t: {"role": "system", "content": "You are a coding subagent. Project notes:\n\n" + t},
                            AGENT_SHARED, tools)
    chats = {"parent": ([{"role": "system", "content": "You are the lead agent."}], None,
                        [AGENT_PARENT + i * AGENT_PARENT_STEP for i in range(AGENT_TURNS)])}
    for j in range(AGENT_SUBS):
        chats[f"sub{j + 1}"] = (shared, tools, [AGENT_FROM + round(i * (AGENT_TO - AGENT_FROM) / (AGENT_TURNS - 1))
                                               for i in range(AGENT_TURNS)])
    turns, hist = [], {}
    for i in range(AGENT_TURNS):
        row = []
        for chat, (head, tl, sizes) in chats.items():
            rid = f"agents/{chat}/t{i + 1}"
            if i == 0:
                task = f"Task for {chat}: review this code.\n\n" if chat != "parent" else PREFIX
                msgs, win = cut.sized(list(head), lambda t, task=task: user(task + t + SUFFIX), sizes[0], tl)
                row.append(book.req(rid, chat, 1, msgs, DECODE_AGENT, tl, window=win))
            else:
                msgs, win = cut.sized(hist[chat] + [asst()], lambda t: user(MORE + t + ASK), sizes[i], tl)
                row.append(book.req(rid, chat, i + 1, msgs, DECODE_AGENT, tl, prev=hist[chat], window=win))
            hist[chat] = msgs
        turns.append(row)
    sub = [cut.tokens(hist_t1(book, t), tools) for t in turns[0][1:3]]
    return {"speed": speed, "flush": {"request": flush, "n": FLUSH_N},
            "switch": {"requests": switch, "ways": {str(h): intended_ways(SWITCH_ORDER, h) for h in (1, 2)},
                       "others_between": others_between(SWITCH_ORDER),
                       "way_rule": "the worker's route line: `live` = hot (taken in place from a hot slot), `apc` = parked "
                                   "(expanded from a parked record), `copy` = a prefix copied from another record, `cold`; "
                                   "the intended way: hot while fewer than max_hot other chats were served since the "
                                   "chat's previous turn, else parked; a row counts when it took the intended way from "
                                   "the intended boundary"},
            "agents": {"turns": turns, "shared_prefix_tokens": S1.lcp(*sub)}, "pool": book.pool}


def hist_t1(book: Book, req: dict) -> list:
    return [book.pool[h] for h in req["messages"]]


def cmd_freeze(a, tokenizer=None, render=None, corpus=None, sampling=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (frozen inputs are never overwritten)")
        facts, cmeta, tkw = {"name": MODEL}, {"source": "in-process"}, None
        if render is None:
            reg = Path(getattr(a, "registry", None) or paths.repo_root() / W.REGISTRY)
            _, entry = S2.registry_model(reg, MODEL)
            tokenizer = s34.load_tokenizer(entry["hf_path"], getattr(a, "tokenizer_factory", None))
            facts = s34.tokenizer_facts(tokenizer, entry["hf_path"])
            facts.pop("name_or_path", None)
            render, sampling, tkw = S2.default_render(tokenizer, entry), S2.deployed_sampling(reg, MODEL), \
                S1.served_template_kwargs(entry)
        if corpus is None:
            repo = Path(getattr(a, "repo", None) or paths.repo_root()).resolve()
            corpus, cmeta = W.git_corpus([(repo, W.full_sha(repo, "HEAD"), "benchmark")])
        added = sorted((getattr(tokenizer, "get_added_vocab", lambda: {})() or {}).keys())
        cut = Cutter(tokenizer, render, corpus[:CORPUS_CHARS], added)
        doc = {"schema": SCHEMA_INPUTS, "model": MODEL, "instrument": "bench.m87_s3_speed", "tokenizer": facts,
               "template_kwargs": tkw, "corpus": {**cmeta, "chars_used": min(len(corpus), CORPUS_CHARS),
                                                 "special_token_spellings_blanked": cut.blanked},
               "sampling": sampling, "tol": TOL,
               "decode": {"timed": DECODE_TIMED, "write": DECODE_WRITE, "agents": DECODE_AGENT},
               **build_inputs(cut, sampling)}
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    W.write_new(out, doc)
    print(json.dumps({"out": str(out), "speed": {k: v["tokens"] for k, v in doc["speed"].items()},
                      "shared_prefix_tokens": doc["agents"]["shared_prefix_tokens"]}))
    return EXIT_OK


def load_inputs(path) -> tuple[dict, str]:
    doc, sha = W.load_json_sha(path)
    if doc.get("schema") != SCHEMA_INPUTS or doc.get("model") != MODEL:
        raise Refused(f"{path}: not a {SCHEMA_INPUTS} file for {MODEL}")
    for r in all_requests(doc):
        if sha256_bytes(canon(body(doc, r))) != r["body_sha256"]:
            raise Refused(f"{r['rid']}: body does not hash to body_sha256")
    return doc, sha


def all_requests(doc: dict) -> list:
    return list(doc["speed"].values()) + [doc["flush"]["request"]] + doc["switch"]["requests"] + \
        [r for t in doc["agents"]["turns"] for r in t]


def body(doc: dict, r: dict) -> dict:
    return {**r["body"], "messages": [doc["pool"][h] for h in r["messages"]]}


# =================================================================================================================== box
def _run(args) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def gpu_busy_pct():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "spikes"))
    import m72_gates  # noqa: E402  the M72 idle-GPU reader (ioreg "Device Utilization %")
    return m72_gates.gpu_utilization()


def pressure_level():
    v = _run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"]).strip()
    return {"1": "normal", "2": "warn", "4": "critical"}.get(v, v or None)


def swap_used_mb():
    m = re.search(r"used\s*=\s*([0-9.]+)([MG])", _run(["sysctl", "vm.swapusage"]))
    return None if not m else round(float(m.group(1)) * (1024.0 if m.group(2) == "G" else 1.0), 1)


def host_facts() -> dict:
    m = re.search(r"sec\s*=\s*(\d+)", _run(["sysctl", "-n", "kern.boottime"]))
    return {"macos": _run(["sw_vers", "-productVersion"]).strip() or None,
            "build": _run(["sw_vers", "-buildVersion"]).strip() or None,
            "boot_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(m.group(1)))) if m else None}


class Box:
    """The box during the run: GPU busy percent, memory pressure and swap every SAMPLE_EVERY_S, power every
    POWER_EVERY_S (a thread), plus one sample at each request's start and end."""

    def __init__(self, gpu=gpu_busy_pct, pressure=pressure_level, swap=swap_used_mb, power=s34.power_state,
                 facts=host_facts, clock=time.monotonic, sleep=time.sleep, every=SAMPLE_EVERY_S):
        self.gpu, self.pressure, self.swap, self.power, self.facts = gpu, pressure, swap, power, facts
        self.clock, self.sleep, self.every = clock, sleep, every
        self.samples, self.lock, self.halt, self.thread, self.last_power = [], threading.Lock(), threading.Event(), None, None

    def sample(self, with_power=False) -> dict:
        s = {"t": self.clock(), "gpu_busy_pct": self.gpu(), "pressure": self.pressure(), "swap_used_mb": self.swap()}
        if with_power or self.last_power is None or s["t"] - self.last_power >= POWER_EVERY_S:
            p = self.power()
            s["power"] = {k: p.get(k) for k in ("wattage_w", "voltage_mv", "battery_pct", "on_ac")}
            self.last_power = s["t"]
        with self.lock:
            self.samples.append(s)
        return s

    def idle(self) -> list:
        """GPU busy percent over GPU_IDLE_S (every GPU_STEP_S), before the first request."""
        out = []
        for _ in range(max(1, int(GPU_IDLE_S / GPU_STEP_S))):
            out.append(self.gpu())
            self.sleep(GPU_STEP_S)
        return out

    def start(self):
        def loop():
            while not self.halt.wait(self.every):
                self.sample()
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.halt.set()
        if self.thread is not None:
            self.thread.join(timeout=30)

    def between(self, t0: float, t1: float) -> dict:
        with self.lock:
            ss = [s for s in self.samples if t0 <= s["t"] <= t1]
        gpu = [s["gpu_busy_pct"] for s in ss if isinstance(s["gpu_busy_pct"], (int, float))]
        swap = [s["swap_used_mb"] for s in ss if isinstance(s["swap_used_mb"], (int, float))]
        pw = [s["power"] for s in ss if s.get("power")]
        return {"samples": len(ss), "gpu_busy_pct": [min(gpu), max(gpu)] if gpu else None,
                "pressure": sorted({str(s["pressure"]) for s in ss}), "swap_used_mb": [swap[0], swap[-1]] if swap else None,
                "power_samples": len(pw), "power_w": sorted({p.get("wattage_w") for p in pw}, key=str),
                "power_mv": sorted({p.get("voltage_mv") for p in pw}, key=str),
                "battery_pct": [min(p.get("battery_pct") or 0 for p in pw), max(p.get("battery_pct") or 0 for p in pw)]
                if pw else None}


def gate(live, box: Box, rec: dict) -> None:
    """Before the first request: 140 W, battery above 20 %, the GPU idle (at most 5 % over 20 s); the host recorded."""
    pw = live.power()
    rec["host"] = box.facts()
    util = box.idle()
    rec["gate"] = {"power": pw, "gpu_busy_pct": util, "gpu_idle_max_pct": GPU_IDLE_MAX_PCT, "gpu_idle_s": GPU_IDLE_S}
    bad = []
    if pw.get("wattage_w") != POWER_W:
        bad.append(f"power {pw.get('wattage_w')!r} W, not {POWER_W} W")
    if not (isinstance(pw.get("battery_pct"), int) and pw["battery_pct"] > BATTERY_MIN_PCT):
        bad.append(f"battery {pw.get('battery_pct')!r} %, not above {BATTERY_MIN_PCT} %")
    if not util or any(u is None or u > GPU_IDLE_MAX_PCT for u in util):
        bad.append(f"GPU busy {util} % over {GPU_IDLE_S} s (at most {GPU_IDLE_MAX_PCT} %, all readable)")
    if bad:
        rec["refused"] = bad
        raise Abort("box gate: " + "; ".join(bad))


# ===================================================================================================================== live
def stream_timed(rid: str, headers: dict, b: dict, timeout: float, clock=time.perf_counter) -> dict:
    """One streamed chat completion timed at the client: send, first and last streamed event that carries generated
    output (reasoning, content or a tool call), where the terminal chunk (the one with the finish reason) never sets the
    last-token time; the terminal chunk's and `[DONE]`'s times beside them. The request asks for the usage chunk. Any
    HTTP / transport / stream fault is a Transport (the run aborts)."""
    t0 = clock()
    resp = s34.post_raw("/v1/chat/completions", {**b, "stream": True, "stream_options": dict(STREAM_OPTIONS)}, headers,
                        timeout)
    first = last = terminal = done_at = None
    chunks, finish, usage, timings, ids = 0, None, {}, {}, []
    try:
        for raw in resp:
            line = raw.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                done_at = clock()
                break
            now = clock()
            ch = json.loads(data)
            if ch.get("error"):
                raise Transport(f"{rid}: stream error {str(ch['error'])[:300]}")
            if isinstance(ch.get("id"), str) and ch["id"] not in ids:
                ids.append(ch["id"])
            usage, timings = ch.get("usage") or usage, ch.get("timings") or timings
            cs = ch.get("choices") or []
            ends = any(c.get("finish_reason") for c in cs)
            for c in cs:
                d = c.get("delta") or {}
                if not ends and (d.get("reasoning") or d.get("reasoning_content") or d.get("content")
                                 or d.get("tool_calls")):
                    last = now
                    first = now if first is None else first
                    chunks += 1
                finish = c.get("finish_reason") or finish
            if ends and terminal is None:
                terminal = now
    except (ValueError, OSError) as e:
        raise Transport(f"{rid}: malformed / interrupted stream: {type(e).__name__}: {e}") from e
    finally:
        resp.close()
    if done_at is None or first is None or not isinstance(usage.get("completion_tokens"), int):
        raise Transport(f"{rid}: the stream ended without [DONE], a generated token before its terminal chunk or its "
                        f"final usage")
    return {"response_id": ids[0] if len(ids) == 1 else None, "ttft_s": round(first - t0, 4),
            "decode_s": round(last - first, 4), "terminal_s": None if terminal is None else round(terminal - t0, 4),
            "done_s": round(done_at - t0, 4), "wall_s": round(clock() - t0, 4), "chunks": chunks, "finish_reason": finish,
            "prompt_tokens": usage.get("prompt_tokens"), "cached_tokens": S2.cached_of(usage),
            "completion_tokens": usage.get("completion_tokens"), "timings": timings}


class Live(S2.Live):
    """Stage 2's `Live` (stage 1's beneath, W4's under it, unchanged) plus the timed stream."""

    def stream(self, rid: str, headers: dict, b: dict, timeout: float) -> dict:
        return stream_timed(rid, headers, b, timeout)


def route_counts(live):
    try:
        return W.route_counts_of(live.worker_health())
    except (Abort, Transport):
        return None


RES_KEYS = ("response_id", "ttft_s", "decode_s", "terminal_s", "done_s", "wall_s", "chunks", "finish_reason",
            "prompt_tokens", "cached_tokens", "completion_tokens", "timings")


def row_of(r: dict, session: str, res: dict, mono: tuple) -> dict:
    return {"rid": r["rid"], "chat": r["chat"], "turn": r["turn"], "session": session, "frozen_tokens": r["tokens"],
            "expect_reuse": r["expect_reuse"], **{k: res.get(k) for k in RES_KEYS}, "_mono": mono}


def send(live, box: Box, doc: dict, r: dict, timeout: float, session: str) -> dict:
    """Send one request (no log reading); a power sample (watts and volts) at its start and its end."""
    hdr = {SESSION_HEADER: session}
    m0 = box.clock()
    box.sample(with_power=True)
    res = live.stream(r["rid"], hdr, body(doc, r), timeout)
    box.sample(with_power=True)
    return row_of(r, session, res, (m0, box.clock()))


def flush(live, doc: dict, rec: dict, a, tag: str) -> None:
    """The same FLUSH_N short untimed requests on fresh session ids (every earlier session leaves the shipped cache),
    then the APC pool is emptied: both arms start a cold repetition from the same kind of state."""
    fr = doc["flush"]["request"]
    for i in range(doc["flush"]["n"]):
        sid = f"m87s3-flush-{tag}-{i}"
        res = live.stream(f"{fr['rid']}/{tag}/{i}", {SESSION_HEADER: sid}, body(doc, fr), a.timeout)
        rec["flushes"].append({"tag": tag, "session": sid, **{k: res.get(k) for k in ("prompt_tokens", "cached_tokens",
                                                                                     "completion_tokens")}})
    rec["resets"].append({"tag": tag, "result": live.cache_reset()})


def annotate(row: dict, text: str, box: Box) -> dict:
    """The worker's lines for this request: its route, its prefill cuts, its memory report (allocator limit, conversion
    windows, losses); the box during the request."""
    rid = row.get("response_id")
    row["routes"] = [x for x in S1.parse_routes(text) if x["request_id"] == rid]
    row["cuts"] = sorted(int(m.group(3)) for m in map(S1.STORE_RE.search, text.splitlines())
                         if m and m.group(1) == rid and m.group(2) == "1" and m.group(5) == "prefill")
    mem = S1.parse_memory(text).get(rid)
    ws = [w for w in (mem or {}).get("windows") or [] if isinstance(w, dict)]
    row["allocator_limit"] = sorted({w["cache_limit"] for w in ws if isinstance(w.get("cache_limit"), int)}) or None
    w0 = ws[0] if ws else {}
    # the allocator at the request's start, as far as the worker reports it (APC's memory line); else null, never guessed
    row["allocator_start"] = {"limit": w0.get("cache_limit"), "cache_bytes": w0.get("start_cache"),
                              "active_bytes": w0.get("start_active")}
    row["memory"] = None if mem is None else {
        "hot_count": mem.get("hot_count"), "record_count": mem.get("record_count"), "limit_bytes": mem.get("limit_bytes"),
        "start": {k: ws[0].get(k) for k in ("kind", "start_active", "start_cache", "cache_limit")} if ws else None,
        "peak": max((w.get("peak") for w in ws if isinstance(w.get("peak"), int)), default=None),
        "compact": [conv(w) for w in ws if w.get("kind") == "compact"],
        "restore": [conv(w) for w in ws if w.get("kind") == "restore"],
        "losses": [x for x in mem.get("losses") or [] if isinstance(x, dict)]}
    row["box"] = box.between(*row.pop("_mono"))
    return row


def conv(w: dict) -> dict:
    return {"duration_s": S1.window_duration(w), "peak": w.get("peak"), "bound": S1.window_bound(w)}


def problems(row: dict, max_tokens: int, apc: bool, start: str) -> list:
    """Why a timed request is not a row (empty: it is one). `start`: cold, or the intended boundary."""
    p = []
    if row["prompt_tokens"] != row["frozen_tokens"]:
        p.append(f"served prompt {row['prompt_tokens']} tokens, frozen {row['frozen_tokens']}")
    if row["completion_tokens"] != max_tokens or row["finish_reason"] != "length":
        p.append(f"decoded {row['completion_tokens']} ({row['finish_reason']}), not the fixed {max_tokens}")
    c = row["cached_tokens"]
    if not isinstance(c, int):
        p.append("usage lacks cached_tokens")
    elif start == "cold" and c != 0:
        p.append(f"not cold: {c} tokens reused")
    elif start == "boundary" and not row["expect_reuse"] - TOL <= c <= row["expect_reuse"]:
        p.append(f"reused {c}, not the intended boundary [{row['expect_reuse'] - TOL}, {row['expect_reuse']}]")
    if apc:
        rt = (row["routes"] or [{}])[-1]
        if rt.get("restored_tokens") != c:
            p.append(f"route line {rt.get('route')} restored {rt.get('restored_tokens')}, usage {c}")
        if rt.get("route") == "bypass":
            p.append("APC passed the request by (route bypass)")
    return p


def log_text(live, wlog, off0, rid, apc: bool, patient: bool = False) -> str:
    """The request's worker lines (S2.log_text). `patient` (part C 1, where a row is never sent twice): a late line is
    waited for up to SWITCH_ROUTE_WAIT_S, then the leg aborts."""
    if not patient:
        return S2.log_text(live, wlog, off0, rid, apc)
    deadline = time.monotonic() + SWITCH_ROUTE_WAIT_S
    while True:
        try:
            return S2.log_text(live, wlog, off0, rid, apc)
        except S1.InstrumentFault as e:
            if time.monotonic() >= deadline:
                raise Abort(f"{rid}: no worker lines within {SWITCH_ROUTE_WAIT_S} s (a part C 1 row is never sent twice): "
                            f"{e}") from e
            live.sleep(0.5)


def timed(live, box, doc, r, a, wlog, apc, session, start, patient=False) -> tuple[dict, list]:
    """One timed request with its log bracket; a missing route line (APC) is a harness fault (S2.log_text)."""
    off0 = live.log_size(wlog)
    c0 = route_counts(live)
    row = send(live, box, doc, r, a.timeout, session)
    c1 = route_counts(live)
    row["kernel_routes"] = W.delta(c0, c1) if c0 is not None and c1 is not None else None
    row["predictor"] = {k: (row.get("timings") or {}).get(k) for k in ("draft_kind", "draft_n", "draft_n_accepted")}
    annotate(row, log_text(live, wlog, off0, row["response_id"], apc, patient), box)
    return row, problems(row, r["body"]["max_tokens"], apc, start)


def item(fn, what: str):
    """A harness fault reruns that one item, never the leg."""
    for attempt in (1, 2):
        try:
            return fn()
        except S1.InstrumentFault as e:
            if attempt == 2:
                raise Abort(f"harness fault twice on {what}: {e}") from e
            s34.say(f"harness fault on {what} (rerun once): {e}")


def keep(rec: dict, row: dict, bad: list, save) -> None:
    if bad:
        rec["rejected"].append({**row, "reasons": bad})
        s34.say(f"{row['rid']}: NO ROW ({'; '.join(bad)})")
    else:
        rec["rows"].append(row)
        s34.say(f"{row['rid']}: ttft {row['ttft_s']} s decode {row['decode_s']} s cached {row['cached_tokens']}")
    save()


def run_speed(live, doc, rec, a, wlog, box, save, apc) -> None:
    sp = doc["speed"]
    for cell in CELLS:
        for rep in range(a.reps):
            def one(cell=cell, rep=rep):
                flush(live, doc, rec, a, f"{cell}-r{rep}")
                session = f"m87s3-speed-{cell}-r{rep}"
                if cell != "warm":
                    return timed(live, box, doc, sp[cell], a, wlog, apc, session, "cold")
                h, hbad = timed(live, box, doc, sp["warm_history"], a, wlog, apc, session, "cold")
                rec["writes"].append({**h, "reasons": hbad})
                if hbad:
                    return {**h, "rid": sp["warm"]["rid"]}, [f"the history write is not as frozen: {hbad}"]
                return timed(live, box, doc, sp["warm"], a, wlog, apc, session, "boundary")
            row, bad = item(one, f"{cell} rep {rep}")
            row.update(cell=cell, rep=rep)
            keep(rec, row, bad, save)


def switch_way(row: dict, r: dict, intended: str) -> dict:
    """What the worker did (its route line), the intended way beside it, and the marks of a row that is not as intended
    (another way, or another boundary)."""
    route = (row["routes"] or [{}])[-1].get("route")
    got = WAY_OF_ROUTE.get(route, str(route))
    c, marks = row["cached_tokens"], []
    if got != intended:
        marks.append(f"took the way {got} (route {route}), intended {intended}")
    if intended == "cold" and c != 0:
        marks.append(f"not cold: {c} tokens reused")
    elif intended != "cold" and isinstance(c, int) and not r["expect_reuse"] - TOL <= c <= r["expect_reuse"]:
        marks.append(f"reused {c}, not the intended boundary [{r['expect_reuse'] - TOL}, {r['expect_reuse']}]")
    return {"intended": intended, "got": got, "route": route, "as_intended": not marks, "marks": marks}


def run_switch(live, doc, rec, a, wlog, box, save, apc) -> None:
    """Part C 1: the frozen schedule, a pause between requests; no row is sent twice (late lines are waited for, else
    the leg aborts). The hot / parked records before a request come from the previous request's memory line."""
    ways, between = doc["switch"]["ways"][str(a.apc_max_hot)], doc["switch"]["others_between"]
    rec["resets"].append({"tag": "switch", "result": live.cache_reset()})
    before = {"hot": 0, "parked": 0, "from": "the pool reset"}
    for i, r in enumerate(doc["switch"]["requests"]):
        if i:
            live.sleep(a.pause_s)
        row, bad = timed(live, box, doc, r, a, wlog, apc, r["session"], "none", patient=True)
        row.update(way=switch_way(row, r, ways[r["rid"]]), others_between=between.get(r["rid"]), records_before=before)
        mem = row.get("memory") or {}
        hot, n = mem.get("hot_count"), mem.get("record_count")
        before = {"hot": hot, "parked": n - hot if isinstance(hot, int) and isinstance(n, int) else None, "from": r["rid"]}
        keep(rec, row, bad, save)


RELEASE_WAIT_S = 60          # how long the prepared request threads wait for their common release


def run_agents(live, doc, rec, a, wlog, box, save, apc) -> None:
    """Four threads (the parent and three subagents): each turn's requests are prepared first (bodies, headers), then
    released together; per request its send time after the release and the order in which the worker took it (its
    route line's place in the log; the shipped worker writes none: null). A turn's time runs from the release to its
    last generated token; the box is sampled before the release and after the last answer, never in between."""
    rec["resets"].append({"tag": "agents", "result": live.cache_reset()})
    rec["shared_prefix_tokens"] = doc["agents"]["shared_prefix_tokens"]
    for k, turn in enumerate(doc["agents"]["turns"], 1):
        ready = [(r, {SESSION_HEADER: r["session"]}, body(doc, r)) for r in turn]
        off0 = live.log_size(wlog)
        box.sample(with_power=True)
        m0 = box.clock()
        got, errs = [None] * len(ready), []
        release = threading.Barrier(len(ready) + 1, timeout=RELEASE_WAIT_S)

        def go(j, r, hdr, b):
            try:
                release.wait()
                t = time.perf_counter()
                got[j] = (t, live.stream(r["rid"], hdr, b, a.timeout))
            except BaseException as e:  # noqa: BLE001 — re-raised below, after every thread ended
                errs.append(e)
        th = [threading.Thread(target=go, args=(j, *x), daemon=True) for j, x in enumerate(ready)]
        for t in th:
            t.start()
        try:
            release.wait()
        except threading.BrokenBarrierError as e:
            raise Abort(f"agents turn {k}: the request threads were not ready within {RELEASE_WAIT_S} s") from e
        t_release = time.perf_counter()
        for t in th:
            t.join(timeout=a.timeout + 60)
        if any(t.is_alive() for t in th):
            raise Abort(f"agents turn {k}: a request thread is still running after {a.timeout + 60} s")
        if errs:
            raise errs[0]
        box.sample(with_power=True)
        mono = (m0, box.clock())
        text = ""
        for _, res in got:
            text = log_text(live, wlog, off0, res.get("response_id"), apc)
        order = []
        for x in S1.parse_routes(text):
            if x["request_id"] not in order:
                order.append(x["request_id"])
        rows, bad_rows = [], []
        for (r, _, _), (t_send, res) in zip(ready, got):
            row = row_of(r, r["session"], res, mono)
            annotate(row, text, box)
            last = res["ttft_s"] + res["decode_s"] if isinstance(res.get("ttft_s"), (int, float)) and \
                isinstance(res.get("decode_s"), (int, float)) else None
            row.update(turn_index=k, send_s=round(t_send - t_release, 4),
                       last_token_s=None if last is None else round(t_send - t_release + last, 4),
                       taken=(order.index(res["response_id"]) + 1) if apc and res.get("response_id") in order else None,
                       read_again=max(0, row["expect_reuse"] - row["cached_tokens"])
                       if isinstance(row["cached_tokens"], int) else None)
            bad = problems(row, DECODE_AGENT, apc, "any")
            (bad_rows if bad else rows).append(row["rid"])
            keep(rec, row, bad, save)
        ends = [x["last_token_s"] for x in rec["rows"] if x.get("turn_index") == k]
        rec["turns"].append({"turn": k, "complete": not bad_rows, "rejected": bad_rows,
                             "release_to_last_token_s": max(ends) if ends and not bad_rows else None,
                             "send_spread_s": round(max(x["send_s"] for x in rec["rows"] + rec["rejected"]
                                                        if x.get("turn_index") == k)
                                                    - min(x["send_s"] for x in rec["rows"] + rec["rejected"]
                                                          if x.get("turn_index") == k), 4)})
        save()
    done = [t["release_to_last_token_s"] for t in rec["turns"] if t["complete"]]
    rec["total_s"] = round(sum(done), 3) if len(done) == len(rec["turns"]) else None


RUNNERS = {"speed": run_speed, "switch": run_switch, "agents": run_agents}


def s2_args(a) -> SimpleNamespace:
    arm = S2_ARM[a.arm]
    return SimpleNamespace(arm=arm, model=MODEL, out=a.out, arm_worktree=a.arm_worktree, vlm_pin=a.vlm_pin,
                           serve_pin=a.serve_pin, apc_max_hot=a.apc_max_hot, apc_memory_limit_gb=a.apc_memory_limit_gb,
                           session_max=2 if (a.part == "agents" and a.arm == "shipped") else 1, witness=False,
                           swap_model=None, timeout=a.timeout, ready_timeout=a.ready_timeout, worker_log=a.worker_log)


def now_s() -> float:
    return time.time()


def idle_problem(out: Path, arm: str) -> None:
    """Before a part B block: the other arm's latest record in the same directory (complete or aborted) must have
    finished at least IDLE_BETWEEN_ARMS_S ago; else refused, with the seconds missing."""
    last = None
    for p in sorted(out.parent.glob("*.json")) if out.parent.is_dir() else []:
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("schema") == SCHEMA_RUN and r.get("part") == "speed" and r.get("arm") != arm \
                and isinstance(r.get("finished"), str):
            t = ts(r["finished"])
            last = t if last is None or t > last else last
    if last is not None and now_s() - last < IDLE_BETWEEN_ARMS_S:
        raise Refused(f"the other arm finished {now_s() - last:.0f} s ago: {IDLE_BETWEEN_ARMS_S - (now_s() - last):.0f} s "
                      f"of the {IDLE_BETWEEN_ARMS_S} s idle between arms are missing")


def cmd_run(a, live_factory=None, box=None) -> int:
    try:
        if a.part not in PARTS or a.arm not in ARMS:
            raise Refused(f"--part {a.part!r} / --arm {a.arm!r}")
        if a.part == "switch" and (a.arm != "apc" or a.apc_max_hot not in (1, 2)):
            raise Refused("part C 1 (switch) runs on the apc arm with --apc-max-hot 1 or 2")
        if a.part == "speed" and (a.block is None or a.block < 1):
            raise Refused("part B (speed) needs --block N (N >= 1)")
        if not (a.vlm_pin and a.serve_pin):
            raise Refused("--vlm-pin and --serve-pin are required (both arms serve one library)")
        if getattr(a, "control", None) and a.part != "speed":
            raise Refused("--control names a part B (speed) control comparison")
        if a.part == "speed":
            idle_problem(Path(a.out), a.arm)
        doc, isha = load_inputs(a.inputs)
        ns = s2_args(a)
        pre = S2.preflight(ns)
        live = (live_factory or Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                      S2.arm_env(ns.arm, ns))
        if live.ports_busy():
            raise Refused(f"ports busy before launch: {live.ports_busy()} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    out, apc = pre["out"], a.arm == "apc"
    rec = {"schema": SCHEMA_RUN, "part": a.part, "arm": a.arm, "block": a.block, "reps": a.reps, "model": MODEL,
           "inputs_sha256": isha, "registry_sha256": pre["registry_sha256"], "instrument_sha256": SCRIPT_SHA256,
           "stage2_instrument_sha256": S2.SCRIPT_SHA256, "args": {**S2.arm_args(ns.arm, ns), "pause_s": a.pause_s},
           "pins": pre["pins"], "worktree": portable(pre["wt"]), "control": getattr(a, "control", None) or None,
           "rows": [], "rejected": [], "writes": [], "flushes": [], "resets": [], "turns": [],
           "status": "running", "started": s34.now()}
    box = box or Box()
    total = {"speed": len(CELLS) * a.reps, "switch": len(doc["switch"]["requests"]),
             "agents": sum(len(t) for t in doc["agents"]["turns"])}[a.part]
    watch = s34.Watch(total, f"m87s3/{a.part}/{a.arm}")

    def save():
        s34.atomic_write(out, scrub(rec))

    def work(wlog):
        gate(live, box, rec)
        box.start()
        try:
            RUNNERS[a.part](live, doc, rec, a, wlog, box, save, apc)
        finally:
            box.stop()
    rc = S2.session(live, pre, ns, rec, rec, watch, work)
    rec["finished"] = s34.now()
    if rc != EXIT_OK:
        rec["status"] = "refused" if rec.get("refused") else "aborted"
        W.write_new(S2.aborted_path(out), scrub(rec))
        save()
        st = rec.get("stop") or {}
        stopped = st.get("launch_pids_alive") == [] and bool(st.get("router_port_free"))
        return EXIT_REFUSED if rec.get("refused") and stopped else rc
    rec["status"] = "complete"
    save()
    return EXIT_OK


# ================================================================================================================== report
def ts(s: str) -> float:
    return float(calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")))


def bootstrap(xs: list, clusters=None, n=BOOT_N, seed=BOOT_SEED) -> list:
    """The interval of the median ratio, blocks resampled (`clusters`: each ratio's block; None: each its own); the
    bounds are not rounded."""
    groups: dict = {}
    for i, x in enumerate(xs):
        groups.setdefault(i if clusters is None else clusters[i], []).append(x)
    gs = list(groups.values())
    rng = random.Random(seed)
    meds = sorted(statistics.median([x for _ in gs for x in rng.choice(gs)]) for _ in range(n))
    return [meds[int(0.025 * n)], meds[int(0.975 * n) - 1]]


def rule(ratios: list, clusters=None) -> tuple:
    """Read only at MIN_BLOCKS and at MORE_BLOCKS complete pairs: PASS when the upper bound lies below SLOWER_BOUND,
    SLOWER when the lower bound lies above it, else MORE RUNS (at MIN_BLOCKS) / TO OPERATOR (at MORE_BLOCKS). At any other
    number: NOT A DECISION LOOK (the estimates are still shown). Nothing is rounded before the comparison."""
    ci = bootstrap(ratios, clusters) if len(ratios) >= 2 else None
    if len(ratios) not in (MIN_BLOCKS, MORE_BLOCKS):
        return NOT_A_LOOK, ci
    if ci[1] < SLOWER_BOUND:
        return "PASS", ci
    if ci[0] > SLOWER_BOUND:
        return "SLOWER", ci
    return ("MORE RUNS" if len(ratios) == MIN_BLOCKS else "TO OPERATOR"), ci


def box_problems(rec: dict) -> list:
    p = []
    for x in rec["rows"]:
        pw = (x.get("box") or {}).get("power_w") or []
        if not pw:
            p.append(f"{x['rid']} rep {x.get('rep')}: no power sample in the request's window (no evidence of {POWER_W} W)")
        elif any(w != POWER_W for w in pw):
            p.append(f"{x['rid']} rep {x.get('rep')}: power {pw} W during the request")
    return p


def flag_of(argv, name: str):
    argv = list(argv or [])
    for i, t in enumerate(argv):
        if t == name and i + 1 < len(argv):
            return argv[i + 1]
        if isinstance(t, str) and t.startswith(name + "="):
            return t.split("=", 1)[1]
    return None


SETTING_KEYS = ("session_max", "apc_max_hot", "apc_memory_limit_gb", "apc_env")


def arm_settings(recs: list, what: str) -> dict:
    """One setting per arm: records of one arm that differ in the registry sha, the APC settings, the session maximum or
    the environment refuse. Returns the settings per arm, the worker's `--cache-limit-gb` flag as recorded, and names
    the allocator facts the worker did not report on that arm (null in every row, never guessed)."""
    out, p = {}, []
    for arm in ARMS:
        rs = [r for r in recs if r["arm"] == arm]
        if not rs:
            continue
        got = {"registry_sha256": sorted({json.dumps(r.get("registry_sha256")) for r in rs})}
        for k in SETTING_KEYS:
            got[k] = sorted({json.dumps((r.get("args") or {}).get(k), sort_keys=True) for r in rs})
        p += [f"{what}: the {arm} records differ in {k} ({v})" for k, v in got.items() if len(v) > 1]
        starts = [x.get("allocator_start") or {} for r in rs for x in r["rows"]]
        out[arm] = {**{k: json.loads(v[0]) for k, v in got.items()},
                    "worker_cache_limit_gb_flag": sorted({str(flag_of((r.get("worker") or {}).get("argv"),
                                                                     "--cache-limit-gb")) for r in rs}),
                    "allocator_not_reported": [k for k in ("limit", "cache_bytes", "active_bytes")
                                               if all(s.get(k) is None for s in starts)]}
    if p:
        raise Refused("; ".join(p[:6]))
    return out


def pair_reps(b: int, arms: dict, pairs: dict, unpaired: list) -> None:
    """Pairs by (block, cell, rep); a repetition missing or rejected in one arm is listed with its arm and reason and
    drops the pair in both."""
    for cell in CELLS:
        for rep in range(max(int(arms[arm].get("reps") or 1) for arm in ARMS)):
            got, why = {}, []
            for arm in ARMS:
                ok = [x for x in arms[arm]["rows"] if x["cell"] == cell and x.get("rep") == rep]
                rej = [x for x in arms[arm]["rejected"] if x["cell"] == cell and x.get("rep") == rep]
                if ok:
                    got[arm] = ok[0]
                else:
                    why.append({"arm": arm, "reason": "; ".join(rej[0]["reasons"]) if rej else "missing"})
            if why:
                unpaired.append({"block": b, "cell": cell, "rep": rep, "arms": why})
            else:
                pairs[cell].append((b, rep, got["shipped"], got["apc"]))


def server_ratios(xs: list, skey: str) -> list:
    out = []
    for _, _, s, a in xs:
        vs, va = (s.get("timings") or {}).get(skey), (a.get("timings") or {}).get(skey)
        if isinstance(vs, (int, float)) and isinstance(va, (int, float)) and vs > 0:
            out.append(va / vs)
    return out


def speed_report(recs: list) -> dict:
    blocks, excluded = {}, {}
    for r in recs:
        if r["arm"] in blocks.setdefault(r["block"], {}):
            raise Refused(f"block {r['block']} arm {r['arm']}: two records")
        blocks[r["block"]][r["arm"]] = r
    settings = arm_settings(recs, "part B")
    order = sorted(recs, key=lambda r: ts(r["started"]))
    for prev, cur in zip(order, order[1:]):
        gap = ts(cur["started"]) - ts(prev["finished"])
        if prev["arm"] != cur["arm"] and gap < IDLE_BETWEEN_ARMS_S:
            excluded.setdefault(cur["block"], []).append(f"started {gap:.0f} s after the other arm ended "
                                                         f"(< {IDLE_BETWEEN_ARMS_S} s idle)")
    firsts = [(b, min(arms.values(), key=lambda r: ts(r["started"]))["arm"])
              for b, arms in sorted(blocks.items(), key=lambda kv: min(ts(r["started"]) for r in kv[1].values()))]
    not_alternating = [b for (_, f0), (b, f1) in zip(firsts, firsts[1:]) if f0 == f1]
    for r in recs:
        for x in box_problems(r):
            excluded.setdefault(r["block"], []).append(f"{r['arm']}: {x}")
    pairs, unpaired, paired = {c: [] for c in CELLS}, [], []
    for b, arms in sorted(blocks.items()):
        if set(arms) != set(ARMS):
            excluded.setdefault(b, []).append(f"unpaired (arms {sorted(arms)})")
        if b in excluded:
            continue
        paired.append(b)
        pair_reps(b, arms, pairs, unpaired)
    out = {}
    for cell in CELLS:
        xs = pairs[cell]
        for name, key, skey in METRICS:
            ratios = [x[3][key] / x[2][key] for x in xs]
            verdict, ci = rule(ratios, [x[0] for x in xs])
            srv = server_ratios(xs, skey)
            out[f"{cell}.{name}"] = {
                "verdict": verdict, "n": len(xs), "pairs": [[x[0], x[1]] for x in xs],
                "median_ratio": round(statistics.median(ratios), 4) if ratios else None,
                "interval": None if ci is None else [round(c, 4) for c in ci], "interval_unrounded": ci,
                "ratios": [round(x, 4) for x in ratios], "shipped_s": [x[2][key] for x in xs],
                "apc_s": [x[3][key] for x in xs],
                "server_clock": {"field": f"timings.{skey}", "n": len(srv),
                                 "median_ratio": round(statistics.median(srv), 4) if srv else None}}
    vs = [c["verdict"] for c in out.values()]
    overall = next((v for v in ("SLOWER", "TO OPERATOR", "MORE RUNS", NOT_A_LOOK) if v in vs), "PASS")
    return {"verdict": overall,
            "rule": f"repetitions paired by (block, cell, rep); a repetition missing or rejected in one arm drops the pair "
                    f"in both (listed under `unpaired`); per cell the median of the paired ratios apc / shipped (client "
                    f"clock) with a {BOOT_N}-resample bootstrap interval, blocks resampled; read only at {MIN_BLOCKS} and "
                    f"at {MORE_BLOCKS} complete pairs: PASS when the upper bound lies below {SLOWER_BOUND}, SLOWER when "
                    f"the lower bound lies above it, else MORE RUNS (at {MIN_BLOCKS}) or TO OPERATOR (at {MORE_BLOCKS}); "
                    f"at any other number {NOT_A_LOOK}",
            "settings": settings, "cells": out, "paired_blocks": paired, "excluded_blocks": excluded,
            "unpaired": unpaired, "not_alternating": not_alternating,
            "rejected": {f"{r['arm']} b{r['block']}": [f"{x['rid']} rep {x.get('rep')}: {x['reasons']}"
                                                       for x in r["rejected"]] for r in recs if r["rejected"]}}


def switch_table(r: dict) -> dict:
    sizes = dict(SWITCH_CHATS)

    def mem(x, k):
        return (x.get("memory") or {}).get(k)

    def way(x, k):
        return (x.get("way") or {}).get(k)
    rows = [{"rid": x["rid"], "size": sizes.get(x["chat"]), "way": way(x, "got"), "intended": way(x, "intended"),
             "as_intended": way(x, "as_intended"), "marks": way(x, "marks"), "others_between": x.get("others_between"),
             "records_before": x.get("records_before"), "cached": x["cached_tokens"], "expect": x["expect_reuse"],
             "ttft_s": x["ttft_s"], "decode_s": x["decode_s"], "compact": mem(x, "compact"), "restore": mem(x, "restore"),
             "losses": mem(x, "losses"), "start": mem(x, "start"), "peak": mem(x, "peak")} for x in r["rows"]]
    cells = {f"{c}/{w}": [x["rid"] for x in rows if x["size"] == n and x["way"] == w and x["as_intended"]]
             for c, n in SWITCH_CHATS for w in ("hot", "parked")}
    return {"apc_max_hot": r["args"].get("apc_max_hot"), "apc_memory_limit_gb": r["args"].get("apc_memory_limit_gb"),
            "rows": rows, "rejected": [{"rid": x["rid"], "way": way(x, "got"), "reasons": x["reasons"]}
                                       for x in r["rejected"]],
            "cells": cells, "not_reached": [k for k, v in cells.items() if not v],
            "note": "a row is classed by the worker's route line; one that took another way or boundary stays under its "
                    "real way, marked; a cell nobody reached is a result (memory may park a chat anyway)"}


def agents_table(r: dict) -> dict:
    ok, shared = r["rows"], r.get("shared_prefix_tokens")
    subs: dict = {}
    for x in ok + r["rejected"]:
        if x["chat"].startswith("sub"):
            c = x["cached_tokens"]
            subs.setdefault(x["chat"], []).append({
                "turn": x["turn"], "cached": c, "route": ((x.get("routes") or [{}])[-1]).get("route"),
                "from_shared_prefix": min(c, shared) if isinstance(c, int) and isinstance(shared, int) else None,
                "counted": not x.get("reasons")})
    return {"arm": r["arm"], "session_max": r["args"].get("session_max"), "total_s": r.get("total_s"),
            "turns": r.get("turns"), "shared_prefix_tokens": shared,
            "read_again_tokens": sum(x.get("read_again") or 0 for x in ok), "shared_prefix_taken": subs,
            "ttft_s": {"median": statistics.median(x["ttft_s"] for x in ok) if ok else None,
                       "max": max((x["ttft_s"] for x in ok), default=None)},
            "requests": [{k: x.get(k) for k in ("rid", "ttft_s", "send_s", "last_token_s", "taken", "cached_tokens",
                                                "expect_reuse", "read_again")} for x in ok],
            "rejected": [{"rid": x["rid"], "reasons": x["reasons"]} for x in r["rejected"]],
            "note": "rejected rows enter no sum; `total_s` (release to last token, summed over turns) is null unless every "
                    "turn is complete; `taken` is the order of the worker's route lines (null on the shipped arm, which "
                    "writes none)"}


def consistency(recs: list) -> list:
    p = []
    for r in recs:
        if r.get("schema") != SCHEMA_RUN or r.get("status") != "complete":
            p.append(f"a record that is not a complete {SCHEMA_RUN} ({r.get('status')!r})")
    for key in ("inputs_sha256", "instrument_sha256", "model"):
        if len({r.get(key) for r in recs}) > 1:
            p.append(f"records differ in {key}")
    pins = {json.dumps({k: v["gitlink"] for k, v in (r.get("pins") or {}).get("submodules", {}).items()}, sort_keys=True)
            for r in recs}
    if len(pins) > 1:
        p.append("records of different libraries (pins): both arms serve one library")
    return p


def report(recs: list, controls: list = ()) -> dict:
    controls = list(controls)
    p = consistency(list(recs) + controls)
    p += [f"block {r.get('block')} {r.get('arm')}: a control record ({r['control']!r}) is reported only under --control"
          for r in recs if r.get("control")]
    p += [f"block {r.get('block')} {r.get('arm')}: --control takes speed records run with --control" for r in controls
          if not r.get("control") or r.get("part") != "speed"]
    if len({r.get("control") for r in controls}) > 1:
        p.append("--control records of more than one control name")
    sw = [r for r in recs if r["part"] == "switch"]
    if len({(r.get("args") or {}).get("apc_memory_limit_gb") for r in sw}) > 1:
        p.append("part C 1 legs at different apc_memory_limit_gb (both legs run at one limit)")
    if p:
        raise Refused("; ".join(p[:6]))
    speed = [r for r in recs if r["part"] == "speed"]
    ctl = {"name": controls[0]["control"], **speed_report(controls),
           "note": "a control comparison, reported apart: never the part B verdict"} if controls else None
    return {"schema": SCHEMA_REPORT, "model": MODEL, "inputs_sha256": recs[0]["inputs_sha256"] if recs else None,
            "speed": speed_report(speed) if speed else None, "control": ctl, "switch": [switch_table(r) for r in sw],
            "agents": [agents_table(r) for r in recs if r["part"] == "agents"], "allocator_limit": ALLOCATOR_NOTE}


def cmd_report(a) -> int:
    try:
        if Path(a.out).exists():
            raise Refused(f"{a.out} exists")
        v = report([json.loads(Path(f).read_text()) for f in a.run],
                   [json.loads(Path(f).read_text()) for f in (getattr(a, "control", None) or [])])
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    W.write_new(Path(a.out), v)
    for title, sp in (("part B", v["speed"]), (f"control {(v['control'] or {}).get('name')}", v["control"])):
        if not sp:
            continue
        print(f"{title}: settings {json.dumps(sp['settings'], sort_keys=True)}")
        print("| cell | n | median apc / shipped | interval | server clock | verdict |\n|---|---|---|---|---|---|")
        for k, c in sp["cells"].items():
            print(f"| {k} | {c['n']} | {c['median_ratio']} | {c['interval']} | {c['server_clock']['median_ratio']} | "
                  f"{c['verdict']} |")
        print(f"{title}: {sp['verdict']}; excluded blocks {sp['excluded_blocks'] or 'none'}; unpaired repetitions "
              f"{len(sp['unpaired'])}; arm order not alternating at blocks {sp['not_alternating'] or 'none'}")
    for t in v["switch"]:
        print(f"part C 1 max_hot {t['apc_max_hot']} at {t['apc_memory_limit_gb']} GB: not reached "
              f"{t['not_reached'] or 'none'}")
    print(f"parts C: {len(v['switch'])} switch table(s), {len(v['agents'])} subagent table(s)\n{ALLOCATOR_NOTE}")
    return {None: EXIT_OK, "PASS": EXIT_OK, "SLOWER": EXIT_SLOWER}.get(v["speed"] and v["speed"]["verdict"], EXIT_MORE)


# ===================================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s3_speed", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--out", required=True)
    f.add_argument("--registry")
    f.add_argument("--tokenizer-factory")
    f.add_argument("--repo")
    r = sub.add_parser("run")
    r.add_argument("--part", required=True, choices=PARTS)
    r.add_argument("--arm", required=True, choices=ARMS)
    r.add_argument("--arm-worktree", required=True)
    r.add_argument("--inputs", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--vlm-pin")
    r.add_argument("--serve-pin")
    r.add_argument("--block", type=int)
    r.add_argument("--reps", type=int, default=1)
    r.add_argument("--apc-max-hot", type=int)
    r.add_argument("--apc-memory-limit-gb", type=float)
    r.add_argument("--control")
    r.add_argument("--pause-s", type=float, default=60.0)
    r.add_argument("--timeout", type=float, default=S2.REQUEST_TIMEOUT_S)
    r.add_argument("--ready-timeout", type=float, default=300)
    r.add_argument("--worker-log")
    p = sub.add_parser("report")
    p.add_argument("--run", action="append", required=True)
    p.add_argument("--control", action="append")
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
