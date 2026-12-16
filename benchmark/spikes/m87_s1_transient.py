"""M87 stage 1 I1 -- the conversion transient (criterion 2) and the same-checkpoint identity (criterion 3(b)), in-process,
on the stage 1 fork (`PYTHONPATH=<the m87/s1 mlx-vlm fork>`), V (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`) loaded from its
registry settings (TQ4 KV, `tq4_attention m72_v1` with `exact_verify_below 65536`, MTP drafter) and, for the second layout, the
same weights with a native-fp16 KV layout. Spec `m87-s1 measure` v0.2 §I1.

Order (`run`): (0) the allocator calibration on the pinned MLX BEFORE any weights load -- a known-value allocate / reset /
free / clear sequence (A2a: a reset peak reads 0 and an allocation raises it to the ABSOLUTE active bytes; a free moves bytes
to the allocator cache; a clear empties it) and a resident spike invisible at both window edges that the threshold readout
(`MemoryWindows`' `resident_bound`, the field I3 gates) must catch; a failing calibration stops the run (VOID, rc 5): the
readout is redefined before the run, I3's gate is void. (1) Per cell (layout tq4 / fp16 x boundary ~32K / 128K / 255K): a
real prefill of the frozen prompt into a full-floor slot (262 144 tokens), the master compact checkpoint (today's
`_clone_prompt_cache_for_apc(..., compact=True)`: an independent materialised hybrid checkpoint -- KV, recurrent state and
metadata at the cut; separate prefills per cut), the slot released; per-layer bytes computed BY THIS INSTRUMENT from the
cache objects (every reachable array's nbytes, never the candidate's allowance). (2) The known positive first: today's
whole-cache restore `_clone_prompt_cache_for_apc(copy, min_capacity_tokens=262144)`, the source retained through clone and
evaluation and unlinked inside the window, same readout; if its peak does not exceed the expansion bound by more than half the
summed source layers the instrument is VOID and the run stops (rc 5). (3) The four served conversions through the pool's
served path (`SerialSlotPool.compact_slot` / `SerialSlotPool._expand`, inside `begin_request` / `MemoryWindows` as a request
runs them), each on copies made outside the window: compaction with release; expansion of the parked entry it produced;
scope 2's compaction that keeps the slot; expansion of an interior checkpoint. After each window: `gc` + `mx.clear_cache()`,
the active drop and the expected ownership (which objects still hold the source). (4) 3(b) at the tq4 ~128K cut: OLD code
(the whole-cache clone) and NEW code (the pool's expansion of a parked copy) each restore an independent copy of the master;
used packed KV, recurrent state, metadata, offsets and floor compared tensor for tensor; then one continuation per restore
with deployed sampling, the same seed and MTP engaged: TOKEN IDS compared.

Verdict (`analyze`, pure), M = 64 MiB, per spec criterion 2:
  expansion of a parked entry   peak <= end_active + largest released layer + M;  end - start <= sum(floor_i - compact_i) + M
  compaction (release)          peak <= start_active + largest allocated layer + M; start - end >= sum(floor_i - compact_i) - M
  keeps its source (interior expansion; scope-2 compaction)
                                peak <= end_active + largest allocated layer + M;  end - start <= destination bytes + M
  every kind                    after the window and mx.clear_cache(): active falls by at most M; ownership as expected
VOID: calibration not PASS, or a known positive not exceeding its bound by > half the summed source layers. FAIL: any bound,
drop or ownership violation, a failed conversion (incl. one that returned nothing), a 3(b) structural difference (never
dropped, whatever the ids), 3(b) continuation ids that differ, or that are missing on a completed run (incl. a NEW expansion
that returned nothing). INCONCLUSIVE: a missing cell (incl. a subset smoke), a failed fence, an incomplete run, 3(b) not
recorded (an instrument fault before the comparison).

  PYTHONPATH=<m87/s1 fork> .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py freeze --proof <served proof.json>
      --out <fixtures.json>
  PYTHONPATH=<m87/s1 fork> .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py run --proof <p> --fixtures <f>
      --out <run.json> [--layouts tq4,fp16] [--boundaries 32k,128k,255k]
  .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py analyze --fixtures <f> --run <run.json> --out <verdict.json>

Exit codes. freeze: 0 written; 2 refused. run: 0 complete; 5 VOID (calibration failed or a known positive void: the run
stopped, the record says where); 1 aborted mid-run (-> <out>.aborted.json); 2 refused before any GPU work (out exists, the
fork is not the proof's new mlx-vlm pin, fixtures invalid). analyze: 0 PASS; 3 FAIL; 4 INCONCLUSIVE; 5 VOID; 2 refused.

Values chosen here: boundaries 32 768 / 131 072 / 255 000 templated tokens (the checkpoint holds all but the last prompt token,
fed as the continuation's first input); SEED 8710 (prompt slices), CONT_SEED 8711, CONT_TOKENS 256; the 3(b) cut tq4 / 128k;
calibration KNOWN 256 MiB, SPIKE 1 GiB, tolerance 16 MiB; MLX memory limit 100 GiB, cache limit 4 GiB outside windows (the
pool holds it at its 1 GiB reserve inside, as served); the pool limit 100 GiB (the bounds are relative, never the threshold).
"""
from __future__ import annotations

import argparse
import gc
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench.s34_carry_over import Refused, canon, sha256_bytes, sha256_file  # noqa: E402

