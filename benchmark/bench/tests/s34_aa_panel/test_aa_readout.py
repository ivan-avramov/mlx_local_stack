"""S34-P5 W1 — `cursor` / `seal` / `readout` on a judged fixture member (AC 3, 4).

The fixture member (`AA-A7-x-s1s2`: alpha beta gamma delta judged, `same` identical, `fail` / `onlys1` / `onlys2` excluded) is
judged by a content-based stand-in for each judge (the fake `cursor-agent` on PATH; bare blind-judge verdict files + `seal`).
Plan:

    alpha  claude test, cursor test      → both orders both judges prefer the test leg      item score 1.0
    beta   claude test, cursor test                                                          item score 1.0
    gamma  claude ref,  cursor ref                                                           item score 0.0
    delta  claude "A"   (always slot A), cursor test                                         claude 0.5, cursor 1.0 → 0.75

All judged pairs have equal diff lengths (REF_SIDE / TESTSIDE), so the fitted length term is 0 and the length-adjusted share
is sigmoid(logit(mean item score)):
    judged mean        (1 + 1 + 0 + 0.75) / 4 = 0.6875 = raw = length-adjusted share (to the 1e-6 ridge)
    inclusive mean     (2.75 + 0.5 [identical]) / 5 = 0.65
    per-judge share    claude (1+1+0+0.5)/4 = 0.625, cursor (1+1+0+1)/4 = 0.75
    judge agreement    per (item, order) verdict, same side preferred: 7 of 8 = 0.875 (delta, the order where "A" is the ref)
    same-slot picks    claude picked slot A in both orders of 1 item (delta); cursor 0
    A/A drift (A7)     |0.6875 − 0.5| = 0.1875

Delivery 3: the member-level numbers are read through `m76_aa_panel.aa_member_readout` (the CLI `readout` needs every one of the
six members; the A8 ones exist only on the real tree), the CLI through its refusals.
"""

import json

import pytest

from bench.p426_verify import RefusalError
from bench.tests.s34_aa_panel import aa_world as W

PLAN = {"alpha": {"claude": "test", "cursor": "test"}, "beta": {"claude": "test", "cursor": "test"},
        "gamma": {"claude": "ref", "cursor": "ref"}, "delta": {"claude": "A", "cursor": "test"},
        "same": {"claude": "tie", "cursor": "tie"}, "fail": {"claude": "tie", "cursor": "tie"}}


def _mod():
    from bench import m76_aa_panel
    return m76_aa_panel


def build_judged(root, plan=PLAN):
    w = W.build_world(root)
    r = W.export(w)
    assert r.returncode == 0, r.stderr
    seal, cur = W.judge_all(w, w.out / W.MEMBER, plan)
    assert seal.returncode == 0, seal.stderr
    assert cur.returncode == 0, cur.stderr
    return w


def member_readout(w):
    return _mod().aa_member_readout(w.out / W.MEMBER, n_boot=200)


@pytest.fixture(scope="module")
def judged(tmp_path_factory):
    return build_judged(tmp_path_factory.mktemp("judged"))


@pytest.fixture(scope="module")
def rec(judged):
    return member_readout(judged)


# ---------------------------------------------------------------------------------------------------- AC4: the numbers
def test_length_adjusted_share_reproduces_the_hand_computed_value(rec):
    """[new] AC4: the length-adjusted test share on the fixture member = 0.6875 (hand-computed, equal-length diffs)."""
    adj = W.dig(rec, r"^length_adjusted/adjusted$")
    assert adj and adj[0][1] == pytest.approx(0.6875, abs=2e-3)
    assert W.dig(rec, r"^length_adjusted/raw$")[0][1] == pytest.approx(0.6875)
    assert W.dig(rec, r"^length_adjusted/n_items$")[0][1] == 4
    assert rec["test_share"] == pytest.approx(0.6875, abs=2e-3)


def test_the_share_carries_an_interval_with_the_v_x_protocol_bootstrap(judged):
    """[inv] Same statistic as the V − X members: ci pair in [0, 1], seed 426, and n_boot 10000 by default (a readout at the
    protocol's n_boot is run here once, not the reduced one of the other tests)."""
    full = _mod().aa_member_readout(judged.out / W.MEMBER)
    ci = [v for _, v in W.dig(full, r"^length_adjusted/ci/")]
    assert len(ci) == 2 and 0.0 <= min(ci) <= max(ci) <= 1.0
    assert W.dig(full, r"^length_adjusted/n_boot$")[0][1] == 10000
    assert W.dig(full, r"^length_adjusted/seed$")[0][1] == 426


def test_inclusive_mean_counts_the_identical_pair_at_half(rec):
    """[new] AC2 + AC4: inclusive mean = (2.75 + 0.5) / 5 = 0.65; judged 4, identical 1."""
    assert rec["inclusive_mean"] == pytest.approx(0.65)
    assert rec["counts"]["judged"] == 4 and rec["counts"]["identical"] == 1


