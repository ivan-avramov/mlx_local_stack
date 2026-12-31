"""Instrument validation: the fixtures really are what the threat tests claim (known positives), independent of the gate."""
from bench import modelnames, piicheck
from bench.tests.s35_archive_level.world import FLAT_PATH, HOME_PATH, NAMING_TEXT, TOKEN, World


def _added(text):
    return f"+++ b/data.txt\n@@ -0,0 +1 @@\n+{text}\n"


def test_pii_strings_are_flagged_by_the_real_scanner():
    for text in (HOME_PATH, FLAT_PATH, TOKEN):
        assert piicheck.diff_violations(_added(text)), text
        assert piicheck.commit_violations(text, path="COMMIT_MSG"), text
    assert not piicheck.diff_violations(_added("/" + "Users" + "/user/run.py"))


def test_naming_string_is_flagged_by_the_real_scanner_and_clean_text_is_not():
    assert modelnames.diff_violations("+++ b/docs/notes.md\n@@ -0,0 +1 @@\n+" + NAMING_TEXT + "\n")
    assert modelnames.message_violations(NAMING_TEXT)
    for clean in ("ctl: add a file", "main_models.yaml", "models: [ctl]", "x", "ctl.txt", "add", "more"):
        assert not modelnames.violations(clean), clean


def test_world_facts_the_threat_tests_rely_on(tmp_path):
    w = World(tmp_path)
    assert w.git("rev-parse", "gate/main") == w.main
    assert w.rc("merge-base", w.anchor, "gate/main") == 1                       # the orphan lineage is disjoint from main
    # binary / quoted path / gitlink as git reports them
    b = w.branch_from_main("bin", "bin", {"blob.bin": b"\x00\x01"})
    assert w.git("diff-tree", "-r", "--numstat", "--no-commit-id", b).startswith("-\t-\t")
    q = w.branch_from_main("q", "q", {"café.txt": "x\n"})
    assert w.git("diff-tree", "-r", "--name-only", "--no-commit-id", q).startswith('"')
    g = w.branch_from_main("g", "g", {"src/mlx-vlm": ("gitlink", "a" * 40)})
    assert "160000" in w.git("ls-tree", g, "src/mlx-vlm")
    # a replacement ref really hides content from a default git, and GIT_NO_REPLACE_OBJECTS un-hides it
    bad = w.branch_from_main("bad", "bad", {"leak.txt": HOME_PATH + "\n"})
    ok = w.branch_from_main("ok", "bad", {"leak.txt": "nothing\n"})
    w.git("replace", bad, ok)
    assert HOME_PATH not in w.git("show", "--format=", bad)
    assert HOME_PATH in w.git("show", "--format=", bad, env={"GIT_NO_REPLACE_OBJECTS": "1"})
    # a graft really changes what a default git sees
    (w.work / ".git" / "info").mkdir(exist_ok=True)
    (w.work / ".git" / "info" / "grafts").write_text(f"{q} {w.main_first}\n")
    assert w.git("rev-parse", f"{q}^") == w.main_first
