"""S34-P8 carry-over instrument (spec `docs/specs/s34-merge-apc-main.md` v1.3, "Interfaces").

Checks that `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V) behaves output-identically on two stack commits (OLD =
the certified line on the old forks, NEW = the merge on the new forks). HTTP only, against 127.0.0.1:8000.

  freeze  --prompts-file <prompts.json> --corpus-root <git dir> --corpus-commit <sha> --out <requests.json>
  run     --requests <requests.json> --arm-worktree <dir> --registry <dir>/main_models.yaml --phase max1|max2 --out <arm.json>
          --worker-log <fresh file the worker's MLX_VLM_LOG_FILE names> [--private-dir <dir outside the published record>]
  compare <old.json> <new.json> --requests <requests.json>
  smoke   --worktree <dir> --out <smoke.json>          (NEW only: the runserver.sh daily-path smoke, after `compare` = 0)

The published arm file holds a scrubbed copy of every answer plus sha256 digests of the RAW response fields; `compare`
decides on the digests. The unscrubbed answers go to `--private-dir` (diagnostics only, never published).

Phases: `max1` (router at MLX_VLM_CACHE_SESSION_MAX=1: A1 / A7 prompts + A5 code prompts, each first + repeat control) and
`max2` (router at =2: two interleaved sessions — a same-session continuation after the session went idle, and a streamed
tool-call -> tool-result -> assistant replay on fixed messages — then the same block again on fresh session ids as the
repeat control). The session-max value is a router environment variable, so each phase is its own router; `run` adds one
phase to <arm.json> per invocation (the out file accumulates phases; a phase already present refuses).

Exit codes. freeze: 0 written, 2 refused. run: 0 phase recorded; 2 REFUSED (an entry check: nothing written; an exit check:
the attempt is set aside as `<out>.<phase>.refused.json`, <out> untouched); 1 transport / HTTP / malformed response (the
attempt is set aside as `<out>.<phase>.failed.json`, never a partial PASS). compare: 0 every fixture present on both arms
and identical by the rule, repeat controls identical; 3 any difference (each differing fixture with its first-difference
position); 2 roster / request-sha mismatch, an empty set, a missing phase, a failed arm check or unequal runtime slices.
smoke: 0 pass, 2 refused / failed check, 1 transport.

S35-P2 (spec `docs/specs/s35-shrink-off-carry-over.md` v1.2): the same instrument certifies a ONE-FIELD registry arm pair
(OLD = `main`, shrink ON; NEW = its single child changing only V's `cache_session_shrink` true -> false) on S34's exact
fixtures. Everything below is opt-in; without `--profile shrink-off-s35` every S34 invocation behaves as before.

  prove-arms      --old-worktree <dir> --new-worktree <dir> --out <proof.json>      (git facts only, before any router)
  run     ... --profile shrink-off-s35 --requests-sha256 <pinned> [--layer-lines-from <S34 arm.json>]  (the latter: shrink-ON max2)
  compare ... --profile shrink-off-s35 --requests-sha256 <pinned> --proof <proof.json>
  freeze-capacity --corpus-root <git dir> --out <capacity.json> [--requests <S34 requests.json>] [--tokenizer-factory mod:attr]
  capacity        --capacity <capacity.json> --arm-worktree <dir> --registry <dir>/main_models.yaml --worker-log <log>
                  --out <capacity-result.json>                                      (NEW only, router at session max 2)

Exit codes. prove-arms: 0 proof written, 2 refused. freeze-capacity: 0 written, 2 refused. capacity: 0 pass (high-water
recorded); 4 inconclusive (record written with its reason, never a number: any failure once the warm-up is sent — HTTP
error / OOM, interrupted response, any exception — and any failed check); 2 refused before the warm-up or by the entry arm
check after it (nothing written).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

MODEL = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
ROUTER_HOST, ROUTER_PORT = "127.0.0.1", 8000
ROUTER = f"http://{ROUTER_HOST}:{ROUTER_PORT}"
SCHEMA_REQUESTS = "s34-carry-over-requests/1"
SCHEMA_ARM = "s34-carry-over-arm/1"
PHASES = {"max1": 1, "max2": 2}
TQ4_READER = Path("benchmark") / "spikes" / "m72_13_served_smoke.py"   # must exist in each arm worktree (P8)


def apc_vars(env) -> list:
    """Every APC variable by the prefix rule: any `APC_*`, any name containing `SERIAL_TEXT_APC` (mlx-vlm reads APC_ENABLED,
    APC_DISK_ENABLED, APC_BLOCK_SIZE, ...; mlx-serve *_SERIAL_TEXT_APC_BEFORE_USER). Names only, never values."""
    return sorted(k for k in (env or {}) if k.startswith("APC_") or "SERIAL_TEXT_APC" in k)


SESSION_HEADER = "x-session-id"                            # C102(a): forwarded by mlx-serve, resolved by mlx-vlm
MAX_TOKENS = 1024
PROMPTS_PER_LENGTH = 2                                     # pre-registered (`--prompts 2`)
A5_LENGTHS = (30_000, 120_000, 500_000)
A5_SEED_BASE = 7700                                        # m77_served_greedy: 7700 + 10 * i + seed
SESSION_CODE_CHARS, SESSION_CODE_SEED = 30_000, 7801
IDLE_BEFORE_CONTINUATION_S = 10
RUNTIME_SLICE_KEYS = ("draft_kind", "tq4_attention", "attention_policy", "mtp_verify_scan",
                      "lazy_prompt_embeddings", "cache_session_shrink", "apc_enabled")
STRUCTURAL = {"tq4_attention": "m72_v1"}                   # the shipped V mode the spec names
WATCH_EVERY_S = 300
SEP = "␞"                                             # reasoning / content / tool-calls separator in `text`
TOOLS = [{"type": "function", "function": {
    "name": "get_weather", "description": "Get the current weather for a city.",
    "parameters": {"type": "object", "properties": {"city": {"type": "string", "description": "City name"}},
                   "required": ["city"]}}}]
TOOL_CALL_ID = "call_s34_weather_0"
V_ROUTE = "mma"            # the m72_v1 route counter itself (bench.p475_kv.ROUTE_RULES: > 0 on V, == 0 on X / m72_exact)
SHRINK_MARK = "shrink-on-retire"
# S35-P15: the worker's startup banner (`server/cli.py`: "Per-chat cache: … shrink-on-retire disabled|enabled …") is the one line
# naming the mark that is not a shrink; every other line with the mark counts on the shrink-OFF arm (a malformed one included)
STARTUP_BANNER_RE = re.compile(r" - INFO - Per-chat cache: explicit-chat-id (?:enabled|disabled), anonymous hash-chain matching "
                               r"(?:enabled|disabled), shrink-on-retire (?:enabled|disabled), headroom-eviction "
                               r"(?:disabled|enabled \(\d+\.\d{2}\))$")   # the whole message, nothing after it (S35-P15 r2)
# the fork's line (mlx_vlm/generate/common.py at both pins); A = owned buffers before the shrink, B = after
SHRINK_RE = re.compile(r"Session cache shrink-on-retire: (\S+) offset=(\d+) reduced owned buffers by "
                       r"(\d+(?:\.\d+)?) MiB \((\d+(?:\.\d+)?) -> (\d+(?:\.\d+)?) MiB\)")
RESTORE_RE = re.compile(r"(?i)\brestor\w*")                # a restore line, should a fork log one (neither pin does)
SESSION_RE = re.compile(r"\bsession=(\S+)")
LOG_LEVEL_OK = ("INFO", "DEBUG")

# ---- S35-P2 (shrink-OFF carry-over + capacity); used only under --profile shrink-off-s35 and the new subcommands
PROFILE_S34, PROFILE_S35 = "s34", "shrink-off-s35"
SCHEMA_PROOF = "s35-one-field-proof/1"
SCHEMA_CAPACITY = "s35-capacity-requests/1"
SCHEMA_CAPACITY_RESULT = "s35-capacity-result/1"
CHANGED_KEY = "cache_session_shrink"                        # the one tested registry field (C424)
CHANGED_VALUES = (True, False)                             # OLD -> NEW in the registry
CHANGED_SLICE = ("on", "off")                              # OLD -> NEW in the runtime slice / worker flag
REUSE_MIN_FRAC = 0.99                                      # turn 2 cached_tokens >= 99 % of turn 1 prompt_tokens
RESTORE_FLOOR_NA = {"not_applicable": "cache_session_shrink off: no shrink-on-retire, no restore floor"}
S34_RECORD_PARTS = ("benchmark", "results", "m76", "carry-over-s34")   # never written by the S35 profile
S34_REQUESTS = Path(__file__).resolve().parent.parent / "results" / "m76" / "carry-over-s34" / "requests.json"
V_TOKENIZER = f"caslca/{MODEL}"
CAP_TARGET_TOKENS = 255_000                                # per turn-1 prompt, chat template applied
CAP_TOLERANCE_TOKENS = 1_275                               # 0.5 %: the sized prompt lies in [target - tol, target]
CAP_FROZEN_T1_RANGE = (250_000, 255_000)                   # `capacity` replays only near-cap frozen turn-1 counts
CAP_KV_CAP = 262_144                                       # V's max_kv_cache_size
CAP_WINDOW_CHARS = 2_000_000                               # the corpus window a prompt is sized in (one per half)
CAP_SEEDS = {"A": 3501, "B": 3502}
CAP_SERVED_TOL_FRAC = 0.02                                 # served turn-1 prompt_tokens within 2 % of the frozen count
CAP_IDLE_S = 10
CAP_ENABLE_THINKING = True                                 # as deployed (registry generation_defaults; AGENTS: always ON)
CAP_PREFIX = "Here is some code:\n\n"
CAP_SUFFIX = "\n\nExplain what this code does and identify any bugs."
CAP_ECHO = "I have read the code above and explained what it does."
CAP_T2_USER = "Now name the three most important functions or classes in that code and say in one sentence each what they do."
CAP_LABEL = "process high-water incl. model load"
CAP_LIMIT = ("S35-P3: mx.get_peak_memory is a monotone process high-water mark (never reset): a transient below an earlier "
             "high-water is not observable")
CAP_NOTE = "capacity is recorded, never gated (C424): an inconclusive attempt leaves the identity verdict (compare) as it stands"


class Refused(Exception):
    """An entry / exit check failed (rc 2)."""


class Transport(Exception):
    """Transport / HTTP / malformed-response failure (rc 1)."""


# ----------------------------------------------------------------------------------------------------------- helpers
def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def portable(p) -> str:
    """$HOME-form path for anything persisted (public repo: no absolute home paths)."""
    s, home = str(p), os.path.expanduser("~")
    return "$HOME" + s[len(home):] if home and home != "/" and (s == home or s.startswith(home + os.sep)) else s


def scrub(v):
    home = os.path.expanduser("~")
    if isinstance(v, str):
        return v.replace(home, "$HOME") if home and home != "/" else v
    if isinstance(v, list):
        return [scrub(x) for x in v]
    if isinstance(v, dict):
        return {k: scrub(x) for k, x in v.items()}
    return v


def git(args, cwd, *, check=True) -> str:
    r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        raise Refused(f"git {' '.join(args)} in {portable(cwd)} failed (rc {r.returncode}): {r.stderr.strip()[:200]}")
    return r.stdout


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def say(msg: str) -> None:
    print(f"{now()} {msg}", flush=True)


def atomic_write(path: Path, doc) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------------------------------ freeze
def corpus_text(root: Path, commit: str) -> tuple[str, dict]:
    """Every `*.py` blob of `commit` (not the working tree: the corpus is fixed by commit), in the path order and with the
    file headers `m72_13_served_smoke.code_prompt` uses."""
    full = git(["rev-parse", "--verify", f"{commit}^{{commit}}"], root).strip()
    names = [n for n in git(["ls-tree", "-r", "--name-only", "-z", full], root).split("\0") if n.endswith(".py")]
    names.sort(key=lambda n: tuple(n.split("/")))
    if not names:
        raise Refused(f"corpus commit {full} has no *.py files under {portable(root)}")
    proc = subprocess.run(["git", "cat-file", "--batch"], cwd=str(root), input="".join(f"{full}:{n}\n" for n in names).encode(),
                          capture_output=True, timeout=600)
    if proc.returncode != 0:
        raise Refused(f"git cat-file --batch failed: {proc.stderr.decode(errors='replace')[:200]}")
    out, buf, pos = [], proc.stdout, 0
    for n in names:
        nl = buf.index(b"\n", pos)
        header = buf[pos:nl].split()
        if len(header) != 3 or header[1] != b"blob":
            raise Refused(f"corpus blob {n}: unexpected cat-file header {header!r}")
        size = int(header[2])
        data = buf[nl + 1: nl + 1 + size]
        pos = nl + 1 + size + 1
        out.append(f"\n# ==== {n.rsplit('/', 1)[-1]} ====\n" + data.decode("utf-8", errors="replace"))
    text = "".join(out)
    return text, {"commit": full, "files": len(names), "chars": len(text), "sha256": sha256_bytes(text.encode("utf-8"))}


def code_prompt(text: str, n_chars: int, seed: int) -> str:
    import random
    if len(text) <= n_chars + 1:
        raise Refused(f"corpus ({len(text)} chars) is shorter than a {n_chars}-char prompt")
    off = random.Random(seed).randint(0, len(text) - n_chars - 1)
    return "Here is some code:\n\n" + text[off: off + n_chars] + "\n\nExplain what this code does and identify any bugs."


def body(messages, *, stream=False, tools=None, max_tokens=MAX_TOKENS) -> dict:
    b = {"model": MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": 0.0, "seed": 0, "stream": stream}
    if stream:
        b["stream_options"] = {"include_usage": True}
    if tools:
        b["tools"] = tools
    return b


def prompt_kind(pid: str) -> str:
    return "A1" if pid.lower().startswith("a1") else "A7" if pid.lower().startswith("a7") else "prompt"


def request_id(r: dict) -> str:
    return f"{r['phase']}/{r['fixture']}/{r['role']}/t{r['turn']}"


def roster_layout(prompt_ids: list, n_seeds: int) -> list:
    """The pre-registered roster in send order, without bodies: every registered prompt id (first + repeat), `n_seeds`
    A5 cases per length (first + repeat), the max2 interleaved sessions (twice), each phase opened by its warm-up."""
    rows = []

    def add(phase, fixture, kind, role, turn, session, stream=False, idle=0):
        rows.append(dict(phase=phase, fixture=fixture, kind=kind, role=role, turn=turn, session=session, stream=stream,
                         idle_before_s=idle))
    add("max1", "warmup", "warmup", "warmup", 1, "s34-warmup-max1")
    for pid in prompt_ids:
        for role in ("first", "repeat"):
            add("max1", pid, prompt_kind(pid), role, 1, f"s34-{pid}-{role}")
    for n in A5_LENGTHS:
        for seed in range(n_seeds):
            fid = f"a5-code-{n}-{seed}"
            for role in ("first", "repeat"):
                add("max1", fid, "A5", role, 1, f"s34-{fid}-{role}")
    add("max2", "warmup", "warmup", "warmup", 1, "s34-warmup-max2")
    for role in ("first", "repeat"):
        sa, sb = f"s34-continuation-{role}", f"s34-tool-{role}"
        add("max2", "session-continuation", "session", role, 1, sa)
        add("max2", "session-tool", "tool", role, 1, sb, stream=True)
        add("max2", "session-continuation", "session", role, 2, sa, idle=IDLE_BEFORE_CONTINUATION_S)
        add("max2", "session-tool", "tool", role, 2, sb, stream=True)
    return rows


def roster_problems(doc: dict) -> list:
    """The frozen roster is EXACTLY the pre-registered layout for the registered prompt ids and `PROMPTS_PER_LENGTH`
    A5 cases per length: same ids, order, phase, kind, role, turn, session, stream flag, idle gap; nothing extra."""
    params = doc.get("params") or {}
    n, pids = params.get("prompts_per_length"), doc.get("prompt_ids")
    problems = []
    if n != PROMPTS_PER_LENGTH:
        problems.append(f"prompts_per_length {n!r}: {PROMPTS_PER_LENGTH} A5 cases per length are pre-registered")
    if not (isinstance(pids, list) and pids and all(isinstance(x, str) and x for x in pids)) or len(set(pids)) != len(pids):
        problems.append(f"registered prompt ids missing, empty or duplicated: {pids!r}")
    if problems:
        return problems
    want = roster_layout(pids, n)
    reqs = doc.get("requests") or []
    if [r.get("order") for r in reqs] != list(range(len(reqs))):
        problems.append("request order is not 0..n-1 in file order")
    got_ids, want_ids = [r.get("id") for r in reqs], [request_id(w) for w in want]
    missing = [i for i in want_ids if i not in set(got_ids)]
    extra = [i for i in got_ids if i not in set(want_ids)]
    if missing:
        problems.append(f"roster lacks registered requests {missing[:6]}")
    if extra:
        problems.append(f"roster holds unregistered requests {extra[:6]}")
    if not missing and not extra:
        if got_ids != want_ids:
            problems.append("roster order differs from the registered send order")
        for r, w in zip(reqs, want):
            bad = [k for k in ("phase", "fixture", "kind", "role", "turn", "stream", "idle_before_s") if r.get(k) != w[k]]
            if r.get("headers") != {SESSION_HEADER: w["session"]}:
                bad.append("session")
            b = (doc.get("bodies") or {}).get(r.get("body_sha256")) or {}
            if b.get("stream") is not w["stream"]:
                bad.append("body stream flag")
            if bad:
                problems.append(f"{r.get('id')}: {bad} differ from the registered layout")
    return problems


def build_roster(prompts: list, text: str, n_seeds: int) -> list:
    """The registered layout (`roster_layout`) with every request body, in send order."""
    say_ok = body([{"role": "user", "content": "Say OK."}], max_tokens=32)
    bodies = {("warmup", 1): say_ok}
    for p in prompts:
        bodies[(p["id"], 1)] = body([{"role": "user", "content": p["text"]}])
    for i, n in enumerate(A5_LENGTHS):
        for seed in range(n_seeds):
            bodies[(f"a5-code-{n}-{seed}", 1)] = body([{"role": "user", "content": code_prompt(text, n, A5_SEED_BASE + 10 * i + seed)}])
    s1 = [{"role": "system", "content": "You are a careful senior engineer."},
          {"role": "user", "content": code_prompt(text, SESSION_CODE_CHARS, SESSION_CODE_SEED)}]
    s1_t2 = s1 + [{"role": "assistant", "content": "I have read the code above and explained what it does."},
                  {"role": "user", "content": "Now name the three most important functions or classes in that code and "
                                              "say in one sentence each what they do."}]
    s2 = [{"role": "user", "content": "What's the weather in Paris right now? Use the tool."}]
    s2_t2 = s2 + [{"role": "assistant", "content": None, "tool_calls": [
                      {"id": TOOL_CALL_ID, "type": "function",
                       "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})}}]},
                  {"role": "tool", "tool_call_id": TOOL_CALL_ID, "name": "get_weather",
                   "content": json.dumps({"city": "Paris", "temp_c": 18, "condition": "cloudy"})}]
    bodies.update({("session-continuation", 1): body(s1), ("session-continuation", 2): body(s1_t2),
                   ("session-tool", 1): body(s2, stream=True, tools=TOOLS), ("session-tool", 2): body(s2_t2, stream=True, tools=TOOLS)})
    return [dict(r, body=bodies[(r["fixture"], r["turn"])]) for r in roster_layout([p["id"] for p in prompts], n_seeds)]


def cmd_freeze(a) -> int:
    out = Path(a.out)
    if out.exists():
        print(f"REFUSED: {out} exists (a frozen request set is never overwritten)", file=sys.stderr)
        return 2
    try:
        if a.prompts != PROMPTS_PER_LENGTH:
            raise Refused(f"--prompts {a.prompts}: exactly {PROMPTS_PER_LENGTH} A5 code prompts per length are pre-registered")
        pf = Path(a.prompts_file)
        prompts = json.loads(pf.read_text())
        if not isinstance(prompts, list) or not prompts or not all(isinstance(p, dict) and p.get("id") and p.get("text")
                                                                   for p in prompts):
            raise Refused("prompts file must be a non-empty JSON list of {id, text}")
        if len({p["id"] for p in prompts}) != len(prompts):
            raise Refused("prompts file has duplicate ids")
        text, corpus = corpus_text(Path(a.corpus_root), a.corpus_commit)
        rows = build_roster(prompts, text, a.prompts)
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    bodies, requests = {}, []
    for order, r in enumerate(rows):
        bsha = sha256_bytes(canon(r["body"]))
        bodies[bsha] = r["body"]
        entry = {"id": f"{r['phase']}/{r['fixture']}/{r['role']}/t{r['turn']}", "order": order, "phase": r["phase"],
                 "fixture": r["fixture"], "kind": r["kind"], "role": r["role"], "turn": r["turn"],
                 "headers": {SESSION_HEADER: r["session"]}, "stream": r["body"]["stream"],
                 "idle_before_s": r["idle_before_s"], "body_sha256": bsha}
        entry["request_sha256"] = sha256_bytes(canon(entry))
        requests.append(entry)
    doc = {"schema": SCHEMA_REQUESTS, "model": MODEL, "created": now(), "router": ROUTER,
           "phases": {k: {"session_max": v} for k, v in PHASES.items()},
           "params": {"max_tokens": MAX_TOKENS, "temperature": 0.0, "seed": 0, "prompts_per_length": a.prompts,
                      "a5_lengths": list(A5_LENGTHS), "a5_seed_base": A5_SEED_BASE,
                      "idle_before_continuation_s": IDLE_BEFORE_CONTINUATION_S, "session_header": SESSION_HEADER},
           "prompts_file": {"path": portable(pf.resolve()), "sha256": sha256_file(pf)},
           "prompt_ids": [p["id"] for p in prompts],
           "corpus": {"root": portable(Path(a.corpus_root).resolve()), **corpus},
           "requests": requests, "roster_sha256": sha256_bytes(canon([r["request_sha256"] for r in requests])),
           "bodies": bodies}
    bad = roster_problems(doc)
    if bad:
        print(f"REFUSED: the built roster is not the registered layout: {bad[:5]}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x") as f:      # exclusive create: a concurrent writer cannot be overwritten either
        f.write(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"out": str(out), "requests": len(requests), "roster_sha256": doc["roster_sha256"],
                      "corpus_commit": corpus["commit"]}))
    return 0


def load_requests(path) -> tuple[dict, str]:
    """The frozen set, re-verified: every body hashes to its key, every entry to its request_sha256, the roster to its sha."""
    return load_frozen(path, SCHEMA_REQUESTS)


def load_frozen(path, schema: str) -> tuple[dict, str]:
    """`load_requests` for any frozen request file of `schema` (S34 requests, S35 capacity)."""
    raw = Path(path).read_bytes()
    doc = json.loads(raw)
    if doc.get("schema") != schema:
        raise Refused(f"{path}: schema {doc.get('schema')!r} is not {schema!r}")
    reqs = doc.get("requests") or []
    if not reqs:
        raise Refused(f"{path}: empty request set")
    for k, b in (doc.get("bodies") or {}).items():
        if sha256_bytes(canon(b)) != k:
            raise Refused(f"{path}: body {k[:12]} does not hash to its key")
    for r in reqs:
        e = {k: v for k, v in r.items() if k != "request_sha256"}
        if sha256_bytes(canon(e)) != r.get("request_sha256"):
            raise Refused(f"{path}: request {r.get('id')} does not hash to its request_sha256")
        if r["body_sha256"] not in doc["bodies"]:
            raise Refused(f"{path}: request {r['id']} names a missing body")
    if sha256_bytes(canon([r["request_sha256"] for r in reqs])) != doc.get("roster_sha256"):
        raise Refused(f"{path}: roster_sha256 mismatch")
    if len({r["id"] for r in reqs}) != len(reqs):
        raise Refused(f"{path}: duplicate request ids")
    return doc, sha256_bytes(raw)


# ------------------------------------------------------------------------------------------------------------ HTTP
def http_get_status(url, timeout=30) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return 0


def post_raw(path, b, headers, timeout):
    req = urllib.request.Request(ROUTER + path, data=json.dumps(b).encode(), method="POST",
                                 headers={"content-type": "application/json", **headers})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise Transport(f"HTTP {e.code} on {path}: {e.read()[:300]!r}") from e
    except (urllib.error.URLError, OSError) as e:
        raise Transport(f"{type(e).__name__} on {path}: {e}") from e


def token_ids_of(choice: dict, top: dict):
    for where, holder in (("choices[0].token_ids", choice), ("choices[0].message.token_ids", choice.get("message") or {}),
                          ("token_ids", top), ("choices[0].completion_token_ids", choice)):
        v = holder.get("token_ids") if where != "choices[0].completion_token_ids" else holder.get("completion_token_ids")
        if isinstance(v, list):
            return v, where
    return None, None


def tool_calls_text(calls: list) -> str:
    """Tool calls as compared: name + arguments only (call ids are server-generated per request)."""
    return json.dumps([{"name": (c.get("function") or {}).get("name"), "arguments": (c.get("function") or {}).get("arguments")}
                       for c in calls], ensure_ascii=False)


def send(entry: dict, b: dict, timeout: float, *, capture_ids: bool = False) -> dict:
    t0 = time.perf_counter()
    resp = post_raw("/v1/chat/completions", b, entry["headers"], timeout)
    try:
        if not entry["stream"]:
            r = json.loads(resp.read())
            ch = (r.get("choices") or [None])[0]
            if not isinstance(ch, dict) or not isinstance(ch.get("message"), dict):
                raise Transport(f"{entry['id']}: response without choices[0].message")
            msg = ch["message"]
            role = msg.get("role")
            reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
            content = msg.get("content") or ""
            calls = msg.get("tool_calls") or []
            finish, usage, timings = ch.get("finish_reason"), r.get("usage") or {}, r.get("timings") or {}
            ids, ids_src = token_ids_of(ch, r)
            first_byte = None
            resp_ids = [r["id"]] if isinstance(r.get("id"), str) else []
        else:
            reasoning, content, slots, finish, usage, timings, role = "", "", {}, None, {}, {}, None
            ids, ids_src, first_byte, done = None, None, None, False
            resp_ids = []
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done = True
                    break
                if first_byte is None:
                    first_byte = round(time.perf_counter() - t0, 3)
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise Transport(f"{entry['id']}: stream error {str(chunk['error'])[:300]}")
                if isinstance(chunk.get("id"), str) and chunk["id"] not in resp_ids:
                    resp_ids.append(chunk["id"])
                usage = chunk.get("usage") or usage
                timings = chunk.get("timings") or timings
                for c in chunk.get("choices") or []:
                    d = c.get("delta") or {}
                    role = d.get("role") or role
                    reasoning += d.get("reasoning") or d.get("reasoning_content") or ""
                    content += d.get("content") or ""
                    for tc in d.get("tool_calls") or []:
                        s = slots.setdefault(tc.get("index", 0), {"id": None, "type": "function",
                                                                  "function": {"name": "", "arguments": ""}})
                        s["id"] = tc.get("id") or s["id"]
                        fn = tc.get("function") or {}
                        s["function"]["name"] += fn.get("name") or ""
                        s["function"]["arguments"] += fn.get("arguments") or ""
                    if isinstance(c.get("token_ids"), list):
                        ids = (ids or []) + c["token_ids"]
                        ids_src = "stream choices[].token_ids"
                    finish = c.get("finish_reason") or finish
            calls = [slots[k] for k in sorted(slots)]
            if not done:      # the pinned stream protocol ends with `data: [DONE]`; EOF before it is a truncated stream
                raise Transport(f"{entry['id']}: stream ended without its terminal [DONE]")
            if not isinstance(usage.get("completion_tokens"), int):
                raise Transport(f"{entry['id']}: stream carried no final usage.completion_tokens")
    except Transport:
        raise
    except (ValueError, OSError, KeyError, TypeError) as e:
        raise Transport(f"{entry['id']}: malformed / interrupted response: {type(e).__name__}: {e}") from e
    finally:
        resp.close()
    hdrs = getattr(resp, "headers", None)
    header_id = hdrs.get("X-Request-ID") if hdrs is not None and hasattr(hdrs, "get") else None
    wall = round(time.perf_counter() - t0, 3)
    ct = usage.get("completion_tokens")
    text = reasoning + SEP + content + SEP + (tool_calls_text(calls) if calls else "")
    raw_sha256 = {"text": sha256_bytes(text.encode("utf-8")), "reasoning": sha256_bytes(reasoning.encode("utf-8")),
                  "content": sha256_bytes(content.encode("utf-8")),
                  "tool_calls": sha256_bytes(tool_calls_text(calls).encode("utf-8"))}
    return {"text": text, "raw_sha256": raw_sha256, "role": role,
            "reasoning_chars": len(reasoning), "content_chars": len(content),
            "tool_calls": calls, "tool_call_ids": [c.get("id") for c in calls],
            "finish_reason": finish, "completion_tokens": ct if isinstance(ct, int) else None,
            "prompt_tokens": usage.get("prompt_tokens"),
            "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "usage": usage, "timings": timings,
            "draft": {k: timings.get(k) for k in ("draft_kind", "draft_rounds", "draft_n", "draft_n_accepted")},
            "token_ids": ids, "token_ids_source": ids_src,
            "wall_s": wall, "first_chunk_s": first_byte,
            # additive, opt-in (M87 stage 1 v0.2.6; existing callers' rows unchanged): the response's own id (the chat
            # API `id`; on a stream every chunk's, kept distinct), the X-Request-ID response header when the server sends
            # one, and the raw reply fields as captured
            **({"response_id": resp_ids[0] if len(resp_ids) == 1 else None, "response_ids": resp_ids,
                "request_id_header": header_id, "reasoning": reasoning, "content": content} if capture_ids else {})}


# --------------------------------------------------------------------------------------------------------- arm facts
def _prov():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bench import provenance  # noqa: E402  lazy: yaml / psutil only where the live checks run
    return provenance


def _reader():
    """The `m72_13_served_smoke` TQ4 route-counter reader (worker /health)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "spikes"))
    import m72_13_served_smoke  # noqa: E402
    return m72_13_served_smoke


