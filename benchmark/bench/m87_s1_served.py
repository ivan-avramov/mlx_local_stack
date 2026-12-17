"""M87 stage 1 served instruments I2 (criterion 3) and I3 (criterion 4) -- spec `m87-s1 measure` v0.2.4 (criteria 2-4 of the
stage 1 spec v0.3.3). Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V), served through the stack as it ships
(registry -> mlx-serve router :8000 -> mlx-vlm worker), on serial text APC.

Identity level: SERVED RESPONSE identity (sha256 of the raw reasoning, content and tool-call fields, completion tokens, finish
reason; the chat API returns no token ids). Strict token identity (3(b)) is I1's (`benchmark/spikes/m87_s1_transient.py`).

Arms (four worktrees under $STACK_WORKDIR, each ONE local commit on the base = this repository's HEAD):
  old   gitlinks -> today's forks (mlx-vlm 4cd6fd40 / mlx-serve 19159d1); registry unchanged
  new1  gitlinks -> the stage 1 forks (m87/s1: mlx-vlm b46be0cd / mlx-serve f1e0dfc); V gains apc_max_hot 1, apc_memory_limit_gb 45
  new2  as new1 with apc_max_hot 2, apc_memory_limit_gb 45
  new4  as new1 with apc_max_hot 4 and NO apc_memory_limit_gb (the worker's default = the device working set: "ample")
Every served arm runs with APC_ENABLED=1 MLX_VLM_SERIAL_TEXT_APC=1 APC_DEFAULT_TENANT=m87s1 APC_DISK_ENABLED=0 on the launch
line (recorded; checked in the router and worker environments and against the worker's own `apc` block before the first
request), MLX_VLM_CACHE_SESSION_MAX=1, a lean router, M50 ownership as W4 (`bench.m86_w4_served.Live`, reused unchanged).

  make-arms  --out-dir <dir under $STACK_WORKDIR> [--base <rev>] [--no-sync]
  prove-arms --arms-dir <dir> --out <proof.json> [--base <rev>]          (git facts only; before any router)
  freeze     --out <schedule.json> --warm-budget-bytes B --warm-bytes-per-token W [--base <rev>] [--tokenizer-factory m:c]
             (writes <schedule.json> + <schedule.json>.ids.json.gz (templated token ids, sha-bound) + <schedule.json>.table.md
             (the per-request per-arm expectation table, for the review before any run))
  run        --arm old|new1|new2|new4 --arm-worktree <dir> --schedule <s> --proof <p> --out <arm.json> [--limit N]
             [--timeout S] [--ready-timeout S] [--worker-log <path>] [--tokenizer-factory m:c]
             (V's tokenizer at the schedule's recorded revision: each body is built from the arm's own served replies and
             templated before it is sent, for its prefix fingerprint)
  compare    --old <f> --new1 <f> --new2 <f> --new4 <f> --schedule <s> --proof <p> --out <verdict.json>
             [--tokenizer-factory m:c]  (V's tokenizer, default from the local HF cache at the schedule's revision: the
             retained history renderings of the exact bound; unavailable -> the stricter prompt-only bound, recorded)
  freeze-capacity --s35 <benchmark/results/m76/shrink-off-s35/capacity.json> --out <capacity.json> [--tokenizer-factory m:c]
             (S35's sizes / structure / session headers, fresh media-free corpus windows; V's config.json for the
             media placeholder token ids)
  capacity   --arm new1|new2 --arm-worktree <dir> --capacity <c> --proof <p> --calibration <I1 run record> --out <cap.json>
             [--timeout S] [--ready-timeout S] [--worker-log <path>]

Exit codes.
  make-arms / prove-arms / freeze / freeze-capacity: 0 written; 2 refused (nothing written; make-arms names the arms made).
  run: 0 arm recorded; 2 refused BEFORE a router was launched (nothing written); 1 ABORTED after launch (transport / HTTP
       error, an M50 / ownership fault, a changed worker pid, a malformed response, a request without its route line, a
       request the worker's /metrics cannot attribute, a replaced worker log) -> <out>.aborted.json, never a verdict. The
       router is stopped in every case it was launched.
  compare: 0 PASS; 3 FAIL; 4 INCONCLUSIVE (an undersized / empty set, a repeat difference, missing telemetry, a late cancel,
       an expectation of today's stack (old) not holding, a token-parity mismatch: a row whose worker prompt_tokens differs
       from the driver's templated length of the body it sent makes every check consuming it INCONCLUSIVE, listed with both
       numbers under `token_parity`); 5 VOID (`bypass` on any request of any arm); 2 refused (records,
       schedule, ids or proof inconsistent: a missing / extra row, a digest not hashing its identity or missing, a sent
       body that is not its frozen template filled with the arm's own recorded replies, a prefix fingerprint that is not
       its templated ids' prefix, a `--limit` smoke record).
  capacity: 0 gate PASS; 3 gate FAIL (a window's total-resident upper bound above the limit, an OOM / transport error);
       4 INCONCLUSIVE (missing telemetry, a failed fence, a report limit other than the arm's); 5 VOID (the I1 allocator
       calibration did not catch its edge-invisible spike, or is missing); 2 refused before launch; 1 aborted (ownership /
       attribution fault, and a changed worker pid: the request bracket aborts before the gate sees it -- nonzero, never
       PASS). The record (gate + the recorded capacity numbers) is written in every case but 2 (an abort writes
       <out>.aborted.json).

Multi-turn bodies carry the served reply (spec v0.2.2): the frozen schedule holds each request's user / tool text, seed and
sampling, with every earlier assistant turn as a placeholder (`{"role": "assistant", "carry": <request id>}`; a tool
result's `{"role": "tool", "carry_call": <request id>}`); `run` replaces each with the assistant message exactly as this arm
served that request in the same worker process -- its content and tool calls as served, never its reasoning (v0.2.3:
the server's canonical retention renders the turn from its content with thinking stripped) -- so the bodies are per arm. A request is compared across arms only when the body it was sent (its whole history) is identical on
both. The frozen ids sidecar holds the templated ids with every carried reply empty (nominal); the part of a request's ids
no reply can change (`fixed_len`) is checked at run time before the request is sent, and each row records the rest of its
templated ids (`prompt_ids_tail`) so `compare` re-derives its fingerprint.

Rendering = the server's (v0.2.3): every templated prompt uses the template kwargs the worker applies to these bodies
(`served_template_kwargs`, resolved from V's committed registry entry -- the deployed `reasoning_effort` the worker
defaults to when a body omits it -- recorded in the schedule and re-derived from each arm's entry before its run).
Converging turns (v0.2.3): each turn asks for a short answer; a continuation carrying a reply that did not converge
(`finish_reason` not `stop` / `tool_calls`, or an empty content) is no control: every comparison consuming it is
INCONCLUSIVE with that reason, and `compare` reports how many (`non_controls`).

The exact bound (v0.2.4): a request's restored boundary / cached_tokens is at most its longest common prefix with any
earlier request of its case and process -- that request's sent ids (+ its generated span where its whole prompt is
contained) OR its retained history rendering (its messages + its carried reply as the next request carries it, through
`templated_ids`' normaliser and the schedule's kwargs, no generation prompt: the server's canonical retention) -- +
HI_SLACK. `compare` derives the renderings with V's tokenizer only after it reproduces every recorded sent id list;
otherwise the prompt-only bound applies (stricter), recorded under `exact_bound`.

I3's roster (v0.2.4): S35-P2's committed bodies are not replayed (one holds literal media placeholders, served cold outside
APC); every chat (A, B, C) is built with S35's builders and sizes from a fresh window of S35's corpus whose V-tokenized
ids hold no media placeholder token id of V's config (`MEDIA_CONFIG_KEYS`); a window holding one is refused (recorded under
`refused_windows`) and the chat's next disjoint draw taken; every frozen chat's check is recorded under `media_check`.

Per-request prefill / decode rates (spec v0.2.1): each row records the worker's `prefill_tok_s` / `decode_tok_s` beside
`cached_tokens`; `compare` reports them per arm with the arm's run order and power state, descriptive only, never in a
verdict.

Values chosen here (the spec does not fix them; listed in the implementer report):
  MAX_TOKENS 8192 per request (the reply budget); --timeout default 4424 s = ceil(1.5 x (262144 / 200 + 8192 / 5)) (floor
  prefill 200 tok/s, floor decode 5 tok/s, headroom 1.5); SEED_BASE 8700 (`rowschema.sample_seed(request id, 0, base)`); case sizes (templated tokens):
  ALT 32768 (chat B: + CHAT_STEP), MEDIUM 16384 (edit / branch / shared prefix; H adds CHAT_STEP code of its own after G's
  prefix), SMALL 8192 (tool / cancel / the crossing's other chat), CROSS_T1 T - MAX_TOKENS - 2048 with CROSS_ADD
  MAX_TOKENS + 4096 code tokens in its turn 2; the pressure chats N + i * CHAT_STEP (i = 0, 1, 2), N = ceil(1.25 * warm budget / (3 * warm bytes per prompt
  token)) (both inputs from the designer's measured numbers, recorded), refused above the 262 144 cap; CHAT_STEP 24576 (> BOUNDARY_SLACK + 2 x REPLY_SPAN) so no
  two chats of a case can share a retained boundary length (the fork's loss record names only `chat_boundary`: the freeze
  refuses overlapping per-chat retained-boundary windows); BOUNDARY_SLACK 4096 tokens (two interior-checkpoint intervals of
  2048) below a reuse source's common prefix; the upper bound `compare` enforces is exact, from the recorded ids
  (`exact_hi`: the longest common prefix with any earlier request of the case in that process, extended by that
  request's completion_tokens only where the whole earlier prompt is matched, or with that request's retained history
  rendering (v0.2.4), + HI_SLACK 64 tokens, a generated token
  matching the template); the frozen `hi` is the freeze-time estimate shown in the table (+ REPLY_SPAN = MAX_TOKENS +
  HI_SLACK per carried reply, + one for the source's generation, only where the match can reach a carried reply);
  minimum compared sets
  MIN_A = MIN_C = 8, of the (c) set MIN_C_REUSE 3 rows reusing a cache on both arms (predicted at freeze: the single-chat
  continuations edit/E/t2, branch/F/t2, tool/D/t2, tool/D/t3 -- old nominally `live` there); carried: content + tool
  calls (CARRIED_FIELDS); converged: CONVERGED; the short-answer turn texts (Q_SUFFIX, T2_USER, TOOL_T3_USER,
  EDIT_SUFFIX, BRANCH_USER, RETURN_USER, SHARED_Q, TOOL_USER); the cancel after 8
  streamed content chunks, worker cleanup awaited 120 s; `POST /v1/cache/reset` on the worker between cases (identical on
  every arm); APC_DEFAULT_TENANT `m87s1` on every arm; --ready-timeout 300 s (capacity: --timeout 3600 s, unchanged);
  v0.2.4: CAP_WINDOW_SEEDS A 3511 / B 3512 / C 3503 (C's earlier seed), CAP_WINDOW_TRIES 200 draws per chat,
  MEDIA_CONFIG_KEYS (the worker's image / video id / index set plus vision start / end and audio); S35's warm-up body
  (no corpus text) kept and checked.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import m86_w4_served as W  # noqa: E402  (reused unchanged: arms helpers, Live, corpus, sampling)
from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

Abort = W.Abort
MODEL = W.MODEL
ROUTER, ROUTER_PORT = W.ROUTER, W.ROUTER_PORT
REGISTRY = W.REGISTRY
SUBMODULES = W.SUBMODULES
GATE_T = W.GATE_T
OLD_PINS = {"vlm": "4cd6fd40", "serve": "19159d1"}
NEW_PINS = {"vlm": "274a5fe0", "serve": "f1e0dfc"}
ARMS = ("old", "new1", "new2", "new4")
NEW_ARMS = ("new1", "new2", "new4")
LIMITED_ARMS = ("new1", "new2")
ARM_PIN = {"old": OLD_PINS, "new1": NEW_PINS, "new2": NEW_PINS, "new4": NEW_PINS}
LIMIT_GB = 45
DISK_TIER_KEYS = frozenset({"disk_bytes", "disk_max_bytes", "disk_pending_bytes", "disk_queue_max_bytes", "disk_evictions",
                            "disk_files", "disk_blocks_indexed", "disk_exact_indexed"})
ARM_KEYS = {"old": {}, "new1": {"apc_max_hot": 1, "apc_memory_limit_gb": LIMIT_GB},
            "new2": {"apc_max_hot": 2, "apc_memory_limit_gb": LIMIT_GB}, "new4": {"apc_max_hot": 4}}
POLICY_KEYS = ("apc_max_hot", "apc_memory_limit_gb")
LIMIT_BYTES = LIMIT_GB * (1 << 30)          # the worker reads the key as GiB (int(limit_gb * (1 << 30)))
TENANT = "m87s1"
APC_ENV = {"APC_ENABLED": "1", "MLX_VLM_SERIAL_TEXT_APC": "1", "APC_DEFAULT_TENANT": TENANT, "APC_DISK_ENABLED": "0"}
SCHEMA_PROOF = "m87-s1-served-proof/1"
SCHEMA_SCHEDULE = "m87-s1-served-schedule/1"
SCHEMA_IDS = "m87-s1-served-ids/1"
SCHEMA_ARM = "m87-s1-served-arm/1"
SCHEMA_VERDICT = "m87-s1-served-verdict/1"
SCHEMA_CAPACITY = "m87-s1-capacity-requests/1"
SCHEMA_CAPACITY_RESULT = "m87-s1-capacity-result/1"
SCHEMA_S35_CAPACITY = "s35-capacity-requests/1"
MAX_TOKENS = 8192            # I2's reply budget (v0.2.3: turns converge; the W4 / S35 bodies keep their own 512)
SEED_BASE = 8700
KV_CAP = 262_144
# --timeout default, derived (AGENTS: max generation / floor decode rate + headroom; a cold prefill up to the cap at the
# floor prefill rate added): ceil(1.5 * (262144 / 200 + 8192 / 5)) = 4424 s
DECODE_FLOOR_TOK_S = 5.0
PREFILL_FLOOR_TOK_S = 200.0
TIMEOUT_HEADROOM = 1.5
REQUEST_TIMEOUT_S = math.ceil(TIMEOUT_HEADROOM * (KV_CAP / PREFILL_FLOOR_TOK_S + MAX_TOKENS / DECODE_FLOOR_TOK_S))
ALT, MEDIUM, SMALL = 32768, 16384, 8192
CROSS_T1 = GATE_T - MAX_TOKENS - 2048     # turn 1 + its whole reply budget stays below T
CROSS_ADD = MAX_TOKENS + 4096             # turn 2 crosses T even with an empty carried reply
PRESSURE_FACTOR = 1.25
PRESSURE_MIN = 32768
LOOKAHEAD = W.LOOKAHEAD
BOUNDARY_SLACK = 4096
HI_SLACK = 64
MIN_A = MIN_C = 8
MIN_C_REUSE = 3
REPLY_SPAN = MAX_TOKENS + HI_SLACK
# two chats of a case never share a retained boundary length: a chat's window spans BOUNDARY_SLACK below its prompt to
# two reply spans above it (one carried reply + its own generation), so the step exceeds BOUNDARY_SLACK + 2 * REPLY_SPAN
CHAT_STEP = 24576
CARRIED_FIELDS = ("content", "tool_calls")    # v0.2.3: what the server's canonical retention renders (thinking stripped)
CONVERGED = {"stop": "content", "tool_calls": "tool_calls"}   # finish_reason -> the reply field that must be non-empty
CANCEL_AFTER_CHUNKS = 8
CANCEL_CLEANUP_S = 120
ECHO = s34.CAP_ECHO          # the capacity roster's S35 extension only (I3); I2's multi-turn bodies carry the served reply
T3_USER = "Which of those would you refactor first, and why? Answer in two sentences."     # the capacity roster (I3)
# I2's turns ask for short answers about the code shown, so every reply finishes inside MAX_TOKENS (v0.2.3)
Q_SUFFIX = "\n\nIn one sentence: what does this code do?"
T2_USER = "Name the single most important function in that code. Reply with its name only."
TOOL_T3_USER = "Is that function safe to call from two threads at once? Answer yes or no, then at most one sentence."
EDIT_SUFFIX = "\n\nName one bug in this code in one sentence, or reply \"none\"."
BRANCH_USER = "Instead, name the function above that is hardest to test. Reply with its name only."
RETURN_USER = "Good. Now give a one-sentence summary for a code reviewer."
SHARED_Q = ("\n\nIn one sentence: what does this code do?",
            "\n\nWhich function here is the hardest to test? Reply with its name only.")
SHARED_MORE = "\n\nAnd here is the code that calls it:\n\n"
TOOL_USER = ("First call the get_weather tool for Paris. Then, once you have the weather, say in one sentence what the "
             "following code does.\n\n")
TOOL_CALL = {"id": "call_m87_weather_0", "type": "function",
             "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})}}
TOOL_RESULT = json.dumps({"city": "Paris", "temp_c": 18, "sky": "clear"})
CASES = ("alt", "pressure", "edit", "branch", "shared_prefix", "tool", "cancel", "crossing")
CONVERSIONS = ("compact", "restore")
REASONS = ("evicted", "rewound", "conversion_failed", "abnormal_exit", "reset")
ROUTES = ("cold", "live", "apc")
IDENTITY_KEYS = ("completion_tokens", "content_sha256", "finish_reason", "reasoning_sha256", "tool_calls_sha256")
ROUTE_RE = re.compile(r"SABLE_APC request=(\S+) route=(\S+) restored_tokens=(\d+)(?: prefill_tokens=(-?\d+))?"
                      r"(?: layers=(\d+))?(?: replayed_tokens=(-?\d+))?(?: reason=(\S+))?")
MEMORY_RE = re.compile(r"SABLE_APC request=(\S+) memory (\{.*\})\s*$")
ATTEMPT_RE = re.compile(r"^SABLE_MODEL_ATTEMPT id=(\S+)")
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_VOID = 0, 1, 2, 3, 4, 5
VERDICT_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "VOID": EXIT_VOID}


def say(msg: str) -> None:
    s34.say(msg)


def git(args, cwd, *, check=True) -> str:
    return s34.git(args, cwd, check=check)


def write_new(path: Path, doc) -> None:
    W.write_new(Path(path), doc)


def instrument_defaults() -> dict:
    return {"old": OLD_PINS, "new": NEW_PINS, "limit_gb": LIMIT_GB, "tenant": TENANT}


def combine(verdicts) -> str:
    vs = list(verdicts)
    return ("VOID" if "VOID" in vs else "FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS")


# ===================================================================================================== registry edits
def arm_registry_text(base_text: str, arm: str) -> str:
    """The arm's registry text: the base with V's policy keys inserted after its `max_kv_cache_size:` line (text-level, so
    every comment and every other byte stays); old is the base."""
    keys = ARM_KEYS[arm]
    if not keys:
        return base_text
    lines = base_text.splitlines(keepends=True)
    s, e = W.v_entry_span(lines)
    if any(re.match(r"\s+apc_(max_hot|memory_limit_gb)\s*:", lines[i]) for i in range(s, e)):
        raise Refused(f"{MODEL} entry already carries a serial APC policy key on the base")
    hits = [i for i in range(s, e) if re.fullmatch(r"\s+max_kv_cache_size:\s*\d+\s*(#.*)?", lines[i].rstrip("\n"))]
    if len(hits) != 1:
        raise Refused(f"{MODEL} entry: {len(hits)} `max_kv_cache_size:` lines (need exactly one)")
    i = hits[0]
    pad = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    if not lines[i].endswith("\n"):
        lines[i] += "\n"
    lines[i + 1:i + 1] = [f"{pad}{k}: {v}\n" for k, v in keys.items()]
    return "".join(lines)


def registry_change_problems(base_text: str, arm_text: str, arm: str) -> list:
    """Parsed, the arm registry differs from the base in exactly the arm's policy keys on V (nothing for old)."""
    import yaml  # lazy
    try:
        b, a = yaml.safe_load(base_text), yaml.safe_load(arm_text)
    except yaml.YAMLError as e:
        return [f"{arm}: a registry does not parse ({type(e).__name__})"]
    try:
        vb, va = W._v_of(b, "base"), W._v_of(a, arm)
    except Refused as e:
        return [str(e)]
    p = []
    present = [k for k in POLICY_KEYS if k in vb]
    if present:
        p.append(f"base V entry already carries {present}")
    want = ARM_KEYS[arm]
    got = {k: va[k] for k in POLICY_KEYS if k in va}
    for k, v in want.items():
        x = got.get(k)
        if type(x) is not int or x != v:
            p.append(f"{arm}: V {k}={x!r} (need the integer {v})")
    extra = sorted(set(got) - set(want))
    if extra:
        p.append(f"{arm}: V carries {extra} (the arm sets only {sorted(want)})")
    rest = s34._ydiff(vb, {k: x for k, x in va.items() if k not in POLICY_KEYS})
    if rest:
        p.append(f"{arm}: V entry differs beyond the policy keys: {rest[:5]}")
    others = s34._ydiff({k: v for k, v in b.items() if k != "models"}, {k: v for k, v in a.items() if k != "models"})
    if others:
        p.append(f"{arm}: registry differs outside models: {others[:5]}")
    mb = [x for x in b.get("models") or [] if not (isinstance(x, dict) and x.get("name") == MODEL)]
    ma = [x for x in a.get("models") or [] if not (isinstance(x, dict) and x.get("name") == MODEL)]
    if mb != ma:
        p.append(f"{arm}: another model entry differs ({s34._ydiff(mb, ma)[:3]})")
    return p


