"""Delivery-1 intents that `_d2` does not cover, rewritten for the real CLI seam (the retired frozen tests' replacements)."""
import json

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S

from .test_fixed_rows import compare, edit, good, rows, run, world  # noqa: F401  (fixtures)


def test_clean_run_shape_sessions_pids_and_budget(world, tmp_path):  # noqa: F811
    rc, live, out = run(world, "vt", tmp_path)
    assert rc == 0
    chats = [c for c in live.calls if isinstance(c, tuple) and c[0] == "chat"]
    assert len(chats) == 16 and live.process == 2
    for half in (chats[:8], chats[8:]):
        sessions = [c[2] for c in half]
        assert len(set(sessions)) == 7 and sessions[-1] == sessions[-2], "fresh session per request; only the A4 pair shares one"
    assert {t["body"]["max_tokens"] for f in world["fixtures_doc"]["fixtures"] for t in f["turns"]} == {512}
    seeds = [t["body"]["seed"] for f in world["fixtures_doc"]["fixtures"] for t in f["turns"]]
    assert all(isinstance(s, int) for s in seeds) and len(set(seeds)) >= 7
    rec = json.loads(out.read_text())
    assert rec["processes"][0]["worker"]["pid"] != rec["processes"][1]["worker"]["pid"]


def test_tampered_fixtures_file_is_refused_before_any_launch(world, tmp_path):  # noqa: F811
    doc = json.loads(world["fixtures"].read_text())
    doc["fixtures"][1]["turns"][0]["body"]["seed"] += 1            # the body no longer hashes to its recorded sha
    bad = tmp_path / "fixtures.json"
    bad.write_text(json.dumps(doc))
    args = S.run_args(world, "vt", tmp_path / "o.json")
    args.fixtures = str(bad)
    made = []
    assert W.cmd_run(args, live_factory=lambda *a: made.append(1)) == 2 and not made


def test_a2_fails_alone_when_a_below_t_digest_differs(world, good, tmp_path):  # noqa: F811
    rc, _, vt = run(world, "vt", tmp_path, flip={("c8k", 1)})
    crc, out = compare(world, tmp_path, {**good, "vt": vt})
    c = json.loads(out.read_text())["checks"]
    assert crc == 3 and c["A2"]["verdict"] == "FAIL" and c["A3"]["verdict"] == "PASS"


def test_a3_fails_alone_when_an_above_t_digest_differs(world, good, tmp_path):  # noqa: F811
    rc, _, vt = run(world, "vt", tmp_path, flip={("cT+4k", 1)})
    crc, out = compare(world, tmp_path, {**good, "vt": vt})
    c = json.loads(out.read_text())["checks"]
    assert crc == 3 and c["A3"]["verdict"] == "FAIL" and c["A2"]["verdict"] == "PASS"


def test_a4_fails_when_turn_two_holds_gate_exact(world, good, tmp_path):  # noqa: F811
    def mut(rec):
        for r in rows(rec, "a4", 2):
            r["route_delta"] = {**r["route_delta"], "gate:exact": 4}
    p = edit(good["vt"], tmp_path, "m.json", mut)
    crc, out = compare(world, tmp_path, {**good, "vt": p})
    c = json.loads(out.read_text())["checks"]
    assert crc == 3 and c["A4"]["verdict"] == "FAIL"
