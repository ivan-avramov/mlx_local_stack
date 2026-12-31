"""S34-P8 fix round 3: one reproducible failing case per adopted defect of change review r2 (spec v1.3 bullet "change review r2").

Written against candidate 3: every test here EXPECTS the fixed behaviour and fails on candidate 3 (the controls marked [control]
pass on both, to show the harness change is not what fails). Classes: [P1] roster exactness; [P2] scrubbed difference; [P3]
approved sha / PYTHONPATH / imports (instrument side; the runner side is in test_round3_runner.py); [P4] smoke APC; [P5]
continuation / restore / worker limit / tool replay; [P6] smoke completions; [P9] route counters; [P11] stream terminator.

Mechanism-free where the spec leaves it free: refusals are asserted by rc 2 + `REFUSED:` + nothing written, never by wording.
Assumptions (named, for the designer): the shrink evidence is read from the fork's own worker-log line, which this fake writes
verbatim (`Session cache shrink-on-retire: PreallocKVCache offset=N reduced owned buffers by X MiB (A -> B MiB)`, no session id on
it, attributed by the `Request completed` line after it; v1.5: no restore line exists); the worker's imports are read from
open files / mapped files / cwd / PYTHONPATH of the worker process (the fake psutil serves `open_files` and `memory_maps`);
V's counters are those of `bench/p475_kv.py` ROUTE_RULES["V"] (`p2s`, `mma`, `native:*` positive; `fallback:*` zero).
"""
import copy
import json
from pathlib import Path

import pytest

from bench.tests.s34_carry_over import support as S
from bench.tests.s34_carry_over.conftest import freeze as do_freeze

A1, A7 = S.A1, S.A7


def _refused(r):
    assert r.rc == 2, f"rc {r.rc}:\n{r.out[-1400:]}"
    assert "REFUSED:" in r.out or "REFUSED" in r.out, r.out[-1200:]
    assert "usage:" not in r.out, "rc 2 came from argument parsing"


def _worker_refusal(w, r, out):
    _refused(r)
    assert len(w.posts) <= 1, f"{len(w.posts)} requests were sent: only the on-demand warm-up may precede a worker-side refusal"
    assert not out.exists(), "a refused run wrote its output"


def _router_refusal(w, r, out):
    _refused(r)
    assert w.posts == [], f"a router-side refusal still sent {len(w.posts)} request(s)"
    assert not out.exists()


def _refused_at_exit(w, r, out):
    """A refusal that may come after traffic (the evidence is only complete at the end): rc 2, nothing at the declared out."""
    _refused(r)
    assert len(w.posts) >= 2, "the run was refused before any fixture: this is not the case under test"
    assert not out.exists(), "a refused run wrote its output"


# ===================================================================================================== P1 roster exactness
def _row_lists(doc):
    """Every list of row dicts whose ids look like `max1/...` / `max2/...` (schema-light), as {phase: [(container, list)]}."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            if o and all(isinstance(x, dict) for x in o) and any(str(x.get("id", "")).startswith(("max1/", "max2/")) for x in o):
                found.append(o)
            for v in o:
                walk(v)

    walk(doc)
    return found


def _lists_by_phase(doc):
    out = {}
    for lst in _row_lists(doc):
        ph = str(lst[0]["id"]).split("/")[0]
        out[ph] = lst
    assert set(out) == {"max1", "max2"}, "the arm file holds no recognisable per-phase row lists: this test needs updating"
    return out


def _row(lst, fixture, role="first"):
    return next(x for x in lst if str(x["id"]).startswith(f"max1/{fixture}/{role}/") or str(x["id"]).startswith(f"max2/{fixture}/{role}/"))


def test_a_row_filed_under_the_wrong_phase_is_refused_rc_2_P1(base_arms, frozen, tmp_path):
    """[P1] spec v1.3: 'each row in its phase'. One max1 row (A1 first) is moved into the max2 phase of an otherwise valid arm
    file: compare is rc 2 (candidate 3 flattens the phases by id and returns 0)."""
    doc = json.loads(base_arms["old"].read_text())
    ph = _lists_by_phase(doc)
    row = _row(ph["max1"], A1)
    ph["max1"].remove(row)
    ph["max2"].append(row)
    bad = tmp_path / "misfiled.json"
    bad.write_text(json.dumps(doc))
    r = S.cli(["compare", bad, base_arms["new"], "--requests", frozen])
    _refused(r)


def test_every_max1_row_filed_under_max2_is_refused_rc_2_P1(base_arms, frozen, tmp_path):
    """[P1] the review's in-memory case: all max1 rows moved to max2."""
    doc = json.loads(base_arms["old"].read_text())
    ph = _lists_by_phase(doc)
    ph["max2"].extend(ph["max1"])
    del ph["max1"][:]
    bad = tmp_path / "all-moved.json"
    bad.write_text(json.dumps(doc))
    _refused(S.cli(["compare", bad, base_arms["new"], "--requests", frozen]))


