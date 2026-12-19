"""R1 served identity, spec v0.4 (panel round 1): one test (or more) per adopted finding, named in its docstring --
served code = proven code (Sol 1, GLM 1, GLM scope), served configuration (Sol 2), the carry-over decision and SMOKE
(Sol 4, GLM 4), bodies and factories (Sol 5), rows decide (Sol 6), field presence (Sol 7), tool coverage (Sol 8), process-2
observations (Sol 9), the empty response (GLM 3), the instrument version (GLM 5). No model, no GPU, no router."""
from __future__ import annotations

import json
import subprocess

import pytest

from bench import r1_identity as R
from bench.s34_carry_over import canon, sha256_bytes
from bench.tests import m86_w4_served_impl_support as S
from bench.tests import test_r1_identity_impl_support as T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("r1v04"))


@pytest.fixture(scope="module")
def base(world, tmp_path_factory):
    """Both arms, every model (router models + the task model), well-behaved fakes."""
    d = tmp_path_factory.mktemp("v04base")
    out = {}
    for arm in ("today", "r1"):
        assert T.run_arm(world, arm, d / f"{arm}.json")[0] == R.EXIT_OK
        assert T.run_arm(world, arm, d / f"{arm}-task.json", task=True)[0] == R.EXIT_OK
        out[arm] = [d / f"{arm}.json", d / f"{arm}-task.json"]
    return out


def cmp(world, today, r1, out, smoke=False):
    rc = R.cmd_compare(T.compare_args(world, today, r1, out, smoke))
    return rc, (json.loads(out.read_text()) if out.exists() else None)


def aborted(path):
    return json.loads(path.with_name(path.name + ".aborted.json").read_text())["abort"]


# ===================================================================================== served code = proven code
def test_sol1_launch_clears_uv_project_and_environment_overrides_after_dotenv(tmp_path, monkeypatch):
    """Sol 1: the router launch selects the arm's own project and clears UV_PROJECT / UV_PROJECT_ENVIRONMENT /
    VIRTUAL_ENV / PYTHONPATH after `.env` is sourced (an inherited override cannot make an arm serve another checkout)."""
    seen = {}

    class P:
        pid = 1

        def __init__(self, argv, **kw):
            seen["argv"], seen["env"] = argv, kw["env"]
    monkeypatch.setattr(subprocess, "Popen", P)
    for k in ("UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"):
        monkeypatch.setenv(k, "/elsewhere")
    live = R.RouterLive.__new__(R.RouterLive)
    live.wt, live.registry, live.log_path, live.extra_env = tmp_path, tmp_path / "main_models.yaml", tmp_path / "l.log", {}
    live.launch()
    script = seen["argv"][-1]
    i_env, i_unset = script.index(". ./.env"), script.index("unset ")
    assert i_unset > i_env
    for k in ("PYTHONPATH", "UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"):
        assert k in script[i_unset:].split(";")[0] and k not in seen["env"]
    assert "exec uv run --project . mlx-serve start" in script


@pytest.mark.parametrize("who", ["router", "worker"])
def test_sol1_a_process_resolving_the_forks_outside_the_arm_aborts(world, tmp_path, who):
    """Sol 1: the running router / worker must import mlx_vlm / mlx_serve from the arm worktree's src/ with the arm's
    environment (sys.prefix = the arm's .venv); otherwise the attempt aborts before any fixture."""
    out = tmp_path / "x.json"
    rc, fake = T.run_arm(world, "today", out, models=T.TEXT, knobs={"code_outside": {who}})
    assert rc == R.EXIT_ABORT and who in aborted(out)
    assert not any(x.startswith("chat:") for x in fake.order)


def test_sol1_an_env_override_in_the_router_aborts(world, tmp_path):
    """Sol 1: a router environment carrying a uv project / environment override aborts (ownership)."""
    out = tmp_path / "x.json"
    env = {"MLX_VLM_CACHE_SESSION_MAX": "1", "UV_PROJECT": "/elsewhere"}
    rc, _ = T.run_arm(world, "today", out, models=T.TEXT, knobs={"router_env": env})
    assert rc == R.EXIT_ABORT and "UV_PROJECT" in aborted(out)


def test_sol1_the_task_server_resolving_the_forks_outside_the_arm_aborts(world, tmp_path):
    """Sol 1: the same for the task server on :8092."""
    out = tmp_path / "t.json"
    rc, tf = T.run_arm(world, "today", out, task=True, knobs={"code_outside": {"task"}})
    assert rc == R.EXIT_ABORT and "task server" in aborted(out) and tf.stops == 1


