"""`bench.stl_recert` fix round 1 (spec v0.3 "Change review dispositions"): one or more tests per adopted finding,
mocked (no model, no subprocess of a real arm; the two `ArmWorker` tests run a throwaway interpreter symlink under
tmp_path, never an arm worktree). Reuses `test_stl_recert`'s `Rig` (a full run on fakes)."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

from bench import stl_recert as S
from bench.s34_carry_over import Refused, sha256_bytes
from bench.tests import test_stl_recert as T

MODEL = T.MODEL
TASK_MODEL = "mlx-community/Qwen2.5-1.5B-Instruct-4bit"      # the registry's real task-model id (contains "/")


def reasons(rig, model=MODEL):
    return " | ".join(rig.verdict()["models"][model]["reasons"])


# ===================================================================== 1. missing bodies against the stated sizes
def test_full_run_with_a_required_bench_unloaded_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    orig = rig.loader
    rig.loader = lambda bench: (_ for _ in ()).throw(RuntimeError("offline")) if bench == "aime" else orig(bench)
    assert rig.run() == S.EXIT_REFUSED
    assert rig.verdict()["models"][MODEL]["verdict"] == "ERROR" and "required bench aime did not load" in reasons(rig)


def test_full_run_with_only_the_gated_bench_unloaded_passes(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    assert list(rig.verdict()["corpus_notes"][MODEL]["text"]["not_loaded"]) == ["gpqa"]


def test_full_run_without_ids_json_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "M76_IDS", tmp_path / "no-such-ids.json")
    assert rig.run() == S.EXIT_REFUSED
    r = reasons(rig)
    assert "a4: the corpus is empty (stated size 7)" in r and "a5: the corpus is empty (stated size 122)" in r


def test_full_run_with_the_c89_inputs_unloadable_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)

    def boom(root=None, workdir=None):
        raise FileNotFoundError("no C89 record")
    monkeypatch.setattr(S, "c89_inputs", boom)
    assert rig.run() == S.EXIT_REFUSED
    r = reasons(rig)
    assert "c89: the corpus is empty (stated size 65)" in r and "C89 inputs did not load" in r


def test_full_run_with_a_short_corpus_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    doc = T.fake_ids_doc(MODEL)
    doc["axes"]["longctx"]["items"] = doc["axes"]["longctx"]["items"][:100]
    (tmp_path / "ids.json").write_text(json.dumps(doc))
    assert rig.run() == S.EXIT_REFUSED
    assert "a5: 102 bodies built against the stated size 122" in reasons(rig)


def test_full_run_with_a_short_tg_sample_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    for f in sorted((tmp_path / "wd" / "opencode_transcripts" / "M").glob("python__*.json"))[:5]:
        f.unlink()
    assert rig.run() == S.EXIT_REFUSED
    assert "tg: the sample has 55 of 60 exports" in reasons(rig)


def test_identity_without_fixtures_for_the_model_is_error():
    ctx = {"notes": {}, "fixtures_by_model": {}, "fixtures_doc": {"models": []}, "limit": None, "tg": {}}
    stated, probs = S.stated_size(ctx, MODEL, "identity", [])
    assert stated == 0 and any("no entry for this model" in p for p in probs) and any("empty" in p for p in probs)


# ======================================================================= 2. `affected` not exactly false is never a pass
@pytest.mark.parametrize("value", [None, "no", 0])
def test_affected_not_exactly_false_is_an_error(value):
    r = T.r1_res()
    r["affected"] = value
    recs = T.recs_for(r=r)
    assert {x["status"] for x in recs} == {"error"}
    assert "not exactly false" in recs[0]["errors"][0]
    assert T.verdict(recs)["verdict"] == "ERROR"


# ======================================================================= 3. emulation disagreement is never a pass
def test_emulation_disagreement_is_listed_never_a_pass_and_failures_stay_failures():
    r = T.r1_res()
    r["today_ids"] = [9]
    recs = T.recs_for(r=r)
    assert {x["status"] for x in recs} == {"emulation_disagrees"}
    bad = T.r1_res((1, 2, 4))
    bad["today_ids"] = [9]
    assert {x["status"] for x in T.recs_for(r=bad)} == {"fail:ids"}


# ===================================================================== 4. every body-path exception is an ERROR record
def _verdict_written(rig):
    assert (rig.out / "verdict.json").is_file() and (rig.out / "RECERT.md").is_file()
    return rig.verdict()["models"][MODEL]


def test_manifest_builder_exception_is_the_bodys_error(tmp_path, monkeypatch):
    from bench import generate
    rig = T.Rig(tmp_path, monkeypatch)
    orig = generate.item_request

    def item_request(m, bench, it, s, params=None, seed_base=0):
        if bench == "aime":
            raise RuntimeError("builder bug")
        return orig(m, bench, it, s, params=params, seed_base=seed_base)
    monkeypatch.setattr(generate, "item_request", item_request)
    assert rig.run() == S.EXIT_REFUSED
    m = _verdict_written(rig)
    errs = [e for e in m["listings"]["error"] if e["item"] == "aime-1"]
    assert len(errs) == 2 and "raised at the manifest build" in errs[0]["errors"][0]
    assert m["counts"]["text"]["pass"] == 14


def test_rebuild_exception_in_run_corpus_is_the_bodys_error(tmp_path, monkeypatch):
    """GLM 1: a builder that succeeds at the manifest build and raises on the rebuild."""
    from bench import generate
    rig = T.Rig(tmp_path, monkeypatch)
    orig, calls = generate.item_request, {"n": 0}

    def item_request(m, bench, it, s, params=None, seed_base=0):
        if bench == "ifeval":
            calls["n"] += 1
            if calls["n"] > 1:
                raise TypeError("second call")
        return orig(m, bench, it, s, params=params, seed_base=seed_base)
    monkeypatch.setattr(generate, "item_request", item_request)
    assert rig.run() == S.EXIT_REFUSED
    m = _verdict_written(rig)
    errs = [e for e in m["listings"]["error"] if e["item"] == "ifeval-1"]
    assert len(errs) == 2 and "rebuilding / scanning the body raised: TypeError" in errs[0]["errors"][0]


def test_rebuild_differing_from_the_manifest_is_the_bodys_error(tmp_path, monkeypatch):
    from bench import generate
    rig = T.Rig(tmp_path, monkeypatch)
    orig, calls = generate.item_request, {"n": 0}

    def item_request(m, bench, it, s, params=None, seed_base=0):
        out = orig(m, bench, it, s, params=params, seed_base=seed_base)
        if bench == "cjudge":
            calls["n"] += 1
            out[2]["seed"] = calls["n"]
        return out
    monkeypatch.setattr(generate, "item_request", item_request)
    assert rig.run() == S.EXIT_REFUSED
    errs = [e for e in _verdict_written(rig)["listings"]["error"] if e["item"] == "cjudge-1"]
    assert errs and "differs from the manifest's" in errs[0]["errors"][0]


def test_tg_scan_exception_is_error_and_the_verdict_is_written(tmp_path, monkeypatch):
    """GLM 2: an export shape the scan does not anticipate."""
    rig = T.Rig(tmp_path, monkeypatch)
    orig = S.export_strings
    monkeypatch.setattr(S, "export_strings", lambda doc: (_ for _ in ()).throw(KeyError("odd")) if
                        doc["info"]["id"] == "ses_p003" else orig(doc))
    assert rig.run() == S.EXIT_REFUSED
    assert "1 export(s) could not be scanned (first ses_p003" in reasons(rig)
    rows = [json.loads(x) for x in (rig.out / "tg-scan.jsonl").read_text().splitlines()]
    assert [r["session"] for r in rows if r["readout"] == S.TG_SCAN_ERROR] == ["ses_p003"]


def test_whole_tg_scan_exception_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "tg_scan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("scan bug")))
    assert rig.run() == S.EXIT_REFUSED
    assert "the export scan raised RuntimeError" in reasons(rig)


def test_corpus_builder_exception_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "a4_corpus", lambda *a, **k: (_ for _ in ()).throw(TypeError("a4 bug")))
    assert rig.run() == S.EXIT_REFUSED
    assert "a4: the corpus builder raised TypeError" in reasons(rig)


def test_unexpected_exception_in_a_model_run_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S.ModelRun, "validate", lambda self: (_ for _ in ()).throw(TypeError("oops")))
    assert rig.run() == S.EXIT_REFUSED
    assert "TypeError: oops" in reasons(rig)


# ============================================================================ 5. PARTIAL / DIAGNOSTIC never certify
def test_corpora_subset_is_partial_exit_7_in_its_own_directory(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch, corpora="text,identity")
    monkeypatch.setattr(S, "OUT_DIR", tmp_path / "results")
    rig.args.out_dir = None
    assert rig.run() == S.EXIT_PARTIAL
    out = tmp_path / "results" / "partial"
    v = json.loads((out / "verdict.json").read_text())
    assert v["overall"] == "PARTIAL" and v["partial"] and not v["certifying"] and v["claim_models"] == []
    assert v["models"][MODEL]["verdict"] == "PASS"          # the model's own verdict, never the certifying one
    md = (out / "RECERT.md").read_text()
    assert "(PARTIAL: never the certifying verdict)" in md and "claim: none stated" in md
    assert not (tmp_path / "results" / "verdict.json").exists()


def test_models_subset_is_partial(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    one = {"model": MODEL, "kind": "router", "hf_path": "fake/repo", "cap": 262144, "vision": False, "draft_kind": "off"}
    monkeypatch.setattr(S, "served_models", lambda reg: ([one, dict(one, model="Other-Model")], {}))
    rig.args.models = MODEL
    assert rig.run() == S.EXIT_PARTIAL
    v = rig.verdict()
    assert v["overall"] == "PARTIAL" and "--models: 1 of the 2 served models" in v["partial"][0]


def test_sha_override_is_diagnostic(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    rig.args.r1_vlm_sha = S.R1_VLM[:7]
    assert rig.run() == S.EXIT_PARTIAL
    v = rig.verdict()
    assert v["overall"] == "DIAGNOSTIC" and not v["certifying"] and "r1-vlm-sha" in v["diagnostic"][0]


# ======================================================================== 6. the sides' reported markers in the scan
def test_side_reported_thinking_markers_are_merged_into_the_scan(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    rig.markers = {S.R1: ["<think>", "</think>", "<|reason|>"]}
    orig = rig.loader
    rig.loader = lambda bench: [{"id": "aime-1", "prompt": "quote <|reason|> here"}] if bench == "aime" else orig(bench)
    seen = {}
    real_scan = S.tg_scan

    def tg_scan(ctx, resolver=None, markers=None):
        seen["markers"] = markers
        return real_scan(ctx, resolver=resolver, markers=markers)
    monkeypatch.setattr(S, "tg_scan", tg_scan)
    assert rig.run() == S.EXIT_OK
    m = rig.verdict()["models"][MODEL]
    lit = [x for x in m["listings"]["literal"] if x["item"] == "aime-1"]
    assert len(lit) == 2 and lit[0]["spellings"] == {"<|reason|>": 1}
    assert "<|reason|>" in m["provenance"]["scan"]["markers"] and "<|reason|>" in seen["markers"]


def test_hello_without_a_marker_list_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    rig.markers = {S.TODAY: {"error": "ImportError: no registry"}}
    assert rig.run() == S.EXIT_REFUSED
    assert "hello reports no thinking-marker list" in reasons(rig)


# ============================================================================== 7 / 8. worker argv and environment
def fake_arm(tmp_path):
    """A throwaway 'arm' (never an arm worktree): this interpreter as its .venv python and an importable fake
    `mlx_vlm` package at its root (the worker's cwd), imported by `hello`."""
    wt = tmp_path / "fakearm"
    (wt / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, wt / ".venv" / "bin" / "python")
    pkg = wt / "mlx_vlm"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "prompt_utils.py").write_text("THINKING_FORMATS = []\n")
    return wt


