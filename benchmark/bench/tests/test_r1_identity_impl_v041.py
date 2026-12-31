"""R1 served identity, spec v0.4.1 ("Models and fixtures": Literal-free and Quoted). The designer's contact smoke on
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` found the long fixture's prompt 49 tokens longer in r1: its mlx-vlm source
slice quotes the thinking / tool-call markers, which the release candidate's quoted-special-token fix encodes as text.
Rule 1: every fixture is literal-free for its model. Rule 2: one `quoted` fixture per model, whose served prompt tokens must
equal `recertify_request`'s count for the arm; its reply is a diagnostic. No model, no GPU, no router."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from bench import r1_identity as R
from bench.tests import test_r1_identity_impl_support as T


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return T.make_world(tmp_path_factory.mktemp("r1v041"))


@pytest.fixture(scope="module")
def base(world, tmp_path_factory):
    d = tmp_path_factory.mktemp("v041base")
    out = {}
    for arm in ("today", "r1"):
        assert T.run_arm(world, arm, d / f"{arm}.json")[0] == R.EXIT_OK
        assert T.run_arm(world, arm, d / f"{arm}-task.json", task=True)[0] == R.EXIT_OK
        out[arm] = [d / f"{arm}.json", d / f"{arm}-task.json"]
    return out


def cmp(world, today, r1, out):
    rc = R.cmd_compare(T.compare_args(world, today, r1, out))
    return rc, (json.loads(out.read_text()) if out.exists() else None)


def payload_strings(body):
    """Every client string of a body (messages and tool schemas), image data excluded."""
    out = []

    def walk(x):
        if isinstance(x, str):
            if not x.startswith("data:"):
                out.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(body.get("messages"))
    walk(body.get("tools"))
    return out


def literals_in(fx):
    return sorted({s for t in payload_strings(fx["body"]) for s in T.ADDED if s in t})


def frozen(world_or_doc):
    doc = world_or_doc if "models" in world_or_doc else json.loads(world_or_doc["fixtures"].read_text())
    return {m["model"]: {f["id"]: f for f in m["fixtures"]} for m in doc["models"]}


# ================================================================================================ rule 1: literal-free
def test_rule1_the_long_fixture_drops_source_files_quoting_special_tokens_and_still_reaches_its_length(tmp_path):
    """v0.4.1 rule 1 (Literal-free, long): the mlx-vlm fork carries a file quoting <think> / </think> / <tool_call> /
    </tool_call> 64 times (the contact smoke's case); the long fixture's corpus drops it, the body holds no spelling of the
    model's added tokens, and the slice still reaches its target length."""
    w = T.make_world(tmp_path, literal="some")
    fx = frozen(w)
    for name, by in fx.items():
        long = by["long"]
        assert literals_in(long) == [], name
        assert "quoting.py" in long["literal_filter"]["dropped_files"]
        assert long["prompt_tokens_frozen"] >= long["ctx"] - 64


def test_rule1_bench_items_quoting_a_special_token_are_not_selected(tmp_path):
    """v0.4.1 rule 1 (Literal-free, bench items): math500 items 0..8 quote <|im_end|>; the outcome-independent selection
    draws from the literal-free items only (the same items for every model) and records what it excluded."""
    w = T.make_world(tmp_path, loader_literal={"math500": set(range(9))})
    doc = json.loads(w["fixtures"].read_text())
    sel = doc["selection"]["math500"]
    assert sorted(sel["ids"]) == ["math500/10", "math500/11", "math500/9"] and sel["excluded_literal"] == 9
    for name, by in frozen(doc).items():
        for fid, f in by.items():
            if fid != "quoted":
                assert literals_in(f) == [], (name, fid)


def test_rule1_freeze_refuses_when_a_bench_cannot_be_made_literal_free(tmp_path, capsys):
    """v0.4.1 rule 1: every cjudge item quotes a special token -> freeze refuses (nothing written)."""
    w = T.make_world(tmp_path, freeze=False)
    out = tmp_path / "fx.json"
    rc = R.cmd_freeze(T.freeze_args(w, out), tokenizer_for=T.FakeTokenizer,
                      loader=T.FakeLoader(tmp_path, {"cjudge": set(range(6))}))
    assert rc == R.EXIT_REFUSED and not out.exists() and "literal" in capsys.readouterr().err


def test_rule1_freeze_refuses_when_no_literal_free_long_slice_exists(tmp_path, capsys):
    """v0.4.1 rule 1: every corpus source file quotes a special token -> no literal-free long slice -> freeze refuses."""
    w = T.make_world(tmp_path, literal="all", freeze=False)
    out = tmp_path / "fx.json"
    rc = R.cmd_freeze(T.freeze_args(w, out), tokenizer_for=T.FakeTokenizer, loader=w["loader"])
    assert rc == R.EXIT_REFUSED and not out.exists() and "literal" in capsys.readouterr().err


def test_rule1_freeze_refuses_a_tokenizer_whose_added_tokens_it_cannot_list(world, tmp_path, capsys):
    """v0.4.1 rule 1: the check uses the model's own tokenizer; one that lists no added / special token refuses."""
    class Bare(T.FakeTokenizer):
        def get_added_vocab(self):
            return {}
    rc = R.cmd_freeze(T.freeze_args(world, tmp_path / "fx.json"), tokenizer_for=Bare, loader=world["loader"])
    assert rc == R.EXIT_REFUSED and "added" in capsys.readouterr().err


def test_rule1_spellings_come_from_the_tokenizer_and_its_processor():
    """v0.4.1 rule 1: added vocab, special tokens and the processor's media spellings (`image_token` / `video_token`)."""
    class Tok(T.FakeTokenizer):
        all_special_tokens = ["<|endoftext|>"]
        processor = type("P", (), {"image_token": "<|image|>", "video_token": "<|video|>"})()
    s = R.literal_spellings(Tok())
    assert set(T.ADDED) <= set(s) and {"<|endoftext|>", "<|image|>", "<|video|>"} <= set(s) and s == sorted(s)


def test_rule1_frozen_fixtures_with_a_literal_are_invalid(world):
    """v0.4.1 rule 1 (rows decide): a frozen body carrying a recorded spelling fails the fixtures check."""
    doc = json.loads(world["fixtures"].read_text())
    f = doc["models"][0]["fixtures"][0]
    f["body"]["messages"][-1]["content"] += " <think>"
    f["body_sha256"] = R.sha256_bytes(R.canon(f["body"]))
    assert any("literal" in p for p in R.fixtures_problems(doc))


# ===================================================================================================== rule 2: quoted
def test_rule2_every_model_has_a_quoted_fixture_with_the_expected_counts(world):
    """v0.4.1 rule 2: one `quoted` fixture per model, last in its layout: one short user message quoting every added-token
    spelling, max_tokens 512, not repeated; freeze records recertify_request's counts -- r1: the r1 arm environment's
    new ids; today: the base's fork has no recertify_request, so the r1 environment's today ids (documented as such)."""
    doc = json.loads(world["fixtures"].read_text())
    for m in doc["models"]:
        f = m["fixtures"][-1]
        assert (f["id"], f["kind"], f["max_tokens"], f["repeat"]) == ("quoted", "quoted", 512, False)
        (msg,) = f["body"]["messages"]
        assert msg["role"] == "user" and all(s in msg["content"] for s in T.ADDED)
        base = len(json.dumps(f["body"]["messages"])) // 4 + 1
        assert f["expected_prompt_tokens"] == {"today": base, "r1": base + T.QUOTED_EXTRA}
        # v0.4.2 (Sol 7): each source is a record bound to the arm that computed the count
        assert (f["expected_source"]["today"]["arm"], f["expected_source"]["today"]["field"]) == ("r1", "today_ids")
        assert (f["expected_source"]["r1"]["arm"], f["expected_source"]["r1"]["field"]) == ("r1", "new_ids")
    assert set(doc["recertify_arms"]) == {"today", "r1"}


def test_rule2_freeze_refuses_when_the_r1_arm_has_no_recertify_request(world, tmp_path, capsys):
    """v0.4.1 rule 2: the expected counts come from the r1 environment; without recertify_request there, freeze refuses."""
    rc = R.cmd_freeze(T.freeze_args(world, tmp_path / "fx.json", recertify_factory=None), tokenizer_for=T.FakeTokenizer,
                      loader=world["loader"], recertify=lambda arm, wt, hf, body: None)
    assert rc == R.EXIT_REFUSED and "recertify_request" in capsys.readouterr().err


def test_rule2_the_probe_runs_recertify_request_in_the_arm_environment(tmp_path):
    """v0.4.1 rule 2: the real seam runs the arm worktree's own interpreter, finds `recertify_request` in its mlx_vlm and
    reports the two id counts; an mlx_vlm without one (the base's fork) gives None."""
    # v0.4.2 (Sol 7): a real `<arm>/.venv` whose mlx_vlm lies in `<arm>/src/mlx-vlm` (a symlinked foreign interpreter
    # and a package outside src/ now refuse)
    wt = tmp_path / "arm"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(wt / ".venv")], check=True, capture_output=True)
    pkg = wt / "src" / "mlx-vlm"
    (pkg / "mlx_vlm").mkdir(parents=True)
    (pkg / "mlx_vlm" / "__init__.py").write_text("")
    (site,) = (wt / ".venv" / "lib").glob("python*/site-packages")
    (site / "r1id_test.pth").write_text(str(pkg) + "\n")
    (pkg / "mlx_vlm" / "recert.py").write_text(
        "def recertify_request(body, model_dir, *, prefix_policy=False):\n"
        "    assert model_dir == 'org/Example-Test-Model' and body['messages']\n"
        "    return {'today_ids': [1, 2, 3], 'new_ids': [1, 2, 3, 4, 5]}\n")
    body = {"messages": [{"role": "user", "content": "x"}]}
    r = R.recertify_probe("r1", wt, "org/Example-Test-Model", body)
    assert (r["today_ids"], r["new_ids"], r["module"]) == (3, 5, "mlx_vlm.recert")
    (pkg / "mlx_vlm" / "recert.py").unlink()
    assert R.recertify_probe("today", wt, "org/Example-Test-Model", body) is None