def test_glm_scope_the_arm_environment_resolving_the_forks_elsewhere_refuses_before_launch(world, tmp_path, capsys):
    """GLM scope request: before any launch, the arm environment's installed mlx_vlm / mlx_serve must resolve under the
    arm worktree's src/ (a stale or foreign venv refuses, rc 2, nothing written)."""
    rc, fake = T.run_arm(world, "today", tmp_path / "x.json", models=T.TEXT, knobs={"code_outside": {"arm"}})
    assert rc == R.EXIT_REFUSED and "launch" not in fake.order and list(tmp_path.iterdir()) == []
    assert "arm environment" in capsys.readouterr().err


def test_glm1_a_submodule_checkout_moved_after_the_proof_refuses(tmp_path):
    """GLM 1: a fork checkout moved after `prove-arms` (superproject HEAD and registry untouched) refuses before launch.
    (Held before v0.4 already: `s34.arm_pins` compares each checkout with its gitlink; v0.4 adds the explicit comparison
    with the proof's gitlinks before launch and at exit.)"""
    world = T.make_world(tmp_path)
    sub = world["arms"]["r1"] / "src" / "mlx-vlm"
    S.sh(["git", "checkout", "-q", "--detach", world["forks"]["mlx-vlm"][0]], sub)
    a = T.run_args(world, "r1", tmp_path / "x.json", models=T.TEXT)
    assert R.cmd_run(a, live_factory=lambda pre: pytest.fail("launched")) == R.EXIT_REFUSED


def test_glm1_preflight_compares_the_pins_with_the_proof(world):
    """GLM 1: `proof_pin_problems` names a gitlink that is not the proof's."""
    proof = json.loads(world["proof"].read_text())
    pins = json.loads(json.dumps(proof["arms"]["r1"]["pins"]))
    assert R.proof_pin_problems(pins, proof["arms"]["r1"], "r1") == []
    pins["submodules"]["src/mlx-vlm"]["checked_out"] = "0" * 40
    assert "src/mlx-vlm" in R.proof_pin_problems(pins, proof["arms"]["r1"], "r1")[0]


# ================================================================================================ configuration
def test_sol2_a_worker_configuration_difference_is_different_with_reason_configuration(world, base, tmp_path):
    """Sol 2: a cross-arm difference in the worker's argv / runtime report (here a changed KV flag on r1) makes the model
    DIFFERENT with reason `configuration`, even though every reply matches."""
    rc, _ = T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={"worker_extra_argv": ["--kv-bits", "8"]})
    assert rc == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and m["verdict"] == "DIFFERENT" and "configuration" in m["reasons"]
    assert any("--kv-bits" in d for d in m["configuration_differences"]) and m["differing"] == []


def test_sol2_the_arm_path_prefix_is_not_a_configuration_difference(world, base, tmp_path):
    """Sol 2: the worker argv's own arm path (interpreter under each arm's .venv) differs by construction; normalised."""
    rc, v = cmp(world, [base["today"][0]], [base["r1"][0]], tmp_path / "v.json")
    assert v["models"][T.TEXT]["configuration_differences"] == [] and v["models"][T.TEXT]["verdict"] == "IDENTICAL"


def test_sol2_the_task_launch_is_the_one_runserver_sh_defines(world):
    """Sol 2: the task server's argv is parsed from the arm's runserver.sh (its variables and the OWUI task id), not
    rebuilt from constants; the test world's runserver.sh mirrors the shipped block."""
    assert R.task_launch_argv(world["arms"]["today"], T.TASK) == T.TASK_ARGV


def test_sol2_a_flag_added_to_runserver_sh_reaches_the_task_launch(tmp_path):
    """Sol 2: adding a KV flag to the shipped task-server block changes the benchmark launch (it is shared)."""
    (tmp_path / "runserver.sh").write_text(T.RUNSERVER.replace("  --quantized-kv-start 0", "  --kv-bits 4 \\\n  --quantized-kv-start 0"))
    argv = R.task_launch_argv(tmp_path, T.TASK)
    assert argv[argv.index("--kv-bits") + 1] == "4"


def test_sol2_the_real_runserver_sh_parses_to_the_task_server_on_8092():
    """Sol 2 (pin): the repository's own runserver.sh yields the task launch this instrument uses."""
    argv = R.task_launch_argv(R.paths.repo_root(), T.TASK)
    assert argv[:4] == ["python", "-u", "-m", "mlx_vlm.server"]
    for flag, val in (("--model", T.TASK), ("--host", "127.0.0.1"), ("--port", "8092"), ("--quantized-kv-start", "0"),
                      ("--embedding-model", T.EMBED)):
        assert R.flag_value(argv, flag) == val


