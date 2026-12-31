"""R1 served identity v0.5: an APC candidate arm (M87 stage 3, part D 1 of `docs/specs/s46-m87-s3-certify.md`).

The candidate keeps today's forks and differs from the base in the registry's APC keys alone; it runs with the APC
environment, the pool is emptied before every request, and each row carries the worker's route line. Fix round (Sol 8,
9, F3): both arms run under the option with the prefill-cuts hook, every row carries the measured chunk lengths of its
prefill, and compare gives one verdict for the one model, axis by axis, with the exit code following it.
Fakes only: no router, no model, no GPU.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from bench import m86_w4_served as W
from bench import m87_s2_served as S2
from bench import r1_identity as R
from bench.tests.r1_identity_frozen import support as S

KEYS = "    apc_max_hot: 1\n    apc_memory_limit_gb: 8\n"


def candidate_registry(extra: str = KEYS) -> str:
    """The base registry plus `extra` lines on the first pick's entry (V_MODEL)."""
    head = f"  - name: {S.VISION_B}\n    type: text\n    hf_path: example/{S.VISION_B}\n"
    base = S.registry_yaml()
    assert head in base
    return base.replace(head, head + extra)


def make_apc_arms(world: dict, arms: Path, extra: str = KEYS) -> None:
    """today (the base's gitlinks, nothing else) and r1 (today's gitlinks, the registry plus `extra`), one commit each."""
    today = {sub: world["old"][sub] for sub, _ in S.SUBMODULES}
    W.make_arm(world["repo"], world["base"], arms / "today", "v", today, sync=False, message="arm today", allow_empty=True)
    wt = arms / "r1"
    W.make_arm(world["repo"], world["base"], wt, "v", today, sync=False, message="arm r1 apc", allow_empty=True)
    (wt / "main_models.yaml").write_text(candidate_registry(extra))
    S.sh(["git", "commit", "-q", "-a", "--amend", "--no-edit"], wt)


def prove(world, arms, out, *extra) -> int:
    return R.main(["prove-arms", *S.arm_flags(world), "--arms-dir", str(arms), "--out", str(out), *extra])


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("r1apc")
    w = S.build_world(root)
    w["arms_dir"] = root / "arms"
    make_apc_arms(w, w["arms_dir"])
    w["proof"] = root / "proof.json"
    assert prove(w, w["arms_dir"], w["proof"], "--apc-candidate") == 0
    w["fixtures"] = root / "fixtures.json"
    assert S.freeze(w, w["fixtures"], "--apc-candidate", relabel=True) == 0
    w["doc"] = S.load(w["fixtures"])
    return w


# ---------------------------------------------------------------------------------------------- fake APC router
STEP = 512                            # the registry's prefill_step_size of the first pick


def prefill_chunks(P: int, stops) -> list:
    """The chunk lengths of a cold chunked prefill as `generate/ar.py` runs it: steps of STEP up to P - 1 (the last token
    is the final prompt step), each stop in `stops` landing a chunk exactly there and the steps restarting from it."""
    out, at = [], 0
    for stop in sorted({s for s in stops if 0 < s < P - 1}) + [P - 1]:
        while at < stop:
            n = min(STEP, stop - at)
            out.append(n)
            at += n
    return out


class ApcKnobs(S.Knobs):
    def __init__(self, **kw):
        self.route = {}               # {fixture: route name} (default "cold": the pool emptied, a cold start)
        self.restored = {}            # {fixture: restored tokens}
        self.extra_cut = {}           # {fixture: a capture the pool stores; off the STEP grid it is also a cut (a defect)}
        self.no_route_times = {}      # {fixture: how many attempts write no route line}
        self.no_prefill = set()       # fixtures whose prefill line never comes
        self.kernels_differ = set()   # fixtures that take another kernel route on this arm
        self.draft_differ = set()     # fixtures whose recorded predictor differs on this arm
        self.worker_apc_env = True
        self.worker_hook = True       # the worker carries the cuts hook on PYTHONPATH
        self.max_hot = 1
        self.apc_flag_value = "1"
        self.long_reaches = True      # long-128k's served prompt reaches the certified length
        super().__init__(**kw)


