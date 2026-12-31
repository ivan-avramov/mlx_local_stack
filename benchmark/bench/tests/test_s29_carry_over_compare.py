"""S29 (C393 (2)): the carry-over instrument's `--compare` pairs rows by prompt id across two stacks: identical → rc 0,
a differing row → rc 1, differing prompt sets → rc 2 (never a silent pass)."""
import json
import subprocess
import sys
from pathlib import Path

SPIKE = Path(__file__).resolve().parents[2] / "spikes" / "m77_served_greedy.py"


def _row(i, text):
    return dict(id=i, first=dict(text=text), repeat=dict(text=text), repeat_identical=True)


def _cmp(tmp_path, a, b):
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(dict(rows=a)))
    pb.write_text(json.dumps(dict(rows=b)))
    return subprocess.run([sys.executable, str(SPIKE), "--compare", str(pa), str(pb)], capture_output=True, text=True).returncode


def test_identical_rows_in_another_order_pass(tmp_path):
    assert _cmp(tmp_path, [_row("m1", "a"), _row("code-30000-0", "x")], [_row("code-30000-0", "x"), _row("m1", "a")]) == 0


def test_a_differing_row_fails(tmp_path):
    assert _cmp(tmp_path, [_row("m1", "a")], [_row("m1", "b")]) == 1


def test_different_prompt_sets_refuse(tmp_path):
    assert _cmp(tmp_path, [_row("m1", "a")], [_row("m2", "a")]) == 2


def test_a_differing_repeat_control_fails(tmp_path):
    bad = dict(id="m1", first=dict(text="a"), repeat=dict(text="z"), repeat_identical=False)
    assert _cmp(tmp_path, [bad], [_row("m1", "a")]) == 1
