"""M87 stage 1 served instruments I2 (criterion 3) and I3 (criterion 4) -- spec `m87-s1 measure` v0.2.7 (criteria 2-4 of the
stage 1 spec v0.3.3). Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (V), served through the stack as it ships
(registry -> mlx-serve router :8000 -> mlx-vlm worker), on serial text APC.

Identity level: SERVED RESPONSE identity (sha256 of the raw reasoning, content and tool-call fields, completion tokens, finish
reason; the chat API returns no token ids). Strict token identity (3(b)) is I1's (`benchmark/spikes/m87_s1_transient.py`).

Arms (four worktrees under $STACK_WORKDIR, each ONE local commit on the base = this repository's HEAD):
  old   gitlinks -> today's forks (mlx-vlm 4cd6fd40 / mlx-serve 19159d1); registry unchanged
  new1  gitlinks -> the stage 1 forks (m87/s1: mlx-vlm 2d30bb42 / mlx-serve f1e0dfc); V gains apc_max_hot 1, apc_memory_limit_gb 45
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
             retained history renderings of the exact bound, through the worker's own retention functions; unavailable or
             not reproducing every sent id list -> REFUSED, rc 2, nothing written (v0.2.5: no prompt-only fallback))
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
       router is stopped in every case it was launched. v0.2.7: 1 for a transport fault of the MEASURED request only
       with evidence the worker failed (follow-up 9b, C465: its pid gone, an OOM / Metal allocation line in its log
       bracket, or the router reporting it dead; `transport_fault.evidence` / `.probes`); 6 FAULT for a setup /
       observation fault of the harness (a read before the request is sent or after its response: `fault.kind`) and
       for a measured transport fault without such evidence -> <out>.aborted.json, never a verdict, the item is rerun.
  compare: 0 PASS; 3 FAIL; 4 INCONCLUSIVE (an undersized / empty set, a repeat difference, missing telemetry, a late cancel,
       an expectation of today's stack (old) not holding, a token-parity mismatch: a row whose worker prompt_tokens differs
       from the driver's templated length of the body it sent makes every check consuming it INCONCLUSIVE, listed with both
       numbers under `token_parity`); 5 VOID (`bypass` on any request of any arm); 2 refused (records,
       schedule, ids or proof inconsistent: a missing / extra row, a digest not hashing its identity or missing, a sent
       body that is not its frozen template filled with the arm's own recorded replies, a prefix fingerprint that is not
       its templated ids' prefix, a `--limit` smoke record).
  capacity: 0 gate PASS; 3 gate FAIL (a window's total-resident upper bound above the limit, an OOM / transport error of
       a measured request WITH evidence the worker failed (follow-up 9b, C465; the evidence recorded); a setup /
       observation fault, or a measured transport error without that evidence, is 6 FAULT: <out>.aborted.json, no
       verdict file);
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

The exact bound (v0.2.5): a request's restored boundary / cached_tokens is at most its longest common prefix with any
earlier request of its case and process -- that request's sent ids OR its retained history (the worker's retention:
`mlx_vlm.server.openai._retention_boundary` / `_next_rendering_ids`, called from the pinned mlx_vlm, its sent ids up to
the boundary + the next rendering up to the anchor; none for a tool-call or empty reply) -- + HI_SLACK. No generated-span
credit. `compare` derives the renderings with V's tokenizer only after it reproduces every recorded sent id list
(cancelled rows included); otherwise it refuses (rc 2), recorded under `exact_bound`. Inputs are keyed on the sent token
ids plus the non-rendered controls (`controls_sha256`); the record's prefix label is `expected_prefix_sha256` (a record
holding it and the legacy `prefix_fingerprint` with different values refuses as ambiguous). The rendering is the arms':
`compare` records the imported mlx_vlm revision and the source digest of the rendering functions (`RENDER_STARTS` and
everything they reach inside mlx_vlm) and refuses (rc 2) when that source differs from the source at any judged arm's
recorded mlx-vlm pin (`git show` from the submodule's object store, as I1's OLD-reference proof).

I2's schedule (Follow-up 9f, L45): built media-free as I3's roster -- a corpus window whose V-tokenized ids hold a media
placeholder token id of V's config (`MEDIA_CONFIG_KEYS`) is refused (`refused_windows`) and the chat's next seeded draw
disjoint from its refused windows taken; every request's templated ids are checked and recorded under `media_check`;
`run` / `compare` refuse a schedule without a valid one (`schedule_media_problems`).

I3's roster (v0.2.4): S35-P2's committed bodies are not replayed (one holds literal media placeholders, served cold outside
APC); every chat (A, B, C) is built with S35's builders and sizes from a fresh window of S35's corpus whose V-tokenized
ids hold no media placeholder token id of V's config (`MEDIA_CONFIG_KEYS`); a window holding one is refused (recorded under
`refused_windows`) and the chat's next disjoint draw taken; every frozen chat's check is recorded under `media_check`.
v0.2.5: sized and checked with the deployed template kwargs (recorded as `template_kwargs`); the runner re-validates the
roster (media proof, sessions, sizes, kwargs equal to the arm's) before gating; a request's window set must run contiguously
admission -> retire with every field (`cache_limit` included) and its served prompt_tokens must equal the frozen count, else
its gate cell is INCONCLUSIVE; the calibration binds to the arm's MLX version and the I1 run's mlx-vlm; each window reports
active peak, cache allowance and bound separately; the switch cost is the conversion windows' own wall time (`elapsed_s` or
`start_s` / `end_s`), else `unavailable (no window durations)`.
Runtime binding (v0.2.5): the arm's import paths, MLX version and registry-derived worker argv come from running the arm's
own interpreter (`ARM_PYTHON -I -c`); a path outside the arm worktree refuses; the worker's argv must equal that expectation.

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
  (`exact_hi`: the longest common prefix with any earlier request of the case in that process, or with that request's
  retained history (v0.2.5: the worker's own retention; no generated-span credit), + HI_SLACK 64 tokens); the frozen `hi` is the freeze-time estimate shown in the table (+ REPLY_SPAN = MAX_TOKENS +
  HI_SLACK per carried reply, + one for the source's generation, only where the match can reach a carried reply);
  minimum compared sets
  MIN_A = MIN_C = 8, of the (c) set MIN_C_REUSE 3 rows reusing a cache on both arms (predicted at freeze: the single-chat
  continuations edit/E/t2, branch/F/t2, tool/D/t2, tool/D/t3 -- old nominally `live` there); carried: content + tool
  calls (CARRIED_FIELDS); converged: CONVERGED; the short-answer turn texts (Q_SUFFIX, T2_USER, TOOL_T3_USER,
  EDIT_SUFFIX, BRANCH_USER, RETURN_USER, SHARED_Q, TOOL_USER); the cancel after 8
  streamed content chunks, worker cleanup awaited 120 s (9g: in flight 0, the terminal record where the pin publishes
  one, and on every pin the cancelled request's own `cancellation_consumed=1` log line, recorded on the row); `POST /v1/cache/reset` on the worker between cases (identical on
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

# Follow-up 9b: the instrument's identity is the code this process LOADED, hashed once at import -- never the file on disk
# at the moment a record or verdict is written (an edit while a run or a test session is going would otherwise stamp
# records and verdicts of one process with different shas; the one-time test failure of fix round 9)
SCRIPT_SHA256 = sha256_bytes(Path(__file__).read_bytes())

Abort = W.Abort
MODEL = W.MODEL
ROUTER, ROUTER_PORT = W.ROUTER, W.ROUTER_PORT
REGISTRY = W.REGISTRY
SUBMODULES = W.SUBMODULES
GATE_T = W.GATE_T
OLD_PINS = {"vlm": "4cd6fd40", "serve": "19159d1"}
NEW_PINS = {"vlm": "2d30bb42", "serve": "f1e0dfc"}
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
# v0.2.7 (Sol 7): the worker's own store events (one per capture into the request's log bracket)
# follow-up 9c (F17): exactly the fork's line (designer-verified at mlx-vlm 2d30bb42, `generate/dispatch.py`):
# `SABLE_APC request=<id> store=<0|1> boundary=<n> layers=<k> phase=<prefill|retire>`; `store=0` is a capture that was not
# stored (never a store event). A line that starts as a store line in any other shape is recorded unparsed.
STORE_RE = re.compile(r"SABLE_APC request=(\S+) store=([01]) boundary=(\d+) layers=(\d+) phase=(prefill|retire)\s*$")
STORE_LIKE_RE = re.compile(r"SABLE_APC request=\S+ store=")
ANY_ID_RE = re.compile(r"SABLE_APC request=(\S+)")      # v0.2.7 (Sol 9): every request id the bracket's lines carry
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_VOID = 0, 1, 2, 3, 4, 5
EXIT_FAULT = 6       # v0.2.7: a setup / observation fault of the harness (no verdict file; the item is rerun)


class InstrumentFault(Abort):
    """v0.2.7 (Sol "Additional"): a harness fault that is not the candidate's -- `setup` (before a measured request
    reached the worker) or `observation` (reading telemetry after its response). Aborts with EXIT_FAULT, no verdict."""

    def __init__(self, kind: str, msg: str):
        super().__init__(f"{kind} fault: {msg}")
        self.kind = kind


class MeasuredTransport(Transport):
    """v0.2.7: a transport failure of the measured request itself (the chat / stream call). Follow-up 9b (C465: "FAIL
    only on an evidenced worker transport failure or OOM"): it carries the driver's probe right after the failure
    (`transport_evidence`) -- `evidence` (what shows the worker failed: its pid gone, an OOM / Metal allocation line in
    its log bracket, the router reporting it dead) and `probes` (what each source read, or its error). Without evidence
    it is the harness's fault: exit 6, no verdict, the item rerun."""

    def __init__(self, msg: str, evidence: list | None = None, probes: dict | None = None):
        super().__init__(msg)
        self.evidence = list(evidence or [])
        self.probes = dict(probes or {})

    def record(self, **extra) -> dict:
        return {**extra, "where": "measured request", "error": str(self)[:500], "evidence": self.evidence,
                "probes": self.probes}


# Follow-up 9b: worker log lines that evidence an out-of-memory / Metal allocation failure (MLX's Metal backend and the
# C++ / Python allocation errors it surfaces as)
OOM_RE = re.compile(r"kIOGPUCommandBufferCallbackErrorOutOfMemory|Insufficient Memory|\[metal::malloc\]|"
                    r"\bout of memory\b|std::bad_alloc|\bMemoryError\b|[Ff]ailed to allocate|Unable to allocate",
                    re.IGNORECASE)
TRANSPORT_PROBE_TRIES, TRANSPORT_PROBE_GAP_S = 3, 2.0     # the evidence may land a moment after the connection drops


def transport_evidence(cx, rid: str, off0: int) -> tuple[list, dict]:
    """Follow-up 9b: probe, right after a measured request's transport failure, whether the WORKER failed: (1) its pid
    no longer exists (`live.worker_alive`), (2) its log bracket since the request was sent holds an OOM / Metal
    allocation line (`OOM_RE`), (3) the router's /v1/status reports it dead (state `failed`, or no worker pid). A
    source that cannot be read is recorded with its error and is never evidence. Re-probed up to
    TRANSPORT_PROBE_TRIES times, TRANSPORT_PROBE_GAP_S apart, until evidence appears."""
    live, pid = cx.live, cx.worker_pid
    evidence, probes = [], {}
    for k in range(TRANSPORT_PROBE_TRIES):
        if k:
            live.sleep(TRANSPORT_PROBE_GAP_S)
        evidence, probes = [], {"tries": k + 1}
        try:
            alive = live.worker_alive(pid)
            probes["worker_pid"] = {"pid": pid, "alive": alive}
            if alive is False:
                evidence.append(f"worker pid {pid} is gone")
        except Exception as e:  # noqa: BLE001 -- a probe records, it never decides on an unreadable source
            probes["worker_pid"] = {"pid": pid, "error": f"{type(e).__name__}: {e}"[:300]}
        try:
            end = live.log_size(cx.wlog)
            text = live.log_window(cx.wlog, off0, end) if end is not None else None
            if text is None:
                probes["worker_log"] = {"error": f"worker log {portable(cx.wlog)} unreadable"}
            else:
                hits = [ln.strip()[:300] for ln in text.splitlines() if OOM_RE.search(ln)]
                probes["worker_log"] = {"bracket_bytes": len(text.encode()), "oom_lines": hits[:5]}
                if hits:
                    evidence.append(f"worker log bracket: {hits[0]}")
        except Exception as e:  # noqa: BLE001
            probes["worker_log"] = {"error": f"{type(e).__name__}: {e}"[:300]}
        try:
            sub = (live.router_status() or {}).get("subprocess") or {}
            probes["router"] = {"state": sub.get("state"), "pid": sub.get("pid"),
                                "failure_reason": sub.get("failure_reason")}
            if sub.get("state") == "failed" or sub.get("pid") is None:
                evidence.append(f"router reports the worker dead (state {sub.get('state')!r}, pid {sub.get('pid')!r}, "
                                f"reason {sub.get('failure_reason')!r})")
        except Exception as e:  # noqa: BLE001
            probes["router"] = {"error": f"{type(e).__name__}: {e}"[:300]}
        if evidence:
            break
    say(f"{rid}: measured transport failure probe: {evidence or 'no evidence of a worker failure'}")
    return evidence, probes


VERDICT_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "VOID": EXIT_VOID,
              "REFUSED": EXIT_REFUSED}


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


# Follow-up 9f (L45, the S40 class): a corpus window quoting a media placeholder (`<|image_pad|>`) reaches V as the media
# token and the worker serves the request cold outside APC (no route line). As `freeze-capacity`: a window whose V-tokenized
# ids hold a media placeholder token id of V's config (`MEDIA_CONFIG_KEYS`) is refused (recorded) and the chat's next
# seeded draw disjoint from its refused windows taken; the first draw is the fix-8 offset
MEDIA_WINDOW_TRIES = 200


def code_window(tok, ids_all: list, n: int, seed: int, tag: str, media: dict) -> tuple[str, dict, list]:
    """(decoded text, chosen window, refused windows): a seeded media-free corpus slice of n tokens (W4's construction at
    a per-chat offset). Keyed on V's config ids (`media`), never on spellings: a literal the tokenizer does not encode as
    a media id (`<|placeholder|>`, expanded only by the processor) is plain text."""
    if not media:
        raise Refused("no media placeholder token id of V's config: the media-free window check cannot be made")
    if len(ids_all) < n + 2:
        raise Refused(f"corpus has {len(ids_all)} tokens, chat {tag} needs {n + 2}")
    key = f"{seed}-{tag}-{n}"
    rng = random.Random(key)
    refused = []
    for draw in range(MEDIA_WINDOW_TRIES):
        off = rng.randint(0, len(ids_all) - n - 1)
        if not all(off + n <= w["offset"] or off >= w["offset"] + n for w in refused):
            continue
        window = ids_all[off: off + n]
        hits = media_hits(window, media)
        if hits:
            refused.append({"chat": tag, "tokens": n, "seed": key, "draw": draw, "offset": off, "media_tokens": hits})
            continue
        return tok.decode(window), {"chat": tag, "tokens": n, "seed": key, "draw": draw, "offset": off}, refused
    raise Refused(f"chat {tag}: no media-free {n}-token corpus window disjoint from its refused ones in "
                  f"{MEDIA_WINDOW_TRIES} draws")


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
# v0.2.7 (Sol 6): a named direct-restore witness control restores the chat's parked entry at its retained boundary on
# the named limited arm and is served live at that same (common) boundary on new4
WITNESS_BOUNDARY = "the chat's retained boundary (common to the arm and new4)"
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


def exact_hi(sdoc: dict, ids: dict, rows: dict, history: dict | None = None) -> dict:
    """{rid: (bound, source rid or None)} for one process of one arm, from the recorded token ids: the longest prefix the
    request shares with any state of an earlier request of its case in that process (the cache is reset between cases, the
    processes are separate workers) -- the common prefix with that request's sent ids, OR (v0.2.5: the worker's retention)
    the common prefix with that request's retained history rendering (`history[g]`, `history_renderings`: what the
    worker's canonical retention stores) -- plus HI_SLACK. No credit for an earlier request's generated span (v0.2.5: its
    ids are not observed); a cancelled request contributes its sent ids only. A restored boundary or cached_tokens above
    the bound reuses KV of a history the request does not have (stale KV). Without `history` the bound is the prompt-only
    one: `compare` never judges with it (it refuses without V's tokenizer, v0.2.5); kept for the unit seam."""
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
            reach = lcp(tid, gid)
            if isinstance(hist.get(g), list):
                reach = max(reach, lcp(tid, hist[g]))
            if reach > best:
                best, src = reach, g
        out[f["id"]] = (best + HI_SLACK, src)
        seen.append((f["id"], tid))
    return out


class HistoryUnavailable(Exception):
    """The retained history renderings cannot be derived (no tokenizer, or one that does not reproduce the recorded ids)."""


SERVED_RETENTION = "mlx_vlm.server.openai._retention_boundary + _next_rendering_ids"


def _worker_retention_fns():
    """The pinned mlx_vlm's own retention helpers (lazy: heavy). HistoryUnavailable when they cannot be imported."""
    try:
        from mlx_vlm.server import openai as O  # noqa: E402  lazy: heavy
        return O._retention_boundary, O._next_rendering_ids
    except (ImportError, AttributeError) as e:
        raise HistoryUnavailable(f"the worker's retention helpers {SERVED_RETENTION} cannot be imported: {e}") from e


def retention_source() -> dict:
    """Where the retention helpers `compare` called live (module file, source sha of each): recorded in the verdict."""
    import inspect
    fns = _worker_retention_fns()
    out = {"helpers": SERVED_RETENTION, "module": portable(inspect.getsourcefile(fns[0]))}
    for fn in fns:
        try:
            out[fn.__name__] = sha256_bytes(inspect.getsource(fn).encode())
        except (OSError, TypeError):
            out[fn.__name__] = None
    return out


# Follow-up (decision 5 tightened): the retention rendering `compare` imports must be the arms'. Its start functions; the
# proof walks everything they reach inside mlx_vlm (I1's `source_identity`) and compares it with each judged arm's pin.
RENDER_STARTS = ("mlx_vlm.server.openai:_next_rendering_ids", "mlx_vlm.server.openai:_retention_boundary",
                 "mlx_vlm.server.openai:_canonical_assistant_suffix",
                 "mlx_vlm.generate.common:_compute_anchor_before_latest_user_offset",
                 "mlx_vlm.prompt_utils:apply_chat_template")
VLM_REPO = Path(__file__).resolve().parents[2] / "src" / "mlx-vlm"     # the stack's mlx-vlm submodule (its object store)
_RENDER_MEMO: dict = {}


def _i1():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spikes"))
    import m87_s1_transient as I1  # stdlib-only at import
    return I1


def default_source_reader(pin: str):
    """`git show <pin>:<path>` from the stack's mlx-vlm submodule object store (read-only)."""
    return _i1().git_show_reader(VLM_REPO, pin)


def arm_vlm_pin(rec: dict) -> str | None:
    """The arm's recorded mlx-vlm pin: its run record's checked-out `src/mlx-vlm` (equal to the gitlink, checked at run)."""
    sub = (((rec.get("pins") or {}).get("submodules") or {}).get("src/mlx-vlm") or {})
    return sub.get("checked_out") or sub.get("gitlink")


def _imported_vlm():
    """(path of the imported mlx_vlm package, its git revision or None)."""
    import mlx_vlm  # noqa: E402  lazy: heavy
    root = Path(mlx_vlm.__file__).resolve().parents[1]
    r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
    return portable(Path(mlx_vlm.__file__).resolve().parent), (r.stdout.strip() if r.returncode == 0 else None)


