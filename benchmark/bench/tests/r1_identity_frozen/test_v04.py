"""Spec v0.4.1: proof of what was served, carry-over decision, literal-free and quoted fixtures (round 4).
Interfaces: support.py (the candidate's: `carry_over` {decision, axes}, `reasons`, overall SMOKE / exit 7, `--arms-dir`)."""
import json
import os
import sys

import pytest

from . import support as S
from bench import r1_identity as R


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return S.full_world(tmp_path_factory.mktemp("v04"))


@pytest.fixture(scope="module")
def base(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("v04recs")
    return S.run_both(world, d)


def cmp(world, recs, out, *extra):
    rc = S.compare(world, recs, out, *extra)
    return rc, (json.loads(out.read_text()) if out.exists() else None)


def carry(v):
    return {m: x["carry_over"]["decision"] for m, x in v["models"].items()}


# ------------------------------------------------------------------------------------------------ carry-over
def test_complete_identical_certifying_run_carries_every_model_over_with_axes(world, base, tmp_path):
    rc, v = cmp(world, base, tmp_path / "v.json")
    assert rc == 0 and v["overall"] == "IDENTICAL" and set(carry(v).values()) == {True}
    for m, x in v["models"].items():
        assert x["carry_over"]["axes"], m
        assert "quoted" not in x["carry_over"]["axes"] and "quoted" not in x.get("axes", [])


def test_smoke_compare_is_smoke_with_its_own_exit_code_and_no_carry_over(world, tmp_path):
    recs = {}
    for arm in S.ARMS:
        out = tmp_path / f"{arm}.json"
        assert S.run_arm(world, arm, out, models=S.TEXT_A, limit=1)[0] == 0
        recs[arm] = [out]
    rc, v = cmp(world, recs, tmp_path / "v.json", "--smoke")
    assert rc == R.EXIT_SMOKE == 7 and v["overall"] == "SMOKE" and not any(carry(v).values())


def test_a_compare_without_the_task_record_carries_nothing_over(world, base, tmp_path):
    rc, v = cmp(world, {"today": base["today"][:1], "r1": base["r1"][:1]}, tmp_path / "v.json")
    assert rc == 6 and v["overall"] == "INCOMPLETE" and not any(carry(v).values())


def test_a_non_certifying_freeze_carries_nothing_over(tmp_path):
    w = S.build_world(tmp_path)
    w["arms_dir"] = tmp_path / "workdir" / "arms"
    assert S.make_arms(w, w["arms_dir"]) == 0
    w["proof"] = tmp_path / "proof.json"
    assert S.prove_arms(w, w["arms_dir"], w["proof"]) == 0
    w["fixtures"] = tmp_path / "fixtures.json"
    assert S.freeze(w, w["fixtures"], relabel=False) == 0            # test factories recorded: non-certifying
    assert json.loads(w["fixtures"].read_text())["non_certifying"] is True
    w["doc"] = S.load(w["fixtures"])
    recs = S.run_both(w, tmp_path)
    rc, v = cmp(w, recs, tmp_path / "v.json")
    assert not any(carry(v).values())


def test_a_different_model_does_not_carry_over_but_an_identical_one_does(world, base, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(flip={(S.TEXT_A, "mbppplus-2")}))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    c = carry(v)
    assert rc == 3 and c[S.TEXT_A] is False and c[S.VISION_B] is True and c[S.SMALL_C] is True and c[S.TASK] is True


def test_an_invalid_run_carries_nothing_over(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_today=S.Knobs(ignore_seed=True), k_r1=S.Knobs(ignore_seed=True))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 5 and v["overall"] == "INVALID" and not any(carry(v).values())


def test_an_unstable_repeat_carries_nothing_over_for_that_model(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(unstable={(S.SMALL_C, "math500-1")}))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 4 and carry(v)[S.SMALL_C] is False


def test_a_cache_hit_in_the_sensitivity_pair_carries_nothing_over(world, tmp_path):
    """Sensitivity must be shown by clean rows: request index 0 of the first model run ... the sensitivity model is the
    second router model; make the first request of THAT model report a cache hit by hitting its math500-1 (index 0 of the
    r1 run of VISION_B alone is not addressable here), so hit every first request via a models-limited run."""
    recs = {}
    for arm, k in (("today", S.Knobs()), ("r1", S.Knobs(cached_at=0))):
        paths = []
        for task, models in ((False, S.VISION_B), (True, None)):
            out = tmp_path / f"{arm}{'-t' if task else ''}.json"
            assert S.run_arm(world, arm, out, knobs=k if not task else S.Knobs(), task=task, models=models)[0] == 0
            paths.append(out)
        recs[arm] = paths
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert not any(carry(v).values())                       # (INCOMPLETE as well: the other models are absent)
    assert v["sensitivity"]["status"] in ("UNCLEAN", "INVALID", "PASS")
    assert v["models"][S.VISION_B]["carry_over"]["decision"] is False


def test_an_uncovered_tool_axis_is_excluded_not_a_difference(world, tmp_path):
    k = S.Knobs(tool_prose=True)
    recs = S.run_both(world, tmp_path, k_today=k, k_r1=S.Knobs(tool_prose=True))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 0 and v["models"][S.TEXT_A]["verdict"] == "IDENTICAL"
    assert "tool" not in v["models"][S.TEXT_A]["carry_over"]["axes"] and v["models"][S.TEXT_A]["carry_over"]["decision"] is True


def test_losing_the_tool_call_on_r1_is_a_difference(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(tool_prose=True))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 3 and v["models"][S.TEXT_A]["verdict"] == "DIFFERENT"


# --------------------------------------------------------------------------------------------------- quoted
def test_quoted_fixture_exists_for_every_model_with_expected_counts_and_is_not_repeated(world):
    for m in world["doc"]["models"]:
        q = S.fx(world["doc"], m["model"], "quoted")
        assert q["max_tokens"] == 512 and not q.get("repeat")
        assert all(a in json.dumps(q["body"]) for a in S.ADDED)             # quotes every added-token spelling
        assert set(q["expected_prompt_tokens"]) == {"today", "r1"}
        assert q["expected_prompt_tokens"]["r1"] == q["expected_prompt_tokens"]["today"] + S.QUOTED_EXTRA
        assert m["fixtures"][-1]["id"] == "quoted"


def test_quoted_prompt_tokens_off_the_expectation_is_different_quoted_encoding(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(quoted_delta=-1))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    m = v["models"][S.TEXT_A]
    assert rc == 3 and m["verdict"] == "DIFFERENT" and "quoted-encoding" in m["reasons"] and m["carry_over"]["decision"] is False


def test_quoted_prompt_tokens_wrong_on_today_is_also_different(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_today=S.Knobs(quoted_delta=3))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert "quoted-encoding" in v["models"][S.SMALL_C]["reasons"]


def test_quoted_reply_difference_is_a_diagnostic_never_a_difference(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(flip={(S.TEXT_A, "quoted")}))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    assert rc == 0 and v["models"][S.TEXT_A]["verdict"] == "IDENTICAL" and v["models"][S.TEXT_A]["carry_over"]["decision"] is True


def test_probe_matches_recertify_requests_real_signature(tmp_path):
    """v0.4.1 brief: `recertify_request(body: dict, model_dir, *, prefix_policy: bool = False) -> dict`. v0.4.2 (Sol 7): the
    arm is a real venv whose mlx_vlm lies under `<arm>/src/mlx-vlm` (a foreign interpreter / module is refused)."""
    import subprocess
    wt = tmp_path / "arm"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(wt / ".venv")], check=True, capture_output=True)
    root = wt / "src" / "mlx-vlm"
    (root / "mlx_vlm").mkdir(parents=True)
    (root / "mlx_vlm" / "__init__.py").write_text("")
    (root / "mlx_vlm" / "recert.py").write_text(
        "def recertify_request(body: dict, model_dir, *, prefix_policy: bool = False) -> dict:\n"
        "    assert isinstance(body, dict) and body['messages'], 'first argument must be the request body'\n"
        "    return {'today_ids': [1, 2, 3], 'new_ids': [1, 2, 3, 4, 5], 'identical': False, 'affected': [], 'rejected': [],\n"
        "            'normalisation_differs': False, 'thinking_literal': False, 'profile': 'p', 'model': str(model_dir)}\n")
    (site,) = (wt / ".venv" / "lib").glob("python*/site-packages")
    (site / "r1id_checker.pth").write_text(str(root) + "\n")
    r = R.recertify_probe("r1", wt, "org/Example-Test-Model", {"messages": [{"role": "user", "content": "x"}]})
    assert (r["today_ids"], r["new_ids"]) == (3, 5)


