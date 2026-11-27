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


# S30 (C397 AC5) R4 calibration, from the recorded 2026-11-27 R4 run (rehearsal 20261127b, a2, X, s1's first rust item `say`,
# seeded): per-turn output tokens 127, 161, 680 (a single `write`, its arguments spanning ≈ tokens 200–680), 313, 221, 313, 476,
# 116, 186 — under 4096 nothing ran away. The injected budget must (a) be at least the worker's stream-telemetry interval
# (default 500), or the server record can never show `T >= M - I` and the candidate is never provable; (b) lie above the first two
# turns and below the 680-token write turn, so the generation is cut inside that open tool call.
FORK_TELEMETRY_INTERVAL_DEFAULT = 500
R4_TURNS_BEFORE_THE_WRITE = (127, 161)
R4_WRITE_TURN_TOKENS = 680


def test_the_r4_budget_is_provable_and_cuts_the_recorded_write_turn():
    from bench import chain_core
    m = chain_core.INJECT_RUNAWAY_MAX_TOKENS
    assert m >= FORK_TELEMETRY_INTERVAL_DEFAULT
    assert max(R4_TURNS_BEFORE_THE_WRITE) < m < R4_WRITE_TURN_TOKENS
