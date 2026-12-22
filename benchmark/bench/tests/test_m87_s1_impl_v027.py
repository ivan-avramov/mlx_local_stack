"""M87 stage 1 instruments, spec `m87-s1 measure` v0.2.7 (C465, fix round 9): one or more tests per rule of the section
"v0.2.7 rules", each written first and observed failing on the fix-8 instruments (`f380ea2ac`), passing after. Fakes
first (no model, no GPU, no router); the archived S40 row for 12a; the stack's mlx-vlm object store where named."""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes"))
import m87_s1_transient as I1  # noqa: E402

s34 = MS.s34
REPO = Path(__file__).resolve().parents[3]
S40_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "m87_s1_s40_capacity_two_B_t1.json"
S40_ARCHIVE = REPO / "benchmark" / "results" / "m87" / "s1" / "s40" / "i3b-new2.json"


# ============================================================================================================ fixtures
@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87v027")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def records(world):
    root = world["root"] / "runs"
    root.mkdir()
    out = {}
    for arm in MS.ARMS:
        rc, path, _ = S.run_arm(world, arm, root)
        assert rc == MS.EXIT_PASS, arm
        out[arm] = json.loads(path.read_text())
    return out


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def verdict(world, recs, tok=None):
    return MS.compare(recs, *ctx(world), tokenizer=tok or S.FakeTok(), source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def set_route(world, row, route, b):
    f = next(r for r in world["schedule_doc"]["requests"] if r["id"] == row["id"])
    tid = list(world["ids"][row["id"]][: f["fixed_len"]]) + row["prompt_ids_tail"]
    row["route"]["route"], row["route"]["restored_tokens"] = route, b
    row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
    row["expected_prefix_sha256"] = MS.fingerprint(tid, b)
    if row.get("cached_tokens") is not None:
        row["cached_tokens"] = b


def run_arm_with(world, arm, root, cls=S.FakeLive, **knobs):
    root.mkdir(parents=True, exist_ok=True)
    out = root / f"{arm}.json"
    made = {}

    def factory(wt, registry, doc, log_path, extra_env=None):
        f = cls(arm, wt, world["schedule_doc"])
        for k, v in knobs.items():
            setattr(f, k, v)
        made["live"] = f
        return f
    rc = MS.cmd_run(S.run_args(world, arm, out), live_factory=factory)
    return rc, out, made.get("live")


def aborted(out: Path) -> dict:
    return json.loads(out.with_name(out.name + ".aborted.json").read_text())


def W_(kind, **kw):
    return S.FakeLive.win(kind, **kw)


def contiguous(*kinds, start=21 << 30, cache=1 << 30):
    return [W_(k, start=start, cache=cache) for k in kinds]


def cap_row(ws, *, route="cold", restored=0, prefill=50, completion=10, **over):
    r = {"id": "r0", "prompt_tokens": 100, "frozen_prompt_tokens": 100,
         "route": {"route": route, "restored_tokens": restored, "prefill_tokens": prefill},
         "identity": {"completion_tokens": completion},
         "apc_memory": {"windows": ws, "limit_bytes": MS.LIMIT_BYTES}}
    r.update(over)
    return r


def gate(rows_, **kw):
    d = dict(limit_bytes=MS.LIMIT_BYTES, calibration_ok=True, transport=None, pids={1}, expected_requests=len(rows_))
    d.update(kw)
    return MS.capacity_gate(rows_, **d)


def s40_row() -> dict:
    return json.loads(S40_FIXTURE.read_text())["row"]


# ===================================================================================== Legal resume (12a)
def test_the_fixture_is_the_archived_s40_row_unmodified():
    if not S40_ARCHIVE.is_file():
        pytest.skip(f"the archive {S40_ARCHIVE.name} is not in this copy (the fixture holds its row verbatim)")
    arch = json.loads(S40_ARCHIVE.read_text())
    assert next(r for r in arch["rows"] if r["id"] == "capacity/two/B/t1") == s40_row()


def test_the_archived_s40_two_B_t1_sequence_is_legal_and_passes_the_gate():
    """S40 `capacity/two/B/t1` on new2 (admission -> compact -> admission -> prefill -> compact -> prefill -> decode ->
    retire): the worker resumes the phase a conversion interrupted. Unmodified, it tiles, its bound (43,683,002,594 B) is
    below the 45 GiB limit: the gate PASSes it (fix 8: INCONCLUSIVE on ordering alone)."""
    r = s40_row()
    assert MS.window_kinds(r["apc_memory"]) == ["admission", "compact", "admission", "prefill", "compact", "prefill",
                                                "decode", "retire"]
    g = gate([r], pids={r["status_pid"][0]}, frozen={r["id"]: r["prompt_tokens"]})
    assert g["verdict"] == "PASS", g["inconclusive"]
    assert g["max_bound_bytes"] == 43_683_002_594 and g["limit_bytes"] == r["apc_memory"]["limit_bytes"]


@pytest.mark.parametrize("kinds", [
    ("admission", "compact", "admission", "prefill", "decode", "retire"),
    ("admission", "prefill", "compact", "prefill", "decode", "retire"),
    ("admission", "prefill", "decode", "compact", "decode", "retire"),
    ("admission", "restore", "compact", "prefill", "decode", "retire"),
])
def test_a_resumed_phase_after_a_conversion_is_legal(kinds):
    assert gate([cap_row(contiguous(*kinds))])["verdict"] == "PASS"


@pytest.mark.parametrize("kinds", [
    ("admission", "prefill", "compact", "decode", "retire"),      # prefill interrupted, decode does not resume it
    ("admission", "prefill", "admission", "decode", "retire"),    # a phase going back without a conversion
    ("admission", "prefill", "compact", "admission", "decode", "retire"),   # back to admission after prefill
    ("admission", "prefill", "decode", "retire", "compact", "retire"),      # a conversion after retire
])
def test_other_sequences_still_break_the_scope_7_order(kinds):
    g = gate([cap_row(contiguous(*kinds))])
    assert g["verdict"] == "INCONCLUSIVE" and any("order" in x for x in g["inconclusive"]), g


# ===================================================================================== Window ordinals (12)
def ordinal_row(kinds, ords, count):
    ws = contiguous(*kinds)
    for w, o in zip(ws, ords):
        if o is not None:
            w["ordinal"] = o
    r = cap_row(ws)
    if count is not None:
        r["apc_memory"]["window_count"] = count
    return r


def test_ordinals_and_count_that_agree_pass():
    k = ("admission", "prefill", "decode", "retire")
    assert gate([ordinal_row(k, [0, 1, 2, 3], 4)])["verdict"] == "PASS"
    assert gate([ordinal_row(k, [1, 2, 3, 4], 4)])["verdict"] == "PASS"


@pytest.mark.parametrize("ords,count,needle", [
    ([0, 1, 3, 4], 5, "gap"),            # Sol 12's probe: an omitted (over-limit) compact window leaves a gap
    ([0, 1, 1, 2], 4, "repeat"),
    ([0, 1, 2, 3], 5, "count"),
    ([0, 1, 2, 3], None, "count"),
    ([0, None, 2, 3], 4, "ordinal"),
])
def test_a_gap_repeat_or_count_mismatch_is_inconclusive(ords, count, needle):
    g = gate([ordinal_row(("admission", "prefill", "decode", "retire"), ords, count)])
    assert g["verdict"] == "INCONCLUSIVE" and any(needle in x for x in g["inconclusive"]), g


def test_a_pin_without_ordinals_records_unavailable(world, records, tmp_path, monkeypatch):
    from bench.tests.test_m87_s1_impl import passing_calibration, run_capacity
    r = s40_row()                                             # S40 ran on 274a5fe0: a predating pin
    assert gate([r], pids={r["status_pid"][0]}, frozen={r["id"]: r["prompt_tokens"]})["ordinals"] == \
        {r["id"]: "unavailable"}
    # 9d: `unavailable` only on a reviewed predating pin (the fake world's fork pin added to the list here; the fake
    # worker then reports none)
    monkeypatch.setattr(MS, "ORDINAL_PREDATING_VLM_PINS",
                        MS.ORDINAL_PREDATING_VLM_PINS + (MS.arm_vlm_pin(records["new2"])[:8],))
    rc, out, _ = run_capacity(world, tmp_path, "new2", passing_calibration(), emit_ordinals=False)
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_PASS and set(rec["gate"]["ordinals"].values()) == {"unavailable"}
    assert {v["ordinals"] for v in rec["recorded"]["per_request"].values()} == {"unavailable"}


def test_an_i2_cell_with_an_ordinal_gap_is_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "alt/A/t2"):
        ws = r["apc_memory"]["windows"]
        for i, w in enumerate(ws):
            w["ordinal"] = i + (1 if i >= 2 else 0)            # a gap after the second window
        r["apc_memory"]["window_count"] = len(ws)
    e = verdict(world, recs)["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and any("alt/A/t2" in x and "gap" in x for x in e["inconclusive"]), e


# ============================================================================================ Faults (Sol "Additional")
def _cap(world, tmp_path, **knobs):
    from bench.tests.test_m87_s1_impl import passing_calibration, run_capacity
    return run_capacity(world, tmp_path, "new2", passing_calibration(), **knobs)


@pytest.mark.parametrize("knobs,kind", [
    ({"metrics_fail_at": {"before": 3}}, "setup"),
    ({"metrics_fail_at": {"after": 2}}, "observation"),
    ({"reset_fail": True}, "setup"),
])
def test_a_setup_or_observation_fault_aborts_without_a_verdict(world, tmp_path, knobs, kind):
    """A /metrics read timing out before a request is sent, after its response, or the case reset failing: the
    harness's fault -- a distinct exit code, no verdict file (never "transport / OOM" FAIL)."""
    rc, out, f = _cap(world, tmp_path, **knobs)
    assert rc == MS.EXIT_FAULT, rc
    assert not out.exists()
    ab = aborted(out)
    assert ab["fault"]["kind"].startswith(kind) and ab["fault"]["rerun"] is True and kind in ab["abort"], ab["abort"]
    assert "gate" not in ab


def test_an_evidenced_transport_failure_of_a_measured_request_still_fails(world, tmp_path):
    # follow-up 9b: the OOM is evidenced by the worker log bracket (the fake's Metal OOM line), not the error text
    rc, out, f = _cap(world, tmp_path, cap_oom_at=3, failure_evidence={"oom_log"})
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_FAIL and rec["gate"]["verdict"] == "FAIL"
    assert rec["transport_fault"]["where"] == "measured request" and "OutOfMemory" in rec["transport_fault"]["evidence"][0]


def test_an_i2_telemetry_fault_aborts_with_the_fault_exit_code(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "a", metrics_fail_at={"after": 1})
    assert rc == MS.EXIT_FAULT and aborted(out)["fault"]["kind"] == "observation"
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "b", transport_at=1,        # the measured call itself, the
                              failure_evidence={"pid_gone"})                         # worker gone (follow-up 9b)
    assert rc == MS.EXIT_ABORT and aborted(out)["transport_fault"]["where"] == "measured request"


