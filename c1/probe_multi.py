"""C1 design pre-check (descriptive, NOT the C1a leg): seeded crossing prompts, per arm (V_T, X) one generation through the W4
fork's shipped generate path with Tq4Trace on; per prompt an informal check M: (1) gated records route by first vs T,
(2) V_T ids == X ids through the emitted count at V_T's first gated block with first >= T, (3) X crosses -> V_T has mma.
Usage: PYTHONPATH=<W4 fork> .venv-bench/bin/python probe_multi.py --out multi.json"""
import argparse, json, random, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mlx_local_stack" / "benchmark" / "spikes"))
import m86_w2_teacher_forced as w2  # noqa: E402

T = 65536
EXACT = {"d2_verify", "per_query:short"}


def check(vt, x):
    bad1 = [r for r in vt["recs"] if r["policy"] is not None and r["first"] is not None
            and ((r["first"] < T and r["route"] not in EXACT) or (r["first"] >= T and r["route"] != "mma"))]
    v_first = next((r["emitted"] for r in vt["recs"] if r["policy"] is not None and r["first"] is not None and r["first"] >= T), None)
    a, b = vt["ids"], x["ids"]
    div = next((i for i, (p, q) in enumerate(zip(a, b)) if p != q), None)
    if v_first is None:
        ok2 = a == b and vt["finish"] == x["finish"]
    else:
        ok2 = a[:v_first] == b[:v_first]
    x_cross = any(r["policy"] is not None and r["first"] is not None and r["first"] >= T for r in x["recs"])
    vt_mma = any(r["route"] == "mma" for r in vt["recs"])
    return {"m1_bad": len(bad1), "v_first_emitted": v_first, "first_divergence": div, "m2": ok2,
            "x_crosses": x_cross, "m3": (not x_cross) or vt_mma}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", type=int, nargs="+", default=[65472, 65408])
    ap.add_argument("--seeds", type=int, nargs="+", default=[8691, 8692, 8693, 8694, 8695, 8696])
    ap.add_argument("--gen", type=int, default=320)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    import mlx.core as mx
    mx.set_cache_limit(w2.CACHE_LIMIT)
    mx.set_memory_limit(w2.MEMORY_LIMIT)
    import mlx_vlm
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.generate import ar
    from mlx_vlm.speculative.drafters import load_drafter
    from mlx_vlm.utils import load

    model, processor = load(w2.MODEL)
    tok = getattr(processor, "tokenizer", processor)
    lm = model.language_model
    drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
    w2.stamp(model, "m72_exact")
    hooks = {"X": t4.Tq4Mode("m72_exact"), "VT": t4.Tq4Mode("m72_v1", exact_verify_below=T)}
    ids_all, _ = w2.corpus(tok)
    e = getattr(tok, "eos_token_ids", None) or tok.eos_token_id
    eos = set(e) if isinstance(e, (list, tuple, set)) else {int(e)}
    out = {"fork": w2.git_sha(Path(mlx_vlm.__file__).resolve().parents[1]), "T": T, "gen": a.gen, "prompts": []}
    for target in a.targets:
        for seed in a.seeds:
            rng = random.Random(f"{seed}-{target}")
            off = rng.randint(0, len(ids_all) - target - 1)
            L = target - 40
            for _ in range(8):
                code = tok.decode(ids_all[off: off + L])
                msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify any bugs."}]
                pids = tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True))
                if len(pids) == target:
                    break
                L += target - len(pids)
            arms = {}
            for arm in ("VT", "X"):
                w2.reset_request_state(lm)
                t4.apply_to_model(model, hooks[arm])
                tr = t4.Tq4Trace()
                cont, entries, orig = [], [], tr.record

                def rec(cache, lengths, policy, route, _o=orig, _c=cont, _e=entries):
                    _e.append(len(_c))
                    _o(cache, lengths, policy, route)
                tr.record = rec
                hooks[arm].trace = tr
                t0 = time.time()
                for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=a.gen,
                                             prefill_step_size=w2.CHUNK, draft_model=drafter, draft_kind="mtp", seed=seed,
                                             **w2.KV, **w2.DEPLOYED):
                    cont.append(int(t))
                    if int(t) in eos:
                        break
                hooks[arm].trace = None
                arms[arm] = {"ids": cont, "finish": "stop" if cont and cont[-1] in eos else "length",
                             "recs": [dict(r, emitted=e) for r, e in zip(tr.records, entries)], "secs": round(time.time() - t0, 1)}
                mx.clear_cache()
            c = check(arms["VT"], arms["X"])
            row = {"target": target, "seed": seed, "P": len(pids), "gen": {k: len(v["ids"]) for k, v in arms.items()}, **c}
            out["prompts"].append(row)
            print(json.dumps(row), flush=True)
            Path(a.out).write_text(json.dumps(out))
    bad = [p for p in out["prompts"] if p["m1_bad"] or not p["m2"] or not p["m3"]]
    print("SUMMARY prompts", len(out["prompts"]), "bad", len(bad), "crossing", sum(p["x_crosses"] for p in out["prompts"]))


if __name__ == "__main__":
    main()
