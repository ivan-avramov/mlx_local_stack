"""C425 scope 1 (routing, canonical URL), 2 (name), 8 (report) and 9 (everything else unchanged) — spec v1.2."""
import pytest

from bench.tests.s35_archive_level.world import (ANCHOR, BENCH_ROOT, CANON_FORMS, CANON_HTTPS, REAL, ZERO, archive_line)


def test_anchor_literal_lives_in_local_gate_source():
    """The pinned anchor (scope 5) is a literal in `local_gate.py`; the adapter replaces it by value."""
    assert ANCHOR in (BENCH_ROOT / "bench" / "local_gate.py").read_text()


def test_clean_archive_line_is_admitted_without_receipt_and_reports_level(world):
    sha = world.branch_from_main("m76-st4-v", "m76: change code and registry", {
        "main_models.yaml": "models: [a]\n", "benchmark/bench/probe.py": "x = 1\n", "docs/note.md": "note\n"})
    res = world.archive(sha, "refs/archive/m76/m76-st4-v", anchor="fixture")
    res.admitted("refs/archive/m76/m76-st4-v", sha)
    assert f"level: archive refs/archive/m76/m76-st4-v {sha[:8]}" in res.lines
    assert not res.warnings, res.err
    assert not list((world.root / "wd").rglob("*.json")), "an archive push must not need or write a gate receipt"


def test_dangling_commit_is_admitted(world):
    sha = world.commit("dangling: tip", {"main_models.yaml": "models: [d]\n"}, parents=[world.main])
    world.archive(sha, "refs/archive/dang/d1").admitted("refs/archive/dang/d1", sha)


def test_several_archive_lines_each_get_their_own_level(world):
    shas = [world.clean_tip(f"t{i}") for i in range(3)]
    res = world.run_hook([archive_line(s, f"refs/archive/c{i}/b{i}") for i, s in enumerate(shas)])
    assert res.rc == 0, res.err
    assert res.levels == [f"level: archive refs/archive/c{i}/b{i} {s[:8]}" for i, s in enumerate(shas)]


@pytest.mark.parametrize("url", CANON_FORMS)
def test_canonical_push_urls_route_to_archive(world, url):
    sha = world.clean_tip()
    world.archive(sha, "refs/archive/ctl/ctl", url=url).admitted("refs/archive/ctl/ctl", sha)


@pytest.mark.parametrize("url", [
    "https://github.com.evil.test/ivan-avramov/mlx_local_stack.git",
    "https://evilgithub.com/ivan-avramov/mlx_local_stack.git",
    "https://github.com@evil.test/ivan-avramov/mlx_local_stack.git",
    "https://evil.test/github.com/ivan-avramov/mlx_local_stack.git",
    "https://gitlab.com/ivan-avramov/mlx_local_stack.git",
    "git@github.example.test:ivan-avramov/mlx_local_stack.git",
    "https://github.com/ivan-avramov/mlx_local_stack-evil.git",
    "https://github.com/someone-else/mlx_local_stack.git",
    "https://github.com/ivan-avramov/mlx-vlm.git",
    "git@github.com:ivan-avramov/mlx-serve.git",
    "https://github.com/ivan-avramov/mlx_local_stack.git/extra",
    "file:///tmp/mirror/mlx_local_stack.git",
    "",
])
def test_a_push_url_that_is_not_exactly_the_canonical_stack_repository_refuses_archive(world, url):
    world.assert_control()
    sha = world.clean_tip("mirror")
    world.archive(sha, "refs/archive/ctl/mirror", url=url).refused("refs/archive/ctl/mirror")


def test_a_missing_push_url_refuses_archive(world):
    world.assert_control()
    sha = world.clean_tip("nourl")
    world.archive(sha, "refs/archive/ctl/nourl", url=None).refused("refs/archive/ctl/nourl")


@pytest.mark.parametrize("dest", ["refs/archive/m76/m76-st4-v", "refs/archive/c1.2-x/B_r.1-x", "refs/archive/0a/Z9", "refs/archive/m76/X"])
def test_valid_names_are_admitted(world, dest):
    sha = world.clean_tip()
    world.archive(sha, dest).admitted(dest, sha)


@pytest.mark.parametrize("dest", [
    "refs/archive/M76/x",             # upper-case campaign
    "refs/archive/m76",               # one component
    "refs/archive/",                  # none
    "refs/archive/m76/a/b",           # three components
    "refs/archive//x",                # empty campaign
    "refs/archive/m76/",              # empty branch
    "refs/archive/.m/x", "refs/archive/-m/x", "refs/archive/_m/x",
    "refs/archive/m76/-x", "refs/archive/m76/_x", "refs/archive/m76/.x",
    "refs/archive/m76/x.lock", "refs/archive/m76/x.", "refs/archive/m76/a..b", "refs/archive/m..76/x",
    "refs/archive/m76/café", "refs/archive/m_76/x",
])
def test_malformed_names_in_the_namespace_refuse(world, dest):
    world.assert_control()
    sha = world.clean_tip("nm")
    world.archive(sha, dest).refused(dest)