@pytest.mark.parametrize("differing", [False, True], ids=["identical-duplicate", "differing-duplicate"])
def test_a_duplicated_row_is_refused_rc_2_never_overwritten_P1(differing, base_arms, frozen, tmp_path):
    """[P1] spec v1.3: 'no duplicates'. A second row for the same id in the same phase (a copy, or a copy with a different
    completion-token count) is rc 2 (candidate 3 keeps the last row silently: rc 0 / 3)."""
    doc = json.loads(base_arms["old"].read_text())
    ph = _lists_by_phase(doc)
    dup = copy.deepcopy(_row(ph["max1"], A1))
    if differing:
        assert isinstance(dup.get("completion_tokens"), int), "no completion_tokens in a row: this test needs updating"
        dup["completion_tokens"] += 1
    ph["max1"].append(dup)
    bad = tmp_path / "dup.json"
    bad.write_text(json.dumps(doc))
    _refused(S.cli(["compare", bad, base_arms["new"], "--requests", frozen]))


def test_a_roster_frozen_with_one_a5_case_per_length_is_refused_P1(corpus, arm, tmp_path):
    """[P1] spec v1.3: '`--prompts` cases per A5 length'; two are pre-registered. `freeze --prompts 1` is refused at freeze
    (rc 2, nothing written) or, if it writes, `compare` of two arms that ran it is rc 2 (candidate 3: freeze writes, compare 0)."""
    r, out = do_freeze(tmp_path, corpus, S.PROMPTS, "one-case", extra=("--prompts", "1"))
    if r.rc != 0:
        assert r.rc == 2 and "REFUSED:" in r.out and not out.exists(), r.out[-800:]
        return
    old, _ = arm("old", out, "A")
    new, _ = arm("new", out, "B")
    _refused(S.cli(["compare", old, new, "--requests", out]))


# ===================================================================================================== P2 scrub hides a difference
def test_a_home_path_vs_literal_home_difference_is_rc_3_and_the_published_copy_is_scrubbed_P2(frozen, arm, tmp_path):
    """[P2] spec v1.3: 'compare reads digests of the raw response fields (the published copy alone is scrubbed)'. OLD's answer
    to A1 ends with an absolute home path, NEW's with the literal `$HOME` spelling; counts and finish reasons are equal and no
    token ids are returned: compare is rc 3 naming A1 (candidate 3 compares the scrubbed text: rc 0). The arm file never holds
    the absolute home path (control: the published copy is scrubbed)."""
    old, _ = arm("old", frozen, "A", no_token_ids=True, overrides={A1: {"append": f" see {tmp_path}/notes.txt"}})
    new, _ = arm("new", frozen, "B", no_token_ids=True, overrides={A1: {"append": " see $HOME/notes.txt"}})
    assert f"{tmp_path}/notes.txt" not in old.read_text(), "the published arm file holds an absolute home path"
    r = S.cli(["compare", old, new, "--requests", frozen])
    assert r.rc == 3, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert A1 in r.out and A7 not in r.out


