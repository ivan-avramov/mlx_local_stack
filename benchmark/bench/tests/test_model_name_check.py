"""The changed-lines model-name checker (`bench.modelnames`) — O24.

WHY A CHANGED-LINES CHECK AND NOT A REPO-WIDE ONE. AGENTS.md requires the full registry name in
reports, results, docs AND commits. Enforcement did not match: `test_docs_full_model_names.py` covers
only `docs/*.md` and only one two-word shorthand, so bare shorthand reached 4 of 5 commit messages in
a single session after the rule had been flagged. But a repo-wide assertion is not available either —
measured 2026-08-16 there are ~300 pre-existing sites (AGENTS.md 23, lab-notebook 156,
campaign-queue 86, open-questions 30, campaign-results 11). A test that fails on all of them gets
disabled, which is strictly worse than a narrow one that passes.

So the unit of enforcement is the ADDED LINE and the COMMIT MESSAGE: new violations are blocked, the
historical narrative is left alone, and the check converges as files are touched.

THE FALSE-POSITIVE CASES ARE THE WHOLE DESIGN PROBLEM. Every banned shorthand is also a SUBSTRING of
a legal registry name (`gemma` in `gemma-4-31B-it-qat-6bit`, `8bit` in `Qwen3.6-27B-MLX-8bit`,
`qat-6bit` in `gemma-4-31B-it-qat-6bit`, `Distill` in `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`). A
checker that flags those is one that gets switched off within a day, so each pattern is anchored to
reject the legal form.
"""
import pytest

from bench import modelnames as MN


@pytest.mark.parametrize("path,text", [
    ("benchmark/results/example/run.manifest.json", '  "reasoning_effort": "low",'),
    ("main_models.yaml", "    reasoning_effort: low"),
    ("main_models.yaml", "    reasoning_effort: 'low'"),
])
def test_effort_value_is_not_a_model_reference(path, text):
    assert MN.violations(text, path=path) == []
    assert MN.violations(text + ' # Ornith', path=path)


@pytest.mark.parametrize("path,text", [
    ("docs/notes.md", '"reasoning_effort": "low"'),
    ("benchmark/results/example/run.score.json", '"reasoning_effort": "low"'),
    ("main_models.yaml", "reasoning_effort: Ornith"),
    ("main_models.yaml", "reasoning_effort: low # Ornith"),
    ("benchmark/results/example/run.manifest.json", '"model": "low"'),
])
def test_effort_exemption_does_not_hide_model_references(path, text):
    assert MN.violations(text, path=path)


# ------------------------------------------------------------------ it catches the real thing
@pytest.mark.parametrize("text", [
    "Nemotron ifeval n=200 completed",
    "Ornith wins every latency statistic",
    "the distill forfeits nothing to truncation",
    "gemma cannot be compared at a matched budget",
    "the MoE is faster",
    "the OptiQ recalls where QAT does not",
    "qat-6bit scored 90%",
    "the 8bit variant was the ceiling",
    # generalisation cases: these defeated the original blocklist entirely
    "the Lightning model beat the others",
    "Qwen3.6-27B was faster",          # AMBIGUOUS across four registry variants
    "the 30B-A3B candidate",
    "the 35B",
    "the uniform-4bit arm",
    "the Opus-Distill",
    "gemma-4 was slower",              # partial: two registry variants
    "the hybrid MoE candidate",
    "the qat model",
])
def test_flags_bare_shorthand(text):
    assert MN.violations(text), f"should have flagged: {text!r}"


# -------------------------------------------------- it does NOT fire on the legal registry names
@pytest.mark.parametrize("text", [
    "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit ifeval n=200",
    "Ornith-1.0-35B-mlx-uniform-4bit wins every latency statistic",
    "Qwen3.6-27B-Opus-Distill-OptiQ-4bit forfeits nothing",
    "gemma-4-31B-it-qat-6bit vs gemma-4-26B-A4B-it-OptiQ-4bit",
    "gemma-4-26B-A4B-it-QAT-MLX-4bit is the lmstudio MoE package",
    "Qwen3.6-27B-MLX-8bit and Qwen3.6-27B-UD-MLX-6bit-kv16",
    "benchmark/results/gemma-4-31b-it-6bit/mbppplus.score.json",
    "caslca/Ornith-1.0-35B-mlx-uniform-4bit",
    "mlx-community/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit",
    # ordinary technical prose about a CLASS, which the rule does not govern
    "the 4-bit quantization reduces memory",
    "the MoE architecture routes 8 of 256 experts",
    "the diff format requires byte-exact matching",
    "prefill TTFT and decode tok/s are reported separately",
    "the docker container exited with code 1",
    "the M5 Max worker has 64GB and the M4 Pro 48GB",
])
def test_does_not_flag_full_names(text):
    assert MN.violations(text) == [], f"false positive on a legal name: {text!r}"


def test_allow_marker_lets_the_rule_document_itself():
    """AGENTS.md's own enumerated ban-list, and this test file, must remain editable.

    Without an escape the checker would forbid every line that NAMES a banned form, so the rule
    could never be written down. The marker is verbose enough not to be typed by accident and
    greppable (`git grep -n allow-shorthand`) so overuse is auditable.
    """
    assert MN.violations("banned: bare Ornith and gemma  <!-- allow-shorthand -->") == []
    assert MN.violations("banned: bare Ornith and gemma") != []


