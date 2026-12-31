"""M86 W4 C1a Check M (spikes/m86_w4_c1_identity.py) on synthetic traces: pass, an early `mma` block (fail), ids diverging
before the first V block (rerun rule), crossing without V_T mma (fail), a straddling last block (not crossing), exempt
routes, the repeat control, incomplete evidence, block grouping. Pure: no model, no GPU."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m86_w4_c1_identity as A  # noqa: E402

T = A.GATE_T
K = 3
TQ4_LAYERS = 3              # three TurboQuant layers + the native last layer per block (synthetic)


def trace(P, n_blocks, route_of, *, native=True, emitted_lag=0):
    """Per-layer records for n_blocks all-accepted blocks: block b's first query length = P + 1 + b*K (one pending token)."""
    recs = []
    for b in range(n_blocks):
        first = P + 1 + b * K
        for layer in range(TQ4_LAYERS):
            route, policy = route_of(first)
            recs.append([first, layer, policy, route, max(0, first - P - emitted_lag)])
        if native:
            recs.append([first, TQ4_LAYERS, None, "native:verify", max(0, first - P - emitted_lag)])
    return recs


def vt_route(first):
    return ("d2_verify", "m72_exact") if first < T else ("mma", "m72_v1")


def x_route(first):
    return ("d2_verify", "m72_exact")


def item(P, n_blocks, route_of, ids, term="stop", **kw):
    return {"prompt_tokens": P, "prompt_ids_sha256": f"sha{P}", "ids": ids, "termination": term,
            "trace": trace(P, n_blocks, route_of, **kw)}


P0 = T - 64
N_BLOCKS = 60                     # first lengths P0+1 ... P0+178: crosses T at block 21
IDS_X = list(range(1000, 1000 + 1 + N_BLOCKS * K))


def first_v_block(P=P0):
    return next(P + 1 + b * K for b in range(N_BLOCKS) if P + 1 + b * K >= T)


def crossing_pair(diverge_at=None):
    n = first_v_block() - P0
    ids_v = list(IDS_X)
    for i in range(n if diverge_at is None else diverge_at, len(ids_v)):
        ids_v[i] = -ids_v[i]                    # the mixture: different tokens after the V block (or earlier)
    return item(P0, N_BLOCKS, vt_route, ids_v), item(P0, N_BLOCKS, x_route, IDS_X)


def test_group_blocks_by_first_and_layer_reset():
    recs = trace(100, 3, vt_route)
    blocks = A.group_blocks(recs)
    assert [b["first"] for b in blocks] == [101, 104, 107]
    assert all(b["layers"] == [0, 1, 2, 3] for b in blocks)
    assert blocks[1]["emitted_at_entry"] == 4
    # a repeated layer with the same first starts a new block
    dup = [[200, 0, "m72_exact", "d2_verify", 1], [200, 0, "m72_exact", "d2_verify", 1]]
    assert len(A.group_blocks(dup)) == 2
    # dict records are accepted too
    assert A.group_blocks([{"first": 5, "layer": 0, "policy": None, "route": "native:verify"}])[0]["first"] == 5


def test_m_pass_on_a_correct_crossing():
    v, x = crossing_pair()
    r = A.check_item(v, x)
    assert r["pass"] and r["crossing"] and r["vt_mma_blocks"] > 0 and not r["instrument"]
    assert r["comparison"]["mode"] == "prefix" and r["comparison"]["through"] == first_v_block() - P0
    assert r["exempt"]["V_T"] == {"native:verify": N_BLOCKS}         # listed, not checked


def test_m1_early_mma_block_fails():
    v, x = crossing_pair()
    early = P0 + 1 + 3 * K                                            # < T

    def bad(first):
        return ("mma", "m72_v1") if first == early else vt_route(first)
    v = item(P0, N_BLOCKS, bad, v["ids"])
    r = A.check_item(v, x)
    assert r["m1"] and r["m1"][0]["first"] == early and r["m1"][0]["expected"] == ["d2_verify", "m72_exact"]
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}))
    assert out["verdict"] == "FAIL" and any(s.startswith("(1)") for s in out["fail"])