# ===================================================================================================== P3 PYTHONPATH / imports
def test_router_with_a_pythonpath_is_refused_before_any_request_P3(frozen, make_world, tmp_path):
    """[P3] spec v1.3: '`PYTHONPATH` is refused'. An inherited PYTHONPATH in the router environment (it can make NEW serve OLD
    code): rc 2 before any request."""
    w = make_world("old")
    w.router_env_extra["PYTHONPATH"] = "/somewhere/else/src"
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_worker_with_a_pythonpath_is_refused_P3(frozen, make_world, tmp_path):
    """[P3] the same for the worker environment (it exists only after the warm-up)."""
    w = make_world("old")
    w.worker_env_extra["PYTHONPATH"] = "/somewhere/else/src"
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_worker_importing_the_forks_from_outside_its_arm_is_refused_P3(frozen, make_world, tmp_path):
    """[P3] spec v1.3: 'each worker's imported fork packages resolve inside its own arm'. The worker has the OTHER stack's fork
    files open / mapped (checkout pins alone cannot see this)."""
    w = make_world("old")
    for fork, pkg in (("mlx-vlm", "mlx_vlm"), ("mlx-serve", "mlx_serve")):       # the OTHER stack's fork packages
        (tmp_path / "elsewhere" / "src" / fork / pkg).mkdir(parents=True)
        (tmp_path / "elsewhere" / "src" / fork / pkg / "__init__.py").write_text("# other stack\n")
    w.worker_env_extra["S34_FAKE_PKG_ROOT"] = str(tmp_path / "elsewhere")   # the fake venv resolves the forks from there
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_worker_started_from_outside_its_arm_is_refused_P3(frozen, make_world, tmp_path):
    """[P3] a worker whose cwd is not its arm (python -m puts the cwd first on sys.path) is refused."""
    w = make_world("old")
    w.worker_cwd = str(tmp_path / "elsewhere")
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_router_importing_serve_from_outside_its_arm_is_refused_before_any_request_P3(frozen, make_world, tmp_path):
    """[P3] the router side of the same rule: `mlx_serve` resolved from another stack by the router's own interpreter."""
    w = make_world("old")
    for fork, pkg in (("mlx-vlm", "mlx_vlm"), ("mlx-serve", "mlx_serve")):
        (tmp_path / "elsewhere" / "src" / fork / pkg).mkdir(parents=True)
        (tmp_path / "elsewhere" / "src" / fork / pkg / "__init__.py").write_text("# other stack\n")
    w.router_env_extra["S34_FAKE_PKG_ROOT"] = str(tmp_path / "elsewhere")
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


# ===================================================================================================== P8 explicit worker log
def test_run_without_a_worker_log_is_refused_before_any_request_P8(frozen, make_world, tmp_path):
    """[P8] spec v1.3: 'each phase writes an explicit worker INFO log' and the instrument reads that file: `run` without
    `--worker-log` is refused before traffic."""
    w = make_world("old")
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1", worker_log=False), out)


def test_a_worker_logging_to_another_file_than_the_phases_is_refused_P8(frozen, make_world, tmp_path):
    """[P8] the worker's MLX_VLM_LOG_FILE names a different file than the one the instrument reads."""
    w = make_world("old")
    w.worker_env_extra["MLX_VLM_LOG_FILE"] = str(tmp_path / "somewhere-else.log")
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_a_worker_not_logging_at_info_is_refused_P8(frozen, make_world, tmp_path):
    """[P8] the cache lines are INFO: a worker at WARNING is refused."""
    w = make_world("old")
    w.worker_env_extra["MLX_VLM_LOG_LEVEL"] = "WARNING"
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_a_worker_log_that_already_records_traffic_is_refused_before_any_request_P8(frozen, make_world, tmp_path):
    """[P8] 'a fresh INFO log per phase': a log that already holds a completed request is refused."""
    w = make_world("old")
    w.set_phase("max1")
    w.log("INFO Request completed session=s34-old-stale tokens=1")
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


# ===================================================================================================== P5 continuation / limit / replay
def _max2(make_world, frozen, tmp_path, **attrs):
    w = make_world("old")
    for k, v in attrs.items():
        setattr(w, k, v)
    out = tmp_path / "old.json"
    return w, out, S.run_phase(w, frozen, out, "max2")


def test_max2_positive_control_passes_with_two_equal_shrinks_on_the_continuation_session(frozen, make_world, tmp_path):
    """[control][P5] the healthy max2 phase: the fork's shrink-on-retire line on every retirement, the continuation retiring
    twice with the same A (1024 -> 12 MiB both times: the second 'before' size equals the first, the floor was restored)."""
    w, out, r = _max2(make_world, frozen, tmp_path)
    assert r.rc == 0, r.out[-1500:]
    assert "shrink-on-retire: PreallocKVCache offset=" in w.log_path.read_text(), "the fake does not write the fork's line"