# ========================================================================================================= make-arms
def fork_shas_all(repo: Path) -> dict:
    """{"old": {gitlink: sha}, "new": {gitlink: sha}} resolved in the sibling forks."""
    return {"old": W.fork_shas(repo, OLD_PINS["vlm"], OLD_PINS["serve"]),
            "new": W.fork_shas(repo, NEW_PINS["vlm"], NEW_PINS["serve"])}


def arm_shas(shas: dict, arm: str) -> dict:
    return shas["old"] if arm == "old" else shas["new"]


def make_arm(repo: Path, base: str, wt: Path, arm: str, shas: dict, *, sync: bool) -> str:
    """One arm worktree at the base, each fork cloned from its sibling at the arm's pin, gitlinks + registry as ONE commit
    (an empty commit when nothing differs from the base: old on a base already at today's pins)."""
    links = arm_shas(shas, arm)
    git(["worktree", "add", "--detach", str(wt), base], repo)
    for sub, sibling in SUBMODULES:
        dst = wt / sub
        if dst.exists() and any(dst.iterdir()):
            raise Refused(f"{portable(dst)} is not empty after worktree add")
        if dst.exists():
            dst.rmdir()
        W._run(["git", "clone", "--quiet", "--no-checkout", str(repo.parent / sibling), str(dst)], wt)
        W._run(["git", "checkout", "--quiet", "--detach", links[sub]], dst)
        git(["update-index", "--cacheinfo", f"160000,{links[sub]},{sub}"], wt)
    base_text = git(["show", f"{base}:{REGISTRY}"], wt)
    text = arm_registry_text(base_text, arm)
    if text != base_text:
        (wt / REGISTRY).write_text(text)
        git(["add", REGISTRY], wt)
    keys = ", ".join(f"{k} {v}" for k, v in ARM_KEYS[arm].items()) or "registry unchanged"
    msg = (f"chore(stack): M87 s1 served arm {arm} for {MODEL} (local arm commit, never main): gitlinks -> mlx-vlm "
           f"{links['src/mlx-vlm'][:8]} / mlx-serve {links['src/mlx-serve'][:8]}; {keys}")
    git(["commit", "--quiet", "--allow-empty", "-m", msg], wt)
    dotenv = repo / ".env"
    if dotenv.exists() and not (wt / ".env").exists():
        (wt / ".env").symlink_to(dotenv)
    if sync:
        W._run(["uv", "sync", "--frozen"], wt)
    return git(["rev-parse", "HEAD"], wt).strip()


def cmd_make_arms(a) -> int:
    repo = Path(a.repo).resolve()
    made = []
    try:
        out = Path(a.out_dir).resolve()
        wd = paths.stack_workdir(required=True).resolve()
        if not (out == wd or str(out).startswith(str(wd) + os.sep)):
            raise Refused(f"--out-dir {portable(out)} is not under $STACK_WORKDIR")
        base = W.full_sha(repo, a.base)
        shas = fork_shas_all(repo)
        for arm in ARMS:
            if (out / arm).exists():
                raise Refused(f"{portable(out / arm)} exists (arms are made once)")
        for arm in ARMS:
            head = make_arm(repo, base, out / arm, arm, shas, sync=not a.no_sync)
            made.append({"arm": arm, "worktree": portable(out / arm), "head": head})
            say(f"arm {arm}: {portable(out / arm)} at {head[:12]}")
    except (Refused, OSError, ValueError, subprocess.SubprocessError, paths.MissingWorkdirError) as e:
        print(f"REFUSED: {e}" + (f" (arms made so far: {made})" if made else ""), file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps({"base": base, "gitlinks": shas, "arms": made}))
    return EXIT_PASS


# ======================================================================================================== prove-arms
def base_gitlinks(wt: Path, base: str) -> dict:
    return {sub: git(["rev-parse", f"{base}:{sub}"], wt).strip() for sub, _ in SUBMODULES}


def arm_proof(wt: Path, arm: str, base: str, shas: dict) -> dict:
    """Git facts of one arm: clean, forks checked out as pinned, ONE parent = base, gitlinks = the arm's pins, the tree diff
    exactly the moved gitlinks (+ main_models.yaml for new*), the registry change exactly the arm's keys."""
    pins = s34.arm_pins(wt)
    head = pins["head"]
    if pins["parents"] != [base]:
        raise Refused(f"{arm}: HEAD {head[:12]} parents {[p[:12] for p in pins['parents']]} (need exactly the base {base[:12]})")
    want_links = arm_shas(shas, arm)
    links = {k: v["gitlink"] for k, v in pins["submodules"].items()}
    if links != want_links:
        raise Refused(f"{arm}: gitlinks {links} != the arm's pins {want_links}")
    blinks = base_gitlinks(wt, base)
    entries = W.diff_entries(wt, base, head)
    want = sorted([s for s, _ in SUBMODULES if blinks[s] != want_links[s]] + ([REGISTRY] if ARM_KEYS[arm] else []))
    if sorted(e["path"] for e in entries) != want:
        raise Refused(f"{arm}: the tree diff base -> arm is {sorted(e['path'] for e in entries)}, not exactly {want}")
    for e in entries:
        if e["path"] == REGISTRY:
            if e["status"] != "M" or e["mode_old"] != e["mode_new"] or e["mode_new"] != "100644":
                raise Refused(f"{arm}: {REGISTRY} change {e} (need a content-only modification)")
        elif e["status"] != "M" or e["mode_old"] != "160000" or e["mode_new"] != "160000" or e["new"] != want_links[e["path"]]:
            raise Refused(f"{arm}: gitlink change {e} (need a gitlink -> gitlink move to {want_links[e['path']][:12]})")
    bt, at = s34._blob(wt, base, REGISTRY), s34._blob(wt, head, REGISTRY)
    if sha256_file(wt / REGISTRY) != sha256_bytes(at):
        raise Refused(f"{arm}: worktree {REGISTRY} differs from its committed blob")
    if not ARM_KEYS[arm] and at != bt:
        raise Refused(f"{arm}: {REGISTRY} differs from the base (old keeps it unchanged)")
    bad = registry_change_problems(bt.decode("utf-8"), at.decode("utf-8"), arm)
    if bad:
        raise Refused("; ".join(bad))
    return {"arm": arm, "worktree": portable(wt), "head": head, "parents": pins["parents"], "tree_diff": entries,
            "gitlinks": links, "registry_sha256": sha256_bytes(at), "policy_keys": dict(ARM_KEYS[arm]), "pins": pins}


def prove(arms_dir: Path, base: str, shas: dict) -> dict:
    arms = {arm: arm_proof((arms_dir / arm).resolve(), arm, base, shas) for arm in ARMS}
    heads = [arms[x]["head"] for x in ARMS]
    if len(set(heads)) != len(heads):
        raise Refused(f"two arms share a head: {heads}")
    return {"schema": SCHEMA_PROOF, "status": "ok", "at": s34.now(), "model": MODEL, "base": base, "gitlinks": shas,
            "arm_keys": ARM_KEYS, "instrument_defaults": instrument_defaults(), "arms": arms}


def cmd_prove_arms(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a proof is never overwritten)")
        repo = Path(a.repo).resolve()
        base = W.full_sha(repo, a.base)
        proof = prove(Path(a.arms_dir).resolve(), base, fork_shas_all(repo))
    except (Refused, OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, proof)
    print(json.dumps({"out": str(out), "base": proof["base"], "heads": {k: v["head"] for k, v in proof["arms"].items()}}))
    return EXIT_PASS


def load_proof(path) -> tuple[dict, str]:
    proof, sha = W.load_json_sha(path)
    if proof.get("schema") != SCHEMA_PROOF or proof.get("status") != "ok":
        raise Refused(f"{path}: not an ok {SCHEMA_PROOF} proof")
    return proof, sha


# ============================================================================================================ freeze
SERVED_NORMALISER = "mlx_vlm.server.request_normalization._chat_message_to_prompt"


def served_messages(messages: list) -> list:
    """The messages as the served path templates them: each one through the pinned mlx_vlm's own per-message normaliser
    (tool-call `arguments` JSON strings parsed into objects, thinking stripped from prior assistant content,
    `reasoning_content` / `tool_call_id` / `name` kept). Lazy: mlx_vlm is heavy. Refused when it cannot be imported."""
    try:
        from mlx_vlm.server.request_normalization import _chat_message_to_prompt  # noqa: E402  lazy: heavy
    except ImportError as e:
        raise Refused(f"the served message normaliser {SERVED_NORMALISER} cannot be imported: {e}") from e
    return [_chat_message_to_prompt(json.loads(json.dumps(m))) for m in messages]


SERVED_ALIGNMENT = "mlx_vlm.prompt_utils.get_cache_alignment_kwargs"


def served_template_kwargs(entry: dict) -> dict:
    """The chat-template kwargs the worker applies to an I2 body (which sends `enable_thinking: true` and omits every
    reasoning field), from V's committed registry entry, as the served path builds them: `_build_gen_args` (the request's
    enable_thinking also sets `reasoning`; the registry `generation_defaults` fill each field the body omits --
    `reasoning_effort`, `thinking_budget`), then `GenerationArguments.to_template_kwargs` (`reasoning_effort` also as its
    `reasoning_strength` alias), then the cache-alignment kwargs the serial / prefix path adds (the pinned mlx_vlm's own,
    lazily imported). V's template defaults an absent effort to xhigh and renders an extra system block for it: without
    the deployed effort every templated prompt is 42 tokens off (the L23 smoke). Refused when the alignment kwargs cannot be
    imported."""
    gd = entry.get("generation_defaults") if isinstance(entry, dict) else None
    gd = gd if isinstance(gd, dict) else {}
    kw = {"enable_thinking": True, "reasoning": True}
    eff = gd.get("reasoning_effort")
    if eff is not None:
        kw["reasoning_effort"] = kw["reasoning_strength"] = eff
    if gd.get("thinking_budget") is not None:
        kw["thinking_budget"] = gd["thinking_budget"]
    try:
        from mlx_vlm.prompt_utils import get_cache_alignment_kwargs  # noqa: E402  lazy: heavy
    except ImportError as e:
        raise Refused(f"the served cache-alignment kwargs {SERVED_ALIGNMENT} cannot be imported: {e}") from e
    kw.update(get_cache_alignment_kwargs())
    return kw


def templated_ids(tok, messages: list, tools=None, template_kwargs: dict | None = None, *,
                  add_generation_prompt: bool = True) -> list:
    """V's chat template over the messages as the server normalises them (`served_messages`), generation prompt added
    (unless `add_generation_prompt=False`: a history rendering, v0.2.4), with the template kwargs the worker applies
    (`served_template_kwargs`; thinking on when none are given), tools when the request carries them -- their schema keys
    sorted as the served path sorts them before templating (the pinned mlx_vlm's own
    `prompt_utils._sort_tool_schema_keys`). Refused (named) when the template fails."""
    kw = {"enable_thinking": True, **(template_kwargs or {}), "tokenize": True,
          "add_generation_prompt": bool(add_generation_prompt)}
    if tools:
        try:
            from mlx_vlm.prompt_utils import _sort_tool_schema_keys  # noqa: E402  lazy: heavy
        except ImportError as e:
            raise Refused(f"the served tool-schema normaliser mlx_vlm.prompt_utils._sort_tool_schema_keys cannot be "
                          f"imported: {e}") from e
        kw["tools"] = _sort_tool_schema_keys(json.loads(json.dumps(tools)))
    msgs = served_messages(messages)
    try:
        ids = tok.apply_chat_template(msgs, **kw)
    except Exception as e:  # noqa: BLE001  any template failure (jinja2 TemplateError, a bad message) refuses, named
        raise Refused(f"V's chat template failed on the served-normalised messages: {type(e).__name__}: {e}") from e
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    if ids and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    return [int(x) for x in ids]


def lcp(a: list, b: list) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def code_text(tok, ids_all: list, n: int, seed: int, tag: str) -> str:
    """A seeded corpus slice of n tokens, decoded (W4's construction at a per-chat offset)."""
    if len(ids_all) < n + 2:
        raise Refused(f"corpus has {len(ids_all)} tokens, chat {tag} needs {n + 2}")
    off = random.Random(f"{seed}-{tag}-{n}").randint(0, len(ids_all) - n - 1)
    return tok.decode(ids_all[off: off + n])


def pressure_tokens(budget: int, per_token: int) -> int:
    if not (isinstance(budget, int) and budget > 0 and isinstance(per_token, int) and per_token > 0):
        raise Refused("--warm-budget-bytes and --warm-bytes-per-token must be positive integers (measured numbers)")
    return max(PRESSURE_MIN, math.ceil(PRESSURE_FACTOR * budget / (3 * per_token)))


def x(route, *, lo=0, hi=None, req=(), any_of=(), forbid=(), losses=(), forbid_losses=(), control=True, nominal=None):
    """One expectation cell: allowed routes, the boundary range [lo, hi] (cached_tokens the same), conversion windows
    required (all / any) and forbidden, loss reasons required and forbidden, transparency-control eligibility (new4) and the
    dry route model's nominal (route, boundary) (None: not predicted)."""
    return {"route": list(route), "lo": int(lo), "hi": hi, "require_windows": list(req), "require_any_windows": list(any_of),
            "forbid_windows": list(forbid), "require_losses": list(losses), "forbid_losses": list(forbid_losses),
            "control": bool(control), "nominal": nominal}


NEW_FORBID = ("conversion_failed", "abnormal_exit", "rewound")


def first_turn(arm_compacts: dict) -> dict:
    """A chat's first turn sharing no prefix with the case: cold everywhere (old bounds only); `arm_compacts` = {arm:
    True (the admission must compact another chat) / False (must not)}."""
    out = {"old": x(ROUTES, nominal=["cold", 0])}
    for arm in NEW_ARMS:
        c = arm_compacts.get(arm)
        out[arm] = x(["cold"], req=["compact"] if c else [], forbid=["compact", "restore"] if c is False else ["restore"],
                     forbid_losses=NEW_FORBID + (("evicted",) if arm == "new4" else ()), nominal=["cold", 0])
    return out


def reuse(lo: int, *, new1=("live", "apc"), new2=("live", "apc"), new4=("live", "apc"), restore=(), control=True,
          losses=None, lo_arms=NEW_ARMS, forbid_losses=NEW_FORBID, nominal=None) -> dict:
    """A turn reusing an earlier state of the case: old bounds only; new arms the given routes, `lo` on `lo_arms`, a restore
    required on `restore` arms. `nominal`: the dry route model's (route, boundary) on EVERY arm (old included) -- given only
    for a single-chat continuation at the retained boundary (the chat is the case's only one, so it stays hot on every arm,
    today's stack included)."""
    out = {"old": x(ROUTES, nominal=nominal)}
    for arm, routes in (("new1", new1), ("new2", new2), ("new4", new4)):
        fl = tuple(r for r in forbid_losses if not (losses and r in losses.get(arm, ()))) + (("evicted",) if arm == "new4"
                                                                                              else ())
        out[arm] = x(routes, lo=lo if arm in lo_arms else 0, req=["restore"] if arm in restore else [],
                     losses=(losses or {}).get(arm, ()), forbid_losses=fl, control=control, nominal=nominal)
    return out


RETAINED = ["live", "retained"]   # nominal: a continuation served live at the chat's retained boundary
PROBE_CALL = {"id": "call_m87_static_probe", "type": "function", "function": {"name": "probe", "arguments": "{}"}}
PROBE_REPLY = {"content": "␀␀", "reasoning": "␀", "tool_calls": [PROBE_CALL]}


def carry(rid: str) -> dict:
    """The placeholder of an earlier request's served assistant message."""
    return {"role": "assistant", "carry": rid}


def carry_tool(rid: str, content: str) -> dict:
    """The placeholder of a tool result answering the first tool call `rid` served (its id as served)."""
    return {"role": "tool", "carry_call": rid, "content": content}


def carries_of(messages: list) -> list:
    out = []
    for m in messages or []:
        for k in ("carry", "carry_call"):
            if isinstance(m, dict) and k in m and m[k] not in out:
                out.append(m[k])
    return out


def carried_message(reply: dict) -> dict:
    """The assistant message as the client sends it back (v0.2.3): its content and tool calls as served, never its
    reasoning -- the server's canonical retention (`mlx_vlm/server/openai.py` `_canonical_assistant_suffix`) renders the
    turn from its content with thinking stripped; carrying the reasoning back (V's template renders it into history)
    diverges every continuation below the retained boundary."""
    m = {"role": "assistant", "content": reply.get("content") or ""}
    if reply.get("tool_calls"):
        m["tool_calls"] = json.loads(json.dumps(reply["tool_calls"]))
    return m


def fill_messages(messages: list, replies: dict) -> list:
    """The template's messages with every placeholder replaced by the reply in `replies` ({request id: {content,
    reasoning, tool_calls}}). Refused when a carried reply is missing or a tool result has no served call to answer."""
    out = []
    for m in messages:
        if "carry" in m:
            r = replies.get(m["carry"])
            if not isinstance(r, dict):
                raise Refused(f"no served reply of {m['carry']} to carry")
            out.append(carried_message(r))
        elif "carry_call" in m:
            r = replies.get(m["carry_call"])
            calls = (r or {}).get("tool_calls") or []
            if not calls or not isinstance(calls[0], dict) or not calls[0].get("id"):
                raise Refused(f"{m['carry_call']} served no tool call with an id: its tool-result turn cannot be built")
            out.append({"role": "tool", "tool_call_id": calls[0]["id"], "content": m["content"]})
        else:
            out.append(json.loads(json.dumps(m)))
    return out


def fill_body(template: dict, replies: dict) -> dict:
    """The body an arm sends: the frozen template (seed, sampling, user / tool text) with its own served replies."""
    b = json.loads(json.dumps(template))
    b["messages"] = fill_messages(template.get("messages") or [], replies)
    return b


def hi_of(lcp_any: int, n_carried: int, fixed: int | None = None) -> int:
    """The frozen table's upper-bound ESTIMATE (reviewer's table and dry model only; `compare` enforces the exact bound of
    `exact_hi` from the recorded ids instead): the nominal common prefix with any earlier request of the case plus
    HI_SLACK, plus -- only when the request carries replies AND some earlier request matches past the fixed prefix (into
    a carried reply) -- each carried reply's span and the source's own generation. Where every earlier request diverges
    inside the fixed prefix (an edit before any carried reply), no reply can extend the match: lcp_any + HI_SLACK."""
    if not n_carried or (fixed is not None and lcp_any < fixed):
        return lcp_any + HI_SLACK
    return lcp_any + (n_carried + 1) * REPLY_SPAN + HI_SLACK


def sent_ids(f: dict, ids: dict, r: dict) -> list:
    """A row's templated ids as sent: the frozen fixed prefix + the recorded tail (record_problems verified the hash)."""
    tail = r.get("prompt_ids_tail")
    return list(ids[f["id"]][: f["fixed_len"]]) + (list(tail) if isinstance(tail, list) else [])


def generated_span(r: dict) -> int:
    """The tokens a request appended to its cached state: its recorded completion_tokens, or MAX_TOKENS when not recorded
    (a cancelled stream)."""
    c = (r.get("identity") or {}).get("completion_tokens")
    return c if isinstance(c, int) and 0 <= c <= MAX_TOKENS else MAX_TOKENS


