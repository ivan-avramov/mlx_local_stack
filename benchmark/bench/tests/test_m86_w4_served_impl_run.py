"""M86 W4 served instrument: `run` against a mocked router / worker (every abort rule, refusals) and `compare` (every
outcome incl. INCONCLUSIVE, exit codes)."""
from __future__ import annotations

import argparse
import json

import pytest

from bench import m86_w4_served as W
from bench.tests import m86_w4_served_impl_support as S

N_REQ = 8            # requests per process: six cold fixtures + the A4 pair


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.make_world(tmp_path_factory.mktemp("w4run"))


def run(world, arm, tmp_path, **knobs):
    lives = []

    def factory(wt, registry, doc, log):
        live = S.FakeLive(arm, world["fixtures_doc"], wt)
        for k, v in knobs.items():
            setattr(live, k, v)
        lives.append(live)
        return live
    out = tmp_path / f"{arm}.json"
    rc = W.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, (lives[0] if lives else None)


def aborted(out):
    p = out.with_name(out.name + ".aborted.json")
    assert p.exists() and not out.exists()
    return json.loads(p.read_text())


# ------------------------------------------------------------------------------------------------------------ run ok
@pytest.mark.parametrize("arm", W.ARMS)
def test_run_records_two_independent_processes(world, tmp_path, arm):
    rc, out, live = run(world, arm, tmp_path)
    assert rc == W.EXIT_PASS
    rec = json.loads(out.read_text())
    assert rec["status"] == "complete" and rec["arm"] == arm and live.stopped == 1 and live.launched == 1
    p1, p2 = rec["processes"]
    assert p1["worker"]["pid"] != p2["worker"]["pid"]
    assert [(r["fixture"], r["turn"]) for r in p1["rows"]] == [(f, t) for f in W.FIXTURE_IDS
                                                              for t in ((1, 2) if f == "a4" else (1,))]
    assert p1["runtime_report"]["mode"] == W.ARM_MODE[arm]
    assert p1["runtime_report"]["exact_verify_below"] == W.ARM_T[arm]
    assert live.calls.count("/v1/models/load") == 2 and live.calls.count("/v1/models/unload") == 2
    sessions = [c[2] for c in live.calls if isinstance(c, tuple)]
    assert len(sessions) == 2 * N_REQ and len(set(sessions)) == 2 * len(W.FIXTURE_IDS)   # A4 turns share a session
    assert rec["router"]["pid"] == 4242 and rec["router"]["config_sha256"] == rec["registry_sha256"]
    assert rec["fixtures_sha256"] and rec["proof_sha256"]


# ------------------------------------------------------------------------------------------------------- abort rules
ABORTS = [
    ("pid_change_at", 2, "worker pid changed"),
    ("regress_at", 3, "route counter regressed"),
    ("malformed_at", 1, "malformed response"),
    ("m50_error", "M50: wrong owner", "M50: wrong owner"),
    ("reuse_pid_on_reload", True, "no fresh worker"),
    ("health_mode", "m72_exact", "tq4_attention mode"),
]
# preconditions (cold cached_tokens, MTP engagement, short branch, A4 reuse) are not aborts (clarification 2, ledger-r1 row 1):
# test_m86_w4_served_impl_fix.py::test_row1_*


@pytest.mark.parametrize("knob,value,msg", ABORTS, ids=[a[0] for a in ABORTS])
def test_run_abort_rules(world, tmp_path, knob, value, msg):
    arm = "vt" if knob != "health_mode" else "v"
    rc, out, live = run(world, arm, tmp_path, **{knob: value})
    assert rc == W.EXIT_ABORT
    rec = aborted(out)
    assert rec["status"] == "aborted" and msg in rec["abort"]
    assert live.stopped == 1                       # the launched router is always stopped


def test_run_transport_error_aborts(world, tmp_path):
    rc, out, live = run(world, "x", tmp_path, transport_at=5)
    assert rc == W.EXIT_ABORT and "Transport" in aborted(out)["abort"] and live.stopped == 1


def test_run_short_fixture_must_reach_the_short_branch(world, tmp_path):
    rc, out, _ = run(world, "x", tmp_path, no_short=True)               # recorded precondition, not an abort
    assert rc == W.EXIT_PASS
    pre = [r["preconditions"] for x in json.loads(out.read_text())["processes"] for r in x["rows"] if r["fixture"] == "c1536"]
    assert len(pre) == 2 and all(any("per_query:short" in p for p in ps) for ps in pre)
    rc, out, _ = run(world, "v", tmp_path / "v", no_short=True)        # V has no short branch: not required
    assert rc == W.EXIT_PASS
    assert not any(r["preconditions"] for x in json.loads(out.read_text())["processes"] for r in x["rows"])


