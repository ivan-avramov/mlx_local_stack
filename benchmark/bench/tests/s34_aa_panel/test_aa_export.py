"""S34-P5 W1 — `export`: freeze a member from committed rows + the evidence ref (AC 1, 2, 3).

All through the CLI (`python -m bench.m76_aa_panel export ...`) on the fixture world of `aa_world` (member AA-A7-x-s1s2:
items alpha, beta, gamma, delta judged; same = identical final trees; fail = test leg not passing).
Class legend: [new] new behaviour; [inv] preserves an invariant; [repro] reproduces a failure the spec fixes.
"""

import json
import shutil

import pytest

from bench.tests.s34_aa_panel import aa_world as W

JUDGED = ("alpha", "beta", "gamma", "delta")


@pytest.fixture
def world(tmp_path):
    return W.build_world(tmp_path)


@pytest.fixture
def frozen(world):
    r = W.export(world)
    assert r.returncode == 0, r.stderr
    return world, world.out / W.MEMBER


def _all_text(member):
    return "\n".join(p.read_text() for p in sorted(member.rglob("*")) if p.is_file() and p.suffix in (".md", ".json", ".jsonl"))


def _refused(r, out):
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert r.stderr.startswith("REFUSED: ") and len(r.stderr.strip().splitlines()) == 1, r.stderr
    assert not out.exists() or not any(out.rglob("*")), f"refusal wrote: {sorted(out.rglob('*'))[:5]}"


# ---------------------------------------------------------------------------------------------------- AC1: the freeze
def test_export_freezes_a_primary_member_with_its_files(frozen):
    """[new] AC1: `<out>/<member>/` holds FROZEN.json, manifest.jsonl, README_JUDGE.md, divergence.json and a directory per
    judge of batches of ≤ 10 packets; 4 judged items × 2 orders × 2 judges = 16 packets."""
    _, m = frozen
    for name in ("FROZEN.json", "manifest.jsonl", "README_JUDGE.md", "divergence.json"):
        assert (m / name).is_file(), name
    for judge in (W.CLAUDE, W.CURSOR):
        pk = W.packets(m, judge)
        assert len(pk) == 8
        assert max(len(list(b.glob("p*.md"))) for b in (m / judge).glob("batch*")) <= 10
    assert len(list(m.glob("*/batch*/p*.md"))) == 16


def test_every_packet_pairs_the_named_ref_and_test_responses_of_one_item(frozen):
    """[new] AC1: each packet shows exactly one ref-leg solution and one test-leg solution, both for the SAME item (the
    task's slug equals the slug in both solutions); ref and test legs are never the same side twice."""
    _, m = frozen
    seen = set()
    for judge in (W.CLAUDE, W.CURSOR):
        for p in W.packets(m, judge):
            t = p.read_text()
            a = t.split("## Response A", 1)[1].split("## Response B", 1)[0]
            b = t.split("## Response B", 1)[1]
            slug = t.split("Exercise slug: ", 1)[1].split()[0]
            seen.add(slug)
            assert sorted([W.REF_MARK in a, W.REF_MARK in b]) == [False, True], p.name
            assert sorted([W.TEST_MARK in a, W.TEST_MARK in b]) == [False, True], p.name
            assert (W.REF_MARK in a) != (W.TEST_MARK in a)
            assert f"def {slug}()" in a and f"def {slug}()" in b
    assert seen == set(JUDGED)


def test_packets_do_not_reveal_legs_runs_or_the_arm(frozen):
    """[inv] The packet content / leak checks of the V − X protocol: no leg name, run id, seed, arm key or 'A/A' hint reaches
    a judge-visible file (manifest.jsonl is the un-blinding file and is excluded)."""
    world, m = frozen
    runs = [v["run"] for v in world.legs.values()]
    forbidden = [W.REF_LEG, W.TEST_LEG, "x-s1", "x-s2", "st4", "wave2", "AA-A7", "same-arm", "A/A", "p426", "m76", *runs]
    for p in list(m.glob("*/batch*/p*.md")) + [m / "README_JUDGE.md"]:
        text = p.read_text()
        for bad in forbidden:
            assert bad not in text, f"{bad!r} in {p.relative_to(m)}"


def test_manifest_records_the_run_identities_never_one_arm_key_twice(frozen):
    """[new] Spec 'settled constraints': every record names the ref and test legs (run identities), never the arm key twice:
    manifest.jsonl a_key / b_key differ, and together name both legs' run identities."""
    world, m = frozen
    rows = [json.loads(l) for l in (m / "manifest.jsonl").read_text().splitlines()]
    assert len(rows) == 16
    for r in rows:
        assert r["a_key"] != r["b_key"]
    doc = (m / "FROZEN.json").read_text() + (m / "manifest.jsonl").read_text()
    for leg in (W.REF_LEG, W.TEST_LEG):
        assert leg in doc or world.legs[leg]["run"] in doc, f"{leg} not named in FROZEN / manifest"