# ------------------------------------------------------------------------------------------ configuration / served code
def test_a_cross_arm_worker_configuration_difference_is_different_configuration(world, tmp_path):
    recs = S.run_both(world, tmp_path, k_r1=S.Knobs(extra_argv=["--prefill-step-size", "512"]))
    rc, v = cmp(world, recs, tmp_path / "v.json")
    m = v["models"][S.TEXT_A]
    assert rc == 3 and m["verdict"] == "DIFFERENT" and "configuration" in m["reasons"] and m["carry_over"]["decision"] is False


def test_a_process_serving_code_outside_the_arm_aborts(world, tmp_path):
    out = tmp_path / "r.json"
    rc, _ = S.run_arm(world, "r1", out, knobs=S.Knobs(code_outside={"process"}))
    assert rc == 1 and not out.exists()


def test_an_arm_environment_resolving_the_forks_elsewhere_refuses_before_launch(world, tmp_path):
    out = tmp_path / "r.json"
    rc, live = S.run_arm(world, "r1", out, knobs=S.Knobs(code_outside={"arm"}))
    assert rc == 2 and live.launched == 0 and not out.exists()


@pytest.mark.parametrize("task", [False, True])
def test_a_sent_body_that_is_not_the_frozen_one_aborts(world, tmp_path, task):
    out = tmp_path / "r.json"
    rc, _ = S.run_arm(world, "today", out, knobs=S.Knobs(sent_mismatch=True), task=task)
    assert rc == 1 and not out.exists()


