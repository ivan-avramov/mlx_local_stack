"""M86 W4 C1a -- mechanical identity at the crossing, in-process, token ids (spec `s38 m86-w4-c1` v0.4, §C1a; the I-series
pattern of `m86_w4_identity.py`).

Per arm (V_T = `Tq4Mode("m72_v1", exact_verify_below=65536)`, X = `Tq4Mode("m72_exact")` of the W4 fork), ONE process per
arm, fresh caches per item: the shipped generate path (`mlx_vlm.generate.ar.generate_step`, MTP ON with the registry
drafter, the served TurboQuant 4 KV settings of W2, deployed sampling, the item's paired seed `sampler_seed`), the item's
frozen templated prompt (rebuilt from the C1 ids file, its token ids hashed against the frozen sha), `max_tokens` = the
item's resolved budget, stopped at the first EOS. Recorded per item: generated token ids, termination reason (`stop` = EOS,
`length` = budget) and the fork's test-only `Tq4Trace` (one record per verify block per layer: first query length, layer,
policy, route) with the emitted-token count when the record was written; grouped into blocks by Check M.

Check M (a pure function over recorded traces; every item):
  (1) every gated verify record of V_T (route d2_verify or mma) takes the gate's route for its block's first query length
      (< T: d2_verify, policy m72_exact; >= T: mma, policy m72_v1); mode-independent routes (native:*, per_query:*, fallback:*)
      are exempt and listed, not checked;
  (2) V_T's ids equal X's through the last token emitted before V_T's first gated block with first query length >= T (that
      block's entry count = first - prompt_tokens: the tokens fixed before its logits); no such block -> the complete ids
      and the termination reason;
  (3) every crossing item (X's trace holds a gated block with first >= T) has >= 1 V_T mma block.
  A (1) / (3) violation -> FAIL. A (2) violation -> that item reruns on both arms once (`run --role rerun --items ...`):
  reproduced -> FAIL, not reproduced -> INCONCLUSIVE; an instrument problem on the rerun (wrong arm route, unknown route,
  prompt mismatch, a trace without a gated block) -> INCONCLUSIVE, never a reproduced FAIL. An item whose trace holds no
  gated verify block on an arm is an instrument problem (INCONCLUSIVE), never a pass. Same-arm repeat control: V_T on the 4
  repeat items in a second process (`run --role repeat`): ids + termination identical, else INCONCLUSIVE.

  From the stack checkout that holds this script (the C1 instrument; never an arm worktree):
  PYTHONPATH=<W4 fork> .venv-bench/bin/python benchmark/spikes/m86_w4_c1_identity.py run --arm vt|x --ids <ids.json>
      --proof <proof.json> --out <file> [--role main|repeat|rerun] [--items id,id,...]
  .venv-bench/bin/python benchmark/spikes/m86_w4_c1_identity.py check --ids <ids.json> --proof <proof.json> --vt <f> --x <f>
      --vt-repeat <f> [--vt-rerun <f> --x-rerun <f>] --out <check.json>

Exit codes. run: 0 recorded (complete); 1 aborted mid-run (the partial record goes to <out>.aborted.json); 2 refused before
the model loads (out exists, ids / proof invalid, the fork is not the proof's mlx-vlm pin, --role / --items inconsistent).
check: 0 PASS; 3 FAIL; 4 INCONCLUSIVE; 5 RERUN REQUIRED ((2) violated, no rerun records given: rerun those items on both
arms, then check again); 2 refused (records not bound to this ids file / proof, wrong arm / role).
Not the served sampler (C1b is); thinking budget not enforced in-process (recorded: the position of the first </think>).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m86_w2_teacher_forced as w2  # noqa: E402

from bench import m86_w4_c1 as C1  # noqa: E402
from bench.s34_carry_over import Refused, canon, sha256_bytes, sha256_file  # noqa: E402

GATE_T = C1.GATE_T
SCHEMA_RUN = "m86-w4-c1a-run/1"
SCHEMA_CHECK = "m86-w4-c1a-check/1"
ARMS = ("vt", "x")
ROLES = ("main", "repeat", "rerun")
GATED = ("d2_verify", "mma")
EXEMPT_PREFIXES = ("native:", "per_query:", "fallback:")
EXACT_POLICY, V_POLICY = "m72_exact", "m72_v1"
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_RERUN = 0, 1, 2, 3, 4, 5
TRACE_FIELDS = ("first", "layer", "policy", "route", "emitted")


# ====================================================================================================== pure: Check M
def group_blocks(records: list) -> list:
    """Per-layer trace records -> verify blocks, in order. A block = consecutive records with one first query length
    (`lengths[0]`, identical on every layer of a block) and distinct layers; a repeated layer or a changed first starts the
    next block (first query lengths strictly increase from block to block). Records: dicts or [first, layer, policy, route,
    emitted] lists."""
    blocks, cur = [], None
    for r in records:
        if not isinstance(r, dict):
            r = dict(zip(TRACE_FIELDS, r))
        first = r.get("first")
        new = cur is None or r.get("layer") in cur["layers"] or (
            first is not None and cur["first"] is not None and first != cur["first"])
        if new:
            cur = {"first": first, "layers": [], "routes": [], "policies": [], "emitted_at_entry": r.get("emitted")}
            blocks.append(cur)
        if cur["first"] is None:
            cur["first"] = first
        cur["layers"].append(r.get("layer"))
        cur["routes"].append(r.get("route"))
        cur["policies"].append(r.get("policy"))
    return blocks


def is_exempt(route) -> bool:
    return isinstance(route, str) and route.startswith(EXEMPT_PREFIXES)


def is_gated_block(b: dict) -> bool:
    return any(r in GATED for r in b["routes"])


def gate_route(first: int, T: int) -> tuple[str, str]:
    return ("d2_verify", EXACT_POLICY) if first < T else ("mma", V_POLICY)


def check_item(vt: dict, x: dict, T: int = GATE_T) -> dict:
    """Check M on one item's two recorded traces (pure). Returns {m1, m2, m3, crossing, instrument, exempt, ...}; empty
    m1 / m3 lists and m2 None = the item passes."""
    instrument = []
    P = vt.get("prompt_tokens")
    if P != x.get("prompt_tokens") or vt.get("prompt_ids_sha256") != x.get("prompt_ids_sha256"):
        instrument.append(f"the arms ran different prompts ({P} / {x.get('prompt_tokens')})")
    vb, xb = group_blocks(vt.get("trace") or []), group_blocks(x.get("trace") or [])
    exempt = {"V_T": {}, "X": {}}
    for label, blocks in (("V_T", vb), ("X", xb)):
        for b in blocks:
            for r in b["routes"]:
                if is_exempt(r):
                    exempt[label][r] = exempt[label].get(r, 0) + 1
                elif r not in GATED:
                    instrument.append(f"{label}: unknown verify route {r!r} at first {b['first']}")
            if b["first"] is not None and isinstance(P, int) and isinstance(b.get("emitted_at_entry"), int) \
                    and b["emitted_at_entry"] > b["first"] - P:
                instrument.append(f"{label}: block at first {b['first']} entered with {b['emitted_at_entry']} tokens emitted "
                                  f"> {b['first'] - P} fixed by its first query length")
    for b in xb:
        if any(r == "mma" for r in b["routes"]):
            instrument.append(f"X took mma at first {b['first']} (not the X arm)")
    # F1: the C1 prompts sit within 128 tokens of T, so a working hook always records gated verify blocks on both arms; a
    # trace without one is an instrument problem (hook not engaged / not applied / wrong wiring), never a vacuous pass.
    for label, blocks in (("V_T", vb), ("X", xb)):
        if not any(is_gated_block(b) for b in blocks):
            instrument.append(f"{label}: the trace holds no gated verify block (d2_verify / mma) -- the trace hook did not "
                              "engage; nothing was checked")
    m1 = []
    for b in vb:
        if b["first"] is None:
            if any(r in GATED for r in b["routes"]):
                m1.append({"first": None, "reason": "gated record without a first query length"})
            continue
        want_route, want_policy = gate_route(b["first"], T)
        for layer, route, policy in zip(b["layers"], b["routes"], b["policies"]):
            if route in GATED and (route != want_route or policy != want_policy):
                m1.append({"first": b["first"], "layer": layer, "route": route, "policy": policy,
                           "expected": [want_route, want_policy]})
    crossing = any(is_gated_block(b) and b["first"] is not None and b["first"] >= T for b in xb)
    vt_mma = sum(1 for b in vb if "mma" in b["routes"])
    m3 = [] if (not crossing or vt_mma >= 1) else [f"crossing item (X has a gated block with first >= {T}) but V_T has no "
                                                     "mma block"]
    vfirst = next((b for b in vb if is_gated_block(b) and b["first"] is not None and b["first"] >= T), None)
    ids_v, ids_x = list(vt.get("ids") or []), list(x.get("ids") or [])
    if vfirst is not None and isinstance(P, int):
        n = vfirst["first"] - P
        a, c = ids_v[:n], ids_x[:n]
        cmp = {"mode": "prefix", "through": n, "first_v_block": vfirst["first"], "equal": a == c}
    else:
        a, c = ids_v, ids_x
        cmp = {"mode": "complete", "through": None, "first_v_block": None,
               "equal": a == c and vt.get("termination") == x.get("termination"),
               "termination": [vt.get("termination"), x.get("termination")]}
    if not cmp["equal"]:
        cmp["first_divergence"] = next((i for i, (p, q) in enumerate(zip(a, c)) if p != q), min(len(a), len(c)))
    m2 = None if cmp["equal"] else cmp
    return {"m1": m1, "m2": m2, "m3": m3, "comparison": cmp, "crossing": crossing, "vt_mma_blocks": vt_mma,
            "vt_blocks": len(vb), "x_blocks": len(xb), "instrument": instrument, "exempt": exempt,
            "pass": not m1 and m2 is None and not m3}


def run_problems(rec: dict, arm: str, role: str, ids_sha: str, proof_sha: str) -> list:
    p = []
    if rec.get("schema") != SCHEMA_RUN:
        return [f"{arm}/{role}: schema {rec.get('schema')!r}"]
    if rec.get("arm") != arm or rec.get("role") != role:
        p.append(f"record is {rec.get('arm')}/{rec.get('role')}, expected {arm}/{role}")
    b = rec.get("bindings") or {}
    if b.get("ids_sha256") != ids_sha or b.get("proof_sha256") != proof_sha or b.get("gate_t") != GATE_T:
        p.append(f"{arm}/{role}: bound to another ids file / proof / T")
    return p


def check(ids_doc: dict, runs: dict, T: int = GATE_T) -> dict:
    """The C1a outcome from the run records (pure). `runs`: {("vt"|"x", "main"|"repeat"|"rerun"): record or None}."""
    fail, inc, rerun_required = [], [], []
    want = [i["id"] for i in ids_doc["items"]]
    main = {arm: (runs.get((arm, "main")) or {}).get("items") or {} for arm in ARMS}
    for arm in ARMS:
        rec = runs.get((arm, "main"))
        if rec is None:
            inc.append(f"evidence incomplete: no {arm} main run")
            continue
        missing = [i for i in want if i not in main[arm] or (main[arm][i] or {}).get("error")]
        if missing or rec.get("status") != "complete":
            inc.append(f"evidence incomplete: {arm} main run {rec.get('status')!r}, {len(missing)} item(s) missing / "
                       f"errored {missing[:5]}")
    per, m2_items, exempt = {}, [], {"V_T": {}, "X": {}}
    for iid in want:
        v, x = main["vt"].get(iid), main["x"].get(iid)
        if not v or not x or v.get("error") or x.get("error"):
            continue
        r = check_item(v, x, T)
        per[iid] = r
        for lab in exempt:
            for k, n in r["exempt"][lab].items():
                exempt[lab][k] = exempt[lab].get(k, 0) + n
        if r["m1"]:
            fail.append(f"(1) {iid}: {len(r['m1'])} gated record(s) off the gate's route, first {r['m1'][0]}")
        if r["m3"]:
            fail.append(f"(3) {iid}: {r['m3'][0]}")
        if r["instrument"]:
            inc.append(f"instrument {iid}: {r['instrument'][:3]}")
        if r["m2"] is not None:
            m2_items.append(iid)
    reruns = {}
    vr, xr = runs.get(("vt", "rerun")), runs.get(("x", "rerun"))
    for iid in m2_items:
        rv, rx = ((vr or {}).get("items") or {}).get(iid), ((xr or {}).get("items") or {}).get(iid)
        if not rv or not rx or rv.get("error") or rx.get("error"):
            rerun_required.append(iid)
            continue
        rr = check_item(rv, rx, T)
        reruns[iid] = rr
        if rr["instrument"]:
            # S4: an invalid rerun (wrong arm route, unknown route, prompt mismatch, empty trace) shows nothing about the
            # fork: the item is INCONCLUSIVE, never a reproduced FAIL.
            inc.append(f"(2) {iid}: instrument problem on the rerun, nothing reproduced or not: {rr['instrument'][:3]}")
            continue
        if rr["m1"]:
            fail.append(f"(1) {iid} rerun: {rr['m1'][0]}")
        if rr["m3"]:
            fail.append(f"(3) {iid} rerun: {rr['m3'][0]}")
        if rr["m2"] is not None:
            fail.append(f"(2) {iid}: reproduced on the rerun (first divergence {rr['m2'].get('first_divergence')})")
        else:
            inc.append(f"(2) {iid}: not reproduced on the rerun (unstable)")
    if rerun_required:
        inc.append(f"(2) violated on {rerun_required}: rerun both arms once (run --role rerun --items "
                   f"{','.join(rerun_required)})")
    rep = runs.get(("vt", "repeat"))
    repeat = {"items": list(ids_doc["repeat_items"]), "mismatch": [], "status": "missing" if rep is None else "ok"}
    if rep is None:
        inc.append("evidence incomplete: no V_T repeat-control run")
    else:
        for iid in ids_doc["repeat_items"]:
            a, b = (rep.get("items") or {}).get(iid), main["vt"].get(iid)
            if not a or not b or a.get("error") or b.get("error") or a.get("ids") != b.get("ids") \
                    or a.get("termination") != b.get("termination"):
                repeat["mismatch"].append(iid)
        if repeat["mismatch"]:
            repeat["status"] = "mismatch"
            inc.append(f"same-arm repeat control (V_T twice) differs on {repeat['mismatch']} (the instrument is unstable)")
    verdict = ("FAIL" if fail else "RERUN_REQUIRED" if rerun_required else "INCONCLUSIVE" if inc else "PASS")
    return {"verdict": verdict, "fail": fail, "inconclusive": inc, "rerun_required": rerun_required, "per_item": per,
            "reruns": reruns, "repeat_control": repeat, "exempt_routes": exempt,
            "crossing_items": sorted(i for i, r in per.items() if r["crossing"]),
            "n_items": len(want), "n_checked": len(per)}


def fork_problems(fork_sha: str, proof: dict) -> list:
    pin = (proof.get("gitlinks") or {}).get("src/mlx-vlm")
    return [] if fork_sha == pin else [f"mlx_vlm resolves to a fork at {str(fork_sha)[:12]}, the proof pins "
                                       f"src/mlx-vlm {str(pin)[:12]} (PYTHONPATH=<the W4 fork>)"]


def item_selection(ids_doc: dict, role: str, items_arg: str | None) -> list:
    want = [i["id"] for i in ids_doc["items"]]
    if role == "main":
        if items_arg:
            raise Refused("--items applies to --role repeat / rerun only (the main run covers all 72 items)")
        return want
    if role == "repeat":
        if items_arg and items_arg.split(",") != list(ids_doc["repeat_items"]):
            raise Refused("the repeat control runs exactly the ids file's repeat_items")
        return list(ids_doc["repeat_items"])
    sel = [s for s in (items_arg or "").split(",") if s]
    if not sel or not set(sel) <= set(want):
        raise Refused("--role rerun needs --items: ids file items")
    return sel


# ======================================================================================================== GPU: run
def _id_values(v) -> list:
    """F4: a tokenizer's EOS attribute as a list of ints -- None, a single int (the real tokenizer's `eos_token_ids`), or an
    iterable of ints."""
    if v is None:
        return []
    if isinstance(v, int) and not isinstance(v, bool):
        return [v]
    return [int(x) for x in v]


def eos_ids(tok) -> list:
    """The EOS ids (also C1d's, imported): `eos_token_ids` and `eos_token_id`, each an int or an iterable, plus
    `<|im_end|>`."""
    out = set(_id_values(getattr(tok, "eos_token_ids", None)))
    out.update(_id_values(getattr(tok, "eos_token_id", None)))
    try:
        im_end = tok.convert_tokens_to_ids("<|im_end|>")
        if isinstance(im_end, int) and im_end >= 0 and im_end != getattr(tok, "unk_token_id", None):
            out.add(im_end)
    except (AttributeError, KeyError, ValueError, TypeError):
        pass
    return sorted(out)


def think_close_id(tok):
    try:
        t = tok.convert_tokens_to_ids("</think>")
        return t if isinstance(t, int) and t >= 0 and t != getattr(tok, "unk_token_id", None) else None
    except (AttributeError, KeyError, ValueError, TypeError):
        return None


def generate_item(model, drafter, hook, t4, tok, item, pids, sampling, eos, close_id):
    import mlx.core as mx
    from mlx_vlm import tq4_fast
    from mlx_vlm.generate import ar

    class C1Trace(t4.Tq4Trace):
        emitted = 0

        def record(self, cache, lengths, policy, route):
            super().record(cache, lengths, policy, route)
            self.records[-1]["emitted"] = self.emitted

    w2.reset_request_state(model.language_model)
    trace = C1Trace()
    hook.trace = trace
    kw = {k: sampling[k] for k in ("temperature", "top_p", "top_k", "min_p")}
    if sampling.get("presence_penalty"):
        kw["presence_penalty"] = sampling["presence_penalty"]
    c0 = tq4_fast.route_counts()
    t0 = time.perf_counter()
    ids, term = [], "length"
    try:
        for t, _ in ar.generate_step(mx.array(pids)[None], model, None, None,
                                     max_tokens=item["budget"]["resolved_max_tokens"], prefill_step_size=w2.CHUNK,
                                     draft_model=drafter, draft_kind="mtp", seed=item["sampler_seed"], **w2.KV, **kw):
            ids.append(int(t))
            trace.emitted = len(ids)
            if ids[-1] in eos:
                term = "stop"
                break
    finally:
        hook.trace = None
    mx.clear_cache()
    recs = [[r["first"], r["layer"], r["policy"], r["route"], r.get("emitted")] for r in trace.records]
    return {"ids": ids, "termination": term, "completion_tokens": len(ids), "trace": recs,
            "think_close_at": ids.index(close_id) if close_id is not None and close_id in ids else None,
            "route_counts": w2.route_delta(c0), "seconds": round(time.perf_counter() - t0, 1)}


def cmd_run(a) -> int:
    out = Path(a.out)
    try:
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists (a run record is never overwritten)")
        if a.arm not in ARMS or a.role not in ROLES:
            raise Refused(f"--arm {a.arm!r} --role {a.role!r}")
        if a.role == "repeat" and a.arm != "vt":
            raise Refused("the repeat control runs on V_T")
        ids_doc, ids_sha = C1.load_ids(a.ids)
        proof, proof_sha = C1.load_json_sha(a.proof)
        if proof.get("base") != ids_doc.get("base"):
            raise Refused("the ids file and the proof are on different stack bases")
        sel = item_selection(ids_doc, a.role, a.items)
        dp = w2.deployed_params()
        if any(dp[k] != ids_doc["sampling"].get(k) for k in dp):
            raise Refused(f"the registry's deployed sampling {dp} != the ids file's {ids_doc['sampling']}")
        import mlx_vlm
        fork = Path(mlx_vlm.__file__).resolve().parents[1]
        fork_sha = w2.git_sha(fork)
        bad = fork_problems(fork_sha, proof)
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError, KeyError, w2.Ineligible) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED

    import mlx.core as mx
    mx.set_cache_limit(w2.CACHE_LIMIT)
    mx.set_memory_limit(w2.MEMORY_LIMIT)
    from mlx_vlm import tq4_attention as t4
    from mlx_vlm.speculative.drafters import load_drafter
    from mlx_vlm.utils import load

    by = C1.items_by_id(ids_doc)
    kwt = ids_doc["calibration"]["template_kwargs"]
    rec = {"schema": SCHEMA_RUN, "part": "C1a", "arm": a.arm, "role": a.role, "items_selected": sel,
           "bindings": C1.bindings(proof, proof_sha, ids_sha), "argv": sys.argv[1:], "script_sha256": sha256_file(__file__),
           "w2_sha256": sha256_file(w2.__file__), "c1_sha256": sha256_file(C1.__file__), "fork_dir": fork.name,
           "fork_sha": fork_sha, "stack_head": w2.git_sha(Path(__file__).resolve().parents[2]), "model": w2.MODEL,
           "drafter": w2.DRAFTER, "kv": w2.KV, "sampling": ids_doc["sampling"], "mlx": mx.__version__,
           "generate_path": "mlx_vlm.generate.ar.generate_step (MTP ON, draft_kind mtp), stop at the first EOS",
           "thinking_budget": "not enforced in-process (recorded: think_close_at)", "started": time.strftime(
               "%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "status": "running", "items": {}}
    partial = out.with_suffix(".partial.json")
    try:
        model, processor = load(w2.MODEL)
        tok = getattr(processor, "tokenizer", processor)
        drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
        rec.update(model_snapshot=w2.snapshot(w2.MODEL), drafter_snapshot=w2.snapshot(w2.DRAFTER))
        base_mode = C1.W.ARM_MODE[a.arm]
        rec["self_test_cells"] = w2.stamp(model, base_mode)
        hook = t4.Tq4Mode("m72_v1", exact_verify_below=GATE_T) if a.arm == "vt" else t4.Tq4Mode("m72_exact")
        t4.apply_to_model(model, hook)
        rec["hook"] = {"name": hook.name, "exact_verify_below": hook.exact_verify_below}
        eos, close_id = set(eos_ids(tok)), think_close_id(tok)
        rec["eos_ids"], rec["think_close_id"] = sorted(eos), close_id
        for iid in sel:
            it = by[iid]
            msgs = C1.item_messages(ids_doc, it)
            pids = C1.template_ids(tok, msgs, kwt)
            if len(pids) != it["prompt_tokens"] or C1.ids_sha(pids) != it["prompt_ids_sha256"]:
                rec["items"][iid] = {"error": f"templated prompt {len(pids)} tokens / sha differ from the frozen "
                                              f"{it['prompt_tokens']} (never substituted)"}
                continue
            r = generate_item(model, drafter, hook, t4, tok, it, pids, ids_doc["sampling"], eos, close_id)
            r.update(prompt_tokens=len(pids), prompt_ids_sha256=C1.ids_sha(pids), sampler_seed=it["sampler_seed"],
                     task=it["task"], budget=it["budget"], ids_sha256=sha256_bytes(canon(r["ids"])))
            rec["items"][iid] = r
            print(json.dumps({"item": iid, "arm": a.arm, "termination": r["termination"], "tokens": len(r["ids"]),
                              "routes": r["route_counts"], "seconds": r["seconds"]}), flush=True)
            partial.write_text(json.dumps(rec))
        rec["status"] = "complete"
    except Exception as e:  # noqa: BLE001 -- recorded, never a verdict
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
    rec["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    dest = out if rec["status"] == "complete" else out.with_name(out.name + ".aborted.json")
    C1.write_new(dest, rec)
    partial.unlink(missing_ok=True)
    return EXIT_PASS if rec["status"] == "complete" else EXIT_ABORT


def cmd_check(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        ids_doc, ids_sha = C1.load_ids(a.ids, rebuild=False)
        proof, proof_sha = C1.load_json_sha(a.proof)
        runs, shas, bad = {}, {}, []
        for (arm, role), path in ((("vt", "main"), a.vt), (("x", "main"), a.x), (("vt", "repeat"), a.vt_repeat),
                                  (("vt", "rerun"), a.vt_rerun), (("x", "rerun"), a.x_rerun)):
            if not path:
                runs[(arm, role)] = None
                continue
            rec, sha = C1.load_json_sha(path)
            bad += run_problems(rec, arm, role, ids_sha, proof_sha)
            runs[(arm, role)], shas[f"{arm}/{role}"] = rec, sha
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    res = check(ids_doc, runs)
    doc = {"schema": SCHEMA_CHECK, "part": "C1a", "bindings": C1.bindings(proof, proof_sha, ids_sha), "run_sha256": shas,
           "script_sha256": sha256_file(__file__), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **res}
    C1.write_new(out, doc)
    print(json.dumps({k: res[k] for k in ("verdict", "fail", "inconclusive", "rerun_required", "crossing_items")}))
    return {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "RERUN_REQUIRED": EXIT_RERUN}[res["verdict"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m86_w4_c1_identity", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--arm", required=True, choices=ARMS)
    p.add_argument("--role", default="main", choices=ROLES)
    p.add_argument("--items", default=None)
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("--ids", required=True)
    p.add_argument("--proof", required=True)
    p.add_argument("--vt", required=True)
    p.add_argument("--x", required=True)
    p.add_argument("--vt-repeat", default=None)
    p.add_argument("--vt-rerun", default=None)
    p.add_argument("--x-rerun", default=None)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"run": cmd_run, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
