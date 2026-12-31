"""M86 W4 served acceptance instrument (spec `docs/specs/s37-m86-w4-served.md` v0.2; A1-A4 of
`docs/specs/s37-m86-w4-gated-verify.md`).

Shows through the stack as it ships (registry -> mlx-serve router -> worker, HTTP on 127.0.0.1:8000) that the registry key
`tq4_exact_verify_below` reaches the worker and routes as designed, at the level of SERVED RESPONSE identity: sha256 of the raw
reasoning and content fields, completion token count and finish reason (the chat API returns no token ids). Model
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`.

Arms (three worktrees under $STACK_WORKDIR, each ONE local commit on the base = this repository's HEAD):
  x   both gitlinks -> the W4 forks; V's entry `tq4_attention: m72_exact`
  v   both gitlinks -> the W4 forks; nothing else
  vt  both gitlinks -> the W4 forks; V's entry `tq4_exact_verify_below: 65536`

  make-arms  --out-dir <dir under $STACK_WORKDIR> [--base <rev>] [--vlm-sha 4cd6fd40] [--serve-sha 19159d1] [--no-sync]
  prove-arms --arms-dir <dir> --out <proof.json> [--base <rev>]       (git facts only; before any router)
  freeze     --out <fixtures.json> [--base <rev>] [--tokenizer-factory mod:callable]
  run        --arm x|v|vt --arm-worktree <dir> --fixtures <fixtures.json> --proof <proof.json> --out <arm.json>
             [--timeout S] [--ready-timeout S]
  compare    --x <x.json> --v <v.json> --vt <vt.json> --fixtures <fixtures.json> --proof <proof.json> --out <verdict.json>

`run` serves ONE arm: verifies :8000 and the worker port are free, launches the lean router from the arm worktree through
`scripts/clean_agent_env.sh` (MLX_VLM_CACHE_SESSION_MAX=1, MLX_SERVE_CONFIG = the arm registry, `.env` sourced when present,
UV_FROZEN=1, no APC variable, no PYTHONPATH), waits for a listener on :8000 and checks the M50 ownership facts and the
launch ancestry BEFORE any HTTP request, then twice: `POST /v1/models/load`, every fixture once (the A4 pair together on
one explicit `x-session-id`), each request bracketed by the worker's `/health` and the router's
`/v1/status?worker_only=true`, then `POST /v1/models/unload` (the second process must have a different worker pid). Exit M50
check, stop via the arm's `scripts/stack_stop.sh`, judged by facts (:8000 free, this launch's pids gone). Without verified
ownership only this launch's processes are stopped (never the machine-wide `stack_stop.sh`).
Every record (proof, fixtures, arm, verdict) carries the base and the fork pins it was made with.

Exit codes.
  make-arms / prove-arms / freeze: 0 written; 2 refused (nothing written, or for make-arms: the arms made so far are named).
  run: 0 arm recorded (<out>); 2 refused BEFORE any router was launched (nothing written); 1 ABORTED after launch -- a
       transport / HTTP error, an ownership (M50) fault, a changed worker pid, a regressing route counter, a malformed
       response or a served prompt contradicting the frozen T placement: the attempt goes to <out>.aborted.json, never a
       verdict. The router is stopped in every case it was launched. A failed precondition (cold cached_tokens > 0, no MTP
       engagement, the short fixture without per_query:short, A4 turn 2 without cached_tokens > T or a long suffix) does
       NOT abort: the row records it and compare makes every check that consumes the fixture INCONCLUSIVE.
  compare: 0 every check PASS; 3 any check FAIL; 4 no FAIL but some check INCONCLUSIVE (an unstable repeat, a recorded
       precondition); 2 refused (records / fixtures / proof inconsistent, missing rows, a row not bound to its frozen body).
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
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402  stdlib-only at import: shared HTTP / git / record helpers
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

MODEL = s34.MODEL
ROUTER, ROUTER_PORT = s34.ROUTER, s34.ROUTER_PORT
SESSION_HEADER = s34.SESSION_HEADER
GATE_T = 65536
GATE_KEY = "tq4_exact_verify_below"
VLM_SHA, SERVE_SHA = "4cd6fd40", "19159d1"      # the accepted W4 fork commits (mlx-vlm 4cd6fd40 supersedes e16f79c3)
SUBMODULES = (("src/mlx-vlm", "mlx-vlm"), ("src/mlx-serve", "mlx-serve"))   # (gitlink path, sibling fork dir name)
REGISTRY = "main_models.yaml"
ARMS = ("x", "v", "vt")
ARM_LABEL = {"x": "X", "v": "V", "vt": "V_T"}
ARM_MODE = {"x": "m72_exact", "v": "m72_v1", "vt": "m72_v1"}
ARM_T = {"x": None, "v": None, "vt": GATE_T}
SCHEMA_FIXTURES = "m86-w4-served-fixtures/1"
SCHEMA_PROOF = "m86-w4-served-proof/1"
SCHEMA_ARM = "m86-w4-served-arm/1"
SCHEMA_VERDICT = "m86-w4-served-verdict/1"
MAX_TOKENS = 512
SEED_BASE = 8600
SHORT_MAX = 2048            # X's short-block branch: first query length <= 2048 (tq4_fast.SINGLE_PASS_MAX)
LOOKAHEAD = 8               # verify lookahead headroom (MTP block size 3, k <= 5) kept below T on the below-T fixtures
A4_SUFFIX_MAX = 4096        # A4 turn 2: uncached suffix + generation far below T
# (fixture id, target context, placement): the W2 / W4 corpus construction at these contexts
CONTEXTS = (("c1536", 1536, "short"), ("c8k", 8192, "below"), ("c32k", 32768, "below"),
            ("cT-8k", GATE_T - 8192, "below"), ("cT+4k", GATE_T + 4096, "above"), ("c128k", 131072, "above"))
A4_ID, A4_CTX = "a4", GATE_T + 4096
FIXTURE_IDS = tuple(c[0] for c in CONTEXTS) + (A4_ID,)
A1_SHORT_ROUTES = ("d2_verify", "per_query:short")
VERIFY_ROUTES = ("d2_verify", "mma", "per_query:short", "per_query:k_gt_5", "per_query:gapped", "native:verify")
SAMPLING_KEYS = ("temperature", "top_p", "top_k", "min_p", "presence_penalty")
IDENTITY_KEYS = ("completion_tokens", "content_sha256", "finish_reason", "reasoning_sha256")
GATE_FLAG = "--tq4-exact-verify-below"
PREFIX = "Here is some code:\n\n"
SUFFIX = "\n\nExplain what this code does and identify any bugs."
A4_ECHO = s34.CAP_ECHO
A4_T2_USER = s34.CAP_T2_USER
TOKENIZER = f"caslca/{MODEL}"
EXIT_PASS, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_REFUSED, EXIT_ABORT = 0, 3, 4, 2, 1


class Abort(Exception):
    """A fault after the router was launched: the attempt ends without a verdict (rc 1)."""


def say(msg: str) -> None:
    s34.say(msg)


def git(args, cwd, *, check=True) -> str:
    return s34.git(args, cwd, check=check)


def full_sha(repo: Path, rev: str) -> str:
    return git(["rev-parse", "--verify", f"{rev}^{{commit}}"], repo).strip()


def instrument_defaults() -> dict:
    return {"vlm_sha": VLM_SHA, "serve_sha": SERVE_SHA}


def write_new(path: Path, doc) -> None:
    """Exclusive create: a record is never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x") as f:
        f.write(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")


def load_json_sha(path) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    return json.loads(raw), sha256_bytes(raw)


# ===================================================================================================== registry edits
def v_entry_span(lines: list) -> tuple[int, int]:
    """[start, end) of the one `models:` entry named MODEL (a `  - name:` line up to the next one or a dedent)."""
    starts = [i for i, ln in enumerate(lines) if re.fullmatch(rf"\s*- name:\s*{re.escape(MODEL)}\s*(#.*)?", ln.rstrip("\n"))]
    if len(starts) != 1:
        raise Refused(f"{REGISTRY} holds {len(starts)} entries named {MODEL} (need exactly one)")
    s = starts[0]
    indent = len(lines[s]) - len(lines[s].lstrip())
    e = s + 1
    while e < len(lines):
        ln = lines[e]
        if ln.strip() and not ln.lstrip().startswith("#") and len(ln) - len(ln.lstrip()) <= indent:
            break
        e += 1
    return s, e


def arm_registry_text(base_text: str, arm: str) -> str:
    """The arm's registry text: the base with V's `tq4_attention: m72_v1` line changed (x), followed by the gate key (vt),
    or untouched (v). Text-level, so every comment and every other byte stays."""
    if arm == "v":
        return base_text
    lines = base_text.splitlines(keepends=True)
    s, e = v_entry_span(lines)
    hits = [i for i in range(s, e) if re.fullmatch(r"\s+tq4_attention:\s*m72_v1\s*(#.*)?", lines[i].rstrip("\n"))]
    if len(hits) != 1:
        raise Refused(f"{MODEL} entry: {len(hits)} `tq4_attention: m72_v1` lines (need exactly one)")
    if any(re.match(rf"\s+{GATE_KEY}\s*:", lines[i]) for i in range(s, e)):
        raise Refused(f"{MODEL} entry already carries {GATE_KEY} on the base")
    i = hits[0]
    pad = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    nl = "\n" if lines[i].endswith("\n") else ""
    if arm == "x":
        lines[i] = f"{pad}tq4_attention: m72_exact{nl}"
    elif arm == "vt":
        lines.insert(i + 1, f"{pad}{GATE_KEY}: {GATE_T}\n" if nl else f"\n{pad}{GATE_KEY}: {GATE_T}")
    else:
        raise Refused(f"unknown arm {arm!r}")
    return "".join(lines)


def _v_of(doc, where: str) -> dict:
    vs = [e for e in ((doc or {}).get("models") or []) if isinstance(e, dict) and e.get("name") == MODEL]
    if len(vs) != 1:
        raise Refused(f"{where}: {len(vs)} entries named {MODEL} (need exactly one)")
    return vs[0]


def registry_change_problems(base_text: str, arm_text: str, arm: str) -> list:
    """Parsed, the arm registry differs from the base in exactly the arm's one V field (nothing for v)."""
    import yaml  # lazy
    try:
        b, a = yaml.safe_load(base_text), yaml.safe_load(arm_text)
    except yaml.YAMLError as e:
        return [f"{arm}: a registry does not parse ({type(e).__name__})"]
    try:
        vb, va = _v_of(b, "base"), _v_of(a, arm)
    except Refused as e:
        return [str(e)]
    problems = []
    if vb.get("tq4_attention") != "m72_v1" or GATE_KEY in vb:
        problems.append(f"base V entry tq4_attention={vb.get('tq4_attention')!r} {GATE_KEY}={vb.get(GATE_KEY)!r} "
                        "(need m72_v1, key absent)")
    if arm == "x":
        if va.get("tq4_attention") != "m72_exact":
            problems.append(f"x: V tq4_attention={va.get('tq4_attention')!r} (need m72_exact)")
        if GATE_KEY in va:
            problems.append(f"x: V carries {GATE_KEY}")
        va = dict(va, tq4_attention=vb.get("tq4_attention"))
    elif arm == "vt":
        v = va.get(GATE_KEY)
        if type(v) is not int or v != GATE_T:
            problems.append(f"vt: V {GATE_KEY}={v!r} (need the integer {GATE_T})")
        va = {k: x for k, x in va.items() if k != GATE_KEY}
    vb_rest = dict(vb)
    rest = s34._ydiff(vb_rest, va)
    if rest:
        problems.append(f"{arm}: V entry differs beyond the arm field: {rest[:5]}")
    others = s34._ydiff({k: v for k, v in b.items() if k != "models"}, {k: v for k, v in a.items() if k != "models"})
    if others:
        problems.append(f"{arm}: registry differs outside models: {others[:5]}")
    mb = [e for e in b.get("models") or [] if not (isinstance(e, dict) and e.get("name") == MODEL)]
    ma = [e for e in a.get("models") or [] if not (isinstance(e, dict) and e.get("name") == MODEL)]
    if mb != ma:
        problems.append(f"{arm}: another model entry differs ({s34._ydiff(mb, ma)[:3]})")
    return problems


# ========================================================================================================= make-arms
def _run(cmd, cwd, timeout=3600) -> None:
    r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise Refused(f"{' '.join(cmd[:3])} in {portable(cwd)} failed (rc {r.returncode}): {r.stderr.strip()[-300:]}")


def fork_shas(repo: Path, vlm: str, serve: str) -> dict:
    """{gitlink path: full sha} resolved in the sibling forks next to the repository (`../mlx-vlm`, `../mlx-serve`)."""
    out = {}
    for (sub, sibling), rev in zip(SUBMODULES, (vlm, serve)):
        fork = repo.parent / sibling
        if not (fork / ".git").exists():
            raise Refused(f"sibling fork {portable(fork)} is not a git checkout")
        out[sub] = full_sha(fork, rev)
    return out


def make_arm(repo: Path, base: str, wt: Path, arm: str, shas: dict, *, sync: bool, message: str | None = None,
             allow_empty: bool = False) -> str:
    """One arm worktree: `git worktree add --detach` at the base, each fork cloned from its sibling and checked out at the
    W4 sha, the gitlinks and the arm registry committed as ONE commit. Returns the arm head.
    Additive (R1 served identity, `bench.r1_identity`): `message` replaces the commit message and `allow_empty` lets the
    one arm commit change nothing (an arm that keeps the base's gitlinks and registry); the defaults are the W4 arms'."""
    git(["worktree", "add", "--detach", str(wt), base], repo)
    for sub, sibling in SUBMODULES:
        dst = wt / sub
        if dst.exists() and any(dst.iterdir()):
            raise Refused(f"{portable(dst)} is not empty after worktree add")
        if dst.exists():
            dst.rmdir()
        _run(["git", "clone", "--quiet", "--no-checkout", str(repo.parent / sibling), str(dst)], wt)
        _run(["git", "checkout", "--quiet", "--detach", shas[sub]], dst)
        git(["update-index", "--cacheinfo", f"160000,{shas[sub]},{sub}"], wt)
    base_text = git(["show", f"{base}:{REGISTRY}"], wt)
    text = arm_registry_text(base_text, arm)
    if text != base_text:
        (wt / REGISTRY).write_text(text)
        git(["add", REGISTRY], wt)
    msg = (f"chore(stack): M86 W4 served arm {ARM_LABEL[arm]} for {MODEL} (local arm commit, never main): gitlinks -> "
           f"mlx-vlm {shas['src/mlx-vlm'][:8]} / mlx-serve {shas['src/mlx-serve'][:8]}"
           + {"x": "; V tq4_attention m72_exact", "v": "", "vt": f"; V {GATE_KEY} {GATE_T}"}[arm])
    git(["commit", "--quiet", *(["--allow-empty"] if allow_empty else []), "-m", message if message is not None else msg], wt)
    dotenv = repo / ".env"
    if dotenv.exists() and not (wt / ".env").exists():
        (wt / ".env").symlink_to(dotenv)
    if sync:
        _run(["uv", "sync", "--frozen"], wt)
    return git(["rev-parse", "HEAD"], wt).strip()


def cmd_make_arms(a) -> int:
    repo = Path(a.repo).resolve()
    made = []
    try:
        out = Path(a.out_dir).resolve()
        wd = paths.stack_workdir(required=True).resolve()
        if not (out == wd or str(out).startswith(str(wd) + os.sep)):
            raise Refused(f"--out-dir {portable(out)} is not under $STACK_WORKDIR")
        base = full_sha(repo, a.base)
        shas = fork_shas(repo, a.vlm_sha, a.serve_sha)
        for arm in ARMS:
            if (out / arm).exists():
                raise Refused(f"{portable(out / arm)} exists (arms are made once)")
        for arm in ARMS:
            head = make_arm(repo, base, out / arm, arm, shas, sync=not a.no_sync)
            made.append({"arm": arm, "worktree": portable(out / arm), "head": head})
            say(f"arm {ARM_LABEL[arm]}: {portable(out / arm)} at {head[:12]}")
    except (Refused, OSError, ValueError, subprocess.SubprocessError, paths.MissingWorkdirError) as e:
        print(f"REFUSED: {e}" + (f" (arms made so far: {made})" if made else ""), file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps({"base": base, "gitlinks": shas, "arms": made}))
    return EXIT_PASS


# ======================================================================================================== prove-arms
def diff_entries(wt: Path, a: str, b: str) -> list:
    raw = git(["diff-tree", "-r", "-z", "--raw", "--no-renames", "--ignore-submodules=none", a, b], wt)
    parts = raw.split("\0")
    out = []
    for meta, path in zip(parts[0::2], parts[1::2]):
        if meta.startswith(":"):
            m = meta[1:].split()
            out.append({"path": path, "mode_old": m[0], "mode_new": m[1], "old": m[2], "new": m[3],
                        "status": m[4] if len(m) > 4 else None})
    return out


def arm_proof(wt: Path, arm: str, base: str, shas: dict) -> dict:
    """Git facts of one arm: clean, forks checked out as pinned, ONE parent = base, the tree diff exactly the two gitlinks to
    the W4 shas (+ main_models.yaml for x / vt), and the registry change exactly the arm's field."""
    pins = s34.arm_pins(wt)
    head = pins["head"]
    if pins["parents"] != [base]:
        raise Refused(f"{arm}: HEAD {head[:12]} parents {[p[:12] for p in pins['parents']]} (need exactly the base {base[:12]})")
    links = {k: v["gitlink"] for k, v in pins["submodules"].items()}
    if links != shas:
        raise Refused(f"{arm}: gitlinks {links} != the W4 forks {shas}")
    entries = diff_entries(wt, base, head)
    want = sorted([s for s, _ in SUBMODULES] + ([REGISTRY] if arm in ("x", "vt") else []))
    if sorted(e["path"] for e in entries) != want:
        raise Refused(f"{arm}: the tree diff base -> arm is {sorted(e['path'] for e in entries)}, not exactly {want}")
    for e in entries:
        if e["path"] == REGISTRY:
            if e["status"] != "M" or e["mode_old"] != e["mode_new"] or e["mode_new"] != "100644":
                raise Refused(f"{arm}: {REGISTRY} change {e} (need a content-only modification)")
        else:
            if e["status"] != "M" or e["mode_old"] != "160000" or e["mode_new"] != "160000" or e["new"] != shas[e["path"]]:
                raise Refused(f"{arm}: gitlink change {e} (need a gitlink -> gitlink move to {shas[e['path']][:12]})")
    bt, at = s34._blob(wt, base, REGISTRY), s34._blob(wt, head, REGISTRY)
    if sha256_file(wt / REGISTRY) != sha256_bytes(at):
        raise Refused(f"{arm}: worktree {REGISTRY} differs from its committed blob")
    bad = registry_change_problems(bt.decode("utf-8"), at.decode("utf-8"), arm)
    if bad:
        raise Refused("; ".join(bad))
    return {"arm": arm, "label": ARM_LABEL[arm], "worktree": portable(wt), "head": head, "parents": pins["parents"],
            "tree_diff": entries, "gitlinks": links, "registry_sha256": sha256_bytes(at), "pins": pins}


def prove(arms_dir: Path, base: str, shas: dict) -> dict:
    arms = {arm: arm_proof((arms_dir / arm).resolve(), arm, base, shas) for arm in ARMS}
    heads = [arms[x]["head"] for x in ARMS]
    if len(set(heads)) != len(heads):
        raise Refused(f"two arms share a head: {heads}")
    return {"schema": SCHEMA_PROOF, "status": "ok", "at": s34.now(), "model": MODEL, "base": base, "gitlinks": shas,
            "gate_key": GATE_KEY, "gate_t": GATE_T, "instrument_defaults": instrument_defaults(), "arms": arms}


def cmd_prove_arms(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (a proof is never overwritten)")
        repo = Path(a.repo).resolve()
        base = full_sha(repo, a.base)
        proof = prove(Path(a.arms_dir).resolve(), base, fork_shas(repo, a.vlm_sha, a.serve_sha))
    except (Refused, OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, proof)
    print(json.dumps({"out": str(out), "base": proof["base"], "heads": {k: v["head"] for k, v in proof["arms"].items()}}))
    return EXIT_PASS


# ============================================================================================================ freeze
def git_corpus(sources: list) -> tuple[str, dict]:
    """The W2 / W4 corpus construction (`m86_w2_teacher_forced.corpus`: fork package + stack benchmark sources, deduplicated
    by content, `# ==== <file name> ====` headers), read from COMMITS rather than a working tree. `sources` =
    [(repo, commit, subdir)]."""
    seen, parts, files, meta = set(), [], 0, []
    for repo, commit, sub in sources:
        full = full_sha(repo, commit)
        names = [n for n in git(["ls-tree", "-r", "--name-only", "-z", full, "--", sub], repo).split("\0") if n.endswith(".py")]
        names.sort(key=lambda n: tuple(n.split("/")))
        for n in names:
            body = git(["show", f"{full}:{n}"], repo)
            h = sha256_bytes(body.encode("utf-8"))
            if h in seen:
                continue
            seen.add(h)
            files += 1
            parts.append(f"\n# ==== {n.rsplit('/', 1)[-1]} ====\n" + body)
        meta.append({"repo": Path(repo).name, "commit": full, "subdir": sub, "py_files": len(names)})
    text = "".join(parts)
    if not text:
        raise Refused("empty corpus")
    return text, {"sources": meta, "files": files, "chars": len(text), "sha256": sha256_bytes(text.encode("utf-8"))}


def encode(tok, text: str) -> list:
    ids = tok.encode(text)
    return list(ids["input_ids"] if hasattr(ids, "keys") else ids)


def code_messages(tok, ids_all: list, ctx: int, seed: int) -> tuple[list, int]:
    """W2's slice: L = ctx - 64 corpus tokens at a seeded offset (`random.Random(f"{seed}-{ctx}")`), decoded, wrapped."""
    L = ctx - 64
    if len(ids_all) < L + 2:
        raise Refused(f"corpus has {len(ids_all)} tokens, a {ctx} fixture needs {L + 2}")
    off = random.Random(f"{seed}-{ctx}").randint(0, len(ids_all) - L - 1)
    return [{"role": "user", "content": PREFIX + tok.decode(ids_all[off: off + L]) + SUFFIX}], off


def request_body(messages: list, seed: int, sampling: dict) -> dict:
    return {"model": MODEL, "messages": messages, "max_tokens": MAX_TOKENS, "stream": False, "seed": seed,
            **{k: sampling[k] for k in SAMPLING_KEYS}, "enable_thinking": True}


def deployed_sampling(registry: Path) -> dict:
    from bench.model_params import params_for  # lazy: yaml
    p = params_for(MODEL, profile="deployed", registry_path=str(registry))
    missing = [k for k in SAMPLING_KEYS if p.get(k) is None]
    if missing:
        raise Refused(f"deployed generation_defaults lack {missing}")
    if p.get("enable_thinking") is not True:
        raise Refused(f"deployed enable_thinking={p.get('enable_thinking')!r} (thinking is always ON)")
    return p


def placement_problems(fid: str, place: str, P: int) -> list:
    """Frozen-token placement against T (chat template applied, thinking on)."""
    if place == "short" and not P < SHORT_MAX:
        return [f"{fid}: {P} prompt tokens; the short fixture's first query must be <= {SHORT_MAX}"]
    if place in ("short", "below") and not P + MAX_TOKENS + LOOKAHEAD < GATE_T:
        return [f"{fid}: {P} + {MAX_TOKENS} + {LOOKAHEAD} tokens reach T {GATE_T}"]
    if place == "above" and not P >= GATE_T:
        return [f"{fid}: {P} prompt tokens < T {GATE_T}"]
    return []


def build_fixtures(tok, text: str, sampling: dict) -> list:
    ids_all = encode(tok, text)
    out, problems = [], []
    for fid, ctx, place in CONTEXTS:
        seed = rowschema.sample_seed(fid, 0, base=SEED_BASE)
        msgs, off = code_messages(tok, ids_all, ctx, seed)
        P = s34.chat_tokens(tok, msgs)
        problems += placement_problems(fid, place, P)
        out.append({"id": fid, "placement": place, "ctx": ctx, "offset": off,
                    "turns": [{"turn": 1, "seed": seed, "prompt_tokens_frozen": P, "body": request_body(msgs, seed, sampling)}]})
    s1 = rowschema.sample_seed(A4_ID, 0, base=SEED_BASE)
    m1, off = code_messages(tok, ids_all, A4_CTX, s1)
    m2 = m1 + [{"role": "assistant", "content": A4_ECHO}, {"role": "user", "content": A4_T2_USER}]
    P1, P2 = s34.chat_tokens(tok, m1), s34.chat_tokens(tok, m2)
    problems += placement_problems(A4_ID, "above", P1)
    if not P2 - P1 + MAX_TOKENS < A4_SUFFIX_MAX:
        problems.append(f"{A4_ID}: turn-2 suffix {P2 - P1} + {MAX_TOKENS} >= {A4_SUFFIX_MAX}")
    s2 = rowschema.sample_seed(A4_ID, 1, base=SEED_BASE)
    out.append({"id": A4_ID, "placement": "reuse", "ctx": A4_CTX, "offset": off,
                "turns": [{"turn": 1, "seed": s1, "prompt_tokens_frozen": P1, "body": request_body(m1, s1, sampling)},
                          {"turn": 2, "seed": s2, "prompt_tokens_frozen": P2, "body": request_body(m2, s2, sampling)}]})
    if problems:
        raise Refused("; ".join(problems))
    for f in out:
        for t in f["turns"]:
            t["body_sha256"] = sha256_bytes(canon(t["body"]))
    return out


def fixtures_problems(doc: dict) -> list:
    """The frozen file is exactly the registered layout, every body hashing to its recorded sha."""
    p = []
    if doc.get("schema") != SCHEMA_FIXTURES:
        p.append(f"schema {doc.get('schema')!r}")
    fx = doc.get("fixtures") or []
    if [f.get("id") for f in fx] != list(FIXTURE_IDS):
        p.append(f"fixture ids {[f.get('id') for f in fx]} != {list(FIXTURE_IDS)}")
        return p
    for f in fx:
        turns = f.get("turns") or []
        if [t.get("turn") for t in turns] != ([1, 2] if f["id"] == A4_ID else [1]):
            p.append(f"{f['id']}: turns {[t.get('turn') for t in turns]}")
            continue
        for t in turns:
            b = t.get("body") or {}
            if sha256_bytes(canon(b)) != t.get("body_sha256"):
                p.append(f"{f['id']} t{t['turn']}: body does not hash to body_sha256")
            if b.get("seed") != t.get("seed") or b.get("max_tokens") != MAX_TOKENS or b.get("model") != MODEL:
                p.append(f"{f['id']} t{t['turn']}: seed / max_tokens / model differ from the layout")
            if b.get("stream") is not False:
                p.append(f"{f['id']} t{t['turn']}: stream must be false")
            if b.get("enable_thinking") is not True:
                p.append(f"{f['id']} t{t['turn']}: enable_thinking must be sent as true")
    return p


def load_fixtures(path) -> tuple[dict, str]:
    doc, sha = load_json_sha(path)
    bad = fixtures_problems(doc)
    if bad:
        raise Refused(f"{path}: frozen fixtures invalid: {bad[:5]}")
    return doc, sha


def cmd_freeze(a, tokenizer=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (frozen fixtures are never overwritten)")
        repo = Path(a.repo).resolve()
        base = full_sha(repo, a.base)
        vlm = full_sha(repo.parent / "mlx-vlm", a.vlm_sha)
        registry_text = git(["show", f"{base}:{REGISTRY}"], repo)
        # a unique name: bench.model_params caches a parsed registry by path
        reg_tmp = out.with_name(f".{out.name}.{os.getpid()}.{time.time_ns()}.registry.yaml")
        out.parent.mkdir(parents=True, exist_ok=True)
        reg_tmp.write_text(registry_text)
        try:
            sampling = deployed_sampling(reg_tmp)
        finally:
            reg_tmp.unlink(missing_ok=True)
        text, corpus = git_corpus([(repo.parent / "mlx-vlm", vlm, "mlx_vlm"), (repo, base, "benchmark")])
        tok = tokenizer if tokenizer is not None else s34.load_tokenizer(TOKENIZER, a.tokenizer_factory)
        fixtures = build_fixtures(tok, text, sampling)
    except (Refused, OSError, ValueError, subprocess.SubprocessError, LookupError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_FIXTURES, "model": MODEL, "created": s34.now(), "base": base, "gate_t": GATE_T,
           "pins": {"base": base, "src/mlx-vlm": vlm}, "instrument_defaults": instrument_defaults(),
           "params": {"max_tokens": MAX_TOKENS, "seed_base": SEED_BASE, "seed_fn": "bench.rowschema.sample_seed(id, turn-1, base)",
                      "short_max": SHORT_MAX, "lookahead": LOOKAHEAD, "a4_suffix_max": A4_SUFFIX_MAX,
                      "session_header": SESSION_HEADER, "enable_thinking": True},
           "sampling": {k: sampling.get(k) for k in SAMPLING_KEYS + ("enable_thinking",)},
           "sampling_source": f"params_for({MODEL!r}, profile='deployed') on {base[:12]}:{REGISTRY}",
           "tokenizer": {"name": TOKENIZER, "revision": s34.snapshot_revision(tok)[0]},
           "corpus": corpus, "fixtures": fixtures}
    bad = fixtures_problems(doc)
    if bad:
        print(f"REFUSED: built fixtures invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "fixtures": [f["id"] for f in fixtures],
                      "prompt_tokens": {f["id"]: [t["prompt_tokens_frozen"] for t in f["turns"]] for f in fixtures}}))
    return EXIT_PASS


# =============================================================================================================== run
def identity(res: dict) -> dict:
    """The served-response identity (spec): raw reasoning / content digests, completion token count, finish reason."""
    return {"reasoning_sha256": res["raw_sha256"]["reasoning"], "content_sha256": res["raw_sha256"]["content"],
            "completion_tokens": res.get("completion_tokens"), "finish_reason": res.get("finish_reason")}


def route_counts_of(health: dict) -> dict:
    blk = (health or {}).get("tq4_attention") if isinstance(health, dict) else None
    rc = blk.get("route_counts") if isinstance(blk, dict) else None
    if not isinstance(rc, dict) or not all(isinstance(v, int) and not isinstance(v, bool) for v in rc.values()):
        raise Abort(f"worker /health without integer tq4_attention.route_counts: {str(blk)[:200]}")
    return {str(k): int(v) for k, v in rc.items()}


def runtime_report(health: dict) -> dict:
    """The worker's runtime report: the `/health` `tq4_attention` block without its counters (mode, exact_verify_below)."""
    blk = (health or {}).get("tq4_attention") or {}
    return {"mode": blk.get("mode"), "exact_verify_below": blk.get("exact_verify_below"),
            "block": {k: v for k, v in blk.items() if k != "route_counts"}}


def delta(c0: dict, c1: dict) -> dict:
    return {k: c1.get(k, 0) - c0.get(k, 0) for k in sorted(set(c0) | set(c1)) if c1.get(k, 0) != c0.get(k, 0)}


def regressions(c0: dict, c1: dict) -> list:
    return [f"{k} {c0[k]} -> {c1.get(k)}" for k in sorted(c0) if c1.get(k, -1) < c0[k]]


def status_pid(st: dict):
    sub = (st or {}).get("subprocess") if isinstance(st, dict) else None
    return sub.get("pid") if isinstance(sub, dict) else None


def bracket_problems(fx: dict, turn: dict, res: dict, c0: dict, c1: dict, pids: list, worker_pid: int, arm: str) -> list:
    """Every abort rule of the spec's mechanics for one request (any problem: the attempt ends without a verdict). The
    preconditions (clarification 2) are `precondition_problems`: recorded, never an abort."""
    p = []
    bad_pid = [x for x in pids if x != worker_pid]
    if bad_pid:
        p.append(f"worker pid changed {worker_pid} -> {bad_pid}")
    reg = regressions(c0, c1)
    if reg:
        p.append(f"route counter regressed: {reg[:4]}")
    p += [f"malformed response: {x}" for x in s34.answer_problems(res)]
    pt, ct, cached = res.get("prompt_tokens"), res.get("completion_tokens"), res.get("cached_tokens")
    if not isinstance(pt, int) or not isinstance(cached, int):
        p.append(f"usage lacks integer prompt_tokens / cached_tokens ({pt!r} / {cached!r})")
        return p
    place = fx["placement"]
    if place in ("short", "below") and not pt + (ct or 0) + LOOKAHEAD < GATE_T:
        p.append(f"below-T fixture reaches T: {pt} + {ct} + {LOOKAHEAD}")
    if place in ("above", "reuse") and not pt >= GATE_T:
        p.append(f"at-or-above-T fixture has {pt} prompt tokens < T")
    return p


def precondition_problems(fx: dict, turn: dict, res: dict, c0: dict, c1: dict, arm: str) -> list:
    """The spec's preconditions for one request (clarification 2): a failure makes every check consuming the fixture
    INCONCLUSIVE (compare), recorded with the reason; the arm completes. Called after `bracket_problems` found nothing."""
    p = []
    pt, ct, cached = res["prompt_tokens"], res.get("completion_tokens"), res["cached_tokens"]
    d = delta(c0, c1)
    if not sum(d.get(k, 0) for k in VERIFY_ROUTES) > 0:
        p.append(f"no MTP verify route counted (MTP engagement): {d}")
    place, t = fx["placement"], turn["turn"]
    if t == 1 and cached != 0:
        p.append(f"cold request reports cached_tokens {cached}")
    if place == "short" and arm in ("x", "vt") and not d.get("per_query:short", 0) > 0:
        p.append("short fixture did not reach X's short-block branch (per_query:short)")
    if place == "reuse" and t == 2:
        if not cached > GATE_T:
            p.append(f"A4 turn 2 cached_tokens {cached} not > T")
        elif not (pt - cached) + (ct or 0) < A4_SUFFIX_MAX:
            p.append(f"A4 turn 2 uncached suffix {pt - cached} + generation {ct} not far below T")
    return p


class Live:
    """The real router / worker (everything a unit test replaces). `extra_env` (additive, M86 W4 C1): further variables
    set on the launch line after `.env` (the router passes its environment to the worker); empty = the launch as before."""

    extra_env: dict = {}
    # additive (R1 served identity): variables cleared from the inherited environment and unset after `.env` is sourced,
    # and the `uv run` prefix of the launch; the defaults are the launch as before
    unset_after_env: tuple = ("PYTHONPATH",)
    uv_run: str = "uv run"

    def __init__(self, wt: Path, registry: Path, doc: dict, log_path: Path, extra_env: dict | None = None):
        self.wt, self.registry, self.doc, self.log_path = wt, registry, doc, log_path
        if extra_env:
            self.extra_env = dict(extra_env)
        self.worker_port = int(doc.get("mlx_port"))
        self.proc = None
        self.prov = s34._prov()

    def ports_busy(self) -> list:
        busy = []
        if self.prov.router_owner(ROUTER_PORT) is not None:
            busy.append(f":{ROUTER_PORT}")
        if self.prov._port_listener_pids(self.worker_port):
            busy.append(f":{self.worker_port}")
        return busy

    def launch(self) -> dict:
        drop = ("PYTHONPATH", "MLX_SERVE_CONFIG", "MLX_VLM_CACHE_SESSION_MAX") + tuple(self.unset_after_env)
        env = {k: v for k, v in os.environ.items() if k not in drop and k not in s34.apc_vars(os.environ)}
        extra = "".join(f"{k}={shlex.quote(str(v))} " for k, v in sorted(self.extra_env.items()))
        script = (f"set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset {' '.join(self.unset_after_env)}; "
                  f"UV_FROZEN=1 MLX_VLM_CACHE_SESSION_MAX=1 MLX_SERVE_CONFIG={shlex.quote(str(self.registry))} "
                  f"{extra}exec {self.uv_run} mlx-serve start")    # UV_FROZEN=1 == `uv run --frozen`: never re-lock / re-sync the arm
        argv = [str(self.wt / "scripts" / "clean_agent_env.sh"), "zsh", "-c", script]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(argv, cwd=str(self.wt), env=env, stdout=log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        log.close()
        return {"argv": scrub(argv), "pid": self.proc.pid, "log": portable(self.log_path)}

    def router_listening(self, timeout: float) -> bool:
        """A listener on :8000 while the launch lives -- process facts only, no HTTP (M50 comes before any request)."""
        return s34.wait_until(lambda: (self.proc is None or self.proc.poll() is None)
                              and self.prov.router_owner(ROUTER_PORT) is not None, timeout)

    def router_ready(self, timeout: float) -> bool:
        """HTTP readiness; only after M50 and the launch ancestry are verified."""
        return s34.wait_until(lambda: (self.proc is None or self.proc.poll() is None)
                              and s34.http_get_status(ROUTER + "/health", 5) == 200, timeout)

    def m50(self, entry=None) -> dict:
        os.environ["MLX_SERVE_CONFIG"] = str(self.registry)       # bench.paths.registry_path() -> the arm registry
        try:
            blk = (self.prov.assert_served_config_unchanged(entry, ROUTER) if entry else self.prov.assert_served_config(ROUTER))
        except self.prov.ServedConfigError as e:
            raise Abort(f"M50: {e}") from e
        return blk

    def router_owner(self) -> dict:
        return self.prov.router_owner(ROUTER_PORT) or {}

    def descends(self, pid: int) -> bool:
        return self.proc is not None and (pid == self.proc.pid or self.prov._descends_from(pid, {self.proc.pid}))

    def post(self, path: str, body: dict, timeout: float) -> dict:
        resp = s34.post_raw(path, body, {}, timeout)
        try:
            return json.loads(resp.read())
        except (ValueError, OSError) as e:
            raise Transport(f"{path}: malformed response: {type(e).__name__}") from e
        finally:
            resp.close()

    def chat(self, rid: str, headers: dict, body: dict, timeout: float) -> dict:
        return s34.send({"id": rid, "headers": headers, "stream": False}, body, timeout)

    def _get(self, url: str, timeout: float = 30) -> dict:
        import urllib.error
        import urllib.request
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise Transport(f"HTTP {e.code} on {url}") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Transport(f"{type(e).__name__} on {url}: {e}") from e

    def worker_health(self) -> dict:
        return self._get(f"http://127.0.0.1:{self.worker_port}/health")

    def router_status(self) -> dict:
        return self._get(ROUTER + "/v1/status?worker_only=true")

    def worker_facts(self) -> dict:
        try:
            return s34.worker_facts(self.prov, self.doc)
        except (self.prov.ServedConfigError, OSError, ValueError, Refused) as e:
            raise Abort(f"worker facts: {e}") from e

    def worker_port_free(self, timeout: float) -> bool:
        return s34.wait_until(lambda: not self.prov._port_listener_pids(self.worker_port), timeout)

    def launch_pids(self) -> list:
        """This launch's processes: the launched pid, its descendants and its process group (start_new_session)."""
        if self.proc is None:
            return []
        import psutil  # lazy
        pids = {self.proc.pid}
        try:
            pids |= {c.pid for c in psutil.Process(self.proc.pid).children(recursive=True)}
        except psutil.Error:
            pass
        for q in psutil.process_iter():
            try:
                if os.getpgid(q.pid) == self.proc.pid:
                    pids.add(q.pid)
            except (OSError, psutil.Error):
                pass
        return sorted(pids)

    def _alive(self, pids: list) -> list:
        import psutil  # lazy
        if self.proc is not None:
            self.proc.poll()                     # reap our own child
        out = []
        for q in pids:
            try:
                if psutil.Process(q).status() != psutil.STATUS_ZOMBIE:
                    out.append(q)
            except psutil.Error:
                pass
        return out

    def _port_free(self) -> bool:
        try:
            return self.prov.router_owner(ROUTER_PORT) is None
        except self.prov.ServedConfigError:
            return False

    def stop(self) -> dict:
        """Ownership verified: the arm's `stack_stop.sh`, judged by facts (port free, this launch's pids gone), not its rc."""
        pids = self.launch_pids()
        r = subprocess.run([str(self.wt / "scripts" / "stack_stop.sh")], cwd=str(self.wt), capture_output=True, text=True,
                           timeout=600)
        if self.proc is not None:
            try:
                self.proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                pass
        s34.wait_until(lambda: not self._alive(pids) and self._port_free(), 60)
        return {"how": "stack_stop.sh", "rc": r.returncode, "stdout": r.stdout.strip()[-200:], "launch_pids": pids,
                "launch_pids_alive": self._alive(pids), "router_port_free": self._port_free()}

    def stop_launch(self) -> dict:
        """Ownership NOT verified: stop only this launch's processes (TERM, then KILL); never the machine-wide script."""
        import signal
        pids = self.launch_pids()
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for q in self._alive(pids):
                try:
                    os.kill(q, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            if s34.wait_until(lambda: not self._alive(pids), 30):
                break
        return {"how": "launch-only", "launch_pids": pids, "launch_pids_alive": self._alive(pids),
                "router_port_free": self._port_free()}

    def power(self) -> dict:
        return s34.power_state()


def router_problems(owner: dict, wt: Path, descends: bool) -> list:
    """Router facts (M50 complements): our launched process tree, the arm worktree as cwd, the lean environment."""
    p = []
    env = owner.get("env")
    if env is None:
        return ["router environment unreadable"]
    if not descends:
        p.append(f"router pid {owner.get('pid')} is not the process this run launched")
    if os.path.realpath(owner.get("cwd") or "") != os.path.realpath(wt):
        p.append(f"router cwd {portable(owner.get('cwd'))} is not the arm worktree")
    if env.get("MLX_VLM_CACHE_SESSION_MAX") != "1":
        p.append(f"router MLX_VLM_CACHE_SESSION_MAX={env.get('MLX_VLM_CACHE_SESSION_MAX')!r} (lean benchmark router needs 1)")
    p += [f"router environment carries {k} (APC variables must be absent)" for k in s34.apc_vars(env)]
    if "PYTHONPATH" in env:
        p.append("router environment carries PYTHONPATH")
    agent = sorted(k for k in env if k.startswith(("CLAUDE", "ANTHROPIC_")))
    if agent:
        p.append(f"router environment carries {len(agent)} agent-session variable(s) (not launched through clean_agent_env.sh)")
    return p


def worker_problems(w: dict, entry: dict, arm: str, health: dict, st_pid) -> list:
    flag = s34._prov()._flag_value
    argv = w.get("argv") or []
    p = []
    if flag(argv, "--model") != entry.get("hf_path"):
        p.append(f"worker --model {flag(argv, '--model')!r} != registry hf_path {entry.get('hf_path')!r}")
    if (flag(argv, "--draft-kind") or "off") != (entry.get("draft_kind") or "off"):
        p.append(f"worker --draft-kind {flag(argv, '--draft-kind')!r} != registry {entry.get('draft_kind')!r}")
    if flag(argv, "--tq4-attention") != ARM_MODE[arm]:
        p.append(f"worker --tq4-attention {flag(argv, '--tq4-attention')!r} (arm {ARM_LABEL[arm]} ships {ARM_MODE[arm]})")
    want_t = None if ARM_T[arm] is None else str(ARM_T[arm])
    if flag(argv, GATE_FLAG) != want_t:
        p.append(f"worker {GATE_FLAG} {flag(argv, GATE_FLAG)!r} (arm {ARM_LABEL[arm]} ships {want_t!r})")
    env = w.get("env") or {}
    if env.get("MLX_VLM_CACHE_SESSION_MAX") != "1":
        p.append(f"worker MLX_VLM_CACHE_SESSION_MAX={env.get('MLX_VLM_CACHE_SESSION_MAX')!r}")
    p += [f"worker environment carries {k}" for k in s34.apc_vars(env)]
    if st_pid != w.get("pid"):
        p.append(f"router worker status pid {st_pid!r} != the worker listening ({w.get('pid')})")
    rep = runtime_report(health)
    if rep["mode"] != ARM_MODE[arm]:
        p.append(f"worker /health tq4_attention mode {rep['mode']!r} (arm ships {ARM_MODE[arm]})")
    return p


def arm_entry_problems(entry: dict, arm: str) -> list:
    p = []
    if entry.get("tq4_attention") != ARM_MODE[arm]:
        p.append(f"registry V tq4_attention {entry.get('tq4_attention')!r} (arm {ARM_LABEL[arm]} needs {ARM_MODE[arm]})")
    if entry.get(GATE_KEY) != ARM_T[arm]:
        p.append(f"registry V {GATE_KEY} {entry.get(GATE_KEY)!r} (arm {ARM_LABEL[arm]} needs {ARM_T[arm]!r})")
    return p


def run_process(live, k: int, arm: str, fixtures: list, entry: dict, timeout: float, watch, prior_pids: list) -> dict:
    """One independent worker process: load, every fixture once (A4 turns together), unload."""
    live.post("/v1/models/load", {"model": MODEL, "keep_alive": "240m"}, timeout)
    w = live.worker_facts()
    health = live.worker_health()
    st_pid = status_pid(live.router_status())
    bad = worker_problems(w, entry, arm, health, st_pid)
    if w.get("pid") in prior_pids:
        bad.append(f"worker pid {w.get('pid')} is the earlier process's (no fresh worker)")
    if bad:
        raise Abort("; ".join(bad))
    route_counts_of(health)
    rec = {"process": k, "worker": {"pid": w["pid"], "argv": scrub(w.get("argv")), "cwd": portable(w.get("cwd"))},
           "runtime_report": runtime_report(health), "rows": [], "loaded_at": s34.now()}
    say(f"{ARM_LABEL[arm]} process {k}: worker pid {w['pid']} runtime {rec['runtime_report']['block']}")
    for fx in fixtures:
        session = f"m86w4-{arm}-p{k}-{fx['id']}"
        for turn in fx["turns"]:
            h0 = live.worker_health()
            s0 = status_pid(live.router_status())
            c0 = route_counts_of(h0)
            rid = f"{fx['id']}/t{turn['turn']}/p{k}"
            res = live.chat(rid, {SESSION_HEADER: session}, turn["body"], timeout)
            h1 = live.worker_health()
            s1 = status_pid(live.router_status())
            c1 = route_counts_of(h1)
            row = {"fixture": fx["id"], "turn": turn["turn"], "placement": fx["placement"], "session": session,
                   "body_sha256": turn["body_sha256"], "identity": identity(res),
                   "identity_sha256": sha256_bytes(canon(identity(res))), "prompt_tokens": res.get("prompt_tokens"),
                   "cached_tokens": res.get("cached_tokens"), "route_delta": delta(c0, c1), "draft": res.get("draft"),
                   "status_pid": [s0, s1], "wall_s": res.get("wall_s"), "preconditions": []}
            rec["rows"].append(row)
            if watch is not None:
                watch.rows.append(res)
            probs = bracket_problems(fx, turn, res, c0, c1, [s0, s1], w["pid"], arm)
            if probs:
                raise Abort(f"{rid}: " + "; ".join(probs))
            row["preconditions"] = precondition_problems(fx, turn, res, c0, c1, arm)
            if row["preconditions"]:
                say(f"{ARM_LABEL[arm]} {rid}: PRECONDITION (checks consuming {fx['id']} become INCONCLUSIVE): "
                    + "; ".join(row["preconditions"]))
            say(f"{ARM_LABEL[arm]} {rid}: finish {res.get('finish_reason')} tokens {res.get('completion_tokens')} prompt "
                f"{res.get('prompt_tokens')} cached {res.get('cached_tokens')} routes {row['route_delta']} wall {res.get('wall_s')} s")
    live.post("/v1/models/unload", {"model": MODEL}, 120)
    if not live.worker_port_free(180):
        raise Abort(f"worker still listening after unload (process {k})")
    rec["unloaded_at"] = s34.now()
    return rec


def preflight(a) -> dict:
    """Everything checked before a router is launched (refusals, rc 2)."""
    arm = a.arm
    if arm not in ARMS:
        raise Refused(f"--arm {arm!r}")
    out = Path(a.out)
    for p in (out, out.with_name(out.name + ".aborted.json")):
        if p.exists():
            raise Refused(f"{p} exists (an arm record is never overwritten)")
    wt = Path(a.arm_worktree).resolve()
    registry = wt / REGISTRY
    fdoc, fsha = load_fixtures(a.fixtures)
    proof, proof_sha = load_json_sha(a.proof)
    if proof.get("schema") != SCHEMA_PROOF or proof.get("status") != "ok":
        raise Refused(f"{a.proof}: not an ok {SCHEMA_PROOF} proof")
    parm = (proof.get("arms") or {}).get(arm) or {}
    pins = s34.arm_pins(wt)
    if pins["head"] != parm.get("head"):
        raise Refused(f"arm worktree HEAD {pins['head'][:12]} is not the proven {ARM_LABEL[arm]} head {str(parm.get('head'))[:12]}")
    if sha256_file(registry) != parm.get("registry_sha256"):
        raise Refused(f"{REGISTRY} of the arm worktree differs from the proven blob")
    if fdoc.get("base") != proof.get("base"):
        raise Refused(f"fixtures were frozen on {str(fdoc.get('base'))[:12]}, the arms branch from {str(proof.get('base'))[:12]}")
    doc, entry = s34.registry_entry(registry)
    bad = arm_entry_problems(entry, arm)
    if bad:
        raise Refused("; ".join(bad))
    for script in ("clean_agent_env.sh", "stack_stop.sh"):
        if not (wt / "scripts" / script).is_file():
            raise Refused(f"arm worktree lacks scripts/{script}")
    return {"arm": arm, "out": out, "wt": wt, "registry": registry, "fixtures": fdoc, "fixtures_sha256": fsha,
            "proof_sha256": proof_sha, "proof_base": proof.get("base"), "proof_gitlinks": proof.get("gitlinks"),
            "pins": pins, "doc": doc, "entry": entry}


def execute(pre: dict, live, timeout: float, ready_timeout: float) -> tuple[int, dict]:
    """Launch -> M50 -> two processes -> exit M50 -> stop. Returns (rc, record); rc 1 records the abort."""
    arm, wt = pre["arm"], pre["wt"]
    rec = {"schema": SCHEMA_ARM, "model": MODEL, "arm": arm, "label": ARM_LABEL[arm], "worktree": portable(wt),
           "registry": portable(pre["registry"]), "registry_sha256": sha256_file(pre["registry"]), "pins": pre["pins"],
           "base": pre["proof_base"], "gitlinks": pre["proof_gitlinks"], "instrument_defaults": instrument_defaults(),
           "fixtures_sha256": pre["fixtures_sha256"], "proof_sha256": pre["proof_sha256"],
           "instrument_sha256": sha256_file(__file__), "started": s34.now(), "power_start": live.power(),
           "processes": [], "status": "running"}
    watch = s34.Watch(2 * sum(len(f["turns"]) for f in pre["fixtures"]["fixtures"]), f"m86w4/{ARM_LABEL[arm]}")
    launched = owned = False
    rc = EXIT_PASS
    try:
        rec["launch"] = live.launch()
        launched = True
        if not live.router_listening(ready_timeout):        # process facts only: no HTTP before M50 + ancestry
            raise Abort(f"no listener on :{ROUTER_PORT} from this launch within {ready_timeout} s")
        entry_blk = live.m50()
        if entry_blk.get("config_sha256") != rec["registry_sha256"]:
            raise Abort("M50: served config sha256 differs from the arm registry")
        owner = live.router_owner()
        bad = router_problems(owner, wt, live.descends(owner.get("pid")))
        if bad:
            raise Abort("; ".join(bad))
        owned = True
        if not live.router_ready(ready_timeout):
            raise Abort(f"router /health not 200 within {ready_timeout} s")
        rec["router"] = {"entry": scrub(entry_blk), "pid": entry_blk.get("pid"), "config_sha256": entry_blk.get("config_sha256"),
                         "env": {"MLX_VLM_CACHE_SESSION_MAX": (owner.get("env") or {}).get("MLX_VLM_CACHE_SESSION_MAX"),
                                 "apc_vars_present": s34.apc_vars(owner.get("env"))}}
        say(f"{ARM_LABEL[arm]}: router pid {entry_blk.get('pid')} owns :{ROUTER_PORT} on {portable(pre['registry'])}")
        watch.start()
        pids = []
        for k in (1, 2):
            prec = run_process(live, k, arm, pre["fixtures"]["fixtures"], pre["entry"], timeout, watch, pids)
            pids.append(prec["worker"]["pid"])
            rec["processes"].append(prec)
        rec["router"]["exit"] = scrub(live.m50(entry_blk))
        rec["status"] = "complete"
    except (Abort, Transport) as e:
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
        say(f"ABORT {ARM_LABEL[arm]}: {e}")
    except Exception as e:  # noqa: BLE001 — any other fault after launch is an abort, recorded, never a verdict
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    finally:
        watch.stop.set()
        if launched:
            try:      # verified ownership: the arm's stack_stop.sh; otherwise only this launch's processes
                rec["stop"] = live.stop() if owned else live.stop_launch()
            except Exception as e:  # noqa: BLE001
                rec["stop"] = {"error": f"{type(e).__name__}: {e}", "router_port_free": False, "launch_pids_alive": None}
            st = rec["stop"]      # judged by facts (pids gone; :8000 free when it was ours), never by a script's rc
            if st.get("launch_pids_alive") != [] or (owned and not st.get("router_port_free")):
                if rc == EXIT_PASS:
                    rec["status"], rec["abort"] = "aborted", (f"stop did not free :{ROUTER_PORT} / this launch's "
                                                              f"processes: {st}")
                rc = EXIT_ABORT
        rec["power_end"] = live.power()
        rec["finished"] = s34.now()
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
        live = (live_factory or Live)(pre["wt"], pre["registry"], pre["doc"],
                                      pre["wt"] / "logs" / "main_model.log")
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    rc, rec = execute(pre, live, a.timeout, a.ready_timeout)
    out = pre["out"]
    if rc == EXIT_PASS:
        write_new(out, rec)
        say(f"arm {ARM_LABEL[pre['arm']]} recorded -> {out}")
    else:
        write_new(out.with_name(out.name + ".aborted.json"), rec)
        print(f"ABORTED: {rec.get('abort')}", file=sys.stderr)
    return rc


# =========================================================================================================== compare
def record_problems(rec: dict, arm: str, fdoc: dict, fixtures_sha: str, proof: dict, proof_sha: str) -> list:
    p = []
    if rec.get("schema") != SCHEMA_ARM or rec.get("status") != "complete":
        p.append(f"{arm}: schema {rec.get('schema')!r} status {rec.get('status')!r} (need a complete {SCHEMA_ARM})")
        return p
    if rec.get("arm") != arm:
        p.append(f"{arm}: the record is arm {rec.get('arm')!r}")
    if rec.get("fixtures_sha256") != fixtures_sha:
        p.append(f"{arm}: recorded on other fixtures")
    if rec.get("proof_sha256") != proof_sha:
        p.append(f"{arm}: recorded against another proof")
    if (rec.get("pins") or {}).get("head") != ((proof.get("arms") or {}).get(arm) or {}).get("head"):
        p.append(f"{arm}: record head is not the proven head")
    procs = rec.get("processes") or []
    if [x.get("process") for x in procs] != [1, 2]:
        p.append(f"{arm}: processes {[x.get('process') for x in procs]} (need 1, 2)")
        return p
    if procs[0]["worker"]["pid"] == procs[1]["worker"]["pid"]:
        p.append(f"{arm}: both processes ran in worker pid {procs[0]['worker']['pid']}")
    want = [(f, t) for f in FIXTURE_IDS for t in ((1, 2) if f == A4_ID else (1,))]
    for x in procs:
        got = [(r.get("fixture"), r.get("turn")) for r in x.get("rows") or []]
        if got != want:
            p.append(f"{arm} process {x['process']}: rows {got} != {want}")
    if p:
        return p
    frozen = {(f["id"], t["turn"]): (f, t) for f in fdoc["fixtures"] for t in f["turns"]}
    for x in procs:          # every row bound to its frozen body, placement and its own identity digest
        for r in x["rows"]:
            f, t = frozen[(r["fixture"], r["turn"])]
            where = f"{arm} process {x['process']} {r['fixture']} t{r['turn']}"
            if r.get("body_sha256") != t["body_sha256"]:
                p.append(f"{where}: body_sha256 is not the frozen body's")
            if r.get("placement") != f["placement"]:
                p.append(f"{where}: placement {r.get('placement')!r} != frozen {f['placement']!r}")
            ident = r.get("identity")
            if not isinstance(ident, dict) or tuple(sorted(ident)) != IDENTITY_KEYS:
                p.append(f"{where}: identity fields {sorted(ident) if isinstance(ident, dict) else ident!r}")
            elif r.get("identity_sha256") != sha256_bytes(canon(ident)):
                p.append(f"{where}: identity_sha256 does not hash its identity")
            if not isinstance(r.get("preconditions"), list):
                p.append(f"{where}: no preconditions list")
    return p


def precondition_map(rec: dict) -> dict:
    """{fixture: [recorded precondition failures, any process / turn]} (only fixtures with one)."""
    out: dict = {}
    for x in rec["processes"]:
        for r in x["rows"]:
            for why in r["preconditions"]:
                out.setdefault(r["fixture"], []).append(f"process {x['process']} t{r['turn']}: {why}")
    return out


def _gate_counts(d: dict) -> dict:
    return {k: v for k, v in d.items() if k.startswith("gate:") and v}


def _verdict(problems: list, inconclusive: list) -> str:
    return "FAIL" if problems else "INCONCLUSIVE" if inconclusive else "PASS"


def rows_by(rec: dict) -> dict:
    """{process: {(fixture, turn): row}}."""
    return {x["process"]: {(r["fixture"], r["turn"]): r for r in x["rows"]} for x in rec["processes"]}


def fixture_digest(rows: dict, fid: str) -> str:
    turns = (1, 2) if fid == A4_ID else (1,)
    return sha256_bytes(canon([rows[(fid, t)]["identity"] for t in turns]))


def stability(rec: dict) -> dict:
    """Determinism control: {fixture: {"stable", "digest" (process 1), "digests"}}."""
    by = rows_by(rec)
    out = {}
    for fid in FIXTURE_IDS:
        d1, d2 = fixture_digest(by[1], fid), fixture_digest(by[2], fid)
        out[fid] = {"stable": d1 == d2, "digest": d1, "digests": [d1, d2]}
    return out


def identity_check(fids: list, a: dict, b: dict, la: str, lb: str, pa: dict, pb: dict) -> dict:
    per = {}
    for fid in fids:
        pre = [f"{lbl} {why}" for lbl, pm in ((la, pa), (lb, pb)) for why in pm.get(fid, [])]
        if pre:
            per[fid] = {"verdict": "INCONCLUSIVE", "reason": f"precondition failed: {pre}"}
        elif not (a[fid]["stable"] and b[fid]["stable"]):
            unstable = [lbl for lbl, s in ((la, a), (lb, b)) if not s[fid]["stable"]]
            per[fid] = {"verdict": "INCONCLUSIVE", "reason": f"repeat in a second worker process differs on {unstable}"}
        elif a[fid]["digest"] == b[fid]["digest"]:
            per[fid] = {"verdict": "PASS", "digest": a[fid]["digest"]}
        else:
            per[fid] = {"verdict": "FAIL", "digests": {la: a[fid]["digest"], lb: b[fid]["digest"]}}
    vs = [v["verdict"] for v in per.values()]
    overall = "FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS"
    return {"verdict": overall, "pair": [la, lb], "fixtures": per}


A1_BELOW, A1_ABOVE = ("c8k",), ("cT+4k", "c128k")


def a1_check(recs: dict, stab: dict, pre: dict) -> dict:
    """V_T's runtime report and routes, plus the controls ungated (X and V: no T reported, no gate counter anywhere). A V_T
    fixture with a recorded precondition or an unstable repeat contributes INCONCLUSIVE, never PASS."""
    problems, inconclusive = [], []
    for arm in ("x", "v"):
        for x in recs[arm]["processes"]:
            k = x["process"]
            evb = (x.get("runtime_report") or {}).get("exact_verify_below")
            if evb is not None:
                problems.append(f"control {ARM_LABEL[arm]} process {k}: runtime report exact_verify_below {evb!r} (need none)")
            for r in x["rows"]:
                g = _gate_counts(r["route_delta"])
                if g:
                    problems.append(f"control {ARM_LABEL[arm]} process {k} {r['fixture']} t{r['turn']}: gate counters {g}")
    vt, skip = recs["vt"], set()
    for fid in A1_BELOW + A1_ABOVE:
        if fid in pre["vt"]:
            inconclusive.append(f"{fid}: precondition failed: {pre['vt'][fid]}")
        elif not stab["vt"][fid]["stable"]:
            inconclusive.append(f"{fid}: V_T repeat in a second worker process differs")
        else:
            continue
        skip.add(fid)
    for x in vt["processes"]:
        k = x["process"]
        evb = (x.get("runtime_report") or {}).get("exact_verify_below")
        if evb != GATE_T:
            problems.append(f"process {k}: runtime report exact_verify_below {evb!r} != {GATE_T}")
        rows = {(r["fixture"], r["turn"]): r for r in x["rows"]}
        for fid in A1_BELOW:
            if fid in skip:
                continue
            d = rows[(fid, 1)]["route_delta"]
            if not any(d.get(r, 0) > 0 for r in A1_SHORT_ROUTES):
                problems.append(f"process {k} {fid}: no X verify route ({'/'.join(A1_SHORT_ROUTES)}) in {d}")
            if not d.get("gate:exact", 0) > 0:
                problems.append(f"process {k} {fid}: no gate:exact in {d}")
            for bad in ("mma", "gate:v1"):
                if d.get(bad, 0):
                    problems.append(f"process {k} {fid}: {bad} {d[bad]}")
        for fid in A1_ABOVE:
            if fid in skip:
                continue
            d = rows[(fid, 1)]["route_delta"]
            if not d.get("mma", 0) > 0:
                problems.append(f"process {k} {fid}: no mma in {d}")
            if not d.get("gate:v1", 0) > 0:
                problems.append(f"process {k} {fid}: no gate:v1 in {d}")
            for bad in ("d2_verify", "gate:exact"):
                if d.get(bad, 0):
                    problems.append(f"process {k} {fid}: {bad} {d[bad]}")
    return {"verdict": _verdict(problems, inconclusive), "problems": problems, "inconclusive": inconclusive}


def a4_check(vt: dict, stab_vt: dict, pre_vt: dict) -> dict:
    if A4_ID in pre_vt:
        return {"verdict": "INCONCLUSIVE", "problems": [], "inconclusive": [f"precondition failed: {pre_vt[A4_ID]}"]}
    if not stab_vt[A4_ID]["stable"]:
        return {"verdict": "INCONCLUSIVE", "problems": [],
                "inconclusive": ["V_T repeat of the A4 pair in a second worker process differs"]}
    problems = []
    for x in vt["processes"]:
        k = x["process"]
        r = {(q["fixture"], q["turn"]): q for q in x["rows"]}[(A4_ID, 2)]
        d = r["route_delta"]
        if not (isinstance(r.get("cached_tokens"), int) and r["cached_tokens"] > GATE_T):
            problems.append(f"process {k}: turn 2 cached_tokens {r.get('cached_tokens')!r} not > {GATE_T}")
        if not d.get("gate:v1", 0) > 0 or not d.get("mma", 0) > 0:
            problems.append(f"process {k}: turn 2 delta lacks gate:v1 / mma: {d}")
        for bad in ("gate:exact", "d2_verify", "per_query:short"):
            if d.get(bad, 0):
                problems.append(f"process {k}: turn 2 delta holds {bad} {d[bad]}")
    return {"verdict": "FAIL" if problems else "PASS", "problems": problems, "inconclusive": []}


def compare(recs: dict, fdoc: dict, fixtures_sha: str, proof: dict, proof_sha: str) -> dict:
    bad = []
    for arm in ARMS:
        bad += record_problems(recs[arm], arm, fdoc, fixtures_sha, proof, proof_sha)
    if bad:
        raise Refused("; ".join(bad[:8]))
    stab = {arm: stability(recs[arm]) for arm in ARMS}
    pre = {arm: precondition_map(recs[arm]) for arm in ARMS}
    below = [fid for fid, _, place in CONTEXTS if place in ("short", "below")]
    above = [fid for fid, _, place in CONTEXTS if place == "above"] + [A4_ID]
    checks = {"A1": a1_check(recs, stab, pre),
              "determinism": {"verdict": ("PASS" if all(s["stable"] for st in stab.values() for s in st.values())
                                          else "INCONCLUSIVE"),
                              "arms": {ARM_LABEL[a]: {f: s["stable"] for f, s in stab[a].items()} for a in ARMS}},
              "A2": identity_check(below, stab["x"], stab["vt"], "X", "V_T", pre["x"], pre["vt"]),
              "A3": identity_check(above, stab["v"], stab["vt"], "V", "V_T", pre["v"], pre["vt"]),
              "A4": a4_check(recs["vt"], stab["vt"], pre["vt"])}
    vs = [c["verdict"] for c in checks.values()]
    overall = "FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS"
    return {"schema": SCHEMA_VERDICT, "model": MODEL, "at": s34.now(), "level": "served response identity (sha256 of raw "
            "reasoning and content, completion_tokens, finish_reason); token ids are not observed", "gate_t": GATE_T,
            "fixtures_sha256": fixtures_sha, "proof_sha256": proof_sha, "base": proof.get("base"),
            "gitlinks": proof.get("gitlinks"), "instrument_defaults": instrument_defaults(),
            "preconditions": {ARM_LABEL[a]: pre[a] for a in ARMS},
            "runtime_reports": {ARM_LABEL[a]: [x["runtime_report"] for x in recs[a]["processes"]] for a in ARMS},
            "checks": checks, "overall": overall}


def cmd_compare(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        fdoc, fsha = load_fixtures(a.fixtures)
        proof, psha = load_json_sha(a.proof)
        recs = {arm: load_json_sha(getattr(a, arm))[0] for arm in ARMS}
        verdict = compare(recs, fdoc, fsha, proof, psha)
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {type(e).__name__}: {e}" if not isinstance(e, Refused) else f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, verdict)
    print(json.dumps({k: v["verdict"] for k, v in verdict["checks"].items()} | {"overall": verdict["overall"]}))
    return {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE}[verdict["overall"]]


# ============================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m86_w4_served", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--repo", default=str(paths.repo_root()), help="the stack repository (siblings ../mlx-vlm, ../mlx-serve)")
        p.add_argument("--base", default="HEAD")
        p.add_argument("--vlm-sha", default=VLM_SHA)
        p.add_argument("--serve-sha", default=SERVE_SHA)
    p = sub.add_parser("make-arms")
    common(p)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--no-sync", action="store_true", help="skip `uv sync --frozen` in each arm worktree")
    p = sub.add_parser("prove-arms")
    common(p)
    p.add_argument("--arms-dir", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("freeze")
    common(p)
    p.add_argument("--out", required=True)
    p.add_argument("--tokenizer-factory", default=None, help="module:callable returning a tokenizer (test seam)")
    p = sub.add_parser("run")
    p.add_argument("--arm", required=True, choices=ARMS)
    p.add_argument("--arm-worktree", required=True)
    p.add_argument("--fixtures", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=float, default=3600.0,
                   help="per request: a 128K prefill plus 512 tokens at a 1 tok/s floor, with headroom")
    p.add_argument("--ready-timeout", type=float, default=300.0)
    p = sub.add_parser("compare")
    for arm in ARMS:
        p.add_argument(f"--{arm}", required=True)
    p.add_argument("--fixtures", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"make-arms": cmd_make_arms, "prove-arms": cmd_prove_arms, "freeze": cmd_freeze, "run": cmd_run,
            "compare": cmd_compare}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