# ------------------------------------------------------------------------------------------------ literal-free
def test_bench_items_quoting_special_tokens_are_not_selected(tmp_path):
    w = S.full_world(tmp_path, extra_freeze=("--loader-factory", "bench.tests.r1_identity_frozen.support:literal_loader_factory"))
    clean = {f"math500/{i}" for i in range(9, 12)}
    assert set(w["doc"]["selection"]["math500"]["ids"]) == clean
    for m in w["doc"]["models"]:
        for f in m["fixtures"]:
            if f["id"] != "quoted":
                assert S.spellings_in(f["body"]) == [], (m["model"], f["id"])


def test_long_fixture_drops_source_files_quoting_special_tokens_and_keeps_its_length(tmp_path):
    w = S.full_world(tmp_path, literal_source=True)
    for m in w["doc"]["models"]:
        f = S.fx(w["doc"], m["model"], "long")
        assert S.spellings_in(f["body"]) == [], m["model"]
        target = min(72 * 1024, m["cap"] - 8192)
        assert f["prompt_tokens_frozen"] >= 0.9 * target - 100


def test_every_non_quoted_body_is_literal_free_in_the_ordinary_world(world):
    for m in world["doc"]["models"]:
        for f in m["fixtures"]:
            if f["id"] != "quoted":
                assert S.spellings_in(f["body"]) == [], (m["model"], f["id"])
