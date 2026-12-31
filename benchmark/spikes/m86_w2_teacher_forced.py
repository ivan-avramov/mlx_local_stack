"""M86 W2 — teacher-forced numerics of V (`tq4_attention: m72_v1`) vs X (`m72_exact`) vs native16 for
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (designer instrument v2; PLAN M86 (2), W3 folded in; cold review round 1:
`$STACK_WORKDIR/reviews/s36/w2-r1/`). One fresh process per run, the shipped fork in-process (the stack's `src/mlx-vlm`).

V and X differ only in the MTP verify block (`Tq4Mode.verify`): V runs the matrix-unit kernel (joint tolerance), X the exact
multi-query kernel (lengths > 2048). A plain forward never reaches that path, so every measured row goes through
`speculative_verify_logits` (the verify path). The replay is ALL-ACCEPTED: each block is k = 3 true tokens (the drafter's block
size), committed in full — every arm sees identical inputs, which is what isolates the kernel; it is not serving's
acceptance-dependent schedule (rows by verify slot are reported; the first block's slot-0 row predicts a token serving samples
from the prefill logits).

Population: a real long prompt (deduplicated fork + stack code, chat template, thinking on) of about T tokens and a continuation
generated under X with MTP ON at the deployed sampling — X-CONDITIONED (the `lp_true_*` rows favour X by construction).

Arms, each on its own served cache, prefix prefilled through the served chunking (prefill routes recorded):
- X: per block, first a PROBE — V's hook on X's cache, the verify block, then `commit(0)` (full rollback) → `viso` = V on X's
  exact state (the same-state kernel effect); then X's own verify block, committed.
- X2: X again, never probed: X == X2 bit-for-bit on every row proves determinism AND that the probe rollback is exact.
- V: V's own trajectory (its own cache writes; trajectory drift = kernel effect + accumulated state difference).
- N16 / N16CAP: native16 caches (TQ4 hooks decline native caches), sized to the sequence / to the 262,144 capacity
  (N16CAP == N16 bit-for-bit checks that the floor size does not change the numerics).
Arm order alternates per prompt. Per row: KL(viso‖X) (the gate quantity), KL(V‖X), KL(X‖N16), KL(V‖N16), entropies,
the served distribution (T 0.5, top-k 20, top-p 0.95): total variation and support equality viso vs X, the best logit scale
α on a grid for viso vs X (a temperature-like effect), top-1 agreement, true-token logprobs.

Pre-registered reading (designer, S36, before the sweep's first full pass): the gate's KL is the per-prompt mean of
KL(viso‖X); PASS needs every eligible prompt ≤ 1e-4 nats. "No entropy offset" needs the across-prompt 95 % t-interval of the
per-prompt mean entropy difference (viso − X) to include 0 (unresolved below 2 prompts). Every row is counted; exceedance
counts and per-slot / per-T breakdowns are reported. A run is ELIGIBLE only if its controls hold (X == X2 on every row, prefill
outputs identical across X / X2 / V, verify routes exactly as expected, finite rows, measured rows > 0); otherwise it exits 3.

  .venv/bin/python benchmark/spikes/m86_w2_teacher_forced.py --T 8192 --gen 128 --prompts 2 --out <dir>/smoke.json
"""

import argparse
import hashlib
import json
import math
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

MODEL = "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
DRAFTER = "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed-mtp-drafter"
REGISTRY_NAME = "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
CAP = 262144
CHUNK = 512
KV = dict(kv_bits=4, kv_quant_scheme="turboquant", quantized_kv_start=0, kv_group_size=64, max_kv_size=CAP,
          kv_prealloc_tokens=CAP)