class FakeApcLive(S.FakeLive):
    """The support router, plus what the option reads: the cuts hook on both arms (its `SABLE_R1_PREFILL` line per
    prefill, as `bench.r1_prefill_cuts` writes it), and on the candidate the APC environment, /metrics, the pool reset and
    the route / store lines in the shape of the committed stage 1 / 2 worker logs."""

    def __init__(self, arm, pre, knobs):
        super().__init__(arm, pre, knobs)
        self.cand = arm == "r1"
        self.logs: dict = {}
        self.resets = 0
        self.n = 0
        self.bonus = 0
        self.attempts: dict = {}
        fx = self.models[S.VISION_B]["fixtures"]
        f = next((x for x in fx if x["id"] == R.LONG128_ID), None)
        if f is not None and knobs.long_reaches:
            p = len(json.dumps(f["body"]["messages"])) // 4 + 1
            knobs.prompt_shift[(S.VISION_B, R.LONG128_ID)] = f["prompt_tokens_frozen"] - p

    def router_owner(self):
        o = super().router_owner()
        o["env"] = {**o["env"], "PYTHONPATH": str(R.CUTS_HOOK), "SABLE_MODEL_LOG_DIR": "/nonexistent/logs",
                    **(S2.APC_ENV if self.cand else {})}
        return o

    def worker_facts(self):
        w = super().worker_facts()
        if self.k.worker_hook:
            w["env"] = {**w["env"], "PYTHONPATH": str(R.CUTS_HOOK)}
        if self.cand:
            w["argv"] += ["--apc-max-hot", self.k.apc_flag_value, "--apc-memory-limit-gb", "8"]
            if self.k.worker_apc_env:
                w["env"] = {**w["env"], **S2.APC_ENV}
        return w

    def worker_health(self):
        h = super().worker_health()
        h["tq4_attention"]["route_counts"]["p2s"] = self.bonus
        return {**h, "apc_enabled": True} if self.cand else h

    def worker_metrics(self):
        return {"server": {"apc": {"serial": {"max_hot": self.k.max_hot, "memory_limit_bytes": 8 << 30}}}}

    def cache_reset(self):
        self.resets += 1
        return {"status": "ok"}

    def log_size(self, path):
        return len(self.logs.get(str(path), ""))

    def log_window(self, path, start, end):
        return self.logs.get(str(path), "")[start:end]

    def sleep(self, s):
        pass

    def chat(self, rid, headers, body, timeout):
        res = super().chat(rid, headers, body, timeout)
        fid = rid[len(self.model) + 1:].rsplit("/p", 1)[0]
        self.n += 1
        res["response_id"] = rsp = f"chatcmpl-{self.arm}-{self.n}"
        path = str(S2.worker_log({"SABLE_MODEL_LOG_DIR": "/nonexistent/logs"}, None, self.model))
        k = self.k
        if fid in k.kernels_differ:
            self.bonus += 1
        if fid in k.draft_differ:
            res["draft"] = {**(res.get("draft") or {}), "draft_kind": "mtp"}
        self.attempts[fid] = self.attempts.get(fid, 0) + 1
        f = {x["id"]: x for x in self.models[self.model]["fixtures"]}[fid]
        P = res["prompt_tokens"]
        lines = [f"SABLE_MODEL_ATTEMPT id={rsp}"]
        extra = [k.extra_cut[fid]] if self.cand and fid in k.extra_cut else []
        if fid not in k.no_prefill:
            chunks = prefill_chunks(P, [f["last_user_at"]] + [c for c in extra if c % STEP])
            lines.append("SABLE_R1_PREFILL " + json.dumps({"aborted": False, "chunks": chunks, "end": sum(chunks),
                                                           "pid": self.pid, "start": 0}, sort_keys=True))
        if self.cand:
            if self.attempts[fid] > k.no_route_times.get(fid, 0):
                lines.append(f"SABLE_APC request={rsp} route={k.route.get(fid, 'cold')} "
                             f"restored_tokens={k.restored.get(fid, 0)} prefill_tokens={P}")
            for cut in [f["last_user_at"], P] + extra:
                lines.append(f"SABLE_APC request={rsp} store=1 boundary={cut} layers=64 phase=prefill")
        self.logs[path] = self.logs.get(path, "") + "\n".join(lines) + "\n"
        return res


def run(world, arm, out, knobs=None, flag=True, models=S.VISION_B):
    """One arm under the option (both arms carry it: the cuts are measured on both)."""
    k = knobs or ApcKnobs()
    holder = {}

    def factory(pre):
        holder["fake"] = FakeApcLive(arm, pre, k)
        return holder["fake"]
    ns = argparse.Namespace(arm=arm, arm_worktree=str(world["arms_dir"] / arm), fixtures=str(world["fixtures"]),
                            proof=str(world["proof"]), out=str(out), models=models, limit=None, timeout=None,
                            ready_timeout=5.0, estimate_h=None, apc_candidate=flag)
    return R.cmd_run(ns, live_factory=factory), holder.get("fake")


