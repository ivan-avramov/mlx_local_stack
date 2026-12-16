"""M87 stage 1 I3: S35's capacity corpus is read from the repository S35 recorded (its `corpus.root`), not the stack."""
import os
from pathlib import Path

from bench import m87_s1_served as MS


def test_recorded_portable_root_is_expanded(tmp_path, monkeypatch):
    import subprocess as sp
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "ws" / "recorded"
    root.mkdir(parents=True)
    sp.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "a.py").write_text("x = 1\n")
    sp.run(["git", "add", "a.py"], cwd=root, check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c"], cwd=root, check=True)
    sha = sp.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    got = MS.corpus_root({"root": "$HOME/ws/recorded", "commit": sha}, tmp_path / "ws" / "stack")
    assert got == root.resolve()


def test_missing_root_falls_back_to_the_stack(tmp_path):
    assert MS.corpus_root({}, tmp_path) == tmp_path.resolve()


def test_a_recorded_root_that_does_not_exist_falls_back_to_the_stack(tmp_path):
    assert MS.corpus_root({"root": str(tmp_path / "absent")}, tmp_path) == tmp_path.resolve()


def test_the_submodule_under_a_relocated_checkout_is_tried(tmp_path):
    import subprocess as sp
    sub = tmp_path / "stack" / "src" / "mlx-vlm"
    sub.mkdir(parents=True)
    sp.run(["git", "init", "-q"], cwd=sub, check=True)
    (sub / "a.py").write_text("x = 1\n")
    sp.run(["git", "add", "a.py"], cwd=sub, check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c"], cwd=sub, check=True)
    sha = sp.run(["git", "rev-parse", "HEAD"], cwd=sub, capture_output=True, text=True, check=True).stdout.strip()
    got = MS.corpus_root({"root": str(tmp_path / "moved-away"), "commit": sha}, tmp_path / "stack")
    assert got == sub.resolve()
