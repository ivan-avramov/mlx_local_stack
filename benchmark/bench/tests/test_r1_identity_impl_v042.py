"""R1 served identity, spec v0.4.2 ("Provenance of the instrument and its oracles"; panel round 2, `panel-sol-r2.md`): one
test or more per adopted finding, named in its docstring -- Sol 3 (clean instrument checkout), Sol 4 (V's control), Sol 5
(every reasoning wire key), Sol 6 (tool call against the frozen schema), Sol 7 (the quoted oracle's interpreter and module),
Sol 8 (clean quoted rows), Sol 9 (typed media URLs only; the snapshot's processor), Sol 10 (instrument snapshot), Sol 2's
runtime-report half (/health compared across arms). No model, no GPU, no router."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from bench import r1_identity as R
from bench.tests import m86_w4_served_impl_support as S
from bench.tests import test_r1_identity_impl_support as T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("r1v042"))


@pytest.fixture(scope="module")
def base(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("v042base")
    out = {}
    for arm in ("today", "r1"):
        assert T.run_arm(world, arm, d / f"{arm}.json")[0] == R.EXIT_OK
        assert T.run_arm(world, arm, d / f"{arm}-task.json", task=True)[0] == R.EXIT_OK
        out[arm] = [d / f"{arm}.json", d / f"{arm}-task.json"]
    return out


def cmp(world, today, r1, out):
    rc = R.cmd_compare(T.compare_args(world, today, r1, out))
    return rc, (json.loads(out.read_text()) if out.exists() else None)


def aborted(path):
    return json.loads(path.with_name(path.name + ".aborted.json").read_text())["abort"]


def reply(msg):
    return R.parse_completion({"choices": [{"message": msg, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 3, "completion_tokens": 2}}, "x", 0.1)


# ======================================================================================== Sol 3: instrument checkout
def test_sol3_instrument_provenance_reads_the_commit_and_uncommitted_changes_under_benchmark(tmp_path):
    """Sol 3: the instrument checkout's commit, and whether anything under benchmark/ is uncommitted (tracked or not)."""
    repo = tmp_path / "inst"
    S.init_repo(repo)
    (repo / "benchmark").mkdir()
    (repo / "benchmark" / "a.py").write_text("x = 1\n")
    (repo / "docs.md").write_text("d\n")
    head = S.commit_all(repo, "c")
    p = R.instrument_provenance(repo)
    assert p["commit"] == head and p["dirty"] is False and p["dirty_files"] == 0
    (repo / "docs.md").write_text("changed outside benchmark/\n")
    assert R.instrument_provenance(repo)["dirty"] is False
    (repo / "benchmark" / "new_wrapper.py").write_text("y = 2\n")
    p = R.instrument_provenance(repo)
    assert p["dirty"] is True and p["dirty_files"] == 1


def test_sol3_a_freeze_from_a_modified_instrument_checkout_is_non_certifying(world, tmp_path, monkeypatch):
    """Sol 3: a freeze from an instrument checkout with uncommitted changes under benchmark/ records it and is
    non-certifying; compare on such fixtures carries nothing over even when relabelled for factories."""
    monkeypatch.setattr(R, "instrument_provenance", lambda root: {"commit": "a" * 40, "dirty": True, "dirty_files": 2})
    out = tmp_path / "fx.json"
    assert R.cmd_freeze(T.freeze_args(world, out), tokenizer_for=T.FakeTokenizer, loader=world["loader"]) == R.EXIT_OK
    doc = json.loads(out.read_text())
    assert doc["instrument"]["dirty"] is True and doc["non_certifying"] is True
    assert any("instrument" in r for r in doc["non_certifying_reasons"])
    assert any("instrument" in r for r in R.certification_problems(doc))


def test_sol3_compare_carries_nothing_over_from_a_dirty_instrument_freeze(world, base, tmp_path):
    """Sol 3: compare derives certification from the recorded instrument facts (rows decide)."""
    doc = json.loads(world["fixtures"].read_text())
    assert R.certification_problems(doc) == []
    doc["instrument"]["dirty"] = True
    assert any("instrument" in r for r in R.certification_problems(doc))
    doc["instrument"] = {"dirty": False, "commit": None}
    assert any("commit" in r for r in R.certification_problems(doc))