def retention_render_identity(recs: dict, source_reader=None) -> dict:
    """The imported retention rendering (`RENDER_STARTS` and everything they reach inside mlx_vlm) against the source at
    every judged arm's recorded mlx-vlm pin (`source_reader(pin)` -> `read(relpath)`; default `git show` from the
    submodule's object store, as I1's OLD-reference proof). Records the imported mlx_vlm revision, the compared set and its
    digest, per pin the arms and what differs; `problems` non-empty (an arm without a pin, a pin whose source differs or is
    unreadable) makes `compare` refuse."""
    import importlib
    I1 = _i1()
    reader_for = source_reader or default_source_reader
    fns = []
    for s in RENDER_STARTS:
        mod, name = s.split(":")
        try:
            fns.append(getattr(importlib.import_module(mod), name))
        except (ImportError, AttributeError) as e:
            raise HistoryUnavailable(f"the retention rendering function {s} cannot be imported: {e}") from e
    path, rev = _imported_vlm()
    pins, problems = {}, []
    for arm in ARMS:
        pin = arm_vlm_pin(recs[arm])
        if not pin:
            problems.append(f"{arm}: its record holds no mlx-vlm pin (the retention rendering cannot be bound to it)")
        else:
            pins.setdefault(pin, []).append(arm)
    per_pin, items_new = {}, {}
    for pin, arms in sorted(pins.items()):
        key = (reader_for, pin, path)
        if key not in _RENDER_MEMO:
            try:
                read = reader_for(pin)
            except I1.PinObjectMissing as e:
                # fix 8b: an absent pin object refuses naming the pin, the store and how to obtain it
                per_pin[pin] = {"arms": arms, "differ": [], "unresolved": [], "digest": None, "identical": False,
                                "missing_object": str(e)}
                problems.append(f"{'/'.join(arms)}: {e}")
                continue
            items, unresolved = {}, set()
            for fn in fns:
                r = I1.source_identity(fn, read, old_pin=pin)
                for i in r["items"]:
                    items.setdefault(i["name"], i)
                unresolved.update(r["unresolved"])
            _RENDER_MEMO[key] = (items, sorted(unresolved))
        items, unresolved = _RENDER_MEMO[key]
        items_new.update(items)
        # v0.2.7 (Sol 4): a reached name bound otherwise at the pin (`binding_differs`: another helper imported or
        # assigned under the same name, a re-export) is a difference, whatever the definitions' sources
        differ = sorted(n for n, i in items.items() if i["old_sha256"] != i["new_sha256"] or i.get("binding_differs"))
        per_pin[pin] = {"arms": arms, "differ": differ, "unresolved": unresolved,
                        "digest": I1.source_digest(list(items.values())),
                        "identical": bool(items) and not differ and not unresolved}
        if differ or not items:
            problems.append(f"{'/'.join(arms)}: the imported retention rendering differs from the source at the arm's "
                            f"mlx-vlm pin {pin[:12]} ({len(differ)} of {len(items)} definitions: {differ[:4]})")
        if unresolved:
            # v0.2.6: a reached dependency that cannot be resolved refuses (nothing unwalked is identical)
            problems.append(f"{'/'.join(arms)}: {len(unresolved)} reached dependencies unresolved at pin {pin[:12]} "
                            f"({unresolved[:3]})")
    return {"starts": list(RENDER_STARTS), "mlx_vlm": {"path": path, "revision": rev},
            "compared": sorted(items_new), "digest": I1.source_digest(list(items_new.values())), "per_pin": per_pin,
            "method": "AST source segments reached from the start functions inside mlx_vlm, imported code vs "
                      "`git show <arm pin>:<path>` (I1's source_identity)",
            "problems": problems, "identical": not problems}


def retention_ids(tok, messages: list, tools, template_kwargs: dict | None, prompt_ids: list, reply: dict) -> list | None:
    """The token ids the worker's canonical retention stores for one served request (v0.2.5), or None when it retains
    none. The worker (`mlx_vlm/server/openai.py`): `_retention_boundary` = the common prefix of the live prompt with the
    rendering of `messages + assistant("x") + user(".")` (generation prompt on, the request's template kwargs); after the
    reply, `_canonical_assistant_suffix` renders `messages + assistant(content) + user(".")` (`_next_rendering_ids`),
    requires its common prefix with the prompt to reach the boundary, and stores the slice from the boundary to the start
    of the dummy user turn -- content with thinking stripped (the served `content`) and newlines stripped; a reply with
    tool calls or an empty content retains none. The two rendering helpers are the pinned mlx_vlm's own, called with a
    `render` that is V's chat template over the served-normalised messages (the driver's `templated_ids` path, token
    parity checked on every row); the eligibility rules around them are mirrored here (tested against the worker's
    `_canonical_assistant_suffix` on V's real tokenizer)."""
    if reply.get("tool_calls"):
        return None
    content = (reply.get("content") or "").strip("\n")
    if not content.strip():
        return None
    boundary_fn, next_fn = _worker_retention_fns()
    try:
        msgs = served_messages(messages)
    except Refused as e:
        raise HistoryUnavailable(str(e)) from e
    extra = {}
    if tools:
        try:
            from mlx_vlm.prompt_utils import _sort_tool_schema_keys  # noqa: E402  lazy: heavy
        except ImportError as e:
            raise HistoryUnavailable(f"mlx_vlm.prompt_utils._sort_tool_schema_keys cannot be imported: {e}") from e
        extra["tools"] = _sort_tool_schema_keys(json.loads(json.dumps(tools)))

    def render(ms, add_generation_prompt=True, **kw):
        return tok.apply_chat_template(ms, tokenize=False, add_generation_prompt=add_generation_prompt, **extra, **kw)
    tkw = {"enable_thinking": True, **(template_kwargs or {})}
    try:
        b = boundary_fn(prompt_ids=list(prompt_ids), messages=msgs, tokenizer=tok, render=render, template_kwargs=tkw)
        if b is None:
            return None
        r = next_fn(content=content, prompt_ids=list(prompt_ids), messages=msgs, tokenizer=tok, render=render,
                    template_kwargs=tkw)
    except Exception as e:  # noqa: BLE001  a rendering fault is not the worker's retention: refuse, named
        raise HistoryUnavailable(f"the retention rendering failed: {type(e).__name__}: {e}") from e
    if r is None:
        return None
    rids, k, end = r
    if k < b or end is None or end <= b or end > len(rids):
        return None
    return [int(t) for t in prompt_ids[:b]] + [int(t) for t in rids[b:end]]


def reproduce_problems(sdoc: dict, ids: dict, rows: dict, tok, template_kwargs: dict | None, memo: dict | None = None) \
        -> list:
    """v0.2.5: every recorded sent id list of one process of one arm (cancelled rows included) re-templated with `tok`
    from its frozen template filled with this process's own recorded replies; a row it does not reproduce is listed."""
    memo = {} if memo is None else memo
    replies = {rid: r["reply"] for rid, r in rows.items() if isinstance(r.get("reply"), dict)}
    out = []
    for f in sdoc["requests"]:
        r = rows.get(f["id"])
        if r is None:
            continue
        if any((rows.get(c) or {}).get("reply_scrubbed") for c in (f.get("carries") or [])):
            # v0.2.6: a carried reply with a scrubbed field cannot re-template what was sent; the row is not checked
            # here (the scrubbed row is recorded in `scrubbed_renderings`; the cells after it are INCONCLUSIVE)
            continue
        try:
            msgs = fill_messages((f.get("body") or {}).get("messages") or [], replies)
            tools = (f.get("body") or {}).get("tools")
            key = sha256_bytes(canon({"m": msgs, "t": tools}))
            if key not in memo:
                memo[key] = sha256_bytes(canon(templated_ids(tok, msgs, tools, template_kwargs)))
        except Refused as e:
            out.append(f"{f['id']}: {e}")
            continue
        if memo[key] != sha256_bytes(canon(sent_ids(f, ids, r))):
            out.append(f"{f['id']}: the tokenizer does not reproduce the recorded sent ids")
    return out