def test_worker_argv_and_env_write_no_bytecode(tmp_path):
    wt = tmp_path / "w"
    argv = S.worker_argv(S.TODAY, wt)
    assert argv[1] == "-B" and argv[2] == "-c" and argv[3] == S.WORKER_BOOT and argv[4] == str(S.WORKER_FILE)
    assert S.served_launch_env(wt)["PYTHONDONTWRITEBYTECODE"] == "1"


def test_arm_worker_real_argv_carries_no_busy_string_and_writes_nothing_into_the_arm(tmp_path):
    from bench import chain_ops
    src = S.WORKER_FILE.read_text()
    assert any(b in src for b in chain_ops.BUSY), "precondition: the worker source holds a BUSY string"
    wt = fake_arm(tmp_path)
    w = S.ArmWorker(S.TODAY, wt)
    try:
        argv = list(w.proc.args)
        assert not [b for b in chain_ops.BUSY for x in argv if b in x], argv
        assert src not in argv
        hello = w.request({"op": "hello"}, 60)
        assert hello["ok"] and hello["thinking_markers"] == [] and hello["side"] == S.TODAY
        assert w.request({"op": "close"}, 60) == {"ok": True, "closed": True}
    finally:
        w.kill()
    assert list(wt.rglob("__pycache__")) == [] and list(wt.rglob("*.pyc")) == []


