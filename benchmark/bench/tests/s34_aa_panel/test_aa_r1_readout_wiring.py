"""S34-P5 W1, change review r1: the readout's wiring — `aa_readout` end to end over the three cases of the rule (GLM F2), the
V − X SIGNALS the readout may take (Sol P1), the empty-member axis (Sol P6), the output destinations (Sol P7), the exact rule
(Sol P11).

The member readouts are stubbed (`m76_aa_panel.aa_member_readout` returns a canned record per member: a fully judged A/A panel
needs the six members, two of them A8 members that exist only on the real tree); everything the readout does with them — the
committed SIGNALS, the five pre-registered V − X members, the rule per axis, the destinations — is the real code, on a small
git repository holding committed `st4/{B8,B8-A8,SIGNALS}.json` and the six member directories.

Class: [repro] a defect spec v1.3 fixes (expected to FAIL on the pre-fix candidate) · [new] a coverage gap · [inv] control.
"""

import json
from pathlib import Path

import pytest

from bench.p426_verify import RefusalError
from bench.tests.s34_aa_panel import aa_world as W

SIGNAL_MEMBERS = ("A7-s1", "A7-s2", "A7-s3", "A8-s1", "A8-s2")
EXCEEDS, WITHIN = "the V − X lean on {a} exceeds the same-arm drift", "the V − X lean on {a} is within the same-arm drift"
# a case = (V − X share of every member of the axis, the A/A shares cycled over the axis's members): dyadic, so the arithmetic is exact
CASES = {"exceeds": (0.25, (0.5625, 0.4375)),      # lean 0.25   drift 0.0625  excess +0.1875
         "tie": (0.25, (0.75, 0.25)),              # lean 0.25   drift 0.25    excess 0
         "within": (0.4375, (0.75, 0.25))}         # lean 0.0625 drift 0.25    excess −0.1875
EXPECT = {"exceeds": (0.25, 0.0625, 0.1875), "tie": (0.25, 0.25, 0.0), "within": (0.0625, 0.25, -0.1875)}


def _mod():
    from bench import m76_aa_panel
    return m76_aa_panel


def _git(repo, *args):
    return W.git(repo, *args)