def test_the_pinned_off_registry_fixture_is_data_not_prose():
    """P518 / C246: `benchmark/bench/tests/fixtures/p426_off/` holds a sha256-pinned, byte-for-byte copy of a committed
    `main_models.yaml` and seeding test; it cannot carry markers without breaking its pin, and its content was already
    committed as the registry. A registry-like fixture anywhere else stays checked."""
    line = '+    display_name: "Ornith-1.0-35B (256K agentic, MoE)"\n'
    pinned = "+++ b/benchmark/bench/tests/fixtures/p426_off/main_models.yaml\n@@ -0,0 +1,1 @@\n" + line
    assert MN.diff_violations(pinned) == []
    other = "+++ b/benchmark/bench/tests/fixtures/some_registry.yaml\n@@ -0,0 +1,1 @@\n" + line
    assert MN.diff_violations(other) != []
    lookalike = "+++ b/benchmark/bench/tests/fixtures/p426_off_extra/main_models.yaml\n@@ -0,0 +1,1 @@\n" + line
    assert MN.diff_violations(lookalike) != []


def test_the_m76_b3_registry_fixtures_are_data_not_prose():
    """C341 (as C246): the four sha256-pinned arm registry copies under `fixtures/m76_b3_fe/` are data; a lookalike stays checked."""
    line = '+    display_name: "Ornith-1.0-35B (256K agentic, MoE)"\n'
    for arm in ("n16", "x", "v", "xo"):
        fixture = f"+++ b/benchmark/bench/tests/fixtures/m76_b3_fe/{arm}_main_models.yaml\n@@ -0,0 +1,1 @@\n" + line
        assert MN.diff_violations(fixture) == []
    for other in ("m76_b3_fe/y_main_models.yaml", "m76_b3_fe/notes.md", "m76_b3_fe_x/x_main_models.yaml"):
        assert MN.diff_violations(f"+++ b/benchmark/bench/tests/fixtures/{other}\n@@ -0,0 +1,1 @@\n" + line) != [], other


def test_this_module_and_its_test_are_exempt_by_path():
    """A file that DEFINES the patterns must be able to contain them.

    Learned the hard way: the first commit of the checker was blocked by the checker, 62 times,
    because its docstring and fixtures necessarily name every banned form. Exempting the two files
    by path beats ~60 inline markers that would bury the code.
    """
    diff = ("+++ b/benchmark/bench/tests/test_model_name_check.py\n"
            "@@ -1 +1 @@\n"
            "+    \"Nemotron and Ornith and gemma\",\n")
    assert MN.diff_violations(diff) == []
    # ...but an ordinary file with the same content is still caught.
    other = ("+++ b/docs/notes.md\n"
             "@@ -1 +1 @@\n"
             "+    Nemotron and Ornith and gemma\n")
    assert MN.diff_violations(other) != []


def test_generated_paths_cover_every_configgen_target():
    """A new generated config must not silently become uncommittable.

    Generated files carry the registry's human-facing `display_name` labels, which are UI text and
    not identifiers, so they are exempt. If someone adds a configgen target without adding it here,
    the first commit that regenerates it gets blocked for content it does not control — so this
    fails loudly instead.
    """
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(MN.__file__).resolve().parents[2]))
    from configgen.targets import BENCH_TARGETS, TARGETS

    declared = set(MN.GENERATED_PATHS)
    emitted = set()
    for _n, _e, dest in [*TARGETS, *BENCH_TARGETS]:
        emitted.update(dest.values() if isinstance(dest, dict) else [dest])
    assert emitted <= declared, f"configgen targets missing from GENERATED_PATHS: {emitted - declared}"


def test_a_family_reference_is_not_an_under_specified_instance():
    """"the gemma-4 family" names a GROUP on purpose — there is no single full name to substitute.

    Same class-vs-instance distinction the category rule already makes. Without this, any doc
    discussing a model family becomes uncommittable, which is how a checker earns a --no-verify
    habit.
    """
    assert MN.violations("the gemma-4 family shares a tokenizer") == []
    assert MN.violations("across the Qwen3.6-27B family") == []
    # ...but naming one member incompletely is still a violation.
    assert MN.violations("gemma-4 was slower") != []


def test_a_number_is_not_a_model_shorthand():
    """`"temperature": 1.0` was flagged, because 1.0 is a segment of a real model name.

    That would have fired on essentially every sampling change in the repo — the kind of
    false positive that gets a pre-commit hook deleted rather than fixed.
    """
    for text in ['"temperature": 1.0', '"top_p": 0.95', "effective_bits 4.9835",
                 "opencode 1.18.15", "mlx-optiq 0.4.21"]:
        assert MN.violations(text) == [], f"false positive on a number: {text!r}"


def test_does_not_flag_run_tags():
    """Run tags like m1f-distill-java are provenance labels, not model references."""
    assert MN.violations("m1f-distill-java and m1g-distill-java recovered 21 cases") == []
    assert MN.violations("archived as .t03 / .t04 rungs") == []