def exact_hi(sdoc: dict, ids: dict, rows: dict, history: dict | None = None) -> dict:
    """{rid: (bound, source rid or None)} for one process of one arm, from the recorded token ids: the longest prefix the
    request shares with any state of an earlier request of its case in that process (the cache is reset between cases, the
    processes are separate workers) -- the common prefix with that request's sent ids, extended by its generated span only
    when the request contains the whole earlier prompt (the match can continue into the cached generation only past the
    earlier prompt's end), OR (spec v0.2.4) the common prefix with that request's retained history rendering
    (`history[g]`: its messages + its carried reply rendered as history, `history_renderings`; the server's canonical
    retention stores the turn so, and a continuation never contains the earlier prompt whole: its generation prompt
    renders differently as history) -- plus HI_SLACK. A restored boundary or cached_tokens above it reuses KV of a history
    the request does not have (stale KV). Without `history` (no tokenizer reproducing the recorded ids) the bound is the
    prompt-only one (stricter: never a PASS the full rule would not give)."""
    out, seen = {}, []
    case = None
    hist = history or {}
    for f in sdoc["requests"]:
        if f["case"] != case:
            case, seen = f["case"], []
        r = rows[f["id"]]
        tid = sent_ids(f, ids, r)
        best, src = 0, None
        for g, gid in seen:
            n = lcp(tid, gid)
            reach = n + (generated_span(rows[g]) if n == len(gid) else 0)
            if isinstance(hist.get(g), list):
                reach = max(reach, lcp(tid, hist[g]))
            if reach > best:
                best, src = reach, g
        out[f["id"]] = (best + HI_SLACK, src)
        seen.append((f["id"], tid))
    return out


class HistoryUnavailable(Exception):
    """The retained history renderings cannot be derived (no tokenizer, or one that does not reproduce the recorded ids)."""


def history_renderings(sdoc: dict, ids: dict, rows: dict, tok, template_kwargs: dict | None, memo: dict | None = None) \
        -> dict:
    """{rid: ids} for one process of one arm (spec v0.2.4): each served request's retained history rendering -- the body
    it was sent (its frozen template filled with this process's own recorded replies) + its own reply as the next request
    carries it (`carried_message`: content and tool calls, never reasoning), through `templated_ids`' normaliser, tools
    and the schedule's template kwargs, WITHOUT the generation prompt. A cancelled request (no reply) has none. Raises
    HistoryUnavailable when `tok` does not reproduce a row's recorded sent ids (a different tokenizer / template: its
    renderings would not be the server's)."""
    memo = {} if memo is None else memo
    replies = {rid: r["reply"] for rid, r in rows.items() if isinstance(r.get("reply"), dict)}
    out = {}
    for f in sdoc["requests"]:
        r, rep = rows.get(f["id"]), replies.get(f["id"])
        if r is None or f.get("kind") == "cancel" or rep is None:
            continue
        try:
            msgs = fill_messages((f.get("body") or {}).get("messages") or [], replies)
        except Refused as e:
            raise HistoryUnavailable(f"{f['id']}: {e}") from e
        tools = (f.get("body") or {}).get("tools")
        key = sha256_bytes(canon({"m": msgs, "t": tools, "r": carried_message(rep)}))
        if key not in memo:
            try:
                sent = templated_ids(tok, msgs, tools, template_kwargs)
                hist = templated_ids(tok, msgs + [carried_message(rep)], tools, template_kwargs, add_generation_prompt=False)
            except Refused as e:
                raise HistoryUnavailable(f"{f['id']}: {e}") from e
            memo[key] = (sha256_bytes(canon(sent)), hist)
        sent_sha, hist = memo[key]
        if sent_sha != sha256_bytes(canon(sent_ids(f, ids, r))):
            raise HistoryUnavailable(f"{f['id']}: the tokenizer does not reproduce the recorded sent ids")
        out[f["id"]] = hist
    return out


def retained_windows(requests: list) -> dict:
    """{case: {chat: [lo, hi]}}: every boundary a chat's retained states can have -- interior checkpoints down to
    BOUNDARY_SLACK below its shortest prompt, up to its longest prompt with every carried reply plus its own generation."""
    out = {}
    for r in requests:
        n = len(r.get("carries") or [])
        lo = r["prompt_tokens_frozen"] - BOUNDARY_SLACK
        hi = r["prompt_tokens_frozen"] + (n + 1) * REPLY_SPAN
        w = out.setdefault(r["case"], {}).setdefault(r["chat"], [lo, hi])
        w[0], w[1] = min(w[0], lo), max(w[1], hi)
    return {c: {k: [max(0, v[0]), v[1]] for k, v in chats.items()} for c, chats in out.items()}


def window_overlaps(windows: dict) -> list:
    """Two chats of one case whose retained-boundary windows overlap (a loss's `chat_boundary` could name either)."""
    p = []
    for case, chats in windows.items():
        names = sorted(chats)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                (la, ha), (lb, hb) = chats[a], chats[b]
                if la <= hb and lb <= ha:
                    p.append(f"case {case}: chats {a} {chats[a]} and {b} {chats[b]} can share a retained boundary length")
    return p


def request_body(messages: list, seed: int, sampling: dict) -> dict:
    """W4's body (deployed sampling, thinking on, no reasoning field: the worker applies the registry's effort) with I2's
    reply budget."""
    return {**W.request_body(messages, seed, sampling), "max_tokens": MAX_TOKENS}


def build_schedule(tok, text: str, sampling: dict, budget: int, per_token: int,
                   template_kwargs: dict | None = None) -> tuple[list, dict, dict]:
    """(requests, ids by request id, facts). Every case of criterion 3 in send order; each request's per-arm expectations
    written from the arms' policies (the table, reviewed after freeze) and the templated prefixes. Multi-turn bodies carry
    placeholders for the served replies; the ids are the nominal ones (every carried reply empty), templated with the
    worker's template kwargs (`served_template_kwargs`)."""
    ids_all = W.encode(tok, text)
    npress = pressure_tokens(budget, per_token)
    reqs, ids, problems, facts = [], {}, [], {"pressure_tokens": npress}
    fixed_of = {}
    tkw = template_kwargs

    def code(chat, n):
        return code_text(tok, ids_all, n, SEED_BASE, chat)

    def user(chat, n, suffix=Q_SUFFIX):
        return W.PREFIX + code(chat, n) + suffix

    def add(rid, case, chat, turn, messages, expect, *, source=None, kind="normal", tools=None):
        seed = rowschema.sample_seed(rid, 0, base=SEED_BASE)
        body = request_body(messages, seed, sampling)
        if tools:
            body["tools"] = tools
        if kind == "cancel":
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
        carried = carries_of(messages)
        calls = {m["carry_call"] for m in messages if "carry_call" in m}
        nominal = {c: {"content": "", "tool_calls": [TOOL_CALL] if c in calls else []} for c in carried}
        tid = templated_ids(tok, fill_messages(messages, nominal), tools, tkw)
        fixed = lcp(tid, templated_ids(tok, fill_messages(messages, {c: PROBE_REPLY for c in carried}), tools, tkw)) \
            if carried else len(tid)
        if len(tid) + len(carried) * REPLY_SPAN + MAX_TOKENS + LOOKAHEAD > KV_CAP:
            problems.append(f"{rid}: {len(tid)} prompt tokens + {len(carried)} carried replies + {MAX_TOKENS} exceed the "
                            f"{KV_CAP} cap")
        earlier = [r for r in reqs if r["case"] == case]
        lcp_any = max([lcp(tid, ids[r["id"]]) for r in earlier], default=0)
        lcp_src = lcp(tid, ids[source]) if source else 0
        lo_base = min(lcp_src, fixed, fixed_of[source]) if source else 0
        hi = hi_of(lcp_any, len(carried), fixed)
        for arm, e in expect.items():
            e["hi"] = hi
            if source:
                e["lo"] = max(0, lo_base - BOUNDARY_SLACK) if e["lo"] else 0
        ids[rid] = tid
        fixed_of[rid] = fixed
        reqs.append({"id": rid, "case": case, "chat": chat, "turn": turn, "kind": kind, "source": source, "seed": seed,
                     "body": body, "body_sha256": sha256_bytes(canon(body)), "prompt_tokens_frozen": len(tid),
                     "ids_sha256": sha256_bytes(canon(tid)), "fixed_len": fixed, "carries": carried,
                     "lcp_source": lcp_src, "lcp_any": lcp_any, "lo_base": lo_base,
                     **({"cancel_after_chunks": CANCEL_AFTER_CHUNKS} if kind == "cancel" else {}), "expect": expect})
        return messages

    def t2(m1, src, u=T2_USER):
        return m1 + [carry(src), {"role": "user", "content": u}]

    L = 1  # lo placeholder: replaced by lo_base - BOUNDARY_SLACK on the arms that must reuse
    # -- alt: two chats alternating (B one CHAT_STEP longer: no shared retained boundary length)
    a1 = add("alt/A/t1", "alt", "A", 1, [{"role": "user", "content": user("A", ALT)}], first_turn({}))
    b1 = add("alt/B/t1", "alt", "B", 1, [{"role": "user", "content": user("B", ALT + CHAT_STEP)}],
             first_turn({"new1": True, "new2": False, "new4": False}))
    add("alt/A/t2", "alt", "A", 2, t2(a1, "alt/A/t1"),
        reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="alt/A/t1")
    add("alt/B/t2", "alt", "B", 2, t2(b1, "alt/B/t1"),
        reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="alt/B/t1")
    # -- pressure: three chats under the 45 GB limit, sized from the warm budget so a warm drop occurs; each chat a
    #    CHAT_STEP longer than the one before (no shared retained boundary length)
    pm = {}
    for i, c in enumerate("PQR"):
        comp = {"new1": i > 0, "new2": i == 2, "new4": False}
        pm[c] = add(f"pressure/{c}/t1", "pressure", c, 1, [{"role": "user", "content": user(c, npress + i * CHAT_STEP)}],
                    first_turn(comp))
    for c in "PQR":
        add(f"pressure/{c}/t2", "pressure", c, 2, t2(pm[c], f"pressure/{c}/t1"),
            reuse(L, new1=("apc", "cold"), new2=("apc", "cold"), new4=("live",), lo_arms=("new4",)),
            source=f"pressure/{c}/t1")
    # -- edit: an earlier message edited (the first user turn's question replaced, the rest of the history kept)
    code_e = code("E", MEDIUM)
    e1 = add("edit/E/t1", "edit", "E", 1, [{"role": "user", "content": W.PREFIX + code_e + Q_SUFFIX}], first_turn({}))
    add("edit/E/t2", "edit", "E", 2, t2(e1, "edit/E/t1"),
        reuse(L, new1=("live",), new2=("live",), new4=("live",), nominal=RETAINED), source="edit/E/t1")
    add("edit/E/t3", "edit", "E", 3, t2([{"role": "user", "content": W.PREFIX + code_e + EDIT_SUFFIX}], "edit/E/t1"),
        reuse(L, control=False), source="edit/E/t2")
    # -- branch: a branch to the shared boundary, then a return to the first branch
    f1 = add("branch/F/t1", "branch", "F", 1, [{"role": "user", "content": user("F", MEDIUM)}], first_turn({}))
    f2 = add("branch/F/t2", "branch", "F", 2, t2(f1, "branch/F/t1"),
             reuse(L, new1=("live",), new2=("live",), new4=("live",), nominal=RETAINED), source="branch/F/t1")
    add("branch/F/t3", "branch", "F", 3, t2(f1, "branch/F/t1", BRANCH_USER), reuse(L, control=False), source="branch/F/t2")
    add("branch/F/t4", "branch", "F", 4, t2(f2, "branch/F/t2", RETURN_USER), reuse(L, control=False), source="branch/F/t2")
    # -- shared prefix: an unrelated chat sharing a long prefix with a hot chat (H continues with code of its own, so the
    #    two chats' retained boundary lengths stay apart)
    code_g = code("G", MEDIUM)
    g1 = add("shared_prefix/G/t1", "shared_prefix", "G", 1, [{"role": "user", "content": W.PREFIX + code_g + SHARED_Q[0]}],
             first_turn({}))
    add("shared_prefix/H/t1", "shared_prefix", "H", 1,
        [{"role": "user", "content": W.PREFIX + code_g + SHARED_MORE + code("H", CHAT_STEP) + SHARED_Q[1]}],
        reuse(L, control=False), source="shared_prefix/G/t1")
    add("shared_prefix/G/t2", "shared_prefix", "G", 2, t2(g1, "shared_prefix/G/t1"), reuse(L, control=False),
        source="shared_prefix/G/t1")
    # -- tool: a tool-result turn (the served call and its id carried), then a follow-up turn
    d1m = [{"role": "user", "content": TOOL_USER + code("D", SMALL)}]
    add("tool/D/t1", "tool", "D", 1, d1m, first_turn({}), tools=s34.TOOLS)
    d2m = add("tool/D/t2", "tool", "D", 2, d1m + [carry("tool/D/t1"), carry_tool("tool/D/t1", TOOL_RESULT)],
              reuse(L, new1=("live",), new2=("live",), new4=("live",), nominal=RETAINED), source="tool/D/t1",
              tools=s34.TOOLS)
    add("tool/D/t3", "tool", "D", 3, d2m + [carry("tool/D/t2"), {"role": "user", "content": TOOL_T3_USER}],
        reuse(L, new1=("live",), new2=("live",), new4=("live",), nominal=RETAINED), source="tool/D/t2", tools=s34.TOOLS)
    # -- cancel: turn 2 streamed and cancelled mid-stream (after its first write), then retried
    c1 = add("cancel/C/t1", "cancel", "C", 1, [{"role": "user", "content": user("C", SMALL)}], first_turn({}))
    add("cancel/C/t2", "cancel", "C", 2, t2(c1, "cancel/C/t1"),
        reuse(L, control=False, losses={a: ("abnormal_exit",) for a in NEW_ARMS}), source="cancel/C/t1", kind="cancel")
    add("cancel/C/t2r", "cancel", "C", 2, t2(c1, "cancel/C/t1"),
        reuse(0, new1=("apc", "cold"), new2=("apc", "cold"), new4=("apc", "cold"), lo_arms=()), source="cancel/C/t1")
    # -- crossing: turn 2 restored below T, its suffix crossing tq4_exact_verify_below
    x1 = add("crossing/X/t1", "crossing", "X", 1, [{"role": "user", "content": user("X", CROSS_T1)}], first_turn({}))
    add("crossing/Y/t1", "crossing", "Y", 1, [{"role": "user", "content": user("Y", SMALL)}],
        first_turn({"new1": True, "new2": False, "new4": False}))
    add("crossing/X/t2", "crossing", "X", 2,
        t2(x1, "crossing/X/t1", "Here is more code:\n\n" + code("X2", CROSS_ADD) + Q_SUFFIX),
        reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="crossing/X/t1")
    p1, p2, c12 = len(ids["crossing/X/t1"]), len(ids["crossing/X/t2"]), lcp(ids["crossing/X/t2"], ids["crossing/X/t1"])
    if not p1 + MAX_TOKENS + LOOKAHEAD < GATE_T:
        problems.append(f"crossing/X/t1: {p1} + {MAX_TOKENS} + {LOOKAHEAD} tokens reach T {GATE_T}")
    if not (c12 + REPLY_SPAN < GATE_T <= p2):
        problems.append(f"crossing/X/t2: restored prefix {c12} (+ a served reply {REPLY_SPAN}) / prompt {p2} do not "
                        f"straddle T {GATE_T}")
    facts["crossing"] = {"t1_tokens": p1, "t2_tokens": p2, "t2_lcp": c12, "gate_t": GATE_T}
    problems += window_overlaps(retained_windows(reqs))
    if problems:
        raise Refused("; ".join(problems))
    return reqs, ids, facts


def case_expect() -> dict:
    """Case-level expectations (per arm, per process): the pressure case's warm drop and conversions on the limited arms, no
    warm drop on new4."""
    return {"pressure": {"new1": {"require_windows": ["compact", "restore"], "require_losses": ["evicted"]},
                         "new2": {"require_windows": ["compact", "restore"], "require_losses": ["evicted"]},
                         "new4": {"forbid_losses": ["evicted"]}}}


def dry_route(requests: list) -> dict:
    """The dry route model over the table's nominal (route, boundary) cells: (c) requests whose nominal route and boundary
    agree between old and each new arm, and of those the reuse rows (nominal route not cold); (a) new4 transparency
    controls agreeing with each limited arm, and the predicted witnesses (the limited arm's cell requires a conversion)."""
    out = {"c": {}, "c_reuse": {}, "a": {}, "a_witness": {}}
    for arm in NEW_ARMS:
        same = [r for r in requests if r["kind"] != "cancel" and r["expect"]["old"]["nominal"] is not None
                and r["expect"]["old"]["nominal"] == r["expect"][arm]["nominal"]]
        out["c"][arm] = len(same)
        out["c_reuse"][arm] = sum(1 for r in same if r["expect"][arm]["nominal"][0] != "cold")
    for arm in LIMITED_ARMS:
        same = [r for r in requests if r["kind"] != "cancel" and r["expect"]["new4"]["control"]
                and r["expect"]["new4"]["nominal"] is not None and r["expect"]["new4"]["nominal"] == r["expect"][arm]["nominal"]]
        out["a"][arm] = len(same)
        out["a_witness"][arm] = sum(1 for r in same if r["expect"][arm]["require_windows"]
                                    or r["expect"][arm]["require_any_windows"])
    return out


def dry_problems(dry: dict) -> list:
    p = [f"(c) old vs {arm}: the dry route model predicts {n} equal-route requests (< {MIN_C})"
         for arm, n in dry["c"].items() if n < MIN_C]
    p += [f"(c) old vs {arm}: the dry route model predicts {n} equal-route requests reusing a cache (< {MIN_C_REUSE})"
          for arm, n in (dry.get("c_reuse") or {arm: 0 for arm in NEW_ARMS}).items() if n < MIN_C_REUSE]
    p += [f"(a) {arm} vs new4: {n} predicted control comparisons (< {MIN_A})" for arm, n in dry["a"].items() if n < MIN_A]
    p += [f"(a) {arm}: no predicted converted-vs-unconverted witness" for arm, n in dry["a_witness"].items() if n < 1]
    return p

def ids_blob(ids: dict) -> bytes:
    """The sidecar (deterministic gzip: mtime 0)."""
    raw = canon({"schema": SCHEMA_IDS, "ids": ids})
    return gzip.compress(raw, mtime=0)


def load_ids(path) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    doc = json.loads(gzip.decompress(raw))
    if doc.get("schema") != SCHEMA_IDS or not isinstance(doc.get("ids"), dict):
        raise Refused(f"{path}: not a {SCHEMA_IDS} file")
    return doc["ids"], sha256_bytes(raw)


def ids_path(schedule_path) -> Path:
    p = Path(schedule_path)
    return p.with_name(p.name + ".ids.json.gz")