DEPLOYED = dict(temperature=0.5, top_p=0.95, top_k=20, min_p=0.0)
CACHE_LIMIT = 4 << 30  # box-notes: bare-process MLX runs cap the buffer cache
MEMORY_LIMIT = 46 << 30
MEMORY_MARGIN = 5 << 30  # transient headroom kept free when admitting the next arm
N16_BYTES_PER_TOKEN = 16 * 2 * 4 * 256 * 2  # 16 full-attention layers x (K, V) x 4 KV heads x 256 dims x fp16
ARMS = ("X", "X2", "V", "N16", "N16CAP")
ALPHAS = (0.97, 0.98, 0.99, 1.0, 1.01, 1.02, 1.03)
GATE_KL = 1e-4
# Verify-path routes each arm may take (tq4_fast.route_counts); anything else makes the run ineligible.
EXPECTED_VERIFY = {"X": {"d2_verify", "native:verify"}, "X2": {"d2_verify", "native:verify"},
                   "viso": {"mma", "native:verify"}, "V": {"mma", "native:verify"},
                   "N16": {"native:verify"}, "N16CAP": {"native:verify"}}


class Ineligible(Exception):
    pass


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def deployed_params():
    """The registry's deployed sampling (fails loud when the registry cannot answer)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from bench.model_params import params_for

    p = params_for(REGISTRY_NAME, profile="deployed")
    return {k: p.get(k) for k in ("temperature", "top_p", "top_k", "min_p")}


def corpus(tok):
    """Deduplicated (by content) fork + stack sources; returns ids and provenance."""
    import mlx_vlm

    roots = [Path(mlx_vlm.__file__).resolve().parent, Path(__file__).resolve().parents[1]]
    seen, parts, files = set(), [], 0
    for root in roots:
        for f in sorted(root.rglob("*.py")):
            body = f.read_text(errors="replace")
            h = hashlib.sha256(body.encode()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            files += 1
            parts.append(f"\n# ==== {f.name} ====\n" + body)
    text = "".join(parts)
    return tok.encode(text), {"files": files, "chars": len(text), "sha256": hashlib.sha256(text.encode()).hexdigest()}


def reset_request_state(lm):
    """Per-request model state serving starts from (text-only positions are recomputed)."""
    for target in (lm, getattr(lm, "model", None)):
        if target is not None and hasattr(target, "_position_ids"):
            target._position_ids = None
            target._rope_deltas = None


def served_caches(lm, kind):
    from mlx_vlm.generate.common import maybe_preallocate_kv_cache, maybe_quantize_kv_cache
    from mlx_vlm.models.cache import PreallocKVCache

    caches = lm.make_cache()
    if kind[0] == "native":
        for i, layer in enumerate(lm.layers):
            if not layer.is_linear:
                caches[i] = PreallocKVCache(prealloc_tokens=kind[1])
        return caches
    maybe_quantize_kv_cache(caches, quantized_kv_start=0, kv_group_size=64, kv_bits=4, kv_quant_scheme="turboquant",
                            max_kv_size=CAP, kv_prealloc_tokens=CAP)
    maybe_preallocate_kv_cache(caches, kv_prealloc_tokens=CAP)
    return caches


def route_delta(c0):
    from mlx_vlm import tq4_fast

    return {k: v - c0.get(k, 0) for k, v in tq4_fast.route_counts().items() if v != c0.get(k, 0)}


def add_counts(acc, d):
    for k, v in d.items():
        acc[k] = acc.get(k, 0) + v


def prefill(lm, caches, ids):
    import mlx.core as mx

    out = None
    for s in range(0, ids.shape[1], CHUNK):
        out = lm(ids[:, s : s + CHUNK], cache=caches)
        mx.eval(getattr(out, "logits", out))
    last = getattr(out, "logits", out)[0, -1].astype(mx.float32)
    mx.eval(last)
    mx.clear_cache()
    return last


def stamp(model, mode):
    """The server's load order (`server/generation.py`) for a resolved mode."""
    from mlx_vlm import attention_policy as ap
    from mlx_vlm import mtp_verify_scan as mv
    from mlx_vlm import tq4_attention as t4

    t4.require_environment(mode, kv_bits=4, kv_quant_scheme="turboquant", attention_policy="fused_v1",
                           mtp_verify_scan="joint_v1")
    ap.apply_to_model(model, ap.FusedV1Policy())
    mv.require_environment(draft_kind="mtp", kv_bits=4, kv_quant_scheme="turboquant", tq4_mode=mode)
    mv.apply_to_model(model, mv.JointV1Policy())
    t4.require_policy_stamps(model)
    t4.check_fp16_range(model)
    t4.apply_to_model(model, mode)
    return t4.self_test_model(model, mode).get("cells")


