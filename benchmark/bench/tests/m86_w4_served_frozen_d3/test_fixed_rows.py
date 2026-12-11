"""Delivery 3: one independent test (or group) per FIXED ledger row (2, 3, 6, 8, 9, 11, 12, 13; row 1 is `_d2`'s four
precondition tests, green now), written from the specification / ledger, not from the candidate's `_impl_fix` tests.

Each test names its row. "Before" = the previous candidate (`.served-material/candidate/candidate.diff`), reasoned from its code:
the outcome stated in the `# before:` comment is what that code does with the same input, it was not re-run (the previous
candidate is no longer in the copy).
Seams: `W.cmd_run(args, live_factory=...)` / `W.cmd_compare(args)` in-process; fakes from `m86_w4_served_impl_support`.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import pytest

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.make_world(tmp_path_factory.mktemp("w4d3"))


class Watchful(S.FakeLive):
    """Records its own event order (independent of the candidate fake's `order`)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.ev = []

    def _note(self, name):
        self.ev.append(name)

    def launch(self):
        self._note("launch")
        return super().launch()

    def router_ready(self, t):
        self._note("http")
        return super().router_ready(t)

    def m50(self, entry=None):
        self._note("m50")
        return super().m50(entry)

    def descends(self, pid):
        self._note("ancestry")
        return super().descends(pid)

    def post(self, path, body, t):
        self._note("http")
        return super().post(path, body, t)

    def worker_health(self):
        self._note("http")
        return super().worker_health()

    def router_status(self):
        self._note("http")
        return super().router_status()

    def stop(self):
        self._note("stack_stop.sh")
        return super().stop()

    def stop_launch(self):
        self._note("stop_launch")
        return super().stop_launch()


def run(world, arm, d, name=None, cls=Watchful, **knobs):
    out = d / (name or f"{arm}.json")
    box = {}

    def factory(wt, registry, doc, log):
        live = cls(arm, world["fixtures_doc"], wt)
        for k, v in knobs.items():
            setattr(live, k, v)
        box["live"] = live
        return live
    rc = W.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, box.get("live"), out


def compare(world, d, recs, name="verdict.json"):
    out = d / name
    a = argparse.Namespace(x=str(recs["x"]), v=str(recs["v"]), vt=str(recs["vt"]), fixtures=str(world["fixtures"]),
                           proof=str(world["proof"]), out=str(out))
    return W.cmd_compare(a), out


@pytest.fixture(scope="module")
def good(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("good")
    recs = {}
    for arm in W.ARMS:
        rc, _, out = run(world, arm, d)
        assert rc == 0
        recs[arm] = out
    return recs


def edit(rec_path, d, name, fn):
    rec = json.loads(rec_path.read_text())
    fn(rec)
    p = d / name
    p.write_text(json.dumps(rec))
    return p


def rows(rec, fid, turn=1):
    return [r for p in rec["processes"] for r in p["rows"] if r["fixture"] == fid and r["turn"] == turn]


# ----------------------------------------------------------------------------------------------- row 2
def test_row2_unstable_repeat_of_an_a1_fixture_makes_a1_inconclusive(world, good, tmp_path):
    # before: a1_check read routes only, so A1 = PASS while A2 = INCONCLUSIVE (the exact asymmetry row 2 names)
    rc, _, vt = run(world, "vt", tmp_path, unstable={("c8k", 1)})
    assert rc == 0
    crc, out = compare(world, tmp_path, {**good, "vt": vt})
    v = json.loads(out.read_text())["checks"]
    assert v["A1"]["verdict"] == "INCONCLUSIVE" and crc == 4


def test_row2_unstable_repeat_of_a_far_a1_fixture_also(world, good, tmp_path):
    # before: A1 = PASS
    rc, _, vt = run(world, "vt", tmp_path, unstable={("c128k", 1)})
    assert rc == 0
    crc, out = compare(world, tmp_path, {**good, "vt": vt})
    assert json.loads(out.read_text())["checks"]["A1"]["verdict"] == "INCONCLUSIVE"


def test_row2_unstable_a4_pair_makes_a4_inconclusive(world, good, tmp_path):
    # before: a4_check(vt) read only turn-2 routes / cached_tokens: A4 = PASS
    rc, _, vt = run(world, "vt", tmp_path, unstable={("a4", 2)})
    assert rc == 0
    crc, out = compare(world, tmp_path, {**good, "vt": vt})
    assert json.loads(out.read_text())["checks"]["A4"]["verdict"] == "INCONCLUSIVE"


# ----------------------------------------------------------------------------------------------- row 3
def test_row3_no_http_before_listener_ownership_and_ancestry(world, tmp_path):
    # before: router_ready() (HTTP GET /health) ran right after launch, before m50 -> "http" precedes "m50"
    rc, live, _ = run(world, "vt", tmp_path)
    assert rc == 0
    ev = live.ev
    first_http = ev.index("http")
    assert ev.index("launch") < ev.index("m50") < first_http
    assert ev.index("ancestry") < first_http


def test_row3_no_listener_aborts_without_any_http_and_stops_only_the_launch(world, tmp_path):
    # before: stop() = stack_stop.sh (machine-wide) on every post-launch failure
    rc, live, out = run(world, "vt", tmp_path, listening=False)
    assert rc == 1 and not out.exists()
    assert "http" not in live.ev
    assert "stop_launch" in live.ev and "stack_stop.sh" not in live.ev


@pytest.mark.parametrize("knob,val", [("m50_error", "M50: not the sole owner"), ("descends_ok", False),
                                      ("router_env", {"MLX_VLM_CACHE_SESSION_MAX": "2"})],
                         ids=["m50", "ancestry", "environment"])
def test_row3_unverified_ownership_never_calls_the_machine_wide_stop(world, tmp_path, knob, val):
    rc, live, out = run(world, "vt", tmp_path, **{knob: val})
    assert rc == 1 and not out.exists()
    assert "stack_stop.sh" not in live.ev and "stop_launch" in live.ev
    assert "http" not in live.ev


def test_row3_verified_ownership_stops_with_the_script(world, tmp_path):
    rc, live, _ = run(world, "vt", tmp_path)
    assert rc == 0 and live.ev[-1] == "stack_stop.sh" and "stop_launch" not in live.ev


def test_row3_stop_is_judged_by_facts_not_by_the_script_rc(world, tmp_path):
    # before: `rec["stop"]["rc"] not in (0, None)` aborted a clean run
    rc, live, out = run(world, "vt", tmp_path, stop_rc=1)
    assert rc == 0 and out.exists()


def test_row3_launch_pids_still_alive_abort_even_when_the_script_says_ok(world, tmp_path):
    # before: only router_port_free and rc were consulted -> rc 0
    rc, live, out = run(world, "vt", tmp_path, pids_alive_after_stop=[99999])
    assert rc == 1 and not out.exists()


def test_row3_real_stop_launch_kills_its_process_group_and_spares_others(tmp_path):
    # before: Live.stop_launch did not exist (AttributeError)
    from bench import s34_carry_over as s34
    other = subprocess.Popen(["sleep", "120"])
    live = W.Live.__new__(W.Live)
    live.prov = s34._prov()
    live.proc = subprocess.Popen(["sh", "-c", "sleep 120 & sleep 120 & wait"], start_new_session=True)
    try:
        time.sleep(0.5)
        info = live.stop_launch()
        assert info["launch_pids_alive"] == []
        assert live.proc.poll() is not None
        assert other.poll() is None, "an unrelated process must survive"
    finally:
        other.kill()
        other.wait()
        if live.proc.poll() is None:
            live.proc.kill()


# ----------------------------------------------------------------------------------------------- row 6
@pytest.mark.parametrize("arm,fid,add,what", [
    ("vt", "c8k", {"gate:v1": 3}, "opposing gate below T"),
    ("vt", "cT+4k", {"gate:exact": 3}, "opposing gate above T"),
    ("x", "c8k", {"gate:exact": 2}, "gated control X"),
    ("v", "cT+4k", {"gate:v1": 2}, "gated control V"),
])
def test_row6_a1_fails_on_opposing_or_control_gate_counters(world, good, tmp_path, arm, fid, add, what):
    # before: below T only `mma` was refused, above T only `d2_verify`; controls were not read -> A1 PASS
    def mut(rec):
        for r in rows(rec, fid):
            r["route_delta"] = {**r["route_delta"], **add}
    p = edit(good[arm], tmp_path, "m.json", mut)
    crc, out = compare(world, tmp_path, {**good, arm: p})
    assert json.loads(out.read_text())["checks"]["A1"]["verdict"] == "FAIL", what
    assert crc == 3


@pytest.mark.parametrize("arm", ["x", "v"])
def test_row6_a1_fails_when_a_control_reports_a_threshold(world, good, tmp_path, arm):
    def mut(rec):
        for proc in rec["processes"]:
            proc["runtime_report"]["exact_verify_below"] = 65536
    p = edit(good[arm], tmp_path, "m.json", mut)
    crc, out = compare(world, tmp_path, {**good, arm: p})
    assert json.loads(out.read_text())["checks"]["A1"]["verdict"] == "FAIL"


# ----------------------------------------------------------------------------------------------- row 8 (record only)
def test_row8_records_and_verdict_carry_base_and_pins(world, good, tmp_path):
    # before: no `base` / `gitlinks` keys in any record
    proof = json.loads(world["proof"].read_text())
    for arm in W.ARMS:
        rec = json.loads(good[arm].read_text())
        assert rec["base"] == proof["base"] and rec["gitlinks"] == proof["gitlinks"]
        assert rec["pins"]["head"] == proof["arms"][arm]["head"]
    crc, out = compare(world, tmp_path, good)
    v = json.loads(out.read_text())
    assert v["base"] == proof["base"] and v["gitlinks"] == proof["gitlinks"]


# ----------------------------------------------------------------------------------------------- row 9
@pytest.mark.parametrize("what,fn", [
    ("body_sha256", lambda r: r.update(body_sha256="0" * 64)),
    ("placement", lambda r: r.update(placement="above" if r["placement"] != "above" else "below")),
    ("identity edited, digest stale", lambda r: r["identity"].update(completion_tokens=r["identity"]["completion_tokens"] + 1)),
    ("identity field dropped", lambda r: r["identity"].pop("finish_reason")),
])
def test_row9_compare_refuses_rows_not_bound_to_the_frozen_fixtures(world, good, tmp_path, what, fn):
    # before: no row-to-fixture binding; an edited identity simply changed the digest (a verdict, exit 0 / 3)
    def mut(rec):
        fn(rows(rec, "c8k")[0])
    p = edit(good["vt"], tmp_path, "m.json", mut)
    crc, out = compare(world, tmp_path, {**good, "vt": p})
    assert crc == 2 and not out.exists(), what


# ----------------------------------------------------------------------------------------------- row 11
def test_row11_every_frozen_body_sends_enable_thinking_true(world):
    # before: request_body had only the sampling keys
    for f in world["fixtures_doc"]["fixtures"]:
        for t in f["turns"]:
            assert t["body"].get("enable_thinking") is True


def test_row11_a_fixtures_file_without_it_is_refused_before_any_launch(world, tmp_path):
    # before: accepted (and the request would have gone without the flag)
    doc = json.loads(world["fixtures"].read_text())
    for f in doc["fixtures"]:
        for t in f["turns"]:
            t["body"].pop("enable_thinking", None)
            t["body_sha256"] = W.sha256_bytes(W.canon(t["body"]))      # consistent hashes: only the missing key is wrong
    bad = tmp_path / "fixtures.json"
    bad.write_text(json.dumps(doc))
    args = S.run_args(world, "vt", tmp_path / "o.json")
    args.fixtures = str(bad)
    made = []
    rc = W.cmd_run(args, live_factory=lambda *a: made.append(1))
    assert rc == 2 and not made


# ----------------------------------------------------------------------------------------------- row 12
def test_row12_the_launched_environment_is_uv_frozen(tmp_path, monkeypatch):
    # before: the script had neither `--frozen` nor UV_FROZEN
    captured = {}

    class P:
        pid = 1

        def poll(self):
            return None
    wt = tmp_path / "wt"
    wt.mkdir()
    live = W.Live.__new__(W.Live)
    live.wt, live.registry, live.log_path, live.proc = wt, wt / "main_models.yaml", tmp_path / "log", None
    with monkeypatch.context() as m:
        m.setattr(W.subprocess, "Popen", lambda argv, **kw: captured.update(argv=argv) or P())
        live.launch()
    script = captured["argv"][-1]
    assert "uv run" in script
    probe = script.replace("exec uv run mlx-serve start", "exec sh -c 'echo UVF=$UV_FROZEN'")
    assert probe != script
    r = subprocess.run(["zsh", "-c", probe], cwd=wt, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and r.stdout.strip() == "UVF=1", (r.stdout, r.stderr)


# ----------------------------------------------------------------------------------------------- row 13
@pytest.mark.parametrize("arm,flag", [("vt", None), ("vt", "32768"), ("x", "65536"), ("v", "65536")],
                         ids=["vt-missing", "vt-wrong-value", "x-carries", "v-carries"])
def test_row13_worker_gate_flag_is_checked_before_any_request(world, tmp_path, arm, flag):
    # before: argv flag unchecked -> rc 0
    rc, live, out = run(world, arm, tmp_path, evb_flag=flag)
    assert rc == 1 and not out.exists() and live.requests == 0


# ----------------------------------------------------------------------------------------------- delivery-1 gap, ported to the real CLI
def amend(wt, fn):
    fn(wt)
    S.sh(["git", "add", "-A"], wt)
    S.sh(["git", "commit", "-q", "--amend", "--no-edit"], wt)       # in the throwaway arm worktree of tmp_path only


def prove(world, tmp_path):
    out = tmp_path / "proof2.json"
    rc = W.main(["prove-arms", "--repo", str(world["repo"]), "--arms-dir", str(world["arms_dir"]), "--out", str(out),
                 "--vlm-sha", world["shas"]["src/mlx-vlm"], "--serve-sha", world["shas"]["src/mlx-serve"]])
    return rc, out


def test_prove_arms_accepts_the_built_arms(tmp_path_factory):
    w = S.make_world(tmp_path_factory.mktemp("pa"))
    rc, out = prove(w, w["root"])
    assert rc == 0 and out.exists()


@pytest.mark.parametrize("why,arm,fn", [
    ("extra changed file", "vt", lambda wt: (wt / "NOTES.md").write_text("x\n")),
    ("extra field in the entry", "vt", lambda wt: (wt / "main_models.yaml").write_text(
        (wt / "main_models.yaml").read_text().replace("kv_bits: 4", "kv_bits: 8"))),
    ("V edited", "v", lambda wt: (wt / "main_models.yaml").write_text(
        (wt / "main_models.yaml").read_text().replace("kv_bits: 4", "kv_bits: 3"))),
    ("wrong threshold", "vt", lambda wt: (wt / "main_models.yaml").write_text(
        (wt / "main_models.yaml").read_text().replace("65536", "32768"))),
])
def test_prove_arms_refuses_a_wrong_diff(tmp_path_factory, why, arm, fn):
    w = S.make_world(tmp_path_factory.mktemp("pr"))
    amend(w["arms"][arm], fn)
    rc, out = prove(w, w["root"])
    assert rc == 2 and not out.exists(), why


def test_prove_arms_refuses_two_parents(tmp_path_factory):
    w = S.make_world(tmp_path_factory.mktemp("p2"))
    wt = w["arms"]["vt"]
    side = S.sh(["git", "commit-tree", S.sh(["git", "rev-parse", "HEAD^{tree}"], wt), "-m", "side"], wt)
    new = S.sh(["git", "commit-tree", S.sh(["git", "rev-parse", "HEAD^{tree}"], wt), "-p", w["base"], "-p", side, "-m", "m"], wt)
    S.sh(["git", "reset", "-q", "--hard", new], wt)
    rc, out = prove(w, w["root"])
    assert rc == 2 and not out.exists()
