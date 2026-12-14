"""M86 W4 C1 -- the crossing leg (spec `s38 m86-w4-c1` v0.4): C1b / C1c served, and the C1 verdict.

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, MTP ON as shipped, T = 65 536. The arms are the accepted served
instrument's (`bench.m86_w4_served make-arms` / `prove-arms`: X `m72_exact`, V `m72_v1`, V_T `m72_v1` +
`tq4_exact_verify_below: 65536`); the arm proof binds every record. C1a (in-process, token ids) lives in
`benchmark/spikes/m86_w4_c1_identity.py`, C1d (teacher-forced drift) in `benchmark/spikes/m86_w4_c1_drift.py`; both read
the ids file frozen here.

Every command runs from the stack checkout that holds this script (the C1 instrument), never from an arm worktree (the arm
worktrees are built from a commit and need not hold it); `--arm-worktree` names the arm served:
  .venv-bench/bin/python benchmark/bench/m86_w4_c1.py <command> ...

  freeze  --out <ids.json> [--repo R] [--base HEAD] [--tokenizer-factory mod:callable]
          72 fresh C89 items (36 multi-needle retrieval + 36 chain-4, `bench.m76_ids.prompt_messages`), task / request seeds
          drawn by `random.Random(8689)` (refused if a task seed is one of `benchmark/results/m76/ids.json`'s A5 items' at
          the base); each prompt placed by a size search so that its templated token count (the model's tokenizer, chat
          template, thinking ON, the deployed template kwargs, counted as `bench.m76_ids.token_count`) lies in
          [T - g - 16, T - g] (retrieval g 64, chain-4 g 128); an item the search cannot place refuses the freeze. Frozen per
          item: rebuild inputs + messages sha256, count, task, seeds, deployed sampling, the A5 resolved budget
          (`bench.m76_ids.item_budget`), its block (3 x 24, tasks interleaved); plus the 4 repeat-control items and the 2 C1c
          items.
  run     --unit b1|b2|b3|r --arm x|v|vt --arm-worktree <dir> --ids <ids.json> --proof <proof.json> --run-dir <dir>
          [--timeout S] [--ready-timeout S]
          ONE lean router launch (the m86_w4_served machinery: clean_agent_env.sh, M50 ownership, stack_stop.sh) serving the
          unit's items in order, each request bracketed by the worker's /health route counters. The schedule
          b1(vt, v, x) -> b2(v, x, vt) -> b3(x, vt, v) -> r is enforced: a unit runs only after every earlier unit of the
          schedule is recorded in the run dir (complete, same bindings, same --limit). The
          block's first arm checks every served `prompt_tokens` against the item's placement window (outside: the item is
          refused, recorded, never graded; the later arms skip it). Unit `r` = the same-arm repeat control: V_T on the 4
          repeat items in a fresh launch. Writes <run-dir>/<unit>-<arm>.json; an aborted attempt goes to
          <unit>-<arm>.aborted-<n>.json and the unit can be rerun (resume per unit; every record in a run dir carries one
          proof sha and one ids sha, never pooled). `--limit N` (smoke): only the unit's first N items, into a run dir of its own
          (compare refuses a limited record).
  compare --ids <ids.json> --proof <proof.json> --run-dir <dir> --out <c1b.json>
          C1b: grading (retrieval all five codes; chain-4 exact), A5 strict at each row's own resolved budget
          (`p426_signals.a5_strict`: DNF fails), coverage (>= 80 % of items `crossed_vt` = exact-route delta > 0 AND `mma`
          delta > 0 on V_T), the decision test `m76_rule.verdict_a5` on ALL items V_T vs V, per-task floors (>= 0.85, strict,
          per arm), the floor branches, the repeat control (its rows under the main rows' preconditions: a failed one
          is INCONCLUSIVE, never a match); descriptive V_T vs X, the crossed subset and
          (acc, acc_strict@budget, conv%, nonconv_kinds) per arm and task.
  c1c     --arm-worktree <vt dir> --ids <ids.json> --proof <proof.json> --out <c1c.json> [--c1b-run-dir <dir>]
          [--timeout S] [--ready-timeout S] [--retention-wait S] [--tokenizer-factory mod:callable]
          C1c on V_T: 2 sessions x 2 turns, strictly sequential, explicit x-session-id; launch with MLX_VLM_LOG_LEVEL=DEBUG
          and a fresh MLX_VLM_LOG_FILE (<out>.worker.log). Turn 1 counts only if its V_T /health delta is crossed_vt; the
          candidates are, per task, the frozen c1c item then the task's other items (seeded order), restricted to the items
          C1b's V_T rows show crossed when --c1b-run-dir is given; a non-crossing turn 1 is replaced by the next candidate
          (at most 3 tried per session, recorded); no crossing session -> not as expected. Turn 2 = turn 1 + the
          history-form echo (content only) + the follow-up, sized with deterministic filler (the model's tokenizer, the
          frozen chat template) so its templated prompt is >= T + 64 + 32; served prompt_tokens < T + 64 -> not as expected.
          Before each next request the run waits (bounded) for the previous turn's INFO retirement line; each turn owns
          the contiguous log window up to its retirement and must hold exactly one retirement line; retention lines
          outside every window are unattributable -> not as expected. Checks per session: the worker's INFO `Prompt-end
          retention: retired at R (boundary B, prompt_end E, canonical C, ...)` and DEBUG `... canonical assistant turn
          prefilled (N tokens); retiring at R.` in turn 1's window (R = B + C, C = N, B <= E, both R equal; no failure /
          drop warning), turn 2 cached_tokens in [R - 16, R], and turn 2's first gated block's route by its implied first
          query length (served prompt_tokens + 1: the pending first token) through the /health route counters (>= T:
          gate:v1 > 0, mma > 0, gate:exact = 0, no d2_verify / per_query:short; below T the mirror).
  verdict --ids <ids.json> --proof <proof.json> --out <verdict.json> [--c1a <check.json>] [--c1b <c1b.json>]
          [--c1c <c1c.json>] [--c1d <c1d.json>]
          The pre-registered C1 verdict from the four parts' records (a missing part = INCONCLUSIVE, evidence incomplete).

Exit codes.
  freeze: 0 written; 2 refused (nothing written).
  run / c1c: 0 recorded; 2 refused before any router was launched (nothing written); 1 ABORTED after launch (transport /
       HTTP error, M50 fault, worker pid change, counter regression, malformed response): the attempt is recorded as aborted,
       never graded; the router is stopped in every case it was launched.
  compare: 0 C1b PASS (decision PASS, V_T floors met, nothing inconclusive); 4 INCONCLUSIVE; 5 quality non-pass (LOSS /
       UNDECIDED or a V_T-only floor miss: to the operator); 2 refused (records not bound to this ids file / proof).
  c1c: 0 as expected; 4 not as expected (recorded); 1 / 2 as for run.
  verdict: 0 PASS; 3 FAIL; 4 INCONCLUSIVE; 5 quality non-pass; 2 refused (a part bound to another ids file / proof / T).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import m76_ids  # noqa: E402
from bench import m86_w4_served as W  # noqa: E402
from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

MODEL = W.MODEL
GATE_T = W.GATE_T
ARMS = W.ARMS
ARM_LABEL = W.ARM_LABEL
SESSION_HEADER = W.SESSION_HEADER
SCHEMA_IDS = "m86-w4-c1-ids/1"
SCHEMA_UNIT = "m86-w4-c1b-unit/1"
SCHEMA_C1B = "m86-w4-c1b-compare/1"
SCHEMA_C1C = "m86-w4-c1c/1"
SCHEMA_VERDICT = "m86-w4-c1-verdict/1"
TASKS = ("retrieval", "reasoning")            # reasoning = chain-4 variable tracking (`bench.reasoning`, chain_len 4)
TASK_LABEL = {"retrieval": "retrieval", "reasoning": "chain-4"}
N_PER_TASK = 36
CHAIN_LEN = 4
GAP = {"retrieval": 64, "reasoning": 128}     # below each task's observed minimum completion, with headroom (spec)
TOL = 16                                      # placement tolerance below T - g
C1_SEED = 8689                                # the C1 draw (task / request seeds); disjoint from A5's 7605 draw, checked
SEED_SPACE = m76_ids.SEED_SPACE
N_BLOCKS, BLOCK_SIZE = 3, 24
ORDER = {"b1": ("vt", "v", "x"), "b2": ("v", "x", "vt"), "b3": ("x", "vt", "v")}
BLOCK_UNITS = tuple(ORDER)
REPEAT_UNIT = "r"
SCHEDULE = tuple((u, arm) for u in BLOCK_UNITS for arm in ORDER[u]) + ((REPEAT_UNIT, "vt"),)   # S8: the C1b run order
N_REPEAT = 4
N_C1C = 2
COVERAGE_MIN = 0.80
FLOOR = 0.85
EXACT_ROUTES = ("d2_verify", "per_query:short")   # X's verify routes (the parent spec / A1); V's is `mma`
V_ROUTE = "mma"
VERIFY_ROUTES = W.VERIFY_ROUTES
A5_IDS = "benchmark/results/m76/ids.json"
SEARCH_STEPS = 24
SEARCH_SCAN = 48
SAMPLING_KEYS = W.SAMPLING_KEYS
C1C_FOLLOWUP = "Thank you. In one short sentence, state your final answer again."
C1C_TOL = 16
C1C_EDGE = 1                                  # implied first query length within +-1 of T: route not decidable served
C1C_T2_ABOVE = 64                             # turn 2's served prompt sits at >= T + 64 (GLM)
C1C_T2_MIN = GATE_T + C1C_T2_ABOVE
C1C_T2_SLACK = 32                             # sizing target above the minimum (frozen-count vs served-count headroom)
C1C_PAD_NOTE = "(The next paragraph is padding text; ignore it.)"
C1C_MAX_TRIES = 3                             # turn-1 candidates tried per session before "no crossing session"
RETENTION_WAIT_S = 300.0
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_QUALITY = 0, 1, 2, 3, 4, 5

CANON_RE = re.compile(r"Prompt-end retention: canonical assistant turn prefilled \((\d+) tokens\); retiring at (\d+)\.")
RETIRED_RE = re.compile(r"Prompt-end retention: retired at (\d+) \(boundary (\d+), prompt_end (\d+), canonical (\d+)")
RETENTION_BAD_RE = re.compile(r"Prompt-end retention: (?:canonical prefill failed|canonical rendering failed|"
                              r"session dropped|dropping session|cannot restore|captured offset)")


def say(msg: str) -> None:
    s34.say(msg)


def write_new(path: Path, doc) -> None:
    W.write_new(Path(path), doc)


def load_json_sha(path) -> tuple[dict, str]:
    return W.load_json_sha(path)


def instrument_defaults() -> dict:
    return W.instrument_defaults()


def bindings(proof: dict, proof_sha: str, ids_sha: str) -> dict:
    """What every C1 record carries: the stack base, the fork pins, T, the arm proof sha and the ids-file sha."""
    return {"base": proof.get("base"), "gitlinks": proof.get("gitlinks"), "gate_t": GATE_T, "proof_sha256": proof_sha,
            "ids_sha256": ids_sha, "instrument_defaults": instrument_defaults()}


# ============================================================================================================ freeze
def window(task: str) -> tuple[int, int]:
    """The placement window [T - g - 16, T - g] of a task."""
    g = GAP[task]
    return GATE_T - g - TOL, GATE_T - g


def placement_problem(item_id: str, task: str, n) -> str | None:
    """None when `n` (a templated / served prompt token count) lies in the task's window, else the reason."""
    lo, hi = window(task)
    if not isinstance(n, int) or isinstance(n, bool):
        return f"{item_id}: prompt token count {n!r} is not an integer"
    if not lo <= n <= hi:
        return f"{item_id}: {n} prompt tokens outside the placement window [{lo}, {hi}] (T {GATE_T} - g {GAP[task]})"
    return None


