"""C425 scope 10 / change-review defect P11: `scripts/c420_archive_manifest.py` on a temporary repository (preflight off, no network).

The script is loaded as a module and driven through its `main(argv)`; its pre-scrub anchor constant is pointed at the world's
orphan fixture commit (the real anchor is not an object of any fixture repository)."""
import importlib.util
import json

import pytest

from bench.tests.s35_archive_level.world import BENCH_ROOT

SCRIPT = BENCH_ROOT.parent / "scripts" / "c420_archive_manifest.py"
RECORD = "benchmark/results/rec/r.json"


@pytest.fixture
def manifest(world, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    assert SCRIPT.is_file(), f"{SCRIPT} is absent"
    spec = importlib.util.spec_from_file_location("c420_archive_manifest_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "PRE_SCRUB_ANCHOR", world.anchor)

    def run(*extra):
        rc = mod.main(["--repo", str(world.work), "--remote", "gate", "--no-preflight", "--out", "-", *extra])
        cap = capsys.readouterr()
        return rc, cap.out, cap.err
    return run


def _cite(world, sha, branch="main"):
    return world.commit("record: cite a commit", {RECORD: json.dumps({"commit": sha}) + "\n"}, branch=branch)


def test_p11_a_cited_commit_held_only_by_local_main_is_not_counted_as_published(world, manifest):
    x = world.commit("work: unpublished commit", {"main_models.yaml": "models: [x]\n"}, branch="main")
    world.git("update-ref", "refs/heads/m76-st4-v", x)           # a branch tip, so the destination derives
    _cite(world, x)                                              # local main now holds x and the record; gate/main does not
    assert world.rc("merge-base", "--is-ancestor", x, "gate/main") != 0
    rc, out, err = manifest()
    assert rc == 0, err
    doc = json.loads(out)
    assert [e["oid"] for e in doc["entries"]] == [x], doc
    assert doc["entries"][0]["ref"] == "refs/archive/m76/m76-st4-v"
    assert doc["push"].endswith(f"{x}:refs/archive/m76/m76-st4-v"), doc["push"]


def test_p11_a_cited_commit_that_a_remote_tracking_ref_holds_is_published(world, manifest):
    _cite(world, world.main)                                     # world.main is gate/main's tip
    rc, out, err = manifest()
    assert rc == 0, err
    assert json.loads(out)["entries"] == []


def test_p11_an_empty_entry_list_writes_no_push_command(world, manifest):
    _cite(world, world.main)
    rc, out, err = manifest()
    assert rc == 0, err
    doc = json.loads(out)
    assert doc["entries"] == []
    assert doc["push"] is None, doc["push"]
    assert "git push" not in out


def test_p11_a_non_empty_manifest_still_writes_the_atomic_push_command(world, manifest):
    x = world.commit("work: unpublished commit", {"main_models.yaml": "models: [x]\n"}, branch="main")
    world.git("update-ref", "refs/heads/m76-st4-v", x)
    _cite(world, x)
    rc, out, err = manifest()
    doc = json.loads(out)
    assert doc["push"].startswith("git push --atomic --no-follow-tags --recurse-submodules=no gate "), doc["push"]