def test_fitted_length_slope_is_reported_and_zero_for_equal_lengths(rec):
    """[new] The fitted slope is reported (`gamma`); with every log length ratio 0 it is 0."""
    g = W.dig(rec, r"^length_adjusted/gamma$")
    assert g and g[0][1] == pytest.approx(0.0, abs=1e-3)
    assert rec["length_slope"] == pytest.approx(0.0, abs=1e-3)


def test_share_per_judge(rec):
    """[new] Plain share per judge: claude 0.625, cursor 0.75."""
    assert any(v == pytest.approx(0.625) for _, v in W.dig(rec, r"^per_judge/.*claude.*/raw$"))
    assert any(v == pytest.approx(0.75) for _, v in W.dig(rec, r"^per_judge/.*(cursor|gpt).*/raw$"))


def test_per_verdict_agreement_of_the_two_judges(rec):
    """[new] 7 of the 8 (item, order) verdict pairs prefer the same side: 0.875."""
    hits = W.dig(rec, r"agree")
    assert any(v == pytest.approx(0.875) or v == 7 for _, v in hits), hits


def test_same_slot_picks_per_judge_show_position_bias(rec):
    """[new] claude chose slot A in both orders of delta (1 item, or 0.25 as a share); the content-based cursor never did."""
    claude = [v for _, v in W.dig(rec, r"same.?slot", r"claude")]
    cursor = [v for _, v in W.dig(rec, r"same.?slot", r"cursor|gpt")]
    assert any(v in (1, 0.25) for v in claude), claude
    assert cursor and all(v == 0 for v in cursor if isinstance(v, (int, float))), cursor


def test_readout_has_no_p_value_or_equivalence_claim(rec):
    """[inv] Spec: never a p-value, never an equivalence claim (V − X records carry permutation_p / holm_p; the A/A readout does not)."""
    assert not W.dig(rec, r"p_?val|permutation|holm|(^|/)p$")
    assert "equivalen" not in json.dumps(rec).lower()


# ---------------------------------------------------------------------------------------------------- AC4: the rule on the readout
@pytest.mark.parametrize("vx, expect_exceeds", [([0.0], True), ([0.5], False)])
def test_rule_on_the_readouts_share_places_the_label_on_the_right_side(rec, vx, expect_exceeds):
    """[new] AC4: the member's length-adjusted share (drift 0.1875) with a V − X lean of 0.5 → 'exceeds'; of 0 → 'within'."""
    lean, drift, excess, label = _mod().aa_rule("A7", vx, [rec["test_share"]])
    assert drift == pytest.approx(0.1875, abs=2e-3) and lean == pytest.approx(0.5 - vx[0])
    exceeds, within = "the V − X lean on A7 exceeds the same-arm drift", "the V − X lean on A7 is within the same-arm drift"
    assert (exceeds in label) is expect_exceeds and (within in label) is (not expect_exceeds)


def test_cli_readout_is_refused_while_a_pre_registered_member_is_missing(judged):
    """[new] The CLI reads all six pre-registered members; with only one frozen it refuses naming the missing one and writes
    neither output (the positive CLI readout exists only on the real tree: A8 members need the tg2 corpus)."""
    j, md = judged.root / "AA.json", judged.root / "AA.md"
    r = W.run_cli(judged, "readout", "--panel", judged.out, "--vx-signals", judged.m76 / "st4" / "SIGNALS.json",
                  "--out-json", j, "--out-md", md)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ") and "missing" in r.stderr, r.stderr
    assert not j.exists() and not md.exists()


def test_cli_readout_without_v_x_signals_refuses(judged):
    """[new] Missing --vx-signals file → rc 2, nothing written."""
    j, md = judged.root / "AA2.json", judged.root / "AA2.md"
    r = W.run_cli(judged, "readout", "--panel", judged.out, "--vx-signals", judged.root / "nope.json", "--out-json", j, "--out-md", md)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")
    assert not j.exists() and not md.exists()


def test_member_readout_is_deterministic(judged):
    """[new] Generated, never hand-copied: two readouts of one member are identical (seeded bootstrap)."""
    a, b = member_readout(judged), member_readout(judged)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ---------------------------------------------------------------------------------------------------- verdict provenance
def test_each_verdict_records_model_client_version_and_prompt_sha(judged):
    """[new] Spec: each verdict records model id, client version and prompt sha (and is bound to its packet and the freeze)."""
    m = judged.out / W.MEMBER
    manifest = {json.loads(l)["pkt"]: json.loads(l) for l in (m / "manifest.jsonl").read_text().splitlines()}
    frozen_sha = W.sha((m / "FROZEN.json").read_bytes())
    for judge, version, model in ((W.CLAUDE, W.CLAUDE_VERSION, "claude-opus-5-5"), (W.CURSOR, W.CURSOR_VERSION, "gpt-5.6-sol-high")):
        for p in W.packets(m, judge):
            v = json.loads(p.with_name(p.stem + ".verdict.json").read_text())
            assert v["client_version"] == version and v["model"] == model
            assert v["prompt_sha"] == manifest[p.stem]["prompt_sha"]
            assert v["packet_sha"] == W.sha(p.read_bytes())
            assert v.get("frozen_sha256", frozen_sha) == frozen_sha