MIB = 1 << 20
M = 64 * MIB
CAP = 262_144
BOUNDARIES = {"32k": 32_768, "128k": 131_072, "255k": 255_000}
LAYOUTS = ("tq4", "fp16")
KINDS = ("compact_release", "expand_parked", "compact_keep", "expand_interior")
KIND_PATH = {"compact_release": "SerialSlotPool.compact_slot(release=True)", "compact_keep":
             "SerialSlotPool.compact_slot(release=False)", "expand_parked": "SerialSlotPool._expand (parked: moved)",
             "expand_interior": "SerialSlotPool._expand (interior checkpoint: copied)"}
KIND_WINDOW = {"compact_release": "compact", "compact_keep": "compact", "expand_parked": "restore",
               "expand_interior": "restore"}
EXPECTED_OWNERSHIP = {"compact_release": {"slot_in_pool": False, "slot_cache_none": True, "parked_present": True},
                      "compact_keep": {"slot_in_pool": True, "slot_cache_none": False, "parked_present": True},
                      "expand_parked": {"entry_in_store": False, "entry_layers_empty": True},
                      "expand_interior": {"entry_in_store": True, "entry_layers_intact": True}}
SEED, CONT_SEED, CONT_TOKENS = 8710, 8711, 256
ID_CELL = ("tq4", "128k")
KNOWN, SPIKE, TOL = 256 * MIB, 1 << 30, 16 * MIB
MEMORY_LIMIT, CACHE_LIMIT = 100 << 30, 4 << 30
EXTRA_HASH = 0x87
SCHEMA_FIXTURES = "m87-s1-i1-fixtures/1"
SCHEMA_RUN = "m87-s1-i1-run/1"
SCHEMA_VERDICT = "m87-s1-i1-verdict/1"
TOKENIZER = "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_VOID = 0, 1, 2, 3, 4, 5
VERDICT_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "VOID": EXIT_VOID}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_new(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x") as f:
        f.write(json.dumps(doc, indent=1) + "\n")


def load_json_sha(path) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    return json.loads(raw), sha256_bytes(raw)


def combine(vs) -> str:
    vs = list(vs)
    return "VOID" if "VOID" in vs else "FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS"


# ============================================================================================ pure: sizes and equality
def is_array(v) -> bool:
    """An array-like leaf (mx.array, or a test fake): has `nbytes`, `dtype` and `shape`."""
    return hasattr(v, "nbytes") and hasattr(v, "dtype") and hasattr(v, "shape") and not isinstance(v, type)


def _children(v):
    if isinstance(v, dict):
        return list(v.items())
    if isinstance(v, (list, tuple)):
        return list(enumerate(v))
    if hasattr(v, "__dict__") and not isinstance(v, type):
        return [(k, x) for k, x in vars(v).items() if not k.startswith("__") and not callable(x)]
    slots = getattr(type(v), "__slots__", ())
    return [(k, getattr(v, k)) for k in ([slots] if isinstance(slots, str) else slots) if hasattr(v, k)]


def array_bytes(obj, seen: set | None = None) -> int:
    """Every distinct array reachable from `obj` (lists, tuples, dicts, object attributes): the sum of their nbytes. The
    instrument's own sizing of a cache layer, independent of the candidate's `cache_nbytes`."""
    seen = set() if seen is None else seen
    if id(obj) in seen or obj is None or isinstance(obj, (str, bytes, int, float, bool)):
        return 0
    seen.add(id(obj))
    if is_array(obj):
        return int(obj.nbytes)
    return sum(array_bytes(x, seen) for _, x in _children(obj))


def layer_bytes(layers) -> list:
    return [array_bytes(x) for x in layers]


def deep_diff(a, b, eq, *, used=None, path="", out=None, seen=None, offset=None) -> list:
    """Structural / tensor differences between two restored caches. Arrays: dtype, shape (the floor) and `eq` (bytes); a
    difference only beyond the used rows (`used(a, b, offset)` True) is a tail difference, reported, not counted. Scalars
    (offsets, codec metadata) by equality; objects by type and attributes."""
    out = [] if out is None else out
    seen = set() if seen is None else seen
    key = (id(a), id(b))
    if key in seen:
        return out
    seen.add(key)
    if is_array(a) or is_array(b):
        if not (is_array(a) and is_array(b)):
            out.append({"path": path, "what": "array vs non-array"})
        elif str(a.dtype) != str(b.dtype) or tuple(a.shape) != tuple(b.shape):
            out.append({"path": path, "what": f"dtype / shape {a.dtype}{tuple(a.shape)} vs {b.dtype}{tuple(b.shape)}"})
        elif not eq(a, b):
            if used is not None and offset is not None and used(a, b, offset):
                out.append({"path": path, "what": "tail beyond the used rows", "tail_only": True})
            else:
                out.append({"path": path, "what": "tensor bytes"})
        return out
    if type(a) is not type(b):
        out.append({"path": path, "what": f"type {type(a).__name__} vs {type(b).__name__}"})
        return out
    if isinstance(a, (list, tuple)) and len(a) != len(b):
        out.append({"path": path, "what": f"length {len(a)} vs {len(b)}"})
        return out
    ca, cb = _children(a), _children(b)
    if not ca and not cb:
        if a != b:
            out.append({"path": path, "what": f"value {a!r} vs {b!r}"[:200]})
        return out
    da, db = dict(ca), dict(cb)
    if set(da) != set(db):
        out.append({"path": path, "what": f"attributes {sorted(map(str, set(da) ^ set(db)))[:6]}"})
    off = getattr(a, "offset", offset) if isinstance(getattr(a, "offset", None), int) else offset
    for k in sorted(set(da) & set(db), key=str):
        deep_diff(da[k], db[k], eq, used=used, path=f"{path}/{k}", out=out, seen=seen, offset=off)
    return out


# =========================================================================================== pure: verdict functions
def calibration_verdict(cal) -> dict:
    """The allocator calibration from its raw readings (A2a + the edge-invisible spike)."""
    if not isinstance(cal, dict) or not isinstance(cal.get("readings"), dict) or not isinstance(cal.get("spike"), dict):
        return {"verdict": "FAIL", "fail": ["no calibration readings"]}
    r, s = cal["readings"], cal["spike"]
    need = ("a0", "c0", "p_reset", "a1", "p1", "p_reset2", "a2", "c2", "c3")
    if any(not isinstance(r.get(k), int) for k in need):
        return {"verdict": "FAIL", "fail": [f"readings incomplete: {sorted(k for k in need if not isinstance(r.get(k), int))}"]}
    known = cal.get("known_bytes", KNOWN)
    spike = cal.get("spike_bytes", SPIKE)
    tol = cal.get("tolerance_bytes", TOL)
    fail = []
    if r["p_reset"] != 0 or r["p_reset2"] != 0:
        fail.append(f"A2a: a reset peak reads {r['p_reset']} / {r['p_reset2']} (need 0)")
    if abs(r["a1"] - r["a0"] - known) > tol:
        fail.append(f"known allocation moved active by {r['a1'] - r['a0']} (need {known} +- {tol})")
    if abs(r["p1"] - r["a1"]) > tol:
        fail.append(f"A2a: the peak after reset + allocation reads {r['p1']}, active is {r['a1']} (need the absolute active)")
    if abs(r["a2"] - r["a0"]) > tol:
        fail.append(f"free: active {r['a2']} did not return to {r['a0']}")
    if r["c2"] < r["c0"] + known - tol:
        fail.append(f"free: allocator cache {r['c2']} did not take the freed {known}")
    if r["c3"] > r["c0"] + tol:
        fail.append(f"clear: allocator cache {r['c3']} did not empty to {r['c0']}")
    w = s.get("window") or {}
    keys = ("start_active", "start_cache", "end_active", "end_cache", "peak", "resident_bound")
    if any(not isinstance(w.get(k), int) for k in keys) or w.get("fence_failed"):
        fail.append("spike window unreadable (a field missing or a failed fence)")
    else:
        st, en = w["start_active"] + w["start_cache"], w["end_active"] + w["end_cache"]
        if abs(en - st) > tol:
            fail.append(f"the spike is visible at an edge (start total {st}, end total {en}): not an edge-invisible spike")
        if w["peak"] < w["start_active"] + spike - tol:
            fail.append(f"window peak {w['peak']} missed the spike (start active {w['start_active']} + {spike})")
        if w["resident_bound"] < st + spike - tol:
            fail.append(f"the threshold readout (resident_bound {w['resident_bound']}) missed the edge-invisible spike "
                        f"(start total {st} + {spike}): I3's gate would be void")
    return {"verdict": "FAIL" if fail else "PASS", "fail": fail}


def known_positive_verdict(kp) -> dict:
    """Today's whole-cache restore must exceed the expansion peak bound by more than half its summed source layers."""
    w = (kp or {}).get("window") or {}
    src = (kp or {}).get("source_layers")
    if not isinstance(src, list) or not src or any(not isinstance(w.get(k), int) for k in ("peak", "end_active")):
        return {"void": True, "reason": "known positive unreadable"}
    bound = w["end_active"] + max(src) + M
    excess = w["peak"] - bound
    need = sum(src) / 2
    return {"void": not excess > need, "bound": bound, "excess": excess, "need": need,
            "reason": None if excess > need else f"peak exceeds the expansion bound by {excess} <= half the source {need}"}


def trial_checks(kind: str, t: dict) -> dict:
    """Spec criterion 2 bounds on one served conversion window (bytes from the instrument's own layer sizes)."""
    w = t.get("window") or {}
    src, dst = t.get("source_layers"), t.get("dest_layers")
    fail, inc = [], []
    if "dest_layers" in t and dst is None:
        # the conversion ran and returned nothing (no destination): a candidate FAIL, never an unreadable record
        fail.append(f"the conversion returned nothing (no destination; returned={t.get('returned')!r}, outcome "
                    f"{w.get('outcome')!r}, {w.get('reason')})")
        return {"verdict": "FAIL", "fail": fail, "inconclusive": [], "bounds": {}, "margins": {}}
    need = ("start_active", "end_active", "peak")
    if any(not isinstance(w.get(k), int) for k in need) or not isinstance(src, list) or not isinstance(dst, list) \
            or not src or len(src) != len(dst):
        return {"verdict": "INCONCLUSIVE", "fail": [], "inconclusive": ["window / layer sizes unreadable"]}
    if w.get("fence_failed"):
        inc.append("the window's fence failed (readout unusable)")
    if w.get("kind") != KIND_WINDOW[kind]:
        fail.append(f"window kind {w.get('kind')!r} (need {KIND_WINDOW[kind]})")
    if w.get("outcome") != "done":
        fail.append(f"conversion outcome {w.get('outcome')!r} ({w.get('reason')})")
    sa, ea, pk = w["start_active"], w["end_active"], w["peak"]
    bounds = {}
    if kind == "expand_parked":
        delta = sum(dst) - sum(src)
        bounds = {"peak_max": ea + max(src) + M, "growth_max": delta + M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > end active + largest released + M = {bounds['peak_max']}")
        if ea - sa > bounds["growth_max"]:
            fail.append(f"end - start {ea - sa} > sum(floor - compact) + M = {bounds['growth_max']}")
    elif kind == "compact_release":
        delta = sum(src) - sum(dst)
        bounds = {"peak_max": sa + max(dst) + M, "drop_min": delta - M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > start active + largest allocated + M = {bounds['peak_max']}")
        if sa - ea < bounds["drop_min"]:
            fail.append(f"start - end {sa - ea} < sum(floor - compact) - M = {bounds['drop_min']}")
    else:   # keeps its source: expand_interior, compact_keep
        bounds = {"peak_max": ea + max(dst) + M, "growth_max": sum(dst) + M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > end active + largest allocated + M = {bounds['peak_max']}")
        if ea - sa > bounds["growth_max"]:
            fail.append(f"end - start {ea - sa} > destination bytes + M = {bounds['growth_max']}")
    pc = t.get("post_clear_active")
    if not isinstance(pc, int):
        inc.append("no post-clear active reading")
    elif ea - pc > M:
        fail.append(f"after the window and mx.clear_cache() active fell by {ea - pc} > M (a leaked source)")
    own, want = t.get("ownership"), EXPECTED_OWNERSHIP[kind]
    if not isinstance(own, dict):
        inc.append("no ownership record")
    else:
        bad = {k: own.get(k) for k, v in want.items() if own.get(k) is not v}
        if bad:
            fail.append(f"ownership {bad} (expected {want})")
    if t.get("path") != KIND_PATH[kind]:
        fail.append(f"exercised through {t.get('path')!r}, not the pool's served path {KIND_PATH[kind]!r}")
    margins = {k: (v - pk if k == "peak_max" else v - (ea - sa) if k == "growth_max" else (sa - ea) - v)
               for k, v in bounds.items()}
    return {"verdict": "FAIL" if fail else "INCONCLUSIVE" if inc else "PASS", "fail": fail, "inconclusive": inc,
            "bounds": bounds, "margins": margins}


def identity_verdict(ident, *, completed: bool = True) -> dict:
    """3(b). INCONCLUSIVE only for an instrument fault before the comparison (nothing recorded, or the run did not complete
    before the continuations); a counted structural difference is a FAIL whatever the ids; on a completed run, missing
    continuation ids (incl. a NEW expansion that returned nothing) are a FAIL."""
    if not isinstance(ident, dict) or not isinstance(ident.get("structure"), list) or not isinstance(ident.get("ids"), dict):
        return {"verdict": "INCONCLUSIVE", "reason": "3(b) not recorded", "fail": []}
    counted = [d for d in ident["structure"] if not d.get("tail_only")]
    ids = ident["ids"]
    fail = []
    if counted:
        fail.append(f"{len(counted)} structural / tensor difference(s), first {counted[0]}")
    if not (isinstance(ids.get("old"), list) and isinstance(ids.get("new"), list)) or not ids["old"]:
        if fail:
            return {"verdict": "FAIL", "fail": fail + ["continuation ids missing"],
                    "tail_only": len(ident["structure"]) - len(counted)}
        if completed:
            return {"verdict": "FAIL", "fail": ["continuation token ids missing on a completed run"],
                    "tail_only": len(ident["structure"]) - len(counted)}
        return {"verdict": "INCONCLUSIVE", "reason": "continuation ids missing (the run did not complete)", "fail": fail}
    if ids["old"] != ids["new"]:
        i = next((k for k, (p, q) in enumerate(zip(ids["old"], ids["new"])) if p != q), min(len(ids["old"]), len(ids["new"])))
        fail.append(f"continuation token ids differ (first divergence {i})")
    return {"verdict": "FAIL" if fail else "PASS", "fail": fail, "tail_only": len(ident["structure"]) - len(counted)}


def planned_cells() -> list:
    return [(lay, b) for lay in LAYOUTS for b in BOUNDARIES]


def analyze(run: dict) -> dict:
    out = {"calibration": calibration_verdict(run.get("calibration")), "cells": {}, "inconclusive": [], "fail": []}
    if out["calibration"]["verdict"] != "PASS":
        out["verdict"] = "VOID"
        out["void"] = ["allocator calibration: " + "; ".join(out["calibration"]["fail"])]
        return out
    void = []
    cells = {(c.get("layout"), c.get("boundary_id")): c for c in run.get("cells") or []}
    for key in planned_cells():
        c = cells.get(key)
        name = f"{key[0]}/{key[1]}"
        if c is None:
            out["inconclusive"].append(f"{name}: cell not run")
            continue
        kp = known_positive_verdict(c.get("known_positive"))
        res = {"known_positive": kp, "trials": {}}
        if kp["void"]:
            void.append(f"{name}: known positive void ({kp['reason']})")
            out["cells"][name] = res
            continue
        for kind in KINDS:
            t = (c.get("trials") or {}).get(kind)
            if t is None:
                out["inconclusive"].append(f"{name}: {kind} not run")
                continue
            r = trial_checks(kind, t)
            res["trials"][kind] = r
            out["fail"] += [f"{name} {kind}: {x}" for x in r["fail"]]
            out["inconclusive"] += [f"{name} {kind}: {x}" for x in r["inconclusive"]]
        out["cells"][name] = res
    out["identity_3b"] = identity_verdict(run.get("identity_3b"), completed=run.get("status") == "complete")
    if out["identity_3b"]["verdict"] == "FAIL":
        out["fail"] += [f"3(b): {x}" for x in out["identity_3b"]["fail"]]
    elif out["identity_3b"]["verdict"] == "INCONCLUSIVE":
        out["inconclusive"].append(f"3(b): {out['identity_3b'].get('reason')}")
    if run.get("status") != "complete":
        out["inconclusive"].append(f"run status {run.get('status')!r}")
    out["void"] = void
    out["verdict"] = "VOID" if void else "FAIL" if out["fail"] else "INCONCLUSIVE" if out["inconclusive"] else "PASS"
    return out


# ================================================================================================= fixtures (freeze)
def sized_prompt(tok, ids_all: list, seed: int, target: int) -> tuple[list, int]:
    """C1's construction (`m86_w4_c1_drift.fixture_prompt`, generalised to a target): a seeded corpus slice in the
    `Here is some code` wrapper, chat template with thinking on, one correction step on the slice length."""
    rng = random.Random(f"{seed}-{target}")
    L = target - 64
    if len(ids_all) < L + 400:
        raise Refused(f"corpus holds {len(ids_all)} tokens, a {target} prompt needs {L + 400}")
    off = rng.randint(0, len(ids_all) - L - 200)

    def build(n):
        code = tok.decode(ids_all[off: off + n])
        msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify "
                                            "any bugs."}]
        return list(tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False,
                                                       enable_thinking=True)))
    pids = build(L)
    pids = build(L + (target - len(pids)))
    return pids, off


