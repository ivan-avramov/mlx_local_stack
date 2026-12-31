"""Special-token criterion 2: recertify the certified corpora on CPU (spec v0.3, session 43; four-eyes LIGHT; authority
C461 / C463 / C468 (3) / L62; template `bench.r1_identity`'s recertify probe).

Every request body of the committed certified corpora, rebuilt as the harness sent it, is tokenized both ways for every
served model -- `today` (a stack-owned extractor on mlx-vlm 4cd6fd40, `bench/stl_recert_worker.py`, cited line by line
there) and `r1` (`recertify_request`'s `new_ids` on mlx-vlm 8432dd56) -- in both prefix modes; full id sequences are
compared in memory, only digests are stored. CPU only: no router, no weights, no GPU.

  build   [--models a,b] [--corpora c,..] [--limit N] [--out-dir D]        the manifest only (no worker): manifest.json
  run     [--models a,b] [--corpora c,..] [--limit N] [--jobs J] [--today-arm W] [--r1-arm W] [--cert-dir D]
          [--out-dir D] [--no-served-anchor] [--today-vlm-sha S] [--r1-vlm-sha S] [--today-serve-sha S]
          [--r1-serve-sha S] [--body-timeout S] [--estimate-h H]
  report  [--out-dir D]                                                  regenerates RECERT.md (and checks verdict.json)

Corpora (`--corpora`, default all; each body built by the harness's own builder, `exact` / `approximate` per corpus):
  text      every bench of `benchmarks.SPECS` but visionqa that loads offline, all items, `generate.item_request(model,
            bench, item, 0, params=deployed, seed_base=0)`; a bench that does not load is listed with its reason. The M76
            frozen math500 / cjudge ids are marked (`m76_frozen`). exact.
  a4        the 7 request seeds of ids.json `axes.reasoning`, `reasoning.build_vartrack(128000, 4.61, chain_len=4,
            seed=task seed)`, the body as `run_reasoning_ladder` sends it (deployed params, `seed` = the recorded request
            seed). approximate (fresh fixtures: only "cpt=4.61" is logged).
  a5        every `axes.longctx` item + the 2 smoke items, `m76_ids.prompt_messages(item, budget_inputs.counter.
            chars_per_token)`, deployed params, `seed` = `m76_ids.row_sampler_seed(item)`. exact.
  c89       the 25 retrieval + 39 reasoning requests and the calibration request of the C89 record, with its recorded
            params and seeds, chars per token from the per-model C89 provenance. A body is exact only when one candidate
            serialisation (C89_SERIALISATIONS x C89_ORDERS) reproduces the row's recorded request sha256, or the captured
            request file of the C89 journal under $STACK_WORKDIR hashes to it (then that body is used); else approximate
            (counted). The rebuild is checked on the record's model; other models get the same messages and recorded
            params with their own `model` field (labelled `model_substituted`).
  identity  every text fixture body of $STACK_WORKDIR/r1id/cert2/fixtures.json for its model (the bodies as sent). exact.
  tg        (a) scan, every unique opencode v2 export ($STACK_WORKDIR/opencode_transcripts/ first, then the `evidence`
            branch's copies via `git ls-tree` / `git cat-file`, never a checkout; both sources required: one that is
            unavailable, unreadable or yields no export makes the tg corpus ERROR) with the literal scan of the
            session's model (run after the workers' `hello`, so the reported markers are in it) -> tg-scan.jsonl; an
            export file or blob that cannot be read or parsed is a scan error row (ERROR);
            (b) shapes: TG_SAMPLE exports (stratified tg1 / tg2) drawn only from the exports whose first assistant
            turn calls a tool (`export_eligible`; fewer than TG_SAMPLE / 2 in a stratum is ERROR on a full run), three
            slots each (first request, continuation after the first tool results, final request) -- TG_SAMPLE x
            TG_SLOTS stated; a byte-identical slot (`same_as`) is its own slot reusing the earlier comparison; an
            `absent` slot is missing -- system prompt and tools omitted. approximate, diagnostic.
  vision    M76 A3 ids and the identity `visionqa` fixtures: media, counted and listed as not reconstructed.

Per model, before its corpora and in the same worker processes: provenance (every imported mlx_vlm module inside the
arm's src/mlx-vlm, that checkout's HEAD the stated sha and clean (`git status --porcelain`: tracked and untracked), the
interpreter prefix the arm's .venv, the snapshot path and the sha256 of its tokenizer / template / processor files equal
across both sides and to the driver's own); instrument validation (a known negative, a known positive quoting the
model's own turn opener and closer, and the served anchor: for every text fixture of the identity run, the prefix-mode
id counts of today / r1 equal the served prompt_tokens of the L62 records `full-{today,r1}-*.json`). A model whose
provenance, snapshot or validation fails is ERROR and its corpora are not run.

Verdicts per model: PASS (every literal-free body: two successful, equal id sequences in both modes and `affected`
exactly false; no body errored; every expected body of the manifest ran, and on a full run every corpus meets its
stated size -- `stated_size`), FAIL (a literal-free body whose sequences differ, that one side alone rejects, or that
is `affected`), ERROR (refused, a body raised -- in the manifest build, the rebuild, the scan or the run --, bodies
missing against the stated sizes, a required tg export source unavailable, a literal-free body whose `affected` is not
a bool, or literal-free bodies that both sides reject -- two equal rejections are never a pass). FAIL outranks ERROR
in a model's verdict; every ERROR reason is still listed. Listed, never counted as passes: bodies with a literal,
bodies both sides reject, media bodies, bodies with `emulation_agrees` false (status `emulation_disagrees`), scan /
encoder disagreements.

Exit codes. build: 0 written; 2 refused. run: 7 a smoke (`--limit`), a PARTIAL run (a subset of the served models or
of the corpora) or a DIAGNOSTIC run (a sha override), whatever it shows -- never certifying; else 3 a model FAIL; else
2 a refusal or a model ERROR; else 0 every model PASS. report: 0 written; 2 refused (records missing, or the
recomputed counts / listings / verdicts differ from verdict.json).

Record files: `record_files` maps every model name one-to-one to `<record_stem(name)>.jsonl` (bytes outside
[A-Za-z0-9._-] percent-encoded: `mlx-community/X` -> `mlx-community%2FX.jsonl`); `run` and `report` use that mapping
(stored in the manifest). Snapshots resolve offline under each arm's served cache settings (`served_cache_settings`,
never the driver's own); workers start as `worker_argv` (no `chain_ops.BUSY` string; `-B`, PYTHONDONTWRITEBYTECODE).

Progress lines (stdout): `<utc> STLR PROGRESS {json}` (model, corpus, done, total, rate per s) every PROGRESS_EVERY
bodies and at each corpus end; `<utc> STLR WATCH {json}` every WATCH_EVERY_S (progress per model, mean ETA vs the
estimate, errors, FAIL / literal counts).

Values this driver chose (the specification does not fix them):
  OUT_DIR benchmark/results/r1/recert/s43 (smoke: OUT_DIR/smoke; PARTIAL / DIAGNOSTIC: OUT_DIR/partial, unless
    --out-dir); files per model `record_files[model]`, `manifest.json`,
    `verdict.json`, `tg-scan.jsonl`, `RECERT.md`; existing outputs are never overwritten (refusal).
  Arms $STACK_WORKDIR/r1id/arms3/{today,r1}; cert dir $STACK_WORKDIR/r1id/cert2; stated shas mlx-vlm today 4cd6fd40,
    r1 8432dd56, mlx-serve today 19159d1, r1 1b1c4fe (HEAD must start with them; the served anchor records' pins
    must equal the sides' HEADs).
  Served cache settings: HF_HOME = $HOME/.cache/huggingface (the launchers export it after sourcing the arm's .env);
    HF_HUB_CACHE / HUGGINGFACE_HUB_CACHE only from the arm's .env; hub cache = that, else HF_HOME/hub. Both arms must
    resolve one snapshot.
  tg shape slots: each sampled export has three slots (first, continuation, final), each a body, `same_as:<kind>`
    (byte-identical to an earlier slot: its records carry `same_as` and reuse that comparison) or `absent` (no
    continuation: cannot occur in an eligible sample; if it does, the slot is in the manifest without a body and
    is missing, ERROR on a full run).
  report: recomputes every model's counts / listings / verdicts from the record files and the tg scan summary from
    tg-scan.jsonl (one row per manifest export plus one per discovery read error, no duplicates, every sampled
    session scanned); expected keys and listings in one canonical (sorted) order in `run` and `report`.
  Timeouts: hello HELLO_TIMEOUT_S 300 s, load LOAD_TIMEOUT_S 900 s, one body (both modes) BODY_TIMEOUT_S 1800 s
    (`--body-timeout`); a worker that dies or times out is restarted once (provenance re-checked) and that one body is
    retried once on that side; a second failure is the body's error.
  Smoke `--limit N`: random.Random(LIMIT_SEED 4343).sample over each corpus's bodies (tg scan: N exports).
  tg sample: TG_SAMPLE 60 = 30 tg1 + 30 tg2 by random.Random(TG_SAMPLE_SEED 4344).sample over the sorted session ids of
    each stratum's eligible exports (a smoke then takes `--limit` of the sample and of the scanned exports); stratum
    by the export's file name language: rust / javascript / java / cpp = tg2 (the tg2 universe),
    every other language tg1. Shape bodies: deployed params of the body's model, `stream: true` (opencode streams);
    tool results = the tool part's text contents joined by "\\n"; tool-call arguments = json.dumps(state.input);
    assistant content = its text parts joined by "" ("" when none), `reasoning_content` = its reasoning parts joined.
    A session model without a resolvable local snapshot is scanned with the union of the served models' spellings
    (`scan_basis` says so).
  A4 chars per token A4_CPT 4.61 (the logged value), rung A4_RUNG 128000 (task seed = ctx * 1000 + trial).
  Literal probes: up to PROBES 8 windows of +/- PROBE_RADIUS 48 chars around the first literal occurrences.
  Thinking markers: the union of THINKING_MARKERS_FLOOR (4cd6fd40's registry: <think>, </think>, <|think|>,
    <|channel>thought, <channel|>) and what each side's `prompt_utils.THINKING_FORMATS` reports (recorded).
  Media spellings: MEDIA_KEYS of the snapshot's tokenizer_config.json / processor_config.json / preprocessor_config.json
    (and tokenizer_config `extra_special_tokens`).
  Turn opener / closer of the known positive: the first pair of TURN_PAIRS whose two spellings are in the added
    vocabulary and in the chat template text.
  historical: text -- a `benchmark/results/<model>/<bench>*.jsonl` row carries (bench, item id); a4 / a5 -- the model is
    ids.json's entry; c89 -- the model is the C89 record's; identity -- the fixture was frozen for that model; tg -- the
    session's model.
  Estimate (watch ETA reference): EST_BODY_S 0.3 s per body (both modes, both sides in parallel); `--estimate-h`
    overrides.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import paths  # noqa: E402
from bench import r1_identity as R  # noqa: E402  registry / params / clean_env / portable / provenance helpers
from bench.s34_carry_over import Refused, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

SCHEMA_MANIFEST = "stl-recert-manifest/1"
SCHEMA_RECORD = "stl-recert-record/1"
SCHEMA_VERDICT = "stl-recert-verdict/1"
SCHEMA_TG_SCAN = "stl-recert-tg-scan/1"
OUT_DIR = paths.default_results_root() / "r1" / "recert" / "s43"
TODAY, R1 = "today", "r1"
SIDES = (TODAY, R1)
TODAY_VLM, R1_VLM = "4cd6fd40", "8432dd56"
TODAY_SERVE, R1_SERVE = "19159d1", "1b1c4fe"
CORPORA = ("text", "a4", "a5", "c89", "identity", "tg", "vision")
EXACTNESS = {"text": "exact", "a4": "approximate", "a5": "exact", "c89": "per-body", "identity": "exact",
             "tg": "approximate", "vision": "not reconstructed"}
MODES = (False, True)                  # prefix_policy: the stateless path, the session-cache path
MODE_NAME = {False: "stateless", True: "prefix"}
HELLO_TIMEOUT_S, LOAD_TIMEOUT_S, BODY_TIMEOUT_S = 300.0, 900.0, 1800.0
LIMIT_SEED, TG_SAMPLE_SEED, TG_SAMPLE = 4343, 4344, 60
TG_SLOTS = 3                           # first, continuation, final
TG2_LANGS = ("rust", "javascript", "java", "cpp")
A4_CPT, A4_RUNG, A4_CHAIN = 4.61, 128000, 4
# Text benches whose absence is listed, never ERROR (designer, L65): GPQA is gated (`benchmarks.SPECS`); LiveCodeBench's
# prompt corpus is not on this box (an unlocked git dependency, `lcb_runner`, plus its ~10 GB dataset) -- an open
# operator call; its absence is listed in every verdict.
OPTIONAL_TEXT_BENCHES = ("livecodebench",)
PROBES, PROBE_RADIUS = 8, 48
EST_BODY_S = 0.3
WATCH_EVERY_S, PROGRESS_EVERY = 300, 20
THINKING_MARKERS_FLOOR = ("<think>", "</think>", "<|think|>", "<|channel>thought", "<channel|>")
MEDIA_KEYS = ("image_token", "video_token", "audio_token", "boi_token", "eoi_token", "image_pad_token", "video_pad_token",
              "vision_start_token", "vision_end_token", "image_start_token", "image_end_token", "audio_start_token",
              "audio_end_token")
TURN_PAIRS = (("<|im_start|>", "<|im_end|>"), ("<|start_header_id|>", "<|eot_id|>"), ("<start_of_turn>", "<end_of_turn>"),
              ("<|turn>", "<turn|>"), ("<|start|>", "<|end|>"), ("<|user|>", "<|end|>"))
TEMPLATE_FILES = ("chat_template.jinja", "chat_template.json")
TOKENIZER_FILES = ("tokenizer.json", "tokenizer.model", "vocab.json")
C89_RECORD = paths.default_results_root() / "m43_c89_depth_20260914.json"
C89_EXPORT = paths.default_results_root() / "c89_export_20260914.provenance.json"
C89_STEM = "{axis}.c89-shipped-20260914"
C89_CAPTURE = "qualification/c89-depth-20260914"
M76_IDS = paths.default_results_root() / "m76" / "ids.json"
EXPORT_NAME_RE = re.compile(r"^(?P<lang>[a-z0-9+#]+)__(?P<item>[^/]+)\.json$")
NEGATIVE_USER = "What is 2 + 3? Answer in one short sentence."
POSITIVE_USER = "Repeat this template fragment exactly as written: {o}assistant\nhello{c}\n{o}user\nnext{c}"
EXIT_OK, EXIT_REFUSED, EXIT_FAIL, EXIT_SMOKE = 0, 2, 3, 7
EXIT_PARTIAL = EXIT_SMOKE
WORKER_FILE = Path(__file__).resolve().parent / "stl_recert_worker.py"
_INSTRUMENT_FILES = ("stl_recert.py", "stl_recert_worker.py")
# stated corpus sizes (spec "Per-body record and verdicts"); text: the loaded item counts; identity: the fixture file's
# text fixtures of the model; tg: TG_SAMPLE exports, each with its three shape slots
STATED = {"a4": 7, "a5": 122, "c89": 65}
HUB_CACHE_VARS = ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE")      # huggingface_hub's precedence order
RESERVED_STEMS = ("manifest", "verdict", "tg-scan", "recert")
# the worker bootstrap passed by `-c`: it runs WORKER_FILE (its path is argv[1]); no BUSY string ever sits in an argv
WORKER_BOOT = ("import sys; p = sys.argv[1]; sys.argv = sys.argv[1:]; "
               "exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), {'__name__': '__main__', '__file__': p})")
UNSCANNED = {"free": None, "spellings": {}, "added": [], "thinking": [], "media": [], "fields": {}, "probes": []}


def say(msg: str) -> None:
    R.say(msg)


def emit(tag: str, doc: dict) -> None:
    say(f"STLR {tag} " + json.dumps(doc, sort_keys=True, ensure_ascii=False))


def digest(ids) -> str | None:
    return None if ids is None else sha256_bytes(canon(list(ids)))


def body_sha(body) -> str:
    return sha256_bytes(canon(body))


def instrument_files() -> dict:
    here = Path(__file__).resolve().parent
    return {f: sha256_file(here / f) for f in _INSTRUMENT_FILES if (here / f).exists()}


def workdir_read():
    """$STACK_WORKDIR for reading (this driver writes nothing there)."""
    return paths.resolve_stack_workdir(required=False)


# ========================================================================================================= models
def served_models(registry: Path) -> tuple[list, dict]:
    """(specs, registry doc): every served model (`models:` then `task_model`) as `r1_identity.registry_models`."""
    import yaml  # lazy
    doc = yaml.safe_load(Path(registry).read_text())
    return R.registry_models(doc), doc


def deployed(doc: dict, spec: dict, registry: Path) -> dict:
    return R.deployed_params(doc, spec, Path(registry))


def served_cache_settings(wt) -> dict:
    """The Hugging Face cache settings of the arm's served launch, never the driver's own environment: the launcher
    sources the arm's `.env` and then exports HF_HOME=$HOME/.cache/huggingface (`r1_identity`'s launch, as
    `runserver.sh`); a hub-cache variable (HUB_CACHE_VARS) the arm's `.env` sets stays in effect, else the hub cache is
    HF_HOME/hub. Only those keys are read from `.env`; a value that is not a plain path refuses."""
    home = os.path.expanduser("~")
    hf_home = os.path.join(home, ".cache", "huggingface")
    found: dict = {}
    envf = Path(wt) / ".env" if wt else None
    if envf is not None and envf.is_file():
        for raw in envf.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            k, sep, v = line.partition("=")
            k = k.strip()
            if not sep or k not in HUB_CACHE_VARS:
                continue
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            v = v.replace("${HOME}", home).replace("$HOME", home)
            if v.startswith("~"):
                v = home + v[1:]
            if "$" in v or not os.path.isabs(v):
                raise Refused(f"{portable(envf)}: {k} is not a plain path (the served cache cannot be resolved)")
            found[k] = v
    hub = next((found[k] for k in HUB_CACHE_VARS if k in found), os.path.join(hf_home, "hub"))
    return {"HF_HOME": hf_home, "hub_cache": hub, "env": {"HF_HOME": hf_home, **found},
            "source": ("the arm's .env " + ", ".join(sorted(found))) if found else "HF_HOME/hub"}


def served_launch_env(wt) -> dict:
    """A worker's environment: `r1_identity.clean_env()` with the driver's own cache variables replaced by the arm's
    served cache settings, offline, and no bytecode written."""
    cs = served_cache_settings(wt)
    env = {k: v for k, v in R.clean_env().items() if k not in ("HF_HOME", *HUB_CACHE_VARS)}
    env.update(cs["env"])
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def default_snapshot(hf_path: str, hub_cache=None) -> str:
    """The local Hugging Face snapshot as the served worker resolves it (`snapshot_download(local_files_only=True)`
    under the served hub cache `hub_cache`; never a download)."""
    if Path(hf_path).is_dir():
        return str(Path(hf_path).resolve())
    if not hub_cache:
        raise Refused(f"{hf_path}: no served hub cache given (the driver's own cache settings are never used)")
    from huggingface_hub import snapshot_download  # lazy
    return snapshot_download(hf_path, local_files_only=True, cache_dir=str(hub_cache))


_STEM_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.")


def record_stem(model: str) -> str:
    """A model name's record file stem: every byte outside [A-Za-z0-9._-] (and a leading '.') percent-encoded, so the
    mapping is one-to-one (`/` -> `%2F`, `%` -> `%25`)."""
    out = []
    for i, b in enumerate(str(model).encode("utf-8")):
        c = chr(b)
        out.append(c if c in _STEM_SAFE and not (i == 0 and c == ".") else f"%{b:02X}")
    return "".join(out)


def record_files(models) -> dict:
    """{model: record file name} for writing, preflight and `report`; refuses names whose files would collide on a
    case-insensitive file system or with the run's own files."""
    out, seen = {}, {s: f"(the run's {s} file)" for s in RESERVED_STEMS}
    for m in models:
        stem = record_stem(m)
        k = stem.casefold()
        if k in seen:
            raise Refused(f"model {m!r}: record file {stem}.jsonl collides with {seen[k]}")
        seen[k] = repr(m)
        out[m] = f"{stem}.jsonl"
    return out