# ================================================================================================== I1 (Sol 1)
def ident(**over) -> dict:
    gen = {"function": "mlx_vlm.generate.ar.generate_step", "source_sha256": "ab" * 32, "draft_kind": "mtp",
           "drafter": "D"}
    d = {"structure": [], "ids": {"old": [1, 2], "new": [1, 2]}, "compare": I1.BYTE_COMPARE,
         "generator": {"old": dict(gen), "new": dict(gen)}}
    d.update(over)
    return d


def proof_ok() -> dict:
    items = [{"name": "mlx_vlm.apc:_clone_prompt_cache_for_apc", "new_sha256": "c" * 64, "old_sha256": "c" * 64}]
    return {"items": items, "digest": I1.source_digest(items), "identical": True, "unresolved": []}


OK = {"rounds": 4, "accepted": 6, "drafted": 12}
ZERO = {"rounds": 4, "accepted": 0, "drafted": 12}


def test_mtp_engagement_is_checked_before_continuation_ids_are_graded():
    """Sol 1's probe: matching tensors, divergent ids, zero accepted drafts on one leg -- INCONCLUSIVE (the continuation
    is not graded), never FAIL; the tensors are graded on their own (PASS)."""
    v = I1.identity_verdict(ident(ids={"old": [1, 2], "new": [1, 9]}, mtp={"old": OK, "new": ZERO}),
                            old_reference=proof_ok(), require_reference=True)
    assert v["verdict"] == "INCONCLUSIVE", v
    assert v["tensors"]["verdict"] == "PASS" and v["continuation"]["graded"] is False
    assert "accepted" in v["reason"]


def test_tensor_identity_is_graded_on_its_own():
    s = ident(structure=[{"path": "/0/keys", "what": "tensor bytes"}], mtp={"old": OK, "new": ZERO})
    v = I1.identity_verdict(s, old_reference=proof_ok(), require_reference=True)
    assert v["verdict"] == "FAIL" and v["tensors"]["verdict"] == "FAIL" and v["continuation"]["verdict"] == "INCONCLUSIVE"
    v = I1.identity_verdict(ident(ids={"old": [1, 2], "new": [1, 9]}, mtp={"old": OK, "new": OK}),
                            old_reference=proof_ok(), require_reference=True)
    assert v["verdict"] == "FAIL" and v["tensors"]["verdict"] == "PASS" and v["continuation"]["verdict"] == "FAIL"


PKG = {
    "__init__.py": "",
    "b.py": "def a(x):\n    return 1\n\n\ndef b(x):\n    return 2\n",
    "c.py": "from .b import a as helper\n",
    "assign.py": "from .b import a, b\n\nhelper = a\n\n\ndef start(x):\n    return helper(x)\n",
    "viaattr.py": "from . import c\n\n\ndef start(x):\n    return c.helper(x)\n",
    "vianame.py": "from .c import helper\n\n\ndef start(x):\n    return helper(x)\n",
}


@pytest.fixture()
def fakepkg(tmp_path, monkeypatch):
    name = "m87v027fakepkg"
    d = tmp_path / name
    d.mkdir()
    for f, src in PKG.items():
        (d / f).write_text(src)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield name
    for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[k]


def test_a_module_level_assignment_bound_otherwise_at_the_old_pin_is_not_identical(fakepkg):
    """Sol 1's probe: `helper = a` (NEW) vs `helper = b` (OLD), every definition identical -- the callable's result
    changes from 1 to 2 across pins; fix 8 returned identical True."""
    name = fakepkg
    mod = importlib.import_module(f"{name}.assign")
    old = {f"{name}/{f}": src for f, src in PKG.items()}
    assert I1.source_identity(mod.start, old.get, package=name)["identical"] is True
    old[f"{name}/assign.py"] = PKG["assign.py"].replace("helper = a", "helper = b")
    r = I1.source_identity(mod.start, old.get, package=name)
    assert r["identical"] is False and f"{name}.assign:start" in r["differ"], r


@pytest.mark.parametrize("start_mod", ["viaattr", "vianame"])
def test_a_re_export_bound_otherwise_at_the_old_pin_is_not_identical(fakepkg, start_mod):
    """`c` re-exports `a` as `helper` at NEW and `b` at OLD; the start reads it as `c.helper` or `from .c import
    helper` -- the reached name is compared through the re-export at both pins."""
    name = fakepkg
    mod = importlib.import_module(f"{name}.{start_mod}")
    old = {f"{name}/{f}": src for f, src in PKG.items()}
    assert I1.source_identity(mod.start, old.get, package=name)["identical"] is True
    old[f"{name}/c.py"] = "from .b import b as helper\n"
    r = I1.source_identity(mod.start, old.get, package=name)
    assert r["identical"] is False and any("helper" in x for i in r["items"] for x in i.get("binding_differs") or []), r


def test_the_real_old_reference_still_proves_identical_at_both_pins(tmp_path):
    """The designer's check (ledger): the module-level assignments and imports of the reached modules are identical at
    4cd6fd40 and stage 1's code -- the value-aware bindings keep the real proof identical (C481: run on that code)."""
    r = S.run_on_stage1(tmp_path, "r = I1.old_reference_proof(S.REAL_VLM_OLD, I1.OLD_REPO)\n"
                        "out = {k: r[k] for k in ('identical', 'differ', 'unresolved')}")
    assert r["identical"] is True, (r["differ"][:5], r["unresolved"][:5])


# ============================================================================================ Rendering proof (Sol 4)
def test_binding_differs_makes_the_rendering_identity_refuse(world, records, monkeypatch):
    """Same definitions, a different import at the pin (`binding_differs`): compare refuses (fix 8 checked only the
    definition hashes)."""
    real = I1.source_identity

    def rebound(fn, read, **kw):
        r = real(fn, read, **kw)
        items = [dict(i, binding_differs=["_helper"]) if n == 0 else i for n, i in enumerate(r["items"])]
        return dict(r, items=items)
    monkeypatch.setattr(I1, "source_identity", rebound)
    MS._RENDER_MEMO.clear()
    try:
        v = verdict(world, S.deep(records))
    finally:
        MS._RENDER_MEMO.clear()
    assert v["overall"] == "REFUSED" and "differs" in v["refused"], v.get("refused")


def test_the_over_prompt_check_runs_where_the_retention_bound_is_not_computable(world, records):
    """edit/E/t1's reply scrubbed (its cells after it are INCONCLUSIVE), but edit/E/t2 restoring beyond its own prompt
    still FAILs (fix 8 skipped the whole cell)."""
    recs = S.deep(records)
    for r in rows(recs["new1"], "edit/E/t1"):
        r["reply"]["content"] = r["reply"]["content"] + " $HOME"
        r["reply_scrubbed"] = ["content"]
    for r in rows(recs["new1"], "edit/E/t2"):
        set_route(world, r, r["route"]["route"], r["prompt_tokens"] + 1)
    e = verdict(world, recs)["checks"]["expectations_new1"]
    assert e["verdict"] == "FAIL" and any("edit/E/t2" in x and "own prompt" in x for x in e["fail"]), e["fail"][:3]