def test_slots_are_balanced_and_seeded_so_reexport_is_byte_identical(world, tmp_path):
    """[new] Seed 426 as `kv_make_pairs`: exactly half the judged items show the test leg as A (in the AB order), and two
    exports of the same member are byte-identical (packets, manifest)."""
    # delivery 3: `--out` is the committed namespace `<results-root>/panel.aa`, so the first export is moved aside, then redone
    a, b = tmp_path / "a", world.out
    assert W.export(world).returncode == 0
    shutil.move(str(world.out), str(a))
    assert W.export(world).returncode == 0
    for rel in ("manifest.jsonl", *[p.relative_to(a / W.MEMBER).as_posix() for p in (a / W.MEMBER).glob("*/batch*/p*.md")]):
        assert (a / W.MEMBER / rel).read_bytes() == (b / W.MEMBER / rel).read_bytes(), rel
    rows = [json.loads(l) for l in (a / W.MEMBER / "manifest.jsonl").read_text().splitlines()]
    ab = [r for r in rows if r["judge"] == W.CLAUDE and r["order"] == "AB"]
    assert len(ab) == 4
    test_shown_first = [r for r in ab if W.TEST_MARK in (a / W.MEMBER / r["path"]).read_text().split("## Response A", 1)[1].split("## Response B", 1)[0]]
    assert len(test_shown_first) == 2, "slot assignment must be balanced: exactly half of the 4 judged items show test as A"


def test_frozen_json_binds_every_packet_and_every_source_row_and_evidence_file(frozen):
    """[new] AC3 prerequisite: FROZEN.json carries the sha256 of every packet and README / manifest, of both legs' source row
    files, of every final-tree manifest and of the evidence events + objects the packets were built from."""
    world, m = frozen
    doc = (m / "FROZEN.json").read_text()
    for p in list(m.glob("*/batch*/p*.md")) + [m / "README_JUDGE.md", m / "manifest.jsonl"]:
        assert W.sha(p.read_bytes()) in doc, p.relative_to(m)
    for leg in (W.REF_LEG, W.TEST_LEG):
        lines = world.rows_file(leg).read_text().splitlines()
        assert W.sha(world.rows_file(leg).read_bytes()) in doc or all(W.sha(l.encode()) in doc for l in lines), f"{leg} source rows"
        for it in JUDGED:
            stem = world.evidence_stem(leg, it)
            assert W.sha(world.blobs[stem + ".events.jsonl"]) in doc, f"{leg} {it} events"
            mf = world.m76 / W.NS / leg / "evidence" / world.legs[leg]["run"] / f"python__{it}.final_tree" / "manifest.json"
            assert W.sha(mf.read_bytes()) in doc, f"{leg} {it} manifest"


def test_export_writes_nothing_outside_its_member_directory(world):
    """[inv] Spec: reads committed rows and the evidence ref only; existing namespaces unchanged. The whole fixture repo +
    polyglot root + judges are byte-identical after the export except `<out>`."""
    skip = ("benchmark/results/m76/panel.aa",)
    before = (W.tree_digest(world.repo, skip), W.tree_digest(world.polyglot))
    refs = W.git(world.repo, "for-each-ref").decode()
    assert W.export(world).returncode == 0
    assert (W.tree_digest(world.repo, skip), W.tree_digest(world.polyglot)) == before
    assert W.git(world.repo, "for-each-ref").decode() == refs


# ---------------------------------------------------------------------------------------------------- AC2: eligibility
def test_identical_final_trees_are_counted_not_judged(frozen):
    """[new] AC2: `same` (byte-identical final trees) yields no packet, is counted as identical (1) and sits at 0.5 in the
    inclusive mean (checked in the readout tests)."""
    _, m = frozen
    for p in m.glob("*/batch*/p*.md"):
        assert "Exercise slug: same" not in p.read_text()
    frozen_doc = json.loads((m / "FROZEN.json").read_text())
    counts = W.dig(frozen_doc, r"identical")
    assert counts and any(v == 1 or (isinstance(v, str) and v.endswith("same")) for _, v in counts), counts
    assert not any(json.loads(l).get("item_id") in ("python/same", "same") for l in (m / "manifest.jsonl").read_text().splitlines())


def test_not_both_pass_is_excluded_and_listed(frozen):
    """[new] AC2: `fail` (test leg not passing) has no packet and is listed in FROZEN.json as excluded (named)."""
    _, m = frozen
    for p in m.glob("*/batch*/p*.md"):
        assert "Exercise slug: fail" not in p.read_text()
    doc = json.loads((m / "FROZEN.json").read_text())
    assert any("python/fail" == str(v) or "fail" == str(v) for _, v in W.walk(doc) if isinstance(v, str)), "excluded item not listed"
    assert W.dig(doc, r"exclud"), "no `excluded` record"