def history_renderings(sdoc: dict, ids: dict, rows: dict, tok, template_kwargs: dict | None, memo: dict | None = None) \
        -> dict:
    """{rid: ids} for one process of one arm (v0.2.5): each served request's retained history rendering as the worker
    computes it (`retention_ids`: from its recorded sent ids and its own reply's content); a cancelled request, a reply
    with tool calls or an empty content has none (the worker retains none). Raises HistoryUnavailable when `tok` does not
    reproduce every recorded sent id list of the process (`reproduce_problems`: a different tokenizer / template)."""
    memo = {} if memo is None else memo
    bad = reproduce_problems(sdoc, ids, rows, tok, template_kwargs, memo.setdefault("sent", {}))
    if bad:
        raise HistoryUnavailable(f"{bad[0]}" + (f" (+{len(bad) - 1} more)" if len(bad) > 1 else ""))
    replies = {rid: r["reply"] for rid, r in rows.items() if isinstance(r.get("reply"), dict)}
    hmemo = memo.setdefault("retained", {})
    out = {}
    for f in sdoc["requests"]:
        r, rep = rows.get(f["id"]), replies.get(f["id"])
        if r is None or f.get("kind") == "cancel" or rep is None:
            continue
        if r.get("reply_scrubbed"):
            continue        # v0.2.6: a reply with a scrubbed field contributes no retained rendering (`scrubbed_rows`)
        msgs = fill_messages((f.get("body") or {}).get("messages") or [], replies)
        tools = (f.get("body") or {}).get("tools")
        pids = sent_ids(f, ids, r)
        key = sha256_bytes(canon({"m": msgs, "t": tools, "p": pids, "c": rep.get("content"),
                                  "tc": bool(rep.get("tool_calls"))}))
        if key not in hmemo:
            hmemo[key] = retention_ids(tok, msgs, tools, template_kwargs, pids, rep)
        if hmemo[key] is not None:
            out[f["id"]] = hmemo[key]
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
                   template_kwargs: dict | None = None, media: dict | None = None) -> tuple[list, dict, dict]:
    """(requests, ids by request id, facts). Every case of criterion 3 in send order; each request's per-arm expectations
    written from the arms' policies (the table, reviewed after freeze) and the templated prefixes. Multi-turn bodies carry
    placeholders for the served replies; the ids are the nominal ones (every carried reply empty), templated with the
    worker's template kwargs (`served_template_kwargs`). Follow-up 9f: every corpus window media-free (`code_window`,
    keyed on `media`: V's config media token ids) and every request's templated ids checked media-free (facts
    `windows` / `refused_windows` / `media_requests`)."""
    if not media:
        raise Refused(f"V's config names no media placeholder token id ({list(MEDIA_CONFIG_KEYS)}): the media-free "
                      f"check cannot be made")
    ids_all = W.encode(tok, text)
    npress = pressure_tokens(budget, per_token)
    reqs, ids, problems, facts = [], {}, [], {"pressure_tokens": npress}
    fixed_of = {}
    tkw = template_kwargs
    windows, refused, checked = {}, [], {}

    def code(chat, n):
        key = f"{chat}/{n}"
        if key not in windows:
            s, w, r = code_window(tok, ids_all, n, SEED_BASE, chat, media)
            windows[key] = dict(w, text=s)
            refused.extend(r)
        return windows[key]["text"]

    def user(chat, n, suffix=Q_SUFFIX):
        return W.PREFIX + code(chat, n) + suffix

    def add(rid, case, chat, turn, messages, expect, *, source=None, kind="normal", tools=None, witness=()):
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
        hits = media_hits(tid, media)
        if hits:
            raise Refused(f"{rid}: its V-tokenized ids hold media placeholder tokens {hits}")
        checked[rid] = {"tokens": len(tid), "ids_sha256": sha256_bytes(canon(tid)), "media_tokens": 0}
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
                     **({"cancel_after_chunks": CANCEL_AFTER_CHUNKS} if kind == "cancel" else {}),
                     **({"witness_for": list(witness), "witness_boundary": WITNESS_BOUNDARY} if witness else {}),
                     "expect": expect})
        return messages

    def t2(m1, src, u=T2_USER):
        return m1 + [carry(src), {"role": "user", "content": u}]

    L = 1  # lo placeholder: replaced by lo_base - BOUNDARY_SLACK on the arms that must reuse
    # -- alt: two chats alternating (B two CHAT_STEPs longer than A, v0.2.7: A's third turn keeps the retained
    #    boundary windows apart), then a third chat C (one more CHAT_STEP) that compacts A on new2 (max_hot 2, A the
    #    least recent) and B on new1, and A's third turn, which restores A's parked entry at A's retained boundary on
    #    new1 and new2 and is served live there on new4: the named direct-restore witness control (v0.2.7, Sol 6)
    a1 = add("alt/A/t1", "alt", "A", 1, [{"role": "user", "content": user("A", ALT)}], first_turn({}))
    b1 = add("alt/B/t1", "alt", "B", 1, [{"role": "user", "content": user("B", ALT + 2 * CHAT_STEP)}],
             first_turn({"new1": True, "new2": False, "new4": False}))
    a2 = add("alt/A/t2", "alt", "A", 2, t2(a1, "alt/A/t1"),
             reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="alt/A/t1",
             witness=("new1",))
    add("alt/B/t2", "alt", "B", 2, t2(b1, "alt/B/t1"),
        reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="alt/B/t1",
        witness=("new1",))
    add("alt/C/t1", "alt", "C", 1, [{"role": "user", "content": user("C", ALT + 3 * CHAT_STEP)}],
        first_turn({"new1": True, "new2": True, "new4": False}))
    add("alt/A/t3", "alt", "A", 3, t2(a2, "alt/A/t2", RETURN_USER),
        reuse(L, new1=("apc",), new2=("apc",), new4=("live",), restore=("new1", "new2")), source="alt/A/t2",
        witness=("new1", "new2"))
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
        reuse(L, new1=("apc",), new2=("live",), new4=("live",), restore=("new1",)), source="crossing/X/t1",
        witness=("new1",))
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
    facts["windows"] = {k: {f: v for f, v in w.items() if f != "text"} for k, w in windows.items()}
    facts["refused_windows"] = refused
    facts["media_requests"] = checked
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
    controls agreeing with each limited arm, and the predicted witnesses. v0.2.6: a witness is a request with a completed
    restore window of its own (rule (a)); predicted by the same definition. v0.2.7 (Sol 6): only the named direct-restore
    controls (`witness_controls`, each at a boundary common to the arm and new4) are predicted witnesses -- a case-level
    restore (the pressure case's, possibly of a shorter interior checkpoint) is not."""
    out = {"c": {}, "c_reuse": {}, "a": {}, "a_witness": {}, "witness_controls": {}}
    for arm in NEW_ARMS:
        same = [r for r in requests if r["kind"] != "cancel" and r["expect"]["old"]["nominal"] is not None
                and r["expect"]["old"]["nominal"] == r["expect"][arm]["nominal"]]
        out["c"][arm] = len(same)
        out["c_reuse"][arm] = sum(1 for r in same if r["expect"][arm]["nominal"][0] != "cold")
    for arm in LIMITED_ARMS:
        same = [r for r in requests if r["kind"] != "cancel" and r["expect"]["new4"]["control"]
                and r["expect"]["new4"]["nominal"] is not None and r["expect"]["new4"]["nominal"] == r["expect"][arm]["nominal"]]
        out["a"][arm] = len(same)
        # v0.2.7 (Sol 6): only the NAMED direct-restore controls count -- a request the freeze names for the arm
        # (`witness_for`) that satisfies `witness_control_problems` (a restore of its own at the chat's retained
        # boundary on the arm, live there on new4); a case-level restore that may be a shorter interior one is none
        named = [r["id"] for r in requests if arm in (r.get("witness_for") or []) and not witness_control_problems(r, arm)]
        out["witness_controls"][arm] = named
        out["a_witness"][arm] = len(named)
    return out


def witness_control_problems(r: dict, arm: str) -> list:
    """v0.2.7 (Sol 6): a named direct-restore witness control of `arm`: a non-cancel request continuing its chat
    (`source` set) whose new4 cell is a control served `live` only, whose arm cell routes `apc` only with a required
    restore window of its own, the frozen boundary rule `WITNESS_BOUNDARY` (common to the arm and new4)."""
    e, e4 = (r.get("expect") or {}).get(arm) or {}, (r.get("expect") or {}).get("new4") or {}
    p = []
    if r.get("kind") != "normal" or not r.get("source"):
        p.append("not a continuation of its chat")
    if not e4.get("control") or list(e4.get("route") or []) != ["live"]:
        p.append(f"new4 cell {e4.get('route')} (control {e4.get('control')}) is not a live control")
    if list(e.get("route") or []) != ["apc"] or "restore" not in (e.get("require_windows") or []):
        p.append(f"{arm} cell {e.get('route')} / {e.get('require_windows')} is not a required direct restore")
    if r.get("witness_boundary") != WITNESS_BOUNDARY:
        p.append(f"witness boundary {r.get('witness_boundary')!r} (need {WITNESS_BOUNDARY!r})")
    return p


def dry_problems(dry: dict) -> list:
    p = [f"(c) old vs {arm}: the dry route model predicts {n} equal-route requests (< {MIN_C})"
         for arm, n in dry["c"].items() if n < MIN_C]
    p += [f"(c) old vs {arm}: the dry route model predicts {n} equal-route requests reusing a cache (< {MIN_C_REUSE})"
          for arm, n in (dry.get("c_reuse") or {arm: 0 for arm in NEW_ARMS}).items() if n < MIN_C_REUSE]
    p += [f"(a) {arm} vs new4: {n} predicted control comparisons (< {MIN_A})" for arm, n in dry["a"].items() if n < MIN_A]
    p += [f"(a) {arm}: no named direct-restore witness control (a restore of its own at a boundary common with new4)"
          for arm, n in dry["a_witness"].items() if n < 1]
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
        for arm in r.get("witness_for") or []:
            # v0.2.7 (Sol 6): a named witness control the table does not make a direct restore at the common boundary
            bad = ["not a limited arm"] if arm not in LIMITED_ARMS else witness_control_problems(r, arm)
            if bad:
                p.append(f"{r.get('id')}: named witness control of {arm}: {'; '.join(bad)}")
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
        return p + schedule_media_problems(doc, ids)
    dry = dry_route(reqs)
    if dry != doc.get("dry_route"):
        p.append("the recorded dry route model is not the table's")
    p += dry_problems(dry)
    wins = retained_windows(reqs)
    if wins != doc.get("retained_windows"):
        p.append("the recorded retained-boundary windows are not the requests'")
    p += window_overlaps(wins)
    return p + schedule_media_problems(doc, ids)       # Follow-up 9f: last, so it never masks another problem


def schedule_media_problems(doc: dict, ids: dict | None = None) -> list:
    """Follow-up 9f: the schedule's media-free proof (as the capacity roster's): V's config media token ids recorded
    (`MEDIA_CONFIG_KEYS`, its config sha, the tokenizer), every request checked with no media token, its checked count /
    ids digest = its frozen ones; with `ids`, the frozen ids themselves hold none of the recorded media ids."""
    mc = doc.get("media_check")
    if not isinstance(mc, dict):
        return ["media-free proof missing (a schedule frozen before Follow-up 9f: refreeze)"]
    p = []
    tids = mc.get("token_ids")
    if not (isinstance(tids, dict) and tids and all(isinstance(v, int) and not isinstance(v, bool) for v in tids.values())):
        p.append(f"media check: V's media token ids {tids!r} not recorded")
        tids = None
    if mc.get("config_keys") != list(MEDIA_CONFIG_KEYS) or not isinstance(mc.get("config_sha256"), str) \
            or not isinstance((mc.get("tokenizer") or {}).get("name"), str):
        p.append("media check: its config keys / V's config sha / tokenizer are not recorded")
    checked = mc.get("requests") if isinstance(mc.get("requests"), dict) else {}
    reqs = doc.get("requests") or []
    if mc.get("media_free") is not True or set(checked) != {r.get("id") for r in reqs}:
        p.append("media-free proof not media_free or not covering every request")
    for r in reqs:
        rid = r.get("id")
        c = checked.get(rid) or {}
        if c.get("media_tokens") != 0 or c.get("tokens") != r.get("prompt_tokens_frozen") \
                or c.get("ids_sha256") != r.get("ids_sha256"):
            p.append(f"{rid}: its media-free check is not its frozen ids (count {c.get('tokens')!r} / media "
                     f"{c.get('media_tokens')!r})")
        if ids is not None and tids and isinstance(ids.get(rid), list):
            hits = media_hits(ids[rid], tids)
            if hits:
                p.append(f"{rid}: its frozen ids hold media placeholder tokens {hits}")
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


def cmd_freeze(a, tokenizer=None, v_config=None) -> int:
    """I2's schedule. Follow-up 9f: built media-free with V's config media token ids (`v_config`, else the namespace's
    `v_config`, else V's committed config.json: `_v_config`), the check recorded under `media_check`."""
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
        cfg = v_config if v_config is not None else getattr(a, "v_config", None)
        cfg, cfg_sha = (cfg, sha256_bytes(canon(cfg))) if cfg is not None else _v_config(a)
        media = media_token_ids(cfg)
        if not media:
            raise Refused(f"V's config names no media placeholder token id ({list(MEDIA_CONFIG_KEYS)}): the media-free "
                          f"check cannot be made")
        reqs, ids, facts = build_schedule(tok, text, sampling, a.warm_budget_bytes, a.warm_bytes_per_token, tkw, media)
    except (Refused, OSError, ValueError, subprocess.SubprocessError, LookupError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    windows, refused, checked = facts.pop("windows"), facts.pop("refused_windows"), facts.pop("media_requests")
    tok_rev = s34.snapshot_revision(tok)[0]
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
           "tokenizer": {"name": W.TOKENIZER, "revision": tok_rev}, "corpus": corpus,
           "windows": windows, "refused_windows": refused,
           "media_check": {"rule": "every corpus window's V-tokenized ids and every request's templated ids (the worker's "
                                   "template kwargs, generation prompt, nominal carried replies) hold no media "
                                   "placeholder token id of V's config; a window holding one is refused and the chat's "
                                   "next seeded draw disjoint from its refused windows taken",
                           "config_keys": list(MEDIA_CONFIG_KEYS), "token_ids": media, "config_sha256": cfg_sha,
                           "tokenizer": {"name": W.TOKENIZER, "revision": tok_rev}, "requests": checked,
                           "media_free": True},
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

    def chat(self, rid: str, headers: dict, body: dict, timeout: float) -> dict:
        """v0.2.6: the shared sender with the response's own id and the reply fields captured (`capture_ids`)."""
        return s34.send({"id": rid, "headers": headers, "stream": False}, body, timeout, capture_ids=True)

    @staticmethod
    def worker_executable(pid: int) -> str | None:
        """v0.2.6: the pid's executable as the OS resolves it (`lsof -p <pid> -d txt`: the first text mapping is the
        executable; else `ps -o comm=`), never the driver's own interpreter. None when neither reads."""
        try:
            r = subprocess.run(["lsof", "-a", "-p", str(int(pid)), "-d", "txt", "-Fn"], capture_output=True, text=True,
                               timeout=30)
            names = [ln[1:] for ln in r.stdout.splitlines() if ln.startswith("n") and ln[1:].startswith("/")]
            if names:
                return names[0]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        try:
            r = subprocess.run(["ps", "-o", "comm=", "-p", str(int(pid))], capture_output=True, text=True, timeout=30)
            got = r.stdout.strip()
            return got if r.returncode == 0 and got.startswith("/") else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None

    @staticmethod
    def worker_alive(pid: int) -> bool:
        """Follow-up 9b: whether the worker pid still exists (a zombie counts as gone). Other psutil errors (access
        denied) propagate: the probe records them, never reads them as the worker dead."""
        import psutil  # lazy
        try:
            return psutil.Process(int(pid)).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    @staticmethod
    def worker_text_entries(pid: int) -> list:
        """v0.2.7 (Sol 10): the worker pid's text mappings (its executable and loaded native libraries) as `lsof -a -p
        <pid> -d txt -Fn` lists them, run by the driver. Unparseable output raises `LsofUnparseable` (fail closed)."""
        try:
            r = subprocess.run(["lsof", "-a", "-p", str(int(pid)), "-d", "txt", "-Fn"], capture_output=True, text=True,
                               timeout=60)
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            raise LsofUnparseable(f"lsof did not run: {type(e).__name__}: {e}") from e
        return parse_lsof_text(r.returncode, r.stdout, pid)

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
        """Stream the request and close the connection after `after_chunks` content / reasoning chunks (the cancel). v0.2.5:
        `closed_at_cut` is the affirmative evidence the client closed at the intended cut (the cut reached, no finish, no
        [DONE]); a finish or [DONE] before the cut is a late cancel (recorded); an EOF before the cut without a finish is a
        transport fault (Transport: the run aborts)."""
        t0 = time.perf_counter()
        resp = s34.post_raw("/v1/chat/completions", body, headers, timeout)
        chunks, finish, done, ended = 0, None, False, "eof"
        ids: list = []
        try:
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done, ended = True, "done"
                    break
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise Transport(f"{rid}: stream error {str(chunk['error'])[:300]}")
                if not (isinstance(chunk.get("id"), str) and chunk["id"]):
                    # v0.2.7 (Sol 9): every data chunk carries the stream's request id; one without it is unattributable
                    raise Abort(f"{rid}: a stream data chunk without its request id (chunk {chunks + 1}): attribution "
                                f"fault")
                if chunk["id"] not in ids:
                    ids.append(chunk["id"])         # v0.2.6: the stream's own request id (every chunk carries it)
                for c in chunk.get("choices") or []:
                    d = c.get("delta") or {}
                    if d.get("content") or d.get("reasoning") or d.get("reasoning_content"):
                        chunks += 1
                    finish = c.get("finish_reason") or finish
                if finish:
                    ended = "finish"
                    break
                if chunks >= after_chunks:
                    ended = "cut"
                    break
        except (ValueError, OSError) as e:
            raise Transport(f"{rid}: malformed / interrupted stream: {type(e).__name__}: {e}") from e
        finally:
            resp.close()
        if ended == "eof":
            raise Transport(f"{rid}: the stream ended (EOF) after {chunks} of {after_chunks} chunks without a finish: "
                            f"not a cancel at the cut")
        hdrs = getattr(resp, "headers", None)
        return {"chunks_received": chunks, "finish_seen": finish, "done_seen": done, "ended": ended,
                "closed_at_cut": ended == "cut", "after_chunks": after_chunks,
                "wall_s": round(time.perf_counter() - t0, 3),
                "response_id": ids[0] if len(ids) == 1 else None, "response_ids": ids,
                "request_id_header": hdrs.get("X-Request-ID") if hdrs is not None and hasattr(hdrs, "get") else None}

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


class LsofUnparseable(Exception):
    """v0.2.7: `lsof` output the driver cannot read (never skipped: the worker's venv binding refuses)."""


def parse_lsof_text(rc: int, stdout: str, pid) -> list:
    """The absolute paths of `lsof -Fn` text entries for `pid`: exactly one `p<pid>` record, then only `f` / `n`
    fields, at least one name, every name an absolute path. Anything else raises LsofUnparseable."""
    if rc != 0:
        raise LsofUnparseable(f"lsof exited {rc}")
    lines = [ln for ln in (stdout or "").splitlines() if ln]
    ps = [ln for ln in lines if ln.startswith("p")]
    if ps != [f"p{int(pid)}"]:
        raise LsofUnparseable(f"lsof process records {ps[:3]} (need exactly p{pid})")
    names = []
    for ln in lines:
        if ln[0] == "p" or ln[0] == "f":
            continue
        if ln[0] != "n":
            raise LsofUnparseable(f"unexpected lsof field {ln[:40]!r}")
        if not ln[1:].startswith("/"):
            raise LsofUnparseable(f"lsof name {ln[1:60]!r} is not an absolute path")
        names.append(ln[1:])
    if not names:
        raise LsofUnparseable("lsof lists no text entry for the worker")
    return names


SITE_PACKAGES = os.sep + "site-packages" + os.sep


def venv_library_record(names: list, wt: Path) -> dict:
    """v0.2.7 (Sol 10): the worker's loaded native libraries from installed packages (text entries under a
    `site-packages` directory) must lie under the arm's `.venv` (by realpath), and at least one must (MLX's own native
    library among them): another virtualenv over the same base interpreter loads other packages. Entries outside any
    site-packages (the base interpreter, its stdlib extensions, system libraries) are listed, not judged."""
    venv = os.path.realpath(Path(wt) / ".venv")
    pkg = [n for n in names if SITE_PACKAGES in n]
    outside = [n for n in pkg if not _inside(n, Path(venv))]
    inside = [n for n in pkg if n not in outside]
    p = []
    if outside:
        p.append(f"{len(outside)} loaded native librar(ies) from installed packages lie outside the arm's .venv "
                 f"({[portable(x) for x in outside[:3]]})")
    if not inside:
        p.append("no loaded native library under the arm's .venv site-packages (the worker's packages are not shown "
                 "to be the arm's)")
    elif not any(os.sep + "mlx" + os.sep in n for n in inside):
        p.append("MLX's native library is not among the worker's loaded libraries under the arm's .venv")
    return {"venv": portable(venv), "text_entries": len(names), "site_packages": len(pkg),
            "inside_venv": len(inside), "outside_venv": [portable(x) for x in outside[:10]],
            "other": [portable(x) for x in names if SITE_PACKAGES not in x][:20], "problems": p,
            "how": "lsof -a -p <pid> -d txt -Fn (driver), site-packages entries under realpath(<arm>/.venv)"}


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


def parse_memory_all(text: str) -> dict:
    """{request id: [every memory report line for it, in order]} (v0.2.6: a duplicated report is seen, never
    overwritten)."""
    out: dict = {}
    for ln in text.splitlines():
        m = MEMORY_RE.search(ln)
        if m:
            try:
                rep = json.loads(m.group(2))
            except ValueError:
                rep = {"unparsed": m.group(2)[:200]}
            out.setdefault(m.group(1), []).append(rep)
    return out


def parse_memory(text: str) -> dict:
    return {k: v[-1] for k, v in parse_memory_all(text).items()}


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
    """The raw reasoning, content and tool calls of a served response (as the client receives them). v0.2.6: taken from
    the response's separate `reasoning` / `content` fields (`s34.send(capture_ids=True)`), never split out of the joined
    text; each checked against the response's own digest (a missing field or a mismatch aborts)."""
    raw = res.get("raw_sha256") or {}
    rea, con = res.get("reasoning"), res.get("content")
    if not (isinstance(rea, str) and isinstance(con, str)):
        raise Abort("the response carries no separate reasoning / content fields (the reply is never split out of the "
                    "joined text)")
    if sha256_bytes(rea.encode("utf-8")) != raw.get("reasoning") or sha256_bytes(con.encode("utf-8")) != raw.get("content"):
        raise Abort("the served reasoning / content fields do not hash to the response's digests")
    return {"content": con, "reasoning": rea, "tool_calls": json.loads(json.dumps(res.get("tool_calls") or []))}


RENDERED_FIELDS = ("messages", "tools")      # what V's template renders: in the sent ids
REPLY_DIGESTS = {"content_sha256": "content", "reasoning_sha256": "reasoning", "tool_calls_sha256": "tool_calls"}
SCRUB_MARK = "$HOME"                         # what `scrub` writes in place of the home path


def controls_of(body: dict) -> dict:
    """v0.2.5: the body's non-rendered controls (seed, sampling, max tokens, stream, model, ...): every field the chat
    template does not render; compared on their own, beside the sent ids."""
    return {k: v for k, v in (body or {}).items() if k not in RENDERED_FIELDS}


def controls_sha256(body: dict) -> str:
    return sha256_bytes(canon(controls_of(body)))


def reply_digest(field: str, value) -> str:
    """The identity digest of one reply field, as captured (`s34.send`): sha256 of the raw text; tool calls as compared
    (name + arguments: the call ids are server-generated)."""
    if field == "tool_calls":
        return sha256_bytes(s34.tool_calls_text(value or []).encode("utf-8"))
    return sha256_bytes((value or "").encode("utf-8"))


def scrubbed_fields(reply: dict) -> list:
    """v0.2.5: the reply fields the record scrub will rewrite (the home path in served text): flagged at capture, their
    digests stay the ones taken from the unscrubbed text."""
    return sorted(f for f in ("content", "reasoning", "tool_calls") if scrub(reply.get(f)) != reply.get(f))


def expected_prefix(r: dict):
    """The recorded expected-prefix hash (v0.2.5 `expected_prefix_sha256`; records before it: `prefix_fingerprint`). No
    preferred label: both present with different values is ambiguous (`prefix_label_problem`, a corrupted record)."""
    return r.get("expected_prefix_sha256", r.get("prefix_fingerprint"))


def prefix_label_problem(r: dict) -> str | None:
    """Both prefix labels present with different values: the record is ambiguous (corrupted) -- refused, whichever is
    right; equal values or a single label are judged as one."""
    if "expected_prefix_sha256" in r and "prefix_fingerprint" in r \
            and r["expected_prefix_sha256"] != r["prefix_fingerprint"]:
        return "the record holds both prefix labels (expected_prefix_sha256 and legacy prefix_fingerprint) with " \
               "different values: ambiguous (a corrupted record)"
    return None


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
               sent_controls_sha256=controls_sha256(body), prompt_tokens_templated=len(tid), prompt_ids_tail=tid[st:])
    if isinstance(row.get("prompt_tokens"), int) and row["prompt_tokens"] != len(tid):
        # recorded, never an abort: compare makes every check consuming this row INCONCLUSIVE, with both numbers
        say(f"{rid}: token parity mismatch: worker prompt_tokens {row['prompt_tokens']} != templated {len(tid)}")
    if row.get("reply") is not None:
        cx.replies[req["id"]] = row["reply"]
    return row


def response_id(rid: str, res: dict) -> str:
    """v0.2.6: the response's own id (the chat API `id`: the worker's serial_request_id), exactly one; an X-Request-ID
    header, when present, equal to it. Missing / ambiguous / contradicting: Abort."""
    ids = res.get("response_ids") if isinstance(res.get("response_ids"), list) else []
    rid_ = res.get("response_id")
    if not isinstance(rid_, str) or not rid_ or len(ids) > 1:
        raise Abort(f"{rid}: the response carries no single response id ({rid_!r}, {ids[:3]}): a missing or duplicated "
                    f"id, attribution fault")
    hdr = res.get("request_id_header")
    if hdr is not None and hdr != rid_:
        raise Abort(f"{rid}: the response id {rid_} and its X-Request-ID header {hdr} differ: attribution fault")
    return rid_


def stream_id(rid: str, cancel: dict) -> str:
    """v0.2.6: the cancelled stream's own id (every chunk's `id`; the router does not forward response headers, an
    X-Request-ID header is checked when present)."""
    return response_id(rid, cancel)


def _setup(rid: str, fn, *args):
    """v0.2.7: a telemetry / status read BEFORE the measured request is sent; a transport failure there is a setup fault
    (abort, no verdict, the item rerun), never the candidate's."""
    try:
        return fn(*args)
    except Transport as e:
        raise InstrumentFault("setup", f"{rid}: before the request was sent: {e}") from e


def _observe(rid: str, fn, *args):
    """v0.2.7: a telemetry / status read AFTER the measured response; a transport failure there is an observation
    fault (abort, no verdict, the item rerun), never the candidate's."""
    try:
        return fn(*args)
    except Transport as e:
        raise InstrumentFault("observation", f"{rid}: reading telemetry after the response: {e}") from e


def terminal_records(rid: str, m: dict) -> list:
    """The worker's bounded terminal snapshot (`apc_memory_terminal`); every entry must carry its request id."""
    term = m.get("apc_memory_terminal") or []
    if not isinstance(term, list) or any(not isinstance(t, dict) or not isinstance(t.get("request_id"), str)
                                         for t in term):
        raise Abort(f"{rid}: a terminal apc_memory record without a request id: attribution fault")
    return term


def parse_stores(text: str) -> list:
    """v0.2.7 (Sol 7): the worker's store events in a bracket (`SABLE_APC request=<id> store=1 boundary=<n> layers=<k>
    phase=<p>`), in order: the request id, the stored boundary, the layer count and the phase."""
    out = []
    for ln in text.splitlines():
        m = STORE_RE.search(ln)
        if m and m.group(2) == "1":
            out.append({"request_id": m.group(1), "boundary": int(m.group(3)), "layers": int(m.group(4)),
                        "phase": m.group(5)})
    return out


def unparsed_store_lines(text: str) -> list:
    """Follow-up 9c (F17): the bracket's lines that start as a store line but are not the fork's shape (`STORE_RE`) --
    recorded on the row (a store the driver could not read is never silently absent)."""
    return [ln.strip()[:300] for ln in text.splitlines() if STORE_LIKE_RE.search(ln) and not STORE_RE.search(ln)]


# Follow-up 9g: the worker's own acknowledgement of a consumed cancellation (mlx-vlm `_report_serial_cancel`, every pin:
# `SABLE_APC request=<id> cancellation_consumed=1 stage=<stage> emitted_tokens=<n>`)
CANCEL_ACK_RE = re.compile(r"SABLE_APC request=(\S+) cancellation_consumed=1 stage=(\S+) emitted_tokens=(\d+)\s*$", re.M)


def parse_cancellations(text: str) -> dict:
    """{request id: [{stage, emitted_tokens}, ...]} of the cancel acknowledgements in a worker log window."""
    out = {}
    for m in CANCEL_ACK_RE.finditer(text or ""):
        out.setdefault(m.group(1), []).append({"stage": m.group(2), "emitted_tokens": int(m.group(3))})
    return out


def bracket_id_problems(text: str, wid: str) -> list:
    """v0.2.7 (Sol 9): every request id the bracket's worker lines carry (route, memory, store and any other SABLE_APC
    request line) is the request's own; another id is an attribution fault."""
    other = sorted({m.group(1) for m in ANY_ID_RE.finditer(text)} - {wid})
    return [f"worker log lines of request id(s) {other[:3]} inside the bracket of {wid}"] if other else []


def serve_request(cx: Ctx, req: dict, body: dict, rid: str, tid: list) -> dict:
    """One bracketed request (abort rules as W4 + attribution through the worker log and /metrics). Returns the row.
    v0.2.7: a transport failure before the request is sent is a setup fault, after the response an observation fault
    (`InstrumentFault`); one of the measured call itself is `MeasuredTransport`."""
    live, arm = cx.live, cx.arm
    m0 = _setup(rid, live.worker_metrics)
    try:
        s_0 = summary_of(m0)
    except Abort as e:
        raise InstrumentFault("setup", f"{rid}: {e}") from e
    term_ids0 = {t["request_id"] for t in terminal_records(rid, m0)}     # v0.2.7 (Sol 9): the pre-request id set
    off0 = _setup(rid, live.log_size, cx.wlog)
    if off0 is None:
        raise InstrumentFault("setup", f"worker log {portable(cx.wlog)} unreadable before {rid}")
    st0 = W.status_pid(_setup(rid, live.router_status))
    headers = dict(req.get("headers") or {})
    cancel = None
    try:
        if req.get("kind") == "cancel":
            cancel = live.chat_cancel(rid, headers, body, req.get("cancel_after_chunks", CANCEL_AFTER_CHUNKS), cx.timeout)
            res = None
        else:
            res = live.chat(rid, headers, body, cx.timeout)
    except Transport as e:
        # follow-up 9b (C465): probe at once whether the worker failed; the evidence (or its absence) travels with it
        ev, probes = transport_evidence(cx, rid, off0)
        raise MeasuredTransport(f"during the measured request: {e}", ev, probes) from e
    st1 = W.status_pid(_observe(rid, live.router_status))
    bad_pid = [x for x in (st0, st1) if x != cx.worker_pid]
    if bad_pid:
        raise Abort(f"{rid}: worker pid changed {cx.worker_pid} -> {bad_pid}")
    if cancel is not None:
        sid = stream_id(rid, cancel)
        # v0.2.6: the route line already written names the request; a stream id that is not it is an attribution fault
        # now (waiting for a terminal record of an id the worker never served would only time out)
        off_c = _observe(rid, live.log_size, cx.wlog)
        early = ({r["request_id"] for r in parse_routes(_observe(rid, live.log_window, cx.wlog, off0, off_c) or "")}
                 if off_c is not None else set())
        if early and sid not in early:
            raise Abort(f"{rid}: the cancelled stream's response id {sid} is not the route line's request id "
                        f"{sorted(early)[:3]}: attribution fault")
        if sid in term_ids0:
            # v0.2.7 (Sol 9): the bounded snapshot is searched by id; an entry of this id before the request is stale
            raise Abort(f"{rid}: a terminal apc_memory record of {sid} existed before the request was sent (a stale "
                        f"entry): attribution fault")
        # follow-up 9g: on every pin the cleanup also waits for the cancelled request's own acknowledgement in the worker
        # log (`cancellation_consumed=1`, by its id) -- the old pin publishes no terminal record, and in_flight 0 alone
        # let the retry go before the worker wrote it (the I2 old leg's abort). A stream that finished before the cut
        # (a late cancel) had nothing to cancel: the worker writes none, and none is awaited
        late = bool(cancel.get("finish_seen") or cancel.get("done_seen"))
        t0 = time.time()
        while True:
            m1 = _observe(rid, live.worker_metrics)
            try:
                s_1 = summary_of(m1)
            except Abort as e:
                raise InstrumentFault("observation", f"{rid}: {e}") from e
            term = terminal_records(rid, m1)
            mine = [t for t in term if t["request_id"] == sid]
            if len(mine) > 1:
                raise Abort(f"{rid}: {len(mine)} terminal apc_memory records carry {sid} (duplicated): attribution fault")
            off_a = _observe(rid, live.log_size, cx.wlog)
            acks = (parse_cancellations(_observe(rid, live.log_window, cx.wlog, off0, off_a) or "").get(sid) or []) \
                if off_a is not None else []
            if len(acks) > 1:
                raise Abort(f"{rid}: {len(acks)} cancellation_consumed lines carry {sid} (duplicated): attribution fault")
            # v0.2.6: the cleanup is awaited for THIS request's id (a terminal record of another request is not it)
            if s_1["in_flight"] == 0 and (arm == "old" or mine) and (acks or late):
                break
            if time.time() - t0 > CANCEL_CLEANUP_S:
                # v0.2.5: a cleanup timeout aborts before any retry is sent
                raise Abort(f"{rid}: the worker did not clean up the cancelled request {sid} within {CANCEL_CLEANUP_S} s "
                            f"(in flight {s_1['in_flight']}, terminal records {len(term)}, of it {len(mine)}, "
                            f"cancellation_consumed lines of it {len(acks)}): the retry is not sent")
            live.sleep(1.0)
        cancel["cleanup"] = {"in_flight": s_1["in_flight"], "terminal_records": len(mine), "request_id": sid,
                             "cancellation_consumed_lines": len(acks), "waited_s": round(time.time() - t0, 1)}
        cancel["cancellation_consumed"] = dict(acks[0], request_id=sid) if acks else None
    else:
        m1 = _observe(rid, live.worker_metrics)
        try:
            s_1 = summary_of(m1)
        except Abort as e:
            raise InstrumentFault("observation", f"{rid}: {e}") from e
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
    off1 = _observe(rid, live.log_size, cx.wlog)
    text = _observe(rid, live.log_window, cx.wlog, off0, off1)
    routes = parse_routes(text)
    if not routes:
        raise Abort(f"{rid}: no SABLE_APC route line in the worker log window ({portable(cx.wlog)}): route unobservable")
    rq = {r["request_id"] for r in routes}
    if len(rq) != 1:
        raise Abort(f"{rid}: route lines of {len(rq)} requests in its window ({sorted(rq)[:3]}): attribution fault")
    if len(routes) != 1:
        # v0.2.6: a duplicated id in any source aborts (one request, one route line)
        raise Abort(f"{rid}: {len(routes)} route lines carry request id {routes[0]['request_id']} (a duplicated id): "
                    f"attribution fault")
    route = dict(routes[0], lines=1)
    wid = route["request_id"]
    # v0.2.6: the response's own id (the chat API `id` = the worker's serial_request_id; the stream's chunk id) must be
    # the route line's; a missing or other id aborts; an X-Request-ID header, when the server sends one, must agree
    resp_id = sid if cancel is not None else response_id(rid, res)
    if resp_id != wid:
        raise Abort(f"{rid}: the response id {resp_id!r} is not the route line's request id {wid}: attribution fault")
    bad_ids = bracket_id_problems(text, wid)                    # v0.2.7 (Sol 9): every id in the bracket
    if bad_ids:
        raise Abort(f"{rid}: {bad_ids[0]}: attribution fault")
    mem, src, join = None, None, None
    lines = parse_memory_all(text).get(wid) or []
    if len(lines) > 1:
        raise Abort(f"{rid}: {len(lines)} stderr memory reports carry request id {wid} (duplicated): attribution fault")
    # the route line, the response and the memory report are joined by the worker's request id (v0.2.6: wherever it is
    # exposed -- the terminal record's for a cancel; follow-up 9e: for any other request the ONE stderr memory line
    # carrying the route line's id, since the worker's /metrics `latest` never carries a request id (mlx-vlm 2d30bb42,
    # `ServerMetricsStore.record_success`) while every serial request's report is printed on stderr)
    if cancel is not None:
        # v0.2.7 (Sol 9): found by the request id in the bounded snapshot (never by position: it may roll over)
        mine = [t for t in terminal_records(rid, m1) if t["request_id"] == wid]
        if mine:
            if len(mine) != 1:
                raise Abort(f"{rid}: {len(mine)} terminal apc_memory records carry the route's request id {wid}: "
                            f"attribution fault")
            pick = mine[0]
            mem, src, join = pick.get("apc_memory"), "terminal", "request_id"
            cancel["terminal_outcome"] = pick.get("outcome")
        if mem is None and lines:
            mem, src, join = lines[0], "stderr", "request_id"
    else:
        latest = m1.get("latest") or {}
        lid = latest.get("request_id")
        if lid is not None and lid != wid:
            raise Abort(f"{rid}: /metrics latest is request {lid}, the route line is {wid}: attribution fault")
        if lines:
            mem, src, join = lines[0], "stderr", "request_id"
        lat = latest.get("apc_memory")
        if lat is not None and lines and canon(lat) != canon(lines[0]):
            # 9e: two reports of one request that differ: a contradiction (a latest without an id is no abort by
            # itself; without a stderr report the row has none -- latest's alone is never joined)
            raise Abort(f"{rid}: /metrics latest's memory report contradicts the stderr report of request {wid}: "
                        f"attribution fault")
    problems = []
    if arm != "old" and not isinstance(mem, dict):
        problems.append("no apc_memory report (envelope, terminal record or stderr line)")
    elif arm != "old" and any(not isinstance(w, dict) or w.get("fence_failed") for w in mem.get("windows") or []):
        problems.append("an apc_memory window failed its fence (readout unusable)")
    boundary = route["restored_tokens"]
    row = {"id": req["id"], "case": req["case"], "chat": req["chat"], "turn": req["turn"], "kind": req["kind"],
           "body_sha256": req["body_sha256"], "route": route,
           "partition": [boundary, route["prefill_tokens"], route["replayed_tokens"]],
           # v0.2.5: the worker reports the restored boundary's LENGTH, never its tokens: this is the driver's own prompt
           # slice at that length (expected), not an observation of the restored prefix
           "expected_prefix_sha256": fingerprint(tid, boundary), "apc_memory": mem, "apc_memory_source": src,
           "apc_memory_join": join, "response_id": resp_id, "status_pid": [st0, st1], "telemetry_problems": problems,
           # v0.2.7 (Sol 7): the worker's own store events of this request; (12) whether its pin reports ordinals
           "stores": [{k: v for k, v in x.items() if k != "request_id"} for x in parse_stores(text)],
           "store_lines_unparsed": unparsed_store_lines(text),
           "ordinals": ordinals_state(mem) if arm != "old" else ORDINALS_UNAVAILABLE}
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
                   reply=reply_of(res), reply_scrubbed=scrubbed_fields(reply_of(res)),
                   tool={"request_has_tool_result": any(m.get("role") == "tool" for m in body.get("messages") or []),
                         "tool_calls": [{"name": (c.get("function") or {}).get("name"),
                                         "arguments": (c.get("function") or {}).get("arguments")}
                                        for c in res.get("tool_calls") or []]})
    return row