def power_state() -> dict:
    out = {}
    for key, args in (("ac", ["pmset", "-g", "ac"]), ("batt", ["pmset", "-g", "batt"])):
        try:
            out[key] = subprocess.run(args, capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError) as e:
            out[key] = f"unavailable: {type(e).__name__}"
    w = re.search(r"Wattage\s*=\s*(\d+)\s*W", out["ac"])
    v = re.search(r"Voltage\s*=\s*(\d+)\s*mV", out["ac"])
    b = re.search(r"(\d+)%", out["batt"])
    return {"wattage_w": int(w.group(1)) if w else None, "voltage_mv": int(v.group(1)) if v else None,
            "battery_pct": int(b.group(1)) if b else None, "on_ac": "AC Power" in out["batt"]}


def arm_pins(wt: Path) -> dict:
    head = git(["rev-parse", "HEAD"], wt).strip()
    parents = git(["rev-list", "--parents", "-n", "1", head], wt).split()[1:]
    pins = {"head": head, "parents": parents, "submodules": {}}
    for sub in ("src/mlx-vlm", "src/mlx-serve"):
        gitlink = git(["rev-parse", f"HEAD:{sub}"], wt).strip()
        checked = git(["rev-parse", "HEAD"], wt / sub).strip()
        pins["submodules"][sub] = {"gitlink": gitlink, "checked_out": checked}
        if gitlink != checked:
            raise Refused(f"{sub} checked out at {checked[:12]} but the arm commit pins {gitlink[:12]} "
                          f"(git submodule update --force in the arm worktree)")
    dirty = git(["status", "--porcelain", "--untracked-files=no"], wt).strip()
    if dirty:
        raise Refused(f"arm worktree {portable(wt)} has tracked changes (an arm runs as it ships): {dirty[:200]}")
    return pins