# ========================================================================================== Sol 4: V's control
def test_sol4_another_sensitivity_model_is_diagnostic_only(world, tmp_path):
    """Sol 4: certification requires V's sensitivity control; a freeze with another --sensitivity-model is
    non-certifying, and compare carries nothing over from it even if the factory labels are cleared."""
    out = tmp_path / "fx.json"
    assert R.cmd_freeze(T.freeze_args(world, out, sensitivity_model=T.TEXT), tokenizer_for=T.FakeTokenizer,
                        loader=world["loader"]) == R.EXIT_OK
    doc = json.loads(out.read_text())
    assert doc["non_certifying"] is True and any(R.V_MODEL in r for r in doc["non_certifying_reasons"])
    T.certifying(out)
    w = dict(world, fixtures=out)
    for arm in ("today", "r1"):
        assert T.run_arm(w, arm, tmp_path / f"{arm}.json")[0] == R.EXIT_OK
        assert T.run_arm(w, arm, tmp_path / f"{arm}-t.json", task=True)[0] == R.EXIT_OK
    rc, v = cmp(w, [tmp_path / "today.json", tmp_path / "today-t.json"], [tmp_path / "r1.json", tmp_path / "r1-t.json"],
                tmp_path / "v.json")
    assert rc == R.EXIT_OK and v["overall"] == "IDENTICAL" and v["non_certifying"] is True
    assert all(m["carry_over"]["decision"] is False and any(R.V_MODEL in r for r in m["carry_over"]["reasons"])
               for m in v["models"].values())


# =================================================================================== Sol 5: every reasoning key
def test_sol5_reasoning_content_has_its_own_digest():
    """Sol 5: `reasoning` and `reasoning_content` are both hashed (presence and value): a change in reasoning_content
    beside an equal `reasoning` is a different identity, and absent != null."""
    a = reply({"reasoning": "same", "content": "x"})
    b = reply({"reasoning": "same", "content": "x", "reasoning_content": "other"})
    c = reply({"reasoning": "same", "content": "x", "reasoning_content": None})
    assert R.identity(a)["reasoning_sha256"] == R.identity(b)["reasoning_sha256"]
    assert len({R.identity(x)["reasoning_content_sha256"] for x in (a, b, c)}) == 3
    assert R.raw_fields(b)["reasoning_content"] == {"present": True, "key": "reasoning_content", "value": "other"}
    assert R.raw_fields(a)["reasoning"] == {"present": True, "key": "reasoning", "value": "same"}


def test_sol5_a_reply_with_only_reasoning_content_is_not_empty():
    """Sol 5 / GLM 3: a reply whose only text is in `reasoning_content` is a reply, not an empty one."""
    assert R.bracket_problems(reply({"reasoning_content": "thinking"}), [1, 1], 1) == []


