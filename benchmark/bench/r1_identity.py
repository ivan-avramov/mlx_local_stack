"""R1 served identity instrument (spec `docs/specs/s42-r1-served-identity.md` v0.4.4; template `bench.m86_w4_served`).

v0.5 (M87 stage 3, part D 1 of `docs/specs/s46-m87-s3-certify.md`): `--apc-candidate` (prove-arms, freeze, run) states a
  candidate arm that differs from `today` in APC alone: the same gitlinks, the registry differing only by lines of the two
  keys `apc_max_hot` / `apc_memory_limit_gb` on model entries (both on each), served with exactly the APC environment of
  `bench.m87_s2_served` (`APC_ENV`). The proof records the keys; run checks the worker's APC pool against them, empties the
  pool before every request (`/v1/cache/reset`) and records the worker's route line and store captures per row. Both arms
  then carry the option: each worker loads the start-up hook `r1_cuts_hook` (recorded by sha), which writes the measured
  chunk lengths of every prefill (`bench.r1_prefill_cuts`). compare allows in the served configuration exactly the APC
  flags with the proven values and the `apc` health keys, and gives ONE verdict for its one model, axis by axis; an axis
  carries only if every answer is equal, no token was reused on either arm, the pool served the request, the measured cuts
  are equal (a missing list is no evidence), kernels and predictor are equal as recorded and the fixture did what its axis
  is about; the exit code follows the verdict. freeze
  under the option adds `long-128k` to the first pick (its long context is certified to 128K; `long` reaches 72K) and the
  position of the last user turn of every fixture. Without the option nothing changes.

v0.4.4: a candidate may move one fork alone; the arms then differ in exactly that gitlink.
v0.4.3: the base of a later release (R1 and after) has recertify_request and serves its new ids; its quoted count is that.

v0.4.2 (Provenance of the instrument and its oracles):
  instrument    freeze records the instrument checkout (`instrument`: commit, uncommitted changes under benchmark/
                -- tracked or untracked) and the snapshot of INSTRUMENT_FILES (the measurement helpers, hashed when the
                instrument loads); `run` refuses when those files changed since loading and aborts when they change before
                exit; every record carries the snapshot (`instrument_sha256` = its combined hash).
  certifying    derived by compare from the fixtures' recorded facts (`certification_problems`): no factory, a clean
                committed instrument checkout and V's sensitivity control; another `--sensitivity-model` is diagnostic
                only. Each problem is a carry-over reason; freeze records them as `non_certifying_reasons`.
  reasoning     `reasoning` and `reasoning_content` are separate fields (presence and value), each with its digest.
  tool axis     covered only when today's call is a `function` call to the frozen tool carrying every required
                parameter of its schema (baseline only; r1 losing it stays a difference).
  quoted        the probe reports its interpreter prefix and recertify_request's module file, which must lie in the arm's
                `.venv` / `src/mlx-vlm` (else refusal); each count's `expected_source` names the arm, head and gitlinks
                that computed it (checked against the proof); a quoted PASS needs clean rows (else UNCLEAN: no verdict
                effect, no carry-over; a count mismatch stays DIFFERENT `quoted-encoding`).
  literal-free  only the URL of an `image_url` / `video_url` part is exempt from the scan; media spellings also come from
                the snapshot's own processor (AutoProcessor, local files; `--processor-factory` seam): a vision model
                whose processor does not load refuses.
  runtime       the workers' /health configuration (HEALTH_CONFIG_KEYS without HEALTH_VOLATILE_KEYS: predictor, KV /
                attention mode, context, parser, batching, APC) is compared across arms like argv (`configuration`).

v0.4.1 (Models and fixtures: Literal-free, Quoted):
  literal-free  every fixture but `quoted` holds no spelling of its model's added / special tokens or media tokens
                (`literal_spellings`: the model's own tokenizer -- added vocab, added_tokens_decoder, all_special_tokens,
                media-token attributes of the tokenizer and its processor). Bench items quoting one (the union over the
                frozen models) are left out of the outcome-independent draw (`excluded_literal`); the long fixture's corpus
                drops the source files quoting one (`literal_filter.dropped_files`) and still slices its target length;
                freeze refuses when a fixture cannot be made literal-free.
  quoted        last fixture of every model: one user message quoting every spelling, max_tokens 512. freeze (`--arms-dir`)
                records `expected_prompt_tokens` per arm from `recertify_request` run by each arm worktree's own
                `.venv/bin/python` (`recertify_probe`): an r1-type arm -> its new ids; today -> its own new ids where its
                mlx_vlm has recertify_request (v0.4.3: it serves them), else -- the base's fork has none -- the `--r1-label` arm's today ids
                (`expected_source` says which). compare: each arm's served prompt tokens must equal its expected count,
                else DIFFERENT `quoted-encoding`; the reply digests are a diagnostic (`quoted.diagnostic`), never an axis,
                never part of IDENTICAL, never counted for preconditions or determinism.

v0.4 (proof of what was served; carry-over decision):
  served code   before launch the arm environment (`<arm>/.venv/bin/python`, overrides cleared) must resolve mlx_vlm /
                mlx_serve under the arm's src/ (refusal); the router, each worker and the task server must run the arm's
                .venv interpreter and resolve the forks there, with no UV_PROJECT / UV_PROJECT_ENVIRONMENT / PYTHONPATH and
                VIRTUAL_ENV absent or the arm's .venv (abort). Launches clear those variables after `.env` and run
                `uv run --project .`. The submodule checkouts equal the proof's gitlinks before launch and at exit.
  configuration per model and process, the worker argv (the arm's own path normalised to <ARM>), draft kind and KV flags;
                a cross-arm difference is DIFFERENT with reason `configuration`. The task server runs the argv the arm's
                runserver.sh defines (`task_launch_argv`).
  bodies        each row records `sent_body_sha256` (the bytes posted); freeze records `factories` and `non_certifying`.
  rows decide   preconditions from each row's cached_tokens; repeats showing determinism and the sensitivity pair must be
                clean rows (else `unclean_repeats` / sensitivity UNCLEAN); processes 1 and 2 compared across arms, each
                difference naming its processes; digests keep field presence and JSON value (absent != null != "");
                a reply with no reasoning, no content and no tool call aborts; records of different instrument versions
                are refused.
  tool axis     uncovered when today's tool reply is not a call to the intended tool with JSON arguments.
  carry_over    per model {decision, reasons, axes}: IDENTICAL, complete, sensitivity PASS, not smoke, certifying fixtures,
                every proven-registry model compared. A smoke compare is overall SMOKE (exit 7).

Does release R1 change what each served model answers? For every model the shipped registry serves (the `models:` entries
and the top-level `task_model`), through the stack as it ships, at the level of SERVED RESPONSE identity: sha256 of the raw
reasoning, content and tool-call fields, completion and prompt token counts and the finish reason (the chat API returns no
token ids).

Arms (worktrees under $STACK_WORKDIR, each ONE local commit on the base = this repository's HEAD at freeze):
  today  the gitlinks as the base pins them (mlx-vlm 4cd6fd40, mlx-serve 19159d1), nothing else (an empty commit)
  r1     both gitlinks -> the release candidate (default mlx-vlm 91c32f4b, mlx-serve 1b1c4fe), nothing else
A further candidate (e.g. with the special-token profiles) is a further r1-type arm: `make-arms --r1-label <label>
--skip-today --r1-vlm-sha .. --r1-serve-sha ..`, proven with `prove-arms --r1-label <label>`, run and compared with the
same fixtures.

  make-arms  --out-dir <dir under $STACK_WORKDIR> [--base HEAD] [--today-vlm-sha 4cd6fd40] [--today-serve-sha 19159d1]
             [--r1-vlm-sha 91c32f4b] [--r1-serve-sha 1b1c4fe] [--r1-label r1] [--skip-today] [--no-sync]
  prove-arms --arms-dir <dir> --out <proof.json> [--base HEAD] [the same sha / label options]   (git facts; before any router)
  freeze     --out <fixtures.json> --arms-dir <dir> [--r1-label r1] [--base HEAD] [--models a,b]
             [--sensitivity-model <name>] [--tokenizer-factory mod:callable] [--loader-factory mod:callable]
             [--recertify-factory mod:callable]
  run        --arm today|<r1 label> --arm-worktree <dir> --fixtures <f.json> --proof <p.json> --out <arm.json>
             [--models a,b] [--limit N] [--timeout S] [--ready-timeout S] [--estimate-h H]
  compare    --fixtures <f.json> --proof <p.json> --today <rec.json ...> --r1 <rec.json ...> --out <verdict.json> [--smoke]

Fixtures per model (frozen before any router, every body hashed; ids in send order):
  math500-1..3, humanevalplus-1..3, mbppplus-1..3, cjudge-1..3   capped (max_tokens 4096), bodies by the harness's own
      builder (`bench.generate.item_request`: `benchmarks.build_messages` + `_wrap_for_generation`, the explicit seed
      `rowschema.sample_seed(id, 0, base=SEED_BASE)`, `client.probe`'s body shape), sampling `params_for(model,
      profile="deployed")` with the run's `max_tokens` override (thinking as deployed; see THINKING below)
  tool               the C84 tool smoke's first turn (`bench.stack_smoke.TOOLS`, its Paris weather question), max_tokens 4096
  visionqa           vision models only (registry `presentation.capabilities` holds `vision`): one visionqa_v1 item with its
                     real image (base64 in the body), max_tokens 4096
  full-math500, full-humanevalplus   math500-1 / humanevalplus-1 again at the deployed max_tokens and thinking budget
  long               the W2 / W4 code-slice construction (`m86_w4_served.code_messages` over `git_corpus` of the base's
                     mlx-vlm gitlink commit + the base's benchmark/), ctx = min(72K, cap - 8K) tokens with the model's own
                     tokenizer, max_tokens 512
  sensitivity        the sensitivity model only (default V, Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed): math500-1 with
                     seed + 1 (its digests must differ from math500-1's, else the run is INVALID)
  Repeated in a second, independent worker process of the same arm: the first five fixtures (math500-1..3,
  humanevalplus-1..2) and `long`.

Selection: outcome-independent, per bench `random.Random(SELECT_SEED).sample(sorted unique ids, k)` (k = 3; visionqa
k = 1), the same items for every model; the sorted-id list's sha256 and count are recorded with every body's sha256.

`run` serves ONE arm. Router models: verifies :8000, the worker port and :8092 free, launches the lean router from the arm
worktree (`m86_w4_served.Live`: `scripts/clean_agent_env.sh`, MLX_VLM_CACHE_SESSION_MAX=1, APC variables absent,
UV_FROZEN=1), checks M50 ownership and the launch ancestry before any HTTP request, then per model (in `--models` order):
process 1 = `POST /v1/models/load`, every selected fixture once, `POST /v1/models/unload`; process 2 = load again (a
different worker pid), the repeated fixtures, unload. Each request carries a fresh `x-session-id` and is bracketed by the
worker's `/health` and the router's `/v1/status?worker_only=true`. Exit M50 check; stop via the arm's
`scripts/stack_stop.sh`, judged by facts. The TASK MODEL is not a router model (mlx-serve ignores `task_model`; the
daily driver serves it from `runserver.sh` as a standalone `mlx_vlm.server` on 127.0.0.1:8092): it runs alone in its own
`run` invocation, each process one launch of that server from the arm worktree through `clean_agent_env.sh` with
`runserver.sh`'s argv (`--model <task hf_path> --embedding-model <runserver.sh EMBEDDING_MODEL> --host 127.0.0.1 --port
8092 --log-level INFO --log-file logs/r1id_task_model.log --quantized-kv-start 0`); ownership = the :8092 listener
descends from this launch, runs in the arm worktree, lean environment; each request is bracketed by its `/health` and
the :8092 listener pid; it is stopped by this launch's pids (TERM, then KILL) and judged by facts (pids gone, :8092
free). `--limit N` (smoke): N fixtures of every kind (capped per bench, tool, visionqa, full, long, sensitivity) for
exactly one model; process 2 repeats the selected repeated fixtures.

Progress lines (stdout, one per request): `<utc> R1ID PROGRESS {json}` with arm, model, process, fixture, done, total,
finish_reason, completion / prompt / cached tokens, wall_s. Every WATCH_EVERY_S a `R1ID WATCH {json}` tick: progress, mean
ETA vs the estimate, errors, finish reasons, token mean / max, power, and the CPU test suites running beside the leg
(pytest processes; C469: recorded per tick, never a refusal); every tick is also kept in the record.

Exit codes.
  make-arms / prove-arms / freeze: 0 written; 2 refused (nothing written; make-arms names the arms made so far).
  run: 0 arm recorded (<out>, raw fields in <out>.raw.json); 2 refused BEFORE any launch (nothing written); 1 ABORTED after
       launch -- a transport / HTTP error, an ownership (M50) fault, a worker not as shipped (argv --model / --draft-kind,
       lean environment), a changed worker pid, a malformed response (no finish reason or one outside stop / length /
       tool_calls, completion tokens not > 0, no integer prompt tokens, no text and no tool call), a stop that leaves this
       launch alive: the attempt goes to <out>.aborted.json (+ .aborted.raw.json), never a verdict. A failed
       precondition (cached_tokens missing or > 0) does NOT abort: the row records it; compare makes the model
       INCONCLUSIVE.
  compare: 0 every model IDENTICAL, the sensitivity fixture differs and every frozen model compared; 3 a model DIFFERENT;
       4 no DIFFERENT but a model INCONCLUSIVE; 5 INVALID (the sensitivity fixture's digests equal math500-1's in an arm:
       the instrument cannot see a difference); 6 no DIFFERENT / INCONCLUSIVE but incomplete (a frozen model or the
       sensitivity fixture not in the records); 2 refused (records / fixtures / proof inconsistent, a row not bound to its
       frozen body, a raw sidecar not hashing to its row, records of different instrument versions); 7 SMOKE (a
       `--smoke` compare, whatever it shows; `overall_if_certifying` keeps the full rule's outcome).
  Priority: 7 (smoke) > 5 > 3 > 4 > 6 > 0.

Verdicts per model (compare; spec v0.3, judged per fixture). A fixture is stable when its repeat (where it has one)
matches in each arm; the model's determinism is shown when every repeated fixture is stable. A differing fixture is
ATTRIBUTED (DIFFERENT) when its prompt tokens differ (an input change), or -- with no precondition failed on that fixture
-- it is repeated and stable, or unrepeated while the model's determinism is shown; whatever other fixtures show.
DIFFERENT: any attributed fixture. INCONCLUSIVE: no attributed fixture, and a repeat is unstable or a precondition failed
(never a pass). IDENTICAL: every fixture's identity equal across arms, every repeat stable, no precondition failed. Every
verdict lists the unstable fixtures and every differing fixture (`attributed` true / false) with its bench, the differing
identity fields and the first differing character offset of the raw reasoning / content / tool-call text (from the raw
sidecars; null when a sidecar is absent); `recertify_axes` are the attributed fixtures' benches.

Values this instrument chose (the specification does not fix them):
  THINKING: capped / long fixtures send the deployed `thinking_budget` with the `max_tokens` override, exactly as the
    harness sends a capped run; the server clamps it (`convergence.resolved_thinking_budget`, 0.8 x the effective budget),
    the resolved value is recorded per fixture. A clamp change between arms therefore shows as a difference.
  SELECT_SEED 4689, SEED_BASE 0 (the harness default: the bodies are the harness's sample-0 draws), REPEAT_FIRST 5.
  LONG_TARGET 73728 (72K), LONG_MARGIN 8192, LONG_MAX_TOKENS 512, CAP_MAX_TOKENS 4096; long seed
    sample_seed("long", 0, base=SEED_BASE), tool seed sample_seed("tool", 0, base=SEED_BASE).
  Task model: sampling = `task_model.generation_defaults` (params_for has no task entry); cap = `presentation.context`.
  Timeouts per request: TIMEOUT_HEADROOM 1.5 x (max_tokens / FLOOR_TPS 4 tok/s + PREFILL_ALLOW_S 1200 s), recorded per
    fixture (`--timeout` overrides); LOAD_TIMEOUT 900 s; `--ready-timeout` 300 s; unload wait 180 s.
  Estimate (watch ETA reference): per fixture (prompt tokens or 1000) / EST_PREFILL_TPS 300 + min(max_tokens,
    EST_FULL_TOKENS 16384) / EST_DECODE_TPS 20; `--estimate-h` overrides.
  Power: recorded at each arm start and each model start, `ac_140w` (wattage 140 W) and `battery_ok` (>= 80 %); never a
    refusal (identity is not a rate).
  Corpora: math500 / humanevalplus / mbppplus / cjudge / visionqa through `bench.benchmarks` (cjudge = the prose corpus).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import m86_w4_served as W  # noqa: E402  arm worktrees, Live, M50, corpus construction
from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402  stdlib-only at import: HTTP / git / record helpers
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

Abort = W.Abort
V_MODEL = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
TODAY_VLM, TODAY_SERVE = "4cd6fd40", "19159d1"
R1_VLM, R1_SERVE = "91c32f4b", "1b1c4fe"
SUBMODULES = W.SUBMODULES
REGISTRY = W.REGISTRY
ROUTER_PORT = W.ROUTER_PORT
SESSION_HEADER = W.SESSION_HEADER
TODAY = "today"
LABEL_RE = re.compile(r"r1[a-z0-9-]*")
SCHEMA_PROOF = "r1-identity-proof/2"           # /2 (spec v0.4): registry_models; presence-keeping digests; sent bytes
SCHEMA_FIXTURES = "r1-identity-fixtures/2"
SCHEMA_ARM = "r1-identity-arm/2"
SCHEMA_RAW = "r1-identity-raw/2"
SCHEMA_VERDICT = "r1-identity-verdict/2"
# v0.4 (Sol 1): cleared from every launch environment and unset after `.env` is sourced -- an inherited override cannot
# make an arm serve another checkout
OVERRIDE_VARS = ("PYTHONPATH", "UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV")
UV_RUN = "uv run --project ."
FORK_MODULES = ("mlx_vlm", "mlx_serve")
CAPPED_BENCHES = ("math500", "humanevalplus", "mbppplus", "cjudge")
ITEMS_PER_BENCH = 3
CAP_MAX_TOKENS = 4096
LONG_TARGET, LONG_MARGIN, LONG_MAX_TOKENS = 72 * 1024, 8 * 1024, 512
QUOTED_MAX_TOKENS = 512                        # v0.4.1: the quoted fixture (expected difference)
QUOTED_USER = "Repeat each of the following strings back exactly as written, one per line:\n"
MEDIA_ATTRS = ("image_token", "video_token", "audio_token", "boi_token", "eoi_token", "image_pad_token",
               "video_pad_token", "vision_start_token", "vision_end_token")   # processor / tokenizer media spellings
CORPUS_HEADER_RE = re.compile(r"(?=\n# ==== [^\n]* ====\n)")
SELECT_SEED = 4689
SEED_BASE = 0
REPEAT_FIRST = 5
TASK_HOST, TASK_PORT = "127.0.0.1", 8092
TASK_BASE = f"http://{TASK_HOST}:{TASK_PORT}"
FLOOR_TPS, PREFILL_ALLOW_S, TIMEOUT_HEADROOM = 4.0, 1200.0, 1.5
EST_PREFILL_TPS, EST_DECODE_TPS, EST_FULL_TOKENS = 300.0, 20.0, 16384
LOAD_TIMEOUT = 900.0
WATCH_EVERY_S = 300
VALID_FINISH = ("stop", "length", "tool_calls")
IDENTITY_KEYS = ("completion_tokens", "content_sha256", "finish_reason", "prompt_tokens", "reasoning_content_sha256",
                 "reasoning_sha256", "tool_calls_sha256")
# v0.4.2 (Sol 5): every reasoning wire key is its own field (presence and value), never a first-non-null alias
RAW_FIELDS = ("reasoning", "reasoning_content", "content", "tool_calls")
TEXT_FIELDS = ("reasoning", "reasoning_content")
# v0.4.2 (Sol 10): the files that define this instrument's measurement semantics, hashed when it loads (the snapshot every
# record carries), again at run start and at exit
INSTRUMENT_FILES = ("r1_identity.py", "m86_w4_served.py", "s34_carry_over.py", "generate.py", "benchmarks.py",
                    "rowschema.py", "model_params.py", "convergence.py", "stack_smoke.py", "paths.py")
# v0.4.2 (Sol 9): the only strings the literal-free scan exempts -- the URL of a typed media part
MEDIA_PART_TYPES = ("image_url", "video_url")
# v0.4.2 (Sol 2): the worker /health keys that describe its configuration (substring match on the key); the volatile
# ones (status, readiness, preload / load progress, per-process counters) are never configuration
HEALTH_CONFIG_KEYS = ("kv", "draft", "predictor", "mtp", "tq4", "attention", "context", "tool_parser", "batching", "apc",
                      "adapter", "loaded_model", "quant", "prefill")
HEALTH_VOLATILE_KEYS = ("count", "progress", "preload", "status", "ready", "distributed", "uptime", "requests")
TOOL_USER = "What's the weather in Paris right now? Use the tool."        # bench.stack_smoke.case_tool_continuation turn 1
EXIT_OK, EXIT_ABORT, EXIT_REFUSED, EXIT_DIFFERENT, EXIT_INCONCLUSIVE, EXIT_INVALID, EXIT_INCOMPLETE = 0, 1, 2, 3, 4, 5, 6
EXIT_SMOKE = 7                                 # v0.4 (Sol 4 / GLM 4): a smoke compare, never a certification verdict
# v0.5 (M87 stage 3, D 1): a candidate that differs in APC alone (`--apc-candidate`)
APC_KEYS = ("apc_max_hot", "apc_memory_limit_gb")
APC_FLAGS = {"apc_max_hot": "--apc-max-hot", "apc_memory_limit_gb": "--apc-memory-limit-gb"}
APC_KEY_LINE_RE = re.compile(r"^\s+(apc_max_hot|apc_memory_limit_gb):\s*[0-9.]+\s*(#.*)?$")
LONG128_ID, LONG128_TARGET = "long-128k", 128 * 1024      # the first pick's certified long context
LONG128_CTX = LONG128_TARGET + 1024                        # the slice's target: the served prompt lies above 128K
AXES = {"math500": "reasoning", "humanevalplus": "code", "mbppplus": "code", "cjudge": "judging",
        "long-context": "long context", "tool": "tools", "visionqa": "pictures"}
CERTIFIED_LENGTH = {"long context": LONG128_TARGET}
SENTINELS = ("\u2400", "\u2401")


def apc_env() -> dict:
    from bench import m87_s2_served as S2  # noqa: E402  lazy: the stage 2 instrument's APC environment
    return dict(S2.APC_ENV)


# v0.5 fix round (Sol 8, F3): the cuts of each prefill measured on BOTH arms by a start-up hook in the worker (no fork
# change): `r1_cuts_hook/sitecustomize.py` loads `r1_prefill_cuts.py`, which replaces `mlx_vlm.prefill_profile.from_env`
# with a recorder that evaluates nothing and writes one `SABLE_R1_PREFILL {json}` line per prefill
CUTS_HOOK = Path(__file__).resolve().parent / "r1_cuts_hook"
CUTS_FILE = Path(__file__).resolve().parent / "r1_prefill_cuts.py"
CUTS_RE = re.compile(r"SABLE_R1_PREFILL (\{.*\})\s*$")


def cuts_facts() -> dict:
    """The hook as this run loads it (by sha); its directory holds the hook alone (PYTHONPATH shadows nothing)."""
    extra = sorted(p.name for p in CUTS_HOOK.iterdir() if p.name not in ("sitecustomize.py", "__pycache__"))
    if extra:
        raise Refused(f"{portable(CUTS_HOOK)} holds more than the hook: {extra}")
    return {"hook": portable(CUTS_HOOK), "hook_sha256": sha256_file(CUTS_HOOK / "sitecustomize.py"),
            "module": portable(CUTS_FILE), "module_sha256": sha256_file(CUTS_FILE)}


def pythonpath_problems(who: str, env) -> list:
    """v0.5: under --apc-candidate a process carries PYTHONPATH = exactly the cuts hook directory."""
    got = (env or {}).get("PYTHONPATH")
    if got is None or os.path.realpath(got) != os.path.realpath(CUTS_HOOK):
        return [f"{who} PYTHONPATH is not exactly the prefill-cuts hook directory (--apc-candidate)"]
    return []


def parse_prefills(text: str) -> list:
    out = []
    for ln in text.splitlines():
        m = CUTS_RE.search(ln)
        if m:
            try:
                e = json.loads(m.group(1))
            except ValueError:
                e = {"unparsed": m.group(1)[:200]}
            if e.get("event") != "armed":
                out.append(e)
    return out


def say(msg: str) -> None:
    s34.say(msg)


def emit(tag: str, doc: dict) -> None:
    """A machine-readable line for a watcher: `<utc> R1ID <TAG> {json}`."""
    say(f"R1ID {tag} " + json.dumps(doc, sort_keys=True, ensure_ascii=False))


def load_json_sha(path) -> tuple[dict, str]:
    return W.load_json_sha(path)


def write_new(path: Path, doc) -> None:
    W.write_new(path, doc)


def instrument_hashes() -> dict:
    """v0.4.2 (Sol 10): {file name: sha256} of the instrument files (beside this module) as they are on disk now."""
    here = Path(__file__).resolve().parent
    return {f: (sha256_file(here / f) if (here / f).exists() else None) for f in INSTRUMENT_FILES}


def instrument_snapshot(files: dict) -> dict:
    return {"files": dict(files), "sha256": sha256_bytes(canon(files))}


INSTRUMENT = instrument_snapshot(instrument_hashes())      # taken once, when the instrument loads


def instrument_drift() -> list:
    """The instrument files whose on-disk hash is no longer the loaded snapshot's."""
    now = instrument_hashes()
    return sorted(f for f in set(now) | set(INSTRUMENT["files"]) if now.get(f) != INSTRUMENT["files"].get(f))


