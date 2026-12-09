"""S34-P5 W1, change review r1 (round 1): failing-case tests for the adopted defects (Sol P2–P6, P9, P10; GLM F5) and the
adopted test gaps (GLM F1, F4, F6, F7; Sol P10), on the A7 fixture (`aa_world`). Spec v1.3 ("v1.3 (change review r1)").

Class: [repro] reproduces a defect the spec v1.3 fixes (expected to FAIL on the pre-fix candidate and pass after the fix) ·
[new] new behaviour / a gap in the coverage (expected to pass already unless stated) · [inv] preserves an invariant.
Every test states which review finding it covers.
"""

import json
import math
import re

import pytest

from bench import p426_panel as P
from bench.p426_verify import RefusalError
from bench.tests.s34_aa_panel import aa_world as W

PLAN = W.PLAN
CALLS_OTHER_THAN_VERSION = lambda w: [l for l in (w.calls.read_text().splitlines() if w.calls.exists() else []) if l != "--version"]


def _mod():
    from bench import m76_aa_panel
    return m76_aa_panel


def inproc(w, monkeypatch):
    """The environment the CLI subprocess gets, for an in-process call."""
    for k in ("MLX_BENCH_RESULTS", "STACK_WORKDIR"):
        monkeypatch.setenv(k, w.env()[k])


def export_inproc(w, members=(W.MEMBER,)):
    return _mod().aa_export(list(members), w.m76, w.rows_root, w.repo, w.evidence, w.polyglot, w.universe, w.judges, w.out)


def edit_json(path, fn):
    doc = json.loads(path.read_text())
    fn(doc)
    path.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")


def built_and_exported(tmp_path, items=None, sessions=W.SESSIONS):
    w = W.build_world(tmp_path, items=items, sessions=sessions)
    r = W.export(w)
    assert r.returncode == 0, r.stderr
    return w


# ====================================================================================================== Sol P2: judge identities
def _substitute_model(doc):
    doc["judges"][1]["model"] = "gpt-substitute-model"


def test_export_refuses_vx_judges_that_are_not_the_committed_freezes(tmp_path):
    """[repro] Sol P2: the V − X judge lists are checked against Git at export. The working-tree `panel.st4/*/FROZEN.json`
    judge models are edited (uncommitted) and a `--judges` file names the edited pair: the committed freezes say otherwise."""
    w = W.build_world(tmp_path)
    for member in ("A7-s1", "A8-s1"):
        edit_json(w.m76 / "panel.st4" / member / "FROZEN.json", _substitute_model)
    judges = json.loads(w.judges.read_text())
    judges["text"][1]["model"] = "gpt-substitute-model"
    alt = tmp_path / "judges-substitute.json"
    alt.write_text(json.dumps(judges))
    r = W.export(w, judges=alt)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not w.out.exists() or not any(w.out.iterdir())