def load_process(live, entry: dict, arm: str, prior_pids: list, wlog_override, router_env, expect_argv=None,
                 wt: Path | None = None, expect_python: str | None = None) -> tuple[dict, Path]:
    live.post("/v1/models/load", {"model": MODEL, "keep_alive": "240m"}, 1800)
    w = live.worker_facts()
    health = live.worker_health()
    metrics = live.worker_metrics()
    st_pid = W.status_pid(live.router_status())
    bad = worker_problems(w, entry, arm, health, metrics, st_pid)
    if expect_argv is not None:
        bad += worker_argv_problems(w.get("argv"), expect_argv, wt or Path("/"))
    exe = executable_record(live, w.get("pid"), expect_python)
    if expect_python is not None and not exe["matches_probe"]:
        bad.append(f"the listener's executable {portable(exe['resolved'])} (OS-resolved, pid {w.get('pid')}) is not the "
                   f"arm interpreter the probe ran ({portable(exe['probe_resolved'])})")
    libs = None
    if wt is not None:
        # v0.2.7 (Sol 10): the worker's loaded native libraries lie under the arm's .venv; unparseable lsof refuses
        try:
            libs = venv_library_record(live.worker_text_entries(w.get("pid")), wt)
        except LsofUnparseable as e:
            libs = {"problems": [f"the worker's lsof text entries are unparseable ({e}): the venv binding is not shown "
                                 f"(fail closed)"]}
        bad += libs["problems"]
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
            "attempt": head, "executable": exe, "native_libraries": libs}
    return info, wlog


def executable_record(live, pid, expect_python: str | None) -> dict:
    """v0.2.6: the listener pid's executable as the OS resolves it (`live.worker_executable`), against the arm interpreter
    the runtime probe ran (both by realpath: a venv interpreter is a symlink to its base binary)."""
    got = live.worker_executable(pid) if pid is not None else None
    rg = os.path.realpath(got) if isinstance(got, str) and got else None
    rp = os.path.realpath(expect_python) if isinstance(expect_python, str) and expect_python else None
    def pp(x):
        return portable(x) if isinstance(x, str) and x else None
    return {"os_reported": pp(got), "resolved": pp(rg), "probe": pp(expect_python),
            "probe_resolved": pp(rp), "matches_probe": rg is not None and rg == rp,
            "how": "lsof -p <pid> -d txt (else ps -o comm=), realpath vs the probe's sys.executable realpath"}


def run_process(live, k: int, arm: str, schedule: dict, ids: dict, entry: dict, timeout: float, watch, prior_pids: list,
                limit, wlog_override, router_env, tok=None, template_kwargs=None, expect_argv=None,
                wt: Path | None = None, expect_python: str | None = None) -> dict:
    info, wlog = load_process(live, entry, arm, prior_pids, wlog_override, router_env, expect_argv, wt, expect_python)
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
        except InstrumentFault as e:
            raise InstrumentFault(e.kind, f"process {k}: {e}") from e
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


ARM_PYTHON = Path(".venv") / "bin" / "python"      # the arm's own interpreter (`uv sync --frozen` in the arm worktree)
RUNTIME_PROBE_TIMEOUT_S = 300
RUNTIME_MARK = "M87_RUNTIME "
# run by the ARM's interpreter (`-I`: no PYTHONPATH, no user site, no cwd on sys.path), never imported by the driver: the
# resolved import paths of mlx_vlm / mlx_serve, the MLX version, and the worker argv the arm's own mlx-serve builds for
# V from the arm's registry (MLX_SERVE_CONFIG) -- the registry-derived expectation the worker's argv is checked against
RUNTIME_PROBE = r"""
import json, sys
out = {"python": sys.executable}
import mlx_vlm, mlx_serve
out["mlx_vlm"] = mlx_vlm.__file__
out["mlx_serve"] = mlx_serve.__file__
try:
    import mlx.core as mx
    out["mlx"] = mx.__version__
except Exception as e:
    out["mlx"] = None
    out["mlx_error"] = type(e).__name__ + ": " + str(e)
from mlx_serve import config, process_manager
m = config.MODELS.get(sys.argv[1])
out["argv"] = process_manager._build_command(m) if m is not None else None
print("M87_RUNTIME " + json.dumps(out))
"""


def probe_arm_runtime(wt: Path, registry: Path) -> dict:
    """v0.2.5: the arm's runtime, resolved by running the arm's OWN interpreter (`python -I -c`; never by importing in the
    driver). Refused when the interpreter is missing, the probe fails or prints no result."""
    py = wt / ARM_PYTHON
    if not py.exists():
        raise Refused(f"the arm's interpreter {portable(py)} is missing (uv sync --frozen in the arm worktree)")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env["MLX_SERVE_CONFIG"] = str(registry)
    try:
        r = subprocess.run([str(py), "-I", "-c", RUNTIME_PROBE, MODEL], cwd=str(wt), env=env, capture_output=True,
                           text=True, timeout=RUNTIME_PROBE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"the arm's interpreter probe failed to run: {type(e).__name__}: {e}") from e
    lines = [ln for ln in (r.stdout or "").splitlines() if ln.startswith(RUNTIME_MARK)]
    if r.returncode != 0 or len(lines) != 1:
        raise Refused(f"the arm's interpreter probe failed (rc {r.returncode}): {(r.stderr or '').strip()[-300:]}")
    try:
        return json.loads(lines[0][len(RUNTIME_MARK):])
    except ValueError as e:
        raise Refused(f"the arm's interpreter probe printed no readable result: {e}") from e


def _inside(path, root: Path, *, resolve: bool = True) -> bool:
    if not isinstance(path, str) or not path:
        return False
    p = os.path.realpath(path) if resolve else os.path.abspath(path)
    r = os.path.realpath(root) if resolve else os.path.abspath(root)
    return p == r or p.startswith(r + os.sep)


def runtime_problems(rt: dict, wt: Path, pins: dict) -> list:
    """The probed runtime against the arm worktree: the interpreter inside the worktree, mlx_vlm / mlx_serve resolved
    inside its submodules (the editable forks the arm pins), a registry-derived worker argv."""
    p = []
    if not _inside(rt.get("python"), wt, resolve=False):
        p.append(f"the arm's interpreter {portable(rt.get('python'))} is outside the arm worktree")
    for mod, sub in (("mlx_vlm", "src/mlx-vlm"), ("mlx_serve", "src/mlx-serve")):
        if not _inside(rt.get(mod), wt / sub):
            p.append(f"{mod} resolves to {portable(rt.get(mod))}, outside the arm worktree's {sub}")
        if sub not in (pins.get("submodules") or {}):
            p.append(f"no recorded revision of {sub}")
    if argv_from_model(rt.get("argv")) is None:
        p.append(f"the arm's mlx-serve builds no worker argv for {MODEL}")
    return p


def runtime_record(rt: dict, wt: Path, pins: dict) -> dict:
    subs = pins.get("submodules") or {}
    return {"python": portable(rt.get("python")), "mlx": rt.get("mlx"),
            "mlx_vlm": {"path": portable(rt.get("mlx_vlm")), "revision": (subs.get("src/mlx-vlm") or {}).get("checked_out")},
            "mlx_serve": {"path": portable(rt.get("mlx_serve")),
                          "revision": (subs.get("src/mlx-serve") or {}).get("checked_out")},
            "expected_worker_argv": scrub(rt.get("argv")), "resolved_by": f"{ARM_PYTHON} -I -c (the arm's interpreter)"}


WT_MARK = "<arm-worktree>"


def normalise_argv(argv, roots) -> list:
    """v0.2.7 (Sol 10): an argv with only the per-worktree paths normalised -- an element that is the worktree or lies
    inside it (textually, or by realpath) becomes `<arm-worktree>/<relative path>`; everything else (the prefix before
    `--model` included: interpreter, `-m`, the module) stays as is. `roots`: the worktree path(s), as recorded."""
    rs = [str(r) for r in (roots if isinstance(roots, (list, tuple)) else [roots]) if r]
    out = []
    for x in list(argv or []):
        y = x
        if isinstance(x, str):
            for r in rs:
                cands = [(x, r)]
                if os.path.isabs(x) and os.path.isabs(r):
                    cands.append((os.path.realpath(x), os.path.realpath(r)))
                hit = next(((xx, rr) for xx, rr in cands if xx == rr or xx.startswith(rr.rstrip(os.sep) + os.sep)), None)
                if hit:
                    rel = hit[0][len(hit[1].rstrip(os.sep)):].lstrip(os.sep)
                    y = WT_MARK + (("/" + rel) if rel else "")
                    break
        out.append(y)
    return out


def _is_arm_venv_python(x, wt: Path) -> bool:
    """L43: `x` is the arm worktree's own virtualenv interpreter (`<wt>/.venv/bin/python` or `python3[.N]`), by path."""
    if not isinstance(x, str) or not os.path.isabs(x):
        return False
    if re.fullmatch(r"python(3(\.\d+)?)?", Path(x).name) is None:
        return False
    # The parent directory is compared resolved (a `/var` vs `/private/var` spelling); the interpreter itself is never
    # resolved (a venv's `python` is a symlink to its base interpreter, outside the arm).
    if Path(x).parent.resolve() == (Path(wt) / ".venv" / "bin").resolve():
        return True
    return normalise_argv([x], wt)[0] == f"<arm-worktree>/.venv/bin/{Path(x).name}"


