"""M86 W4 S1 sizing: decode tok/s of V (m72_v1) vs X (m72_exact) by context, in the worker's own generation loop (spec
`docs/specs/s37-m86-w4-gated-verify.md` S1). Descriptive; picks the threshold T by the rule below, fixed before any data.

Per context (prompt = a corpus code slice, W2's construction): arms in the order X V V X; each arm prefills its own served TurboQuant 4
cache and generates `--gen` tokens with MTP ON and deployed sampling (`ar.generate_step`, seed fixed per context). Decode rate =
(tokens - 1) / (time of the last token - time of the first token): prefill excluded. Between two runs of DIFFERENT arms the box idles
`--idle` seconds (AGENTS: ≥ 10 min between arms); each run logs AC power, battery and swap before it starts.

Pre-registered rule: per context, ratio = mean(V) / mean(X); spread = max over arms of |run1 - run2| / mean; V's gain is MATERIAL
when ratio >= 1.05 AND ratio - 1 > 2 * spread. T = the lowest grid context from which every grid context is MATERIAL; if none, T =
none (no threshold policy ships, the operator decides); if the material contexts are not contiguous up to the top of the grid, no
single-threshold policy ships (spec Design 5).
Usage: PYTHONPATH=<fork> .venv-bench/bin/python benchmark/spikes/m86_w4_sizing.py --ctx 16384 … --out …
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m86_w2_teacher_forced as w2  # noqa: E402


def box_state():
    def sh(*a):
        return subprocess.run(list(a), capture_output=True, text=True).stdout.strip()
    return {"ac": sh("pmset", "-g", "ac").replace("\n", " ")[:200], "batt": (sh("pmset", "-g", "batt").splitlines() + [""])[1][:120],
            "swap": sh("sysctl", "-n", "vm.swapusage"), "t": time.strftime("%Y-%m-%dT%H:%M:%S")}


def one_run(model, lm, tok, drafter, hook, pids, gen, seed):
    import mlx.core as mx
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm import tq4_fast
    from mlx_vlm.generate import ar

    w2.reset_request_state(lm)
    t4.apply_to_model(model, hook)
    c0 = tq4_fast.route_counts()
    t_start = time.perf_counter()
    times, n = [], 0
    mx.reset_peak_memory()
    prefill_peak = None
    for _t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=gen, prefill_step_size=w2.CHUNK,
                                  draft_model=drafter, draft_kind="mtp", seed=seed, **w2.KV, **w2.DEPLOYED):
        times.append(time.perf_counter())
        n += 1
        if n == 1:  # decode-phase peak (spec M1): reset once the prefill has produced the first token
            prefill_peak = mx.get_peak_memory()
            mx.reset_peak_memory()
    decode_peak = mx.get_peak_memory()
    mx.clear_cache()
    decode = (n - 1) / (times[-1] - times[0]) if n > 1 else None
    return {"tokens": n, "prefill_s": round(times[0] - t_start, 2), "decode_tok_s": round(decode, 3) if decode else None,
            "prefill_peak_gb": round((prefill_peak or 0) / 1e9, 3), "decode_peak_gb": round(decode_peak / 1e9, 3),
            "verify_routes": w2.route_delta(c0)}


def within(per_ctx, a, b):
    """S2 / S3 (pre-registered with the --pair option): B within noise of A when |mean(B)/mean(A) - 1| <= max(0.03, 2 * spread)."""
    out = {}
    for ctx, r in per_ctx.items():
        xa = [q["decode_tok_s"] for q in r["runs"] if q["arm"] == a]
        xb = [q["decode_tok_s"] for q in r["runs"] if q["arm"] == b]
        ma, mb = sum(xa) / len(xa), sum(xb) / len(xb)
        spread = max(abs(xa[0] - xa[1]) / ma, abs(xb[0] - xb[1]) / mb)
        ratio = mb / ma
        r.update(ratio=round(ratio, 4), spread=round(spread, 4), within_noise=bool(abs(ratio - 1) <= max(0.03, 2 * spread)))
        out[str(ctx)] = r["within_noise"]
    return {"pair": [a, b], "within_noise": out, "all_within": all(out.values())}


def rule(per_ctx):
    material = {}
    for ctx, r in per_ctx.items():
        x = [a["decode_tok_s"] for a in r["runs"] if a["arm"] == "X"]
        v = [a["decode_tok_s"] for a in r["runs"] if a["arm"] == "V"]
        mx_, mv = sum(x) / len(x), sum(v) / len(v)
        spread = max(abs(x[0] - x[1]) / mx_, abs(v[0] - v[1]) / mv)
        ratio = mv / mx_
        r.update(ratio=round(ratio, 4), spread=round(spread, 4), material=bool(ratio >= 1.05 and ratio - 1 > 2 * spread))
        material[ctx] = r["material"]
    grid = sorted(material)
    T = None
    for i, ctx in enumerate(grid):
        if all(material[c] for c in grid[i:]):
            T = ctx
            break
    contiguous = T is not None or not any(material.values())
    return {"T": T, "material": {str(k): v for k, v in material.items()},
            "single_threshold_ok": bool(T is not None and contiguous)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctx", type=int, nargs="+", default=[16384, 32768, 49152, 65536, 98304, 131072])
    ap.add_argument("--gen", type=int, default=512)
    ap.add_argument("--idle", type=int, default=600)
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--pair", default="X,V", help="A,B arms: X,V (sizing rule) or X,VT / V,VT (within-noise rule)")
    ap.add_argument("--gate-t", type=int, default=65536)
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
    cells = w2.stamp(model, "m72_exact")
    hooks = {"X": t4.Tq4Mode("m72_exact"), "V": t4.Tq4Mode("m72_v1")}
    A, B = a.pair.split(",")
    if "VT" in (A, B):
        hooks["VT"] = t4.Tq4Mode("m72_v1", exact_verify_below=a.gate_t)
    ids_all, corpus_meta = w2.corpus(tok)
    res = {"instrument": "m86_w4_sizing", "argv": [x for x in sys.argv[1:] if not x.startswith("/")],
           "script_sha256": w2.sha256_file(__file__), "fork_dir": fork.name, "fork_sha": w2.git_sha(fork),
           "model_snapshot": w2.snapshot(w2.MODEL), "drafter_snapshot": w2.snapshot(w2.DRAFTER), "mlx": mx.__version__,
           "self_test_cells": cells, "corpus": corpus_meta, "gen": a.gen, "idle_s": a.idle, "order": f"{A} {B} {B} {A}", "pair": [A, B], "gate_t": a.gate_t,
           "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "contexts": {}}
    out.parent.mkdir(parents=True, exist_ok=True)
    last_arm = None
    for i, ctx in enumerate(a.ctx):
        seed = a.seed + i
        rng = random.Random(f"{seed}-{ctx}")
        L = ctx - 64
        off = rng.randint(0, len(ids_all) - L - 1)
        msgs = [{"role": "user", "content": "Here is some code:\n\n" + tok.decode(ids_all[off : off + L])
                 + "\n\nExplain what this code does and identify any bugs."}]
        pids = tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True))
        runs = []
        for arm in (A, B, B, A):
            if last_arm is not None and arm != last_arm:
                time.sleep(a.idle)
            state = box_state()
            r = one_run(model, lm, tok, drafter, hooks[arm], pids, a.gen, seed)
            r.update(arm=arm, box=state)
            runs.append(r)
            last_arm = arm
            print(json.dumps({"ctx": ctx, "arm": arm, "decode_tok_s": r["decode_tok_s"], "prefill_s": r["prefill_s"],
                              "tokens": r["tokens"], "routes": r["verify_routes"], "box": state}), flush=True)
            res["contexts"][str(ctx)] = {"prompt_tokens": len(pids), "runs": runs}
            out.with_suffix(".partial.json").write_text(json.dumps(res))
    per = {int(k): v for k, v in res["contexts"].items()}
    res["rule"] = rule(per) if (A, B) == ("X", "V") else within(per, A, B)
    res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out.write_text(json.dumps(res))
    out.with_suffix(".partial.json").unlink(missing_ok=True)
    print(json.dumps({"rule": res["rule"]}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