def test_rule2_quoted_prompt_tokens_at_the_expected_counts_are_identical(world, base, tmp_path):
    """v0.4.1 rule 2: r1's quoted prompt is QUOTED_EXTRA tokens longer, exactly as recertify_request expects: no input
    change, no difference, IDENTICAL; the quoted fixture is never an axis."""
    rc, v = cmp(world, base["today"], base["r1"], tmp_path / "v.json")
    assert rc == R.EXIT_OK and v["overall"] == "IDENTICAL"
    for name, m in v["models"].items():
        assert m["verdict"] == "IDENTICAL" and m["quoted"]["status"] == "PASS"
        assert "quoted" not in m["input_changes"] and "quoted" not in m["axes"]
        assert "quoted" not in m["carry_over"]["axes"] and m["carry_over"]["decision"] is True
        assert m["quoted"]["arms"]["r1"]["prompt_tokens"] == m["quoted"]["arms"]["today"]["prompt_tokens"] + T.QUOTED_EXTRA


def test_rule2_a_quoted_count_off_the_expectation_is_different_quoted_encoding(world, base, tmp_path):
    """v0.4.1 rule 2: r1's quoted prompt one token short of recertify_request's new-id count -> DIFFERENT
    (`quoted-encoding`), with no fixture difference listed."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"quoted_extra": T.QUOTED_EXTRA - 1})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert rc == R.EXIT_DIFFERENT and m["verdict"] == "DIFFERENT" and m["reasons"] == ["quoted-encoding"]
    assert m["differing"] == [] and m["quoted"]["status"] == "MISMATCH" and m["quoted"]["arms"]["r1"]["match"] is False
    assert m["carry_over"]["decision"] is False


def test_rule2_the_quoted_reply_is_a_diagnostic_never_part_of_identical(world, base, tmp_path):
    """v0.4.1 rule 2: the quoted reply differing across arms is reported, not a difference."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"flip": {(T.TEXT, "quoted")}})[0] == R.EXIT_OK
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert m["verdict"] == "IDENTICAL" and m["differing"] == []
    assert m["quoted"]["diagnostic"]["digests_equal"] is False
    assert set(m["quoted"]["diagnostic"]["fields_differing"]) == {"reasoning_sha256", "content_sha256"}