def schedule_problems(doc: dict, ids: dict | None = None) -> list:
    """The frozen schedule: every criterion-3 case, every request bound to its body, an expectation cell for every arm, the
    dry route model's minimum sets (recomputed from the table), the cancel and its retry; with `ids`, each request's ids
    hash to its recorded sha."""
    p = []
    if doc.get("schema") != SCHEMA_SCHEDULE:
        return [f"schema {doc.get('schema')!r}"]
    tk = doc.get("template_kwargs")
    if not isinstance(tk, dict) or tk.get("enable_thinking") is not True:
        p.append(f"template_kwargs {tk!r} (the worker's template kwargs, thinking on, are recorded at freeze)")
    reqs = doc.get("requests") or []
    cases = [r.get("case") for r in reqs]
    missing = [c for c in CASES if c not in cases]
    if missing:
        p.append(f"criterion-3 case(s) missing: {missing}")
    unknown = sorted({c for c in cases if c not in CASES})
    if unknown:
        p.append(f"unknown case(s) {unknown}")
    rids = [r.get("id") for r in reqs]
    if len(set(rids)) != len(rids):
        p.append("duplicate request ids")
    for r in reqs:
        b = r.get("body") or {}
        if sha256_bytes(canon(b)) != r.get("body_sha256"):
            p.append(f"{r.get('id')}: body does not hash to body_sha256")
        if b.get("seed") != r.get("seed") or b.get("max_tokens") != MAX_TOKENS or b.get("model") != MODEL:
            p.append(f"{r.get('id')}: seed / max_tokens / model differ from the layout")
        if b.get("enable_thinking") is not True:
            p.append(f"{r.get('id')}: enable_thinking must be sent as true")
        if (r.get("kind") == "cancel") != (b.get("stream") is True):
            p.append(f"{r.get('id')}: stream must be true exactly on the cancel request")
        e = r.get("expect") or {}
        if sorted(e) != sorted(ARMS):
            p.append(f"{r.get('id')}: expectation cells for {sorted(e)} (need {sorted(ARMS)})")
        if r.get("source") is not None and r.get("source") not in rids[: rids.index(r.get("id"))]:
            p.append(f"{r.get('id')}: source {r.get('source')!r} is not an earlier request")
        msgs = b.get("messages") or []
        if any(isinstance(m, dict) and m.get("role") == "assistant" and "carry" not in m for m in msgs):
            p.append(f"{r.get('id')}: a frozen assistant message (multi-turn bodies carry the served reply)")
        carried = carries_of(msgs)
        if r.get("carries") != carried:
            p.append(f"{r.get('id')}: carries {r.get('carries')!r} are not its body's placeholders {carried}")
        earlier = {q.get("id"): q for q in reqs[: rids.index(r.get("id"))]}
        for c in carried:
            q = earlier.get(c)
            if q is None or q.get("kind") == "cancel" or q.get("chat") != r.get("chat") or q.get("case") != r.get("case"):
                p.append(f"{r.get('id')}: carries {c!r}, not an earlier served request of its chat")
        st = r.get("fixed_len")
        if not (isinstance(st, int) and 0 <= st <= (r.get("prompt_tokens_frozen") or 0)) or (not carried and st !=
                                                                                                r.get("prompt_tokens_frozen")):
            p.append(f"{r.get('id')}: fixed_len {st!r}")
        if ids is not None:
            tid = ids.get(r.get("id"))
            if not isinstance(tid, list) or sha256_bytes(canon(tid)) != r.get("ids_sha256") \
                    or len(tid) != r.get("prompt_tokens_frozen"):
                p.append(f"{r.get('id')}: the ids sidecar does not hold its frozen templated ids")
    kinds = [r.get("kind") for r in reqs]
    if kinds.count("cancel") != 1:
        p.append(f"{kinds.count('cancel')} cancel requests (need exactly one)")
    else:
        i = kinds.index("cancel")
        nxt = reqs[i + 1] if i + 1 < len(reqs) else {}
        if nxt.get("case") != "cancel" or nxt.get("body", {}).get("messages") != reqs[i]["body"].get("messages"):
            p.append("the cancel is not followed by its retry (the same messages)")
    if p:
        return p
    dry = dry_route(reqs)
    if dry != doc.get("dry_route"):
        p.append("the recorded dry route model is not the table's")
    p += dry_problems(dry)
    wins = retained_windows(reqs)
    if wins != doc.get("retained_windows"):
        p.append("the recorded retained-boundary windows are not the requests'")
    p += window_overlaps(wins)
    return p


def load_schedule(path, *, with_ids=True) -> tuple[dict, str, dict | None, str | None]:
    doc, sha = W.load_json_sha(path)
    ids, isha = (None, None)
    if with_ids:
        ids, isha = load_ids(ids_path(path))
        if isha != (doc.get("ids_file") or {}).get("sha256"):
            raise Refused(f"{ids_path(path)} is not the schedule's ids sidecar (sha differs)")
    bad = schedule_problems(doc, ids)
    if bad:
        raise Refused(f"{path}: frozen schedule invalid: {bad[:5]}")
    return doc, sha, ids, isha


def table_markdown(doc: dict) -> str:
    """The expectation table for the reviewer (one row per request, one column per arm)."""
    def cell(e):
        s = "/".join(e["route"]) + f" [{e['lo']}, {e['hi']}]"
        for k, lbl in (("require_windows", "+"), ("require_any_windows", "+any:"), ("forbid_windows", "-"),
                       ("require_losses", "+loss:"), ("forbid_losses", "-loss:")):
            if e[k]:
                s += f" {lbl}{','.join(e[k])}"
        return s + ("" if e["control"] else " (not a control)")
    lines = [f"# M87 s1 served schedule -- expectation table ({len(doc['requests'])} requests)", "",
             "| request | kind | prompt tokens (nominal) | fixed | carries | lcp(source) | " + " | ".join(ARMS) + " |",
             "|---|---|---|---|---|---|" + "---|" * len(ARMS)]
    for r in doc["requests"]:
        lines.append(f"| {r['id']} | {r['kind']} | {r['prompt_tokens_frozen']} | {r['fixed_len']} | "
                     f"{', '.join(r['carries']) or '-'} | {r['lcp_source']} | "
                     + " | ".join(cell(r["expect"][a]) for a in ARMS) + " |")
    lines += ["", f"Case-level: `{json.dumps(doc['case_expect'])}`", f"Dry route model: `{json.dumps(doc['dry_route'])}`",
              f"Retained-boundary windows (loss attribution by boundary): `{json.dumps(doc['retained_windows'])}`", ""]
    return "\n".join(lines)


