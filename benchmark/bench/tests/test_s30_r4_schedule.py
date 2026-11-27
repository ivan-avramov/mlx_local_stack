"""S30 (C397 AC5): rehearsal R4 (the tool_call_runaway real-engine positive) must have a tg2 leg schedule. It runs s1's slot like
R2 / R3 (one rust item, s1's seed base), derived from the same pinned draw; the draw and its pins are unchanged."""
import json
from pathlib import Path

from bench import schedules

DRAW = Path(__file__).resolve().parents[2] / "m65" / "tg2_draw.json"


def _draw():
    return json.loads(DRAW.read_text())


def test_r4_is_a_tg2_p426_leg_that_runs_s1s_first_rust_item():
    doc = _draw()
    r4 = schedules.tg2_p426(doc, "r4", "M", "mtp")
    r3 = schedules.tg2_p426(doc, "r3", "M", "mtp")
    assert r4["tg2_leg"] == "r4" and r4["mode"] == "chain"
    assert {k: v for k, v in r4.items() if k != "tg2_leg"} == {k: v for k, v in r3.items() if k != "tg2_leg"}
    schedules.check_tg2_p426(r4, doc, "r4")


def test_the_pinned_draw_is_unchanged():
    assert schedules.draw_sha256_of(_draw()) == schedules.TG2_DRAW_SHA256