def test_worker_argv_refuses_a_busy_string(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "WORKER_FILE", tmp_path / "mlx_vlm" / "server" / "w.py")
    with pytest.raises(Refused, match="BUSY"):
        S.worker_argv(S.R1, tmp_path)


# ========================================================================================= 9. record file names
def test_record_stem_is_one_to_one():
    names = ["a/b", "a%2Fb", "a_b", "a-b", ".x", "x", "%2E" + "x", TASK_MODEL, "ü"]
    stems = [S.record_stem(n) for n in names]
    assert len(set(stems)) == len(names) and all("/" not in s and not s.startswith(".") for s in stems)
    assert S.record_stem(TASK_MODEL) == "mlx-community%2FQwen2.5-1.5B-Instruct-4bit"
    assert S.record_stem("Qwen3.8-27B-mlx-uniform-4bit") == "Qwen3.8-27B-mlx-uniform-4bit"


@pytest.mark.parametrize("names", [["Model-A", "model-a"], ["tg-scan"], ["TG-Scan"]])
def test_record_files_refuse_collisions(names):
    with pytest.raises(Refused, match="collides"):
        S.record_files(names)


def test_full_run_with_the_real_task_model_id(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch, model=TASK_MODEL)
    assert rig.run() == S.EXIT_OK, rig.verdict()["models"][TASK_MODEL]["reasons"]
    f = rig.out / "mlx-community%2FQwen2.5-1.5B-Instruct-4bit.jsonl"
    assert f.is_file() and f == rig.record_file() and not (rig.out / "mlx-community").exists()
    assert json.loads((rig.out / "manifest.json").read_text())["models"][TASK_MODEL]["record_file"] == f.name
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_OK
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[:-1]) + "\n")
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED
    assert rig.run() == S.EXIT_REFUSED                     # the preflight sees the same file