def registry_entry(registry: Path) -> tuple[dict, dict]:
    import yaml
    doc = yaml.safe_load(registry.read_text())
    for e in doc.get("models") or []:
        if isinstance(e, dict) and e.get("name") == MODEL:
            return doc, e
    raise Refused(f"{portable(registry)} has no models entry {MODEL}")


def worker_facts(prov, doc: dict) -> dict:
    port = int(doc.get("mlx_port"))
    try:
        pids = prov._port_listener_pids(port)
    except OSError as e:
        raise Refused(f"worker listener on :{port} unobservable: {e}") from e
    if len(pids) != 1:
        raise Refused(f"expected exactly one worker listening on :{port}, found {pids}")
    argvs = prov._worker_argvs(doc)              # verifies mlx_vlm.server + descent from the router
    f = prov._process_facts(pids[0])
    if f.get("env") is None:
        raise Refused(f"worker pid {pids[0]} environment unreadable ({f.get('env_error')})")
    return {"pid": pids[0], "argv": argvs[0], "cwd": f.get("cwd"), "env": f["env"]}


def answer_problems(x: dict) -> list:
    """A valid assistant completion (fixtures and smoke alike): role assistant when stated, a finish reason, an integer
    completion-token count > 0, and some decoded text or a tool call."""
    p = []
    if x.get("role") not in (None, "assistant"):
        p.append(f"role {x.get('role')!r}")
    if not x.get("finish_reason"):
        p.append("no finish_reason")
    if not (isinstance(x.get("completion_tokens"), int) and x["completion_tokens"] > 0):
        p.append(f"completion_tokens {x.get('completion_tokens')!r}")
    if x.get("text") in (None, SEP + SEP):
        p.append("no decoded text or tool call")
    return p


def interpreter_of(argv: list, cwd) -> str:
    """The Python interpreter a process runs: argv[0] when it is python, else the `#!` line of its script."""
    def at(p):
        return p if os.path.isabs(p) else os.path.join(cwd or "/", p)
    if not argv:
        raise Refused("process argv empty")
    a0 = at(argv[0])
    if re.fullmatch(r"python[\d.]*", os.path.basename(a0)):
        return a0
    try:
        with open(a0, "rb") as f:
            first = f.readline(512).decode("utf-8", errors="replace").strip()
    except OSError as e:
        raise Refused(f"cannot read the interpreter of {portable(a0)}: {type(e).__name__}") from e
    parts = first[2:].split() if first.startswith("#!") else []
    if not parts or os.path.basename(parts[0]) == "env":
        raise Refused(f"{portable(a0)}: no absolute interpreter in its #! line")
    return parts[0]


_ORIGINS = ("import importlib.util as u, json\n"
            "def o(m):\n"
            "    try:\n        s = u.find_spec(m)\n    except Exception:\n        return None\n"
            "    if s is None:\n        return None\n"
            "    return s.origin or next(iter(s.submodule_search_locations or []), None)\n"
            "print(json.dumps({m: o(m) for m in ('mlx_vlm', 'mlx_serve')}))\n")


def import_origins(argv: list, env: dict, cwd) -> dict:
    """{module: file} for mlx_vlm / mlx_serve as the process resolves them: its own interpreter, environment and cwd
    (`find_spec` only; nothing is imported, no value is printed but the two paths)."""
    exe = interpreter_of(argv, cwd)
    try:
        r = subprocess.run([exe, "-c", _ORIGINS], env=dict(env), cwd=cwd or "/", capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"cannot resolve the fork packages with {portable(exe)}: {type(e).__name__}") from e
    if r.returncode != 0:
        raise Refused(f"resolving the fork packages with {portable(exe)} failed (rc {r.returncode})")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as e:
        raise Refused(f"unreadable package resolution from {portable(exe)}") from e


def import_problems(who: str, origins: dict, wt: Path, required: tuple) -> list:
    """Each resolved fork package lies inside the arm's own pinned checkout (`src/mlx-vlm`, `src/mlx-serve`)."""
    p = []
    for mod, sub in (("mlx_vlm", "src/mlx-vlm"), ("mlx_serve", "src/mlx-serve")):
        o = origins.get(mod)
        if o is None:
            if mod in required:
                p.append(f"{who} cannot resolve {mod}")
            continue
        root = os.path.realpath(wt / sub)
        if not os.path.realpath(o).startswith(root + os.sep):
            p.append(f"{who} resolves {mod} at {portable(o)}, outside the arm's {sub}")
    return p


def v_route_problems(counts: dict) -> list:
    """M76 V route proof (`bench.p475_kv.ROUTE_RULES['V']`) on a phase's absolute worker counters: the V routes > 0, the
    X-only routes and every `fallback:*` == 0."""
    from bench.p475_kv import ROUTE_RULES   # noqa: E402  lazy
    pos, zero = ROUTE_RULES["V"]
    p = [f"route counter {k}={counts.get(k, 0)} (V needs > 0)" for k in pos if not (counts.get(k) or 0) > 0]
    p += [f"route counter {k}={counts.get(k)} (V needs 0)" for k in zero if (counts.get(k) or 0) != 0]
    p += [f"route counter {k}={v} (fallback)" for k, v in sorted(counts.items()) if k.startswith("fallback:") and v]
    return p


def log_events(win: str, window: str) -> list:
    """Shrink / restore lines of a worker-log window, in log order, with their session: the line's own `session=`, else
    the session of the next `Request completed` line (mlx-vlm logs a request's cache lines before its completion line);
    None when the window ends first. `group` is the retire a line belongs to: the lines attributed through the same
    following `Request completed` line (the fork logs one shrink line per cache layer per retire)."""
    out, pending, k = [], [], 0
    for ln in win.splitlines():
        sid = SESSION_RE.search(ln)
        if "Request completed" in ln:
            for ev in pending:
                ev["session"] = sid.group(1) if sid else None
            pending = []
            k += 1
            continue
        kind = "shrink" if SHRINK_MARK in ln else "restore" if RESTORE_RE.search(ln) else None
        if kind:
            ev = {"kind": kind, "window": window, "group": f"{window}#{k}", "session": sid.group(1) if sid else None,
                  "line": ln[-300:]}
            if kind == "shrink":
                m = SHRINK_RE.search(ln)
                ev["shrink"] = ({"cls": m.group(1), "offset": int(m.group(2)), "reduced_mib": float(m.group(3)),
                                 "a_mib": float(m.group(4)), "b_mib": float(m.group(5))} if m else None)
            out.append(ev)
            if not sid:
                pending.append(ev)
    return out


def retire_groups(events: list) -> list:
    """Shrink events grouped by retire, in log order: [(group, [events])]."""
    groups = {}
    for e in events:
        groups.setdefault(e.get("group") or e["window"], []).append(e)
    return list(groups.items())


def _as_refused(prov, fn, **kw) -> dict:
    """Any provenance refusal or unobservable fact is a refusal."""
    try:
        return fn(prov, **kw)
    except prov.ServedConfigError as err:
        raise Refused(str(err)) from err
    except (OSError, ValueError) as err:
        raise Refused(f"arm check could not read a fact: {type(err).__name__}: {err}") from err


def check_router(prov, **kw) -> dict:
    """Router-side arm checks (no request needed; run BEFORE the warm-up): :8000 owner + config path / sha256 (M50), the
    router environment (session max, APC variables by the prefix rule), its cwd."""
    return _as_refused(prov, _check_router, **kw)


def check_arm(prov, reader, **kw) -> dict:
    """The spec's arm checks, read from facts: the router checks, then the worker's cmdline and environ, the runtime slice
    (C35 resolution: the worker wins and must equal the registry), the TQ4 reader, `/health`."""
    return _as_refused(prov, _check_arm, reader=reader, **kw)


def _check_router(prov, *, registry: Path, wt: Path, phase: str, entry_block=None) -> dict:
    registry_entry(registry)
    os.environ["MLX_SERVE_CONFIG"] = str(registry)  # bench.paths.registry_path() -> the arm registry (the M50 comparison)
    blk = (prov.assert_served_config_unchanged(entry_block, ROUTER) if entry_block
           else prov.assert_served_config(ROUTER))
    if blk["config_sha256"] != sha256_file(registry):
        raise Refused("served config sha256 differs from the arm registry file")
    owner = prov.router_owner(ROUTER_PORT)
    renv = owner.get("env")
    if renv is None:
        raise Refused("router environment unreadable")
    problems = []
    if os.path.realpath(owner.get("cwd") or "") != os.path.realpath(wt):
        problems.append(f"router cwd {portable(owner.get('cwd'))} is not the arm worktree")
    if renv.get("MLX_VLM_CACHE_SESSION_MAX") != str(PHASES[phase]):
        problems.append(f"router MLX_VLM_CACHE_SESSION_MAX={renv.get('MLX_VLM_CACHE_SESSION_MAX')!r}, phase {phase} "
                        f"needs {PHASES[phase]}")
    for k in apc_vars(renv):
        problems.append(f"router environment carries {k} (APC variables must be absent)")
    if "PYTHONPATH" in renv:
        problems.append("router environment carries PYTHONPATH (the arm's forks must come from its own checkout)")
    if problems:
        raise Refused("; ".join(problems))
    origins = import_origins(owner.get("argv") or [], renv, owner.get("cwd"))
    problems += import_problems("router", origins, wt, required=("mlx_serve",))
    if problems:
        raise Refused("; ".join(problems))
    return {"block": blk, "owner_cwd": owner.get("cwd"), "renv": renv, "imports": {k: portable(v) if v else None
                                                                                for k, v in origins.items()}}


def _check_arm(prov, *, reader, registry: Path, wt: Path, phase: str, worker_log: Path, entry_block=None,
               worker_entry=None, explicit_shrink=False) -> dict:
    rt = _check_router(prov, registry=registry, wt=wt, phase=phase, entry_block=entry_block)
    blk, renv = rt["block"], rt["renv"]
    doc, e = registry_entry(registry)
    problems = []
    w = worker_facts(prov, doc)
    for k in apc_vars(w["env"]):
        problems.append(f"worker environment carries {k} (APC variables must be absent)")
    if "PYTHONPATH" in w["env"]:
        problems.append("worker environment carries PYTHONPATH (the arm's forks must come from its own checkout)")
    wmax = w["env"].get("MLX_VLM_CACHE_SESSION_MAX")      # the limit the worker itself runs with
    if wmax != str(PHASES[phase]):
        problems.append(f"worker MLX_VLM_CACHE_SESSION_MAX={wmax!r}, phase {phase} needs {PHASES[phase]}")
    wlog = w["env"].get("MLX_VLM_LOG_FILE")
    wlog_path = os.path.realpath(os.path.join(w["cwd"] or "/", wlog)) if wlog else None
    if wlog_path != os.path.realpath(worker_log):
        problems.append(f"worker MLX_VLM_LOG_FILE {portable(wlog) if wlog else None!r} is not this phase's log "
                        f"{portable(worker_log)}")
    if (w["env"].get("MLX_VLM_LOG_LEVEL") or "").upper() not in LOG_LEVEL_OK:
        problems.append(f"worker MLX_VLM_LOG_LEVEL={w['env'].get('MLX_VLM_LOG_LEVEL')!r} (INFO needed for the cache lines)")
    worigins = {}
    if not problems:
        worigins = import_origins(w["argv"], w["env"], w["cwd"])
        problems += import_problems("worker", worigins, wt, required=("mlx_vlm",))
    argv = w["argv"]
    if prov._flag_value(argv, "--model") != e.get("hf_path"):
        problems.append(f"worker --model {prov._flag_value(argv, '--model')!r} != registry hf_path {e.get('hf_path')!r}")
    if (prov._flag_value(argv, "--draft-kind") or "off") != (e.get("draft_kind") or "off"):
        problems.append(f"worker --draft-kind {prov._flag_value(argv, '--draft-kind')!r} != registry {e.get('draft_kind')!r}")
    shrink = prov._flag_value(argv, "--cache-session-shrink")
    want_shrink = "on" if e.get("cache_session_shrink") else "off"
    if (shrink or "off") != want_shrink:
        problems.append(f"worker --cache-session-shrink {shrink!r} != registry {want_shrink!r}")
    if explicit_shrink and shrink not in ("on", "off"):      # S35-P2: an omitted flag takes the fork's env default
        problems.append(f"worker argv carries no explicit --cache-session-shrink on|off (got {shrink!r}; the fork's CLI "
                        f"default would come from MLX_VLM_SESSION_SHRINK_ON_RETIRE)")
    state = prov.assert_serving_state(MODEL, str(registry))       # attention_policy / lazy / scan / tq4, worker wins
    runtime = prov._runtime_block(None, model=MODEL, registry_path=str(registry))
    for k in ("attention_policy", "lazy_prompt_embeddings", "mtp_verify_scan", "tq4_attention"):
        if state.get(k + "_source") != "worker":
            problems.append(f"{k} not resolved from the worker (source {state.get(k + '_source')!r})")
    if runtime.get("draft_source") != "registry+worker":
        problems.append(f"draft_kind not confirmed at the worker (source {runtime.get('draft_source')!r})")
    for k, v in STRUCTURAL.items():
        if state.get(k) != v:
            problems.append(f"served {k}={state.get(k)!r}, V ships {v!r}")
    runtime["cache_session_shrink"] = shrink or "off"           # the worker flag, already checked against the registry
    if runtime.get("apc_enabled") != "0":
        problems.append(f"runtime apc_enabled={runtime.get('apc_enabled')!r} ({runtime.get('apc_source')})")
    if worker_entry is not None:
        if w["pid"] != worker_entry["pid"]:
            problems.append(f"worker pid changed {worker_entry['pid']} -> {w['pid']} (a reload during the phase)")
        if w["argv"] != worker_entry["argv_raw"]:
            problems.append("worker argv changed during the phase")
    counts, mode = reader.worker_counts()
    if mode != STRUCTURAL["tq4_attention"] or not isinstance(counts, dict):
        problems.append(f"worker /health tq4_attention mode {mode!r} / route_counts {type(counts).__name__}")
    health = http_get_status(ROUTER + "/health")
    if health != 200:
        problems.append(f"router /health {health}")
    if problems:
        raise Refused("; ".join(problems))
    return {"router": scrub(blk), "router_cwd": portable(rt["owner_cwd"]),
            "router_env": {"MLX_VLM_CACHE_SESSION_MAX": renv.get("MLX_VLM_CACHE_SESSION_MAX"),
                           "apc_vars_present": apc_vars(renv)},
            "worker": {"pid": w["pid"], "argv": scrub(argv), "argv_raw": argv, "cwd": portable(w["cwd"]),
                       "env": {"MLX_VLM_CACHE_SESSION_MAX": wmax, "MLX_VLM_LOG_FILE": portable(wlog_path),
                               "MLX_VLM_LOG_LEVEL": w["env"].get("MLX_VLM_LOG_LEVEL"),
                               "apc_vars_present": apc_vars(w["env"])}},
            "imports": {"router": rt["imports"], "worker": {k: portable(v) if v else None for k, v in worigins.items()}},
            "serving_state": state, "runtime_slice": {k: runtime.get(k) for k in RUNTIME_SLICE_KEYS},
            "runtime_block": scrub(runtime), "tq4_mode": mode, "tq4_route_counts": counts, "router_health": health,
            "power": power_state(), "at": now()}


def counts_or_transport(reader) -> dict:
    try:
        return reader.worker_counts()[0]
    except (OSError, ValueError) as e:
        raise Transport(f"worker /health unreadable mid-phase: {type(e).__name__}: {e}") from e


def default_private_dir(record: str = "carry-over-s34") -> Path:
    wd = os.environ.get("STACK_WORKDIR")
    tmp_name = "s34-carry-over" if record == "carry-over-s34" else record
    base = Path(wd) / "m76" / record if wd else Path(os.environ.get("TMPDIR", "/tmp")) / tmp_name
    return base / "private"


def log_size(p: Path | None) -> int | None:
    try:
        return p.stat().st_size if p else None
    except OSError:
        return None


def log_window(p: Path | None, start, end) -> str:
    if p is None or start is None or end is None:
        return ""
    with open(p, "rb") as f:
        f.seek(start)
        return f.read(max(0, end - start)).decode("utf-8", errors="replace")


