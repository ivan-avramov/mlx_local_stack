"""M86 W4 C1d (spikes/m86_w4_c1_drift.py), pure parts: the block-start partition (a block starting below T and ending
above it stays below), raw-logit bit equality on a known positive (X vs X) and a known negative (V vs X below T), the
fixture row counts / replacement status, the cluster bootstraps and every analysis branch. No model, no GPU."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m86_w4_c1_drift as D  # noqa: E402

T = D.GATE_T
K = D.K


def rows_for(P, n_blocks, *, below_eq=True, v_eq=False, d=1e-5):
    rows = []
    for b in range(n_blocks):
        start = P - 1 + b * K
        first = start + 1
        for j in range(K):
            rows.append({"block": b, "first": first, "slot": j, "t_eff": start + j + 1,
                         "eq_vt_x": below_eq if first < T else False, "eq_v_x": v_eq,
                         "kl_vt_x": 3e-4 + d, "kl_v_x": 3e-4, "kl_viso_x": 2e-4})
    return rows


def routes_for(P, n_blocks, *, break_at=None):
    out = []
    for b in range(n_blocks):
        first = P + b * K
        vt = {"d2_verify": 15, "gate:exact": 15, "native:verify": 1} if first < T else {"mma": 15, "gate:v1": 15,
                                                                                         "native:verify": 1}
        if b == break_at:
            vt = {"mma": 15, "gate:v1": 15}
        out.append({"block": b, "first": first, "routes": {"VT": vt}})
    return out


def run_fx(fid, P, n_blocks, **kw):
    return {"fixture": fid, "prompt_tokens": P, "prefill_identical": kw.pop("prefill_identical", True),
            "rows": rows_for(P, n_blocks, **{k: v for k, v in kw.items() if k != "break_at"}),
            "block_routes": routes_for(P, n_blocks, break_at=kw.get("break_at"))}


P = T - 256
NB = 140                 # 420 rows: 255 below (85 blocks), 165 above


def frozen_fx(fid, P_=None, n_cont=None, status="ok"):
    """A frozen fixture with its prompt ids and continuation (the replay schedule's source)."""
    P_ = P if P_ is None else P_
    n_cont = NB * K if n_cont is None else n_cont
    return {"fixture": fid, "status": status, "counts": D.side_counts(P_, n_cont), "prompt_ids": list(range(P_)),
            "continuation": list(range(n_cont))}


def docs(n=4, **kw):
    fx = {"fixtures": [frozen_fx(f"f{i}") for i in range(n)]}
    run = {"status": "complete", "fixtures": [run_fx(f"f{i}", P, NB, **kw) for i in range(n)]}
    return fx, run


# ================================================================================================ partition
def test_partition_by_block_start_not_t_eff():
    Ps = T - 1                                    # block 0 starts with first = T - 1: rows t_eff T-1, T, T+1
    rows = rows_for(Ps, 3)
    below, above = D.partition(rows)
    assert [r["t_eff"] for r in below] == [T - 1, T, T + 1]      # the straddling block stays below as a whole
    assert all(r["first"] >= T for r in above) and len(above) == 6
    assert D.block_firsts(Ps, 9) == [T - 1, T + 2, T + 5]


def test_side_counts_and_fixture_status():
    c = D.side_counts(P, NB * K)
    assert c == {"rows": 420, "below": 258, "above": 162, "blocks": 140}
    assert D.fixture_status(c) == "ok"
    assert D.fixture_status(D.side_counts(P, 100)) == "below_short"        # 99 rows: < 128 below
    assert D.fixture_status(D.side_counts(P, 300)) == "above_short"
    assert D.fixture_status(D.side_counts(T + 10, 900)) == "below_short"


# ========================================================================================== raw-logit equality
def test_raw_equality_known_positive_x_vs_x():
    rng = np.random.default_rng(0)
    x = rng.standard_normal(4096).astype(np.float32)
    assert D.raw_equal(x, x.copy())
    assert D.raw_equal(x.tobytes(), x.copy().tobytes())
    assert D.row_sha(x) == D.row_sha(x.copy())


def test_raw_equality_known_negative_v_vs_x():
    rng = np.random.default_rng(1)
    x = rng.standard_normal(4096).astype(np.float32)
    v = x.copy()
    v[17] = np.nextafter(v[17], np.float32(np.inf))                  # one ulp on one logit
    assert not D.raw_equal(v, x) and D.row_sha(v) != D.row_sha(x)
    z, nz = np.zeros(3, np.float32), np.array([0.0, -0.0, 0.0], np.float32)
    assert not D.raw_equal(z, nz)                                     # bitwise, not ==
    assert not D.raw_equal(x, x.astype(np.float64))                   # dtype is part of the bits


# ================================================================================================== analyze
def test_analyze_pass_and_descriptive():
    fx, run = docs()
    r = D.analyze(fx, run)
    assert r["verdict"] == "PASS" and not r["fail"] and not r["inconclusive"]
    f0 = r["per_fixture"]["f0"]
    assert f0["below"] == 258 and f0["above"] == 162 and f0["below_unequal"] == 0
    assert f0["above_diff"]["mean"] == pytest.approx(1e-5) and f0["above_diff"]["clusters"] == 54
    pooled = r["descriptive"]["pooled_above_diff_kl_vt_x_minus_kl_v_x"]
    assert pooled["prompts"] == 4 and pooled["ci95"][0] - 1e-15 <= pooled["mean"] <= pooled["ci95"][1] + 1e-15


def test_analyze_below_t_bit_inequality_fails():
    fx, run = docs()
    run["fixtures"][2]["rows"][10]["eq_vt_x"] = False
    r = D.analyze(fx, run)
    assert r["verdict"] == "FAIL" and "f2" in r["fail"][0]


def test_above_t_inequality_is_not_a_failure():
    fx, run = docs()
    assert all(not x["eq_vt_x"] for x in D.partition(run["fixtures"][0]["rows"])[1])
    assert D.analyze(fx, run)["verdict"] == "PASS"


def test_below_rows_missing_after_replacement_inconclusive():
    fx, run = docs()
    fx["fixtures"][1].update(status="below_missing", replaced=True)
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE" and any("after one replacement" in s for s in r["inconclusive"])


@pytest.mark.parametrize("kw,why", [({"v_eq": True}, "known negative"), ({"prefill_identical": False}, "prefill"),
                                    ({"break_at": 3}, "routes off the gate")])
def test_controls_inconclusive(kw, why):
    fx, run = docs(**kw)
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE" and any(why in s for s in r["inconclusive"])


def test_incomplete_evidence_and_above_shortfall():
    fx, run = docs()
    run["fixtures"] = run["fixtures"][:3]
    assert D.analyze(fx, run)["verdict"] == "INCONCLUSIVE"
    fx, run = docs()
    run["status"] = "aborted"
    assert D.analyze(fx, run)["verdict"] == "INCONCLUSIVE"
    fx, run = docs()
    fx["fixtures"][0] = frozen_fx("f0", n_cont=300)          # a frozen 300-token continuation: the schedule is 300 rows
    run["fixtures"][0] = run_fx("f0", P, 100)               # 300 rows: above-T shortfall only shortens the description
    r = D.analyze(fx, run)
    assert r["verdict"] == "PASS" and r["descriptive"]["shortfalls"]


# ======================================================================================= fix round 1: F3, S6, S5
@pytest.mark.parametrize("n", [0, 1, 3, 5])
def test_f3_analyze_needs_exactly_four_fixtures(n):
    fx, run = docs(n=n)
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE" and any("distinct fixture" in s for s in r["inconclusive"])


def test_f3_duplicate_fixture_ids_do_not_count_twice():
    fx, run = docs()
    fx["fixtures"][3]["fixture"] = "f0"
    run["fixtures"][3]["fixture"] = "f0"
    assert D.analyze(fx, run)["verdict"] == "INCONCLUSIVE"


def test_f3_below_missing_counts_as_present_but_inconclusive():
    fx, run = docs()
    fx["fixtures"][2] = dict(fx["fixtures"][2], status="below_missing", replaced=True)
    run["fixtures"] = [r for r in run["fixtures"] if r["fixture"] != "f2"]
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE"
    assert not any("distinct fixture" in s for s in r["inconclusive"])            # 4 present: the count is met
    assert any("after one replacement" in s for s in r["inconclusive"])
    fx["fixtures"][2]["replaced"] = False
    assert any("NO replacement" in s for s in D.analyze(fx, run)["inconclusive"])


def test_f3_run_of_a_fixture_not_in_the_file():
    fx, run = docs()
    run["fixtures"].append(run_fx("f9", P, NB))
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE" and any("f9" in s for s in r["inconclusive"])


def test_s6_rows_missing_against_the_frozen_schedule_are_missing_evidence():
    """S6: the frozen 420-row fixture, a run that supplies only 300 rows (>= 128 below): INCONCLUSIVE (missing evidence),
    never a PASS with an above-T shortfall."""
    fx, run = docs()
    run["fixtures"][1] = run_fx("f1", P, 100)
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE" and any("missing from the run" in s for s in r["inconclusive"])
    assert r["per_fixture"]["f1"]["below"] >= D.MIN_SIDE


@pytest.mark.parametrize("mutate,why", [
    (lambda rows: rows.pop(200), "missing from the run"),
    (lambda rows: rows.append(dict(rows[-1], block=999, first=1, t_eff=1)), "outside the frozen replay schedule"),
    (lambda rows: rows[5].update(first=rows[5]["first"] + 3), "another first"),
    (lambda rows: rows.append(dict(rows[0])), "recorded twice"),
])
def test_s6_schedule_mismatches(mutate, why):
    fx, run = docs()
    mutate(run["fixtures"][0]["rows"])
    r = D.analyze(fx, run)
    assert r["verdict"] in ("INCONCLUSIVE", "FAIL") and r["verdict"] != "PASS"
    sp = D.schedule_problems("f0", D.replay_schedule(fx["fixtures"][0]), run["fixtures"][0], P)
    assert any(why in s for s in sp)


def test_s6_route_records_and_prompt_length_against_the_schedule():
    fx, run = docs()
    run["fixtures"][0]["block_routes"].pop()
    run["fixtures"][1]["prompt_tokens"] = P + 1
    r = D.analyze(fx, run)
    assert r["verdict"] == "INCONCLUSIVE"
    assert any("f0" in s and "route records" in s for s in r["inconclusive"])
    assert any("f1" in s and "prompt_tokens" in s for s in r["inconclusive"])


def test_s6_schedule_matches_run_fixture_layout():
    sched = D.replay_schedule(frozen_fx("f0", P_=10, n_cont=7))
    assert sched == {(0, 0): (10, 10), (0, 1): (10, 11), (0, 2): (10, 12), (1, 0): (13, 13), (1, 1): (13, 14),
                     (1, 2): (13, 15)}
    assert D.replay_schedule({"fixture": "f0"}) is None


def test_fixtures_file_without_the_frozen_schedule_is_refused():
    doc = {"schema": D.SCHEMA_FIXTURES, "status": "complete", "bindings": {"ids_sha256": "i", "proof_sha256": "p",
                                                                           "gate_t": T},
           "fixtures": [frozen_fx("f0"), {"fixture": "f1", "status": "ok"}, {"fixture": "f2", "status": "below_missing"}]}
    p = D.fixtures_problems(doc, "i", "p")
    assert len(p) == 1 and "f1" in p[0]


# --- S5: run_fixture on fakes (no mlx, no GPU): X / V / V_T on their own caches, the viso probe on XP only
class _Cache:
    def __init__(self, name, length):
        self.name, self.length, self.state = name, length, []


class _Txn:
    def __init__(self, cache, k, kernel, leaky, log):
        self.cache, self.length, self.kernel, self.leaky, self.log = cache, k, kernel, leaky, log

    def commit(self, n):
        self.log.append((self.cache.name, self.kernel, n))
        if n:
            self.cache.state.append(self.kernel)
            self.cache.length += n
        elif self.leaky:
            self.cache.state.append("leak")           # an inexact rollback leaves state behind

    def abort(self):
        pass


class _LM:
    def __init__(self, t4, leaky):
        self.t4, self.leaky, self.log, self.last_routes = t4, leaky, [], {}

    def speculative_verify_logits(self, block, cache, sampler):
        hook = self.t4.hook
        first = cache.length + 1
        kernel = "V" if hook == "V" or (hook == "VT" and first >= T) else "X"
        self.last_routes = ({"gate:exact": 1, "d2_verify": 1} if kernel == "X" else {"gate:v1": 1, "mma": 1}) \
            if hook == "VT" else ({"d2_verify": 1} if kernel == "X" else {"mma": 1})
        seed = abs(hash((kernel, tuple(cache.state), cache.length))) % (2 ** 32)
        logits = np.random.default_rng(seed).standard_normal((1, block.shape[1], 16)).astype(np.float32)
        return None, None, _Txn(cache, block.shape[1], kernel, self.leaky, self.log), logits


def _fake_mx():
    import types

    def lse(v, axis=-1, keepdims=False):
        m = v.max(axis=axis, keepdims=True)
        out = m + np.log(np.exp(v - m).sum(axis=axis, keepdims=True))
        return out if keepdims else out.squeeze(axis)
    core = types.ModuleType("mlx.core")
    core.array, core.array_equal, core.float32, core.logsumexp = np.array, np.array_equal, np.float32, lse
    core.eval = lambda *a: None
    core.clear_cache = lambda: None
    mlx = types.ModuleType("mlx")
    mlx.core = core
    fast = types.ModuleType("mlx_vlm.tq4_fast")
    fast.route_counts = lambda: {}
    vlm = types.ModuleType("mlx_vlm")
    vlm.tq4_fast = fast
    return {"mlx": mlx, "mlx.core": core, "mlx_vlm": vlm, "mlx_vlm.tq4_fast": fast}


@pytest.mark.parametrize("leaky", [False, True])
def test_s5_below_t_comparison_uses_unprobed_caches(monkeypatch, leaky):
    """S5: X, V and V_T each on their own cache, never probed; viso is V on a separate X-written cache XP. Even with an
    inexact probe rollback (leaky), the below-T V_T-vs-X bit comparison is untouched (all equal) and only XP's own X
    logits drift (eq_xp_x, reported)."""
    import types
    for k, v in _fake_mx().items():
        monkeypatch.setitem(sys.modules, k, v)
    t4 = types.SimpleNamespace(hook=None)
    t4.apply_to_model = lambda model, hook: setattr(t4, "hook", hook)
    lm = _LM(t4, leaky)
    made = []

    def served_caches(_lm, kind):
        c = _Cache(f"c{len(made)}", 0)
        made.append(c)
        return c

    def prefill(_lm, cache, prefix):
        cache.length = prefix.shape[1]
        return np.zeros(4, np.float32)
    w2 = D.w2
    monkeypatch.setattr(w2, "reset_request_state", lambda _lm: None)
    monkeypatch.setattr(w2, "served_caches", served_caches)
    monkeypatch.setattr(w2, "prefill", prefill)
    monkeypatch.setattr(w2, "route_delta", lambda c0: dict(lm.last_routes))
    monkeypatch.setattr(w2, "kl", lambda lp, lq: (np.exp(lp) * (lp - lq)).sum(axis=-1))
    Pf = T - 9                                              # blocks at T-9, T-6, T-3 below; T ... above
    fx = {"fixture": "f0", "prompt_ids": list(range(Pf)), "continuation": list(range(30))}
    hooks = {"X": "X", "V": "V", "VT": "VT"}
    r = D.run_fixture(None, lm, hooks, t4, fx, list(D.ARMS))
    names = {"X": made[0].name, "V": made[1].name, "VT": made[2].name, "XP": made[3].name}
    probes = [c for c, _k, n in lm.log if n == 0]
    assert probes and set(probes) == {names["XP"]}                  # only XP is ever probed (retain 0)
    assert all(k == "V" for c, k, n in lm.log if n == 0)
    below, above = D.partition(r["rows"])
    assert len(below) == 9 and len(above) == 21
    assert all(x["eq_vt_x"] for x in below)                          # unprobed X vs V_T below T: identical
    assert not any(x["eq_v_x"] for x in below)                       # the known negative
    assert all(x["eq_xp_x"] for x in r["rows"]) is (not leaky)       # XP drifts only on a leaky rollback
    assert r["probe_cache"] == D.PROBE_CACHE and r["prefill_identical"]
    assert D.schedule_problems("f0", D.replay_schedule(fx), r, Pf) == []
    assert D.route_problems(r) == []


def test_bootstraps_are_deterministic():
    cl = [[0.1, 0.2, 0.3], [0.0, 0.1, 0.1], [0.5, 0.4, 0.6]]
    a, b = D.cluster_bootstrap(cl), D.cluster_bootstrap(cl)
    assert a == b and a["ci95"][0] <= a["mean"] <= a["ci95"][1] and a["clusters"] == 3
    assert D.cluster_bootstrap([])["mean"] is None
    t = D.two_stage_bootstrap([cl, cl[:2]])
    assert t["prompts"] == 2 and t["ci95"][0] <= t["mean"] <= t["ci95"][1]
