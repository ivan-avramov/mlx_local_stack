"""S34-P5 W1 — what must not change (AC5) and the committed data the freeze reads (read-only).

[inv] = preserves an invariant; [new] = new behaviour. Nothing here skips: a missing committed file fails.
"""

import inspect
import json
from pathlib import Path

import pytest

from bench import p426_panel as P
from bench.tests.s34_aa_panel import aa_world as W

PANEL_ST4 = W.REAL_M76 / "panel.st4"
SIGNALS = W.REAL_M76 / "st4" / "SIGNALS.json"


# ---------------------------------------------------------------------------------------------------- AC5
@pytest.mark.parametrize("member", ["A7-s1", "A8-s1"])
def test_committed_panel_st4_members_revalidate(member):
    """[inv] AC5: the committed V − X members (stage 4, part 1) pass `kv_check_frozen` unchanged: every frozen file hashes to
    FROZEN.json, the frozen set is exactly the manifest's, the A8 member's B8-A8 binding holds."""
    doc = P.kv_check_frozen(PANEL_ST4 / member, stage=4, part=1)
    assert doc["files"]["manifest.jsonl"] == W.sha((PANEL_ST4 / member / "manifest.jsonl").read_bytes())


def test_committed_panel_st4_members_are_byte_identical_to_their_freeze():
    """[inv] AC5 (byte-identical): every file FROZEN.json names still hashes to its recorded sha, for every committed member."""
    members = sorted(p for p in PANEL_ST4.iterdir() if (p / "FROZEN.json").is_file())
    assert members, "no committed panel.st4 member found"
    for m in members:
        for rel, sha in json.loads((m / "FROZEN.json").read_text())["files"].items():
            assert W.sha((m / rel).read_bytes()) == sha, f"{m.name}/{rel}"


def test_the_existing_panel_api_surface_is_unchanged():
    """[inv] AC5 / spec 'changes no existing module's behaviour': the reused p426_panel entry points keep their signatures
    (baseline `bafac2acb`; the subprocess.run default prints with an address, normalised)."""
    import re

    def sig(n):
        return re.sub(r"0x[0-9a-f]+", "0x", str(inspect.signature(getattr(P, n))))

    want = {
        "kv_export": "(rows_root, b8_path, judges_path, out_dir, prompts=None, *, members=None, images=None, single_family_label=None, a7_inputs=None, sources=None, b8_a8_path=None, a8_inputs=None, stage=None, part=None)",
        "kv_cursor": "(out_dir, label, runner=<function run at 0x>, stage=None, part=None)",
        "kv_seal": "(out_dir, label, client_version, stage=None, part=None)",
        "kv_check_frozen": "(out_dir, b8_a8_path=None, stage=None, part=None)",
        "kv_make_pairs": "(items, ref, test, seed=426, model='entry', stage=None, part=None)",
        "kv_tunes": "(ref, test, stage=None, part=None)",
        "kv_item_scores": "(rows, ref, test, stage=None, part=None)",
        "length_adjusted": "(data, n_boot=10000, seed=426)",
        "run_cursor_judge": "(out_dir, judge, runner=<function run at 0x>, timeout_s=900, frozen_sha=None)",
        "kv_judges": "(path, modality, single_family_label=None)",
        "main": "(argv=None)",
    }
    assert {n: sig(n) for n in want} == want


def test_length_adjusted_still_reproduces_a_committed_v_x_member():
    """[inv] The statistic the A/A readout reuses is unchanged: re-running `length_adjusted` on the committed A8-s1 vector
    form is not possible from SIGNALS (no per-item lengths), so pin its fixed point instead: equal lengths, scores (1, 1, 0, 0.75)
    give sigmoid(logit(0.6875)) = 0.6875 with gamma 0 (the fixture value the readout tests rely on)."""
    data = [{"item": f"i{i}", "score": s, "log_len_ratio": 0.0} for i, s in enumerate((1.0, 1.0, 0.0, 0.75))]
    out = P.length_adjusted(data, n_boot=200, seed=426)
    assert out["adjusted"] == pytest.approx(0.6875, abs=1e-3) and out["gamma"] == pytest.approx(0.0, abs=1e-3)


