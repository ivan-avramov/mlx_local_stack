"""S32-P5 acceptance 1: stage 3 and part 1 are unchanged — the committed records regenerate BYTE-IDENTICALLY through the unchanged
invocations (no `--part`; part 1 also with the explicit `--part 1`), on the committed rows (read-only; every output goes to a temp
directory whose path carries the identity's namespace, `…/benchmark/results/m76/st4/`, which is all the stage binding looks at).

Stage 3: `B8.json`, `B8-A8.json` and `SIGNALS.{json,md}` (with `--b8-a8`) regenerate through the no-flag invocation. The other stage-3
goldens (`SIGNALS-partial`, the panel members' revalidation, the fresh-directory export) are pinned by `s31d_frozen/
test_stage3_unchanged.py` and `test_m76_b4b2_impl_golden`, which are not repeated here. [INV] on the baseline; the `--part 1` variants
are [NEW]."""
from __future__ import annotations

import json

import pytest

from bench import p426_signals as S
from bench import p426_verify as V
from bench.tests import m76_b4b2_frozen_cli
from bench.tests.s32_part2 import support as T


def _b8_part1(out_dir, extra):
    out = out_dir / "B8.json"
    rc, _o, err = T.cli(V.main, ["--lever", "kv", "all", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--repo", str(T.REPO),
                                 "--pair", "x,v", "--out", str(out), *T.PART1, *extra])
    return rc, err, out


@pytest.fixture(scope="module", params=[[], ["--part", "1"]], ids=["no-part", "part-1"])
def part1(request, tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("p1") / "benchmark" / "results" / "m76" / "st4"
    out_dir.mkdir(parents=True)
    rc, err, out = _b8_part1(out_dir, request.param)
    sig = T.cli(S.main, ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(out), "--out-md",
                         str(out_dir / "SIGNALS.md"), "--out-json", str(out_dir / "SIGNALS.json"), *T.PART1, *request.param,
                         "--panel", str(T.M76 / "panel.st4"),   # S32: the committed sheet carries the panel (c1400283f)
                         "--b8-a8", str(out_dir / "B8-A8.json")])  # S34-P4: and part 1's A8 since `8fffc3df2` (S33-P21)
    return request.param, rc, err, out_dir, sig


def test_part1_b8_regenerates_byte_identically(part1):
    """[INV] (no flag) / [NEW] (`--part 1`): the committed `st4/B8.json` — no `part` key (a part-1 record keeps its bytes)."""
    extra, rc, err, out_dir, _sig = part1
    assert rc == 0, (extra, err)
    assert (out_dir / "B8.json").read_bytes() == (T.M76 / "st4" / "B8.json").read_bytes()
    doc = json.loads((out_dir / "B8.json").read_text())
    assert doc["stage"] == 4 and "part" not in doc


def test_part1_signals_regenerate_byte_identically(part1):
    """[INV] / [NEW]: the committed `st4/SIGNALS.{json,md}` regenerate through the invocation that wrote them (S34-P4: with `--b8-a8`
    since part 1's A8 readout, S33-P21); part 1's readout has an A8 section and no `part` / `part1` keys (those are part 2's)."""
    extra, rc, _err, out_dir, (src, _o, serr) = part1
    assert rc == 0 and src == 0, (extra, serr)
    assert (out_dir / "SIGNALS.json").read_bytes() == (T.M76 / "st4" / "SIGNALS.json").read_bytes()
    assert (out_dir / "SIGNALS.md").read_bytes() == (T.M76 / "st4" / "SIGNALS.md").read_bytes()
    doc = json.loads((out_dir / "SIGNALS.json").read_text())
    assert "A8" in doc["axes"] and "part" not in doc["header"] and "part1" not in doc["header"] and "part1" not in doc


@pytest.fixture(scope="module", params=[[], ["--part", "1"]], ids=["no-part", "part-1"])
def part1_no_a8(request, tmp_path_factory):
    """S34-P4 (Sol P2): the same invocations WITHOUT `--b8-a8` (the readout before part 1's A8, `8fffc3df2^`)."""
    out_dir = tmp_path_factory.mktemp("p1n") / "benchmark" / "results" / "m76" / "st4"
    out_dir.mkdir(parents=True)
    rc, err, out = _b8_part1(out_dir, request.param)
    sig = T.cli(S.main, ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(out), "--out-md",
                         str(out_dir / "SIGNALS.md"), "--out-json", str(out_dir / "SIGNALS.json"), *T.PART1, *request.param,
                         "--panel", str(T.M76 / "panel.st4")])
    return request.param, rc, err, out_dir, sig


def test_s34_part1_signals_without_b8_a8_regenerate_the_pre_a8_sheet_byte_identically(part1_no_a8):
    """S34-P4 (Sol P2): omitting `--b8-a8` keeps part 1's pre-A8 readout — byte-identical to the committed sheet at `8fffc3df2^`
    (pinned blobs): no A8 section, no `part` / `part1` keys. A readout that auto-discovers `B8-A8.json` fails here."""
    extra, rc, _err, out_dir, (src, _o, serr) = part1_no_a8
    assert rc == 0 and src == 0, (extra, serr)
    for name in ("SIGNALS.json", "SIGNALS.md"):
        assert (out_dir / name).read_bytes() == T.pre_a8_sheet(name), (extra, name)
    doc = json.loads((out_dir / "SIGNALS.json").read_text())
    assert "A8" not in doc["axes"] and "part" not in doc["header"] and "part1" not in doc["header"] and "part1" not in doc


@pytest.fixture(scope="module")
def stage3(tmp_path_factory):
    out = tmp_path_factory.mktemp("s3") / "B8.json"
    rc = m76_b4b2_frozen_cli.main(["--lever", "kv", "all", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--repo", str(T.REPO),
                                   "--pair", "n16,x", "--out", str(out)])
    sig = T.cli(S.main, ["all", "--lever", "kv", "--results-root", str(T.M76), "--rows-root", str(T.ROWS), "--b8", str(out), "--out-md",
                         str(out.parent / "S.md"), "--out-json", str(out.parent / "S.json"), "--panel", str(T.M76 / "panel"),
                         "--b8-a8", str(out.with_name("B8-A8.json"))])
    return rc, out, sig


def test_stage3_b8_b8_a8_and_signals_regenerate_byte_identically(stage3):
    """[INV] the committed stage-3 `B8.json`, `B8-A8.json`, `SIGNALS.{json,md}` (no flag, the A8 section included) are byte-identical; no
    `stage` / `part` key anywhere in them."""
    rc, out, (src, _o, serr) = stage3
    assert rc == 0 and src == 0, serr
    assert out.read_bytes() == (T.M76 / "B8.json").read_bytes()
    assert out.with_name("B8-A8.json").read_bytes() == (T.M76 / "B8-A8.json").read_bytes()
    assert (out.parent / "S.json").read_bytes() == (T.M76 / "SIGNALS.json").read_bytes()
    assert (out.parent / "S.md").read_bytes() == (T.M76 / "SIGNALS.md").read_bytes()
    for name in ("B8.json", "B8-A8.json", "SIGNALS.json"):
        doc = json.loads((T.M76 / name).read_text())
        assert "stage" not in doc and "part" not in doc and "stage" not in doc.get("header", {}) and "part" not in doc.get("header", {})