def fixtures_problems(doc: dict, proof_sha: str | None = None) -> list:
    p = []
    if doc.get("schema") != SCHEMA_FIXTURES:
        return [f"schema {doc.get('schema')!r}"]
    if proof_sha is not None and (doc.get("bindings") or {}).get("proof_sha256") != proof_sha:
        p.append("fixtures bound to another proof")
    if doc.get("margin_bytes") != M:
        p.append(f"margin {doc.get('margin_bytes')!r} != {M}")
    cells = {c.get("boundary_id"): c for c in doc.get("prompts") or []}
    if sorted(cells) != sorted(BOUNDARIES):
        p.append(f"prompts for {sorted(cells)} (need {sorted(BOUNDARIES)})")
    for bid, c in cells.items():
        pids = c.get("prompt_ids")
        if not isinstance(pids, list) or sha256_bytes(canon(pids)) != c.get("prompt_sha256"):
            p.append(f"{bid}: prompt ids missing or not hashing to prompt_sha256")
        elif abs(len(pids) - BOUNDARIES.get(bid, 0)) > 2048 or len(pids) + CONT_TOKENS > CAP:
            p.append(f"{bid}: {len(pids)} tokens is not ~{BOUNDARIES.get(bid)} under the cap")
    return p


def proof_fork_pin(proof: dict) -> str | None:
    return (((proof.get("gitlinks") or {}).get("new") or {}).get("src/mlx-vlm"))