# ============================================================================================ Ids (Sol 9)
def test_a_foreign_request_id_in_the_bracket_aborts(world, tmp_path):
    """A stderr memory line of another request inside the bracket (matching JSON, route and metrics ids): aborts."""
    rc, out, _ = run_arm_with(world, "new1", tmp_path, foreign_line_at=0)
    assert rc == MS.EXIT_ABORT and "chatcmpl-foreign" in aborted(out)["abort"], aborted(out)["abort"]


class _Resp:
    def __init__(self, lines):
        self.lines, self.headers = [(x + "\n").encode() for x in lines], {}

    def __iter__(self):
        return iter(self.lines)

    def close(self):
        pass


def test_a_stream_data_chunk_without_an_id_aborts(monkeypatch):
    lines = ["data: " + json.dumps({"id": "chatcmpl-5", "choices": [{"delta": {"content": "t"}}]}),
             "data: " + json.dumps({"choices": [{"delta": {"content": "u"}}]}),
             "data: " + json.dumps({"id": "chatcmpl-5", "choices": [{"delta": {"content": "v"}}]})]
    monkeypatch.setattr(s34, "post_raw", lambda path, body, headers, timeout: _Resp(lines))
    with pytest.raises(MS.Abort, match="without its request id"):
        MS.M87Live.__new__(MS.M87Live).chat_cancel("r", {}, {}, 3, 5.0)


class Rolling(S.FakeLive):
    """The worker's terminal snapshot is bounded: it holds the last 3 records (older ones roll off)."""

    def post(self, path, body, timeout):
        out = super().post(path, body, timeout)
        if path == "/v1/models/load":
            self.terminal = [{"request_id": f"chatcmpl-old-{j}", "outcome": "done", "apc_memory": None} for j in range(3)]
        return out

    def chat_cancel(self, *a, **kw):
        out = super().chat_cancel(*a, **kw)
        self.terminal = self.terminal[-3:]
        return out


def test_the_cancel_terminal_record_is_found_by_id_in_a_rolling_snapshot(world, tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "CANCEL_CLEANUP_S", 0.0)
    # 9g: a zero cleanup budget allows one poll, so the worker acknowledges the cancel on the first one
    rc, out, _ = run_arm_with(world, "new1", tmp_path, cls=Rolling, cancel_line_delay=1)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc != MS.EXIT_PASS else rc
    c = rows(json.loads(out.read_text()), "cancel/C/t2")[0]["cancel"]
    assert c["terminal_outcome"] == "cancelled" and c["cleanup"]["terminal_records"] == 1


class Stale(S.FakeLive):
    """A terminal record carrying the cancelled request's id already sits in the snapshot before it is sent."""

    def worker_metrics(self):
        m = super().worker_metrics()
        idx = [r["id"] for r in self.sched["requests"]].index("cancel/C/t2")
        if self.requests == idx and not any(t.get("outcome") == "stale" for t in self.terminal):
            self.terminal.append({"request_id": f"chatcmpl-{self.process}-{idx}", "outcome": "stale",
                                  "apc_memory": None})
            m = super().worker_metrics()
        return m


def test_a_stale_terminal_entry_of_the_cancelled_id_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, cls=Stale)
    assert rc == MS.EXIT_ABORT and "stale" in aborted(out)["abort"], aborted(out)["abort"]


# ============================================================================================ Venv (Sol 10)
def test_a_native_library_outside_the_arms_venv_aborts(world, tmp_path):
    other = "/somewhere/else/.venv/lib/python3.12/site-packages/mlx/lib/libmlx.dylib"
    rc, out, _ = run_arm_with(world, "new1", tmp_path, text_entries=["/opt/base/python3.12", other])
    assert rc == MS.EXIT_ABORT and ".venv" in aborted(out)["abort"], aborted(out)["abort"]


def test_unparseable_lsof_output_fails_closed(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, text_entries=MS.LsofUnparseable("garbled"))
    assert rc == MS.EXIT_ABORT and "unparseable" in aborted(out)["abort"], aborted(out)["abort"]


@pytest.mark.parametrize("stdout,rc", [
    ("", 0), ("p123\nf txt\n", 0), ("p999\nftxt\nn/usr/lib/dyld\n", 0), ("p123\nftxt\nnrelative/x\n", 0),
    ("p123\nftxt\nn/usr/lib/dyld\n", 1), ("p123\nk42\nn/usr/lib/dyld\n", 0),
])
def test_lsof_output_parse_refuses_what_it_cannot_read(stdout, rc):
    with pytest.raises(MS.LsofUnparseable):
        MS.parse_lsof_text(rc, stdout, 123)
    assert MS.parse_lsof_text(0, "p123\nftxt\nn/usr/lib/dyld\nftxt\nn/x/y.so\n", 123) == ["/usr/lib/dyld", "/x/y.so"]


def test_the_worker_argv_prefix_before_model_is_compared(world, tmp_path):
    """Another launcher / module before `--model` with the same model flags: aborts (fix 8 discarded the prefix)."""
    argv = S.fake_worker_argv("new1")
    argv[2] = "mlx_vlm.other_server"
    rc, out, _ = run_arm_with(world, "new1", tmp_path, worker_argv=argv)
    assert rc == MS.EXIT_ABORT and "argv" in aborted(out)["abort"], aborted(out)["abort"]


def test_per_worktree_paths_are_normalised_in_the_cross_arm_argv(world, records):
    recs = S.deep(records)
    for arm in MS.NEW_ARMS:                               # each arm's interpreter inside its own worktree: equal
        for p in recs[arm]["processes"]:
            p["worker"]["argv"] = [recs[arm]["worktree"] + "/.venv/bin/python"] + p["worker"]["argv"][1:]
    assert MS.argv_problems(recs) == []
    for p in recs["new2"]["processes"]:                   # new2 launched by another interpreter: refused
        p["worker"]["argv"] = ["/elsewhere/.venv/bin/python"] + p["worker"]["argv"][1:]
    with pytest.raises(MS.Refused, match="argv"):
        verdict(world, recs)


# ============================================================================ Switch cost and replay (Sol 13)
def test_switch_cost_uses_the_gates_completeness_checks():
    """Sol 13's probe: an `apc` route with a positive restored boundary and no restore window -- the gate rejects it,
    and the switch cost is `unavailable`, never 0 (fix 8 reported 0.0)."""
    r = cap_row(contiguous("admission", "prefill", "decode", "retire"), route="apc", restored=40, id="x")
    assert gate([r])["verdict"] == "INCONCLUSIVE"
    per = MS.capacity_numbers({"requests": [{"id": "x", "chat": "A", "turn": 1}]}, [r])["per_request"]["x"]
    assert isinstance(per["switch_cost"], str) and per["switch_cost"].startswith("unavailable"), per


def test_the_capacity_record_names_its_roster_beside_it(world, tmp_path):
    rc, out, _ = _cap(world, tmp_path)
    rec = json.loads(out.read_text())
    a = rec["artifacts"]["capacity_roster"]
    assert rc == MS.EXIT_PASS and a["name"] == "capacity.json" and a["beside_record"] is True
    assert a["sha256"] == rec["capacity_sha256"]


# ============================================================================ Witness controls (Sol 6)
def test_freeze_names_direct_restore_controls_with_a_common_boundary(world):
    d = world["schedule_doc"]["dry_route"]
    assert d["witness_controls"]["new2"] == ["alt/A/t3"], d["witness_controls"]
    assert {"alt/A/t2", "alt/B/t2", "crossing/X/t2", "alt/A/t3"} <= set(d["witness_controls"]["new1"])
    for arm, rids in d["witness_controls"].items():
        for rid in rids:
            r = next(q for q in world["schedule_doc"]["requests"] if q["id"] == rid)
            assert r["expect"]["new4"]["route"] == ["live"] and r["expect"][arm]["route"] == ["apc"]
            assert "restore" in r["expect"][arm]["require_windows"] and r["witness_boundary"] == MS.WITNESS_BOUNDARY
    assert not MS.dry_problems(d) and d == MS.dry_route(world["schedule_doc"]["requests"])


def test_a_case_level_restore_is_no_predicted_witness(world):
    """The pressure case requires a restore on new2, which may be a shorter interior one: with no named control the
    freeze refuses (fix 8 predicted a witness from it)."""
    reqs = [dict(r) for r in S.deep(world["schedule_doc"]["requests"]) if r["id"] != "alt/A/t3"]
    for r in reqs:
        r["witness_for"] = [a for a in r.get("witness_for") or [] if a != "new2"]
    d = MS.dry_route(reqs)
    assert d["a_witness"]["new2"] == 0 and any("new2" in x and "witness" in x for x in MS.dry_problems(d)), d