def worker_argv_problems(argv, expected, wt: Path) -> list:
    """v0.2.5: the worker's full argv against the arm's registry-derived expectation (its own mlx-serve's builder).
    v0.2.7 (Sol 10): the WHOLE argv is compared -- the prefix before `--model` included (interpreter, launcher, module)
    -- with only the per-worktree paths normalised (`normalise_argv`); and the worker entry point (an absolute
    `mlx_vlm*` path before `--model`) inside the arm worktree."""
    a, e = argv_from_model(argv), argv_from_model(expected)
    p = []
    if a is None or e is None:
        return [f"worker argv without --model ({(argv or [])[:3]})"]
    na, ne = normalise_argv(argv, wt), normalise_argv(expected, wt)
    if na != ne and len(argv) == len(expected) + 1 and _is_arm_venv_python(argv[0], wt) and na[1:] == ne:
        na = ne   # L43: a console script launched through its shebang shows the arm venv's own interpreter first
    if na != ne:
        diff = next((i for i, (x, y) in enumerate(zip(na, ne)) if x != y), min(len(na), len(ne)))
        p.append(f"worker argv differs from the registry-derived expectation at {diff}: {scrub(na[diff:diff + 2])} vs "
                 f"{scrub(ne[diff:diff + 2])} (per-worktree paths normalised)")
    for x in (argv or [])[: (argv or []).index("--model")]:
        if os.path.isabs(x) and os.path.basename(x).startswith("mlx_vlm") and not _inside(x, wt, resolve=False):
            p.append(f"worker executable {portable(x)} is outside the arm worktree")
    return p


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
    rt = probe_arm_runtime(wt, registry)          # v0.2.5: the arm's own interpreter, never an import in the driver
    bad = runtime_problems(rt, wt, pins)
    if bad:
        raise Refused("runtime binding: " + "; ".join(bad))
    pre = {"arm": arm, "out": out, "wt": wt, "registry": registry, "proof_sha256": proof_sha, "proof_base": proof.get("base"),
           "proof_gitlinks": proof.get("gitlinks"), "pins": pins, "doc": doc, "entry": entry, "runtime": rt,
           "runtime_record": runtime_record(rt, wt, pins)}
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
           "instrument_sha256": SCRIPT_SHA256, "runtime": pre["runtime_record"], "started": s34.now(),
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
                               wlog_override, renv, pre["tok"], pre["template_kwargs"], pre["runtime"]["argv"], wt,
                               pre["runtime"].get("python"))
            pids.append(prec["worker"]["pid"])
            rec["processes"].append(prec)
        rec["router"]["exit"] = scrub(live.m50(own["entry"]))
        rec["status"] = "complete"
    except InstrumentFault as e:
        # v0.2.7: a setup / observation fault of the harness: aborted, a distinct exit code, the item rerun
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"InstrumentFault: {e}"
        rec["fault"] = {"kind": e.kind, "rerun": True}
        rc = EXIT_FAULT
        say(f"FAULT {arm}: {e}")
    except Transport as e:
        if isinstance(e, MeasuredTransport):
            rec["transport_fault"] = e.record()
            if e.evidence:
                rc = EXIT_ABORT          # the worker failed during a measured request: aborted with its evidence
            else:
                # follow-up 9b (C465): no evidence the worker failed -- the harness's fault, the item rerun
                rec["fault"] = {"kind": "measured request without evidence of a worker failure", "rerun": True}
                rc = EXIT_FAULT
        else:
            # v0.2.7: a transport failure outside the measured requests (load, case reset, exit M50): the harness's
            rec["fault"] = {"kind": "setup / observation (outside a measured request)", "rerun": True}
            rc = EXIT_FAULT
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        say(f"ABORT {arm}: {e}")
    except Abort as e:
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
    want_subs = (((proof.get("arms") or {}).get(arm) or {}).get("pins") or {}).get("submodules")
    if (rec.get("pins") or {}).get("submodules") != want_subs:
        # v0.2.6: each record's fork pins (gitlink + checked-out commit per submodule) are the arm proof's
        p.append(f"{arm}: the record's fork pins are not the arm proof's ({str((rec.get('pins') or {}).get('submodules'))[:160]}"
                 f" vs {str(want_subs)[:160]})")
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
        replies, scrubbed = {}, set()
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
            carries_scrubbed = [c for c in f.get("carries") or [] if c in scrubbed]
            if sent is not None and not carries_scrubbed and sha256_bytes(canon(sent)) != r.get("sent_body_sha256"):
                p.append(f"{where}: the sent body is not its frozen template filled with this process's own replies")
            if "sent_controls_sha256" in r and r["sent_controls_sha256"] != controls_sha256(f["body"]):
                p.append(f"{where}: its sent controls (seed, sampling, max tokens) are not its frozen template's")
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
            if prefix_label_problem(r):
                p.append(f"{where}: {prefix_label_problem(r)}")
            elif expected_prefix(r) != fingerprint(tid, b):
                p.append(f"{where}: expected_prefix_sha256 (the prefix fingerprint; legacy label prefix_fingerprint) is "
                         f"not its templated ids' prefix of length {b}")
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
                rep = None
            else:
                replies[r["id"]] = rep
            flagged = r.get("reply_scrubbed") or []
            if not isinstance(flagged, list) or not set(flagged) <= set(REPLY_DIGESTS.values()):
                p.append(f"{where}: reply_scrubbed {flagged!r} (need a list of reply fields)")
                flagged = []
            ident = r.get("identity")
            if not isinstance(ident, dict) or tuple(sorted(ident)) != IDENTITY_KEYS:
                p.append(f"{where}: identity fields {sorted(ident) if isinstance(ident, dict) else ident!r}")
            elif r.get("identity_sha256") != sha256_bytes(canon(ident)):
                p.append(f"{where}: identity_sha256 does not hash its identity")
            elif not all(isinstance(ident.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", ident[k])
                         for k in ("content_sha256", "reasoning_sha256")):
                p.append(f"{where}: content / reasoning digest missing (nothing captured is not an identity)")
            elif rep is not None:
                # v0.2.5: every identity digest is recomputed from the stored reply; a field the record scrub rewrote is
                # flagged at capture (its digest is the unscrubbed text's) and must hold the scrub's placeholder
                for k, fld in REPLY_DIGESTS.items():
                    if fld in flagged:
                        if SCRUB_MARK not in json.dumps(rep.get(fld), ensure_ascii=False):
                            p.append(f"{where}: reply field {fld} flagged scrubbed but holds no {SCRUB_MARK} placeholder")
                        else:
                            scrubbed.add(r["id"])
                    elif ident.get(k) != reply_digest(fld, rep.get(fld)):
                        p.append(f"{where}: identity {k} does not hash the stored reply's {fld} (a corrupted record)")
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
    return (r["route"]["route"], r["route"]["restored_tokens"], expected_prefix(r), tuple(r["partition"]))


def boundary_key(r: dict) -> tuple:
    return (r["route"]["restored_tokens"], expected_prefix(r))


def input_key(r: dict, sdoc: dict | None = None) -> tuple:
    """v0.2.5: a request's INPUT -- its recorded sent token ids (record_problems verified the hash) and its non-rendered
    controls (the recorded `sent_controls_sha256`; records before it: the frozen template's, which record_problems bound
    the sent body to). Two bodies differing only in fields the template does not render (a server-generated tool-call id)
    are the same input; the raw body digest stays recorded for provenance (`inputs_report`)."""
    ctl = r.get("sent_controls_sha256")
    if ctl is None and sdoc is not None:
        f = next((q for q in sdoc["requests"] if q["id"] == r.get("id")), None)
        ctl = controls_sha256(f["body"]) if f else None
    return (r.get("ids_sha256"), ctl)


def stability(by: dict, rid: str, sdoc: dict | None = None) -> dict:
    a, b = by[1][rid], by[2][rid]
    return {"identity": a.get("identity_sha256") == b.get("identity_sha256"), "route": route_key(a) == route_key(b),
            "history": isinstance(a.get("ids_sha256"), str) and input_key(a, sdoc) == input_key(b, sdoc),
            "body": a.get("sent_body_sha256") == b.get("sent_body_sha256")}


def inputs_report(sdoc: dict, by: dict) -> list:
    """Provenance (v0.2.5): every request whose raw sent bodies differ (between the repeats of an arm, or between two arms
    in a process) while its inputs (sent ids + controls) are equal -- compared as the same input."""
    out = []
    for req in sdoc["requests"]:
        rid = req["id"]
        for arm in ARMS:
            a, b = by[arm][1][rid], by[arm][2][rid]
            if a.get("sent_body_sha256") != b.get("sent_body_sha256") and input_key(a, sdoc) == input_key(b, sdoc):
                out.append({"request": rid, "between": [f"{arm} p1", f"{arm} p2"]})
        for k in (1, 2):
            for i, x in enumerate(ARMS):
                for y in ARMS[i + 1:]:
                    a, b = by[x][k][rid], by[y][k][rid]
                    if a.get("sent_body_sha256") != b.get("sent_body_sha256") \
                            and input_key(a, sdoc) == input_key(b, sdoc):
                        out.append({"request": rid, "between": [f"{x} p{k}", f"{y} p{k}"]})
    return out


def telemetry_reasons(arm: str, r: dict) -> list:
    """Why a new arm's row's memory report is unusable (empty: usable): the run's recorded telemetry problems, no report,
    and (v0.2.6) a window the route facts require missing or the windows out of the scope-7 order."""
    if arm == "old":
        return []
    out = list(r.get("telemetry_problems") or [])
    if not isinstance(r.get("apc_memory"), dict):
        return out or ["no apc_memory report"]
    return out + required_window_problems(r)


def telemetry_ok(arm: str, r: dict) -> bool:
    return not telemetry_reasons(arm, r)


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


def over_prompt_violations(r: dict) -> list:
    """v0.2.6: nothing can be restored beyond the request's own prompt, whatever the slack. v0.2.7 (Sol 4): checked on
    EVERY row, whether or not its exact (retention) bound is computable -- in the worker's own coordinate (its reported
    `prompt_tokens`; a cancelled stream reports none: the driver's templated length)."""
    route = r.get("route") if isinstance(r.get("route"), dict) else {}
    b, c = route.get("restored_tokens"), r.get("cached_tokens")
    own = r.get("prompt_tokens") if _is_int(r.get("prompt_tokens")) else r.get("prompt_tokens_templated")
    v = []
    if _is_int(own):
        if _is_int(b) and b > own:
            v.append(f"boundary {b} above the request's own prompt length {own} (regardless of the slack)")
        if _is_int(c) and c > own:
            v.append(f"cached_tokens {c} above the request's own prompt length {own} (regardless of the slack)")
    return v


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
    v += over_prompt_violations(r)
    needs_tel = e["require_windows"] or e["require_any_windows"] or e["forbid_windows"] or e["require_losses"] \
        or e["forbid_losses"]
    if needs_tel and not telemetry_ok(arm, r):
        u.append(f"telemetry unusable ({'; '.join(telemetry_reasons(arm, r))}): window / loss expectations unobservable")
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
        scr = set(scrubbed_rows(by[k]))
        case, upto = None, []
        for req in sdoc["requests"]:
            if req["case"] != case:
                case, upto = req["case"], []
            upto.append(req["id"])
            # v0.2.7 (Sol 4): the over-prompt check runs on every row, whether or not its retention bound is computable
            op = [f"p{k} {req['id']}: {x}" for x in over_prompt_violations(by[k][req["id"]])]
            bad = parity_reasons(par, upto)
            if bad:
                inc.append(f"p{k} {req['id']}: route / boundary / cached-token cell not judged ({'; '.join(bad)})")
                (inc if arm == "old" else fails).extend(op)
                continue
            gone = [x for x in upto[:-1] if x in scr]
            if gone:
                # v0.2.6: its exact bound would need the retained rendering of a reply the record scrub rewrote;
                # v0.2.7 (Sol 8, residual): every later cell of the case is INCONCLUSIVE, recorded
                inc.append(f"p{k} {req['id']}: route / boundary / cached-token cell not judged (an earlier reply of the "
                           f"case was scrubbed -- {gone} -- and contributes no retained rendering)")
                (inc if arm == "old" else fails).extend(op)
                continue
            if ctl[req["id"]]:
                # the carried reply decides what the server retained (an empty content is not retained): the cell's
                # route / boundary expectation is not judged
                inc.append(f"p{k} {req['id']}: route / boundary / cached-token cell not judged ({ctl[req['id']]})")
                (inc if arm == "old" else fails).extend(op)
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


def same_history(ba: dict, bb: dict, rid: str, k: int, sdoc: dict | None = None) -> bool:
    """The request was sent the same INPUT on both arms in process k (v0.2.5: its sent token ids -- its whole rendered
    history -- and its non-rendered controls; `input_key`)."""
    a, b = ba[k][rid], bb[k][rid]
    return isinstance(a.get("ids_sha256"), str) and input_key(a, sdoc) == input_key(b, sdoc)


def identity_items(rids, la, lb, ba, bb, key, sdoc=None) -> tuple[dict, list, list]:
    """Compare served identity on `rids` whose whole history is identical on both arms (each process) and where
    `key(row)` agrees on both arms in both processes; returns (per item, compared, fails). With `sdoc`, a request whose
    body carries a reply that did not converge on either arm in either process (`control_index`) is no control:
    INCONCLUSIVE with that reason (`non_control`), never compared."""
    per, compared, fails = {}, [], []
    par = {(lab, k): parity_index(x[k]) for lab, x in ((la, ba), (lb, bb)) for k in (1, 2)}
    ctl = {(lab, k): control_index(sdoc, x[k]) for lab, x in ((la, ba), (lb, bb)) for k in (1, 2)} if sdoc else {}
    for rid in rids:
        sa, sb = stability(ba, rid, sdoc), stability(bb, rid, sdoc)
        ka = {key(ba[k][rid]) for k in (1, 2)}
        kb = {key(bb[k][rid]) for k in (1, 2)}
        nc = [f"{lab} p{k} {ctl[(lab, k)][rid]}" for lab, k in ctl if ctl[(lab, k)].get(rid)]
        if nc:
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "; ".join(nc), "non_control": True}
            continue
        if not (sa["history"] and sb["history"]):
            per[rid] = {"verdict": "INCONCLUSIVE", "reason": "the input history (sent token ids / controls) differs "
                                                             "between the repeats (an earlier reply differed within the arm)"}
            continue
        if not all(same_history(ba, bb, rid, k, sdoc) for k in (1, 2)):
            per[rid] = {"verdict": "REPORTED", "reason": "the input history (sent token ids / controls) differs between "
                                                         "the arms (an earlier served reply differed): reported, not "
                                                         "compared"}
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


def done_windows(r: dict, kind: str) -> bool:
    return any(w.get("kind") == kind and w.get("outcome") == "done" for w in conversions_of(r.get("apc_memory")))


def consumed_conversion(sdoc: dict, rows: dict, rid: str) -> str | None:
    """v0.2.5: how the request's output consumed converted state in one process of one arm, or None: `restore` -- a
    completed restore window in the request itself; `expanded_slot` -- a live route on the chat's hot slot whose lineage
    (back through the chat's earlier live requests) starts at a request with a completed restore window. A request that
    only compacted another chat consumed nothing (`compaction_only`, a separate check)."""
    r = rows[rid]
    if done_windows(r, "restore"):
        return "restore"
    if r["route"]["route"] != "live":
        return None
    req = next(q for q in sdoc["requests"] if q["id"] == rid)
    order = [q for q in sdoc["requests"] if q["case"] == req["case"]]
    earlier = [q for q in order[: order.index(req)] if q["chat"] == req["chat"] and q["kind"] != "cancel"]
    for q in reversed(earlier):
        e = rows[q["id"]]
        if done_windows(e, "restore"):
            return "expanded_slot"
        if e["route"]["route"] != "live":
            return None
    return None


def required_controls(sdoc: dict, arm: str) -> list:
    """The (a) controls the frozen schedule counts for `arm` (the dry route model's (a) set: non-cancel, new4 control,
    new4's nominal cell equal to the arm's): each must stay in the compared set (v0.2.5)."""
    return [r["id"] for r in sdoc["requests"] if r["kind"] != "cancel" and r["expect"]["new4"]["control"]
            and ((r["expect"]["new4"]["nominal"] is not None
                  and r["expect"]["new4"]["nominal"] == r["expect"][arm]["nominal"])
                 or r["id"] in named_witnesses(sdoc, arm))]


def named_witnesses(sdoc: dict, arm: str) -> list:
    """v0.2.7 (Sol 6): the direct-restore witness controls the freeze named for `arm` (as the dry route model counts
    them: `witness_for` naming the arm, the cell a direct restore at the common boundary)."""
    return [r["id"] for r in sdoc["requests"] if arm in (r.get("witness_for") or [])
            and not witness_control_problems(r, arm)]


def rule_a(arm: str, sdoc: dict, by: dict, by4: dict, controls: dict) -> dict:
    rids = [r["id"] for r in sdoc["requests"] if controls[r["id"]]]
    per, compared, fails = identity_items(rids, arm, "new4", by[arm], by4, boundary_key, sdoc)
    mine = by[arm]
    # v0.2.6: a witness is only a compared request with a completed restore window of its own (both processes); a live
    # route on a slot expanded earlier (v0.2.5's `expanded_slot`) is not one
    how = {rid: ["restore" if telemetry_ok(arm, mine[k][rid]) and done_windows(mine[k][rid], "restore") else None
                 for k in (1, 2)] for rid in compared}
    witnesses = [rid for rid in compared if all(how[rid])]
    lineage = [rid for rid in compared if rid not in witnesses
               and all(telemetry_ok(arm, mine[k][rid]) and consumed_conversion(sdoc, mine[k], rid) for k in (1, 2))]
    compaction_only = [rid for rid in compared if rid not in witnesses
                       and any(telemetry_ok(arm, mine[k][rid]) and done_windows(mine[k][rid], "compact") for k in (1, 2))]
    inc = [f"{rid}: {v['reason']}" for rid, v in per.items() if v["verdict"] == "INCONCLUSIVE"]
    if len(compared) < MIN_A:
        inc.append(f"compared set {len(compared)} < the frozen minimum {MIN_A} (never PASS)")
    if not witnesses:
        inc.append(f"no transparency witness (a compared request with a completed restore window of its own on {arm} "
                   "at new4's boundary; a live route on a slot expanded earlier, or a request that only compacted "
                   "another chat, is not one)")
    # v0.2.6: every required control must be IN THE COMPARED SET (a required row reported, not compared, blocks PASS)
    lost = [rid for rid in required_controls(sdoc, arm) if rid not in compared]
    for rid in lost:
        why = per.get(rid, {}).get("reason") if controls.get(rid) else \
            "it converted on new4, or its new4 telemetry is missing"
        inc.append(f"{rid}: a required control not in the compared set ({why}): blocks PASS")
    # v0.2.7 (Sol 6): every named direct-restore control must be a witness -- compared at new4's boundary (a shorter
    # restore is reported, not compared) with a completed restore window of its own in both processes
    named = named_witnesses(sdoc, arm)
    unmet = [rid for rid in named if rid not in witnesses]
    for rid in unmet:
        why = per.get(rid, {}).get("reason") or "no completed restore window of its own in both processes"
        inc.append(f"{rid}: a named direct-restore witness control not witnessed ({why}): blocks PASS")
    if not named:
        inc.append(f"the frozen schedule names no direct-restore witness control for {arm}: blocks PASS")
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "pair": [arm, "new4"], "compared": len(compared), "witnesses": witnesses,
            "named_witnesses": named, "unmet_named_witnesses": unmet,
            "witness_kind": {rid: how[rid] for rid in witnesses}, "compaction_only": compaction_only,
            "lineage_only": lineage,
            "lost_controls": lost, "controls": sum(controls.values()), "fail": fails, "inconclusive": inc, "items": per,
            "non_control": sum(1 for v in per.values() if v.get("non_control"))}


def victim_chats(windows: dict, boundary: int) -> list:
    """The chat(s) of the case whose frozen retained-boundary window holds a loss's `chat_boundary` (attribution by
    boundary: the fork's loss record carries no fingerprint; the freeze refuses overlapping windows, so at most one)."""
    return sorted(c for c, (lo, hi) in (windows or {}).items() if lo <= boundary <= hi)


def rule_c(arm: str, sdoc: dict, by_old: dict, by: dict, ids: dict | None = None, hist: dict | None = None) -> dict:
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
    shortfalls, unexplained, gated = [], [], []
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
            if not same_history(by_old, by, rid, k, sdoc):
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
            ev = shortfall_events(sdoc, ids, (hist or {}).get(k), by[k], case_rows, req, n["cached_tokens"],
                                  o["cached_tokens"], cw)
            item = {"process": k, "request": rid, "new": n["cached_tokens"], "old": o["cached_tokens"], **ev}
            if ev["status"] == "explained":
                shortfalls.append(item)
            elif ev["status"] == "gated":
                gated.append(item)
            else:
                unexplained.append(item)
    judged = [x for x in shortfalls + gated + unexplained if "status" in x]     # judged on the worker's events
    if judged:
        # follow-up 9c (F17): store lines absent or not in the fork's shape would turn every shortfall `unattributed`
        # (descriptive) and let the rule PASS silently -- not judgeable then
        arm_rows = [r for k in (1, 2) for r in by[k].values()]
        if not any(r.get("stores") for r in arm_rows):
            inc.append(f"{len(judged)} reuse shortfall(s) to judge on the worker's events, but no store event was parsed "
                       f"on any row of {arm} (store lines absent or not in the fork's shape): not judgeable")
        unp = [r["id"] for r in arm_rows if r.get("store_lines_unparsed")]
        if unp:
            inc.append(f"{len(judged)} reuse shortfall(s) to judge while {len(unp)} row(s) of {arm} carry an unparsed "
                       f"store line ({sorted(set(unp))[:3]}): the store events are incomplete")
    if gated:
        # v0.2.7 (Sol 7): FAIL only when the worker's own events show the chat's state stored (at a prefix of this
        # request reaching old's reuse) and no loss covering it
        fails = fails + [f"p{u['process']} {u['request']}: reuses {u['new']} < old {u['old']} although the worker stored "
                         f"the chat's state ({[(s['request'], s['boundary'], s['phase']) for s in u['uncovered']][:3]}) "
                         f"and recorded no loss covering it" for u in gated]
    verdict = "FAIL" if fails else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "pair": ["old", arm], "compared": len(compared), "fail": fails, "inconclusive": inc,
            "explained_shortfalls": shortfalls, "gated_shortfalls": gated,
            # v0.2.7: reported descriptively (never FAIL): no store event shows the chat's state stored
            "unattributed_shortfalls": unexplained, "items": per, "non_control": non_control}


