"""M86 W4 C1d -- teacher-forced drift across T (spec `s38 m86-w4-c1` v0.4, §C1d): W2's instrument
(`m86_w2_teacher_forced`, imported, unchanged) with a V_T arm, a block-start partition and raw-logit comparison.

Fixtures (`freeze`, GPU): 4 prompts from W2's corpus construction (fork + stack sources, `Here is some code` wrapper, chat
template, thinking on) placed at T - 256 templated tokens, each with an EOS-respecting X continuation (MTP ON, deployed
sampling, seeded; stopped at the first EOS, inclusive; at most --gen tokens). Rows = all-accepted k-token verify blocks over
the continuation (W2's replay); a row belongs to its block, and the block's start (its first query length
`lengths[0]` = cache length before the block + 1) decides its side of T -- never the row's own t_eff. Each fixture must
supply >= 128 rows below T (mandatory evidence) -- a fixture that cannot is replaced once (seed + 1000), then it is
recorded `below_missing` and C1 is INCONCLUSIVE; >= 400 rows and >= 128 above T are wanted, an above-T shortfall only
shortens the descriptive section (reported).

Run (`run`, GPU): per fixture the arms X, V, V_T, each on ITS OWN served TurboQuant 4 cache from prefill (its own cache
writes), never probed by another arm (the I-series pattern); W2's same-state probe viso (V's hook on an X-written state,
fully rolled back) runs on a FOURTH cache XP of its own (X's hook writes it after each probe), for the above-T context
only -- it never feeds the below-T comparison; arm order alternates per fixture. Per row: the raw logits' sha256 per arm,
bit equality V_T vs X (raw dtype, as returned), V vs X, XP's X vs X (W2's rollback control, reported), KL(V_T||X),
KL(V||X), KL(viso||X) (float32 log-softmax of the raw logits); per block the route counters per arm.

Analysis (`analyze`, pure): all 4 fixtures must be present, each run or recorded `below_missing` after its one
replacement (else INCONCLUSIVE); each fixture's recorded rows are compared with its frozen replay schedule (a row the
schedule holds but the run lacks is missing evidence, INCONCLUSIVE -- never an above-T shortfall); below T, V_T's raw logits must equal X's bit for bit on every row (any difference -> FAIL);
above T, the per-row paired difference KL(V_T||X) - KL(V||X), its mean per prompt with a block-cluster bootstrap CI and
pooled with a two-stage (prompt, then block) cluster bootstrap CI, reported with KL(V||X) and KL(viso||X): descriptive, no
gate. Controls (instrument validity, INCONCLUSIVE when broken): prefill identical across the TQ4 arms, V_T's per-block
routes as the gate implies (below: gate:exact, no mma; above: gate:v1 + mma, no d2_verify), and the known negative --
V's raw logits differ from X's on some below-T row (else the bit comparison could not see a difference).

  From the stack checkout that holds this script (the C1 instrument; never an arm worktree):
  PYTHONPATH=<W4 fork> .venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py freeze --ids <ids.json>
      --proof <proof.json> --out <fixtures.json> [--n 4] [--gen 1024] [--seed 8692]
  PYTHONPATH=<W4 fork> .venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py run --ids <ids.json>
      --proof <proof.json> --fixtures <fixtures.json> --out <run.json>
  .venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py analyze --ids <ids.json> --proof <proof.json>
      --fixtures <fixtures.json> --run <run.json> --out <c1d.json>

Exit codes. freeze / run: 0 written; 1 aborted mid-run (partial record -> <out>.aborted.json); 2 refused (out exists,
bindings, the fork is not the proof's mlx-vlm pin). analyze: 0 PASS; 3 FAIL (below-T bit inequality); 4 INCONCLUSIVE
(fewer than 4 fixtures, below-T rows missing after one replacement, rows missing against the replay schedule, a control
broken, evidence incomplete); 2 refused (bindings, a fixture without its frozen prompt / continuation, a run record not of
schema /2 or not made with the unprobed X cache).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m86_w2_teacher_forced as w2  # noqa: E402

from bench import m86_w4_c1 as C1  # noqa: E402
from bench.s34_carry_over import Refused, sha256_file  # noqa: E402

GATE_T = C1.GATE_T
SCHEMA_FIXTURES = "m86-w4-c1d-fixtures/1"
SCHEMA_RUN = "m86-w4-c1d-run/2"            # /2: X never probed; the viso probe on its own cache XP (S5)
PROBE_CACHE = "separate: viso = V on XP (an X-written cache of its own), X / V / V_T never probed"
SCHEMA_ANALYSIS = "m86-w4-c1d/1"
OFFSET = 256                    # fixtures at T - 256
MIN_SIDE = 128                  # rows needed on each side of T (below: mandatory)
MIN_ROWS = 400
N_FIXTURES = 4
SEED = 8692
REPLACEMENT_SEED_STEP = 1000
GEN = 1024
K = 3
BOOT_ITERS = 2000
BOOT_SEED = 426
ARMS = ("X", "V", "VT")
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE = 0, 1, 2, 3, 4


# ============================================================================================================== pure
def block_firsts(prompt_tokens: int, n_rows: int, k: int = K) -> list:
    """First query length of each all-accepted block of the replay: block b starts at index P - 1 + b*k (the cache holds that
    many tokens), so lengths[0] = P + b*k."""
    return [prompt_tokens + b * k for b in range(n_rows // k)]


def side_counts(prompt_tokens: int, n_cont: int, k: int = K, T: int = GATE_T) -> dict:
    """Rows below / at-or-above T by block start, for a continuation of n_cont tokens."""
    firsts = block_firsts(prompt_tokens, (n_cont // k) * k, k)
    below = sum(k for f in firsts if f < T)
    return {"rows": len(firsts) * k, "below": below, "above": len(firsts) * k - below, "blocks": len(firsts)}


def fixture_status(counts: dict) -> str:
    if counts["below"] < MIN_SIDE:
        return "below_short"
    if counts["above"] < MIN_SIDE or counts["rows"] < MIN_ROWS:
        return "above_short"
    return "ok"


def partition(rows: list, T: int = GATE_T) -> tuple[list, list]:
    """(below, above): each row by its block's first query length (`first`), never its own t_eff."""
    below = [r for r in rows if r["first"] < T]
    above = [r for r in rows if r["first"] >= T]
    return below, above