def test_the_w1_module_adds_no_existing_cli_subcommand_behaviour():
    """[inv] `python -m bench.p426_panel` keeps refusing a lever mismatch exactly as before (rc 2, REFUSED)."""
    import subprocess
    import sys

    r = subprocess.run([sys.executable, "-m", "bench.p426_panel", "--lever", "mtp", "kv-cursor", "--out", "x", "--judge", "y"],
                       cwd=W.BENCHMARK_DIR, capture_output=True, text=True, timeout=120)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")


# ---------------------------------------------------------------------------------------------------- the committed inputs
def test_committed_v_x_agentic_member_shares_are_the_specs():
    """[inv] The numbers the spec's rule is calibrated against: SIGNALS.json panel members A7-s1..s3 / A8-s1..s2."""
    members = json.loads(SIGNALS.read_text())["panel"]["members"]
    got = {m: members[m]["length_adjusted"]["adjusted"] for m in ("A7-s1", "A7-s2", "A7-s3", "A8-s1", "A8-s2")}
    assert got == {m: pytest.approx(v, abs=5e-4) for m, v in
                   {"A7-s1": 0.468, "A7-s2": 0.446, "A7-s3": 0.381, "A8-s1": 0.551, "A8-s2": 0.442}.items()}
    lean7 = 0.5 - sum(got[m] for m in ("A7-s1", "A7-s2", "A7-s3")) / 3
    lean8 = 0.5 - (got["A8-s1"] + got["A8-s2"]) / 2
    assert lean7 == pytest.approx(0.0683, abs=5e-4) and lean8 == pytest.approx(0.0035, abs=5e-4)


@pytest.mark.parametrize("ns, legs", [("wave2.st4", ("tg1-m76-st4-x-s1.a1", "tg1-m76-st4-x-s2.a1")),
                                      ("wave2.tg2.st4", ("tg2-m76-st4-x-s1.a1", "tg2-m76-st4-x-s2.a1"))])
def test_committed_x_legs_hold_the_row_shape_the_freeze_binds(ns, legs):
    """[inv] Both X legs of the A7 / A8 primary members are checked out and carry, per row: `id`, boolean `passed`,
    `final_tree.manifest` (naming a run directory) + `.manifest_sha256`, `evidence_sha256.events`; the two sessions share items
    (the member covers those keyed in both, spec v1.2); each leg's final-tree manifests are on `main` and hash to their rows."""
    ids = []
    for leg in legs:
        ldir = W.REAL_M76 / ns / leg
        rows = [json.loads(l) for f in sorted(ldir.glob("s*/*.full.a*.jsonl")) for l in f.read_text().splitlines() if l.strip()]
        assert rows, f"{leg}: no committed rows"
        for r in rows:
            assert isinstance(r["id"], str) and isinstance(r["passed"], bool)
        for r in (r for r in rows if r["passed"]):
            assert Path(r["final_tree"]["manifest"]).name == "manifest.json" and len(r["final_tree"]["manifest_sha256"]) == 64
            assert len(r["evidence_sha256"]["events"]) == 64
        ids.append({r["id"] for r in rows})
        checked = 0
        passing = [r for r in rows if r["passed"]]
        assert passing, f"{leg}: no passing rows"
        for r in passing:
            run = Path(r["final_tree"]["manifest"]).parent.parent.name.rsplit(".", 1)[1]
            lang, _, name = r["id"].partition("/")
            mf = ldir / "evidence" / run / f"{lang}__{name}.final_tree" / "manifest.json"
            assert mf.is_file(), f"{leg} {r['id']}: committed manifest missing"
            assert W.sha(mf.read_bytes()) == r["final_tree"]["manifest_sha256"], f"{leg} {r['id']}"
            checked += 1
        assert checked == len(passing)
    # spec v1.2: a member covers the items keyed in BOTH legs; the others are excluded and listed (the sessions need not cover
    # the same items: on the committed A7 legs they do not)
    assert ids[0] & ids[1], "the two legs share no item: the member would be empty"