def shrink_off_scan(p: Path | None, reqs: list) -> tuple[list, list]:
    """S35-P2, shrink OFF: (problems, shrink lines) over the phase's COMPLETE worker log. A "no shrink line" finding counts
    only when the log is readable and holds a `Request completed` line with the request's session for every request of
    the phase (per session: at least as many completion lines as requests); otherwise `problems` names the gap."""
    try:
        text = Path(p).read_bytes().decode("utf-8", errors="replace") if p else None
    except OSError as e:
        text, err = None, f"{type(e).__name__}"
    else:
        err = "no path"
    if text is None:
        return [f"worker log {portable(p) if p else None} unreadable ({err}): the absence of shrink lines is unobservable"], []
    done: dict = {}
    for ln in text.splitlines():
        if "Request completed" in ln:
            m = SESSION_RE.search(ln[ln.index("Request completed"):])
            if m:
                done[m.group(1)] = done.get(m.group(1), 0) + 1
    want: dict = {}
    for r in reqs:
        sid = (r.get("headers") or {}).get(SESSION_HEADER)
        want[sid] = want.get(sid, 0) + 1
    gaps = [f"{sid} ({done.get(sid, 0)}/{n})" for sid, n in want.items() if done.get(sid, 0) < n]
    problems = ([f"worker log {portable(p)} lacks a `Request completed` line for request(s) of session(s) {gaps[:6]}: "
                 f"the log does not cover the phase, the absence of shrink lines is unobservable"] if gaps else [])
    return problems, [ln[-300:] for ln in text.splitlines() if SHRINK_MARK in ln and not STARTUP_BANNER_RE.search(ln)]


class Watch(threading.Thread):
    """AGENTS run daemon equivalent: every five minutes, progress, mean-based ETA, errors, finish / token distribution,
    power state."""

    def __init__(self, total: int, label: str):
        super().__init__(daemon=True)
        self.total, self.label, self.rows, self.errors = total, label, [], 0
        self.t0, self.stop = time.time(), threading.Event()

    def run(self):
        while not self.stop.wait(WATCH_EVERY_S):
            done = len(self.rows)
            el = time.time() - self.t0
            eta = (el / done) * (self.total - done) if done else None
            fin = {}
            for r in self.rows:
                fin[r.get("finish_reason")] = fin.get(r.get("finish_reason"), 0) + 1
            toks = [r["completion_tokens"] for r in self.rows if isinstance(r.get("completion_tokens"), int)]
            say(f"[watch {self.label}] {done}/{self.total} elapsed {el / 60:.1f} min eta(mean) "
                f"{'-' if eta is None else f'{eta / 60:.1f} min'} errors {self.errors} finish {fin} "
                f"tokens mean {sum(toks) / len(toks) if toks else 0:.0f} max {max(toks) if toks else 0} power {power_state()}")


def _tool_replay_call(doc: dict, phase_reqs: list, role: str) -> dict:
    """The fixed tool call of the replay turn (the frozen t2 body's assistant message): {name, arguments}."""
    t2 = next(r for r in phase_reqs if r["id"] == f"max2/session-tool/{role}/t2")
    msg = next(m for m in doc["bodies"][t2["body_sha256"]]["messages"] if m.get("role") == "assistant" and m.get("tool_calls"))
    fn = msg["tool_calls"][0]["function"]
    return {"name": fn["name"], "arguments": json.loads(fn["arguments"])}


def reuse_problems(label: str, t1: dict, t2: dict, min_frac: float) -> list:
    """S35-P2: turn 2 reuses its session — cached_tokens >= `min_frac` of turn 1's served prompt_tokens."""
    pt, ct = t1.get("prompt_tokens"), t2.get("cached_tokens")
    if not (isinstance(pt, int) and not isinstance(pt, bool) and pt > 0):
        return [f"{label}: turn 1 prompt_tokens {pt!r} (session reuse unmeasurable)"]
    if not (isinstance(ct, int) and not isinstance(ct, bool) and ct >= min_frac * pt):
        return [f"{label}: turn 2 cached_tokens {ct!r} < {min_frac:.0%} of turn 1 prompt_tokens {pt} (session not reused)"]
    return []


def tool_turn_problems(doc: dict, reqs: list, by_id: dict, role: str) -> list:
    """The tool turn: its first call is the fixed replay's call, and the replay yields an assistant answer."""
    problems = []
    tool1, tool2 = by_id[f"max2/session-tool/{role}/t1"], by_id[f"max2/session-tool/{role}/t2"]
    want = _tool_replay_call(doc, reqs, role)
    calls = tool1["tool_calls"] or []
    got = None
    if calls:
        fn = calls[0].get("function") or {}
        try:
            got = {"name": fn.get("name"), "arguments": json.loads(fn.get("arguments") or "null")}
        except ValueError:
            got = {"name": fn.get("name"), "arguments": fn.get("arguments")}
    if tool1["finish_reason"] != "tool_calls" or got != want:
        problems.append(f"tool {role}: the streamed turn's first call {got!r} (finish {tool1['finish_reason']!r}) is not "
                        f"the fixed replay's {want!r}")
    if tool2["finish_reason"] != "stop" or not tool2["content_chars"] or tool2["tool_calls"]:
        problems.append(f"tool {role}: the replay gave no assistant answer (finish {tool2['finish_reason']!r}, "
                        f"content chars {tool2['content_chars']}, tool calls {len(tool2['tool_calls'] or [])})")
    return problems


def max2_problems_off(doc: dict, reqs: list, by_id: dict) -> list:
    """S35-P2, shrink OFF arm: the continuation's turn 2 reuses its session (>= 99 %); the tool-turn checks unchanged. The
    absence of every shrink line is checked on the phase's complete worker log by `run`; no restore floor exists."""
    problems = []
    for role in ("first", "repeat"):
        t1, t2 = by_id[f"max2/session-continuation/{role}/t1"], by_id[f"max2/session-continuation/{role}/t2"]
        problems += reuse_problems(f"continuation {role}", t1, t2, REUSE_MIN_FRAC)
        problems += tool_turn_problems(doc, reqs, by_id, role)
    return problems


def max2_problems(doc: dict, reqs: list, by_id: dict, floors: dict | None = None, *, reuse_min: float | None = None,
                  ref_lines: dict | None = None) -> list:
    """Session reuse after a shrink attributed to the continuation session (cached_tokens > 0 on turn 2; turn 2's output
    identity is `compare`'s); the restore's size from the shrink log (the forks log no restore line, the floor is re-applied
    on write): the continuation retires twice (two groups of per-layer shrink lines), once before its turn 2 and once from
    turn 2 on, and the second group's per-layer A list (the owned buffers after the restore) and its sum equal the first's
    (the full floor) — both groups go into `floors[role]`; and the
    tool turn: its first call is the fixed replay's call, and the replay yields an assistant answer.
    S35-P2 (shrink ON arm): `reuse_min` replaces `> 0` by cached_tokens >= reuse_min x turn 1 prompt_tokens, and
    `ref_lines[role]` (S34's per-group line counts) must equal each retire group's line count."""
    problems = []
    for role in ("first", "repeat"):
        sa = f"s34-continuation-{role}"
        t1, t2 = by_id[f"max2/session-continuation/{role}/t1"], by_id[f"max2/session-continuation/{role}/t2"]
        tool1 = by_id[f"max2/session-tool/{role}/t1"]
        if reuse_min is not None:
            problems += reuse_problems(f"continuation {role}", t1, t2, reuse_min)
        elif not (t2["cached_tokens"] or 0) > 0:
            problems.append(f"continuation {role}: no session reuse (cached_tokens {t2['cached_tokens']!r})")
        before_t2 = {t1["id"], tool1["id"]}
        tool2 = by_id[f"max2/session-tool/{role}/t2"]
        shr = [e for x in (t1, tool1, t2, tool2) for e in x["log"]["events"] if e["session"] == sa and e["kind"] == "shrink"]
        if not any(e["window"] in before_t2 for e in shr):
            problems.append(f"continuation {role}: no shrink line attributed to session {sa} before its turn 2")
        bad = [e["line"] for e in shr if not e.get("shrink")]
        groups = retire_groups(shr)
        if bad:
            problems.append(f"continuation {role}: shrink line(s) of session {sa} not in the fork's format "
                            f"(`… (A -> B MiB)`): {bad[:2]}")
        elif len(groups) != 2 or not all(g for _, g in groups):
            problems.append(f"continuation {role}: {len(groups)} retire group(s) of shrink-on-retire lines attributed to "
                            f"session {sa} (sizes {[len(g) for _, g in groups]}), the continuation retires twice (need 2, "
                            f"each non-empty)")
        else:
            (k1, g1), (k2, g2) = groups
            l1, l2 = [e["shrink"]["a_mib"] for e in g1], [e["shrink"]["a_mib"] for e in g2]
            a1, a2 = sum(l1), sum(l2)
            w1, w2 = g1[0]["window"], g2[0]["window"]
            if floors is not None:
                floors[role] = {"a1_mib": a1, "a2_mib": a2, "a1_layers_mib": l1, "a2_layers_mib": l2,
                                "lines": [len(g1), len(g2)], "groups": [k1, k2], "windows": [w1, w2]}
            if w1 not in before_t2 or w2 in before_t2:
                problems.append(f"continuation {role}: the two retires are not one before turn 2 and one from turn 2 on "
                                f"(windows {w1}, {w2})")
            elif l2 != l1 or a2 != a1:
                problems.append(f"continuation {role}: the restore did not re-reserve the full floor on every layer (second "
                                f"retire's A {a2} MiB over {len(l2)} layer line(s) != first's {a1} MiB over {len(l1)})")
            if ref_lines is not None and [len(g1), len(g2)] != list(ref_lines.get(role) or []):
                problems.append(f"continuation {role}: retire groups hold {[len(g1), len(g2)]} per-layer shrink line(s), "
                                f"S34's record holds {ref_lines.get(role)!r} for this model")
        problems += tool_turn_problems(doc, reqs, by_id, role)
    return problems


# ------------------------------------------------------------------------------------------------ S35-P2 helpers
def pinned_problems(req_sha: str, pinned) -> None:
    """S35-P2 scope 2: both arms run S34's committed requests.json, its sha256 pinned by the caller (no re-freeze)."""
    if not pinned:
        raise Refused(f"--profile {PROFILE_S35} needs --requests-sha256 (the pinned sha256 of S34's requests.json)")
    if req_sha != pinned:
        raise Refused(f"requests file sha256 {req_sha} is not the pinned {pinned} (S34's exact fixtures only)")


def refuse_s34_record(path) -> None:
    """The S34 record directory and its files are never written by the S35 profile."""
    rp = Path(path).resolve()
    for anc in (rp, *rp.parents):
        if anc.parts[-len(S34_RECORD_PARTS):] == S34_RECORD_PARTS:
            raise Refused(f"{portable(rp)} lies in the S34 record directory (never written by S35)")


def registry_shrink(registry: Path) -> str:
    """The arm's own shrink fact: V's `cache_session_shrink`, set explicitly as a boolean ('on' / 'off')."""
    _, e = registry_entry(registry)
    v = e.get(CHANGED_KEY)
    if not isinstance(v, bool):
        raise Refused(f"{portable(registry)}: {MODEL} {CHANGED_KEY} is {v!r}; the S35 profile needs an explicit boolean "
                      f"(mlx-serve passes the worker flag only when the registry sets the key)")
    return "on" if v else "off"


def layer_lines_reference(path, req_sha: str) -> dict:
    """S34's per-retire-group line counts for this model (its max2 `restore_floor_mib[role].lines`), from an S34 arm record
    of the same request set: {path, sha256, lines: {role: [n1, n2]}}."""
    if not path:
        raise Refused("a shrink-ON arm under the S35 profile needs --layer-lines-from <S34 arm record> (per-group line counts)")
    p = Path(path)
    try:
        rec = json.loads(p.read_text())
    except (OSError, ValueError) as e:
        raise Refused(f"--layer-lines-from {portable(p)} unreadable: {type(e).__name__}") from e
    if rec.get("schema") != SCHEMA_ARM or rec.get("model") != MODEL or rec.get("requests_sha256") != req_sha:
        raise Refused(f"--layer-lines-from {portable(p)} is not an S34 arm record of {MODEL} on this request set")
    floors = ((rec.get("phases") or {}).get("max2") or {}).get("restore_floor_mib") or {}
    lines = {}
    for role in ("first", "repeat"):
        ln = (floors.get(role) or {}).get("lines")
        if not (isinstance(ln, list) and len(ln) == 2 and all(isinstance(x, int) and not isinstance(x, bool) and x > 0
                                                              for x in ln)):
            raise Refused(f"--layer-lines-from {portable(p)}: max2 restore floor {role} records no per-group line counts "
                          f"({ln!r})")
        lines[role] = ln
    return {"path": portable(p.resolve()), "sha256": sha256_file(p), "lines": lines}