def test_a_named_control_whose_cell_is_not_a_direct_restore_is_refused(world):
    doc = S.deep(world["schedule_doc"])
    r = next(q for q in doc["requests"] if q["id"] == "pressure/P/t2")
    r["witness_for"], r["witness_boundary"] = ["new2"], MS.WITNESS_BOUNDARY     # apc / cold, no restore required
    assert any("pressure/P/t2" in x and "named witness" in x for x in MS.schedule_problems(doc))


def test_a_shorter_restore_does_not_satisfy_the_named_prediction(world, records):
    recs = S.deep(records)
    for r in rows(recs["new2"], "alt/A/t3"):                 # restored a shorter (interior) checkpoint on new2
        set_route(world, r, "apc", r["route"]["restored_tokens"] - 100)
    a = verdict(world, recs)["checks"]["a_new2"]
    assert a["verdict"] == "INCONCLUSIVE" and "alt/A/t3" in a["unmet_named_witnesses"], a["inconclusive"][:4]
    assert any("alt/A/t3" in x and "named direct-restore" in x for x in a["inconclusive"])


def test_the_clean_run_witnesses_every_named_control(world, records):
    v = verdict(world, S.deep(records))
    assert v["overall"] == "PASS", {k: c["inconclusive"][:2] for k, c in v["checks"].items() if c["verdict"] != "PASS"}
    for arm in MS.LIMITED_ARMS:
        a = v["checks"][f"a_{arm}"]
        assert a["named_witnesses"] and not a["unmet_named_witnesses"] and set(a["named_witnesses"]) <= set(a["witnesses"])


# ============================================================================ Reuse shortfalls (Sol 7)
def test_the_worker_store_lines_are_parsed_into_the_rows(records):
    text = ("SABLE_APC request=chatcmpl-1 route=cold restored_tokens=0\n"
            "SABLE_APC request=chatcmpl-1 store=1 boundary=4096 layers=64 phase=prefill\n"
            "SABLE_APC request=chatcmpl-1 store=1 boundary=8123 layers=64 phase=retire\n")
    assert MS.parse_stores(text) == [
        {"request_id": "chatcmpl-1", "boundary": 4096, "layers": 64, "phase": "prefill"},
        {"request_id": "chatcmpl-1", "boundary": 8123, "layers": 64, "phase": "retire"}]
    r = rows(records["new1"], "pressure/P/t1")[0]
    assert r["stores"] == [{"boundary": r["prompt_tokens"], "layers": 64, "phase": "prefill"}]


def shortfall(world, records, *, losses=None, stores=True):
    """new1 reuses 10 tokens less than old on pressure/P/t2 (both processes); every pressure loss replaced by `losses`
    ({request id: [loss records]}); `stores` False drops every store event of the case."""
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            if r["case"] == "pressure":
                if isinstance(r.get("apc_memory"), dict):
                    r["apc_memory"]["losses"] = list((losses or {}).get(r["id"], []))
                if not stores:
                    r["stores"] = []
    for o, n in zip(rows(recs["old"], "pressure/P/t2"), rows(recs["new1"], "pressure/P/t2")):
        n["cached_tokens"] = o["cached_tokens"] - 10
    return verdict(world, recs)["checks"]["c_new1"]


def test_a_stored_state_with_no_covering_loss_is_a_gated_fail(world, records):
    c = shortfall(world, records)
    assert c["verdict"] == "FAIL" and [x["request"] for x in c["gated_shortfalls"]] == ["pressure/P/t2"] * 2, c["fail"]
    g = c["gated_shortfalls"][0]
    assert g["uncovered"] and g["uncovered"][0]["request"] == "pressure/P/t1" and g["stores"]


def test_no_store_event_makes_the_shortfall_descriptive_unattributed(world, records):
    """The operator's relaxation: without store events showing the chat's state stored the shortfall is reported
    `unattributed` with the events listed -- never FAIL (fix 8 failed it)."""
    c = shortfall(world, records, stores=False)
    assert c["verdict"] != "FAIL", c["fail"]
    u = c["unattributed_shortfalls"]
    assert [x["request"] for x in u] == ["pressure/P/t2"] * 2 and u[0]["status"] == "unattributed"
    assert "losses" in u[0] and "stores" in u[0]


def test_a_loss_covering_the_stored_state_explains_the_shortfall(world, records):
    p1 = rows(records["new1"], "pressure/P/t1")[0]["prompt_tokens"]
    c = shortfall(world, records, losses={"pressure/R/t1": [{"chat_boundary": p1, "reason": "evicted"}]})
    assert c["verdict"] != "FAIL" and [x["request"] for x in c["explained_shortfalls"]] == ["pressure/P/t2"] * 2, c


def test_a_loss_of_another_state_of_the_chat_does_not_cover_it(world, records):
    """Sol 7: a long-enough loss of a different (branch) state of the same chat excused the miss under fix 8."""
    p1 = rows(records["new1"], "pressure/P/t1")[0]["prompt_tokens"]
    c = shortfall(world, records, losses={"pressure/R/t1": [{"chat_boundary": p1 + 1000, "reason": "evicted"}]})
    assert c["verdict"] == "FAIL" and c["gated_shortfalls"], c


# ============================================================================ Residual (Sol 8)
def test_a_scrubbed_reply_marks_every_later_cell_of_its_case_inconclusive(world, records):
    recs = S.deep(records)
    for r in rows(recs["new1"], "edit/E/t1"):
        r["reply"]["content"] = r["reply"]["content"] + " $HOME"
        r["reply_scrubbed"] = ["content"]
    v = verdict(world, recs)
    inc = v["checks"]["expectations_new1"]["inconclusive"]
    for k in (1, 2):
        for rid in ("edit/E/t2", "edit/E/t3"):
            assert any(x.startswith(f"p{k} {rid}:") and "scrubbed" in x for x in inc), (k, rid)
    assert {(x["arm"], x["request"]) for x in v["exact_bound"]["scrubbed_renderings"]} == {("new1", "edit/E/t1")}


# ============================================================================ I3 reuse is labelled (C464)
def test_the_capacity_reuse_numbers_are_labelled_non_representative(world, tmp_path):
    rc, out, _ = _cap(world, tmp_path)
    rec = json.loads(out.read_text())["recorded"]
    assert rec["reuse_label"] == "non-representative (fresh ≈ 255K prefills, fixed echo)"
    assert rec["reuse"] and all(v["label"] == rec["reuse_label"] for v in rec["reuse"].values())


# ============================================================================ Follow-up 9b (1): evidenced measured failure
EVIDENCE = {"pid_gone": "worker pid", "oom_log": "worker log", "router_dead": "router"}


def test_an_unevidenced_measured_transport_failure_is_a_fault_not_a_fail(world, tmp_path):
    """C465: FAIL only on an evidenced worker transport failure or OOM. A bare transport error of a measured capacity
    request (the worker pid alive, no OOM / Metal allocation line in its log bracket, the router reporting it live) is
    the harness's: exit 6, no verdict file, the probe recorded."""
    rc, out, f = _cap(world, tmp_path, cap_oom_at=3)
    assert rc == MS.EXIT_FAULT, rc
    assert not out.exists()
    ab = aborted(out)
    assert ab["fault"]["rerun"] is True and "gate" not in ab
    tf = ab["transport_fault"]
    assert tf["where"] == "measured request" and tf["evidence"] == []
    assert set(tf["probes"]) == {"worker_pid", "worker_log", "router", "tries"}
    assert tf["probes"]["tries"] == MS.TRANSPORT_PROBE_TRIES          # re-probed before concluding: no evidence
    assert tf["probes"]["worker_pid"]["alive"] is True and tf["probes"]["worker_log"]["oom_lines"] == []
    assert tf["probes"]["router"]["state"] == "ready"


@pytest.mark.parametrize("kind", sorted(EVIDENCE))
def test_an_evidenced_measured_transport_failure_fails_with_its_evidence(world, tmp_path, kind):
    rc, out, f = _cap(world, tmp_path, cap_oom_at=3, failure_evidence={kind})
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_FAIL and rec["gate"]["verdict"] == "FAIL"
    tf = rec["transport_fault"]
    assert len(tf["evidence"]) == 1 and tf["evidence"][0].startswith(EVIDENCE[kind]), tf["evidence"]
    assert any(EVIDENCE[kind] in x for x in rec["gate"]["fail"]), rec["gate"]["fail"]


def test_a_probe_that_cannot_read_is_no_evidence(world, tmp_path):
    """The router unreachable after the failure: recorded as the probe's error, never read as the worker dead."""
    rc, out, f = _cap(world, tmp_path, cap_oom_at=3, status_fail_after=True)
    assert rc == MS.EXIT_FAULT and not out.exists()
    tf = aborted(out)["transport_fault"]
    assert tf["evidence"] == [] and "Transport" in tf["probes"]["router"]["error"]


