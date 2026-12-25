"""M87 stage 2 criterion 4 (`benchmark/spikes/m87_s2_transient.py`): the verdict on scripted records (no MLX, no model)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m87_s2_transient as T  # noqa: E402

from bench.tests.test_m87_s1_impl_transient import calibration, known_positive  # noqa: E402

G, MIB = 1 << 30, 1 << 20
FLOOR, USED = [100 * MIB] * 8, [60 * MIB] * 8


def trial(kind: str, over: int = 0) -> dict:
    """A record exactly at its peak bound, plus `over` bytes."""
    start = 20 * G
    src, dst = {"compact_release": (FLOOR, USED), "compact_keep": (FLOOR, USED), "leave_root": (FLOOR, [50 * MIB] * 8),
                "copy_cut_hot": (FLOOR, FLOOR)}.get(kind, (USED, FLOOR))
    end = start + sum(dst) - (sum(src) if kind in ("compact_release", "expand_parked") else 0)
    largest = {"compact_release": start + max(dst), "expand_parked": end + max(src), "leave_root": end + max(USED)}
    peak = largest.get(kind, end + max(dst)) + T.I1.M + over
    window = "compact" if kind in ("compact_release", "compact_keep", "leave_root") else "restore"
    return {"window": {"kind": window, "outcome": "done", "reason": None, "fence_failed": False, "start_active": start,
                       "end_active": end, "peak": peak}, "source_layers": list(src), "dest_layers": list(dst),
            "used_layers": list(USED), "post_clear_active": end, "ownership": {"as_expected": True}, "returned": True}


def run(**changes) -> dict:
    cells = [{"layout": a, "boundary_id": b, "known_positive": known_positive(), "trials": {k: trial(k) for k in T.KINDS}}
             for a, b in T.I1.planned_cells()]
    return {"status": "complete", "calibration": calibration(), "cells": cells, **changes}


def test_every_conversion_at_its_bound_passes():
    assert T.analyze(run())["verdict"] == "PASS"


@pytest.mark.parametrize("kind", T.KINDS)
def test_one_byte_over_the_peak_bound_fails(kind):
    r = run()
    r["cells"][0]["trials"][kind] = trial(kind, over=1)
    res = T.analyze(r)
    assert res["verdict"] == "FAIL" and kind in res["fail"][0] and "peak" in res["fail"][0]


@pytest.mark.parametrize("kind", T.KINDS)
def test_a_leaked_source_or_a_wrong_owner_fails(kind):
    r = run()
    r["cells"][0]["trials"][kind]["post_clear_active"] -= T.I1.M + 1
    assert T.analyze(r)["verdict"] == "FAIL"
    r = run()
    r["cells"][0]["trials"][kind]["ownership"] = {"as_expected": False}
    assert T.analyze(r)["verdict"] == "FAIL"


def test_a_missing_piece_is_never_a_pass():
    r = run()
    del r["cells"][0]["trials"]["leave_root"]
    assert T.analyze(r)["verdict"] == "INCONCLUSIVE"
    assert T.analyze(run(cells=run()["cells"][:-1]))["verdict"] == "INCONCLUSIVE"
    assert T.analyze(run(status="aborted"))["verdict"] == "INCONCLUSIVE"
    r = run()
    r["cells"][0]["trials"]["copy_cut"]["ownership"] = {}
    assert T.analyze(r)["verdict"] == "INCONCLUSIVE"


def test_a_blind_instrument_is_void():
    assert T.analyze(run(calibration=calibration(peak_missed=True)))["verdict"] == "VOID"
    r = run()
    r["cells"][0]["known_positive"] = known_positive(void=True)
    assert T.analyze(r)["verdict"] == "VOID"
