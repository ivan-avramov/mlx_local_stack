"""Hermetic tests of Part S on the stack side (`bench.m87_s2_served` run --witness, witness-verdict; spec s45 v0.6): the
fake server of `test_m87_s2_served`, which here also writes the witness's lines into the worker log. A full PASS, then
one seeded fault per check of the verdict, and the harness faults of the run (a witness that did not load, a fault inside
the witness). The witness itself, on a tiny model through the real pool, is `test_m87_s2_witness_worker.py`."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import m87_s2_served as M
from bench.tests import test_m87_s2_served as P

SHA = M.sha256_file(M.WITNESS_FILE)


def env_with_launch(w):
    """The router passes the launch's PYTHONPATH on to the worker; the fake does the same."""
    base = {"MLX_VLM_CACHE_SESSION_MAX": "1", **M.APC_ENV} if w.arm in M.APC_ARMS else {"MLX_VLM_CACHE_SESSION_MAX": "16"}
    pp = getattr(w, "pythonpath", None) or (getattr(w, "extra_env", None) or {}).get("PYTHONPATH")
    return {**base, **({"PYTHONPATH": pp} if pp else {})}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(P, "env_of", env_with_launch)


def entry(rid, event="select", **kw):
    return "SABLE_M87S2_WITNESS " + json.dumps({"request": rid, "event": event, "pid": 201, "witness_sha256": SHA,
                                                 "harness_sha256": "h" * 64, **kw}) + "\n"


def witnessed(w):
    """The fake worker with the witness: a select entry for every request, a check row for every warm one (the ways in
    turn, the known positives on the first)."""
    Base = P.factory(w)
    w.warm = 0

    class Live(Base):
        def chat(self, rid, headers, body, timeout):
            res = super().chat(rid, headers, body, timeout)
            f = w.fault
            if rid in f.get("no_witness", ()) or f.get("no_witness") == "all":
                return res
            if f.get("fault_once") == rid:
                f.pop("fault_once")
                w.log += entry(res["response_id"], "fault", fault="select: KeyError: 'slot'")
            cached = res["usage"]["prompt_tokens_details"]["cached_tokens"]
            kw = {"route": "cold" if not cached else "live", "boundary": cached, "tokens": res["prompt_tokens"]}
            if cached:
                way = M.WITNESS_WAYS[w.warm % len(M.WITNESS_WAYS)]
                w.warm += 1
                kw["check"] = {"route": {"live_cut": "live", "apc": "apc", "copy": "copy"}.get(way, "live"),
                               "boundary": cached, "retained_before": cached + 10, "kinds": ["prompt_end"],
                               "rows_after_written_by": ["decode"], "equal": True, "witness_s": 0.4,
                               "ways": [way], "positives": {k: True for k in M.WITNESS_POSITIVES} if w.warm == 1 else {}}
            w.log += entry(res["response_id"], **kw)
            w.log += entry(res["response_id"], "end", copies=2, copy_bytes=1 << 20, copy_s=0.1)
            return res

        def chat_cancel(self, rid, hdr, body, after, timeout):
            res = super().chat_cancel(rid, hdr, body, after, timeout)
            w.log += entry(res["response_id"], route="cold", boundary=0, tokens=100)
            return res
    return Live


@pytest.fixture(scope="module")
def sched(tmp_path_factory):
    p = P.freeze(tmp_path_factory.mktemp("sched"))
    doc, sha = M.load_schedule(p)
    return p, doc, sha