def test_the_i2_measured_call_aborts_only_with_evidence(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "bare", transport_at=1)
    assert rc == MS.EXIT_FAULT and aborted(out)["transport_fault"]["evidence"] == []
    assert aborted(out)["fault"]["rerun"] is True
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "oom", transport_at=1, failure_evidence={"oom_log"})
    tf = aborted(out)["transport_fault"]
    assert rc == MS.EXIT_ABORT and tf["where"] == "measured request" and tf["evidence"][0].startswith("worker log")


@pytest.mark.parametrize("line,hit", [
    ("[METAL] Command buffer execution failed: Insufficient Memory (00000008:kIOGPUCommandBufferCallbackErrorOutOfMemory)",
     True),
    ("libc++abi: terminating due to uncaught exception of type std::runtime_error: [metal::malloc] Attempting to allocate "
     "40000000000 bytes which is greater than the maximum allowed buffer size", True),
    ("SABLE_APC request=chatcmpl-1 route=apc restored_tokens=5 reason=none", False),
    ("INFO: 127.0.0.1 - \"POST /v1/chat/completions HTTP/1.1\" 200 OK", False),
])
def test_the_oom_lines_the_probe_reads(line, hit):
    assert bool(MS.OOM_RE.search(line)) is hit


# ============================================================================ Follow-up 9b (2): the one-time failure
def test_the_verdict_provenance_is_the_loaded_instrument_not_the_file_on_disk(world, records, tmp_path, monkeypatch):
    """Root cause of the one-time failure of `test_the_served_verdict_records_its_script_the_records_and_other_
    instruments`: records stamped with the script's sha by this process, then the script edited on disk while the suite
    ran, read every arm as another instrument. The instrument's sha is the code this process loaded."""
    copy = tmp_path / "m87_s1_served.py"
    copy.write_bytes(Path(MS.__file__).read_bytes())
    monkeypatch.setattr(MS, "__file__", str(copy))
    recs = S.deep(records)                                       # stamped by this process's own runs
    copy.write_bytes(copy.read_bytes() + b"\n# edited on disk while the suite runs\n")
    v = verdict(world, recs)
    assert v["other_instrument"] == [], v["other_instrument"]
    assert v["script_sha256"] == MS.SCRIPT_SHA256


def test_the_script_sha_is_taken_from_the_bytes_loaded(tmp_path):
    import importlib.util
    copy = tmp_path / "m87_s1_served_loaded_copy.py"
    src = Path(MS.__file__).read_bytes()
    copy.write_bytes(src)
    spec = importlib.util.spec_from_file_location("m87_s1_served_loaded_copy", copy)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.SCRIPT_SHA256 == MS.sha256_bytes(src)
    copy.write_bytes(src + b"\n# later edit\n")
    assert mod.SCRIPT_SHA256 == MS.sha256_bytes(src)


# ============================================================================ Follow-up 9c (F17): store lines
FORK_STORE_1 = "SABLE_APC request=chatcmpl-7 store=1 boundary=4096 layers=64 phase=prefill"
FORK_STORE_0 = "SABLE_APC request=chatcmpl-7 store=0 boundary=8192 layers=64 phase=retire"


def test_the_fork_store_line_store_1_is_an_event_and_store_0_never_is():
    """The fork's line (designer-verified at mlx-vlm 2d30bb42, `generate/dispatch.py`): `store=0` is a capture that was
    not stored, never a store event."""
    assert MS.parse_stores(FORK_STORE_1 + "\n" + FORK_STORE_0) == [
        {"request_id": "chatcmpl-7", "boundary": 4096, "layers": 64, "phase": "prefill"}]
    assert MS.parse_stores(FORK_STORE_0) == []


@pytest.mark.parametrize("line", [
    "SABLE_APC request=chatcmpl-7 store=yes boundary=4096 layers=64 phase=prefill",
    "SABLE_APC request=chatcmpl-7 store=1 boundary=4096 phase=prefill",                 # no layers
    "SABLE_APC request=chatcmpl-7 store=1 boundary=4096 layers=64 phase=compact",       # not prefill / retire
    "SABLE_APC request=chatcmpl-7 store=2 boundary=4096 layers=64 phase=prefill",
])
def test_a_store_line_in_another_shape_is_recorded_unparsed_never_an_event(line):
    assert MS.parse_stores(line) == []
    assert MS.unparsed_store_lines(line) == [line]
    assert MS.unparsed_store_lines(FORK_STORE_1 + "\n" + FORK_STORE_0) == []


def test_the_rows_record_store_0_as_no_event_and_an_unparsed_store_line(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "s0", emit_store0=True)
    rows_ = [r for p in json.loads(out.read_text())["processes"] for r in p["rows"] if r["kind"] != "cancel"]
    assert rc == MS.EXIT_PASS and all(len(r["stores"]) == 1 and r["stores"][0]["phase"] == "prefill" for r in rows_)
    assert all(r["store_lines_unparsed"] == [] for r in rows_)
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "bad", bad_store_line=True)
    rows_ = [r for p in json.loads(out.read_text())["processes"] for r in p["rows"] if r["kind"] != "cancel"]
    assert rc == MS.EXIT_PASS and all(r["stores"] == [] and len(r["store_lines_unparsed"]) == 1 for r in rows_)


def _no_stores_anywhere(records, arm="new1", unparsed=None):
    recs = S.deep(records)
    for p in recs[arm]["processes"]:
        for r in p["rows"]:
            r["stores"] = []
            if unparsed:
                r["store_lines_unparsed"] = [unparsed]
    for o, n in zip(rows(recs["old"], "pressure/P/t2"), rows(recs[arm], "pressure/P/t2")):
        n["cached_tokens"] = o["cached_tokens"] - 10
    return recs


def test_a_shortfall_with_no_store_event_on_the_arm_is_inconclusive(world, records):
    """F17: store lines absent (or in another shape) on every row of the arm turn every shortfall `unattributed`; the
    reuse check must not PASS on that -- INCONCLUSIVE, with the reason."""
    c = verdict(world, _no_stores_anywhere(records))["checks"]["c_new1"]
    assert c["verdict"] == "INCONCLUSIVE", (c["verdict"], c["fail"])
    assert any("no store event" in x for x in c["inconclusive"]), c["inconclusive"]


def test_an_unparsed_store_line_makes_a_shortfall_inconclusive(world, records):
    recs = _no_stores_anywhere(records, unparsed="SABLE_APC request=x store=yes boundary=1 layers=64 phase=prefill")
    c = verdict(world, recs)["checks"]["c_new1"]
    assert c["verdict"] == "INCONCLUSIVE" and any("unparsed store line" in x for x in c["inconclusive"]), c


def test_no_shortfall_needs_no_store_event(world, records):
    """Control: without a reuse shortfall the absence of store lines changes nothing."""
    recs = S.deep(records)
    for p in recs["new1"]["processes"]:
        for r in p["rows"]:
            r["stores"] = []
    assert verdict(world, recs)["checks"]["c_new1"]["verdict"] == "PASS"


# ============================================================================ Follow-up 9c / 9d (F18): ordinals by pin
OLD_PIN = "4cd6fd40" + "0" * 32
FUTURE_PIN = "9f00d1e5" + "0" * 32          # a fork commit outside both lists


def pins_rec(pin):
    return {"pins": {"submodules": {"src/mlx-vlm": {"checked_out": pin}}}}


def strip_ordinals(records):
    recs = S.deep(records)
    for arm in MS.ARMS:
        for p in recs[arm]["processes"]:
            for r in p["rows"]:
                mem = r.get("apc_memory")
                if isinstance(mem, dict):
                    mem.pop("window_count", None)
                    for w in mem.get("windows") or []:
                        w.pop("ordinal", None)
    return recs


def test_the_predating_pins_are_a_reviewed_constant():
    """9d (fail closed): the reviewed list is of the pins that PREDATE ordinals; every other pin must carry them."""
    assert MS.ORDINAL_PREDATING_VLM_PINS == ("4cd6fd40", "b46be0cd", "274a5fe0")
    for p in MS.ORDINAL_PREDATING_VLM_PINS:
        assert MS.pin_emits_ordinals(p + "0" * 32) is False
    assert MS.pin_emits_ordinals("2d30bb42" + "0" * 32) is True
    assert MS.pin_emits_ordinals(FUTURE_PIN) is True
    assert MS.pin_emits_ordinals(None) is True                        # no recorded pin: fail closed


def test_old_on_4cd6fd40_without_ordinals_is_unavailable():
    req = MS.ordinals_requirement(pins_rec(OLD_PIN), "old")
    assert req == {"pin": OLD_PIN, "emits": False}
    r = cap_row(contiguous("admission", "prefill", "decode", "retire"))
    g = gate([r], ordinals_required=req["emits"])
    assert g["verdict"] == "PASS" and g["ordinals"] == {"r0": "unavailable"}