def cmd_freeze(a, tokenizer=None) -> int:
    out = Path(a.out)
    try:
        for p in (out, ids_path(out), out.with_name(out.name + ".table.md")):
            if p.exists():
                raise Refused(f"{p} exists (a frozen schedule is never overwritten)")
        repo = Path(a.repo).resolve()
        base = W.full_sha(repo, a.base)
        vlm = W.full_sha(repo.parent / "mlx-vlm", a.vlm_sha)
        registry_text = git(["show", f"{base}:{REGISTRY}"], repo)
        reg_tmp = out.with_name(f".{out.name}.{os.getpid()}.{time.time_ns()}.registry.yaml")
        out.parent.mkdir(parents=True, exist_ok=True)
        reg_tmp.write_text(registry_text)
        try:
            sampling = W.deployed_sampling(reg_tmp)
            entry = s34.registry_entry(reg_tmp)[1]
        finally:
            reg_tmp.unlink(missing_ok=True)
        tkw = served_template_kwargs(entry)
        text, corpus = W.git_corpus([(repo.parent / "mlx-vlm", vlm, "mlx_vlm"), (repo, base, "benchmark")])
        tok = tokenizer if tokenizer is not None else s34.load_tokenizer(W.TOKENIZER, a.tokenizer_factory)
        reqs, ids, facts = build_schedule(tok, text, sampling, a.warm_budget_bytes, a.warm_bytes_per_token, tkw)
    except (Refused, OSError, ValueError, subprocess.SubprocessError, LookupError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    blob = ids_blob(ids)
    doc = {"schema": SCHEMA_SCHEDULE, "model": MODEL, "created": s34.now(), "base": base, "gate_t": GATE_T,
           "pins": {"base": base, "src/mlx-vlm": vlm}, "instrument_defaults": instrument_defaults(),
           "template_kwargs": tkw,
           "template_kwargs_source": (f"{MODEL} generation_defaults on {base[:12]}:{REGISTRY} (reasoning_effort "
                                      f"{tkw.get('reasoning_effort')!r}: the worker's default for a body that omits it), "
                                      f"as _build_gen_args + to_template_kwargs + {SERVED_ALIGNMENT}"),
           "params": {"max_tokens": MAX_TOKENS, "seed_base": SEED_BASE, "seed_fn": "bench.rowschema.sample_seed(id, 0, base)",
                      "timeout": {"default_s": REQUEST_TIMEOUT_S, "decode_floor_tok_s": DECODE_FLOOR_TOK_S,
                                  "prefill_floor_tok_s": PREFILL_FLOOR_TOK_S, "headroom": TIMEOUT_HEADROOM,
                                  "rule": "headroom x (KV cap / prefill floor + max_tokens / decode floor)"},
                      "converged": {"finish_reason": CONVERGED, "rule": "a continuation carrying a reply that did not "
                                    "converge is no control: its comparisons are INCONCLUSIVE"},
                      "sizes": {"alt": ALT, "medium": MEDIUM, "small": SMALL, "cross_t1": CROSS_T1, "cross_add": CROSS_ADD},
                      "boundary_slack": BOUNDARY_SLACK, "hi_slack": HI_SLACK, "min_a": MIN_A, "min_c": MIN_C,
                      "min_c_reuse": MIN_C_REUSE, "chat_step": CHAT_STEP,
                      "cancel_after_chunks": CANCEL_AFTER_CHUNKS, "case_reset": "POST /v1/cache/reset (worker) before each case",
                      "enable_thinking": True, "tenant": TENANT, "apc_env": APC_ENV},
           "budget": {"warm_budget_bytes": a.warm_budget_bytes, "warm_bytes_per_token": a.warm_bytes_per_token,
                      "factor": PRESSURE_FACTOR, "pressure_tokens": facts["pressure_tokens"],
                      "rule": "3 chats x N x warm bytes per token >= factor x warm budget"},
           "facts": facts, "sampling": {k: sampling.get(k) for k in W.SAMPLING_KEYS + ("enable_thinking",)},
           "sampling_source": f"params_for({MODEL!r}, profile='deployed') on {base[:12]}:{REGISTRY}",
           "tokenizer": {"name": W.TOKENIZER, "revision": s34.snapshot_revision(tok)[0]}, "corpus": corpus,
           "ids_file": {"name": ids_path(out).name, "sha256": sha256_bytes(blob)}, "cases": list(CASES),
           "case_expect": case_expect(), "requests": reqs, "dry_route": dry_route(reqs),
           "retained_windows": retained_windows(reqs),
           "carry": {"placeholders": {"assistant": "{'role': 'assistant', 'carry': <request id>}",
                                      "tool": "{'role': 'tool', 'carry_call': <request id>, 'content': <frozen>}"},
                     "carried_fields": list(CARRIED_FIELDS), "reasoning_carried": False, "reply_span": REPLY_SPAN,
                     "ids": "nominal: every carried reply empty; fixed_len = the prefix no reply can change"},
           "review": "the expectation table (<out>.table.md) is reviewed before any run; the file is never changed after"}
    bad = schedule_problems(doc, ids)
    if bad:
        print(f"REFUSED: built schedule invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    with open(ids_path(out), "xb") as f:
        f.write(blob)
    write_new(out, doc)
    with open(out.with_name(out.name + ".table.md"), "x") as f:
        f.write(table_markdown(doc))
    print(json.dumps({"out": str(out), "requests": len(reqs), "dry_route": doc["dry_route"],
                      "pressure_tokens": facts["pressure_tokens"]}))
    return EXIT_PASS


# =============================================================================================================== run
class M87Live(W.Live):
    """W4's `Live` (unchanged) plus the worker's /metrics, the case reset, the cancelled stream and the worker log."""

    def worker_metrics(self) -> dict:
        return self._get(f"http://127.0.0.1:{self.worker_port}/metrics")

    def cache_reset(self) -> dict:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{self.worker_port}/v1/cache/reset", data=b"{}", method="POST",
                                     headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise Transport(f"HTTP {e.code} on /v1/cache/reset") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Transport(f"{type(e).__name__} on /v1/cache/reset: {e}") from e

    def chat_cancel(self, rid: str, headers: dict, body: dict, after_chunks: int, timeout: float) -> dict:
        """Stream the request and close the connection after `after_chunks` content / reasoning chunks (the cancel)."""
        t0 = time.perf_counter()
        resp = s34.post_raw("/v1/chat/completions", body, headers, timeout)
        chunks, finish, done = 0, None, False
        try:
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done = True
                    break
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise Transport(f"{rid}: stream error {str(chunk['error'])[:300]}")
                for c in chunk.get("choices") or []:
                    d = c.get("delta") or {}
                    if d.get("content") or d.get("reasoning") or d.get("reasoning_content"):
                        chunks += 1
                    finish = c.get("finish_reason") or finish
                if chunks >= after_chunks or finish:
                    break
        except (ValueError, OSError) as e:
            raise Transport(f"{rid}: malformed / interrupted stream: {type(e).__name__}: {e}") from e
        finally:
            resp.close()
        return {"chunks_received": chunks, "finish_seen": finish, "done_seen": done,
                "wall_s": round(time.perf_counter() - t0, 3)}

    def log_size(self, path: Path) -> int | None:
        return s34.log_size(path)

    def log_window(self, path: Path, start, end) -> str:
        return s34.log_window(path, start, end)

    def log_head(self, path: Path) -> str:
        try:
            with open(path, "rb") as f:
                return f.readline().decode("utf-8", errors="replace").strip()
        except OSError:
            return ""

    def sleep(self, s: float) -> None:
        time.sleep(s)


def worker_log_path(router_env: dict, override: str | None) -> Path:
    """mlx-serve writes each worker attempt's stderr to `$SABLE_MODEL_LOG_DIR` (else `$TMPDIR/mlx-manager-logs`) /
    `<model>.log`, read from the router's own environment; `--worker-log` overrides."""
    if override:
        return Path(override).resolve()
    env = router_env or {}
    d = env.get("SABLE_MODEL_LOG_DIR") or os.path.join(env.get("TMPDIR") or "/tmp", "mlx-manager-logs")
    return Path(d) / f"{MODEL}.log"


def parse_routes(text: str) -> list:
    out = []
    for ln in text.splitlines():
        m = ROUTE_RE.search(ln)
        if m:
            def num(g):
                return None if g is None else int(g)
            out.append({"request_id": m.group(1), "route": m.group(2), "restored_tokens": int(m.group(3)),
                        "prefill_tokens": num(m.group(4)), "layers": num(m.group(5)), "replayed_tokens": num(m.group(6)),
                        "reason": m.group(7)})
    return out


def parse_memory(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        m = MEMORY_RE.search(ln)
        if m:
            try:
                out[m.group(1)] = json.loads(m.group(2))
            except ValueError:
                out[m.group(1)] = {"unparsed": m.group(2)[:200]}
    return out


def apc_block_of(metrics: dict) -> dict:
    srv = (metrics or {}).get("server") if isinstance(metrics, dict) else None
    blk = srv.get("apc") if isinstance(srv, dict) else None
    return blk if isinstance(blk, dict) else {}


def apc_problems(arm: str, health: dict, metrics: dict) -> list:
    """The worker's own APC facts against the arm: enabled, serial pool with the arm's resolved knobs, no disk tier."""
    p = []
    if not (isinstance(health, dict) and health.get("apc_enabled") is True):
        p.append(f"worker /health apc_enabled {None if not isinstance(health, dict) else health.get('apc_enabled')!r}")
    blk = apc_block_of(metrics)
    if blk.get("enabled") is not True:
        p.append(f"worker apc block enabled={blk.get('enabled')!r}")
    # The always-present counters (disk_hits / disk_writes / disk_write_failures) are no evidence of a tier; a configured
    # disk tier adds its own fields to the snapshot (mlx_vlm/apc.py: only when manager.disk is set).
    disk = sorted(k for k in blk if k in DISK_TIER_KEYS) + (["disk_enabled"] if blk.get("disk_enabled") else [])
    if disk:
        p.append(f"worker apc block reports a disk tier ({disk[:3]}): APC_DISK_ENABLED=0 not in force")
    serial = blk.get("serial")
    if arm == "old":
        if serial is not None:
            p.append("old worker reports a serial pool (not today's stack)")
        return p
    if not isinstance(serial, dict):
        return p + ["worker apc block has no serial pool (the stage-1 policy is not running)"]
    want = ARM_KEYS[arm]
    if serial.get("max_hot") != want["apc_max_hot"]:
        p.append(f"serial max_hot {serial.get('max_hot')!r} != {want['apc_max_hot']}")
    lim = serial.get("memory_limit_bytes")
    if "apc_memory_limit_gb" in want:
        if lim != LIMIT_BYTES:
            p.append(f"serial memory_limit_bytes {lim!r} != {LIMIT_BYTES} ({LIMIT_GB} GiB)")
    elif not (isinstance(lim, int) and lim > LIMIT_BYTES):
        p.append(f"new4 serial memory_limit_bytes {lim!r} is not ample (> {LIMIT_BYTES})")
    if not isinstance(serial.get("warm_budget_bytes"), int):
        p.append("serial warm_budget_bytes missing")
    return p


def env_problems(who: str, env: dict) -> list:
    p = [f"{who} {k}={env.get(k)!r} (need {v!r})" for k, v in APC_ENV.items() if env.get(k) != v]
    if env.get("MLX_VLM_CACHE_SESSION_MAX") != "1":
        p.append(f"{who} MLX_VLM_CACHE_SESSION_MAX={env.get('MLX_VLM_CACHE_SESSION_MAX')!r} (lean benchmark router needs 1)")
    extra = sorted(k for k in s34.apc_vars(env) if k not in APC_ENV)
    if extra:
        p.append(f"{who} environment carries other APC variables {extra} (capacity inputs refuse on the serial path)")
    if "PYTHONPATH" in env:
        p.append(f"{who} environment carries PYTHONPATH")
    return p


def router_problems(owner: dict, wt: Path, descends: bool) -> list:
    p = []
    env = owner.get("env")
    if env is None:
        return ["router environment unreadable"]
    if not descends:
        p.append(f"router pid {owner.get('pid')} is not the process this run launched")
    if os.path.realpath(owner.get("cwd") or "") != os.path.realpath(wt):
        p.append(f"router cwd {portable(owner.get('cwd'))} is not the arm worktree")
    p += env_problems("router", env)
    agent = sorted(k for k in env if k.startswith(("CLAUDE", "ANTHROPIC_")))
    if agent:
        p.append(f"router environment carries {len(agent)} agent-session variable(s) (not launched through clean_agent_env.sh)")
    return p


def worker_problems(w: dict, entry: dict, arm: str, health: dict, metrics: dict, st_pid) -> list:
    flag = s34._prov()._flag_value
    argv = w.get("argv") or []
    p = []
    if flag(argv, "--model") != entry.get("hf_path"):
        p.append(f"worker --model {flag(argv, '--model')!r} != registry hf_path {entry.get('hf_path')!r}")
    if (flag(argv, "--draft-kind") or "off") != (entry.get("draft_kind") or "off"):
        p.append(f"worker --draft-kind {flag(argv, '--draft-kind')!r} != registry {entry.get('draft_kind')!r}")
    if flag(argv, "--tq4-attention") != entry.get("tq4_attention"):
        p.append(f"worker --tq4-attention {flag(argv, '--tq4-attention')!r} != registry {entry.get('tq4_attention')!r}")
    gate = entry.get(W.GATE_KEY)
    if flag(argv, W.GATE_FLAG) != (None if gate is None else str(gate)):
        p.append(f"worker {W.GATE_FLAG} {flag(argv, W.GATE_FLAG)!r} != registry {gate!r}")
    for key, fl in (("apc_max_hot", "--apc-max-hot"), ("apc_memory_limit_gb", "--apc-memory-limit-gb")):
        want = ARM_KEYS[arm].get(key)
        got = flag(argv, fl)
        if (None if want is None else str(want)) != (None if got is None else str(got).strip()):
            p.append(f"worker {fl} {got!r} (arm {arm} ships {want!r}: flags pass only when the key is set)")
    p += env_problems("worker", w.get("env") or {})
    if st_pid != w.get("pid"):
        p.append(f"router worker status pid {st_pid!r} != the worker listening ({w.get('pid')})")
    p += apc_problems(arm, health, metrics)
    return p


def arm_entry_problems(entry: dict, arm: str) -> list:
    got = {k: entry[k] for k in POLICY_KEYS if k in entry}
    return [] if got == ARM_KEYS[arm] else [f"registry V policy keys {got} (arm {arm} needs {ARM_KEYS[arm]})"]


def identity(res: dict) -> dict:
    return {"reasoning_sha256": res["raw_sha256"]["reasoning"], "content_sha256": res["raw_sha256"]["content"],
            "tool_calls_sha256": res["raw_sha256"].get("tool_calls"),
            "completion_tokens": res.get("completion_tokens"), "finish_reason": res.get("finish_reason")}


def reply_of(res: dict) -> dict:
    """The raw reasoning, content and tool calls of a served response (as the client receives them), checked against the
    response's own digests (an ambiguous separator split aborts)."""
    parts = (res.get("text") or "").split(s34.SEP, 2)
    raw = res.get("raw_sha256") or {}
    if len(parts) < 2 or sha256_bytes(parts[0].encode("utf-8")) != raw.get("reasoning") \
            or sha256_bytes(parts[1].encode("utf-8")) != raw.get("content"):
        raise Abort("the served reasoning / content cannot be recovered from the response text (digest mismatch)")
    return {"content": parts[1], "reasoning": parts[0], "tool_calls": json.loads(json.dumps(res.get("tool_calls") or []))}


def window_kinds(mem) -> list:
    return [w.get("kind") for w in (mem or {}).get("windows") or [] if isinstance(w, dict)]


def conversions_of(mem) -> list:
    return [w for w in (mem or {}).get("windows") or [] if isinstance(w, dict) and w.get("kind") in CONVERSIONS]


def fingerprint(ids: list, boundary: int) -> str:
    return sha256_bytes(canon(list(ids[:boundary])))


class Ctx:
    """One worker process of a run: the log file, the arm and the counters the request brackets need."""

    def __init__(self, live, arm, k, wlog, worker_pid, ids, timeout, tok=None, template_kwargs=None):
        self.live, self.arm, self.k, self.wlog, self.worker_pid, self.ids, self.timeout = live, arm, k, wlog, worker_pid, \
            ids, timeout
        self.tok = tok
        self.template_kwargs = template_kwargs
        self.replies: dict = {}


def summary_of(m: dict) -> dict:
    s = (m or {}).get("summary") if isinstance(m, dict) else None
    if not isinstance(s, dict) or not all(isinstance(s.get(k), int) for k in ("requests_completed", "in_flight")):
        raise Abort(f"worker /metrics without an integer summary: {str(s)[:200]}")
    return s


def serve_scheduled(cx: Ctx, req: dict, rid: str) -> dict:
    """One scheduled request: its body built from the frozen template and THIS arm's served replies in this process, its
    templated ids checked against the frozen ids over the prefix no reply can change (before it is sent), the row bound
    to the body it was sent and the rest of its ids; its reply kept for the turns that carry it."""
    try:
        body = fill_body(req["body"], cx.replies)
    except Refused as e:
        raise Abort(f"{rid}: {e}") from e
    try:
        tid = templated_ids(cx.tok, body["messages"], body.get("tools"), cx.template_kwargs)
    except Refused as e:
        raise Abort(f"{rid}: {e}") from e
    st = req["fixed_len"]
    if tid[:st] != cx.ids[req["id"]][:st]:
        raise Abort(f"{rid}: the templated ids differ from the frozen ids inside the first {st} tokens no reply can change "
                    f"(tokenizer / template drift since the freeze)")
    row = serve_request(cx, req, body, rid, tid)
    row.update(sent_body_sha256=sha256_bytes(canon(body)), ids_sha256=sha256_bytes(canon(tid)),
               prompt_tokens_templated=len(tid), prompt_ids_tail=tid[st:])
    if isinstance(row.get("prompt_tokens"), int) and row["prompt_tokens"] != len(tid):
        # recorded, never an abort: compare makes every check consuming this row INCONCLUSIVE, with both numbers
        say(f"{rid}: token parity mismatch: worker prompt_tokens {row['prompt_tokens']} != templated {len(tid)}")
    if row.get("reply") is not None:
        cx.replies[req["id"]] = row["reply"]
    return row


def serve_request(cx: Ctx, req: dict, body: dict, rid: str, tid: list) -> dict:
    """One bracketed request (abort rules as W4 + attribution through the worker log and /metrics). Returns the row."""
    live, arm = cx.live, cx.arm
    m0 = live.worker_metrics()
    s_0 = summary_of(m0)
    term0 = len(m0.get("apc_memory_terminal") or [])
    off0 = live.log_size(cx.wlog)
    if off0 is None:
        raise Abort(f"worker log {portable(cx.wlog)} unreadable before {rid}")
    st0 = W.status_pid(live.router_status())
    headers = dict(req.get("headers") or {})
    cancel = None
    if req.get("kind") == "cancel":
        cancel = live.chat_cancel(rid, headers, body, req.get("cancel_after_chunks", CANCEL_AFTER_CHUNKS), cx.timeout)
        res = None
    else:
        res = live.chat(rid, headers, body, cx.timeout)
    st1 = W.status_pid(live.router_status())
    bad_pid = [x for x in (st0, st1) if x != cx.worker_pid]
    if bad_pid:
        raise Abort(f"{rid}: worker pid changed {cx.worker_pid} -> {bad_pid}")
    if cancel is not None:
        t0 = time.time()
        while True:
            m1 = live.worker_metrics()
            s_1 = summary_of(m1)
            term = (m1.get("apc_memory_terminal") or [])
            if s_1["in_flight"] == 0 and (arm == "old" or len(term) > term0):
                break
            if time.time() - t0 > CANCEL_CLEANUP_S:
                break
            live.sleep(1.0)
        cancel["cleanup"] = {"in_flight": s_1["in_flight"], "terminal_records": len(term) - term0,
                             "waited_s": round(time.time() - t0, 1)}
    else:
        m1 = live.worker_metrics()
        s_1 = summary_of(m1)
        p = [f"malformed response: {q}" for q in s34.answer_problems(res)]
        if not isinstance(res.get("prompt_tokens"), int) or not isinstance(res.get("cached_tokens"), int):
            p.append(f"usage lacks integer prompt_tokens / cached_tokens ({res.get('prompt_tokens')!r} / "
                     f"{res.get('cached_tokens')!r})")
        if s_1["requests_completed"] != s_0["requests_completed"] + 1:
            p.append(f"worker requests_completed {s_0['requests_completed']} -> {s_1['requests_completed']} (not one request)")
        latest = m1.get("latest") or {}
        if not p and (latest.get("prompt_tokens") != res["prompt_tokens"] or latest.get("cached_tokens") != res["cached_tokens"]):
            p.append(f"worker /metrics latest envelope ({latest.get('prompt_tokens')}, {latest.get('cached_tokens')}) is not "
                     f"this response's ({res['prompt_tokens']}, {res['cached_tokens']})")
        if p:
            raise Abort(f"{rid}: " + "; ".join(p))
    off1 = live.log_size(cx.wlog)
    text = live.log_window(cx.wlog, off0, off1)
    routes = parse_routes(text)
    if not routes:
        raise Abort(f"{rid}: no SABLE_APC route line in the worker log window ({portable(cx.wlog)}): route unobservable")
    rq = {r["request_id"] for r in routes}
    if len(rq) != 1:
        raise Abort(f"{rid}: route lines of {len(rq)} requests in its window ({sorted(rq)[:3]}): attribution fault")
    route = dict(routes[-1], lines=len(routes))
    mem, src = None, None
    if cancel is not None:
        term = (m1.get("apc_memory_terminal") or [])[term0:]
        if term:
            mem, src = term[-1].get("apc_memory"), "terminal"
            cancel["terminal_outcome"] = term[-1].get("outcome")
    else:
        lat = (m1.get("latest") or {}).get("apc_memory")
        if lat is not None:
            mem, src = lat, "metrics"
    if mem is None:
        stderr_mem = parse_memory(text).get(route["request_id"])
        if stderr_mem is not None:
            mem, src = stderr_mem, "stderr"
    problems = []
    if arm != "old" and not isinstance(mem, dict):
        problems.append("no apc_memory report (envelope, terminal record or stderr line)")
    elif arm != "old" and any(not isinstance(w, dict) or w.get("fence_failed") for w in mem.get("windows") or []):
        problems.append("an apc_memory window failed its fence (readout unusable)")
    boundary = route["restored_tokens"]
    row = {"id": req["id"], "case": req["case"], "chat": req["chat"], "turn": req["turn"], "kind": req["kind"],
           "body_sha256": req["body_sha256"], "route": route,
           "partition": [boundary, route["prefill_tokens"], route["replayed_tokens"]],
           "prefix_fingerprint": fingerprint(tid, boundary), "apc_memory": mem, "apc_memory_source": src,
           "status_pid": [st0, st1], "telemetry_problems": problems}
    if cancel is not None:
        row.update(cancel=cancel, identity=None, identity_sha256=None, prompt_tokens=None, cached_tokens=None, reply=None,
                   prefill_tok_s=None, decode_tok_s=None, finish_reason=None)
    else:
        ident = identity(res)
        latest = m1.get("latest") or {}
        row.update(identity=ident, identity_sha256=sha256_bytes(canon(ident)), finish_reason=ident["finish_reason"],
                   prompt_tokens=res["prompt_tokens"],
                   cached_tokens=res["cached_tokens"], wall_s=res.get("wall_s"),
                   ttft_s=latest.get("ttft_s"), prompt_eval_time_s=latest.get("prompt_eval_time_s"),
                   # descriptive only (spec v0.2.1, R6): the worker's own per-request rates; never in a verdict
                   prefill_tok_s=latest.get("prefill_tok_s"), decode_tok_s=latest.get("decode_tok_s"),
                   reply=reply_of(res),
                   tool={"request_has_tool_result": any(m.get("role") == "tool" for m in body.get("messages") or []),
                         "tool_calls": [{"name": (c.get("function") or {}).get("name"),
                                         "arguments": (c.get("function") or {}).get("arguments")}
                                        for c in res.get("tool_calls") or []]})
    return row


def load_process(live, entry: dict, arm: str, prior_pids: list, wlog_override, router_env) -> tuple[dict, Path]:
    live.post("/v1/models/load", {"model": MODEL, "keep_alive": "240m"}, 1800)
    w = live.worker_facts()
    health = live.worker_health()
    metrics = live.worker_metrics()
    st_pid = W.status_pid(live.router_status())
    bad = worker_problems(w, entry, arm, health, metrics, st_pid)
    if w.get("pid") in prior_pids:
        bad.append(f"worker pid {w.get('pid')} is the earlier process's (no fresh worker)")
    if bad:
        raise Abort("; ".join(bad))
    wlog = worker_log_path(router_env, wlog_override)
    head = live.log_head(wlog)
    if not ATTEMPT_RE.match(head):
        raise Abort(f"worker log {portable(wlog)} does not start with this attempt's SABLE_MODEL_ATTEMPT line ({head[:80]!r})")
    info = {"pid": w["pid"], "argv": scrub(w.get("argv")), "cwd": portable(w.get("cwd")),
            "env": {k: (w.get("env") or {}).get(k) for k in list(APC_ENV) + ["MLX_VLM_CACHE_SESSION_MAX"]},
            "apc_block": apc_block_of(metrics), "apc_enabled": health.get("apc_enabled"), "worker_log": portable(wlog),
            "attempt": head}
    return info, wlog


def run_process(live, k: int, arm: str, schedule: dict, ids: dict, entry: dict, timeout: float, watch, prior_pids: list,
                limit, wlog_override, router_env, tok=None, template_kwargs=None) -> dict:
    info, wlog = load_process(live, entry, arm, prior_pids, wlog_override, router_env)
    rec = {"process": k, "worker": info, "rows": [], "resets": [], "loaded_at": s34.now()}
    say(f"{arm} process {k}: worker pid {info['pid']} apc {info['apc_block'].get('serial')}")
    cx = Ctx(live, arm, k, wlog, info["pid"], ids, timeout, tok, template_kwargs)      # replies: this process's own, never the other's
    case = None
    reqs = schedule["requests"] if limit is None else schedule["requests"][:limit]
    for req in reqs:
        if req["case"] != case:
            case = req["case"]
            rec["resets"].append({"before": req["id"], "response": live.cache_reset()})
        rid = req["id"]                       # the request id the client sends (the process is this loop's k)
        try:
            row = serve_scheduled(cx, req, rid)
        except Abort as e:
            raise Abort(f"process {k}: {e}") from e
        rec["rows"].append(row)
        if watch is not None:
            watch.rows.append({"finish_reason": (row.get("identity") or {}).get("finish_reason"),
                               "completion_tokens": (row.get("identity") or {}).get("completion_tokens")})
        if row["route"]["route"] == "bypass":
            say(f"{arm} {rid}: route=bypass (the run is VOID)")
        say(f"{arm} {rid}: route {row['route']['route']} restored {row['route']['restored_tokens']} prefill "
            f"{row['route']['prefill_tokens']} windows {window_kinds(row['apc_memory'])} cached {row.get('cached_tokens')} "
            f"finish {row.get('finish_reason')}")
    if live.log_head(wlog) != info["attempt"]:
        raise Abort(f"worker log {portable(wlog)} was replaced during process {k} (another worker attempt)")
    live.post("/v1/models/unload", {"model": MODEL}, 120)
    if not live.worker_port_free(180):
        raise Abort(f"worker still listening after unload (process {k})")
    rec["unloaded_at"] = s34.now()
    return rec


def power_problems(pw: dict) -> list:
    if pw.get("wattage_w") != 140 or not pw.get("on_ac") or (pw.get("battery_pct") or 0) < 80:
        return [f"power state {pw} (the run rules need 140 W AC and battery >= 80 % at start)"]
    return []


def preflight(a, *, arms=ARMS, schedule_needed=True) -> dict:
    arm = a.arm
    if arm not in arms:
        raise Refused(f"--arm {arm!r} (one of {arms})")
    out = Path(a.out)
    for p in (out, out.with_name(out.name + ".aborted.json")):
        if p.exists():
            raise Refused(f"{p} exists (a record is never overwritten)")
    wt = Path(a.arm_worktree).resolve()
    registry = wt / REGISTRY
    proof, proof_sha = load_proof(a.proof)
    parm = (proof.get("arms") or {}).get(arm) or {}
    pins = s34.arm_pins(wt)
    if pins["head"] != parm.get("head"):
        raise Refused(f"arm worktree HEAD {pins['head'][:12]} is not the proven {arm} head {str(parm.get('head'))[:12]}")
    if sha256_file(registry) != parm.get("registry_sha256"):
        raise Refused(f"{REGISTRY} of the arm worktree differs from the proven blob")
    doc, entry = s34.registry_entry(registry)
    bad = arm_entry_problems(entry, arm)
    if bad:
        raise Refused("; ".join(bad))
    for script in ("clean_agent_env.sh", "stack_stop.sh"):
        if not (wt / "scripts" / script).is_file():
            raise Refused(f"arm worktree lacks scripts/{script}")
    pre = {"arm": arm, "out": out, "wt": wt, "registry": registry, "proof_sha256": proof_sha, "proof_base": proof.get("base"),
           "proof_gitlinks": proof.get("gitlinks"), "pins": pins, "doc": doc, "entry": entry}
    if schedule_needed:
        sdoc, ssha, ids, isha = load_schedule(a.schedule)
        if sdoc.get("base") != proof.get("base"):
            raise Refused(f"schedule frozen on {str(sdoc.get('base'))[:12]}, the arms branch from {str(proof.get('base'))[:12]}")
        limit = getattr(a, "limit", None)
        if limit is not None and not (isinstance(limit, int) and 0 < limit):
            raise Refused(f"--limit {limit!r}")
        rev = (sdoc.get("tokenizer") or {}).get("revision")
        tok = s34.load_tokenizer(W.TOKENIZER, getattr(a, "tokenizer_factory", None), revision=rev)
        got = s34.snapshot_revision(tok)[0]
        if got != rev:
            raise Refused(f"tokenizer revision {got!r} is not the schedule's {rev!r}")
        tkw = served_template_kwargs(entry)
        if tkw != sdoc.get("template_kwargs"):
            raise Refused(f"the arm's committed {MODEL} entry gives the template kwargs {tkw} (the worker applies them), "
                          f"not the schedule's {sdoc.get('template_kwargs')}")
        pre.update(schedule=sdoc, schedule_sha256=ssha, ids=ids, ids_sha256=isha, limit=limit, tok=tok,
                   tokenizer={"name": W.TOKENIZER, "revision": got}, template_kwargs=tkw)
    return pre


def launch_and_own(pre: dict, live, rec: dict, ready_timeout: float) -> dict:
    rec["launch"] = live.launch()
    if not live.router_listening(ready_timeout):
        raise Abort(f"no listener on :{ROUTER_PORT} from this launch within {ready_timeout} s")
    entry_blk = live.m50()
    if entry_blk.get("config_sha256") != rec["registry_sha256"]:
        raise Abort("M50: served config sha256 differs from the arm registry")
    owner = live.router_owner()
    bad = router_problems(owner, pre["wt"], live.descends(owner.get("pid")))
    if bad:
        raise Abort("; ".join(bad))
    return {"entry": entry_blk, "owner": owner}


def finish_stop(live, rec: dict, launched: bool, owned: bool, rc: int, ok_rc: tuple) -> int:
    if launched:
        try:
            rec["stop"] = live.stop() if owned else live.stop_launch()
        except Exception as e:  # noqa: BLE001
            rec["stop"] = {"error": f"{type(e).__name__}: {e}", "router_port_free": False, "launch_pids_alive": None}
        st = rec["stop"]
        if st.get("launch_pids_alive") != [] or (owned and not st.get("router_port_free")):
            if rc in ok_rc:
                rec["status"], rec["abort"] = "aborted", f"stop did not free :{ROUTER_PORT} / this launch's processes: {st}"
            rc = EXIT_ABORT
    rec["power_end"] = live.power()
    rec["finished"] = s34.now()
    return rc


def execute(pre: dict, live, timeout: float, ready_timeout: float, wlog_override=None) -> tuple[int, dict]:
    arm, wt = pre["arm"], pre["wt"]
    rec = {"schema": SCHEMA_ARM, "model": MODEL, "arm": arm, "worktree": portable(wt), "registry": portable(pre["registry"]),
           "registry_sha256": sha256_file(pre["registry"]), "pins": pre["pins"], "base": pre["proof_base"],
           "gitlinks": pre["proof_gitlinks"], "instrument_defaults": instrument_defaults(),
           "schedule_sha256": pre["schedule_sha256"], "ids_sha256": pre["ids_sha256"], "proof_sha256": pre["proof_sha256"],
           "limited": pre["limit"], "apc_env": APC_ENV, "tokenizer": pre["tokenizer"],
           "template_kwargs": pre["template_kwargs"], "max_tokens": MAX_TOKENS, "timeout_s": timeout,
           "instrument_sha256": sha256_file(__file__), "started": s34.now(),
           "power_start": live.power(), "processes": [], "status": "running"}
    n = len(pre["schedule"]["requests"]) if pre["limit"] is None else min(pre["limit"], len(pre["schedule"]["requests"]))
    watch = s34.Watch(2 * n, f"m87s1/{arm}")
    launched = owned = False
    rc = EXIT_PASS
    try:
        launched = True
        own = launch_and_own(pre, live, rec, ready_timeout)
        owned = True
        if not live.router_ready(ready_timeout):
            raise Abort(f"router /health not 200 within {ready_timeout} s")
        renv = own["owner"].get("env") or {}
        rec["router"] = {"entry": scrub(own["entry"]), "pid": own["entry"].get("pid"),
                         "config_sha256": own["entry"].get("config_sha256"),
                         "env": {k: renv.get(k) for k in list(APC_ENV) + ["MLX_VLM_CACHE_SESSION_MAX"]}}
        watch.start()
        pids = []
        for k in (1, 2):
            prec = run_process(live, k, arm, pre["schedule"], pre["ids"], pre["entry"], timeout, watch, pids, pre["limit"],
                               wlog_override, renv, pre["tok"], pre["template_kwargs"])
            pids.append(prec["worker"]["pid"])
            rec["processes"].append(prec)
        rec["router"]["exit"] = scrub(live.m50(own["entry"]))
        rec["status"] = "complete"
    except (Abort, Transport) as e:
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
        say(f"ABORT {arm}: {e}")
    except Exception as e:  # noqa: BLE001 — any other fault after launch is an abort, recorded, never a verdict
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    finally:
        watch.stop.set()
        rc = finish_stop(live, rec, launched, owned, rc, (EXIT_PASS,))
    if rc == EXIT_PASS:
        try:
            pins_after = s34.arm_pins(wt)
        except Refused as e:
            pins_after = {"error": str(e)}
        if pins_after != pre["pins"]:
            rec["status"], rec["abort"] = "aborted", f"arm worktree changed during the run: {str(pins_after)[:200]}"
            rc = EXIT_ABORT
    return rc, scrub(rec)


def cmd_run(a, live_factory=None) -> int:
    try:
        pre = preflight(a)
        live = (live_factory or M87Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                         extra_env=APC_ENV)
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy} (stop the stack: scripts/stack_stop.sh)")
        bad = power_problems(live.power())
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError, LookupError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    rc, rec = execute(pre, live, a.timeout, a.ready_timeout, getattr(a, "worker_log", None))
    out = pre["out"]
    if rc == EXIT_PASS:
        write_new(out, rec)
        say(f"arm {pre['arm']} recorded -> {out}")
    else:
        write_new(out.with_name(out.name + ".aborted.json"), rec)
        print(f"ABORTED: {rec.get('abort')}", file=sys.stderr)
    return rc


# =========================================================================================================== compare
def record_problems(rec: dict, arm: str, sdoc: dict, ssha: str, ids: dict, isha: str, proof: dict, psha: str) -> list:
    p = []
    if rec.get("schema") != SCHEMA_ARM or rec.get("status") != "complete":
        return [f"{arm}: schema {rec.get('schema')!r} status {rec.get('status')!r} (need a complete {SCHEMA_ARM})"]
    if rec.get("limited") is not None:
        return [f"{arm}: a --limit {rec.get('limited')} smoke record (never compared)"]
    if rec.get("arm") != arm:
        p.append(f"{arm}: the record is arm {rec.get('arm')!r}")
    if rec.get("schedule_sha256") != ssha or rec.get("ids_sha256") != isha:
        p.append(f"{arm}: recorded on another schedule / ids sidecar")
    if rec.get("proof_sha256") != psha:
        p.append(f"{arm}: recorded against another proof")
    if (rec.get("pins") or {}).get("head") != ((proof.get("arms") or {}).get(arm) or {}).get("head"):
        p.append(f"{arm}: record head is not the proven head")
    procs = rec.get("processes") or []
    if [x.get("process") for x in procs] != [1, 2]:
        return p + [f"{arm}: processes {[x.get('process') for x in procs]} (need 1, 2)"]
    if procs[0].get("worker", {}).get("pid") == procs[1].get("worker", {}).get("pid"):
        p.append(f"{arm}: both processes ran in one worker pid")
    want = [r["id"] for r in sdoc["requests"]]
    frozen = {r["id"]: r for r in sdoc["requests"]}
    for x in procs:
        rows = x.get("rows") or []
        got = [r.get("id") for r in rows]
        if got != want:
            p.append(f"{arm} process {x['process']}: rows {len(got)} {got[:3]}... != the schedule's {len(want)} (a row "
                     f"missing, extra or out of order)")
            continue
        replies = {}
        for r in rows:
            where = f"{arm} p{x['process']} {r['id']}"
            f = frozen[r["id"]]
            if r.get("body_sha256") != f["body_sha256"] or r.get("kind") != f["kind"] or r.get("case") != f["case"] \
                    or r.get("chat") != f["chat"]:
                p.append(f"{where}: not bound to its frozen request")
            try:
                sent = fill_body(f["body"], replies)
            except Refused as e:
                p.append(f"{where}: its body cannot be rebuilt from the arm's own replies ({e})")
                sent = None
            if sent is not None and sha256_bytes(canon(sent)) != r.get("sent_body_sha256"):
                p.append(f"{where}: the sent body is not its frozen template filled with this process's own replies")
            tail = r.get("prompt_ids_tail")
            tid = list(ids[r["id"]][: f["fixed_len"]]) + (tail if isinstance(tail, list) else [])
            if not isinstance(tail, list) or sha256_bytes(canon(tid)) != r.get("ids_sha256") \
                    or len(tid) != r.get("prompt_tokens_templated"):
                p.append(f"{where}: its templated ids (frozen fixed prefix + recorded tail) do not hash to ids_sha256")
            route = r.get("route") or {}
            b = route.get("restored_tokens")
            if not isinstance(b, int) or not isinstance(route.get("route"), str):
                p.append(f"{where}: route record malformed")
                continue
            if r.get("prefix_fingerprint") != fingerprint(tid, b):
                p.append(f"{where}: prefix fingerprint is not its templated ids' prefix of length {b}")
            if r.get("partition") != [b, route.get("prefill_tokens"), route.get("replayed_tokens")]:
                p.append(f"{where}: partition does not restate its route record")
            if f["kind"] == "cancel":
                if not isinstance(r.get("cancel"), dict):
                    p.append(f"{where}: cancel row without its cancel record")
                continue
            rep = r.get("reply")
            if not (isinstance(rep, dict) and isinstance(rep.get("content"), str) and isinstance(rep.get("reasoning"), str)
                    and isinstance(rep.get("tool_calls"), list)):
                p.append(f"{where}: no recorded reply (content, reasoning, tool calls) for the turns that carry it")
            else:
                replies[r["id"]] = rep
            ident = r.get("identity")
            if not isinstance(ident, dict) or tuple(sorted(ident)) != IDENTITY_KEYS:
                p.append(f"{where}: identity fields {sorted(ident) if isinstance(ident, dict) else ident!r}")
            elif r.get("identity_sha256") != sha256_bytes(canon(ident)):
                p.append(f"{where}: identity_sha256 does not hash its identity")
            elif not all(isinstance(ident.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", ident[k])
                         for k in ("content_sha256", "reasoning_sha256")):
                p.append(f"{where}: content / reasoning digest missing (nothing captured is not an identity)")
            if not isinstance(r.get("cached_tokens"), int):
                p.append(f"{where}: cached_tokens missing")
            if not isinstance(r.get("prompt_tokens"), int):
                p.append(f"{where}: the worker's prompt_tokens missing (token parity unrecorded)")
            if not isinstance(r.get("telemetry_problems"), list):
                p.append(f"{where}: no telemetry_problems list")
    return p


def rows_of(rec: dict) -> dict:
    return {x["process"]: {r["id"]: r for r in x["rows"]} for x in rec["processes"]}


def route_key(r: dict) -> tuple:
    return (r["route"]["route"], r["route"]["restored_tokens"], r["prefix_fingerprint"], tuple(r["partition"]))


def boundary_key(r: dict) -> tuple:
    return (r["route"]["restored_tokens"], r["prefix_fingerprint"])


def stability(by: dict, rid: str) -> dict:
    a, b = by[1][rid], by[2][rid]
    return {"identity": a.get("identity_sha256") == b.get("identity_sha256"), "route": route_key(a) == route_key(b),
            "history": a.get("sent_body_sha256") == b.get("sent_body_sha256")}


def telemetry_ok(arm: str, r: dict) -> bool:
    return arm == "old" or (not r.get("telemetry_problems") and isinstance(r.get("apc_memory"), dict))


def losses_of(r: dict) -> list:
    return [x for x in (r.get("apc_memory") or {}).get("losses") or [] if isinstance(x, dict)]


def parity_index(rows: dict) -> dict:
    """{rid: None (parity holds) | reason} for one process of one arm: the worker's reported `prompt_tokens` against the
    driver's templated length of the body it sent (`prompt_tokens_templated`). The driver's coordinates (`exact_hi`, the
    prefix fingerprints) and the worker's (restored boundary, cached_tokens, loss boundaries) are comparable only where
    the two agree; a mismatch makes every check consuming the row INCONCLUSIVE (never PASS, never FAIL). A cancelled
    stream reports no usage: its parity holds when a non-cancel row of the same process was sent the same ids (the retry)
    with matching parity, else it is unverified (INCONCLUSIVE)."""
    def holds(r):
        t, w = r.get("prompt_tokens_templated"), r.get("prompt_tokens")
        return isinstance(t, int) and isinstance(w, int) and t == w
    ok_ids = {r.get("ids_sha256") for r in rows.values() if r.get("kind") != "cancel" and holds(r)}
    out = {}
    for rid, r in rows.items():
        t, w = r.get("prompt_tokens_templated"), r.get("prompt_tokens")
        if r.get("kind") == "cancel" and w is None:
            out[rid] = None if r.get("ids_sha256") in ok_ids else (
                f"token parity unverified: a cancelled stream reports no prompt_tokens and no row of the process was sent "
                f"its ids with matching parity (templated {t!r})")
        elif holds(r):
            out[rid] = None
        else:
            out[rid] = f"token parity: worker prompt_tokens {w!r} != driver templated length {t!r}"
    return out


def parity_reasons(par: dict, rids) -> list:
    return [f"{rid} {par[rid]}" for rid in rids if par.get(rid)]


def reply_unconverged(r: dict) -> str | None:
    """None when a served reply converged (v0.2.3): `finish_reason` `stop` with non-empty content, or `tool_calls` with
    the calls (`CONVERGED`); else the reason (a budget hit, an empty content -- the server's canonical retention keeps
    nothing for an empty content)."""
    fin = (r.get("identity") or {}).get("finish_reason")
    rep = r.get("reply") if isinstance(r.get("reply"), dict) else {}
    field = CONVERGED.get(fin)
    val = rep.get(field) if field else None
    if (val.strip() if isinstance(val, str) else val):
        return None
    content = rep.get("content")
    return f"finish_reason {fin!r}" + ("" if isinstance(content, str) and content.strip() else ", empty content")


def control_index(sdoc: dict, rows: dict) -> dict:
    """{rid: None | reason} for one process of one arm: a request whose body carries a reply this process served that did
    not converge (`reply_unconverged`) is no control -- every comparison consuming it is INCONCLUSIVE (never PASS, never
    FAIL), with this reason."""
    out = {}
    for req in sdoc["requests"]:
        bad = [f"{c}: {why}" for c in req.get("carries") or [] if c in rows for why in [reply_unconverged(rows[c])] if why]
        out[req["id"]] = f"no control: the body carries a reply that did not converge ({'; '.join(bad)})" if bad else None
    return out


def cell_violations(arm: str, req: dict, r: dict, hi_src: tuple) -> tuple[list, list]:
    """(violations, unobservable) of one row against its expectation cell: the frozen route and lower bound, and the exact
    upper bound `hi_src` = (bound, source) of `exact_hi` from the recorded ids (the frozen `hi` is an estimate, never
    enforced): a boundary above it is stale KV, whatever the frozen table says."""
    e = req["expect"][arm]
    v, u = [], []
    route, b = r["route"]["route"], r["route"]["restored_tokens"]
    if route not in e["route"]:
        v.append(f"route {route} not in {e['route']}")
    hi, src = hi_src
    if b < e["lo"]:
        v.append(f"boundary {b} below the frozen lower bound {e['lo']}")
    if b > hi:
        v.append(f"boundary {b} above the exact bound {hi} (common prefix with {src or 'no earlier request'} -- its "
                 f"prompt or its retained history rendering -- + {HI_SLACK}): stale KV")
    c = r.get("cached_tokens")
    if req["kind"] != "cancel" and isinstance(c, int) and not (e["lo"] <= c <= hi):
        v.append(f"cached_tokens {c} outside [{e['lo']}, {hi}] (frozen lower bound, exact upper bound)")
    needs_tel = e["require_windows"] or e["require_any_windows"] or e["forbid_windows"] or e["require_losses"] \
        or e["forbid_losses"]
    if needs_tel and not telemetry_ok(arm, r):
        u.append(f"telemetry unusable ({r.get('telemetry_problems')}): window / loss expectations unobservable")
        return v, u
    kinds = window_kinds(r.get("apc_memory"))
    done = [w.get("kind") for w in conversions_of(r.get("apc_memory")) if w.get("outcome") == "done"]
    for k in e["require_windows"]:
        if k not in done:
            v.append(f"no completed {k} window")
    if e["require_any_windows"] and not any(k in done for k in e["require_any_windows"]):
        v.append(f"none of {e['require_any_windows']} windows")
    for k in e["forbid_windows"]:
        if k in kinds:
            v.append(f"a {k} window (forbidden)")
    reasons = [x.get("reason") for x in losses_of(r)]
    for k in e["require_losses"]:
        if k not in reasons:
            v.append(f"no {k} loss recorded")
    for k in e["forbid_losses"]:
        if k in reasons:
            v.append(f"a {k} loss (forbidden)")
    return v, u


def expectation_check(arm: str, sdoc: dict, by: dict, ids: dict, history: dict | None = None) -> dict:
    """Every request's route, boundary, cached tokens, windows and losses against the frozen table (both processes), plus
    the case-level expectations. A new arm's violation is a FAIL of the candidate; old's (today's stack) makes the table
    INCONCLUSIVE; an unobservable cell INCONCLUSIVE. A cell consumes its own row and every earlier row of its case (the
    sources `exact_hi` scans): a token-parity mismatch on any of them makes the cell INCONCLUSIVE, as a case expectation
    with one on any row of the case. `history`: {process: {rid: retained history rendering ids}} (v0.2.4), None when
    unavailable (the prompt-only bound)."""
    fails, inc = [], []
    non_control = 0
    for k in (1, 2):
        his = exact_hi(sdoc, ids, by[k], (history or {}).get(k))
        par = parity_index(by[k])
        ctl = control_index(sdoc, by[k])
        case, upto = None, []
        for req in sdoc["requests"]:
            if req["case"] != case:
                case, upto = req["case"], []
            upto.append(req["id"])
            bad = parity_reasons(par, upto)
            if bad:
                inc.append(f"p{k} {req['id']}: route / boundary / cached-token cell not judged ({'; '.join(bad)})")
                continue
            if ctl[req["id"]]:
                # the carried reply decides what the server retained (an empty content is not retained): the cell's
                # route / boundary expectation is not judged
                inc.append(f"p{k} {req['id']}: route / boundary / cached-token cell not judged ({ctl[req['id']]})")
                non_control += 1
                continue
            v, u = cell_violations(arm, req, by[k][req["id"]], his[req["id"]])
            (inc if arm == "old" else fails).extend(f"p{k} {req['id']}: {x}" for x in v)
            inc.extend(f"p{k} {req['id']}: {x}" for x in u)
        for case, ce in (sdoc.get("case_expect") or {}).items():
            e = ce.get(arm)
            if not e:
                continue
            rows = [by[k][r["id"]] for r in sdoc["requests"] if r["case"] == case]
            bad = parity_reasons(par, [r["id"] for r in rows])
            if bad:
                inc.append(f"p{k} case {case}: case expectations not judged ({'; '.join(bad)})")
                continue
            nc = [f"{r['id']} {ctl[r['id']]}" for r in rows if ctl.get(r["id"])]
            if nc:
                inc.append(f"p{k} case {case}: case expectations not judged ({'; '.join(nc)})")
                non_control += 1
                continue
            if not all(telemetry_ok(arm, r) for r in rows):
                inc.append(f"p{k} case {case}: telemetry unusable on some row (case expectations unobservable)")
                continue
            done = [w.get("kind") for r in rows for w in conversions_of(r.get("apc_memory")) if w.get("outcome") == "done"]
            reasons = [x.get("reason") for r in rows for x in losses_of(r)]
            for w in e.get("require_windows", ()):
                if w not in done:
                    fails.append(f"p{k} case {case}: no completed {w} window in the case")
            for w in e.get("require_losses", ()):
                if w not in reasons:
                    fails.append(f"p{k} case {case}: no {w} loss in the case (the warm drop did not occur)")
            for w in e.get("forbid_losses", ()):
                if w in reasons:
                    fails.append(f"p{k} case {case}: a {w} loss in the case (forbidden)")
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "fail": fails, "inconclusive": inc, "non_control": non_control}


def control_proven(sdoc: dict, by4: dict) -> dict:
    """{rid: bool}: new4 serves the request as a transparency control (the table marks it eligible AND both processes'
    windows hold zero conversions)."""
    out = {}
    for req in sdoc["requests"]:
        rid = req["id"]
        ok = req["kind"] != "cancel" and req["expect"]["new4"]["control"]
        for k in (1, 2):
            r = by4[k][rid]
            ok = ok and telemetry_ok("new4", r) and not conversions_of(r.get("apc_memory"))
        out[rid] = bool(ok)
    return out


EMPTY_SHA256 = sha256_bytes(b"")


def empty_response(r: dict) -> bool:
    """Empty content AND empty reasoning (or neither captured): not an identity witness, whatever the other fields."""
    ident = r.get("identity") or {}
    return all(ident.get(k) in (None, EMPTY_SHA256) for k in ("content_sha256", "reasoning_sha256"))


def same_history(ba: dict, bb: dict, rid: str, k: int) -> bool:
    """The request was sent with the same body (its whole history: user / tool text and every carried reply) on both arms
    in process k."""
    a, b = ba[k][rid].get("sent_body_sha256"), bb[k][rid].get("sent_body_sha256")
    return isinstance(a, str) and a == b


def identity_items(rids, la, lb, ba, bb, key, sdoc=None) -> tuple[dict, list, list]:
    """Compare served identity on `rids` whose whole history is identical on both arms (each process) and where
    `key(row)` agrees on both arms in both processes; returns (per item, compared, fails). With `sdoc`, a request whose
    body carries a reply that did not converge on either arm in either process (`control_index`) is no control:
    INCONCLUSIVE with that reason (`non_control`), never compared."""
    per, compared, fails = {}, [], []
    par = {(lab, k): parity_index(x[k]) for lab, x in ((la, ba), (lb, bb)) for k in (1, 2)}
    ctl = {(lab, k): control_index(sdoc, x[k]) for lab, x in ((la, ba), (lb, bb)) for k in (1, 2)} if sdoc else {}
    for rid in rids:
        sa, sb = stability(ba, rid), stability(bb, rid)
        ka = {key(ba[k][rid]) for k in (1, 2)}
        kb = {key(bb[k][rid]) for k in (1, 2)}
        nc = [f"{lab} p{k} {ctl[(lab, k)][rid]}" for lab, k in ctl if ctl[(lab, k)].get(rid)]
        if nc:
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "; ".join(nc), "non_control": True}
            continue
        if not (sa["history"] and sb["history"]):
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "the body differs between the repeats (an earlier reply "
                                                             "differed within the arm)"}
            continue
        if not all(same_history(ba, bb, rid, k) for k in (1, 2)):
            per[rid] = {"verdict": "REPORTED", "reason": "the history differs between the arms (an earlier served reply "
                                                         "differed): reported, not compared"}
            continue
        bad = [f"{lab} p{k} {par[(lab, k)][rid]}" for lab, k in par if par[(lab, k)].get(rid)]
        if bad:
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "token parity: " + "; ".join(bad),
                        "token_parity": {f"{lab} p{k}": [x[k][rid].get("prompt_tokens_templated"),
                                                         x[k][rid].get("prompt_tokens")]
                                         for lab, x in ((la, ba), (lb, bb)) for k in (1, 2)}}
            continue
        if not (sa["route"] and sb["route"]):
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "route / boundary differs between the repeats"}
            continue
        if ka != kb:
            per[rid] = {"verdict": "REPORTED", "reason": "different boundary / route: reported, not compared",
                        la: list(ka)[0][:2], lb: list(kb)[0][:2]}
            continue
        if not (sa["identity"] and sb["identity"]):
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "a within-arm repeat differs"}
            continue
        da, db = ba[1][rid]["identity_sha256"], bb[1][rid]["identity_sha256"]
        if da == db and any(empty_response(x[k][rid]) for x in (ba, bb) for k in (1, 2)):
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "empty content and reasoning on both arms: an empty response "
                                                             "is not an identity witness"}
            continue
        compared.append(rid)
        if da == db:
            per[rid] = {"verdict": "PASS", "digest": da}
        else:
            per[rid] = {"verdict": "FAIL", "digests": {la: da, lb: db}}
            fails.append(rid)
    return per, compared, fails