def raw_equal(a, b) -> bool:
    """Bit-for-bit equality of two raw logit rows (numpy-like arrays: dtype, shape and bytes; or bytes)."""
    if isinstance(a, (bytes, bytearray)) or isinstance(b, (bytes, bytearray)):
        return bytes(a) == bytes(b)
    return str(a.dtype) == str(b.dtype) and tuple(a.shape) == tuple(b.shape) and a.tobytes() == b.tobytes()


def row_sha(a) -> str:
    return hashlib.sha256((str(a.dtype) + str(tuple(a.shape))).encode() + a.tobytes()).hexdigest()


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def cluster_bootstrap(clusters: list, iters: int = BOOT_ITERS, seed: int = BOOT_SEED) -> dict:
    """Row-weighted mean over clusters (lists of values) and a percentile 95 % CI resampling clusters with replacement."""
    clusters = [c for c in clusters if c]
    if not clusters:
        return {"mean": None, "ci95": None, "clusters": 0, "rows": 0}
    rng = random.Random(seed)
    n = len(clusters)
    stats = []
    for _ in range(iters):
        pick = [clusters[rng.randrange(n)] for _ in range(n)]
        stats.append(sum(sum(c) for c in pick) / sum(len(c) for c in pick))
    stats.sort()
    lo, hi = stats[int(0.025 * (iters - 1))], stats[int(0.975 * (iters - 1))]
    return {"mean": sum(sum(c) for c in clusters) / sum(len(c) for c in clusters), "ci95": [lo, hi], "clusters": n,
            "rows": sum(len(c) for c in clusters)}


