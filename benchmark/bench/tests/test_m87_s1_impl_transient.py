"""M87 stage 1 I1 (`benchmark/spikes/m87_s1_transient.py`): the pure verdict functions and the fixture freeze, mocked (no
MLX, no model, no GPU). Scripted calibration / known-positive / conversion records, including the offline sensitivity
checks: an edge-invisible spike the readout misses voids the run; a void known positive voids it; a bound exceeded by one
byte fails; a missing cell or a subset run is never PASS.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m87_s1_transient as I1  # noqa: E402

from bench.tests import m87_s1_impl_support as S  # noqa: E402

G = 1 << 30
MIB = 1 << 20


def calibration(*, resident_bound_missed=False, edge_visible=False, peak_missed=False, reset_nonzero=False) -> dict:
    a0, c0 = 2 * G, 0
    known = I1.KNOWN
    r = {"a0": a0, "c0": c0, "p_reset": 5 if reset_nonzero else 0, "a1": a0 + known, "p1": a0 + known, "p_reset2": 0,
         "a2": a0, "c2": c0 + known, "c3": c0}
    st = a0
    end_cache = 2 * G if edge_visible else 0
    w = {"kind": "prefill", "start_active": st, "start_cache": 0, "end_active": st, "end_cache": end_cache,
         "peak": st + (0 if peak_missed else I1.SPIKE), "fence_failed": False, "cache_limit": G}
    w["resident_bound"] = st if resident_bound_missed else max(st, st + end_cache, w["peak"] + max(0, end_cache, G))
    return {"known_bytes": known, "spike_bytes": I1.SPIKE, "tolerance_bytes": I1.TOL, "readings": r, "spike": {"window": w}}


def known_positive(void=False) -> dict:
    src = [100 * MIB] * 8
    end = 10 * G
    bound = end + max(src) + I1.M
    excess = sum(src) // 2 + (-1 if void else 1)
    return {"window": {"kind": "restore", "peak": bound + excess, "end_active": end, "outcome": "done", "reason": None,
                       "fence_failed": False}, "source_layers": src, "source_released": True}


def identity_ok(old=(1, 2, 3), new=(1, 2, 3), structure=()) -> dict:
    gen = {"function": "mlx_vlm.generate.ar.generate_step", "source_sha256": "ab" * 32, "draft_kind": "mtp",
           "drafter": "MTPDrafter"}
    return {"structure": list(structure), "ids": {"old": list(old), "new": list(new)}, "compare": I1.BYTE_COMPARE,
            "generator": {"old": dict(gen), "new": dict(gen)}}


def old_reference() -> dict:
    items = [{"name": "mlx_vlm.apc:_clone_prompt_cache_for_apc", "path": "mlx_vlm/apc.py", "new_sha256": "cd" * 32,
              "old_sha256": "cd" * 32}]
    return {"old_pin": "4cd6fd40", "items": items, "compared": [i["name"] for i in items], "differ": [],
            "binding_differs": [], "unresolved": [],               # v0.2.6: both pins' bindings resolved
            "digest": I1.source_digest(items), "identical": True}


def trial(kind: str, **over) -> dict:
    """A conversion inside its bounds by construction (floor 400 MiB / compact 100 MiB per layer, 4 layers)."""
    floor, comp = [400 * MIB] * 4, [100 * MIB] * 4
    base = 20 * G
    if kind == "compact_release":
        src, dst = floor, comp
        sa, ea = base, base - (sum(floor) - sum(comp))
        pk = sa + max(dst)
    elif kind == "expand_parked":
        src, dst = comp, floor
        sa, ea = base, base + (sum(floor) - sum(comp))
        pk = ea + max(src)
    elif kind == "compact_keep":
        src, dst = floor, comp
        sa, ea = base, base + sum(comp)
        pk = ea + max(dst)
    else:
        src, dst = comp, floor
        sa, ea = base, base + sum(floor)
        pk = ea + max(dst)
    t = {"window": {"kind": I1.KIND_WINDOW[kind], "start_active": sa, "end_active": ea, "peak": pk, "outcome": "done",
                    "fence_failed": False},
         "source_layers": src, "dest_layers": dst, "post_clear_active": ea, "ownership": dict(I1.EXPECTED_OWNERSHIP[kind]),
         "path": I1.KIND_PATH[kind], "returned": True}
    for k, v in over.items():
        if k in t["window"]:
            t["window"][k] = v
        else:
            t[k] = v
    return t


def run_record(cells=None, identity=None, status="complete", cal=None) -> dict:
    cells = I1.planned_cells() if cells is None else cells
    return {"schema": I1.SCHEMA_RUN, "status": status, "calibration": cal or calibration(),
            "cells": [{"layout": lay, "boundary_id": b, "known_positive": known_positive(),
                       "trials": {k: trial(k) for k in I1.KINDS}} for lay, b in cells],
            "identity_3b": identity if identity is not None else identity_ok(), "old_reference": old_reference()}


# ================================================================================================== calibration
def test_calibration_passes_on_a_caught_spike():
    assert I1.calibration_verdict(calibration())["verdict"] == "PASS"


@pytest.mark.parametrize("kw,needle", [
    ({"resident_bound_missed": True}, "edge-invisible"),
    ({"peak_missed": True}, "missed the spike"),
    ({"edge_visible": True}, "visible at an edge"),
    ({"reset_nonzero": True}, "reset peak"),
])
def test_calibration_fails(kw, needle):
    v = I1.calibration_verdict(calibration(**kw))
    assert v["verdict"] == "FAIL" and any(needle in x for x in v["fail"]), v


def test_calibration_missing_or_incomplete_fails():
    assert I1.calibration_verdict(None)["verdict"] == "FAIL"
    c = calibration()
    del c["readings"]["c3"]
    assert I1.calibration_verdict(c)["verdict"] == "FAIL"
    c = calibration()
    c["spike"]["window"]["fence_failed"] = True
    assert I1.calibration_verdict(c)["verdict"] == "FAIL"


def test_failed_calibration_voids_the_run():
    v = I1.analyze(run_record(cal=calibration(resident_bound_missed=True)))
    assert v["verdict"] == "VOID" and v["void"]


# =============================================================================================== known positive
def test_known_positive_threshold():
    assert I1.known_positive_verdict(known_positive())["void"] is False
    assert I1.known_positive_verdict(known_positive(void=True))["void"] is True
    # v0.2.5: an unreadable known positive is a measurement failure (inconclusive), not a void
    assert I1.known_positive_verdict(None)["inconclusive"] is True


def test_void_known_positive_voids_the_run():
    rec = run_record()
    rec["cells"][2]["known_positive"] = known_positive(void=True)
    v = I1.analyze(rec)
    assert v["verdict"] == "VOID" and "known positive" in v["void"][0]


# ======================================================================================================== trials
@pytest.mark.parametrize("kind", I1.KINDS)
def test_trial_inside_its_bounds_passes(kind):
    r = I1.trial_checks(kind, trial(kind))
    assert r["verdict"] == "PASS", r
    assert all(m >= 0 for m in r["margins"].values()), r["margins"]


@pytest.mark.parametrize("kind", I1.KINDS)
def test_peak_one_byte_over_fails(kind):
    t = trial(kind)
    b = I1.trial_checks(kind, t)["bounds"]["peak_max"]
    t["window"]["peak"] = b + 1
    assert I1.trial_checks(kind, t)["verdict"] == "FAIL"
    t["window"]["peak"] = b
    assert I1.trial_checks(kind, t)["verdict"] == "PASS"


def test_growth_and_drop_bounds():
    t = trial("expand_parked")
    t["window"]["end_active"] += I1.M + 1
    t["post_clear_active"] = t["window"]["end_active"]
    t["window"]["peak"] = t["window"]["end_active"]
    assert any("end - start" in x for x in I1.trial_checks("expand_parked", t)["fail"])
    t = trial("compact_release")
    t["window"]["end_active"] += I1.M + 1
    t["post_clear_active"] = t["window"]["end_active"]
    assert any("start - end" in x for x in I1.trial_checks("compact_release", t)["fail"])
    t = trial("expand_interior")
    t["window"]["end_active"] += I1.M + 1
    t["post_clear_active"] = t["window"]["end_active"]
    t["window"]["peak"] = t["window"]["end_active"]
    assert any("destination bytes" in x for x in I1.trial_checks("expand_interior", t)["fail"])


def test_leak_ownership_path_outcome_fail():
    t = trial("compact_release")
    t["post_clear_active"] = t["window"]["end_active"] - I1.M - 1
    assert any("leaked" in x for x in I1.trial_checks("compact_release", t)["fail"])
    t = trial("expand_parked", ownership={"entry_in_store": True, "entry_layers_empty": True})
    assert any("ownership" in x for x in I1.trial_checks("expand_parked", t)["fail"])
    t = trial("compact_keep", path="apc._clone_prompt_cache_for_apc")
    assert any("served path" in x for x in I1.trial_checks("compact_keep", t)["fail"])
    t = trial("expand_interior", outcome="failed")
    assert I1.trial_checks("expand_interior", t)["verdict"] == "FAIL"
    t = trial("expand_interior")
    t["window"]["kind"] = "compact"
    assert any("window kind" in x for x in I1.trial_checks("expand_interior", t)["fail"])


def test_unreadable_or_fenced_trial_is_inconclusive():
    assert I1.trial_checks("compact_keep", {"window": {}})["verdict"] == "INCONCLUSIVE"
    t = trial("compact_keep", fence_failed=True)
    assert I1.trial_checks("compact_keep", t)["verdict"] == "INCONCLUSIVE"
    t = trial("compact_keep")
    del t["post_clear_active"]
    assert I1.trial_checks("compact_keep", t)["verdict"] == "INCONCLUSIVE"


# ====================================================================================================== analyze
def test_complete_run_passes():
    v = I1.analyze(run_record())
    assert v["verdict"] == "PASS", (v["fail"], v["inconclusive"])


def test_subset_or_missing_cell_never_passes():
    assert I1.analyze(run_record(cells=[("tq4", "128k")]))["verdict"] == "INCONCLUSIVE"
    rec = run_record()
    del rec["cells"][0]["trials"]["compact_keep"]
    assert I1.analyze(rec)["verdict"] == "INCONCLUSIVE"
    assert I1.analyze(run_record(status="aborted"))["verdict"] == "INCONCLUSIVE"


def test_a_failed_trial_fails_the_run():
    rec = run_record()
    rec["cells"][4]["trials"]["expand_parked"]["window"]["peak"] += 10 * G
    v = I1.analyze(rec)
    assert v["verdict"] == "FAIL" and "fp16/128k expand_parked" in v["fail"][0]


def test_identity_3b():
    assert I1.identity_verdict({"structure": [], "ids": {"old": [1, 2], "new": [1, 2]}})["verdict"] == "PASS"
    v = I1.identity_verdict({"structure": [], "ids": {"old": [1, 2, 3], "new": [1, 9, 3]}})
    assert v["verdict"] == "FAIL" and "first divergence 1" in v["fail"][0]
    v = I1.identity_verdict({"structure": [{"path": "/0/keys", "what": "tensor bytes"}], "ids": {"old": [1], "new": [1]}})
    assert v["verdict"] == "FAIL"
    v = I1.identity_verdict({"structure": [{"path": "/0/keys", "what": "tail", "tail_only": True}],
                             "ids": {"old": [1], "new": [1]}})
    assert v["verdict"] == "PASS" and v["tail_only"] == 1
    assert I1.identity_verdict(None)["verdict"] == "INCONCLUSIVE"
    assert I1.analyze(run_record(identity=identity_ok(old=[1], new=[2])))["verdict"] == "FAIL"


# ================================================================================================ sizing / diff
class Arr:
    def __init__(self, data, dtype="uint8"):
        self.data, self.dtype = list(data), dtype
        self.shape = (1, 1, len(self.data))
        self.nbytes = len(self.data)
        self.ndim = 3


class Layer:
    def __init__(self, k, v, offset):
        self.keys, self.values, self.offset = k, v, offset


def test_array_bytes_counts_shared_arrays_once():
    a = Arr(range(10))
    lay = Layer(a, a, 5)
    assert I1.array_bytes(lay) == 10
    assert I1.layer_bytes([Layer(Arr(range(4)), Arr(range(6)), 1), {"state": [Arr(range(3))]}]) == [10, 3]


def test_deep_diff_counts_tensor_metadata_and_tail_differences():
    def eq(x, y):
        return x.data == y.data

    def used(x, y, off):
        return x.data[:off] == y.data[:off]
    a = [Layer(Arr([1, 2, 3, 4]), Arr([1, 1, 1, 1]), 2)]
    assert I1.deep_diff(a, copy.deepcopy(a), eq, used=used) == []
    b = copy.deepcopy(a)
    b[0].keys.data[3] = 9
    d = I1.deep_diff(a, b, eq, used=used)
    assert len(d) == 1 and d[0]["tail_only"]
    b[0].keys.data[0] = 9
    assert not I1.deep_diff(a, b, eq, used=used)[0].get("tail_only")
    c = copy.deepcopy(a)
    c[0].offset = 3
    assert any("value" in x["what"] for x in I1.deep_diff(a, c, eq, used=used))
    e = copy.deepcopy(a)
    e[0].values = Arr([1, 1, 1, 1], dtype="float16")
    assert any("dtype" in x["what"] for x in I1.deep_diff(a, e, eq, used=used))


# ====================================================================================================== freeze
def corpus_fn(tok):
    text = "".join(f"def fn_{i}(x):\n    return x * {i} + {i % 7}\n\n" for i in range(12000))
    return tok.encode(text), {"sha256": "c0ffee", "files": 1}


def test_freeze_writes_sized_prompts(tmp_path):
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}}})
    a = argparse.Namespace(proof=str(proof), out=str(tmp_path / "fx.json"))
    assert I1.cmd_freeze(a, tokenizer=S.FakeTok(), corpus_fn=corpus_fn, fork_sha_fn=lambda: "f" * 40) == I1.EXIT_PASS
    doc = json.loads((tmp_path / "fx.json").read_text())
    assert I1.fixtures_problems(doc, I1.sha256_file(proof)) == []
    for p in doc["prompts"]:
        assert abs(len(p["prompt_ids"]) - I1.BOUNDARIES[p["boundary_id"]]) <= 2048
        assert p["boundary"] == len(p["prompt_ids"]) - 1
    assert I1.cmd_freeze(a, tokenizer=S.FakeTok(), corpus_fn=corpus_fn, fork_sha_fn=lambda: "f" * 40) == I1.EXIT_REFUSED


def test_freeze_refuses_another_fork(tmp_path):
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}}})
    a = argparse.Namespace(proof=str(proof), out=str(tmp_path / "fx.json"))
    assert I1.cmd_freeze(a, tokenizer=S.FakeTok(), corpus_fn=corpus_fn, fork_sha_fn=lambda: "e" * 40) == I1.EXIT_REFUSED
    assert not (tmp_path / "fx.json").exists()


def test_fixtures_problems_catch_tampering(tmp_path):
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}}})
    a = argparse.Namespace(proof=str(proof), out=str(tmp_path / "fx.json"))
    I1.cmd_freeze(a, tokenizer=S.FakeTok(), corpus_fn=corpus_fn, fork_sha_fn=lambda: "f" * 40)
    doc = json.loads((tmp_path / "fx.json").read_text())
    d = copy.deepcopy(doc)
    d["prompts"][0]["prompt_ids"][5] += 1
    assert I1.fixtures_problems(d)
    d = copy.deepcopy(doc)
    d["prompts"].pop()
    assert I1.fixtures_problems(d)
    assert I1.fixtures_problems(doc, "0" * 64)


def test_cmd_analyze_exit_codes(tmp_path):
    proof = S.dump(tmp_path / "proof.json", {"gitlinks": {"new": {"src/mlx-vlm": "f" * 40}}})
    fx = tmp_path / "fx.json"
    I1.cmd_freeze(argparse.Namespace(proof=str(proof), out=str(fx)), tokenizer=S.FakeTok(), corpus_fn=corpus_fn,
                  fork_sha_fn=lambda: "f" * 40)
    fsha = I1.sha256_file(fx)
    for name, rec, rc in (("pass", run_record(), I1.EXIT_PASS),
                          ("void", run_record(cal=calibration(resident_bound_missed=True)), I1.EXIT_VOID),
                          ("inc", run_record(cells=[("tq4", "32k")]), I1.EXIT_INCONCLUSIVE)):
        rec["bindings"] = {"fixtures_sha256": fsha}
        run = S.dump(tmp_path / f"{name}.json", rec)
        a = argparse.Namespace(fixtures=str(fx), run=str(run), out=str(tmp_path / f"{name}.v.json"))
        assert I1.cmd_analyze(a) == rc
    rec = run_record()
    rec["bindings"] = {"fixtures_sha256": "0" * 64}
    a = argparse.Namespace(fixtures=str(fx), run=str(S.dump(tmp_path / "x.json", rec)), out=str(tmp_path / "x.v.json"))
    assert I1.cmd_analyze(a) == I1.EXIT_REFUSED


def test_module_imports_no_mlx():
    import importlib
    import subprocess
    code = ("import sys; sys.path.insert(0, 'benchmark'); sys.path.insert(0, 'benchmark/spikes'); import m87_s1_transient; "
            "import bench.m87_s1_served; print('mlx' in sys.modules, 'mlx_vlm' in sys.modules)")
    root = Path(__file__).resolve().parents[3]
    r = subprocess.run([sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
    assert r.stdout.strip() == "False False"
    importlib.invalidate_caches()


def i1_run(cal, *, mlx="0.32.4", fork="b" * 40) -> dict:
    """The I1 run record shape the served gate binds to (schema, status, bindings.fork_sha, calibration.mlx)."""
    return {"schema": I1.SCHEMA_RUN, "status": "complete", "script_sha256": "5" * 64,
            "bindings": {"fork_sha": fork}, "calibration": {**cal, "mlx": mlx}}


RUNTIME = {"mlx": "0.32.4", "mlx_vlm": {"revision": "b" * 40}}


def test_calibration_verdict_used_by_the_served_gate(tmp_path):
    from bench import m87_s1_served as MS
    ok, _ = MS.calibration_ok(str(S.dump(tmp_path / "c.json", i1_run(calibration()))), RUNTIME)
    bad, _ = MS.calibration_ok(str(S.dump(tmp_path / "d.json", i1_run(calibration(resident_bound_missed=True)))),
                               RUNTIME)
    assert ok is True and bad is False
    assert MS.calibration_ok("")[0] is False