def cmd_run(a) -> int:
    out, phase = Path(a.out), a.phase
    try:
        doc, req_sha = load_requests(a.requests)
        bad = roster_problems(doc)
        if bad:
            raise Refused(f"the frozen roster is not the registered layout: {'; '.join(bad[:5])}")
        wt, registry = Path(a.arm_worktree).resolve(), Path(a.registry).resolve()
        if registry != (wt / "main_models.yaml").resolve():
            raise Refused(f"--registry must be the arm worktree's main_models.yaml, got {portable(registry)}")
        profile = getattr(a, "profile", PROFILE_S34)
        s35 = profile == PROFILE_S35
        arm_shrink, ref = None, None
        if s35:      # S35-P2: S34's exact fixtures (pinned sha), the arm's shrink fact from its registry, never S34's record
            pinned_problems(req_sha, a.requests_sha256)
            refuse_s34_record(out)
            arm_shrink = registry_shrink(registry)
            if arm_shrink == "on" and phase == "max2":      # only OLD's max2 consumes the per-group line counts
                ref = layer_lines_reference(a.layer_lines_from, req_sha)
        prior = json.loads(out.read_text()) if out.exists() else None
        if prior is not None:
            if prior.get("schema") != SCHEMA_ARM or prior.get("requests_sha256") != req_sha:
                raise Refused(f"{out} holds another schema / request set")
            if prior.get("profile", PROFILE_S34) != profile:
                raise Refused(f"{out} was recorded under profile {prior.get('profile', PROFILE_S34)!r}, not {profile!r}")
            if phase in (prior.get("phases") or {}):
                raise Refused(f"{out} already holds phase {phase}")
            if prior.get("arm_worktree") != portable(wt):
                raise Refused(f"{out} belongs to another arm worktree ({prior['arm_worktree']})")
        if not (wt / TQ4_READER).is_file():
            raise Refused(f"arm worktree {portable(wt)} lacks {TQ4_READER} (the TQ4 route-counter reader)")
        pins = arm_pins(wt)
        if prior is not None and prior.get("pins") != pins:
            raise Refused(f"arm pins changed since the earlier phase in {out}")
        pw = power_state()
        if pw["wattage_w"] != 140 or not pw["on_ac"] or (pw["battery_pct"] or 0) <= 20:
            raise Refused(f"power state {pw} (need 140 W AC, battery > 20 %)")
        prov, reader = _prov(), _reader()
        reqs = [r for r in doc["requests"] if r["phase"] == phase]
        if not reqs or reqs[0]["kind"] != "warmup":
            raise Refused(f"request set has no phase {phase} (or it does not open with its warm-up)")
        # every router-side check BEFORE any request (M50: owner, config path + sha256, environment, session max, cwd,
        # PYTHONPATH, the router's fork package paths); worker facts need the loaded worker, so only they follow the warm-up
        entry_router = check_router(prov, registry=registry, wt=wt, phase=phase)["block"]
        if not a.worker_log:
            raise Refused("--worker-log is required: the fresh file this phase's worker logs to (its MLX_VLM_LOG_FILE)")
        wlog = Path(a.worker_log).resolve()
        private = (Path(a.private_dir).resolve() if a.private_dir
                   else default_private_dir("shrink-off-s35" if s35 else "carry-over-s34").resolve())
        for pub in (out.resolve().parent, wt):
            if private == pub or str(private).startswith(str(pub) + os.sep):
                raise Refused(f"--private-dir {portable(private)} lies inside {portable(pub)} (raw answers are never published)")
        if s35:
            refuse_s34_record(private)      # the S34 record tree is never written by S35, raw answers included
        if wlog.exists() and "Request completed" in wlog.read_text(errors="replace"):
            raise Refused(f"worker log {portable(wlog)} already records traffic (each phase needs a fresh log)")
        private.mkdir(parents=True, exist_ok=True)
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    rows: list = []
    attempt = {"phase": phase, "started": now(), "rows": rows, "worker_log": portable(wlog)}
    raw_path = private / f"{out.name}.{phase}.{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.{os.getpid()}.raw.json"

    def keep_raw() -> bool:
        """The unscrubbed attempt, privately (diagnostics of a difference); its path and sha256 go into the record."""
        try:
            with open(raw_path, "x") as f:
                f.write(json.dumps(attempt, indent=1, ensure_ascii=False) + "\n")
            attempt["private_raw"] = {"path": portable(raw_path), "sha256": sha256_file(raw_path)}
            return True
        except OSError as err:
            attempt["private_raw"] = {"error": f"{type(err).__name__}: {err}"}
            return False

    watch = Watch(len(reqs), f"{wt.name}/{phase}")
    watch.start()
    try:
        warm = reqs[0]
        wres = send(warm, doc["bodies"][warm["body_sha256"]], a.timeout)
        rows.append({"id": warm["id"], "request_sha256": warm["request_sha256"], **wres})
        try:
            entry = check_arm(prov, reader, registry=registry, wt=wt, phase=phase, worker_log=wlog, entry_block=entry_router,
                              **({"explicit_shrink": True} if s35 else {}))
            active = {k: v for k, v in entry["tq4_route_counts"].items() if not k.startswith("fallback:")}
            if sum(active.values()) <= 0:
                raise Refused(f"no active TQ4 route counter positive after the warm-up (fallback-only or zero): "
                              f"{entry['tq4_route_counts']}")
            if not (wres["draft"].get("draft_n") or 0) > 0:
                raise Refused(f"MTP counters not positive on the warm-up: {wres['draft']}")
            if answer_problems(wres):
                raise Refused(f"warm-up answer invalid: {answer_problems(wres)}")
            if f"session={warm['headers'][SESSION_HEADER]}" not in log_window(wlog, 0, log_size(wlog)):
                raise Refused(f"worker log {portable(wlog)} does not record the warm-up session (not the worker's INFO log)")
        except Refused as e:
            print(f"REFUSED: entry check: {e}", file=sys.stderr)
            return 2
        attempt["entry"] = {k: v for k, v in entry.items()}
        attempt["entry"]["worker"] = {k: v for k, v in entry["worker"].items() if k != "argv_raw"}
        say(f"entry ok: router pid {entry['router']['pid']} worker pid {entry['worker']['pid']} phase {phase}")
        last, mark = entry["tq4_route_counts"], log_size(wlog)
        for r in reqs[1:]:
            if r["idle_before_s"]:
                time.sleep(r["idle_before_s"])
            c0 = counts_or_transport(reader)
            res = send(r, doc["bodies"][r["body_sha256"]], a.timeout)
            c1, l1 = counts_or_transport(reader), log_size(wlog)
            win = log_window(wlog, mark, l1)      # contiguous windows: the idle gap before a request belongs to it
            res["route_counts_delta"] = reader.delta(c0, c1)
            res["log"] = {"offsets": [mark, l1], "events": log_events(win, r["id"]),
                          "request_completed": [ln[ln.index("Request completed"):][:400] for ln in win.splitlines()
                                                if "Request completed" in ln]}
            mark = l1 if l1 is not None else mark
            rows.append({"id": r["id"], "request_sha256": r["request_sha256"], **res})
            watch.rows.append(res)
            last = c1
            say(f"{r['id']}: finish {res['finish_reason']} tokens {res['completion_tokens']} cached {res['cached_tokens']} "
                f"wall {res['wall_s']} s")
        try:
            exit_ = check_arm(prov, reader, registry=registry, wt=wt, phase=phase, worker_log=wlog, entry_block=entry_router,
                              worker_entry=entry["worker"], **({"explicit_shrink": True} if s35 else {}))
            problems = []
            fx = rows[1:]
            if [x["id"] for x in rows] != [r["id"] for r in reqs]:
                problems.append("recorded rows are not the phase's roster in order")
            problems += v_route_problems(last)                    # the phase's fresh worker: absolute = phase counters
            if not reader.delta(entry["tq4_route_counts"], last).get(V_ROUTE, 0) > 0:
                problems.append(f"the m72_v1 route counter {V_ROUTE!r} did not rise over the fixtures")
            if sum((x["draft"].get("draft_n") or 0) for x in fx) <= 0:
                problems.append("MTP draft_n not positive over the fixtures")
            for x in fx:
                bad = answer_problems(x)
                if bad:
                    problems.append(f"{x['id']}: {bad}")
            if phase == "max2" and not s35:
                attempt["restore_floor_mib"] = floors = {}
                problems += max2_problems(doc, reqs, {x["id"]: x for x in fx}, floors)
            elif phase == "max2" and arm_shrink == "on":
                attempt["restore_floor_mib"] = floors = {}
                problems += max2_problems(doc, reqs, {x["id"]: x for x in fx}, floors, reuse_min=REUSE_MIN_FRAC,
                                          ref_lines=ref["lines"])
            elif phase == "max2":
                attempt["restore_floor_mib"] = dict(RESTORE_FLOOR_NA)
                problems += max2_problems_off(doc, reqs, {x["id"]: x for x in fx})
            if s35:
                if exit_["runtime_slice"].get(CHANGED_KEY) != arm_shrink:
                    problems.append(f"runtime slice {CHANGED_KEY}={exit_['runtime_slice'].get(CHANGED_KEY)!r}, the arm's "
                                    f"registry says {arm_shrink!r}")
                if arm_shrink == "off":      # the phase's complete worker log (warm-up to exit), not only the request windows
                    cover, lines = shrink_off_scan(wlog, reqs)
                    problems += cover      # missing coverage refuses: "no shrink line" would be unobserved, not observed
                    attempt["shrink_lines_in_worker_log"] = len(lines) if not cover else None
                    if lines:
                        problems.append(f"shrink OFF arm: {len(lines)} {SHRINK_MARK} line(s) in the phase's worker log "
                                        f"(first: {lines[0]!r})")
            if problems:
                raise Refused("; ".join(problems))
        except Refused as e:
            attempt["exit_error"] = str(e)
            keep_raw()
            atomic_write(out.with_name(f"{out.name}.{phase}.refused.json"), scrub(attempt))
            print(f"REFUSED: exit check: {e}", file=sys.stderr)
            return 2
        attempt["exit"] = {k: v for k, v in exit_.items()}
        attempt["exit"]["worker"] = {k: v for k, v in exit_["worker"].items() if k != "argv_raw"}
        attempt["finished"] = now()
        attempt["status"] = "pass"
        if not keep_raw():
            print(f"REFUSED: the private raw copy could not be written: {attempt['private_raw']['error']}", file=sys.stderr)
            return 2
    except Transport as e:
        watch.errors += 1
        attempt["transport_error"] = str(e)
        keep_raw()
        atomic_write(out.with_name(f"{out.name}.{phase}.failed.json"), scrub(attempt))
        print(f"TRANSPORT: {e}", file=sys.stderr)
        return 1
    finally:
        watch.stop.set()
    rec = prior or {"schema": SCHEMA_ARM, "model": MODEL, "requests": portable(Path(a.requests).resolve()),
                    "requests_sha256": req_sha, "roster_sha256": doc["roster_sha256"], "arm_worktree": portable(wt),
                    "registry": portable(registry), "registry_sha256": sha256_file(registry), "pins": pins,
                    "instrument_sha256": sha256_file(__file__), "phases": {}}
    if s35 and prior is None:
        rec.update({"profile": PROFILE_S35, "requests_pinned_sha256": a.requests_sha256, CHANGED_KEY: arm_shrink})
    if ref is not None:      # recorded with the phase that consumed it (OLD max2)
        attempt["layer_lines_reference"] = ref
    if rec["registry_sha256"] != sha256_file(registry):
        print("REFUSED: arm registry content changed since the earlier phase", file=sys.stderr)
        return 2
    rec["phases"][phase] = scrub(attempt)
    atomic_write(out, rec)
    say(f"phase {phase} recorded in {out}")
    return 0


# ----------------------------------------------------------------------------------------------------------- compare
def first_diff(x, y) -> int:
    return next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))


RAW_FIELDS = ("reasoning", "content", "tool_calls")         # S35-P2: per-field raw digests, each compared on its own


def diff_rows(ra: dict, rb: dict, raw_a: dict | None = None, raw_b: dict | None = None, *,
              per_field: bool = False) -> dict | None:
    """None when identical by the rule, else {field: detail}. Decoded text is decided on the digest of the RAW text (the
    published copy is scrubbed); the first-difference position comes from the private raw rows when available, else from
    the published copy (labelled). Token ids are compared when both sides return them; ids on one side only are a
    difference (the forks at both pins return none)."""
    d = {}
    has = (isinstance(ra.get("token_ids"), list), isinstance(rb.get("token_ids"), list))
    if has[0] != has[1]:
        d["token_ids_one_side_only"] = {"a": has[0], "b": has[1]}
    if ra["raw_sha256"]["text"] != rb["raw_sha256"]["text"]:
        src = "private raw" if raw_a is not None and raw_b is not None else "published (scrubbed) copy"
        ta, tb = (raw_a["text"], raw_b["text"]) if src == "private raw" else (ra["text"], rb["text"])
        k = first_diff(ta, tb)
        d["text"] = {"first_difference_char": k, "position_from": src,
                     "a": scrub(ta[k:k + 60]), "b": scrub(tb[k:k + 60])}
    if per_field:      # S35-P2: the joined text alone can hide a reasoning / content boundary shift
        fd = [f for f in RAW_FIELDS if ra["raw_sha256"].get(f) != rb["raw_sha256"].get(f)]
        if fd:
            d["raw_fields"] = fd
    if ra["completion_tokens"] != rb["completion_tokens"]:
        d["completion_tokens"] = [ra["completion_tokens"], rb["completion_tokens"]]
    if ra["finish_reason"] != rb["finish_reason"]:
        d["finish_reason"] = [ra["finish_reason"], rb["finish_reason"]]
    if isinstance(ra.get("token_ids"), list) and isinstance(rb.get("token_ids"), list) and ra["token_ids"] != rb["token_ids"]:
        d["token_ids"] = {"first_difference_token": first_diff(ra["token_ids"], rb["token_ids"])}
    return d or None


def roster_gaps(requests: list) -> list:
    """Pre-registered fixtures the roster lacks: A1, A7, A5 at every A5_LENGTHS entry (max1), the max2 continuation and tool
    sessions (turns 1 and 2), each with its repeat control (every `first` row has its `repeat` twin)."""
    ids = {r["id"] for r in requests}
    m1 = [r for r in requests if r["phase"] == "max1" and r["role"] == "first"]
    gaps = []
    for kind in ("A1", "A7"):
        if not any(r["kind"] == kind for r in m1):
            gaps.append(f"max1 {kind}")
    for n in A5_LENGTHS:
        if not any(r["kind"] == "A5" and r["fixture"].startswith(f"a5-code-{n}-") for r in m1):
            gaps.append(f"max1 A5 at {n}")
    for fixture in ("session-continuation", "session-tool"):
        for role in ("first", "repeat"):
            for turn in (1, 2):
                if f"max2/{fixture}/{role}/t{turn}" not in ids:
                    gaps.append(f"max2/{fixture}/{role}/t{turn}")
    for r in requests:
        if r["kind"] != "warmup" and r["role"] == "first" and r["id"].replace("/first/", "/repeat/") not in ids:
            gaps.append(f"repeat control of {r['id']}")
    return gaps


def same_stack(pa: dict, pb: dict) -> list:
    """Why two arm files record one stack: equal head, or equal fork gitlinks (both forks)."""
    why = []
    if pa.get("head") and pa.get("head") == pb.get("head"):
        why.append(f"equal pins.head {pa['head'][:12]}")
    ga = {k: (v or {}).get("gitlink") for k, v in (pa.get("submodules") or {}).items()}
    gb = {k: (v or {}).get("gitlink") for k, v in (pb.get("submodules") or {}).items()}
    if ga and all(ga.values()) and ga == gb:
        why.append(f"equal fork gitlinks {sorted((k, v[:12]) for k, v in ga.items())}")
    return why


def private_rows(phase_rec: dict) -> dict | None:
    """{id: raw row} from a phase's private raw copy when it is on this box and matches its recorded sha256; else None."""
    pr = phase_rec.get("private_raw") or {}
    path = pr.get("path")
    if not path or not pr.get("sha256"):
        return None
    p = Path(os.path.expanduser("~") + path[len("$HOME"):]) if path.startswith("$HOME") else Path(path)
    try:
        if sha256_file(p) != pr["sha256"]:
            return None
        return {r["id"]: r for r in json.loads(p.read_text()).get("rows") or []}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def proof_problems(proof: dict, A: dict, B: dict) -> list:
    """S35-P2: the recorded one-field proof names exactly these two arm records (heads, registries, fork gitlinks), NEW is
    OLD's single-parent child, and the gitlinks are equal on both arms."""
    p = []
    if proof.get("schema") != SCHEMA_PROOF or proof.get("status") != "ok":
        return [f"proof: schema {proof.get('schema')!r} / status {proof.get('status')!r} (need {SCHEMA_PROOF!r} / 'ok')"]
    pa, pb = A.get("pins") or {}, B.get("pins") or {}
    for name, rec, pins in (("old", A, pa), ("new", B, pb)):
        side = proof.get(name) or {}
        if side.get("head") != pins.get("head"):
            p.append(f"proof {name} head {str(side.get('head'))[:12]} != {name} arm head {str(pins.get('head'))[:12]}")
        if side.get("registry_sha256") != rec.get("registry_sha256"):
            p.append(f"proof {name} registry sha256 != the {name} arm's recorded registry")
    if not proof.get("main") or proof.get("main") != pa.get("head"):
        p.append(f"proof main {str(proof.get('main'))[:12]} != old arm head {str(pa.get('head'))[:12]} (OLD must be main)")
    if pb.get("parents") != [pa.get("head")]:
        p.append(f"new arm's parents {pb.get('parents')!r} are not exactly [old head]")
    ga = {k: (v or {}).get("gitlink") for k, v in (pa.get("submodules") or {}).items()}
    gb = {k: (v or {}).get("gitlink") for k, v in (pb.get("submodules") or {}).items()}
    if not ga or not all(ga.values()) or ga != gb or ga != proof.get("gitlinks"):
        p.append(f"fork gitlinks not equal on both arms and the proof (old {ga}, new {gb}, proof {proof.get('gitlinks')})")
    want = {"model": MODEL, "key": CHANGED_KEY, "old": CHANGED_VALUES[0], "new": CHANGED_VALUES[1]}
    if proof.get("changed") != want:
        p.append(f"proof changed field {proof.get('changed')!r} is not {want!r}")
    return p


def slice_problems_s35(A: dict, B: dict) -> list:
    """S35-P2 scope 3: in both phases, entry and exit, every runtime-slice key present (non-null) and equal on both arms,
    except `cache_session_shrink`, which must be exactly 'on' (OLD) -> 'off' (NEW)."""
    p = []
    for ph in PHASES:
        for side in ("entry", "exit"):
            sa = ((A["phases"][ph].get(side) or {}).get("runtime_slice"))
            sb = ((B["phases"][ph].get(side) or {}).get("runtime_slice"))
            if not isinstance(sa, dict) or not isinstance(sb, dict):
                p.append(f"phase {ph} {side}: a runtime slice is missing")
                continue
            for k in sorted(set(RUNTIME_SLICE_KEYS) | set(sa) | set(sb)):
                va, vb = sa.get(k), sb.get(k)
                if va is None or vb is None:
                    p.append(f"phase {ph} {side}: runtime slice key {k} missing (old {va!r}, new {vb!r})")
                elif k == CHANGED_KEY:
                    if (va, vb) != CHANGED_SLICE:
                        p.append(f"phase {ph} {side}: {k} old {va!r} -> new {vb!r}, only "
                                 f"{CHANGED_SLICE[0]!r} -> {CHANGED_SLICE[1]!r} is admitted")
                elif va != vb:
                    p.append(f"phase {ph} {side}: runtime slice {k} differs old {va!r} new {vb!r}")
    return p


