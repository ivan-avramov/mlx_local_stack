"""C1 design probe (descriptive, not a C1 leg): one crossing generation per arm (V_T, X) through the W4 fork's shipped
generate path with Tq4Trace on; prints the per-block trace shape and the emitted-token count at block entry.
Usage: PYTHONPATH=<W4 fork> .venv-bench/bin/python probe_trace.py --prompt-tokens 65472 --gen 320 --out probe.json"""
import argparse, json, random, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mlx_local_stack" / "benchmark" / "spikes"))
import m86_w2_teacher_forced as w2  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-tokens", type=int, default=65472)
    ap.add_argument("--gen", type=int, default=320)
    ap.add_argument("--seed", type=int, default=8690)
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
    hooks = {"X": t4.Tq4Mode("m72_exact"), "VT": t4.Tq4Mode("m72_v1", exact_verify_below=65536)}
    ids_all, _ = w2.corpus(tok)
    rng = random.Random(a.seed)
    # size the code slice so the templated prompt lands at --prompt-tokens
    L = a.prompt_tokens - 40
    for _ in range(8):
        off = rng.randint(0, len(ids_all) - L - 1) if _ == 0 else off
        code = tok.decode(ids_all[off: off + L])
        msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify any bugs."}]
        pids = tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True))
        if len(pids) == a.prompt_tokens:
            break
        L += a.prompt_tokens - len(pids)
    res = {"prompt_tokens": len(pids), "fork": mlx_vlm.__file__, "arms": {}}
    for arm in ("VT", "X"):
        w2.reset_request_state(lm)
        t4.apply_to_model(model, hooks[arm])
        tr = t4.Tq4Trace()
        cont = []
        orig = tr.record
        entries = []

        def rec(cache, lengths, policy, route, _o=orig, _c=cont, _e=entries):
            _e.append(len(_c))
            _o(cache, lengths, policy, route)
        tr.record = rec
        hooks[arm].trace = tr
        t0 = time.time()
        for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=a.gen, prefill_step_size=w2.CHUNK,
                                     draft_model=drafter, draft_kind="mtp", seed=a.seed, **w2.KV, **w2.DEPLOYED):
            cont.append(int(t))
        hooks[arm].trace = None
        recs = [dict(r, emitted=e) for r, e in zip(tr.records, entries)]
        layers = sorted({r["layer"] for r in recs if r["layer"] is not None})
        firsts = sorted({r["first"] for r in recs if r["first"] is not None})
        routes = {}
        for r in recs:
            routes[r["route"]] = routes.get(r["route"], 0) + 1
        res["arms"][arm] = {"gen": len(cont), "secs": round(time.time() - t0, 1), "records": len(recs), "layers": layers,
                            "routes": routes, "first_min": firsts[:3], "first_max": firsts[-3:],
                            "first_crossing": [r for r in recs if r["first"] is not None and r["first"] >= 65536][:3],
                            "head": recs[:6], "ids": cont}
        print(arm, json.dumps({k: v for k, v in res["arms"][arm].items() if k not in ("ids", "head")}), flush=True)
        mx.clear_cache()
    a_, b_ = res["arms"]["VT"]["ids"], res["arms"]["X"]["ids"]
    res["first_divergence"] = next((i for i, (p, q) in enumerate(zip(a_, b_)) if p != q), None)
    print("first_divergence", res["first_divergence"], "P", len(pids))
    Path(a.out).write_text(json.dumps(res))


if __name__ == "__main__":
    main()