def test_m1_exact_route_above_t_fails():
    v, x = crossing_pair()
    v = item(P0, N_BLOCKS, lambda f: ("d2_verify", "m72_exact"), v["ids"])
    r = A.check_item(v, x)
    assert r["m1"] and r["m3"]                                        # no mma at all on a crossing item: (3) too


def test_m2_divergence_before_the_first_v_block():
    v, x = crossing_pair(diverge_at=5)
    r = A.check_item(v, x)
    assert not r["m1"] and not r["m3"] and r["m2"]["first_divergence"] == 5
    # no rerun yet -> RERUN_REQUIRED, never PASS
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}))
    assert out["verdict"] == "RERUN_REQUIRED" and out["rerun_required"] == ["a"]
    # reproduced on the rerun -> FAIL
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}, rerun={"a": (v, x)}))
    assert out["verdict"] == "FAIL" and any("reproduced" in s for s in out["fail"])
    # not reproduced -> INCONCLUSIVE
    good = crossing_pair()
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}, rerun={"a": good}))
    assert out["verdict"] == "INCONCLUSIVE" and any("not reproduced" in s for s in out["inconclusive"])


def test_m2_differences_after_the_v_block_are_the_mixture():
    v, x = crossing_pair()                                            # ids differ from the first V block's tokens on
    assert A.check_item(v, x)["m2"] is None


def test_m2_without_v_block_compares_complete_ids_and_termination():
    P = 1000
    ids = list(range(40))
    v, x = item(P, 10, vt_route, ids), item(P, 10, x_route, ids)
    assert A.check_item(v, x)["pass"] and A.check_item(v, x)["comparison"]["mode"] == "complete"
    v2 = dict(v, termination="length")
    assert A.check_item(v2, x)["m2"]["termination"] == ["length", "stop"]
    v3 = dict(v, ids=ids + [7])
    assert A.check_item(v3, x)["m2"]["first_divergence"] == 40


def test_m3_crossing_item_without_vt_mma_fails():
    P = T - 30
    x = item(P, 20, x_route, list(range(61)))                         # X reaches first >= T
    v = item(P, 5, vt_route, list(range(16)))                         # V_T stopped before T: no mma block
    r = A.check_item(v, x)
    assert r["crossing"] and r["m3"]
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}))
    assert out["verdict"] == "FAIL" and any(s.startswith("(3)") for s in out["fail"])


def test_straddling_last_block_is_not_crossing():
    P = T - 8                                                         # blocks start at T-7, T-4, T-1 (last straddles T)
    x = item(P, 3, x_route, list(range(10)))
    v = item(P, 3, vt_route, list(range(10)))
    r = A.check_item(v, x)
    assert not r["crossing"] and r["pass"] and r["vt_mma_blocks"] == 0


def test_exempt_routes_listed_not_checked():
    def short(first):
        return ("per_query:short", "m72_exact")
    v, x = item(1000, 4, short, [1, 2, 3]), item(1000, 4, short, [1, 2, 3])
    r = A.check_item(v, x)
    assert r["pass"] and r["exempt"]["V_T"]["per_query:short"] == 4 * TQ4_LAYERS


def test_unknown_route_and_x_mma_are_instrument_problems():
    v, x = crossing_pair()
    x2 = item(P0, N_BLOCKS, vt_route, IDS_X)                          # "X" took mma: not the X arm
    assert any("X took mma" in s for s in A.check_item(v, x2)["instrument"])
    v3 = item(P0, 3, lambda f: ("weird", None), IDS_X)
    assert any("unknown verify route" in s for s in A.check_item(v3, x)["instrument"])
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x2)}))
    assert out["verdict"] == "INCONCLUSIVE"