def test_cursor_judge_has_retries_zero_across_invocations(tmp_path):
    """[inv] `run_cursor_judge` semantics on an A/A member: a second `cursor` run makes no judge call (attempt markers)."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    assert W.run_cli(w, "cursor", "--out", m, "--judge", W.CURSOR, plan=PLAN).returncode == 0
    calls = lambda: [l for l in w.calls.read_text().splitlines() if l != "--version"]
    assert len(calls()) == 8
    assert W.run_cli(w, "cursor", "--out", m, "--judge", W.CURSOR, plan=PLAN).returncode == 0
    assert len(calls()) == 8


def test_seal_refuses_the_cursor_judge(tmp_path):
    """[inv] `seal` is the Claude blind-judge's only (`kv-seal` semantics); the cursor judge runs through `cursor`."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    r = W.run_cli(w, "seal", "--out", w.out / W.MEMBER, "--judge", W.CURSOR, "--client-version", "x", plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")


@pytest.mark.parametrize("cmd", ["cursor", "seal"])
def test_judge_commands_verify_the_freeze_first(tmp_path, cmd):
    """[new] AC3 / spec: `cursor` and `seal` verify FROZEN.json first: a one-byte-changed packet → rc 2, the judge is never called."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    if cmd == "seal":
        W.write_staged_verdicts(W.stage(w, m, plan=PLAN), PLAN)
    W.flip_byte(W.packets(m, W.CURSOR)[0], 40)
    judge = W.CURSOR if cmd == "cursor" else W.CLAUDE
    extra = ["--client-version", "x"] if cmd == "seal" else []
    r = W.run_cli(w, cmd, "--out", m, "--judge", judge, *extra, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")
    assert not w.calls.exists() or w.calls.read_text() == ""
    assert not list(m.rglob("*.attempt.json")) and not any("packet_sha" in p.read_text() for p in m.rglob("*.verdict.json"))


# ---------------------------------------------------------------------------------------------------- refusals (AC3)
@pytest.fixture
def fresh(tmp_path):
    return build_judged(tmp_path)


def _readout_refused(w):
    with pytest.raises(RefusalError):
        member_readout(w)


def test_readout_refuses_an_incomplete_member(fresh):
    """[new] Spec: a member that is not complete (every packet × judge sealed) refuses: one cursor verdict removed."""
    W.packets(fresh.out / W.MEMBER, W.CURSOR)[3].with_suffix(".verdict.json").unlink()
    _readout_refused(fresh)


def test_readout_refuses_a_bare_unsealed_verdict(fresh):
    """[new] A verdict not bound to its packet (the blind judge's bare file, never sealed) is not a verdict."""
    p = W.packets(fresh.out / W.MEMBER, W.CLAUDE)[0]
    p.with_name(p.stem + ".verdict.json").write_text(json.dumps({"choice": "A", "rationale": "bare"}) + "\n")
    _readout_refused(fresh)


def test_readout_refuses_a_verdict_bound_to_another_packet_version(fresh):
    """[new] A sealed verdict whose packet_sha no longer matches (packet changed after sealing) is unbound → refuses."""
    W.flip_byte(W.packets(fresh.out / W.MEMBER, W.CLAUDE)[0], 40)
    _readout_refused(fresh)


@pytest.mark.parametrize("target", ["frozen", "manifest", "readme", "divergence"])
def test_readout_refuses_a_changed_frozen_file(fresh, target):
    """[repro] AC3: one byte of FROZEN.json / manifest.jsonl / README_JUDGE.md / divergence.json changed after the freeze → refuses."""
    name = {"frozen": "FROZEN.json", "manifest": "manifest.jsonl", "readme": "README_JUDGE.md", "divergence": "divergence.json"}[target]
    W.flip_byte(fresh.out / W.MEMBER / name, 7)
    _readout_refused(fresh)


@pytest.mark.parametrize("leg", [W.REF_LEG, W.TEST_LEG])
def test_readout_refuses_a_tampered_source_row(fresh, leg):
    """[repro] AC3: one byte changed in a SOURCE ROW file of either leg after the freeze → the member no longer verifies."""
    W.flip_byte(fresh.rows_file(leg), -4)
    _readout_refused(fresh)


def test_readout_refuses_a_tampered_final_tree_manifest(fresh):
    """[repro] AC3: one byte changed in a final-tree manifest (a frozen source) after the freeze → refuses."""
    W.flip_byte(fresh.manifest_path(W.TEST_LEG, "alpha"), 3)
    _readout_refused(fresh)


def test_readout_refuses_a_changed_committed_record(fresh):
    """[repro] The B8 record the freeze is bound to is not the committed bytes any more → refuses."""
    W.flip_byte(fresh.m76 / "st4" / "B8.json", -3)
    _readout_refused(fresh)


def test_readout_refuses_a_member_directory_outside_panel_aa(fresh, tmp_path):
    """[new] A member directory is read only below `panel.aa/` (copying it elsewhere does not verify)."""
    import shutil
    other = tmp_path / "elsewhere" / W.MEMBER
    shutil.copytree(fresh.out / W.MEMBER, other)
    with pytest.raises(RefusalError):
        _mod().aa_member_readout(other)