# ------------------------------------------------------------------------ diff mode
def test_staged_diff_checks_only_ADDED_lines():
    """Removing a shorthand must never be blocked — otherwise cleanup commits are impossible."""
    diff = (
        "diff --git a/x.md b/x.md\n"
        "--- a/x.md\n"
        "+++ b/x.md\n"
        "@@ -1,2 +1,2 @@\n"
        "-Ornith is the runner-up\n"
        "+Ornith-1.0-35B-mlx-uniform-4bit is the runner-up\n"
    )
    assert MN.diff_violations(diff) == []


def test_staged_diff_flags_an_added_violation_with_its_file_and_line():
    diff = (
        "diff --git a/docs/x.md b/docs/x.md\n"
        "--- a/docs/x.md\n"
        "+++ b/docs/x.md\n"
        "@@ -10,0 +11,1 @@\n"
        "+Nemotron beat both winners\n"
    )
    v = MN.diff_violations(diff)
    assert len(v) == 1
    assert v[0].path == "docs/x.md"
    assert v[0].line == 11, "must report the NEW-file line number so it is clickable"
    assert "Nemotron" in v[0].text


def test_diff_header_lines_are_not_themselves_violations():
    """`+++ b/gemma-4-...` style headers start with '+' but are not content."""
    diff = ("diff --git a/gemma.md b/gemma.md\n"
            "--- a/gemma.md\n"
            "+++ b/gemma.md\n"
            "@@ -1 +1 @@\n"
            "+all clear here\n")
    assert MN.diff_violations(diff) == []


# ------------------------------------------------------------------------ commit-message mode
def test_commit_message_comments_are_ignored():
    msg = ("feat(bench): use the full name Ornith-1.0-35B-mlx-uniform-4bit\n"
           "\n"
           "# Please enter the commit message. Lines starting with '#' are ignored.\n"
           "# On branch main -- Ornith would be a violation if comments counted\n")
    assert MN.message_violations(msg) == []


def test_commit_message_body_is_checked():
    msg = "fix(bench): something\n\nOrnith vs Nemotron on ifeval\n"
    v = MN.message_violations(msg)
    assert len(v) == 2, f"expected both shorthands, got {v}"


def test_verbose_commit_diff_is_ignored():
    """`git commit -v` appends the diff below a scissors line; it is not the author's prose."""
    msg = ("fix: x\n\n"
           "# ------------------------ >8 ------------------------\n"
           "diff --git a/x.md b/x.md\n"
           "+Ornith was here\n")
    assert MN.message_violations(msg) == []


def test_attribution_trailers_are_ignored():
    """A `Co-Authored-By:` trailer names a person or tool, never a campaign model — and one of
    those names collides with a registry segment: `Claude Opus 5` contains `Opus`, a segment of
    `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`. Measured, not hypothetical: this blocked a real commit,
    and since the trailer is mandatory on every commit here, it blocked ALL of them.
    """
    msg = ("fix(repo): something real\n\n"
           "Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>\n")
    assert MN.message_violations(msg) == []


def test_a_trailer_does_not_launder_prose():
    """Only recognised attribution trailers are skipped — a shorthand elsewhere still fails, so
    the exemption cannot be used to smuggle a model reference past the check."""
    msg = ("fix: x\n\nOrnith regressed\n\n"
           "Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>\n")
    assert len(MN.message_violations(msg)) == 1