def test_shrink_only_from_the_tool_session_does_not_satisfy_the_continuation_P5(frozen, make_world, tmp_path):
    """[P5] spec v1.3: 'the shrink ... attributed to the continuation session'. Only the tool sessions log shrink-on-retire
    (candidate 3 accepts a tool-session line): refused at exit, nothing written."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_if=lambda sid: "tool" in sid)
    _refused_at_exit(w, r, out)


def test_a_second_shrink_with_a_smaller_A_means_no_restore_and_is_refused_v15(frozen, make_world, tmp_path):
    """[P5][v1.5] spec v1.5: 'the second `shrink-on-retire: … (A -> B MiB)` line's A (the owned buffers held after the restore)
    equals the first's A'. The continuation's second retirement reports A = 256 MiB after a first A of 1024: the full floor was
    not restored: refused at exit, nothing written."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_a=lambda sid, nth: 1024.0 if nth == 1 else 256.0)
    _refused_at_exit(w, r, out)


def test_a_continuation_that_retires_once_gives_no_restore_evidence_and_is_refused_v15(frozen, make_world, tmp_path):
    """[P5][v1.5] 'the continuation retires twice': a worker that logs a shrink only for each session's first retirement leaves a
    single continuation shrink line: no second A to compare, refused (a single line is not evidence of a restore)."""
    w, out, r = _max2(make_world, frozen, tmp_path, shrink_nth_max=1)
    _refused_at_exit(w, r, out)


def test_the_first_shrinks_A_differing_old_vs_new_is_rc_3_v15(frozen, arm):
    """[P5][v1.5] 'both equal OLD vs NEW': each arm is internally consistent (A2 = A1: 1024 on OLD, 512 on NEW) but the floors
    differ between the stacks: compare is rc 3 and says what differs (candidate 5 compares neither)."""
    old, _ = arm("old", frozen, "A", shrink_a=1024.0)
    new, _ = arm("new", frozen, "B", shrink_a=512.0)
    r = S.cli(["compare", old, new, "--requests", frozen])
    assert r.rc == 3, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert "usage:" not in r.out
    out_lc = r.out.lower()
    assert "shrink" in out_lc or "session-continuation" in out_lc, f"the difference is not attributed to the shrink / continuation:\n{r.out[-900:]}"


def test_equal_shrink_floors_on_both_arms_compare_rc_0_control_v15(frozen, arm):
    """[control][v1.5] the same pair with equal floors (512 on both) is not a difference."""
    old, _ = arm("old", frozen, "A", shrink_a=512.0)
    new, _ = arm("new", frozen, "B", shrink_a=512.0)
    r = S.cli(["compare", old, new, "--requests", frozen])
    assert r.rc == 0, r.out[-1200:]


@pytest.mark.parametrize("phase", ["max1", "max2"])
def test_a_worker_without_its_session_limit_is_refused_P5(phase, frozen, make_world, tmp_path):
    """[P5] spec v1.3: 'the worker's effective session limit is checked'. The worker environment lost
    MLX_VLM_CACHE_SESSION_MAX (candidate 3 accepts an absent worker value)."""
    w = make_world("old")
    w.worker_smax = "absent"
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, phase), out)


def test_a_worker_with_the_wrong_session_limit_is_refused_P5(frozen, make_world, tmp_path):
    """[control][P5] a worker limit of 1 in the max2 phase is refused (candidate 3 does this already)."""
    w = make_world("old")
    w.worker_smax = "1"
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max2"), out)


@pytest.mark.parametrize("attrs", [{"tool_city": "London"}, {"tool_name": "get_time"}], ids=["other-arguments", "other-function"])
def test_a_tool_call_that_does_not_match_the_fixed_replay_is_refused_P5(attrs, frozen, make_world, tmp_path):
    """[P5] spec v1.3 / review P5: 'the first tool call matches the fixed replay'. The streamed tool turn answers with another
    function or other arguments than the fixed replay messages carry (candidate 3 checks only that some call exists)."""
    w, out, r = _max2(make_world, frozen, tmp_path, **attrs)
    _refused_at_exit(w, r, out)


def test_a_tool_replay_that_yields_no_answer_is_refused_P5(frozen, make_world, tmp_path):
    """[P5] the replayed tool turn answers with another tool call instead of an assistant answer (finish tool_calls, no
    content): refused (candidate 3 only rejects an all-empty text)."""
    w, out, r = _max2(make_world, frozen, tmp_path, tool_again=True)
    _refused_at_exit(w, r, out)