def test_sol2_a_runserver_sh_without_the_8092_listener_refuses(tmp_path):
    """Sol 2: a task block that does not listen on 127.0.0.1:8092 is not the daily driver's task server."""
    (tmp_path / "runserver.sh").write_text(T.RUNSERVER.replace("  --port $TASK_MODEL_PORT \\\n", ""))
    with pytest.raises(R.Refused, match="8092"):
        R.task_launch_argv(tmp_path, T.TASK)


def test_sol2_the_task_server_must_run_the_runserver_argv(world, tmp_path):
    """Sol 2: a task server whose argv lacks a runserver.sh flag (here another embedding model) aborts."""
    rc, _ = T.run_arm(world, "today", tmp_path / "t.json", task=True, knobs={"embedding": "other/embedder"})
    assert rc == R.EXIT_ABORT and "--embedding-model" in aborted(tmp_path / "t.json")


# ============================================================================================= carry-over / smoke
def test_sol4_carry_over_on_a_complete_identical_certifying_run(world, base, tmp_path):
    """Sol 4: carry_over is a separate decision: true only for IDENTICAL, every frozen fixture observed, the sensitivity
    control differing, not a smoke, certifying fixtures, and every model of the proven registry in the records; it names
    the covered axes."""
    rc, v = cmp(world, base["today"], base["r1"], tmp_path / "v.json")
    assert rc == R.EXIT_OK and v["overall"] == "IDENTICAL"
    co = v["models"][T.V]["carry_over"]
    assert co["decision"] is True and co["reasons"] == []
    assert co["axes"] == ["cjudge", "humanevalplus", "long-context", "math500", "mbppplus", "tool", "visionqa"]
    assert v["models"][T.TEXT]["carry_over"]["axes"] == ["cjudge", "humanevalplus", "long-context", "math500", "mbppplus",
                                                          "tool"]