def test_emitted_count_beyond_the_fixed_tokens_is_an_instrument_problem():
    v, x = crossing_pair()
    v = item(P0, N_BLOCKS, vt_route, v["ids"], emitted_lag=-1)
    assert any("entered with" in s for s in A.check_item(v, x)["instrument"])


def test_repeat_control_and_incomplete_evidence():
    v, x = crossing_pair()
    runs = runs_for({"a": (v, x), "b": (v, x)}, repeat={"a": v, "b": v})
    assert A.check(ids_doc(["a", "b"], repeat=["a", "b"]), runs)["verdict"] == "PASS"
    vr = dict(v, ids=v["ids"][:-1] + [0])
    runs = runs_for({"a": (v, x), "b": (v, x)}, repeat={"a": vr, "b": v})
    out = A.check(ids_doc(["a", "b"], repeat=["a", "b"]), runs)
    assert out["verdict"] == "INCONCLUSIVE" and out["repeat_control"]["mismatch"] == ["a"]
    runs = runs_for({"a": (v, x)}, repeat={"a": v, "b": v})
    out = A.check(ids_doc(["a", "b"], repeat=["a"]), runs)
    assert out["verdict"] == "INCONCLUSIVE" and any("incomplete" in s for s in out["inconclusive"])
    runs = runs_for({"a": (v, x)})
    runs[("vt", "repeat")] = None
    assert A.check(ids_doc(["a"]), runs)["verdict"] == "INCONCLUSIVE"


def test_item_selection_and_fork_binding():
    doc = ids_doc(["a", "b", "c"], repeat=["b"])
    assert A.item_selection(doc, "main", None) == ["a", "b", "c"]
    assert A.item_selection(doc, "repeat", None) == ["b"]
    assert A.item_selection(doc, "rerun", "a,c") == ["a", "c"]
    for role, items in (("main", "a"), ("rerun", None), ("rerun", "zz"), ("repeat", "a")):
        with pytest.raises(A.Refused):
            A.item_selection(doc, role, items)
    proof = {"gitlinks": {"src/mlx-vlm": "abc"}}
    assert A.fork_problems("abc", proof) == [] and A.fork_problems("def", proof)


def test_run_record_binding_problems():
    rec = {"schema": A.SCHEMA_RUN, "arm": "vt", "role": "main", "bindings": {"ids_sha256": "i", "proof_sha256": "p",
                                                                             "gate_t": T}}
    assert A.run_problems(rec, "vt", "main", "i", "p") == []
    assert A.run_problems(rec, "x", "main", "i", "p")
    assert A.run_problems(dict(rec, bindings={"ids_sha256": "j", "proof_sha256": "p", "gate_t": T}), "vt", "main", "i", "p")


# ------------------------------------------------------------------------------------------- fix round 1: F1, S4
@pytest.mark.parametrize("empty", ["both", "vt", "x"])
def test_f1_trace_without_a_gated_block_is_inconclusive_never_a_pass(empty):
    """F1: the C1 prompts sit within 128 tokens of T, so a working hook records gated blocks on both arms; an arm whose
    trace holds none (empty, or exempt routes only) is an instrument problem -> INCONCLUSIVE, never a vacuous PASS."""
    v, x = crossing_pair()
    v = dict(v, ids=list(x["ids"]))                    # equal ids: without the trace nothing else could flag the item
    if empty in ("both", "vt"):
        v = dict(v, trace=[])
    if empty in ("both", "x"):
        x = dict(x, trace=[[r[0], r[1], None, "native:verify", r[4]] for r in x["trace"] if r[3] == "native:verify"])
    r = A.check_item(v, x)
    assert any("no gated verify block" in s for s in r["instrument"])
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}, repeat={"a": v}))
    assert out["verdict"] != "PASS"
    if empty == "both":
        assert out["verdict"] == "INCONCLUSIVE" and any("no gated verify block" in s for s in out["inconclusive"])


def test_f1_a_gated_trace_on_both_arms_is_no_instrument_problem():
    v, x = crossing_pair()
    assert not A.check_item(v, x)["instrument"]