def two_stage_bootstrap(prompts: list, iters: int = BOOT_ITERS, seed: int = BOOT_SEED) -> dict:
    """Pooled row-weighted mean; CI by resampling prompts, then blocks within each resampled prompt."""
    prompts = [[c for c in p if c] for p in prompts]
    prompts = [p for p in prompts if p]
    if not prompts:
        return {"mean": None, "ci95": None, "prompts": 0}
    rng = random.Random(seed)
    stats = []
    for _ in range(iters):
        tot = cnt = 0
        for _ in range(len(prompts)):
            p = prompts[rng.randrange(len(prompts))]
            for _ in range(len(p)):
                c = p[rng.randrange(len(p))]
                tot += sum(c)
                cnt += len(c)
        stats.append(tot / cnt)
    stats.sort()
    allv = [v for p in prompts for c in p for v in c]
    return {"mean": sum(allv) / len(allv), "ci95": [stats[int(0.025 * (iters - 1))], stats[int(0.975 * (iters - 1))]],
            "prompts": len(prompts)}


def by_block(rows: list) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(r["block"], []).append(r)
    return out


def route_problems(fx: dict, T: int = GATE_T) -> list:
    """V_T's routes per block as the gate implies (control)."""
    p = []
    for b in fx.get("block_routes") or []:
        d = (b.get("routes") or {}).get("VT") or {}
        if b["first"] < T:
            if not d.get("gate:exact", 0) > 0 or d.get("mma", 0) or d.get("gate:v1", 0):
                p.append(f"block first {b['first']} (< T): V_T routes {d}")
        else:
            if not d.get("gate:v1", 0) > 0 or not d.get("mma", 0) > 0 or d.get("d2_verify", 0) or d.get("gate:exact", 0):
                p.append(f"block first {b['first']} (>= T): V_T routes {d}")
    return p