def test_result_row_jsonl_content_is_DATA_not_prose():
    """Model-generated row content must never trip the name check: rows under
    benchmark/results/**.jsonl carry arbitrary model output (a row containing the
    word 'static' blocked the mbppplus arm commit, 2026-08-19). Manifests and
    score files in the same tree remain checked."""
    from bench import modelnames as M
    row_diff = (
        "diff --git a/benchmark/results/SomeModel-4bit/mbppplus.t0.6.jsonl b/benchmark/results/SomeModel-4bit/mbppplus.t0.6.jsonl\n"
        "+++ b/benchmark/results/SomeModel-4bit/mbppplus.t0.6.jsonl\n"
        "@@ -0,0 +1 @@\n"
        '+{"id": "Mbpp/780", "content": "use a static variable for the distill"}\n'
    )
    assert M.diff_violations(row_diff) == []
    manifest_diff = (
        "diff --git a/benchmark/results/SomeModel-4bit/mbppplus.t0.6.manifest.json b/benchmark/results/SomeModel-4bit/mbppplus.t0.6.manifest.json\n"
        "+++ b/benchmark/results/SomeModel-4bit/mbppplus.t0.6.manifest.json\n"
        "@@ -0,0 +1 @@\n"
        '+{"note": "the distill run"}\n'
    )
    assert M.diff_violations(manifest_diff) != []
    # bfcl_eval writes its row files as result/**/BFCL_v4_*_result.json (not .jsonl);
    # same DATA-not-prose rule (a row value "static" blocked the M18 data commit,
    # 2026-08-24). bfcl.json + score/ in the same tree are our metadata, still checked.
    bfcl_row_diff = (
        "diff --git a/benchmark/results/SomeModel-4bit/bfcl_fc/result/SomeModel-4bit/non_live/BFCL_v4_parallel_multiple_result.json b/benchmark/results/SomeModel-4bit/bfcl_fc/result/SomeModel-4bit/non_live/BFCL_v4_parallel_multiple_result.json\n"
        "+++ b/benchmark/results/SomeModel-4bit/bfcl_fc/result/SomeModel-4bit/non_live/BFCL_v4_parallel_multiple_result.json\n"
        "@@ -0,0 +1 @@\n"
        '+{"id": "parallel_multiple_184", "result": [{"analyze_structure": "{\\"mode\\": \\"static\\"}"}]}\n'
    )
    assert M.diff_violations(bfcl_row_diff) == []
    # EvalPlus grader output (*_samples_eval_results.json) embeds the model's SOLUTION
    # code — same DATA-not-prose rule (a `low` variable in a binary search blocked the
    # S2b mbpp data commit, 2026-09-07, once the -LOW registry entries made `low` a
    # name fragment). The .score.json / .manifest.json beside it stay checked.
    eval_results_diff = (
        "diff --git a/benchmark/results/SomeModel-4bit/mbppplus.m24_samples_eval_results.json b/benchmark/results/SomeModel-4bit/mbppplus.m24_samples_eval_results.json\n"
        "+++ b/benchmark/results/SomeModel-4bit/mbppplus.m24_samples_eval_results.json\n"
        "@@ -0,0 +1 @@\n"
        '+{"eval": {"Mbpp/793": [{"solution": "def last(arr):\\n    low, high = 0, 1\\n    static = distill", "plus_status": "pass"}]}}\n'
    )
    assert M.diff_violations(eval_results_diff) == []
    bfcl_score_diff = (
        "diff --git a/benchmark/results/SomeModel-4bit/bfcl_fc/bfcl.json b/benchmark/results/SomeModel-4bit/bfcl_fc/bfcl.json\n"
        "+++ b/benchmark/results/SomeModel-4bit/bfcl_fc/bfcl.json\n"
        "@@ -0,0 +1 @@\n"
        '+{"note": "the distill run"}\n'
    )
    assert M.diff_violations(bfcl_score_diff) != []


@pytest.mark.parametrize("text", [
    "judges: Claude Opus 5.5 (blind-judge) + GPT-5.6 Sol High",
    "family 1: Claude Opus 5.5 via Claude Code",
    "the model id claude-opus-5-5 is recorded per verdict",
    "Claude Fable 5.1 and Claude Sonnet 5.5 reviewed it",
    "model id claude-fable-5-1",
])
def test_a_vendor_qualified_external_model_is_not_local_shorthand(text):
    """P435: the panel / reviewer models (C206 / C207) are named by their vendor's full name; `Opus` and `Fable` are also
    segments of local registry names, so the vendor-qualified form must pass and the bare word must not."""
    assert MN.violations(text) == []


@pytest.mark.parametrize("text", [
    "the Opus judge disagreed",
    "Fable regressed on Math500",
    "Claude preferred the Opus-Distill output",
])
def test_the_vendor_exemption_does_not_launder_a_bare_segment(text):
    assert len(MN.violations(text)) == 1


def test_harvested_wave1_evidence_is_DATA_not_prose():
    """P437: `benchmark/results/p426/wave1/**` holds verbatim, sha-manifested copies (the served registry, receipts, logs) — a
    shorthand inside them cannot be reworded without breaking the manifest. Prose next to them stays checked."""
    diff = ("+++ b/benchmark/results/p426/wave1/run/registry-on.yaml\n@@ -0,0 +1 @@\n+# Distill = strongest single-shot\n"
            "+++ b/benchmark/results/p426/README.md\n@@ -0,0 +1 @@\n+Distill regressed\n")
    found = MN.diff_violations(diff)
    assert [v.path for v in found] == ["benchmark/results/p426/README.md"]


