"""Checker tests for I1 (`benchmark/spikes/m87_s1_transient.py`), pure functions and the run order, mocked (no MLX, no GPU).

Classes: [D] reproduces a defect, [I] preserves an invariant the implementer's tests leave unasserted, [N] new behaviour.
"""
from __future__ import annotations

import argparse
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "spikes"))
import m87_s1_transient as I1  # noqa: E402

from bench.tests import m87_s1_impl_support as S  # noqa: E402
from bench.tests import test_m87_s1_impl_transient as T  # noqa: E402

MIB = 1 << 20
G = 1 << 30
BASE = 20 * G


def tr(kind, src, dst, sa, ea, peak, **over):
    return T.trial(kind, source_layers=src, dest_layers=dst, start_active=sa, end_active=ea, peak=peak,
                   post_clear_active=ea, **over)


# ---- [I] the "largest layer" in each bound is the right one (the implementer's layers are uniform, so a swap is unseen)
@pytest.mark.parametrize("off,want", [(114 * MIB, "PASS"), (114 * MIB + 1, "FAIL"), (115 * MIB, "FAIL")])
def test_expand_parked_bound_uses_largest_RELEASED_layer(off, want):
    src, dst = [10 * MIB, 50 * MIB], [100 * MIB, 100 * MIB]         # released = the compact source; allocated = the floor
    ea = BASE + sum(dst) - sum(src)
    assert I1.trial_checks("expand_parked", tr("expand_parked", src, dst, BASE, ea, ea + off))["verdict"] == want


@pytest.mark.parametrize("off,want", [(114 * MIB, "PASS"), (114 * MIB + 1, "FAIL"), (115 * MIB, "FAIL")])
def test_compact_release_bound_uses_largest_ALLOCATED_layer(off, want):
    src, dst = [100 * MIB, 100 * MIB], [10 * MIB, 50 * MIB]
    ea = BASE - (sum(src) - sum(dst))
    assert I1.trial_checks("compact_release", tr("compact_release", src, dst, BASE, ea, BASE + off))["verdict"] == want


@pytest.mark.parametrize("kind,src,dst", [("expand_interior", [10 * MIB, 50 * MIB], [100 * MIB, 100 * MIB]),
                                          ("compact_keep", [100 * MIB, 100 * MIB], [10 * MIB, 50 * MIB])])
def test_keep_source_bound_uses_largest_allocated_layer(kind, src, dst):
    ea = BASE + sum(dst)
    top = max(dst)
    assert I1.trial_checks(kind, tr(kind, src, dst, BASE, ea, ea + top + 64 * MIB))["verdict"] == "PASS"
    assert I1.trial_checks(kind, tr(kind, src, dst, BASE, ea, ea + top + 64 * MIB + 1))["verdict"] == "FAIL"


# ---- [I] M is exactly 64 MiB, on the steady-state and post-clear bounds, both sides of the edge
def test_margin_is_64_MiB():
    assert I1.M == 64 * 1024 * 1024


@pytest.mark.parametrize("d,want", [(0, "PASS"), (1, "FAIL")])
def test_expand_parked_growth_edge(d, want):
    src, dst = [100 * MIB] * 2, [400 * MIB] * 2
    ea = BASE + (sum(dst) - sum(src)) + I1.M + d
    assert I1.trial_checks("expand_parked", tr("expand_parked", src, dst, BASE, ea, ea))["verdict"] == want


@pytest.mark.parametrize("d,want", [(0, "PASS"), (1, "FAIL")])
def test_compact_release_drop_edge(d, want):
    src, dst = [400 * MIB] * 2, [100 * MIB] * 2
    ea = BASE - (sum(src) - sum(dst)) + I1.M + d                     # drop short of the floor-compact sum by M (+ d)
    assert I1.trial_checks("compact_release", tr("compact_release", src, dst, BASE, ea, BASE))["verdict"] == want