def cmd_compare(a) -> int:
    s35 = getattr(a, "profile", PROFILE_S34) == PROFILE_S35
    proof = None
    try:
        doc, req_sha = load_requests(a.requests)
        A, B = json.loads(Path(a.old).read_text()), json.loads(Path(a.new).read_text())
        if s35:
            pinned_problems(req_sha, a.requests_sha256)
            if not a.proof:
                raise Refused(f"--profile {PROFILE_S35} needs --proof <proof.json> (prove-arms)")
            proof = json.loads(Path(a.proof).read_text())
    except (Refused, OSError, ValueError) as e:
        print(json.dumps({"error": f"REFUSED: {e}"}))
        return 2
    fixtures = [r for r in doc["requests"] if r["kind"] != "warmup"]
    errors = [f"roster: {p}" for p in roster_problems(doc)]
    for name, X in (("old", A), ("new", B)):
        if X.get("schema") != SCHEMA_ARM or X.get("requests_sha256") != req_sha or X.get("roster_sha256") != doc["roster_sha256"]:
            errors.append(f"{name}: not recorded against this request set")
        for ph in PHASES:
            p = (X.get("phases") or {}).get(ph)
            if not p or p.get("status") != "pass" or "entry" not in p or "exit" not in p:
                errors.append(f"{name}: phase {ph} missing or its arm checks did not pass")
    if not fixtures:
        errors.append("empty fixture set")
    errors += [f"roster lacks the pre-registered {g}" for g in roster_gaps(doc["requests"])]
    pa, pb = A.get("pins"), B.get("pins")
    if not isinstance(pa, dict) or not isinstance(pb, dict):
        errors.append("an arm file records no pins")
    elif not s35:
        errors += [f"old and new are the same stack: {w}" for w in same_stack(pa, pb)]
    else:      # S35-P2: equal fork gitlinks are required (one-field arm); equal heads still refuse
        errors += [f"old and new are the same stack: {w}" for w in same_stack(pa, pb) if w.startswith("equal pins.head")]
        errors += proof_problems(proof if isinstance(proof, dict) else {}, A, B)
        for name, X, want in (("old", A, CHANGED_SLICE[0]), ("new", B, CHANGED_SLICE[1])):
            if X.get("profile") != PROFILE_S35 or X.get(CHANGED_KEY) != want:
                errors.append(f"{name}: not recorded under profile {PROFILE_S35} with {CHANGED_KEY}={want!r}")
    if errors:
        print(json.dumps({"error": "REFUSED", "problems": errors}))
        return 2
    rows, raws = {}, {}
    for name, X in (("old", A), ("new", B)):
        got, raw = {}, {}
        for ph in PHASES:
            want = [r for r in doc["requests"] if r["phase"] == ph]
            prow = X["phases"][ph].get("rows") or []
            ids = [r.get("id") for r in prow]
            if len(set(ids)) != len(ids):
                errors.append(f"{name}: phase {ph} holds duplicate rows {sorted({i for i in ids if ids.count(i) > 1})[:5]}")
            if ids != [r["id"] for r in want]:
                wrong = [i for i in ids if i not in {r["id"] for r in want}]
                errors.append(f"{name}: phase {ph} rows are not exactly its roster in order"
                              + (f" (rows of another phase / outside the roster: {wrong[:5]})" if wrong else ""))
            for r in want:
                g = next((x for x in prow if x.get("id") == r["id"]), None)
                if g is None:
                    errors.append(f"{name}: {r['id']} absent")
                elif g.get("request_sha256") != r["request_sha256"]:
                    errors.append(f"{name}: {r['id']} request sha differs from the frozen set")
                elif not isinstance(g.get("raw_sha256"), dict) or not isinstance(g["raw_sha256"].get("text"), str):
                    errors.append(f"{name}: {r['id']} carries no digest of its raw response")
                elif s35 and not all(isinstance(g["raw_sha256"].get(f), str) and g["raw_sha256"][f] for f in RAW_FIELDS):
                    errors.append(f"{name}: {r['id']} lacks a per-field raw digest ({', '.join(RAW_FIELDS)} all needed)")
                else:
                    got[r["id"]] = g
            raw.update(private_rows(X["phases"][ph]) or {})
        rows[name], raws[name] = got, raw
    if s35:
        errors += slice_problems_s35(A, B)
    for ph in PHASES if not s35 else ():      # the first manifest's runtime slice: equal on OLD and NEW for the structural keys
        sa, sb = A["phases"][ph]["entry"]["runtime_slice"], B["phases"][ph]["entry"]["runtime_slice"]
        if sa != sb:
            errors.append(f"phase {ph}: runtime slices differ old {sa} new {sb}")
    floors = {}
    if s35 and B["phases"]["max2"].get("restore_floor_mib") != RESTORE_FLOOR_NA:
        errors.append(f"new: max2 restore floor is {B['phases']['max2'].get('restore_floor_mib')!r}, the shrink OFF arm "
                      f"records the not-applicable marker")
    for name, X in ((("old", A), ("new", B)) if not s35 else (("old", A),)):     # the restore's size (spec v1.5)
        f = X["phases"]["max2"].get("restore_floor_mib") or {}
        got = {role: (f.get(role) or {}) for role in ("first", "repeat")}

        def layers_ok(v):
            return isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v)
        if not all(isinstance(g.get(k), (int, float)) for g in got.values() for k in ("a1_mib", "a2_mib")) \
                or not all(layers_ok(g.get(k)) for g in got.values() for k in ("a1_layers_mib", "a2_layers_mib")):
            errors.append(f"{name}: max2 records no restore floor (both retire groups' per-layer A values per "
                          f"continuation role)")
        floors[name] = {role: {"a1_mib": g.get("a1_mib"), "a2_mib": g.get("a2_mib"),
                               "a1_layers_mib": g.get("a1_layers_mib"), "a2_layers_mib": g.get("a2_layers_mib")}
                        for role, g in got.items()}
    if errors:
        print(json.dumps({"error": "REFUSED", "problems": errors}))
        return 2
    differ, repeat_bad, token_ids = [], [], {"compared": 0, "one_side_only": 0, "neither": 0}
    for r in fixtures:
        ra, rb = rows["old"][r["id"]], rows["new"][r["id"]]
        has = (isinstance(ra.get("token_ids"), list), isinstance(rb.get("token_ids"), list))
        token_ids["compared" if all(has) else "one_side_only" if any(has) else "neither"] += 1
        d = diff_rows(ra, rb, raws["old"].get(r["id"]), raws["new"].get(r["id"]), per_field=s35)
        if s35 and ra.get("cached_tokens") != rb.get("cached_tokens"):      # S35-P2: equal session reuse per request
            d = {**(d or {}), "cached_tokens": [ra.get("cached_tokens"), rb.get("cached_tokens")]}
        if d:
            differ.append({"id": r["id"], **d})
            print(f"{r['id']}: DIFFER {json.dumps(d, ensure_ascii=False)}")
    for name in ("old", "new"):
        for r in fixtures:
            if r["role"] != "first":
                continue
            rep = r["id"].replace("/first/", "/repeat/")
            d = diff_rows(rows[name][r["id"]], rows[name][rep], raws[name].get(r["id"]), raws[name].get(rep),
                          per_field=s35)
            if d:
                repeat_bad.append({"arm": name, "id": r["id"], **d})
                print(f"{name} repeat control {r['id']}: DIFFER {json.dumps(d, ensure_ascii=False)}")
    if s35:      # the NEW arm has no restore floor (marker): never compared across arms
        floors["new"] = dict(RESTORE_FLOOR_NA)
        floor_bad = []
    else:
        floor_bad = [{"role": role, "old": floors["old"][role], "new": floors["new"][role]}
                     for role in ("first", "repeat") if floors["old"][role] != floors["new"][role]]
    for fb in floor_bad:
        o, n = fb["old"], fb["new"]
        print(f"restore floor {fb['role']}: DIFFER old A1/A2 {[o['a1_mib'], o['a2_mib']]} MiB over "
              f"{[len(o['a1_layers_mib']), len(o['a2_layers_mib'])]} layer line(s), new {[n['a1_mib'], n['a2_mib']]} MiB "
              f"over {[len(n['a1_layers_mib']), len(n['a2_layers_mib'])]}")
    srcs = sorted({str(rows[n][r["id"]].get("token_ids_source")) for n in rows for r in fixtures})
    summary = {"fixtures": len(fixtures), "identical": len(fixtures) - len(differ), "differ": len(differ),
               "repeat_controls_identical": not repeat_bad, "repeat_control_differences": len(repeat_bad),
               "token_ids": {**token_ids, "sources": srcs}, "decided_on": "sha256 of the raw response fields",
               "private_raw_available": {n: bool(raws[n]) for n in raws}, "requests_sha256": req_sha,
               "roster_sha256": doc["roster_sha256"], "old_pins": A["pins"], "new_pins": B["pins"],
               "runtime_slice": A["phases"]["max1"]["entry"]["runtime_slice"],
               "restore_floor_mib": floors, "restore_floor_equal": not floor_bad,
               "verdict": ("CARRIES (output-identical)" if not differ and not repeat_bad and not floor_bad
                           else "STOP (differences to the operator)")}
    if s35:
        summary.update({"profile": PROFILE_S35,
                        "decided_on": "sha256 of the raw response fields: joined text AND each of "
                                      f"{', '.join(RAW_FIELDS)} (all required)",
                        "restore_floor_equal": "not compared (shrink OFF arm: not applicable)",
                        "changed_field": {"model": MODEL, "name": CHANGED_KEY, "old": CHANGED_SLICE[0],
                                          "new": CHANGED_SLICE[1]},
                        "changed_field_text": f"{CHANGED_KEY} {CHANGED_SLICE[0]} → {CHANGED_SLICE[1]}",
                        "cached_tokens_compared": "per request, old vs new",
                        "runtime_slice_new": B["phases"]["max1"]["entry"]["runtime_slice"],
                        "proof": {k: proof.get(k) for k in ("main", "old", "new", "gitlinks", "changed")}})
        print(f"changed field: {CHANGED_KEY} {CHANGED_SLICE[0]} → {CHANGED_SLICE[1]} ({MODEL})")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not differ and not repeat_bad and not floor_bad else 3


# ------------------------------------------------------------------------------------------------------------- smoke
def wait_until(pred, deadline_s: float, step=2.0) -> bool:
    end = time.time() + deadline_s
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


def cmd_smoke(a) -> int:
    """NEW only: the daily path through runserver.sh (launched by the runner). Both services ready, V cold-loads,
    unloads, reloads, one request; APC off at router and worker. Teardown is the runner's (stack_stop.sh, ports free)."""
    out, wt = Path(a.out), Path(a.worktree).resolve()
    if out.exists():
        print(f"REFUSED: {out} exists", file=sys.stderr)
        return 2
    rec, problems = {"worktree": portable(wt), "started": now(), "steps": []}, []
    try:
        prov = _prov()
        registry = (wt / "main_models.yaml").resolve()
        doc, e = registry_entry(registry)
        task_port = 8092
        if not wait_until(lambda: http_get_status(ROUTER + "/health", 5) == 200 and
                          http_get_status(f"http://127.0.0.1:{task_port}/health", 5) == 200, a.ready_timeout):
            raise Refused(f"services not ready within {a.ready_timeout} s (router /health, task model :{task_port}/health)")
        rec["steps"].append({"step": "services ready", "at": now()})
        os.environ["MLX_SERVE_CONFIG"] = str(registry)
        try:
            blk = prov.assert_served_config(ROUTER)
        except prov.ServedConfigError as err:
            raise Refused(str(err)) from err
        owner = prov.router_owner(ROUTER_PORT)
        renv = owner.get("env") or {}
        if os.path.realpath(owner.get("cwd") or "") != str(wt):
            problems.append(f"router cwd {portable(owner.get('cwd'))} is not the NEW worktree")
        problems += [f"router environment carries {k}" for k in apc_vars(renv)]
        if "PYTHONPATH" in renv:
            problems.append("router environment carries PYTHONPATH")
        if renv.get("MLX_VLM_CACHE_SESSION_MAX") != "2":
            problems.append(f"daily router MLX_VLM_CACHE_SESSION_MAX={renv.get('MLX_VLM_CACHE_SESSION_MAX')!r} (runserver.sh sets 2)")
        rec["router"] = scrub(blk)
        rec["router_env"] = {"MLX_VLM_CACHE_SESSION_MAX": renv.get("MLX_VLM_CACHE_SESSION_MAX"),
                             "apc_vars_present": apc_vars(renv)}
        if problems:      # the launched router, after runserver.sh sourced .env: refused BEFORE any completion
            raise Refused("; ".join(problems))
        entry = {"headers": {SESSION_HEADER: "s34-smoke"}, "stream": False, "id": "smoke"}
        pids = []
        for step in ("cold load", "reload"):
            res = send(entry, body([{"role": "user", "content": "Say OK."}], max_tokens=32), a.timeout)
            bad = answer_problems(res)
            if bad:
                problems.append(f"{step}: no valid assistant completion ({bad})")
            w = worker_facts(prov, doc)
            if prov._flag_value(w["argv"], "--model") != e.get("hf_path"):
                problems.append(f"{step}: worker --model {prov._flag_value(w['argv'], '--model')!r}")
            if (prov._flag_value(w["argv"], "--draft-kind") or "off") != (e.get("draft_kind") or "off"):
                problems.append(f"{step}: worker --draft-kind {prov._flag_value(w['argv'], '--draft-kind')!r}")
            if prov._flag_value(w["argv"], "--tq4-attention") != STRUCTURAL["tq4_attention"]:
                problems.append(f"{step}: worker --tq4-attention {prov._flag_value(w['argv'], '--tq4-attention')!r}")
            problems += [f"{step}: worker environment carries {k}" for k in apc_vars(w["env"])]
            def inside(s):
                rp = os.path.realpath(s) if s else ""
                return bool(rp) and (rp == str(wt) or rp.startswith(str(wt) + os.sep))
            if not (inside(w["cwd"]) or inside((w["argv"] or [""])[0])):
                problems.append(f"{step}: worker cwd / executable not under the NEW worktree")
            pids.append(w["pid"])
            rec["steps"].append({"step": step, "worker_pid": w["pid"], "worker_argv": scrub(w["argv"]),
                                 "worker_cwd": portable(w["cwd"]), "finish_reason": res["finish_reason"],
                                 "completion_tokens": res["completion_tokens"], "wall_s": res["wall_s"], "at": now()})
            if problems:      # a bad answer or worker stops the smoke before its next completion
                raise Refused("; ".join(problems))
            if step == "cold load":
                post_raw("/v1/models/unload", {"model": MODEL}, {}, 120).close()
                port = int(doc.get("mlx_port"))
                if not wait_until(lambda: not prov._port_listener_pids(port), 120):
                    problems.append(f"worker still listening on :{port} after unload")
                rec["steps"].append({"step": "unload", "at": now()})
        if len(pids) == 2 and pids[0] == pids[1]:
            problems.append("reload served by the same worker pid (no unload happened)")
        if http_get_status(ROUTER + "/health") != 200:
            problems.append("router /health not 200 after the reload")
        if problems:
            raise Refused("; ".join(problems))
        rec["status"] = "pass"
    except Refused as err:
        rec["status"], rec["error"] = "refused", str(err)
        atomic_write(out, scrub(rec))
        print(f"REFUSED: {err}", file=sys.stderr)
        return 2
    except Transport as err:
        rec["status"], rec["error"] = "transport", str(err)
        atomic_write(out, scrub(rec))
        print(f"TRANSPORT: {err}", file=sys.stderr)
        return 1
    except Exception as err:  # noqa: BLE001 — provenance refusals (ServedConfigError) and unreadable facts: refuse, recorded
        rec["status"], rec["error"] = "refused", f"{type(err).__name__}: {err}"
        atomic_write(out, scrub(rec))
        print(f"REFUSED: {type(err).__name__}: {err}", file=sys.stderr)
        return 2
    rec["finished"] = now()
    atomic_write(out, scrub(rec))
    say(f"smoke pass -> {out}")
    return 0