@pytest.mark.parametrize("path", [
    "benchmark/results/p426/wave2/tg1-p426-off-s1.a1/receipt.json",
    "benchmark/results/p426/wave2/tg1-p426-on-pilot.a2/s1/x.manifest.json",
    "benchmark/results/p426/wave2/run/v8_base.json",
    "benchmark/results/p426/wave2/pairs/pilot__off-a1__on-a1.json",
    "benchmark/results/p426/wave2.v8-af0711cf/tg1-p426-off-pilot.a1/pilot/x.manifest.json",
    "benchmark/results/p426/wave2.v8-af0711cf/run/sequence.json",
])
def test_harvested_wave2_records_are_DATA_not_prose_P601(path):
    """P601: a Wave-2 harvest (B2 spec 11, the P437 harvest) publishes verbatim, sha-manifested records — attempt directories, the
    run records, the pair dossiers — in `wave2/` or a `wave2.<label>/` namespace (P600); a model directory inventory inside them
    (`optiq/metadata.json`) cannot be reworded. Prose and scripts beside them stay checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"optiq/metadata.json\": \"bfaba2b3\"\n"
            "+++ b/benchmark/results/p426/wave2/make_historical_walls.py\n@@ -0,0 +1 @@\n+# optiq regressed\n"
            "+++ b/benchmark/results/p426/wave2.v8-af0711cf/README.md\n@@ -0,0 +1 @@\n+optiq regressed\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/p426/wave2.v8-af0711cf/README.md",
                                               "benchmark/results/p426/wave2/make_historical_walls.py"]


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/wave2/tg1-m76-n16-s1.a1/receipt.json",
    "benchmark/results/m76/wave2/tg1-m76-x-pilot.a2/pilot/x.manifest.json",
    "benchmark/results/m76/wave2/run/v8_base.json",
    "benchmark/results/m76/wave2/pairs/pilot__n16-a1__x-a2.json",
    "benchmark/results/m76/wave2.tg2/tg2-m76-n16-pilot.a1/receipt.json",
    "benchmark/results/m76/wave2.tg2/run/sequence.json",
])
def test_harvested_m76_kv_wave2_records_are_DATA_not_prose_S26_P16(path):
    """S26-P16: the KV lever's Wave-2 harvest (M76 B3 / B4b-1) publishes the same verbatim records under `benchmark/results/m76/wave2/`
    and `wave2.tg2/` (attempt directories `tg1-m76-…` / `tg2-m76-…`, run records, pair dossiers); the model directory inventory
    (`optiq/metadata.json`) in them blocked the first real Wave 2 data commit. Prose beside them stays checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"optiq/metadata.json\": \"bfaba2b3\"\n"
            "+++ b/benchmark/results/m76/wave2/README.md\n@@ -0,0 +1 @@\n+optiq regressed\n"
            "+++ b/benchmark/results/m76/wave2.tg2/notes.md\n@@ -0,0 +1 @@\n+optiq regressed\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/m76/wave2.tg2/notes.md", "benchmark/results/m76/wave2/README.md"]


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/panel/A2/claude-opus-5-5/batch00/p0000.md",
    "benchmark/results/m76/panel/A1/cursor:gpt-5.6-sol-high/batch05/p0233.md",
    "benchmark/results/m76/panel/A7-s1/claude-opus-5-5/batch03/p0031.verdict.json",
    "benchmark/results/p426/panel/claude-opus-5-5/batch00/p0001.md",
])
def test_frozen_panel_packets_and_verdicts_are_DATA_not_prose_S26_P16b(path):
    """S26-P16b: a frozen panel packet is the verbatim pair of model answers a judge sees ("the uniform distribution", "the quantized
    model"); a verdict is verbatim judge output. Both are data. The panel's README_JUDGE.md / FROZEN.json stay checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+average over the uniform distribution; is the quantized model the same?\n"
            "+++ b/benchmark/results/m76/panel/A2/README_JUDGE.md\n@@ -0,0 +1 @@\n+optiq regressed\n")  # allow-shorthand: the test names the banned forms
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/m76/panel/A2/README_JUDGE.md"]


@pytest.mark.parametrize("path", ["benchmark/results/m76/panel/A7-s1/FROZEN.json", "benchmark/results/m76/panel/A2/manifest.jsonl"])
def test_a_panel_members_generated_frozen_record_is_DATA_S26_P16c(path):
    """S26-P16c: FROZEN.json (sha-bound, generated; it embeds every item's task prompt verbatim) and manifest.jsonl are data;
    README_JUDGE.md stays checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"prompt\": \"a static method on the quantized model\"\n"
            "+++ b/benchmark/results/m76/panel/A2/README_JUDGE.md\n@@ -0,0 +1 @@\n+optiq regressed\n")  # allow-shorthand: the test names the banned forms
    assert sorted({v.path for v in MN.diff_violations(diff)}) == ["benchmark/results/m76/panel/A2/README_JUDGE.md"]


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/panel/A2/notes/extra/batch0/p0.md",
    "benchmark/results/m76/panel/notes/batch00/p0000.md",
    "benchmark/results/m76/panel/A2/claude-opus-5-5/batch00/summary.md",
])
def test_panel_lookalike_paths_stay_checked_S26_P16b(path):
    """S26-P16b cold read (Sol P1): only the writer's <member>/<judge>/batchNN/pNNNN.* layout is data; lookalikes stay checked."""
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+average over the uniform distribution\n"
    assert {v.path for v in MN.diff_violations(diff)} == {path}


@pytest.mark.parametrize("text", [
    "--production-ref (default the 7207179b pin) names the production tree",
    "the 0b603d03 head carries B1",
    "rebased onto the 952d4f6b sync",
])
def test_a_git_sha_is_not_a_model_size(text):
    """A short / full git sha ending in `b` (`7207179b`) read as a size like `27B` and blocked a fork push (2026-10-23)."""
    assert MN.violations(text) == []


def test_a_real_size_stand_in_is_still_flagged():
    assert len(MN.violations("the 27B model regressed")) == 1