def replay_schedule(fx: dict, k: int = K):
    """The frozen fixture's replay schedule: {(block, slot): (first, t_eff)} for every all-accepted k-token block over its
    continuation (block b starts at index P - 1 + b*k; first = P + b*k; t_eff = first + slot), exactly as `run_fixture`
    replays it. None when the fixture does not hold its frozen prompt ids / continuation (`fixtures_problems` refuses such
    a fixtures file at the CLI)."""
    pids, cont = fx.get("prompt_ids"), fx.get("continuation")
    if not isinstance(pids, list) or not isinstance(cont, list):
        return None
    P = len(pids)
    return {(b, j): (P + b * k, P + b * k + j) for b in range(len(cont) // k) for j in range(k)}


def schedule_problems(fid: str, sched: dict, r: dict, P: int | None) -> list:
    """S6: the run's rows against the frozen replay schedule. A row the schedule holds but the run lacks is missing evidence
    (never an above-T shortfall); a row the schedule does not hold, or one at another position, is an instrument fault."""
    p = []
    if P is not None and r.get("prompt_tokens") != P:
        p.append(f"{fid}: run prompt_tokens {r.get('prompt_tokens')!r} != the frozen prompt's {P}")
    got = {}
    for x in r.get("rows") or []:
        key = (x.get("block"), x.get("slot"))
        if key in got:
            p.append(f"{fid}: row block {key[0]} slot {key[1]} recorded twice")
        got[key] = (x.get("first"), x.get("t_eff"))
    missing = sorted(set(sched) - set(got))
    extra = sorted(set(got) - set(sched))
    moved = sorted(key for key in set(sched) & set(got) if got[key] != sched[key])
    if missing:
        p.append(f"{fid}: {len(missing)} row(s) of the frozen replay schedule missing from the run (first block/slot "
                 f"{missing[0]}): missing evidence, not an above-T shortfall")
    if extra:
        p.append(f"{fid}: {len(extra)} row(s) outside the frozen replay schedule (first {extra[0]})")
    if moved:
        p.append(f"{fid}: {len(moved)} row(s) at another first / t_eff than the schedule's (first {moved[0]})")
    want_blocks = sorted({b for b, _ in sched})
    have_blocks = sorted({b.get("block") for b in r.get("block_routes") or []})
    if have_blocks != want_blocks:
        p.append(f"{fid}: route records for {len(have_blocks)} block(s), the schedule has {len(want_blocks)}")
    return p


def analyze(fixtures_doc: dict, run_doc: dict, T: int = GATE_T) -> dict:
    """The C1d outcome (pure): FAIL on any below-T bit inequality V_T vs X; INCONCLUSIVE unless all 4 fixtures are present
    (each run, or recorded below-T missing after its one replacement), on missing below-T rows, rows missing against the
    frozen replay schedule, a broken control or incomplete evidence; else PASS. Above T descriptive."""
    fail, inc, per, shortfalls = [], [], {}, []
    runs = {r["fixture"]: r for r in run_doc.get("fixtures") or []}
    if run_doc.get("status") != "complete":
        inc.append(f"evidence incomplete: run {run_doc.get('status')!r}")
    fixtures = fixtures_doc.get("fixtures") or []
    fids = [fx.get("fixture") for fx in fixtures]
    if len(fids) != N_FIXTURES or len(set(fids)) != len(fids):
        inc.append(f"evidence incomplete: {len(set(fids))} distinct fixture(s) {fids[:6]}, the spec has {N_FIXTURES} (each run, "
                   "or below-T missing after its one replacement)")
    unknown = sorted(set(runs) - set(fids))
    if unknown:
        inc.append(f"run holds fixture(s) {unknown[:4]} the fixtures file does not")
    prompts_clusters = []
    for fx in fixtures:
        fid = fx["fixture"]
        if fx.get("status") == "below_missing":
            inc.append(f"{fid}: below-T rows missing after " + ("one replacement" if fx.get("replaced") else
                       "NO replacement (the fixture must be replaced once first)") + f" ({fx.get('counts')})")
            continue
        r = runs.get(fid)
        if r is None:
            inc.append(f"evidence incomplete: {fid} not run")
            continue
        rows = r.get("rows") or []
        sched = replay_schedule(fx)
        if sched is not None:
            sp = schedule_problems(fid, sched, r, len(fx["prompt_ids"]))
            if sp:
                inc.append(f"evidence incomplete: {sp[0]}" + (f" (+{len(sp) - 1} more)" if len(sp) > 1 else ""))
        below, above = partition(rows, T)
        unequal = [x["t_eff"] for x in below if not x.get("eq_vt_x")]
        if len(below) < MIN_SIDE:
            inc.append(f"{fid}: {len(below)} below-T rows recorded < {MIN_SIDE}")
        if unequal:
            fail.append(f"{fid}: V_T raw logits differ from X's on {len(unequal)} below-T row(s) (first t_eff {unequal[0]})")
        if below and all(x.get("eq_v_x") for x in below):
            inc.append(f"{fid}: known negative failed (V == X bitwise on every below-T row: the comparison cannot see a "
                       "difference)")
        if not r.get("prefill_identical"):
            inc.append(f"{fid}: prefill outputs differ across the TQ4 arms")
        rp = route_problems(r, T)
        if rp:
            inc.append(f"{fid}: V_T routes off the gate on {len(rp)} block(s): {rp[:2]}")
        if len(above) < MIN_SIDE or len(rows) < MIN_ROWS:
            shortfalls.append(f"{fid}: {len(rows)} rows, {len(above)} above T (descriptive section shortened)")
        clusters = [[x["kl_vt_x"] - x["kl_v_x"] for x in blk] for blk in by_block(above).values()]
        prompts_clusters.append(clusters)
        per[fid] = {"rows": len(rows), "schedule_rows": None if sched is None else len(sched),
                    "below": len(below), "above": len(above), "below_unequal": len(unequal),
                    # S5 context: viso is V on the separate probed X-written cache XP; XP's own X logits equal the
                    # unprobed X's when the probe rollback is exact (W2's X == X2 control, reported, never gating)
                    "xp_eq_x_rows": sum(1 for x in rows if x.get("eq_xp_x")),
                    "xp_recorded_rows": sum(1 for x in rows if "eq_xp_x" in x),
                    "below_v_eq_x": sum(1 for x in below if x.get("eq_v_x")),
                    "straddling_blocks": [b for b, blk in by_block(rows).items() if blk[0]["first"] < T <= blk[-1]["t_eff"]],
                    "above_diff": cluster_bootstrap(clusters),
                    "kl_v_x_above": _mean([x["kl_v_x"] for x in above]),
                    "kl_vt_x_above": _mean([x["kl_vt_x"] for x in above]),
                    "kl_viso_x_above": _mean([x["kl_viso_x"] for x in above if x.get("kl_viso_x") is not None]),
                    "kl_v_x_below": _mean([x["kl_v_x"] for x in below])}
    verdict = "FAIL" if fail else "INCONCLUSIVE" if inc else "PASS"
    return {"verdict": verdict, "fail": fail, "inconclusive": inc, "per_fixture": per,
            "descriptive": {"pooled_above_diff_kl_vt_x_minus_kl_v_x": two_stage_bootstrap(prompts_clusters),
                            "shortfalls": shortfalls,
                            "note": "above T descriptive only: no gate (spec); KL(V||X) is on V's own trajectory, "
                                    "KL(viso||X) is W2's same-state quantity, measured on a separate probed X-written "
                                    "cache (XP) that never feeds the below-T comparison"}}


# ============================================================================================================ GPU
def fixture_prompt(tok, ids_all: list, seed: int, T: int = GATE_T) -> tuple[list, list, int]:
    """W2's construction (a seeded corpus slice in the `Here is some code` wrapper), sized so the templated prompt is
    ~T - 256 tokens (one correction step on the slice length). Returns (messages, prompt ids, offset)."""
    target = T - OFFSET
    rng = random.Random(f"{seed}-{target}")
    L = target - 64
    off = rng.randint(0, len(ids_all) - L - 200)

    def build(n):
        code = tok.decode(ids_all[off: off + n])
        msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify "
                                            "any bugs."}]
        return msgs, tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False,
                                                        enable_thinking=True))
    msgs, pids = build(L)
    msgs, pids = build(L + (target - len(pids)))
    return msgs, pids, off