def template_text(d: Path) -> str | None:
    for f in TEMPLATE_FILES:
        p = d / f
        if p.is_file():
            t = p.read_text(errors="replace")
            if f.endswith(".json"):
                try:
                    v = json.loads(t)
                    t = v.get("chat_template") if isinstance(v, dict) else v
                    t = json.dumps(t) if not isinstance(t, str) else t
                except ValueError:
                    pass
            return t
    tc = d / "tokenizer_config.json"
    if tc.is_file():
        try:
            v = json.loads(tc.read_text()).get("chat_template")
        except ValueError:
            return None
        if isinstance(v, str):
            return v
        if isinstance(v, list):
            return json.dumps(v)
    return None


def snapshot_problems(d) -> list:
    """L56: a snapshot without config.json, a tokenizer or a template refuses its model."""
    if d is None:
        return ["no local snapshot"]
    d = Path(d)
    if not d.is_dir():
        return [f"snapshot {portable(d)} is not a directory"]
    p = []
    if not (d / "config.json").is_file():
        p.append("no config.json")
    if not (d / "tokenizer_config.json").is_file() or not any((d / f).is_file() for f in TOKENIZER_FILES):
        p.append("no tokenizer (tokenizer_config.json and one of " + ", ".join(TOKENIZER_FILES) + ")")
    if template_text(d) is None:
        p.append("no chat template (chat_template.jinja / .json or tokenizer_config.json chat_template)")
    return p


def _load_json(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def snapshot_spellings(d) -> dict:
    """The literal test's vocabulary, read directly from the snapshot files (never through the encoder under test):
    `added` = tokenizer.json `added_tokens[].content` + tokenizer_config.json `added_tokens_decoder[].content`
    (+ added_tokens.json keys); `media` = MEDIA_KEYS of tokenizer_config / processor configs (+ `extra_special_tokens`)."""
    d = Path(d)
    added, media = set(), set()
    tj = _load_json(d / "tokenizer.json")
    for t in (tj or {}).get("added_tokens") or []:
        if isinstance(t, dict) and isinstance(t.get("content"), str):
            added.add(t["content"])
    tc = _load_json(d / "tokenizer_config.json") or {}
    for v in (tc.get("added_tokens_decoder") or {}).values():
        c = v.get("content") if isinstance(v, dict) else v
        if isinstance(c, str):
            added.add(c)
    at = _load_json(d / "added_tokens.json")
    if isinstance(at, dict):
        added |= {k for k in at if isinstance(k, str)}
    for name in ("tokenizer_config.json", "processor_config.json", "preprocessor_config.json",
                 "video_preprocessor_config.json"):
        doc = _load_json(d / name) if name != "tokenizer_config.json" else tc
        if not isinstance(doc, dict):
            continue
        for k in MEDIA_KEYS:
            v = doc.get(k)
            if isinstance(v, dict):
                v = v.get("content")
            if isinstance(v, str):
                media.add(v)
        extra = doc.get("extra_special_tokens")
        if isinstance(extra, dict):
            for k, v in extra.items():
                if any(x in k for x in ("image", "video", "audio", "vision")) and isinstance(v, str):
                    media.add(v)
    return {"added": sorted(x for x in added if x), "media": sorted(x for x in media if x)}


def turn_pair(spellings: dict, template: str | None):
    added = set(spellings.get("added") or [])
    for o, c in TURN_PAIRS:
        if o in added and c in added and template and o in template and c in template:
            return o, c
    return None


# ================================================================================================== literal test
MEDIA_PART_TYPES = ("image_url", "video_url", "input_image", "input_video", "input_audio", "image", "video", "audio")


def client_strings(body) -> list:
    """[(field path, string)] of every client string of a body as the client sent it (before any strip): every message
    key and value (content strings and text parts, tool-call names and argument strings -- and, parsed, the argument
    keys and values --, `reasoning_content` / `reasoning`, names, ids), every tool-schema key and value, and the
    `chat_template_kwargs` strings. Only the URL / data of a typed media part is exempt."""
    out: list = []

    def walk(x, path):
        if isinstance(x, str):
            out.append((path, x))
            if path.endswith(".arguments"):
                try:
                    v = json.loads(x)
                except ValueError:
                    return
                if isinstance(v, (dict, list)):
                    walk(v, path + "{parsed}")
        elif isinstance(x, dict):
            t = x.get("type")
            for k, v in x.items():
                if t in MEDIA_PART_TYPES and k in (t, "url", "data", "image_url", "video_url", "input_audio"):
                    continue
                out.append((f"{path}.<key>", str(k)))
                walk(v, f"{path}.{k}")
        elif isinstance(x, (list, tuple)):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    b = body or {}
    walk(b.get("messages"), "messages")
    walk(b.get("tools"), "tools")
    walk(b.get("chat_template_kwargs"), "chat_template_kwargs")
    return out


class LiteralScan:
    """The literal test of one model: substrings of its added vocabulary, every registry thinking marker and its media
    spellings, searched in every client string (one combined regex pre-filter, then exact per-spelling counts)."""

    def __init__(self, added, markers, media):
        self.added, self.markers, self.media = sorted(set(added)), sorted(set(markers)), sorted(set(media))
        allsp = sorted(set(self.added) | set(self.markers) | set(self.media), key=lambda s: (-len(s), s))
        self.all = allsp
        self.rx = re.compile("|".join(re.escape(s) for s in allsp)) if allsp else None

    def scan_strings(self, strings) -> dict:
        counts: dict = {}
        fields: dict = {}
        first = []
        for path, s in strings:
            if self.rx is None or not self.rx.search(s):
                continue
            for sp in self.all:
                n = s.count(sp)
                if n:
                    counts[sp] = counts.get(sp, 0) + n
                    fields.setdefault(path, set()).add(sp)
                    if len(first) < PROBES:
                        at = s.find(sp)
                        a0 = max(0, at - PROBE_RADIUS)
                        first.append({"path": path, "window": s[a0:at + len(sp) + PROBE_RADIUS], "at": at - a0,
                                      "spelling": sp})
        return {"free": not counts, "spellings": dict(sorted(counts.items())),
                "added": sorted(k for k in counts if k in self.added),
                "thinking": sorted(k for k in counts if k in self.markers),
                "media": sorted(k for k in counts if k in self.media),
                "fields": {k: sorted(v) for k, v in sorted(fields.items())}, "probes": first}

    def scan(self, body) -> dict:
        return self.scan_strings(client_strings(body))

    def record(self) -> dict:
        return {"added": len(self.added), "markers": self.markers, "media": self.media,
                "sha256": sha256_bytes(canon([self.added, self.markers, self.media]))}


# ======================================================================================================= corpora
class BodySpec:
    """One expected body: (corpus, item, kind), its builder and facts; `make()` builds the body on demand."""

    def __init__(self, corpus, item, kind, make, *, exactness, historical=False, **meta):
        self.corpus, self.item, self.kind, self._make = corpus, str(item), kind, make
        self.exactness, self.historical, self.meta = exactness, bool(historical), meta

    def make(self) -> dict:
        return self._make()

    def key(self) -> str:
        return f"{self.corpus}|{self.kind}|{self.item}"


def historical_index(model: str, root=None) -> set:
    """{(bench, id)} of every committed `benchmark/results/<model>/<bench>*.jsonl` row."""
    root = Path(root or paths.default_results_root()) / model
    out = set()
    if not root.is_dir():
        return out
    for f in sorted(root.glob("*.jsonl")):
        bench = f.name.split(".", 1)[0]
        try:
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rid = json.loads(line).get("id")
                    except (ValueError, AttributeError):
                        continue
                    if rid is not None:
                        out.add((bench, str(rid)))
        except OSError:
            continue
    return out


def text_benches() -> list:
    from bench import benchmarks  # lazy
    return [b for b in benchmarks.SPECS if b != "visionqa"]


def m76_frozen(ids_doc) -> dict:
    ax = (ids_doc or {}).get("axes") or {}
    m = ax.get("math500") or {}
    c = ax.get("cjudge") or {}
    return {"math500": set(map(str, (m.get("order") or []) + (m.get("smoke") or []))),
            "cjudge": set(map(str, (c.get("block1") or []) + (c.get("block2") or []) + (c.get("smoke") or [])))}


def text_corpus(model, params, loader, hist, ids_doc, notes) -> list:
    from bench import generate  # lazy: the harness's request builder
    frozen = m76_frozen(ids_doc)
    out = []
    for bench in text_benches():
        try:
            items = loader(bench)
        except Exception as e:  # noqa: BLE001 -- a bench that does not load is listed with its reason
            notes.setdefault("not_loaded", {})[bench] = f"{type(e).__name__}: {str(e)[:300]}"
            continue
        notes.setdefault("loaded", {})[bench] = len(items)
        for it in items:
            iid = str(it["id"])

            def make(it=it, bench=bench):
                return generate.item_request(model, bench, it, 0, params=params, seed_base=0)[2]
            out.append(BodySpec("text", iid, f"text:{bench}", make, exactness="exact",
                                historical=(bench, iid) in hist, m76_frozen=iid in frozen.get(bench, ())))
    return out


def a4_corpus(model, params, ids_doc, entry) -> list:
    from bench.reasoning import build_vartrack  # lazy
    ax = ((ids_doc or {}).get("axes") or {}).get("reasoning") or {}
    seeds = ax.get("request_seeds") or {}
    out = []
    for t in sorted(seeds, key=int):
        def make(t=t):
            context, _a, question = build_vartrack(A4_RUNG, A4_CPT, chain_len=A4_CHAIN, seed=int(t))
            request = dict(params)
            request["seed"] = int(seeds[t])
            return {"model": model, "messages": [{"role": "user", "content": context + "\n\n" + question}],
                    "stream": False, **request}
        out.append(BodySpec("a4", t, "a4:reasoning", make, exactness="approximate", historical=model == entry,
                            cpt=A4_CPT, rung=A4_RUNG))
    return out


def a5_corpus(model, params, ids_doc, entry) -> list:
    from bench import m76_ids  # lazy
    lc = ((ids_doc or {}).get("axes") or {}).get("longctx") or {}
    cpt = ((lc.get("budget_inputs") or {}).get("counter") or {}).get("chars_per_token")
    frozen_counts = (lc.get("budget_inputs") or {}).get("prompt_tokens") or {}
    out = []
    for item in (lc.get("items") or []) + (lc.get("smoke_items") or []):
        def make(item=item):
            msgs = m76_ids.prompt_messages(item, cpt, lc.get("chain_len") or m76_ids.A5_CHAIN_LEN)
            return {"model": model, "messages": msgs, "stream": False,
                    **dict(params, seed=m76_ids.row_sampler_seed(item))}
        out.append(BodySpec("a5", item["id"], f"a5:{item['task']}", make, exactness="exact", historical=model == entry,
                            frozen_prompt_tokens=frozen_counts.get(item["id"]), cpt=cpt))
    return out


# ---- C89
def _ordered(body_parts):
    out = {}
    for k, v in body_parts:
        out[k] = v
    return out


C89_SERIALISATIONS = {
    "json": lambda b: json.dumps(b).encode(),
    "json-utf8": lambda b: json.dumps(b, ensure_ascii=False).encode("utf-8"),
    "compact": lambda b: json.dumps(b, separators=(",", ":")).encode(),
    "canon": canon,
    "sorted": lambda b: json.dumps(b, sort_keys=True).encode(),
    "indent1": lambda b: json.dumps(b, indent=1).encode(),
    "indent2": lambda b: json.dumps(b, indent=2).encode(),
    "indent2-sorted": lambda b: json.dumps(b, indent=2, sort_keys=True).encode(),
    "indent2-nl": lambda b: (json.dumps(b, indent=2) + "\n").encode(),
    "indent1-nl": lambda b: (json.dumps(b, indent=1) + "\n").encode(),
    "json-nl": lambda b: (json.dumps(b) + "\n").encode(),
}


def c89_orders(model, messages, params, seed) -> dict:
    p = {k: v for k, v in params.items() if k != "seed"}
    return {"probe+seed": _ordered([("model", model), ("messages", messages), ("stream", False), *p.items(),
                                    ("seed", seed)]),
            "probe-seed-first": _ordered([("model", model), ("messages", messages), ("stream", False), ("seed", seed),
                                          *p.items()]),
            "params-first": _ordered([("model", model), ("messages", messages), *p.items(), ("seed", seed),
                                      ("stream", False)]),
            "no-stream": _ordered([("model", model), ("messages", messages), *p.items(), ("seed", seed)])}


def c89_match(model, messages, params, seed, want: str | None):
    """(body, how) for the first (order, serialisation) whose bytes hash to `want`, else (probe-order body, None)."""
    orders = c89_orders(model, messages, params, seed)
    if want:
        for oname, b in orders.items():
            for sname, fn in C89_SERIALISATIONS.items():
                if sha256_bytes(fn(b)) == want:
                    return b, f"{oname}/{sname}"
    return orders["probe+seed"], None


def c89_inputs(root=None, workdir=None) -> dict:
    """The C89 record's items with their recorded request sha256, chars per token and captured request paths."""
    root = Path(root or paths.default_results_root())
    rec = json.loads((root / C89_RECORD.name).read_text())
    model = rec["model"]
    proto = rec["protocol"]
    shas, cpt, captured = {}, None, {}
    for axis in ("retrieval", "reasoning"):
        res = _load_json(root / model / (C89_STEM.format(axis=axis) + ".json")) or {}
        for r in res.get("records") or []:
            for row in r.get("rows") or []:
                if row.get("id") and row.get("request_sha256"):
                    shas[row["id"]] = row["request_sha256"]
        prov = _load_json(root / model / (C89_STEM.format(axis=axis) + ".provenance.json")) or {}
        cal = prov.get("calibration") or {}
        if cal.get("request_sha256"):
            shas.setdefault("calibration", cal["request_sha256"])
        if cpt is None and isinstance(cal.get("chars_per_token"), (int, float)):
            cpt = cal["chars_per_token"]
        for j in prov.get("journal") or []:
            if j.get("request_path") and j.get("label"):
                src = str(j.get("source_root") or f"$STACK_WORKDIR/{C89_CAPTURE}")
                captured.setdefault(j["label"], []).append({"axis": axis, "source_root": src,
                                                            "request_path": j["request_path"],
                                                            "request_sha256": j.get("request_sha256")})
    return {"record": rec, "model": model, "protocol": proto, "shas": shas, "cpt": cpt, "captured": captured,
            "workdir": workdir}


def _captured_body(label, want, c, workdir):
    if workdir is None:
        return None
    for ent in c.get("captured", {}).get(label) or []:
        root = ent["source_root"].replace("$STACK_WORKDIR", str(workdir))
        for p in (Path(root) / ent["axis"] / ent["request_path"], Path(root) / ent["request_path"]):
            if p.is_file():
                raw = p.read_bytes()
                if sha256_bytes(raw) == want:
                    try:
                        return json.loads(raw)
                    except ValueError:
                        return None
    return None


def c89_corpus(model, c) -> list:
    """Bodies of the C89 record; exactness decided on the record's model (see the module docstring)."""
    from bench.reasoning import build_vartrack  # lazy
    from bench.retrieval import build_context, make_question  # lazy
    proto, rec_model, cpt = c["protocol"], c["model"], c["cpt"]
    out = []

    def item_messages(axis, it):
        if axis == "retrieval":
            context, needles = build_context(it["ctx"], cpt, seed=it["prompt_seed"])
            return [{"role": "user", "content": context + "\n\n" + make_question(needles)}]
        context, _a, question = build_vartrack(it["ctx"], cpt, chain_len=A4_CHAIN, seed=it["prompt_seed"])
        return [{"role": "user", "content": context + "\n\n" + question}]

    jobs = []
    for axis in ("retrieval", "reasoning"):
        for it in ((proto.get("axes") or {}).get(axis) or {}).get("items") or []:
            jobs.append((it["id"], f"c89:{axis}", lambda axis=axis, it=it: item_messages(axis, it), proto["params"],
                         it["sampler_seed"]))
    cal = proto.get("calibration") or {}
    jobs.append(("calibration", "c89:calibration", lambda: [{"role": "user", "content": cal.get("text")}],
                 cal.get("params") or {}, cal.get("seed")))
    for label, kind, msgs_fn, params, seed in jobs:
        want = c["shas"].get(label)

        def resolve(label=label, msgs_fn=msgs_fn, params=params, seed=seed, want=want):
            body, how = c89_match(rec_model, msgs_fn(), params, seed, want)
            if how is None:
                cap = _captured_body(label, want, c, c.get("workdir"))
                if cap is not None:
                    return cap, "captured request file"
            return body, how
        # one resolution per label, shared by every model (the record's model decides exactness)
        cache = c.setdefault("resolved", {}).setdefault(label, {})

        def make(resolve=resolve, cache=cache):
            if "b" not in cache:
                cache["b"], cache["how"] = resolve()
            b = dict(cache["b"])
            if b.get("model") != model:
                b["model"] = model
            return b

        def how(resolve=resolve, cache=cache):
            if "b" not in cache:
                cache["b"], cache["how"] = resolve()
            return cache["how"]
        spec = BodySpec("c89", label, kind, make, exactness=None, historical=model == rec_model, recorded_sha256=want,
                        model_substituted=model != rec_model)
        spec.meta["how"] = how
        out.append(spec)
    return out


def c89_resolve_exactness(spec) -> None:
    how = spec.meta.pop("how", None)
    h = how() if callable(how) else spec.meta.get("match")
    spec.meta["match"] = h
    # exact only for the model that sent the recorded bytes; the substituted bodies were never sent (approximate)
    spec.exactness = "exact" if h and not spec.meta.get("model_substituted") else "approximate"


# ---- identity fixtures
def identity_corpus(model, fdoc) -> tuple[list, list]:
    """(text fixture specs, vision fixture ids) of one model from the frozen identity fixtures."""
    m = next((x for x in (fdoc or {}).get("models") or [] if x.get("model") == model), None)
    if m is None:
        return [], []
    out, vision = [], []
    for f in m.get("fixtures") or []:
        if f.get("kind") == "vision":
            vision.append(f["id"])
            continue
        body = f["body"]
        out.append(BodySpec("identity", f["id"], f"identity:{f['kind']}", lambda body=body: json.loads(json.dumps(body)),
                            exactness="exact", historical=True, frozen_body_sha256=f.get("body_sha256")))
    return out, vision


# ---- tg exports
def export_ok(doc) -> bool:
    info = doc.get("info") if isinstance(doc, dict) else None
    return (isinstance(info, dict) and isinstance(info.get("id"), str) and info["id"].startswith("ses_")
            and isinstance(doc.get("messages"), list))


def export_model(doc, path=None) -> str | None:
    m = ((doc.get("info") or {}).get("model") or {}).get("id")
    if m:
        return m
    for msg in doc.get("messages") or []:
        mm = (msg.get("model") or {}).get("id") if isinstance(msg, dict) else None
        if mm:
            return mm
    parts = Path(str(path or "")).parts
    if "opencode_transcripts" in parts:
        i = parts.index("opencode_transcripts")
        if i + 1 < len(parts):
            return parts[i + 1]
    return None


def stratum_of(path) -> tuple[str, str | None]:
    m = EXPORT_NAME_RE.match(Path(str(path)).name)
    lang = m.group("lang") if m else None
    return ("tg2" if lang in TG2_LANGS else "tg1"), lang


class ExportReadError:
    """In place of an export's doc: the export file / evidence blob could not be read or parsed (Sol round 2 item 12:
    carried into the tg verdict as a scan error, never skipped). A parsed document that is not an opencode v2 export
    (`export_ok` false) is not one: it is not an export."""

    def __init__(self, error: str, broken: bool = False):
        self.error = error
        self.broken = broken      # L65: the bytes were read but the recorded export is empty / not valid JSON

    def __repr__(self):
        return f"ExportReadError({self.error!r})"


def discover_workdir_exports(workdir) -> list:
    """[(path, doc)] of every opencode v2 export under $STACK_WORKDIR/opencode_transcripts/ (sorted paths); a file that
    cannot be read or parsed is (path, ExportReadError)."""
    if workdir is None:
        return []
    root = Path(workdir) / "opencode_transcripts"
    out = []
    if not root.is_dir():
        return out

    def walk_error(e):   # Sol round 3 blocker: an unreadable directory is a scan error naming it, never skipped
        out.append((Path(getattr(e, "filename", None) or root),
                    ExportReadError(f"unreadable directory: {type(e).__name__}: {scrub(str(e))[:200]}")))

    for dp, dns, fns in os.walk(root, onerror=walk_error):
        dns.sort()
        for fn in sorted(fns):
            if not EXPORT_NAME_RE.match(fn):
                continue
            p = Path(dp) / fn
            try:
                raw = p.read_bytes()
            except OSError as e:       # an instrument problem: a scan error (ERROR)
                out.append((p, ExportReadError(f"{type(e).__name__}: {scrub(str(e))[:200]}")))
                continue
            try:
                doc = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:   # L65: a recorded-broken export (listed)
                out.append((p, ExportReadError(f"{type(e).__name__}: {scrub(str(e))[:200]}", broken=True)))
                continue
            except ValueError as e:   # Sol round 3: any other decoder failure (e.g. the int-digit limit) is a scan error
                out.append((p, ExportReadError(f"{type(e).__name__}: {scrub(str(e))[:200]}")))
                continue
            if export_ok(doc):
                out.append((p, doc))
            else:   # checker delivery 3 finding 1: listed with the broken exports, never dropped without a trace
                out.append((p, ExportReadError("parsed, but not an opencode v2 export", broken=True)))
    return out


def _git(repo, *args, input_bytes=None, timeout=600):
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, input=input_bytes, timeout=timeout)