# ============================================================================== 10. the anchor names the sides' forks
@pytest.mark.parametrize("pins,needle", [
    ({S.TODAY: (T.HEAD_TODAY, T.SERVE_TODAY), S.R1: ("91c32f4b" + "0" * 32, T.SERVE_R1)}, "the anchor must name"),
    ({S.TODAY: (T.HEAD_TODAY, "0" * 40), S.R1: (T.HEAD_R1, T.SERVE_R1)}, "mlx-serve"),
    ({S.TODAY: (T.HEAD_TODAY, T.SERVE_TODAY), S.R1: (T.HEAD_R1, None)}, "names no mlx-serve pin"),
])
def test_anchor_records_of_other_forks_refuse(tmp_path, monkeypatch, capsys, pins, needle):
    rig = T.Rig(tmp_path, monkeypatch)
    fx = json.loads((tmp_path / "cert" / "fixtures.json").read_text())["models"][0]["fixtures"]
    n = len(T.fake_ids(fx[0]["body"], True))
    T.write_cert(tmp_path / "cert", MODEL, fx, {a: {"math500-1": n, "visionqa": 1} for a in S.SIDES}, pins=pins)
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []
    assert needle in capsys.readouterr().err


def test_mlx_serve_head_not_stated_refuses(tmp_path, monkeypatch, capsys):
    rig = T.Rig(tmp_path, monkeypatch)
    rig.serve_heads[S.R1] = "deadbee" + "0" * 33
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []
    assert "src/mlx-serve HEAD deadbee" in capsys.readouterr().err