def shortfall_events(sdoc: dict, ids: dict | None, hist: dict | None, rows: dict, case_rows: list, req: dict,
                     new_cached: int, old_cached: int, cw: dict) -> dict:
    """v0.2.7 (Sol 7, the operator's relaxation of criterion 3(c)): a reuse shortfall judged on the worker's OWN events.
    Store events (`row["stores"]`, parsed from the worker's `store=1 boundary=... phase=...` lines -- never inferred
    from a reply) of the chat's earlier non-cancel requests of the case qualify when the stored boundary reaches old's
    reuse and is a prefix of this request (at most its common prefix with that request's sent ids or retained
    rendering, + HI_SLACK; without the recorded ids no store qualifies). A loss covers a qualifying store when it names
    the chat (by its retained-boundary window), its boundary is the store's (within HI_SLACK) and >= old's reuse, and
    it is recorded after the storing request and no later than the miss. `gated` (FAIL): a qualifying store with no covering loss;
    `explained`: every qualifying store covered; `unattributed` (descriptive): no qualifying store -- the events are
    listed either way."""
    by_id = {f["id"]: f for f in sdoc["requests"]}
    f_miss = by_id[req["id"]]
    miss_ids = sent_ids(f_miss, ids, rows[req["id"]]) if ids is not None else None
    stores_all, qualifying = [], []
    for j, r in enumerate(case_rows[:-1]):
        for s in r.get("stores") or []:
            if not (isinstance(s, dict) and _is_int(s.get("boundary"))):
                continue
            ev = {"request": r["id"], "row": j, "boundary": s["boundary"], "phase": s.get("phase"),
                  "chat": r["chat"]}
            stores_all.append(ev)
            if r["chat"] != req["chat"] or r.get("kind") == "cancel" or s["boundary"] < old_cached \
                    or miss_ids is None:
                continue
            g_ids = sent_ids(by_id[r["id"]], ids, r)
            reach = lcp(miss_ids, g_ids)
            if isinstance((hist or {}).get(r["id"]), list):
                reach = max(reach, lcp(miss_ids, hist[r["id"]]))
            if s["boundary"] <= reach + HI_SLACK:
                qualifying.append(dict(ev, reach=reach))
    losses = [dict(x, recorded_in=r["id"], row=j, victim_chats=victim_chats(cw, int(x.get("chat_boundary") or 0)))
              for j, r in enumerate(case_rows) for x in losses_of(r)
              if x.get("reason") in REASONS and _is_int(x.get("chat_boundary"))]
    uncovered, covering = [], []
    for s in qualifying:
        # recorded AFTER the request that stored it (spec: "recorded after the request that last stored it")
        cov = [x for x in losses if req["chat"] in x["victim_chats"] and x["row"] > s["row"]
               and abs(x["chat_boundary"] - s["boundary"]) <= HI_SLACK and x["chat_boundary"] >= old_cached
               and x["chat_boundary"] > new_cached]
        (covering.extend(cov) if cov else uncovered.append(s))
    status = "unattributed" if not qualifying else "gated" if uncovered else "explained"
    strip = ("row",)
    return {"status": status, "stores": [{k: v for k, v in s.items() if k not in strip} for s in stores_all],
            "qualifying_stores": [{k: v for k, v in s.items() if k not in strip} for s in qualifying],
            "uncovered": [{k: v for k, v in s.items() if k not in strip} for s in uncovered],
            "losses": [{k: v for k, v in x.items() if k not in strip} for x in (covering if qualifying else losses)],
            "events": "the worker's store lines and loss records of the case up to the miss"}


def cancel_smoke(arm: str, sdoc: dict, by: dict) -> dict:
    """The served cancel smoke: a mid-stream cancel (some chunks, no finish, no [DONE]), the worker cleaned up before the
    retry (in flight 0; a terminal apc_memory record on the new arms, outcome cancelled); the retry's route / loss as the
    table (checked by the expectations). A late cancel is INCONCLUSIVE, never PASS."""
    fails, inc = [], []
    reqs = sdoc["requests"]
    i = [r["kind"] for r in reqs].index("cancel")
    rid = reqs[i]["id"]
    cut = reqs[i].get("cancel_after_chunks", CANCEL_AFTER_CHUNKS)
    for k in (1, 2):
        c = by[k][rid].get("cancel") or {}
        late = bool(c.get("finish_seen") or c.get("done_seen"))
        if not c.get("chunks_received"):
            inc.append(f"p{k}: no chunk received before the cancel")
        if late:
            inc.append(f"p{k}: the stream finished before the cancel (a late cancel: nothing was cancelled)")
        # v0.2.5: affirmative evidence the client closed at the intended cut (recorded `closed_at_cut`; records before it:
        # the cut's chunk count reached with no finish and no [DONE] -- the only way the cancel loop stopped short)
        closed = c.get("closed_at_cut") if "closed_at_cut" in c else (
            isinstance(c.get("chunks_received"), int) and c["chunks_received"] >= cut and not late)
        if closed is not True and not late:
            inc.append(f"p{k}: no affirmative evidence the client closed at the cut ({cut} chunks)")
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


EXACT_BOUND_RULE = ("restored boundary <= max over earlier requests of the case and process of (common prefix with its "
                    "sent ids; common prefix with its retained history rendering as the worker's canonical retention "
                    "stores it: messages + assistant(content) + user('.') with the generation prompt, sliced at the "
                    "dummy user turn, none for a tool-call / empty reply or a cancelled request) + HI_SLACK; no credit "
                    "for a generated span")


def history_bound(sdoc: dict, ids: dict, by: dict, tokenizer, why: str | None = None) -> tuple[dict | None, dict]:
    """({arm: {process: {rid: retained ids}}} or None, the verdict's `exact_bound` report): the worker's retained history
    renderings (v0.2.5) from `tokenizer` (V's, at the schedule's revision) with the schedule's template kwargs. None --
    and `compare` REFUSES (v0.2.5: no prompt-only fallback) -- when no tokenizer is given, it does not reproduce every
    recorded sent id list, or the worker's retention helpers cannot be imported."""
    if tokenizer is None:
        return None, {"history_rendering": False, "reason": why or "no tokenizer given", "rule": EXACT_BOUND_RULE}
    memo, out = {}, {}
    try:
        for arm in ARMS:
            out[arm] = {k: history_renderings(sdoc, ids, by[arm][k], tokenizer, sdoc.get("template_kwargs"), memo)
                        for k in (1, 2)}
        src = retention_source()
    except HistoryUnavailable as e:
        return None, {"history_rendering": False, "reason": why or str(e), "detail": str(e), "rule": EXACT_BOUND_RULE}
    return out, {"history_rendering": True, "reason": None, "rule": EXACT_BOUND_RULE, "retention": src,
                 "tokenizer": {"name": W.TOKENIZER, "revision": s34.snapshot_revision(tokenizer)[0]},
                 "template_kwargs": sdoc.get("template_kwargs"),
                 "scrubbed_renderings": [{"arm": arm, "process": k, "request": rid,
                                          "fields": list(by[arm][k][rid].get("reply_scrubbed") or []),
                                          "note": "no retained rendering: the cells after it in its case are "
                                                  "INCONCLUSIVE (v0.2.6)"}
                                         for arm in ARMS for k in (1, 2) for rid in scrubbed_rows(by[arm][k])]}


def scrubbed_rows(rows: dict) -> list:
    """v0.2.6: the rows of one process whose reply has a scrubbed field (`reply_scrubbed`): no retained rendering."""
    return [rid for rid, r in rows.items() if r.get("kind") != "cancel" and r.get("reply_scrubbed")]


CHECK_NAMES = ([f"expectations_{a}" for a in ARMS] + [f"a_{a}" for a in LIMITED_ARMS] + [f"c_{a}" for a in NEW_ARMS]
               + [f"cancel_{a}" for a in ARMS])
OBSERVED = {"restored_boundary": "the worker's reported restored length (route line restored_tokens, cached_tokens)",
            "expected_prefix_sha256": "the driver's own templated prompt slice at that length: EXPECTED, not an "
                                      "observation of the restored tokens (the served worker reports none)",
            "restored_content_identity": "rests on I1's in-process 3(b) check and on served output identity"}


def refused_verdict(reason: str, bound_report: dict, base: dict) -> dict:
    """v0.2.5: compare's refusal (library and CLI alike; the CLI exits 2 and writes nothing): no check is judged -- every
    check is INCONCLUSIVE with the reason, `overall` REFUSED (never PASS / FAIL / VOID)."""
    checks = {n: {"verdict": "INCONCLUSIVE", "refused": True, "fail": [], "inconclusive": [f"not judged: {reason}"]}
              for n in CHECK_NAMES}
    return {**base, "overall": "REFUSED", "refused": reason, "exact_bound": bound_report, "checks": checks}


def records_report(recs: dict, record_shas: dict | None) -> dict:
    """v0.2.5 reproducibility: each judged record's sha256 (the file's, from the CLI; else the canonical JSON's, labelled)
    and the `instrument_sha256` it was recorded with, against this script's."""
    mine = SCRIPT_SHA256
    out = {}
    for arm in ARMS:
        sha = (record_shas or {}).get(arm)
        out[arm] = {"sha256": sha or sha256_bytes(canon(recs[arm])), "sha256_of": "file" if sha else "canonical json",
                    "instrument_sha256": recs[arm].get("instrument_sha256"),
                    "same_instrument": recs[arm].get("instrument_sha256") == mine}
    return out


def compare(recs: dict, sdoc: dict, ssha: str, ids: dict, isha: str, proof: dict, psha: str, *, tokenizer=None,
            tokenizer_note: str | None = None, record_shas: dict | None = None, artifacts: dict | None = None,
            source_reader=None) -> dict:
    bad = []
    for arm in ARMS:
        bad += record_problems(recs[arm], arm, sdoc, ssha, ids, isha, proof, psha)
    bad += argv_problems(recs)          # v0.2.6: enforced (normalised worker argv equal across new*, but the policy keys)
    if bad:
        raise Refused("; ".join(bad[:8]))
    # follow-up 9c (F18): whether each arm's cells must carry window ordinals, from its recorded mlx-vlm pin; judged on
    # marked copies of the rows (the records are not changed)
    oreq = {arm: ordinals_requirement(recs[arm], arm) for arm in ARMS}
    by = {arm: with_ordinals_required(rows_of(recs[arm]), oreq[arm]["emits"]) for arm in ARMS}
    rr = records_report(recs, record_shas)
    base = {"schema": SCHEMA_VERDICT, "model": MODEL, "at": s34.now(), "script_sha256": SCRIPT_SHA256,
            "records": rr, "other_instrument": sorted(a for a, x in rr.items() if not x["same_instrument"]),
            "artifacts": artifacts or {"schedule_sha256": ssha, "ids_sha256": isha, "proof_sha256": psha},
            "schedule_sha256": ssha, "ids_sha256": isha, "proof_sha256": psha, "observed": OBSERVED,
            "ordinals": oreq, "ordinal_predating_vlm_pins": list(ORDINAL_PREDATING_VLM_PINS)}
    want_rev = (sdoc.get("tokenizer") or {}).get("revision")
    if tokenizer is not None and s34.snapshot_revision(tokenizer)[0] != want_rev:
        # v0.2.6 (library and CLI alike): the tokenizer is the schedule's frozen revision
        tokenizer_note = f"tokenizer revision {s34.snapshot_revision(tokenizer)[0]!r} is not the schedule's {want_rev!r}"
        tokenizer = None
    hist, bound_report = history_bound(sdoc, ids, by, tokenizer, tokenizer_note)
    if hist is None:
        return refused_verdict(f"V's tokenizer missing or not reproducing every recorded sent id list "
                               f"({bound_report['reason']}): no prompt-only fallback (v0.2.5)", bound_report, base)
    try:
        ident = retention_render_identity(recs, source_reader)
    except HistoryUnavailable as e:
        ident = {"identical": False, "problems": [str(e)]}
    bound_report["retention_identity"] = ident
    if ident["problems"]:
        return refused_verdict("the retention rendering compare imported is not the arms' (follow-up to v0.2.5): "
                               + "; ".join(ident["problems"][:4]), bound_report, base)
    bypass = sorted({f"{arm} p{k} {rid}" for arm in ARMS for k in (1, 2) for rid, r in by[arm][k].items()
                     if r["route"]["route"] == "bypass"})
    repeat = {arm: {rid: stability(by[arm], rid, sdoc) for rid in by[arm][1]} for arm in ARMS}
    controls = control_proven(sdoc, by["new4"])
    checks = {f"expectations_{arm}": expectation_check(arm, sdoc, by[arm], ids, hist.get(arm)) for arm in ARMS}
    for arm in LIMITED_ARMS:
        checks[f"a_{arm}"] = rule_a(arm, sdoc, by, by["new4"], controls)
    for arm in NEW_ARMS:
        checks[f"c_{arm}"] = rule_c(arm, sdoc, by["old"], by[arm], ids, hist.get(arm))
    for arm in ARMS:
        checks[f"cancel_{arm}"] = cancel_smoke(arm, sdoc, by[arm])
    overall = "VOID" if bypass else combine(c["verdict"] for c in checks.values())
    return {**base,
            "level": "served response identity (sha256 of raw reasoning, content and tool calls, completion_tokens, "
                     "finish_reason); token ids: I1 (3(b))", "base": proof.get("base"), "gitlinks": proof.get("gitlinks"),
            "instrument_defaults": instrument_defaults(), "void": bypass, "inputs": inputs_report(sdoc, by),
            "scrubbed": sorted({f"{arm} p{k} {rid}" for arm in ARMS for k in (1, 2) for rid, r in by[arm][k].items()
                                if r.get("reply_scrubbed")}),
            "runtime": runtime_report(recs),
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


ARGV_POLICY_FLAGS = ("--apc-max-hot", "--apc-memory-limit-gb")


def argv_from_model(argv) -> list | None:
    """The worker argv from `--model` on (the executable / interpreter part is per worktree)."""
    a = list(argv or [])
    return a[a.index("--model"):] if "--model" in a else None


def strip_policy_flags(argv: list) -> list:
    out, skip = [], False
    for x in argv:
        if skip:
            skip = False
            continue
        if x in ARGV_POLICY_FLAGS:
            skip = True
            continue
        out.append(x)
    return out


def recorded_argv(rec: dict, proc: dict) -> list:
    """v0.2.7: a process's recorded worker argv (scrubbed at capture) with the arm's recorded worktree normalised."""
    return normalise_argv((proc.get("worker") or {}).get("argv"), [rec.get("worktree")])


def argv_problems(recs: dict) -> list:
    """v0.2.6, enforced: every process's worker argv (from `--model` on, but for `ARGV_POLICY_FLAGS`) is the same across
    the new* arms (one normalised argv per arm and process; the first new arm's is the reference)."""
    seen, p = {}, []
    for arm in NEW_ARMS:
        for x in recs[arm].get("processes") or []:
            a = argv_from_model((x.get("worker") or {}).get("argv"))
            if a is None:
                p.append(f"{arm} p{x.get('process')}: no worker argv recorded (from --model)")
                continue
            # v0.2.7 (Sol 10): the whole argv (the prefix before --model included), per-worktree paths normalised
            seen[(arm, x.get("process"))] = strip_policy_flags(recorded_argv(recs[arm], x))
    if seen:
        (ref_key, ref), *rest = list(seen.items())
        for key, a in rest:
            if a != ref:
                p.append(f"{key[0]} p{key[1]}: worker argv differs from {ref_key[0]} p{ref_key[1]}'s beyond "
                         f"{list(ARGV_POLICY_FLAGS)} (only here {sorted(set(a) - set(ref))[:4]}, only there "
                         f"{sorted(set(ref) - set(a))[:4]})")
    return p


def runtime_report(recs: dict) -> dict:
    """v0.2.5 runtime binding, as recorded by each arm's run: the resolved import paths / revisions and the worker argv
    against its registry-derived expectation (checked at run time); here the cross-arm comparison of the worker argv but
    for the stated keys (`ARGV_POLICY_FLAGS`) -- reported, never a verdict input (records before v0.2.5 carry no
    runtime block)."""
    out = {"per_arm": {}, "argv_differences": []}
    argv = {}
    for arm in ARMS:
        rec = recs[arm]
        out["per_arm"][arm] = rec.get("runtime")
        for x in rec.get("processes") or []:
            a = argv_from_model((x.get("worker") or {}).get("argv"))
            if a is not None:
                argv.setdefault(arm, strip_policy_flags(recorded_argv(rec, x)))
    ref = argv.get("old")
    for arm, a in argv.items():
        if ref is not None and a != ref:
            out["argv_differences"].append({"arm": arm, "vs": "old", "only_here": sorted(set(a) - set(ref))[:6],
                                            "only_old": sorted(set(ref) - set(a))[:6]})
    return out


def compare_tokenizer(a, sdoc: dict) -> tuple[object | None, str | None]:
    """(V's tokenizer for the retained history renderings, None) or (None, why): `--tokenizer-factory` when given, else
    V's tokenizer from the local HF cache at the schedule's recorded revision (offline: the box that ran the arms holds
    it). v0.2.5: a load failure or another revision makes `compare` refuse (rc 2) -- no prompt-only fallback."""
    rev = (sdoc.get("tokenizer") or {}).get("revision")
    fac = getattr(a, "tokenizer_factory", None)
    try:
        if fac:
            tok = s34.load_tokenizer(W.TOKENIZER, fac)
        else:
            from transformers import AutoTokenizer  # noqa: E402  lazy: heavy
            tok = AutoTokenizer.from_pretrained(W.TOKENIZER, local_files_only=True, **({"revision": rev} if rev else {}))
    except Exception as e:  # noqa: BLE001  any load failure: compare refuses, named
        return None, f"V's tokenizer unavailable ({type(e).__name__}: {e})"
    got = s34.snapshot_revision(tok)[0]
    if got != rev:
        return None, f"tokenizer revision {got!r} is not the schedule's {rev!r}"
    return tok, None


def artifacts_report(a, ssha: str, isha: str, psha: str) -> dict:
    """v0.2.5 reproducibility: the schedule, its id sidecar and the proof the verdict judged against (name + sha256), and
    whether the schedule and sidecar sit beside the arm records (one directory: committed together). Reported."""
    sched = Path(a.schedule).resolve()
    rec_dirs = {str(Path(getattr(a, arm)).resolve().parent) for arm in ARMS}
    return {"schedule": {"name": sched.name, "sha256": ssha}, "ids": {"name": ids_path(sched).name, "sha256": isha},
            "proof": {"name": Path(a.proof).name, "sha256": psha},
            "beside_records": len(rec_dirs) == 1 and str(sched.parent) in rec_dirs}


def cmd_compare(a, source_reader=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        sdoc, ssha, ids, isha = load_schedule(a.schedule)
        proof, psha = load_proof(a.proof)
        loaded = {arm: W.load_json_sha(getattr(a, arm)) for arm in ARMS}
        recs = {arm: x[0] for arm, x in loaded.items()}
        tok, why = compare_tokenizer(a, sdoc)
        verdict = compare(recs, sdoc, ssha, ids, isha, proof, psha, tokenizer=tok, tokenizer_note=why,
                          record_shas={arm: x[1] for arm, x in loaded.items()},
                          artifacts=artifacts_report(a, ssha, isha, psha), source_reader=source_reader)
        if verdict["overall"] == "REFUSED":
            raise Refused(verdict["refused"])
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {type(e).__name__}: {e}" if not isinstance(e, Refused) else f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, verdict)
    if verdict["other_instrument"]:
        print(f"NOTE: records of another instrument version: {verdict['other_instrument']}", file=sys.stderr)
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


# v0.2.6: the roster is bound to S35-P2's REGISTERED shape (never self-declared): its committed record
# `benchmark/results/m76/shrink-off-s35/capacity.json` (params + roster_sha256; the S35 instrument's constants)
S35_REGISTERED = {"target_tokens": s34.CAP_TARGET_TOKENS, "tolerance_tokens": s34.CAP_TOLERANCE_TOKENS,
                  "window_chars": s34.CAP_WINDOW_CHARS,
                  "roster_sha256": "c7a03e63c4b1289e04dfaa0d13b934b75c9336a2b03c98ba2b25e0a4b93f3460"}


def cap_rid(phase, chat, turn) -> str:
    return f"capacity/{phase}/{chat}/t{turn}"


def capacity_doc_problems(doc: dict, template_kwargs: dict | None = None) -> list:
    """The frozen roster (v0.2.5: validated by the runner before gating): the layout, each body bound to its sha, the
    media-free proof (every request checked, no media token, its checked count = its frozen count), the session layout
    (every request carries a session header, one per chat, distinct across chats), the template kwargs it was sized with
    (thinking on; with `template_kwargs`, equal to the arm's deployed ones) and the sizes (every chat's turn-1 count within
    [target - tolerance, target], later turns longer)."""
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
    if p:
        return p
    mc = doc.get("media_check") or {}
    checked = mc.get("requests") if isinstance(mc.get("requests"), dict) else {}
    if mc.get("media_free") is not True or set(checked) != set(want):
        p.append("media-free proof missing or not covering every request")
    for r in reqs:
        c = checked.get(r["id"]) or {}
        if c.get("media_tokens") != 0 or c.get("tokens") != r["frozen_prompt_tokens"] \
                or not isinstance(c.get("ids_sha256"), str):
            p.append(f"{r['id']}: its media-free check is not its frozen ids (count {c.get('tokens')!r} / media "
                     f"{c.get('media_tokens')!r})")
    sess = {}
    for r in reqs:
        h = (r.get("headers") or {}).get(s34.SESSION_HEADER)
        if not isinstance(h, str) or not h:
            p.append(f"{r['id']}: no {s34.SESSION_HEADER} session header")
            continue
        sess.setdefault(r["chat"], set()).add(h)
    if any(len(v) != 1 for v in sess.values()):
        p.append(f"session layout: a chat with more than one session {sorted((c, sorted(v)) for c, v in sess.items())}")
    elif len({next(iter(v)) for v in sess.values()}) != len(sess):
        p.append("session layout: two chats share a session")
    tk = doc.get("template_kwargs")
    if not isinstance(tk, dict) or tk.get("enable_thinking") is not True:
        p.append(f"template_kwargs {tk!r} (the roster is sized with the deployed template kwargs, thinking on)")
    elif template_kwargs is not None and tk != template_kwargs:
        p.append(f"the roster was sized with template kwargs {tk}, the arm's deployed ones are {template_kwargs}")
    sz = doc.get("sizes") or {}
    reg = {k: S35_REGISTERED[k] for k in ("target_tokens", "tolerance_tokens", "window_chars")}
    if {k: sz.get(k) for k in reg} != reg:
        # v0.2.6: never self-declared targets: the sizes are S35-P2's registered ones
        p.append(f"sizes {sz!r} are not S35-P2's registered shape {reg} (self-declared targets are refused)")
    if (doc.get("source_s35") or {}).get("roster_sha256") != S35_REGISTERED["roster_sha256"]:
        p.append(f"source_s35.roster_sha256 {(doc.get('source_s35') or {}).get('roster_sha256')!r} is not S35-P2's "
                 f"registered roster {S35_REGISTERED['roster_sha256'][:12]}")
    target, tol = reg["target_tokens"], reg["tolerance_tokens"]        # the registered sizes, whatever the doc says
    for r in reqs:
        if r["chat"] != "warmup" and r["turn"] == 1 and not target - tol <= r["frozen_prompt_tokens"] <= target:
            p.append(f"{r['id']}: {r['frozen_prompt_tokens']} tokens outside the frozen size [{target - tol}, "
                     f"{target}] (a short or oversized chat never certifies the threshold)")
    by = {(r["chat"], r["turn"]): r["frozen_prompt_tokens"] for r in reqs}
    for (chat, turn), n in by.items():
        if turn > 1 and not n > by.get((chat, turn - 1), 0):
            p.append(f"{chat} t{turn}: {n} tokens, not longer than its turn {turn - 1}")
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


def cap_chat_ids(tok, messages: list, template_kwargs: dict | None = None) -> list:
    """V-tokenized ids of a capacity chat. v0.2.5: with `template_kwargs`, rendered as the worker renders it (the deployed
    template kwargs, `templated_ids`); without, S35's template call (`s34.chat_tokens` counts these)."""
    if template_kwargs is not None:
        return templated_ids(tok, messages, None, template_kwargs)
    ids = tok.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=s34.CAP_ENABLE_THINKING)
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    if ids and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    return [int(x) for x in ids]


def cap_size_prompt(tok, window: str, target: int, tol: int, template_kwargs: dict) -> tuple[int, int]:
    """S35's sizing (`s34.size_prompt`: the largest prefix of `window` whose turn-1 messages count <= target tokens,
    refused below target - tol), counted with the deployed rendering (v0.2.5)."""
    def count(n):
        return len(cap_chat_ids(tok, s34.cap_messages(window[:n]), template_kwargs))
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
        raise Refused(f"sized prompt has {c} tokens, outside [{target - tol}, {target}]")
    return lo, c


def _base_entry(a) -> dict:
    """V's committed registry entry at `--base` of the stack repository (the deployed template kwargs' source)."""
    repo = Path(a.repo).resolve()
    base = W.full_sha(repo, getattr(a, "base", None) or "HEAD")
    text = git(["show", f"{base}:{REGISTRY}"], repo)
    import yaml  # lazy
    doc = yaml.safe_load(text)
    return W._v_of(doc, "base")


def media_hits(ids: list, media: dict) -> dict:
    """{config key: count} of the media placeholder token ids found in `ids` (empty: media-free)."""
    out = {}
    for k, v in media.items():
        n = sum(1 for t in ids if t == v)
        if n:
            out[k] = n
    return out


def cmd_freeze_capacity(a, tokenizer=None, v_config=None, entry=None) -> int:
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
        got = {**{k: (s35.get("params") or {}).get(k) for k in ("target_tokens", "tolerance_tokens", "window_chars")},
               "roster_sha256": s35.get("roster_sha256")}
        if got != S35_REGISTERED:
            # v0.2.6: bound to S35-P2's registered shape (sizes and roster), never another roster's self-declared targets
            raise Refused(f"{a.s35}: its sizes / roster {got} are not S35-P2's registered {S35_REGISTERED}")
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
        # v0.2.5: sized and checked as the worker renders the bodies (the deployed template kwargs: the body omits the
        # effort, the worker applies the registry's)
        tkw = served_template_kwargs(entry if entry is not None else _base_entry(a))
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
                n, c1 = cap_size_prompt(tok, text[o: o + window], target, tol, tkw)
                m1 = s34.cap_messages(text[o: o + n])
                hits = media_hits(cap_chat_ids(tok, m1, tkw), media)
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
            ids_ = cap_chat_ids(tok, m, tkw)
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
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_CAPACITY, "model": MODEL, "created": s34.now(), "template_kwargs": tkw,
           "source_s35": {"path": portable(Path(a.s35).resolve()), "sha256": s35_sha, "roster_sha256": s35.get("roster_sha256")},
           "corpus": {k: corpus.get(k) for k in ("commit", "sha256", "chars")},
           "sizes": {"target_tokens": target, "tolerance_tokens": tol, "window_chars": window},
           "windows": windows, "refused_windows": refused,
           "media_check": {"rule": "every chat's V-tokenized ids (chat template with the deployed template kwargs, "
                                   "generation prompt) hold no media placeholder token id of V's config",
                           "config_keys": list(MEDIA_CONFIG_KEYS),
                           "token_ids": media, "config_sha256": cfg_sha,
                           "tokenizer": {"name": s34.V_TOKENIZER, "revision": s34.snapshot_revision(tok)[0]},
                           "requests": checked, "media_free": True},
           "note": "v0.2.4: S35-P2's sizes, structure and session headers with fresh media-free corpus windows (S35's "
                   "committed bodies hold literal media placeholders, served cold outside APC); temperature 0, seed 0 "
                   "(capacity is not an identity measurement); the three-chat run extends the two-chat phase in the same "
                   "worker on new2",
           "requests": reqs, "bodies": bodies}
    bad = capacity_doc_problems(doc, tkw)
    if bad:
        print(f"REFUSED: built capacity roster invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "requests": [r["id"] for r in reqs],
                      "tokens": {r["id"]: r["frozen_prompt_tokens"] for r in reqs}}))
    return EXIT_PASS