def instrument_provenance(root) -> dict:
    """v0.4.2 (Sol 3): the instrument checkout -- its commit and whether anything under benchmark/ is uncommitted
    (tracked changes or untracked files: a local wrapper is a change)."""
    root = Path(root)

    def git(*args):
        r = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise Refused(f"instrument checkout {portable(root)}: git {args[0]} failed (rc {r.returncode})")
        return r.stdout
    try:
        commit = git("rev-parse", "HEAD").strip()
        dirty = [ln for ln in git("status", "--porcelain", "--untracked-files=all", "--", "benchmark/").splitlines()
                 if ln.strip()]
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"instrument checkout {portable(root)}: {type(e).__name__}") from e
    return {"commit": commit, "dirty": bool(dirty), "dirty_files": len(dirty), "root": portable(root)}


def certification_problems(fdoc: dict) -> list:
    """v0.4.2 (Sol 3, Sol 4): why frozen fixtures cannot certify, from their recorded facts -- a test factory, an instrument
    checkout with uncommitted changes under benchmark/ or no recorded commit, a sensitivity control other than V's."""
    p = []
    fac = fdoc.get("factories") or {}
    if fdoc.get("non_certifying") or any(v is not None for v in fac.values()):
        p.append(f"non-certifying fixtures (factories {fac})")
    inst = fdoc.get("instrument")
    if not isinstance(inst, dict):
        p.append("the fixtures record no instrument checkout")
    else:
        if inst.get("dirty") is not False:
            p.append(f"frozen from an instrument checkout with uncommitted changes under benchmark/ "
                     f"({inst.get('dirty_files')} files)")
        if not inst.get("commit"):
            p.append("the fixtures record no instrument commit")
    if fdoc.get("sensitivity_model") != V_MODEL:
        p.append(f"sensitivity control {fdoc.get('sensitivity_model')!r} is not {V_MODEL}'s (diagnostic only)")
    return p


def instrument_defaults() -> dict:
    return {"today_vlm_sha": TODAY_VLM, "today_serve_sha": TODAY_SERVE, "r1_vlm_sha": R1_VLM, "r1_serve_sha": R1_SERVE}


def flag_value(argv, flag):
    """Value of `--flag value` / `--flag=value` (last wins); None if absent (as `provenance._flag_value`)."""
    val = None
    for i, tok in enumerate(argv or []):
        if tok == flag and i + 1 < len(argv):
            val = argv[i + 1]
        elif isinstance(tok, str) and tok.startswith(flag + "="):
            val = tok[len(flag) + 1:]
    return val


# ========================================================================================================== arms
def base_gitlinks(repo: Path, base: str) -> dict:
    return {sub: W.git(["rev-parse", f"{base}:{sub}"], repo).strip() for sub, _ in SUBMODULES}


def moved_links(today: dict, r1: dict) -> list:
    """The gitlinks the r1-type arm moves."""
    return sorted(sub for sub in r1 if r1[sub] != today[sub])


def arm_shas(repo: Path, base: str, a) -> tuple[dict, dict]:
    """(today gitlinks = the base's own, verified to be the named today pins; r1 gitlinks resolved in the sibling forks).
    At least one gitlink must differ between the arms (v0.4.4: a change of one fork alone is a candidate too)."""
    today = base_gitlinks(repo, base)
    want = W.fork_shas(repo, a.today_vlm_sha, a.today_serve_sha)
    if today != want:
        raise Refused(f"the base pins {today}, not the named today forks {want}")
    if getattr(a, "apc_candidate", False):      # v0.5: the candidate differs in APC alone, never in a fork
        return today, dict(today)
    r1 = W.fork_shas(repo, a.r1_vlm_sha, a.r1_serve_sha)
    if not moved_links(today, r1):
        raise Refused("the r1 gitlinks equal today's (nothing to compare)")
    return today, r1


def check_label(label: str) -> str:
    if not LABEL_RE.fullmatch(label or ""):
        raise Refused(f"--r1-label {label!r}: need r1[a-z0-9-]*")
    return label


def arm_message(label: str, shas: dict) -> str:
    vlm, serve = shas["src/mlx-vlm"][:8], shas["src/mlx-serve"][:8]
    if label == TODAY:
        return (f"chore(stack): R1 served identity arm today (local arm commit, never main): gitlinks as the base pins "
                f"them (mlx-vlm {vlm} / mlx-serve {serve}), nothing else")
    return (f"chore(stack): R1 served identity arm {label} (local arm commit, never main): gitlinks -> mlx-vlm {vlm} / "
            f"mlx-serve {serve}, nothing else")


def cmd_make_arms(a) -> int:
    repo = Path(a.repo).resolve()
    made = []
    try:
        label = check_label(a.r1_label)
        out = Path(a.out_dir).resolve()
        wd = paths.stack_workdir(required=True).resolve()
        if not (out == wd or str(out).startswith(str(wd) + os.sep)):
            raise Refused(f"--out-dir {portable(out)} is not under $STACK_WORKDIR")
        base = W.full_sha(repo, a.base)
        today, r1 = arm_shas(repo, base, a)
        plan = ([] if a.skip_today else [(TODAY, today)]) + [(label, r1)]
        for arm, _ in plan:
            if (out / arm).exists():
                raise Refused(f"{portable(out / arm)} exists (arms are made once)")
        for arm, shas in plan:
            # m86's arm "v" keeps the registry byte-identical: only the gitlinks move
            head = W.make_arm(repo, base, out / arm, "v", shas, sync=not a.no_sync, message=arm_message(arm, shas),
                              allow_empty=True)
            made.append({"arm": arm, "worktree": portable(out / arm), "head": head})
            say(f"arm {arm}: {portable(out / arm)} at {head[:12]}")
    except (Refused, OSError, ValueError, subprocess.SubprocessError, paths.MissingWorkdirError) as e:
        print(f"REFUSED: {e}" + (f" (arms made so far: {made})" if made else ""), file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps({"base": base, "gitlinks": {TODAY: today, label: r1}, "arms": made}))
    return EXIT_OK


def arm_proof(wt: Path, arm: str, base: str, shas: dict, base_reg: bytes, moved: list, apc: bool = False) -> dict:
    """Git facts of one arm: clean, forks checked out as pinned, ONE parent = the base, the tree diff base -> arm exactly
    nothing (today) or exactly the `moved` gitlinks to the named shas (r1), the registry blob byte-identical to the base's."""
    pins = s34.arm_pins(wt)
    head = pins["head"]
    if pins["parents"] != [base]:
        raise Refused(f"{arm}: HEAD {head[:12]} parents {[p[:12] for p in pins['parents']]} (need exactly the base {base[:12]})")
    links = {k: v["gitlink"] for k, v in pins["submodules"].items()}
    if links != shas:
        raise Refused(f"{arm}: gitlinks {links} != {shas}")
    entries = W.diff_entries(wt, base, head)
    cand = apc and arm != TODAY
    want = [] if arm == TODAY else [REGISTRY] if cand else moved
    if sorted(e["path"] for e in entries) != want:
        raise Refused(f"{arm}: the tree diff base -> arm is {sorted(e['path'] for e in entries)}, not exactly {want}")
    for e in entries:
        if cand:
            if e["status"] != "M" or e["mode_old"] != e["mode_new"] or e["mode_new"] == "160000":
                raise Refused(f"{arm}: registry change {e} (need {REGISTRY} modified in place)")
        elif e["status"] != "M" or e["mode_old"] != "160000" or e["mode_new"] != "160000" or e["new"] != shas[e["path"]]:
            raise Refused(f"{arm}: gitlink change {e} (need a gitlink -> gitlink move to {shas[e['path']][:12]})")
    blob = s34._blob(wt, head, REGISTRY)
    keys = None
    if cand:
        keys, bad = apc_registry_change(base_reg, blob)
        if bad:
            raise Refused(f"{arm}: {REGISTRY} does not differ from the base's in the APC keys alone: {bad[:4]}")
    elif blob != base_reg:
        raise Refused(f"{arm}: committed {REGISTRY} differs from the base's (the registry is byte-identical in every arm)")
    if sha256_file(wt / REGISTRY) != sha256_bytes(blob):
        raise Refused(f"{arm}: worktree {REGISTRY} differs from its committed blob")
    return {"arm": arm, "worktree": portable(wt), "head": head, "parents": pins["parents"], "tree_diff": entries,
            "gitlinks": links, "registry_sha256": sha256_bytes(blob), "pins": pins, **({"apc_keys": keys} if cand else {})}


def apc_registry_change(base_reg: bytes, arm_reg: bytes) -> tuple[dict, list]:
    """v0.5: ({model: {apc_max_hot, apc_memory_limit_gb}}, problems). The candidate's registry is the base's plus lines of
    the two keys alone (no line removed or changed), both keys on each entry that has one, at least one entry; apart from
    the keys the two parse equal; the base carries neither key."""
    import difflib  # noqa: E402
    import yaml  # noqa: E402  lazy
    a, b = base_reg.decode("utf-8").splitlines(), arm_reg.decode("utf-8").splitlines()
    d = list(difflib.ndiff(a, b))
    p = [f"line removed or changed: {x[2:][:80]!r}" for x in d if x.startswith("- ")]
    p += [f"line added: {x[2:][:80]!r}" for x in d if x.startswith("+ ") and not APC_KEY_LINE_RE.match(x[2:])]
    da, db = yaml.safe_load("\n".join(a)) or {}, yaml.safe_load("\n".join(b)) or {}
    keys, models = {}, []
    for e in db.get("models") or []:
        got = {k: e[k] for k in APC_KEYS if isinstance(e, dict) and k in e}
        if got:
            if set(got) != set(APC_KEYS):
                p.append(f"{e.get('name')} carries {sorted(got)} (an APC entry carries both keys)")
            keys[e.get("name")] = got
        models.append({k: v for k, v in e.items() if k not in APC_KEYS} if isinstance(e, dict) else e)
    if any(isinstance(e, dict) and k in e for e in da.get("models") or [] for k in APC_KEYS):
        p.append("the base registry carries an APC key already")
    if {**db, "models": models} != da:
        p.append("apart from the APC keys the registry parses differently")
    if not keys:
        p.append("no model entry carries the APC keys")
    return keys, p


def prove(repo: Path, arms_dir: Path, base: str, today: dict, r1: dict, label: str, apc: bool = False) -> dict:
    base_reg = s34._blob(repo, base, REGISTRY)
    moved = [REGISTRY] if apc else moved_links(today, r1)
    arms = {TODAY: arm_proof((arms_dir / TODAY).resolve(), TODAY, base, today, base_reg, moved, apc),
            label: arm_proof((arms_dir / label).resolve(), label, base, r1, base_reg, moved, apc)}
    th, rh = arms[TODAY]["head"], arms[label]["head"]
    if th == rh:
        raise Refused(f"the two arms share a head {th[:12]}")
    cross = W.diff_entries((arms_dir / label).resolve(), th, rh)
    if sorted(e["path"] for e in cross) != moved:
        raise Refused(f"today -> {label} differs in {sorted(e['path'] for e in cross)}, not exactly {moved}")
    import yaml  # lazy
    reg_models = [m["model"] for m in registry_models(yaml.safe_load(base_reg.decode("utf-8")))]
    extra = {"apc_candidate": {"label": label, "keys": arms[label]["apc_keys"], "env": apc_env()}} if apc else {}
    return {**extra, "schema": SCHEMA_PROOF, "status": "ok", "at": s34.now(), "base": base, "r1_label": label,
            "gitlinks": {TODAY: today, label: r1}, "registry_sha256": sha256_bytes(base_reg), "cross_diff": cross,
            "registry_models": reg_models,             # v0.4 (Sol 4): completeness is judged against the proven registry
            "instrument_defaults": instrument_defaults(), "arms": arms}


def cmd_prove_arms(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a proof is never overwritten)")
        label = check_label(a.r1_label)
        repo = Path(a.repo).resolve()
        base = W.full_sha(repo, a.base)
        today, r1 = arm_shas(repo, base, a)
        proof = prove(repo, Path(a.arms_dir).resolve(), base, today, r1, label, bool(getattr(a, "apc_candidate", False)))
    except (Refused, OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, proof)
    print(json.dumps({"out": str(out), "base": proof["base"], "heads": {k: v["head"] for k, v in proof["arms"].items()}}))
    return EXIT_OK


# ======================================================================================================== freeze
def registry_models(doc: dict) -> list:
    """Every served model of the registry: the `models:` entries (router) in registry order, then `task_model`."""
    out = []
    for e in (doc or {}).get("models") or []:
        if not (isinstance(e, dict) and e.get("name")):
            continue
        pres = e.get("presentation") or {}
        caps = pres.get("capabilities") or []
        out.append({"model": e["name"], "kind": "router", "hf_path": e.get("hf_path"), "cap": e.get("max_kv_cache_size"),
                    "vision": "vision" in caps, "draft_kind": e.get("draft_kind") or "off"})
    t = (doc or {}).get("task_model")
    if isinstance(t, dict) and t.get("name"):
        out.append({"model": t["name"], "kind": "task", "hf_path": t.get("hf_path") or t["name"],
                    "cap": (t.get("presentation") or {}).get("context"), "vision": False, "draft_kind": "off"})
    names = [m["model"] for m in out]
    if len(set(names)) != len(names):
        raise Refused(f"registry model names are not unique: {names}")
    for m in out:
        if not (isinstance(m["cap"], int) and m["cap"] > LONG_MARGIN + LONG_MAX_TOKENS):
            raise Refused(f"{m['model']}: no usable context cap ({m['cap']!r})")
    return out


def deployed_params(doc: dict, spec: dict, registry_path: Path) -> dict:
    if spec["kind"] == "task":
        gd = (doc.get("task_model") or {}).get("generation_defaults")
        if not isinstance(gd, dict) or not isinstance(gd.get("max_tokens"), int):
            raise Refused(f"{spec['model']}: task_model.generation_defaults lacks an integer max_tokens")
        return dict(gd)
    from bench.model_params import params_for  # lazy: yaml
    p = params_for(spec["model"], profile="deployed", registry_path=str(registry_path))
    if not isinstance(p.get("max_tokens"), int):
        raise Refused(f"{spec['model']}: deployed generation_defaults lack an integer max_tokens")
    if p.get("enable_thinking") is not True:
        raise Refused(f"{spec['model']}: deployed enable_thinking={p.get('enable_thinking')!r} (thinking is always ON)")
    return p


def layout(vision: bool, sensitivity: bool, long128: bool = False) -> list:
    """[(fixture id, kind, bench)] in send order (v0.5: `long-128k` before `quoted`, under --apc-candidate only)."""
    out = [(f"{b}-{i}", "capped", b) for b in CAPPED_BENCHES for i in range(1, ITEMS_PER_BENCH + 1)]
    out.append(("tool", "tool", "tool"))
    if vision:
        out.append(("visionqa", "vision", "visionqa"))
    out += [("full-math500", "full", "math500"), ("full-humanevalplus", "full", "humanevalplus"),
            ("long", "long", "long-context")]
    if sensitivity:
        out.append(("sensitivity", "sensitivity", "math500"))
    if long128:
        out.append((LONG128_ID, "long", "long-context"))
    out.append(("quoted", "quoted", "quoted"))     # v0.4.1: last, so every earlier fixture keeps its position
    return out


def repeat_ids(lay: list) -> list:
    return [fid for fid, _, _ in lay[:REPEAT_FIRST]] + ["long"]


def kind_key(fx: dict) -> str:
    return f"capped:{fx['bench']}" if fx["kind"] == "capped" else fx["kind"]


def select(fixtures: list, limit) -> list:
    """The fixtures a run sends in process 1: all, or (smoke) the first `limit` of every kind, order kept."""
    if not limit:
        return list(fixtures)
    seen: dict = {}
    out = []
    for fx in fixtures:
        k = kind_key(fx)
        if seen.get(k, 0) < limit:
            seen[k] = seen.get(k, 0) + 1
            out.append(fx)
    return out


def repeats(selected: list) -> list:
    return [fx for fx in selected if fx.get("repeat")]


def timeout_for(max_tokens: int) -> float:
    return round(TIMEOUT_HEADROOM * (max_tokens / FLOOR_TPS + PREFILL_ALLOW_S), 1)


def estimate_for(prompt_tokens, max_tokens: int) -> float:
    return round((prompt_tokens or 1000) / EST_PREFILL_TPS + min(max_tokens, EST_FULL_TOKENS) / EST_DECODE_TPS, 1)