def x_continuation(model, drafter, hooks, t4, pids, seed, gen, eos):
    import mlx.core as mx
    from mlx_vlm.generate import ar
    w2.reset_request_state(model.language_model)
    t4.apply_to_model(model, hooks["X"])
    cont = []
    for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=gen, prefill_step_size=w2.CHUNK,
                                 draft_model=drafter, draft_kind="mtp", seed=seed, **w2.KV, **w2.DEPLOYED):
        cont.append(int(t))
        if cont[-1] in eos:
            break
    mx.clear_cache()
    return cont


def verify_raw(lm, caches, block, retain):
    """One verify block through the verify path: the RAW logits (k, vocab) as returned; retains `retain` rows."""
    import mlx.core as mx
    _h, _s, txn, logits = lm.speculative_verify_logits(block, caches, sampler=lambda x: x)
    if getattr(txn, "length", None) != block.shape[1]:
        txn.abort()
        raise w2.Ineligible(f"verify transaction length {getattr(txn, 'length', None)} != block {block.shape[1]}")
    raw = logits[0]
    mx.eval(raw)
    txn.commit(retain)
    return raw


def run_fixture(model, lm, hooks, t4, fx, order):
    import mlx.core as mx
    import numpy as np
    from mlx_vlm import tq4_fast

    P = len(fx["prompt_ids"])
    seq = fx["prompt_ids"] + fx["continuation"]
    n_blocks = len(fx["continuation"]) // K
    caches, last = {}, {}
    prefix = mx.array(seq[: P - 1])[None]
    # S5: X, V and V_T each on ITS OWN cache from prefill, never probed by another arm (the I-series pattern); W2's
    # same-state probe (viso = V on X's state, rolled back) runs on a separate X-written cache XP, which never feeds the
    # below-T comparison. XP's own X logits vs the unprobed X's are W2's X == X2 rollback control (reported).
    for arm in list(order) + ["XP"]:
        w2.reset_request_state(lm)
        t4.apply_to_model(model, hooks["X" if arm == "XP" else arm])
        caches[arm] = w2.served_caches(lm, ("tq4",))
        last[arm] = w2.prefill(lm, caches[arm], prefix)
    prefill_identical = all(bool(mx.array_equal(last[order[0]], last[a])) for a in list(order) + ["XP"])
    rows, block_routes = [], []
    for b in range(n_blocks):
        start = P - 1 + b * K
        block = mx.array(seq[start: start + K])[None]
        raw, routes = {}, {}
        for arm in order:
            t4.apply_to_model(model, hooks[arm])
            c0 = tq4_fast.route_counts()
            raw[arm] = verify_raw(lm, caches[arm], block, K)
            routes[arm] = w2.route_delta(c0)
        t4.apply_to_model(model, hooks["V"])
        raw["viso"] = verify_raw(lm, caches["XP"], block, 0)
        t4.apply_to_model(model, hooks["X"])
        raw["xp"] = verify_raw(lm, caches["XP"], block, K)
        lp = {a: (v.astype(mx.float32) - mx.logsumexp(v.astype(mx.float32), axis=-1, keepdims=True)) for a, v in raw.items()}
        kls = {"kl_vt_x": w2.kl(lp["VT"], lp["X"]), "kl_v_x": w2.kl(lp["V"], lp["X"]), "kl_viso_x": w2.kl(lp["viso"], lp["X"])}
        mx.eval(*kls.values())
        # the raw rows' bits through a LOSSLESS widening (bf16 / f16 -> f32 is injective, -0.0 kept): byte equality of
        # the widened rows == bit equality of the raw rows
        bits = {a: np.array(v.astype(mx.float32)) for a, v in raw.items()}
        first = start + 1
        block_routes.append({"block": b, "first": first, "routes": routes})
        for j in range(K):
            rows.append({"block": b, "first": first, "slot": j, "t_eff": start + j + 1,
                         "eq_vt_x": raw_equal(bits["VT"][j], bits["X"][j]), "eq_v_x": raw_equal(bits["V"][j], bits["X"][j]),
                         "eq_xp_x": raw_equal(bits["xp"][j], bits["X"][j]),
                         "raw_sha256": {a: row_sha(bits[a][j])[:16] for a in ("X", "V", "VT")},
                         **{k: float(v[j].item()) for k, v in kls.items()}})
    for arm in list(caches):
        del caches[arm]
    mx.clear_cache()
    return {"fixture": fx["fixture"], "prompt_tokens": P, "order": list(order), "prefill_identical": prefill_identical,
            "raw_dtype": str(raw["X"].dtype), "rows": rows, "block_routes": block_routes, "probe_cache": PROBE_CACHE}