def verify_logprobs(lm, caches, block, retain):
    """One verify block through the verify path: (k, vocab) float32 log-probs; retains `retain` rows (0 = full rollback)."""
    import mlx.core as mx

    _hidden, _shared, txn, logits = lm.speculative_verify_logits(block, caches, sampler=lambda x: x)
    if getattr(txn, "length", None) != block.shape[1]:
        txn.abort()
        raise Ineligible(f"verify transaction length {getattr(txn, 'length', None)} != block {block.shape[1]}")
    lp = logits[0].astype(mx.float32)
    lp = lp - mx.logsumexp(lp, axis=-1, keepdims=True)
    mx.eval(lp)
    txn.commit(retain)
    return lp


def kl(lp, lq):
    import mlx.core as mx

    return mx.sum(mx.exp(lp) * (lp - lq), axis=-1)


def entropy(lp):
    import mlx.core as mx

    return -mx.sum(mx.exp(lp) * lp, axis=-1)


def served_dist(lp):
    """The deployed sampler's distribution (temperature, then top-k, then top-p), dense over the vocabulary; ties at a
    cutoff are kept (a superset by at most the tied tokens)."""
    import mlx.core as mx

    z = lp / DEPLOYED["temperature"]
    kth = mx.sort(z, axis=-1)[:, -DEPLOYED["top_k"]][:, None]
    z = mx.where(z >= kth, z, -mx.inf)
    p = mx.softmax(z, axis=-1)
    ps = mx.sort(p, axis=-1)[:, ::-1]
    cum = mx.cumsum(ps, axis=-1)
    keep_sorted = (cum - ps) < DEPLOYED["top_p"]
    n_keep = mx.sum(keep_sorted, axis=-1, keepdims=True)
    thresh = mx.take_along_axis(ps, n_keep - 1, axis=-1)
    keep = (p >= thresh) & (p > 0)
    p = mx.where(keep, p, 0.0)
    return p / mx.sum(p, axis=-1, keepdims=True), keep


def alpha_fit(lv, lx):
    """argmin over ALPHAS of KL(p_X ‖ softmax(α·z_viso)); z = log-probs (shift-invariant)."""
    import mlx.core as mx

    px = mx.exp(lx)
    vals = []
    for a in ALPHAS:
        la = a * lv
        la = la - mx.logsumexp(la, axis=-1, keepdims=True)
        vals.append(mx.sum(px * (lx - la), axis=-1))
    stack = mx.stack(vals, axis=-1)
    return mx.argmin(stack, axis=-1), stack