def rule_a(arm: str, sdoc: dict, by: dict, by4: dict, controls: dict) -> dict:
    rids = [r["id"] for r in sdoc["requests"] if controls[r["id"]]]
    per, compared, fails = identity_items(rids, arm, "new4", by[arm], by4, boundary_key, sdoc)
    witnesses = [rid for rid in compared if all(telemetry_ok(arm, by[arm][k][rid]) and any(
        w.get("outcome") == "done" for w in conversions_of(by[arm][k][rid].get("apc_memory"))) for k in (1, 2))]
    inc = [f"{rid}: {v['reason']}" for rid, v in per.items() if v["verdict"] == "INCONCLUSIVE"]
    if len(compared) < MIN_A:
        inc.append(f"compared set {len(compared)} < the frozen minimum {MIN_A} (never PASS)")
    if not witnesses:
        inc.append("no converted-vs-unconverted witness (a compared request with a completed conversion on "
                   f"{arm} and none on new4)")
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "pair": [arm, "new4"], "compared": len(compared), "witnesses": witnesses,
            "controls": sum(controls.values()), "fail": fails, "inconclusive": inc, "items": per,
            "non_control": sum(1 for v in per.values() if v.get("non_control"))}


def victim_chats(windows: dict, boundary: int) -> list:
    """The chat(s) of the case whose frozen retained-boundary window holds a loss's `chat_boundary` (attribution by
    boundary: the fork's loss record carries no fingerprint; the freeze refuses overlapping windows, so at most one)."""
    return sorted(c for c, (lo, hi) in (windows or {}).items() if lo <= boundary <= hi)