def test_sol5_a_reasoning_content_change_on_r1_is_different(world, base, tmp_path):
    """Sol 5 end to end: r1 adds `reasoning_content` to a stable repeated fixture -> DIFFERENT on that field."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"reasoning_content": {(T.TEXT, "math500-1"): "a second channel"}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    (d,) = v["models"][T.TEXT]["differing"]
    assert rc == R.EXIT_DIFFERENT and d["fixture"] == "math500-1" and set(d["fields"]) == {"reasoning_content_sha256"}


# ================================================================================= Sol 6: tool call vs schema
@pytest.mark.parametrize("call, status", [
    ({"type": "function", "function": {"name": "get_weather", "arguments": "{\"city\": \"Paris\"}"}}, "covered"),
    ({"type": "custom", "function": {"name": "get_weather", "arguments": "{\"city\": \"Paris\"}"}}, "uncovered"),
    ({"type": "function", "function": {"name": "get_weather", "arguments": "{\"town\": \"Paris\"}"}}, "uncovered"),
    ({"type": "function", "function": {"name": "get_weather", "arguments": "[\"Paris\"]"}}, "uncovered"),
])
def test_sol6_the_tool_axis_needs_a_function_call_with_every_required_parameter(world, tmp_path, call, status):
    """Sol 6: covered only when today's call is a `function` call to the frozen tool whose arguments carry every
    required parameter of the frozen schema (here `city`)."""
    assert T.run_arm(world, "today", tmp_path / "t.json", models=T.TEXT, knobs={"tool_call": call})[0] == R.EXIT_OK
    assert T.run_arm(world, "r1", tmp_path / "r.json", models=T.TEXT, knobs={"tool_call": call})[0] == R.EXIT_OK
    rc, v = cmp(world, [tmp_path / "t.json"], [tmp_path / "r.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert m["verdict"] == "IDENTICAL" and m["tool_axis"]["status"] == status
    assert ("tool" in m["carry_over"]["axes"]) is (status == "covered")


def test_sol6_losing_a_valid_call_on_r1_stays_a_difference(world, base, tmp_path):
    """Sol 6: the requirement is baseline-only; r1 calling without the required parameter is a difference."""
    bad = {"type": "function", "function": {"name": "get_weather", "arguments": "{}"}}
    assert T.run_arm(world, "r1", tmp_path / "r.json", models=T.TEXT, knobs={"tool_call": bad})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and [d["fixture"] for d in m["differing"]] == ["tool"]
    assert m["tool_axis"]["status"] == "covered"


# ============================================================================== Sol 7: the quoted oracle's code
def probe_arm(tmp_path: Path, inside: bool = True) -> Path:
    """A real virtual environment `<arm>/.venv` whose mlx_vlm (a .pth path entry) lies in `<arm>/src/mlx-vlm`, or
    elsewhere when `inside` is false."""
    wt = tmp_path / "arm"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(wt / ".venv")], check=True, capture_output=True)
    root = wt / "src" / "mlx-vlm" if inside else tmp_path / "elsewhere" / "mlx-vlm"
    (root / "mlx_vlm").mkdir(parents=True)
    (root / "mlx_vlm" / "__init__.py").write_text("")
    (root / "mlx_vlm" / "recert.py").write_text(
        "def recertify_request(body, model_dir, *, prefix_policy=False):\n"
        "    return {'today_ids': [1, 2, 3], 'new_ids': [1, 2, 3, 4, 5]}\n")
    (site,) = (wt / ".venv" / "lib").glob("python*/site-packages")
    (site / "r1id_test.pth").write_text(str(root) + "\n")
    return wt


def test_sol7_the_probe_records_its_interpreter_and_module_file_inside_the_arm(tmp_path):
    """Sol 7: the probe reports sys.prefix and the imported module's file; both lie in the arm (`.venv`, `src/`)."""
    wt = probe_arm(tmp_path)
    r = R.recertify_probe("r1", wt, "org/Example-Test-Model", {"messages": [{"role": "user", "content": "x"}]})
    assert (r["today_ids"], r["new_ids"], r["module"]) == (3, 5, "mlx_vlm.recert")
    assert r["module_file"].endswith("/arm/src/mlx-vlm/mlx_vlm/recert.py")       # portable() forms (public records)
    assert r["prefix"].endswith("/arm/.venv")


def test_sol7_a_probe_resolving_recertify_request_outside_the_arm_refuses(tmp_path):
    """Sol 7: a stale / foreign mlx_vlm (outside the arm's src/) cannot supply a quoted count."""
    wt = probe_arm(tmp_path, inside=False)
    with pytest.raises(R.Refused, match="outside"):
        R.recertify_probe("r1", wt, "org/Example-Test-Model", {"messages": [{"role": "user", "content": "x"}]})