@pytest.mark.parametrize("breakage", ["x_takes_mma", "unknown_route", "prompt_mismatch", "empty_trace"])
def test_s4_instrument_problem_on_the_rerun_is_inconclusive_never_a_reproduced_fail(breakage):
    """S4: (2) violated on the main run; the rerun is invalid (wrong arm route, unknown route, prompt mismatch, empty
    trace) while its ids still differ: INCONCLUSIVE, never '(2) reproduced' FAIL."""
    v, x = crossing_pair(diverge_at=5)
    rv, rx = dict(v), dict(x)
    if breakage == "x_takes_mma":
        rx = item(P0, N_BLOCKS, vt_route, IDS_X)
    elif breakage == "unknown_route":
        rv = item(P0, N_BLOCKS, lambda f: ("weird", None), v["ids"])
    elif breakage == "prompt_mismatch":
        rx = dict(x, prompt_ids_sha256="other")
    else:
        rv = dict(v, trace=[])
    assert A.check_item(rv, rx)["m2"] is not None                    # the ids still differ on the rerun
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}, rerun={"a": (rv, rx)}))
    assert out["verdict"] == "INCONCLUSIVE" and not out["fail"]
    assert any("instrument problem on the rerun" in s for s in out["inconclusive"])


def test_s4_valid_rerun_still_reproduces_to_fail():
    v, x = crossing_pair(diverge_at=5)
    out = A.check(ids_doc(["a"]), runs_for({"a": (v, x)}, rerun={"a": (v, x)}))
    assert out["verdict"] == "FAIL"


# ------------------------------------------------------------------------------------------------ fix round 1: F4
class _EosTok:
    unk_token_id = 0

    def __init__(self, eos_token_ids, eos_token_id=None, im_end=248046):
        self.eos_token_ids, self.eos_token_id, self.im_end = eos_token_ids, eos_token_id, im_end

    def convert_tokens_to_ids(self, t):
        return self.im_end if t == "<|im_end|>" else self.unk_token_id


@pytest.mark.parametrize("eos_token_ids,eos_token_id,want", [
    (248046, None, [248046]),                    # the real tokenizer: a single int
    (248044, 248046, [248044, 248046]),
    ([248044, 248046], None, [248044, 248046]),  # a list
    ((248044,), 248046, [248044, 248046]),       # any iterable
    ({248045}, [248044], [248044, 248045, 248046]),
    (None, None, [248046]),
])
def test_f4_eos_ids_accepts_an_int_or_an_iterable(eos_token_ids, eos_token_id, want):
    assert A.eos_ids(_EosTok(eos_token_ids, eos_token_id)) == want


def test_f4_c1d_uses_the_same_eos_derivation():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
    import m86_w4_c1_drift as D
    import inspect
    assert "from m86_w4_c1_identity import eos_ids" in inspect.getsource(D._load_model)
    assert A.eos_ids(_EosTok(7, im_end=0)) == [7]          # <|im_end|> unknown (== unk): not added


# ---------------------------------------------------------------------------------------------------------- helpers
def ids_doc(ids, repeat=None):
    return {"items": [{"id": i} for i in ids], "repeat_items": list(repeat if repeat is not None else ids[:1])}


def runs_for(pairs, repeat=None, rerun=None):
    def rec(items):
        return {"status": "complete", "items": items}
    runs = {("vt", "main"): rec({k: v for k, (v, _x) in pairs.items()}),
            ("x", "main"): rec({k: x for k, (_v, x) in pairs.items()})}
    first = next(iter(pairs))
    runs[("vt", "repeat")] = rec(repeat if repeat is not None else {first: pairs[first][0]})
    if rerun:
        runs[("vt", "rerun")] = rec({k: v for k, (v, _x) in rerun.items()})
        runs[("x", "rerun")] = rec({k: x for k, (_v, x) in rerun.items()})
    return runs