@pytest.mark.parametrize("path", [
    "benchmark/results/p426/panel/cursor:gpt-5.6-sol-high/batch00/p0050.verdict.json",
    "benchmark/results/p426/panel/claude-opus-5-5/batch03/p0021.verdict.json",
    "benchmark/results/p426/panel/cursor:gpt-5.6-sol-high/batch03/p0064.failed.txt",
])
def test_panel_verdicts_are_DATA_not_prose_P613(path):
    """P613 step 3: a judge's verdict is verbatim model OUTPUT bound to its packet; a code word in a rationale ('static', a Go /
    C keyword) cannot be reworded without tampering with the verdict. The frozen set (FROZEN.json, manifest.jsonl, the
    packets) and prose beside it stay checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+{{\"choice\": \"A\", \"rationale\": \"a static helper\"}}\n"
            "+++ b/benchmark/results/p426/panel/FROZEN.json\n@@ -0,0 +1 @@\n+\"note\": \"static\"\n")
    found = MN.diff_violations(diff)
    assert [v.path for v in found] == ["benchmark/results/p426/panel/FROZEN.json"]


@pytest.mark.parametrize("path", [
    "docs/reviews/p475s1/change-round1-glm.md",
    "docs/reviews/p475s1/change-round2-sol.md",
    "docs/reviews/p642/opinion-sol.md",
    "docs/reviews/p613-step4/verify-glm.md",
    "docs/reviews/p613-step4/panel-sol.md",
    "docs/reviews/p475s1/tw-d2-report.md",
    "docs/reviews/p475s1/impl-report.md",
])
def test_verbatim_review_outputs_are_DATA_not_prose_P650(path):
    """P650 / C293: a panel member's or helper's raw report is verbatim model OUTPUT; an ordinary word ('static', 'low',
    'the quantized') cannot be reworded without tampering with the record. The designer's own files beside it stay checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+a static helper at low cost; the quantized arms\n"
            "+++ b/docs/reviews/p475s1/dispositions.md\n@@ -0,0 +1 @@\n+a static helper\n")
    found = MN.diff_violations(diff)
    assert [v.path for v in found] == ["docs/reviews/p475s1/dispositions.md"]


@pytest.mark.parametrize("path", [
    "docs/reviews/p475s1/dispositions.md",
    "docs/reviews/p475s1/notes.md",
    "docs/reviews/change-round1-glm.md",            # not inside an item directory
    "docs/reviews/p475s1/sub/change-round1-glm.md",  # nested
    "docs/specs/p475s1/change-round1-glm.md",
    "docs/reviews/p475s1/change-round1-glm.txt",
])
def test_the_review_output_exemption_is_narrow_P650(path):
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+a static helper\n"
    assert [v.path for v in MN.diff_violations(diff)] == [path]


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/carry-over-s34/requests.json",
    "benchmark/results/m76/carry-over-s34/old.json",
    "benchmark/results/m76/carry-over-s34/new.json",
    "benchmark/results/m76/carry-over-s34/compare.txt",
    "benchmark/results/m76/carry-over-s34/smoke.json",
])
def test_the_s34_carry_over_records_are_DATA_not_prose_S34_P18(path):
    """S34-P18: the carry-over's frozen requests quote source code verbatim (mlx-vlm blobs: `opus`, `low`, `static`, `Gemma`
    blocked the first commit) and its arm records / comparison hold model output — data, as the other verbatim records.
    The README beside them stays checked; this rule adds no other exemption."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"content\": \"Here is some code: x = low; static int opus\"\n"
            "+++ b/benchmark/results/m76/carry-over-s34/README.md\n@@ -0,0 +1 @@\n+optiq regressed\n"
            "+++ b/benchmark/results/m76/carry-over-s34/notes.json\n@@ -0,0 +1 @@\n+\"optiq regressed\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/m76/carry-over-s34/README.md",
                                               "benchmark/results/m76/carry-over-s34/notes.json"]


@pytest.mark.parametrize("path", [
    "benchmark/results/m87/s1/s40/i2-schedule.json",
    "benchmark/results/m87/s1/s40/i3-capacity.json",
    "benchmark/results/m87/s1/s40/i3b-new2.json",
    "benchmark/results/m87/s1/preview-s41/i3p-new2.json",
    "benchmark/bench/tests/fixtures/m87_s1_s40_capacity_two_B_t1.json",
])
def test_the_m87_s1_served_records_are_DATA_not_prose_L39(path):
    """L39: the M87 stage 1 I2 schedule and I3 capacity roster quote mlx-vlm source verbatim (the corpus), and the I3 records
    hold model output; the fixture is one I3 row copied verbatim. Data, as the other verbatim records. Prose and any other
    file beside them stay checked; this rule adds no other exemption."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"content\": \"the 6bit variant\"\n"
            "+++ b/benchmark/results/m87/s1/s40/README.md\n@@ -0,0 +1 @@\n+the 6bit variant\n"
            "+++ b/benchmark/results/m87/s1/s40/notes.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/m87/s1/s40/README.md",
                                               "benchmark/results/m87/s1/s40/notes.json"]