# ===================================================================== 11. snapshots under the served cache settings
def test_served_cache_settings_never_use_the_driver_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "driver-hf"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "driver-hub"))
    home = os.path.expanduser("~")
    cs = S.served_cache_settings(None)
    assert cs["HF_HOME"] == os.path.join(home, ".cache", "huggingface")
    assert cs["hub_cache"] == os.path.join(home, ".cache", "huggingface", "hub") and cs["source"] == "HF_HOME/hub"
    env = S.served_launch_env(None)
    assert env["HF_HOME"] == cs["HF_HOME"] and "HF_HUB_CACHE" not in env and env["HF_HUB_OFFLINE"] == "1"


def test_served_cache_settings_read_the_arms_env_file(tmp_path):
    wt = tmp_path / "arm"
    wt.mkdir()
    (wt / ".env").write_text("SOME_TOKEN=never-read\nexport HF_HUB_CACHE=\"$HOME/hubx\"\nHF_HOME=/ignored\n")
    cs = S.served_cache_settings(wt)
    assert cs["hub_cache"] == os.path.join(os.path.expanduser("~"), "hubx") and "SOME_TOKEN" not in cs["env"]
    assert cs["HF_HOME"] == os.path.join(os.path.expanduser("~"), ".cache", "huggingface")
    assert S.served_launch_env(wt)["HF_HUB_CACHE"] == cs["hub_cache"]
    (wt / ".env").write_text("HF_HUB_CACHE=$OTHER/x\n")
    with pytest.raises(Refused, match="not a plain path"):
        S.served_cache_settings(wt)


def test_run_resolves_snapshots_under_the_served_hub(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "driver-hf"))
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    want = S.served_cache_settings(rig.arms[S.R1])["hub_cache"]
    assert rig.hubs and set(rig.hubs) == {want}
    assert rig.verdict()["cache_settings"][S.R1]["hub_cache"] == S.portable(want)


def test_arms_resolving_different_snapshots_refuse_the_model(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    (rig.arms[S.TODAY] / ".env").write_text(f"HF_HUB_CACHE={tmp_path / 'hub-today'}\n")
    other = T.make_snapshot(tmp_path / "snap2")
    base = rig.resolver
    rig.resolver = lambda hf, hub=None: str(other) if hub == str(tmp_path / "hub-today") else base(hf, hub)
    assert rig.run() == S.EXIT_REFUSED and rig.spawned == []
    assert "resolve different snapshots" in reasons(rig)


def test_default_snapshot_needs_the_served_hub():
    with pytest.raises(Refused, match="served hub cache"):
        S.default_snapshot("org/not-a-local-dir")


# ===================================================================================== 12. both tg sources required
def test_full_local_sample_with_the_evidence_ref_missing_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch, evidence=False)
    assert rig.run() == S.EXIT_REFUSED
    v = rig.verdict()
    assert len(v["tg"]["sample"]) == 60                      # the local copies fill the sample
    assert v["models"][MODEL]["verdict"] == "ERROR" and "no `evidence` ref" in reasons(rig)


def test_unreadable_evidence_source_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "discover_evidence_exports", lambda repo, ref: (_ for _ in ()).throw(
        Refused("git cat-file --batch failed")))
    assert rig.run() == S.EXIT_REFUSED
    assert "evidence exports on refs/heads/evidence are unreadable" in reasons(rig)