def both(world, tmp_path, k_r1=None, k_today=None):
    recs = {}
    for arm, k in (("today", k_today), ("r1", k_r1)):
        out = tmp_path / f"{arm}.json"
        rc, _ = run(world, arm, out, k)
        assert rc == 0, arm
        recs[arm] = [out]
    return recs


def verdict(world, tmp_path, recs, rcs=None):
    out = tmp_path / "verdict.json"
    rc = S.compare(world, recs, out)
    assert out.exists(), rc
    if rcs is not None:
        rcs.append(rc)
    return S.load(out)["models"][S.VISION_B]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(S2, "ROUTE_WAIT_S", 0.05)


# --------------------------------------------------------------------------------------------------- proof
def test_proof_states_the_candidate_and_its_keys(world):
    p = S.load(world["proof"])
    assert p["apc_candidate"] == {"label": "r1", "keys": {S.VISION_B: {"apc_max_hot": 1, "apc_memory_limit_gb": 8}},
                                  "env": S2.APC_ENV}
    assert p["gitlinks"]["today"] == p["gitlinks"]["r1"]
    assert [e["path"] for e in p["cross_diff"]] == ["main_models.yaml"]


@pytest.mark.parametrize("extra,why", [
    (KEYS + "    max_tokens_note: 1\n", "line added"),
    ("    apc_max_hot: 1\n", "an APC entry carries both keys"),
])
def test_proof_refuses_a_registry_that_differs_beyond_the_keys(tmp_path, extra, why, capsys):
    w = S.build_world(tmp_path)
    make_apc_arms(w, tmp_path / "arms", extra)
    assert prove(w, tmp_path / "arms", tmp_path / "p.json", "--apc-candidate") == R.EXIT_REFUSED
    assert why in capsys.readouterr().err
    # without the option the same arms are refused as before (the registry must be byte-identical)
    assert prove(w, tmp_path / "arms", tmp_path / "q.json") == R.EXIT_REFUSED


# --------------------------------------------------------------------------------------------------- freeze
def test_freeze_adds_long_128k_for_the_first_pick_only_under_the_option(world):
    doc = world["doc"]
    assert doc["apc_candidate"] is True
    ids = {m["model"]: [f["id"] for f in m["fixtures"]] for m in doc["models"]}
    assert R.LONG128_ID in ids[S.VISION_B] and all(R.LONG128_ID not in v for k, v in ids.items() if k != S.VISION_B)
    f = S.fx(doc, S.VISION_B, R.LONG128_ID)
    assert f["prompt_tokens_frozen"] >= R.LONG128_TARGET and f["certified_length"] == R.LONG128_TARGET
    assert all(isinstance(x.get("last_user_at"), int) for m in doc["models"] for x in m["fixtures"])


# ------------------------------------------------------------------------------------------------------ run
def test_both_arms_measure_the_cuts_and_the_candidate_rows_carry_the_route(world, tmp_path):
    rc, fake = run(world, "r1", tmp_path / "r1.json")
    assert rc == 0
    rec = S.load(tmp_path / "r1.json")
    rows = [r for p in rec["models"][0]["processes"] for r in p["rows"]]
    assert fake.resets == len(rows) == len(fake.sent)
    assert rec["apc_candidate"]["keys"] == S.load(world["proof"])["apc_candidate"]["keys"]
    assert rec["prefill_cuts"]["hook_sha256"] == R.sha256_file(R.CUTS_HOOK / "sitecustomize.py")
    for r in rows:
        assert r["apc"]["routes"][-1]["route"] == "cold" and r["apc"]["reset"] is True
        assert S.fx(world["doc"], S.VISION_B, r["fixture"])["last_user_at"] in r["apc"]["captures"]
        assert r["prefills"] and r["prefills"][0]["start"] == 0 and r["kernels"] == {"mma": 1}
    rc, fake = run(world, "today", tmp_path / "t.json")
    t = S.load(tmp_path / "t.json")
    assert rc == 0 and fake.resets == 0 and "apc_candidate" not in t and t["prefill_cuts"] == rec["prefill_cuts"]
    assert all(r["prefills"] and "apc" not in r for p in t["models"][0]["processes"] for r in p["rows"])