@pytest.mark.parametrize("path", [
    "benchmark/results/m87/s1/s41/i2-schedule.json",
    "benchmark/results/m87/s1/s41/i3-capacity.json",
    "benchmark/results/m87/s1/s41/i3-new1.json",
    "benchmark/results/m87/s1/s41/i3-new2.json",
    "benchmark/results/m87/s1/s41/i2-old.json",
    "benchmark/results/m87/s1/s41/i2-new1.json",
    "benchmark/results/m87/s1/s41/i2-new2.json",
    "benchmark/results/m87/s1/s41/i2-new4.json",
])
def test_the_m87_s1_s41_certified_records_are_DATA_not_prose_L48(path):
    """L48: the certified S41 run's schedule / roster (the corpus) and its I2 / I3 records (model output) are data, as L40's
    S40 records. Prose and any other file beside them stay checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"content\": \"the 6bit variant\"\n"
            "+++ b/benchmark/results/m87/s1/s41/S41.md\n@@ -0,0 +1 @@\n+the 6bit variant\n"
            "+++ b/benchmark/results/m87/s1/s41/i2-verdict.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == ["benchmark/results/m87/s1/s41/S41.md",
                                               "benchmark/results/m87/s1/s41/i2-verdict.json"]


# ---- S35-P9 (Sol P28 of W1's verify): the A/A panel (`m76/panel.aa/<AA member>/…`, S34-P5) holds the same verbatim packets,
# verdicts and generated records as the V − X panel; only the six pre-registered member ids, the writer's layout only.
_AA = "benchmark/results/m76/panel.aa"


@pytest.mark.parametrize("path", [
    f"{_AA}/AA-A7-x-s1s2/claude-opus-5-5/batch00/p0000.md",
    f"{_AA}/AA-A7-v-s2s3/cursor:gpt-5.6-sol-high/batch02/p0041.md",
    f"{_AA}/AA-A8-x-s1s2/claude-opus-5-5/batch01/p0012.verdict.json",
    f"{_AA}/AA-A8-v-s1s2/cursor:gpt-5.6-sol-high/batch00/p0003.failed.txt",
    f"{_AA}/AA-A7-x-s2s3/FROZEN.json",
    f"{_AA}/AA-A7-v-s1s2/manifest.jsonl",
])
def test_the_aa_panels_packets_verdicts_and_frozen_records_are_DATA_S35_P9(path):
    """S35-P9: a packet quotes model answers verbatim (`low` in python/poker, `static` in cpp refused the A/A layout in Sol's
    reproduction); verdicts and the generated FROZEN.json / manifest.jsonl are data too. README_JUDGE.md stays checked."""
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+x = low; static int opus; the quantized model\n"
            f"+++ b/{_AA}/AA-A7-x-s1s2/README_JUDGE.md\n@@ -0,0 +1 @@\n+optiq regressed\n")  # allow-shorthand: the test names the banned forms
    assert sorted({v.path for v in MN.diff_violations(diff)}) == [f"{_AA}/AA-A7-x-s1s2/README_JUDGE.md"]


@pytest.mark.parametrize("path", [
    f"{_AA}/AA-A7-x-s1s2/README_JUDGE.md",
    f"{_AA}/AA-A7-x-s1s2/divergence.json",
    f"{_AA}/AA-A9-x-s1s2/claude-opus-5-5/batch00/p0000.md",
    f"{_AA}/AA-A7-n16-s1s2/claude-opus-5-5/batch00/p0000.md",
    f"{_AA}/A7-s1/claude-opus-5-5/batch00/p0000.md",
    f"{_AA}/AA-A7-x-s1s2/notes/extra/batch0/p0.md",
    f"{_AA}/AA-A7-x-s1s2/claude-opus-5-5/batch00/summary.md",
    "benchmark/results/m76/aa/AA.md",
])
def test_aa_panel_lookalikes_and_prose_stay_checked_S35_P9(path):
    """S35-P9: only the six member ids' writer layout is data; the readout, README, divergence features and lookalikes stay checked."""
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+average over the uniform distribution\n"
    assert {v.path for v in MN.diff_violations(diff)} == {path}


def test_the_aa_manifest_and_frozen_record_match_the_panel_matcher_itself_S35_P9():
    """S35-P9 (Sol P3): `.jsonl` under results is exempt anyway; the panel matcher itself must take both generated records."""
    frozen, packet = MN._panel_res()
    for name in ("FROZEN.json", "manifest.jsonl"):
        assert frozen.match(f"{_AA}/AA-A7-x-s1s2/{name}")
    assert not frozen.match(f"{_AA}/AA-A7-x-s1s2/divergence.json")
    assert packet.match(f"{_AA}/AA-A8-v-s1s2/claude-opus-5-5/batch00/p0000.md")


def test_a_packet_name_with_non_ascii_digits_stays_checked_S35_P9():
    """S35-P9 (Sol P2): the writer names batches and packets with ASCII digits only."""
    path = f"{_AA}/AA-A7-x-s1s2/claude-opus-5-5/batch00/p٠٠٠٠.md"
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+average over the uniform distribution\n"
    assert {v.path for v in MN.diff_violations(diff)} == {path}