# ------------------------------------------------------------------------------------------------ S35-P2 prove-arms
def _blob(wt: Path, rev: str, path: str) -> bytes:
    r = subprocess.run(["git", "cat-file", "blob", f"{rev}:{path}"], cwd=str(wt), capture_output=True, timeout=120)
    if r.returncode != 0:
        raise Refused(f"git cat-file blob {rev[:12]}:{path} failed: {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout


def _ydiff(x, y, path="", out=None) -> list:
    """Paths where two parsed YAML documents differ (first 10)."""
    out = [] if out is None else out
    if len(out) >= 10:
        return out
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y), key=str):
            if k not in x or k not in y:
                out.append(f"{path}/{k} ({'added' if k not in x else 'removed'})")
            else:
                _ydiff(x[k], y[k], f"{path}/{k}", out)
    elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
        for i, (p, q) in enumerate(zip(x, y)):
            name = p.get("name") if isinstance(p, dict) and isinstance(p.get("name"), str) else i
            _ydiff(p, q, f"{path}[{name}]", out)
    elif type(x) is not type(y) or x != y:
        out.append(f"{path or '/'}: {x!r:.60} -> {y!r:.60}")
    return out


def one_field_proof(old_wt: Path, new_wt: Path, main_sha: str) -> dict:
    """S35-P2 scope 1, from git facts only: OLD's HEAD is `main_sha` (the stack repository's `main`, resolved once by the
    runner); NEW's HEAD is a single-parent child of OLD's HEAD; the unfiltered tree diff OLD -> NEW is exactly
    `main_models.yaml` (mode unchanged); parsed, the two committed blobs differ only in V's `cache_session_shrink`
    true -> false; both fork gitlinks equal and checked out as pinned; both worktrees clean."""
    import yaml      # lazy
    if not (isinstance(main_sha, str) and re.fullmatch(r"[0-9a-f]{40}", main_sha)):
        raise Refused(f"--main-sha {main_sha!r}: need the full 40-hex sha of the stack repository's main")
    po, pn = arm_pins(old_wt), arm_pins(new_wt)          # clean worktree + fork checkouts == gitlinks (refuses otherwise)
    oh, nh = po["head"], pn["head"]
    if oh != main_sha:
        raise Refused(f"OLD HEAD {oh[:12]} is not main {main_sha[:12]} (OLD must be the current main)")
    if oh == nh:
        raise Refused(f"OLD and NEW worktrees are at the same commit {oh[:12]}")
    if pn["parents"] != [oh]:
        raise Refused(f"NEW HEAD {nh[:12]} is not a single-parent child of OLD HEAD {oh[:12]} (parents "
                      f"{[p[:12] for p in pn['parents']]})")
    go = {k: v["gitlink"] for k, v in po["submodules"].items()}
    gn = {k: v["gitlink"] for k, v in pn["submodules"].items()}
    if go != gn:
        raise Refused(f"fork gitlinks differ: OLD {go} NEW {gn} (a one-field arm keeps both forks)")
    raw = git(["diff-tree", "-r", "-z", "--raw", "--no-renames", "--ignore-submodules=none", oh, nh], new_wt)
    parts = raw.split("\0")
    entries = []
    for meta, path in zip(parts[0::2], parts[1::2]):
        if meta.startswith(":"):
            m = meta[1:].split()
            entries.append({"path": path, "mode_old": m[0], "mode_new": m[1], "status": m[4] if len(m) > 4 else None})
    if [e["path"] for e in entries] != ["main_models.yaml"]:
        raise Refused(f"the tree diff OLD -> NEW is {[e['path'] for e in entries][:10]}, not exactly ['main_models.yaml']")
    if entries[0]["status"] != "M" or entries[0]["mode_old"] != entries[0]["mode_new"]:
        raise Refused(f"main_models.yaml change is {entries[0]} (needs a content-only modification, mode unchanged)")
    bo, bn = _blob(new_wt, oh, "main_models.yaml"), _blob(new_wt, nh, "main_models.yaml")
    for name, wt, b in (("OLD", old_wt, bo), ("NEW", new_wt, bn)):
        if sha256_file(wt / "main_models.yaml") != sha256_bytes(b):
            raise Refused(f"{name} worktree main_models.yaml differs from its committed blob")
    try:
        do, dn = yaml.safe_load(bo), yaml.safe_load(bn)
    except yaml.YAMLError as e:
        raise Refused(f"a committed main_models.yaml does not parse: {type(e).__name__}") from e

    def v_of(d, name):
        vs = [e for e in ((d or {}).get("models") or []) if isinstance(e, dict) and e.get("name") == MODEL]
        if len(vs) != 1:
            raise Refused(f"{name} main_models.yaml holds {len(vs)} entries named {MODEL} (need exactly one)")
        return vs[0]
    vo, vn = v_of(do, "OLD"), v_of(dn, "NEW")
    if vo.get(CHANGED_KEY) is not CHANGED_VALUES[0] or vn.get(CHANGED_KEY) is not CHANGED_VALUES[1]:
        raise Refused(f"{MODEL} {CHANGED_KEY}: OLD {vo.get(CHANGED_KEY)!r} -> NEW {vn.get(CHANGED_KEY)!r} (need "
                      f"{CHANGED_VALUES[0]!r} -> {CHANGED_VALUES[1]!r})")
    vo.pop(CHANGED_KEY)
    vn.pop(CHANGED_KEY)
    rest = _ydiff(do, dn)
    if rest or do != dn:
        raise Refused(f"main_models.yaml differs beyond {MODEL} {CHANGED_KEY}: {rest[:5]}")
    return {"schema": SCHEMA_PROOF, "status": "ok", "at": now(), "model": MODEL, "main": main_sha,
            "changed": {"model": MODEL, "key": CHANGED_KEY, "old": CHANGED_VALUES[0], "new": CHANGED_VALUES[1]},
            "old": {"head": oh, "worktree": portable(old_wt), "registry_sha256": sha256_bytes(bo)},
            "new": {"head": nh, "parents": pn["parents"], "worktree": portable(new_wt), "registry_sha256": sha256_bytes(bn)},
            "tree_diff": entries, "gitlinks": go, "pins": {"old": po, "new": pn}}


def cmd_prove_arms(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a proof is never overwritten)")
        refuse_s34_record(out)
        proof = one_field_proof(Path(a.old_worktree).resolve(), Path(a.new_worktree).resolve(), a.main_sha)
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x") as f:
        f.write(json.dumps(proof, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"out": str(out), "old": proof["old"]["head"], "new": proof["new"]["head"],
                      "changed": f"{CHANGED_KEY} {CHANGED_VALUES[0]} -> {CHANGED_VALUES[1]}"}))
    return 0


# ------------------------------------------------------------------------------------------- S35-P2 freeze-capacity
def load_tokenizer(name: str, factory: str | None = None, revision: str | None = None):
    """V's tokenizer (lazy). `factory` = 'module:callable', called with the name (the test seam: no real tokenizer)."""
    if factory:
        import importlib
        mod, _, attr = factory.partition(":")
        if not mod or not attr:
            raise Refused(f"--tokenizer-factory {factory!r}: need module:callable")
        return getattr(importlib.import_module(mod), attr)(name)
    from transformers import AutoTokenizer  # noqa: E402  lazy: heavy
    return AutoTokenizer.from_pretrained(name, **({"revision": revision} if revision else {}))


def chat_tokens(tok, messages: list) -> int:
    """Input tokens of `messages` with V's chat template, generation prompt added, thinking as deployed."""
    ids = tok.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=CAP_ENABLE_THINKING)
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    if ids and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    return len(ids)


def snapshot_revision(tok) -> tuple[str | None, str | None]:
    """The tokenizer's resolved local snapshot revision, when available: (revision, where it was read). A local HF-cache
    path `.../snapshots/<rev>/...` first, then the commit hash transformers records on load; else (None, None)."""
    nop = getattr(tok, "name_or_path", None)
    if isinstance(nop, str) and nop:
        parts = Path(nop).parts
        if "snapshots" in parts[:-1]:
            rev = parts[parts.index("snapshots") + 1]
            if re.fullmatch(r"[0-9a-f]{40}", rev):
                return rev, "name_or_path snapshots/<rev>"
    ch = (getattr(tok, "init_kwargs", None) or {}).get("_commit_hash")
    if isinstance(ch, str) and re.fullmatch(r"[0-9a-f]{40}", ch):
        return ch, "init_kwargs._commit_hash"
    return None, None


def tokenizer_facts(tok, name: str) -> dict:
    tmpl = getattr(tok, "chat_template", None)
    try:
        vocab = len(tok)
    except TypeError:
        vocab = None
    rev, rev_src = snapshot_revision(tok)
    return {"name": name, "name_or_path": portable(getattr(tok, "name_or_path", None) or name),
            "snapshot_revision": rev, "snapshot_revision_source": rev_src,
            "commit": (getattr(tok, "init_kwargs", None) or {}).get("_commit_hash"),
            "chat_template_sha256": sha256_bytes(tmpl.encode("utf-8")) if isinstance(tmpl, str) else None,
            "vocab": vocab, "enable_thinking": CAP_ENABLE_THINKING, "add_generation_prompt": True}


def cap_messages(code: str) -> list:
    return [{"role": "user", "content": CAP_PREFIX + code + CAP_SUFFIX}]


def cap_turn2(t1: list) -> list:
    return t1 + [{"role": "assistant", "content": CAP_ECHO}, {"role": "user", "content": CAP_T2_USER}]


def size_prompt(tok, window: str, target: int, tol: int) -> tuple[int, int]:
    """The largest prefix of `window` (chars) whose turn-1 messages count <= target tokens; refuses below target - tol."""
    def count(n):
        return chat_tokens(tok, cap_messages(window[:n]))
    if count(len(window)) <= target:
        raise Refused(f"a {len(window)}-char corpus window holds <= {target} tokens: cannot size the prompt")
    lo, hi = 1, len(window)
    if count(lo) > target:
        raise Refused(f"the prompt frame alone exceeds {target} tokens")
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count(mid) <= target:
            lo = mid
        else:
            hi = mid - 1
    c = count(lo)
    if not target - tol <= c <= target:
        raise Refused(f"sized prompt holds {c} tokens, outside [{target - tol}, {target}]")
    return lo, c


def capacity_layout() -> list:
    """The capacity roster in send order: warm-up; A t1, B t1; a 10 s idle; A t2, B t2."""
    rows = [dict(phase="capacity", fixture="warmup", kind="warmup", role="warmup", turn=1, session="s35-capacity-warmup",
                 idle_before_s=0)]
    for turn, idle in ((1, 0), (2, CAP_IDLE_S)):
        for i, s in enumerate(CAP_SEEDS):
            rows.append(dict(phase="capacity", fixture=f"session-{s}", kind="capacity", role="first", turn=turn,
                             session=f"s35-capacity-{s}", idle_before_s=idle if i == 0 else 0))
    return rows


def capacity_roster_problems(doc: dict) -> list:
    reqs, want = doc.get("requests") or [], capacity_layout()
    if [r.get("id") for r in reqs] != [request_id(w) for w in want]:
        return [f"capacity roster {[r.get('id') for r in reqs]} is not the registered layout"]
    p = []
    for i, (r, w) in enumerate(zip(reqs, want)):
        bad = [k for k in ("phase", "fixture", "kind", "role", "turn", "idle_before_s") if r.get(k) != w[k]]
        if r.get("order") != i:
            bad.append("order")
        if r.get("headers") != {SESSION_HEADER: w["session"]}:
            bad.append("session")
        if r.get("stream") is not False:
            bad.append("stream")
        if w["kind"] == "capacity" and not (isinstance(r.get("frozen_prompt_tokens"), int) and r["frozen_prompt_tokens"] > 0):
            bad.append("frozen_prompt_tokens")
        if bad:
            p.append(f"{r.get('id')}: {bad} differ from the registered capacity layout")
    return p


def cmd_freeze_capacity(a, tokenizer=None) -> int:
    out = Path(a.out)
    if out.exists():
        print(f"REFUSED: {out} exists (a frozen request set is never overwritten)", file=sys.stderr)
        return 2
    try:
        import random
        refuse_s34_record(out)
        src_doc, src_sha = load_requests(a.requests)
        corpus = src_doc.get("corpus") or {}
        text, got = corpus_text(Path(a.corpus_root), corpus.get("commit") or "")
        if got["commit"] != corpus.get("commit") or got["sha256"] != corpus.get("sha256"):
            raise Refused(f"corpus at {portable(a.corpus_root)} is not S34's corpus (commit / sha256 differ from "
                          f"{portable(a.requests)})")
        target, window = a.target_tokens, a.window_chars
        tol = max(1, round(target * 0.005))
        if len(text) < 2 * window + 2:
            raise Refused(f"corpus ({len(text)} chars) is shorter than two {window}-char windows")
        tok = tokenizer if tokenizer is not None else load_tokenizer(a.tokenizer, a.tokenizer_factory, a.tokenizer_revision)
        half = len(text) // 2
        sized, bodies, rows = {}, {}, []
        for i, (s, seed) in enumerate(CAP_SEEDS.items()):      # one window per corpus half: distinct by construction
            off = random.Random(seed).randint(i * half, i * half + half - window - 1)
            n, c1 = size_prompt(tok, text[off: off + window], target, tol)
            t1 = cap_messages(text[off: off + n])
            t2 = cap_turn2(t1)
            c2 = chat_tokens(tok, t2)
            if c2 + MAX_TOKENS > CAP_KV_CAP:
                raise Refused(f"session {s}: turn 2 ({c2} tokens) + max_tokens {MAX_TOKENS} exceeds the {CAP_KV_CAP} cap")
            sized[s] = {"seed": seed, "offset": off, "chars": n, "t1_tokens": c1, "t2_tokens": c2}
            bodies[(f"session-{s}", 1)], bodies[(f"session-{s}", 2)] = body(t1), body(t2)
        if bodies[("session-A", 1)] == bodies[("session-B", 1)]:
            raise Refused("the two capacity prompts are identical")
        warm = [{"role": "user", "content": "Say OK."}]
        bodies[("warmup", 1)] = body(warm, max_tokens=32)
        tokens = {("warmup", 1): chat_tokens(tok, warm)}
        for s, z in sized.items():
            tokens[(f"session-{s}", 1)], tokens[(f"session-{s}", 2)] = z["t1_tokens"], z["t2_tokens"]
        tfacts = tokenizer_facts(tok, a.tokenizer)
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    store, requests = {}, []
    for order, w in enumerate(capacity_layout()):
        b = bodies[(w["fixture"], w["turn"])]
        bsha = sha256_bytes(canon(b))
        store[bsha] = b
        entry = {"id": request_id(w), "order": order, "phase": w["phase"], "fixture": w["fixture"], "kind": w["kind"],
                 "role": w["role"], "turn": w["turn"], "headers": {SESSION_HEADER: w["session"]}, "stream": False,
                 "idle_before_s": w["idle_before_s"], "body_sha256": bsha,
                 "frozen_prompt_tokens": tokens[(w["fixture"], w["turn"])]}
        entry["request_sha256"] = sha256_bytes(canon(entry))
        requests.append(entry)
    doc = {"schema": SCHEMA_CAPACITY, "model": MODEL, "created": now(), "router": ROUTER,
           "params": {"session_max": 2, "max_tokens": MAX_TOKENS, "temperature": 0.0, "seed": 0, "target_tokens": target,
                      "tolerance_tokens": tol, "window_chars": window, "kv_cap": CAP_KV_CAP, "idle_s": CAP_IDLE_S,
                      "served_tolerance_frac": CAP_SERVED_TOL_FRAC, "reuse_min_frac": REUSE_MIN_FRAC,
                      "session_header": SESSION_HEADER},
           "source_requests": {"path": portable(Path(a.requests).resolve()), "sha256": src_sha},
           "corpus": {"root": portable(Path(a.corpus_root).resolve()), **got}, "tokenizer": tfacts, "sized": sized,
           "requests": requests, "roster_sha256": sha256_bytes(canon([r["request_sha256"] for r in requests])),
           "bodies": store}
    bad = capacity_roster_problems(doc)
    if bad:
        print(f"REFUSED: the built capacity roster is not the registered layout: {bad[:5]}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x") as f:
        f.write(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"out": str(out), "requests": len(requests), "roster_sha256": doc["roster_sha256"],
                      "sized": {s: {k: z[k] for k in ("chars", "t1_tokens", "t2_tokens")} for s, z in sized.items()}}))
    return 0


