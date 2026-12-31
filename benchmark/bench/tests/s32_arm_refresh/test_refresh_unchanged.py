"""S32-P20 acceptance 11, last sentence: "Part 1's committed records regenerate byte-identically" — the refresh builds nothing into the
committed part-1 readouts. Part 1's `st4/B8.json` and `st4/SIGNALS.{json,md}` regenerate from the committed rows through the unchanged
invocation (same as `s32_part2/test_unchanged_goldens.py`, repeated here because constraint 14 touches the freeze / verify closure
that produces them). [INV] on the baseline."""
from __future__ import annotations

import json

import pytest

from bench import p426_signals as S
from bench import p426_verify as V
from bench.tests.s32_part2 import support as T


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("p1") / "benchmark" / "results" / "m76" / "st4"
    out_dir.mkdir(parents=True)
    out = out_dir / "B8.json"
    rc, _o, err = T.cli(V.main, ["--lever", "kv", "all", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--repo", str(T.REPO),
                                 "--pair", "x,v", "--out", str(out), *T.PART1])
    sig = T.cli(S.main, ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(out), "--out-md",
                         str(out_dir / "SIGNALS.md"), "--out-json", str(out_dir / "SIGNALS.json"), *T.PART1,
                         "--panel", str(T.M76 / "panel.st4"),   # S32: the committed sheet carries the panel (c1400283f)
                         "--b8-a8", str(out_dir / "B8-A8.json")])  # S34-P4: and part 1's A8 since `8fffc3df2` (S33-P21)
    return rc, err, out_dir, sig


def test_part1_b8_regenerates_byte_identically(regenerated):
    rc, err, out_dir, _sig = regenerated
    assert rc == 0, err
    assert (out_dir / "B8.json").read_bytes() == (T.M76 / "st4" / "B8.json").read_bytes()


def test_part1_signals_regenerate_byte_identically(regenerated):
    _rc, _err, out_dir, (src, _o, serr) = regenerated
    assert src == 0, serr
    for name in ("SIGNALS.json", "SIGNALS.md"):
        assert (out_dir / name).read_bytes() == (T.M76 / "st4" / name).read_bytes()


def test_the_committed_part1_records_carry_no_refresh_fields(regenerated):
    """[INV] part 1's committed records are never rewritten: no `part`, no refresh / proof keys appear in them."""
    for name in ("B8.json", "SIGNALS.json"):
        doc = json.loads((T.M76 / "st4" / name).read_text())
        assert "part" not in doc and "refresh" not in json.dumps(doc).lower()