def test_rule2_the_quoted_row_never_counts_for_determinism_or_preconditions(world, base, tmp_path):
    """v0.4.1 rule 2: a cache hit on the quoted request (the text model's last process-1 request, index 16) does not make
    the model INCONCLUSIVE or withhold determinism from an unrepeated difference."""
    assert T.run_arm(world, "r1", tmp_path / "r1.json", models=T.TEXT,
                     knobs={"cached_at": 16, "flip": {(T.TEXT, "mbppplus-2")}})[0] == R.EXIT_OK
    rec = json.loads((tmp_path / "r1.json").read_text())
    assert rec["models"][0]["processes"][0]["rows"][16]["fixture"] == "quoted"
    rc, v = cmp(world, [base["today"][0]], [tmp_path / "r1.json"], tmp_path / "v.json")
    m = v["models"][T.TEXT]
    assert m["verdict"] == "DIFFERENT" and [(d["fixture"], d["attributed"]) for d in m["differing"]] == [("mbppplus-2", True)]
    assert m["preconditions"] == [] and m["quoted"]["preconditions"]


def test_rule2_compare_refuses_counts_from_arms_other_than_the_proven_ones(world):
    """v0.4.1 rule 2: the expected counts must come from the proven arm heads, and exist for both compared arms."""
    doc = json.loads(world["fixtures"].read_text())
    proof = json.loads(world["proof"].read_text())
    assert R.quoted_expectation_problems(doc, proof, ["today", "r1"]) == []
    doc["recertify_arms"]["r1"]["head"] = "0" * 40
    assert any("proven" in p for p in R.quoted_expectation_problems(doc, proof, ["today", "r1"]))
    assert any("r1-sp" in p for p in R.quoted_expectation_problems(doc, proof, ["today", "r1-sp"]))