@pytest.fixture(scope="module")
def pair(sched, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(P, "env_of", env_with_launch)
    tmp = tmp_path_factory.mktemp("arms")
    rc, out, _ = P.run_arm(tmp / "plain", sched, "apc", mp)
    assert rc == 0, out.read_text()[-400:]
    rc2, out2, w = P.run_arm(tmp / "wit", sched, "apc", mp, live=witnessed, witness=True)
    assert rc2 == 0, out2.read_text()[-600:]
    mp.undo()
    return json.loads(out2.read_text()), json.loads(out.read_text()), w, out2, out


def verdict(sched, wrec, twin):
    return M.witness_verdict([(wrec, twin)], sched[1], sched[2])


def mutate_check(rec, rid, **kw):
    rec = copy.deepcopy(rec)
    for x in rec["rows"]:
        if x["rid"] == rid:
            for e in x["witness"]:
                if e.get("check"):
                    e["check"].update(kw)
    return rec


def warm_rid(rec, n=0):
    return [x["rid"] for x in rec["rows"] if (x.get("cached_tokens") or 0) > 0][n]


# -------------------------------------------------------------------------------------------------------- the run
def test_a_witnessed_run_records_the_witness_and_passes(sched, pair):
    wrec, twin, w, _, _ = pair
    assert wrec["args"]["witness"] is True and twin["args"]["witness"] is False
    assert w.extra_env["PYTHONPATH"] == str(M.WITNESS_HOOK)                  # only this option adds the path
    assert wrec["witness"]["module_sha256"] == SHA and not Path(wrec["witness"]["hook"]).is_absolute()
    assert sorted(p.name for p in M.WITNESS_HOOK.iterdir() if p.name != "__pycache__") == ["sitecustomize.py"]
    rows = [x for x in wrec["rows"] if not x.get("skipped")]
    assert all(any(e["event"] == "select" for e in x["witness"]) for x in rows)
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "PASS", (v["fails"][:3], v["voids"][:3])
    assert v["ways"] == sorted(M.WITNESS_WAYS) and v["positives"] == sorted(M.WITNESS_POSITIVES)
    assert v["costs"]["restores"] == w.warm


def test_the_verdict_command_writes_and_exits_by_the_verdict(sched, pair, tmp_path, capsys):
    _, _, _, wout, aout = pair
    a = SimpleNamespace(schedule=str(sched[0]), witnessed=[str(wout)], apc=[str(aout)], out=str(tmp_path / "v.json"))
    assert M.cmd_witness_verdict(a) == 0
    assert json.loads((tmp_path / "v.json").read_text())["verdict"] == "PASS"
    assert "PASS: 0 FAIL, 0 VOID" in capsys.readouterr().out
    assert M.cmd_witness_verdict(a) == 2                                   # never overwritten
    b = SimpleNamespace(**{**vars(a), "apc": [str(wout)], "out": str(tmp_path / "w.json")})
    assert M.cmd_witness_verdict(b) == 2                                   # the twin must be unwitnessed


def test_part_p_refuses_a_witnessed_record(sched, pair):
    wrec, _, _, _, _ = pair
    assert any("witnessed" in p for p in M.record_problems(wrec, "apc", sched[1], sched[2]))
    assert not M.record_problems(wrec, "apc", sched[1], sched[2], witnessed=True)


def test_witness_only_on_the_apc_arm(tmp_path, sched, monkeypatch):
    for arm in ("legacy", "apc-cold"):
        rc, _, _ = P.run_arm(tmp_path / arm, sched, arm, monkeypatch, live=witnessed, witness=True)
        assert rc == 2


def test_the_environment_check_accepts_exactly_the_hook_path(tmp_path, sched, monkeypatch):
    path, doc, _ = sched
    monkeypatch.setattr(M.s34, "arm_pins", lambda wt: P.pins(*P.PIN["apc"]))
    wt = P.worktree(tmp_path, M.MODELS[1], {"apc_max_hot": 2, "apc_memory_limit_gb": 45})
    w = P.World(doc, "apc")
    w.pythonpath = str(tmp_path)                    # the router got another path: refused before any request
    rc = M.cmd_run(P.run_args(path, "apc", wt, tmp_path / "r.json", witness=True), live_factory=witnessed(w))
    assert rc == M.EXIT_ABORT and not w.calls
    assert "PYTHONPATH is not exactly the witness hook" in json.loads((tmp_path / "r.json").read_text())["abort"]
    w2 = P.World(doc, "apc")
    w2.pythonpath = str(M.WITNESS_HOOK)             # an unwitnessed run with the hook on the path: refused too
    rc = M.cmd_run(P.run_args(path, "apc", wt, tmp_path / "r2.json"), live_factory=P.factory(w2))
    assert rc == M.EXIT_ABORT and not w2.calls
    assert "carries PYTHONPATH" in json.loads((tmp_path / "r2.json").read_text())["abort"]


def test_a_witness_that_did_not_load_is_a_harness_fault_never_a_pass(tmp_path, sched, monkeypatch):
    rc, out, w = P.run_arm(tmp_path, sched, "apc", monkeypatch, live=witnessed, witness=True,
                           fault={"no_witness": "all"})
    assert rc == M.EXIT_ABORT and "harness fault twice" in json.loads(out.read_text())["abort"]
    assert M.aborted_path(out).exists()


def test_a_fault_inside_the_witness_reruns_its_case(tmp_path, sched, monkeypatch):
    rid = "edit/X/t2"
    rc, out, w = P.run_arm(tmp_path, sched, "apc", monkeypatch, live=witnessed, witness=True,
                           fault={"fault_once": rid})
    rec = json.loads(out.read_text())
    assert rc == 0 and rec["status"] == "complete"
    assert [x["rid"] for x in rec["discarded"]] == ["edit/X/t1"]            # the case's first attempt, not graded
    assert [c[0] for c in w.calls].count(rid) == 2


# ------------------------------------------------------------------------------------------- seeded faults: verdict
def test_a_restore_that_differs_from_its_witness_fails(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = warm_rid(wrec)
    bad = mutate_check(wrec, rid, equal=False, state_diffs=[{"path": "[3]", "field": "keys[:offset]"}])
    v = verdict(sched, bad, twin)
    assert v["verdict"] == "FAIL" and rid in v["fails"][0] and "[3]" in v["fails"][0]


def test_a_restore_without_a_witness_copy_fails(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = warm_rid(wrec, 2)
    v = verdict(sched, mutate_check(wrec, rid, equal=False, missing=True, reason="no copy for this boundary"), twin)
    assert v["verdict"] == "FAIL" and "no witness copy" in v["fails"][0]


def test_a_warm_request_without_a_witness_row_fails(sched, pair):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    rid = warm_rid(wrec, 1)
    for x in wrec["rows"]:
        if x["rid"] == rid:
            x["witness"] = [e for e in x["witness"] if not e.get("check")]
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "FAIL" and any(rid in f and "no witness row" in f for f in v["fails"])


def test_a_label_of_other_tokens_fails(sched, pair):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    wrec["rows"][0]["witness"].append({"request": "x", "event": "label", "equal": False, "boundary": 77})
    assert verdict(sched, wrec, twin)["verdict"] == "FAIL"


def test_a_witness_that_changes_an_answer_is_void_and_named(sched, pair):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    rid = warm_rid(wrec, 3)
    x = next(x for x in wrec["rows"] if x["rid"] == rid)
    x["identity"]["content_sha256"] = "0" * 64
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "VOID" and any(rid in s and "the witness changed it" in s for s in v["voids"])
    moved = copy.deepcopy(pair[0])                    # another start, its witness row equal: VOID, named
    y = next(x for x in moved["rows"] if x["rid"] == rid)
    y["cached_tokens"] += 1
    for e in y["witness"]:
        if e.get("check"):
            e["check"]["boundary"] += 1
    v = verdict(sched, moved, twin)
    assert v["verdict"] == "VOID" and any(rid in s and "start" in s for s in v["voids"])


def test_a_differing_answer_after_a_differing_row_is_listed_not_void(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = warm_rid(wrec, 3)
    bad = mutate_check(wrec, rid, equal=False)
    next(x for x in bad["rows"] if x["rid"] == rid)["identity"]["content_sha256"] = "0" * 64
    v = verdict(sched, bad, twin)
    assert v["verdict"] == "FAIL" and not any("changed it" in s for s in v["voids"])


@pytest.mark.parametrize("way", M.WITNESS_WAYS)
def test_a_way_that_does_not_occur_is_void_and_named(sched, pair, way):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    for x in wrec["rows"]:
        for e in x.get("witness") or []:
            if e.get("check"):
                e["check"]["ways"] = [k for k in e["check"]["ways"] if k != way]
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "VOID" and v["voids"] == [f"way `{way}` did not occur"]


@pytest.mark.parametrize("positive", M.WITNESS_POSITIVES)
def test_a_known_positive_that_never_fires_is_void(sched, pair, positive):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    for x in wrec["rows"]:
        for e in x.get("witness") or []:
            if (e.get("check") or {}).get("positives"):
                e["check"]["positives"][positive] = False
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "VOID" and positive in v["voids"][0]


def test_two_settings_count_together_toward_the_ways(sched, pair):
    wrec, twin = pair[0], pair[1]
    a, b = copy.deepcopy(wrec), copy.deepcopy(wrec)
    for rec, keep in ((a, {"apc"}), (b, set(M.WITNESS_WAYS) - {"apc"})):
        for x in rec["rows"]:
            for e in x.get("witness") or []:
                if e.get("check"):
                    e["check"]["ways"] = [k for k in e["check"]["ways"] if k in keep]
    assert M.witness_verdict([(a, twin), (b, twin)], sched[1], sched[2])["verdict"] == "PASS"
    assert M.witness_verdict([(b, twin)], sched[1], sched[2])["verdict"] == "VOID"


def test_the_twin_must_have_the_same_build_and_settings(pair):
    wrec, twin = pair[0], pair[1]
    assert M.twin_of(wrec, [twin]) is twin
    other = copy.deepcopy(twin)
    other["args"]["apc_max_hot"] = 1
    assert M.twin_of(wrec, [other]) is None
    other = copy.deepcopy(twin)
    other["registry_sha256"] = "0" * 64
    assert M.twin_of(wrec, [other]) is None


def test_the_witness_lines_of_a_request_are_parsed_and_checked():
    text = entry("r1", route="live", boundary=5) + entry("r2", route="cold", boundary=0) + "noise\n"
    assert [e["request"] for e in M.witness_entries(text, "r1", SHA)] == ["r1"]
    with pytest.raises(S1_FAULT):
        M.witness_entries(entry("r1", "end"), "r1", SHA)                     # no select: not loaded
    with pytest.raises(S1_FAULT):
        M.witness_entries(entry("r1", route="live", boundary=5), "r1", "0" * 64)   # another witness file
    with pytest.raises(S1_FAULT):
        M.witness_entries(text + entry("r1", "fault", fault="boom"), "r1", SHA)
    assert Path(M.WITNESS_FILE).name == "m87_s2_witness.py"


S1_FAULT = M.S1.InstrumentFault


# ============================================================================ the checker's tests (fix round 1)
# Copied from the checker's `test_m87_s2_witness_check.py` (stack side and the start-up hook); what they assert is kept.
def _with_select_only(rec, rid, boundary):
    """A cancelled request (cached_tokens None) that the worker restored warm: a select entry, no check."""
    rec = copy.deepcopy(rec)
    x = next(x for x in rec["rows"] if x["rid"] == rid)
    sha = (x.get("witness") or [{}])[0].get("witness_sha256", "0" * 64)
    x["witness"] = [e for e in x.get("witness") or [] if e.get("event") != "select"] + [
        {"request": "r", "event": "select", "route": "live", "boundary": boundary, "tokens": boundary + 5,
         "witness_sha256": sha}]
    return rec


def test_a_warm_cancelled_request_without_a_witness_row_fails(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = next(r["rid"] for r in sched[1]["requests"] if r["cancel"])
    v = verdict(sched, _with_select_only(wrec, rid, 4096), twin)
    assert v["verdict"] == "FAIL", (v["verdict"], v["voids"][:2])


def test_a_cancelled_request_records_its_start_and_is_compared_by_it(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = next(r["rid"] for r in sched[1]["requests"] if r["cancel"])
    for rec in (wrec, twin):                                     # both apc arms carry the route line's start
        x = next(x for x in rec["rows"] if x["rid"] == rid)
        assert M.route_start(x) == 0 and x["cached_tokens"] is None
    moved = copy.deepcopy(wrec)
    next(x for x in moved["rows"] if x["rid"] == rid)["routes"][-1]["restored_tokens"] = 7
    v = verdict(sched, moved, twin)
    assert v["verdict"] == "VOID" and any(rid in s and "start 7" in s for s in v["voids"]), v["voids"]
    gone = copy.deepcopy(wrec)
    next(x for x in gone["rows"] if x["rid"] == rid)["routes"] = []
    assert verdict(sched, gone, twin)["verdict"] == "VOID"
    partial = copy.deepcopy(wrec)                                # its partial answer is not compared
    next(x for x in partial["rows"] if x["rid"] == rid)["reply"]["content"] = "other"
    assert verdict(sched, partial, twin)["verdict"] == "PASS"


def test_a_cut_that_differs_from_its_prompt_end_copy_fails(sched, pair):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    x = next(x for x in wrec["rows"] if x["rid"] == warm_rid(wrec))
    x["witness"].append({"request": "r", "event": "cut", "where": "before the replay", "boundary": 9, "equal": False,
                         "diffs": [{"path": "[0]", "field": "cache[0]"}], "witness_sha256": SHA})
    v = verdict(sched, wrec, twin)
    assert v["verdict"] == "FAIL" and any("cut to the prompt end at 9" in f for f in v["fails"])
    ok = copy.deepcopy(pair[0])
    next(x for x in ok["rows"] if x["rid"] == warm_rid(ok))["witness"].append(
        {"request": "r", "event": "cut", "where": "before the replay", "boundary": 9, "equal": True, "diffs": []})
    assert verdict(sched, ok, twin)["verdict"] == "PASS"


def test_a_row_over_several_copies_not_shown_equal_fails(sched, pair):
    wrec, twin = pair[0], pair[1]
    rid = warm_rid(wrec, 1)
    v = verdict(sched, mutate_check(wrec, rid, copies_for_key=2), twin)            # equal, but copies not shown equal
    assert v["verdict"] == "FAIL" and any(rid in f and "not shown equal" in f for f in v["fails"])
    assert verdict(sched, mutate_check(wrec, rid, copies_for_key=2, copies_equal=True), twin)["verdict"] == "PASS"


def test_the_twin_must_be_of_the_same_pins_and_schedule(pair):
    wrec, twin = pair[0], pair[1]
    for field, value in (("pins", {"vlm": "0" * 7}), ("schedule_sha256", "0" * 64), ("model", "other")):
        other = copy.deepcopy(twin)
        other[field] = value
        assert M.twin_of(wrec, [other]) is None, field


def test_an_unequal_continuation_is_a_fail_with_no_void(sched, pair):
    wrec, twin = pair[0], pair[1]
    bad = mutate_check(wrec, warm_rid(wrec, 1), equal=False, state_diffs=[],
                       continuation_diffs=[{"path": "p", "field": "f"}])
    v = verdict(sched, bad, twin)
    assert v["verdict"] == "FAIL" and not v["voids"]


def test_a_witnessed_record_is_refused_as_its_own_twin(sched, pair, tmp_path):
    wrec = pair[0]
    problems = M.record_problems(wrec, "apc", sched[1], sched[2])        # as an unwitnessed record: refused
    assert any("witnessed record" in p for p in problems)


def _hook():
    import importlib.util
    cand = M.WITNESS_HOOK / "sitecustomize.py"
    spec = importlib.util.spec_from_file_location("m87s2_hook_under_test", cand)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)            # in the test process this arms nothing: argv is not the worker's
    return mod


@pytest.mark.parametrize("argv,expect", [
    (["python", "-m", "mlx_vlm.server", "--port", "1"], True),
    (["python", "-u", "-m", "mlx_vlm.server"], True),
    (["python", "/x/bin/mlx_vlm.server"], True),
    (["python", "-X", "dev", "-m", "mlx_vlm.server"], True),            # an option that takes a value
    (["python", "-W", "ignore", "-m", "mlx_vlm.server"], True),
    (["python", "-m", "pytest"], False),
])
def test_the_hook_recognises_the_worker_command_line(argv, expect):
    assert _hook()._is_worker(argv) is expect


def test_a_cut_entry_that_differs_fails_the_verdict(sched, pair):
    wrec, twin = copy.deepcopy(pair[0]), pair[1]
    x = next(x for x in wrec["rows"] if x.get("witness") and not x.get("skipped"))
    x["witness"].append({"request": "r", "event": "cut", "where": "before the replay", "boundary": 9, "equal": False,
                         "diffs": [{"path": "[1]"}], "witness_sha256": x["witness"][0]["witness_sha256"]})
    assert verdict(sched, wrec, twin)["verdict"] == "FAIL"