# ===================================================================================================== P9 fallback-only routes
def test_fallback_only_route_counters_are_refused_P9(frozen, make_world, tmp_path):
    """[P9] spec v1.3: 'the m72_v1 route counter itself must rise (fallback-only refuses)'. The worker reports mode m72_v1 but
    only `fallback:*` counters rise: rc 2, nothing written (candidate 3 sums every counter)."""
    w = make_world("old")
    w.fallback_only = True
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    _refused(r)
    assert not out.exists()


def test_the_positive_route_counters_pass_the_gate_control_P9(frozen, make_world, tmp_path):
    """[control][P9] V's own route counters (p2s / mma / native:*) rising passes (the fake's default)."""
    w = make_world("old")
    assert S.run_phase(w, frozen, tmp_path / "old.json", "max1").rc == 0


# ===================================================================================================== P11 stream terminator
@pytest.mark.parametrize("how", ["no_done", "truncate_stream"], ids=["no-DONE-after-final-usage", "cut-after-first-chunk"])
def test_a_stream_without_its_terminal_marker_is_a_transport_failure_rc_1_P11(how, frozen, make_world, tmp_path):
    """[P11] spec v1.3: 'a stream without its terminal [DONE] is a transport failure'. In max2 the streamed tool turns end
    (a) right after their final usage chunk without `data: [DONE]`, (b) after the first chunk: rc 1, no arm file at out
    (candidate 3: (a) rc 0, (b) rc 2)."""
    w = make_world("old")
    setattr(w, how, True)
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max2")
    assert r.rc == 1, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert "usage:" not in r.out
    assert len(w.posts) >= 3, "the run never reached a streamed turn"
    assert not out.exists(), "a truncated stream left an arm file at the declared out"


# ===================================================================================================== smoke: P4, P6
def _smoke_world(make_world):
    w = make_world("new", "B")
    w.router_session_max = "2"
    w.set_phase("max2")
    return w


def _smoke(w, out):
    return S.cli(["smoke", "--worktree", w.worktree, "--out", out, "--ready-timeout", "5", "--timeout", "30"], w)


def test_smoke_positive_control_cold_load_unload_reload_pass(make_world, tmp_path):
    """[control][P4][P6] the fake daily stack passes the smoke: two completions (cold load, reload on a new worker pid)."""
    w = _smoke_world(make_world)
    out = tmp_path / "smoke.json"
    r = _smoke(w, out)
    assert r.rc == 0, r.out[-1500:]
    assert len(w.posts) == 2 and out.exists()


@pytest.mark.parametrize("name", ["APC_DISK_ENABLED", "MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER", "APC_ENABLED"])
def test_smoke_refuses_a_router_with_an_apc_variable_before_the_first_completion_P4(name, make_world, tmp_path):
    """[P4] spec v1.3: 'the smoke re-checks the APC rule on the launched router before any completion'. The daily launcher's
    `.env` restored an APC opt-in in the router's environment: rc 2 and ZERO completions (candidate 3 detects it only after
    sending the inference)."""
    w = _smoke_world(make_world)
    w.router_env_extra[name] = "1"
    w.write_facts()
    out = tmp_path / "smoke.json"
    r = _smoke(w, out)
    _refused(r)
    assert w.posts == [], f"the smoke sent {len(w.posts)} completion(s) to a router carrying {name}"


@pytest.mark.parametrize("which", [1, 2], ids=["cold-load", "reload"])
def test_smoke_refuses_an_empty_assistant_completion_P6(which, make_world, tmp_path):
    """[P6] spec v1.3: 'requires a valid assistant completion on cold load and reload'. HTTP 200 with `choices[0].message: {}`
    is not a completion: rc 2 (candidate 3: status pass)."""
    w = _smoke_world(make_world)
    w.empty_at = {which}
    out = tmp_path / "smoke.json"
    r = _smoke(w, out)
    assert r.rc != 0, f"an empty completion on the {'cold load' if which == 1 else 'reload'} passed the smoke:\n{r.out[-800:]}"
    assert r.rc in (1, 2), r.rc
    if out.exists():
        assert json.loads(out.read_text()).get("status") != "pass"
