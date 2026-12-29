"""Checker's tests for the M87 stage 3 measuring tools (candidate-1). Behaviour only, no model, no port, no GPU.

Run from the copy:  .venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 ../C-served/tests/test_m87s3_check_served.py

Class of each test (also in check-report.md):  [DEFECT] reproduces a defect, [INVARIANT] preserves an invariant,
[NEW] new specified behaviour the candidate's own tests leave unasserted.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path.cwd() / "benchmark"))

from bench import m87_s2_served as S2  # noqa: E402
from bench import m87_s3_speed as M  # noqa: E402
from bench import r1_identity as R  # noqa: E402
from bench.tests import test_m87_s3_speed as T  # noqa: E402
from bench.tests import test_r1_identity_apc_candidate as TA  # noqa: E402
# fixtures of the candidate's own test modules (autouse ones included), reused as they are
from bench.tests.test_m87_s3_speed import blocks, inputs, small  # noqa: E402,F401
from bench.tests.test_r1_identity_apc_candidate import quick, world  # noqa: E402,F401

REPO = Path.cwd()
ORIG_FACTORY = T.factory


# ======================================================================================== stream timing (part B)
class Resp:
    """A streamed HTTP response whose clock advances by one second per line read."""

    def __init__(self, events, clock):
        self.events, self.clock, self.closed = events, clock, False

    def __iter__(self):
        for ev in self.events:
            self.clock[0] += 1.0
            yield (ev if isinstance(ev, str) else "data: " + json.dumps(ev)).encode() + b"\n"

    def close(self):
        self.closed = True


def sse(delta=None, finish=None, usage=None, rid="chatcmpl-x"):
    ch = {"id": rid, "choices": ([{"delta": delta or {}, "finish_reason": finish}] if usage is None else [])}
    if usage is not None:
        ch["usage"] = usage
    return ch


USAGE = {"prompt_tokens": 10, "completion_tokens": 3, "prompt_tokens_details": {"cached_tokens": 0}}


def timed(monkeypatch, events_for, body=None):
    clock = [0.0]
    seen = {}

    def post_raw(path, b, headers, timeout):
        seen["body"] = b
        return Resp(events_for(b), clock)
    monkeypatch.setattr(M.s34, "post_raw", post_raw)
    out = M.stream_timed("rid", {}, body or {"messages": []}, 5, clock=lambda: clock[0])
    return out, seen["body"]


def test_defect_the_timed_stream_asks_for_the_usage_chunk(monkeypatch):
    """[DEFECT] The worker emits `usage` (prompt / cached / completion tokens, timings) only when the request carries
    stream_options.include_usage (mlx_vlm/server/openai.py:3207, 3492). The frozen bodies carry none."""
    def worker(b):
        ev = [sse({"role": "assistant"}), sse({"content": "a"}), sse({"content": "b"}), sse({}, "length")]
        if (b.get("stream_options") or {}).get("include_usage"):
            ev.append(sse(usage=USAGE))
        return ev + ["data: [DONE]"]
    out, sent = timed(monkeypatch, worker)
    assert out["completion_tokens"] == 3 and sent["stream_options"] == {"include_usage": True}


def test_defect_every_frozen_body_asks_for_usage(inputs):
    """[DEFECT] same defect, seen from the frozen inputs: a body without stream_options cannot give the usage the rows need."""
    doc, _ = M.load_inputs(inputs)
    assert all((M.body(doc, r).get("stream_options") or {}).get("include_usage") is True for r in M.all_requests(doc))


@pytest.mark.parametrize("first,expect_ttft", [
    ([sse({"role": "assistant"}), sse({"content": ""}), sse({"reasoning_content": "t"})], 3.0),
    ([sse({"role": "assistant"}), sse({"reasoning": "t"})], 2.0),
    ([sse({"role": "assistant"}), sse({"content": None}), sse({"tool_calls": [{"index": 0}]})], 3.0),
], ids=["empty-then-reasoning_content", "reasoning-alias", "tool-call-first"])
def test_invariant_first_generated_token_is_the_first_event_with_text(monkeypatch, first, expect_ttft):
    """[INVARIANT] a role-only / empty first chunk is not a generated token; the finish and usage chunks end no decode."""
    n = len(first)
    ev = first + [sse({"content": "z"}), sse({}, "length"), sse(usage=USAGE), "data: [DONE]"]
    out, _ = timed(monkeypatch, lambda b: ev)
    assert out["ttft_s"] == expect_ttft and out["decode_s"] == 1.0          # the last text chunk is one line after the first
    assert out["wall_s"] == float(n + 4)                                    # lines read: the events, finish, usage, [DONE]


def test_new_a_stream_without_done_or_cut_short_aborts_the_run(monkeypatch):
    """[NEW] a stream that ends without [DONE] (cut connection) is a transport fault, never a short row."""
    ev = [sse({"content": "a"}), sse(usage=USAGE)]
    with pytest.raises(M.Transport):
        timed(monkeypatch, lambda b: ev)
    with pytest.raises(M.Transport):
        timed(monkeypatch, lambda b: [sse({"content": "a"}), {"error": {"message": "boom"}}])


# ===================================================================================================== the rule
def test_defect_an_interval_that_touches_five_percent_is_not_a_pass():
    """[DEFECT] spec part B: an interval that *includes* 5 % gets five more runs. Upper bound exactly 1.05 includes it."""
    assert M.rule([1.05] * 5)[0] != "PASS"


def test_defect_rounding_the_bound_must_not_turn_a_slower_interval_into_a_pass():
    """[DEFECT] the interval is rounded to 4 places before the comparison: 1.05004 > 1.05 is read as 1.05 (PASS)."""
    verdict, ci = M.rule([1.05004] * 5)
    assert verdict != "PASS", ci


def test_new_the_rule_hands_over_to_the_operator_after_ten_blocks(tmp_path, blocks):
    """[NEW] still including 5 % after ten blocks: TO OPERATOR, exit 4 (the candidate asserts MORE RUNS at six only)."""
    rc, v = T.report(tmp_path, blocks(10, lambda b: (1.0, 1.1)[b % 2]), "ten")
    assert rc == 4 and v["speed"]["verdict"] == "TO OPERATOR"


def test_new_one_slower_cell_makes_the_whole_part_slower(tmp_path, blocks):
    """[NEW] a single cell that is SLOWER is enough (rc 3), the others PASS."""
    recs = blocks(5)
    for r in recs:
        if r["arm"] == "apc":
            for x in r["rows"]:
                if x["cell"] == "warm":
                    x["ttft_s"] *= 1.3
    rc, v = T.report(tmp_path, recs, "one")
    assert rc == 3 and v["speed"]["cells"]["warm.prefill"]["verdict"] == "SLOWER" \
        and v["speed"]["cells"]["cold16k.prefill"]["verdict"] == "PASS"


def test_defect_a_row_without_any_power_sample_is_not_evidence_of_140_w(tmp_path, blocks):
    """[DEFECT] a request shorter than the power period (30 s) gets no power sample; `box_problems` reads an empty list as fine."""
    recs = blocks(6)
    for r in recs:
        if r["block"] == 5:
            for x in r["rows"]:
                x["box"]["power_w"] = []
    rc, v = T.report(tmp_path, recs, "nopower")
    assert 5 in [int(k) for k in v["speed"]["excluded_blocks"]]


# ===================================================================================== cells that must not count
def test_new_a_history_write_that_is_not_cold_voids_the_warm_row(tmp_path, inputs, monkeypatch):
    """[NEW] the untimed history write of the warm cell must itself be cold, else the warm turn is no row."""
    rc, out, _ = T.run(tmp_path, inputs, monkeypatch, "speed", "apc", cached={"speed/warm_history": 5})
    rec = T.load(out)
    assert rc == 0 and "warm" not in [x["cell"] for x in rec["rows"]]
    assert any(x["cell"] == "warm" and any("history write" in r for r in x["reasons"]) for x in rec["rejected"])


@pytest.mark.parametrize("gpu", [None, 6])
def test_new_an_unreadable_or_busy_gpu_refuses_the_leg(tmp_path, inputs, monkeypatch, gpu):
    """[NEW] GPU busy 6 % (> 5) or unreadable: refused before the first request, exit 2."""
    rc, out, w = T.run(tmp_path, inputs, monkeypatch, "speed", "apc", gpu=gpu)
    assert rc == 2 and w.sent == []


# ================================================================================ part C 1: hot against parked
def test_invariant_the_route_line_decides_hot_or_parked(tmp_path, inputs, monkeypatch):
    """[INVARIANT] replaces `test_defect_a_chat_in_a_hot_slot_counts_as_hot` (my F2 rule, ruled wrong by the designer: the
    row before C/t2 in capacity-hot2.json ends with hot_count 1, so C was parked). Settled rule: route `live` = hot,
    `apc` = parked. A row intended hot that the worker expanded (route `apc`, a restore window, no compact) is parked,
    stays in the table under its real way and is marked; it is never counted as intended."""
    rc, out, _ = T.run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=2, park=("switch/S255/t2",))
    rec = T.load(out)
    x = next(r for r in rec["rows"] + rec["rejected"] if r["rid"] == "switch/S255/t2")
    assert rc == 0 and x["way"]["got"] == "parked" and x["way"]["as_intended"] is False
    assert "intended hot" in x["way"]["marks"][0]
    rows = {r["rid"]: r for r in rec["rows"]}
    assert rows["switch/S32/t3"]["way"]["got"] == "parked" and rows["switch/S32/t3"]["way"]["as_intended"]

# =========================================================================================== D 1: the cuts
def interval_cut_world(world, tmp_path, cut):
    k = TA.ApcKnobs(extra_cut={"long-128k": cut})
    recs = TA.both(world, tmp_path, k)
    return TA.verdict(world, tmp_path, recs)["apc_axes"]


def test_defect_a_capture_at_a_chunk_stop_is_no_other_cut(world, tmp_path):
    """[DEFECT] The pool captures an interval point (multiples of 8192, `checkpoint_lengths`) "at the last stop the prefill
    makes at or before its place" and adds no cut (dispatch.py comment); the real stage 1 log of a 254,958-token prompt
    holds `store=1 boundary=253952` beside `boundary=254957`. `extra_cuts` reads that as another partition, so the long
    context axis can never carry over."""
    ax = interval_cut_world(world, tmp_path, 122880)          # 15 * 8192, a multiple of the 2048 chunk
    assert ax["long context"]["cuts_equal"] is True and ax["long context"]["carries"] is True, ax["long context"]


def test_invariant_a_cut_off_every_chunk_stop_still_fails_the_axis(world, tmp_path):
    """[INVARIANT] a cut that is neither the anchor, the prompt end nor on the chunk grid is another partition."""
    ax = interval_cut_world(world, tmp_path, 122883)
    assert ax["long context"]["cuts_equal"] is False and ax["long context"]["carries"] is False


# ============================================================================ D 2: the five models on the real registry
@pytest.mark.parametrize("model", list(S2.MODELS))
def test_defect_every_model_has_a_deployed_sampling_the_instrument_can_freeze(model):
    """[DEFECT] `deployed_sampling` demands all five sampling keys. The registry's `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit`
    entry has temperature, top_p, presence_penalty only (no top_k / min_p, by its own comment), so freeze refuses it and part
    D 2 cannot start for that model."""
    got = S2.deployed_sampling(REPO / "main_models.yaml", model)
    assert set(got) >= {"temperature", "top_p"}


def test_invariant_the_stage_2_models_freeze_unchanged_on_the_fake_renderer():
    """[INVARIANT] the case table of a vision model is the stage 2 table: 47 requests with the media kinds."""
    rq = S2.build_cases((0, 0))
    assert len(rq) == 47 and {k for k in S2.MEDIA_KINDS} <= {r["kind"] for r in rq}
    assert [r["rid"] for r in S2.build_cases((0, 0), True)] == [r["rid"] for r in rq if r["kind"] not in S2.MEDIA_KINDS]


# ================================================================================================ round 3 additions
def test_defect_the_text_only_model_freezes_with_its_real_tokenizer():
    """[DEFECT] part D 2: `freeze` of NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit must write a schedule. After the sampling fix it
    stops later: `size_crossing` settles on 49,377 / 8,000 words = 57,343 / 66,611 tokens; turn 2 needs >= 67,584, and the
    widening of w2 only fires when n2 - n1 < 9,216 (here 9,268), so eight rounds give the same pair and it refuses."""
    import os
    import tempfile
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    model = "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit"
    try:
        _, entry = S2.registry_model(REPO / "main_models.yaml", model)
        S2.s34.load_tokenizer(entry["hf_path"])
    except Exception as e:                                       # noqa: BLE001 — no cached tokenizer: nothing to check
        pytest.skip(f"tokenizer not in the local cache: {type(e).__name__}")
    out = Path(tempfile.mkdtemp(prefix="ck-nemo-")) / "s.json"
    rc = S2.cmd_freeze(SimpleNamespace(model=model, out=str(out), registry=None, tokenizer_factory=None))
    assert rc == 0 and out.exists()


def test_invariant_the_recorder_has_every_method_of_the_forks_profiler():
    """[INVARIANT] read from the fork's source (no import): a profiler method the recorder lacks would break the chunk loop."""
    import ast
    from bench import r1_prefill_cuts as RC
    src = REPO.parent / "impl" / "mlx_vlm" / "prefill_profile.py"
    if not src.is_file():
        pytest.skip("fork source not beside the copy")
    tree = ast.parse(src.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PrefillProfiler")
    names = [f.name for f in cls.body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")]
    assert names and [n for n in names if not hasattr(RC.CutRecorder, n)] == []


def test_invariant_the_hook_arms_in_the_real_workers_command_line():
    """[INVARIANT] the committed capacity record's worker argv (python <venv>/bin/mlx_vlm.server --model ...) is the worker;
    `python -c` and another script are not."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ck_hook", REPO / "benchmark" / "bench" / "r1_cuts_hook" / "sitecustomize.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    d = json.loads((REPO / "benchmark/results/m87/s2/s45/final/capacity-hot2.json").read_text())
    argv = d["worker"]["argv"]
    assert hook._is_worker(argv) and not hook._is_worker([argv[0], "-c", "print(1)"]) \
        and not hook._is_worker([argv[0], "/x/other.py", "--model", "m"]) and hook._is_worker([argv[0], "-m", "mlx_vlm.server"])