def _cap_tok(a):
    return s34.load_tokenizer(s34.V_TOKENIZER, getattr(a, "tokenizer_factory", None))


WINDOW_INT_FIELDS = ("start_active", "start_cache", "end_active", "end_cache", "peak", "cache_limit", "resident_bound")
WINDOW_FIELDS = ("kind", *WINDOW_INT_FIELDS, "fence_failed")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def window_bound(w: dict):
    """The window's total-resident upper bound: the report's `resident_bound`, never below the bound recomputed from the
    window's own fields (max(start total, end total, peak + max(start cache, end cache, cache limit))). None when a field
    (`cache_limit` and `resident_bound` included, v0.2.5) is missing or the fence failed (unreadable)."""
    if not isinstance(w, dict) or w.get("fence_failed") is not False or any(not _is_int(w.get(k)) for k in WINDOW_INT_FIELDS):
        return None
    return max(w["start_active"] + w["start_cache"], w["end_active"] + w["end_cache"],
               w["peak"] + cache_allowance(w), w["resident_bound"])


def cache_allowance(w: dict):
    """The window's allocator-cache allowance: max(start cache, end cache, cache limit); None when a field is missing."""
    if not isinstance(w, dict) or any(not _is_int(w.get(k)) for k in ("start_cache", "end_cache", "cache_limit")):
        return None
    return max(w["start_cache"], w["end_cache"], w["cache_limit"])


def window_set_problems(ws) -> list:
    """v0.2.5: a request's window set runs contiguously from `admission` to `retire` (each window starts where the one
    before it ended: start active / cache == the previous end active / cache) with every field present and the fence
    read (`fence_failed` false). Each problem makes that request's gate cell INCONCLUSIVE."""
    if not isinstance(ws, list) or not ws:
        return ["no windows"]
    p = []
    kinds = [w.get("kind") if isinstance(w, dict) else None for w in ws]
    if kinds[0] != "admission" or kinds[-1] != "retire":
        p.append(f"window set {kinds} does not run from admission to retire")
    for i, w in enumerate(ws):
        if not isinstance(w, dict):
            p.append(f"window {i}: not a record")
            continue
        miss = [k for k in WINDOW_FIELDS if k not in w or w[k] is None]
        miss += [k for k in WINDOW_INT_FIELDS if k not in miss and not _is_int(w[k])]
        if miss:
            p.append(f"window {i} ({w.get('kind')}): fields missing / not integers {miss}")
        if w.get("fence_failed") is not False:
            p.append(f"window {i} ({w.get('kind')}): fence failed (fence_failed {w.get('fence_failed')!r})")
        if i and isinstance(ws[i - 1], dict):
            prev = ws[i - 1]
            if (w.get("start_active"), w.get("start_cache")) != (prev.get("end_active"), prev.get("end_cache")):
                p.append(f"window {i} ({w.get('kind')}) does not start where window {i - 1} ({prev.get('kind')}) ended "
                         f"(start {w.get('start_active')}/{w.get('start_cache')} != end "
                         f"{prev.get('end_active')}/{prev.get('end_cache')}): a gap")
    return p


WINDOW_ORDER = {"admission": 0, "compact": 1, "restore": 1, "prefill": 2, "decode": 3, "retire": 4}   # scope 7


def required_window_problems(r: dict) -> list:
    """v0.2.6, beyond contiguity: the windows the request's own route facts require -- a `prefill` window when its route
    line reports `prefill_tokens > 0`, a `decode` window when it generated (`completion_tokens > 0`), a `restore` window
    when its route restored a parked / interior entry (route `apc`, restored > 0) -- and the window kinds in the scope-7
    order (admission, then compact / restore, then prefill, decode, retire). Each problem makes the cell INCONCLUSIVE."""
    ws = [w for w in ((r.get("apc_memory") or {}).get("windows") or []) if isinstance(w, dict)]
    kinds = [w.get("kind") for w in ws]
    route = r.get("route") or {}
    comp = (r.get("identity") or {}).get("completion_tokens")
    p = []
    pf = route.get("prefill_tokens")
    if _is_int(pf) and pf > 0 and "prefill" not in kinds:
        p.append(f"the route line reports prefill_tokens {pf} > 0 but the memory report has no prefill window")
    if _is_int(comp) and comp > 0 and "decode" not in kinds:
        p.append(f"completion_tokens {comp} > 0 but the memory report has no decode window")
    b = route.get("restored_tokens")
    if route.get("route") == "apc" and _is_int(b) and b > 0 and "restore" not in kinds:
        p.append(f"the route restored {b} tokens from a parked / interior entry (route apc) but the memory report has "
                 f"no restore window")
    bad = window_order_problem(kinds)
    if bad:
        p.append(f"window kinds {kinds} are not in the scope-7 order (admission, compact / restore, prefill, decode, "
                 f"retire; after a compact / restore the interrupted phase may resume): {bad}")
    return p + ordinal_problems(r.get("apc_memory"), bool(r.get(ORDINALS_REQUIRED_KEY)))


def window_order_problem(kinds: list) -> str | None:
    """v0.2.7 (12a): the scope-7 order with the worker's legal resume. Between two windows of phases (admission,
    prefill, decode, retire) the phase never goes back; a compact / restore may interrupt a phase, and after it the
    interrupted phase's window may resume (`admission -> compact -> admission`, `prefill -> compact -> prefill`, ...);
    otherwise the scope-7 order holds (after conversions that interrupted `admission`: prefill, decode or retire; after
    conversions that interrupted a later phase: only that phase resumes). None when legal, else the first offence."""
    if any(k not in WINDOW_ORDER for k in kinds):
        return f"unknown window kind(s) {sorted({str(k) for k in kinds if k not in WINDOW_ORDER})}"
    phase = None                      # the latest phase window (non-conversion)
    after_conv = False                # a conversion window since `phase`
    for i, k in enumerate(kinds):
        if k in CONVERSIONS:
            if phase is None:
                return f"window {i} ({k}) before any admission window"
            if phase == "retire":
                return f"window {i} ({k}) after retire"
            after_conv = True
            continue
        if phase is not None:
            if after_conv and phase != "admission":
                if k != phase:
                    return (f"window {i} ({k}) after a conversion that interrupted {phase}: only {phase} may resume "
                            f"there")
            elif WINDOW_ORDER[k] < WINDOW_ORDER[phase]:
                return f"window {i} ({k}) after {phase}"
        phase, after_conv = k, False
    return None


WINDOW_ORDINAL = "ordinal"            # v0.2.7 (12): a window's ordinal within its request (the fix-round-6 fork)
WINDOW_COUNT = "window_count"         # ... and the request report's window count
ORDINALS_UNAVAILABLE = "unavailable"
ORDINALS_MISSING = "missing"
# Follow-up 9d (F18, fail closed), a REVIEWED constant: the mlx-vlm pins that PREDATE window ordinals (`ordinal` per
# window, `window_count` per report; emitted from 2d30bb42), matched as a prefix of the arm's recorded pin. An arm on
# any other pin -- a later fork commit included, or no recorded pin -- must carry them (absent -> INCONCLUSIVE).
ORDINAL_PREDATING_VLM_PINS = ("4cd6fd40", "b46be0cd", "274a5fe0")
ORDINALS_REQUIRED_KEY = "_ordinals_required"      # judge-side, on COPIES of the rows (never written into a record)


def pin_predates_ordinals(pin) -> bool:
    return isinstance(pin, str) and bool(pin) and any(pin.startswith(p) for p in ORDINAL_PREDATING_VLM_PINS)


def pin_emits_ordinals(pin) -> bool:
    """Every pin but the reviewed predating ones (fail closed)."""
    return not pin_predates_ordinals(pin)


def ordinals_requirement(rec: dict, arm: str) -> dict:
    """Follow-up 9c / 9d (F18): whether `arm`'s cells must carry window ordinals, decided from its RECORDED mlx-vlm pin
    (`arm_vlm_pin`) alone: required unless the pin is one of `ORDINAL_PREDATING_VLM_PINS` (old's 4cd6fd40 is)."""
    pin = arm_vlm_pin(rec)
    return {"pin": pin, "emits": pin_emits_ordinals(pin)}


def with_ordinals_required(rows, required: bool):
    """Shallow copies of `rows` (a list, or {process: {rid: row}}) marked for the ordinal check; unchanged when not
    required."""
    if not required:
        return rows
    if isinstance(rows, list):
        return [dict(r, **{ORDINALS_REQUIRED_KEY: True}) for r in rows]
    return {k: {rid: dict(r, **{ORDINALS_REQUIRED_KEY: True}) for rid, r in v.items()} for k, v in rows.items()}


def ordinals_state(mem, required: bool = False) -> str:
    """`reported` when the memory report carries window ordinals or a window count (any), else `unavailable` (a pin
    that reports none: recorded, v0.2.7) -- or `missing` when the arm's pin emits them (follow-up 9c, F18)."""
    if isinstance(mem, dict):
        ws = [w for w in mem.get("windows") or [] if isinstance(w, dict)]
        if WINDOW_COUNT in mem or any(WINDOW_ORDINAL in w for w in ws):
            return "reported"
    return ORDINALS_MISSING if required else ORDINALS_UNAVAILABLE


def ordinal_problems(mem, required: bool = False) -> list:
    """v0.2.7 (12): where the worker reports window ordinals and a count, a gap, a repeat, a window without its
    ordinal, or a count other than the windows reported makes the cell INCONCLUSIVE (an omitted window cannot hide
    behind equal edge readings). A pin that reports none: no problem here (`ordinals_state` records `unavailable`).
    Follow-up 9c (F18): on an arm whose pin emits them (`required`), a report without them is a problem."""
    state = ordinals_state(mem, required)
    if state == ORDINALS_MISSING:
        return [f"the arm's mlx-vlm pin emits window ordinals (it is none of the predating "
                f"{'/'.join(ORDINAL_PREDATING_VLM_PINS)}) but this report carries no `{WINDOW_ORDINAL}` / "
                f"`{WINDOW_COUNT}`"]
    if state != "reported":
        return []
    ws = [w for w in mem.get("windows") or [] if isinstance(w, dict)]
    ords = [w.get(WINDOW_ORDINAL) for w in ws]
    count = mem.get(WINDOW_COUNT)
    p = []
    if any(not _is_int(o) for o in ords):
        p.append(f"window ordinals {ords}: a window without an integer ordinal")
    else:
        if len(set(ords)) != len(ords):
            p.append(f"window ordinals {ords}: a repeat")
        if ords and (ords[0] not in (0, 1) or any(b != a + 1 for a, b in zip(ords, ords[1:]))):
            p.append(f"window ordinals {ords}: a gap (not consecutive from 0 or 1)")
    if not _is_int(count):
        p.append(f"window count {count!r}: missing (ordinals reported without the request's count)")
    elif count != len(ws) or (ords and all(_is_int(o) for o in ords) and ords[-1] - ords[0] + 1 != count):
        p.append(f"window count {count} != the {len(ws)} windows reported (ordinals {ords}): a window omitted")
    return p