@pytest.mark.parametrize("arm,knobs,flag,rc", [
    ("r1", dict(worker_apc_env=False), True, R.EXIT_ABORT),       # the worker lacks the APC environment
    ("r1", dict(max_hot=2), True, R.EXIT_ABORT),                  # the pool is not at the proven keys
    ("today", dict(worker_hook=False), True, R.EXIT_ABORT),       # the worker does not carry the cuts hook
    ("r1", {}, False, R.EXIT_REFUSED),                             # the candidate run without the option
    ("today", {}, False, R.EXIT_REFUSED),                          # today without it: its cuts would not be measured
])
def test_candidate_run_refuses_or_aborts(world, tmp_path, arm, knobs, flag, rc):
    got, fake = run(world, arm, tmp_path / "x.json", ApcKnobs(**knobs), flag=flag)
    assert got == rc and (fake is None or not fake.sent)


def test_missing_route_line_sends_again_once_then_aborts(world, tmp_path):
    rc, fake = run(world, "r1", tmp_path / "a.json", ApcKnobs(no_route_times={"math500-1": 1}))
    assert rc == 0 and fake.sent.count((S.VISION_B, "math500-1", 1)) == 2      # process 1 sent it again, once
    rc, fake = run(world, "r1", tmp_path / "b.json", ApcKnobs(no_route_times={"math500-1": 2}))
    assert rc == R.EXIT_ABORT


def test_the_hook_directory_holds_the_hook_alone(tmp_path, monkeypatch):
    d = tmp_path / "hook"
    d.mkdir()
    (d / "sitecustomize.py").write_text("")
    monkeypatch.setattr(R, "CUTS_HOOK", d)
    assert R.cuts_facts()["hook_sha256"]
    (d / "json.py").write_text("")             # would shadow a module of every process the router starts
    with pytest.raises(R.Refused, match="more than the hook"):
        R.cuts_facts()


# -------------------------------------------------------------------------------------------------- compare
def test_compare_gives_one_verdict_axis_by_axis_and_allows_exactly_the_apc_difference(world, tmp_path):
    rcs = []
    v = verdict(world, tmp_path, both(world, tmp_path), rcs)
    assert v["verdict"] == "IDENTICAL" and v["configuration_differences"] == []
    ax = v["apc_axes"]
    assert ax["long context"]["longest_prompt"] >= R.LONG128_TARGET
    fields = ("answers_equal", "reused_none", "served_by_apc", "cuts_measured", "cuts_equal", "kernels_equal",
              "predictor_equal", "covered", "carries")
    assert all(a[f] for a in ax.values() for f in fields), ax
    doc = S.load(tmp_path / "verdict.json")
    assert doc["apc_verdict"]["verdict"] == doc["overall"] == "CARRIES" and rcs == [R.EXIT_OK]
    assert doc["apc_verdict"]["carried"] == sorted(ax)


@pytest.mark.parametrize("knobs,axis,field", [
    (dict(route={"math500-1": "bypass"}), "reasoning", "served_by_apc"),
    (dict(route={"math500-1": "live"}), "reasoning", "served_by_apc"),
    (dict(restored={"math500-1": 64}), "reasoning", "served_by_apc"),
    (dict(cached_at=0), None, "reused_none"),
    (dict(extra_cut={"tool": 7}), "tools", "cuts_equal"),
    (dict(no_prefill={"math500-1"}), "reasoning", "cuts_measured"),
    (dict(kernels_differ={"math500-1"}), "reasoning", "kernels_equal"),
    (dict(draft_differ={"math500-1"}), "reasoning", "predictor_equal"),
    (dict(flip={(S.VISION_B, "humanevalplus-1")}), "code", "answers_equal"),
    (dict(long_reaches=False), "long context", "covered"),
])
def test_compare_names_the_axis_that_does_not_carry_and_the_verdict_follows(world, tmp_path, knobs, axis, field):
    k = ApcKnobs(**knobs)
    if not k.long_reaches:              # both arms answer the long prompt below 128K
        recs = both(world, tmp_path, k, ApcKnobs(long_reaches=False))
    else:
        recs = both(world, tmp_path, k)
    rcs = []
    ax = verdict(world, tmp_path, recs, rcs)["apc_axes"]
    if axis is None:                    # the first request of the run reused tokens: whichever axis it belongs to
        axis = next(n for n, a in ax.items() if not a[field])
    assert ax[axis][field] is False and ax[axis]["carries"] is False and ax[axis]["why"]
    assert all(a["carries"] for n, a in ax.items() if n != axis)
    av = S.load(tmp_path / "verdict.json")["apc_verdict"]
    assert av["verdict"] == "DOES NOT CARRY" and axis in av["not_carried"] and rcs == [R.EXIT_DIFFERENT]