class RWorld:
    """A repository with committed `st4/{B8,B8-A8,SIGNALS}.json` and the six (empty) member directories of `panel.aa/`."""

    def __init__(self, root, case7="exceeds", case8="within", signals=None, commit_signals=True):
        self.root = Path(root)
        self.repo = self.root / "repo"
        self.m76 = self.repo / "benchmark" / "results" / "m76"
        self.panel = self.m76 / "panel.aa"
        self.st4 = self.m76 / "st4"
        self.repo.mkdir(parents=True)
        _git(self.repo, "init", "-q")
        self.st4.mkdir(parents=True)
        b8, b8a8 = b'{"generator": "bench.p426_verify", "stand_in": 7}\n', b'{"generator": "bench.p426_verify", "stand_in": 8}\n'
        (self.st4 / "B8.json").write_bytes(b8)
        (self.st4 / "B8-A8.json").write_bytes(b8a8)
        self.header = dict(lever="kv", stage=4, pair=["x", "v"], b8_sha256=W.sha(b8), b8_a8_sha256=W.sha(b8a8))
        self.cases = {"A7": case7, "A8": case8}
        self.vx = {"A7": CASES[case7][0], "A8": CASES[case8][0]}
        members = {k: dict(length_adjusted=dict(adjusted=self.vx[k[:2]], raw=0.9), mean=0.9) for k in SIGNAL_MEMBERS}
        doc = dict(header=self.header, panel=dict(members=members))
        if signals:
            signals(doc)
        self.signals = self.st4 / "SIGNALS.json"
        self.signals.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")
        self.shares = {}
        for axis, case in self.cases.items():
            cyc = CASES[case][1]
            for k, m in enumerate(x for x in _mod().aa_members() if x["axis"] == axis):
                self.shares[m["member"]] = cyc[k % len(cyc)]
        dv = dict(all=dict(n=0), by_language={}, items=[])
        for member in self.shares:
            d = self.panel / member
            d.mkdir(parents=True)
            (d / "divergence.json").write_text(json.dumps(dict(member=member, aa=dv, vx=dict(dv, skipped={}, sessions=[]), counts={})) + "\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "fixture: committed records")
        if not commit_signals:
            return

    def stub(self, monkeypatch, shares=None):
        """Replace `aa_member_readout`: a canned record per member (its test share from the case; `shares` overrides)."""
        shares = dict(self.shares, **(shares or {}))
        hdr = self.header

        def fake(member_dir, n_boot=10000):
            name = Path(member_dir).name
            axis = next(m["axis"] for m in _mod().aa_members() if m["member"] == name)
            s = shares[name]
            la = None if s is None else dict(adjusted=s, raw=s, gamma=0.0, ci=[max(0.0, s - 0.1), min(1.0, s + 0.1)], n_items=1)
            return dict(member=name, axis=axis, test_share=s, length_adjusted=la, length_slope=None if s is None else 0.0,
                        inclusive_mean=0.5 if s is None else s, counts=dict(eligible=1, judged=int(s is not None), identical=0, excluded={}),
                        per_judge={W.CLAUDE: dict(raw=s, length_adjusted=la, verdicts=2)},
                        position={W.CLAUDE: dict(same_slot=0, items_decisive_both_orders=1, same_slot_rate=0.0)},
                        agreement=dict(pairs=2, agree=2, rate=1.0),
                        b8_sha256=hdr["b8_sha256"] if axis == "A7" else hdr["b8_a8_sha256"], base_b8_sha256=hdr["b8_sha256"])

        monkeypatch.setattr(_mod(), "aa_member_readout", fake)


def readout(rw, monkeypatch, signals=None, **stub):
    rw.stub(monkeypatch, **stub)
    return _mod().aa_readout(rw.panel, signals or rw.signals, n_boot=20)


# ====================================================================================================== GLM F2: three cases per axis
@pytest.mark.parametrize("case7, case8", [("exceeds", "within"), ("within", "exceeds"), ("tie", "tie"), ("exceeds", "exceeds")])
def test_readout_places_each_case_of_the_rule_on_its_axis(tmp_path, monkeypatch, case7, case8):
    """[new] GLM F2 (AC4): `aa_readout` takes the V − X shares of each axis from SIGNALS (the length-adjusted `adjusted` of its
    members, not `raw`) and the A/A shares of the axis's own members: each axis gets its own lean, drift, excess and label."""
    rw = RWorld(tmp_path, case7, case8)
    doc = readout(rw, monkeypatch)
    for axis, case in (("A7", case7), ("A8", case8)):
        lean, drift, excess = EXPECT[case]
        a = doc["axes"][axis]
        assert (a["lean"], a["drift"], a["excess"]) == (lean, drift, excess), (axis, a)
        assert EXCEEDS.format(a=axis) in a["label"] if case == "exceeds" else WITHIN.format(a=axis) in a["label"]
        assert (EXCEEDS.format(a=axis) in a["label"]) is (case == "exceeds")
    assert sorted(doc["members"]) == sorted(rw.shares)
    assert sorted(doc["axes"]["A7"]["aa_shares"]) == sorted(k for k in rw.shares if "A7" in k)
    assert sorted(doc["axes"]["A8"]["aa_shares"]) == sorted(k for k in rw.shares if "A8" in k)


def test_readout_takes_the_vx_shares_of_exactly_the_five_members(tmp_path, monkeypatch):
    """[new] GLM F2 / Sol P1: the V − X shares of the readout are those of A7-s1 / s2 / s3 and A8-s1 / s2 (the `adjusted` ones)."""
    rw = RWorld(tmp_path)
    doc = readout(rw, monkeypatch)
    assert sorted(doc["axes"]["A7"]["vx_shares"]) == ["A7-s1", "A7-s2", "A7-s3"]
    assert sorted(doc["axes"]["A8"]["vx_shares"]) == ["A8-s1", "A8-s2"]
    assert set(doc["axes"]["A7"]["vx_shares"].values()) == {rw.vx["A7"]} and set(doc["axes"]["A8"]["vx_shares"].values()) == {rw.vx["A8"]}


def test_the_readout_text_carries_the_labels(tmp_path, monkeypatch):
    """[new] The markdown names each axis's sentence."""
    rw = RWorld(tmp_path, "exceeds", "within")
    text = _mod().aa_markdown(readout(rw, monkeypatch))
    assert EXCEEDS.format(a="A7") in text and WITHIN.format(a="A8") in text


# ====================================================================================================== Sol P1: the SIGNALS
def _drop(member):
    return lambda doc: doc["panel"]["members"].pop(member)


def _add(member):
    return lambda doc: doc["panel"]["members"].__setitem__(member, dict(length_adjusted=dict(adjusted=0.0, raw=0.0)))


@pytest.mark.parametrize("tweak", [_drop("A8-s1"), _drop("A7-s3"), _add("A7-s4"), _add("A8-s3")],
                         ids=["missing-A8-s1", "missing-A7-s3", "extra-A7-s4", "extra-A8-s3"])
def test_readout_refuses_a_signals_that_is_not_the_five_pre_registered_members(tmp_path, monkeypatch, tweak):
    """[repro] Sol P1: the readout takes exactly the five pre-registered V − X members. Dropping A8-s1 from SIGNALS changes
    the A8 lean (0.36 pp → 5.84 pp on the real numbers) and so the label; the B8 hashes bind records, not the shares."""
    rw = RWorld(tmp_path, signals=tweak)
    with pytest.raises(RefusalError):
        readout(rw, monkeypatch)


def test_readout_refuses_a_signals_whose_bytes_are_not_the_committed_ones(tmp_path, monkeypatch):
    """[repro] Sol P1: the SIGNALS bytes equal the committed `st4/SIGNALS.json`: a working copy that dropped A8-s1 (the file
    is committed with all five) refuses."""
    rw = RWorld(tmp_path)
    doc = json.loads(rw.signals.read_text())
    doc["panel"]["members"].pop("A8-s1")
    rw.signals.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")             # uncommitted edit in the working tree
    with pytest.raises(RefusalError):
        readout(rw, monkeypatch)


def test_readout_refuses_a_signals_copy_elsewhere_with_other_bytes(tmp_path, monkeypatch):
    """[repro] Sol P1: ... and a copy outside the repository with other bytes is no `--vx-signals` either."""
    rw = RWorld(tmp_path)
    doc = json.loads(rw.signals.read_text())
    doc["panel"]["members"]["A7-s1"]["length_adjusted"]["adjusted"] = 0.1
    other = tmp_path / "SIGNALS-copy.json"
    other.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")
    with pytest.raises(RefusalError):
        readout(rw, monkeypatch, signals=other)


def test_readout_accepts_a_byte_identical_copy_of_the_committed_signals(tmp_path, monkeypatch):
    """[inv] The control of the P1 tests: a byte-identical copy of the committed SIGNALS reads like the file itself."""
    rw = RWorld(tmp_path)
    other = tmp_path / "SIGNALS-copy.json"
    other.write_bytes(rw.signals.read_bytes())
    assert readout(rw, monkeypatch, signals=other)["axes"]["A7"]["label"] == readout(rw, monkeypatch)["axes"]["A7"]["label"]


# ====================================================================================================== Sol P6: an axis with an empty member
def test_an_axis_with_a_zero_judged_member_reads_cannot_be_computed(tmp_path, monkeypatch):
    """[repro] Sol P6: a member without a length-adjusted share (zero judged packets) → its axis reads 'cannot be computed under
    the rule' (neither 'exceeds' nor 'within'; no 0.5 substituted); the other axis is unaffected."""
    rw = RWorld(tmp_path, "exceeds", "within")
    doc = readout(rw, monkeypatch, shares={"AA-A7-v-s2s3": None})
    label = doc["axes"]["A7"]["label"]
    assert "cannot be computed under the rule" in label.replace("pre-registered ", "").replace("preregistered ", "")
    assert "exceeds" not in label and "is within" not in label
    assert WITHIN.format(a="A8") in doc["axes"]["A8"]["label"]


# ====================================================================================================== Sol P7: destinations
def run_main(rw, out_json, out_md):
    return _mod().main(["readout", "--panel", str(rw.panel), "--vx-signals", str(rw.signals), "--out-json", str(out_json),
                        "--out-md", str(out_md)])


def test_the_documented_destination_works_on_a_fresh_checkout(tmp_path, monkeypatch):
    """[repro] Sol P7: `benchmark/results/m76/aa/AA.{json,md}` is written although `aa/` does not exist yet (created after the
    verification), both outputs."""
    rw = RWorld(tmp_path)
    rw.stub(monkeypatch)
    aa = rw.m76 / "aa"
    assert not aa.exists()
    assert run_main(rw, aa / "AA.json", aa / "AA.md") == 0
    doc = json.loads((aa / "AA.json").read_text())
    assert sorted(doc["axes"]) == ["A7", "A8"] and (aa / "AA.md").read_text().startswith("# W1")


def test_a_misdirected_json_destination_leaves_the_committed_signals_alone(tmp_path, monkeypatch):
    """[repro] Sol P7: `--out-json st4/SIGNALS.json` refuses (rc 2) and the committed record is byte-identical afterwards; the
    markdown destination, canonical, is not written either (both or none)."""
    rw = RWorld(tmp_path)
    rw.stub(monkeypatch)
    (rw.m76 / "aa").mkdir()                          # the destination directory exists: only the destination itself can refuse
    before = rw.signals.read_bytes()
    assert run_main(rw, rw.signals, rw.m76 / "aa" / "AA.md") == 2
    assert rw.signals.read_bytes() == before and not (rw.m76 / "aa" / "AA.md").exists()


def test_a_misdirected_markdown_destination_writes_nothing(tmp_path, monkeypatch):
    """[repro] Sol P7: `--out-md st4/B8.json` refuses; `AA.json` is not written."""
    rw = RWorld(tmp_path)
    rw.stub(monkeypatch)
    (rw.m76 / "aa").mkdir()
    before = (rw.st4 / "B8.json").read_bytes()
    assert run_main(rw, rw.m76 / "aa" / "AA.json", rw.st4 / "B8.json") == 2
    assert (rw.st4 / "B8.json").read_bytes() == before and not (rw.m76 / "aa" / "AA.json").exists()


@pytest.mark.parametrize("where", ["elsewhere", "same-file"])
def test_the_two_destinations_are_the_two_canonical_files(tmp_path, monkeypatch, where):
    """[repro] Sol P7: two distinct canonical destinations: a JSON path outside `m76/aa/`, or both outputs to one file, refuse."""
    rw = RWorld(tmp_path)
    rw.stub(monkeypatch)
    aa = rw.m76 / "aa"
    aa.mkdir()
    out_json, out_md = (tmp_path / "AA.json", aa / "AA.md") if where == "elsewhere" else (aa / "AA.json", aa / "AA.json")
    assert run_main(rw, out_json, out_md) == 2
    assert not (tmp_path / "AA.json").exists() and not (aa / "AA.md").exists()


# ====================================================================================================== Sol P11: the exact rule
@pytest.mark.parametrize("vx, aa, exceeds", [
    ([0.4999999999995], [0.5], True),                # excess +5e-13: positive, not a tie
    ([0.5000000000005], [0.5], False),               # excess −5e-13
    ([0.5], [0.5000000000005], False),               # lean 0, drift 5e-13: excess −5e-13
    ([0.25], [0.2500000000005], True),               # lean 0.25, drift 0.2499999999995: excess +5e-13
    ([0.25], [0.75], False),                         # exact tie (dyadic): 'within'
    ([0.25], [0.7500000000005], False)],             # excess −5e-13
    ids=["tiny-positive-vs-half", "tiny-negative-vs-half", "tiny-drift", "tiny-positive-on-drift", "exact-tie", "tiny-negative-on-drift"])
def test_rule_compares_exactly_without_a_dead_band(vx, aa, exceeds):
    """[repro] Sol P11: the rule is the spec's `excess > 0` (no tolerance band): an excess of 5e-13 is positive, an exact tie is not."""
    lean, drift, excess, label = _mod().aa_rule("A7", vx, aa)
    assert (excess > 0) is exceeds
    assert (EXCEEDS.format(a="A7") in label) is exceeds and (WITHIN.format(a="A7") in label) is (not exceeds)


def test_rule_reports_the_excess_it_compared():
    """[repro] Sol P11: the reported excess is the compared one (not clamped to 0)."""
    _, _, excess, _ = _mod().aa_rule("A7", [0.4999999999995], [0.5])
    assert 0 < excess < 1e-11