def rule_c(arm: str, sdoc: dict, by_old: dict, by: dict) -> dict:
    rids = [r["id"] for r in sdoc["requests"] if r["kind"] != "cancel"]
    per, compared, fails = identity_items(rids, "old", arm, by_old, by, route_key, sdoc)
    inc = [f"{rid}: {v['reason']}" for rid, v in per.items() if v["verdict"] == "INCONCLUSIVE"]
    if len(compared) < MIN_C:
        inc.append(f"compared set {len(compared)} < the frozen minimum {MIN_C} (never PASS)")
    reusing = [rid for rid in compared if all(isinstance(x[k][rid].get("cached_tokens"), int)
                                              and x[k][rid]["cached_tokens"] > 0 for x in (by_old, by) for k in (1, 2))]
    if len(reusing) < MIN_C_REUSE:
        inc.append(f"{len(reusing)} compared rows reuse a cache on both arms (< the frozen minimum {MIN_C_REUSE}: a set of "
                   "cold rows never PASSes)")
    windows = sdoc.get("retained_windows") or {}
    shortfalls, unexplained = [], []
    par = {k: parity_index(by[k]) for k in (1, 2)}
    ctl = {(x, k): control_index(sdoc, b[k]) for x, b in (("old", by_old), (arm, by)) for k in (1, 2)}
    non_control = sum(1 for v in per.values() if v.get("non_control"))
    order = [r["id"] for r in sdoc["requests"]]
    for k in (1, 2):
        for i, rid in enumerate(order):
            req = sdoc["requests"][i]
            if req["kind"] == "cancel":
                continue
            o, n = by_old[k][rid], by[k][rid]
            if not (isinstance(n.get("cached_tokens"), int) and isinstance(o.get("cached_tokens"), int)):
                continue
            if n["cached_tokens"] >= o["cached_tokens"]:
                continue
            if not same_history(by_old, by, rid, k):
                # an earlier reply differed: the two prompts are not the same request, their reuse is not comparable
                shortfalls.append({"process": k, "request": rid, "new": n["cached_tokens"], "old": o["cached_tokens"],
                                   "losses": [], "why": "history differs between the arms (reported, not compared)"})
                continue
            if req["expect"][arm]["route"] == ["cold"]:
                # the table makes NEW cold here (a case's first turn after the case reset): old's reuse there is not
                # admissible on NEW
                shortfalls.append({"process": k, "request": rid, "new": n["cached_tokens"], "old": o["cached_tokens"],
                                   "losses": [], "why": "cold by the table (after the case reset)"})
                continue
            case_rows = [by[k][q] for q in order[: i + 1] if by[k][q]["case"] == req["case"]]
            bad = parity_reasons(parity_index(by_old[k]), [rid]) + parity_reasons(par[k], [r["id"] for r in case_rows])
            if bad:
                inc.append(f"p{k} {rid}: reuse shortfall {n['cached_tokens']} < old {o['cached_tokens']} not judged "
                           f"({'; '.join(bad)})")
                continue
            nc = [f"{x} {ctl[(x, k)][rid]}" for x in ("old", arm) if ctl[(x, k)].get(rid)]
            if nc:
                inc.append(f"p{k} {rid}: reuse shortfall {n['cached_tokens']} < old {o['cached_tokens']} not judged "
                           f"({'; '.join(nc)})")
                non_control += 1
                continue
            if not all(telemetry_ok(arm, r) for r in case_rows):
                inc.append(f"p{k} {rid}: reuse shortfall {n['cached_tokens']} < old {o['cached_tokens']} with the case's "
                           "loss records unobservable")
                continue
            cw = windows.get(req["case"]) or {}
            explain = [dict(x, victim_chats=victim_chats(cw, int(x.get("chat_boundary") or 0))) for r in case_rows
                       for x in losses_of(r) if x.get("reason") in REASONS
                       and n["cached_tokens"] < int(x.get("chat_boundary") or 0)]
            explain = [x for x in explain if req["chat"] in x["victim_chats"]]
            item = {"process": k, "request": rid, "new": n["cached_tokens"], "old": o["cached_tokens"],
                    "losses": explain}
            if explain:
                shortfalls.append(item)
            else:
                unexplained.append(item)
    if unexplained:
        fails = fails + [f"p{u['process']} {u['request']}: reuses {u['new']} < old {u['old']} without a loss naming chat "
                         f"and reason" for u in unexplained]
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "pair": ["old", arm], "compared": len(compared), "fail": fails, "inconclusive": inc,
            "explained_shortfalls": shortfalls, "items": per, "non_control": non_control}


def cancel_smoke(arm: str, sdoc: dict, by: dict) -> dict:
    """The served cancel smoke: a mid-stream cancel (some chunks, no finish, no [DONE]), the worker cleaned up before the
    retry (in flight 0; a terminal apc_memory record on the new arms, outcome cancelled); the retry's route / loss as the
    table (checked by the expectations). A late cancel is INCONCLUSIVE, never PASS."""
    fails, inc = [], []
    reqs = sdoc["requests"]
    i = [r["kind"] for r in reqs].index("cancel")
    rid = reqs[i]["id"]
    for k in (1, 2):
        c = by[k][rid].get("cancel") or {}
        late = bool(c.get("finish_seen") or c.get("done_seen"))
        if not c.get("chunks_received"):
            inc.append(f"p{k}: no chunk received before the cancel")
        if late:
            inc.append(f"p{k}: the stream finished before the cancel (a late cancel: nothing was cancelled)")
        cl = c.get("cleanup") or {}
        if cl.get("in_flight") != 0:
            fails.append(f"p{k}: worker still had {cl.get('in_flight')!r} request(s) in flight before the retry")
        if arm != "old" and not late:
            if not cl.get("terminal_records"):
                fails.append(f"p{k}: no terminal apc_memory record for the cancelled request")
            elif c.get("terminal_outcome") != "cancelled":
                fails.append(f"p{k}: terminal outcome {c.get('terminal_outcome')!r} (need cancelled)")
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "request": rid, "fail": fails, "inconclusive": inc}


def rates_report(recs: dict, sdoc: dict) -> dict:
    """The worker's per-request prefill / decode rates, per arm, with the arm's run order (by start time) and power state
    beside them -- descriptive only (spec v0.2.1, R6): never a verdict, never a latency claim. `prefill_tok_s` is an
    effective rate on a cache hit, so `cached_tokens` stays beside it."""
    order = sorted(ARMS, key=lambda a: str(recs[a].get("started")))
    out = {"note": "descriptive only: never a verdict or a latency claim (stage 1 residual R6)", "run_order": order}
    for arm in ARMS:
        rec = recs[arm]
        per = {}
        for x in rec["processes"]:
            for r in x["rows"]:
                if r.get("kind") == "cancel":
                    continue
                per.setdefault(r["id"], {})[f"p{x['process']}"] = {
                    "prefill_tok_s": r.get("prefill_tok_s"), "decode_tok_s": r.get("decode_tok_s"),
                    "cached_tokens": r.get("cached_tokens"), "prompt_tokens": r.get("prompt_tokens"),
                    "route": (r.get("route") or {}).get("route")}
        out[arm] = {"order": order.index(arm) + 1, "started": rec.get("started"), "finished": rec.get("finished"),
                    "power_start": rec.get("power_start"), "power_end": rec.get("power_end"),
                    "per_request": {q["id"]: per.get(q["id"]) for q in sdoc["requests"] if q["id"] in per}}
    return out


def history_bound(sdoc: dict, ids: dict, by: dict, tokenizer, why: str | None = None) -> tuple[dict | None, dict]:
    """({arm: {process: {rid: history ids}}} or None, the verdict's `exact_bound` report): the retained history renderings
    of spec v0.2.4 from `tokenizer` (V's, at the schedule's revision) with the schedule's template kwargs. None (the
    prompt-only bound, stricter) when no tokenizer is given or it does not reproduce every recorded sent id list."""
    rule = ("restored boundary <= max over earlier requests of the case and process of (common prefix with its sent ids, "
            "+ its generated span where its whole prompt is contained; common prefix with its retained history rendering: "
            "its messages + its carried reply, no generation prompt) + HI_SLACK")
    if tokenizer is None:
        return None, {"history_rendering": False, "reason": why or "no tokenizer given: prompt-only bound", "rule": rule}
    memo, out = {}, {}
    try:
        for arm in ARMS:
            out[arm] = {k: history_renderings(sdoc, ids, by[arm][k], tokenizer, sdoc.get("template_kwargs"), memo)
                        for k in (1, 2)}
    except HistoryUnavailable as e:
        return None, {"history_rendering": False, "reason": f"{e}: prompt-only bound", "rule": rule}
    return out, {"history_rendering": True, "reason": None, "rule": rule,
                 "tokenizer": {"name": W.TOKENIZER, "revision": s34.snapshot_revision(tokenizer)[0]},
                 "template_kwargs": sdoc.get("template_kwargs")}


def compare(recs: dict, sdoc: dict, ssha: str, ids: dict, isha: str, proof: dict, psha: str, *, tokenizer=None,
            tokenizer_note: str | None = None) -> dict:
    bad = []
    for arm in ARMS:
        bad += record_problems(recs[arm], arm, sdoc, ssha, ids, isha, proof, psha)
    if bad:
        raise Refused("; ".join(bad[:8]))
    by = {arm: rows_of(recs[arm]) for arm in ARMS}
    bypass = sorted({f"{arm} p{k} {rid}" for arm in ARMS for k in (1, 2) for rid, r in by[arm][k].items()
                     if r["route"]["route"] == "bypass"})
    repeat = {arm: {rid: stability(by[arm], rid) for rid in by[arm][1]} for arm in ARMS}
    controls = control_proven(sdoc, by["new4"])
    hist, bound_report = history_bound(sdoc, ids, by, tokenizer, tokenizer_note)
    checks = {f"expectations_{arm}": expectation_check(arm, sdoc, by[arm], ids, (hist or {}).get(arm)) for arm in ARMS}
    for arm in LIMITED_ARMS:
        checks[f"a_{arm}"] = rule_a(arm, sdoc, by, by["new4"], controls)
    for arm in NEW_ARMS:
        checks[f"c_{arm}"] = rule_c(arm, sdoc, by["old"], by[arm])
    for arm in ARMS:
        checks[f"cancel_{arm}"] = cancel_smoke(arm, sdoc, by[arm])
    overall = "VOID" if bypass else combine(c["verdict"] for c in checks.values())
    return {"schema": SCHEMA_VERDICT, "model": MODEL, "at": s34.now(),
            "level": "served response identity (sha256 of raw reasoning, content and tool calls, completion_tokens, "
                     "finish_reason); token ids: I1 (3(b))", "schedule_sha256": ssha, "ids_sha256": isha,
            "proof_sha256": psha, "base": proof.get("base"), "gitlinks": proof.get("gitlinks"),
            "instrument_defaults": instrument_defaults(), "void": bypass,
            "controls_proven": sorted(r for r, ok in controls.items() if ok),
            "controls_disproved": sorted(r["id"] for r in sdoc["requests"] if r["expect"]["new4"]["control"]
                                         and r["kind"] != "cancel" and not controls[r["id"]]),
            "repeat": {arm: sorted(rid for rid, s in v.items() if not (s["identity"] and s["route"] and s["history"]))
                       for arm, v in repeat.items()},
            "token_parity": token_parity_report(by), "exact_bound": bound_report,
            "non_controls": non_control_report(sdoc, by, checks),
            "checks": checks, "overall": overall, "rates": rates_report(recs, sdoc)}


def non_control_report(sdoc: dict, by: dict, checks: dict) -> dict:
    """v0.2.3: every row (arm, process) whose body carries a reply that did not converge (finish_reason other than `stop`
    / `tool_calls`, or an empty content), its reason, the replies served without converging, and how many comparisons
    (identity items, expectation cells, reuse checks) were made INCONCLUSIVE for it, per check and in total."""
    rows, replies = [], []
    for arm in ARMS:
        for k in (1, 2):
            for rid, why in control_index(sdoc, by[arm][k]).items():
                if why:
                    rows.append({"arm": arm, "process": k, "request": rid, "reason": why})
            for rid, r in by[arm][k].items():
                if r.get("kind") != "cancel" and reply_unconverged(r):
                    replies.append({"arm": arm, "process": k, "request": rid, "reason": reply_unconverged(r)})
    per = {name: c.get("non_control", 0) for name, c in checks.items() if c.get("non_control")}
    return {"rows": rows, "count": len(rows), "unconverged_replies": replies,
            "inconclusive_comparisons": sum(per.values()), "per_check": per}


def token_parity_report(by: dict) -> list:
    """Every row whose worker prompt_tokens differs from the driver's templated length (or is unverified), with both
    numbers; the checks consuming such a row are INCONCLUSIVE."""
    out = []
    for arm in ARMS:
        for k in (1, 2):
            for rid, why in parity_index(by[arm][k]).items():
                if why:
                    r = by[arm][k][rid]
                    out.append({"arm": arm, "process": k, "request": rid,
                                "templated": r.get("prompt_tokens_templated"), "worker": r.get("prompt_tokens"),
                                "reason": why})
    return out


def compare_tokenizer(a, sdoc: dict) -> tuple[object | None, str | None]:
    """(V's tokenizer for the retained history renderings, None) or (None, why): `--tokenizer-factory` when given, else
    V's tokenizer from the local HF cache at the schedule's recorded revision (offline: the box that ran the arms holds
    it). A load failure or another revision leaves the prompt-only bound, recorded in the verdict -- never a refusal."""
    rev = (sdoc.get("tokenizer") or {}).get("revision")
    fac = getattr(a, "tokenizer_factory", None)
    try:
        if fac:
            tok = s34.load_tokenizer(W.TOKENIZER, fac)
        else:
            from transformers import AutoTokenizer  # noqa: E402  lazy: heavy
            tok = AutoTokenizer.from_pretrained(W.TOKENIZER, local_files_only=True, **({"revision": rev} if rev else {}))
    except Exception as e:  # noqa: BLE001  any load failure: the stricter prompt-only bound, recorded
        return None, f"V's tokenizer unavailable ({type(e).__name__}: {e}): prompt-only bound"
    got = s34.snapshot_revision(tok)[0]
    if got != rev:
        return None, f"tokenizer revision {got!r} is not the schedule's {rev!r}: prompt-only bound"
    return tok, None


def cmd_compare(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        sdoc, ssha, ids, isha = load_schedule(a.schedule)
        proof, psha = load_proof(a.proof)
        recs = {arm: W.load_json_sha(getattr(a, arm))[0] for arm in ARMS}
        tok, why = compare_tokenizer(a, sdoc)
        verdict = compare(recs, sdoc, ssha, ids, isha, proof, psha, tokenizer=tok, tokenizer_note=why)
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {type(e).__name__}: {e}" if not isinstance(e, Refused) else f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, verdict)
    eb = verdict["exact_bound"]
    if not eb["history_rendering"]:
        print(f"NOTE: exact bound without the retained history renderings ({eb['reason']})", file=sys.stderr)
    print(json.dumps({k: v["verdict"] for k, v in verdict["checks"].items()} | {
        "overall": verdict["overall"], "non_control_rows": verdict["non_controls"]["count"],
        "non_control_inconclusive": verdict["non_controls"]["inconclusive_comparisons"]}))
    return VERDICT_RC[verdict["overall"]]


# ================================================================================================== I3: capacity
CAP_PHASES = {"new1": ("two",), "new2": ("two", "three")}
CAP_C_SEED = 3503
# v0.2.4: every chat from a fresh corpus window (S35's bodies hold literal media placeholders); one seeded draw sequence per
# chat, the next disjoint window taken when a sized prompt's V-tokenized ids hold a media placeholder token id of V's config
CAP_WINDOW_SEEDS = {"A": 3511, "B": 3512, "C": CAP_C_SEED}
CAP_WINDOW_TRIES = 200
# V's config keys naming media placeholder tokens: the worker's own set (`mlx_vlm.apc.multimodal_token_ids_from_config`:
# image / video token id / index) plus the vision span markers and audio (stricter: none of them may appear)
MEDIA_CONFIG_KEYS = ("image_token_id", "image_token_index", "video_token_id", "video_token_index", "vision_start_token_id",
                     "vision_end_token_id", "audio_token_id", "audio_token_index")
CAP_IDLE_S = s34.CAP_IDLE_S
S35_IDS = {("warmup", 1): "capacity/warmup/warmup/t1", ("A", 1): "capacity/session-A/first/t1",
           ("B", 1): "capacity/session-B/first/t1", ("A", 2): "capacity/session-A/first/t2",
           ("B", 2): "capacity/session-B/first/t2"}
CAP_LAYOUT = (("two", "warmup", 1, 0), ("two", "A", 1, 0), ("two", "B", 1, 0), ("two", "A", 2, CAP_IDLE_S), ("two", "B", 2, 0),
              ("three", "C", 1, 0), ("three", "A", 3, 0), ("three", "B", 3, 0), ("three", "C", 2, 0))
REUSE_MIN = s34.REUSE_MIN_FRAC


def cap_rid(phase, chat, turn) -> str:
    return f"capacity/{phase}/{chat}/t{turn}"


def capacity_doc_problems(doc: dict) -> list:
    if doc.get("schema") != SCHEMA_CAPACITY:
        return [f"schema {doc.get('schema')!r}"]
    reqs = doc.get("requests") or []
    want = [cap_rid(*w[:3]) for w in CAP_LAYOUT]
    if [r.get("id") for r in reqs] != want:
        return [f"capacity roster {[r.get('id') for r in reqs]} != {want}"]
    p = []
    for r, w in zip(reqs, CAP_LAYOUT):
        if (r.get("phase"), r.get("chat"), r.get("turn"), r.get("idle_before_s")) != w:
            p.append(f"{r['id']}: layout fields differ")
        b = (doc.get("bodies") or {}).get(r.get("body_sha256"))
        if b is None or sha256_bytes(canon(b)) != r.get("body_sha256"):
            p.append(f"{r['id']}: body missing or not hashing to body_sha256")
        if not (isinstance(r.get("frozen_prompt_tokens"), int) and r["frozen_prompt_tokens"] > 0):
            p.append(f"{r['id']}: frozen_prompt_tokens")
    return p


def corpus_root(corpus: dict, repo: Path) -> Path:
    """The repository S35's capacity corpus commit lives in: its recorded `corpus.root` (portable `$HOME` form; S35 read the
    mlx-vlm submodule), else the stack. The corpus sha256 check after reading guards against a wrong root."""
    commit = corpus.get("commit") or ""
    candidates = []
    if corpus.get("root"):
        candidates.append(Path(os.path.expandvars(str(corpus["root"]))))
    candidates.append(Path(repo) / "src" / "mlx-vlm")  # the submodule S35 read, under a relocated checkout
    for p in candidates:
        if p.is_dir() and commit and subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=str(p),
                                                    capture_output=True).returncode == 0:
            return p.resolve()
    return Path(repo).resolve()


def media_token_ids(config: dict) -> dict:
    """{config key: token id} of V's media placeholder tokens (`MEDIA_CONFIG_KEYS`, top level and `text_config`)."""
    out = {}
    for blk in (config, (config or {}).get("text_config") or {}):
        for k in MEDIA_CONFIG_KEYS:
            v = blk.get(k) if isinstance(blk, dict) else None
            if isinstance(v, int) and not isinstance(v, bool) and k not in out:
                out[k] = v
    return out


def _v_config(a) -> tuple[dict, str]:
    """V's committed model config (config.json of its HF repository, the worker's `model.config`) and its sha256."""
    try:
        from huggingface_hub import hf_hub_download  # noqa: E402  lazy: heavy
    except ImportError as e:
        raise Refused(f"huggingface_hub unavailable: V's config (media token ids) cannot be read: {e}") from e
    try:
        p = Path(hf_hub_download(s34.V_TOKENIZER, "config.json"))
    except Exception as e:  # noqa: BLE001  any hub / cache failure refuses, named
        raise Refused(f"V's config.json cannot be read ({type(e).__name__}: {e})") from e
    return json.loads(p.read_text()), sha256_file(p)


def cap_chat_ids(tok, messages: list) -> list:
    """V-tokenized ids of a capacity chat (S35's template call: `s34.chat_tokens` counts these)."""
    ids = tok.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=s34.CAP_ENABLE_THINKING)
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    if ids and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    return [int(x) for x in ids]


def media_hits(ids: list, media: dict) -> dict:
    """{config key: count} of the media placeholder token ids found in `ids` (empty: media-free)."""
    out = {}
    for k, v in media.items():
        n = sum(1 for t in ids if t == v)
        if n:
            out[k] = n
    return out