def test_cursor_refuses_a_judge_model_edited_in_frozen_after_the_export(tmp_path):
    """[repro] Sol P2: the pre-registered identities are re-checked before `cursor`: the Cursor `model` of a member's FROZEN.json
    changed after export → rc 2 and the substitute model is never called."""
    w = built_and_exported(tmp_path)
    m = w.out / W.MEMBER
    edit_json(m / "FROZEN.json", _substitute_model)
    r = W.run_cli(w, "cursor", "--out", m, "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert CALLS_OTHER_THAN_VERSION(w) == []


def test_seal_refuses_a_judge_edited_in_frozen_after_the_export(tmp_path):
    """[repro] Sol P2: ... and before `seal` (the Claude judge's model recorded in FROZEN.json changed)."""
    w = built_and_exported(tmp_path)
    m = w.out / W.MEMBER
    W.write_staged_verdicts(W.stage(w, m, plan=PLAN), PLAN)
    edit_json(m / "FROZEN.json", lambda d: d["judges"][0].__setitem__("client", "claude-code:other-agent"))
    r = W.run_cli(w, "seal", "--out", m, "--judge", W.CLAUDE, "--client-version", W.CLAUDE_VERSION, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not any("packet_sha" in p.read_text() for p in m.rglob("*.verdict.json"))


def test_member_readout_refuses_a_judge_edited_in_frozen_after_judging(tmp_path):
    """[repro] Sol P2: ... and before the readout: verdicts admitted under a substituted judge identity are not a reading."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    seal, cur = W.judge_all(w, m, PLAN)
    assert seal.returncode == 0 and cur.returncode == 0
    edit_json(m / "FROZEN.json", _substitute_model)
    with pytest.raises(RefusalError):
        _mod().aa_member_readout(m, n_boot=50)


# ====================================================================================================== Sol P3: blinding
def _run_id(leg):
    return f"20261114T000000-{W.sha(leg.encode())[:12]}"


@pytest.mark.parametrize("marker", ["x-s2", "x-s1", W.TEST_LEG, W.TEST_LEG[:-3], _run_id(W.TEST_LEG), _run_id(W.REF_LEG)],
                         ids=["alias-x-s2", "alias-x-s1", "leg-name", "leg-no-attempt", "test-run-id", "ref-run-id"])
def test_export_refuses_a_response_that_names_a_run(tmp_path, marker):
    """[repro] Sol P3: the leak scan covers the member's leg names, run ids and aliases (`x-s2` …): a diff that says which run
    wrote it tells the judge which response is the later session's. The packet must not be frozen."""
    items = W.default_items()
    items[0] = W.item("alpha", test_src=f"def alpha():\n    return 'TESTSIDE'  # {marker}\n")
    w = W.build_world(tmp_path, items=items)
    r = W.export(w)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not w.out.exists() or not any(w.out.iterdir())


def test_a_clean_response_still_exports_with_the_same_markers_absent(tmp_path):
    """[inv] The control of the leak tests: the same fixture without a run marker exports (the refusals above are the marker's)."""
    items = W.default_items()
    items[0] = W.item("alpha", test_src="def alpha():\n    return 'TESTSIDE'  # a comment\n")
    w = W.build_world(tmp_path, items=items)
    r = W.export(w)
    assert r.returncode == 0, r.stderr


def test_the_cursor_workspace_path_names_no_member_arm_or_session(tmp_path):
    """[repro] Sol P3: the client is given neutral packet paths: the `--workspace` of each cursor-agent call has no member id,
    arm or session pair in it (the member directory's name is `AA-A7-x-s1s2`)."""
    w = built_and_exported(tmp_path)
    r = W.run_cli(w, "cursor", "--out", w.out / W.MEMBER, "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 0, r.stderr
    spaces = [l for l in w.ws_log.read_text().splitlines() if l]
    assert len(spaces) == 8
    for ws in spaces:
        assert W.MEMBER not in ws and "x-s1s2" not in ws, ws
        tail = "/".join(ws.rstrip("/").split("/")[-3:])
        assert not re.search(r"AA-|x-s\d|s1s2|tg1|\.a1", tail), tail


# ====================================================================================================== Sol P4: packet bodies
def _wrap_packet(monkeypatch, rid, fn):
    orig = P._a7_packet

    def wrapped(ctx, item, *a, **k):
        pkt = orig(ctx, item, *a, **k)
        return fn(pkt) if item[1] == rid else pkt

    monkeypatch.setattr(P, "_a7_packet", wrapped)


@pytest.mark.parametrize("fn", [lambda p: dict(p, off=p["on"], on=p["off"]),
                                lambda p: dict(p, on=p["on"].replace("TESTSIDE", "OTHERSID")),
                                lambda p: dict(p, off=p["off"].replace("REF_SIDE", "OTHERSID"))],
                         ids=["reversed-bodies", "wrong-test-body", "wrong-ref-body"])
def test_export_refuses_a_packet_whose_response_bodies_are_not_the_verified_sides(tmp_path, monkeypatch, fn):
    """[repro] Sol P4: the ordered response bodies of each packet are checked against the verified sources before freezing. The
    metadata (keys, manifest shas, prompt) is correct and the lengths equal (REF_SIDE / TESTSIDE / OTHERSID: 8 characters), so
    only a body check can see a reversed or substituted response."""
    w = W.build_world(tmp_path)
    inproc(w, monkeypatch)
    _wrap_packet(monkeypatch, "python/alpha", fn)
    with pytest.raises(RefusalError):
        export_inproc(w)
    assert not w.out.exists() or not any(w.out.iterdir())


@pytest.mark.parametrize("field, delta", [("len_test", 1), ("len_ref", 1)])
def test_a_frozen_length_edited_after_the_export_refuses_before_any_judge_runs(tmp_path, field, delta):
    """[repro] Sol P4: a positive `len_test` / `len_ref` edit in FROZEN.json (it changes the length fit) is a refusal at `cursor`."""
    w = built_and_exported(tmp_path)
    m = w.out / W.MEMBER
    edit_json(m / "FROZEN.json", lambda d: d["items"][0].__setitem__(field, d["items"][0][field] + delta))
    r = W.run_cli(w, "cursor", "--out", m, "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert CALLS_OTHER_THAN_VERSION(w) == []


# ====================================================================================================== Sol P5: identical pairs
def _append_space(path):
    path.write_bytes(path.read_bytes() + b" ")                          # still valid JSON, other bytes


def test_export_refuses_a_changed_manifest_of_an_identical_pair(tmp_path):
    """[repro] Sol P5: both final-tree manifests of an identical pair (`same`: equal B8 key shas) are verified before the item is
    counted at 0.5. One manifest changed on `main` (B8 still lists equal hashes) → refusal."""
    w = W.build_world(tmp_path)
    _append_space(w.manifest_path(W.REF_LEG, "same"))
    r = W.export(w)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not w.out.exists() or not any(w.out.iterdir())


def test_a_manifest_of_an_identical_pair_changed_after_the_export_refuses_the_member(tmp_path):
    """[repro] Sol P5: ... the manifests are bound by FROZEN.json: changed after the export, `cursor` refuses."""
    w = built_and_exported(tmp_path)
    _append_space(w.manifest_path(W.TEST_LEG, "same"))
    r = W.run_cli(w, "cursor", "--out", w.out / W.MEMBER, "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])


# ====================================================================================================== Sol P6: zero judged
def zero_judged_items():
    same = W.src("same", "SHARED_00")
    return [W.item("same", same, same), W.item("fail", test_pass=False)]


def test_a_member_with_only_identical_pairs_freezes(tmp_path):
    """[repro] Sol P6: no judged pair → zero packets, still a verified member: the export is rc 0 with judged 0, identical 1."""
    w = W.build_world(tmp_path, items=zero_judged_items())
    r = W.export(w)
    assert r.returncode == 0, r.stderr
    doc = json.loads((w.out / W.MEMBER / "FROZEN.json").read_text())
    assert doc["counts"]["items"] == 0 and doc["counts"]["identical"] == 1 and doc["counts"]["packet_files"] == 0
    assert not list((w.out / W.MEMBER).rglob("p*.md"))


def test_the_readout_of_a_zero_judged_member_reports_half_and_no_share(tmp_path):
    """[repro] Sol P6: inclusive mean 0.5, the length-adjusted share unavailable (never 0.5 substituted), no division by zero."""
    w = W.build_world(tmp_path, items=zero_judged_items())
    assert W.export(w).returncode == 0
    rec = _mod().aa_member_readout(w.out / W.MEMBER, n_boot=50)
    assert rec["inclusive_mean"] == pytest.approx(0.5)
    assert rec["test_share"] is None and rec["length_adjusted"] is None
    assert rec["counts"]["judged"] == 0 and rec["counts"]["identical"] == 1


# ====================================================================================================== Sol P9: own dependencies
def _frozen_sources(w, member):
    doc = json.loads((w.out / member / "FROZEN.json").read_text())
    return doc["sources"], doc["evidence"]


def test_a_grouped_export_freezes_each_members_own_dependencies(tmp_path):
    """[repro] Sol P9: x-s1s2 exported alongside x-s2s3 freezes exactly what it freezes alone (no s3 file among its sources)."""
    alone = W.build_world(tmp_path / "alone", sessions=W.ALL_SESSIONS)
    assert W.export(alone, members=("AA-A7-x-s1s2",)).returncode == 0
    grouped = W.build_world(tmp_path / "grouped", sessions=W.ALL_SESSIONS)
    assert W.export(grouped, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3")).returncode == 0
    sa, ea = _frozen_sources(alone, "AA-A7-x-s1s2")
    sg, eg = _frozen_sources(grouped, "AA-A7-x-s1s2")
    assert sg == sa and eg == ea
    assert not [k for k in sg if "-s3" in k] and not [k for k in eg if "-s3" in k]


def test_an_unrelated_s3_change_does_not_stop_judging_x_s1s2(tmp_path):
    """[repro] Sol P9: after a grouped export, a changed s3 row file must not prevent the Cursor judge of x-s1s2."""
    w = W.build_world(tmp_path, sessions=W.ALL_SESSIONS)
    assert W.export(w, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3")).returncode == 0
    W.flip_byte(w.rows_file("tg1-m76-st4-x-s3.a1"), -4)
    r = W.run_cli(w, "cursor", "--out", w.out / "AA-A7-x-s1s2", "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 0, r.stderr[-300:]


def test_that_s3_change_does_stop_x_s2s3(tmp_path):
    """[inv] The control of the P9 tests: the same s3 change refuses the member that depends on it."""
    w = W.build_world(tmp_path, sessions=W.ALL_SESSIONS)
    assert W.export(w, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3")).returncode == 0
    W.flip_byte(w.rows_file("tg1-m76-st4-x-s3.a1"), -4)
    r = W.run_cli(w, "cursor", "--out", w.out / "AA-A7-x-s2s3", "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")


# ====================================================================================================== Sol P10: the scoring path
def padded(slug, mark, k):
    return W.src(slug, mark) + "# padding line\n" * k


# every test side is at least as long as its reference (log ratios 0 … 0.9), the preference grows with the ratio: the fitted slope is
# clearly positive and the share at equal length (the intercept) is far from the raw mean, so a reversed or dropped term shows
P10_ITEMS = [W.item("alpha", padded("alpha", W.REF_MARK, 1), padded("alpha", W.TEST_MARK, 8)),
             W.item("beta", padded("beta", W.REF_MARK, 1), padded("beta", W.TEST_MARK, 5)),
             W.item("gamma", padded("gamma", W.REF_MARK, 3), padded("gamma", W.TEST_MARK, 3)),
             W.item("delta", padded("delta", W.REF_MARK, 3), padded("delta", W.TEST_MARK, 4)),
             W.item("eps", padded("eps", W.REF_MARK, 2), padded("eps", W.TEST_MARK, 3)),
             W.item("zeta", padded("zeta", W.REF_MARK, 4), padded("zeta", W.TEST_MARK, 4))]
P10_PLAN = {"alpha": {"claude": "test", "cursor": "test"},      # longer test side preferred by both ...
            "beta": {"claude": "test", "cursor": "A"},          # ... a judge that always says A (order-asymmetric)
            "gamma": {"claude": "ref", "cursor": "ref"},        # shorter test side not preferred
            "delta": {"claude": "ref", "cursor": "tie"},
            "eps": {"claude": "A", "cursor": "test"},
            "zeta": {"claude": "tie", "cursor": "ref"}}


@pytest.fixture(scope="module")
def p10(tmp_path_factory):
    w = W.build_world(tmp_path_factory.mktemp("p10"), items=P10_ITEMS)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    seal, cur = W.judge_all(w, m, P10_PLAN)
    assert seal.returncode == 0 and cur.returncode == 0, (seal.stderr, cur.stderr)
    return w, m, _mod().aa_member_readout(m, n_boot=200)


def _oracle_data(m, judge=None):
    """The V − X members' scoring data (`kv_panel_members`, p426_panel): one point per admitted verdict, {item, score, log(len_test /
    len_ref)}, derived here from the sealed verdict files and FROZEN.json only. Score: test 1 / tie 0.5 / reference 0, the choice
    read in the SHOWN order."""
    frozen = json.loads((m / "FROZEN.json").read_text())
    test_key = frozen["pair_keys"]["test"]
    meta = {i["item"]: i for i in frozen["items"]}
    data = []
    for line in (m / "manifest.jsonl").read_text().splitlines():
        row = json.loads(line)
        if judge is not None and row["judge"] != judge:
            continue
        choice = json.loads((m / row["path"]).with_name(row["pkt"] + ".verdict.json").read_text())["choice"]
        shown = (row["a_key"], row["b_key"]) if row["order"] == "AB" else (row["b_key"], row["a_key"])
        score = 0.5 if choice == "tie" else float((shown[0] if choice == "A" else shown[1]).startswith(f"{test_key}::"))
        it = meta[row["item_id"]]
        data.append(dict(item=row["item_id"], score=score, log_len_ratio=math.log(it["len_test"] / it["len_ref"])))
    return data


def test_the_fixture_has_unequal_lengths_asymmetric_verdicts_and_a_nonzero_slope(p10):
    """[new] Sol P10 premise: the fixture's log length ratios are far from 0 (both signs), the verdicts differ by judge and by
    order, and the fitted slope is clearly positive (longer test sides were preferred)."""
    w, m, rec = p10
    data = _oracle_data(m)
    ratios = [d["log_len_ratio"] for d in data]
    assert min(ratios) == 0.0 and max(ratios) > 0.7
    scores = {j: [d["score"] for d in _oracle_data(m, j)] for j in (W.CLAUDE, W.CURSOR)}
    assert scores[W.CLAUDE] != scores[W.CURSOR] and len(set(scores[W.CLAUDE] + scores[W.CURSOR])) == 3      # 0, 0.5, 1 all occur
    assert rec["length_slope"] > 0.3


def test_length_adjusted_share_and_interval_are_the_v_x_scoring_path_on_unequal_lengths(p10):
    """[new] Sol P10: share, slope, raw mean, item count and the item-clustered interval equal `length_adjusted` over the V − X
    members' scoring data (one point per verdict, clustered by item, log(len_test / len_ref)), rebuilt from the verdict files."""
    _, m, rec = p10
    want = P.length_adjusted(_oracle_data(m), n_boot=200, seed=426)
    la = rec["length_adjusted"]
    tol = 1e-5                                   # the optimiser's own tolerance (the data order differs between the two builds)
    assert la["adjusted"] == pytest.approx(want["adjusted"], abs=tol) and la["gamma"] == pytest.approx(want["gamma"], abs=1e-4)
    assert la["raw"] == pytest.approx(want["raw"]) and la["n_items"] == want["n_items"] == 6
    assert list(la["ci"]) == pytest.approx(list(want["ci"]), abs=tol)
    assert rec["test_share"] == pytest.approx(want["adjusted"], abs=tol)


def test_a_reversed_or_zeroed_length_ratio_would_give_another_share(p10):
    """[new] Sol P10 (the oracle discriminates): a zero length ratio changes the share and the interval (the intercept at equal
    length is far from the raw mean here), and a reversed ratio flips the reported slope's sign (the share at equal length is
    invariant under reversal, the slope is not) — so a candidate that dropped or reversed the term cannot pass the test above."""
    _, m, rec = p10
    data = _oracle_data(m)
    neg = P.length_adjusted([dict(d, log_len_ratio=-d["log_len_ratio"]) for d in data], n_boot=200, seed=426)
    zero = P.length_adjusted([dict(d, log_len_ratio=0.0) for d in data], n_boot=200, seed=426)
    assert abs(zero["adjusted"] - rec["test_share"]) > 5e-3
    assert abs(zero["ci"][0] - rec["length_adjusted"]["ci"][0]) > 1e-3 or abs(zero["ci"][1] - rec["length_adjusted"]["ci"][1]) > 1e-3
    assert rec["length_slope"] > 0.3 and neg["gamma"] == pytest.approx(-rec["length_slope"], abs=1e-3)


def test_the_interval_is_clustered_by_item(p10):
    """[new] Sol P10: the interval resamples items (all verdicts of an item together): it differs from the verdict-level one."""
    _, m, rec = p10
    data = _oracle_data(m)
    unclustered = P.length_adjusted([dict(d, item=f"{d['item']}#{i}") for i, d in enumerate(data)], n_boot=200, seed=426)
    assert list(rec["length_adjusted"]["ci"]) != pytest.approx(list(unclustered["ci"]), abs=1e-4)


def test_per_judge_shares_use_the_same_scoring_per_judge(p10):
    """[new] Sol P10: the per-judge raw share and adjusted share follow the same data restricted to that judge."""
    _, m, rec = p10
    for judge in (W.CLAUDE, W.CURSOR):
        data = _oracle_data(m, judge)
        pj = rec["per_judge"][judge]
        assert pj["raw"] == pytest.approx(sum(d["score"] for d in data) / len(data))
        assert pj["length_adjusted"]["adjusted"] == pytest.approx(P.length_adjusted(data, n_boot=200, seed=426)["adjusted"], abs=1e-5)


# ====================================================================================================== GLM F5: the filter
def test_zero_length_items_are_dropped_from_the_fit_like_the_v_x_members():
    """[repro] GLM F5: `length_adjusted` data mirror the V − X filter (both lengths > 0): an item with a zero length is left out of
    the data, not a `math domain error`."""
    rows = []
    for item, choice in (("a", "A"), ("b", "A"), ("c", "B"), ("d", "B")):
        for order in ("AB", "BA"):
            rows.append(dict(item_id=item, choice=choice, order=order, a_key=f"entry@t::{item}", b_key=f"entry@r::{item}"))
    meta = {"a": dict(len_ref=10, len_test=20), "b": dict(len_ref=0, len_test=5), "c": dict(len_ref=7, len_test=7),
            "d": dict(len_ref=9, len_test=3)}
    out = _mod()._la(rows, meta, "entry@t", n_boot=20)
    assert out["n_items"] == 3


# ====================================================================================================== GLM F1: the V − X half
def vx_items():
    ref, test = W.src("vxsame", W.REF_MARK), W.src("vxsame", W.TEST_MARK)
    return [W.item("alpha", v_tools=("edit", "bash", "bash")),
            W.item("beta", v_src=(padded("beta", "V_ONE_SD", 3), padded("beta", "V_TWO_SD", 2))),
            W.item("vxsame", v_src=(ref, test, W.src("vxsame", "V_TRE_SD"))),
            W.item("vxfail", v_pass=False)]


@pytest.fixture(scope="module")
def vx_world(tmp_path_factory):
    w = W.build_world(tmp_path_factory.mktemp("vx"), items=vx_items())
    assert W.export(w).returncode == 0
    return w, json.loads((w.out / W.MEMBER / "divergence.json").read_text())


def _tokens(text):
    return re.findall(r"\w+|[^\w\s]", text)


def _levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _x_src(it, session):
    return it["ref_src"] if session == "s1" else it["test_src"]


def _expected_vx(it, session, x_tools, v_tools):
    slug = it["slug"]
    dx = P._udiff(f"{slug}.py", b"# stub\n", _x_src(it, session).encode())
    dv = P._udiff(f"{slug}.py", b"# stub\n", it["v_src"][0 if session == "s1" else 1].encode())
    tx, tv = _tokens(dx), _tokens(dv)
    return dict(token_edit_distance=_levenshtein(tx, tv) / max(len(tx), len(tv)), abs_log_len_ratio=abs(math.log(len(dv) / len(dx))),
                total_diff_size=len(dx) + len(dv), tool_count_diff=abs(len(x_tools) - len(v_tools)))


def test_vx_half_has_a_record_per_judged_item_and_session_with_hand_computed_features(vx_world):
    """[new] GLM F1: `divergence.json` `vx` lists, per session of the member (s1, s2) and judged item that is a non-identical
    both-pass V − X pair, the four features of x vs v of THAT session; values recomputed here from the fixture's sources."""
    w, d = vx_world
    its = {it["slug"]: it for it in vx_items()}
    assert d["vx"]["sessions"] == ["s1", "s2"]
    got = {(r["item"].split("/", 1)[1], r["session"]): r for r in d["vx"]["items"]}
    assert sorted(got) == [("alpha", "s1"), ("alpha", "s2"), ("beta", "s1"), ("beta", "s2")]
    for (slug, session), rec in got.items():
        it = its[slug]
        want = _expected_vx(it, session, it["ref_tools"] if session == "s1" else it["test_tools"], it["v_tools"])
        for f, v in want.items():
            assert rec[f] == pytest.approx(v), (slug, session, f)
    assert got[("alpha", "s1")]["tool_count_diff"] == 2 and got[("beta", "s2")]["abs_log_len_ratio"] > 0


def test_vx_half_is_not_the_a_a_pair_again(vx_world):
    """[new] GLM F1 (the failure scenario): a V − X record is x vs v, not x vs x: its token distance differs from the same item's
    A/A record, and the A/A ones carry no session."""
    _, d = vx_world
    aa = {r["item"]: r for r in d["aa"]["items"]}
    vx = {(r["item"], r["session"]): r for r in d["vx"]["items"]}
    assert all("session" not in r for r in aa.values())
    assert vx[("python/alpha", "s1")]["tool_count_diff"] == 2 != aa["python/alpha"]["tool_count_diff"]
    assert vx[("python/beta", "s1")]["abs_log_len_ratio"] != pytest.approx(aa["python/beta"]["abs_log_len_ratio"])


def test_vx_skipped_lists_the_identical_and_the_not_both_pass_pairs(vx_world):
    """[new] GLM F1: the V − X pairs left out are listed under their reason and session: `vxsame` (x == v: identical, both
    sessions), `vxfail` (v does not pass: not both pass)."""
    _, d = vx_world
    skipped = d["vx"]["skipped"]
    ident = {s: next(v for k, v in skipped.items() if k.startswith(f"{s}:") and "identical" in k) for s in ("s1", "s2")}
    fail = {s: next(v for k, v in skipped.items() if k.startswith(f"{s}:") and "not both pass" in k) for s in ("s1", "s2")}
    assert all(v == ["python/vxsame"] for v in ident.values()) and all(v == ["python/vxfail"] for v in fail.values())


def test_vx_summaries_cover_the_listed_records(vx_world):
    """[new] GLM F1: the `all` summary of `vx` is over exactly the listed records (n 4); by language the same (python)."""
    _, d = vx_world
    assert d["vx"]["all"]["n"] == 4 and d["vx"]["by_language"]["python"]["n"] == 4
    mean = sum(r["tool_count_diff"] for r in d["vx"]["items"]) / 4
    assert d["vx"]["all"]["tool_count_diff"]["mean"] == pytest.approx(mean)


# ====================================================================================================== GLM F4 / F6 / F7
def _no_partials(w):
    assert not w.out.exists() or not any(w.out.iterdir()), list(w.out.iterdir())


def test_a_second_member_that_refuses_before_the_write_leaves_nothing(tmp_path):
    """[new] GLM F4: two members, the second not verifiable (an s3 row file changed): neither is exported, no `.partial`."""
    w = W.build_world(tmp_path, sessions=W.ALL_SESSIONS)
    W.flip_byte(w.rows_file("tg1-m76-st4-x-s3.a1"), -4)
    r = W.export(w, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3"))
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    _no_partials(w)


def test_a_second_member_that_fails_its_final_check_rolls_the_first_back(tmp_path, monkeypatch):
    """[new] GLM F4: both members are built; the second fails the final deep check → the first's `.partial` is removed and
    nothing was renamed (all-or-nothing)."""
    w = W.build_world(tmp_path, sessions=W.ALL_SESSIONS)
    inproc(w, monkeypatch)
    mod = _mod()
    orig = mod._check_frozen_dir

    def failing(out, name, deep=True):
        if name == "AA-A7-x-s2s3":
            raise RefusalError("second member refuses (test)")
        return orig(out, name, deep)

    monkeypatch.setattr(mod, "_check_frozen_dir", failing)
    with pytest.raises(RefusalError):
        export_inproc(w, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3"))
    _no_partials(w)


def test_a_two_member_export_freezes_both(tmp_path):
    """[inv] The control of F4: the same two members export when both verify."""
    w = W.build_world(tmp_path, sessions=W.ALL_SESSIONS)
    r = W.export(w, members=("AA-A7-x-s1s2", "AA-A7-x-s2s3"))
    assert r.returncode == 0, r.stderr
    assert (w.out / "AA-A7-x-s1s2" / "FROZEN.json").is_file() and (w.out / "AA-A7-x-s2s3" / "FROZEN.json").is_file()
    assert not list(w.out.glob(".*.partial"))


def test_reversed_judges_file_keeps_the_v_x_judge_order(tmp_path):
    """[new] GLM F6: `--judges` in the other order does not change the member: manifest and FROZEN follow the V − X record's
    order (claude first), and the manifest bytes equal those of an export with the file in the V − X order."""
    a = W.build_world(tmp_path / "a")
    b = W.build_world(tmp_path / "b")
    rev = json.loads(b.judges.read_text())
    rev["text"] = list(reversed(rev["text"]))
    alt = tmp_path / "reversed.json"
    alt.write_text(json.dumps(rev))
    assert W.export(a).returncode == 0
    r = W.export(b, judges=alt)
    assert r.returncode == 0, r.stderr
    fb = json.loads((b.out / W.MEMBER / "FROZEN.json").read_text())
    assert [j["label"] for j in fb["judges"]] == [W.CLAUDE, W.CURSOR]
    first = json.loads((b.out / W.MEMBER / "manifest.jsonl").read_text().splitlines()[0])
    assert first["judge"] == W.CLAUDE
    assert (b.out / W.MEMBER / "manifest.jsonl").read_bytes() == (a.out / W.MEMBER / "manifest.jsonl").read_bytes()


def test_a_member_named_twice_refuses(tmp_path):
    """[new] GLM F7: `--member` twice with the same id → rc 2, nothing written."""
    w = W.build_world(tmp_path)
    r = W.export(w, members=(W.MEMBER, W.MEMBER))
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    _no_partials(w)