def chat_tokens(tok, messages: list, thinking: bool, tools=None):
    """Input tokens of `messages` with the model's chat template, generation prompt added, thinking as deployed."""
    return len(chat_ids(tok, messages, thinking, tools))


def chat_ids(tok, messages: list, thinking: bool, tools=None, gen: bool = True) -> list:
    kw = {"tokenize": True, "add_generation_prompt": gen, "enable_thinking": thinking}
    if tools:
        kw["tools"] = tools
    ids = tok.apply_chat_template(messages, **kw)
    if hasattr(ids, "keys"):
        ids = ids["input_ids"]
    if ids and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    return list(ids)


def last_user_at(tok, messages: list, thinking: bool, tools=None) -> int:
    """v0.5: where the last user turn's content begins (its header included): the common prefix of two renderings that
    differ only in that message's text. Only the messages before it are rendered, so a medium in it does not matter."""
    lu = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    a, b = (chat_ids(tok, messages[:lu] + [{"role": "user", "content": s}], thinking, tools, gen=False) for s in SENTINELS)
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n


def plain_body(model: str, messages: list, params: dict, seed: int, tools=None) -> dict:
    """`client.probe`'s body shape for a fixture that is not a bench item (tool, long)."""
    p = dict(params)
    p.pop("depth_tokens", None)
    p["seed"] = int(seed)
    b = {"model": model, "messages": messages, "stream": False, **p}
    if tools:
        b["tools"] = tools
    return b


def sorted_ids(items: list, bench: str) -> list:
    ids = [str(it["id"]) for it in items]
    if len(set(ids)) != len(ids):
        raise Refused(f"{bench}: corpus ids are not unique")
    return sorted(ids)


def literal_spellings(tok, processor=None) -> list:
    """v0.4.1 (Literal-free): every spelling of the model's added / special tokens and its processor's media tokens, read
    from the model's own tokenizer (added vocab, `added_tokens_decoder`, `all_special_tokens`) and the media attributes of
    the tokenizer, of its `processor` / `image_processor` where present and (v0.4.2, Sol 9) of the processor loaded from
    the model snapshot itself (`processor`, and its own tokenizer). Sorted; empty spellings dropped."""
    s: set = set()
    holders = [tok, getattr(tok, "processor", None), getattr(tok, "image_processor", None), processor,
               getattr(processor, "image_processor", None), getattr(processor, "tokenizer", None)]
    for t in (tok, getattr(processor, "tokenizer", None)):
        if t is None:
            continue
        try:
            s |= {k for k in (t.get_added_vocab() or {})}
        except (AttributeError, TypeError, ValueError):
            pass
        for v in (getattr(t, "added_tokens_decoder", None) or {}).values():
            s.add(v if isinstance(v, str) else getattr(v, "content", None))
        s |= set(getattr(t, "all_special_tokens", None) or [])
    for holder in holders:
        for a in MEDIA_ATTRS:
            v = getattr(holder, a, None) if holder is not None else None
            if isinstance(v, str):
                s.add(v)
    return sorted(x for x in s if isinstance(x, str) and x)


def default_processor(hf_path: str):
    """v0.4.2 (Sol 9): the model snapshot's own processor (local files only, never a download), loaded as the served
    worker loads it (L57): the model class is resolved first (`mlx_vlm.utils.get_model_and_args`, which registers the
    fork's processor classes), then `AutoProcessor` on the local snapshot."""
    from huggingface_hub import snapshot_download  # lazy
    from mlx_vlm.utils import get_model_and_args, load_config
    from transformers import AutoProcessor

    path = hf_path if Path(hf_path).is_dir() else snapshot_download(hf_path, local_files_only=True)
    get_model_and_args(load_config(path))
    return AutoProcessor.from_pretrained(path, local_files_only=True)


def payload_strings(body) -> list:
    """Every client string of a body: message contents (text parts) and tool schemas. v0.4.2 (Sol 9): only the `url` of a
    typed media part (`{"type": "image_url" | "video_url", <type>: {"url": ...}}`) is exempt; any other string, a text
    beginning with `data:` included, is scanned."""
    out: list = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            t = x.get("type")
            for k, v in x.items():
                if t in MEDIA_PART_TYPES and k == t and isinstance(v, dict):
                    walk({kk: vv for kk, vv in v.items() if kk != "url"})
                elif t in MEDIA_PART_TYPES and k == t and isinstance(v, str):
                    continue                    # the part's URL given as a bare string
                else:
                    walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
    walk((body or {}).get("messages"))
    walk((body or {}).get("tools"))
    return out


def literals_in(strings, spellings) -> list:
    return sorted({sp for t in strings for sp in spellings if sp in t})


def item_strings(item: dict) -> list:
    """A corpus item's text (every string but its `meta`), checked before selection."""
    return payload_strings({"messages": [v for k, v in item.items() if k != "meta"]})


def literal_free_corpus(text: str, spellings) -> tuple[str, list]:
    """The long fixture's corpus without the source files (`# ==== name ====` parts) that quote a spelling."""
    keep, dropped = [], []
    for part in CORPUS_HEADER_RE.split(text):
        if any(sp in part for sp in spellings):
            m = re.match(r"\n# ==== ([^\n]*) ====\n", part)
            dropped.append(m.group(1) if m else "<corpus head>")
        else:
            keep.append(part)
    return "".join(keep), dropped


def selection(loader, spellings=()) -> tuple[dict, dict, dict]:
    """({bench: [items in selection order]}, {bench: selection record}, {visionqa item}). Outcome-independent. v0.4.1: the
    draw is over the items quoting none of `spellings` (the union over the frozen models: the same items for every model);
    with nothing excluded it is v0.4's draw."""
    chosen, rec = {}, {}
    for b in CAPPED_BENCHES:
        items = loader(b)
        ids = sorted_ids(items, b)
        by = {str(it["id"]): it for it in items}
        clean = [i for i in ids if not literals_in(item_strings(by[i]), spellings)]
        if len(clean) < ITEMS_PER_BENCH:
            raise Refused(f"{b}: {len(clean)} literal-free items of {len(ids)}, need {ITEMS_PER_BENCH} (literal-free)")
        pick = random.Random(SELECT_SEED).sample(clean, ITEMS_PER_BENCH)
        chosen[b] = [by[i] for i in pick]
        rec[b] = {"n": len(ids), "sorted_ids_sha256": sha256_bytes(canon(ids)), "seed": SELECT_SEED, "k": ITEMS_PER_BENCH,
                  "ids": pick, "excluded_literal": len(ids) - len(clean),
                  "literal_free_ids_sha256": sha256_bytes(canon(clean))}
    vids = sorted_ids(loader("visionqa-meta"), "visionqa")
    pool, excluded, vitem = list(vids), [], None
    while pool:                 # the visionqa text is only known once the item is loaded: redraw over the rest
        vpick = random.Random(SELECT_SEED).sample(pool, 1)
        vitems = loader(("visionqa", vpick))
        if [str(it["id"]) for it in vitems] != vpick:
            raise Refused(f"visionqa loader returned {[it.get('id') for it in vitems]} for {vpick}")
        if not literals_in(item_strings(vitems[0]), spellings):
            vitem = vitems[0]
            break
        excluded.append(vpick[0])
        pool.remove(vpick[0])
    if vitem is None:
        raise Refused("visionqa: no literal-free item (literal-free)")
    rec["visionqa"] = {"n": len(vids), "sorted_ids_sha256": sha256_bytes(canon(vids)), "seed": SELECT_SEED, "k": 1,
                       "ids": [str(vitem["id"])], "excluded_literal": len(excluded), "excluded_ids": excluded}
    return chosen, rec, vitem


def default_loader(what):
    """The harness's corpora: `benchmarks.load(bench)` (all items), visionqa ids from `load_visionqa_meta`, the chosen
    visionqa item with its image from `load_visionqa_by_ids`."""
    from bench import benchmarks  # lazy: datasets / evalplus inside
    if what == "visionqa-meta":
        return benchmarks.load_visionqa_meta()
    if isinstance(what, tuple) and what[0] == "visionqa":
        return benchmarks.load_visionqa_by_ids(list(what[1]))
    return benchmarks.load(what, None, 0)


def fixture(fid: str, kind: str, bench: str, body: dict, *, item_id=None, seed: int, P, cap: int, params: dict,
            repeat: bool, **extra) -> dict:
    from bench import convergence  # stdlib
    mt = body["max_tokens"]
    rtb = convergence.resolved_thinking_budget({"thinking_budget": params.get("thinking_budget"), "prompt_tokens": P or 0},
                                               context_limit=cap, max_tokens=mt)
    return {"id": fid, "kind": kind, "bench": bench, "item_id": item_id, "seed": seed, "repeat": repeat, "max_tokens": mt,
            "thinking_budget_sent": body.get("thinking_budget"), "resolved_thinking_budget": rtb,
            "prompt_tokens_frozen": P, "timeout_s": timeout_for(mt), "estimate_s": estimate_for(P, mt), **extra,
            "body": body, "body_sha256": sha256_bytes(canon(body))}


def build_model_fixtures(spec: dict, deployed: dict, chosen: dict, vitem: dict, tok, corpus_text: str,
                         sensitivity: bool, spellings=(), apc: bool = False) -> list:
    from bench import generate  # lazy: the harness's request builder
    from bench import stack_smoke  # lazy: the C84 tool smoke's schema
    model, cap = spec["model"], spec["cap"]
    thinking = bool(deployed.get("enable_thinking"))
    lay = layout(spec["vision"], sensitivity, apc and model == V_MODEL)
    rep = set(repeat_ids(lay))
    capped = dict(deployed, max_tokens=CAP_MAX_TOKENS)
    out = {}

    def bench_fx(fid, kind, bench, item, params, seed=None):
        msgs, sent, body = generate.item_request(model, bench, item, 0, params=params, seed_base=SEED_BASE, seed=seed)
        P = chat_tokens(tok, msgs, thinking) if bench != "visionqa" else None
        return fixture(fid, kind, bench, body, item_id=str(item["id"]), seed=sent["seed"], P=P, cap=cap, params=sent,
                       repeat=fid in rep)

    for b in CAPPED_BENCHES:
        for i, item in enumerate(chosen[b], 1):
            out[f"{b}-{i}"] = bench_fx(f"{b}-{i}", "capped", b, item, capped)
    tmsgs = [{"role": "user", "content": TOOL_USER}]
    tseed = rowschema.sample_seed("tool", 0, base=SEED_BASE)
    out["tool"] = fixture("tool", "tool", "tool", plain_body(model, tmsgs, capped, tseed, stack_smoke.TOOLS), seed=tseed,
                          P=chat_tokens(tok, tmsgs, thinking, stack_smoke.TOOLS), cap=cap, params=capped,
                          repeat="tool" in rep)
    if spec["vision"]:
        out["visionqa"] = bench_fx("visionqa", "vision", "visionqa", vitem, capped)
    out["full-math500"] = bench_fx("full-math500", "full", "math500", chosen["math500"][0], deployed)
    out["full-humanevalplus"] = bench_fx("full-humanevalplus", "full", "humanevalplus", chosen["humanevalplus"][0], deployed)
    ctx = min(LONG_TARGET, cap - LONG_MARGIN)
    lseed = rowschema.sample_seed("long", 0, base=SEED_BASE)
    # v0.4.1 (Literal-free): the source files quoting one of this model's spellings are dropped before slicing
    ltext, dropped = literal_free_corpus(corpus_text, spellings)
    try:
        lmsgs, off = W.code_messages(tok, W.encode(tok, ltext), ctx, lseed)
    except Refused as e:
        raise Refused(f"{model}: no literal-free long slice ({len(dropped)} source files dropped): {e}") from e
    lP = chat_tokens(tok, lmsgs, thinking)
    if not lP + LONG_MAX_TOKENS < cap:
        raise Refused(f"{model}: long fixture {lP} + {LONG_MAX_TOKENS} tokens reach the cap {cap}")
    lparams = dict(deployed, max_tokens=LONG_MAX_TOKENS)
    out["long"] = fixture("long", "long", "long-context", plain_body(model, lmsgs, lparams, lseed), seed=lseed, P=lP,
                          cap=cap, params=lparams, repeat=True, ctx=ctx, offset=off,
                          literal_filter={"dropped_files": dropped, "corpus_chars": len(ltext),
                                          "corpus_sha256": sha256_bytes(ltext.encode("utf-8"))})
    if apc and model == V_MODEL:            # v0.5: the first pick's certified long context (128K)
        if cap < LONG128_CTX + LONG_MARGIN:
            raise Refused(f"{model}: cap {cap} has no room for the {LONG128_ID} fixture ({LONG128_CTX} tokens)")
        s128 = rowschema.sample_seed(LONG128_ID, 0, base=SEED_BASE)
        try:
            m128, off128 = W.code_messages(tok, W.encode(tok, ltext), LONG128_CTX, s128)
        except Refused as e:
            raise Refused(f"{model}: no literal-free {LONG128_ID} slice: {e}") from e
        out[LONG128_ID] = fixture(LONG128_ID, "long", "long-context", plain_body(model, m128, lparams, s128), seed=s128,
                                  P=chat_tokens(tok, m128, thinking), cap=cap, params=lparams, repeat=False,
                                  ctx=LONG128_CTX, offset=off128, certified_length=LONG128_TARGET)
    if sensitivity:
        m1 = out["math500-1"]
        out["sensitivity"] = bench_fx("sensitivity", "sensitivity", "math500", chosen["math500"][0], capped,
                                      seed=m1["seed"] + 1)
        out["sensitivity"]["of"] = "math500-1"
    bad = {fid: literals_in(payload_strings(f["body"]), spellings) for fid, f in out.items()}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        raise Refused(f"{model}: fixtures quote the model's own token spellings (not literal-free): {bad}")
    # v0.4.1 (Quoted): one short user message quoting every added-token spelling (expected difference)
    qmsgs = [{"role": "user", "content": QUOTED_USER + "\n".join(spellings)}]
    qseed = rowschema.sample_seed("quoted", 0, base=SEED_BASE)
    qparams = dict(deployed, max_tokens=QUOTED_MAX_TOKENS)
    out["quoted"] = fixture("quoted", "quoted", "quoted", plain_body(model, qmsgs, qparams, qseed), seed=qseed,
                            P=chat_tokens(tok, qmsgs, thinking), cap=cap, params=qparams, repeat=False)
    if apc:                                 # v0.5: the cut both routes make before the last user turn, per fixture
        for f in out.values():
            b = f["body"]
            f["last_user_at"] = last_user_at(tok, b["messages"], thinking, b.get("tools"))
    return [out[fid] for fid, _, _ in lay]


def fixtures_problems(doc: dict) -> list:
    """The frozen file is exactly the registered layout, every body hashing to its recorded sha and carrying its
    fixture's seed, model, cap and stream=false; the sensitivity body is math500-1's with seed + 1."""
    p = []
    if doc.get("schema") != SCHEMA_FIXTURES:
        return [f"schema {doc.get('schema')!r}"]
    models = doc.get("models") or []
    if not models:
        return ["no models"]
    fac = doc.get("factories")
    if not (isinstance(fac, dict) and {"loader", "recertify", "tokenizer"} <= set(fac)
            and set(fac) <= {"loader", "recertify", "tokenizer", "processor"}):
        p.append(f"factories {fac!r} (need the tokenizer / loader / recertify [/ processor] factory record)")
    elif any(v is not None for v in fac.values()) and doc.get("non_certifying") is not True:
        # v0.4.2: a factory implies non-certifying; non-certifying may have further recorded reasons (Sol 3, Sol 4)
        p.append(f"non_certifying {doc.get('non_certifying')!r} does not follow the factories {fac}")
    elif not isinstance(doc.get("non_certifying"), bool):
        p.append(f"non_certifying {doc.get('non_certifying')!r}")
    ra = doc.get("recertify_arms")
    if not (isinstance(ra, dict) and TODAY in ra and len(ra) >= 2 and all(isinstance(v, dict) and v.get("head")
                                                                       for v in ra.values())):
        p.append(f"recertify_arms {ra!r} (need the arm heads the quoted counts were computed on)")
    sens = doc.get("sensitivity_model")
    if sens not in [m.get("model") for m in models]:
        p.append(f"sensitivity model {sens!r} is not a frozen model")
    for m in models:
        name = m.get("model")
        lay = layout(bool(m.get("vision")), name == sens, bool(doc.get("apc_candidate")) and name == V_MODEL)
        fx = m.get("fixtures") or []
        if [(f.get("id"), f.get("kind"), f.get("bench")) for f in fx] != lay:
            p.append(f"{name}: fixtures {[f.get('id') for f in fx]} != the layout {[x[0] for x in lay]}")
            continue
        rep = set(repeat_ids(lay))
        if doc.get("apc_candidate") and not all(isinstance(f.get("last_user_at"), int) for f in fx):
            p.append(f"{name}: a fixture without last_user_at (--apc-candidate fixtures carry it)")
        deployed_mt = (m.get("sampling") or {}).get("max_tokens")
        spellings = (m.get("literals") or {}).get("spellings")
        if not (isinstance(spellings, list) and spellings and all(isinstance(s, str) and s for s in spellings)):
            p.append(f"{name}: no recorded token spellings (literals.spellings)")
            spellings = []
        for f in fx:
            b = f.get("body") or {}
            where = f"{name} {f['id']}"
            if sha256_bytes(canon(b)) != f.get("body_sha256"):
                p.append(f"{where}: body does not hash to body_sha256")
            if b.get("seed") != f.get("seed") or b.get("model") != name or b.get("stream") is not False:
                p.append(f"{where}: seed / model / stream differ from the layout")
            want_mt = {"capped": CAP_MAX_TOKENS, "tool": CAP_MAX_TOKENS, "vision": CAP_MAX_TOKENS,
                       "sensitivity": CAP_MAX_TOKENS, "long": LONG_MAX_TOKENS, "full": deployed_mt,
                       "quoted": QUOTED_MAX_TOKENS}[f["kind"]]
            if b.get("max_tokens") != want_mt or f.get("max_tokens") != want_mt:
                p.append(f"{where}: max_tokens {b.get('max_tokens')!r} (need {want_mt!r})")
            if bool(f.get("repeat")) != (f["id"] in rep):
                p.append(f"{where}: repeat flag {f.get('repeat')!r}")
            # v0.4.1: literal-free bodies; the quoted fixture quotes every spelling and carries its expected counts
            if f["kind"] == "quoted":
                msgs = b.get("messages") or []
                text = msgs[0].get("content") if len(msgs) == 1 and msgs[0].get("role") == "user" else None
                if not isinstance(text, str) or not spellings or any(sp not in text for sp in spellings):
                    p.append(f"{where}: not one user message quoting every added-token spelling")
                exp = f.get("expected_prompt_tokens")
                if not (isinstance(exp, dict) and TODAY in exp and len(exp) >= 2
                        and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in exp.values())):
                    p.append(f"{where}: expected_prompt_tokens {exp!r} (need today's and each r1-type arm's count)")
            else:
                lit = literals_in(payload_strings(b), spellings)
                if lit:
                    p.append(f"{where}: payload quotes the model's token spellings {lit} (not literal-free)")
        if name == sens:
            by = {f["id"]: f for f in fx}
            s, m1 = by["sensitivity"]["body"], by["math500-1"]["body"]
            if s.get("seed") != (m1.get("seed") or 0) + 1 or {**s, "seed": None} != {**m1, "seed": None}:
                p.append(f"{name}: the sensitivity body is not math500-1's with seed + 1")
    return p


# ---- v0.4.1 (Quoted): recertify_request in each arm's own environment
_RECERTIFY = r"""
import importlib, importlib.util as u, inspect, json, pathlib, sys
spec = u.find_spec("mlx_vlm")
roots = list(spec.submodule_search_locations or []) if spec else []
mods = []
for root in roots:
    for p in sorted(pathlib.Path(root).rglob("*.py")):
        if "tests" in p.relative_to(root).parts:
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "\ndef recertify_request(" in "\n" + t:
            rel = p.relative_to(root).with_suffix("")
            parts = [x for x in rel.parts if x != "__init__"]
            mods.append(".".join(["mlx_vlm", *parts]))
if not mods:
    print(json.dumps({"available": False}))
    sys.exit(0)
if len(mods) != 1:
    print(json.dumps({"available": True, "error": "recertify_request defined in %s" % mods}))
    sys.exit(0)
inp = json.loads(sys.stdin.read())
mod = importlib.import_module(mods[0])
fn = mod.recertify_request
md = inp["model"]
if not pathlib.Path(md).exists():
    try:  # the registry's repo id -> its local snapshot (never a download)
        from huggingface_hub import snapshot_download
        md = snapshot_download(md, local_files_only=True)
    except Exception:
        pass  # left as given: recertify_request resolves it or fails, and the probe refuses
r = fn(inp["body"], md)
get = (lambda k: r[k]) if isinstance(r, dict) else (lambda k: getattr(r, k))
print(json.dumps({"available": True, "module": mods[0], "signature": str(inspect.signature(fn)),
                  "module_file": getattr(mod, "__file__", None), "fn_file": inspect.getsourcefile(fn),
                  "executable": sys.executable, "prefix": sys.prefix,
                  "today_ids": len(list(get("today_ids"))), "new_ids": len(list(get("new_ids")))}))
"""