# ---- S35-P14: the shrink-off carry-over record (S35-P2) holds the same generated data as S34's (frozen requests quoting source
# code verbatim, arm records / comparison / capacity results holding model output); the README and the runner stay checked.
@pytest.mark.parametrize("path", [
    "benchmark/results/m76/shrink-off-s35/capacity.json",
    "benchmark/results/m76/shrink-off-s35/old.json",
    "benchmark/results/m76/shrink-off-s35/new.json",
    "benchmark/results/m76/shrink-off-s35/proof.json",
    "benchmark/results/m76/shrink-off-s35/compare.txt",
    "benchmark/results/m76/shrink-off-s35/capacity-result.json",
    "benchmark/results/m76/shrink-off-s35/smoke.json",
])
def test_the_s35_shrink_off_records_are_DATA_not_prose_S35_P14(path):
    diff = (f"+++ b/{path}\n@@ -0,0 +1 @@\n+\"content\": \"Here is some code: x = low; static int opus; the 9B gemma\"\n"
            "+++ b/benchmark/results/m76/shrink-off-s35/README.md\n@@ -0,0 +1 @@\n+optiq regressed\n"
            "+++ b/benchmark/results/m76/shrink-off-s35/notes.json\n@@ -0,0 +1 @@\n+\"optiq regressed\"\n")  # allow-shorthand: the test names the banned forms
    assert sorted({v.path for v in MN.diff_violations(diff)}) == ["benchmark/results/m76/shrink-off-s35/README.md",
                                                                  "benchmark/results/m76/shrink-off-s35/notes.json"]


def test_the_s35_runner_script_stays_checked_S35_P14():
    path = "benchmark/results/m76/shrink-off-s35/run_shrink_off_s35.sh"
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+# optiq regressed\n"  # allow-shorthand: the test names the banned form
    assert {v.path for v in MN.diff_violations(diff)} == {path}


@pytest.mark.parametrize("path", [
    "benchmark/results/m76/shrink-off-s35-notes/compare.txt",
    "benchmark/results/m76/shrink-off-s35-notes/capacity.json",
    "benchmark/results/m76/other/shrink-off-s35/compare.txt",
    "benchmark/results/m76/shrink-off-s35/sub/capacity.json",
])
def test_the_s35_record_names_stay_checked_outside_their_directory_S35_P14(path):
    """S35-P14 (Sol P1 cold read): the exemption is the exact directory + file names, never the names anywhere."""
    diff = f"+++ b/{path}\n@@ -0,0 +1 @@\n+optiq regressed\n"  # allow-shorthand: the test names the banned form
    assert {v.path for v in MN.diff_violations(diff)} == {path}


def test_the_r1_identity_s42_fixtures_are_DATA_not_prose_L59():
    """L59: the certifying R1 identity run's frozen fixtures quote the certified corpora and mlx-vlm source verbatim (the
    long fixture's code slice); exactly that file is data. The generated readout and the verdict beside it stay checked."""
    d = "benchmark/results/r1/identity/s42"
    diff = (f"+++ b/{d}/fixtures.json\n@@ -0,0 +1 @@\n+\"content\": \"the 6bit variant\"\n"
            f"+++ b/{d}/README.md\n@@ -0,0 +1 @@\n+the 6bit variant\n"
            f"+++ b/{d}/verdict.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n"
            f"+++ b/{d}/full-r1-x.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == [f"{d}/README.md", f"{d}/full-r1-x.json", f"{d}/verdict.json"]


def test_the_r1_identity_s43_fixtures_are_DATA_not_prose_L66():
    """L66 (as L59 for s42): the release-head identity run's frozen fixtures (the same corpus + source slice) are data;
    exactly that file -- the readout, verdict and arm records beside it stay checked, and no other run directory."""
    d = "benchmark/results/r1/identity/s43"
    diff = (f"+++ b/{d}/fixtures.json\n@@ -0,0 +1 @@\n+\"content\": \"the 6bit variant\"\n"
            f"+++ b/{d}/README.md\n@@ -0,0 +1 @@\n+the 6bit variant\n"
            f"+++ b/{d}/verdict.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n"
            f"+++ b/{d}/full-r1-x.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n"
            f"+++ b/benchmark/results/r1/identity/s99/fixtures.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == [f"{d}/README.md", f"{d}/full-r1-x.json", f"{d}/verdict.json",
                                                "benchmark/results/r1/identity/s99/fixtures.json"]


def test_the_r1_identity_s44_fixtures_are_DATA_not_prose_L72():
    """L72 (as L59, L66): the upstream sync's identity fixtures (the same corpus + source slice) are data; exactly that
    file -- the readout, verdict and arm records beside it stay checked, and no other run directory."""
    d = "benchmark/results/r1/identity/s44"
    diff = (f"+++ b/{d}/fixtures.json\n@@ -0,0 +1 @@\n+\"content\": \"the 6bit variant\"\n"
            f"+++ b/{d}/README.md\n@@ -0,0 +1 @@\n+the 6bit variant\n"
            f"+++ b/{d}/verdict.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n"
            f"+++ b/{d}/full-r1-x.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n"
            f"+++ b/benchmark/results/r1/identity/s45/fixtures.json\n@@ -0,0 +1 @@\n+\"the 6bit variant\"\n")
    found = MN.diff_violations(diff)
    assert sorted({v.path for v in found}) == [f"{d}/README.md", f"{d}/full-r1-x.json", f"{d}/verdict.json",
                                                "benchmark/results/r1/identity/s45/fixtures.json"]