def _bind(a):
    ids_doc, ids_sha = C1.load_ids(a.ids, rebuild=False)
    proof, proof_sha = C1.load_json_sha(a.proof)
    if proof.get("base") != ids_doc.get("base"):
        raise Refused("the ids file and the proof are on different stack bases")
    return ids_doc, ids_sha, proof, proof_sha


def _load_model(proof):
    import mlx.core as mx
    import mlx_vlm
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.speculative.drafters import load_drafter
    from mlx_vlm.utils import load
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from m86_w4_c1_identity import eos_ids, fork_problems
    fork = Path(mlx_vlm.__file__).resolve().parents[1]
    fork_sha = w2.git_sha(fork)
    bad = fork_problems(fork_sha, proof)
    if bad:
        raise Refused("; ".join(bad))
    mx.set_cache_limit(w2.CACHE_LIMIT)
    mx.set_memory_limit(w2.MEMORY_LIMIT)
    model, processor = load(w2.MODEL)
    tok = getattr(processor, "tokenizer", processor)
    drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
    if int(getattr(drafter.config, "block_size", 0) or 0) != K:
        raise Refused(f"drafter block_size != {K}")
    cells = w2.stamp(model, "m72_exact")
    hooks = {"X": t4.Tq4Mode("m72_exact"), "V": t4.Tq4Mode("m72_v1"),
             "VT": t4.Tq4Mode("m72_v1", exact_verify_below=GATE_T)}
    meta = {"fork_dir": fork.name, "fork_sha": fork_sha, "mlx": mx.__version__, "self_test_cells": cells,
            "model_snapshot": w2.snapshot(w2.MODEL), "drafter_snapshot": w2.snapshot(w2.DRAFTER)}
    return model, tok, drafter, hooks, t4, set(eos_ids(tok)), meta