def test_a_ref_only_failure_is_also_excluded(tmp_path):
    """[new] AC2 both sides: an item the REF leg fails is excluded just as the test leg's."""
    w = W.build_world(tmp_path, items=W.default_items() + [W.item("refbad", ref_pass=False)])
    assert W.export(w).returncode == 0
    assert not any("Exercise slug: refbad" in p.read_text() for p in (w.out / W.MEMBER).glob("*/batch*/p*.md"))


# ---------------------------------------------------------------------------------------------------- refusals (rc 2, nothing written)
def test_unknown_member_refuses_and_writes_nothing(world):
    """[new] Interface: unknown member → rc 2, `REFUSED: <reason>` on stderr, nothing written."""
    _refused(W.export(world, members=("AA-A7-x-s9s9",)), world.out)


def test_member_directory_that_exists_refuses_and_is_left_untouched(frozen):
    """[inv] An existing member directory is never overwritten (the freeze is once)."""
    world, m = frozen
    before = W.tree_digest(world.out)
    r = W.export(world)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")
    assert W.tree_digest(world.out) == before


@pytest.mark.parametrize("what", ["object", "events", "manifest_on_main"])
def test_tampered_source_byte_refuses_the_freeze(world, what):
    """[repro] AC3: one flipped byte in a final-tree object on the evidence ref, in an events file on the evidence ref, or in
    a final-tree manifest on `main` refuses the freeze; nothing is written."""
    leg = W.TEST_LEG
    stem = world.evidence_stem(leg, "beta")
    blobs = dict(world.blobs)
    if what == "object":
        key = next(k for k in blobs if k.startswith(stem + ".final_tree/objects/"))
        blobs[key] = bytes([blobs[key][0] ^ 1]) + blobs[key][1:]
        evidence = W.evidence_commit(world.repo, blobs)
    elif what == "events":
        key = stem + ".events.jsonl"
        blobs[key] = blobs[key][:-2] + b"X\n"
        evidence = W.evidence_commit(world.repo, blobs)
    else:
        evidence = world.evidence
        mf = world.m76 / W.NS / leg / "evidence" / world.legs[leg]["run"] / "python__beta.final_tree" / "manifest.json"
        W.flip_byte(mf, 3)
    _refused(W.export(world, evidence=evidence), world.out)


def test_row_manifest_sha_of_another_item_refuses(world):
    """[repro] AC1 (wrong item): a test-leg row whose final_tree.manifest_sha256 is another item's refuses (the two sides of a
    packet must come from the same item)."""
    rows = [json.loads(l) for l in world.rows_file(W.TEST_LEG).read_text().splitlines()]
    by = {r["id"]: r for r in rows}
    by["python/alpha"]["final_tree"]["manifest_sha256"] = by["python/beta"]["final_tree"]["manifest_sha256"]
    world.rows_file(W.TEST_LEG).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    world.write_b8()          # re-bind the committed record to the edited rows: the refusal must come from the pairing, not the hash
    _refused(W.export(world), world.out)


def test_row_edited_after_the_committed_record_refuses(world):
    """[repro] AC3: one byte of a source row file changed after B8 recorded it → refuses (the file is not the bytes B8 verified)."""
    W.flip_byte(world.rows_file(W.TEST_LEG), -4)
    _refused(W.export(world), world.out)


def test_leg_that_is_not_the_attempt_b8_accepted_for_the_arm_refuses(world):
    """[repro] AC1 (arms other than named): the committed B8 names the V attempt as session s2's arm-x attempt → the test leg
    `tg1-m76-st4-x-s2.a1` is not the attempt accepted for (s2, x) → refuses."""
    p = world.m76 / "st4" / "B8.json"
    doc = json.loads(p.read_text())
    next(x for x in doc["axes"]["A7"]["pairs"] if x["pair"] == "s2")["attempts"]["x"] = W.leg_name("v", "s2")
    p.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")
    world.commit("B8 edited")
    _refused(W.export(world), world.out)


def test_b8_that_differs_from_its_committed_bytes_refuses(world):
    """[inv] The record is read as committed: an uncommitted edit of `st4/B8.json` refuses."""
    W.flip_byte(world.m76 / "st4" / "B8.json", -3)
    _refused(W.export(world), world.out)