# ------------------------------------------------------------------------------------------------- S35-P2 capacity
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def capacity_problems(doc: dict, rows: list, entry_pid: int) -> list:
    """The capacity checks on the recorded rows: served turn-1 prompt_tokens within 2 % of the frozen count; each turn 2
    reuses its session (>= 99 % of its turn 1's served prompt); one worker pid throughout; a valid answer per request; the
    peak telemetry present on every row and never falling within one worker pid."""
    by_id, p = {r["id"]: r for r in rows}, []
    for req in doc["requests"]:
        x = by_id.get(req["id"])
        if x is None:
            p.append(f"{req['id']}: not sent")
            continue
        if not _num((x.get("timings") or {}).get("peak_memory")):
            p.append(f"{req['id']}: no timings.peak_memory (missing telemetry)")
        if x.get("worker_pid") != entry_pid:
            p.append(f"{req['id']}: worker pid {x.get('worker_pid')!r} != {entry_pid} (a reload / crash: sessions lost)")
        if req["kind"] == "warmup":
            continue
        bad = answer_problems(x)
        if bad:
            p.append(f"{req['id']}: {bad}")
        if req["turn"] == 1:
            pt, fz = x.get("prompt_tokens"), req["frozen_prompt_tokens"]
            if not (isinstance(pt, int) and abs(pt - fz) <= CAP_SERVED_TOL_FRAC * fz):
                p.append(f"{req['id']}: served prompt_tokens {pt!r} not within {CAP_SERVED_TOL_FRAC:.0%} of the frozen {fz} "
                         f"(truncation?)")
        else:
            t1 = by_id.get(req["id"].replace("/t2", "/t1"))
            if t1 is not None:
                p += reuse_problems(f"{req['fixture']}", t1, x, REUSE_MIN_FRAC)
    last: dict = {}      # mx.get_peak_memory is monotone within one process: a fall is a telemetry anomaly
    for x in rows:
        pk, pid = (x.get("timings") or {}).get("peak_memory"), x.get("worker_pid")
        if not _num(pk):
            continue
        if pid in last and pk < last[pid][1]:
            p.append(f"{x.get('id')}: timings.peak_memory {pk} GB fell below {last[pid][1]} GB of {last[pid][0]} within "
                     f"worker pid {pid!r} (a monotone high-water cannot fall: telemetry anomaly)")
        if pid not in last or pk >= last[pid][1]:
            last[pid] = (x.get("id"), pk)
    return p


def capacity_artifact_problems(doc: dict, entry: dict) -> list:
    """S35-P2: the frozen capacity file is the registered near-cap workload: every turn-1 frozen count within
    `CAP_FROZEN_T1_RANGE`, sized with V's own tokenizer (the registry `hf_path`)."""
    p = []
    lo, hi = CAP_FROZEN_T1_RANGE
    for r in doc.get("requests") or []:
        if r.get("kind") == "capacity" and r.get("turn") == 1:
            n = r.get("frozen_prompt_tokens")
            if not (isinstance(n, int) and not isinstance(n, bool) and lo <= n <= hi):
                p.append(f"{r.get('id')}: frozen turn-1 prompt tokens {n!r} outside [{lo}, {hi}]")
    src, want = (doc.get("tokenizer") or {}).get("name"), entry.get("hf_path")
    if not want or src != want:
        p.append(f"tokenizer {src!r} is not V's registry hf_path {want!r}")
    return p


def cmd_capacity(a) -> int:
    """S35-P2 scope 6: the shipped (shrink OFF) arm's mx.get_peak_memory high-water with two retained ~255K sessions."""
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a capacity record is never overwritten)")
        refuse_s34_record(out)
        doc, cap_sha = load_frozen(a.capacity, SCHEMA_CAPACITY)
        bad = capacity_roster_problems(doc)
        if bad:
            raise Refused(f"the frozen capacity roster is not the registered layout: {'; '.join(bad[:5])}")
        wt, registry = Path(a.arm_worktree).resolve(), Path(a.registry).resolve()
        if registry != (wt / "main_models.yaml").resolve():
            raise Refused(f"--registry must be the arm worktree's main_models.yaml, got {portable(registry)}")
        if registry_shrink(registry) != "off":
            raise Refused(f"capacity runs on the shipped shrink OFF arm only ({CHANGED_KEY} is on in {portable(registry)})")
        rdoc, rentry = registry_entry(registry)
        bad = capacity_artifact_problems(doc, rentry)      # before any request (router checks included)
        if bad:
            raise Refused(f"capacity.json is not the registered near-cap workload: {'; '.join(bad[:5])}")
        if not (wt / TQ4_READER).is_file():
            raise Refused(f"arm worktree {portable(wt)} lacks {TQ4_READER} (the TQ4 route-counter reader)")
        pins = arm_pins(wt)
        pw = power_state()
        if pw["wattage_w"] != 140 or not pw["on_ac"] or (pw["battery_pct"] or 0) <= 20:
            raise Refused(f"power state {pw} (need 140 W AC, battery > 20 %)")
        prov, reader = _prov(), _reader()
        entry_router = check_router(prov, registry=registry, wt=wt, phase="max2")["block"]
        if not a.worker_log:
            raise Refused("--worker-log is required: the fresh file this run's worker logs to (its MLX_VLM_LOG_FILE)")
        wlog = Path(a.worker_log).resolve()
        if wlog.exists() and "Request completed" in wlog.read_text(errors="replace"):
            raise Refused(f"worker log {portable(wlog)} already records traffic (the capacity run needs a fresh log)")
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    reqs, rows, reasons = doc["requests"], [], []
    rec = {"schema": SCHEMA_CAPACITY_RESULT, "model": MODEL, "started": now(), "capacity": portable(Path(a.capacity).resolve()),
           "capacity_sha256": cap_sha, "roster_sha256": doc["roster_sha256"], "arm_worktree": portable(wt),
           "registry": portable(registry), "registry_sha256": sha256_file(registry), CHANGED_KEY: "off", "pins": pins,
           "instrument_sha256": sha256_file(__file__), "worker_log": portable(wlog), "label": CAP_LABEL, "unit": "GB",
           "source": "timings.peak_memory (mx.get_peak_memory()/1e9, as served)", "limit": CAP_LIMIT, "note": CAP_NOTE,
           "frozen_prompt_tokens": {r["id"]: r["frozen_prompt_tokens"] for r in reqs}, "rows": rows}

    def finish(status: str) -> int:
        rec["status"], rec["finished"] = status, now()
        if status == "pass":
            peaks = [x["timings"]["peak_memory"] for x in rows]
            rec["baseline_gb"] = peaks[0]
            rec["high_water_gb"] = max(peaks)
        else:
            rec["reasons"] = reasons
            rec.pop("baseline_gb", None)
            rec["high_water_gb"] = None      # never a number on an inconclusive attempt; rows stay as diagnostics
            rec["rows_note"] = "diagnostic telemetry of an inconclusive attempt, not a capacity reading"
        atomic_write(out, scrub(rec))
        say(f"capacity {status} -> {out}" + (f": high-water {rec['high_water_gb']} GB ({CAP_LABEL})" if status == "pass"
                                              else f": {reasons[:3]}"))
        return 0 if status == "pass" else 4

    def worker_pid():
        try:
            return _as_refused(prov, lambda prov: worker_facts(prov, rdoc))["pid"]
        except Refused as err:
            reasons.append(f"worker unobservable: {err}")
            return None

    watch = Watch(len(reqs), f"{wt.name}/capacity")
    watch.start()
    try:      # the attempt has started: from here every failure but an arm-check refusal is an inconclusive record
        warm = reqs[0]
        try:
            wres = send(warm, doc["bodies"][warm["body_sha256"]], a.timeout)
        except Exception as e:  # noqa: BLE001 — HTTP error / OOM on load, interrupted response (IncompleteRead), any
            watch.errors += 1
            rec["transport_error"] = f"{type(e).__name__}: {e}"
            reasons.append(f"{warm['id']}: warm-up failed (OOM on load / transport / interrupted response?): "
                           f"{type(e).__name__}: {e}")
            print(f"TRANSPORT: warm-up: {type(e).__name__}: {e}", file=sys.stderr)
            return finish("inconclusive")
        try:
            entry = check_arm(prov, reader, registry=registry, wt=wt, phase="max2", worker_log=wlog,
                              entry_block=entry_router, explicit_shrink=True)
            if entry["runtime_slice"].get(CHANGED_KEY) != "off":
                raise Refused(f"worker {CHANGED_KEY} {entry['runtime_slice'].get(CHANGED_KEY)!r} (the shipped state is off)")
            if answer_problems(wres):
                raise Refused(f"warm-up answer invalid: {answer_problems(wres)}")
            if f"session={warm['headers'][SESSION_HEADER]}" not in log_window(wlog, 0, log_size(wlog)):
                raise Refused(f"worker log {portable(wlog)} does not record the warm-up session (not the worker's INFO log)")
        except Refused as e:
            print(f"REFUSED: entry check: {e}", file=sys.stderr)
            return 2
        rec["entry"] = {k: v for k, v in entry.items()}
        rec["entry"]["worker"] = {k: v for k, v in entry["worker"].items() if k != "argv_raw"}
        epid = entry["worker"]["pid"]
        rows.append({"id": warm["id"], "request_sha256": warm["request_sha256"], **wres, "worker_pid": epid})
        say(f"capacity entry ok: worker pid {epid}; baseline peak {(wres.get('timings') or {}).get('peak_memory')} GB")
        for r in reqs[1:]:
            if r["idle_before_s"]:
                time.sleep(r["idle_before_s"])
            try:
                res = send(r, doc["bodies"][r["body_sha256"]], a.timeout)
            except Exception as e:  # noqa: BLE001 — an OOM / worker crash / interrupted response: recorded, never a number
                watch.errors += 1
                reasons.append(f"{r['id']}: transport / interrupted response (OOM / crash?): {type(e).__name__}: {e}")
                break
            res.pop("usage", None)
            rows.append({"id": r["id"], "request_sha256": r["request_sha256"], **res, "worker_pid": worker_pid()})
            watch.rows.append(res)
            say(f"{r['id']}: prompt {res['prompt_tokens']} cached {res['cached_tokens']} peak "
                f"{(res.get('timings') or {}).get('peak_memory')} GB finish {res['finish_reason']} wall {res['wall_s']} s")
        try:
            exit_ = check_arm(prov, reader, registry=registry, wt=wt, phase="max2", worker_log=wlog,
                              entry_block=entry_router, worker_entry=entry["worker"], explicit_shrink=True)
            rec["exit"] = {k: v for k, v in exit_.items()}
            rec["exit"]["worker"] = {k: v for k, v in exit_["worker"].items() if k != "argv_raw"}
        except Refused as e:
            reasons.append(f"exit check: {e}")
        reasons += capacity_problems(doc, rows, epid)
        cover, lines = shrink_off_scan(wlog, reqs)
        reasons += cover      # missing log coverage: the attempt is inconclusive
        rec["shrink_lines_in_worker_log"] = len(lines) if not cover else None
        if lines:
            reasons.append(f"{len(lines)} {SHRINK_MARK} line(s) in the worker log of the shrink OFF arm (first: {lines[0]!r})")
        return finish("inconclusive" if reasons else "pass")
    except Exception as e:  # noqa: BLE001 — any other failure of a started attempt: inconclusive, never a number
        reasons.append(f"attempt failed: {type(e).__name__}: {e}")
        return finish("inconclusive")
    finally:
        watch.stop.set()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("freeze")
    f.add_argument("--prompts-file", required=True)
    f.add_argument("--corpus-root", required=True)
    f.add_argument("--corpus-commit", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--prompts", type=int, default=2, help="A5 code prompts per length")
    r = sp.add_parser("run")
    r.add_argument("--requests", required=True)
    r.add_argument("--arm-worktree", required=True)
    r.add_argument("--registry", required=True)
    r.add_argument("--phase", required=True, choices=sorted(PHASES))
    r.add_argument("--out", required=True)
    r.add_argument("--worker-log", help="the fresh worker INFO log this phase's worker writes (its MLX_VLM_LOG_FILE); required")
    r.add_argument("--private-dir", help="where the unscrubbed answers go (never inside the published record or the arm)")
    # 131K-token prefill + 1024 tokens at a 2 tok/s floor, plus headroom (retries = 0)
    r.add_argument("--timeout", type=float, default=1800)
    r.add_argument("--profile", choices=(PROFILE_S34, PROFILE_S35), default=PROFILE_S34)
    r.add_argument("--requests-sha256", help=f"{PROFILE_S35}: the pinned sha256 of S34's requests.json")
    r.add_argument("--layer-lines-from", help=f"{PROFILE_S35}, shrink-ON arm: an S34 arm record (per-group line counts)")
    c = sp.add_parser("compare")
    c.add_argument("old")
    c.add_argument("new")
    c.add_argument("--requests", required=True)
    c.add_argument("--profile", choices=(PROFILE_S34, PROFILE_S35), default=PROFILE_S34)
    c.add_argument("--requests-sha256", help=f"{PROFILE_S35}: the pinned sha256 of S34's requests.json")
    c.add_argument("--proof", help=f"{PROFILE_S35}: the prove-arms record")
    s = sp.add_parser("smoke")
    s.add_argument("--worktree", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--timeout", type=float, default=900)
    s.add_argument("--ready-timeout", type=float, default=1800)
    pa = sp.add_parser("prove-arms")
    pa.add_argument("--old-worktree", required=True)
    pa.add_argument("--new-worktree", required=True)
    pa.add_argument("--out", required=True)
    pa.add_argument("--main-sha", required=True, help="the stack repository's main sha (resolved once by the runner)")
    fc = sp.add_parser("freeze-capacity")
    fc.add_argument("--requests", default=str(S34_REQUESTS), help="S34's frozen requests.json (corpus commit + sha)")
    fc.add_argument("--corpus-root", required=True, help="a git checkout holding the S34 corpus commit")
    fc.add_argument("--out", required=True)
    fc.add_argument("--tokenizer", default=V_TOKENIZER)
    fc.add_argument("--tokenizer-revision")
    fc.add_argument("--tokenizer-factory", help="module:callable returning a tokenizer for the name (test seam)")
    fc.add_argument("--target-tokens", type=int, default=CAP_TARGET_TOKENS)
    fc.add_argument("--window-chars", type=int, default=CAP_WINDOW_CHARS)
    ca = sp.add_parser("capacity")
    ca.add_argument("--capacity", required=True)
    ca.add_argument("--arm-worktree", required=True)
    ca.add_argument("--registry", required=True)
    ca.add_argument("--worker-log")
    ca.add_argument("--out", required=True)
    # 255K-token prefill (twice resident) + 1024 tokens at a 2 tok/s floor, plus headroom (retries = 0)
    ca.add_argument("--timeout", type=float, default=3600)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "compare": cmd_compare, "smoke": cmd_smoke, "prove-arms": cmd_prove_arms,
            "freeze-capacity": cmd_freeze_capacity, "capacity": cmd_capacity}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