def test_sol7_each_count_is_bound_to_its_source_arm_and_gitlinks(world):
    """Sol 7: each expected count names the arm that computed it, with its head and gitlinks (today's fallback names
    the r1 arm); compare refuses a source head that is not the proven one."""
    doc = json.loads(world["fixtures"].read_text())
    proof = json.loads(world["proof"].read_text())
    q = doc["models"][0]["fixtures"][-1]
    assert q["expected_source"]["today"]["arm"] == "r1" and q["expected_source"]["r1"]["arm"] == "r1"
    assert q["expected_source"]["today"]["field"] == "today_ids" and q["expected_source"]["r1"]["field"] == "new_ids"
    assert q["expected_source"]["today"]["head"] == proof["arms"]["r1"]["head"]
    assert q["expected_source"]["today"]["gitlinks"] == proof["arms"]["r1"]["gitlinks"]
    assert R.quoted_expectation_problems(doc, proof, ["today", "r1"]) == []
    q["expected_source"]["today"]["head"] = "0" * 40
    assert any("today" in p and "proven" in p for p in R.quoted_expectation_problems(doc, proof, ["today", "r1"]))


def test_a_today_arm_with_recertify_request_serves_its_own_new_ids():
    """v0.4.3: a base that has recertify_request (every release since R1) serves the new encoding, so its expected count
    is its own `new_ids`; `today_ids` emulates the release before R1, which that arm does not serve."""
    arms = {a: {"wt": a, "head": h * 40, "gitlinks": {}} for a, h in (("today", "a"), ("r2", "b"))}
    exp, src, _ = R.quoted_expectations(arms, "r2", lambda *_: {"today_ids": 10, "new_ids": 14}, "org/m", {})
    assert exp == {"today": 14, "r2": 14}
    assert (src["today"]["arm"], src["today"]["field"], src["today"]["head"]) == ("today", "new_ids", "a" * 40)


# ================================================================================== Sol 8: clean quoted rows
def test_sol8_a_quoted_pass_needs_clean_rows(world, base, tmp_path):
    """Sol 8: the quoted count matches but the quoted row reports a cache hit -> not a PASS (UNCLEAN), carry nothing
    over; the verdict is untouched (the quoted reply is never part of IDENTICAL)."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT, knobs={"cached_at": 16})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0], base["today"][1]], [tmp_path / "r1.json", base["r1"][1]], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert m["quoted"]["status"] == "UNCLEAN" and m["verdict"] == "IDENTICAL"
    assert m["carry_over"]["decision"] is False and any("quoted" in r for r in m["carry_over"]["reasons"])


def test_sol8_a_count_mismatch_stays_different_on_an_unclean_row(world, base, tmp_path):
    """Sol 8: prompt-token precedence kept -- a count mismatch is DIFFERENT (`quoted-encoding`) even with a cache hit."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"cached_at": 16, "quoted_extra": T.QUOTED_EXTRA + 1})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and m["quoted"]["status"] == "MISMATCH" and "quoted-encoding" in m["reasons"]


# ================================================================================ Sol 9: media URLs, processor
def test_sol9_only_typed_media_url_fields_are_exempt_from_the_literal_scan():
    """Sol 9: user text that begins with `data:` is scanned; only an image_url / video_url part's URL is exempt."""
    body = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "data: explain <|im_end|>"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,PHxpbV9lbmR8Pg=="}},
        {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,AAAA"}}]},
        {"role": "user", "content": "data:<think>"}]}
    strings = R.payload_strings(body)
    assert "data: explain <|im_end|>" in strings and "data:<think>" in strings
    assert not any(s.startswith("data:image") or s.startswith("data:video") for s in strings)
    assert R.literals_in(strings, T.ADDED) == ["<think>", "<|im_end|>"]


def test_sol9_media_spellings_come_from_the_snapshots_own_processor(world, tmp_path):
    """Sol 9: freeze reads the media spellings from the processor loaded for the model snapshot (not only one attached
    to the tokenizer): a processor-only marker reaches the recorded spellings and the quoted fixture."""
    class Proc:
        image_token = "<|processor_only_image|>"
    seen = []

    def processor_for(name):
        seen.append(name)
        return Proc()
    out = tmp_path / "fx.json"
    assert R.cmd_freeze(T.freeze_args(world, out), tokenizer_for=T.FakeTokenizer, loader=world["loader"],
                        processor_for=processor_for) == R.EXIT_OK
    doc = json.loads(out.read_text())
    assert sorted(seen) == sorted(m["hf_path"] for m in doc["models"])
    for m in doc["models"]:
        assert "<|processor_only_image|>" in m["literals"]["spellings"]
        assert "<|processor_only_image|>" in m["fixtures"][-1]["body"]["messages"][0]["content"]
    assert doc["factories"]["processor"] == "in-process"