def test_a_future_fork_pin_without_ordinals_is_inconclusive():
    req = MS.ordinals_requirement(pins_rec(FUTURE_PIN), "new2")
    assert req == {"pin": FUTURE_PIN, "emits": True}
    r = cap_row(contiguous("admission", "prefill", "decode", "retire"))
    g = gate([r], ordinals_required=req["emits"])
    assert g["verdict"] == "INCONCLUSIVE" and g["ordinals"] == {"r0": "missing"}
    assert any("emits window ordinals" in x for x in g["inconclusive"]), g["inconclusive"]
    ok = ordinal_row(("admission", "prefill", "decode", "retire"), [0, 1, 2, 3], 4)
    assert gate([ok], ordinals_required=req["emits"])["verdict"] == "PASS"


def test_compare_requires_ordinals_on_an_arm_whose_pin_is_not_a_predating_one(world, records):
    """The fake world's new-arm pin is a fork commit on neither list: without the ordinal fields its cells are
    INCONCLUSIVE, never `unavailable`; with them (the fake's default) the run passes."""
    pin = MS.arm_vlm_pin(records["new1"])
    assert pin and not MS.pin_predates_ordinals(pin)
    v = verdict(world, strip_ordinals(records))
    assert v["ordinals"]["new1"] == {"pin": pin, "emits": True}
    assert v["ordinal_predating_vlm_pins"] == list(MS.ORDINAL_PREDATING_VLM_PINS)
    e = v["checks"]["expectations_new1"]
    assert e["verdict"] == "INCONCLUSIVE" and any("emits window ordinals" in x for x in e["inconclusive"]), e
    assert v["overall"] != "PASS"
    assert verdict(world, records)["overall"] == "PASS"


def test_compare_accepts_an_arm_on_a_predating_pin_without_ordinals(world, records, monkeypatch):
    monkeypatch.setattr(MS, "ORDINAL_PREDATING_VLM_PINS",
                        MS.ORDINAL_PREDATING_VLM_PINS + (MS.arm_vlm_pin(records["new1"])[:8],))
    v = verdict(world, strip_ordinals(records))
    assert v["ordinals"]["new1"]["emits"] is False and v["overall"] == "PASS"


def test_capacity_decides_ordinals_from_the_arms_recorded_pin(world, records, tmp_path, monkeypatch):
    pin = MS.arm_vlm_pin(records["new2"])
    for d in ("none", "carried", "predating"):
        (tmp_path / d).mkdir()
    rc, out, _ = _cap(world, tmp_path / "none", emit_ordinals=False)
    rec = json.loads(out.read_text())
    assert rc == MS.EXIT_INCONCLUSIVE and set(rec["gate"]["ordinals"].values()) == {"missing"}
    assert rec["ordinals_required"] == {"pin": pin, "emits": True}
    rc, out, _ = _cap(world, tmp_path / "carried")
    assert rc == MS.EXIT_PASS and set(json.loads(out.read_text())["gate"]["ordinals"].values()) == {"reported"}
    monkeypatch.setattr(MS, "ORDINAL_PREDATING_VLM_PINS", MS.ORDINAL_PREDATING_VLM_PINS + (pin[:8],))
    rc, out, _ = _cap(world, tmp_path / "predating", emit_ordinals=False)
    assert rc == MS.EXIT_PASS and set(json.loads(out.read_text())["gate"]["ordinals"].values()) == {"unavailable"}



# ---- L43: a console-script worker is launched through its shebang, so `ps` shows the arm venv's interpreter first:
# `[<wt>/.venv/bin/python, <wt>/.venv/bin/mlx_vlm.server, --model, ...]` against the builder's
# `[<wt>/.venv/bin/mlx_vlm.server, --model, ...]` (the certified chain's first I3 leg aborted on it, `m87s1c/i3-new2.log`).
def test_a_shebang_launched_worker_matches_its_expectation_L43(tmp_path):
    wt = tmp_path / "arm"
    exp = [str(wt / ".venv/bin/mlx_vlm.server"), "--model", "m", "--port", "1"]
    got = [str(wt / ".venv/bin/python"), str(wt / ".venv/bin/mlx_vlm.server"), "--model", "m", "--port", "1"]
    assert MS.worker_argv_problems(got, exp, wt) == []
    assert MS.worker_argv_problems([str(wt / ".venv/bin/python3.12")] + exp, exp, wt) == []


def test_only_the_arms_own_interpreter_and_the_exact_rest_pass_L43(tmp_path):
    wt = tmp_path / "arm"
    exp = [str(wt / ".venv/bin/mlx_vlm.server"), "--model", "m", "--port", "1"]
    other = tmp_path / "other"
    assert MS.worker_argv_problems([str(other / ".venv/bin/python")] + exp, exp, wt)          # another venv's python
    assert MS.worker_argv_problems(["/usr/bin/python3"] + exp, exp, wt)                         # a system python
    assert MS.worker_argv_problems([str(wt / ".venv/bin/python")] + exp[:-1] + ["2"], exp, wt)  # a differing flag
    assert MS.worker_argv_problems([str(wt / ".venv/bin/python"), "-m", "mlx_vlm.server"] + exp[1:], exp, wt)  # another entry


def test_a_resolved_and_an_unresolved_spelling_of_the_arm_dir_both_match_L43(tmp_path):
    real = tmp_path / "real" / "arm"
    (real / ".venv" / "bin").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "real")
    wt_link, wt_real = link / "arm", real
    exp = [str(wt_real / ".venv/bin/mlx_vlm.server"), "--model", "m"]
    assert MS.worker_argv_problems([str(wt_link / ".venv/bin/python")] + exp, exp, wt_real) == []
    exp_l = [str(wt_link / ".venv/bin/mlx_vlm.server"), "--model", "m"]
    assert MS.worker_argv_problems([str(wt_real / ".venv/bin/python")] + exp_l, exp_l, wt_link) == []


# ============================================================================ Follow-up 9e: the stderr memory report
def _new_rows(out):
    return [r for p in json.loads(out.read_text())["processes"] for r in p["rows"] if r["kind"] != "cancel"]


def test_a_latest_without_request_id_is_joined_through_the_stderr_report(world, tmp_path):
    """The real worker (mlx-vlm 2d30bb42): /metrics `latest` never carries a request id; every serial request's memory
    report is on stderr as `SABLE_APC request=<id> memory {...}`. The report is the stderr line with the route line's
    id; a latest without an id is no abort by itself (the certified chain's first I3 request aborted on it)."""
    rc, out, _ = run_arm_with(world, "new1", tmp_path, latest_without_id=True)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc else rc
    rows_ = _new_rows(out)
    assert all(r["apc_memory_source"] == "stderr" and r["apc_memory_join"] == "request_id" for r in rows_)
    assert all(isinstance(r["apc_memory"], dict) and not r["telemetry_problems"] for r in rows_)


def test_a_capacity_run_on_the_real_latest_shape_passes(world, tmp_path):
    rc, out, _ = _cap(world, tmp_path, latest_without_id=True)
    assert rc == MS.EXIT_PASS, (aborted(out)["abort"] if not out.exists() else json.loads(out.read_text())["gate"])
    assert {r["apc_memory_source"] for r in json.loads(out.read_text())["rows"]} == {"stderr"}


@pytest.mark.parametrize("with_id", [True, False])
def test_a_latest_report_differing_from_the_stderr_report_aborts(world, tmp_path, with_id):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, latest_memory_differs_at=1, latest_without_id=not with_id)
    assert rc == MS.EXIT_ABORT and "contradict" in aborted(out)["abort"], (rc, aborted(out)["abort"] if rc else None)


def test_without_a_stderr_report_the_row_has_none_and_its_gate_cell_is_inconclusive(world, tmp_path):
    """/metrics latest's report alone (no stderr line with the id) is not joined: the row has no report."""
    rc, out, _ = _cap(world, tmp_path, no_memory_line_at=2)
    rec = json.loads(out.read_text())
    r = rec["rows"][2]
    assert r["apc_memory"] is None and r["apc_memory_source"] is None
    assert any("no apc_memory report" in x for x in r["telemetry_problems"])
    assert rc == MS.EXIT_INCONCLUSIVE and any(r["id"] in x and "no apc_memory" in x for x in rec["gate"]["inconclusive"])


def test_a_duplicated_stderr_report_still_aborts_beside_a_latest_report(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path, dup_memory_line_at=0, latest_without_id=True)
    assert rc == MS.EXIT_ABORT and "duplicat" in aborted(out)["abort"]


def test_a_latest_naming_another_request_still_aborts(world, tmp_path):
    class Other(S.FakeLive):
        def _latest(self, wid, mem, **kw):
            return dict(super()._latest(wid, mem, **kw), request_id="chatcmpl-other")
    rc, out, _ = run_arm_with(world, "new1", tmp_path, cls=Other)
    assert rc == MS.EXIT_ABORT and "/metrics latest is request" in aborted(out)["abort"]