def test_run_below_fixture_reaching_t_aborts(world, tmp_path):
    rc, out, _ = run(world, "vt", tmp_path, prompt_override={("cT-8k", 1): W.GATE_T - 100})
    assert rc == W.EXIT_ABORT and "below-T fixture reaches T" in aborted(out)["abort"]


def test_run_above_fixture_below_t_aborts(world, tmp_path):
    rc, out, _ = run(world, "v", tmp_path, prompt_override={("c128k", 1): W.GATE_T - 1})
    assert rc == W.EXIT_ABORT and "at-or-above-T" in aborted(out)["abort"]


@pytest.mark.parametrize("env,msg", [({"MLX_VLM_CACHE_SESSION_MAX": "2"}, "MLX_VLM_CACHE_SESSION_MAX"),
                                     ({"MLX_VLM_CACHE_SESSION_MAX": "1", "APC_ENABLED": "1"}, "APC_ENABLED"),
                                     ({"MLX_VLM_CACHE_SESSION_MAX": "1", "PYTHONPATH": "x"}, "PYTHONPATH"),
                                     ({"MLX_VLM_CACHE_SESSION_MAX": "1", "CLAUDECODE": "1"}, "agent-session")])
def test_run_router_environment_faults_abort(world, tmp_path, env, msg):
    rc, out, live = run(world, "v", tmp_path, router_env=env)
    assert rc == W.EXIT_ABORT and msg in aborted(out)["abort"] and live.stopped == 1
    assert live.requests == 0 and "/v1/models/load" not in live.calls        # refused before any request


def test_run_router_not_ours_aborts(world, tmp_path):
    rc, out, _ = run(world, "v", tmp_path, descends_ok=False)
    assert rc == W.EXIT_ABORT and "not the process this run launched" in aborted(out)["abort"]


def test_run_stop_must_free_the_port(world, tmp_path):
    rc, out, _ = run(world, "x", tmp_path, stop_frees=False)
    assert rc == W.EXIT_ABORT and "stop did not free" in aborted(out)["abort"]


# --------------------------------------------------------------------------------------------------------- refusals
def test_run_refuses_busy_ports_without_launching(world, tmp_path):
    rc, out, live = run(world, "x", tmp_path, busy=[":8000"])
    assert rc == W.EXIT_REFUSED and live.launched == 0 and live.stopped == 0
    assert not out.exists() and not out.with_name(out.name + ".aborted.json").exists()


def test_run_refuses_existing_out(world, tmp_path):
    (tmp_path / "x.json").write_text("{}")
    rc, _, live = run(world, "x", tmp_path)
    assert rc == W.EXIT_REFUSED and live is None


def test_run_refuses_a_worktree_that_is_not_the_proven_arm(world, tmp_path):
    args = S.run_args(world, "x", tmp_path / "x.json")
    args.arm_worktree = str(world["arms"]["v"])            # V's worktree presented as X
    assert W.cmd_run(args, live_factory=lambda *a: pytest.fail("launched")) == W.EXIT_REFUSED


def test_run_refuses_other_fixtures(world, tmp_path):
    doc = S.deep(world["fixtures_doc"])
    doc["base"] = "0" * 40
    args = S.run_args(world, "x", tmp_path / "x.json")
    args.fixtures = str(S.dump(tmp_path / "fx.json", doc))
    assert W.cmd_run(args, live_factory=lambda *a: pytest.fail("launched")) == W.EXIT_REFUSED


def test_arm_entry_problems():
    assert W.arm_entry_problems({"tq4_attention": "m72_v1", W.GATE_KEY: 65536}, "vt") == []
    assert W.arm_entry_problems({"tq4_attention": "m72_v1"}, "vt")
    assert W.arm_entry_problems({"tq4_attention": "m72_v1", W.GATE_KEY: 65536}, "v")
    assert W.arm_entry_problems({"tq4_attention": "m72_v1"}, "x")


