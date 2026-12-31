"""M86 W4 served instrument, fix round 1 (ledger-r1 rows 1, 2, 3, 6, 8, 9, 11, 12, 13). Mocked router / worker; real temporary
git repositories only. Each test names its ledger row."""
from __future__ import annotations

import argparse
import json
import subprocess

import pytest

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.make_world(tmp_path_factory.mktemp("w4fix"))


def run(world, arm, out_dir, **knobs):
    lives = []

    def factory(wt, registry, doc, log):
        live = S.FakeLive(arm, world["fixtures_doc"], wt)
        for k, v in knobs.items():
            setattr(live, k, v)
        lives.append(live)
        return live
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{arm}.json"
    rc = W.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, (lives[0] if lives else None)


@pytest.fixture(scope="module")
def good(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("good")
    recs = {}
    for arm in W.ARMS:
        rc, out, _ = run(world, arm, d)
        assert rc == 0
        recs[arm] = json.loads(out.read_text())
    return recs


def compare(world, tmp_path, recs):
    tmp_path.mkdir(parents=True, exist_ok=True)
    p = {a: S.dump(tmp_path / f"rec-{a}.json", recs[a]) for a in W.ARMS}
    out = tmp_path / "verdict.json"
    a = argparse.Namespace(x=str(p["x"]), v=str(p["v"]), vt=str(p["vt"]), fixtures=str(world["fixtures"]),
                           proof=str(world["proof"]), out=str(out))
    rc = W.cmd_compare(a)
    return rc, (json.loads(out.read_text()) if out.exists() else None)


def row(rec, proc, fid, turn=1):
    return next(r for r in rec["processes"][proc - 1]["rows"] if r["fixture"] == fid and r["turn"] == turn)


def rehash(r):
    r["identity_sha256"] = W.sha256_bytes(W.canon(r["identity"]))


# ------------------------------------------------------------------------------------- row 1: preconditions -> INCONCLUSIVE
PRECONDITIONS = [("cached_cold", 1, "c8k", ["A1", "A2"]), ("no_verify_at", 4, "cT+4k", ["A1", "A3"]),
                 ("no_short", True, "c1536", ["A2"]), ("a4_cached", 100, "a4", ["A3", "A4"])]


@pytest.mark.parametrize("knob,val,fid,checks", PRECONDITIONS, ids=[p[0] for p in PRECONDITIONS])
def test_row1_precondition_is_recorded_and_makes_only_the_affected_checks_inconclusive(world, good, tmp_path, knob, val, fid,
                                                                                       checks):
    rc, out, live = run(world, "vt", tmp_path, **{knob: val})
    assert rc == W.EXIT_PASS and live.process == 2, "the arm completes both processes"
    rec = json.loads(out.read_text())
    assert rec["status"] == "complete"
    flagged = [(r["fixture"], r["turn"]) for x in rec["processes"] for r in x["rows"] if r["preconditions"]]
    assert flagged and all(f == fid for f, _ in flagged)
    rc, v = compare(world, tmp_path / "cmp", {**good, "vt": rec})
    assert rc == W.EXIT_INCONCLUSIVE and v["overall"] == "INCONCLUSIVE"
    got = {k: c["verdict"] for k, c in v["checks"].items()}
    assert {k for k, s in got.items() if s == "INCONCLUSIVE"} == set(checks), got
    assert {k for k, s in got.items() if s != "INCONCLUSIVE"} == {k for k in got if k not in checks}
    assert all(s == "PASS" for k, s in got.items() if k not in checks)


def test_row1_aborts_stay_aborts(world, tmp_path):
    rc, out, _ = run(world, "vt", tmp_path, regress_at=2)
    assert rc == W.EXIT_ABORT and out.with_name(out.name + ".aborted.json").exists()


# ----------------------------------------------------------------------------- row 2: stability gates A1 / A4 contributions
def test_row2_unstable_a1_fixture_makes_a1_inconclusive(world, good, tmp_path):
    rc, out, _ = run(world, "vt", tmp_path, unstable={("c128k", 1)})
    assert rc == 0
    rc, v = compare(world, tmp_path / "cmp", {**good, "vt": json.loads(out.read_text())})
    assert v["checks"]["A1"]["verdict"] == "INCONCLUSIVE"
    assert rc == W.EXIT_INCONCLUSIVE


def test_row2_unstable_a4_pair_makes_a4_inconclusive(world, good, tmp_path):
    rc, out, _ = run(world, "vt", tmp_path, unstable={("a4", 2)})
    assert rc == 0
    rc, v = compare(world, tmp_path / "cmp", {**good, "vt": json.loads(out.read_text())})
    assert v["checks"]["A4"]["verdict"] == "INCONCLUSIVE" and v["checks"]["A1"]["verdict"] == "PASS"
    assert rc == W.EXIT_INCONCLUSIVE


# ---------------------------------------------------------------- row 3: M50 before any HTTP; launch-only stop; stop by facts
def test_row3_listener_m50_and_ancestry_precede_any_http(world, tmp_path):
    rc, _, live = run(world, "vt", tmp_path)
    assert rc == 0
    first_http = next(i for i, c in enumerate(live.order) if c.startswith("http:"))
    assert live.order[:first_http] == ["launch", "listening", "m50", "descends"], live.order


@pytest.mark.parametrize("knob,val", [("m50_error", "M50: not the sole owner"), ("descends_ok", False), ("listening", False)],
                         ids=["m50", "ancestry", "no-listener"])
def test_row3_without_ownership_only_this_launch_is_stopped(world, tmp_path, knob, val):
    rc, out, live = run(world, "vt", tmp_path, **{knob: val})
    assert rc == W.EXIT_ABORT
    assert live.launch_stops == 1 and "stack_stop" not in live.order, live.order
    assert not [c for c in live.order if c.startswith("http:")], "no HTTP without verified ownership"
    rec = json.loads(out.with_name(out.name + ".aborted.json").read_text())
    assert rec["stop"]["how"] == "launch-only"


def test_row3_stop_judged_by_facts_not_by_stack_stop_rc(world, tmp_path):
    rc, out, live = run(world, "vt", tmp_path / "a", stop_rc=1)
    assert rc == W.EXIT_PASS and json.loads(out.read_text())["stop"]["rc"] == 1
    rc, out, live = run(world, "vt", tmp_path / "b", pids_alive_after_stop=[4000])
    assert rc == W.EXIT_ABORT and "stop" in json.loads(out.with_name(out.name + ".aborted.json").read_text())["abort"]


def test_row3_real_stop_launch_signals_only_this_launch(tmp_path):
    """The real Live.stop_launch on a real process tree (a shell with a child, in its own session): both gone, a bystander
    process outside the launch survives, and no stack_stop.sh ran (there is none in this directory)."""
    import sys
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        live = W.Live.__new__(W.Live)
        live.wt, live.proc, live.prov = tmp_path, None, W.s34._prov()
        live.proc = subprocess.Popen(["/bin/sh", "-c", f"{sys.executable} -c 'import time; time.sleep(60)' & wait"],
                                     start_new_session=True)
        assert W.s34.wait_until(lambda: len(live.launch_pids()) >= 2, 10, step=0.1)
        st = live.stop_launch()
        assert st["how"] == "launch-only" and st["launch_pids_alive"] == [] and len(st["launch_pids"]) >= 2
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()


# -------------------------------------------------------------------- row 6: opposing gate counts; controls checked ungated
@pytest.mark.parametrize("arm,mutate,msg", [
    ("vt", lambda r: row(r, 1, "c8k")["route_delta"].update({"gate:v1": 1}), "c8k: gate:v1"),
    ("vt", lambda r: row(r, 2, "c128k")["route_delta"].update({"gate:exact": 1}), "c128k: gate:exact"),
    ("x", lambda r: row(r, 1, "c32k")["route_delta"].update({"gate:exact": 3}), "X"),
    ("v", lambda r: row(r, 2, "c128k")["route_delta"].update({"gate:v1": 3}), "V"),
    ("v", lambda r: r["processes"][0]["runtime_report"].update(exact_verify_below=W.GATE_T), "V"),
    ("x", lambda r: r["processes"][1]["runtime_report"].update(exact_verify_below=W.GATE_T), "X"),
], ids=["below-v1", "above-exact", "x-gated", "v-gated", "v-runtime-T", "x-runtime-T"])
def test_row6_a1_fails_on_opposing_gates_and_gated_controls(world, good, tmp_path, arm, mutate, msg):
    rec = S.deep(good[arm])
    mutate(rec)
    rc, v = compare(world, tmp_path, {**good, arm: rec})
    assert rc == W.EXIT_FAIL and v["checks"]["A1"]["verdict"] == "FAIL"
    assert any(msg in p for p in v["checks"]["A1"]["problems"]), v["checks"]["A1"]["problems"]


# ---------------------------------------------------------------------------- row 8: base and pins recorded in every record
def test_row8_every_record_carries_base_and_pins(world, good, tmp_path):
    assert W.VLM_SHA == "4cd6fd40"
    proof = json.loads(world["proof"].read_text())
    fx = world["fixtures_doc"]
    assert fx["pins"]["base"] == world["base"] and fx["pins"]["src/mlx-vlm"] == world["shas"]["src/mlx-vlm"]
    for arm in W.ARMS:
        assert good[arm]["base"] == proof["base"] and good[arm]["gitlinks"] == proof["gitlinks"]
    rc, v = compare(world, tmp_path, good)
    assert rc == 0 and v["base"] == proof["base"] and v["gitlinks"] == proof["gitlinks"]
    assert v["instrument_defaults"] == {"vlm_sha": W.VLM_SHA, "serve_sha": W.SERVE_SHA}


# ---------------------------------------------------------------------- row 9: compare binds rows to bodies and identities
def _drop_identity_field(rec):
    r = row(rec, 1, "c128k")
    r["identity"].pop("finish_reason")
    rehash(r)


@pytest.mark.parametrize("mutate", [
    lambda r: row(r, 1, "c8k").update(body_sha256="0" * 64),
    lambda r: row(r, 2, "a4", 2).update(placement="above"),
    lambda r: row(r, 1, "c32k").update(identity_sha256="0" * 64),
    lambda r: row(r, 2, "c1536")["identity"].update(content_sha256="0" * 64),     # identity edited, digest not
    _drop_identity_field,
], ids=["body", "placement", "identity-digest", "identity-edited", "identity-fields"])
def test_row9_compare_refuses_rows_not_bound_to_the_frozen_bodies(world, good, tmp_path, mutate):
    rec = S.deep(good["vt"])
    mutate(rec)
    rc, v = compare(world, tmp_path, {**good, "vt": rec})
    assert rc == W.EXIT_REFUSED and v is None


# --------------------------------------------------------------------------------------------- row 11: enable_thinking sent
def test_row11_every_body_sends_enable_thinking(world, tmp_path):
    for f in world["fixtures_doc"]["fixtures"]:
        for t in f["turns"]:
            assert t["body"]["enable_thinking"] is True
    doc = S.deep(world["fixtures_doc"])
    t = doc["fixtures"][2]["turns"][0]
    del t["body"]["enable_thinking"]
    t["body_sha256"] = W.sha256_bytes(W.canon(t["body"]))
    with pytest.raises(W.Refused, match="enable_thinking"):
        W.load_fixtures(S.dump(tmp_path / "f.json", doc))


# --------------------------------------------------------------------------------------------- row 12: uv run --frozen
def test_row12_launch_runs_uv_frozen(tmp_path, monkeypatch):
    wt = tmp_path / "wt"
    wt.mkdir()
    captured = {}

    class P:
        pid = 1

        def poll(self):
            return None
    live = W.Live.__new__(W.Live)
    live.wt, live.registry, live.log_path, live.proc = wt, wt / "main_models.yaml", tmp_path / "log", None
    with monkeypatch.context() as m:
        m.setattr(W.subprocess, "Popen", lambda argv, **kw: captured.update(argv=argv) or P())
        live.launch()
    script = captured["argv"][-1]
    probe = script.replace("exec uv run mlx-serve start", "exec sh -c 'echo frozen:${UV_FROZEN-unset}'")
    assert probe != script
    r = subprocess.run(["zsh", "-c", probe], cwd=wt, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and r.stdout.strip() == "frozen:1", (r.stdout, r.stderr)


# ------------------------------------------------------------------------ row 13: worker argv --tq4-exact-verify-below
@pytest.mark.parametrize("arm,flag", [("vt", None), ("vt", "32768"), ("x", "65536"), ("v", "65536")],
                         ids=["vt-missing", "vt-wrong", "x-present", "v-present"])
def test_row13_worker_argv_gate_flag_is_checked(world, tmp_path, arm, flag):
    rc, out, live = run(world, arm, tmp_path, evb_flag=flag)
    assert rc == W.EXIT_ABORT and live.requests == 0
    assert "--tq4-exact-verify-below" in json.loads(out.with_name(out.name + ".aborted.json").read_text())["abort"]