def template_kwargs(sampling: dict) -> dict:
    """The chat-template kwargs the worker renders the deployed request with (`m76_ids.TEMPLATE_KWARGS`, each when set)."""
    return {k: sampling[k] for k in m76_ids.TEMPLATE_KWARGS if sampling.get(k) is not None}


def template_ids(tok, messages: list, kw: dict) -> list:
    """The templated prompt's token ids (generation prompt, thinking as deployed); the count is `m76_ids.token_count`'s."""
    enc = tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, **kw)
    n = m76_ids.token_count(enc)
    ids = enc
    if not isinstance(enc, (list, tuple)) and hasattr(enc, "keys"):
        ids = enc["input_ids"]
    if hasattr(ids, "tolist"):
        ids = ids.tolist()
    if isinstance(ids, (list, tuple)) and len(ids) == 1 and isinstance(ids[0], (list, tuple)):
        ids = ids[0]
    ids = [int(t) for t in ids]
    if len(ids) != n:
        raise Refused(f"template ids {len(ids)} != token_count {n}")
    return ids


def ids_sha(ids: list) -> str:
    return sha256_bytes(canon(list(ids)))


def calibration(tok, kw: dict) -> float:
    """The runners' chars-per-token calibration (`_CAL_FILLER * 200`, as `m76_ids.offline_counter`), checked 1 ... 10."""
    from bench.run_retrieval import _CAL_FILLER
    cal = _CAL_FILLER * m76_ids.CAL_REPEAT
    n = m76_ids.token_count(tok.apply_chat_template([{"role": "user", "content": cal}], add_generation_prompt=True,
                                                    tokenize=True, **kw))
    return m76_ids.check_calibration(len(cal) / n)


def a5_task_seeds(doc: dict) -> set:
    lc = ((doc or {}).get("axes") or {}).get("longctx") or {}
    seeds = {i.get("task_seed") for i in (lc.get("items") or []) + (lc.get("smoke_items") or [])}
    seeds.discard(None)
    if not seeds:
        raise Refused(f"{A5_IDS}: no A5 task seeds found (axes.longctx.items)")
    return seeds


def draw_items(a5_seeds: set) -> list:
    """The C1 draw: `random.Random(C1_SEED)`, per task 36 items, each a fresh task seed and request seed (unique within the
    draw, as `m76_ids.longctx_draw`); a task seed that is one of A5's refuses the freeze."""
    rng = random.Random(C1_SEED)
    used: set = set()

    def draw():
        while True:
            s = rng.randrange(1, SEED_SPACE)
            if s not in used:
                used.add(s)
                return s
    items = []
    for task in TASKS:
        for k in range(N_PER_TASK):
            items.append({"id": f"c1-{task}-{k:02d}", "task": task, "task_seed": draw(), "request_seed": draw()})
    clash = sorted(i["id"] for i in items if i["task_seed"] in a5_seeds)
    if clash:
        raise Refused(f"task seeds of {clash[:5]} overlap A5's ({A5_IDS}); change C1_SEED")
    return items


def item_messages_at(item: dict, size: int, cpt: float) -> list:
    """The item's messages from the existing builders (`m76_ids.prompt_messages`) at builder size `size`."""
    return m76_ids.prompt_messages(dict(item, rung=size), cpt, CHAIN_LEN)


def expected_at(item: dict, size: int, cpt: float) -> dict:
    if item["task"] == "retrieval":
        from bench.retrieval import build_context
        _ctx, needles = build_context(size, cpt, seed=item["task_seed"])
        return {"needles": needles}
    from bench.reasoning import build_vartrack
    _ctx, answer, _q = build_vartrack(size, cpt, chain_len=CHAIN_LEN, seed=item["task_seed"])
    return {"answer": answer}