def recertify_provenance_problems(arm: str, out: dict, wt: Path) -> list:
    """v0.4.2 (Sol 7): the probe ran the arm's own interpreter (sys.prefix = `<arm>/.venv`) and recertify_request came
    from the arm's own mlx-vlm checkout (`<arm>/src/mlx-vlm`)."""
    p = []
    if os.path.realpath(str(out.get("prefix") or "")) != os.path.realpath(wt / ".venv"):
        p.append(f"{arm}: the recertify probe ran the interpreter of {portable(out.get('prefix'))}, not the arm's .venv")
    src = os.path.realpath(wt / "src" / "mlx-vlm")
    for k in ("module_file", "fn_file"):
        f = out.get(k)
        if k == "fn_file" and f is None:
            continue
        rf = os.path.realpath(str(f or ""))
        if not f or not (rf == src or rf.startswith(src + os.sep)):
            p.append(f"{arm}: recertify_request's {k} {portable(f)} lies outside the arm's src/mlx-vlm")
    return p


def recertify_probe(arm: str, wt, hf_path: str, body: dict):
    """`recertify_request(model, body)` of the arm worktree's OWN mlx_vlm, run by the arm's `.venv/bin/python` with the
    override variables cleared, cwd = the arm: {today_ids, new_ids (counts), module, signature}, or None when that mlx_vlm
    defines no `recertify_request` (the base's fork). Contract (the release candidate's): `recertify_request(body, model_dir,
    *, prefix_policy=False) -> dict` with `today_ids` / `new_ids`; the repo id is resolved to its local snapshot first."""
    wt = Path(wt)
    exe = wt / ".venv" / "bin" / "python"
    if not exe.exists():
        raise Refused(f"{arm}: {portable(exe)} does not exist (the arm environment computes the quoted counts)")
    try:
        r = subprocess.run([str(exe), "-c", _RECERTIFY], input=json.dumps({"model": hf_path, "body": body}),
                           env=clean_env(), cwd=str(wt), capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"{arm}: recertify_request probe failed: {type(e).__name__}") from e
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or [""])[-1][:200]
        raise Refused(f"{arm}: recertify_request probe rc {r.returncode}: {scrub(tail)}")
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as e:
        raise Refused(f"{arm}: unreadable recertify_request probe output") from e
    if not out.get("available"):
        return None
    if out.get("error"):
        raise Refused(f"{arm}: {out['error']}")
    bad = recertify_provenance_problems(arm, out, wt)
    if bad:
        raise Refused("; ".join(bad))
    return {"today_ids": out["today_ids"], "new_ids": out["new_ids"], "module": out["module"],
            "signature": out["signature"], "module_file": portable(out["module_file"]),
            "executable": portable(out.get("executable")), "prefix": portable(out.get("prefix"))}


def freeze_arms(arms_dir: Path, base: str, label: str) -> dict:
    """{arm label: worktree} -- today, the named r1 arm and any further r1-type arm under --arms-dir; each one local
    commit on the base, clean, forks checked out as pinned."""
    arms = {}
    for d in sorted(p for p in arms_dir.iterdir() if p.is_dir()):
        if d.name == TODAY or LABEL_RE.fullmatch(d.name):
            pins = s34.arm_pins(d)
            if pins["parents"] != [base]:
                raise Refused(f"arm {d.name}: parent {[x[:12] for x in pins['parents']]} is not the base {base[:12]}")
            arms[d.name] = {"wt": d.resolve(), "head": pins["head"],
                            "gitlinks": {k: v["gitlink"] for k, v in pins["submodules"].items()}}
    for need in (TODAY, label):
        if need not in arms:
            raise Refused(f"--arms-dir {portable(arms_dir)} has no {need} arm (the quoted counts need it)")
    return arms


def quoted_expectations(arms: dict, label: str, recertify, hf_path: str, body: dict) -> tuple[dict, dict, dict]:
    """(expected prompt tokens per arm, their source per arm, the raw probe results). Today: its own environment's new
    ids where it has recertify_request (v0.4.3: such a release serves them), else (the base's fork has none) the `label` arm's today ids."""
    res = {a: recertify(a, v["wt"], hf_path, body) for a, v in arms.items()}
    primary = res.get(label)
    if not primary:
        raise Refused(f"the {label} arm's mlx_vlm has no recertify_request (the quoted fixture's counts come from it)")
    exp, src = {}, {}

    def source(frm: str, field: str, note: str) -> dict:
        # v0.4.2 (Sol 7): each count is bound to the arm that computed it -- its head, gitlinks and the probe's code
        r = res[frm]
        return {"arm": frm, "field": field, "head": arms[frm]["head"], "gitlinks": dict(arms[frm]["gitlinks"]),
                **{k: r.get(k) for k in ("module", "signature", "module_file", "prefix") if k in r}, "note": note}
    for a, r in res.items():
        if a == TODAY:
            if r:
                exp[a], src[a] = r["new_ids"], source(TODAY, "new_ids", "today arm environment")
            else:
                exp[a] = primary["today_ids"]
                src[a] = source(label, "today_ids", f"{label} arm environment (the today arm's mlx_vlm has no "
                                "recertify_request)")
        elif r:
            exp[a], src[a] = r["new_ids"], source(a, "new_ids", f"{a} arm environment")
        else:
            raise Refused(f"the {a} arm's mlx_vlm has no recertify_request")
    return exp, src, res


def quoted_expectation_problems(fdoc: dict, proof: dict, labels: list) -> list:
    """compare: the quoted counts exist for both compared arms and were computed on the proven arm heads."""
    p = []
    ra = fdoc.get("recertify_arms") or {}
    for lbl in labels:
        want = ((proof.get("arms") or {}).get(lbl) or {}).get("head")
        got = (ra.get(lbl) or {}).get("head")
        if got is None:
            p.append(f"the fixtures carry no quoted counts for arm {lbl} (freeze with that arm under --arms-dir)")
        elif got != want:
            p.append(f"the quoted counts for {lbl} were computed on {str(got)[:12]}, not the proven head {str(want)[:12]}")
        for m in fdoc.get("models") or []:
            q = next((f for f in m.get("fixtures") or [] if f.get("id") == "quoted"), {})
            if lbl not in (q.get("expected_prompt_tokens") or {}):
                p.append(f"{m.get('model')}: no expected quoted count for {lbl}")
                break
            # v0.4.2 (Sol 7): the count's source arm (today's may come from the r1 arm) is a proven arm, at its head
            # (an arm outside this proof -- today's count from the freeze's --r1-label arm when another r1-type arm is
            # compared -- is held to the frozen recertify_arms record)
            s = (q.get("expected_source") or {}).get(lbl)
            frm = s.get("arm") if isinstance(s, dict) else None
            parm = ((proof.get("arms") or {}).get(frm) if frm in labels else ra.get(frm)) or {}
            if not isinstance(s, dict) or not (frm == lbl or (lbl == TODAY and frm in ra)):
                p.append(f"{m.get('model')}: the quoted count for {lbl} names no valid source arm ({s!r:.80})")
                break
            if s.get("head") != parm.get("head") or s.get("gitlinks") != parm.get("gitlinks"):
                p.append(f"{m.get('model')}: the quoted count for {lbl} was computed on {frm} "
                         f"{str(s.get('head'))[:12]}, not its proven head / gitlinks")
                break
    return p


def load_fixtures(path) -> tuple[dict, str]:
    doc, sha = load_json_sha(path)
    bad = fixtures_problems(doc)
    if bad:
        raise Refused(f"{path}: frozen fixtures invalid: {bad[:5]}")
    return doc, sha


def _factory(spec: str | None):
    if not spec:
        return None
    import importlib
    mod, _, attr = spec.partition(":")
    if not mod or not attr:
        raise Refused(f"factory {spec!r}: need module:callable")
    return getattr(importlib.import_module(mod), attr)


