"""`bench.m87_s2_served` on all five served chat models (M87 stage 3, part D 2 of `docs/specs/s46-m87-s3-certify.md`).

A text-only schedule for `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit`, the other models' schedules byte-identical to
stage 2's, compare's counts and the listed answers' own checks, and the witness's "how written". Fakes only (the stage-2
test world): no weights, no ports.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import m87_s2_served as M
from bench import s34_carry_over as s34
from bench.tests import test_m87_s2_served as T

NEMO = "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit"
# the fake-render schedules of the two stage-2 models, computed with the stage-2 code (HEAD) before this change
STAGE2_SHA = {"Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed":
              ("002556db2e9fe9f69478bd14620c6671fbc49df3f10bbc547affdf9640b7cf49",
               "70cc826161ced18e7ce35ff6df33a2d1b30e8fe431ecb269cdb10535b5698498"),
              "Ornith-1.0-35B-mlx-uniform-4bit":
              ("848b819b2851b42f724d4f5b8c36005bad5603d4a747ee03c15445dbcf11933a",
               "94040e22fc51b47a2f8df5679067a32b8bc48b58e89b2a291bf3f65366a411b4")}


def freeze(tmp: Path, model: str) -> Path:
    out = tmp / f"{model}.json"
    assert M.cmd_freeze(SimpleNamespace(model=model, out=str(out), registry=None), render=T.fake_render,
                        sampling=T.SAMPLING) == 0
    return out


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def nemo(tmp_path_factory):
    p = freeze(tmp_path_factory.mktemp("nemo"), NEMO)
    doc, s = M.load_schedule(p)
    return p, doc, s


def run_arm(tmp, sched, arm, model, monkeypatch, fault=None):
    path, doc, _ = sched
    monkeypatch.setattr(s34, "arm_pins", lambda wt: T.pins(*T.PIN[arm]))
    apc = {"apc_max_hot": 2, "apc_memory_limit_gb": 45} if arm in M.APC_ARMS else None
    wt = T.worktree(tmp / arm, model, apc)
    out = tmp / arm / "rec.json"
    rc = M.cmd_run(T.run_args(path, arm, wt, out, model=model), live_factory=T.factory(T.World(doc, arm, fault)))
    return rc, out


@pytest.fixture(scope="module")
def nemo_recs(nemo, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("nemo_arms")
    recs = {}
    for arm in ("legacy", "apc", "apc-cold"):          # no `old`: its control does not apply to a text-only model
        rc, out = run_arm(tmp, nemo, arm, NEMO, mp)
        assert rc == 0, out
        recs[arm] = json.loads(out.read_text())
    mp.undo()
    return recs


# ------------------------------------------------------------------------------------------------------------ freeze
@pytest.mark.parametrize("model", list(STAGE2_SHA))
def test_the_stage2_models_schedules_are_unchanged(tmp_path, model):
    p = freeze(tmp_path, model)
    assert (sha(p), sha(f"{p}.table.md")) == STAGE2_SHA[model]


def test_five_models_and_one_text_only_schedule(nemo, tmp_path):
    assert len(M.MODELS) == 5 and M.TEXT_ONLY_MODELS == (NEMO,)
    _, doc, _ = nemo
    kinds = {r["kind"] for r in doc["requests"]}
    assert not kinds & set(M.MEDIA_KINDS) and kinds == set(M.CASE_KINDS) - set(M.MEDIA_KINDS)
    assert doc["media"] == {} and doc["not_applicable"]["kinds"] == list(M.MEDIA_KINDS)
    assert any("old" in c for c in doc["not_applicable"]["controls"])
    for model in ("Qwen3.8-27B-mlx-uniform-4bit", "Qwen3.6-27B-Opus-Distill-OptiQ-4bit"):     # the full schedule
        d, _ = M.load_schedule(freeze(tmp_path, model))
        assert {r["kind"] for r in d["requests"]} == set(M.CASE_KINDS) and "not_applicable" not in d


@pytest.mark.parametrize("model,caps", [(NEMO, "[tools, vision, thinking]"),
                                        ("Qwen3.8-27B-mlx-uniform-4bit", "[tools, thinking]")])
def test_freeze_refuses_when_the_registry_disagrees_on_vision(tmp_path, model, caps, capsys):
    reg = tmp_path / "main_models.yaml"
    reg.write_text(f"models:\n  - name: {model}\n    hf_path: caslca/{model}\n    presentation:\n"
                   f"      capabilities: {caps}\n")
    rc = M.cmd_freeze(SimpleNamespace(model=model, out=str(tmp_path / "s.json"), registry=str(reg)))
    assert rc == M.EXIT_REFUSED and "must agree" in capsys.readouterr().err


# ----------------------------------------------------------------------------------------------------------- compare
def test_text_only_compare_passes_and_names_what_does_not_apply(nemo, nemo_recs):
    v = M.compare(nemo_recs, nemo[1], nemo[2])
    assert v["verdict"] == "PASS", (v["fails"][:3], v["voids"][:3])
    assert v["not_applicable"]["kinds"] == list(M.MEDIA_KINDS)
    c = v["counts"]
    assert sum(c.values()) == len(nemo[1]["requests"]) and c["compared_warm"] > 0 and c["compared_cold_only"] > 0
    assert c["listed"] >= 1 and c["differs"] == 0                  # the cancelled turn is listed


def test_without_the_written_down_exemption_the_missing_media_kinds_are_void(nemo, nemo_recs):
    doc = {k: v for k, v in nemo[1].items() if k != "not_applicable"}
    v = M.compare(nemo_recs, doc, nemo[2])
    assert v["verdict"] == "VOID" and any("image_think" in s for s in v["voids"])


def listed(recs, rid):
    """Make `rid` a listed request: the apc arm's input differs from legacy's (its start is then not compared)."""
    out = copy.deepcopy(recs)
    for x in out["apc"]["rows"]:
        if x["rid"] == rid:
            x["input_sha256"] = "1" * 64
    return out


@pytest.mark.parametrize("rid,change,needle", [
    ("same_id/Q/t2", {"content": "I do not know."}, "lacks its own planted code"),
    ("tool/T/t1", {"tool_calls": [{"id": "c", "type": "function",
                                    "function": {"name": "get_weather", "arguments": "{\"city\": \"Rome\"}"}}]},
     "no get_weather call"),
])
def test_a_listed_answer_must_still_pass_its_own_check(nemo, nemo_recs, rid, change, needle):
    recs = listed(nemo_recs, rid)
    v = M.compare(recs, nemo[1], nemo[2])
    line = next(ln for ln in v["table"] if ln["rid"] == rid)
    assert line["class"] == "listed" and not v["fails"]      # (listing the tool turn may leave its kind unpaired: VOID)
    for x in recs["apc"]["rows"]:
        if x["rid"] == rid:
            x["reply"].update(change)
    v = M.compare(recs, nemo[1], nemo[2])
    assert v["verdict"] == "FAIL" and any(needle in s for s in v["fails"]), v["fails"]


def test_the_picture_check_holds_for_a_listed_answer(tmp_path, monkeypatch):
    """On a vision model: a listed picture answer that names a wrong colour still fails."""
    sched = T.freeze(tmp_path)
    s = (sched, *M.load_schedule(sched))
    recs = {}
    for arm in M.ARMS:
        rc, out = run_arm(tmp_path, s, arm, M.MODELS[1], monkeypatch)
        assert rc == 0
        recs[arm] = json.loads(out.read_text())
    recs = listed(recs, "image_think/I/t2")
    for x in recs["apc"]["rows"]:
        if x["rid"] == "image_think/I/t2":
            x["reply"]["content"] = "a blue square"
    v = M.compare(recs, s[1], s[2])
    assert next(ln for ln in v["table"] if ln["rid"] == "image_think/I/t2")["class"] == "listed"
    assert v["verdict"] == "FAIL" and any("names ['blue'] instead" in f for f in v["fails"])


# ----------------------------------------------------------------------------------------------------------- witness
def witness_pair(below: dict):
    """A witnessed apc record and its twin, one restore per request, its reused rows written as `below` says."""
    sdoc = {"model": NEMO, "requests": [{"rid": rid, "cancel": False} for rid in below]}
    rows, twin = [], []
    for i, (rid, how) in enumerate(below.items()):
        check = {"route": "apc", "boundary": 100 + i, "retained_before": 100 + i, "kinds": ["kv"], "equal": True,
                 "rows_below_written_by": how, "rows_after_written_by": [], "witness_s": 0.1, "ways": [],
                 "positives": {}}
        rows.append({"rid": rid, "case": rid.split("/")[0], "cached_tokens": 100 + i, "identity": {"x": i},
                     "witness": [{"event": "select", "boundary": 100 + i, "check": check}]})
        twin.append({"rid": rid, "cached_tokens": 100 + i, "identity": {"x": i}})
    return [({"args": {"apc_max_hot": 1}, "rows": rows}, {"rows": twin})], sdoc


def test_witness_verdict_counts_how_the_reused_rows_were_written_and_names_generated_ones():
    pairs, sdoc = witness_pair({"alt/A/t2": ["prefill"], "alt/A/t3": ["prefill", "replay"],
                                "tool/T/t2": ["prefill", "decode"]})
    v = M.witness_verdict(pairs, sdoc, "s")
    assert v["rows_below_written_by"] == {"prefill": 3, "replay": 1, "decode": 1}
    assert v["reused_generated_rows"] == ["max_hot 1 tool/T/t2 at 102 (apc)"]
    assert v["table"][2]["restores"][0]["rows_below_written_by"] == ["prefill", "decode"]
    pairs, sdoc = witness_pair({"alt/A/t2": ["prefill"]})
    assert M.witness_verdict(pairs, sdoc, "s")["reused_generated_rows"] == []


# ------------------------------------------------------------------------------------------- fix round (round 2 of 3)
def test_the_schedule_samples_with_the_keys_the_registry_deploys_and_names_the_others(tmp_path):
    """Sol 10 / F4: on the real registry `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` deploys no top_k / min_p; its
    schedule leaves them out of every body and names them (a model that deploys all five: test above, sha unchanged)."""
    reg = Path(__file__).resolve().parents[3] / "main_models.yaml"
    got = M.deployed_sampling(reg, NEMO)
    assert set(got) == {"temperature", "top_p", "presence_penalty"}
    out = tmp_path / "n.json"
    assert M.cmd_freeze(SimpleNamespace(model=NEMO, out=str(out), registry=None), render=T.fake_render,
                        sampling=got) == 0
    doc, _ = M.load_schedule(out)
    assert doc["not_deployed_sampling"] == ["top_k", "min_p"] and doc["sampling"] == got
    assert all(not {"top_k", "min_p"} & set(r["body"]) and r["body"]["temperature"] == got["temperature"]
               for r in doc["requests"])
    bad = tmp_path / "bad.yaml"                                    # known case: no temperature deployed
    bad.write_text(f"models:\n  - name: {NEMO}\n    hf_path: caslca/{NEMO}\n    generation_defaults:\n      top_p: 0.9\n")
    with pytest.raises(s34.Refused, match="temperature"):
        M.deployed_sampling(bad, NEMO)


def all_ways_pair(sdoc_extra: dict, ways: list):
    pairs, sdoc = witness_pair({"alt/A/t2": ["prefill"]})
    c = pairs[0][0]["rows"][0]["witness"][0]["check"]
    c["ways"], c["positives"] = ways, {k: True for k in M.WITNESS_POSITIVES}
    return pairs, {**sdoc, **sdoc_extra}


def test_the_witness_requires_the_ways_that_apply_to_the_frozen_schedule(nemo):
    """Sol 11: a text-only schedule cannot restore after a medium; its frozen schedule says so and the verdict exempts
    exactly that way, by name. The vision schedules still need it."""
    _, doc, _ = nemo
    assert doc["not_applicable"]["witness_ways"] == ["after_medium"]
    others = [w for w in M.WITNESS_WAYS if w != "after_medium"]
    v = M.witness_verdict(*all_ways_pair({"not_applicable": doc["not_applicable"]}, others), "s")
    assert v["verdict"] == "PASS" and v["ways_not_applicable"] == {"after_medium": doc["not_applicable"]["why"]}
    v = M.witness_verdict(*all_ways_pair({}, others), "s")         # a vision schedule: still required
    assert v["verdict"] == "VOID" and v["voids"] == ["way `after_medium` did not occur"]


def test_ambiguous_copies_give_the_union_of_their_writers_and_a_possible_generated_row_is_named():
    """Sol 11: two bit-equal copies for one key, one written by prefill, one by decoding: the restore's writers are the
    union, marked ambiguous, and the request is named as one that may have reused a generated row."""
    from bench import m87_s2_witness as WIT

    def cp(segs):
        return WIT.Copy([], None, "prefill", segs)
    assert WIT.written_by_copies([cp([("prefill", 0, 80)])], 50) == (["prefill"], False)
    assert WIT.written_by_copies([cp([("prefill", 0, 80)]), cp([("prefill", 0, 40), ("decode", 40, 80)])], 50) == \
        (["prefill", "decode"], True)
    pairs, sdoc = witness_pair({"alt/A/t2": ["prefill", "decode"], "tool/T/t2": ["prefill", "decode"]})
    pairs[0][0]["rows"][0]["witness"][0]["check"]["written_by_ambiguous"] = True
    v = M.witness_verdict(pairs, sdoc, "s")
    assert v["maybe_reused_generated_rows"] == ["max_hot 1 alt/A/t2 at 100 (apc)"]
    assert v["reused_generated_rows"] == ["max_hot 1 tool/T/t2 at 101 (apc)"]


def test_the_crossing_chat_is_sized_when_turn_one_fits_and_turn_two_is_just_short(monkeypatch):
    """Stage 3 re-check N1: with this tokenizer's ratio turn 2 adds enough tokens by the old test (9,216) and still ends below
    CROSS_T2, so the sizes never moved again and the freeze refused."""
    msgs = lambda w: [{"rid": f"crossing/L/t{i + 1}", "case": "crossing", "messages": n} for i, n in enumerate((w[0], sum(w)))]
    monkeypatch.setattr(M, "build_cases", lambda w, *a: msgs(w))
    monkeypatch.setattr(M, "render_form", lambda n, sha: n)
    render = lambda n, *a: range(int(n * 1.1613))
    w1, w2 = M.size_crossing(render, {})
    assert M.CROSS_T1 - 4096 <= len(render(w1)) <= M.CROSS_T1 and len(render(w1 + w2)) >= M.CROSS_T2