def test_items_keyed_in_one_leg_only_are_excluded_and_listed(frozen):
    """[new] Spec v1.2: a member covers the items keyed in both legs; `onlys1` (s1 only) and `onlys2` (s2 only) are excluded,
    listed in FROZEN.json, and never packeted."""
    _, m = frozen
    for p in m.glob("*/batch*/p*.md"):
        text = p.read_text()
        assert "Exercise slug: onlys1" not in text and "Exercise slug: onlys2" not in text
    listed = {v for _, v in W.walk(json.loads((m / "FROZEN.json").read_text())) if isinstance(v, str)}
    assert {"python/onlys1", "python/onlys2"} <= listed


def test_leg_missing_from_the_results_root_refuses(world):
    """[repro] AC1 (a leg not in the table / not there): the test leg directory is absent → refuses, nothing written."""
    shutil.rmtree(world.leg_dir(W.TEST_LEG))
    _refused(W.export(world), world.out)


def test_two_legs_that_are_the_same_run_refuse(world):
    """[repro] AC1: ref and test must be different runs: pointing the table's test leg at the ref's rows (same run id in
    both) must not freeze a self-pair."""
    shutil.copy(world.rows_file(W.REF_LEG), world.rows_file(W.TEST_LEG))
    r = W.export(world)
    # the copied rows name the ref leg's run directories: the test leg's evidence is not where its rows say
    _refused(r, world.out)


def test_failure_leaves_no_partial_directory(world):
    """[inv] A refused member leaves neither its directory nor a `.partial` sibling."""
    mf = world.m76 / W.NS / W.TEST_LEG / "evidence" / world.legs[W.TEST_LEG]["run"] / "python__delta.final_tree" / "manifest.json"
    W.flip_byte(mf, 3)
    r = W.export(world)
    assert r.returncode == 2
    assert not world.out.exists() or [p.name for p in world.out.iterdir()] == []


def test_a_judges_file_other_than_the_pre_registered_pair_refuses(world, tmp_path):
    """[new] Spec: judges are exactly `claude-opus-5-5` + `cursor:gpt-5.6-sol-high`; a different pair refuses (reading: the
    pre-registration is enforced, not only recorded)."""
    other = json.loads(world.judges.read_text())
    other["text"][1].update(label="cursor:gpt-5.5", model="gpt-5.5")
    p = tmp_path / "other-judges.json"
    p.write_text(json.dumps(other))
    _refused(W.export(world, judges=p), world.out)


def test_single_family_judge_file_refuses(world, tmp_path):
    """[inv] The V − X protocol's two-family rule still holds: both judges of one family refuse."""
    other = json.loads(world.judges.read_text())
    other["text"][1]["family"] = "anthropic"
    p = tmp_path / "one-family.json"
    p.write_text(json.dumps(other))
    _refused(W.export(world, judges=p), world.out)


def test_a_start_tree_file_that_does_not_hash_to_the_universe_refuses(world):
    """[inv] The A7 start-tree check of the V − X packet code is reused: a stub changed under the polyglot root refuses."""
    stub = world.polyglot / "python" / "exercises" / "practice" / "alpha" / "alpha.py"
    stub.write_text("# stub changed\n")
    _refused(W.export(world), world.out)


def test_a_packet_that_leaks_an_identity_refuses(tmp_path):
    """[inv] The V − X leak check is reused: a solution containing a registry-style marker (`p426`) refuses; nothing written."""
    w = W.build_world(tmp_path, items=[W.item("alpha", test_src="def alpha():\n    return 'p426'\n", ref_src="def alpha():\n    return 'plain'\n")])
    _refused(W.export(w), w.out)


def test_a_non_utf8_solution_refuses_rather_than_writing_a_packet(tmp_path):
    """[inv] `_text()` of the V − X code: a final-tree file that is not UTF-8 refuses (no mangled packet)."""
    w = W.build_world(tmp_path, items=[W.item("alpha", ref_src="x", test_src="y")])
    bad = b"\xff\xfe\x00bad"
    # re-point the test leg's alpha object to non-UTF-8 bytes consistently (manifest, object, evidence commit)
    leg = W.TEST_LEG
    stem = w.evidence_stem(leg, "alpha")
    blobs = dict(w.blobs)
    old = next(k for k in blobs if k.startswith(stem + ".final_tree/objects/"))
    del blobs[old]
    blobs[stem + ".final_tree/objects/" + W.sha(bad)] = bad
    mf = w.m76 / W.NS / leg / "evidence" / w.legs[leg]["run"] / "python__alpha.final_tree" / "manifest.json"
    mf.write_text(json.dumps({"files": {"alpha.py": W.sha(bad)}, "missing": []}, indent=1, sort_keys=True) + "\n")
    rows = [json.loads(l) for l in w.rows_file(leg).read_text().splitlines()]
    rows[0]["final_tree"]["manifest_sha256"] = W.sha(mf.read_bytes())
    w.rows_file(leg).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    w.write_b8()
    _refused(W.export(w, evidence=W.evidence_commit(w.repo, blobs)), w.out)