def place(item: dict, count, cpt: float) -> tuple[int, int]:
    """(builder size, templated count) with the count inside the task's window: a secant-style search on the builder size
    (one size step ~ one token), then a scan around the last size. Refused when nothing in the search lands in the window."""
    lo, hi = window(item["task"])
    goal = (lo + hi) // 2
    seen: dict = {}

    def c(size):
        if size not in seen:
            seen[size] = count(item_messages_at(item, size, cpt))
        return seen[size]
    size = max(1, hi - TOL // 2)
    for _ in range(SEARCH_STEPS):
        n = c(size)
        if lo <= n <= hi:
            return size, n
        nxt = max(1, size + (goal - n))
        if nxt == size or nxt in seen:
            break
        size = nxt
    for d in range(1, SEARCH_SCAN + 1):
        for s in (size + d, size - d):
            if s >= 1 and lo <= c(s) <= hi:
                return s, c(s)
    raise Refused(f"{item['id']}: the size search could not place the prompt in [{lo}, {hi}] (last {size} -> {c(size)} "
                  f"tokens); refused at freeze, never substituted")


def request_body(messages: list, seed: int, sampling: dict) -> dict:
    """A5's generous fixed budget as deployed: deployed max_tokens / thinking_budget (when set), sampling, thinking ON."""
    body = {"model": MODEL, "messages": messages, "max_tokens": sampling["max_tokens"], "stream": False, "seed": seed,
            **{k: sampling[k] for k in SAMPLING_KEYS}, "enable_thinking": True}
    if sampling.get("thinking_budget") is not None:
        body["thinking_budget"] = sampling["thinking_budget"]
    return body


def assign_blocks(items: list) -> dict:
    """3 blocks of 24: per task a `random.Random(C1_SEED + 1)` shuffle split in thirds; tasks interleaved (round robin)."""
    rng = random.Random(C1_SEED + 1)
    per = {}
    for task in TASKS:
        ids = [i["id"] for i in items if i["task"] == task]
        rng.shuffle(ids)
        third = len(ids) // N_BLOCKS
        per[task] = [ids[k * third:(k + 1) * third] for k in range(N_BLOCKS)]
    blocks = {}
    for k, unit in enumerate(BLOCK_UNITS):
        blocks[unit] = [x for pair in zip(*(per[t][k] for t in TASKS)) for x in pair]
    return blocks


def choose_controls(items: list) -> tuple[list, list]:
    """(repeat-control items: 2 per task, `random.Random(C1_SEED + 2)`; C1c items: 1 per task, `random.Random(C1_SEED + 3)`)."""
    r2, r3 = random.Random(C1_SEED + 2), random.Random(C1_SEED + 3)
    by = {t: sorted(i["id"] for i in items if i["task"] == t) for t in TASKS}
    repeat = sorted(x for t in TASKS for x in r2.sample(by[t], N_REPEAT // len(TASKS)))
    c1c = [r3.choice(by[t]) for t in TASKS]
    return repeat, c1c


def deployed_budget(sampling: dict) -> dict:
    if not isinstance(sampling.get("max_tokens"), int):
        raise Refused(f"deployed max_tokens {sampling.get('max_tokens')!r} (A5's generous fixed budget needs it)")
    return {"max_tokens": sampling["max_tokens"], "thinking_budget": sampling.get("thinking_budget")}


def build_items(tok, sampling: dict, a5_seeds: set) -> tuple[list, dict]:
    kw = template_kwargs(sampling)
    cpt = calibration(tok, kw)
    bud = deployed_budget(sampling)
    items = draw_items(a5_seeds)

    def count(messages):
        return m76_ids.token_count(tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, **kw))
    out, problems = [], []
    for it in items:
        try:
            size, n = place(it, count, cpt)
        except Refused as e:
            problems.append(str(e))
            continue
        msgs = item_messages_at(it, size, cpt)
        ids = template_ids(tok, msgs, kw)
        prob = placement_problem(it["id"], it["task"], len(ids))
        if prob:
            problems.append(prob)
            continue
        seed = m76_ids.row_sampler_seed(it)
        body = request_body(msgs, seed, sampling)
        lo, hi = window(it["task"])
        out.append(dict(it, g=GAP[it["task"]], target=GATE_T - GAP[it["task"]], window=[lo, hi], size=size,
                        prompt_tokens=len(ids), prompt_ids_sha256=ids_sha(ids), messages_sha256=sha256_bytes(canon(msgs)),
                        sampler_seed=seed, seed_fn="bench.m76_ids.row_sampler_seed (rowschema.sample_seed)",
                        expected=expected_at(it, size, cpt),
                        budget=m76_ids.item_budget(len(ids), bud["max_tokens"], bud["thinking_budget"]),
                        body_sha256=sha256_bytes(canon(body))))
    if problems:
        raise Refused(f"{len(problems)} item(s) could not be placed: {problems[:5]}")
    return out, {"chars_per_token": cpt, "template_kwargs": kw, "budget": bud}


def ids_problems(doc: dict, *, rebuild: bool = True) -> list:
    """The ids file is exactly the registered layout; with `rebuild`, every item's messages rebuild to their sha and body."""
    p = []
    if doc.get("schema") != SCHEMA_IDS:
        return [f"schema {doc.get('schema')!r} (need {SCHEMA_IDS})"]
    if doc.get("gate_t") != GATE_T:
        p.append(f"gate_t {doc.get('gate_t')!r} != {GATE_T}")
    items = doc.get("items") or []
    ids = [i.get("id") for i in items]
    want = [f"c1-{t}-{k:02d}" for t in TASKS for k in range(N_PER_TASK)]
    if ids != want:
        return p + [f"items {ids[:3]}... are not the {len(want)} registered ids"]
    blocks = doc.get("blocks") or {}
    if sorted(blocks) != sorted(BLOCK_UNITS) or sorted(x for u in BLOCK_UNITS for x in blocks.get(u, [])) != sorted(want) \
            or any(len(blocks[u]) != BLOCK_SIZE for u in BLOCK_UNITS):
        p.append("blocks are not 3 x 24 covering every item once")
    if doc.get("orders") != {u: list(o) for u, o in ORDER.items()}:
        p.append(f"orders {doc.get('orders')!r} are not the registered rotation")
    if len(doc.get("repeat_items") or []) != N_REPEAT or not set(doc["repeat_items"]) <= set(want):
        p.append("repeat_items are not 4 item ids")
    if len(doc.get("c1c_items") or []) != N_C1C or not set(doc["c1c_items"]) <= set(want):
        p.append("c1c_items are not 2 item ids")
    cpt = (doc.get("calibration") or {}).get("chars_per_token")
    sampling = doc.get("sampling") or {}
    for it in items:
        mine = []
        prob = placement_problem(it["id"], it.get("task"), it.get("prompt_tokens"))
        if prob:
            mine.append(prob)
        if it.get("sampler_seed") != m76_ids.row_sampler_seed(it):
            mine.append(f"{it['id']}: sampler_seed is not row_sampler_seed of its seeds")
        p += mine
        if rebuild and not mine:
            msgs = item_messages_at(it, it["size"], cpt)
            if sha256_bytes(canon(msgs)) != it.get("messages_sha256"):
                p.append(f"{it['id']}: messages do not rebuild to messages_sha256")
            elif sha256_bytes(canon(request_body(msgs, it["sampler_seed"], sampling))) != it.get("body_sha256"):
                p.append(f"{it['id']}: request body does not rebuild to body_sha256")
            if expected_at(it, it["size"], cpt) != it.get("expected"):
                p.append(f"{it['id']}: expected answer does not rebuild")
    return p


def load_ids(path, *, rebuild: bool = True) -> tuple[dict, str]:
    doc, sha = load_json_sha(path)
    bad = ids_problems(doc, rebuild=rebuild)
    if bad:
        raise Refused(f"{path}: ids file invalid: {bad[:5]}")
    return doc, sha


def items_by_id(doc: dict) -> dict:
    return {i["id"]: i for i in doc["items"]}


def item_messages(doc: dict, item: dict) -> list:
    msgs = item_messages_at(item, item["size"], doc["calibration"]["chars_per_token"])
    if sha256_bytes(canon(msgs)) != item["messages_sha256"]:
        raise Refused(f"{item['id']}: messages do not rebuild to the frozen sha")
    return msgs


def item_body(doc: dict, item: dict) -> dict:
    body = request_body(item_messages(doc, item), item["sampler_seed"], doc["sampling"])
    if sha256_bytes(canon(body)) != item["body_sha256"]:
        raise Refused(f"{item['id']}: body does not rebuild to the frozen sha")
    return body


def cmd_freeze(a, tokenizer=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists (an ids file is never overwritten)")
        repo = Path(a.repo).resolve()
        base = W.full_sha(repo, a.base)
        registry_text = W.git(["show", f"{base}:{W.REGISTRY}"], repo)
        reg_tmp = out.with_name(f".{out.name}.{os.getpid()}.{time.time_ns()}.registry.yaml")
        out.parent.mkdir(parents=True, exist_ok=True)
        reg_tmp.write_text(registry_text)
        try:
            sampling = W.deployed_sampling(reg_tmp)
        finally:
            reg_tmp.unlink(missing_ok=True)
        a5_raw = W.git(["show", f"{base}:{A5_IDS}"], repo)
        a5_seeds = a5_task_seeds(json.loads(a5_raw))
        tok = tokenizer if tokenizer is not None else s34.load_tokenizer(W.TOKENIZER, a.tokenizer_factory)
        items, meta = build_items(tok, sampling, a5_seeds)
    except (Refused, OSError, ValueError, LookupError, ImportError, m76_ids.IdsError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as e:  # noqa: BLE001 -- git / tokenizer faults refuse, nothing written
        print(f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    blocks = assign_blocks(items)
    unit_of = {x: u for u, xs in blocks.items() for x in xs}
    for it in items:
        it["block"] = unit_of[it["id"]]
    repeat, c1c = choose_controls(items)
    sampling_rec = {k: sampling.get(k) for k in SAMPLING_KEYS + ("max_tokens", "thinking_budget", "enable_thinking",
                                                                   "reasoning_effort")}
    doc = {"schema": SCHEMA_IDS, "model": MODEL, "created": s34.now(), "base": base, "gate_t": GATE_T,
           "pins": {"base": base}, "instrument_defaults": instrument_defaults(),
           "params": {"tasks": list(TASKS), "per_task": N_PER_TASK, "chain_len": CHAIN_LEN, "gap": GAP, "tolerance": TOL,
                      "seed_base": C1_SEED, "seed_draw": "random.Random(seed_base).randrange(1, 2**31 - 1), unique "
                      "(task seed, request seed per item, tasks in order)", "seed_space": SEED_SPACE,
                      "a5_disjoint": f"task seeds disjoint from {A5_IDS} at the base (items + smoke)",
                      "builders": "bench.m76_ids.prompt_messages(dict(item, rung=size), chars_per_token, chain_len)",
                      "count": "bench.m76_ids.token_count(tok.apply_chat_template(messages, add_generation_prompt=True, "
                               "tokenize=True, **template_kwargs))",
                      "session_header": SESSION_HEADER},
           "a5_ids_sha256": sha256_bytes(a5_raw.encode("utf-8")),
           "sampling": sampling_rec,
           "sampling_source": f"params_for({MODEL!r}, profile='deployed') on {base[:12]}:{W.REGISTRY}",
           "calibration": {"chars_per_token": meta["chars_per_token"], "template_kwargs": meta["template_kwargs"]},
           "budget_inputs": meta["budget"],
           "tokenizer": {"name": W.TOKENIZER, "revision": s34.snapshot_revision(tok)[0],
                         "chat_template_sha256": sha256_bytes(str(getattr(tok, "chat_template", "")).encode("utf-8"))},
           "orders": {u: list(o) for u, o in ORDER.items()}, "blocks": blocks, "repeat_items": repeat, "c1c_items": c1c,
           "items": items}
    bad = ids_problems(doc)
    if bad:
        print(f"REFUSED: built ids invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "items": len(items), "blocks": {u: len(x) for u, x in blocks.items()},
                      "prompt_tokens": {t: [min(i["prompt_tokens"] for i in items if i["task"] == t),
                                            max(i["prompt_tokens"] for i in items if i["task"] == t)] for t in TASKS}}))
    return EXIT_PASS


# =============================================================================================================== run
def exact_delta(d: dict) -> int:
    return sum(int(d.get(r, 0)) for r in EXACT_ROUTES)


def crossed_vt(d: dict) -> bool:
    """A V_T request crossed T: its /health delta holds an exact verify route (d2_verify / per_query:short) AND `mma`."""
    return exact_delta(d) > 0 and int(d.get(V_ROUTE, 0)) > 0


def gate_delta(d: dict) -> dict:
    return {k: v for k, v in d.items() if k.startswith("gate:") and v}


def content_of(res: dict) -> str:
    """The raw content field, recovered from `s34.send`'s text (reasoning SEP content SEP tools) and checked by its sha."""
    text, rc, cc = res.get("text"), res.get("reasoning_chars"), res.get("content_chars")
    if not isinstance(text, str) or not isinstance(rc, int) or not isinstance(cc, int):
        raise W.Abort("response without text / reasoning_chars / content_chars")
    start = rc + len(s34.SEP)
    content = text[start:start + cc]
    if sha256_bytes(content.encode("utf-8")) != (res.get("raw_sha256") or {}).get("content"):
        raise W.Abort("content recovered from the response text does not hash to its raw sha")
    return content


def unit_file(run_dir: Path, unit: str, arm: str) -> Path:
    return Path(run_dir) / f"{unit}-{arm}.json"


def aborted_file(run_dir: Path, unit: str, arm: str) -> Path:
    n = 1
    while (Path(run_dir) / f"{unit}-{arm}.aborted-{n}.json").exists():
        n += 1
    return Path(run_dir) / f"{unit}-{arm}.aborted-{n}.json"


def unit_items(ids_doc: dict, unit: str) -> list:
    return list(ids_doc["repeat_items"]) if unit == REPEAT_UNIT else list(ids_doc["blocks"][unit])


def first_arm(unit: str) -> str | None:
    return ORDER[unit][0] if unit in ORDER else None


def unit_record_problems(rec: dict, unit: str, arm: str, proof: dict, proof_sha: str, ids_sha: str) -> list:
    p = []
    if rec.get("schema") != SCHEMA_UNIT or rec.get("status") != "complete":
        return [f"{unit}-{arm}: schema {rec.get('schema')!r} status {rec.get('status')!r} (need a complete {SCHEMA_UNIT})"]
    if rec.get("unit") != unit or rec.get("arm") != arm:
        p.append(f"{unit}-{arm}: the record is {rec.get('unit')}-{rec.get('arm')}")
    b = rec.get("bindings") or {}
    if b.get("proof_sha256") != proof_sha:
        p.append(f"{unit}-{arm}: recorded against another arm proof (never pooled)")
    if b.get("ids_sha256") != ids_sha:
        p.append(f"{unit}-{arm}: recorded on another ids file")
    if b.get("gate_t") != GATE_T:
        p.append(f"{unit}-{arm}: gate_t {b.get('gate_t')!r}")
    if (rec.get("pins") or {}).get("head") != ((proof.get("arms") or {}).get(arm) or {}).get("head"):
        p.append(f"{unit}-{arm}: record head is not the proven head")
    return p


def run_dir_problems(run_dir: Path, proof_sha: str, ids_sha: str) -> list:
    """Every record already in the run dir (complete or aborted) carries this proof and this ids file: never pooled."""
    p = []
    if not Path(run_dir).is_dir():
        return p
    for f in sorted(Path(run_dir).glob("*.json")):
        try:
            rec = json.loads(f.read_text())
        except (OSError, ValueError):
            p.append(f"{f.name}: unreadable")
            continue
        if rec.get("schema") != SCHEMA_UNIT:
            continue
        b = rec.get("bindings") or {}
        if b.get("proof_sha256") != proof_sha or b.get("ids_sha256") != ids_sha:
            p.append(f"{f.name}: bound to another proof / ids file (a run dir holds one binding)")
    return p


def preflight(a, *, unit: str) -> dict:
    """Everything checked before a router is launched (refusals, rc 2)."""
    arm = a.arm
    if arm not in ARMS:
        raise Refused(f"--arm {arm!r}")
    if unit == REPEAT_UNIT and arm != "vt":
        raise Refused("the repeat control runs on V_T (--arm vt)")
    if unit not in BLOCK_UNITS + (REPEAT_UNIT, "c1c"):
        raise Refused(f"--unit {unit!r}")
    wt = Path(a.arm_worktree).resolve()
    registry = wt / W.REGISTRY
    ids_doc, ids_sha_ = load_ids(a.ids)
    proof, proof_sha = load_json_sha(a.proof)
    if proof.get("schema") != W.SCHEMA_PROOF or proof.get("status") != "ok":
        raise Refused(f"{a.proof}: not an ok {W.SCHEMA_PROOF} proof")
    if proof.get("gate_t") != GATE_T:
        raise Refused(f"proof gate_t {proof.get('gate_t')!r} != {GATE_T}")
    parm = (proof.get("arms") or {}).get(arm) or {}
    pins = s34.arm_pins(wt)
    if pins["head"] != parm.get("head"):
        raise Refused(f"arm worktree HEAD {pins['head'][:12]} is not the proven {ARM_LABEL[arm]} head "
                      f"{str(parm.get('head'))[:12]}")
    if sha256_file(registry) != parm.get("registry_sha256"):
        raise Refused(f"{W.REGISTRY} of the arm worktree differs from the proven blob")
    if ids_doc.get("base") != proof.get("base"):
        raise Refused(f"ids frozen on {str(ids_doc.get('base'))[:12]}, the arms branch from {str(proof.get('base'))[:12]}")
    doc, entry = s34.registry_entry(registry)
    bad = W.arm_entry_problems(entry, arm)
    if bad:
        raise Refused("; ".join(bad))
    for script in ("clean_agent_env.sh", "stack_stop.sh"):
        if not (wt / "scripts" / script).is_file():
            raise Refused(f"arm worktree lacks scripts/{script}")
    return {"arm": arm, "unit": unit, "wt": wt, "registry": registry, "ids": ids_doc, "ids_sha256": ids_sha_,
            "proof": proof, "proof_sha256": proof_sha, "pins": pins, "doc": doc, "entry": entry,
            "bindings": bindings(proof, proof_sha, ids_sha_)}


def preflight_unit(a) -> dict:
    pre = preflight(a, unit=a.unit)
    run_dir = Path(a.run_dir)
    unit, arm = a.unit, a.arm
    bad = run_dir_problems(run_dir, pre["proof_sha256"], pre["ids_sha256"])
    if bad:
        raise Refused("; ".join(bad[:5]))
    out = unit_file(run_dir, unit, arm)
    if out.exists():
        raise Refused(f"{out} exists (a unit is recorded once)")
    pre["out"] = out
    pre["first_rec"] = None
    limit = getattr(a, "limit", None)
    for eu, ea in SCHEDULE[:SCHEDULE.index((unit, arm))]:
        # S8: b1(vt, v, x) -> b2(v, x, vt) -> b3(x, vt, v) -> r: every earlier unit is recorded in this run dir first
        f = unit_file(run_dir, eu, ea)
        if not f.exists():
            raise Refused(f"the C1b schedule runs {' -> '.join(f'{u}-{x}' for u, x in SCHEDULE)}: {f.name} is not "
                          f"recorded yet")
        rec = json.loads(f.read_text())
        bad = unit_record_problems(rec, eu, ea, pre["proof"], pre["proof_sha256"], pre["ids_sha256"])
        if rec.get("limit") != limit:
            bad.append(f"{f.name} was recorded with --limit {rec.get('limit')!r}, this run {limit!r} (one run dir, one limit)")
        if bad:
            raise Refused("; ".join(bad))
    if unit in ORDER:
        order = ORDER[unit]
        for earlier in order[:order.index(arm)]:
            f = unit_file(run_dir, unit, earlier)
            if not f.exists():
                raise Refused(f"block {unit} runs {' -> '.join(ARM_LABEL[x] for x in order)}: {ARM_LABEL[earlier]} "
                              f"({f.name}) is not recorded yet")
            rec = json.loads(f.read_text())
            bad = unit_record_problems(rec, unit, earlier, pre["proof"], pre["proof_sha256"], pre["ids_sha256"])
            if bad:
                raise Refused("; ".join(bad))
            if earlier == order[0]:
                pre["first_rec"] = rec
    return pre


def runtime_problems(arm: str, health: dict) -> list:
    rep = W.runtime_report(health)
    if rep["exact_verify_below"] != W.ARM_T[arm]:
        return [f"worker runtime report exact_verify_below {rep['exact_verify_below']!r} (arm {ARM_LABEL[arm]} ships "
                f"{W.ARM_T[arm]!r})"]
    return []


def bracketed(live, rid: str, session: str, body: dict, timeout: float, worker_pid: int, watch) -> tuple[dict, dict, list]:
    """One request bracketed by the worker's /health and the router's worker status. Any fault aborts (never graded)."""
    h0 = live.worker_health()
    s0 = W.status_pid(live.router_status())
    c0 = W.route_counts_of(h0)
    res = live.chat(rid, {SESSION_HEADER: session}, body, timeout)
    h1 = live.worker_health()
    s1 = W.status_pid(live.router_status())
    c1 = W.route_counts_of(h1)
    if watch is not None:
        watch.rows.append(res)
    p = []
    bad_pid = [x for x in (s0, s1) if x != worker_pid]
    if bad_pid:
        p.append(f"worker pid changed {worker_pid} -> {bad_pid}")
    reg = W.regressions(c0, c1)
    if reg:
        p.append(f"route counter regressed: {reg[:4]}")
    p += [f"malformed response: {x}" for x in s34.answer_problems(res)]
    if not isinstance(res.get("prompt_tokens"), int) or not isinstance(res.get("cached_tokens"), int):
        p.append(f"usage lacks integer prompt_tokens / cached_tokens ({res.get('prompt_tokens')!r} / "
                 f"{res.get('cached_tokens')!r})")
    if p:
        raise W.Abort(f"{rid}: " + "; ".join(p))
    return res, W.delta(c0, c1), [s0, s1]


def base_row(res: dict, d: dict, pids: list, arm: str) -> dict:
    ident = W.identity(res)
    return {"identity": ident, "identity_sha256": sha256_bytes(canon(ident)), "content": content_of(res),
            "prompt_tokens": res.get("prompt_tokens"), "cached_tokens": res.get("cached_tokens"),
            "completion_tokens": res.get("completion_tokens"), "finish_reason": res.get("finish_reason"),
            "route_delta": d, "gate_delta": gate_delta(d), "crossed_vt": crossed_vt(d) if arm == "vt" else None,
            "draft": res.get("draft"), "status_pid": pids, "wall_s": res.get("wall_s")}


def row_preconditions(row: dict) -> list:
    p = []
    if row["cached_tokens"] != 0:
        p.append(f"cold request reports cached_tokens {row['cached_tokens']} (a reused cache)")
    if not sum(row["route_delta"].get(k, 0) for k in VERIFY_ROUTES) > 0:
        p.append(f"no MTP verify route counted (MTP engagement): {row['route_delta']}")
    return p


def block_work(pre: dict, timeout: float, limit: int | None = None):
    """The unit's items in order on one worker: the placement check on the block's first arm, the skip of refused items on
    the later arms, the served prompt compared with the first arm's."""
    unit, arm, ids_doc = pre["unit"], pre["arm"], pre["ids"]
    by = items_by_id(ids_doc)
    first_rows = {r["item"]: r for r in (pre.get("first_rec") or {}).get("rows") or []}
    is_first = unit in ORDER and arm == first_arm(unit)

    def work(live, rec, w, watch):
        rec["limit"] = limit
        for iid in unit_items(ids_doc, unit)[:limit]:
            it = by[iid]
            row = {"item": iid, "task": it["task"], "unit": unit, "arm": arm, "body_sha256": it["body_sha256"],
                   "placement": None, "prompt_vs_first": None, "skipped": None, "preconditions": []}
            fr = first_rows.get(iid)
            if unit in ORDER and not is_first and fr is not None and (fr.get("skipped") or (fr.get("placement") or {})
                                                                       .get("refused")):
                row["skipped"] = f"placement refused on the block's first arm ({ARM_LABEL[first_arm(unit)]})"
                rec["rows"].append(row)
                say(f"{ARM_LABEL[arm]} {unit} {iid}: SKIPPED ({row['skipped']})")
                continue
            body = item_body(ids_doc, it)
            session = f"m86w4c1-{unit}-{arm}-{iid}-{rec['nonce']}"
            row["session"] = session
            rec["rows"].append(row)
            res, d, pids = bracketed(live, f"{iid}/{unit}/{arm}", session, body, timeout, w["pid"], watch)
            row.update(base_row(res, d, pids, arm))
            row["sent"] = {"max_tokens": body["max_tokens"], "thinking_budget": body.get("thinking_budget")}
            if is_first:
                prob = placement_problem(iid, it["task"], row["prompt_tokens"])
                row["placement"] = {"prompt_tokens": row["prompt_tokens"], "window": it["window"],
                                    "frozen": it["prompt_tokens"], "refused": prob}
                if prob:
                    say(f"{ARM_LABEL[arm]} {unit} {iid}: PLACEMENT REFUSED (never graded): {prob}")
            elif fr is not None and fr.get("prompt_tokens") != row["prompt_tokens"]:
                row["prompt_vs_first"] = {"first": fr.get("prompt_tokens"), "this": row["prompt_tokens"]}
                say(f"{ARM_LABEL[arm]} {unit} {iid}: served prompt {row['prompt_tokens']} != the first arm's "
                    f"{fr.get('prompt_tokens')} (the item is refused at compare)")
            row["preconditions"] = row_preconditions(row)
            say(f"{ARM_LABEL[arm]} {unit} {iid}: finish {row['finish_reason']} tokens {row['completion_tokens']} prompt "
                f"{row['prompt_tokens']} cached {row['cached_tokens']} routes {d} crossed_vt {row['crossed_vt']} "
                f"wall {row['wall_s']} s" + (f" PRECONDITION {row['preconditions']}" if row["preconditions"] else ""))
    return work


def serve_unit(pre: dict, live, work, *, timeout: float, ready_timeout: float, total: int, schema: str = SCHEMA_UNIT,
               worker_extra=None) -> tuple[int, dict]:
    """Launch -> M50 + ownership -> load one worker -> `work` -> unload -> exit M50 -> stop (m86_w4_served's machinery and
    its abort / stop rules). Returns (rc, record); rc 1 records the abort."""
    arm, wt = pre["arm"], pre["wt"]
    rec = {"schema": schema, "model": MODEL, "unit": pre["unit"], "arm": arm, "label": ARM_LABEL[arm],
           "worktree": portable(wt), "registry": portable(pre["registry"]), "registry_sha256": sha256_file(pre["registry"]),
           "pins": pre["pins"], "bindings": pre["bindings"], "instrument_sha256": sha256_file(__file__),
           "served_instrument_sha256": sha256_file(W.__file__), "nonce": f"{os.getpid()}-{time.time_ns()}",
           "started": s34.now(), "power_start": live.power(), "rows": [], "status": "running"}
    watch = s34.Watch(total, f"m86w4c1/{pre['unit']}/{ARM_LABEL[arm]}")
    launched = owned = False
    rc = EXIT_PASS
    try:
        rec["launch"] = live.launch()
        launched = True
        if not live.router_listening(ready_timeout):
            raise W.Abort(f"no listener on :{W.ROUTER_PORT} from this launch within {ready_timeout} s")
        entry_blk = live.m50()
        if entry_blk.get("config_sha256") != rec["registry_sha256"]:
            raise W.Abort("M50: served config sha256 differs from the arm registry")
        owner = live.router_owner()
        bad = W.router_problems(owner, wt, live.descends(owner.get("pid")))
        if bad:
            raise W.Abort("; ".join(bad))
        owned = True
        if not live.router_ready(ready_timeout):
            raise W.Abort(f"router /health not 200 within {ready_timeout} s")
        rec["router"] = {"entry": scrub(entry_blk), "pid": entry_blk.get("pid"), "config_sha256": entry_blk.get("config_sha256"),
                         "env": {"MLX_VLM_CACHE_SESSION_MAX": (owner.get("env") or {}).get("MLX_VLM_CACHE_SESSION_MAX"),
                                 "apc_vars_present": s34.apc_vars(owner.get("env"))}}
        watch.start()
        live.post("/v1/models/load", {"model": MODEL, "keep_alive": "240m"}, timeout)
        w = live.worker_facts()
        health = live.worker_health()
        st_pid = W.status_pid(live.router_status())
        bad = W.worker_problems(w, pre["entry"], arm, health, st_pid) + runtime_problems(arm, health)
        if worker_extra is not None:
            bad += worker_extra(w)
        if bad:
            raise W.Abort("; ".join(bad))
        W.route_counts_of(health)
        rec["worker"] = {"pid": w["pid"], "argv": scrub(w.get("argv")), "cwd": portable(w.get("cwd"))}
        rec["runtime_report"] = W.runtime_report(health)
        say(f"{ARM_LABEL[arm]} {pre['unit']}: worker pid {w['pid']} runtime {rec['runtime_report']['block']}")
        work(live, rec, w, watch)
        live.post("/v1/models/unload", {"model": MODEL}, 120)
        if not live.worker_port_free(180):
            raise W.Abort("worker still listening after unload")
        rec["router"]["exit"] = scrub(live.m50(entry_blk))
        rec["status"] = "complete"
    except (W.Abort, Transport, Refused) as e:
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
        say(f"ABORT {ARM_LABEL[arm]} {pre['unit']}: {e}")
    except Exception as e:  # noqa: BLE001 -- any other fault after launch is an abort, recorded, never a verdict
        watch.errors += 1
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    finally:
        watch.stop.set()
        if launched:
            try:
                rec["stop"] = live.stop() if owned else live.stop_launch()
            except Exception as e:  # noqa: BLE001
                rec["stop"] = {"error": f"{type(e).__name__}: {e}", "router_port_free": False, "launch_pids_alive": None}
            st = rec["stop"]
            if st.get("launch_pids_alive") != [] or (owned and not st.get("router_port_free")):
                if rc == EXIT_PASS:
                    rec["status"], rec["abort"] = "aborted", (f"stop did not free :{W.ROUTER_PORT} / this launch's "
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


def make_live(pre: dict, live_factory, extra_env: dict | None = None):
    factory = live_factory or W.Live
    log = pre["wt"] / "logs" / "main_model.log"
    if extra_env:
        return factory(pre["wt"], pre["registry"], pre["doc"], log, extra_env=extra_env)
    return factory(pre["wt"], pre["registry"], pre["doc"], log)


def cmd_run(a, live_factory=None) -> int:
    try:
        pre = preflight_unit(a)
        live = make_live(pre, live_factory)
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    limit = getattr(a, "limit", None)
    rc, rec = serve_unit(pre, live, block_work(pre, a.timeout, limit), timeout=a.timeout, ready_timeout=a.ready_timeout,
                         total=len(unit_items(pre["ids"], pre["unit"])[:limit]))
    if rc == EXIT_PASS:
        write_new(pre["out"], rec)
        say(f"{pre['unit']} {ARM_LABEL[pre['arm']]} recorded -> {pre['out']}")
    else:
        dest = aborted_file(pre["out"].parent, pre["unit"], pre["arm"])
        write_new(dest, rec)
        print(f"ABORTED: {rec.get('abort')} (recorded -> {dest.name}; rerun the unit)", file=sys.stderr)
    return rc


# =========================================================================================================== compare
def grade(item: dict, row: dict) -> dict:
    """One served row graded: `acc` exact (retrieval all five codes / chain-4 exact), `strict` = `p426_signals.a5_strict` at
    the row's OWN resolved budget (its served prompt_tokens through `m76_ids.item_budget`; DNF fails), convergence kinds."""
    from bench import p426_signals
    from bench.convergence import is_converged
    from bench.reasoning import score_vartrack
    from bench.retrieval import hits
    content = row.get("content") or ""
    out = {"task": item["task"]}
    if item["task"] == "retrieval":
        h = hits(content, item["expected"]["needles"])
        out.update(hits=h, acc=int(len(h) == 5 and all(h)))
    else:
        sc = score_vartrack(content, item["expected"]["answer"])
        out.update(score=sc, acc=int(sc == 1.0))
    sent = row.get("sent") or {}
    try:
        bud = m76_ids.item_budget(row.get("prompt_tokens"), sent.get("max_tokens"), sent.get("thinking_budget"))
    except (m76_ids.IdsError, TypeError):
        bud = {"resolved_max_tokens": None, "resolved_thinking_budget": None}
    srow = {"task": item["task"], "hits": out.get("hits"), "score": out.get("score"),
            "completion_tokens": row.get("completion_tokens"), "finish_reason": row.get("finish_reason"),
            "resolved_max_tokens": bud["resolved_max_tokens"], "resolved_thinking_budget": bud["resolved_thinking_budget"]}
    out["strict"] = int(p426_signals.a5_strict(srow))
    ct, cap, rtb = row.get("completion_tokens"), bud["resolved_max_tokens"], bud["resolved_thinking_budget"]
    conv = isinstance(ct, int) and isinstance(cap, int) and ct < cap and is_converged(
        dict(srow, resolved_thinking_budget=rtb)) is True
    out["converged"] = bool(conv)
    kind = None
    if not conv:
        if row.get("finish_reason") == "length" or (isinstance(ct, int) and isinstance(cap, int) and ct >= cap):
            kind = "length"
        elif isinstance(ct, int) and rtb is not None and ct >= rtb:
            kind = "thinking_budget"
        else:
            kind = f"finish:{row.get('finish_reason')}"
    out["nonconv_kind"] = kind
    out["resolved_max_tokens"], out["resolved_thinking_budget"] = cap, rtb
    return out


def summary(graded: list) -> dict:
    """(acc, acc_strict@budget, conv%, nonconv_kinds) over graded rows."""
    n = len(graded)
    if not n:
        return {"n": 0, "acc": None, "acc_strict": None, "conv": None, "nonconv_kinds": {}}
    kinds: dict = {}
    for g in graded:
        if g["nonconv_kind"]:
            kinds[g["nonconv_kind"]] = kinds.get(g["nonconv_kind"], 0) + 1
    return {"n": n, "acc": sum(g["acc"] for g in graded) / n, "acc_strict": sum(g["strict"] for g in graded) / n,
            "conv": sum(g["converged"] for g in graded) / n, "nonconv_kinds": kinds}


def paired_test(test: dict, ref: dict, ids: list) -> dict:
    """`m76_rule.verdict_a5` on the items `ids`, strict at budget: b = #(ref pass, test fail), c = #(test pass, ref fail)
    (the `axis_verdict` mapping: d = test - ref; b = #(d = -1))."""
    from bench import m76_rule
    if not ids:
        return {"verdict": None, "n": 0, "reason": "no items"}
    b = sum(1 for i in ids if ref[i] == 1 and test[i] == 0)
    c = sum(1 for i in ids if test[i] == 1 and ref[i] == 0)
    v = m76_rule.verdict_a5(b, c, len(ids))
    return dict(v.as_dict(), rule="m76_rule.verdict_a5 (exact unconditional loss test, margin 10 pp, one-sided 0.025)")


def load_units(run_dir: Path, ids_doc: dict, proof: dict, proof_sha: str, ids_sha: str) -> tuple[dict, list]:
    """{(unit, arm): record} of the complete records and the list of missing ones; a record bound elsewhere refuses."""
    recs, missing = {}, []
    want = [(u, arm) for u in BLOCK_UNITS for arm in ORDER[u]] + [(REPEAT_UNIT, "vt")]
    bad = run_dir_problems(run_dir, proof_sha, ids_sha)
    if bad:
        raise Refused("; ".join(bad[:5]))
    for unit, arm in want:
        f = unit_file(run_dir, unit, arm)
        if not f.exists():
            missing.append(f.name)
            continue
        rec = json.loads(f.read_text())
        bad = unit_record_problems(rec, unit, arm, proof, proof_sha, ids_sha)
        if bad:
            raise Refused("; ".join(bad))
        got = [r.get("item") for r in rec.get("rows") or []]
        if rec.get("limit") is not None or got != unit_items(ids_doc, unit):
            raise Refused(f"{f.name}: rows {got[:3]}... are not the unit's items in order")
        recs[(unit, arm)] = rec
    return recs, missing


def c1b_compare(ids_doc: dict, ids_sha_: str, proof: dict, proof_sha: str, recs: dict, missing: list) -> dict:
    by = items_by_id(ids_doc)
    inconclusive, qnp, refused = [], [], {}
    if missing:
        inconclusive.append(f"evidence incomplete: unit records missing {missing}")
    rows = {arm: {} for arm in ARMS}
    for unit in BLOCK_UNITS:
        for arm in ORDER[unit]:
            rec = recs.get((unit, arm))
            if rec is None:
                continue
            for r in rec["rows"]:
                rows[arm][r["item"]] = r
    for iid in by:
        reasons = []
        for arm in ARMS:
            r = rows[arm].get(iid)
            if r is None:
                continue
            if r.get("skipped"):
                reasons.append(f"{ARM_LABEL[arm]}: {r['skipped']}")
            elif (r.get("placement") or {}).get("refused"):
                reasons.append(f"{ARM_LABEL[arm]} (first arm): {r['placement']['refused']}")
            elif r.get("prompt_vs_first"):
                reasons.append(f"{ARM_LABEL[arm]}: served prompt {r['prompt_vs_first']} differs from the first arm's")
        if reasons:
            refused[iid] = sorted(set(reasons))
    if refused:
        inconclusive.append(f"placement refusal leaves {len(by) - len(refused)} < {len(by)} items: {sorted(refused)[:8]}")
    complete = [i for i in by if all(i in rows[arm] for arm in ARMS)]
    if len(complete) < len(by) and not missing:
        inconclusive.append(f"evidence incomplete: {len(by) - len(complete)} item(s) without a row on every arm")
    pre = {}
    for arm in ARMS:
        for iid, r in rows[arm].items():
            if r.get("preconditions"):
                pre.setdefault(iid, []).extend(f"{ARM_LABEL[arm]}: {x}" for x in r["preconditions"])
    if pre:
        inconclusive.append(f"evidence incomplete: recorded preconditions on {sorted(pre)[:8]}")
    used = [i for i in complete if i not in refused]
    graded = {arm: {i: grade(by[i], rows[arm][i]) for i in used} for arm in ARMS}
    strict = {arm: {i: graded[arm][i]["strict"] for i in used} for arm in ARMS}
    crossed = [i for i in used if rows["vt"][i].get("crossed_vt") is True]
    coverage = {"crossed": len(crossed), "n": len(used), "share": (len(crossed) / len(used)) if used else None,
                "min": COVERAGE_MIN, "rule": "crossed_vt = V_T delta: exact route (d2_verify / per_query:short) > 0 AND "
                                             "mma > 0"}
    coverage["met"] = coverage["share"] is not None and coverage["share"] >= COVERAGE_MIN
    if not coverage["met"]:
        inconclusive.append(f"coverage {coverage['crossed']} / {coverage['n']} crossed_vt < {COVERAGE_MIN:.0%} "
                            "(placement failed: fix and rerun, never regrade)")
    decision = paired_test(strict["vt"], strict["v"], used)
    floors = {}
    for arm in ARMS:
        for task in TASKS:
            t = [i for i in used if by[i]["task"] == task]
            acc = (sum(strict[arm][i] for i in t) / len(t)) if t else None
            floors.setdefault(arm, {})[task] = {"n": len(t), "acc_strict": acc,
                                                "met": acc is not None and acc >= FLOOR}
    v_miss = [t for t in TASKS if not floors["v"][t]["met"]]
    vt_miss = [t for t in TASKS if not floors["vt"][t]["met"]]
    if v_miss:
        inconclusive.append(f"V floor miss on {v_miss} (the instrument or the placement, not the mixture, is in question)")
    elif vt_miss:
        qnp.append(f"V_T-only floor miss on {vt_miss} (acc_strict < {FLOOR})")
    if decision.get("verdict") in ("LOSS", "UNDECIDED"):
        qnp.append(f"decision test V_T vs V: {decision.get('label')}")
    rep = recs.get((REPEAT_UNIT, "vt"))
    repeat = {"items": list(ids_doc["repeat_items"]), "mismatch": [], "status": "missing" if rep is None else "ok"}
    if rep is not None:
        repeat["preconditions"] = {}
        for r in rep["rows"]:
            # S7: a repeat row gets the main rows' preconditions (cold: cached_tokens 0; MTP engaged), from its recorded
            # facts; a failed precondition makes the control INCONCLUSIVE, never a match
            bad = sorted(set((r.get("preconditions") or []) + (row_preconditions(r) if "route_delta" in r and
                                                                "cached_tokens" in r else ["row without its facts"])))
            if bad:
                repeat["preconditions"][r["item"]] = bad
                continue
            main = rows["vt"].get(r["item"])
            if main is None or main.get("skipped") or r.get("identity_sha256") != main.get("identity_sha256"):
                repeat["mismatch"].append(r["item"])
        if repeat["preconditions"]:
            repeat["status"] = "precondition"
            inconclusive.append(f"same-arm repeat control (V_T): failed precondition(s) on {sorted(repeat['preconditions'])} "
                                f"{list(repeat['preconditions'].values())[:2]} (the control cannot match)")
        if repeat["mismatch"]:
            repeat["status"] = "mismatch"
            inconclusive.append(f"same-arm repeat control (V_T) mismatch on {repeat['mismatch']} (the instrument is unstable)")
    else:
        inconclusive.append("evidence incomplete: the repeat control (r-vt.json) is missing")
    per = {ARM_LABEL[arm]: {"all": summary(list(graded[arm].values())),
                            **{TASK_LABEL[t]: summary([graded[arm][i] for i in used if by[i]["task"] == t]) for t in TASKS},
                            "crossed_vt": summary([graded[arm][i] for i in crossed])} for arm in ARMS}
    descriptive = {"vt_vs_x": paired_test(strict["vt"], strict["x"], used),
                   "crossed_subset_vt_vs_v": paired_test(strict["vt"], strict["v"], crossed),
                   "x_floors": floors["x"], "per_arm": per}
    status = "INCONCLUSIVE" if inconclusive else ("QUALITY_NON_PASS" if qnp else
                                                  ("PASS" if decision.get("verdict") == "PASS" and not vt_miss else
                                                   "QUALITY_NON_PASS"))
    return {"schema": SCHEMA_C1B, "part": "C1b", "model": MODEL, "at": s34.now(), "bindings": bindings(proof, proof_sha, ids_sha_),
            "status": status, "fail": [], "inconclusive": inconclusive, "quality_non_pass": qnp,
            "decision": decision, "decision_pass": decision.get("verdict") == "PASS",
            "floors": {ARM_LABEL[a]: floors[a] for a in ARMS}, "floor_min": FLOOR, "vt_floors_met": not vt_miss,
            "v_floors_met": not v_miss, "coverage": coverage, "refused_items": refused, "preconditions": pre,
            "repeat_control": repeat, "n_items": len(by), "n_used": len(used), "descriptive": descriptive,
            "rows": {ARM_LABEL[a]: {i: {k: graded[a][i][k] for k in ("acc", "strict", "converged", "nonconv_kind")}
                                    | {"crossed_vt": rows[a][i].get("crossed_vt"),
                                       "completion_tokens": rows[a][i].get("completion_tokens"),
                                       "prompt_tokens": rows[a][i].get("prompt_tokens")} for i in used} for a in ARMS}}


STATUS_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "QUALITY_NON_PASS": EXIT_QUALITY}


def cmd_compare(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        ids_doc, isha = load_ids(a.ids)
        proof, psha = load_json_sha(a.proof)
        recs, missing = load_units(Path(a.run_dir), ids_doc, proof, psha, isha)
        res = c1b_compare(ids_doc, isha, proof, psha, recs, missing)
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {e}" if isinstance(e, Refused) else f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, res)
    print(json.dumps({"status": res["status"], "decision": res["decision"].get("label"), "coverage": res["coverage"]["share"],
                      "floors": res["floors"], "inconclusive": res["inconclusive"], "quality_non_pass": res["quality_non_pass"]}))
    return STATUS_RC[res["status"]]


# =============================================================================================================== C1c
def parse_retention(text: str) -> dict:
    """The worker's retention lines in one log window: the DEBUG canonical line(s), the INFO retired line(s), any failure /
    drop warning."""
    canon_l = [(int(m.group(1)), int(m.group(2))) for m in CANON_RE.finditer(text)]
    retired = [tuple(int(m.group(k)) for k in (1, 2, 3, 4)) for m in RETIRED_RE.finditer(text)]
    bad = [m.group(0) for m in RETENTION_BAD_RE.finditer(text)]
    return {"canonical": canon_l, "retired": retired, "bad": bad}


def retained_length(ret: dict, turn1_prompt) -> tuple[int | None, list]:
    """(R, problems): the shipped worker logs `Prompt-end retention: retired at R (boundary B, prompt_end E, canonical C,
    anchor ...)` at INFO on every retention and `... canonical assistant turn prefilled (N tokens); retiring at R.` at DEBUG.
    Both are required, exactly once each (F2): R = B + C, C = N, B <= E (no generated token retained), and the INFO R equals
    the DEBUG R. A missing INFO line leaves the boundary unshown: not as expected."""
    p = []
    if ret["bad"]:
        p.append(f"retention warning(s): {ret['bad'][:3]}")
    if len(ret["canonical"]) != 1:
        p.append(f"{len(ret['canonical'])} 'canonical assistant turn prefilled' line(s) (need exactly one)")
    if len(ret["retired"]) != 1:
        p.append(f"{len(ret['retired'])} INFO 'Prompt-end retention: retired at' line(s) (need exactly one: without it the "
                 "retention boundary is not shown)")
    if len(ret["canonical"]) != 1 or len(ret["retired"]) != 1:
        return None, p
    n, R = ret["canonical"][0]
    r2, boundary, prompt_end, canonical = ret["retired"][0]
    if r2 != R or canonical != n or boundary + canonical != r2:
        p.append(f"retired line (R {r2}, boundary {boundary}, canonical {canonical}) disagrees with the canonical "
                 f"line (N {n}, R {R}) or R != boundary + canonical")
    if boundary > prompt_end:
        p.append(f"boundary {boundary} > prompt_end {prompt_end} (a generated token retained)")
    if isinstance(turn1_prompt, int) and boundary > turn1_prompt:
        p.append(f"boundary {boundary} > turn-1 prompt_tokens {turn1_prompt}")
    return R, p


def turn2_route_problems(first: int, d: dict) -> tuple[str | None, list]:
    """(expected, problems) for turn 2's first gated block from its /health route delta `d` (S1: the route counters, not
    only the gate counters). First query length >= T: the first block -- and, since first query lengths increase per block,
    every block -- is V: gate:v1 > 0, mma > 0, gate:exact = 0 and no exact verify route (d2_verify / per_query:short).
    Below T the mirror for the first block: gate:exact > 0 and an exact verify route > 0 (later blocks may cross T, so
    gate:v1 / mma may follow, but only together). Within +-C1C_EDGE of T: not decidable through the served counters."""
    g = gate_delta(d)
    ge, gv, mma, ex = int(g.get("gate:exact", 0)), int(g.get("gate:v1", 0)), int(d.get(V_ROUTE, 0)), exact_delta(d)
    if abs(first - GATE_T) <= C1C_EDGE:
        return None, [f"turn 2 implied first query length {first} within {C1C_EDGE} of T: the route is not decidable "
                      "through the served counters"]
    if first >= GATE_T:
        if gv > 0 and mma > 0 and ge == 0 and ex == 0:
            return "v1", []
        return "v1", [f"turn 2 first block should be V (first {first} >= T: gate:v1 > 0, mma > 0, gate:exact = 0, no "
                      f"d2_verify / per_query:short): route delta {d}"]
    p = []
    if not (ge > 0 and ex > 0):
        p.append(f"turn 2 first block should be exact (first {first} < T: gate:exact > 0 and d2_verify / per_query:short "
                 f"> 0): route delta {d}")
    if (gv > 0) != (mma > 0):
        p.append(f"turn 2 gate:v1 {gv} and mma {mma} disagree (a V block is counted by both): route delta {d}")
    return "exact", p


def c1c_session_check(t1: dict, t2: dict, log_text: str) -> dict:
    """One C1c session's checks (spec): turn 1 crossed T (S2: its V_T /health delta is `crossed_vt`), retention by the
    worker's record in turn 1's own log window, positive reuse within it, turn 2's served prompt placed at >= T + 64 (the
    case the spec names: a reused below-T prefix continuing above T), and turn 2's first gated block's route through the
    route counters (S1)."""
    problems = []
    if t1.get("crossed_vt") is not True:
        problems.append(f"turn 1 did not cross T (V_T /health delta {t1.get('route_delta')!r} is not crossed_vt): the "
                        "session does not exercise the mixture")
    ret = parse_retention(log_text)
    R, p = retained_length(ret, t1.get("prompt_tokens"))
    problems += p
    cached = t2.get("cached_tokens")
    reuse = None
    if R is not None:
        reuse = {"cached_tokens": cached, "window": [R - C1C_TOL, R], "R": R}
        if not (isinstance(cached, int) and R - C1C_TOL <= cached <= R):
            problems.append(f"turn 2 cached_tokens {cached!r} outside [{R - C1C_TOL}, {R}]")
    pt2 = t2.get("prompt_tokens")
    route = {"implied_first": None, "expected": None, "gate_delta": gate_delta(t2.get("route_delta") or {}),
             "route_delta": t2.get("route_delta")}
    if isinstance(pt2, int):
        if pt2 < C1C_T2_MIN:
            problems.append(f"turn 2 served prompt_tokens {pt2} < T + {C1C_T2_ABOVE} = {C1C_T2_MIN} (the follow-up sizing "
                            "missed the placement)")
        first = pt2 + 1
        route["implied_first"] = first
        route["expected"], p = turn2_route_problems(first, t2.get("route_delta") or {})
        problems += p
    else:
        problems.append("turn 2 without integer prompt_tokens")
    if t1.get("cached_tokens") != 0:
        problems.append(f"turn 1 cold request reports cached_tokens {t1.get('cached_tokens')!r}")
    return {"retention": ret, "retained_length": R, "reuse": reuse, "route": route, "turn1_crossed_vt": t1.get("crossed_vt"),
            "as_expected": not problems, "problems": problems}


C1C_CAN_SHOW = ("Served, C1c shows: turn 1 crossed T (its V_T /health delta), the worker's own retention record for turn 1 "
                "(canonical length N, retired length R = boundary + canonical, boundary <= prompt end), attributed to that "
                "turn by contiguous log windows that close on each turn's retirement line, turn 2's reuse window by "
                "cached_tokens, turn 2 placed at >= T + 64, and turn 2's route through the /health route counters (gate:v1 "
                "and mma, no gate:exact / exact verify route, above T; first query lengths increase per block). It cannot "
                "show the KV content (retention provenance is by length), the numeric traced lengths[0] (implied = served "
                "prompt_tokens + 1, the pending first token), nor per-block routes beyond that equivalence.")


def log_size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def log_window(p: Path, start: int) -> str:
    try:
        with open(p, "rb") as f:
            f.seek(start)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def retirement_seen(text: str) -> bool:
    """A turn's retention finished in `text`: its INFO retired line, or a failure / drop warning."""
    return bool(RETIRED_RE.search(text) or RETENTION_BAD_RE.search(text))


def wait_retirement(log: Path, off: int, wait_s: float) -> bool:
    """S3: retirement can finish after the HTTP response; wait (bounded) for the turn's retention to land in the log from
    `off` before the next request is sent."""
    return s34.wait_until(lambda: retirement_seen(log_window(log, off)), wait_s, step=min(2.0, max(0.05, wait_s / 20)))


def window_text(log: Path, a: int, b: int) -> str:
    return log_window(log, a)[: max(0, b - a)]


def attribution_problems(label: str, text: str) -> list:
    """S3: a turn's log window holds exactly its own retention: one INFO retired line and at most one DEBUG canonical line.
    Turn windows are contiguous and each closes only after its retirement landed, so another turn's line cannot fall into
    it unnoticed."""
    ret = parse_retention(text)
    p = []
    if len(ret["retired"]) != 1:
        p.append(f"{label}: {len(ret['retired'])} INFO retired line(s) in its log window (need exactly one: the retention "
                 "cannot be attributed to exactly this turn)")
    if len(ret["canonical"]) > 1:
        p.append(f"{label}: {len(ret['canonical'])} canonical lines in its log window")
    return p


def stray_problems(label: str, text: str) -> list:
    """S3: retention lines outside every turn window (before the first request, after the last turn) belong to no turn."""
    ret = parse_retention(text)
    n = len(ret["retired"]) + len(ret["canonical"]) + len(ret["bad"])
    return [f"{label}: {n} retention line(s) outside every turn's window (not attributable)"] if n else []


def followup_text(k: int) -> str:
    """Turn 2's user message: the follow-up question, after k deterministic filler units when k > 0."""
    if k <= 0:
        return C1C_FOLLOWUP
    from bench.run_retrieval import _CAL_FILLER
    return f"{C1C_PAD_NOTE}\n{_CAL_FILLER * k}\n\n{C1C_FOLLOWUP}"


def size_turn2(tok, kw: dict, msgs: list, echo: str) -> tuple[list, dict]:
    """GLM: turn 2 = turn 1's messages + the history-form echo (content only) + the follow-up, sized with filler so that its
    templated prompt (the frozen count method) is >= T + 64 + C1C_T2_SLACK: the case the spec names (a reused below-T prefix
    that continues above T), away from the +-1-of-T exclusion. Deterministic: the least filler count k that lands."""
    target = C1C_T2_MIN + C1C_T2_SLACK
    seen: dict = {}

    def build(k):
        return msgs + [{"role": "assistant", "content": echo}, {"role": "user", "content": followup_text(k)}]

    def count(k):
        if k not in seen:
            seen[k] = m76_ids.token_count(tok.apply_chat_template(build(k), add_generation_prompt=True, tokenize=True, **kw))
        return seen[k]
    k = 0
    if count(0) < target:
        per = max(1, count(1) - count(0))
        k = max(1, -(-(target - count(0)) // per))
        for _ in range(SEARCH_STEPS):
            if count(k) >= target:
                break
            k += max(1, -(-(target - count(k)) // per))
        else:
            raise W.Abort(f"turn 2 sizing did not reach {target} templated tokens (last k {k} -> {count(k)})")
        while k > 0 and count(k - 1) >= target:
            k -= 1
    return build(k), {"filler_units": k, "templated_prompt_tokens": count(k), "target": target, "min_served": C1C_T2_MIN}


def c1c_candidates(ids_doc: dict, crossed: set | None) -> list:
    """S2: per session (one per frozen c1c item, i.e. per task) the ordered turn-1 candidates: the frozen c1c item first,
    then the task's other items in a `random.Random(C1_SEED + 4)` order; restricted to the items C1b's V_T rows show
    crossed when a C1b run dir is given. At most C1C_MAX_TRIES are tried per session."""
    rng = random.Random(C1_SEED + 4)
    by = items_by_id(ids_doc)
    out = []
    for first in ids_doc["c1c_items"]:
        task = by[first]["task"]
        rest = sorted(i["id"] for i in ids_doc["items"] if i["task"] == task and i["id"] != first)
        rng.shuffle(rest)
        cand = [first] + rest
        if crossed is not None:
            cand = [x for x in cand if x in crossed]
        out.append({"task": task, "candidates": cand})
    return out


def c1b_crossed_items(run_dir: Path, ids_doc: dict, proof: dict, proof_sha: str, ids_sha_: str) -> tuple[set, list]:
    """S2: the items whose C1b V_T row is crossed_vt (no skip / placement refusal / precondition), from the three complete,
    unlimited V_T block records of a C1b run dir bound to this proof and ids file (anything else refuses)."""
    run_dir = Path(run_dir)
    bad = run_dir_problems(run_dir, proof_sha, ids_sha_)
    if bad:
        raise Refused("; ".join(bad[:5]))
    crossed, used = set(), []
    for unit in BLOCK_UNITS:
        f = unit_file(run_dir, unit, "vt")
        if not f.exists():
            raise Refused(f"--c1b-run-dir {run_dir}: {f.name} is not recorded (C1c picks from C1b's V_T rows)")
        rec = json.loads(f.read_text())
        bad = unit_record_problems(rec, unit, "vt", proof, proof_sha, ids_sha_)
        if rec.get("limit") is not None:
            bad.append(f"{f.name} is a --limit smoke record")
        if bad:
            raise Refused("; ".join(bad))
        used.append(f.name)
        for r in rec.get("rows") or []:
            if r.get("crossed_vt") is True and not r.get("skipped") and not (r.get("placement") or {}).get("refused") \
                    and not r.get("preconditions"):
                crossed.add(r["item"])
    return crossed, used


def c1c_work(pre: dict, timeout: float, log: Path, wait_s: float, tok, crossed: set | None = None):
    ids_doc = pre["ids"]
    by = items_by_id(ids_doc)
    kw = ids_doc["calibration"]["template_kwargs"]

    def turn(live, w, watch, rid, session, body, extra):
        """One request and its log window: [log size before it, log size once its retirement landed (bounded wait))."""
        a = log_size(log)
        res, d, pids = bracketed(live, rid, session, body, timeout, w["pid"], watch)
        landed = wait_retirement(log, a, wait_s)
        b = log_size(log)
        t = dict(base_row(res, d, pids, "vt"), body_sha256=sha256_bytes(canon(body)), seed=body["seed"],
                 log_window=[a, b], retirement_landed=landed, **extra)
        return t, window_text(log, a, b)

    def work(live, rec, w, watch):
        rec["sessions"], rec["attribution_problems"] = [], []
        rec["c1c_selection"] = {"crossed_from_c1b": None if crossed is None else sorted(crossed),
                                "max_tries": C1C_MAX_TRIES}
        off_first = log_size(log)
        last = off_first
        rec["attribution_problems"] += stray_problems("before the first request", window_text(log, 0, off_first))
        for slot, sel in enumerate(c1c_candidates(ids_doc, crossed)):
            srec = {"slot": slot, "task": sel["task"], "item": None, "session": None, "attempts": [], "turns": []}
            rec["sessions"].append(srec)
            problems, t1, text1 = [], None, None
            for iid in sel["candidates"][:C1C_MAX_TRIES]:
                session = f"m86w4c1-c1c-{iid}-{rec['nonce']}"
                t, text = turn(live, w, watch, f"c1c/{iid}/t1", session, item_body(ids_doc, by[iid]),
                               {"turn": 1, "item": iid})
                last = t["log_window"][1]
                srec["attempts"].append({"item": iid, "session": session, "crossed_vt": t["crossed_vt"],
                                         "log_window": t["log_window"], "route_delta": t["route_delta"]})
                problems += attribution_problems(f"{iid} turn 1", text)
                if t["crossed_vt"] is True:
                    t1, text1 = t, text
                    srec.update(item=iid, session=session)
                    break
                say(f"C1c slot {slot}: {iid} turn 1 did not cross T ({t['route_delta']}); next candidate")
            if t1 is None:
                tried = [x["item"] for x in srec["attempts"]]
                problems.append(f"no crossing turn 1 for the {TASK_LABEL[sel['task']]} session within {len(tried)} "
                                f"candidate(s) {tried} ({len(sel['candidates'])} available, at most {C1C_MAX_TRIES} tried)")
                srec["check"] = {"as_expected": False, "problems": problems}
                continue
            srec["turns"].append(t1)
            iid = srec["item"]
            m2, sizing = size_turn2(tok, kw, item_messages(ids_doc, by[iid]), t1["content"])
            b2 = request_body(m2, rowschema.sample_seed(f"c1c:{iid}", 1, C1_SEED), ids_doc["sampling"])
            t2, text2 = turn(live, w, watch, f"c1c/{iid}/t2", srec["session"], b2, {"turn": 2, "sizing": sizing})
            last = t2["log_window"][1]
            srec["turns"].append(t2)
            problems += attribution_problems(f"{iid} turn 2", text2)
            chk = c1c_session_check(t1, t2, text1)
            chk["problems"] = chk["problems"] + problems
            chk["as_expected"] = not chk["problems"]
            srec["check"] = chk
            say(f"C1c {iid}: R {chk['retained_length']} turn-2 cached {t2['cached_tokens']} prompt {t2['prompt_tokens']} "
                f"(templated {sizing['templated_prompt_tokens']}, filler {sizing['filler_units']}) routes "
                f"{t2['route_delta']} as_expected {chk['as_expected']} {chk['problems']}")
        rec["attribution_problems"] += stray_problems("after the last turn", window_text(log, last, log_size(log)))
    return work


def c1c_worker_problems(log: Path):
    def check(w: dict) -> list:
        env = w.get("env") or {}
        p = []
        if (env.get("MLX_VLM_LOG_LEVEL") or "").upper() != "DEBUG":
            p.append(f"worker MLX_VLM_LOG_LEVEL={env.get('MLX_VLM_LOG_LEVEL')!r} (C1c needs DEBUG for the retention line)")
        lf = env.get("MLX_VLM_LOG_FILE")
        got = os.path.realpath(os.path.join(w.get("cwd") or "/", lf)) if lf else None
        if got != os.path.realpath(log):
            p.append(f"worker MLX_VLM_LOG_FILE {portable(lf) if lf else None!r} is not this run's log {portable(log)}")
        return p
    return check


def c1c_outcome(rec: dict) -> dict:
    if rec.get("status") != "complete":
        return {"verdict": "INCOMPLETE", "reasons": [f"C1c run {rec.get('status')}: {rec.get('abort')}"]}
    sessions = rec.get("sessions") or []
    reasons = [f"{s.get('item')}: {x}" for s in sessions for x in (s.get("check") or {}).get("problems", ["no check"])]
    if len(sessions) != N_C1C:
        reasons.append(f"{len(sessions)} session(s), need {N_C1C}")
    reasons += [f"log: {x}" for x in rec.get("attribution_problems") or []]
    return {"verdict": "AS_EXPECTED" if not reasons else "NOT_AS_EXPECTED", "reasons": reasons}


def c1c_tokenizer_problems(tok, ids_doc: dict) -> list:
    want = (ids_doc.get("tokenizer") or {}).get("chat_template_sha256")
    got = sha256_bytes(str(getattr(tok, "chat_template", "")).encode("utf-8"))
    return [] if got == want else [f"tokenizer chat template sha {got[:12]} != the ids file's {str(want)[:12]} (turn 2 "
                                   "sizing needs the frozen template)"]


def cmd_c1c(a, live_factory=None, tokenizer=None) -> int:
    out = Path(a.out)
    try:
        a.arm = "vt"
        pre = preflight(a, unit="c1c")
        crossed = None
        if getattr(a, "c1b_run_dir", None):
            crossed, pre["c1b_records"] = c1b_crossed_items(Path(a.c1b_run_dir), pre["ids"], pre["proof"],
                                                            pre["proof_sha256"], pre["ids_sha256"])
        tok = tokenizer if tokenizer is not None else s34.load_tokenizer(W.TOKENIZER, getattr(a, "tokenizer_factory", None))
        bad = c1c_tokenizer_problems(tok, pre["ids"])
        if bad:
            raise Refused("; ".join(bad))
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists (a C1c record is never overwritten)")
        log = out.with_name(out.name + ".worker.log").resolve()
        if log.exists():
            raise Refused(f"{log} exists (C1c needs a fresh worker log)")
        log.parent.mkdir(parents=True, exist_ok=True)
        live = make_live(pre, live_factory, extra_env={"MLX_VLM_LOG_LEVEL": "DEBUG", "MLX_VLM_LOG_FILE": str(log)})
        busy = live.ports_busy()
        if busy:
            raise Refused(f"ports busy before launch: {busy} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    rc, rec = serve_unit(pre, live, c1c_work(pre, a.timeout, log, getattr(a, "retention_wait", RETENTION_WAIT_S), tok,
                                             crossed),
                         timeout=a.timeout, ready_timeout=a.ready_timeout, total=2 * N_C1C, schema=SCHEMA_C1C,
                         worker_extra=c1c_worker_problems(log))
    rec["part"] = "C1c"
    rec["worker_log"] = portable(log)
    rec["c1b_records"] = pre.get("c1b_records")
    rec["instrument_scope"] = C1C_CAN_SHOW
    rec["outcome"] = c1c_outcome(rec)
    if rc == EXIT_PASS:
        write_new(out, rec)
        print(json.dumps(rec["outcome"]))
        return EXIT_PASS if rec["outcome"]["verdict"] == "AS_EXPECTED" else EXIT_INCONCLUSIVE
    write_new(out.with_name(out.name + ".aborted.json"), rec)
    print(f"ABORTED: {rec.get('abort')}", file=sys.stderr)
    return rc


# =========================================================================================================== verdict
PARTS = ("C1a", "C1b", "C1c", "C1d")


def part_binding_problems(name: str, rec: dict, proof: dict, proof_sha: str, ids_sha_: str) -> list:
    b = rec.get("bindings") or {}
    p = []
    if rec.get("part") != name:
        p.append(f"{name}: the record is part {rec.get('part')!r}")
    if b.get("proof_sha256") != proof_sha:
        p.append(f"{name}: bound to another arm proof")
    if b.get("ids_sha256") != ids_sha_:
        p.append(f"{name}: bound to another ids file")
    if b.get("gate_t") != GATE_T:
        p.append(f"{name}: T {b.get('gate_t')!r} != {GATE_T}")
    if b.get("base") != proof.get("base"):
        p.append(f"{name}: stack base {str(b.get('base'))[:12]} is not the proof's {str(proof.get('base'))[:12]}")
    if b.get("gitlinks") != proof.get("gitlinks"):
        p.append(f"{name}: fork pins differ from the proof's")
    return p


def c1_verdict(parts: dict) -> dict:
    """The pre-registered C1 verdict (spec §Verdict) from the four parts' records (a None part = evidence missing).

    FAIL: C1a (1) / (3) on any item, C1a (2) reproduced on the rerun, C1d below-T bit inequality.
    INCONCLUSIVE: a repeat-control mismatch (C1a / C1b), C1a (2) not reproduced, C1b coverage < 80 % or a placement refusal,
    a V floor miss, C1c not as expected, C1d below-T rows missing after one replacement, any part's evidence incomplete.
    Quality non-pass: C1b LOSS / UNDECIDED or a V_T-only floor miss. PASS: none of the above, C1b's decision PASS and V_T's
    floors met. Every reason is listed; the overall is the first of FAIL, INCONCLUSIVE, QUALITY_NON_PASS, PASS."""
    fail, inc, qnp = [], [], []
    a = parts.get("C1a")
    if a is None:
        inc.append("C1a: record missing (evidence incomplete)")
    else:
        fail += [f"C1a: {x}" for x in a.get("fail") or []]
        inc += [f"C1a: {x}" for x in a.get("inconclusive") or []]
        if a.get("verdict") not in ("PASS", "FAIL", "INCONCLUSIVE"):
            inc.append(f"C1a: verdict {a.get('verdict')!r} (rerun pending or not checked)")
    b = parts.get("C1b")
    if b is None:
        inc.append("C1b: record missing (evidence incomplete)")
    else:
        fail += [f"C1b: {x}" for x in b.get("fail") or []]
        inc += [f"C1b: {x}" for x in b.get("inconclusive") or []]
        qnp += [f"C1b: {x}" for x in b.get("quality_non_pass") or []]
        if not b.get("inconclusive") and not (b.get("decision_pass") and b.get("vt_floors_met")) and not b.get(
                "quality_non_pass"):
            qnp.append(f"C1b: decision {(b.get('decision') or {}).get('verdict')!r}, V_T floors met "
                       f"{b.get('vt_floors_met')!r}")
    c = parts.get("C1c")
    if c is None:
        inc.append("C1c: record missing (evidence incomplete)")
    else:
        out = c.get("outcome") or {}
        if out.get("verdict") != "AS_EXPECTED":
            inc.append(f"C1c: {out.get('verdict')!r} -- the second mixture case gets its own leg (spec amendment): "
                       f"{(out.get('reasons') or [])[:4]}")
    d = parts.get("C1d")
    if d is None:
        inc.append("C1d: record missing (evidence incomplete)")
    else:
        fail += [f"C1d: {x}" for x in d.get("fail") or []]
        inc += [f"C1d: {x}" for x in d.get("inconclusive") or []]
        if d.get("verdict") not in ("PASS", "FAIL", "INCONCLUSIVE"):
            inc.append(f"C1d: verdict {d.get('verdict')!r}")
    overall = "FAIL" if fail else "INCONCLUSIVE" if inc else "QUALITY_NON_PASS" if qnp else "PASS"
    meaning = {"FAIL": "a design defect: back to the fork",
               "INCONCLUSIVE": "no adoption recommendation: rerun the part after the cause is fixed",
               "QUALITY_NON_PASS": "to the operator with the numbers (never a silent pass)",
               "PASS": "C1 passes; the second mixture case is recorded 'not reachable on the shipped path (thinking ON, "
                       "legacy session cache)' and named in M87 stage 3's scope"}[overall]
    return {"overall": overall, "meaning": meaning, "fail": fail, "inconclusive": inc, "quality_non_pass": qnp,
            "descriptive": {"C1b_vt_vs_x": ((b or {}).get("descriptive") or {}).get("vt_vs_x"),
                            "C1b_x_floors": ((b or {}).get("descriptive") or {}).get("x_floors"),
                            "C1b_crossed_subset": ((b or {}).get("descriptive") or {}).get("crossed_subset_vt_vs_v"),
                            "C1d_above_T": (d or {}).get("descriptive")}}


def cmd_verdict(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        _ids, isha = load_ids(a.ids, rebuild=False)
        proof, psha = load_json_sha(a.proof)
        parts, shas, bad = {}, {}, []
        for name in PARTS:
            path = getattr(a, name.lower())
            if not path:
                parts[name] = None
                continue
            rec, sha = load_json_sha(path)
            bad += part_binding_problems(name, rec, proof, psha, isha)
            if name == "C1c":
                rec = dict(rec, outcome=c1c_outcome(rec))
            parts[name], shas[name] = rec, sha
        if bad:
            raise Refused("; ".join(bad[:8]))
    except (Refused, OSError, ValueError, KeyError, TypeError) as e:
        print(f"REFUSED: {e}" if isinstance(e, Refused) else f"REFUSED: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_REFUSED
    v = c1_verdict(parts)
    doc = {"schema": SCHEMA_VERDICT, "model": MODEL, "at": s34.now(), "bindings": bindings(proof, psha, isha),
           "part_sha256": shas, "instrument_sha256": sha256_file(__file__), **v}
    write_new(out, doc)
    print(json.dumps({"overall": v["overall"], "fail": v["fail"], "inconclusive": v["inconclusive"],
                      "quality_non_pass": v["quality_non_pass"]}))
    return STATUS_RC[v["overall"]]


# ============================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m86_w4_c1", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("freeze")
    p.add_argument("--repo", default=str(paths.repo_root()))
    p.add_argument("--base", default="HEAD")
    p.add_argument("--out", required=True)
    p.add_argument("--tokenizer-factory", default=None, help="module:callable returning a tokenizer (test seam)")
    p = sub.add_parser("run")
    p.add_argument("--unit", required=True, choices=BLOCK_UNITS + (REPEAT_UNIT,))
    p.add_argument("--arm", required=True, choices=ARMS)
    p.add_argument("--arm-worktree", required=True)
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--run-dir", required=True)
    p.add_argument("--timeout", type=float, default=7200.0,
                   help="per request: a 64K prefill (<= 600 s) + 102,400 tokens at a 20 tok/s floor, with headroom")
    p.add_argument("--ready-timeout", type=float, default=300.0)
    p.add_argument("--limit", type=int, default=None, help="smoke: the unit's first N items only (never compared)")
    p = sub.add_parser("compare")
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--run-dir", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("c1c")
    p.add_argument("--arm-worktree", required=True)
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=float, default=7200.0)
    p.add_argument("--ready-timeout", type=float, default=300.0)
    p.add_argument("--retention-wait", type=float, default=RETENTION_WAIT_S,
                   help="seconds to wait for each turn's INFO retirement line in the worker log before the next request")
    p.add_argument("--c1b-run-dir", default=None,
                   help="the C1b run dir: turn-1 candidates are the items its V_T rows show crossed_vt")
    p.add_argument("--tokenizer-factory", default=None, help="module:callable returning a tokenizer (test seam)")
    p = sub.add_parser("verdict")
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    for name in PARTS:
        p.add_argument(f"--{name.lower()}", default=None)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "compare": cmd_compare, "c1c": cmd_c1c, "verdict": cmd_verdict}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
