"""`bench.opencode_snapshots` (L83): only the snapshots of runs a committed result names go; everything else stays."""
import subprocess

import pytest

from bench import opencode_snapshots as S

MAIN, EVID, OPEN = (f"run-20261226T10000{i}-{'abcdef012345'}" for i in range(3))


@pytest.fixture
def world(tmp_path, monkeypatch):
    repo, wd = tmp_path / "repo", tmp_path / "wd"
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=repo, check=True,
                                    capture_output=True)
    (repo / "benchmark/results").mkdir(parents=True)
    git("init", "-q", "-b", "main")
    for ref, run in (("main", MAIN), ("evidence", EVID)):
        if ref != "main":
            git("checkout", "-q", "-b", ref)
        (repo / f"benchmark/results/{ref}.json").write_text(f'{{"dir": "$STACK_WORKDIR/opencode-probe-v2/{run}/cfg"}}')
        git("add", "-A")
        git("commit", "-q", "--no-verify", "-m", ref)
    (repo / "notes.md").write_text(OPEN)             # named outside the results: no harvest
    for run in (MAIN, EVID, OPEN):
        d = wd / "opencode-probe-v2" / run / "data/opencode"
        (d / "snapshot/x").mkdir(parents=True)
        (d / "snapshot/x/f").write_text("1")
        (d / "opencode.db").write_text("db")
    monkeypatch.setattr(S.paths, "REPO_ROOT", repo)
    monkeypatch.setattr(S.paths, "stack_workdir", lambda **k: wd)
    monkeypatch.setattr(S, "live_processes", lambda: [])
    left = lambda: {r for r in (MAIN, EVID, OPEN) if (wd / "opencode-probe-v2" / r / "data/opencode/snapshot").exists()}
    return wd, left, git


def test_only_harvested_runs_lose_their_snapshots_and_only_on_apply(world, capsys):
    wd, left, _ = world
    assert S.main([]) == 0 and left() == {MAIN, EVID, OPEN}
    assert S.main(["--apply"]) == 0 and left() == {OPEN}
    assert f"stays (not harvested): {OPEN}" in capsys.readouterr().out
    assert all((wd / "opencode-probe-v2" / r / "data/opencode/opencode.db").exists() for r in (MAIN, EVID, OPEN))


def test_a_live_probe_or_a_missing_ref_deletes_nothing(world, monkeypatch):
    _, left, git = world
    monkeypatch.setattr(S, "live_processes", lambda: ["42"])
    assert S.main(["--apply"]) == 2 and left() == {MAIN, EVID, OPEN}
    monkeypatch.setattr(S, "live_processes", lambda: [])
    git("branch", "-D", "main")
    with pytest.raises(subprocess.CalledProcessError):
        S.main(["--apply"])
    assert left() == {MAIN, EVID, OPEN}


def test_a_linked_snapshot_folder_is_not_followed(world, tmp_path):
    wd, _, _ = world
    snap = wd / "opencode-probe-v2" / MAIN / "data/opencode/snapshot"
    target = tmp_path / "kept"
    snap.rename(target)
    snap.symlink_to(target)
    assert S.main(["--apply"]) == 0 and (target / "x/f").exists()


@pytest.mark.parametrize("cmd,hit", [("python benchmark/m62/run_tg1_probe.py --model x", True), ("opencode2 run --format json", True),
                                     ("python benchmark/chains/c147/run_tg2_chain.py chain s1", True), ("vim opencode.json", False)])
def test_what_counts_as_a_live_probe(cmd, hit):
    assert bool(S.ALIVE.search(cmd)) is hit