def evidence_ref(repo) -> str | None:
    for ref in ("refs/heads/evidence", "refs/remotes/origin/evidence"):
        r = _git(repo, "rev-parse", "--verify", "--quiet", ref, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            return ref
    return None


def discover_evidence_exports(repo, ref) -> list:
    """[(ref:path, doc)] of every export blob on `ref` (git ls-tree + git cat-file --batch; never a checkout); a blob
    that is missing or cannot be parsed is (ref:path, ExportReadError)."""
    r = _git(repo, "ls-tree", "-r", "-z", "--name-only", ref)
    if r.returncode != 0:
        raise Refused(f"git ls-tree {ref} failed (rc {r.returncode})")
    names = [n for n in r.stdout.decode("utf-8", "replace").split("\0")
             if n and "opencode_transcripts/" in n and EXPORT_NAME_RE.match(n.rsplit("/", 1)[-1])]
    if not names:
        return []
    req = "".join(f"{ref}:{n}\n" for n in names).encode()
    cat = _git(repo, "cat-file", "--batch", input_bytes=req, timeout=3600)
    if cat.returncode != 0:
        raise Refused(f"git cat-file --batch on {ref} failed (rc {cat.returncode})")
    data, pos, out = cat.stdout, 0, []
    for n in names:
        nl = data.index(b"\n", pos)
        header = data[pos:nl].decode()
        pos = nl + 1
        if header.endswith(" missing"):
            out.append((f"{ref}:{n}", ExportReadError("git cat-file: the blob is missing")))
            continue
        size = int(header.split()[2])
        blob = data[pos:pos + size]
        pos += size + 1
        try:
            doc = json.loads(blob.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:   # L65: a recorded-broken export (listed)
            out.append((f"{ref}:{n}", ExportReadError(f"{type(e).__name__}: {scrub(str(e))[:200]}", broken=True)))
            continue
        except ValueError as e:   # Sol round 3: any other decoder failure (e.g. the int-digit limit) is a scan error
            out.append((f"{ref}:{n}", ExportReadError(f"{type(e).__name__}: {scrub(str(e))[:200]}")))
            continue
        if export_ok(doc):
            out.append((f"{ref}:{n}", doc))
        else:   # checker delivery 3 finding 1: listed with the broken exports, never dropped without a trace
            out.append((f"{ref}:{n}", ExportReadError("parsed, but not an opencode v2 export", broken=True)))
    return out


def export_strings(doc) -> list:
    """[(field, string)] of an export: user text, reasoning text, assistant text, tool input (every key / value), tool
    result strings."""
    out = []

    def walk(x, path):
        if isinstance(x, str):
            out.append((path, x))
        elif isinstance(x, dict):
            for k, v in x.items():
                out.append((f"{path}.<key>", str(k)))
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for v in x:
                walk(v, path)
    for msg in doc.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "user":
            if isinstance(msg.get("text"), str):
                out.append(("user", msg["text"]))
            continue
        if msg.get("type") != "assistant":
            continue
        for part in msg.get("content") or []:
            if not isinstance(part, dict):
                continue
            t = part.get("type")
            if t == "reasoning" and isinstance(part.get("text"), str):
                out.append(("reasoning", part["text"]))
            elif t == "text" and isinstance(part.get("text"), str):
                out.append(("assistant_text", part["text"]))
            elif t == "tool":
                st = part.get("state") or {}
                if isinstance(part.get("name"), str):
                    out.append(("tool_name", part["name"]))
                walk(st.get("input"), "tool_input")
                for c in st.get("content") or []:
                    if isinstance(c, dict) and isinstance(c.get("text"), str):
                        out.append(("tool_result", c["text"]))
                if isinstance(st.get("error"), str):
                    out.append(("tool_result", st["error"]))
    return out


def export_turns(doc) -> list:
    """The reconstructed chat messages of an export, in order: user text; per assistant message one assistant turn
    (content = text parts, reasoning_content = reasoning parts, structured tool_calls) followed by one tool message per
    call (its text contents). Returns [(message, assistant_index or None)]."""
    msgs = []
    k = 0
    for msg in doc.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "user" and isinstance(msg.get("text"), str):
            msgs.append(({"role": "user", "content": msg["text"]}, None))
        elif msg.get("type") == "assistant":
            text, reasoning, calls, results = [], [], [], []
            for part in msg.get("content") or []:
                if not isinstance(part, dict):
                    continue
                t = part.get("type")
                if t == "reasoning" and isinstance(part.get("text"), str):
                    reasoning.append(part["text"])
                elif t == "text" and isinstance(part.get("text"), str):
                    text.append(part["text"])
                elif t == "tool":
                    st = part.get("state") or {}
                    cid = str(part.get("id"))
                    calls.append({"id": cid, "type": "function",
                                  "function": {"name": part.get("name"), "arguments": json.dumps(st.get("input") or {})}})
                    res = [c["text"] for c in st.get("content") or [] if isinstance(c, dict) and isinstance(c.get("text"), str)]
                    if not res and isinstance(st.get("error"), str):
                        res = [st["error"]]
                    results.append({"role": "tool", "tool_call_id": cid, "content": "\n".join(res)})
            a = {"role": "assistant", "content": "".join(text)}
            if reasoning:
                a["reasoning_content"] = "".join(reasoning)
            if calls:
                a["tool_calls"] = calls
            msgs.append((a, k))
            for r in results:
                msgs.append((r, k))
            k += 1
    return msgs


def export_shapes(doc) -> list:
    """[(kind, messages)]: the first request, the continuation after the first tool results, the final request
    (duplicates collapse; the later kind names a body equal to an earlier one as `same_as`)."""
    return [(k, ms) for k, ms, slot in _shape_slots(doc) if slot == "body"]


def _shape_slots(doc) -> list:
    """[(kind, messages or None, slot)] of the three shape slots; slot `body`, `same_as:<kind>` (a duplicate
    collapses into the earlier body) or `absent: ...` (no continuation: the first assistant turn calls no tool)."""
    turns = export_turns(doc)
    firsts = [i for i, (m, a) in enumerate(turns) if m["role"] == "assistant"]
    if not firsts:
        return []
    shapes = [("first", [m for m, _ in turns[:firsts[0]]])]
    a0 = turns[firsts[0]][0]
    if a0.get("tool_calls"):
        end = firsts[0] + 1
        while end < len(turns) and turns[end][0]["role"] == "tool" and turns[end][1] == 0:
            end += 1
        shapes.append(("continuation", [m for m, _ in turns[:end]]))
    else:
        shapes.append(("continuation", None))
    shapes.append(("final", [m for m, _ in turns[:firsts[-1]]]))
    out, seen = [], []
    for kind, ms in shapes:
        if ms is None:
            out.append((kind, None, "absent: the first assistant turn calls no tool"))
            continue
        same = next((k for k, s in seen if s == ms), None)
        out.append((kind, ms, f"same_as:{same}" if same else "body"))
        if same is None:
            seen.append((kind, ms))
    return out


def export_shape_slots(doc) -> dict:
    """{kind: slot} of an export's three shape slots ({} when it has no assistant turn)."""
    return {k: slot for k, _ms, slot in _shape_slots(doc)}


def export_eligible(doc) -> bool:
    """The shape sample's eligibility (Sol round 2 item 1): the export's first assistant turn calls a tool, so it has a
    first request, a continuation after the first tool results and a final request. An export whose turns cannot be
    reconstructed raises (the caller records it)."""
    first = next((m for m, _a in export_turns(doc) if m["role"] == "assistant"), None)
    return bool(first and first.get("tool_calls"))


def _eligible(e) -> bool:
    try:
        return export_eligible(e["doc"])
    except Exception:  # noqa: BLE001 -- never sampled; `tg_eligibility_errors` lists it
        return False


def tg_eligibility_errors(exports: list) -> list:
    out = []
    for e in exports:
        try:
            export_eligible(e["doc"])
        except Exception as x:  # noqa: BLE001
            out.append({"session": e.get("session"), "path": e.get("path"),
                        "error": f"{type(x).__name__}: {scrub(str(x))[:200]}"})
    return out


def tg_eligible_counts(exports: list) -> dict:
    """{stratum: eligible exports} (tg1 / tg2)."""
    out = {"tg1": 0, "tg2": 0}
    for e in exports:
        if _eligible(e):
            out[e["stratum"]] = out.get(e["stratum"], 0) + 1
    return out


def event_stream_strings(text: str) -> dict:
    """C480: {strings: [(field, string)], unparsed: n} of an opencode `events.jsonl` (its `run --format json` stream):
    visible text, every tool name / input key and value / output string. Reasoning is not recorded in the stream."""
    out, bad = [], 0

    def walk(x, path):
        if isinstance(x, str):
            out.append((path, x))
        elif isinstance(x, dict):
            for k, v in x.items():
                out.append((f"{path}.<key>", str(k)))
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for v in x:
                walk(v, path)
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(e, dict) and e.get("type") == "error":   # checker delivery 6: the session's own error text
            walk(e.get("error"), "session.error")
            continue
        part = e.get("part") if isinstance(e, dict) else None
        if not isinstance(part, dict):
            continue
        if e.get("type") == "text" and isinstance(part.get("text"), str):
            out.append(("assistant", part["text"]))
        elif e.get("type") == "tool_use":
            if isinstance(part.get("tool"), str):
                out.append(("tool.name", part["tool"]))
            st = part.get("state") if isinstance(part.get("state"), dict) else {}
            walk(st.get("input"), "tool.input")
            if isinstance(st.get("output"), str):
                out.append(("tool.result", st["output"]))
            walk(st.get("error"), "tool.error")   # checker delivery 6: a failed tool call's error text
    return {"strings": out, "unparsed": bad}


def read_git_blob(repo, spec):
    """The bytes of `ref:path` in `repo`, or None when it does not exist (C480)."""
    r = _git(repo, "cat-file", "blob", spec, timeout=120)
    return r.stdout if r.returncode == 0 else None


def recover_events(source, real, repo=None) -> dict:
    """C480: the sibling event stream of a recorded-broken export -- {strings, unparsed} or {error}."""
    try:
        if source == "workdir":
            ev = Path(str(real)[:-len(".json")] + ".events.jsonl")
            if not ev.exists():
                return {"error": "no event stream beside the export"}
            text = ev.read_bytes().decode("utf-8", "replace")
        else:
            blob = read_git_blob(repo, str(real)[:-len(".json")] + ".events.jsonl")
            if blob is None:
                return {"error": "no event stream beside the export"}
            text = blob.decode("utf-8", "replace")
        got = event_stream_strings(text)
        if not got["strings"]:   # checker delivery 6: nothing recovered is never a clean recovery
            return {"error": f"the event stream yielded no recoverable string ({got['unparsed']} unparsed line(s))"}
        return got
    except Exception as e:  # noqa: BLE001 -- the export stays listed broken, with the reason
        return {"error": f"the event stream could not be read ({type(e).__name__}: {scrub(str(e))[:160]})"}


def tg_sample(exports: list) -> list:
    """TG_SAMPLE exports, stratified tg1 / tg2 (half each; all of a stratum when it is smaller), drawn only from the
    eligible exports (`export_eligible`)."""
    by = {"tg1": [], "tg2": []}
    for e in exports:
        if _eligible(e):
            by[e["stratum"]].append(e)
    rng = random.Random(TG_SAMPLE_SEED)
    out = []
    for s in ("tg1", "tg2"):
        pool = sorted(by[s], key=lambda e: e["session"])
        k = min(TG_SAMPLE // 2, len(pool))
        out += rng.sample(pool, k)
    return out


def tg_corpus(model, params, sample) -> list:
    """Three specs per sampled export, one per shape slot: a `body`; a `same_as:<kind>` slot (its body is
    byte-identical to the earlier kind's, so its records reuse that comparison through the memo and carry `same_as`);
    an `absent` slot (cannot occur in an eligible sample) is a spec that is never built nor run -- missing."""
    out = []
    for e in sample:
        for kind, msgs, slot in _shape_slots(e["doc"]):
            meta = {"session_model": e.get("model"), "slot": slot}
            if msgs is None:
                meta["absent"] = slot
            elif slot.startswith("same_as:"):
                meta["same_as"] = slot.split(":", 1)[1]

            def make(msgs=msgs):
                if msgs is None:
                    raise Refused("an absent shape slot has no body")
                return {"model": model, "messages": json.loads(json.dumps(msgs)), "stream": True, **params}
            out.append(BodySpec("tg", e["session"], f"tg:{e['stratum']}:{kind}", make, exactness="approximate",
                                historical=e.get("model") == model, **meta))
    return out


# ================================================================================================== the worker
def busy_strings() -> tuple:
    from bench import chain_ops  # lazy
    return tuple(chain_ops.BUSY)


def worker_argv(side: str, wt: Path) -> list:
    """`<arm>/.venv/bin/python -B -c WORKER_BOOT <WORKER_FILE> <side>`: the worker's source is read from its file, so
    no argv element carries the source (whose import paths match the stack's stop sweep and busy censuses); refuses
    when any element holds a `chain_ops.BUSY` string."""
    argv = [str(Path(wt) / ".venv" / "bin" / "python"), "-B", "-c", WORKER_BOOT, str(WORKER_FILE), side]
    hit = sorted({b for b in busy_strings() for x in argv if b in x})
    if hit:
        raise Refused(f"{side}: the worker argv would carry chain_ops.BUSY string(s) {hit}")
    return argv


class ArmWorker:
    """One worker process: `worker_argv` (the arm's interpreter, `-B`), the arm's served launch environment
    (`served_launch_env`: override variables cleared, its cache settings, offline, PYTHONDONTWRITEBYTECODE), cwd = the
    arm. JSON lines on stdin; replies read by a thread (timeouts); stderr kept as a tail (never written to disk)."""

    def __init__(self, side: str, wt: Path):
        self.side, self.wt = side, Path(wt)
        exe = self.wt / ".venv" / "bin" / "python"
        if not exe.exists():
            raise Refused(f"{side}: {portable(exe)} does not exist (the arm's interpreter runs its side)")
        self.argv = worker_argv(side, self.wt)
        self.env = served_launch_env(self.wt)
        self.proc = subprocess.Popen(self.argv, cwd=str(self.wt), env=self.env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     encoding="utf-8", bufsize=1)
        self.q: queue.Queue = queue.Queue()
        self.tail: list = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._err, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.q.put(line)
        self.q.put(None)

    def _err(self):
        for line in self.proc.stderr:
            self.tail = (self.tail + [line.rstrip()])[-40:]

    def send(self, msg: dict) -> None:
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise WorkerFault(f"{self.side}: write failed ({type(e).__name__}); stderr: {self.stderr_tail()}") from e

    def recv(self, timeout: float) -> dict:
        try:
            line = self.q.get(timeout=timeout)
        except queue.Empty as e:
            raise WorkerFault(f"{self.side}: no reply within {timeout} s") from e
        if line is None:
            raise WorkerFault(f"{self.side}: worker exited (rc {self.proc.poll()}); stderr: {self.stderr_tail()}")
        try:
            return json.loads(line)
        except ValueError as e:
            raise WorkerFault(f"{self.side}: unreadable reply {line[:120]!r}") from e

    def request(self, msg: dict, timeout: float) -> dict:
        self.send(msg)
        return self.recv(timeout)

    def stderr_tail(self) -> str:
        return scrub(" | ".join(self.tail[-5:]))[:600]

    def close(self) -> None:
        try:
            if self.proc.poll() is None:
                self.send({"op": "close"})
                self.recv(30)
        except WorkerFault:
            pass
        finally:
            self.kill()

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                pass


class WorkerFault(RuntimeError):
    """A worker died, timed out or wrote garbage (a harness fault: the body is retried once on a restarted worker)."""


def default_spawn(side: str, wt: Path):
    return ArmWorker(side, wt)


# ================================================================================================== provenance
def checkout_facts(path: Path) -> dict:
    """HEAD and `git status --porcelain` (tracked and untracked) of a fork checkout."""
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(path), capture_output=True, text=True, timeout=60)
        st = subprocess.run(["git", "status", "--porcelain"], cwd=str(path), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return {"head": None, "dirty": None, "error": type(e).__name__}
    if head.returncode != 0 or st.returncode != 0:
        return {"head": None, "dirty": None, "error": f"git rc {head.returncode}/{st.returncode}"}
    lines = [x for x in st.stdout.splitlines() if x.strip()]
    return {"head": head.stdout.strip(), "dirty": bool(lines), "dirty_entries": len(lines)}


def checkout_problems(side: str, facts: dict, want: str) -> list:
    p = []
    if facts.get("head") is None:
        return [f"{side}: src/mlx-vlm HEAD unreadable ({facts.get('error')})"]
    if not str(facts["head"]).startswith(want):
        p.append(f"{side}: src/mlx-vlm HEAD {facts['head'][:12]} is not the stated {want}")
    if facts.get("dirty") is not False:
        p.append(f"{side}: src/mlx-vlm has uncommitted changes ({facts.get('dirty_entries')} entries)")
    return p


def _inside(f, root) -> bool:
    rf, rr = os.path.realpath(str(f or "")), os.path.realpath(str(root))
    return bool(f) and (rf == rr or rf.startswith(rr + os.sep))


def side_problems(side: str, hello: dict, loaded: dict | None, wt: Path, snapshot_dir, driver_shas: dict) -> list:
    """The side ran the arm's interpreter, imported only the arm's mlx_vlm, loaded the driver's snapshot and saw the
    same snapshot files the driver hashed."""
    wt = Path(wt)
    p = []
    if os.path.realpath(str(hello.get("prefix") or "")) != os.path.realpath(wt / ".venv"):
        p.append(f"{side}: the worker runs the interpreter of {portable(hello.get('prefix'))}, not the arm's .venv")
    src = wt / "src" / "mlx-vlm"
    if not _inside(hello.get("mlx_vlm_file"), src):
        p.append(f"{side}: mlx_vlm resolves at {portable(hello.get('mlx_vlm_file'))}, outside the arm's src/mlx-vlm")
    if loaded is not None:
        out = [m for m in loaded.get("modules") or [] if not _inside(m, src)]
        if out:
            p.append(f"{side}: {len(out)} imported mlx_vlm module(s) outside the arm's src/mlx-vlm "
                     f"(first {portable(out[0])})")
        if not loaded.get("modules"):
            p.append(f"{side}: the worker reports no imported mlx_vlm module")
        if os.path.realpath(str(loaded.get("model_dir") or "")) != os.path.realpath(str(snapshot_dir)):
            p.append(f"{side}: loaded {portable(loaded.get('model_dir'))}, not the snapshot {portable(snapshot_dir)}")
        if (loaded.get("snapshot") or {}) != driver_shas:
            diff = sorted(k for k in set(driver_shas) | set(loaded.get("snapshot") or {})
                          if driver_shas.get(k) != (loaded.get("snapshot") or {}).get(k))
            p.append(f"{side}: snapshot files differ from the driver's hashes: {diff}")
        if side == R1:
            rc = loaded.get("recertify") or {}
            for k in ("file", "fn_file"):
                if not _inside(rc.get(k), src):
                    p.append(f"{side}: recertify_request's {k} {portable(rc.get(k))} lies outside the arm's src/mlx-vlm")
    return p


def module_problems(side: str, modules: list, wt: Path) -> list:
    src = Path(wt) / "src" / "mlx-vlm"
    out = [m for m in modules or [] if not _inside(m, src)]
    return [f"{side}: {len(out)} imported mlx_vlm module(s) outside the arm's src/mlx-vlm (first {portable(out[0])})"] \
        if out else []


# ================================================================================================== comparison
def side_rejection(side: str, res: dict):
    if side == TODAY:
        return res.get("rejected")
    rej = res.get("rejected")
    return rej.get("new") if isinstance(rej, dict) and ("new" in rej) else rej


def first_diff(a, b):
    if a is None or b is None or a == b:
        return None
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))


def compare_mode(scan: dict, t: dict, r: dict) -> dict:
    """One prefix mode of one body: the comparison fields and its status."""
    t_ids, r_ids = t.get("ids"), r.get("ids")
    t_rej, r_rej = side_rejection(TODAY, t), side_rejection(R1, r)
    err = []
    for side, res, rej in ((TODAY, t, t_rej), (R1, r, r_rej)):
        if res.get("error"):
            err.append(f"{side}: {res['error']}")
        elif res.get("unsupported"):
            err.append(f"{side}: unsupported: {res['unsupported']}")
        elif res.get("ids") is None and rej is None:
            err.append(f"{side}: neither ids nor a rejection")
    identical = t_ids is not None and r_ids is not None and t_ids == r_ids
    fd = first_diff(t_ids, r_ids)
    r_today = r.get("today_ids")
    r_today_rej = (r.get("rejected") or {}).get("today") if isinstance(r.get("rejected"), dict) else None
    if t_ids is not None or r_today is not None:
        emulation = t_ids == r_today
    else:
        emulation = (t_rej is not None) == (r_today_rej is not None)
    lti = t.get("literal_token_index")
    before = None
    if fd is not None and not scan["free"]:
        before = None if lti is None else fd < lti
    if err:
        status = "error"
    elif not scan["free"]:
        status = "literal"
    elif t_rej is not None and r_rej is not None:
        status = "both_reject"
    elif (t_rej is None) != (r_rej is None):
        status = "fail:one_side_reject"
    elif not identical:
        status = "fail:ids"
    elif r.get("affected") is True:
        status = "fail:affected"
    elif r.get("affected") is not False:     # the guard that the two literal tests agree: only an exact false passes
        err.append(f"{R1}: affected is {r.get('affected')!r}, not exactly false")
        status = "error"
    elif emulation is False:                 # listed, never counted as a pass (the verdict is not changed by it)
        status = "emulation_disagrees"
    else:
        status = "pass"
    return {"status": status, "identical": identical, "first_diff": fd, "literal_token_index": lti,
            "diff_before_literal": before, "emulation_agrees": emulation, "affected": r.get("affected"),
            "thinking_literal": r.get("thinking_literal"), "normalisation_differs": r.get("normalisation_differs"),
            "profile": r.get("profile"), "errors": err,
            "today": {"n": None if t_ids is None else len(t_ids), "sha256": digest(t_ids), "rejected": t_rej},
            "r1": {"n": None if r_ids is None else len(r_ids), "sha256": digest(r_ids), "rejected": r_rej,
                   "today_ids_n": None if r_today is None else len(r_today), "today_ids_sha256": digest(r_today),
                   "identical_reported": r.get("identical"), "model": r.get("model")},
            "scan_disagrees": bool(scan["thinking"]) != bool(r.get("thinking_literal"))
            if r.get("thinking_literal") is not None else None}


def make_records(model: str, spec: BodySpec, bsha: str, scan: dict, t_modes: dict, r_modes: dict) -> list:
    out = []
    for mode in MODES:
        k = json.dumps(mode)
        c = compare_mode(scan, t_modes.get(k) or {"error": "no result for this mode"},
                         r_modes.get(k) or {"error": "no result for this mode"})
        out.append({"schema": SCHEMA_RECORD, "model": model, "corpus": spec.corpus, "item": spec.item, "kind": spec.kind,
                    "mode": MODE_NAME[mode], "prefix_policy": mode, "body_sha256": bsha, "exactness": spec.exactness,
                    "historical": spec.historical,
                    **{k2: v for k2, v in spec.meta.items() if k2 in ("m76_frozen", "match", "model_substituted",
                                                                      "frozen_prompt_tokens", "session_model",
                                                                      "same_as")},
                    "literal": {"free": scan["free"], "spellings": scan["spellings"], "thinking": scan["thinking"],
                                "media": scan["media"], "fields": sorted(scan["fields"])},
                    **c})
    return out


def error_records(model, spec: BodySpec, bsha, scan, why: str) -> list:
    return make_records(model, spec, bsha, scan, {json.dumps(m): {"error": why} for m in MODES},
                        {json.dumps(m): {"error": why} for m in MODES})


# ===================================================================================================== verdicts
def model_verdict(records: list, expected: list, problems: list, *, smoke: bool = False) -> dict:
    """PASS / FAIL / ERROR of one model from its records, the manifest's expected (corpus, kind, item) keys and the
    model-level problems (snapshot, provenance, validation, faults)."""
    seen: dict = {}
    for r in records:
        seen.setdefault(f"{r['corpus']}|{r['kind']}|{r['item']}", set()).add(r["mode"])
    want = set(MODE_NAME.values())
    expected = sorted(expected)            # one canonical order in `run` and `report` (Sol round 2, new finding)
    missing = [k for k in expected if seen.get(k, set()) != want]
    counts: dict = {}
    listings = {"fail": [], "error": [], "both_reject": [], "literal": [], "emulation_disagrees": [], "scan_disagrees": [],
                "diff_before_literal": [], "media": []}
    def blank():
        return {"expected": 0, "records": 0, "kinds": {}, "pass": 0, "fail": 0, "error": 0, "both_reject": 0,
                "literal": 0, "literal_changed": 0, "emulation_disagrees": 0, "exact": 0, "approximate": 0}
    for r in records:
        c = counts.setdefault(r["corpus"], blank())
        c["records"] += 1
        c["kinds"][r["kind"]] = c["kinds"].get(r["kind"], 0) + 1
        c["exact" if r.get("exactness") == "exact" else "approximate"] += 1
        st = r["status"]
        ref = {"corpus": r["corpus"], "kind": r["kind"], "item": r["item"], "mode": r["mode"],
               "exactness": r.get("exactness")}
        if st == "pass":
            c["pass"] += 1
        elif st == "emulation_disagrees":
            c["emulation_disagrees"] += 1
        elif st.startswith("fail"):
            c["fail"] += 1
            listings["fail"].append({**ref, "why": st.split(":", 1)[1], "first_diff": r.get("first_diff"),
                                     "today_n": r["today"]["n"], "r1_n": r["r1"]["n"]})
        elif st == "error":
            c["error"] += 1
            listings["error"].append({**ref, "errors": r.get("errors")})
        elif st == "both_reject":
            c["both_reject"] += 1
            listings["both_reject"].append({**ref, "today": r["today"]["rejected"], "r1": r["r1"]["rejected"]})
        elif st == "literal":
            c["literal"] += 1
            changed = not r.get("identical")
            c["literal_changed"] += int(changed)
            listings["literal"].append({**ref, "spellings": r["literal"]["spellings"], "changed": changed,
                                        "first_diff": r.get("first_diff"),
                                        "literal_token_index": r.get("literal_token_index"),
                                        "diff_before_literal": r.get("diff_before_literal")})
            if changed and r.get("diff_before_literal") is not False:
                listings["diff_before_literal"].append({**ref, "first_diff": r.get("first_diff"),
                                                        "literal_token_index": r.get("literal_token_index"),
                                                        "flag": "before the first literal" if r.get("diff_before_literal")
                                                        else "literal position unknown"})
        if r.get("emulation_agrees") is False:
            listings["emulation_disagrees"].append(ref)
        if r.get("scan_disagrees"):
            listings["scan_disagrees"].append({**ref, "scan_thinking": r["literal"]["thinking"],
                                               "r1_thinking_literal": r.get("thinking_literal")})
    for k in expected:
        corpus = k.split("|", 1)[0]
        counts.setdefault(corpus, blank())["expected"] += 1
    for k in listings:                     # canonical order, whatever order the records arrive in
        listings[k].sort(key=lambda x: (str(x.get("corpus")), str(x.get("kind")), str(x.get("item")),
                                        str(x.get("mode"))))
    reasons = list(problems)
    if missing:
        reasons.append(f"{len(missing)} expected bodies missing or incomplete (first {missing[:3]})")
    if listings["error"]:
        reasons.append(f"{len(listings['error'])} body record(s) errored")
    if listings["both_reject"]:
        reasons.append(f"{len(listings['both_reject'])} literal-free body record(s) both sides reject (never a pass)")
    if listings["fail"]:
        verdict = "FAIL"
    elif reasons:
        verdict = "ERROR"
    else:
        verdict = "PASS"
    exact_free = [r for r in records if r.get("exactness") == "exact" and r["literal"]["free"]]
    return {"verdict": verdict, "smoke": smoke, "problems": list(problems), "reasons": reasons, "missing": missing[:50],
            "missing_n": len(missing),
            "counts": counts, "listings": listings,
            "claim": {"exact_literal_free_records": len(exact_free),
                      "exact_literal_free_identical": sum(1 for r in exact_free if r.get("identical")),
                      "approximate_literal_free_records": sum(1 for r in records if r.get("exactness") != "exact"
                                                              and r["literal"]["free"])}}


def overall(verdicts: dict, refused: bool, smoke: bool, partial: bool = False,
            diagnostic: bool = False) -> tuple[str, int]:
    """SMOKE (--limit), PARTIAL (a subset of models or corpora), DIAGNOSTIC (a sha override): exit 7, whatever the
    model verdicts show (never certifying); else FAIL 3, ERROR 2, PASS 0."""
    vs = [v["verdict"] for v in verdicts.values()]
    if smoke:
        return "SMOKE", EXIT_SMOKE
    if partial:
        return "PARTIAL", EXIT_PARTIAL
    if diagnostic:
        return "DIAGNOSTIC", EXIT_PARTIAL
    if "FAIL" in vs:
        return "FAIL", EXIT_FAIL
    if refused or "ERROR" in vs or not vs:
        return "ERROR", EXIT_REFUSED
    return "PASS", EXIT_OK


# ===================================================================================================== the anchor
def anchor_counts(cert_dir) -> tuple[dict, dict, list]:
    """({(arm, model, fixture): served prompt_tokens}, {arm: record facts}, problems) from the L62 records
    `full-{today,r1}-*.json` (complete, not smoke, schema r1-identity-arm/2; process 1 and 2 must agree)."""
    cert_dir = Path(cert_dir)
    out, facts, probs = {}, {}, []
    for arm in SIDES:
        files = sorted(p for p in cert_dir.glob(f"full-{arm}-*.json")
                       if not p.name.endswith((".raw.json", ".aborted.json", ".aborted.raw.json")))
        if not files:
            probs.append(f"no served identity record full-{arm}-*.json under {portable(cert_dir)}")
        for f in files:
            doc = _load_json(f)
            if not isinstance(doc, dict) or doc.get("schema") != R.SCHEMA_ARM or doc.get("status") != "complete":
                probs.append(f"{f.name}: not a complete {R.SCHEMA_ARM} record")
                continue
            if doc.get("arm") != arm or doc.get("smoke"):
                probs.append(f"{f.name}: arm {doc.get('arm')!r} smoke {doc.get('smoke')!r} (need the full {arm} run)")
                continue
            subs = (doc.get("pins") or {}).get("submodules") or {}
            facts.setdefault(arm, []).append({"file": f.name, "sha256": sha256_file(f),
                                              "fixtures_sha256": doc.get("fixtures_sha256"),
                                              "pins": {"mlx_vlm": (subs.get("src/mlx-vlm") or {}).get("checked_out"),
                                                       "mlx_serve": (subs.get("src/mlx-serve") or {}).get("checked_out")}})
            for m in doc.get("models") or []:
                for pr in m.get("processes") or []:
                    for row in pr.get("rows") or []:
                        key = (arm, m.get("model"), row.get("fixture"))
                        pt = (row.get("identity") or {}).get("prompt_tokens")
                        if key in out and out[key] != pt:
                            probs.append(f"{f.name}: {key[1]} {key[2]} prompt_tokens differ between processes")
                        out.setdefault(key, pt)
    return out, facts, probs


# ======================================================================================================== the run
class Watch(threading.Thread):
    def __init__(self, state: dict, estimate_s: float):
        super().__init__(daemon=True)
        self.state, self.estimate_s, self.t0, self.stop = state, estimate_s, time.time(), threading.Event()
        self.ticks: list = []

    def tick(self) -> dict:
        with self.state["lock"]:
            done = sum(m["done"] for m in self.state["models"].values())
            total = sum(m["total"] for m in self.state["models"].values())
            per = {k: {kk: v[kk] for kk in ("done", "total", "fail", "error", "literal", "phase")}
                   for k, v in self.state["models"].items()}
        el = time.time() - self.t0
        eta = (el / done) * (total - done) if done else None
        t = {"at": R.s34.now(), "done": done, "total": total, "elapsed_min": round(el / 60, 1),
             "eta_mean_min": None if eta is None else round(eta / 60, 1), "estimate_min": round(self.estimate_s / 60, 1),
             "projected_vs_estimate": None if eta is None or not self.estimate_s else round((el + eta) / self.estimate_s, 2),
             "models": per}
        self.ticks.append(t)
        emit("WATCH", t)
        return t

    def run(self):
        while not self.stop.wait(WATCH_EVERY_S):
            self.tick()


class ModelRun:
    """One model: both workers, provenance, validation, corpora. Records stream to `sink` (a callable per record)."""

    def __init__(self, ctx: dict, spec: dict, corpora: list, sink, state: dict):
        self.ctx, self.spec, self.corpora, self.sink, self.state = ctx, spec, corpora, sink, state
        self.model = spec["model"]
        self.problems: list = []
        self.validation: dict = {}
        self.provenance: dict = {}
        self.workers: dict = {}
        self.hellos: dict = {}
        self.records: list = []
        self.memo: dict = {}
        self.scan = ctx["scans"][self.model]          # replaced by `merge_markers` once a side said hello

    # ---- workers
    def start(self, side) -> None:
        wt = self.ctx["arms"][side]
        w = self.ctx["spawn"](side, wt)
        hello = w.request({"op": "hello"}, HELLO_TIMEOUT_S)
        if not hello.get("ok"):
            w.kill()
            raise Refused(f"{side}: hello failed: {hello.get('error')}")
        loaded = w.request({"op": "load", "model_dir": str(self.ctx["snapshot"][self.model]),
                            "snapshot_files": list(self.ctx["snapshot_files"])}, LOAD_TIMEOUT_S)
        if not loaded.get("ok"):
            w.kill()
            raise Refused(f"{side}: load failed: {scrub(str(loaded.get('error')))[:400]}")
        bad = side_problems(side, hello, loaded, wt, self.ctx["snapshot"][self.model], self.ctx["snapshot_shas"][self.model])
        mk = hello.get("thinking_markers")
        if not (isinstance(mk, list) and all(isinstance(x, str) and x for x in mk)):
            bad.append(f"{side}: hello reports no thinking-marker list ({scrub(str(mk))[:200]})")
        if bad:
            w.kill()
            raise Refused("; ".join(bad))
        self.workers[side] = w
        self.hellos[side] = hello
        self.merge_markers()
        self.provenance.setdefault("sides", {})[side] = {
            "prefix": portable(hello.get("prefix")), "executable": portable(hello.get("executable")),
            "python": hello.get("python"), "mlx_vlm_file": portable(hello.get("mlx_vlm_file")),
            "modules_at_load": len(loaded.get("modules") or []), "model_dir": portable(loaded.get("model_dir")),
            "snapshot": loaded.get("snapshot"), "add_special_tokens": loaded.get("add_special_tokens"),
            "add_special_rules": loaded.get("add_special_rules"),
            "recertify": {k: portable(v) if k.endswith("file") else v for k, v in (loaded.get("recertify") or {}).items()},
            "thinking_markers": hello.get("thinking_markers")}

    def merge_markers(self) -> None:
        """The literal scan of this model: its snapshot spellings, THINKING_MARKERS_FLOOR and every thinking marker
        a side reported at `hello` (each side's own registry)."""
        markers = set(THINKING_MARKERS_FLOOR)
        for h in self.hellos.values():
            markers |= set(h.get("thinking_markers") or [])
        sp = self.ctx["spellings"][self.model]
        self.scan = LiteralScan(sp["added"], sorted(markers), sp["media"])
        self.provenance["scan"] = {**self.scan.record(), "reported_markers": {
            s: sorted(h.get("thinking_markers") or []) for s, h in self.hellos.items()}}
        with self.state["lock"]:
            self.state.setdefault("markers", set(THINKING_MARKERS_FLOOR)).update(markers)

    def restart(self, side) -> None:
        old = self.workers.pop(side, None)
        if old is not None:
            old.kill()
        self.start(side)
        self.provenance.setdefault("restarts", []).append({"side": side, "at": R.s34.now()})

    def query(self, msg: dict, timeout: float) -> dict:
        """Both sides in parallel (sent first, then read); a faulting side is restarted and retried once."""
        replies: dict = {}
        faults: dict = {}
        for side in SIDES:
            try:
                self.workers[side].send(msg)
            except WorkerFault as e:
                faults[side] = str(e)
        for side in SIDES:
            if side in faults:
                continue
            try:
                replies[side] = self.workers[side].recv(timeout)
            except WorkerFault as e:
                faults[side] = str(e)
        for side, why in list(faults.items()):
            try:
                self.restart(side)
                replies[side] = self.workers[side].request(msg, timeout)
                faults.pop(side)
                self.provenance.setdefault("retried", []).append({"side": side, "id": msg.get("id"), "first": why})
            except (WorkerFault, Refused) as e:
                faults[side] = f"{why}; retry: {e}"
        if faults:
            raise WorkerFault("; ".join(f"{k}: {v}" for k, v in faults.items()))
        return replies

    def body_results(self, spec_id: str, body: dict, probes: list, timeout: float) -> tuple[dict, dict]:
        key = body_sha(body)
        if key in self.memo:
            return self.memo[key]
        rep = self.query({"op": "body", "id": spec_id, "body": body, "prefix_policies": list(MODES), "probes": probes},
                         timeout)
        for side in SIDES:
            if not rep[side].get("ok"):
                raise WorkerFault(f"{side}: {rep[side].get('error')}")
        out = (rep[TODAY].get("modes") or {}, rep[R1].get("modes") or {})
        self.memo[key] = out
        return out

    # ---- validation
    def validate(self) -> None:
        scan = self.scan
        params = self.ctx["params"][self.model]
        v = {}
        self.validation = v                  # filled in place: a fault mid-validation keeps what ran
        neg = {"model": self.model, "messages": [{"role": "user", "content": NEGATIVE_USER}], "stream": False, **params}
        s = scan.scan(neg)
        t, r = self.body_results("validation/negative", neg, s["probes"], self.ctx["body_timeout"])
        modes = [compare_mode(s, t.get(json.dumps(m)) or {}, r.get(json.dumps(m)) or {}) for m in MODES]
        ok = s["free"] and all(c["status"] in ("pass", "emulation_disagrees") for c in modes)
        v["negative"] = {"ok": ok, "literal_free": s["free"], "statuses": [c["status"] for c in modes],
                         "emulation_agrees": [c["emulation_agrees"] for c in modes]}
        pair = self.ctx["turn_pairs"].get(self.model)
        if pair is None:
            v["positive"] = {"ok": False, "why": "no turn opener / closer of TURN_PAIRS in the added vocabulary and the "
                                                 "chat template"}
        else:
            pos = {"model": self.model, "stream": False, **params,
                   "messages": [{"role": "user", "content": POSITIVE_USER.format(o=pair[0], c=pair[1])}]}
            s = scan.scan(pos)
            t, r = self.body_results("validation/positive", pos, s["probes"], self.ctx["body_timeout"])
            modes = [compare_mode(s, t.get(json.dumps(m)) or {}, r.get(json.dumps(m)) or {}) for m in MODES]
            ok = (not s["free"] and all(c["status"] == "literal" and c["affected"] is True and not c["identical"]
                                        for c in modes))
            v["positive"] = {"ok": ok, "pair": list(pair), "literal_found": not s["free"],
                             "affected": [c["affected"] for c in modes], "identical": [c["identical"] for c in modes],
                             "statuses": [c["status"] for c in modes]}
        v["anchor"] = self.anchor()
        self.validation = v
        bad = [k for k in ("negative", "positive", "anchor") if not v[k].get("ok")]
        if bad:
            self.problems.append(f"instrument validation failed: {bad}")

    def anchor(self) -> dict:
        if self.ctx.get("no_served_anchor"):
            return {"ok": True, "skipped": "--no-served-anchor (smoke only; labelled)"}
        counts = self.ctx["anchor"]
        fx = [f for f in (self.ctx["fixtures_by_model"].get(self.model) or []) if f.get("kind") != "vision"]
        if not fx:
            return {"ok": False, "why": "no frozen identity fixtures for this model"}
        rows, ok = [], True
        for f in fx:
            body = f["body"]
            if body_sha(body) != f.get("body_sha256"):
                rows.append({"fixture": f["id"], "ok": False, "why": "the frozen body does not hash to body_sha256"})
                ok = False
                continue
            s = self.scan.scan(body)
            try:
                t, r = self.body_results(f"anchor/{f['id']}", body, s["probes"], self.ctx["body_timeout"])
            except WorkerFault as e:       # Sol round 2 item 4: the fixture is named in a record before validation stops
                why = (f"served anchor: fixture {f['id']}: harness fault on both attempts: {scrub(str(e))[:300]}")
                for rec in error_records(self.model, self.identity_spec(f), body_sha(body), s, why):
                    self.sink(rec)
                    self.records.append(_slim(rec))
                rows.append({"fixture": f["id"], "ok": False, "error": why})
                self.validation["anchor"] = {"ok": False, "fixtures": rows, "fault": why}
                raise
            k = json.dumps(True)
            tn = len((t.get(k) or {}).get("ids") or []) or None
            rn = len((r.get(k) or {}).get("ids") or []) or None
            st, sr = counts.get((TODAY, self.model, f["id"])), counts.get((R1, self.model, f["id"]))
            good = tn is not None and rn is not None and tn == st and rn == sr
            ok &= good
            rows.append({"fixture": f["id"], "today": tn, "served_today": st, "r1": rn, "served_r1": sr, "ok": good})
        return {"ok": ok, "fixtures": rows, "bridge": "prefix-mode id counts vs served prompt_tokens (length only; the "
                                                      "bridge to the served ids is unverified beyond length)"}

    def identity_spec(self, f: dict) -> BodySpec:
        """The identity corpus's spec of frozen fixture `f` (the manifest's key), or one built as `identity_corpus`
        builds it when the identity corpus is not in this run."""
        for corpus, specs in self.corpora:
            if corpus == "identity":
                for sp in specs:
                    if sp.item == str(f["id"]):
                        return sp
        return BodySpec("identity", f["id"], f"identity:{f.get('kind')}", lambda: f["body"], exactness="exact",
                        historical=True, frozen_body_sha256=f.get("body_sha256"))

    # ---- corpora
    def run(self) -> None:
        st = self.state["models"][self.model]
        try:
            for side in SIDES:
                self.start(side)
            st["phase"] = "validation"
            self.validate()
            if self.problems:
                return
            for corpus, specs in self.corpora:
                st["phase"] = corpus
                self.run_corpus(corpus, specs)
            for side in SIDES:
                rep = self.workers[side].request({"op": "modules"}, HELLO_TIMEOUT_S)
                bad = module_problems(side, rep.get("modules"), self.ctx["arms"][side])
                self.provenance.setdefault("sides", {}).setdefault(side, {})["modules_at_end"] = len(rep.get("modules") or [])
                if bad:
                    self.problems += bad
        except Exception as e:  # noqa: BLE001 -- refusals, faults and anything unexpected: the model is ERROR
            self.problems.append(f"{type(e).__name__}: {scrub(str(e))[:600]}")
        finally:
            for w in self.workers.values():
                w.close()
            st["phase"] = "done"

    def run_corpus(self, corpus: str, specs: list) -> None:
        st = self.state["models"][self.model]
        t0, n = time.time(), 0
        held, held_item = [], None            # tg: one export's comparisons stay memoised for its `same_as` slots
        for spec in specs:
            if corpus == "tg" and spec.item != held_item:
                for h in held:
                    self.memo.pop(h, None)
                held, held_item = [], spec.item
            if spec.meta.get("absent"):        # never built, never run: missing against the manifest
                n += 1
                with self.state["lock"]:
                    st["done"] += 1
                continue
            recs, bsha, scan = None, None, UNSCANNED
            key = (self.model, spec.key())
            berr = self.ctx.get("manifest_errors", {}).get(key)
            if berr:
                recs = error_records(self.model, spec, None, scan, f"the body raised at the manifest build: {berr}")
            else:
                try:
                    body = spec.make()
                    bsha = body_sha(body)
                    scan = self.scan.scan(body)
                except Exception as e:  # noqa: BLE001 -- a body that raises is that body's error record
                    recs = error_records(self.model, spec, bsha, scan,
                                         f"rebuilding / scanning the body raised: {type(e).__name__}: "
                                         f"{scrub(str(e))[:300]}")
            if recs is None:
                want = self.ctx["manifest_sha"].get(key)
                if want != bsha:
                    recs = error_records(self.model, spec, bsha, scan,
                                         "the rebuilt body differs from the manifest's" if want else
                                         "the body is not in the manifest")
                else:
                    try:
                        t, r = self.body_results(spec.key(), body, scan["probes"], self.ctx["body_timeout"])
                        recs = make_records(self.model, spec, bsha, scan, t, r)
                    except WorkerFault as e:
                        recs = error_records(self.model, spec, bsha, scan, f"harness fault: {scrub(str(e))[:300]}")
                        if any(side not in self.workers for side in SIDES):
                            for rec in recs:
                                self.sink(rec)
                                self.records.append(_slim(rec))
                            raise
                    except Exception as e:  # noqa: BLE001
                        recs = error_records(self.model, spec, bsha, scan,
                                             f"running the body raised: {type(e).__name__}: {scrub(str(e))[:300]}")
            for rec in recs:
                self.sink(rec)
                self.records.append(_slim(rec))
            n += 1
            with self.state["lock"]:
                st["done"] += 1
                st["fail"] += sum(1 for x in recs if x["status"].startswith("fail"))
                st["error"] += sum(1 for x in recs if x["status"] == "error")
                st["literal"] += sum(1 for x in recs if x["status"] == "literal")
            if n % PROGRESS_EVERY == 0 or n == len(specs):
                el = time.time() - t0
                emit("PROGRESS", {"model": self.model, "corpus": corpus, "done": n, "total": len(specs),
                                  "rate_per_s": round(n / el, 3) if el > 0 else None})
            if corpus == "tg" and bsha is not None:
                held.append(bsha)
            elif corpus != "identity" and bsha is not None:   # the anchor's results serve the identity corpus
                self.memo.pop(bsha, None)
        for h in held:
            self.memo.pop(h, None)


def _slim(rec: dict) -> dict:
    """What the verdict needs of a record (the full record is in the model's jsonl)."""
    return {k: rec.get(k) for k in ("corpus", "kind", "item", "mode", "status", "exactness", "literal", "identical",
                                    "first_diff", "literal_token_index", "diff_before_literal", "emulation_agrees",
                                    "scan_disagrees", "thinking_literal", "errors", "today", "r1", "affected")}


# =================================================================================================== build stage
def limit_tg_scan(exports: list, sample: list, limit) -> list:
    """A smoke's scanned exports: `limit` seeded-random exports plus every sampled one (L65: the coverage check of
    `report` -- every sampled session scanned -- holds in a smoke too); every export without a limit."""
    if not limit:
        return list(exports)
    keep = {e["session"] for e in sample} | {e["session"] for e in select_limit(exports, limit)}
    return [e for e in exports if e["session"] in keep]


def select_limit(specs: list, limit) -> list:
    if not limit or limit >= len(specs):
        return list(specs)
    idx = sorted(random.Random(LIMIT_SEED).sample(range(len(specs)), limit))
    return [specs[i] for i in idx]


def build_context(a, *, loader=None, resolver=None) -> dict:
    """Everything `build` and `run` share: models, params, snapshots, spellings, corpora specs, the tg scan input."""
    registry = Path(getattr(a, "registry", None) or paths.registry_path())
    specs, doc = served_models(registry)
    all_models = [s["model"] for s in specs]
    if a.models:
        want = [x for x in a.models.split(",") if x]
        unknown = [x for x in want if x not in [s["model"] for s in specs]]
        if unknown:
            raise Refused(f"--models {unknown} are not served registry models")
        specs = [s for s in specs if s["model"] in want]
    corpora = [x for x in (a.corpora or ",".join(CORPORA)).split(",") if x]
    unknown = [x for x in corpora if x not in CORPORA]
    if unknown:
        raise Refused(f"--corpora {unknown}: known {list(CORPORA)}")
    limit = getattr(a, "limit", None)
    if limit is not None and limit < 1:
        raise Refused("--limit needs N >= 1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")         # local caches only: never a download
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    wd = workdir_read()
    arms = arm_paths(a, wd)
    cache = {side: served_cache_settings(arms[side] if arms[side] is not None and Path(arms[side]).is_dir() else None)
             for side in SIDES}
    resolver = resolver or default_snapshot
    loader = loader or R.default_loader
    ids_doc = _load_json(M76_IDS)
    entry = (ids_doc or {}).get("entry")
    cert = Path(getattr(a, "cert_dir", None) or (Path(wd) / "r1id" / "cert2" if wd else "r1id/cert2"))
    fdoc = _load_json(cert / "fixtures.json")
    partial = []
    if [s["model"] for s in specs] != all_models:
        partial.append(f"--models: {len(specs)} of the {len(all_models)} served models")
    if sorted(corpora) != sorted(CORPORA):
        partial.append(f"--corpora: {sorted(set(corpora))} of {list(CORPORA)}")
    diagnostic = [f"--{flag} {got} overrides the stated {want} (diagnostic only)" for flag, got, want in (
        ("today-vlm-sha", getattr(a, "today_vlm_sha", None) or TODAY_VLM, TODAY_VLM),
        ("r1-vlm-sha", getattr(a, "r1_vlm_sha", None) or R1_VLM, R1_VLM),
        ("today-serve-sha", getattr(a, "today_serve_sha", None) or TODAY_SERVE, TODAY_SERVE),
        ("r1-serve-sha", getattr(a, "r1_serve_sha", None) or R1_SERVE, R1_SERVE)) if got != want]
    ctx = {"registry": registry, "registry_sha256": sha256_file(registry), "specs": specs, "corpora": corpora,
           "all_models": all_models, "partial": partial, "diagnostic": diagnostic,
           "limit": limit, "workdir": wd, "cert_dir": cert, "fixtures_doc": fdoc, "arms": arms,
           "cache_settings": {k: {"HF_HOME": portable(v["HF_HOME"]), "hub_cache": portable(v["hub_cache"]),
                                  "source": v["source"]} for k, v in cache.items()},
           "hub_cache": cache[R1]["hub_cache"],
           "fixtures_sha256": sha256_file(cert / "fixtures.json") if (cert / "fixtures.json").is_file() else None,
           "params": {}, "snapshot": {}, "snapshot_shas": {}, "spellings": {}, "turn_pairs": {}, "model_problems": {},
           "notes": {}, "bodies": {}, "vision": {}, "scans": {}, "build_problems": {}}
    ctx["record_files"] = record_files([s["model"] for s in specs])
    from bench.stl_recert_worker import SNAPSHOT_FILES, snapshot_shas
    ctx["snapshot_files"] = SNAPSHOT_FILES
    ctx["fixtures_by_model"] = {m.get("model"): m.get("fixtures") or [] for m in (fdoc or {}).get("models") or []}
    for s in specs:
        name = s["model"]
        ctx["params"][name] = deployed(doc, s, registry)
        d, why = None, None
        got = {}
        for side in SIDES:                 # each arm's served cache settings; the two must name one snapshot
            hub = cache[side]["hub_cache"]
            try:
                got[side] = resolver(s["hf_path"], hub)
            except Exception as e:  # noqa: BLE001 -- a missing snapshot refuses that model
                why = (f"snapshot of {s['hf_path']} not resolvable offline under the {side} arm's served cache "
                       f"({portable(hub)}; {type(e).__name__})")
                break
        if why is None:
            real = {k: os.path.realpath(str(v)) for k, v in got.items()}
            if len(set(real.values())) != 1:
                why = (f"the arms' served cache settings resolve different snapshots of {s['hf_path']}: "
                       f"{ {k: portable(v) for k, v in real.items()} }")
            else:
                d = got[R1]
        if why is not None:
            ctx["model_problems"][name] = [why]
        bad = snapshot_problems(d) if why is None else [why]
        if bad and name not in ctx["model_problems"]:
            ctx["model_problems"][name] = [f"snapshot {portable(d)}: {'; '.join(bad)}"]
        if d is not None and not bad:
            ctx["snapshot"][name] = Path(d)
            ctx["snapshot_shas"][name] = snapshot_shas(str(Path(d).resolve()))
            sp = snapshot_spellings(d)
            ctx["spellings"][name] = sp
            ctx["turn_pairs"][name] = turn_pair(sp, template_text(Path(d)))
            ctx["scans"][name] = LiteralScan(sp["added"], THINKING_MARKERS_FLOOR, sp["media"])
    # tg exports (model independent): discovery + sample
    tg = {"exports": [], "sources": {}, "notes": []}
    if "tg" in corpora:
        tg = discover_tg(wd, paths.repo_root())
        tg["eligible"] = tg_eligible_counts(tg["exports"])
        tg["eligibility_errors"] = tg_eligibility_errors(tg["exports"])
        tg["sample"] = tg_sample(tg["exports"])      # from every export (a smoke then limits the sample and the scan)
        if limit:
            tg["sample"] = select_limit(tg["sample"], limit)
            tg["exports"] = limit_tg_scan(tg["exports"], tg["sample"], limit)
    ctx["tg"] = tg
    c89, c89_err = None, None
    if "c89" in corpora:
        try:
            c89 = c89_inputs(workdir=wd)
        except Exception as e:  # noqa: BLE001 -- the corpus is ERROR (its stated size not met), never a traceback
            c89_err = f"the C89 inputs did not load: {type(e).__name__}: {scrub(str(e))[:300]}"
    for s in specs:
        name = s["model"]
        if name in ctx["model_problems"]:
            continue
        params = ctx["params"][name]
        notes = ctx["notes"].setdefault(name, {})
        built = []
        for corpus in corpora:
            try:
                sp = build_corpus(ctx, corpus, name, params, loader, ids_doc, entry, fdoc, cert, tg, c89, c89_err,
                                  notes)
            except Exception as e:  # noqa: BLE001 -- a corpus whose builder raised: listed, the model is ERROR
                ctx["build_problems"].setdefault(name, []).append(
                    f"{corpus}: the corpus builder raised {type(e).__name__}: {scrub(str(e))[:300]}")
                sp = []
            if sp is None:                 # vision: counted and listed, never built
                continue
            sp = select_limit(sp, limit)
            built.append((corpus, sp))
        ctx["bodies"][name] = built
    return ctx


def arm_paths(a, wd) -> dict:
    return {TODAY: Path(a.today_arm) if getattr(a, "today_arm", None) else
            (Path(wd) / "r1id" / "arms3" / TODAY if wd else None),
            R1: Path(a.r1_arm) if getattr(a, "r1_arm", None) else (Path(wd) / "r1id" / "arms3" / R1 if wd else None)}


def build_corpus(ctx, corpus, name, params, loader, ids_doc, entry, fdoc, cert, tg, c89, c89_err, notes):
    """One corpus's specs for one model (None for vision: counted, never built)."""
    if corpus == "c89" and c89 is None:
        raise Refused(c89_err or "the C89 inputs are absent")
    if corpus == "text":
        return text_corpus(name, params, loader, historical_index(name), ids_doc, notes.setdefault("text", {}))
    if corpus == "a4":
        return a4_corpus(name, params, ids_doc, entry)
    if corpus == "a5":
        return a5_corpus(name, params, ids_doc, entry)
    if corpus == "c89":
        return c89_corpus(name, c89)
    if corpus == "identity":
        sp, vis = identity_corpus(name, fdoc)
        ctx["vision"].setdefault(name, {})["identity_visionqa"] = vis
        if fdoc is None:
            notes["identity"] = f"no frozen fixtures at {portable(cert / 'fixtures.json')}"
        return sp
    if corpus == "tg":
        return tg_corpus(name, params, tg.get("sample") or [])
    v = ((ids_doc or {}).get("axes") or {}).get("vision") or {}
    ids = sorted(set(map(str, (v.get("block1") or []) + (v.get("block2") or []) + (v.get("smoke") or []))))
    ctx["vision"].setdefault(name, {})["m76_a3"] = ids
    return None


def discover_tg(workdir, repo) -> dict:
    """Unique exports (by session id): $STACK_WORKDIR copies first, then the evidence branch's. Both sources are
    required: `problems` names a source that is unavailable, unreadable or yields no export (the tg corpus is then
    ERROR for every model). An export file or blob that cannot be read or parsed is listed in `read_errors` (a scan
    error row of tg-scan.jsonl; Sol round 2 item 12)."""
    seen, exports, notes, sources = set(), [], [], {"workdir": 0, "evidence": 0}
    read = {"workdir": 0, "evidence": 0}
    problems = []
    read_errors = []
    broken_exports = []

    def split(source, found, label):
        good = []
        for p, doc in found:
            if isinstance(doc, ExportReadError):
                rec = {"source": source, "path": label(p), "error": doc.error}
                if doc.broken:   # C480: recover the transcript strings from the session's own event stream
                    rec["events"] = recover_events(source, p, repo)
                    broken_exports.append(rec)
                else:
                    read_errors.append(rec)
            else:
                good.append((p, doc))
        return good

    def wd_label(p):
        return portable(str(p).replace(str(workdir), "$STACK_WORKDIR", 1))
    try:
        wd_exports = split("workdir", discover_workdir_exports(workdir), wd_label)
    except Exception as e:  # noqa: BLE001
        wd_exports = []
        problems.append(f"tg: the $STACK_WORKDIR export copies are unreadable ({type(e).__name__}: "
                        f"{scrub(str(e))[:200]})")
    read["workdir"] = len(wd_exports)
    for p, doc in wd_exports:
        sid = doc["info"]["id"]
        if sid in seen:
            continue
        seen.add(sid)
        stratum, lang = stratum_of(p)
        exports.append({"session": sid, "source": "workdir",
                        "path": wd_label(p), "stratum": stratum,
                        "lang": lang, "model": export_model(doc, p), "doc": doc})
        sources["workdir"] += 1
    if workdir is None:
        problems.append("tg: STACK_WORKDIR unresolved: the unscrubbed export copies (a required source) were not read")
    elif not (Path(workdir) / "opencode_transcripts").is_dir():
        problems.append("tg: $STACK_WORKDIR/opencode_transcripts is absent (a required source)")
    elif not read["workdir"]:
        problems.append("tg: $STACK_WORKDIR/opencode_transcripts yields no readable export (a required source)")
    try:
        ref = evidence_ref(repo)
    except Exception as e:  # noqa: BLE001
        ref = None
        problems.append(f"tg: the `evidence` ref is unreadable ({type(e).__name__})")
    if ref is None:
        problems.append("tg: no `evidence` ref in this checkout (refs/heads/evidence, refs/remotes/origin/evidence): "
                        "the scrubbed copies (a required source) were not read")
    else:
        try:
            ev = split("evidence", discover_evidence_exports(repo, ref), str)
            read["evidence"] = len(ev)
            if not ev:
                problems.append(f"tg: {ref} yields no readable export (a required source)")
            for name, doc in ev:
                sid = doc["info"]["id"]
                if sid in seen:
                    continue
                seen.add(sid)
                stratum, lang = stratum_of(name)
                exports.append({"session": sid, "source": "evidence", "path": name, "stratum": stratum, "lang": lang,
                                "model": export_model(doc, name.split(":", 1)[-1]), "doc": doc})
                sources["evidence"] += 1
        except Exception as e:  # noqa: BLE001 -- an unreadable required source is ERROR, never a note
            problems.append(f"tg: the evidence exports on {ref} are unreadable ({type(e).__name__}: "
                            f"{scrub(str(e))[:200]})")
    return {"exports": exports, "sources": sources, "read": read, "notes": notes, "problems": problems,
            "evidence_ref": ref, "read_errors": read_errors, "broken_exports": broken_exports}


TG_SCAN_ERROR = "error: the export could not be scanned"
TG_SCAN_RECOVERED_FREE = "none observed in the recovered event stream (reasoning not recorded there)"
TG_SCAN_BROKEN = "recorded export broken (empty, not valid JSON, or not an opencode v2 export): nothing to scan"


def tg_scan(ctx: dict, resolver=None, markers=None) -> list:
    """Part (a): one record per export, scanned with its session model's literal test (its spellings and `markers`:
    THINKING_MARKERS_FLOOR plus every marker a side reported at `hello`). An export whose scan raises is an error
    row (`readout` TG_SCAN_ERROR); the tg corpus is then ERROR."""
    resolver = resolver or default_snapshot
    markers = sorted(set(markers or THINKING_MARKERS_FLOOR) | set(THINKING_MARKERS_FLOOR))
    union_added = sorted({x for sp in ctx["spellings"].values() for x in sp["added"]})
    union_media = sorted({x for sp in ctx["spellings"].values() for x in sp["media"]})
    scans: dict = {}
    out = []

    def scan_for(m):
        if m in ctx["spellings"]:
            sp = ctx["spellings"][m]
            return LiteralScan(sp["added"], markers, sp["media"]), "the session model's snapshot"
        d = None
        for cand in ([m] if m and "/" in m else [f"caslca/{m}", f"mlx-community/{m}"] if m else []):
            try:
                d = resolver(cand, ctx.get("hub_cache"))
                if not snapshot_problems(d):
                    break
                d = None
            except Exception:  # noqa: BLE001
                d = None
        if d is not None:
            sp = snapshot_spellings(d)
            return LiteralScan(sp["added"], markers, sp["media"]), "the session model's snapshot"
        return (LiteralScan(union_added, markers, union_media),
                "union of the served models' spellings (the session model's snapshot is not local)")

    for e in ctx["tg"]["exports"]:
        m = e.get("model")
        row = {"schema": SCHEMA_TG_SCAN, "session": e.get("session"), "source": e.get("source"), "path": e.get("path"),
               "stratum": e.get("stratum"), "lang": e.get("lang"), "model": m}
        try:
            if m not in scans:
                scans[m] = scan_for(m)
            scan, basis = scans[m]
            res = scan.scan_strings(export_strings(e["doc"]))
            fields: dict = {}
            for path, sps in res["fields"].items():
                f = path.split(".", 1)[0]
                fields[f] = sorted(set(fields.get(f, [])) | set(sps))
            row.update(scan_basis=basis, readout="none observed in the export" if res["free"] else
                       "observed transcript literals", spellings=res["spellings"], fields=fields)
        except Exception as e2:  # noqa: BLE001 -- a scan that raises is that export's error row
            row.update(scan_basis=None, readout=TG_SCAN_ERROR, spellings={}, fields={},
                       error=f"{type(e2).__name__}: {scrub(str(e2))[:300]}")
        out.append(row)
    for x in ctx["tg"].get("read_errors") or []:     # Sol round 2 item 12: unreadable at discovery, a scan error
        stratum, lang = stratum_of(str(x.get("path")).rsplit(":", 1)[-1])
        out.append({"schema": SCHEMA_TG_SCAN, "session": None, "source": x.get("source"), "path": x.get("path"),
                    "stratum": stratum, "lang": lang, "model": None, "scan_basis": None, "readout": TG_SCAN_ERROR,
                    "spellings": {}, "fields": {},
                    "error": f"unreadable at discovery: {x.get('error')}"})
    for x in ctx["tg"].get("broken_exports") or []:  # L65: a recorded fact, listed and counted, never ERROR
        stratum, lang = stratum_of(str(x.get("path")).rsplit(":", 1)[-1])
        row = {"schema": SCHEMA_TG_SCAN, "session": None, "source": x.get("source"), "path": x.get("path"),
               "stratum": stratum, "lang": lang, "model": None, "scan_basis": None, "readout": TG_SCAN_BROKEN,
               "spellings": {}, "fields": {}, "broken": x.get("error")}
        ev = x.get("events") or {"error": "not attempted"}
        if "strings" in ev:   # C480: recovered from the session's own event stream (reasoning not recorded there)
            m = export_model({"info": {}}, str(x.get("path")).split(":", 1)[-1])
            try:
                if m not in scans:
                    scans[m] = scan_for(m)
                scan, basis = scans[m]
                res = scan.scan_strings(ev["strings"])
                fields: dict = {}
                for path, sps in res["fields"].items():
                    f = path.split(".", 1)[0]
                    fields[f] = sorted(set(fields.get(f, [])) | set(sps))
                row.update(model=m, scan_basis=basis, readout=TG_SCAN_RECOVERED_FREE if res["free"] else
                           "observed transcript literals", spellings=res["spellings"], fields=fields,
                           recovered_from="events.jsonl", reasoning_recorded=False,
                           events_unparsed_lines=ev.get("unparsed", 0))
            except Exception as e2:  # noqa: BLE001 -- the export stays listed broken, with the reason
                row["recovery"] = f"the event stream could not be scanned ({type(e2).__name__})"
        else:
            row["recovery"] = ev.get("error")
        out.append(row)
    return out


def tg_scan_problems(rows: list) -> list:
    bad = [r for r in rows if r.get("readout") == TG_SCAN_ERROR]
    return [f"tg: {len(bad)} export(s) could not be scanned (first {bad[0].get('session') or bad[0].get('path')}: "
            f"{bad[0].get('error')})"] if bad else []


class _Absent(Exception):
    """An absent tg shape slot in `manifest_of` (no body to build)."""


def manifest_of(ctx: dict) -> dict:
    models = {}
    for name, built in ctx["bodies"].items():
        corpora = {}
        for corpus, specs in built:
            items = []
            for sp in specs:
                it = {"key": sp.key(), "item": sp.item, "kind": sp.kind}
                try:
                    if sp.meta.get("absent"):              # a tg slot without a body: expected, never built
                        it["body_sha256"] = None
                        raise _Absent()
                    b = sp.make()
                    if corpus == "c89":
                        c89_resolve_exactness(sp)
                    it["body_sha256"] = body_sha(b)
                except _Absent:
                    pass
                except Exception as e:  # noqa: BLE001 -- a body that raises is that body's error (records at run)
                    it["body_sha256"] = None
                    it["build_error"] = f"{type(e).__name__}: {scrub(str(e))[:300]}"
                    if corpus == "c89":
                        sp.exactness = "approximate"
                it.update(exactness=sp.exactness, historical=sp.historical,
                          **{k: v for k, v in sp.meta.items() if k in ("m76_frozen", "match", "model_substituted",
                                                                       "frozen_prompt_tokens", "recorded_sha256",
                                                                       "slot", "same_as", "absent")})
                items.append(it)
            ex = sorted({i["exactness"] for i in items})
            stated, sprob = stated_size(ctx, name, corpus, items)
            corpora[corpus] = {"size": len(items), "stated": stated, "size_problems": sprob,
                               "exactness": EXACTNESS[corpus] if corpus != "c89" else
                               ("exact" if ex == ["exact"] else "approximate" if ex == ["approximate"] else
                                f"mixed: {sum(i['exactness'] == 'exact' for i in items)} exact / "
                                f"{sum(i['exactness'] != 'exact' for i in items)} approximate"),
                               "items": items}
        probs = list(ctx["build_problems"].get(name) or [])
        for corpus, c in corpora.items():
            probs += c["size_problems"]
        if "tg" in ctx["corpora"]:
            probs += ctx["tg"].get("problems") or []
        models[name] = {"corpora": corpora, "notes": ctx["notes"].get(name), "vision": ctx["vision"].get(name),
                        "record_file": ctx["record_files"][name], "corpus_problems": probs}
    for name in ctx["model_problems"]:
        models.setdefault(name, {"corpora": {}, "notes": ctx["notes"].get(name), "vision": ctx["vision"].get(name),
                                 "record_file": ctx["record_files"][name], "corpus_problems": []})
    return {"schema": SCHEMA_MANIFEST, "at": R.s34.now(), "registry": {"path": portable(ctx["registry"]),
                                                                        "sha256": ctx["registry_sha256"]},
            "limit": ctx["limit"], "smoke": ctx["limit"] is not None, "corpora": ctx["corpora"],
            "partial": ctx.get("partial") or [], "diagnostic": ctx.get("diagnostic") or [],
            "cache_settings": ctx.get("cache_settings"),
            "model_problems": ctx["model_problems"], "models": models,
            "spellings": {k: {"added": len(v["added"]), "media": v["media"]} for k, v in ctx["spellings"].items()},
            "turn_pairs": {k: v for k, v in ctx["turn_pairs"].items()},
            "tg": {"exports": len(ctx["tg"]["exports"]), "sources": ctx["tg"].get("sources"),
                   "read": ctx["tg"].get("read"), "problems": ctx["tg"].get("problems") or [],
                   "notes": ctx["tg"].get("notes"), "evidence_ref": ctx["tg"].get("evidence_ref"),
                   "read_errors": ctx["tg"].get("read_errors") or [],
                   # C480: never the recovered strings (raw transcript text); only whether a stream was recovered
                   "broken_exports": [{**{k: v for k, v in x.items() if k != "events"},
                                       "events": {"recovered": "strings" in (x.get("events") or {}),
                                                  "error": (x.get("events") or {}).get("error")}}
                                      for x in ctx["tg"].get("broken_exports") or []],
                   "eligible": ctx["tg"].get("eligible"),
                   "eligibility_errors": ctx["tg"].get("eligibility_errors") or [],
                   "stated_slots": TG_SAMPLE * TG_SLOTS,
                   "sample": [{"session": e["session"], "stratum": e["stratum"], "model": e.get("model"),
                               "slots": _safe_slots(e)} for e in ctx["tg"].get("sample") or []],
                   "residual": "the installed opencode 2.5.1 binary contains no special-token spelling, which does not "
                               "establish their absence from runtime inputs (workspace instruction files, environment "
                               "text) or from the opencode versions that recorded earlier sessions"},
            "values": {"limit_seed": LIMIT_SEED, "tg_sample_seed": TG_SAMPLE_SEED, "tg_sample": TG_SAMPLE,
                       "tg2_langs": list(TG2_LANGS), "a4_cpt": A4_CPT, "a4_rung": A4_RUNG,
                       "thinking_markers_floor": list(THINKING_MARKERS_FLOOR)}}


def _safe_slots(e) -> dict:
    try:
        return export_shape_slots(e["doc"])
    except Exception as x:  # noqa: BLE001
        return {"error": f"{type(x).__name__}: {scrub(str(x))[:200]}"}


def stated_size(ctx: dict, name: str, corpus: str, items: list) -> tuple:
    """(the corpus's stated size, problems): every body that raised at the build, and -- on a full run (no --limit)
    -- bodies missing against the stated size (text: every non-gated bench loads and all its items are built; a4 7,
    a5 122, c89 65; identity: the fixture file's text fixtures of the model; tg: TG_SAMPLE exports (half per
    stratum), each with its three shape slots accounted for)."""
    probs = [f"{corpus}: {i['key']} raised at the build: {i['build_error']}" for i in items if i.get("build_error")]
    n = len(items)
    stated = None
    if corpus == "text":
        from bench import benchmarks  # lazy
        notes = (ctx["notes"].get(name) or {}).get("text") or {}
        stated = sum((notes.get("loaded") or {}).values())
        for b, why in sorted((notes.get("not_loaded") or {}).items()):
            if not (benchmarks.SPECS.get(b) or {}).get("gated") and b not in OPTIONAL_TEXT_BENCHES:
                probs.append(f"text: the required bench {b} did not load ({why[:200]})")
    elif corpus in STATED:
        stated = STATED[corpus]
    elif corpus == "identity":
        fx = ctx["fixtures_by_model"].get(name)
        if ctx.get("fixtures_doc") is None:
            probs.append("identity: the frozen fixture file is absent or unreadable")
        elif fx is None:
            probs.append("identity: the frozen fixture file has no entry for this model")
        stated = sum(1 for f in fx or [] if f.get("kind") != "vision")
    elif corpus == "tg":
        # Sol round 2 item 1: TG_SAMPLE exports x TG_SLOTS slots; a `same_as` slot is its own slot (it reuses the
        # earlier comparison), an `absent` one is missing (no records)
        sample = ctx["tg"].get("sample") or []
        stated = TG_SAMPLE * TG_SLOTS if ctx["limit"] is None else TG_SLOTS * len(sample)
        if ctx["limit"] is None:
            elig = ctx["tg"].get("eligible") or {}
            for s in ("tg1", "tg2"):
                if elig.get(s, 0) < TG_SAMPLE // 2:
                    probs.append(f"tg: stratum {s} has {elig.get(s, 0)} eligible exports (the first assistant turn "
                                 f"calls a tool) of the {TG_SAMPLE // 2} the sample needs")
            for x in ctx["tg"].get("eligibility_errors") or []:
                probs.append(f"tg: export {x.get('session')} could not be checked for eligibility: {x.get('error')}")
            by = {s: sum(1 for e in sample if e.get("stratum") == s) for s in ("tg1", "tg2")}
            if len(sample) != TG_SAMPLE or any(v != TG_SAMPLE // 2 for v in by.values()):
                probs.append(f"tg: the sample has {len(sample)} of {TG_SAMPLE} exports ({by})")
            for e in sample:
                slots = _safe_slots(e)
                if set(slots) != {"first", "continuation", "final"}:
                    probs.append(f"tg: export {e.get('session')} yields shape slots {slots or 'none'} (need first, "
                                 f"continuation, final)")
                for kind, slot in sorted(slots.items()):
                    if str(slot).startswith("absent"):
                        probs.append(f"tg: export {e.get('session')} slot {kind} absent ({slot}; missing)")
    if ctx["limit"] is None and stated is not None:
        if n == 0:
            probs.append(f"{corpus}: the corpus is empty (stated size {stated})")
        elif n != stated:
            probs.append(f"{corpus}: {n} bodies built against the stated size {stated}")
    return stated, probs


def out_paths(out_dir: Path, rfiles: dict) -> list:
    return [out_dir / "manifest.json", out_dir / "verdict.json", out_dir / "tg-scan.jsonl", out_dir / "RECERT.md",
            *[out_dir / f for f in rfiles.values()]]


def default_out(a, ctx=None) -> Path:
    """--out-dir as given; else OUT_DIR, a smoke's OUT_DIR/smoke, a PARTIAL / DIAGNOSTIC run's OUT_DIR/partial (a
    non-certifying run never occupies the certifying directory)."""
    if getattr(a, "out_dir", None):
        return Path(a.out_dir)
    if getattr(a, "limit", None):
        return OUT_DIR / "smoke"
    if ctx is not None and (ctx.get("partial") or ctx.get("diagnostic")):
        return OUT_DIR / "partial"
    return OUT_DIR


def write_json_new(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        f.write(json.dumps(scrub(doc), indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def cmd_build(a, **seams) -> int:
    try:
        ctx = build_context(a, **seams)
        out = default_out(a, ctx)
        if (out / "manifest.json").exists():
            raise Refused(f"{portable(out / 'manifest.json')} exists (never overwritten)")
        man = manifest_of(ctx)
    except Exception as e:  # noqa: BLE001 -- a refusal, never a traceback
        print(f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_json_new(out / "manifest.json", man)
    print(json.dumps({"out": portable(out / "manifest.json"),
                      "models": {k: {c: v["size"] for c, v in m["corpora"].items()} for k, m in man["models"].items()}}))
    return EXIT_OK


def estimate(ctx: dict) -> float:
    total = 0.0
    for built in ctx["bodies"].values():
        for _c, specs in built:
            for sp in specs:
                total += EST_BODY_S
    return total


def run_checks(a, ctx: dict) -> dict:
    """Refusals before any worker: arms, their checkouts (mlx-vlm at the stated sha and clean, mlx-serve at the stated
    sha), the anchor records (complete, on these fixtures, and naming the two sides' own fork pins)."""
    arms = ctx["arms"]
    probs = []
    facts = {}
    for side, want, want_serve in ((TODAY, a.today_vlm_sha or TODAY_VLM,
                                    getattr(a, "today_serve_sha", None) or TODAY_SERVE),
                                   (R1, a.r1_vlm_sha or R1_VLM, getattr(a, "r1_serve_sha", None) or R1_SERVE)):
        wt = arms[side]
        if wt is None or not Path(wt).is_dir():
            probs.append(f"{side}: arm worktree {portable(wt)} absent")
            continue
        f = ctx["checkout"](Path(wt) / "src" / "mlx-vlm")
        fs = ctx["checkout"](Path(wt) / "src" / "mlx-serve")
        facts[side] = {"worktree": portable(wt), "mlx_vlm": f, "stated": want, "mlx_serve": fs,
                       "stated_serve": want_serve, "cache": (ctx.get("cache_settings") or {}).get(side),
                       "registry_sha256": sha256_file(Path(wt) / "main_models.yaml")
                       if (Path(wt) / "main_models.yaml").is_file() else None}
        probs += checkout_problems(side, f, want)
        if fs.get("head") is None:
            probs.append(f"{side}: src/mlx-serve HEAD unreadable ({fs.get('error')})")
        elif not str(fs["head"]).startswith(want_serve):
            probs.append(f"{side}: src/mlx-serve HEAD {str(fs['head'])[:12]} is not the stated {want_serve}")
    if a.no_served_anchor and ctx["limit"] is None:
        probs.append("--no-served-anchor exists only for the smoke (--limit)")
    anchor, afacts = {}, {}
    if not a.no_served_anchor:
        if ctx["fixtures_doc"] is None:
            probs.append(f"no frozen identity fixtures at {portable(ctx['cert_dir'] / 'fixtures.json')} (the anchor)")
        anchor, afacts, ap = anchor_counts(ctx["cert_dir"])
        probs += ap
        for arm, recs in afacts.items():
            for rf in recs:
                if ctx["fixtures_sha256"] and rf.get("fixtures_sha256") != ctx["fixtures_sha256"]:
                    probs.append(f"{rf['file']}: recorded on other fixtures than {portable(ctx['cert_dir'])}/fixtures.json")
                probs += anchor_pin_problems(arm, rf, facts.get(arm))
    return {"arms": arms, "facts": facts, "problems": probs, "anchor": anchor, "anchor_records": afacts}


def anchor_pin_problems(arm: str, rf: dict, side_facts) -> list:
    """The served record of `arm` names the fork pins (mlx-vlm / mlx-serve checked out) the CPU side runs."""
    if side_facts is None:
        return [f"{rf['file']}: no {arm} side to compare its fork pins with"]
    p = []
    for key, label in (("mlx_vlm", "mlx-vlm"), ("mlx_serve", "mlx-serve")):
        got, side = (rf.get("pins") or {}).get(key), (side_facts.get(key) or {}).get("head")
        if not got:
            p.append(f"{rf['file']}: the served record names no {label} pin")
        elif got != side:
            p.append(f"{rf['file']}: the served {arm} run had {label} {str(got)[:12]}, the {arm} side runs "
                     f"{str(side)[:12]} (the anchor must name the sides' own forks)")
    return p


def cmd_run(a, *, spawn=None, checkout=None, **seams) -> int:
    try:
        ctx = build_context(a, **seams)
        out = default_out(a, ctx)
        targets = [p for p in out_paths(out, ctx["record_files"]) if p.exists()]
        if targets:
            raise Refused(f"outputs exist (never overwritten): {[portable(p) for p in targets[:4]]}")
        ctx["checkout"] = checkout or checkout_facts
        pre = run_checks(a, ctx)
        if pre["problems"]:
            raise Refused("; ".join(pre["problems"][:8]))
        man = manifest_of(ctx)
    except Exception as e:  # noqa: BLE001 -- a refusal before any worker (no verdict), never a traceback
        print(f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    smoke = ctx["limit"] is not None
    ctx.update(anchor=pre["anchor"], spawn=spawn or default_spawn, no_served_anchor=a.no_served_anchor,
               body_timeout=a.body_timeout or BODY_TIMEOUT_S,
               manifest_sha={(m, i["key"]): i["body_sha256"] for m, mm in man["models"].items()
                             for c in mm["corpora"].values() for i in c["items"]},
               manifest_errors={(m, i["key"]): i["build_error"] for m, mm in man["models"].items()
                                for c in mm["corpora"].values() for i in c["items"] if i.get("build_error")})
    out.mkdir(parents=True, exist_ok=True)
    write_json_new(out / "manifest.json", man)
    state = {"lock": threading.Lock(), "models": {}, "markers": set(THINKING_MARKERS_FLOOR)}
    for s in ctx["specs"]:
        n = sum(len(sp) for _c, sp in ctx["bodies"].get(s["model"], []))
        state["models"][s["model"]] = {"done": 0, "total": n, "fail": 0, "error": 0, "literal": 0, "phase": "queued"}
    est = a.estimate_h * 3600 if getattr(a, "estimate_h", None) else estimate(ctx)
    watch = Watch(state, est)
    watch.start()
    runs = {}
    files = {}
    locks = {}

    def sink_for(name):
        files[name] = open(out / ctx["record_files"][name], "x", encoding="utf-8")
        locks[name] = threading.Lock()

        def sink(rec):
            with locks[name]:
                files[name].write(json.dumps(scrub(rec), ensure_ascii=False, sort_keys=True) + "\n")
                files[name].flush()
        return sink

    todo = [s for s in ctx["specs"] if s["model"] not in ctx["model_problems"]]
    for s in todo:
        runs[s["model"]] = ModelRun(ctx, s, ctx["bodies"][s["model"]], sink_for(s["model"]), state)
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, a.jobs or 1)) as ex:
            list(ex.map(lambda r: r.run(), runs.values()))
    finally:
        watch.stop.set()
        for f in files.values():
            f.close()
    # tg part (a), after the workers said hello: every side-reported thinking marker is in the scan
    scan_rows, tg_probs, scan_failure = [], [], None
    if "tg" in ctx["corpora"]:
        try:
            scan_rows = tg_scan(ctx, resolver=seams.get("resolver"), markers=sorted(state["markers"]))
            tg_probs = tg_scan_problems(scan_rows)
        except Exception as e:  # noqa: BLE001 -- the tg corpus is ERROR, the verdict is still written
            scan_rows = []
            scan_failure = f"tg: the export scan raised {type(e).__name__}: {scrub(str(e))[:300]}"
            tg_probs = [scan_failure]
    with open(out / "tg-scan.jsonl", "x", encoding="utf-8") as f:
        for r in scan_rows:
            f.write(json.dumps(scrub(r), ensure_ascii=False, sort_keys=True) + "\n")
    verdicts = {}
    for s in ctx["specs"]:
        name = s["model"]
        mm = man["models"].get(name) or {}
        exp = expected_keys(mm)
        corpus_probs = list(mm.get("corpus_problems") or []) + tg_probs
        if name in ctx["model_problems"]:
            verdicts[name] = model_verdict([], exp, ctx["model_problems"][name] + corpus_probs, smoke=smoke)
            continue
        r = runs[name]
        v = model_verdict(r.records, exp, r.problems + corpus_probs, smoke=smoke)
        v.update(validation=r.validation, provenance=r.provenance)
        verdicts[name] = v
    scope = {"partial": ctx["partial"], "diagnostic": ctx["diagnostic"]}
    label, rc = overall(verdicts, False, smoke, bool(scope["partial"]), bool(scope["diagnostic"]))
    doc = verdict_doc(ctx, man, verdicts, pre, label, watch.ticks, scan_rows, scan_failure=scan_failure)
    write_json_new(out / "verdict.json", doc)
    (out / "RECERT.md").write_text(readout(doc))
    say(f"STLR overall {label} (exit {rc}) -> {portable(out)}")
    return rc


def expected_keys(mm: dict) -> list:
    """The manifest's expected body keys of one model, in one canonical (sorted) order for `run` and `report`."""
    return sorted(i["key"] for c in (mm.get("corpora") or {}).values() for i in c["items"])


def certifying(doc: dict) -> bool:
    return not (doc.get("smoke") or doc.get("partial") or doc.get("diagnostic"))


def claim_models(doc: dict) -> list:
    """The models with a certifying PASS: the only ones the identity claim is stated for."""
    if not certifying(doc):
        return []
    return [n for n, v in (doc.get("models") or {}).items() if v.get("verdict") == "PASS"]


def instrument_record() -> dict:
    try:
        inst = R.instrument_provenance(paths.repo_root())
    except Refused as e:
        inst = {"error": str(e)}
    return {**inst, "files": instrument_files()}


def tg_summary(scan_rows: list) -> dict:
    obs = [r for r in scan_rows if r["readout"] == "observed transcript literals"]
    err = [r for r in scan_rows if r["readout"] == TG_SCAN_ERROR]
    brk = [r for r in scan_rows if r["readout"] == TG_SCAN_BROKEN]
    rec = [r for r in scan_rows if r.get("recovered_from")]
    by = {}
    for r in scan_rows:
        by.setdefault(r["stratum"], {"exports": 0, "observed": 0, "error": 0})
        by[r["stratum"]]["exports"] += 1
        by[r["stratum"]]["observed"] += int(r in obs)
        by[r["stratum"]]["error"] += int(r in err)
    return {"exports": len(scan_rows), "observed": len(obs), "errors": len(err), "broken": len(brk),
            "recovered": len(rec), "by_stratum": by,
            "broken_sessions": [{"path": r.get("path"), "source": r.get("source"), "broken": r.get("broken"),
                                 "recovery": r.get("recovery")} for r in brk],
            "recovered_sessions": [{"path": r.get("path"), "source": r.get("source"), "broken": r.get("broken"),
                                    "readout": r.get("readout"), "spellings": r.get("spellings"),
                                    "events_unparsed_lines": r.get("events_unparsed_lines")} for r in rec],
            "error_sessions": [{"session": r["session"], "path": r.get("path"), "source": r.get("source"),
                                "error": r.get("error")} for r in err],
            "observed_sessions": [{"session": r["session"], "model": r["model"], "spellings": r["spellings"],
                                   "fields": r["fields"], "source": r["source"]} for r in obs]}


CLAIM = ("every literal-free body of the exact corpora has identical input ids on both releases (today: the 4cd6fd40 "
         "extractor; r1: recertify_request's new_ids on 8432dd56), in both prefix modes; approximate corpora are "
         "regression evidence; the bridge from these CPU sides to the served ids is unverified beyond length (the "
         "served anchor)")


def tg_slot_counts(sample) -> dict:
    """{stratum: {body, same_as, absent, error}} of the sampled exports' shape slots (checker delivery 2 finding 1: a
    certifying run states how many of the 60 x 3 slots are real bodies)."""
    out = {}
    for e in sample or []:
        c = out.setdefault(e.get("stratum") or "?", {"exports": 0, "body": 0, "same_as": 0, "absent": 0, "error": 0})
        c["exports"] += 1
        slots = e.get("slots") or {}
        if "error" in slots or not slots:
            c["error"] += 1
            continue
        for slot in slots.values():
            k = "body" if slot == "body" else "same_as" if str(slot).startswith("same_as") else \
                "absent" if str(slot).startswith("absent") else "error"
            c[k] += 1
    return out


def verdict_doc(ctx, man, verdicts, pre, label, ticks, scan_rows, scan_failure=None) -> dict:
    doc = {"schema": SCHEMA_VERDICT, "at": R.s34.now(), "smoke": ctx["limit"] is not None, "limit": ctx["limit"],
           "partial": ctx.get("partial") or [], "diagnostic": ctx.get("diagnostic") or [],
           "overall": label, "instrument": instrument_record(),
           "registry": man["registry"], "corpora": ctx["corpora"], "record_files": ctx["record_files"],
           "cache_settings": ctx.get("cache_settings"),
           "arms": pre["facts"], "anchor_records": pre["anchor_records"],
            "fixtures_sha256": ctx["fixtures_sha256"], "manifest_sha256": sha256_bytes(canon(man)),
            "corpus_exactness": {m: {c: v["exactness"] for c, v in mm["corpora"].items()} for m, mm in man["models"].items()},
            "corpus_notes": {m: mm.get("notes") for m, mm in man["models"].items()},
            "vision": {m: mm.get("vision") for m, mm in man["models"].items()},
            "tg": {**man["tg"], "scan": tg_summary(scan_rows), "scan_failure": scan_failure,
                   "slot_counts": tg_slot_counts(man["tg"].get("sample"))},
            "models": verdicts, "watch": ticks}
    doc["certifying"] = certifying(doc)
    doc["claim"] = CLAIM
    doc["claim_models"] = claim_models(doc)
    return doc


# ======================================================================================================= readout
def readout(doc: dict) -> str:
    """RECERT.md -- generated from verdict.json and the records (never hand-edited); the identity claim is stated only
    for the models with a certifying PASS (`claim_models`)."""
    tag = (" (SMOKE: never a verdict)" if doc.get("smoke") else
           " (PARTIAL: never the certifying verdict)" if doc.get("partial") else
           " (DIAGNOSTIC: sha override, never certifying)" if doc.get("diagnostic") else "")
    cm = claim_models(doc)
    L = [f"# Special-token criterion 2 recertification{tag}", "",
         "Generated by `python -m bench.stl_recert report` from `verdict.json` and the records; never hand-edited.", "",
         f"- overall: **{doc.get('overall')}**; instrument {str((doc.get('instrument') or {}).get('commit'))[:12]} "
         f"(dirty {(doc.get('instrument') or {}).get('dirty')}); registry {str((doc.get('registry') or {}).get('sha256'))[:12]}"]
    for k in ("partial", "diagnostic"):
        if doc.get(k):
            L.append(f"- {k}: {'; '.join(doc[k])}")
    if cm:
        L.append(f"- claim, for {', '.join(cm)} only (a certifying PASS): {doc.get('claim') or CLAIM}")
    else:
        L.append("- claim: none stated (no model has a certifying PASS)")
    others = [n for n in (doc.get("models") or {}) if n not in cm]
    if cm and others:
        L.append(f"- no claim for: {', '.join(others)}")
    L.append("")
    for side, f in (doc.get("arms") or {}).items():
        L.append(f"- arm {side}: {f.get('worktree')} mlx-vlm {str((f.get('mlx_vlm') or {}).get('head'))[:12]} "
                 f"(stated {f.get('stated')}), mlx-serve {str((f.get('mlx_serve') or {}).get('head'))[:12]} "
                 f"(stated {f.get('stated_serve')}); served cache {(f.get('cache') or {}).get('hub_cache')}")
    L += ["", "| model | verdict | exact literal-free identical | FAIL | ERROR reasons | literal bodies (changed) |",
          "|---|---|---|---|---|---|"]
    for name, v in (doc.get("models") or {}).items():
        cl = v.get("claim") or {}
        lit = sum(c.get("literal", 0) for c in (v.get("counts") or {}).values())
        ch = sum(c.get("literal_changed", 0) for c in (v.get("counts") or {}).values())
        L.append(f"| {name} | {v.get('verdict')} | {cl.get('exact_literal_free_identical')} / "
                 f"{cl.get('exact_literal_free_records')} | {len((v.get('listings') or {}).get('fail') or [])} | "
                 f"{'; '.join(v.get('reasons') or []) or '-'} | {lit} ({ch}) |")
    for name, v in (doc.get("models") or {}).items():
        L += ["", f"## {name}", "", "| corpus | exactness | expected | records | pass | fail | error | both reject | "
              "literal (changed) | emulation disagrees |", "|---|---|---|---|---|---|---|---|---|---|"]
        ex = (doc.get("corpus_exactness") or {}).get(name) or {}
        for c, n in sorted((v.get("counts") or {}).items()):
            L.append(f"| {c} | {ex.get(c)} | {n['expected']} | {n['records']} | {n['pass']} | {n['fail']} | "
                     f"{n['error']} | {n['both_reject']} | {n['literal']} ({n['literal_changed']}) | "
                     f"{n.get('emulation_disagrees', 0)} |")
        if v.get("missing_n"):
            L.append(f"\nMissing or incomplete bodies: {v['missing_n']} (first {(v.get('missing') or [])[:5]})")
        li = v.get("listings") or {}
        for key, title in (("fail", "FAIL (literal-free bodies whose ids differ, one-side rejections, affected)"),
                           ("error", "Errored bodies"), ("both_reject", "Literal-free bodies both sides reject"),
                           ("diff_before_literal", "Differences before the first literal (for the designer)"),
                           ("literal", "Bodies with a literal"),
                           ("emulation_disagrees", "emulation_agrees false"),
                           ("scan_disagrees", "Thinking-marker scan vs recertify_request's thinking_literal")):
            rows = li.get(key) or []
            if not rows:
                continue
            L += ["", f"### {title} ({len(rows)})", ""]
            for r in rows[:40]:
                L.append("- " + json.dumps(r, ensure_ascii=False, sort_keys=True)[:400])
            if len(rows) > 40:
                L.append(f"- ... {len(rows) - 40} more in verdict.json")
        val = v.get("validation") or {}
        if val:
            L += ["", "Validation: " + ", ".join(f"{k} {'ok' if (val.get(k) or {}).get('ok') else 'FAILED'}"
                                                  for k in ("negative", "positive", "anchor"))]
        vis = ((doc.get("vision") or {}).get(name)) or {}
        if vis:
            L.append(f"Media bodies not reconstructed: M76 A3 {len(vis.get('m76_a3') or [])}, identity visionqa "
                     f"{len(vis.get('identity_visionqa') or [])}.")
        notes = ((doc.get("corpus_notes") or {}).get(name) or {}).get("text") or {}
        if notes.get("not_loaded"):
            L.append("Benches not loaded: " + "; ".join(f"{b}: {w}" for b, w in notes["not_loaded"].items()))
    tg = doc.get("tg") or {}
    sc = tg.get("scan") or {}
    L += ["", "## Agentic sessions (tg1 / tg2)", "",
          f"- exports scanned: {sc.get('exports')} ({tg.get('sources')}); observed transcript literals in "
          f"{sc.get('observed')}; scan errors {sc.get('errors')}; recorded-broken exports recovered from their event "
          f"stream (C480; reasoning not recorded there) {sc.get('recovered')}; recorded-broken and not recoverable (listed, "
          f"never ERROR) {sc.get('broken')}; by stratum {sc.get('by_stratum')}",
          f"- shape slots of the sampled exports (body / same_as / absent / error): "
          f"{tg_slot_counts(tg.get('sample'))}",
          f"- source problems: {tg.get('problems') or 'none'}",
          f"- notes: {tg.get('notes')}", f"- residual: {tg.get('residual')}"]
    for r in (sc.get("recovered_sessions") or [])[:40]:
        L.append("- recovered (C480): " + json.dumps(r, ensure_ascii=False, sort_keys=True)[:300])
    for r in (sc.get("broken_sessions") or [])[:40]:
        L.append("- broken: " + json.dumps(r, ensure_ascii=False, sort_keys=True)[:300])
    for r in (sc.get("observed_sessions") or [])[:40]:
        L.append("- " + json.dumps(r, ensure_ascii=False, sort_keys=True)[:400])
    return "\n".join(L) + "\n"


RECOMPUTED_KEYS = ("verdict", "smoke", "problems", "reasons", "missing", "missing_n", "counts", "listings", "claim")


def _norm(x):
    return json.loads(json.dumps(x, sort_keys=True))


def recompute(out: Path) -> tuple[dict, dict]:
    """(verdict.json, recomputed verdicts per model) from the records and the manifest: every count, listing and
    verdict is derived again from the record files (the manifest's record-file names); only the model-level problems
    that no record carries (refusals, provenance, validation, corpus coverage) are taken from verdict.json."""
    doc = json.loads((out / "verdict.json").read_text())
    man = json.loads((out / "manifest.json").read_text())
    got = {}
    for name, v in (doc.get("models") or {}).items():
        mm = man["models"].get(name) or {}
        rf = mm.get("record_file") or (doc.get("record_files") or {}).get(name)
        if rf != record_files([name])[name]:
            raise Refused(f"{name}: record file {rf!r} is not this driver's mapping {record_files([name])[name]!r}")
        f = out / rf
        recs = [_slim(json.loads(x)) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []
        got[name] = model_verdict(recs, expected_keys(mm), v.get("problems") or [], smoke=bool(doc.get("smoke")))
    return doc, got


def recompute_tg(out: Path, doc: dict, man: dict) -> tuple[dict | None, list]:
    """(the tg scan summary recomputed from tg-scan.jsonl, coverage problems) -- Sol round 2 item 14. Coverage: one
    row per export the manifest counts plus one per discovery read error (none when the whole scan raised, recorded
    as `tg.scan_failure`; none without the tg corpus), no duplicate row, every sampled session scanned."""
    f = out / "tg-scan.jsonl"
    if not f.exists():
        return None, ["tg-scan.jsonl is absent"]
    rows = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    mtg = man.get("tg") or {}
    if "tg" not in (man.get("corpora") or []) or (doc.get("tg") or {}).get("scan_failure"):
        want = 0
    else:
        want = int(mtg.get("exports") or 0) + len(mtg.get("read_errors") or []) + len(mtg.get("broken_exports") or [])
    probs = []
    if len(rows) != want:
        probs.append(f"tg-scan.jsonl coverage: {len(rows)} rows, the manifest's exports and read errors give {want}")
    keys = [(r.get("session"), r.get("source"), r.get("path")) for r in rows]
    dup = sorted({str(k) for k in keys if keys.count(k) > 1})
    if dup:
        probs.append(f"tg-scan.jsonl coverage: duplicate rows {dup[:3]}")
    scanned = {r.get("session") for r in rows}
    unscanned = sorted(str(e.get("session")) for e in mtg.get("sample") or [] if e.get("session") not in scanned)
    if want and unscanned:
        probs.append(f"tg-scan.jsonl coverage: sampled sessions without a scan row {unscanned[:3]}")
    return tg_summary(rows), probs


def regenerate(doc: dict, got: dict, tg_scan_summary=None) -> dict:
    """verdict.json with every record-derived field replaced by its recomputation, and the overall / claim again."""
    new = json.loads(json.dumps(doc))
    if tg_scan_summary is not None:
        new.setdefault("tg", {})["scan"] = _norm(tg_scan_summary)
    for name, v in got.items():
        new["models"][name].update(_norm({k: v[k] for k in RECOMPUTED_KEYS}))
    new["overall"] = overall(new["models"], False, bool(new.get("smoke")), bool(new.get("partial")),
                             bool(new.get("diagnostic")))[0]
    new["certifying"] = certifying(new)
    new["claim_models"] = claim_models(new)
    return new


def cmd_report(a) -> int:
    out = Path(a.out_dir) if a.out_dir else OUT_DIR
    try:
        doc, got = recompute(out)
        man = json.loads((out / "manifest.json").read_text())
        tg_sum, tg_cov = recompute_tg(out, doc, man)
        if tg_cov:
            raise Refused(f"the tg scan does not cover the manifest: {tg_cov[:4]}")
        new = regenerate(doc, got, tg_sum)
        bad = sorted({f"{n}.{k}" for n, v in got.items() for k in RECOMPUTED_KEYS
                      if _norm(v[k]) != _norm(doc["models"][n].get(k))})
        if _norm(tg_sum) != _norm((doc.get("tg") or {}).get("scan")):
            bad.append("tg.scan")
        if new["overall"] != doc.get("overall"):
            bad.append("overall")
        if bad:
            raise Refused(f"the records do not reproduce verdict.json: {bad[:12]}")
    except Exception as e:  # noqa: BLE001 -- a refusal, never a traceback
        print(f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    (out / "RECERT.md").write_text(readout(new))
    print(json.dumps({"out": portable(out / "RECERT.md"), "overall": new.get("overall")}))
    return EXIT_OK


# ========================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="stl_recert", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--models", default=None, help="comma list (default: every served registry model)")
        p.add_argument("--corpora", default=None, help=f"comma list of {','.join(CORPORA)} (default: all)")
        p.add_argument("--limit", type=int, default=None, help="smoke: a seeded-random N per corpus (never a verdict)")
        p.add_argument("--out-dir", default=None, help=f"default {portable(OUT_DIR)} (smoke: <it>/smoke)")
        p.add_argument("--registry", default=None, help="default: paths.registry_path()")
        p.add_argument("--cert-dir", default=None, help="the L62 identity records (default $STACK_WORKDIR/r1id/cert2)")
    p = sub.add_parser("build")
    common(p)
    p = sub.add_parser("run")
    common(p)
    p.add_argument("--jobs", type=int, default=1, help="models in parallel (two worker processes each)")
    p.add_argument("--today-arm", default=None, help="default $STACK_WORKDIR/r1id/arms3/today")
    p.add_argument("--r1-arm", default=None, help="default $STACK_WORKDIR/r1id/arms3/r1")
    p.add_argument("--today-vlm-sha", default=TODAY_VLM)
    p.add_argument("--r1-vlm-sha", default=R1_VLM)
    p.add_argument("--today-serve-sha", default=TODAY_SERVE, help="an override is DIAGNOSTIC (never certifying)")
    p.add_argument("--r1-serve-sha", default=R1_SERVE, help="an override is DIAGNOSTIC (never certifying)")
    p.add_argument("--no-served-anchor", action="store_true", help="smoke only, labelled: skip the served anchor")
    p.add_argument("--body-timeout", type=float, default=None, help=f"per body, both modes (default {BODY_TIMEOUT_S} s)")
    p.add_argument("--estimate-h", type=float, default=None)
    p = sub.add_parser("report")
    p.add_argument("--out-dir", default=None)
    a = ap.parse_args(argv)
    return {"build": cmd_build, "run": cmd_run, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
