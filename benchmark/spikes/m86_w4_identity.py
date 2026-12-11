"""M86 W4 post-merge identity checks on real activations (spec `docs/specs/s37-m86-w4-gated-verify.md` I1 / I2 / I4).

Teacher-forced through the verify path with W2's helpers (`m86_w2_teacher_forced`): a seeded X continuation is replayed as
all-accepted k-token blocks; each arm runs on ITS OWN served TurboQuant 4 cache from prefill (a trajectory from prefill-only state).

  pair below : X vs V_T at contexts whose every block has lengths[0] < T   -> bit-identical logits on every row (I1)
  pair above : V vs V_T at contexts whose prompt is >= T                    -> bit-identical logits on every row (I2)
  hashes     : arm V only, per-row sha256 of the float32 log-probs          -> compare two runs (new fork, absent key, vs the
                                                                               baseline fork) for I4

Not the served sampler; not a quality measurement. Records the fork it ran on (path name, sha) instead of refusing.
Usage: PYTHONPATH=<fork> .venv-bench/bin/python benchmark/spikes/m86_w4_identity.py --mode below --ctx 8192 32768 61440 --out …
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
import m86_w2_teacher_forced as w2  # noqa: E402

GATE_T = 65536


def build_seq(model, lm, tok, drafter, hooks, ids_all, ctx, gen, seed):
    import mlx.core as mx
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.generate import ar

    rng = random.Random(f"{seed}-{ctx}")
    L = ctx - 64
    off = rng.randint(0, len(ids_all) - L - 1)
    code = tok.decode(ids_all[off : off + L])
    msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify any bugs."}]
    pids = tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True))
    w2.reset_request_state(lm)
    t4.apply_to_model(model, hooks["X"])
    cont = []
    for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=gen, prefill_step_size=w2.CHUNK,
                                 draft_model=drafter, draft_kind="mtp", seed=seed, **w2.KV, **w2.DEPLOYED):
        cont.append(int(t))
    mx.clear_cache()
    return pids, pids + cont


def run_ctx(model, lm, tok, drafter, hooks, ids_all, ctx, gen, k, seed, arms, gate_t):
    import mlx.core as mx
    import numpy as np
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm import tq4_fast

    pids, seq = build_seq(model, lm, tok, drafter, hooks, ids_all, ctx, gen, seed)
    P = len(pids)
    n_blocks = (len(seq) - P) // k
    first_lengths = [P + b * k for b in range(n_blocks)]  # lengths[0] of block b = prefix (P - 1 + b*k) + 1
    caches, last, prefill_routes = {}, {}, {}
    prefix = mx.array(seq[: P - 1])[None]
    for arm in arms:
        w2.reset_request_state(lm)
        t4.apply_to_model(model, hooks[arm])
        c0 = tq4_fast.route_counts()
        caches[arm] = w2.served_caches(lm, ("tq4",))
        last[arm] = w2.prefill(lm, caches[arm], prefix)
        prefill_routes[arm] = w2.route_delta(c0)
    prefill_identical = all(bool(mx.array_equal(last[arms[0]], last[a])) for a in arms)
    routes = {a: {} for a in arms}
    mismatch, hashes = [], {a: [] for a in arms}
    for b in range(n_blocks):
        start = P - 1 + b * k
        block = mx.array(seq[start : start + k])[None]
        lps = {}
        for arm in arms:
            t4.apply_to_model(model, hooks[arm])
            c0 = tq4_fast.route_counts()
            lps[arm] = w2.verify_logprobs(lm, caches[arm], block, k)
            w2.add_counts(routes[arm], w2.route_delta(c0))
            for j in range(k):
                hashes[arm].append(hashlib.sha256(np.array(lps[arm][j]).tobytes()).hexdigest()[:16])
        if len(arms) == 2:
            eq = mx.all(lps[arms[0]] == lps[arms[1]], axis=-1)
            mx.eval(eq)
            mismatch += [start + j + 1 for j in range(k) if not bool(eq[j].item())]
    for arm in list(caches):
        del caches[arm]
    mx.clear_cache()
    return {"ctx": ctx, "seed": seed, "prompt_tokens": P, "blocks": n_blocks, "first_lengths": [first_lengths[0], first_lengths[-1]],
            "all_below_T": max(first_lengths) < gate_t, "all_at_or_above_T": min(first_lengths) >= gate_t,
            "prefill_identical": prefill_identical, "prefill_routes": prefill_routes, "verify_routes": routes,
            "rows": n_blocks * k, "mismatch_rows": len(mismatch), "first_mismatch": mismatch[:5], "row_hashes": hashes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("below", "above", "hashes"), required=True)
    ap.add_argument("--ctx", type=int, nargs="+", required=True)
    ap.add_argument("--gen", type=int, default=192)
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--seed", type=int, default=4000)
    ap.add_argument("--gate-t", type=int, default=GATE_T)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        print(f"refusing: {out} exists", file=sys.stderr)
        return 10
    import mlx.core as mx

    mx.set_cache_limit(w2.CACHE_LIMIT)
    mx.set_memory_limit(w2.MEMORY_LIMIT)
    import mlx_vlm
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.speculative.drafters import load_drafter
    from mlx_vlm.utils import load

    fork = Path(mlx_vlm.__file__).resolve().parents[1]
    model, processor = load(w2.MODEL)
    tok = getattr(processor, "tokenizer", processor)
    lm = model.language_model
    drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
    if int(getattr(drafter.config, "block_size", 0) or 0) != a.k:
        print("refusing: --k != drafter block_size", file=sys.stderr)
        return 12
    cells = w2.stamp(model, "m72_exact")
    hooks = {"X": t4.Tq4Mode("m72_exact"), "V": t4.Tq4Mode("m72_v1")}
    if a.mode != "hashes":
        hooks["VT"] = t4.Tq4Mode("m72_v1", exact_verify_below=a.gate_t)
    arms = {"below": ["X", "VT"], "above": ["V", "VT"], "hashes": ["V"]}[a.mode]
    ids_all, corpus_meta = w2.corpus(tok)
    res = {"instrument": "m86_w4_identity", "argv": sys.argv[1:], "script_sha256": w2.sha256_file(__file__),
           "w2_sha256": w2.sha256_file(w2.__file__), "fork_dir": fork.name, "fork_sha": w2.git_sha(fork),
           "model_snapshot": w2.snapshot(w2.MODEL), "drafter_snapshot": w2.snapshot(w2.DRAFTER), "mlx": mx.__version__,
           "self_test_cells": cells, "corpus": corpus_meta, "mode": a.mode, "arms": arms, "gate_t": a.gate_t,
           "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": []}
    out.parent.mkdir(parents=True, exist_ok=True)
    rc = 0
    for i, ctx in enumerate(a.ctx):
        r = run_ctx(model, lm, tok, drafter, hooks, ids_all, ctx, a.gen, a.k, a.seed + i, arms, a.gate_t)
        ok = r["prefill_identical"] and r["mismatch_rows"] == 0
        if a.mode == "below":
            ok = ok and r["all_below_T"] and "mma" not in r["verify_routes"]["VT"]
        if a.mode == "above":
            ok = ok and r["all_at_or_above_T"] and "d2_verify" not in r["verify_routes"]["VT"]
        r["pass"] = ok
        res["runs"].append(r)
        rc = rc or (0 if ok else 3)
        print(json.dumps({k: v for k, v in r.items() if k != "row_hashes"}), flush=True)
        out.with_suffix(".partial.json").write_text(json.dumps(res))
    res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    res["pass"] = rc == 0
    out.write_text(json.dumps(res))
    out.with_suffix(".partial.json").unlink(missing_ok=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