def test_bracket_problems_counter_missing_after_is_a_regression():
    fx = {"placement": "below"}
    res = {"role": "assistant", "finish_reason": "length", "completion_tokens": 3, "text": "a", "prompt_tokens": 9000,
           "cached_tokens": 0}
    p = W.bracket_problems(fx, {"turn": 1}, res, {"d2_verify": 5}, {"mma": 9}, [7, 7], 7, "x")
    assert any("regressed" in x for x in p)


# ----------------------------------------------------------------------------------------------------------- compare
@pytest.fixture(scope="module")
def records(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("w4recs")
    out = {}
    for arm in W.ARMS:
        rc, path, _ = run(world, arm, d)
        assert rc == 0
        out[arm] = json.loads(path.read_text())
    return out


def compare(world, records, tmp_path, **override):
    paths_ = {}
    for arm in W.ARMS:
        paths_[arm] = S.dump(tmp_path / f"rec-{arm}.json", override.get(arm, records[arm]))
    argv = ["compare", "--x", str(paths_["x"]), "--v", str(paths_["v"]), "--vt", str(paths_["vt"]),
            "--fixtures", str(world["fixtures"]), "--proof", str(world["proof"]), "--out", str(tmp_path / "verdict.json")]
    rc = W.main(argv)
    v = json.loads((tmp_path / "verdict.json").read_text()) if (tmp_path / "verdict.json").exists() else None
    return rc, v


def rows(rec, proc, fid, turn=1):
    return next(r for r in rec["processes"][proc - 1]["rows"] if r["fixture"] == fid and r["turn"] == turn)


def test_compare_all_pass(world, records, tmp_path):
    rc, v = compare(world, records, tmp_path)
    assert rc == W.EXIT_PASS and v["overall"] == "PASS"
    assert {k: c["verdict"] for k, c in v["checks"].items()} == {"A1": "PASS", "determinism": "PASS", "A2": "PASS",
                                                                 "A3": "PASS", "A4": "PASS"}
    assert set(v["checks"]["A2"]["fixtures"]) == {"c1536", "c8k", "c32k", "cT-8k"}
    assert set(v["checks"]["A3"]["fixtures"]) == {"cT+4k", "c128k", "a4"}


def test_compare_refuses_existing_out(world, records, tmp_path):
    (tmp_path / "verdict.json").write_text("{}")
    rc, _ = compare(world, records, tmp_path)
    assert rc == W.EXIT_REFUSED


def test_compare_unstable_repeat_is_inconclusive(world, tmp_path):
    rc, out, _ = run(world, "vt", tmp_path, unstable={("c8k", 1)})
    assert rc == 0
    recs = {a: None for a in W.ARMS}
    for arm in ("x", "v"):
        r2, p, _ = run(world, arm, tmp_path / arm)
        recs[arm] = json.loads(p.read_text())
    recs["vt"] = json.loads(out.read_text())
    (tmp_path / "cmp").mkdir()
    rc, v = compare(world, recs, tmp_path / "cmp")
    assert rc == W.EXIT_INCONCLUSIVE and v["overall"] == "INCONCLUSIVE"
    assert v["checks"]["A2"]["fixtures"]["c8k"]["verdict"] == "INCONCLUSIVE"
    assert v["checks"]["determinism"]["verdict"] == "INCONCLUSIVE"
    assert v["checks"]["A2"]["fixtures"]["c32k"]["verdict"] == "PASS"


def _rehash(r):
    """A served identity change carries its own digest (compare refuses a row whose identity_sha256 does not hash)."""
    r["identity_sha256"] = W.sha256_bytes(W.canon(r["identity"]))


def _set_identity(rec, fid, turn, tag):
    for proc in (1, 2):
        r = rows(rec, proc, fid, turn)
        r["identity"] = dict(r["identity"], content_sha256=S.sha(tag))
        _rehash(r)


def test_compare_stable_difference_below_t_fails(world, records, tmp_path):
    vt = S.deep(records["vt"])
    _set_identity(vt, "c32k", 1, "different")
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_FAIL and v["checks"]["A2"]["fixtures"]["c32k"]["verdict"] == "FAIL"
    assert v["checks"]["A2"]["verdict"] == "FAIL" and v["checks"]["determinism"]["verdict"] == "PASS"


def test_compare_stable_difference_above_t_fails(world, records, tmp_path):
    v_ = S.deep(records["v"])
    _set_identity(v_, "a4", 2, "different")
    rc, v = compare(world, records, tmp_path, v=v_)
    assert rc == W.EXIT_FAIL and v["checks"]["A3"]["fixtures"]["a4"]["verdict"] == "FAIL"


def test_compare_fail_wins_over_inconclusive(world, records, tmp_path):
    vt = S.deep(records["vt"])
    _set_identity(vt, "c32k", 1, "different")
    r = rows(vt, 2, "c8k")
    r["identity"] = dict(r["identity"], reasoning_sha256=S.sha("drift"))
    _rehash(r)
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_FAIL and v["overall"] == "FAIL"
    assert v["checks"]["A2"]["fixtures"]["c8k"]["verdict"] == "INCONCLUSIVE"


def test_compare_identity_includes_token_count_and_finish(world, records, tmp_path):
    vt = S.deep(records["vt"])
    for proc in (1, 2):
        r = rows(vt, proc, "c1536")
        r["identity"] = dict(r["identity"], finish_reason="stop")
        _rehash(r)
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_FAIL and v["checks"]["A2"]["fixtures"]["c1536"]["verdict"] == "FAIL"


@pytest.mark.parametrize("mutate,msg", [
    (lambda vt: vt["processes"][0]["runtime_report"].update(exact_verify_below=None), "exact_verify_below"),
    (lambda vt: rows(vt, 1, "c8k")["route_delta"].update(mma=3), "c8k: mma"),
    (lambda vt: rows(vt, 2, "c8k")["route_delta"].pop("gate:exact"), "no gate:exact"),
    (lambda vt: rows(vt, 1, "c8k")["route_delta"].pop("d2_verify"), "no X verify route"),
    (lambda vt: rows(vt, 1, "c128k")["route_delta"].pop("gate:v1"), "no gate:v1"),
    (lambda vt: rows(vt, 2, "cT+4k")["route_delta"].update(d2_verify=1), "d2_verify"),
], ids=["runtime-T", "c8k-mma", "c8k-gate", "c8k-x-route", "128k-gate", "T4k-d2"])
def test_compare_a1_failures(world, records, tmp_path, mutate, msg):
    vt = S.deep(records["vt"])
    mutate(vt)
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_FAIL and v["checks"]["A1"]["verdict"] == "FAIL"
    assert any(msg in p for p in v["checks"]["A1"]["problems"])


@pytest.mark.parametrize("mutate,msg", [
    (lambda r: r.update(cached_tokens=W.GATE_T), "cached_tokens"),
    (lambda r: r["route_delta"].update({"gate:exact": 1}), "gate:exact"),
    (lambda r: r["route_delta"].pop("gate:v1"), "gate:v1 / mma"),
    (lambda r: r["route_delta"].update({"per_query:short": 1}), "per_query:short"),
], ids=["cached", "exact", "no-v1", "short"])
def test_compare_a4_failures(world, records, tmp_path, mutate, msg):
    vt = S.deep(records["vt"])
    mutate(rows(vt, 1, "a4", 2))
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_FAIL and v["checks"]["A4"]["verdict"] == "FAIL"
    assert any(msg in p for p in v["checks"]["A4"]["problems"])


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(status="aborted"),
    lambda r: r.update(fixtures_sha256="0" * 64),
    lambda r: r.update(proof_sha256="0" * 64),
    lambda r: r.update(arm="v"),
    lambda r: r["pins"].update(head="0" * 40),
    lambda r: r["processes"][1]["rows"].pop(),
    lambda r: r["processes"].pop(),
    lambda r: r["processes"][1]["worker"].update(pid=r["processes"][0]["worker"]["pid"]),
], ids=["aborted", "fixtures", "proof", "arm", "head", "row", "process", "same-pid"])
def test_compare_refuses_inconsistent_records(world, records, tmp_path, mutate):
    vt = S.deep(records["vt"])
    mutate(vt)
    rc, v = compare(world, records, tmp_path, vt=vt)
    assert rc == W.EXIT_REFUSED and v is None


def test_compare_refuses_tampered_fixtures(world, records, tmp_path):
    doc = S.deep(world["fixtures_doc"])
    doc["fixtures"][0]["turns"][0]["seed"] = 1
    fx = S.dump(tmp_path / "fx.json", doc)
    p = {a: S.dump(tmp_path / f"{a}.json", records[a]) for a in W.ARMS}
    a = argparse.Namespace(x=str(p["x"]), v=str(p["v"]), vt=str(p["vt"]), fixtures=str(fx), proof=str(world["proof"]),
                           out=str(tmp_path / "verdict.json"))
    assert W.cmd_compare(a) == W.EXIT_REFUSED