def required_fact_problems(r: dict) -> list:
    """Fix 8b (F16): the facts `required_window_problems` derives its requirements from -- the route line's route, its
    `prefill_tokens` and restored boundary, the response's `completion_tokens` -- each present (route a string, the
    counts integers); a gate cell lacking one cannot show it holds the windows they require (INCONCLUSIVE, never PASS)."""
    route = r.get("route") if isinstance(r.get("route"), dict) else {}
    ident = r.get("identity") if isinstance(r.get("identity"), dict) else {}
    miss = []
    if not isinstance(route.get("route"), str) or not route.get("route"):
        miss.append("route.route")
    miss += [f"route.{k}" for k in ("prefill_tokens", "restored_tokens") if not _is_int(route.get(k))]
    if not _is_int(ident.get("completion_tokens")):
        miss.append("identity.completion_tokens")
    return [f"the required-window rule lacks the fact(s) {miss}: the windows the row requires are unknown"] if miss else []


def completeness_problems(r: dict) -> list:
    """v0.2.7 (Sol 13): the gate's completeness checks of one row's memory report, shared by the gate and the switch
    cost: windows contiguous admission -> retire with every field, the route facts present, the windows they require,
    the scope-7 order with the legal resume, the ordinals / count where reported."""
    mem = r.get("apc_memory")
    if not isinstance(mem, dict) or not isinstance(mem.get("windows"), list) or not mem["windows"]:
        return ["no apc_memory windows"]
    return window_set_problems(mem["windows"]) + required_fact_problems(r) + required_window_problems(r)


def capacity_gate(rows: list, *, limit_bytes: int, calibration_ok: bool, transport: str | None, pids: set,
                  expected_requests: int, frozen: dict | None = None, ordinals_required: bool = False) -> dict:
    """Criterion 4's gate: every window's total-resident upper bound <= the limit, no OOM / transport error, one worker pid;
    VOID without a passing allocator calibration; INCONCLUSIVE on missing / unreadable telemetry. v0.2.5: a request whose
    window set is not contiguous admission -> retire with every field (`window_set_problems`) is INCONCLUSIVE; a FAIL
    still dominates. v0.2.6: so is one missing a window its route facts require or out of the scope-7 order
    (`required_window_problems`); a row whose served `prompt_tokens` differ from its frozen count (`frozen`: {request id:
    frozen_prompt_tokens}, else the row's own `frozen_prompt_tokens`) is not judged at all (INCONCLUSIVE, never FAIL).
    Follow-up 9c / 9d (F18): `ordinals_required` (the arm's recorded mlx-vlm pin is none of the predating pins,
    `ordinals_requirement`)
    makes a report without them INCONCLUSIVE (`missing`), never `unavailable`."""
    fails, inc, peaks, ords = [], [], [], {}
    rows = with_ordinals_required(rows, ordinals_required)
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
        want = (frozen or {}).get(r["id"], r.get("frozen_prompt_tokens"))
        if not _is_int(want) or r.get("prompt_tokens") != want:
            # v0.2.6: not judged by the gate at all (its windows are another workload's): INCONCLUSIVE, recorded
            inc.append(f"{r['id']}: served prompt_tokens {r.get('prompt_tokens')!r} != the frozen count {want!r}: "
                       f"the row is not judged by the gate")
            continue
        # v0.2.7 (12): `unavailable` on a pin that reports none (recorded); 9c: `missing` on a pin that emits them
        ords[r["id"]] = ordinals_state(mem, ordinals_required)
        inc.extend(f"{r['id']}: {x}" for x in completeness_problems(r))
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
            "max_bound_bytes": max(peaks) if peaks else None, "limit_bytes": limit_bytes, "ordinals": ords}


REUSE_LABEL = "non-representative (fresh ≈ 255K prefills, fixed echo)"     # v0.2.7 (C464): I3's reuse numbers
SWITCH_COST_UNAVAILABLE = "unavailable (no window durations)"
SWITCH_COST_NO_REPORT = "unavailable (no or incomplete memory report)"


def window_duration(w: dict):
    """A window's own wall time (L25): its `elapsed_s`, else `end_s - start_s` (monotonic seconds); None when absent."""
    if not isinstance(w, dict):
        return None
    e = w.get("elapsed_s")
    if isinstance(e, (int, float)) and not isinstance(e, bool) and e >= 0:
        return float(e)
    s, t = w.get("start_s"), w.get("end_s")
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (s, t)) and t >= s:
        return float(t - s)
    return None


def switch_cost(ws: list):
    """v0.2.5: the conversion windows' own wall time, summed from the worker's window durations; the string
    `SWITCH_COST_UNAVAILABLE` when any conversion window carries none (never a request-level proxy under this name).
    0.0 when the request ran no conversion window."""
    conv = [w for w in ws if w.get("kind") in CONVERSIONS]
    ds = [window_duration(w) for w in conv]
    if any(d is None for d in ds):
        return SWITCH_COST_UNAVAILABLE
    return round(sum(ds), 6)


def capacity_numbers(doc: dict, rows: list, ordinals_required: bool = False) -> dict:
    """Recorded (C424): per window its active peak, cache allowance and upper bound (separately, v0.2.5) and its duration
    when the worker records one; hot / warm / duplicate bytes; the switch cost (the conversion windows' own wall time,
    `switch_cost`); the request's own times under `request_times` (descriptive, not the switch cost); reuse of every
    returning turn (>= 99 % or inconclusive with its reason)."""
    rows = with_ordinals_required(rows, ordinals_required)          # follow-up 9c (F18): as the gate
    by = {r["id"]: r for r in rows}
    per, reuse = {}, {}
    for r in rows:
        mem = r.get("apc_memory") or {}
        ws = [w for w in mem.get("windows") or [] if isinstance(w, dict)]
        per[r["id"]] = {"windows": [{"kind": w.get("kind"), "active_peak": w.get("peak"),
                                     "cache_allowance": cache_allowance(w), "bound": window_bound(w),
                                     "duration_s": window_duration(w),
                                     "largest_released": w.get("largest_released"),
                                     "largest_allocated": w.get("largest_allocated"), "outcome": w.get("outcome")}
                                    for w in ws],
                        **{k: mem.get(k) for k in ("hot_count", "hot_bytes", "warm_parked_bytes", "warm_interior_bytes",
                                                   "duplicate_bytes", "limit_bytes")},
                        "losses": mem.get("losses"), "route": (r.get("route") or {}).get("route"),
                        "restored_tokens": (r.get("route") or {}).get("restored_tokens"),
                        "conversion_windows": [w.get("kind") for w in ws if w.get("kind") in CONVERSIONS],
                        # v0.2.6: no or an incomplete memory report -> unavailable, never 0; v0.2.7 (Sol 13): complete
                        # by the GATE's checks (contiguity, the facts and the windows they require, order, ordinals)
                        "switch_cost": switch_cost(ws) if mem and not completeness_problems(r)
                        else SWITCH_COST_NO_REPORT,
                        "ordinals": ordinals_state(mem, ordinals_required),
                        "request_times": {"ttft_s": r.get("ttft_s"), "prompt_eval_time_s": r.get("prompt_eval_time_s"),
                                          "wall_s": r.get("wall_s"),
                                          "note": "the request's own times (descriptive); not the switch cost"}}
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
    for v in reuse.values():
        v["label"] = REUSE_LABEL
    return {"per_request": per, "reuse": reuse, "reuse_label": REUSE_LABEL}


SCHEMA_I1_RUN = "m87-s1-i1-run/1"


def calibration_ok(path, runtime: dict | None = None) -> tuple[bool, dict]:
    """The allocator calibration I3's threshold readout rests on (v0.2.5: bound to the tested runtime). OK only when the
    record is the I1 run (`SCHEMA_I1_RUN`, status complete), its calibration re-judges PASS, its calibration MLX version
    equals the arm's (`runtime["mlx"]`, the arm interpreter's), and the mlx-vlm fork it ran (`bindings.fork_sha`) is the
    arm's checked-out mlx-vlm (`runtime["mlx_vlm"]["revision"]`). Returns (ok, the recorded reference: the I1 run's sha
    and script sha, the versions compared, and every reason it is not ok)."""
    ref = {"path": portable(path) if path else None, "sha256": None, "i1_script_sha256": None, "problems": []}
    if not path:
        ref["problems"].append("no --calibration record")
        return False, ref
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spikes"))
    import m87_s1_transient as I1  # stdlib-only at import
    try:
        rec, sha = W.load_json_sha(path)
    except (OSError, ValueError) as e:
        ref["problems"].append(f"calibration record unreadable: {e}")
        return False, ref
    ref["sha256"], ref["i1_script_sha256"] = sha, rec.get("script_sha256")
    p = ref["problems"]
    if rec.get("schema") != SCHEMA_I1_RUN:
        p.append(f"schema {rec.get('schema')!r} is not the I1 run's {SCHEMA_I1_RUN!r}")
    if rec.get("status") != "complete":
        p.append(f"the I1 run's status is {rec.get('status')!r}, not complete")
    cal = rec.get("calibration") if isinstance(rec.get("calibration"), dict) else {}
    v = I1.calibration_verdict(cal or None)
    ref["verdict"] = v["verdict"]
    if v["verdict"] != "PASS":
        p.append(f"the calibration re-judges {v['verdict']}")
    rt = runtime or {}
    got_mlx, fork = cal.get("mlx"), (rec.get("bindings") or {}).get("fork_sha")
    want_mlx, want_vlm = rt.get("mlx"), (rt.get("mlx_vlm") or {}).get("revision")
    ref.update({"mlx": got_mlx, "arm_mlx": want_mlx, "fork_sha": fork, "arm_mlx_vlm": want_vlm})
    if not isinstance(want_mlx, str) or got_mlx != want_mlx:
        p.append(f"the calibration ran on MLX {got_mlx!r}, the tested runtime is MLX {want_mlx!r}")
    if not isinstance(want_vlm, str) or not isinstance(fork, str) or fork != want_vlm:
        p.append(f"the I1 run's mlx-vlm {str(fork)[:12]!r} is not the arm's checked-out mlx-vlm {str(want_vlm)[:12]!r}")
    return not p, ref


def capacity_render_problems(cdoc: dict, tok, cfg: dict, cfg_sha: str, template_kwargs: dict) -> tuple[list, dict]:
    """v0.2.6: before launch, every body of the roster re-rendered with V's tokenizer and the arm's deployed template
    kwargs (`cap_chat_ids`) and re-checked against the roster's media-free proof and counts: the same media token ids
    and config sha as V's config, the same tokenizer revision, each request's ids (count, sha256) its frozen ones, no
    media placeholder. Returns (problems -- any one refuses --, the recorded summary)."""
    mc = cdoc.get("media_check") or {}
    checked = mc.get("requests") if isinstance(mc.get("requests"), dict) else {}
    media = media_token_ids(cfg)
    rev = s34.snapshot_revision(tok)[0]
    p = []
    if not media:
        p.append("V's config names no media placeholder token id: the media-free proof cannot be re-checked")
    if mc.get("token_ids") != media:
        p.append(f"the roster's media token ids {mc.get('token_ids')} are not V's config's {media}")
    if mc.get("config_sha256") != cfg_sha:
        p.append(f"the roster's media proof was made on config {str(mc.get('config_sha256'))[:12]}, V's config is "
                 f"{str(cfg_sha)[:12]}")
    if (mc.get("tokenizer") or {}).get("revision") != rev:
        p.append(f"the roster's media proof used tokenizer revision {(mc.get('tokenizer') or {}).get('revision')!r}, "
                 f"the re-render uses {rev!r}")
    n = 0
    for r in cdoc.get("requests") or []:
        body = (cdoc.get("bodies") or {}).get(r.get("body_sha256")) or {}
        try:
            ids = cap_chat_ids(tok, body.get("messages") or [], template_kwargs)
        except Refused as e:
            p.append(f"{r.get('id')}: re-render failed: {e}")
            continue
        n += 1
        c = checked.get(r.get("id")) or {}
        if len(ids) != r.get("frozen_prompt_tokens") or sha256_bytes(canon(ids)) != c.get("ids_sha256"):
            p.append(f"{r.get('id')}: the re-render ({len(ids)} tokens) is not its frozen ids ({r.get('frozen_prompt_tokens')} "
                     f"tokens, ids {str(c.get('ids_sha256'))[:12]})")
        hits = media_hits(ids, media)
        if hits:
            p.append(f"{r.get('id')}: its re-rendered ids hold media placeholder tokens {hits} (the proof says none)")
    return p, {"requests": n, "ok": not p, "tokenizer": {"name": s34.V_TOKENIZER, "revision": rev},
               "config_sha256": cfg_sha, "template_kwargs": template_kwargs, "problems": p[:20]}


def cmd_capacity(a, live_factory=None, tokenizer=None, v_config=None) -> int:
    try:
        pre = preflight(a, arms=tuple(CAP_PHASES), schedule_needed=False)
        cdoc, csha = W.load_json_sha(a.capacity)
        tkw = served_template_kwargs(pre["entry"])
        bad = capacity_doc_problems(cdoc, tkw)                    # v0.2.5: validated before gating
        if bad:
            raise Refused(f"{a.capacity}: {bad[:5]}")
        # v0.2.6: re-render every body with V's tokenizer and the deployed kwargs; re-check the media proof and counts
        rev = ((cdoc.get("media_check") or {}).get("tokenizer") or {}).get("revision")
        tok = tokenizer if tokenizer is not None else s34.load_tokenizer(
            s34.V_TOKENIZER, getattr(a, "tokenizer_factory", None), revision=rev)
        cfg, cfg_sha = (v_config, sha256_bytes(canon(v_config))) if v_config is not None else _v_config(a)
        bad, rendered = capacity_render_problems(cdoc, tok, cfg, cfg_sha, tkw)
        if bad:
            raise Refused(f"{a.capacity}: the pre-launch re-render differs: {bad[:5]}")
        cal_ok, cal_ref = calibration_ok(a.calibration, pre["runtime_record"])
        live = (live_factory or M87Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                         extra_env=APC_ENV)
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy}")
        bad = power_problems(live.power())
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError, LookupError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    arm, out = pre["arm"], pre["out"]
    phases = CAP_PHASES[arm]
    reqs = [r for r in cdoc["requests"] if r["phase"] in phases]
    rec = {"schema": SCHEMA_CAPACITY_RESULT, "model": MODEL, "arm": arm, "worktree": portable(pre["wt"]),
           "registry_sha256": sha256_file(pre["registry"]), "pins": pre["pins"], "proof_sha256": pre["proof_sha256"],
           "capacity_sha256": csha, "phases": list(phases), "calibration": {"ok": cal_ok, "ref": cal_ref},
           "re_render": rendered,
           # v0.2.7 (Sol 13): the replay input committed beside the record (name, sha256, whether it sits there)
           "artifacts": {"capacity_roster": {"name": Path(a.capacity).name, "sha256": csha,
                                             "beside_record": Path(a.capacity).resolve().parent == out.resolve().parent}},
           "runtime": pre["runtime_record"],
           "instrument_sha256": SCRIPT_SHA256, "apc_env": APC_ENV, "started": s34.now(),
           "power_start": live.power(), "rows": [], "status": "running"}
    # follow-up 9c (F18): ordinals required on this arm by its recorded mlx-vlm pin (recorded with the pin)
    rec["ordinals_required"] = ordinals_requirement(rec, arm)
    watch = s34.Watch(len(reqs), f"m87s1-capacity/{arm}")
    launched = owned = False
    rc, transport, pids, measured = EXIT_PASS, None, set(), 0

    def gate_now(rows, phase_reqs):
        return capacity_gate(rows, limit_bytes=LIMIT_BYTES, calibration_ok=cal_ok, transport=transport, pids=pids,
                             expected_requests=len(phase_reqs),
                             frozen={q["id"]: q["frozen_prompt_tokens"] for q in phase_reqs},
                             ordinals_required=rec["ordinals_required"]["emits"])
    try:
        launched = True
        own = launch_and_own(pre, live, rec, a.ready_timeout)
        owned = True
        if not live.router_ready(a.ready_timeout):
            raise Abort(f"router /health not 200 within {a.ready_timeout} s")
        renv = own["owner"].get("env") or {}
        info, wlog = load_process(live, pre["entry"], arm, [], getattr(a, "worker_log", None), renv,
                                  pre["runtime"]["argv"], pre["wt"], pre["runtime"].get("python"))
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
                except MeasuredTransport as e:
                    # v0.2.7: only the measured request's own transport failure reaches the gate; follow-up 9b (C465):
                    # and only with evidence the worker failed (pid gone / OOM line / router reports it dead)
                    rec["transport_fault"] = e.record(request=r["id"])
                    watch.errors += 1
                    if not e.evidence:
                        raise InstrumentFault("measured request without evidence of a worker failure",
                                              f"{r['id']}: {e} (worker pid alive or unreadable, no OOM / Metal "
                                              "allocation line in its log bracket, the router not reporting it dead)")
                    transport = f"{r['id']}: {e} (evidence: {'; '.join(e.evidence)})"
                    break
                measured += 1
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
        # v0.2.6: every verdict-producing path, a transport fault included, runs the exit M50 (and the pin check below)
        rec["router_exit"] = scrub(live.m50(own["entry"]))
        rec["status"] = "complete"
    except InstrumentFault as e:
        # v0.2.7 (Sol "Additional"): a setup / observation fault is the harness's: no verdict, the item is rerun
        rec["status"], rec["abort"] = "aborted", f"{e}"
        rec["fault"] = {"kind": e.kind, "measured_requests": measured, "rerun": True}
        rc = EXIT_FAULT
    except Abort as e:
        rec["status"], rec["abort"] = "aborted", f"Abort: {e}"
        rc = EXIT_ABORT
    except Transport as e:
        # v0.2.7: a transport failure outside a measured request (launch, load, the case reset, an idle wait, the exit
        # M50) is a setup / observation fault -- never the candidate's FAIL
        kind = "setup" if measured == 0 else "setup / observation (outside a measured request)"
        rec["status"], rec["abort"] = "aborted", f"{kind} fault: transport outside a measured request: {e}"
        rec["fault"] = {"kind": kind, "measured_requests": measured, "rerun": True}
        rc = EXIT_FAULT
    except Exception as e:  # noqa: BLE001
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    finally:
        watch.stop.set()
        rc = finish_stop(live, rec, launched, owned, rc, (EXIT_PASS,))
    if rc == EXIT_PASS:
        try:
            pins_after = s34.arm_pins(pre["wt"])
        except Refused as e:
            pins_after = {"error": str(e)}
        if pins_after != pre["pins"]:        # as I2: the tested runtime must be the arm's for the whole run
            rec["status"], rec["abort"] = "aborted", f"arm worktree changed during the run: {str(pins_after)[:200]}"
            rc = EXIT_ABORT
    if rc == EXIT_PASS:
        rec["gate"] = gate_now(rec["rows"], reqs)
        rec["recorded"] = capacity_numbers({"requests": reqs}, rec["rows"], rec["ordinals_required"]["emits"])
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
    row.pop("expected_prefix_sha256", None)
    row["frozen_prompt_tokens"] = req["frozen_prompt_tokens"]      # v0.2.5: served prompt_tokens are gated against it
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
            p.add_argument("--tokenizer-factory", default=None,
                           help="v0.2.6: V's tokenizer for the pre-launch re-render (default: the HF cache, at the "
                                "roster's recorded revision; may take minutes on CPU)")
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