@pytest.mark.parametrize("kind", ["expand_interior", "compact_keep"])
@pytest.mark.parametrize("d,want", [(0, "PASS"), (1, "FAIL")])
def test_keep_source_growth_edge(kind, d, want):
    src, dst = ([100 * MIB] * 2, [400 * MIB] * 2) if kind == "expand_interior" else ([400 * MIB] * 2, [100 * MIB] * 2)
    ea = BASE + sum(dst) + I1.M + d
    assert I1.trial_checks(kind, tr(kind, src, dst, BASE, ea, ea))["verdict"] == want


@pytest.mark.parametrize("kind", I1.KINDS)
@pytest.mark.parametrize("d,want", [(I1.M, "PASS"), (I1.M + 1, "FAIL")])
def test_post_clear_drop_edge(kind, d, want):
    ea = T.trial(kind)["window"]["end_active"]
    assert I1.trial_checks(kind, T.trial(kind, post_clear_active=ea - d))["verdict"] == want


# ---- [I] known positive: strictly more than half the summed source layers, bound from the LARGEST source layer
@pytest.mark.parametrize("extra,void", [(0, True), (1, False), (-1, True)])
def test_known_positive_strict_half_with_uneven_layers(extra, void):
    src = [10 * MIB, 50 * MIB, 20 * MIB, 20 * MIB]
    end = 10 * G
    bound = end + max(src) + I1.M
    # v0.2.5: a known positive counts only from a completed, fenced restore window with the source released
    kp = {"window": {"kind": "restore", "outcome": "done", "fence_failed": False, "peak": bound + sum(src) // 2 + extra,
                     "end_active": end}, "source_layers": src, "source_released": True}
    assert I1.known_positive_verdict(kp)["void"] is void


# ---- [D] a structural/tensor difference must FAIL 3(b) even when a continuation could not be sampled
def test_3b_structural_difference_with_missing_ids_is_not_inconclusive():
    ident = {"structure": [{"path": "/0/keys", "what": "tensor bytes"}], "ids": {"old": None, "new": None}}
    assert I1.identity_verdict(ident)["verdict"] == "FAIL"


def test_3b_new_expansion_returned_none_fails_the_run():
    ident = {"structure": [{"path": "", "what": "NEW expansion returned None"}], "ids": {"old": None, "new": None}}
    out = I1.analyze(T.run_record(identity=ident))
    assert out["verdict"] == "FAIL", out.get("inconclusive")


# ---- [D] a conversion that failed (returned nothing) is a candidate FAIL, not an unreadable record
@pytest.mark.parametrize("kind", ["compact_release", "expand_parked"])
def test_failed_conversion_without_destination_fails(kind):
    t = T.trial(kind, outcome="failed", reason="conversion_failed")
    t["dest_layers"], t["returned"] = None, False
    assert I1.trial_checks(kind, t)["verdict"] == "FAIL"


# ---- [I] 3(b) identity: one token id differs / lengths differ -> FAIL; tail-only differences are not counted
def test_3b_token_ids_strict():
    ok = {"structure": [{"path": "x", "what": "tail beyond the used rows", "tail_only": True}],
          "ids": {"old": [1, 2, 3], "new": [1, 2, 3]}}
    assert I1.identity_verdict(ok)["verdict"] == "PASS"
    for new in ([1, 2, 4], [1, 2], [1, 2, 3, 4]):
        assert I1.identity_verdict({"structure": [], "ids": {"old": [1, 2, 3], "new": new}})["verdict"] == "FAIL"


# ---- [I] verdict precedence and never-PASS cases at the run level
def test_void_beats_fail_and_calibration_void_beats_everything():
    rec = T.run_record()
    rec["cells"][0]["known_positive"] = T.known_positive(void=True)
    rec["cells"][1]["trials"]["expand_parked"] = T.trial("expand_parked", peak=10 * G * 4)
    assert I1.analyze(rec)["verdict"] == "VOID"
    rec = T.run_record(cal=T.calibration(edge_visible=True))
    rec["cells"][1]["trials"]["expand_parked"] = T.trial("expand_parked", peak=10 * G * 4)
    assert I1.analyze(rec)["verdict"] == "VOID"