def run_prompt(model, lm, tok, drafter, hooks, ids_all, T, gen, k, seed, arms, order_flip):
    import mlx.core as mx
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm import tq4_fast
    from mlx_vlm.generate import ar

    rng = random.Random(f"{seed}-{T}")
    L = T - 64
    if len(ids_all) < L + 2:
        raise Ineligible(f"corpus has {len(ids_all)} tokens, needs {L + 2}")
    off = rng.randint(0, len(ids_all) - L - 1)
    code = tok.decode(ids_all[off : off + L])
    msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify any bugs."}]
    prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=True)
    pids = tok.encode(prompt)
    P = len(pids)
    if P + gen + k > CAP:
        raise Ineligible(f"prompt {P} + gen {gen} exceeds the capacity {CAP}")
    if P - 1 <= tq4_fast.SINGLE_PASS_MAX:
        raise Ineligible(f"prefix {P - 1} <= {tq4_fast.SINGLE_PASS_MAX}: X's exact kernel is not reached")

    # The continuation: X, MTP ON, deployed sampling, seeded.
    reset_request_state(lm)
    t4.apply_to_model(model, hooks["X"])
    mx.reset_peak_memory()
    t0 = time.perf_counter()
    cont = []
    for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None, max_tokens=gen, prefill_step_size=CHUNK,
                                 draft_model=drafter, draft_kind="mtp", seed=seed, **KV, **DEPLOYED):
        cont.append(int(t))
    phase = {"generate": {"seconds": round(time.perf_counter() - t0, 1), "peak_gb": round(mx.get_peak_memory() / 1e9, 2)}}
    mx.clear_cache()

    seq = pids + cont
    n_blocks = (len(seq) - P) // k
    if n_blocks < 1:
        raise Ineligible(f"continuation of {len(cont)} tokens gives no {k}-token block")
    native_prealloc = ((len(seq) + 4095) // 4096) * 4096
    kinds = {"X": ("tq4",), "X2": ("tq4",), "V": ("tq4",), "N16": ("native", native_prealloc),
             "N16CAP": ("native", CAP)}
    order = list(reversed(arms)) if order_flip else list(arms)
    prefix = mx.array(seq[: P - 1])[None]

    caches, prefill_routes, prefill_last, kv_dtypes = {}, {}, {}, {}
    mx.reset_peak_memory()
    t0 = time.perf_counter()
    tq4_floor = None
    for arm in order:
        need = (N16_BYTES_PER_TOKEN * kinds[arm][1]) if kinds[arm][0] == "native" else (tq4_floor or 6 << 30)
        if mx.get_active_memory() + need + MEMORY_MARGIN > MEMORY_LIMIT:
            raise Ineligible(f"arm {arm}: active {mx.get_active_memory() / 1e9:.1f} GB + {need / 1e9:.1f} GB "
                             f"+ margin exceeds the {MEMORY_LIMIT / 1e9:.0f} GB limit")
        before = mx.get_active_memory()
        reset_request_state(lm)
        t4.apply_to_model(model, hooks["V" if arm == "V" else "X"])
        c0 = tq4_fast.route_counts()
        caches[arm] = served_caches(lm, kinds[arm])
        prefill_last[arm] = prefill(lm, caches[arm], prefix)
        prefill_routes[arm] = route_delta(c0)
        if kinds[arm][0] == "tq4" and tq4_floor is None:
            tq4_floor = max(1, mx.get_active_memory() - before)
        fa = next(c for c, layer in zip(caches[arm], lm.layers) if not layer.is_linear)
        kv_dtypes[arm] = str(getattr(getattr(fa, "keys", None), "dtype", None))
    phase["prefill"] = {"seconds": round(time.perf_counter() - t0, 1), "peak_gb": round(mx.get_peak_memory() / 1e9, 2),
                        "tq4_floor_gb": round((tq4_floor or 0) / 1e9, 2)}
    tq4_arms = [a for a in ("X", "X2", "V") if a in caches]
    prefill_identical = all(bool(mx.array_equal(prefill_last[tq4_arms[0]], prefill_last[a])) for a in tq4_arms)
    native_arms = [a for a in ("N16", "N16CAP") if a in caches]
    n16cap_prefill_identical = (bool(mx.array_equal(prefill_last["N16"], prefill_last["N16CAP"]))
                                if len(native_arms) == 2 else None)

    verify_routes = {a: {} for a in list(caches) + ["viso"]}
    rows = {"t_eff": [], "slot": []}
    x2_mismatch, cap_mismatch, nonfinite = [], [], 0
    mx.reset_peak_memory()
    t0 = time.perf_counter()
    for b in range(n_blocks):
        start = P - 1 + b * k
        block = mx.array(seq[start : start + k])[None]
        targets = mx.array(seq[start + 1 : start + k + 1])
        lps = {}
        for arm in order:
            if arm == "X":  # the probe first: V on X's exact state, fully rolled back
                t4.apply_to_model(model, hooks["V"])
                c0 = tq4_fast.route_counts()
                lps["viso"] = verify_logprobs(lm, caches["X"], block, 0)
                add_counts(verify_routes["viso"], route_delta(c0))
            t4.apply_to_model(model, hooks["V" if arm == "V" else "X"])
            c0 = tq4_fast.route_counts()
            lps[arm] = verify_logprobs(lm, caches[arm], block, k)
            add_counts(verify_routes[arm], route_delta(c0))
        x = lps["X"]
        r = {"h_x": entropy(x), "lp_true_x": mx.take_along_axis(x, targets[:, None], -1)[:, 0]}
        if "X2" in lps:
            eq = mx.all(lps["X2"] == x, axis=-1)
            r["x2_maxabs"] = mx.max(mx.abs(lps["X2"] - x), axis=-1)
        else:
            eq = None
        if "viso" in lps:
            vi = lps["viso"]
            ix = ALPHAS.index(1.0)
            a_idx, a_kl = alpha_fit(vi, x)
            pv, kv_ = served_dist(vi)
            px, kx = served_dist(x)
            r.update(kl_viso_x=kl(vi, x), h_viso=entropy(vi), top1_visox=mx.argmax(vi, -1) == mx.argmax(x, -1),
                     tvd_served_viso_x=0.5 * mx.sum(mx.abs(pv - px), axis=-1),
                     support_equal_viso_x=mx.all(kv_ == kx, axis=-1),
                     alpha_best=mx.array(ALPHAS)[a_idx], kl_alpha1=a_kl[:, ix], kl_alpha_best=mx.min(a_kl, axis=-1))
        if "V" in lps:
            v = lps["V"]
            r.update(kl_v_x=kl(v, x), h_v=entropy(v), top1_vx=mx.argmax(v, -1) == mx.argmax(x, -1),
                     lp_true_v=mx.take_along_axis(v, targets[:, None], -1)[:, 0])
        if "N16" in lps:
            n = lps["N16"]
            r.update(kl_x_n16=kl(x, n), h_n16=entropy(n), top1_xn16=mx.argmax(x, -1) == mx.argmax(n, -1),
                     lp_true_n16=mx.take_along_axis(n, targets[:, None], -1)[:, 0])
            if "V" in lps:
                r["kl_v_n16"] = kl(lps["V"], n)
            if "N16CAP" in lps:
                ceq = mx.all(lps["N16CAP"] == n, axis=-1)
                mx.eval(ceq)
                cap_mismatch += [start + j + 1 for j in range(k) if not bool(ceq[j].item())]
        mx.eval(*r.values())
        for j in range(k):
            rows["t_eff"].append(start + j + 1)
            rows["slot"].append(j)
            for key, val in r.items():
                if val.dtype == mx.bool_:
                    rows.setdefault(key, []).append(bool(val[j].item()))
                else:
                    f = float(val[j].item())
                    if not math.isfinite(f):
                        nonfinite += 1
                    rows.setdefault(key, []).append(f)
            if eq is not None and not bool(eq[j].item()):
                x2_mismatch.append(start + j + 1)
    phase["teacher_forced"] = {"seconds": round(time.perf_counter() - t0, 1),
                               "peak_gb": round(mx.get_peak_memory() / 1e9, 2)}
    for arm in list(caches):
        del caches[arm]
    mx.clear_cache()

    problems = []
    if "X2" in arms and x2_mismatch:
        problems.append(f"X != X2 at {len(x2_mismatch)} rows (first t_eff {x2_mismatch[0]})")
    if not prefill_identical:
        problems.append("prefill outputs differ across the TQ4 arms")
    if n16cap_prefill_identical is False or cap_mismatch:
        problems.append(f"N16CAP != N16 ({len(cap_mismatch)} rows)")
    for arm, counts in verify_routes.items():
        extra = set(counts) - EXPECTED_VERIFY[arm]
        if extra or not counts:
            problems.append(f"{arm}: unexpected verify routes {sorted(extra) or 'none recorded'}")
    if nonfinite:
        problems.append(f"{nonfinite} non-finite values")
    tokens_digest = hashlib.sha256(json.dumps(seq).encode()).hexdigest()
    return {"seed": seed, "T": T, "prompt_tokens": P, "continuation_tokens": len(cont), "k": k, "blocks": n_blocks,
            "measured_rows": n_blocks * k, "unmeasured_tail": len(cont) - n_blocks * k, "order": order,
            "prefix_offset": off, "tokens_sha256": tokens_digest, "continuation": cont, "phases": phase,
            "prefill_routes": prefill_routes, "verify_routes": verify_routes, "kv_dtypes": kv_dtypes,
            "prefill_identical": prefill_identical, "n16cap_prefill_identical": n16cap_prefill_identical,
            "x2_mismatch_rows": x2_mismatch[:20], "eligible": not problems, "problems": problems, "rows": rows}


def describe(xs):
    s = sorted(xs)
    return {"n": len(s), "mean": st.fmean(s), "p50": s[len(s) // 2], "p99": s[min(len(s) - 1, int(0.99 * len(s)))],
            "max": s[-1]}


def summarize_prompt(rows):
    out = {}
    for key in ("kl_viso_x", "kl_v_x", "kl_x_n16", "kl_v_n16", "tvd_served_viso_x", "kl_alpha1", "kl_alpha_best"):
        if key in rows:
            out[key] = describe(rows[key])
            out[key]["by_slot"] = {j: st.fmean([v for v, s in zip(rows[key], rows["slot"]) if s == j])
                                   for j in sorted(set(rows["slot"]))}
    if "kl_viso_x" in rows:
        out["kl_viso_x"]["exceed_gate"] = sum(v > GATE_KL for v in rows["kl_viso_x"])
    for name, a, b in (("dh_viso_x", "h_viso", "h_x"), ("dh_v_x", "h_v", "h_x"), ("dh_x_n16", "h_x", "h_n16")):
        if a in rows and b in rows:
            out[name] = describe([p - q for p, q in zip(rows[a], rows[b])])
    for key in ("top1_visox", "top1_vx", "top1_xn16", "support_equal_viso_x"):
        if key in rows:
            out[key] = sum(rows[key]) / len(rows[key])
    if "alpha_best" in rows:
        out["alpha_best_mean"] = st.fmean(rows["alpha_best"])
    out["lp_true_mean_x_conditioned"] = {a: st.fmean(rows[f"lp_true_{a}"]) for a in ("x", "v", "n16")
                                         if f"lp_true_{a}" in rows}
    return out


def t_interval(xs):
    """95 % two-sided t-interval of the mean (None below 2 values)."""
    if len(xs) < 2:
        return None
    tq = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}
    m, sd = st.fmean(xs), st.stdev(xs)
    h = tq.get(len(xs) - 1, 2.0) * sd / len(xs) ** 0.5
    return [m - h, m + h]


def gate(runs):
    elig = [r for r in runs if r["eligible"] and "kl_viso_x" in r["summary"]]
    if not elig:
        return {"state": "unresolved", "reason": "no eligible prompt with the viso probe"}
    means = [r["summary"]["kl_viso_x"]["mean"] for r in elig]
    dh = [r["summary"]["dh_viso_x"]["mean"] for r in elig]
    ci = t_interval(dh)
    kl_pass = all(m <= GATE_KL for m in means)
    ent = None if ci is None else (ci[0] <= 0.0 <= ci[1])
    by_T = {}
    for r in elig:
        by_T.setdefault(r["T"], []).append(r["summary"]["kl_viso_x"]["mean"])
    return {"rule": "every eligible prompt's mean KL(viso||X) <= 1e-4 nats AND the 95% t-interval of per-prompt mean "
                    "entropy difference (viso - X) includes 0",
            "prompts": len(elig), "ineligible": len(runs) - len(elig), "kl_means": means,
            "kl_mean_by_T": {T: st.fmean(v) for T, v in by_T.items()}, "kl_pass": kl_pass,
            "dh_means": dh, "dh_ci95": ci, "no_entropy_offset": ent,
            "state": "unresolved" if ent is None else ("PASS" if kl_pass and ent else "FAIL")}


def git_sha(path):
    r = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not r.stdout.strip():
        raise Ineligible(f"cannot read the git sha of {path}")
    return r.stdout.strip()


def snapshot(repo):
    from huggingface_hub import snapshot_download

    return Path(snapshot_download(repo, local_files_only=True)).name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--T", type=int, nargs="+", default=[8192])
    ap.add_argument("--gen", type=int, default=256)
    ap.add_argument("--prompts", type=int, default=1)
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--seed", type=int, default=2000)
    ap.add_argument("--arms", nargs="+", default=["X", "X2", "V", "N16"], choices=ARMS)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if "X" not in a.arms:
        print("refusing: X is the reference arm", file=sys.stderr)
        return 13
    if "N16CAP" in a.arms and "N16" not in a.arms:
        print("refusing: N16CAP is compared with N16", file=sys.stderr)
        return 13
    a.arms = [arm for arm in ARMS if arm in a.arms]
    out = Path(a.out)
    if out.exists():
        print(f"refusing: {out} exists", file=sys.stderr)
        return 10
    dp = deployed_params()
    if any(dp[key] != DEPLOYED[key] for key in DEPLOYED):
        print(f"refusing: deployed sampling {dp} != instrument {DEPLOYED}", file=sys.stderr)
        return 11

    import mlx.core as mx

    mx.set_cache_limit(CACHE_LIMIT)
    mx.set_memory_limit(MEMORY_LIMIT)
    import mlx_vlm
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.speculative.drafters import load_drafter
    from mlx_vlm.utils import load

    stack = Path(__file__).resolve().parents[2]
    fork = Path(mlx_vlm.__file__).resolve().parents[1]
    if fork != (stack / "src" / "mlx-vlm").resolve():
        print(f"refusing: mlx_vlm resolves outside the stack's shipped submodule ({fork.name})", file=sys.stderr)
        return 14
    model, processor = load(MODEL)
    tok = getattr(processor, "tokenizer", processor)
    lm = model.language_model
    drafter = load_drafter(DRAFTER, kind="mtp")[0]
    block_size = int(getattr(drafter.config, "block_size", 0) or 0)
    if block_size != a.k:
        print(f"refusing: --k {a.k} != drafter block_size {block_size}", file=sys.stderr)
        return 12
    cells = stamp(model, "m72_exact")
    hooks = {"X": t4.Tq4Mode("m72_exact"), "V": t4.Tq4Mode("m72_v1")}
    ids_all, corpus_meta = corpus(tok)
    res = {"instrument": "m86_w2_teacher_forced", "version": 2, "argv": sys.argv[1:],
           "script_sha256": sha256_file(__file__), "model": MODEL, "model_snapshot": snapshot(MODEL),
           "drafter": DRAFTER, "drafter_snapshot": snapshot(DRAFTER), "k": a.k, "deployed": DEPLOYED,
           "deployed_registry": dp, "self_test_cells": cells, "mlx": mx.__version__, "fork_sha": git_sha(fork),
           "stack_sha": git_sha(stack), "corpus": corpus_meta, "corpus_tokens": len(ids_all),
           "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cache_limit": CACHE_LIMIT,
           "memory_limit": MEMORY_LIMIT, "arms": a.arms, "population": "X-conditioned continuations, all-accepted replay",
           "runs": []}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".partial.json")
    rc = 0
    for T in a.T:
        for i in range(a.prompts):
            seed = a.seed + 1000 * a.T.index(T) + i
            try:
                r = run_prompt(model, lm, tok, drafter, hooks, ids_all, T, a.gen, a.k, seed, a.arms, order_flip=i % 2 == 1)
            except Ineligible as e:
                r = {"seed": seed, "T": T, "eligible": False, "problems": [str(e)], "rows": {}}
            r["summary"] = summarize_prompt(r["rows"]) if r.get("rows") else {}
            res["runs"].append(r)
            if not r["eligible"]:
                rc = 3
            print(json.dumps({"T": T, "i": i, "eligible": r["eligible"], "problems": r["problems"],
                              "phases": r.get("phases"), "verify_routes": r.get("verify_routes"),
                              "summary": {k: v for k, v in r["summary"].items() if not isinstance(v, dict) or "mean" in v}},
                             default=str), flush=True)
            tmp.write_text(json.dumps(res))
            if rc:
                break
        if rc:
            break
    res["gate"] = gate(res["runs"])
    res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out.write_text(json.dumps(res))
    tmp.unlink(missing_ok=True)
    print(json.dumps({"gate": res["gate"]}), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