def test_sol9_a_vision_model_whose_processor_cannot_load_refuses(world, tmp_path, capsys):
    """Sol 9: without the snapshot's processor a vision model's media spellings are unknown -> freeze refuses."""
    def processor_for(name):
        raise OSError("no processor in the snapshot")
    rc = R.cmd_freeze(T.freeze_args(world, tmp_path / "fx.json"), tokenizer_for=T.FakeTokenizer, loader=world["loader"],
                      processor_for=processor_for)
    assert rc == R.EXIT_REFUSED and "processor" in capsys.readouterr().err


# ============================================================================== Sol 10: instrument snapshot
def test_sol10_records_carry_the_instrument_snapshot_of_every_measurement_helper(base):
    """Sol 10: the record is stamped from the snapshot taken when the instrument loaded, covering the helpers that
    define measurement semantics, not only r1_identity.py."""
    rec = json.loads(base["today"][0].read_text())
    files = rec["instrument"]["files"]
    for f in ("r1_identity.py", "m86_w4_served.py", "s34_carry_over.py", "generate.py", "benchmarks.py"):
        assert f in files
    assert rec["instrument_sha256"] == rec["instrument"]["sha256"] == R.INSTRUMENT["sha256"]


def test_sol10_an_instrument_changed_since_it_loaded_refuses_the_run(world, tmp_path, monkeypatch, capsys):
    """Sol 10: at the start of a run the instrument files on disk must still be the snapshot that was loaded."""
    changed = dict(R.INSTRUMENT["files"], **{"s34_carry_over.py": "0" * 64})
    monkeypatch.setattr(R, "instrument_hashes", lambda: changed)
    rc, fake = T.run_arm(world, "today", tmp_path / "x.json", models=T.TEXT)
    assert rc == R.EXIT_REFUSED and (fake is None or "launch" not in fake.order) and "instrument" in capsys.readouterr().err


def test_sol10_an_instrument_change_during_the_run_aborts(world, tmp_path, monkeypatch):
    """Sol 10: a change of the instrument files between start and exit aborts the attempt."""
    calls = []

    def hashes():
        calls.append(1)
        return dict(R.INSTRUMENT["files"]) if len(calls) == 1 else dict(R.INSTRUMENT["files"], **{"generate.py": "1" * 64})
    monkeypatch.setattr(R, "instrument_hashes", hashes)
    out = tmp_path / "x.json"
    rc, _ = T.run_arm(world, "today", out, models=T.TEXT)
    assert rc == R.EXIT_ABORT and "instrument" in aborted(out)


# ================================================================================ Sol 2: the runtime report
def test_sol2_a_health_kv_mode_difference_is_a_configuration_difference(world, base, tmp_path):
    """Sol 2 (runtime-report half): r1's /health reports another KV / attention mode with the same argv -> DIFFERENT
    `configuration`."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"health_extra": {"tq4_attention": {"mode": "m72_exact", "route_counts": {}}}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and "configuration" in m["reasons"] and m["differing"] == []
    assert any("tq4_attention" in d for d in m["configuration_differences"])


def test_sol2_volatile_health_fields_are_not_configuration(world, base, tmp_path):
    """Sol 2: per-process counters and load progress in /health are not configuration (route counts differ by
    construction between processes and arms)."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"health_extra": {"model_load_progress": {"pct": 99}, "preload_in_progress": False}})[0] == 0
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    assert v["models"][T.TEXT]["configuration_differences"] == [] and v["models"][T.TEXT]["verdict"] == "IDENTICAL"
    assert R.health_configuration({"tq4_attention": {"mode": "m72_v1", "route_counts": {"mma": 3}}, "status": "healthy",
                                   "loaded_context_size": 262144}) == {"loaded_context_size": 262144,
                                                                       "tq4_attention": {"mode": "m72_v1"}}