def test_routing_happens_before_the_deletion_skip_and_the_other_handlers(world):
    """A deletion line (zero local sha) to an archive ref is a refusal, not today's silent skip; and an archive line is handled by
    the archive checks only — a clean tip needs no receipt and no tag / evidence handling applies."""
    world.assert_control()
    res = world.run_hook([f"(delete) {ZERO} refs/archive/ctl/ctl {world.main}"])
    res.refused("refs/archive/ctl/ctl")


# ------------------------------------------------------------------ scope 9: every other ref is handled as today
def _docs_branch(world, name):
    return world.branch_from_main(name, f"{name}: docs", {f"docs/{name}.md": f"{name}\n"})


def test_ordinary_docs_only_line_is_unchanged(world):
    docs = _docs_branch(world, "docs1")
    res = world.run_hook([f"refs/heads/docs1 {docs} refs/heads/docs1 {ZERO}"])
    assert res.rc == 0 and res.lines == [f"level: docs-only refs/heads/docs1 {docs[:8]}"], res.err


@pytest.mark.parametrize("dest", ["refs/heads/archive/x", "refs/archived/x", "refs/archive", "refs/heads/refs/archive/x"])
def test_names_that_merely_resemble_the_namespace_are_ordinary(world, dest):
    docs = _docs_branch(world, "docs2")
    res = world.run_hook([f"refs/heads/docs2 {docs} {dest} {ZERO}"])
    assert res.lines == [f"level: docs-only {dest} {docs[:8]}"], res.err


def test_ordinary_code_push_still_demands_a_receipt_even_with_a_canonical_url(world):
    code = world.clean_tip("code")
    res = world.run_hook([f"refs/heads/code {code} refs/heads/code {ZERO}"])
    res.refused()
    assert "level: archive" not in res.err
    assert "no PASS gate receipt" in res.err or "policy digest" in res.err, res.err


def test_ordinary_lines_ignore_the_url_rule(world):
    docs = _docs_branch(world, "docs3")
    res = world.run_hook([f"refs/heads/docs3 {docs} refs/heads/docs3 {ZERO}"], url="file:///tmp/anything.git")
    assert res.lines == [f"level: docs-only refs/heads/docs3 {docs[:8]}"], res.err


def test_ordinary_deletion_is_still_skipped_silently(world):
    res = world.run_hook([f"(delete) {ZERO} refs/heads/gone {world.main}"])
    assert res.rc == 0 and res.err.strip() == "", res.err


def test_ordinary_tag_rules_are_unchanged(world):
    res = world.run_hook([f"refs/tags/foo {world.main} refs/tags/foo {ZERO}"])
    res.refused()
    assert "tag foo: a stack tag must be SemVer vMAJOR.MINOR.PATCH (refused)" in res.err


def test_mixed_push_archive_and_ordinary_each_keep_their_own_handling(world):
    docs = _docs_branch(world, "docs4")
    alone = world.run_hook([f"refs/heads/docs4 {docs} refs/heads/docs4 {ZERO}"])
    arch = world.clean_tip()
    mixed = world.run_hook([archive_line(arch, "refs/archive/ctl/ctl"), f"refs/heads/docs4 {docs} refs/heads/docs4 {ZERO}"])
    assert mixed.rc == 0, mixed.err
    assert mixed.levels == [f"level: archive refs/archive/ctl/ctl {arch[:8]}"] + alone.levels
    assert alone.lines == [f"level: docs-only refs/heads/docs4 {docs[:8]}"]


def test_mixed_push_ordinary_refusal_text_is_byte_identical_and_archive_still_reported(world):
    code = world.clean_tip("code2")
    alone = world.run_hook([f"refs/heads/code2 {code} refs/heads/code2 {ZERO}"])
    alone.refused()
    arch = world.clean_tip()
    mixed = world.run_hook([f"refs/heads/code2 {code} refs/heads/code2 {ZERO}", archive_line(arch, "refs/archive/ctl/ctl")])
    assert mixed.rc != 0
    assert f"level: archive refs/archive/ctl/ctl {arch[:8]}" in mixed.lines
    assert [l for l in mixed.lines if not l.startswith("level: archive")] == alone.lines


def test_mixed_push_a_refused_archive_line_does_not_stop_the_ordinary_line(world):
    docs = _docs_branch(world, "docs5")
    world.assert_control()
    bad = world.clean_tip("bad")
    mixed = world.run_hook([archive_line(bad, "refs/archive/M/x"), f"refs/heads/docs5 {docs} refs/heads/docs5 {ZERO}"])
    mixed.refused("refs/archive/M/x")
    assert f"level: docs-only refs/heads/docs5 {docs[:8]}" in mixed.lines


def test_the_anchor_is_not_consulted_for_ordinary_lines(world):
    docs = _docs_branch(world, "docs6")
    res = world.run_hook([f"refs/heads/docs6 {docs} refs/heads/docs6 {ZERO}"], anchor=REAL)
    assert res.lines == [f"level: docs-only refs/heads/docs6 {docs[:8]}"], res.err