# ============================================================== Follow-up 9f: I2's corpus windows are media-free
import argparse  # noqa: E402
import random  # noqa: E402

N_Q = MS.pressure_tokens(1_000_000, 100) + MS.CHAT_STEP          # pressure/Q/t1's corpus window (the world's budget)
FAKE_MEDIA = MS.media_token_ids(S.CAP_CFG)


def first_offset(n_ids: int, tag: str, n: int) -> int:
    """The chat's first seeded draw (the fix-8 offset, unchanged for a media-free window)."""
    return random.Random(f"{MS.SEED_BASE}-{tag}-{n}").randint(0, n_ids - n - 1)


def planted_corpus(monkeypatch, plant):
    """`W.git_corpus` returning the world's corpus rewritten by `plant` (its sha / chars recomputed)."""
    orig = MS.W.git_corpus

    def fake(sources):
        text, meta = orig(sources)
        text = plant(text)
        return text, dict(meta, chars=len(text), sha256=MS.sha256_bytes(text.encode("utf-8")))
    monkeypatch.setattr(MS.W, "git_corpus", fake)


def test_freeze_refuses_a_window_holding_a_media_id_and_takes_the_next_disjoint_one(world, tmp_path, monkeypatch):
    """L45 / S40 class: a literal media placeholder in a corpus window reaches V as the media token; the worker serves
    the request cold outside APC (no route line). The window is refused (recorded) and the chat's next disjoint draw
    taken; every frozen request's ids are media-free."""
    seen = {}

    def plant(text):
        off = first_offset(len(text), "Q", N_Q)          # FakeTok: one char = one token
        at = off + N_Q // 2
        seen.update(off=off)
        return text[:at] + S.MEDIA_MARK + text[at + 1:]
    planted_corpus(monkeypatch, plant)
    out = tmp_path / "s.json"
    assert MS.cmd_freeze(S.freeze_args(world, out), tokenizer=S.FakeTok()) == MS.EXIT_PASS
    doc = json.loads(out.read_text())
    q = [w for w in doc["refused_windows"] if w["chat"] == "Q" and w["tokens"] == N_Q]
    assert q and q[0]["draw"] == 0 and q[0]["offset"] == seen["off"] and q[0]["media_tokens"] == {"image_token_id": 1}
    w = doc["windows"][f"Q/{N_Q}"]
    assert w["draw"] > 0 and (w["offset"] + N_Q <= seen["off"] or w["offset"] >= seen["off"] + N_Q)
    ids = MS.load_ids(MS.ids_path(out))[0]
    assert all(not MS.media_hits(v, FAKE_MEDIA) for v in ids.values())
    assert all(S.MEDIA_MARK not in json.dumps(r["body"], ensure_ascii=False) for r in doc["requests"])
    assert MS.load_schedule(out)[0]["media_check"]["media_free"] is True


def test_a_media_free_window_keeps_its_fix8_offset(world):
    """The first draw is the fix-8 offset: a media-free corpus freezes the windows it froze before."""
    ws = world["schedule_doc"]["windows"]
    assert ws and all(v["draw"] == 0 for v in ws.values()) and world["schedule_doc"]["refused_windows"] == []
    n_ids = world["schedule_doc"]["corpus"]["chars"]
    assert all(v["offset"] == first_offset(n_ids, v["chat"], v["tokens"]) for v in ws.values())


def test_freeze_refuses_when_no_media_free_window_exists(world, tmp_path, monkeypatch):
    planted_corpus(monkeypatch, lambda text: "".join(S.MEDIA_MARK if i % 4096 == 0 else c for i, c in enumerate(text)))
    out = tmp_path / "s.json"
    assert MS.cmd_freeze(S.freeze_args(world, out), tokenizer=S.FakeTok()) == MS.EXIT_REFUSED
    assert not out.exists() and not MS.ids_path(out).exists()


def test_freeze_refuses_when_vs_config_names_no_media_id(world, tmp_path, capsys):
    out = tmp_path / "s.json"
    assert MS.cmd_freeze(S.freeze_args(world, out, v_config={"model_type": "x"}), tokenizer=S.FakeTok()) == MS.EXIT_REFUSED
    assert "media" in capsys.readouterr().err and not out.exists()


def test_the_schedule_records_its_media_check(world):
    doc = world["schedule_doc"]
    mc = doc["media_check"]
    assert mc["media_free"] is True and mc["config_keys"] == list(MS.MEDIA_CONFIG_KEYS)
    assert mc["token_ids"] == FAKE_MEDIA and mc["config_sha256"] == MS.sha256_bytes(MS.canon(S.CAP_CFG))
    assert mc["tokenizer"]["name"] == MS.W.TOKENIZER and isinstance(mc["rule"], str)
    assert set(mc["requests"]) == {r["id"] for r in doc["requests"]}
    for r in doc["requests"]:
        assert mc["requests"][r["id"]] == {"tokens": r["prompt_tokens_frozen"], "ids_sha256": r["ids_sha256"],
                                           "media_tokens": 0}


def _drop(d):
    d.pop("media_check")


def _not_free(d):
    d["media_check"]["media_free"] = False


def _one_unchecked(d):
    d["media_check"]["requests"].pop("pressure/Q/t1")


def _wrong_ids(d):
    d["media_check"]["requests"]["pressure/Q/t1"]["ids_sha256"] = "0" * 64


def _no_token_ids(d):
    d["media_check"]["token_ids"] = {}


def _hit_counted(d):
    d["media_check"]["requests"]["pressure/Q/t1"]["media_tokens"] = 1


MEDIA_MUTATIONS = [_drop, _not_free, _one_unchecked, _wrong_ids, _no_token_ids, _hit_counted]


@pytest.mark.parametrize("mutate", MEDIA_MUTATIONS, ids=lambda f: f.__name__)
def test_schedule_problems_refuse_a_schedule_without_a_valid_media_check(world, mutate):
    doc = json.loads(json.dumps(world["schedule_doc"]))
    assert MS.schedule_problems(doc, world["ids"]) == []
    mutate(doc)
    assert any("media" in x for x in MS.schedule_problems(doc, world["ids"])), mutate.__name__


def test_schedule_problems_check_the_frozen_ids_themselves(world):
    """The guard checks the recorded ids, not the declaration: a media id in a request's frozen ids refuses even when
    its check claims none."""
    doc = json.loads(json.dumps(world["schedule_doc"]))
    ids = json.loads(json.dumps(world["ids"]))
    rid = "pressure/Q/t1"
    ids[rid][5] = FAKE_MEDIA["image_token_id"]
    for r in doc["requests"]:
        if r["id"] == rid:
            r["ids_sha256"] = MS.sha256_bytes(MS.canon(ids[rid]))
    doc["media_check"]["requests"][rid]["ids_sha256"] = MS.sha256_bytes(MS.canon(ids[rid]))
    assert any(rid in x and "media" in x for x in MS.schedule_problems(doc, ids))


def _schedule_without_media_check(world, d: Path) -> Path:
    doc = json.loads(json.dumps(world["schedule_doc"]))
    doc.pop("media_check")
    p = d / "schedule.json"
    p.write_text(json.dumps(doc))
    MS.ids_path(p).write_bytes(MS.ids_path(world["schedule"]).read_bytes())
    return p


def test_run_refuses_a_schedule_without_a_media_check(world, tmp_path):
    p = _schedule_without_media_check(world, tmp_path)
    called = []

    def factory(*a, **k):
        called.append(1)
        raise AssertionError("no worker may launch")
    out = tmp_path / "new1.json"
    assert MS.cmd_run(S.run_args(world, "new1", out, schedule=str(p)), live_factory=factory) == MS.EXIT_REFUSED
    assert not called