def test_the_tools_axis_needs_the_tool_called_on_both_arms(world, tmp_path):
    ax = verdict(world, tmp_path, both(world, tmp_path, ApcKnobs(tool_prose=True), ApcKnobs(tool_prose=True)))["apc_axes"]
    assert ax["tools"]["covered"] is False and ax["tools"]["answers_equal"] is True and not ax["tools"]["carries"]


@pytest.mark.parametrize("knobs", [dict(apc_flag_value="2"), dict(extra_argv=["--kv-bits", "8"])])
def test_compare_counts_any_other_configuration_difference(world, tmp_path, knobs):
    v = verdict(world, tmp_path, both(world, tmp_path, ApcKnobs(**knobs)))
    assert v["configuration_differences"] and v["verdict"] != "IDENTICAL"
    assert not any(a["carries"] for a in v["apc_axes"].values())


def _edit(path, fn):
    d = json.loads(path.read_text())
    fn(d)
    d.pop("sha256", None)
    path.write_text(json.dumps(d))


def _row0(d):
    return d["models"][0]["processes"][0]["rows"][0]


@pytest.mark.parametrize("arm,fn,why", [
    ("r1", lambda d: _row0(d).pop("apc"), "no APC route evidence"),
    ("today", lambda d: d.pop("prefill_cuts"), "ran without the prefill-cuts hook"),
    ("today", lambda d: _row0(d).pop("prefills"), "no prefill-cuts record"),
    ("r1", lambda d: d["prefill_cuts"].update(module_sha256="0" * 64), "different prefill-cuts hooks"),
])
def test_compare_refuses_records_without_the_evidence_of_the_option(world, tmp_path, capsys, arm, fn, why):
    recs = both(world, tmp_path)
    _edit(recs[arm][0], fn)
    out = tmp_path / "v.json"
    assert S.compare(world, recs, out) == R.EXIT_REFUSED and not out.exists()
    assert why in capsys.readouterr().err


# ------------------------------------------------------------------------------------- the cuts recorder itself
class _Profiler:
    """The surface of the fork's `PrefillProfiler` the chunk loop calls (`generate/ar.py`)."""

    def begin_chunk(self, tokens, live_terminal=False): ...
    def begin_layers(self, n_exec, live_terminal=False): ...
    def clear_active(self): ...
    def enter_layer(self): ...
    def after_forward(self, prompt_cache): ...
    def exit_layer(self): ...
    def safe_mark(self, phase, *outputs): ...
    def layer_mark(self, phase, *outputs, live_if_nonterminal=()): ...
    def end_chunk(self, keys): ...
    def finish(self, aborted=False): ...


def _drive(rec, start, chunks):
    at = start
    for n in chunks:
        rec.begin_chunk(n)
        rec.clear_active()
        rec.after_forward(None)
        rec.safe_mark("cache_post", [])
        at += n
        rec.end_chunk(at)
    rec.finish(aborted=False)


def test_the_recorder_replaces_from_env_and_writes_the_chunks_of_each_prefill(capsys):
    from bench import r1_prefill_cuts as C
    import types
    mod = types.SimpleNamespace(PrefillProfiler=_Profiler, from_env=lambda: None)
    C.install(mod)
    _drive(mod.from_env(), 4096, [512, 512, 100])
    line = [x for x in capsys.readouterr().err.splitlines() if x.startswith(C.PREFIX)][-1]
    assert R.parse_prefills(line) == [{"aborted": False, "chunks": [512, 512, 100], "end": 5220, "pid": R.os.getpid(),
                                       "start": 4096}]
    class Wider(_Profiler):
        def new_method(self): ...
    with pytest.raises(RuntimeError, match="new_method"):         # a profiler method the recorder lacks
        C.install(types.SimpleNamespace(PrefillProfiler=Wider, from_env=lambda: None))


def test_the_recorder_covers_the_forks_profiler():
    pp = pytest.importorskip("mlx_vlm.prefill_profile", reason="needs the fork (src/mlx-vlm or PYTHONPATH=../mlx-vlm)")
    from bench import r1_prefill_cuts as C
    import types
    C.install(types.SimpleNamespace(PrefillProfiler=pp.PrefillProfiler, from_env=pp.from_env))