def cmd_freeze(a) -> int:
    out = Path(a.out)
    try:
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists")
        ids_doc, ids_sha, proof, proof_sha = _bind(a)
        dp = w2.deployed_params()
        if any(dp[k] != w2.DEPLOYED[k] for k in w2.DEPLOYED):
            raise Refused(f"deployed sampling {dp} != W2's instrument {w2.DEPLOYED}")
        model, tok, drafter, hooks, t4, eos, meta = _load_model(proof)
    except (Refused, OSError, ValueError, KeyError, w2.Ineligible) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    ids_all, corpus_meta = w2.corpus(tok)
    doc = {"schema": SCHEMA_FIXTURES, "part": "C1d", "bindings": C1.bindings(proof, proof_sha, ids_sha),
           "script_sha256": sha256_file(__file__), "w2_sha256": sha256_file(w2.__file__), **meta, "corpus": corpus_meta,
           "params": {"offset": OFFSET, "min_side": MIN_SIDE, "min_rows": MIN_ROWS, "gen": a.gen, "k": K, "seed": a.seed,
                      "replacement_seed_step": REPLACEMENT_SEED_STEP, "eos_ids": sorted(eos), "deployed": w2.DEPLOYED},
           "status": "running", "fixtures": []}
    try:
        for i in range(a.n):
            tried = []
            for seed in (a.seed + i, a.seed + i + REPLACEMENT_SEED_STEP):
                msgs, pids, off = fixture_prompt(tok, ids_all, seed)
                cont = x_continuation(model, drafter, hooks, t4, pids, seed, a.gen, eos)
                counts = side_counts(len(pids), len(cont))
                tried.append({"seed": seed, "prompt_tokens": len(pids), "continuation_tokens": len(cont), "counts": counts,
                              "eos_stopped": bool(cont and cont[-1] in eos)})
                if fixture_status(counts) != "below_short":
                    break
            last = tried[-1]
            status = "below_missing" if fixture_status(last["counts"]) == "below_short" else fixture_status(last["counts"])
            doc["fixtures"].append({"fixture": f"f{i}", "seed": last["seed"], "replaced": len(tried) > 1, "tried": tried,
                                    "status": status, "counts": last["counts"], "offset": off, "prompt_ids": pids,
                                    "continuation": cont,
                                    "prompt_sha256": hashlib.sha256(json.dumps(pids).encode()).hexdigest()})
            print(json.dumps({"fixture": f"f{i}", "status": status, "tried": tried}), flush=True)
        doc["status"] = "complete"
    except Exception as e:  # noqa: BLE001
        doc["status"], doc["abort"] = "aborted", f"{type(e).__name__}: {e}"
    C1.write_new(out if doc["status"] == "complete" else out.with_name(out.name + ".aborted.json"), doc)
    return EXIT_PASS if doc["status"] == "complete" else EXIT_ABORT


def fixtures_problems(doc: dict, ids_sha: str, proof_sha: str) -> list:
    p = []
    if doc.get("schema") != SCHEMA_FIXTURES or doc.get("status") != "complete":
        p.append(f"fixtures: schema {doc.get('schema')!r} status {doc.get('status')!r}")
    b = doc.get("bindings") or {}
    if b.get("ids_sha256") != ids_sha or b.get("proof_sha256") != proof_sha or b.get("gate_t") != GATE_T:
        p.append("fixtures bound to another ids file / proof / T")
    for fx in doc.get("fixtures") or []:
        if fx.get("status") != "below_missing" and replay_schedule(fx) is None:
            p.append(f"fixture {fx.get('fixture')!r} lacks its frozen prompt_ids / continuation (no replay schedule)")
    return p