def test_absent_workdir_source_is_error(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    for f in (tmp_path / "wd" / "opencode_transcripts" / "M").iterdir():
        f.unlink()
    assert rig.run() == S.EXIT_REFUSED
    assert "yields no readable export" in reasons(rig)


# ======================================================================== 13. C89 exact only for the sending model
def test_c89_exact_only_for_the_model_that_sent_the_bytes():
    params, seed = {"max_tokens": 5}, 1
    msgs = [{"role": "user", "content": "calibrate"}]
    want = sha256_bytes(json.dumps(S.c89_orders("A", msgs, params, seed)["probe+seed"]).encode())
    c = {"protocol": {"params": {}, "axes": {}, "calibration": {"text": "calibrate", "params": params, "seed": seed}},
         "model": "A", "shas": {"calibration": want}, "cpt": 4.0, "captured": {}, "workdir": None}
    a, b = S.c89_corpus("A", c)[0], S.c89_corpus("B", c)[0]
    for sp in (a, b):
        sp.make()
        S.c89_resolve_exactness(sp)
    assert a.exactness == "exact" and a.meta["match"] == "probe+seed/json"
    assert b.exactness == "approximate" and b.meta["model_substituted"] and b.make()["model"] == "B"


# =========================================================================== 14. report recomputes from the records
def test_report_refuses_when_records_no_longer_reproduce_a_fail_verdict(tmp_path, monkeypatch):
    """Sol minor 2: delete a passing record of a FAIL model -- the verdict stays FAIL, the counts do not."""
    rig = T.Rig(tmp_path, monkeypatch)
    rig.r1_differs = "2+2"
    assert rig.run() == S.EXIT_FAIL
    f = rig.record_file()
    lines = f.read_text().splitlines()
    keep = [x for x in lines if not (json.loads(x)["corpus"] == "a5" and json.loads(x)["item"] == "lc0")]
    assert len(keep) == len(lines) - 2
    f.write_text("\n".join(keep) + "\n")
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED


def test_report_refuses_tampered_counts(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    doc = rig.verdict()
    doc["models"][MODEL]["counts"]["text"]["pass"] += 1
    (rig.out / "verdict.json").write_text(json.dumps(doc))
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_REFUSED


def test_report_regenerates_the_readout_and_states_the_claim_only_for_a_certifying_pass(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    assert rig.run() == S.EXIT_OK
    (rig.out / "RECERT.md").unlink()
    assert S.cmd_report(SimpleNamespace(out_dir=str(rig.out))) == S.EXIT_OK
    md = (rig.out / "RECERT.md").read_text()
    assert f"claim, for {MODEL} only (a certifying PASS)" in md


def test_readout_of_a_fail_states_no_claim(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch)
    rig.r1_differs = "2+2"
    assert rig.run() == S.EXIT_FAIL
    md = (rig.out / "RECERT.md").read_text()
    assert "claim: none stated" in md and S.CLAIM not in md
    assert rig.verdict()["claim_models"] == []


def test_readout_of_a_smoke_states_no_claim(tmp_path, monkeypatch):
    rig = T.Rig(tmp_path, monkeypatch, limit=1, no_anchor=True)
    assert rig.run() == S.EXIT_SMOKE
    assert "claim: none stated" in (rig.out / "RECERT.md").read_text()


def test_regenerate_recomputes_overall():
    doc = {"smoke": False, "partial": [], "diagnostic": [], "overall": "PASS",
           "models": {MODEL: {"verdict": "PASS"}}}
    got = {MODEL: {**{k: None for k in S.RECOMPUTED_KEYS}, "verdict": "ERROR"}}
    new = S.regenerate(doc, got)
    assert new["overall"] == "ERROR" and new["claim_models"] == [] and doc["overall"] == "PASS"


def test_tg_slot_counts_aggregate_per_stratum():
    """Checker delivery 2 finding 1: the verdict and readout state how many sampled slots are real bodies."""
    from bench import stl_recert as S
    sample = [{"stratum": "tg1", "slots": {"first": "body", "continuation": "absent: no tool", "final": "same_as:first"}},
              {"stratum": "tg1", "slots": {"first": "body", "continuation": "body", "final": "body"}},
              {"stratum": "tg2", "slots": {"error": "KeyError: x"}}]
    got = S.tg_slot_counts(sample)
    assert got["tg1"] == {"exports": 2, "body": 4, "same_as": 1, "absent": 1, "error": 0}
    assert got["tg2"] == {"exports": 1, "body": 0, "same_as": 0, "absent": 0, "error": 1}
    assert "shape slots of the sampled exports" in S.readout({"tg": {"sample": sample}, "models": {}})


def test_livecodebench_is_listed_not_required():
    """L65: LiveCodeBench's absence is listed, never ERROR; AIME stays required."""
    from bench import stl_recert as S
    assert "livecodebench" in S.OPTIONAL_TEXT_BENCHES and "aime" not in S.OPTIONAL_TEXT_BENCHES