def test_compare_refuses_a_schedule_without_a_media_check(world, records, tmp_path, capsys):
    p = _schedule_without_media_check(world, tmp_path)
    paths = {}
    for arm in MS.ARMS:
        paths[arm] = str(S.dump(tmp_path / f"{arm}.json", records[arm]))
    a = argparse.Namespace(schedule=str(p), proof=str(world["proof"]), out=str(tmp_path / "v.json"),
                           tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok", **paths)
    assert MS.cmd_compare(a, source_reader=world["source_reader"]) == MS.EXIT_REFUSED
    assert "media" in capsys.readouterr().err and not (tmp_path / "v.json").exists()


# ---- V's real tokenizer and config (local HF cache; skipped, named, when absent)
@pytest.fixture(scope="module")
def real_tok():
    try:
        from transformers import AutoTokenizer
    except ImportError as e:
        pytest.skip(f"transformers unavailable: {e}")
    try:
        return AutoTokenizer.from_pretrained(MS.W.TOKENIZER, local_files_only=True)
    except (OSError, ValueError) as e:
        pytest.skip(f"V's tokenizer is not in the local HF cache: {type(e).__name__}: {e}")


@pytest.fixture(scope="module")
def real_cfg():
    try:
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(MS.W.TOKENIZER, "config.json", local_files_only=True)
    except Exception as e:  # noqa: BLE001  absent from the local HF cache (or no hub client): skipped, named
        pytest.skip(f"V's config.json is not in the local HF cache: {type(e).__name__}: {e}")
    return json.loads(Path(path).read_text())


def code_corpus(n_chars: int, seed: int = 7) -> str:
    rng = random.Random(seed)
    out, k, size = [], 0, 0
    while size < n_chars:
        k += 1
        s = f"def fn_{k}(a, b):\n    # step {rng.randint(0, 10 ** 6)}\n    return a * {rng.randint(1, 99)} + b\n\n"
        out.append(s)
        size += len(s)
    return "".join(out)[:n_chars]


def plant_in_first_window(tok, base: str, tag: str, n: int, literal: str) -> tuple[str, list, int]:
    """`literal` inserted mid-way into the chat's first seeded window of V's ids of `base`; (text, ids, first offset)."""
    ids0 = MS.W.encode(tok, base)
    off0 = first_offset(len(ids0), tag, n)
    at = len(tok.decode(ids0[: off0 + n // 2]))
    text = base[:at] + literal + base[at:]
    ids = MS.W.encode(tok, text)
    return text, ids, first_offset(len(ids), tag, n)


def test_real_tokenizer_refuses_a_window_quoting_image_pad_but_not_placeholder(real_tok, real_cfg):
    """V's tokenizer encodes `<|image_pad|>` as V's config `image_token_id` (a media id: refused); `<|placeholder|>` is
    no added token of V (only the processor expands it) and holds no media id of V's config (kept)."""
    media = MS.media_token_ids(real_cfg)
    assert media.get("image_token_id") in real_tok.encode("<|image_pad|>", add_special_tokens=False)
    assert not MS.media_hits(real_tok.encode("<|placeholder|>", add_special_tokens=False), media)
    n, base = 2000, code_corpus(60_000)
    text, ids, off = plant_in_first_window(real_tok, base, "Z", n, "<|image_pad|>")
    assert media["image_token_id"] in ids[off: off + n], "setup: the planted literal is in the first window"
    code, win, refused = MS.code_window(real_tok, ids, n, MS.SEED_BASE, "Z", media)
    assert refused and refused[0]["draw"] == 0 and refused[0]["offset"] == off
    assert refused[0]["media_tokens"].get("image_token_id", 0) >= 1
    assert win["draw"] > 0 and (win["offset"] + n <= off or win["offset"] >= off + n)
    assert "<|image_pad|>" not in code and not MS.media_hits(MS.W.encode(real_tok, code), media)
    text, ids, off = plant_in_first_window(real_tok, base, "Z", n, "<|placeholder|>")
    code, win, refused = MS.code_window(real_tok, ids, n, MS.SEED_BASE, "Z", media)
    assert not refused and win["draw"] == 0 and win["offset"] == off and "<|placeholder|>" in code


def test_real_tokenizer_freeze_bodies_carry_no_media_id(world, tmp_path, monkeypatch, real_tok, real_cfg):
    """The whole I2 freeze with V's tokenizer and config on a corpus quoting `<|image_pad|>` inside pressure/Q/t1's first
    window: that window is refused; no frozen body (nor its templated ids) carries a media id of V's config."""
    media = MS.media_token_ids(real_cfg)
    base = code_corpus(1_200_000)
    text, ids, off = plant_in_first_window(real_tok, base, "Q", N_Q, "<|image_pad|>")
    assert media["image_token_id"] in ids[off: off + N_Q], "setup: the planted literal is in Q's first window"
    planted_corpus(monkeypatch, lambda _t: text)
    out = tmp_path / "s.json"
    assert MS.cmd_freeze(S.freeze_args(world, out, v_config=real_cfg), tokenizer=real_tok) == MS.EXIT_PASS
    doc = json.loads(out.read_text())
    assert any(w["chat"] == "Q" and w["offset"] == off and w["media_tokens"].get("image_token_id")
               for w in doc["refused_windows"])
    assert doc["media_check"]["token_ids"] == media
    sids = MS.load_ids(MS.ids_path(out))[0]
    for r in doc["requests"]:
        assert not MS.media_hits(sids[r["id"]], media), r["id"]
        for m in r["body"]["messages"]:
            if isinstance(m.get("content"), str):
                assert not MS.media_hits(MS.W.encode(real_tok, m["content"]), media), r["id"]


# ============================================== Follow-up 9g: the retry waits for the cancel's own acknowledgement
# The I2 old leg's worker lines (`.m87m-material/i2-old-abort2-worker-lines.txt`): the cancelled request's line, exactly
CANCEL_LINE = ("SABLE_APC request=chatcmpl-9787e691-68f4-4642-9333-9d6774b8b363 cancellation_consumed=1 stage=running "
               "emitted_tokens=9")
CANCEL_ID = "chatcmpl-9787e691-68f4-4642-9333-9d6774b8b363"
RETRY_ROUTE = ("SABLE_APC request=chatcmpl-256d1c0f-83ed-485e-84c3-6de43e301d84 route=apc restored_tokens=8320 "
               "prefill_tokens=1 layers=64 replayed_tokens=0 reason=none")


def _cancel_row(out):
    return next(r for p in json.loads(out.read_text())["processes"] for r in p["rows"] if r["id"] == "cancel/C/t2")


def test_the_cancel_acknowledgement_parses_in_the_workers_exact_shape():
    got = MS.parse_cancellations(CANCEL_LINE + "\n" + RETRY_ROUTE + "\n")
    assert got == {CANCEL_ID: [{"stage": "running", "emitted_tokens": 9}]}
    assert MS.parse_cancellations(RETRY_ROUTE) == {}


def test_the_bracket_rule_stays_strict_for_a_late_acknowledgement():
    """The old leg's abort, as a unit: the cancelled request's acknowledgement inside the retry's bracket is another
    request's line -- an attribution fault, never tolerated."""
    wid = "chatcmpl-256d1c0f-83ed-485e-84c3-6de43e301d84"
    assert MS.bracket_id_problems(CANCEL_LINE + "\n" + RETRY_ROUTE + "\n", wid)
    assert MS.bracket_id_problems(RETRY_ROUTE + "\n", wid) == []


@pytest.mark.parametrize("arm", ["old", "new1"])            # old: no terminal record; new1: a terminal record too
def test_the_retry_waits_for_the_cancelled_requests_acknowledgement(world, tmp_path, arm):
    """The acknowledgement arrives on a later /metrics poll than in_flight 0 (and than new1's terminal record): the
    retry is sent only after it, so it lands in the cancel's own bracket, never the retry's."""
    rc, out, live = run_arm_with(world, arm, tmp_path, cancel_line_delay=4)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc else rc
    assert live.cancel_line_raced is False
    c = _cancel_row(out)["cancel"]
    assert c["cancellation_consumed"] == {"stage": "running", "emitted_tokens": 9, "request_id": c["cleanup"]["request_id"]}


@pytest.mark.parametrize("arm", ["old", "new1"])
def test_the_acknowledgements_stage_and_emitted_tokens_are_recorded(world, tmp_path, arm):
    rc, out, _ = run_arm_with(world, arm, tmp_path, cancel_stage="queued", cancel_emitted=0)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc else rc
    c = _cancel_row(out)["cancel"]
    assert (c["cancellation_consumed"]["stage"], c["cancellation_consumed"]["emitted_tokens"]) == ("queued", 0)


@pytest.mark.parametrize("arm", ["old", "new1"])
def test_no_acknowledgement_times_out_before_any_retry(world, tmp_path, monkeypatch, arm):
    monkeypatch.setattr(MS, "CANCEL_CLEANUP_S", 0.05)
    rc, out, live = run_arm_with(world, arm, tmp_path, cancel_line_delay=None)
    assert rc == MS.EXIT_ABORT
    rec = aborted(out)
    assert "retry is not sent" in rec["abort"] and "cancellation_consumed" in rec["abort"]
    served = [r["id"] for p in rec.get("processes") or [] for r in p.get("rows") or []]
    assert "cancel/C/t2r" not in served


def test_a_duplicated_acknowledgement_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "old", tmp_path, cancel_line_dup=True)
    assert rc == MS.EXIT_ABORT and "cancellation_consumed" in aborted(out)["abort"] and "attribution" in aborted(out)["abort"]


def test_a_late_cancel_needs_no_acknowledgement(world, tmp_path):
    """A stream that finished before the cut had nothing to cancel: the worker writes no acknowledgement; the cleanup
    does not wait for one (the compare rules judge the late cancel)."""
    rc, out, _ = run_arm_with(world, "old", tmp_path, late_cancel=True)
    assert rc == MS.EXIT_PASS, aborted(out)["abort"] if rc else rc
    assert _cancel_row(out)["cancel"]["cancellation_consumed"] is None