def cmd_run(a) -> int:
    out = Path(a.out)
    try:
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists")
        ids_doc, ids_sha, proof, proof_sha = _bind(a)
        fdoc, fsha = C1.load_json_sha(a.fixtures)
        bad = fixtures_problems(fdoc, ids_sha, proof_sha)
        if bad:
            raise Refused("; ".join(bad))
        model, tok, drafter, hooks, t4, eos, meta = _load_model(proof)
    except (Refused, OSError, ValueError, KeyError, w2.Ineligible) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_RUN, "part": "C1d", "bindings": C1.bindings(proof, proof_sha, ids_sha), "fixtures_sha256": fsha,
           "script_sha256": sha256_file(__file__), **meta, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "status": "running", "fixtures": []}
    partial = out.with_suffix(".partial.json")
    try:
        lm = model.language_model
        for i, fx in enumerate(f for f in fdoc["fixtures"] if f["status"] != "below_missing"):
            order = list(ARMS) if i % 2 == 0 else list(reversed(ARMS))
            r = run_fixture(model, lm, hooks, t4, fx, order)
            doc["fixtures"].append(r)
            below, above = partition(r["rows"])
            print(json.dumps({"fixture": fx["fixture"], "rows": len(r["rows"]), "below": len(below), "above": len(above),
                              "below_unequal": sum(1 for x in below if not x["eq_vt_x"]),
                              "prefill_identical": r["prefill_identical"]}), flush=True)
            partial.write_text(json.dumps(doc))
        doc["status"] = "complete"
    except Exception as e:  # noqa: BLE001
        doc["status"], doc["abort"] = "aborted", f"{type(e).__name__}: {e}"
    doc["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    C1.write_new(out if doc["status"] == "complete" else out.with_name(out.name + ".aborted.json"), doc)
    partial.unlink(missing_ok=True)
    return EXIT_PASS if doc["status"] == "complete" else EXIT_ABORT


def cmd_analyze(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        ids_doc, ids_sha, proof, proof_sha = _bind(a)
        fdoc, fsha = C1.load_json_sha(a.fixtures)
        rdoc, rsha = C1.load_json_sha(a.run)
        bad = fixtures_problems(fdoc, ids_sha, proof_sha)
        rb = rdoc.get("bindings") or {}
        if rdoc.get("schema") != SCHEMA_RUN or rb.get("ids_sha256") != ids_sha or rb.get("proof_sha256") != proof_sha:
            bad.append("run record bound elsewhere / wrong schema")
        if rdoc.get("fixtures_sha256") != fsha:
            bad.append("run made on other fixtures")
        if any(r.get("probe_cache") != PROBE_CACHE for r in rdoc.get("fixtures") or []):
            bad.append("run fixture(s) not made with the unprobed X cache (probe_cache)")
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    res = analyze(fdoc, rdoc)
    doc = {"schema": SCHEMA_ANALYSIS, "part": "C1d", "bindings": C1.bindings(proof, proof_sha, ids_sha),
           "fixtures_sha256": fsha, "run_sha256": rsha, "script_sha256": sha256_file(__file__),
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **res}
    C1.write_new(out, doc)
    print(json.dumps({k: res[k] for k in ("verdict", "fail", "inconclusive")}))
    return {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE}[res["verdict"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m86_w4_c1_drift", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("freeze", "run", "analyze"):
        p = sub.add_parser(name)
        p.add_argument("--ids", required=True)
        p.add_argument("--proof", required=True)
        p.add_argument("--out", required=True)
        if name == "freeze":
            p.add_argument("--n", type=int, default=N_FIXTURES)
            p.add_argument("--gen", type=int, default=GEN)
            p.add_argument("--seed", type=int, default=SEED)
        else:
            p.add_argument("--fixtures", required=True)
        if name == "analyze":
            p.add_argument("--run", required=True)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "analyze": cmd_analyze}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