def cmd_freeze(a, tokenizer=None, corpus_fn=None, fork_sha_fn=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        proof, proof_sha = load_json_sha(a.proof)
        pin = proof_fork_pin(proof)
        fork_sha = (fork_sha_fn or _fork_sha)()
        if not pin or fork_sha != pin:
            raise Refused(f"mlx_vlm resolves to a fork at {str(fork_sha)[:12]}, the proof pins the new src/mlx-vlm "
                          f"{str(pin)[:12]} (PYTHONPATH=<the m87/s1 fork>)")
        if tokenizer is None:
            from bench.s34_carry_over import load_tokenizer
            tokenizer = load_tokenizer(TOKENIZER)
        if corpus_fn is None:
            import m86_w2_teacher_forced as w2
            corpus_fn = w2.corpus
        ids_all, corpus_meta = corpus_fn(tokenizer)
        ids_all = list(ids_all)
        prompts = []
        for bid, target in BOUNDARIES.items():
            pids, off = sized_prompt(tokenizer, ids_all, SEED, target)
            prompts.append({"boundary_id": bid, "target": target, "seed": SEED, "offset": off, "prompt_ids": pids,
                            "prompt_sha256": sha256_bytes(canon(pids)), "boundary": len(pids) - 1})
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_FIXTURES, "created": now(), "bindings": {"proof_sha256": proof_sha, "fork_sha": fork_sha},
           "margin_bytes": M, "cap": CAP, "boundaries": BOUNDARIES, "layouts": list(LAYOUTS), "kinds": list(KINDS),
           "continuation": {"tokens": CONT_TOKENS, "seed": CONT_SEED, "cell": list(ID_CELL)},
           "calibration": {"known_bytes": KNOWN, "spike_bytes": SPIKE, "tolerance_bytes": TOL},
           "corpus": corpus_meta, "script_sha256": sha256_file(__file__), "prompts": prompts}
    bad = fixtures_problems(doc, proof_sha)
    if bad:
        print(f"REFUSED: built fixtures invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "tokens": {p["boundary_id"]: len(p["prompt_ids"]) for p in prompts}}))
    return EXIT_PASS


def _fork_sha() -> str:
    import mlx_vlm
    import m86_w2_teacher_forced as w2
    return w2.git_sha(Path(mlx_vlm.__file__).resolve().parents[1])


# ======================================================================================================= GPU: run
def calibrate() -> dict:
    """Before any weights load: the known-value sequence and the edge-invisible spike through the candidate's readout."""
    import mlx.core as mx
    from mlx_vlm import apc_serial as S
    mx.set_cache_limit(CACHE_LIMIT)
    gc.collect()
    mx.clear_cache()
    S.sync_streams()

    def act():
        S.sync_streams()
        return int(mx.get_active_memory())

    r = {"a0": act(), "c0": int(mx.get_cache_memory())}
    mx.reset_peak_memory()
    r["p_reset"] = int(mx.get_peak_memory())
    x = mx.zeros((KNOWN // 4,), dtype=mx.float32)
    mx.eval(x)
    r["a1"] = act()
    r["p1"] = int(mx.get_peak_memory())
    mx.reset_peak_memory()
    r["p_reset2"] = int(mx.get_peak_memory())
    del x
    r["a2"] = act()
    r["c2"] = int(mx.get_cache_memory())
    mx.clear_cache()
    r["c3"] = int(mx.get_cache_memory())
    win = S.MemoryWindows("calibration")
    win.begin("prefill")
    s = mx.zeros((SPIKE // 4,), dtype=mx.float32)
    mx.eval(s)
    S.sync_streams()
    del s
    mx.clear_cache()
    win.close()
    cal = {"known_bytes": KNOWN, "spike_bytes": SPIKE, "tolerance_bytes": TOL, "mlx": mx.__version__, "readings": r,
           "spike": {"window": win.windows[-1].as_dict()}}
    cal["verdict"] = calibration_verdict(cal)
    return cal


class Bench:
    """The loaded model, the pool, the window helpers: everything that touches the GPU."""

    def __init__(self):
        import mlx.core as mx
        import m86_w2_teacher_forced as w2
        from mlx_vlm import apc as A
        from mlx_vlm import apc_serial as S
        from mlx_vlm import tq4_attention as t4
        from mlx_vlm.generate.common import PromptCacheState
        from mlx_vlm.speculative.drafters import load_drafter
        from mlx_vlm.utils import load
        self.mx, self.w2, self.A, self.S, self.PCS = mx, w2, A, S, PromptCacheState
        mx.set_memory_limit(MEMORY_LIMIT)
        mx.set_cache_limit(CACHE_LIMIT)
        self.model, processor = load(w2.MODEL)
        self.tok = getattr(processor, "tokenizer", processor)
        self.lm = self.model.language_model
        self.drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
        self.cells_selftest = w2.stamp(self.model, "m72_v1")
        t4.apply_to_model(self.model, t4.Tq4Mode("m72_v1", exact_verify_below=65536))
        self.manager = A.APCManager()
        self.pool = S.SerialSlotPool(self.manager, max_hot=4, limit_bytes=MEMORY_LIMIT, state_factory=PromptCacheState)
        self.meta = {"mlx": mx.__version__, "model_snapshot": w2.snapshot(w2.MODEL), "drafter_snapshot": w2.snapshot(w2.DRAFTER),
                     "self_test_cells": self.cells_selftest, "hook": "Tq4Mode('m72_v1', exact_verify_below=65536)",
                     "whole_clone_source_sha256": _source_sha(A._clone_prompt_cache_for_apc)}

    # ---- helpers
    def active(self) -> int:
        self.S.sync_streams()
        return int(self.mx.get_active_memory())

    def settle(self) -> int:
        gc.collect()
        self.mx.clear_cache()
        return self.active()

    def prefill(self, layout: str, ids: list):
        w2, mx = self.w2, self.mx
        w2.reset_request_state(self.lm)
        caches = w2.served_caches(self.lm, ("tq4",) if layout == "tq4" else ("native", CAP))
        w2.prefill(self.lm, caches, mx.array(ids)[None])
        if self.A.serial_cache_boundary(caches) != len(ids):
            raise RuntimeError(f"prefill left boundary {self.A.serial_cache_boundary(caches)} != {len(ids)}")
        return caches

    def compact_copy(self, layers):
        return self.A._clone_prompt_cache_for_apc(layers, compact=True)

    def floor_copy(self, layers):
        return self.A._clone_prompt_cache_for_apc(layers, min_capacity_tokens=CAP)

    def clear_store(self):
        with self.manager.lock:
            self.manager._exact_cache.clear()
            self.manager._exact_leases.clear()
        self.pool.slots.clear()
        self.settle()

    def window(self, fn):
        """Run `fn(windows)` as a served request scope (begin_request holds the cache limit at the reserve)."""
        win = self.S.MemoryWindows("i1")
        self.pool.begin_request(win)
        try:
            win.begin("admission")
            result = fn(win)
            win.close()
        finally:
            self.pool.finish_request()
        return result, [w.as_dict() for w in win.windows]

    def entry_key(self, tokens):
        with self.manager.lock:
            for k, e in self.manager._exact_cache.items():
                if e.token_ids == tuple(tokens):
                    return k, e
        return None, None

    def put_entry(self, tokens, layers, parked: bool):
        key = self.A._sequence_hash(tuple(tokens), EXTRA_HASH, self.manager.block_size)
        with self.manager.lock:
            self.manager._exact_cache[key] = self.A.APCExactCacheEntry(tuple(tokens), EXTRA_HASH, list(layers), parked=parked)
        return key

    def candidate(self, key, entry, n):
        from types import SimpleNamespace
        return SimpleNamespace(key=key, version=id(entry), prefix_len=n)

    def hot_slot(self, tokens, layers):
        state = self.PCS()
        state.update(list(tokens), layers)
        state.serial_apc_hash = EXTRA_HASH
        slot = self.S.HotSlot(state)
        self.pool.slots = [slot]
        return slot, state

    def continuation(self, cache, feed: list, sampling: dict, eos: set) -> list:
        from mlx_vlm.generate import ar
        mx, w2 = self.mx, self.w2
        w2.reset_request_state(self.lm)
        kw = {k: sampling[k] for k in ("temperature", "top_p", "top_k", "min_p")}
        if sampling.get("presence_penalty"):
            kw["presence_penalty"] = sampling["presence_penalty"]
        out = []
        for t, _ in ar.generate_step(mx.array(feed)[None], self.model, None, None, prompt_cache=cache,
                                     max_tokens=CONT_TOKENS, prefill_step_size=w2.CHUNK, draft_model=self.drafter,
                                     draft_kind="mtp", seed=CONT_SEED, **w2.KV, **kw):
            out.append(int(t))
            if out[-1] in eos:
                break
        return out


def _source_sha(fn) -> str | None:
    import inspect
    try:
        return sha256_bytes(inspect.getsource(fn).encode())
    except (OSError, TypeError):
        return None


def pick(windows: list, kind: str) -> dict | None:
    ws = [w for w in windows if w.get("kind") == kind]
    return ws[0] if len(ws) == 1 else None


def run_cell(b: Bench, layout: str, fx: dict, sampling: dict, eos: set, want_identity: bool) -> dict:
    """One (layout, boundary) cell: prefill, master checkpoint, known positive, four served conversions (+ 3(b))."""
    pids = fx["prompt_ids"]
    n = fx["boundary"]
    tokens = pids[:n]
    t0 = time.time()
    slot0 = b.prefill(layout, tokens)
    master = b.compact_copy(slot0)
    floor_l, compact_l = layer_bytes(slot0), layer_bytes(master)
    del slot0
    base = b.settle()
    cell = {"layout": layout, "boundary_id": fx["boundary_id"], "tokens": n, "prefill_s": round(time.time() - t0, 1),
            "layer_bytes": {"floor": floor_l, "compact": compact_l}, "baseline_active": base, "trials": {}}
    # -- the known positive: today's whole-cache restore, source unlinked inside the window
    holder = {"src": b.compact_copy(master)}
    src_l = layer_bytes(holder["src"])
    b.settle()

    def kp(win):
        win.begin("restore")
        out = b.floor_copy(holder["src"])
        holder["src"] = None
        gc.collect()
        return out
    out, wins = b.window(kp)
    cell["known_positive"] = {"window": pick(wins, "restore"), "windows": wins, "source_layers": src_l,
                              "dest_layers": layer_bytes(out), "path": "apc._clone_prompt_cache_for_apc(min_capacity_tokens)"}
    del out
    b.settle()
    cell["known_positive"]["verdict"] = known_positive_verdict(cell["known_positive"])
    if cell["known_positive"]["verdict"]["void"]:
        return cell
    # -- compaction with release (scope 5's eviction), then the parked entry's expansion
    slot, state = b.hot_slot(tokens, b.floor_copy(master))
    src_l = layer_bytes(state.cache)
    b.settle()
    ok, wins = b.window(lambda win: b.pool.compact_slot(slot, release=True))
    key, entry = b.entry_key(tokens)
    t = {"window": pick(wins, "compact"), "windows": wins, "returned": bool(ok), "source_layers": src_l,
         "dest_layers": layer_bytes(entry.prompt_cache) if entry is not None else None, "path": KIND_PATH["compact_release"]}
    t["post_clear_active"] = b.settle()
    t["ownership"] = {"slot_in_pool": slot in b.pool.slots, "slot_cache_none": state.cache is None,
                      "parked_present": entry is not None and bool(entry.parked)}
    cell["trials"]["compact_release"] = t
    del slot, state
    if entry is not None:
        src_l = layer_bytes(entry.prompt_cache)
        cand = b.candidate(key, entry, n)
        restored, wins = b.window(lambda win: b.pool._expand(cand, tokens, CAP, EXTRA_HASH))
        t = {"window": pick(wins, "restore"), "windows": wins, "returned": restored is not None, "source_layers": src_l,
             "dest_layers": layer_bytes(restored) if restored is not None else None, "path": KIND_PATH["expand_parked"]}
        t["post_clear_active"] = b.settle()
        with b.manager.lock:
            t["ownership"] = {"entry_in_store": any(e is entry for e in b.manager._exact_cache.values()),
                              "entry_layers_empty": entry.prompt_cache == []}
        cell["trials"]["expand_parked"] = t
        del restored, cand
    del entry
    b.clear_store()
    # -- scope 2's compaction that keeps the slot
    slot, state = b.hot_slot(tokens, b.floor_copy(master))
    b.settle()
    ok, wins = b.window(lambda win: b.pool.compact_slot(slot, release=False))
    key, entry = b.entry_key(tokens)
    t = {"window": pick(wins, "compact"), "windows": wins, "returned": bool(ok), "source_layers": layer_bytes(state.cache)
         if state.cache is not None else None, "dest_layers": layer_bytes(entry.prompt_cache) if entry is not None else None,
         "path": KIND_PATH["compact_keep"]}
    t["post_clear_active"] = b.settle()
    t["ownership"] = {"slot_in_pool": slot in b.pool.slots, "slot_cache_none": state.cache is None,
                      "parked_present": entry is not None and bool(entry.parked)}
    cell["trials"]["compact_keep"] = t
    del slot, state, entry
    b.clear_store()
    # -- expansion of an interior checkpoint (copied, stays warm)
    key = b.put_entry(tokens, b.compact_copy(master), parked=False)
    _, entry = b.entry_key(tokens)
    src_l = layer_bytes(entry.prompt_cache)
    b.settle()
    cand = b.candidate(key, entry, n)
    restored, wins = b.window(lambda win: b.pool._expand(cand, tokens, CAP, EXTRA_HASH))
    t = {"window": pick(wins, "restore"), "windows": wins, "returned": restored is not None, "source_layers": src_l,
         "dest_layers": layer_bytes(restored) if restored is not None else None, "path": KIND_PATH["expand_interior"]}
    t["post_clear_active"] = b.settle()
    with b.manager.lock:
        t["ownership"] = {"entry_in_store": any(e is entry for e in b.manager._exact_cache.values()),
                          "entry_layers_intact": layer_bytes(entry.prompt_cache) == src_l}
    cell["trials"]["expand_interior"] = t
    del restored, cand, entry
    b.clear_store()
    if want_identity:
        cell["identity_3b"] = same_checkpoint(b, master, tokens, pids, sampling, eos)
    del master
    b.settle()
    return cell


def same_checkpoint(b: Bench, master, tokens: list, pids: list, sampling: dict, eos: set) -> dict:
    """3(b): OLD (whole-cache clone) and NEW (the pool's expansion of a parked copy) restore independent copies."""
    mx = b.mx
    old = b.floor_copy(b.compact_copy(master))
    key = b.put_entry(tokens, b.compact_copy(master), parked=True)
    _, entry = b.entry_key(tokens)
    new = b.pool._expand(b.candidate(key, entry, len(tokens)), tokens, CAP, EXTRA_HASH)
    del entry
    if new is None:
        return {"structure": [{"path": "", "what": "NEW expansion returned None"}], "ids": {"old": None, "new": None}}

    def eq(x, y):
        return bool(mx.array_equal(x, y, equal_nan=True))

    def used(x, y, off):
        return x.ndim >= 3 and x.shape[2] >= off and bool(mx.array_equal(x[:, :, :off], y[:, :, :off], equal_nan=True))
    structure = deep_diff(old, new, eq, used=used)
    feed = pids[len(tokens):]
    ids_old = b.continuation(old, feed, sampling, eos)
    del old
    b.settle()
    ids_new = b.continuation(new, feed, sampling, eos)
    del new
    b.clear_store()
    return {"structure": structure, "ids": {"old": ids_old, "new": ids_new}, "feed": feed, "seed": CONT_SEED,
            "old_path": "apc._clone_prompt_cache_for_apc(compact copy, min_capacity_tokens=262144)",
            "new_path": "SerialSlotPool._expand (parked copy)"}


def cmd_run(a) -> int:
    out = Path(a.out)
    try:
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists")
        proof, proof_sha = load_json_sha(a.proof)
        fdoc, fsha = load_json_sha(a.fixtures)
        bad = fixtures_problems(fdoc, proof_sha)
        fork_sha = _fork_sha()
        if fork_sha != proof_fork_pin(proof) or fork_sha != (fdoc.get("bindings") or {}).get("fork_sha"):
            bad.append(f"mlx_vlm resolves to {fork_sha[:12]}, not the proof's / fixtures' new fork pin")
        layouts = [x for x in a.layouts.split(",") if x]
        bids = [x for x in a.boundaries.split(",") if x]
        if not set(layouts) <= set(LAYOUTS) or not set(bids) <= set(BOUNDARIES):
            bad.append(f"--layouts {layouts} / --boundaries {bids}")
        if bad:
            raise Refused("; ".join(bad))
        import m86_w2_teacher_forced as w2
        sampling = w2.deployed_params()
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from m86_w4_c1_identity import eos_ids
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    rec = {"schema": SCHEMA_RUN, "bindings": {"proof_sha256": proof_sha, "fixtures_sha256": fsha, "fork_sha": fork_sha},
           "script_sha256": sha256_file(__file__), "started": now(), "layouts": layouts, "boundaries": bids,
           "sampling": sampling, "status": "running", "cells": []}
    partial = out.with_suffix(".partial.json")
    rc = EXIT_PASS
    try:
        rec["calibration"] = calibrate()
        if rec["calibration"]["verdict"]["verdict"] != "PASS":
            rec["status"], rec["stopped"] = "void", "allocator calibration failed (the readout is redefined before the run)"
            rc = EXIT_VOID
        else:
            b = Bench()
            rec.update(meta=b.meta)
            eos = set(eos_ids(b.tok))
            fx = {p["boundary_id"]: p for p in fdoc["prompts"]}
            for layout in layouts:
                for bid in bids:
                    cell = run_cell(b, layout, fx[bid], sampling, eos, (layout, bid) == ID_CELL)
                    ident = cell.pop("identity_3b", None)
                    if ident is not None:
                        rec["identity_3b"] = ident
                    rec["cells"].append(cell)
                    print(json.dumps({"cell": f"{layout}/{bid}", "known_positive": cell["known_positive"]["verdict"],
                                      "trials": {k: (v.get("window") or {}).get("peak") for k, v in cell["trials"].items()}}),
                          flush=True)
                    partial.write_text(json.dumps(rec))
                    if cell["known_positive"]["verdict"]["void"]:
                        rec["status"], rec["stopped"] = "void", f"known positive void at {layout}/{bid}"
                        rc = EXIT_VOID
                        break
                if rc == EXIT_VOID:
                    break
            if rc == EXIT_PASS:
                rec["status"] = "complete"
    except Exception as e:  # noqa: BLE001 -- recorded, never a verdict
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    rec["finished"] = now()
    write_new(out if rc != EXIT_ABORT else out.with_name(out.name + ".aborted.json"), rec)
    partial.unlink(missing_ok=True)
    return rc


def cmd_analyze(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        fdoc, fsha = load_json_sha(a.fixtures)
        run, rsha = load_json_sha(a.run)
        bad = fixtures_problems(fdoc)
        if run.get("schema") != SCHEMA_RUN or (run.get("bindings") or {}).get("fixtures_sha256") != fsha:
            bad.append("run record of another schema / fixtures")
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    res = analyze(run)
    write_new(out, {"schema": SCHEMA_VERDICT, "at": now(), "fixtures_sha256": fsha, "run_sha256": rsha,
                    "script_sha256": sha256_file(__file__), "margin_bytes": M, **res})
    print(json.dumps({k: res.get(k) for k in ("verdict", "void", "fail")}))
    return VERDICT_RC[res["verdict"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s1_transient", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("freeze")
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("run")
    p.add_argument("--proof", required=True)
    p.add_argument("--fixtures", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--layouts", default=",".join(LAYOUTS))
    p.add_argument("--boundaries", default=",".join(BOUNDARIES))
    p = sub.add_parser("analyze")
    p.add_argument("--fixtures", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "analyze": cmd_analyze}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