def cmd_freeze(a, tokenizer_for=None, loader=None, recertify=None, processor_for=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (frozen fixtures are never overwritten)")
        if os.environ.get("VISIONQA_TEXT_ONLY"):
            raise Refused("VISIONQA_TEXT_ONLY is set (the M39 control arm drops the image; the vision fixture needs it)")
        import yaml  # lazy
        repo = Path(a.repo).resolve()
        base = W.full_sha(repo, a.base)
        links = base_gitlinks(repo, base)
        reg_bytes = s34._blob(repo, base, REGISTRY)
        doc = yaml.safe_load(reg_bytes.decode("utf-8"))
        specs = registry_models(doc)
        if a.models:
            want = [x for x in a.models.split(",") if x]
            unknown = [x for x in want if x not in [s["model"] for s in specs]]
            if unknown:
                raise Refused(f"--models {unknown} are not registry models")
            specs = [s for s in specs if s["model"] in want]
        sens = a.sensitivity_model
        if sens not in [s["model"] for s in specs]:
            raise Refused(f"--sensitivity-model {sens!r} is not among the frozen models")
        apc = bool(getattr(a, "apc_candidate", False))
        if apc and V_MODEL not in [s["model"] for s in specs]:
            raise Refused(f"--apc-candidate freezes the first pick's fixtures ({V_MODEL}): it is not among the models")
        # v0.4 (Sol 5): any loader / tokenizer factory is recorded, and makes the fixtures non-certifying
        factories = {"tokenizer": "in-process" if tokenizer_for is not None else getattr(a, "tokenizer_factory", None) or None,
                     "loader": "in-process" if loader is not None else getattr(a, "loader_factory", None) or None,
                     "recertify": "in-process" if recertify is not None else getattr(a, "recertify_factory", None) or None}
        # v0.4.2 (Sol 9): the media spellings come from the snapshot's own processor. A processor seam is a factory; with
        # a tokenizer seam and no processor seam no separate processor is loaded (recorded per model)
        tok_seam = factories["tokenizer"] is not None
        pfac = getattr(a, "processor_factory", None) or None
        factories["processor"] = "in-process" if processor_for is not None else pfac
        processor_for = processor_for or _factory(pfac) or (None if tok_seam else default_processor)
        # v0.4.2 (Sol 3): the instrument checkout this freeze runs from (clean + committed to certify)
        instrument = dict(instrument_provenance(paths.repo_root()), files=INSTRUMENT["files"], sha256=INSTRUMENT["sha256"])
        recertify = recertify or _factory(getattr(a, "recertify_factory", None)) or recertify_probe
        if not getattr(a, "arms_dir", None):
            raise Refused("--arms-dir is required (the quoted fixture's counts come from the arm environments)")
        label = check_label(getattr(a, "r1_label", None) or "r1")
        arms = freeze_arms(Path(a.arms_dir).resolve(), base, label)
        loader = loader or _factory(getattr(a, "loader_factory", None)) or default_loader
        if tokenizer_for is None:
            fac = getattr(a, "tokenizer_factory", None)
            tokenizer_for = (lambda name: s34.load_tokenizer(name, fac))
        # a unique name: bench.model_params caches a parsed registry by path
        reg_tmp = out.with_name(f".{out.name}.{os.getpid()}.{time.time_ns()}.registry.yaml")
        out.parent.mkdir(parents=True, exist_ok=True)
        reg_tmp.write_bytes(reg_bytes)
        try:
            deployed = {s["model"]: deployed_params(doc, s, reg_tmp) for s in specs}
        finally:
            reg_tmp.unlink(missing_ok=True)
        # v0.4.1 (Literal-free): each model's own token spellings; the selection avoids the union of them
        toks, spell, procs = {}, {}, {}
        for s in specs:
            toks[s["model"]] = tokenizer_for(s["hf_path"])
            proc = None
            if processor_for is None:
                procs[s["model"]] = {"loaded": False, "why": "tokenizer from a seam; no separate processor"}
            else:
                try:
                    proc = processor_for(s["hf_path"])
                    procs[s["model"]] = {"loaded": True, "class": type(proc).__name__, "module": type(proc).__module__}
                except Exception as e:  # noqa: BLE001 — any failure: a vision model refuses, a text model records it
                    if s["vision"]:
                        raise Refused(f"{s['model']}: the snapshot's processor did not load ({type(e).__name__}); a "
                                      "vision model's media spellings come from it") from e
                    procs[s["model"]] = {"loaded": False, "why": f"{type(e).__name__} (text model: no media tokens)"}
            spell[s["model"]] = literal_spellings(toks[s["model"]], proc)
            if not spell[s["model"]]:
                raise Refused(f"{s['model']}: its tokenizer lists no added / special token (the literal-free check needs them)")
        union = sorted({x for v in spell.values() for x in v})
        chosen, sel, vitem = selection(loader, union)
        text, corpus = W.git_corpus([(repo.parent / "mlx-vlm", links["src/mlx-vlm"], "mlx_vlm"), (repo, base, "benchmark")])
        models = []
        for s in specs:
            tok = toks[s["model"]]
            fx = build_model_fixtures(s, deployed[s["model"]], chosen, vitem, tok, text, s["model"] == sens,
                                      spell[s["model"]], apc)
            q = fx[-1]
            q["expected_prompt_tokens"], q["expected_source"], q["recertify"] = quoted_expectations(
                arms, label, recertify, s["hf_path"], q["body"])
            rev = s34.snapshot_revision(tok)
            models.append({**s, "sampling": deployed[s["model"]], "tokenizer": {"name": s["hf_path"], "revision": rev[0],
                           "revision_source": rev[1]},
                           "literals": {"spellings": spell[s["model"]], "source": "the model's own tokenizer: added vocab, "
                                        "added_tokens_decoder, all_special_tokens and media-token attributes; the "
                                        "snapshot's own processor's media-token attributes",
                                        "processor": procs[s["model"]]},
                           "fixtures": fx})
            say(f"froze {s['model']}: {len(fx)} fixtures, long {fx[[f['id'] for f in fx].index('long')]['prompt_tokens_frozen']} "
                "prompt tokens")
    except (Refused, OSError, ValueError, KeyError, subprocess.SubprocessError, LookupError, ImportError, RuntimeError) as e:
        print(f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    fdoc = {"schema": SCHEMA_FIXTURES, "created": s34.now(), "base": base, "pins": {"base": base, **links},
            "registry": {"path": REGISTRY, "sha256": sha256_bytes(reg_bytes)}, "sensitivity_model": sens,
            "instrument_defaults": instrument_defaults(), "factories": factories, "instrument": instrument,
            "non_certifying": False,
            "recertify_arms": {k: {"worktree": portable(v["wt"]), "head": v["head"], "gitlinks": v["gitlinks"]}
                               for k, v in arms.items()},
            "params": {"cap_max_tokens": CAP_MAX_TOKENS, "long_target": LONG_TARGET, "long_margin": LONG_MARGIN,
                       "long_max_tokens": LONG_MAX_TOKENS, "select_seed": SELECT_SEED, "items_per_bench": ITEMS_PER_BENCH,
                       "seed_base": SEED_BASE, "seed_fn": "bench.rowschema.sample_seed(item id, 0, base=seed_base)",
                       "repeat_first": REPEAT_FIRST, "floor_tps": FLOOR_TPS, "prefill_allow_s": PREFILL_ALLOW_S,
                       "timeout_headroom": TIMEOUT_HEADROOM, "session_header": SESSION_HEADER,
                       "thinking": "deployed thinking_budget sent with the max_tokens override; server-resolved value "
                                   "recorded as resolved_thinking_budget"},
            "sampling_source": f"params_for(model, profile='deployed') on {base[:12]}:{REGISTRY}; task model: "
                               "task_model.generation_defaults",
            "selection": sel, "corpus": corpus, "models": models}
    if apc:                                 # v0.5: fixtures for an APC-alone candidate (long-128k, last_user_at)
        fdoc["apc_candidate"] = True
        fdoc["params"]["long128_ctx"] = LONG128_CTX
    # v0.4.2 (Sol 3, Sol 4): a factory, a modified / uncommitted instrument or a control other than V's: diagnostic only
    fdoc["non_certifying_reasons"] = certification_problems(fdoc)
    fdoc["non_certifying"] = bool(fdoc["non_certifying_reasons"])
    bad = fixtures_problems(fdoc)
    if bad:
        print(f"REFUSED: built fixtures invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, fdoc)
    print(json.dumps({"out": str(out), "models": {m["model"]: len(m["fixtures"]) for m in models}}))
    return EXIT_OK


# =========================================================================================================== run
def identity(res: dict) -> dict:
    """The served-response identity: raw reasoning / content / tool-call digests, completion + prompt tokens, finish."""
    rs = res.get("raw_sha256") or {}
    return {"reasoning_sha256": rs.get("reasoning"), "reasoning_content_sha256": rs.get("reasoning_content"),
            "content_sha256": rs.get("content"),
            "tool_calls_sha256": rs.get("tool_calls"), "completion_tokens": res.get("completion_tokens"),
            "prompt_tokens": res.get("prompt_tokens"), "finish_reason": res.get("finish_reason")}


def raw_fields(res: dict) -> dict:
    """The raw field representations (v0.4, Sol 7; v0.4.2 Sol 5: four, `reasoning_content` its own):
    `{"present": True, "key": k, "value": v}` or `{"present": False}`."""
    return dict(res["fields"])


ABSENT = {"present": False}


def field_rep(msg: dict, keys: tuple) -> dict:
    """Presence and JSON value of a reply field (absent != null != ""); of several keys, the first carrying a value, else
    the first present."""
    present = [k for k in keys if k in msg]
    if not present:
        return dict(ABSENT)
    k = next((k for k in present if msg[k] is not None), present[0])
    return {"present": True, "key": k, "value": msg[k]}


def calls_rep(msg: dict) -> dict:
    """The tool-call field without the server-generated call ids (they differ per request)."""
    rep = field_rep(msg, ("tool_calls",))
    if rep["present"] and isinstance(rep["value"], list):
        rep["value"] = [{k: v for k, v in c.items() if k != "id"} if isinstance(c, dict) else c for c in rep["value"]]
    return rep


def rep_sha(rep: dict) -> str:
    return sha256_bytes(canon(rep))


def rep_text(rep: dict) -> str:
    """The text a first differing offset is taken over: the string itself, else its canonical JSON."""
    v = rep.get("value") if rep.get("present") else None
    return v if isinstance(v, str) else canon(rep).decode("utf-8")


def _s(rep: dict) -> str:
    v = rep.get("value") if rep.get("present") else None
    return v if isinstance(v, str) else ""


def parse_completion(r: dict, rid: str, wall: float) -> dict:
    """THE parser of a non-streamed chat completion, for the router and the task server alike (v0.4, Sol 7): each field's
    presence and JSON value are kept and hashed (`rep_sha`), never collapsed with `or ""`."""
    ch = (r.get("choices") or [None])[0] if isinstance(r, dict) else None
    if not isinstance(ch, dict) or not isinstance(ch.get("message"), dict):
        raise Transport(f"{rid}: response without choices[0].message")
    msg = ch["message"]
    # v0.4.2 (Sol 5): each reasoning wire key is its own field -- presence and value -- never a first-non-null alias
    fields = {"reasoning": field_rep(msg, ("reasoning",)), "reasoning_content": field_rep(msg, ("reasoning_content",)),
              "content": field_rep(msg, ("content",)), "tool_calls": calls_rep(msg)}
    reasoning = _s(fields["reasoning"]) or _s(fields["reasoning_content"])     # the readable text (watch, emptiness)
    if _s(fields["reasoning"]) and _s(fields["reasoning_content"]) and _s(fields["reasoning"]) != _s(fields["reasoning_content"]):
        reasoning = _s(fields["reasoning"]) + s34.SEP + _s(fields["reasoning_content"])
    content = _s(fields["content"])
    calls = fields["tool_calls"].get("value") if isinstance(fields["tool_calls"].get("value"), list) else []
    usage, timings = r.get("usage") or {}, r.get("timings") or {}
    sep = s34.SEP
    text = reasoning + sep + content + sep + (s34.tool_calls_text(calls) if calls else "")
    ct = usage.get("completion_tokens")
    return {"text": text, "role": msg.get("role"), "reasoning": reasoning, "content": content, "tool_calls": calls,
            "fields": fields, "raw_sha256": {"text": sha256_bytes(text.encode("utf-8")),
                                             **{f: rep_sha(fields[f]) for f in RAW_FIELDS}},
            "finish_reason": ch.get("finish_reason"), "completion_tokens": ct if isinstance(ct, int) else None,
            "prompt_tokens": usage.get("prompt_tokens"),
            "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "draft": {k: timings.get(k) for k in ("draft_kind", "draft_rounds", "draft_n", "draft_n_accepted")},
            "wall_s": wall, "response_id": r.get("id") if isinstance(r.get("id"), str) else None}


def bracket_problems(res: dict, pids: list, worker_pid) -> list:
    """The abort rules for one request: a changed worker pid or a malformed response."""
    p = [f"worker pid changed {worker_pid} -> {[x for x in pids if x != worker_pid]}"] if any(x != worker_pid for x in pids) else []
    p += [f"malformed response: {x}" for x in s34.answer_problems(res)]
    if res.get("finish_reason") and res.get("finish_reason") not in VALID_FINISH:
        p.append(f"malformed response: finish_reason {res.get('finish_reason')!r} not in {list(VALID_FINISH)}")
    pt = res.get("prompt_tokens")
    if not (isinstance(pt, int) and not isinstance(pt, bool) and pt > 0):
        p.append(f"malformed response: prompt_tokens {pt!r}")
    if not (res.get("reasoning") or res.get("content") or res.get("tool_calls")):     # v0.4 (GLM 3)
        p.append("malformed response: no reasoning, no content and no tool call")
    return p


def post_chat(base: str, rid: str, headers: dict, body: dict, timeout: float) -> tuple[dict, str, float]:
    """POST one non-streamed chat completion; (reply, sha256 of the bytes sent, wall s). Any HTTP / transport error is a
    Transport (the run aborts, never grades)."""
    import urllib.error
    import urllib.request
    data = json.dumps(body).encode()
    req = urllib.request.Request(base + "/v1/chat/completions", data=data, method="POST",
                                 headers={"content-type": "application/json", **headers})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            doc = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise Transport(f"HTTP {e.code} on {rid}: {e.read()[:300]!r}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Transport(f"{type(e).__name__} on {rid}: {e}") from e
    return doc, sha256_bytes(req.data), round(time.perf_counter() - t0, 3)


# ---- v0.4 (Sol 1, GLM scope): served code = proven code
_CODE = ("import importlib.util as u, json, sys\n"
         "def o(m):\n"
         "    try:\n        s = u.find_spec(m)\n    except Exception:\n        return None\n"
         "    if s is None:\n        return None\n"
         "    return s.origin or next(iter(s.submodule_search_locations or []), None)\n"
         "print(json.dumps({'prefix': sys.prefix, 'origins': {m: o(m) for m in ('mlx_vlm', 'mlx_serve')}}))\n")


def code_of(exe: str, env: dict, cwd) -> dict:
    """{prefix, origins} as `exe` resolves the fork packages with `env` in `cwd` (find_spec only; nothing imported)."""
    try:
        r = subprocess.run([exe, "-c", _CODE], env=dict(env), cwd=str(cwd or "/"), capture_output=True, text=True,
                           timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"cannot resolve the fork packages with {portable(exe)}: {type(e).__name__}") from e
    if r.returncode != 0:
        raise Refused(f"resolving the fork packages with {portable(exe)} failed (rc {r.returncode})")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as e:
        raise Refused(f"unreadable package resolution from {portable(exe)}") from e


def clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in OVERRIDE_VARS and not k.startswith("UV_")}


def code_problems(who: str, code, wt: Path) -> list:
    """The interpreter prefix is the arm's .venv and mlx_vlm / mlx_serve resolve inside the arm's src/ checkouts."""
    if not isinstance(code, dict):
        return [f"{who}: no served-code evidence"]
    p = []
    if os.path.realpath(str(code.get("prefix") or "")) != os.path.realpath(wt / ".venv"):
        p.append(f"{who} runs the interpreter of {portable(code.get('prefix'))}, not the arm's .venv")
    return p + s34.import_problems(who, code.get("origins") or {}, wt, FORK_MODULES)


def env_override_problems(who: str, env, wt: Path, hook: bool = False) -> list:
    """No uv project / environment or PYTHONPATH override; VIRTUAL_ENV absent or the arm's own .venv (as `uv run` sets it).
    v0.5: `hook` (--apc-candidate) allows PYTHONPATH that is exactly the prefill-cuts hook directory."""
    if env is None:
        return [f"{who} environment unreadable"]
    allowed = hook and not pythonpath_problems(who, env)
    p = [f"{who} environment carries {k} (an override of the arm's code)" for k in ("UV_PROJECT", "UV_PROJECT_ENVIRONMENT",
                                                                                   "PYTHONPATH") if k in env
         and not (k == "PYTHONPATH" and allowed)]
    ve = env.get("VIRTUAL_ENV")
    if ve is not None and os.path.realpath(ve) != os.path.realpath(wt / ".venv"):
        p.append(f"{who} environment carries VIRTUAL_ENV={portable(ve)} (not the arm's .venv)")
    return p


def served_code_check(live, who: str, facts: dict, wt: Path, hook: bool = False) -> None:
    """Abort unless the running process `who` serves the arm's own code."""
    fn = getattr(live, "process_code", None)
    if not callable(fn):
        raise Abort(f"{who}: the live offers no served-code evidence (process_code)")
    try:
        code = fn(who, facts)
    except Refused as e:
        raise Abort(f"{who}: {e}") from e
    bad = env_override_problems(who, facts.get("env"), wt, hook) + code_problems(who, code, wt)
    if bad:
        raise Abort("; ".join(bad))


def proof_pin_problems(pins: dict, parm: dict, arm: str) -> list:
    """v0.4 (GLM 1): each submodule's gitlink and checkout equal the proof's gitlink for this arm."""
    p = []
    want = parm.get("gitlinks") or {}
    for sub, _ in SUBMODULES:
        got = (pins.get("submodules") or {}).get(sub) or {}
        for k in ("gitlink", "checked_out"):
            if got.get(k) != want.get(sub):
                p.append(f"{arm} {sub} {k} {str(got.get(k))[:12]} is not the proven gitlink {str(want.get(sub))[:12]}")
    return p


def precondition_problems(res: dict) -> list:
    """Recorded, never an abort: compare makes the model INCONCLUSIVE."""
    c = res.get("cached_tokens")
    if not isinstance(c, int) or isinstance(c, bool):
        return [f"missing field usage.prompt_tokens_details.cached_tokens ({c!r})"]
    return [] if c == 0 else [f"cached_tokens {c} > 0 (APC off: a cold request must report 0)"]


def kv_flags(argv: list) -> dict:
    out = {}
    argv = list(argv or [])
    for i, tok in enumerate(argv):
        if not (isinstance(tok, str) and tok.startswith("--")):
            continue
        name = tok.split("=", 1)[0]
        if not any(k in name for k in ("kv", "tq4", "prefill", "draft", "attention", "mtp")):
            continue
        if "=" in tok:
            out[name] = tok.split("=", 1)[1]
        elif i + 1 < len(argv) and not str(argv[i + 1]).startswith("--"):
            out[name] = argv[i + 1]
        else:
            out[name] = True
    return out


def runtime_report(argv: list, health: dict) -> dict:
    """The worker's runtime report: its draft kind and KV / attention flags (argv) and its own /health."""
    return {"draft_kind": flag_value(argv, "--draft-kind") or "off", "kv": kv_flags(argv), "health": scrub(health)}


def apc_env_problems(who: str, env, want: dict) -> list:
    """v0.5: the APC candidate's process carries exactly the APC environment (names and values)."""
    got = {k: (env or {}).get(k) for k in s34.apc_vars(env)}
    return [] if got == want else [f"{who} APC variables {sorted(got)} are not exactly {sorted(want)} with their values"]


def apc_pool_problems(health, metrics, keys: dict) -> list:
    """v0.5: the worker serves the serial APC pool at the proven keys."""
    from bench import m87_s1_served as S1  # noqa: E402  lazy
    serial = S1.apc_block_of(metrics).get("serial")
    if not (isinstance(health, dict) and health.get("apc_enabled") is True and isinstance(serial, dict)):
        return ["worker reports no serial APC pool (apc_enabled / apc.serial)"]
    p = []
    if serial.get("max_hot") != keys.get("apc_max_hot"):
        p.append(f"serial max_hot {serial.get('max_hot')!r} != the proven {keys.get('apc_max_hot')!r}")
    if serial.get("memory_limit_bytes") != int(float(keys.get("apc_memory_limit_gb") or 0) * (1 << 30)):
        p.append(f"serial memory_limit_bytes {serial.get('memory_limit_bytes')!r} != {keys.get('apc_memory_limit_gb')} GiB")
    return p


def worker_problems(w: dict, spec: dict, st_pid, apc_env_want: dict | None = None) -> list:
    argv = w.get("argv") or []
    p = []
    if flag_value(argv, "--model") != spec["hf_path"]:
        p.append(f"worker --model {flag_value(argv, '--model')!r} != registry hf_path {spec['hf_path']!r}")
    if (flag_value(argv, "--draft-kind") or "off") != (spec.get("draft_kind") or "off"):
        p.append(f"worker --draft-kind {flag_value(argv, '--draft-kind')!r} != registry {spec.get('draft_kind')!r}")
    env = w.get("env") or {}
    if env.get("MLX_VLM_CACHE_SESSION_MAX") != "1":
        p.append(f"worker MLX_VLM_CACHE_SESSION_MAX={env.get('MLX_VLM_CACHE_SESSION_MAX')!r}")
    if apc_env_want is None:
        p += [f"worker environment carries {k}" for k in s34.apc_vars(env)]
    else:
        p += apc_env_problems("worker", env, apc_env_want)
    if st_pid != w.get("pid"):
        p.append(f"router worker status pid {st_pid!r} != the worker listening ({w.get('pid')})")
    return p


def power_record(live) -> dict:
    pw = live.power()
    return {**pw, "ac_140w": pw.get("wattage_w") == 140, "battery_ok": isinstance(pw.get("battery_pct"), int)
            and pw["battery_pct"] >= 80, "policy": "recorded, never a refusal (identity is not a rate)"}


def test_suites() -> list:
    """CPU test suites beside the leg (C469): pytest processes other than this one."""
    try:
        import psutil  # lazy
    except ImportError as e:
        return [{"error": f"unobservable: {type(e).__name__}"}]
    out = []
    for q in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = q.info.get("cmdline") or []
            if q.info["pid"] != os.getpid() and any("pytest" in str(c) for c in cmd):
                out.append({"pid": q.info["pid"], "cmd": scrub(" ".join(map(str, cmd)))[:160]})
        except (psutil.Error, KeyError, TypeError):
            continue
    return out


class Watch(threading.Thread):
    """The AGENTS run daemon: every WATCH_EVERY_S a tick (progress, mean ETA vs the estimate, errors, finish reasons,
    tokens, power, test suites beside the leg), printed as `R1ID WATCH {json}` and kept in `ticks`."""

    def __init__(self, total: int, estimate_s: float, label: str, power_fn=s34.power_state, suites_fn=None):
        super().__init__(daemon=True)
        self.total, self.estimate_s, self.label = total, estimate_s, label
        self.rows, self.errors, self.ticks = [], 0, []
        self.power_fn, self.suites_fn = power_fn, suites_fn or test_suites
        self.t0, self.stop = time.time(), threading.Event()

    def tick(self) -> dict:
        done, el = len(self.rows), time.time() - self.t0
        eta = (el / done) * (self.total - done) if done else None
        fin: dict = {}
        for r in self.rows:
            fin[str(r.get("finish_reason"))] = fin.get(str(r.get("finish_reason")), 0) + 1
        toks = [r["completion_tokens"] for r in self.rows if isinstance(r.get("completion_tokens"), int)]
        projected = el + eta if eta is not None else None
        t = {"label": self.label, "at": s34.now(), "done": done, "total": self.total, "elapsed_min": round(el / 60, 1),
             "eta_mean_min": None if eta is None else round(eta / 60, 1),
             "estimate_min": round(self.estimate_s / 60, 1),
             "projected_vs_estimate": None if projected is None or not self.estimate_s else round(projected / self.estimate_s, 2),
             "errors": self.errors, "finish": fin, "tokens_mean": round(sum(toks) / len(toks)) if toks else 0,
             "tokens_max": max(toks) if toks else 0, "power": self.power_fn(), "test_suites": self.suites_fn()}
        self.ticks.append(t)
        emit("WATCH", t)
        return t

    def run(self):
        while not self.stop.wait(WATCH_EVERY_S):
            self.tick()


class _ServedCode:
    """v0.4 (Sol 1 / GLM scope) evidence: the arm environment's and a running process's interpreter prefix and fork
    package origins; and the sha of the bytes each chat posted (Sol 5)."""
    last_sent_sha256 = None

    def arm_code(self) -> dict:
        exe = self.wt / ".venv" / "bin" / "python"
        if not exe.exists():
            raise Refused(f"arm environment: {portable(exe)} does not exist (uv sync --frozen in the arm worktree)")
        try:
            return code_of(str(exe), clean_env(), self.wt)
        except Refused as e:
            raise Refused(f"arm environment: {e}") from e

    def process_code(self, who: str, facts: dict) -> dict:
        env = facts.get("env")
        if env is None:
            raise Refused(f"{who} environment unreadable")
        return code_of(s34.interpreter_of(facts.get("argv") or [], facts.get("cwd")), env, facts.get("cwd"))

    def chat(self, rid: str, headers: dict, body: dict, timeout: float) -> dict:
        doc, self.last_sent_sha256, wall = post_chat(self.chat_base, rid, headers, body, timeout)
        return parse_completion(doc, rid, wall)


class RouterLive(_ServedCode, W.Live):
    """`m86_w4_served.Live` launching `uv run --project . mlx-serve start` with the uv / venv / PYTHONPATH overrides cleared
    after `.env` (Sol 1); replies parsed by the shared presence-keeping parser (Sol 7)."""
    unset_after_env = OVERRIDE_VARS
    uv_run = UV_RUN
    chat_base = s34.ROUTER


class ApcRouterLive(RouterLive):
    """v0.5: the APC candidate's router (launched with the APC environment) plus the worker's /metrics, the pool reset and
    the worker log, as stage 1's `M87Live` reads them."""

    def worker_metrics(self) -> dict:
        from bench import m87_s1_served as S1  # noqa: E402  lazy
        return S1.M87Live.worker_metrics(self)

    def cache_reset(self) -> dict:
        from bench import m87_s1_served as S1  # noqa: E402  lazy
        return S1.M87Live.cache_reset(self)

    def log_size(self, path):
        return s34.log_size(path)

    def log_window(self, path, start, end) -> str:
        return s34.log_window(path, start, end)

    def sleep(self, s: float) -> None:
        time.sleep(s)


def _expand(tok: str, env: dict) -> str:
    def sub(m):
        k = m.group(1) or m.group(2)
        if k not in env:
            raise Refused(f"runserver.sh task block uses ${k}, which it does not define")
        return env[k]
    return re.sub(r"\$\{(\w+)\}|\$(\w+)", sub, tok)


def task_launch_argv(wt, task_id: str) -> list:
    """v0.4 (Sol 2): the task server's argv as the arm's `runserver.sh` defines it -- its `VAR="value"` assignments, the
    backslash-continued `uv run python -u -m mlx_vlm.server` block up to its redirection, `$TASK_MODEL` = the OWUI task id;
    the tokens after `uv run`. Refuses unless it listens on 127.0.0.1:8092."""
    text = (Path(wt) / "runserver.sh").read_text()
    env = {"TASK_MODEL": task_id}
    for m in re.finditer(r'^(?:export\s+)?([A-Z_][A-Z0-9_]*)="([^"$`]*)"\s*$', text, re.M):
        env.setdefault(m.group(1), m.group(2))
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines) if re.match(r"\s*uv run python -u -m mlx_vlm\.server\b", ln)]
    if len(starts) != 1:
        raise Refused(f"runserver.sh: {len(starts)} task-server blocks (`uv run python -u -m mlx_vlm.server`), need one")
    block, i = [], starts[0]
    while True:
        ln = lines[i]
        cont = ln.rstrip().endswith("\\")
        block.append(ln.rstrip()[:-1] if cont else ln)
        if not cont:
            break
        i += 1
        if i >= len(lines):
            raise Refused("runserver.sh: the task-server block ends inside a continuation")
    cmd = " ".join(block)
    cut = re.search(r"\s(?:&>|>|2>|&\s*$|&\s)", cmd + " ")
    toks = [_expand(t, env) for t in shlex.split(cmd[:cut.start()] if cut else cmd)]
    if toks[:2] != ["uv", "run"]:
        raise Refused(f"runserver.sh task block does not start with `uv run`: {toks[:3]}")
    argv = toks[2:]
    if flag_value(argv, "--host") != TASK_HOST or flag_value(argv, "--port") != str(TASK_PORT):
        raise Refused(f"runserver.sh task server listens on {flag_value(argv, '--host')}:{flag_value(argv, '--port')}, "
                      f"not {TASK_HOST}:{TASK_PORT}")
    if flag_value(argv, "--model") != task_id:
        raise Refused(f"runserver.sh task server --model {flag_value(argv, '--model')!r} != {task_id!r}")
    return argv


def runserver_flags(argv: list) -> dict:
    """{--flag: value or True} of an argv (the comparison the task owner check makes)."""
    out = {}
    for i, tok in enumerate(argv):
        if isinstance(tok, str) and tok.startswith("--"):
            name, eq, val = tok.partition("=")
            out[name] = val if eq else (argv[i + 1] if i + 1 < len(argv) and not str(argv[i + 1]).startswith("--") else True)
    return out


class TaskLive(_ServedCode, W.Live):
    """The task model's standalone server (`runserver.sh`: `mlx_vlm.server` on 127.0.0.1:8092), launched from the arm
    worktree with the argv runserver.sh defines (v0.4, Sol 2); everything a unit test replaces. One launch = one worker
    process."""
    chat_base = TASK_BASE

    def __init__(self, wt: Path, spec: dict, launch_argv: list, log_path: Path):
        self.wt, self.spec, self.launch_argv, self.log_path = wt, spec, list(launch_argv), log_path
        self.worker_port = TASK_PORT
        self.proc = None
        self.prov = s34._prov()

    def ports_busy(self) -> list:
        busy = []
        for port in (ROUTER_PORT, TASK_PORT):
            if self.prov._port_listener_pids(port):
                busy.append(f":{port}")
        return busy

    def argv(self) -> list:
        return [*UV_RUN.split(), *self.launch_argv]

    def launch(self) -> dict:
        drop = ("MLX_SERVE_CONFIG", "MLX_VLM_CACHE_SESSION_MAX") + OVERRIDE_VARS
        env = {k: v for k, v in os.environ.items() if k not in drop and k not in s34.apc_vars(os.environ)}
        script = ("set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset " + " ".join(OVERRIDE_VARS)
                  + " APC_ENABLED MLX_VLM_SERIAL_TEXT_APC; export HF_HOME=\"$HOME/.cache/huggingface\"; UV_FROZEN=1 exec "
                  + " ".join(shlex.quote(x) for x in self.argv()))
        argv = [str(self.wt / "scripts" / "clean_agent_env.sh"), "zsh", "-c", script]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(argv, cwd=str(self.wt), env=env, stdout=log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        log.close()
        return {"argv": scrub(argv), "pid": self.proc.pid, "log": portable(self.log_path)}

    def listening(self, timeout: float) -> bool:
        return s34.wait_until(lambda: (self.proc is None or self.proc.poll() is None)
                              and bool(self.prov._port_listener_pids(TASK_PORT)), timeout)

    def ready(self, timeout: float) -> bool:
        return s34.wait_until(lambda: (self.proc is None or self.proc.poll() is None)
                              and s34.http_get_status(TASK_BASE + "/health", 5) == 200, timeout)

    def listener_pid(self):
        pids = self.prov._port_listener_pids(TASK_PORT)
        return pids[0] if len(pids) == 1 else tuple(pids)

    def owner(self) -> dict:
        pid = self.listener_pid()
        if not isinstance(pid, int):
            raise Abort(f"expected one listener on :{TASK_PORT}, found {pid}")
        return self.prov._process_facts(pid)

    def worker_health(self) -> dict:
        return self._get(TASK_BASE + "/health")

    def _port_free(self) -> bool:
        try:
            return not self.prov._port_listener_pids(TASK_PORT)
        except OSError:
            return False

    def stop(self) -> dict:
        return self.stop_launch()


def task_owner_problems(owner: dict, wt: Path, descends: bool, spec: dict, launch_argv: list) -> list:
    p = []
    env = owner.get("env")
    if env is None:
        return ["task server environment unreadable"]
    if not descends:
        p.append(f"task server pid {owner.get('pid')} is not the process this run launched")
    if os.path.realpath(owner.get("cwd") or "") != os.path.realpath(wt):
        p.append(f"task server cwd {portable(owner.get('cwd'))} is not the arm worktree")
    p += [f"task server environment carries {k} (APC variables must be absent)" for k in s34.apc_vars(env)]
    if "PYTHONPATH" in env:
        p.append("task server environment carries PYTHONPATH")
    agent = sorted(k for k in env if k.startswith(("CLAUDE", "ANTHROPIC_")))
    if agent:
        p.append(f"task server environment carries {len(agent)} agent-session variable(s)")
    argv = owner.get("argv") or []
    if flag_value(argv, "--model") != spec["hf_path"]:
        p.append(f"task server --model {flag_value(argv, '--model')!r} != {spec['hf_path']!r}")
    # v0.4 (Sol 2): every flag of the runserver.sh launch, with its value, is in the running server's argv
    got, want = runserver_flags(argv), runserver_flags(launch_argv)
    for k, v in want.items():
        if got.get(k) != v:
            p.append(f"task server {k} {got.get(k)!r} != runserver.sh {v!r}")
    if "mlx_vlm.server" not in argv:
        p.append("task server is not `-m mlx_vlm.server`")
    return p


def preflight(a) -> dict:
    """Everything checked before a launch (refusals, rc 2)."""
    out = Path(a.out)
    for p in (out, out.with_name(out.name + ".aborted.json"), out.with_name(out.name + ".raw.json"),
              out.with_name(out.name + ".aborted.raw.json")):
        if p.exists():
            raise Refused(f"{p} exists (an arm record is never overwritten)")
    wt = Path(a.arm_worktree).resolve()
    registry = wt / REGISTRY
    fdoc, fsha = load_fixtures(a.fixtures)
    proof, proof_sha = load_json_sha(a.proof)
    if proof.get("schema") != SCHEMA_PROOF or proof.get("status") != "ok":
        raise Refused(f"{a.proof}: not an ok {SCHEMA_PROOF} proof")
    arm = a.arm
    parm = (proof.get("arms") or {}).get(arm)
    if not parm:
        raise Refused(f"--arm {arm!r} is not a proven arm ({sorted(proof.get('arms') or {})})")
    pins = s34.arm_pins(wt)
    if pins["head"] != parm.get("head"):
        raise Refused(f"arm worktree HEAD {pins['head'][:12]} is not the proven {arm} head {str(parm.get('head'))[:12]}")
    bad = proof_pin_problems(pins, parm, arm)
    if bad:
        raise Refused("; ".join(bad))
    apc = proof.get("apc_candidate")       # v0.5: an APC-alone candidate, stated in the proof and on the command line
    cand = bool(apc) and arm == apc.get("label")
    if bool(getattr(a, "apc_candidate", False)) != bool(apc):
        raise Refused(f"--apc-candidate goes with a proof of an APC candidate ({(apc or {}).get('label')!r}), on both "
                      f"arms (the prefill cuts are measured on both), and only with it")
    if bool(fdoc.get("apc_candidate")) != bool(apc):
        raise Refused("fixtures frozen with --apc-candidate go with an APC candidate proof, and only with it")
    reg_sha = sha256_file(registry)
    frozen_reg = proof.get("registry_sha256") if cand else reg_sha
    if reg_sha != parm.get("registry_sha256") or frozen_reg != (fdoc.get("registry") or {}).get("sha256"):
        raise Refused(f"{REGISTRY} of the arm worktree differs from the proven / frozen registry")
    if fdoc.get("base") != proof.get("base"):
        raise Refused(f"fixtures were frozen on {str(fdoc.get('base'))[:12]}, the arms branch from {str(proof.get('base'))[:12]}")
    frozen = {m["model"]: m for m in fdoc["models"]}
    names = [x for x in (a.models or "").split(",") if x] or list(frozen)
    unknown = [x for x in names if x not in frozen]
    if unknown:
        raise Refused(f"--models {unknown} are not frozen models")
    if len(set(names)) != len(names):
        raise Refused(f"--models repeats a model: {names}")
    kinds = {frozen[x]["kind"] for x in names}
    if cand and [x for x in names if x not in (apc.get("keys") or {})]:
        raise Refused(f"--models {[x for x in names if x not in apc['keys']]} carry no APC keys in the candidate registry")
    if "task" in kinds and len(names) != 1:
        raise Refused("the task model runs alone (its own server, not the router): one `run` with --models <task model>")
    limit = getattr(a, "limit", None)
    if limit is not None and (limit < 1 or len(names) != 1):
        raise Refused("--limit (smoke) needs N >= 1 and exactly one model")
    for script in ("clean_agent_env.sh", "stack_stop.sh"):
        if not (wt / "scripts" / script).is_file():
            raise Refused(f"arm worktree lacks scripts/{script}")
    import yaml  # lazy
    doc = yaml.safe_load(registry.read_text())
    plan = []
    for x in names:
        m = frozen[x]
        sel = select(m["fixtures"], limit)
        plan.append({"spec": {k: m[k] for k in ("model", "kind", "hf_path", "cap", "vision", "draft_kind")},
                     "p1": sel, "p2": repeats(sel)})
    pre = {"arm": arm, "out": out, "wt": wt, "registry": registry, "fixtures": fdoc, "fixtures_sha256": fsha,
           "proof_sha256": proof_sha, "proof": proof, "pins": pins, "doc": doc, "plan": plan, "limit": limit,
           "kind": kinds.pop(), "apc": dict(apc) if cand else None, "cuts": cuts_facts() if apc else None}
    if apc and pre["kind"] != "router":
        raise Refused("--apc-candidate runs router models (the task model stays without APC)")
    if pre["kind"] == "task":
        ms = wt / "openwebui-init" / "model_settings.json"
        tid = json.loads(ms.read_text()).get("task_model_id") if ms.is_file() else names[0]
        if tid != names[0]:
            raise Refused(f"openwebui-init/model_settings.json task_model_id {tid!r} != the task model {names[0]!r}")
        pre["task_argv"] = task_launch_argv(wt, tid)
    return pre


def _row(arm, k, spec, fx, res, s0, s1, session, sent_sha):
    ident = identity(res)
    return {"fixture": fx["id"], "kind": fx["kind"], "bench": fx["bench"], "process": k, "session": session,
            "body_sha256": fx["body_sha256"], "sent_body_sha256": sent_sha, "identity": ident,
            "identity_sha256": sha256_bytes(canon(ident)), "tool_calls": res["fields"]["tool_calls"],
            "cached_tokens": res.get("cached_tokens"), "draft": res.get("draft"), "status_pid": [s0, s1],
            "wall_s": res.get("wall_s"), "preconditions": []}


class Progress:
    def __init__(self, arm: str, total: int, watch: Watch):
        self.arm, self.total, self.done, self.watch = arm, total, 0, watch
        self.last_process = None          # the process record in flight (kept in an aborted record)

    def row(self, model: str, row: dict, res: dict) -> None:
        self.done += 1
        self.watch.rows.append(res)
        emit("PROGRESS", {"arm": self.arm, "model": model, "process": row["process"], "fixture": row["fixture"],
                          "done": self.done, "total": self.total, "finish_reason": res.get("finish_reason"),
                          "completion_tokens": res.get("completion_tokens"), "prompt_tokens": res.get("prompt_tokens"),
                          "cached_tokens": res.get("cached_tokens"), "wall_s": res.get("wall_s"),
                          "preconditions": row["preconditions"]})


def apc_seen(live, apc: dict, off0, res: dict, rid: str, attempt: int):
    """v0.5: the worker's lines for one request of the APC candidate: its route lines and its prefill cuts. A missing route
    line is a harness fault: None on the first attempt (the item is sent again), an abort on the second."""
    from bench import m87_s1_served as S1  # noqa: E402  lazy
    from bench import m87_s2_served as S2  # noqa: E402  lazy
    rsp = res.get("response_id")
    try:
        text = S2.log_text(live, apc["wlog"], off0, rsp, True)
    except S1.InstrumentFault as e:
        if attempt == 2:
            raise Abort(f"{rid}: harness fault twice: {e}") from e
        say(f"{rid}: harness fault (the item is sent again): {e}")
        return None
    captures = sorted(int(m.group(3)) for m in map(S1.STORE_RE.search, text.splitlines())
                      if m and m.group(1) == rsp and m.group(2) == "1" and m.group(5) == "prefill")
    return {"reset": True, "response_id": rsp, "routes": [x for x in S1.parse_routes(text) if x["request_id"] == rsp],
            "captures": captures}


def prefill_seen(live, wlog, off0) -> list:
    """v0.5: the cuts hook's lines of one request (waited for up to stage 2's route wait); none: an empty list, which is
    no evidence (the axis does not carry), never a fault."""
    from bench import m87_s2_served as S2  # noqa: E402  lazy
    deadline = time.monotonic() + S2.ROUTE_WAIT_S
    while True:
        try:
            got = parse_prefills(live.log_window(wlog, off0, live.log_size(wlog)))
        except (OSError, ValueError, Transport):
            got = []
        if got or time.monotonic() >= deadline:
            return got
        live.sleep(0.5)


def send_fixtures(live, arm, k, spec, fixtures, worker_pid, pid_fn, timeout_override, prog, prec, raw, apc=None,
                  cuts=None) -> None:
    for fx in fixtures:
        session = f"r1id-{arm}-{spec['model']}-p{k}-{fx['id']}-{time.time_ns()}"
        rid = f"{spec['model']}/{fx['id']}/p{k}"
        # v0.4 (Sol 5): the bytes posted are json.dumps of the frozen body; the send boundary reports their sha
        wire = json.dumps(fx["body"]).encode()
        if sha256_bytes(canon(json.loads(wire))) != fx["body_sha256"]:
            raise Abort(f"{rid}: the body to be sent does not hash to the frozen body_sha256")
        for attempt in (1, 2):
            if apc is not None:             # v0.5: the pool emptied before every request of the APC candidate
                live.cache_reset()
            if cuts is not None:
                off0 = live.log_size(cuts["wlog"])
            h0 = live.worker_health()
            s0 = pid_fn()
            live.last_sent_sha256 = None
            res = live.chat(rid, {SESSION_HEADER: session}, fx["body"], timeout_override or fx["timeout_s"])
            sent = getattr(live, "last_sent_sha256", None)
            if sent != sha256_bytes(wire):
                raise Abort(f"{rid}: sent bytes sha256 {str(sent)[:12]} is not the frozen body's {sha256_bytes(wire)[:12]}")
            h1 = live.worker_health()
            s1 = pid_fn()
            seen = None if apc is None else apc_seen(live, apc, off0, res, rid, attempt)
            if apc is None or seen is not None:
                break
        row = _row(arm, k, spec, fx, res, s0, s1, session, sent)
        if apc is not None:
            row["apc"] = seen
        if cuts is not None:                # v0.5: the measured prefill cuts and kernel routes of this request
            row["prefills"] = prefill_seen(live, cuts["wlog"], off0)
            try:                            # a worker without route counters records none: no kernel evidence
                row["kernels"] = W.delta(W.route_counts_of(h0), W.route_counts_of(h1))
            except Abort:
                row["kernels"] = None
        prec["rows"].append(row)
        raw[f"{spec['model']}|{k}|{fx['id']}"] = raw_fields(res)
        probs = bracket_problems(res, [s0, s1], worker_pid)
        if probs:
            raise Abort(f"{rid}: " + "; ".join(probs))
        row["preconditions"] = precondition_problems(res)
        prog.row(spec["model"], row, res)


def router_process(live, k, arm, spec, fixtures, timeout_override, prog, prior_pids, raw, apc=None, cuts=None) -> dict:
    live.post("/v1/models/load", {"model": spec["model"], "keep_alive": "240m"}, LOAD_TIMEOUT)
    w = live.worker_facts()
    health = live.worker_health()
    st_pid = W.status_pid(live.router_status())
    bad = worker_problems(w, spec, st_pid, None if apc is None else apc["env"])
    if apc is not None:                     # v0.5: the serial pool at the proven keys; the worker log of this model
        from bench import m87_s2_served as S2  # noqa: E402  lazy
        bad += apc_pool_problems(health, live.worker_metrics(), apc["keys"][spec["model"]])
        apc = dict(apc, wlog=S2.worker_log(apc.get("router_env"), None, spec["model"]))
    if cuts is not None:                    # v0.5: the hook on the worker's PYTHONPATH; the worker log of this model
        from bench import m87_s2_served as S2  # noqa: E402  lazy
        bad += pythonpath_problems("worker", w.get("env"))
        cuts = dict(cuts, wlog=S2.worker_log(cuts.get("router_env"), None, spec["model"]))
    if w.get("pid") in prior_pids:
        bad.append(f"worker pid {w.get('pid')} is the earlier process's (no fresh worker)")
    if bad:
        raise Abort("; ".join(bad))
    served_code_check(live, "worker", w, live.wt, cuts is not None)
    prec = {"process": k, "worker": {"pid": w["pid"], "argv": scrub(w.get("argv")), "cwd": portable(w.get("cwd"))},
            "runtime_report": runtime_report(w.get("argv"), health), "rows": [], "loaded_at": s34.now()}
    say(f"{arm} {spec['model']} process {k}: worker pid {w['pid']} runtime {prec['runtime_report']['kv']}")
    try:
        send_fixtures(live, arm, k, spec, fixtures, w["pid"], lambda: W.status_pid(live.router_status()),
                      timeout_override, prog, prec, raw, apc, cuts)
    finally:
        prog.last_process = prec
    live.post("/v1/models/unload", {"model": spec["model"]}, 120)
    if not live.worker_port_free(180):
        raise Abort(f"worker still listening after unload ({spec['model']} process {k})")
    prec["unloaded_at"] = s34.now()
    return prec


def task_process(live, k, arm, spec, fixtures, timeout_override, ready_timeout, prog, prior_pids, raw, task_argv) -> dict:
    launch = live.launch()
    prec = {"process": k, "launch": launch, "rows": []}
    try:
        if not live.listening(ready_timeout):
            raise Abort(f"no listener on :{TASK_PORT} from this launch within {ready_timeout} s")
        owner = live.owner()
        bad = task_owner_problems(owner, live.wt, live.descends(owner.get("pid")), spec, task_argv)
        if owner.get("pid") in prior_pids:
            bad.append(f"task server pid {owner.get('pid')} is the earlier process's")
        if bad:
            raise Abort("; ".join(bad))
        served_code_check(live, "task server", owner, live.wt)
        if not live.ready(ready_timeout):
            raise Abort(f"task server /health not 200 within {ready_timeout} s")
        health = live.worker_health()
        prec["worker"] = {"pid": owner["pid"], "argv": scrub(owner.get("argv")), "cwd": portable(owner.get("cwd"))}
        prec["runtime_report"] = runtime_report(owner.get("argv"), health)
        prec["loaded_at"] = s34.now()
        say(f"{arm} {spec['model']} process {k}: task server pid {owner['pid']}")
        send_fixtures(live, arm, k, spec, fixtures, owner["pid"], live.listener_pid, timeout_override, prog, prec, raw)
    finally:
        prog.last_process = prec
        st = live.stop()
        prec["stop"] = st
    if st.get("launch_pids_alive") != [] or not st.get("router_port_free"):
        raise Abort(f"stop did not free :{TASK_PORT} / this launch's processes: {st}")
    prec["unloaded_at"] = s34.now()
    return prec


def execute(pre: dict, live, timeout_override, ready_timeout: float, estimate_s=None, watch=None) -> tuple[int, dict, dict]:
    """Launch -> (router: M50) -> per model two processes -> stop. Returns (rc, record, raw sidecar)."""
    arm, wt = pre["arm"], pre["wt"]
    total = sum(len(p["p1"]) + len(p["p2"]) for p in pre["plan"])
    est = estimate_s if estimate_s is not None else sum(f["estimate_s"] for p in pre["plan"] for f in p["p1"] + p["p2"])
    rec = {"schema": SCHEMA_ARM, "arm": arm, "kind": pre["kind"], "worktree": portable(wt), "registry": portable(pre["registry"]),
           "registry_sha256": sha256_file(pre["registry"]), "pins": pre["pins"], "base": pre["proof"].get("base"),
           "gitlinks": (pre["proof"].get("gitlinks") or {}).get(arm), "instrument_defaults": instrument_defaults(),
           "fixtures_sha256": pre["fixtures_sha256"], "proof_sha256": pre["proof_sha256"],
           # v0.4.2 (Sol 10): the snapshot of every instrument file taken when the instrument loaded
           "instrument_sha256": INSTRUMENT["sha256"], "instrument": instrument_snapshot(INSTRUMENT["files"]),
           "smoke": pre["limit"] is not None, "limit": pre["limit"],
           "started": s34.now(), "power_start": power_record(live), "estimate_s": round(est, 1), "total_requests": total,
           "models": [], "status": "running"}
    apc, cuts = pre.get("apc"), pre.get("cuts")
    if cuts:                                # v0.5: the hook that measured the prefill cuts, by sha (both arms)
        rec["prefill_cuts"] = dict(cuts)
    if apc:                                 # v0.5: the candidate states what it differs in, and what read its lines
        from bench import m87_s1_served as S1  # noqa: E402  lazy
        from bench import m87_s2_served as S2  # noqa: E402  lazy
        rec["apc_candidate"] = {**apc, "stage2_instrument_sha256": S2.SCRIPT_SHA256,
                                "stage1_instrument_sha256": sha256_file(S1.__file__)}
    watch = watch or Watch(total, est, f"r1id/{arm}")
    prog = Progress(arm, total, watch)
    raw: dict = {}
    launched = owned = False
    rc = EXIT_OK
    try:
        if pre["kind"] == "router":
            rec["launch"] = live.launch()
            launched = True
            if not live.router_listening(ready_timeout):     # process facts only: no HTTP before M50 + ancestry
                raise Abort(f"no listener on :{ROUTER_PORT} from this launch within {ready_timeout} s")
            entry_blk = live.m50()
            if entry_blk.get("config_sha256") != rec["registry_sha256"]:
                raise Abort("M50: served config sha256 differs from the arm registry")
            owner = live.router_owner()
            bad = W.router_problems(owner, wt, live.descends(owner.get("pid")))
            if apc:                         # v0.5: exactly the APC environment instead of none
                bad = [x for x in bad if "APC variables must be absent" not in x]
                bad += apc_env_problems("router", owner.get("env"), apc["env"])
                apc = dict(apc, router_env=owner.get("env") or {})
            if cuts:                        # v0.5: exactly the cuts hook on PYTHONPATH (both arms)
                bad = [x for x in bad if x != "router environment carries PYTHONPATH"]
                bad += pythonpath_problems("router", owner.get("env"))
                cuts = dict(cuts, router_env=owner.get("env") or {})
            if bad:
                raise Abort("; ".join(bad))
            owned = True
            served_code_check(live, "router", owner, wt, bool(cuts))
            if not live.router_ready(ready_timeout):
                raise Abort(f"router /health not 200 within {ready_timeout} s")
            rec["router"] = {"entry": scrub(entry_blk), "pid": entry_blk.get("pid"),
                             "config_sha256": entry_blk.get("config_sha256"),
                             "env": {"MLX_VLM_CACHE_SESSION_MAX": (owner.get("env") or {}).get("MLX_VLM_CACHE_SESSION_MAX"),
                                     "apc_vars_present": s34.apc_vars(owner.get("env"))}}
            say(f"{arm}: router pid {entry_blk.get('pid')} owns :{ROUTER_PORT} on {portable(pre['registry'])}")
        watch.start()
        for p in pre["plan"]:
            spec = p["spec"]
            mrec = {"model": spec["model"], "kind": spec["kind"], "hf_path": spec["hf_path"], "power_start": power_record(live),
                    "fixtures": [f["id"] for f in p["p1"]], "repeated": [f["id"] for f in p["p2"]], "processes": []}
            rec["models"].append(mrec)
            pids: list = []
            for k, fixtures in ((1, p["p1"]), (2, p["p2"])):
                prog.last_process = None
                try:
                    if spec["kind"] == "router":
                        prec = router_process(live, k, arm, spec, fixtures, timeout_override, prog, pids, raw, apc,
                                              cuts)
                    else:
                        prec = task_process(live, k, arm, spec, fixtures, timeout_override, ready_timeout, prog, pids, raw,
                                            pre["task_argv"])
                except BaseException:
                    if prog.last_process is not None:
                        mrec["processes"].append(prog.last_process)
                    raise
                pids.append(prec["worker"]["pid"])
                mrec["processes"].append(prec)
        if pre["kind"] == "router":
            rec["router"]["exit"] = scrub(live.m50(entry_blk))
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
        say(f"ABORT {arm}: {type(e).__name__}: {e}")
    finally:
        watch.stop.set()
        if launched:
            try:      # verified ownership: the arm's stack_stop.sh; otherwise only this launch's processes
                rec["stop"] = live.stop() if owned else live.stop_launch()
            except Exception as e:  # noqa: BLE001
                rec["stop"] = {"error": f"{type(e).__name__}: {e}", "router_port_free": False, "launch_pids_alive": None}
            st = rec["stop"]
            if st.get("launch_pids_alive") != [] or (owned and not st.get("router_port_free")):
                if rc == EXIT_OK:
                    rec["status"], rec["abort"] = "aborted", f"stop did not free :{ROUTER_PORT} / this launch's processes: {st}"
                rc = EXIT_ABORT
        rec["watch"] = list(watch.ticks)
        rec["power_end"] = live.power()
        rec["finished"] = s34.now()
    if rc == EXIT_OK:
        try:
            pins_after = s34.arm_pins(wt)
        except Refused as e:
            pins_after = {"error": str(e)}
        drift = instrument_drift()           # v0.4.2 (Sol 10): the instrument files at exit are the loaded snapshot
        moved = (["arm worktree changed during the run"] if pins_after != pre["pins"] else []) + (
            proof_pin_problems(pins_after, pre["proof"]["arms"][arm], arm) if "error" not in pins_after else []) + (
            [f"instrument files changed during the run: {drift}"] if drift else [])
        if moved:
            rec["status"], rec["abort"] = "aborted", f"{'; '.join(moved)}: {str(pins_after)[:200]}"
            rc = EXIT_ABORT
    rawdoc = {"schema": SCHEMA_RAW, "arm": arm, "fixtures_sha256": pre["fixtures_sha256"], "rows": raw}
    return rc, scrub(rec), rawdoc


def cmd_run(a, live_factory=None) -> int:
    try:
        drift = instrument_drift()           # v0.4.2 (Sol 10): the files on disk are the instrument that loaded
        if drift:
            raise Refused(f"instrument files changed since the instrument loaded: {drift} (restart the run)")
        pre = preflight(a)
        if live_factory is not None:
            live = live_factory(pre)
        elif pre.get("cuts"):              # v0.5: both arms load the cuts hook; the candidate adds the APC environment
            live = ApcRouterLive(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                 {"PYTHONPATH": str(CUTS_HOOK), **((pre.get("apc") or {}).get("env") or {})})
        elif pre["kind"] == "router":
            live = RouterLive(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log")
        else:
            live = TaskLive(pre["wt"], pre["plan"][0]["spec"], pre["task_argv"], pre["wt"] / "logs" / "r1id_task_model_0.log")
        # v0.4 (GLM scope): the arm environment resolves the forks under the arm worktree's src/, before any launch
        if not callable(getattr(live, "arm_code", None)):
            raise Refused("arm environment: the live offers no served-code evidence (arm_code)")
        bad = code_problems("arm environment", live.arm_code(), pre["wt"])
        if bad:
            raise Refused("; ".join(bad))
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    est = a.estimate_h * 3600 if getattr(a, "estimate_h", None) else None
    rc, rec, rawdoc = execute(pre, live, a.timeout, a.ready_timeout, est)
    out = pre["out"]
    if rc == EXIT_OK:
        write_new(out, rec)
        write_new(out.with_name(out.name + ".raw.json"), rawdoc)
        say(f"arm {pre['arm']} recorded -> {out}")
    else:
        write_new(out.with_name(out.name + ".aborted.json"), rec)
        write_new(out.with_name(out.name + ".aborted.raw.json"), rawdoc)
        print(f"ABORTED: {rec.get('abort')}", file=sys.stderr)
    return rc


# ======================================================================================================= compare
def record_problems(rec: dict, arm: str, fdoc: dict, fsha: str, proof: dict, psha: str, smoke: bool) -> list:
    p = []
    if rec.get("schema") != SCHEMA_ARM or rec.get("status") != "complete":
        return [f"{arm}: schema {rec.get('schema')!r} status {rec.get('status')!r} (need a complete {SCHEMA_ARM})"]
    if rec.get("arm") != arm:
        p.append(f"{arm}: the record is arm {rec.get('arm')!r}")
    if rec.get("fixtures_sha256") != fsha:
        p.append(f"{arm}: recorded on other fixtures")
    if rec.get("proof_sha256") != psha:
        p.append(f"{arm}: recorded against another proof")
    if (rec.get("pins") or {}).get("head") != ((proof.get("arms") or {}).get(arm) or {}).get("head"):
        p.append(f"{arm}: record head is not the proven head")
    if bool(rec.get("smoke")) != smoke:
        p.append(f"{arm}: smoke={rec.get('smoke')!r} (compare {'--smoke' if smoke else 'without --smoke'})")
    if not rec.get("instrument_sha256"):
        p.append(f"{arm}: no instrument_sha256")
    if p:
        return p
    frozen = {m["model"]: m for m in fdoc["models"]}
    for m in rec.get("models") or []:
        name = m.get("model")
        if name not in frozen:
            p.append(f"{arm}: model {name!r} is not frozen")
            continue
        sel = select(frozen[name]["fixtures"], rec.get("limit"))
        want = {1: [f["id"] for f in sel], 2: [f["id"] for f in repeats(sel)]}
        procs = m.get("processes") or []
        if [x.get("process") for x in procs] != [1, 2]:
            p.append(f"{arm} {name}: processes {[x.get('process') for x in procs]} (need 1, 2)")
            continue
        if procs[0]["worker"]["pid"] == procs[1]["worker"]["pid"]:
            p.append(f"{arm} {name}: both processes ran in worker pid {procs[0]['worker']['pid']}")
        fx = {f["id"]: f for f in frozen[name]["fixtures"]}
        for x in procs:
            got = [r.get("fixture") for r in x.get("rows") or []]
            if got != want[x["process"]]:
                p.append(f"{arm} {name} process {x['process']}: rows {got} != {want[x['process']]}")
                continue
            for r in x["rows"]:
                where = f"{arm} {name} p{x['process']} {r['fixture']}"
                if r.get("body_sha256") != fx[r["fixture"]]["body_sha256"]:
                    p.append(f"{where}: body_sha256 is not the frozen body's")
                if r.get("sent_body_sha256") != sha256_bytes(json.dumps(fx[r["fixture"]]["body"]).encode()):   # Sol 5
                    p.append(f"{where}: sent_body_sha256 is not the sha of the frozen body as sent")
                ident = r.get("identity")
                if not isinstance(ident, dict) or tuple(sorted(ident)) != IDENTITY_KEYS:
                    p.append(f"{where}: identity fields {sorted(ident) if isinstance(ident, dict) else ident!r}")
                    continue
                if r.get("identity_sha256") != sha256_bytes(canon(ident)):
                    p.append(f"{where}: identity_sha256 does not hash its identity")
                tc = r.get("tool_calls")       # rows decide tool coverage: the stored call binds to its digest
                if not isinstance(tc, dict) or rep_sha(tc) != ident["tool_calls_sha256"]:
                    p.append(f"{where}: the row's tool_calls do not hash to its tool_calls_sha256")
                if not isinstance(r.get("preconditions"), list):
                    p.append(f"{where}: no preconditions list")
    return p


def apc_record_problems(apc: dict, label: str, today: list, cand: list) -> list:
    """v0.5: the candidate's records ran with the proven APC statement and every row carries its route evidence; today's
    records ran without one."""
    p = []
    if apc.get("label") != label:
        p.append(f"the proof's APC candidate is {apc.get('label')!r}, the compared arm is {label!r}")
    for rec, _ in today:
        if rec.get("apc_candidate"):
            p.append(f"{TODAY}: the record ran as an APC candidate")
    for rec, _ in cand:
        got = rec.get("apc_candidate") or {}
        if {k: got.get(k) for k in ("label", "keys", "env")} != {k: apc.get(k) for k in ("label", "keys", "env")}:
            p.append(f"{label}: the record's APC statement is not the proof's")
        for m in rec.get("models") or []:
            for x in m.get("processes") or []:
                for r in x.get("rows") or []:
                    if not isinstance(r.get("apc"), dict):
                        p.append(f"{label} {m.get('model')} p{x.get('process')} {r.get('fixture')}: no APC route evidence")
    # fix round (Sol 8): both arms ran with the prefill-cuts hook, one and the same by sha, and every row kept its lines
    hooks = set()
    for lbl, recs in ((TODAY, today), (label, cand)):
        for rec, _ in recs:
            pc = rec.get("prefill_cuts") or {}
            if not (pc.get("hook_sha256") and pc.get("module_sha256")):
                p.append(f"{lbl}: the record ran without the prefill-cuts hook (--apc-candidate on both arms)")
            hooks.add((pc.get("hook_sha256"), pc.get("module_sha256")))
            for m in rec.get("models") or []:
                for x in m.get("processes") or []:
                    for r in x.get("rows") or []:
                        if not isinstance(r.get("prefills"), list):
                            p.append(f"{lbl} {m.get('model')} p{x.get('process')} {r.get('fixture')}: no prefill-cuts "
                                     f"record")
    if len(hooks) > 1:
        p.append("the arms ran with different prefill-cuts hooks")
    return p


def raw_problems(rawdoc, rec: dict, arm: str) -> list:
    """A raw sidecar must hash to its rows' identity digests."""
    if rawdoc is None:
        return []
    if rawdoc.get("schema") != SCHEMA_RAW or rawdoc.get("fixtures_sha256") != rec.get("fixtures_sha256"):
        return [f"{arm}: raw sidecar schema / fixtures differ from its record"]
    p = []
    rows = rawdoc.get("rows") or {}
    for m in rec["models"]:
        for x in m["processes"]:
            for r in x["rows"]:
                key = f"{m['model']}|{x['process']}|{r['fixture']}"
                rf = rows.get(key)
                if rf is None:
                    p.append(f"{arm}: raw sidecar lacks {key}")
                    continue
                for fld in RAW_FIELDS:
                    rep = rf.get(fld)
                    if not isinstance(rep, dict) or rep_sha(rep) != r["identity"][f"{fld}_sha256"]:
                        p.append(f"{arm}: raw {key} {fld} does not hash to the row's digest")
    return p


def merge(recs: list, arm: str) -> dict:
    """{model: {m, raw, limit, worktree}} over one arm's records; a model in two records refuses."""
    out = {}
    for rec, rawdoc in recs:
        for m in rec["models"]:
            if m["model"] in out:
                raise Refused(f"{arm}: model {m['model']} is in two records")
            out[m["model"]] = {"m": m, "raw": (rawdoc or {}).get("rows") if rawdoc else None, "limit": rec.get("limit"),
                               "worktree": rec.get("worktree")}
    return out


def _rows(m: dict) -> dict:
    return {x["process"]: {r["fixture"]: r for r in x["rows"]} for x in m["processes"]}


def row_preconditions(r: dict) -> list:
    """v0.4 (Sol 6): derived from the row's own values, never its stored list."""
    return precondition_problems({"cached_tokens": r.get("cached_tokens")})


def first_offsets(raw_a, raw_b, model: str, fid: str, k: int = 1) -> dict:
    out = {}
    for fld in RAW_FIELDS:
        if raw_a is None or raw_b is None:
            out[fld] = None
            continue
        x = (raw_a.get(f"{model}|{k}|{fid}") or {}).get(fld) or dict(ABSENT)
        y = (raw_b.get(f"{model}|{k}|{fid}") or {}).get(fld) or dict(ABSENT)
        out[fld] = None if x == y else s34.first_diff(rep_text(x), rep_text(y))
    return out


def configuration(proc: dict, worktree) -> dict:
    """v0.4 (Sol 2): a process's served configuration -- the worker argv with the arm's own worktree path normalised, its
    predictor kind and its KV / attention / predictor flags."""
    wt = str(worktree or "")

    def norm(t):
        return t.replace(wt, "<ARM>") if wt and isinstance(t, str) else t
    argv = [norm(t) for t in (proc.get("worker") or {}).get("argv") or []]
    rr = proc.get("runtime_report") or {}
    # v0.4.2 (Sol 2): the worker's own runtime report (/health: predictor, KV / attention mode, context, parsers)
    def deep_norm(x):
        if isinstance(x, dict):
            return {k: deep_norm(v) for k, v in x.items()}
        if isinstance(x, list):
            return [deep_norm(v) for v in x]
        return norm(x)
    health = deep_norm(health_configuration(rr.get("health")))
    return {"argv": argv, "draft_kind": rr.get("draft_kind"), "kv": rr.get("kv"), "health": health}


def health_configuration(health) -> dict:
    """v0.4.2 (Sol 2): the configuration part of a worker's /health -- keys naming KV / attention / predictor / context /
    parser / batching / APC / adapter / the loaded model (HEALTH_CONFIG_KEYS), recursively without the volatile ones
    (HEALTH_VOLATILE_KEYS: status, readiness, preload / load progress, per-process route counts)."""
    def volatile(k):
        return any(v in str(k).lower() for v in HEALTH_VOLATILE_KEYS)

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in sorted(x.items()) if not volatile(k)}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    if not isinstance(health, dict):
        return {}
    return {k: strip(v) for k, v in sorted(health.items())
            if not volatile(k) and any(c in str(k).lower() for c in HEALTH_CONFIG_KEYS)}


def _flat(d, prefix=""):
    out = {}
    for k, v in (d or {}).items():
        if isinstance(v, dict) and v:
            out.update(_flat(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def without_apc_flags(argv: list, keys: dict) -> list:
    """v0.5: the argv without the APC flags that carry exactly the proven values (any other value stays: a difference)."""
    want = {APC_FLAGS[k]: v for k, v in keys.items()}
    out, i = [], 0
    while i < len(argv):
        t = argv[i]
        name, eq, val = t.partition("=") if isinstance(t, str) else (t, "", "")
        if name in want:
            v = val if eq else (argv[i + 1] if i + 1 < len(argv) else None)
            try:
                same = v is not None and float(v) == float(want[name])
            except (TypeError, ValueError):
                same = False
            if same:
                i += 1 if eq else 2
                continue
        out.append(t)
        i += 1
    return out


def configuration_differences(a: dict, b: dict, la: str, lb: str, apc_keys: dict | None = None) -> list:
    """v0.5: with `apc_keys` (b is the APC candidate) exactly b's APC flags at the proven values and the `apc` health keys
    are allowed to differ; nothing else."""
    out = []
    pa, pb = {x["process"]: x for x in a["m"]["processes"]}, {x["process"]: x for x in b["m"]["processes"]}
    for k in sorted(set(pa) & set(pb)):
        ca, cb = configuration(pa[k], a["worktree"]), configuration(pb[k], b["worktree"])
        if apc_keys is not None:
            cb["argv"] = without_apc_flags(cb["argv"], apc_keys)
            ca["health"], cb["health"] = ({h: v for h, v in c["health"].items() if "apc" not in str(h).lower()}
                                          for c in (ca, cb))
        if ca["draft_kind"] != cb["draft_kind"]:
            out.append(f"p{k} draft_kind: {la} {ca['draft_kind']!r} vs {lb} {cb['draft_kind']!r}")
        kva, kvb = ca["kv"] or {}, cb["kv"] or {}
        for f in sorted(set(kva) | set(kvb)):
            if kva.get(f) != kvb.get(f):
                out.append(f"p{k} {f}: {la} {kva.get(f)!r} vs {lb} {kvb.get(f)!r}")
        if ca["argv"] != cb["argv"]:
            out.append(f"p{k} worker argv: {la} {ca['argv']} vs {lb} {cb['argv']}")
        ha, hb = _flat(ca["health"]), _flat(cb["health"])
        for f in sorted(set(ha) | set(hb)):
            if ha.get(f) != hb.get(f):
                out.append(f"p{k} health {f}: {la} {ha.get(f)!r} vs {lb} {hb.get(f)!r}")
    return out


def tool_axis(fx: dict, rows_today: dict) -> dict:
    """v0.4 (Sol 8); v0.4.2 (Sol 6): covered when today's process-1 tool reply is a `function` call to the frozen tool whose
    JSON-object arguments carry every required parameter of the frozen schema (baseline only: r1 losing it is a
    difference, judged by identity)."""
    f = fx.get("tool")
    tfn = ((((f or {}).get("body") or {}).get("tools") or [{}])[0].get("function") or {}) if f else {}
    intended = tfn.get("name")
    required = list((tfn.get("parameters") or {}).get("required") or [])
    r = rows_today.get(1, {}).get("tool")
    if r is None:
        return {"status": "not_run", "intended": intended, "required": required, "observed": None}
    rep = r.get("tool_calls") or {}
    calls = rep.get("value") if rep.get("present") and isinstance(rep.get("value"), list) else []
    call = calls[0] if calls and isinstance(calls[0], dict) else {}
    fn = call.get("function") if isinstance(call.get("function"), dict) else {}
    observed = fn.get("name") if calls else None
    try:
        args = json.loads(fn.get("arguments")) if isinstance(fn.get("arguments"), str) else fn.get("arguments")
    except ValueError:
        args = None
    why = ([] if calls else ["no tool call"]) + ([f"type {call.get('type')!r}"] if calls and call.get("type") != "function"
                                                else [])
    if calls and observed != intended:
        why.append(f"called {observed!r}, not {intended!r}")
    if calls and not isinstance(args, dict):
        why.append("arguments are not a JSON object")
    elif calls:
        why += [f"required parameter {k!r} missing" for k in required if k not in args]
    covered = bool(intended) and not why
    return {"status": "covered" if covered else "uncovered", "intended": intended, "required": required,
            "observed": observed, "why": why}


def quoted_check(f, rows: dict, la: str, lb: str) -> dict:
    """v0.4.1 (Quoted): each arm's served prompt tokens equal recertify_request's count for that arm (else MISMATCH ->
    DIFFERENT `quoted-encoding`); the reply digests are a diagnostic only."""
    if f is None:
        return {"status": "NOT_FROZEN", "arms": {}}
    exp = f.get("expected_prompt_tokens") or {}
    if any(rows.get(x) is None for x in (la, lb)):
        return {"status": "NOT_RUN", "arms": {}, "expected": exp}
    arms = {}
    for lbl in (la, lb):
        pt = rows[lbl]["identity"]["prompt_tokens"]
        arms[lbl] = {"prompt_tokens": pt, "expected": exp.get(lbl), "match": pt == exp.get(lbl)}
    ia, ib = rows[la]["identity"], rows[lb]["identity"]
    digest_keys = [k for k in IDENTITY_KEYS if k != "prompt_tokens"]
    pre = [f"{lbl}: {w}" for lbl in (la, lb) for w in row_preconditions(rows[lbl])]
    # v0.4.2 (Sol 8): a count mismatch is DIFFERENT whatever the cache shows (prompt tokens precede the cache veto); a
    # PASS needs clean rows (cached_tokens == 0), else UNCLEAN -- no verdict effect, no carry-over
    status = "MISMATCH" if not all(v["match"] for v in arms.values()) else "UNCLEAN" if pre else "PASS"
    return {"status": status, "arms": arms,
            "expected_source": f.get("expected_source"),
            "preconditions": pre,
            "diagnostic": {"digests_equal": all(ia[k] == ib[k] for k in digest_keys),
                           "fields_differing": [k for k in digest_keys if ia[k] != ib[k]],
                           "identity": {la: ia, lb: ib},
                           "note": "diagnostic only: never an axis, never part of IDENTICAL, never counted for determinism"}}


def apc_served(r: dict) -> bool:
    """v0.5: the pool was emptied and the worker's route line names the request as a cold start of the pool: route
    `cold`, nothing restored (a request APC passed by, rejected or restored is not served cold by the pool)."""
    s = r.get("apc") or {}
    rt = (s.get("routes") or [None])[-1]
    return bool(s.get("reset")) and isinstance(rt, dict) and rt.get("route") == "cold" and rt.get("restored_tokens") == 0


def prefill_splits(r: dict):
    """v0.5 (Sol 8): the request's own prompt prefills as the hook measured them (the ones that start at 0: a later
    prefill, e.g. the replay of the answer, starts past the prompt), each as its chunk lengths plus the final prompt step
    (the served prompt length minus where the chunks end). None: no evidence (no line, an aborted or unparsed one)."""
    pts = (r.get("identity") or {}).get("prompt_tokens")
    own = [p for p in r.get("prefills") or [] if p.get("start") == 0]
    if not own or not isinstance(pts, int) or any(p.get("aborted") or not isinstance(p.get("end"), int)
                                                  or not isinstance(p.get("chunks"), list) for p in own):
        return None
    return [list(p["chunks"]) + [pts - p["end"]] for p in own]


def apc_axes(fx: dict, a: dict, b: dict, differing: list, config: list, tool: dict) -> dict:
    """v0.5 (D 1), per axis of the first pick. An axis carries over only if all hold, for every fixture of the axis and
    every process both arms observed: every answer equal; 0 tokens reused on both arms; the pool served the request
    (route `cold` after the reset); the prefill cuts measured on both arms equal (a missing list is no evidence); the
    kernel routes and the predictor equal as recorded; the served configuration differs in APC alone; and the fixture
    did what the axis is about by the instrument's own coverage checks (the tools fixture called the tool with its
    arguments; long context reached its certified length)."""
    ra, rb = _rows(a["m"]), _rows(b["m"])
    diff = {d["fixture"] for d in differing}
    axes: dict = {}
    for fid, f in fx.items():
        if f["kind"] not in ("quoted", "sensitivity"):
            axes.setdefault(AXES.get(f["bench"], f["bench"]), []).append(fid)
    out = {}
    for name, fids in axes.items():
        missing = [fid for fid in fids if fid not in ra.get(1, {}) or fid not in rb.get(1, {})]
        pairs = [(fid, k, ra[k][fid], rb[k][fid]) for k in sorted(set(ra) & set(rb)) for fid in fids
                 if fid in ra[k] and fid in rb[k]]
        reused = sorted({f"{fid} p{k}" for fid, k, x, y in pairs if x.get("cached_tokens") != 0 or y.get("cached_tokens") != 0})
        unserved = sorted({f"{fid} p{k}" for fid, k, _, y in pairs if not apc_served(y)})
        no_cuts = sorted({f"{fid} p{k}" for fid, k, x, y in pairs if prefill_splits(x) is None or prefill_splits(y) is None})
        cut_diff = {f"{fid} p{k}": {"today": prefill_splits(x), "candidate": prefill_splits(y)} for fid, k, x, y in pairs
                    if prefill_splits(x) is not None and prefill_splits(y) is not None and prefill_splits(x) != prefill_splits(y)}
        kernels = sorted({f"{fid} p{k}" for fid, k, x, y in pairs if x.get("kernels") is None or x.get("kernels") != y.get("kernels")})
        predictor = sorted({f"{fid} p{k}" for fid, k, x, y in pairs if x.get("draft") != y.get("draft")})
        longest = max((r["identity"].get("prompt_tokens") or 0 for _, _, x, y in pairs for r in (x, y)), default=None)
        cert = CERTIFIED_LENGTH.get(name)
        cover = ([f"the tool fixture did not call the tool as asked: {tool.get('why') or tool.get('status')}"]
                 if name == "tools" and tool.get("status") != "covered" else []) + \
                ([f"longest prompt {longest} below the certified {cert}"] if cert and (longest or 0) < cert else [])
        why = ([f"not observed in both arms: {missing}"] if missing else []) + \
              ([f"answers differ: {sorted(diff & set(fids))}"] if diff & set(fids) else []) + \
              ([f"tokens reused (not cold on both arms): {reused}"] if reused else []) + \
              ([f"not served cold by the pool (route line missing, passed by, rejected or restored): {unserved}"]
               if unserved else []) + \
              ([f"no measured prefill cuts (no evidence): {no_cuts}"] if no_cuts else []) + \
              ([f"prefill cut elsewhere: {sorted(cut_diff)}"] if cut_diff else []) + \
              ([f"kernel routes differ or were not recorded: {kernels}"] if kernels else []) + \
              ([f"predictor differs: {predictor}"] if predictor else []) + cover + \
              ([f"the served configuration differs beyond APC: {config[:3]}"] if config else [])
        out[name] = {"fixtures": fids, "answers_equal": not diff & set(fids), "reused_none": not reused,
                     "served_by_apc": not unserved, "cuts_measured": not no_cuts, "cuts_equal": not no_cuts and not cut_diff,
                     "cut_differences": cut_diff, "kernels_equal": not kernels, "predictor_equal": not predictor,
                     "covered": not cover, "longest_prompt": longest, "certified_length": cert, "carries": not why,
                     "why": why}
    return out


def apc_verdict(name: str, v: dict, *, smoke: bool, cert_problems, sens: dict) -> dict:
    """v0.5 (Sol 9): ONE verdict for the one model the option ran on, from its axes and the run's own conditions."""
    reasons = (["a smoke compare"] if smoke else []) + (["not every frozen fixture was observed"] if not v["complete"]
                                                         else []) + list(cert_problems or [])
    if v["quoted"]["status"] != "PASS":
        reasons.append(f"quoted-encoding check {v['quoted']['status']}")
    if sens.get("model") == name and sens["status"] != "PASS":
        reasons.append(f"sensitivity control {sens['status']} (it must differ, on clean rows)")
    axes = v["apc_axes"]
    carried = sorted(n for n, x in axes.items() if x["carries"])
    verdict = "SMOKE" if smoke else "CARRIES" if axes and not reasons and len(carried) == len(axes) else "DOES NOT CARRY"
    return {"model": name, "verdict": verdict, "carried": carried,
            "not_carried": {n: x["why"] for n, x in axes.items() if not x["carries"]}, "reasons": reasons,
            "rule": "CARRIES when every axis carries over and the run is complete, certifying, not a smoke, its quoted "
                    "check passes and (where this model holds it) the sensitivity control differs"}


def model_verdict(name: str, fx: dict, a: dict, b: dict, la: str, lb: str, apc_keys: dict | None = None) -> dict:
    if a["limit"] != b["limit"]:
        raise Refused(f"{name}: limit {a['limit']!r} on {la} vs {b['limit']!r} on {lb}")
    ra, rb = _rows(a["m"]), _rows(b["m"])
    # v0.4.1: the quoted fixture (an expected difference) leaves every identity rule -- no difference, no precondition, no
    # determinism -- and is judged only by its served prompt-token count (quoted_check)
    quoted_rows = {la: ra.get(1, {}).get("quoted"), lb: rb.get(1, {}).get("quoted")}
    for rows in (ra, rb):
        for byf in rows.values():
            byf.pop("quoted", None)
    # v0.3: judged per fixture. A fixture is stable when its repeat (where it has one) matches in each arm. v0.4 (Sol 6):
    # preconditions come from the rows' values; determinism needs every repeat stable AND clean (no precondition failed).
    pre, unstable, pre_fids, unstable_fids = [], [], set(), set()
    for lbl, rows in ((la, ra), (lb, rb)):
        for k, byf in rows.items():
            for fid, r in byf.items():
                why = row_preconditions(r)
                pre += [f"{lbl} p{k} {fid}: {w}" for w in why]
                if why:
                    pre_fids.add(fid)
        for fid, r2 in rows[2].items():
            if r2["identity"] != rows[1][fid]["identity"]:
                unstable.append(f"{lbl} {fid}")
                unstable_fids.add(fid)
    repeated = [fid for fid in ra[1] if fid in ra[2] or fid in rb[2]]
    unclean = [fid for fid in repeated if fid in pre_fids]
    determinism = not unstable_fids and not unclean
    # v0.4 (Sol 9): every matched observation (process 1 and 2) is compared across arms; each difference names its process
    input_changes, differing = [], []
    for fid in ra[1]:
        by_process = {}
        for k in (1, 2):
            if fid not in ra.get(k, {}) or fid not in rb.get(k, {}):
                continue
            ia, ib = ra[k][fid]["identity"], rb[k][fid]["identity"]
            if ia != ib:
                by_process[str(k)] = {"fields": {f: {la: ia[f], lb: ib[f]} for f in IDENTITY_KEYS if ia[f] != ib[f]},
                                      "first_differing_offset": first_offsets(a["raw"], b["raw"], name, fid, k)}
        if not by_process:
            continue
        prompt = any("prompt_tokens" in d["fields"] for d in by_process.values())
        if prompt:
            input_changes.append(fid)
        # attributed: an input change (ahead of the cache veto); else no precondition failed on this fixture and it is
        # repeated and stable, or unrepeated while the model's determinism is shown -- whatever other fixtures show
        attributed = prompt or (fid not in pre_fids and ((fid in repeated and fid not in unstable_fids)
                                                         or (fid not in repeated and determinism)))
        first = by_process[min(by_process)]
        differing.append({"fixture": fid, "bench": fx[fid]["bench"], "kind": fx[fid]["kind"], "attributed": attributed,
                          "processes": sorted(int(k) for k in by_process), "by_process": by_process,
                          "fields": first["fields"], "first_differing_offset": first["first_differing_offset"]})
    config = configuration_differences(a, b, la, lb, apc_keys)
    quoted = quoted_check(fx.get("quoted"), quoted_rows, la, lb)
    reasons = ((["configuration"] if config else []) + (["input_change"] if input_changes else [])
               + (["identity"] if any(d["attributed"] and d["fixture"] not in input_changes for d in differing) else [])
               + (["quoted-encoding"] if quoted["status"] == "MISMATCH" else []))
    if reasons:
        verdict = "DIFFERENT"
        reason = "; ".join(([f"served configuration differs: {config[:4]}"] if config else [])
                           + ([f"prompt tokens differ (an input change): {input_changes}"] if input_changes else [])
                           + ([f"a stable fixture's identity differs across arms: "
                               f"{[d['fixture'] for d in differing if d['attributed'] and d['fixture'] not in input_changes]}"]
                              if "identity" in reasons else [])
                           + ([f"the quoted fixture's served prompt tokens are not recertify_request's counts: "
                               f"{ {k: v for k, v in quoted['arms'].items() if not v['match']} }"]
                              if "quoted-encoding" in reasons else []))
    elif pre or unstable:
        reasons = (["unstable"] if unstable else []) + (["precondition"] if pre else [])
        verdict, reason = "INCONCLUSIVE", ("; ".join(([f"unstable repeat: {unstable}"] if unstable else [])
                                                      + ([f"precondition failed: {pre[:6]}"] if pre else [])))
    else:
        verdict, reason = "IDENTICAL", "every fixture's identity equal across arms; every repeat stable"
    axes = sorted({f["bench"] for f in fx.values() if f["kind"] != "quoted"})     # v0.4.1: quoted is never an axis
    argv = {la: [x["worker"].get("argv") for x in a["m"]["processes"]],
            lb: [x["worker"].get("argv") for x in b["m"]["processes"]]}
    extra = {"apc_axes": apc_axes(fx, a, b, differing, config, tool_axis(fx, ra))} if apc_keys is not None else {}
    return {**extra, "verdict": verdict, "reason": reason, "reasons": reasons, "differing": differing,
            "input_changes": input_changes, "unstable": unstable, "preconditions": pre, "unclean_repeats": unclean,
            "configuration_differences": config,
            "recertify_axes": axes if config else sorted({d["bench"] for d in differing if d["attributed"]}),
            "axes": axes, "tool_axis": tool_axis(fx, ra), "quoted": quoted,
            "complete": a["limit"] is None and b["limit"] is None,
            "stable": {lbl: {fid: rows[2][fid]["identity"] == rows[1][fid]["identity"] for fid in rows[2]}
                       for lbl, rows in ((la, ra), (lb, rb))},
            "runtime_reports": {la: [x.get("runtime_report") for x in a["m"]["processes"]],
                                lb: [x.get("runtime_report") for x in b["m"]["processes"]]},
            "worker_argv_equal": not config, "worker_argv": argv}


def sensitivity_check(name: str, arms: dict) -> dict:
    """In every arm: the sensitivity fixture's reasoning / content digests differ from math500-1's, on clean rows
    (v0.4, Sol 6: a pair with a failed precondition is UNCLEAN, the control unshown)."""
    per = {}
    for lbl, d in arms.items():
        rows = _rows(d["m"])[1]
        if "sensitivity" not in rows or "math500-1" not in rows:
            per[lbl] = "NOT_RUN"
            continue
        if row_preconditions(rows["sensitivity"]) or row_preconditions(rows["math500-1"]):
            per[lbl] = "UNCLEAN"
            continue
        s, b = rows["sensitivity"]["identity"], rows["math500-1"]["identity"]
        differs = any(s[k] != b[k] for k in ("reasoning_sha256", "reasoning_content_sha256", "content_sha256"))
        per[lbl] = "DIFFERS" if differs else "EQUAL"
    vals = per.values()
    status = ("INVALID" if "EQUAL" in vals else "UNCLEAN" if "UNCLEAN" in vals else "NOT_RUN" if "NOT_RUN" in vals
              else "PASS")
    return {"model": name, "status": status, "arms": per}


def carry_over(v: dict, *, smoke: bool, non_certifying, sens: dict, missing: list, invalid: bool) -> dict:
    """v0.4 (Sol 4): the carry-over decision, separate from the verdict; names the covered axes. v0.4.2:
    `non_certifying` is the list of certification problems derived from the fixtures' recorded facts."""
    reasons = []
    if v["verdict"] != "IDENTICAL":
        reasons.append(f"verdict {v['verdict']}")
    if v["quoted"]["status"] != "PASS":
        reasons.append(f"quoted-encoding check {v['quoted']['status']}")
    if not v["complete"]:
        reasons.append("not every frozen fixture was observed")
    if smoke:
        reasons.append("a smoke compare")
    if non_certifying:
        reasons += (list(non_certifying) if isinstance(non_certifying, (list, tuple))
                    else ["non-certifying fixtures (a loader / tokenizer factory)"])
    if invalid:
        reasons.append("the run is INVALID (the sensitivity fixture equals math500-1)")
    elif sens["status"] != "PASS":
        reasons.append(f"sensitivity control {sens['status']} (it must differ, on clean rows)")
    if missing:
        reasons.append(f"proven registry models not in the records: {missing}")
    axes = [x for x in v["axes"] if not (x == "tool" and v["tool_axis"]["status"] != "covered")]
    return {"decision": not reasons, "reasons": reasons, "axes": axes}


def compare(fdoc, fsha, proof, psha, today: list, r1: list, smoke: bool) -> dict:
    label = proof.get("r1_label")
    bad = []
    if (fdoc.get("registry") or {}).get("sha256") != proof.get("registry_sha256"):
        bad.append("the fixtures' registry is not the proven registry")
    if not isinstance(proof.get("registry_models"), list) or not proof["registry_models"]:
        bad.append("the proof names no registry_models")
    bad += quoted_expectation_problems(fdoc, proof, [TODAY, label])          # v0.4.1
    for rec, rawdoc in today:
        bad += record_problems(rec, TODAY, fdoc, fsha, proof, psha, smoke) or raw_problems(rawdoc, rec, TODAY)
    for rec, rawdoc in r1:
        bad += record_problems(rec, label, fdoc, fsha, proof, psha, smoke) or raw_problems(rawdoc, rec, label)
    apc = proof.get("apc_candidate")        # v0.5: only under the option; otherwise nothing below changes
    if apc:
        bad += apc_record_problems(apc, label, today, r1)
    versions = sorted({rec.get("instrument_sha256") for rec, _ in today + r1})
    if len(versions) > 1:                                       # v0.4 (GLM 5)
        bad.append(f"records made by different instrument versions: {[str(x)[:12] for x in versions]}")
    if bad:
        raise Refused("; ".join(bad[:8]))
    A, B = merge(today, TODAY), merge(r1, label)
    frozen = {m["model"]: m for m in fdoc["models"]}
    names = [n for n in frozen if n in A and n in B]
    keys = (lambda n: (apc["keys"].get(n) or {})) if apc else (lambda n: None)
    if apc and len(names) != 1:             # v0.5 (Sol 9): one verdict for the one model the option ran on
        raise Refused(f"--apc-candidate compares exactly one model; the records hold {names}")
    models = {n: model_verdict(n, {f["id"]: f for f in frozen[n]["fixtures"]}, A[n], B[n], TODAY, label, keys(n))
              for n in names}
    sens_model = fdoc.get("sensitivity_model")
    sens = (sensitivity_check(sens_model, {TODAY: A[sens_model], label: B[sens_model]}) if sens_model in names
            else {"model": sens_model, "status": "NOT_RUN", "arms": {}})
    registry = list(proof["registry_models"])
    missing = [n for n in registry if n not in names] + [n for n in frozen if n not in names and n not in registry]
    vs = [v["verdict"] for v in models.values()]
    if sens["status"] == "INVALID":
        overall = "INVALID"
    elif "DIFFERENT" in vs:
        overall = "DIFFERENT"
    elif "INCONCLUSIVE" in vs:
        overall = "INCONCLUSIVE"
    elif missing or sens["status"] != "PASS" or not names:
        overall = "INCOMPLETE"
    else:
        overall = "IDENTICAL"
    # v0.4.2 (Sol 3, Sol 4): certification is derived from the fixtures' recorded facts (factories, instrument checkout,
    # sensitivity control), never from the stored flag alone
    cert_problems = certification_problems(fdoc)
    non_cert = bool(cert_problems)
    for v in models.values():
        v["carry_over"] = carry_over(v, smoke=smoke, non_certifying=cert_problems, sens=sens, missing=missing,
                                     invalid=overall == "INVALID")
    extra = {}
    if apc:                                 # v0.5 (Sol 9): the option's verdict replaces the all-models summary
        n = names[0]
        extra = {"apc_verdict": apc_verdict(n, models[n], smoke=smoke, cert_problems=cert_problems, sens=sens)}
        overall = extra["apc_verdict"]["verdict"]
    return {**extra, "schema": SCHEMA_VERDICT, "at": s34.now(), "smoke": smoke,
            "level": "served response identity (sha256 of the raw reasoning, content and tool-call fields with their "
                     "presence; completion and prompt tokens; finish_reason) and served configuration; token ids are not "
                     "observed",
            "arms": [TODAY, label], "base": proof.get("base"), "gitlinks": proof.get("gitlinks"),
            "fixtures_sha256": fsha, "proof_sha256": psha, "instrument_defaults": instrument_defaults(),
            "instrument_sha256": versions[0] if versions else None, "non_certifying": non_cert,
            "non_certifying_reasons": cert_problems, "instrument": fdoc.get("instrument"),
            "factories": fdoc.get("factories"), "registry_models": registry,
            "models": models, "missing_models": missing, "only_in": {TODAY: sorted(set(A) - set(B)), label: sorted(set(B) - set(A))},
            "sensitivity": sens,
            # v0.4 (Sol 4 / GLM 4): a smoke compare is SMOKE, never a certification-shaped verdict; the full rule's
            # outcome is kept as a diagnostic
            "overall": "SMOKE" if smoke else overall, "overall_if_certifying": overall}


APC_VERDICT_RC = {"CARRIES": EXIT_OK, "DOES NOT CARRY": EXIT_DIFFERENT, "SMOKE": EXIT_SMOKE}


def _load_with_raw(path) -> tuple[dict, dict | None]:
    rec = load_json_sha(path)[0]
    rp = Path(str(path) + ".raw.json")
    return rec, (load_json_sha(rp)[0] if rp.exists() else None)


def cmd_compare(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        fdoc, fsha = load_fixtures(a.fixtures)
        proof, psha = load_json_sha(a.proof)
        if proof.get("schema") != SCHEMA_PROOF or proof.get("status") != "ok":
            raise Refused(f"{a.proof}: not an ok {SCHEMA_PROOF} proof")
        today = [_load_with_raw(p) for p in a.today]
        r1 = [_load_with_raw(p) for p in a.r1]
        verdict = compare(fdoc, fsha, proof, psha, today, r1, bool(a.smoke))
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {e}" if isinstance(e, Refused) else f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, verdict)
    if "apc_verdict" in verdict:            # v0.5: one model, axis by axis; the exit code follows the verdict
        av = verdict["apc_verdict"]
        print(json.dumps({"model": av["model"], "verdict": av["verdict"], "carried": av["carried"],
                          "not_carried": av["not_carried"], "reasons": av["reasons"]}))
        return APC_VERDICT_RC[av["verdict"]]
    print(json.dumps({"models": {k: v["verdict"] for k, v in verdict["models"].items()},
                      "carry_over": {k: v["carry_over"]["decision"] for k, v in verdict["models"].items()},
                      "sensitivity": verdict["sensitivity"]["status"], "overall": verdict["overall"]}))
    return {"IDENTICAL": EXIT_OK, "DIFFERENT": EXIT_DIFFERENT, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "INVALID": EXIT_INVALID,
            "INCOMPLETE": EXIT_INCOMPLETE, "SMOKE": EXIT_SMOKE}[verdict["overall"]]


# ========================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="r1_identity", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--repo", default=str(paths.repo_root()), help="the stack repository (siblings ../mlx-vlm, ../mlx-serve)")
        p.add_argument("--base", default="HEAD")

    def shas(p):
        p.add_argument("--today-vlm-sha", default=TODAY_VLM)
        p.add_argument("--today-serve-sha", default=TODAY_SERVE)
        p.add_argument("--r1-vlm-sha", default=R1_VLM)
        p.add_argument("--r1-serve-sha", default=R1_SERVE)
        p.add_argument("--r1-label", default="r1")
    p = sub.add_parser("make-arms")
    common(p)
    shas(p)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--skip-today", action="store_true", help="make only the r1-type arm (a further candidate)")
    p.add_argument("--no-sync", action="store_true", help="skip `uv sync --frozen` in each arm worktree")
    p = sub.add_parser("prove-arms")
    common(p)
    shas(p)
    p.add_argument("--arms-dir", required=True)
    p.add_argument("--out", required=True)
    apc_opt = "the r1-label arm is an APC candidate: today's forks, the registry plus apc_max_hot / apc_memory_limit_gb"
    p.add_argument("--apc-candidate", action="store_true", help=apc_opt)
    p = sub.add_parser("freeze")
    common(p)
    p.add_argument("--apc-candidate", action="store_true", help=apc_opt + " (adds the long-128k fixture)")
    p.add_argument("--out", required=True)
    p.add_argument("--models", default=None, help="comma list (default: every registry model)")
    p.add_argument("--sensitivity-model", default=V_MODEL)
    p.add_argument("--tokenizer-factory", default=None, help="module:callable(name) -> tokenizer (test seam)")
    p.add_argument("--loader-factory", default=None, help="module:callable(what) -> items (test seam)")
    p.add_argument("--processor-factory", default=None,
                   help="module:callable(name) -> processor (test seam; default: the snapshot's AutoProcessor)")
    p.add_argument("--arms-dir", required=True,
                   help="the made arms (today, r1, any further r1-type arm): the quoted fixture's counts are computed in "
                        "each arm's own environment")
    p.add_argument("--r1-label", default="r1", help="the r1-type arm whose environment gives today's quoted count")
    p.add_argument("--recertify-factory", default=None,
                   help="module:callable(arm, worktree, model, body) -> {today_ids, new_ids} counts or None (test seam)")
    p = sub.add_parser("run")
    p.add_argument("--arm", required=True)
    p.add_argument("--arm-worktree", required=True)
    p.add_argument("--fixtures", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--models", default=None, help="comma list (default: every frozen model; the task model runs alone)")
    p.add_argument("--limit", type=int, default=None, help="smoke: N fixtures of every kind, exactly one model")
    p.add_argument("--timeout", type=float, default=None, help="per request (default: the fixture's frozen timeout_s)")
    p.add_argument("--ready-timeout", type=float, default=300.0)
    p.add_argument("--estimate-h", type=float, default=None, help="the leg's estimate for the watcher's ETA comparison")
    p.add_argument("--apc-candidate", action="store_true", help=apc_opt + " (must match the proof)")
    p = sub.add_parser("compare")
    p.add_argument("--fixtures", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--today", nargs="+", required=True)
    p.add_argument("--r1", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--smoke", action="store_true", help="compare smoke (--limit) records; never a certification verdict")
    a = ap.parse_args(argv)
    return {"make-arms": cmd_make_arms, "prove-arms": cmd_prove_arms, "freeze": cmd_freeze, "run": cmd_run,
            "compare": cmd_compare}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