def cmd_freeze_capacity(a, tokenizer=None, v_config=None) -> int:
    """I3's roster (spec v0.2.4): S35-P2's sizes (target / tolerance / window), structure (warm-up; A t1, B t1, the idle,
    A t2, B t2; S35's turn builders) and session headers, with every chat built from a FRESH corpus window of S35's
    corpus (S35's committed bodies hold literal media placeholders: the worker serves such a prompt cold, outside APC).
    Each chat (A, B, C) draws from its own seeded sequence the next window disjoint from the chosen ones, sized with V's
    tokenizer; a window whose V-tokenized turn-1 ids contain a media placeholder token id of V's config is refused
    (recorded) and the next disjoint window taken. Every frozen chat's ids are checked media-free (recorded); then the
    three-chat extension A t3, B t3, C t2. S35's warm-up body (no corpus text) is kept, checked like the rest."""
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a frozen request set is never overwritten)")
        s35, s35_sha = W.load_json_sha(a.s35)
        if s35.get("schema") != SCHEMA_S35_CAPACITY or s34.capacity_roster_problems(s35):
            raise Refused(f"{a.s35} is not S35-P2's registered capacity roster")
        by_id = {r["id"]: r for r in s35["requests"]}
        sess = {"C": {s34.SESSION_HEADER: "m87s1-capacity-C"}}
        s35_bodies = {}
        for key, sid in S35_IDS.items():
            r = by_id[sid]
            b = s35["bodies"][r["body_sha256"]]
            if sha256_bytes(canon(b)) != r["body_sha256"]:
                raise Refused(f"S35 body {sid} does not hash to its sha")
            s35_bodies[key] = b
            sess[key[0]] = r.get("headers") or {}
        # S35's structure, proven on its own bodies: each body is `s34.body` of its messages, turn 2 is `cap_turn2` of
        # turn 1 -- so the fresh chats built with the same builders keep it
        for chat in "AB":
            b1, b2 = s35_bodies[(chat, 1)], s35_bodies[(chat, 2)]
            if s34.body(b1["messages"]) != b1 or s34.body(b2["messages"]) != b2 \
                    or b2["messages"] != s34.cap_turn2(b1["messages"]):
                raise Refused(f"S35 chat {chat}'s bodies are not S35's builders' (s34.body / cap_turn2): its structure "
                              f"cannot be kept")
        corpus = s35.get("corpus") or {}
        text, got = s34.corpus_text(corpus_root(corpus, Path(a.repo)), corpus.get("commit") or "")
        if got["sha256"] != corpus.get("sha256"):
            raise Refused("the corpus at the S35 commit does not reproduce S35's corpus sha256")
        tok = tokenizer if tokenizer is not None else _cap_tok(a)
        cfg, cfg_sha = (v_config, sha256_bytes(canon(v_config))) if v_config is not None else _v_config(a)
        media = media_token_ids(cfg)
        if not media:
            raise Refused(f"V's config names no media placeholder token id ({list(MEDIA_CONFIG_KEYS)}): the media-free "
                          f"check cannot be made")
        params = s35["params"]
        target, tol, window = params["target_tokens"], params["tolerance_tokens"], params["window_chars"]
        if len(text) < window + 2:
            raise Refused(f"corpus ({len(text)} chars) is shorter than one {window}-char window")
        windows, refused, taken, t1 = {}, [], [], {}
        for chat in "ABC":
            rng = random.Random(CAP_WINDOW_SEEDS[chat])
            for draw in range(CAP_WINDOW_TRIES):
                o = rng.randint(0, len(text) - window - 1)
                if not all(o + window <= s or o >= e for s, e in taken):
                    continue
                n, c1 = s34.size_prompt(tok, text[o: o + window], target, tol)
                m1 = s34.cap_messages(text[o: o + n])
                hits = media_hits(cap_chat_ids(tok, m1), media)
                if hits:
                    refused.append({"chat": chat, "draw": draw, "offset": o, "chars": n, "media_tokens": hits})
                    continue
                windows[chat] = {"seed": CAP_WINDOW_SEEDS[chat], "draw": draw, "offset": o, "chars": n, "t1_tokens": c1}
                taken.append((o, o + n))
                t1[chat] = m1
                break
            else:
                raise Refused(f"chat {chat}: no media-free corpus window disjoint from the chosen ones in "
                              f"{CAP_WINDOW_TRIES} draws")
        msgs = {("warmup", 1): s35_bodies[("warmup", 1)]["messages"]}
        for chat in "ABC":
            msgs[(chat, 1)] = t1[chat]
            msgs[(chat, 2)] = s34.cap_turn2(t1[chat])
        for chat in "AB":
            msgs[(chat, 3)] = msgs[(chat, 2)] + [{"role": "assistant", "content": ECHO},
                                                 {"role": "user", "content": T3_USER}]
        bodies, reqs, checked = {}, [], {}
        for (phase, chat, turn, idle) in CAP_LAYOUT:
            m = msgs[(chat, turn)]
            b = s35_bodies[("warmup", 1)] if chat == "warmup" else s34.body(m)
            ids_ = cap_chat_ids(tok, m)
            hits = media_hits(ids_, media)
            rid = cap_rid(phase, chat, turn)
            if hits:
                raise Refused(f"{rid}: its V-tokenized ids hold media placeholder tokens {hits}")
            if len(ids_) + s34.MAX_TOKENS > KV_CAP:
                raise Refused(f"{chat} t{turn}: {len(ids_)} tokens + max_tokens exceed the {KV_CAP} cap")
            checked[rid] = {"tokens": len(ids_), "ids_sha256": sha256_bytes(canon(ids_)), "media_tokens": 0}
            bsha = sha256_bytes(canon(b))
            bodies[bsha] = b
            reqs.append({"id": rid, "phase": phase, "chat": chat, "turn": turn, "idle_before_s": idle,
                         "body_sha256": bsha, "frozen_prompt_tokens": len(ids_), "headers": sess[chat]})
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_CAPACITY, "model": MODEL, "created": s34.now(),
           "source_s35": {"path": portable(Path(a.s35).resolve()), "sha256": s35_sha, "roster_sha256": s35.get("roster_sha256")},
           "corpus": {k: corpus.get(k) for k in ("commit", "sha256", "chars")},
           "sizes": {"target_tokens": target, "tolerance_tokens": tol, "window_chars": window},
           "windows": windows, "refused_windows": refused,
           "media_check": {"rule": "every chat's V-tokenized ids (chat template, generation prompt, thinking as deployed) "
                                   "hold no media placeholder token id of V's config", "config_keys": list(MEDIA_CONFIG_KEYS),
                           "token_ids": media, "config_sha256": cfg_sha,
                           "tokenizer": {"name": s34.V_TOKENIZER, "revision": s34.snapshot_revision(tok)[0]},
                           "requests": checked, "media_free": True},
           "note": "v0.2.4: S35-P2's sizes, structure and session headers with fresh media-free corpus windows (S35's "
                   "committed bodies hold literal media placeholders, served cold outside APC); temperature 0, seed 0 "
                   "(capacity is not an identity measurement); the three-chat run extends the two-chat phase in the same "
                   "worker on new2",
           "requests": reqs, "bodies": bodies}
    bad = capacity_doc_problems(doc)
    if bad:
        print(f"REFUSED: built capacity roster invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "requests": [r["id"] for r in reqs],
                      "tokens": {r["id"]: r["frozen_prompt_tokens"] for r in reqs}}))
    return EXIT_PASS


def _cap_tok(a):
    return s34.load_tokenizer(s34.V_TOKENIZER, getattr(a, "tokenizer_factory", None))


def window_bound(w: dict):
    """The window's total-resident upper bound: the report's `resident_bound`, never below the bound recomputed from the
    window's own fields (max(start total, end total, peak + max(start cache, end cache, cache limit))). None when a field
    is missing or the fence failed (unreadable)."""
    need = ("start_active", "start_cache", "end_active", "end_cache", "peak")
    if not isinstance(w, dict) or w.get("fence_failed") or any(not isinstance(w.get(k), int) for k in need):
        return None
    lim = w.get("cache_limit") if isinstance(w.get("cache_limit"), int) else 0
    mine = max(w["start_active"] + w["start_cache"], w["end_active"] + w["end_cache"],
               w["peak"] + max(w["start_cache"], w["end_cache"], lim))
    rep = w.get("resident_bound")
    return max(mine, rep) if isinstance(rep, int) else mine


def capacity_gate(rows: list, *, limit_bytes: int, calibration_ok: bool, transport: str | None, pids: set,
                  expected_requests: int) -> dict:
    """Criterion 4's gate: every window's total-resident upper bound <= the limit, no OOM / transport error, one worker pid;
    VOID without a passing allocator calibration; INCONCLUSIVE on missing / unreadable telemetry."""
    fails, inc, peaks = [], [], []
    if not calibration_ok:
        return {"verdict": "VOID", "fail": [], "inconclusive": ["the I1 allocator calibration did not pass (its "
                "edge-invisible spike was not caught): the threshold readout is void"], "windows": 0}
    if transport:
        fails.append(f"transport / OOM: {transport}")
    if len(pids) > 1:
        fails.append(f"worker pid changed: {sorted(pids)}")
    if len(rows) < expected_requests and not transport:
        inc.append(f"{len(rows)} of {expected_requests} requests recorded")
    n = 0
    for r in rows:
        mem = r.get("apc_memory")
        if not isinstance(mem, dict) or not isinstance(mem.get("windows"), list) or not mem["windows"]:
            inc.append(f"{r['id']}: no apc_memory windows")
            continue
        if mem.get("limit_bytes") != limit_bytes:
            inc.append(f"{r['id']}: report limit_bytes {mem.get('limit_bytes')!r} != the arm's {limit_bytes}")
        for i, w in enumerate(mem["windows"]):
            b = window_bound(w)
            n += 1
            if b is None:
                inc.append(f"{r['id']} window {i} ({(w or {}).get('kind')}): bound unreadable (missing field / failed fence)")
                continue
            peaks.append(b)
            if b > limit_bytes:
                fails.append(f"{r['id']} window {i} ({w.get('kind')}): total-resident upper bound {b} > limit {limit_bytes}")
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "fail": fails, "inconclusive": inc, "windows": n,
            "max_bound_bytes": max(peaks) if peaks else None, "limit_bytes": limit_bytes}


def capacity_numbers(doc: dict, rows: list) -> dict:
    """Recorded (C424): per-window peaks / bounds, hot / warm / duplicate bytes, conversion-window bytes and the requests'
    time proxies (the windows carry no time), reuse of every returning turn (>= 99 % or inconclusive with its reason)."""
    by = {r["id"]: r for r in rows}
    per, reuse = {}, {}
    for r in rows:
        mem = r.get("apc_memory") or {}
        ws = [w for w in mem.get("windows") or [] if isinstance(w, dict)]
        per[r["id"]] = {"windows": [{"kind": w.get("kind"), "peak": w.get("peak"), "bound": window_bound(w),
                                     "largest_released": w.get("largest_released"),
                                     "largest_allocated": w.get("largest_allocated"), "outcome": w.get("outcome")}
                                    for w in ws],
                        **{k: mem.get(k) for k in ("hot_count", "hot_bytes", "warm_parked_bytes", "warm_interior_bytes",
                                                   "duplicate_bytes", "limit_bytes")},
                        "losses": mem.get("losses"), "route": (r.get("route") or {}).get("route"),
                        "restored_tokens": (r.get("route") or {}).get("restored_tokens"),
                        "switch_cost": {"conversion_windows": [w.get("kind") for w in ws if w.get("kind") in CONVERSIONS],
                                        "ttft_s": r.get("ttft_s"), "prompt_eval_time_s": r.get("prompt_eval_time_s"),
                                        "wall_s": r.get("wall_s"),
                                        "note": "the window records carry no time: the request's ttft / prefill time"}}
    for req in doc["requests"]:
        if req["turn"] < 2 or req["chat"] == "warmup":
            continue
        t1 = next((q for q in doc["requests"] if q["chat"] == req["chat"] and q["turn"] == 1), None)
        x, y = by.get(req["id"]), by.get(t1["id"]) if t1 else None
        if x is None or y is None:
            reuse[req["id"]] = {"status": "inconclusive", "reason": "not served"}
            continue
        c, p = x.get("cached_tokens"), y.get("prompt_tokens")
        if not (isinstance(c, int) and isinstance(p, int) and p > 0):
            reuse[req["id"]] = {"status": "inconclusive", "reason": f"cached_tokens {c!r} / turn-1 prompt {p!r}"}
        elif c / p >= REUSE_MIN:
            reuse[req["id"]] = {"status": "ok", "fraction": round(c / p, 5)}
        else:
            reuse[req["id"]] = {"status": "inconclusive", "fraction": round(c / p, 5),
                                "reason": f"reuse {c}/{p} < {REUSE_MIN:.0%}", "losses": (x.get("apc_memory") or {}).get("losses")}
    return {"per_request": per, "reuse": reuse}


def calibration_ok(path) -> tuple[bool, str]:
    if not path:
        return False, "no --calibration record"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spikes"))
    import m87_s1_transient as I1  # stdlib-only at import
    try:
        rec, sha = W.load_json_sha(path)
    except (OSError, ValueError) as e:
        return False, f"calibration record unreadable: {e}"
    v = I1.calibration_verdict(rec.get("calibration"))
    return v["verdict"] == "PASS", sha


def cmd_capacity(a, live_factory=None) -> int:
    try:
        pre = preflight(a, arms=tuple(CAP_PHASES), schedule_needed=False)
        cdoc, csha = W.load_json_sha(a.capacity)
        bad = capacity_doc_problems(cdoc)
        if bad:
            raise Refused(f"{a.capacity}: {bad[:5]}")
        cal_ok, cal_ref = calibration_ok(a.calibration)
        live = (live_factory or M87Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                         extra_env=APC_ENV)
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy}")
        bad = power_problems(live.power())
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    arm, out = pre["arm"], pre["out"]
    phases = CAP_PHASES[arm]
    reqs = [r for r in cdoc["requests"] if r["phase"] in phases]
    rec = {"schema": SCHEMA_CAPACITY_RESULT, "model": MODEL, "arm": arm, "worktree": portable(pre["wt"]),
           "registry_sha256": sha256_file(pre["registry"]), "pins": pre["pins"], "proof_sha256": pre["proof_sha256"],
           "capacity_sha256": csha, "phases": list(phases), "calibration": {"ok": cal_ok, "ref": cal_ref},
           "instrument_sha256": sha256_file(__file__), "apc_env": APC_ENV, "started": s34.now(),
           "power_start": live.power(), "rows": [], "status": "running"}
    watch = s34.Watch(len(reqs), f"m87s1-capacity/{arm}")
    launched = owned = False
    rc, transport, pids = EXIT_PASS, None, set()

    def gate_now(rows, phase_reqs):
        return capacity_gate(rows, limit_bytes=LIMIT_BYTES, calibration_ok=cal_ok, transport=transport, pids=pids,
                             expected_requests=len(phase_reqs))
    try:
        launched = True
        own = launch_and_own(pre, live, rec, a.ready_timeout)
        owned = True
        if not live.router_ready(a.ready_timeout):
            raise Abort(f"router /health not 200 within {a.ready_timeout} s")
        renv = own["owner"].get("env") or {}
        info, wlog = load_process(live, pre["entry"], arm, [], getattr(a, "worker_log", None), renv)
        rec["worker"] = info
        pids.add(info["pid"])
        cx = Ctx(live, arm, 1, wlog, info["pid"], None, a.timeout)
        watch.start()
        live.cache_reset()
        rec["phase_gates"] = {}
        for phase in phases:
            for r in [q for q in reqs if q["phase"] == phase]:
                if r["idle_before_s"]:
                    live.sleep(r["idle_before_s"])
                body = cdoc["bodies"][r["body_sha256"]]
                try:
                    row = serve_capacity_request(cx, r, body)
                except Transport as e:
                    transport = f"{r['id']}: {e}"
                    watch.errors += 1
                    break
                rec["rows"].append(row)
                watch.rows.append({"finish_reason": (row.get("identity") or {}).get("finish_reason"),
                                   "completion_tokens": (row.get("identity") or {}).get("completion_tokens")})
                say(f"capacity {arm} {r['id']}: route {row['route']['route']} restored {row['route']['restored_tokens']} "
                    f"cached {row.get('cached_tokens')} windows {window_kinds(row.get('apc_memory'))}")
            done = [q for q in reqs if phases.index(q["phase"]) <= phases.index(phase)]
            rec["phase_gates"][phase] = gate_now(rec["rows"], done)
            s34.atomic_write(out.with_name(out.name + ".partial.json"), scrub(rec))   # the two-chat phase recorded first
            if transport:
                break
        if not transport:
            rec["router_exit"] = scrub(live.m50(own["entry"]))
        rec["status"] = "complete"
    except Abort as e:
        rec["status"], rec["abort"] = "aborted", f"Abort: {e}"
        rc = EXIT_ABORT
    except Transport as e:
        transport = transport or f"{type(e).__name__}: {e}"
        rec["status"] = "complete"
    except Exception as e:  # noqa: BLE001
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    finally:
        watch.stop.set()
        rc = finish_stop(live, rec, launched, owned, rc, (EXIT_PASS,))
    if rc == EXIT_PASS:
        rec["gate"] = gate_now(rec["rows"], reqs)
        rec["recorded"] = capacity_numbers({"requests": reqs}, rec["rows"])
        rc = VERDICT_RC[rec["gate"]["verdict"]]
        write_new(out, scrub(rec))
        say(f"capacity {arm}: gate {rec['gate']['verdict']} -> {out}")
    else:
        write_new(out.with_name(out.name + ".aborted.json"), scrub(rec))
        print(f"ABORTED: {rec.get('abort')}", file=sys.stderr)
    out.with_name(out.name + ".partial.json").unlink(missing_ok=True)
    return rc


def serve_capacity_request(cx: Ctx, req: dict, body: dict) -> dict:
    """A capacity request through the same bracket (no schedule ids: the prefix fingerprint is not recorded)."""
    fake = {"id": req["id"], "case": "capacity", "chat": req["chat"], "turn": req["turn"], "kind": "normal",
            "body_sha256": req["body_sha256"], "headers": req.get("headers") or {}}
    row = serve_request(cx, fake, body, req["id"], [])
    row.pop("prefix_fingerprint", None)
    return row


# ============================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s1_served", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--repo", default=str(paths.repo_root()), help="the stack repository (siblings ../mlx-vlm, ../mlx-serve)")
        p.add_argument("--base", default="HEAD")
    p = sub.add_parser("make-arms")
    common(p)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--no-sync", action="store_true")
    p = sub.add_parser("prove-arms")
    common(p)
    p.add_argument("--arms-dir", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("freeze")
    common(p)
    p.add_argument("--vlm-sha", default=NEW_PINS["vlm"], help="the mlx-vlm commit whose sources join the corpus")
    p.add_argument("--out", required=True)
    p.add_argument("--warm-budget-bytes", type=int, required=True,
                   help="the 45 GB arms' warm budget (the worker's `SABLE_APC serial_pool ... warm_budget_bytes=` line)")
    p.add_argument("--warm-bytes-per-token", type=int, required=True,
                   help="warm-store bytes one prompt token adds (parked entry + its interior captures), measured")
    p.add_argument("--tokenizer-factory", default=None)
    for name, arms in (("run", ARMS), ("capacity", tuple(CAP_PHASES))):
        p = sub.add_parser(name)
        p.add_argument("--arm", required=True, choices=arms)
        p.add_argument("--arm-worktree", required=True)
        p.add_argument("--proof", required=True)
        p.add_argument("--out", required=True)
        if name == "run":
            p.add_argument("--timeout", type=float, default=float(REQUEST_TIMEOUT_S),
                           help=f"per request (derived): {TIMEOUT_HEADROOM} x ({KV_CAP} prompt tokens at "
                                f"{PREFILL_FLOOR_TOK_S:g} tok/s + {MAX_TOKENS} reply tokens at {DECODE_FLOOR_TOK_S:g} tok/s)")
        else:
            p.add_argument("--timeout", type=float, default=3600.0,
                           help="per request: a 255K prefill plus 512 tokens at a 1 tok/s floor, with headroom")
        p.add_argument("--ready-timeout", type=float, default=300.0)
        p.add_argument("--worker-log", default=None, help="override the worker log path (default: from the router env)")
        if name == "run":
            p.add_argument("--schedule", required=True)
            p.add_argument("--limit", type=int, default=None, help="smoke: the first N requests (never compared)")
            p.add_argument("--tokenizer-factory", default=None)
        else:
            p.add_argument("--capacity", required=True)
            p.add_argument("--calibration", required=True, help="the I1 run record (its allocator calibration)")
    p = sub.add_parser("compare")
    for arm in ARMS:
        p.add_argument(f"--{arm}", required=True)
    p.add_argument("--schedule", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--tokenizer-factory", default=None)
    p = sub.add_parser("freeze-capacity")
    common(p)
    p.add_argument("--s35", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--tokenizer-factory", default=None)
    a = ap.parse_args(argv)
    return {"make-arms": cmd_make_arms, "prove-arms": cmd_prove_arms, "freeze": cmd_freeze, "run": cmd_run,
            "compare": cmd_compare, "freeze-capacity": cmd_freeze_capacity, "capacity": cmd_capacity}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