def test_sol4_completeness_is_judged_against_the_proven_registry(world, base, tmp_path):
    """Sol 4: fixtures frozen for one model only and compared alone are INCOMPLETE against the proven registry, and
    carry nothing over, even when everything observed matches."""
    fx = tmp_path / "fx.json"
    assert R.cmd_freeze(T.freeze_args(world, fx, models=T.V), tokenizer_for=T.FakeTokenizer,
                        loader=T.FakeLoader(tmp_path)) == R.EXIT_OK
    T.certifying(fx)
    w = dict(world, fixtures=fx)
    for arm in ("today", "r1"):
        assert T.run_arm(w, arm, tmp_path / f"{arm}.json", models=T.V)[0] == R.EXIT_OK
    rc, v = cmp(w, [tmp_path / "today.json"], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert rc == R.EXIT_INCOMPLETE and v["overall"] == "INCOMPLETE"
    assert v["missing_models"] == [T.TEXT, T.TASK] and v["models"][T.V]["verdict"] == "IDENTICAL"
    assert v["models"][T.V]["carry_over"]["decision"] is False
    assert any("registry" in r for r in v["models"][T.V]["carry_over"]["reasons"])


def test_sol4_glm4_a_smoke_compare_is_overall_smoke_with_its_own_exit_code(world, tmp_path):
    """Sol 4 / GLM 4: a smoke compare writes overall SMOKE (exit 7), never a certification-shaped verdict, and carries
    nothing over."""
    for arm in ("today", "r1"):
        assert T.run_arm(world, arm, tmp_path / f"{arm}.json", models=T.V, limit=1)[0] == R.EXIT_OK
    rc, v = cmp(world, [tmp_path / "today.json"], [tmp_path / "r1.json"], tmp_path / "v.json", smoke=True)
    assert rc == R.EXIT_SMOKE == 7 and v["overall"] == "SMOKE"
    assert v["models"][T.V]["verdict"] == "IDENTICAL" and v["models"][T.V]["carry_over"]["decision"] is False


def test_sol4_an_invalid_run_carries_nothing_over(world, base, tmp_path):
    """Sol 4: an INVALID run (the sensitivity fixture equals math500-1) carries no model over."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", knobs={"ignore_seed": True})[0] == R.EXIT_OK
    rc, v = cmp(world, base["today"], [tmp_path / "r1.json", base["r1"][1]], tmp_path / "v.json")
    assert rc == R.EXIT_INVALID
    assert all(m["carry_over"]["decision"] is False for m in v["models"].values())
    assert v["models"][T.TASK]["verdict"] == "IDENTICAL"        # verdicts are kept (the task records are the base runs)
    assert any("INVALID" in r for r in v["models"][T.TASK]["carry_over"]["reasons"])


# =========================================================================================== bodies / factories
def test_sol5_rows_record_the_sha_of_the_bytes_sent(world, base):
    """Sol 5: each row records the sha256 of the bytes actually sent (json.dumps of the frozen body, as posted)."""
    rec = json.loads(base["today"][0].read_text())
    frozen = {(m["model"], f["id"]): f for m in world["fixtures_doc"]["models"] for f in m["fixtures"]}
    for m in rec["models"]:
        for x in m["processes"]:
            for r in x["rows"]:
                body = frozen[(m["model"], r["fixture"])]["body"]
                assert r["sent_body_sha256"] == sha256_bytes(json.dumps(body).encode())


def test_sol5_a_sent_body_that_is_not_the_frozen_one_aborts(world, tmp_path):
    """Sol 5: the send boundary reports the sha of the bytes it posted; one that is not the frozen body's aborts."""
    out = tmp_path / "x.json"
    rc, _ = T.run_arm(world, "today", out, models=T.TEXT, knobs={"sent_mismatch": True})
    assert rc == R.EXIT_ABORT and "sent" in aborted(out)


def test_sol5_a_freeze_with_a_factory_is_non_certifying_and_carries_nothing_over(world, tmp_path):
    """Sol 5: fixtures built with a loader / tokenizer factory record it and are non-certifying; a compare on them
    keeps its verdicts but carries nothing over."""
    doc = world["fixtures_noncert"]
    assert doc["non_certifying"] is True and doc["factories"] == {"tokenizer": "in-process", "loader": "in-process",
                                                                  "recertify": T.RECERTIFY_FACTORY,     # v0.4.1: + recertify
                                                                  "processor": None}                    # v0.4.2: + processor
    fx = tmp_path / "fx.json"
    fx.write_text(json.dumps(doc))
    w = dict(world, fixtures=fx)
    for arm in ("today", "r1"):
        assert T.run_arm(w, arm, tmp_path / f"{arm}.json")[0] == R.EXIT_OK
        assert T.run_arm(w, arm, tmp_path / f"{arm}-t.json", task=True)[0] == R.EXIT_OK
    rc, v = cmp(w, [tmp_path / "today.json", tmp_path / "today-t.json"], [tmp_path / "r1.json", tmp_path / "r1-t.json"],
                tmp_path / "v.json")
    assert rc == R.EXIT_OK and v["non_certifying"] is True
    assert all(m["carry_over"]["decision"] is False and "non-certifying" in " ".join(m["carry_over"]["reasons"])
               for m in v["models"].values())


def test_sol5_cli_factories_are_recorded(world, tmp_path, monkeypatch):
    """Sol 5: `--loader-factory` / `--tokenizer-factory` names are recorded as given."""
    import sys
    import types
    mod = types.ModuleType("r1id_fake_factories")
    mod.loader, mod.tok = T.FakeLoader(tmp_path), T.FakeTokenizer
    monkeypatch.setitem(sys.modules, "r1id_fake_factories", mod)
    out = tmp_path / "f.json"
    assert R.cmd_freeze(T.freeze_args(world, out, models=T.TEXT, sensitivity_model=T.TEXT,
                                      loader_factory="r1id_fake_factories:loader",
                                      tokenizer_factory="r1id_fake_factories:tok")) == R.EXIT_OK
    doc = json.loads(out.read_text())
    assert doc["factories"] == {"tokenizer": "r1id_fake_factories:tok", "loader": "r1id_fake_factories:loader",
                                "recertify": T.RECERTIFY_FACTORY, "processor": None}   # v0.4.1: + recertify; v0.4.2: + processor
    assert doc["non_certifying"] is True


# ================================================================================================= rows decide
def test_sol6_preconditions_are_derived_from_the_row_not_its_stored_list(world, base, tmp_path):
    """Sol 6: a row reporting cached_tokens 64 with an emptied `preconditions` list is still a failed precondition."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={"cached_at": 7})[0] == R.EXIT_OK
    rec = json.loads((tmp_path / "r1.json").read_text())
    for x in rec["models"][0]["processes"]:
        for r in x["rows"]:
            r["preconditions"] = []
    T.dump(tmp_path / "r1.json", rec)
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert rc == R.EXIT_INCONCLUSIVE and v["models"][T.TEXT]["verdict"] == "INCONCLUSIVE"
    assert any("cached_tokens 64" in p for p in v["models"][T.TEXT]["preconditions"])


def test_sol6_a_cache_hit_repeat_does_not_show_determinism(world, base, tmp_path):
    """Sol 6: repeats used to establish determinism must be clean rows: with a cache hit on a repeated fixture (request
    0 = math500-1, process 1) an unrepeated difference (mbppplus-2) is not attributed."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"cached_at": 0, "flip": {(T.TEXT, "mbppplus-2")}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_INCONCLUSIVE and m["verdict"] == "INCONCLUSIVE"
    assert [(d["fixture"], d["attributed"]) for d in m["differing"]] == [("mbppplus-2", False)]
    assert m["unclean_repeats"] == ["math500-1"]


def test_sol6_the_sensitivity_pair_must_be_clean_rows(world, base, tmp_path):
    """Sol 6: a cache hit on the sensitivity fixture (V's last process-1 request, index 17) leaves the control unshown."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.V, knobs={"cached_at": 17})[0] == R.EXIT_OK
    rec = json.loads((tmp_path / "r1.json").read_text())
    assert rec["models"][0]["processes"][0]["rows"][17]["fixture"] == "sensitivity"
    rc, v = cmp(world, base["today"], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert v["sensitivity"]["arms"]["r1"] == "UNCLEAN" and v["sensitivity"]["status"] == "UNCLEAN"
    assert all(m["carry_over"]["decision"] is False for m in v["models"].values())


def test_sol6_the_prompt_token_rule_stays_ahead_of_the_cache_veto(world, base, tmp_path):
    """Sol 6 as adopted: a fixture with a cache hit AND a prompt-token difference is an input change (attributed)."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"cached_at": 1, "prompt_shift": {(T.TEXT, "math500-2"): 1}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert rc == R.EXIT_DIFFERENT and v["models"][T.TEXT]["input_changes"] == ["math500-2"]


# ============================================================================================== field presence
def test_sol7_null_and_empty_content_hash_differently():
    """Sol 7: the shared parser keeps field presence and JSON value: content null != "" != absent, tool_calls
    absent != [] (the hashes and the offset evidence come from that representation)."""
    def doc(msg):
        return {"choices": [{"message": {"reasoning": "r", **msg}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
    a, b, c = (R.parse_completion(doc(m), "x", 0.1) for m in ({"content": None}, {"content": ""}, {}))
    assert len({R.identity(x)["content_sha256"] for x in (a, b, c)}) == 3
    d, e = (R.parse_completion(doc(m), "x", 0.1) for m in ({"content": "a"}, {"content": "a", "tool_calls": []}))
    assert R.identity(d)["tool_calls_sha256"] != R.identity(e)["tool_calls_sha256"]
    assert R.raw_fields(a)["content"] == {"present": True, "key": "content", "value": None}


def test_sol7_server_call_ids_are_not_part_of_the_identity():
    """Sol 7 (kept from v0.3): the tool-call digest covers the call without the server-generated id."""
    def doc(cid):
        return {"choices": [{"message": {"tool_calls": [{"id": cid, "type": "function",
                                                         "function": {"name": "get_weather", "arguments": "{}"}}]},
                             "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
    assert R.identity(R.parse_completion(doc("a"), "x", 0)) == R.identity(R.parse_completion(doc("b"), "x", 0))


def test_sol7_a_null_content_on_r1_is_a_difference(world, base, tmp_path):
    """Sol 7 end to end: today's tool reply carries content "" and r1's content null (the same call otherwise) -- a
    collapsing parser would call them identical."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"null_content": {(T.TEXT, "tool")}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    (d,) = v["models"][T.TEXT]["differing"]
    assert rc == R.EXIT_DIFFERENT and d["fixture"] == "tool" and set(d["fields"]) == {"content_sha256"}
    assert d["first_differing_offset"]["content"] is not None


def test_sol7_the_router_chat_uses_the_shared_parser(monkeypatch):
    """Sol 7: the router path parses the raw reply with the same parser (no `or ""` collapse) and reports the sent sha."""
    reply = {"choices": [{"message": {"reasoning": "r", "content": None}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
    sent = {}

    class Resp:
        def read(self):
            return json.dumps(reply).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        sent["data"] = req.data
        return Resp()
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    live = R.RouterLive.__new__(R.RouterLive)
    res = live.chat("m/f/p1", {"x-session-id": "s"}, {"model": "m", "seed": 1}, 5)
    assert R.raw_fields(res)["content"]["value"] is None
    assert live.last_sent_sha256 == sha256_bytes(sent["data"]) == sha256_bytes(json.dumps({"model": "m", "seed": 1}).encode())


# ================================================================================================ tool coverage
def test_sol8_a_prose_answer_on_today_leaves_the_tool_axis_uncovered(world, base, tmp_path):
    """Sol 8: when today's tool fixture is not a call to get_weather, the model's tool axis is listed uncovered (not a
    difference); carry-over then excludes the tool axis."""
    for arm in ("today", "r1"):
        assert T.run_arm(world, arm, tmp_path / f"{arm}.json", models=T.TEXT, knobs={"tool_prose": True})[0] == R.EXIT_OK
    rc, v = cmp(world, [tmp_path / "today.json", base["today"][1]] + [], [tmp_path / "r1.json", base["r1"][1]],
                tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert m["verdict"] == "IDENTICAL" and m["tool_axis"] == {"status": "uncovered", "intended": "get_weather",
                                                              "observed": None, "required": ["city"],   # v0.4.2 (Sol 6)
                                                              "why": ["no tool call"]}
    assert m["carry_over"]["decision"] is False or "tool" not in m["carry_over"]["axes"]
    assert v["models"][T.TASK]["tool_axis"]["status"] == "covered"


def test_sol8_losing_the_tool_call_on_r1_is_a_difference(world, base, tmp_path):
    """Sol 8: the requirement binds today only; r1 answering in prose where today called the tool is a difference."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={"tool_prose": True})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and [d["fixture"] for d in m["differing"]] == ["tool"]
    assert m["tool_axis"]["status"] == "covered"


# ============================================================================================ process 2 compared
def test_sol9_a_prompt_token_change_seen_only_in_process_2_is_an_input_change(world, base, tmp_path):
    """Sol 9: every matched observation is compared across arms; r1's process-2 long fixture with one prompt token
    fewer is an input change (DIFFERENT), and the difference names its process."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"p2_prompt_shift": {(T.TEXT, "long"): -1}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and m["input_changes"] == ["long"]
    (d,) = m["differing"]
    assert d["fixture"] == "long" and d["processes"] == [2] and d["attributed"] is True
    assert set(d["by_process"]["2"]["fields"]) == {"prompt_tokens"}


# =============================================================================================== empty response
def test_glm3_a_response_with_no_reasoning_content_or_tool_call_aborts(world, tmp_path):
    """GLM 3: an answer with nothing in reasoning, content and tool_calls (completion_tokens > 0, finish stop) aborts."""
    out = tmp_path / "x.json"
    rc, _ = T.run_arm(world, "today", out, models=T.TEXT, knobs={"empty_at": 3})
    assert rc == R.EXIT_ABORT and "no reasoning, no content and no tool call" in aborted(out)


# =========================================================================================== instrument version
def test_glm5_records_made_by_different_instrument_versions_are_refused(world, base, tmp_path):
    """GLM 5: compare refuses records whose instrument_sha256 differ."""
    rec = json.loads(base["r1"][0].read_text())
    rec["instrument_sha256"] = "0" * 64
    T.dump(tmp_path / "r1.json", rec)
    raw = base["r1"][0].with_name(base["r1"][0].name + ".raw.json")
    (tmp_path / "r1.json.raw.json").write_text(raw.read_text())
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert rc == R.EXIT_REFUSED and v is None


def test_record_tool_calls_bound_to_their_digest(world, base, tmp_path):
    """Sol 6 / Sol 8 support: the row's stored tool-call representation must hash to its identity digest (rows decide
    tool coverage, so a tampered row refuses)."""
    rec = json.loads(base["today"][0].read_text())
    row = {r["fixture"]: r for r in rec["models"][0]["processes"][0]["rows"]}["tool"]
    row["tool_calls"]["value"] = []
    T.dump(tmp_path / "t.json", rec)
    (tmp_path / "t.json.raw.json").write_text(base["today"][0].with_name("today.json.raw.json").read_text())
    rc, _ = cmp(world, [tmp_path / "t.json"], [base["r1"][0]], tmp_path / "v.json")
    assert rc == R.EXIT_REFUSED
    assert sha256_bytes(canon({"present": False})) != row["identity"]["tool_calls_sha256"]