@pytest.mark.parametrize("mut", ["no_identity", "aborted", "running", "missing_kind", "fenced"])
def test_incomplete_runs_never_pass(mut):
    rec = T.run_record()
    if mut == "no_identity":
        rec.pop("identity_3b")
    elif mut in ("aborted", "running"):
        rec["status"] = mut
    elif mut == "missing_kind":
        rec["cells"][3]["trials"].pop("compact_keep")
    else:
        rec["cells"][2]["trials"]["compact_release"]["window"]["fence_failed"] = True
    assert I1.analyze(rec)["verdict"] in ("INCONCLUSIVE", "FAIL")


def test_fail_beats_inconclusive():
    rec = T.run_record(cells=[("tq4", "32k")])                 # subset: INCONCLUSIVE
    rec["cells"][0]["trials"]["compact_keep"] = T.trial("compact_keep", peak=10 * G * 4)
    assert I1.analyze(rec)["verdict"] == "FAIL"


# ---- [I] the layer sizes come from the instrument's own walk of the cache objects, not an allowance field
class _Arr:
    def __init__(self, n):
        self.nbytes, self.dtype, self.shape = n, "f16", (n,)


class _Layer:
    def __init__(self, n, allowance):
        self.keys = _Arr(n)
        self.cache_nbytes = allowance          # a candidate-style self report: must be ignored
        self.allowance = allowance


def test_layer_bytes_ignore_candidate_allowance():
    assert I1.layer_bytes([_Layer(100, 10 ** 12), _Layer(200, 0)]) == [100, 200]


# ---- [N] calibration: a spike visible at an edge is not an edge-invisible spike -> the run is VOID, not PASS
def test_edge_visible_spike_voids():
    assert I1.analyze(T.run_record(cal=T.calibration(edge_visible=True)))["verdict"] == "VOID"


def test_calibration_with_a_failed_fence_is_void():
    cal = T.calibration()
    cal["spike"]["window"]["fence_failed"] = True
    assert I1.analyze(T.run_record(cal=cal))["verdict"] == "VOID"


# ---- [N] run order: the calibration runs before any weights load; a failed calibration stops the run (rc 5, VOID)
def test_failed_calibration_stops_before_weights_load(tmp_path, monkeypatch):
    # v0.2.5: the run refuses (rc 2) before calibrating unless the proof names the OLD pin and the OLD reference is proven
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}, "old": {"src/mlx-vlm": "a" * 40}}})
    fx = tmp_path / "fx.json"
    I1.cmd_freeze(argparse.Namespace(proof=str(proof), out=str(fx)), tokenizer=S.FakeTok(), corpus_fn=T.corpus_fn,
                  fork_sha_fn=lambda: "f" * 40)
    items = [{"name": "mlx_vlm.apc:_clone_prompt_cache_for_apc", "new_sha256": "c" * 64, "old_sha256": "c" * 64}]
    reference = {"items": items, "digest": I1.source_digest(items), "identical": True, "unresolved": []}
    fake_w2 = types.ModuleType("m86_w2_teacher_forced")
    fake_w2.deployed_params = lambda: {"temperature": 0.6}
    fake_id = types.ModuleType("m86_w4_c1_identity")
    fake_id.eos_ids = lambda tok: []
    monkeypatch.setitem(sys.modules, "m86_w2_teacher_forced", fake_w2)
    monkeypatch.setitem(sys.modules, "m86_w4_c1_identity", fake_id)
    monkeypatch.setattr(I1, "_fork_sha", lambda: "f" * 40)
    seen = {"bench": 0}

    def bench():
        seen["bench"] += 1
        raise AssertionError("weights loaded")
    bad = T.calibration(resident_bound_missed=True)
    monkeypatch.setattr(I1, "calibrate", lambda: dict(bad, verdict=I1.calibration_verdict(bad)))
    monkeypatch.setattr(I1, "Bench", bench)
    out = tmp_path / "run.json"
    a = argparse.Namespace(proof=str(proof), fixtures=str(fx), out=str(out), layouts="tq4,fp16", boundaries="32k,128k,255k",
                           old_repo=str(tmp_path))
    assert I1.cmd_run(a, reference_fn=lambda pin, repo: dict(reference, old_pin=pin)) == I1.EXIT_VOID
    assert seen["bench"] == 0
    assert json.loads(out.read_text())["status"] == "void"
