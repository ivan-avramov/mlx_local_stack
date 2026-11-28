"""S31-P6: B8-A8 rule 3.6's v8 identity and the sealed v8 erratum (spec `s31-v8-grader-image-erratum` v1.1).

Worlds are hard-link copies of the REAL C397-identity A8 records in a temp tree (support.World); the real records are never
touched. Where a test needs a mutated record it edits the copy.

Class of each test (comment above it): REPRODUCES = shows the failure the spec fixes (fails once the spec is met only if the
test pins the failure; here the baseline-failing tests are NEW); NEW = new behaviour, fails on the baseline by design;
INVARIANT = holds before and after (guards against over-loosening).

Assertions are on outcomes (pair accepted / rejected with a rule 3.6 reason, document status and keys, refusals); no A8
result, pass rate or verdict is read.
"""
from __future__ import annotations

import hashlib
import io
import json
from contextlib import redirect_stderr

import pytest

from bench import p426_hooks as ph
from bench import p426_verify as V
from bench.tests.s31b_frozen import support as S
from bench.tests.s31b_frozen.support import CORRECTED, DECLARED, DROP, OTHER, SESSIONS, World

pytestmark = pytest.mark.skipif(not S.real_present, reason="the real C397-identity records are not present in this checkout")

# The no-erratum record's bytes as the baseline writes them (`V.dumps(verify_a8_kv(...))`) over the real records.
BASELINE_NO_ERRATUM_SHA256 = "e42917f846d419cae9565942aca5147865d21954984351aded2f708940b012ad"


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    """(world, doc): the real records, no erratum, built once."""
    w = World(tmp_path_factory.mktemp("plain"))
    return w, w.build()


@pytest.fixture(scope="module")
def corrected(tmp_path_factory):
    """(world, doc, erratum): the real records with a valid erratum, built once."""
    w = World(tmp_path_factory.mktemp("corrected"))
    e = w.put_erratum()
    return w, w.build(), e


# ------------------------------------------------------------------------------------------------ premises on the real records
# INVARIANT: the premises the spec states about the real records hold (the tests below stand on them)
def test_premise_every_leg_records_the_corrected_id_and_v8_the_declared_one(world):
    v8 = world.v8()
    assert v8["grader_image_id"] == DECLARED == v8["tg2_image_id"] != CORRECTED
    assert ph.sealed_ok(v8)
    for session in SESSIONS:
        for arm in S.ARMS:
            for man in world.manifests(session, arm):
                doc = json.loads(man.read_text())
                assert doc["runtime"]["policy"]["toolchain"]["grader_image_id"] == CORRECTED, man


# INVARIANT: the designer's real erratum (the file to be published) is a well-formed one for these records
@pytest.mark.skipif(not S.MATERIAL_ERRATUM.is_file(), reason="the designer's erratum is not in the material")
def test_premise_the_designers_erratum_is_sealed_and_names_this_v8(world):
    e = json.loads(S.MATERIAL_ERRATUM.read_text())
    v8 = world.v8()
    assert ph.sealed_ok(e) and e["v8_sha256"] == v8["sha256"] and e["declared"] == v8["grader_image_id"]
    assert e["corrected"] == CORRECTED and e["field"] == "grader_image_id" and e["kind"] == "v8_erratum"


# --------------------------------------------------------------------------------------------- criterion 1 / 4: without erratum
# INVARIANT (reproduces the failure the spec fixes): without an erratum every pair is rejected on rule 3.6's grader_image_id
# reason, and only on it; B8-A8 is incomplete
def test_without_an_erratum_every_pair_is_rejected_on_the_grader_image_id_reason_only(plain):
    _, doc = plain
    assert doc["status"] == "incomplete"
    for session in SESSIONS:
        pair = S.pair_of(doc, session)
        assert pair["accepted"] is False and pair["status"] == "rejected", session
        assert pair["reasons"] and all("rule 3.6" in r and "grader_image_id" in r for r in pair["reasons"]), pair["reasons"]
        assert len(S.grader_reasons(pair)) == 8                       # 4 languages x 2 arms, one reason per leg manifest


# INVARIANT: no erratum -> no `v8_erratum` key and no erratum among the hashed inputs
def test_without_an_erratum_the_record_has_no_v8_erratum_key_and_no_erratum_input(plain):
    _, doc = plain
    assert "v8_erratum" not in doc
    assert not [k for k in doc["inputs"] if "erratum" in k]


# INVARIANT (criterion 4): without an erratum B8-A8 writes the very record the baseline writes
def test_without_an_erratum_the_record_is_byte_identical_to_the_baselines(plain):
    _, doc = plain
    got = hashlib.sha256(V.dumps(doc).encode("utf-8")).hexdigest()
    assert got == BASELINE_NO_ERRATUM_SHA256, got


# ------------------------------------------------------------------------------------------------------- criterion 1: with erratum
# NEW: the real records plus a valid erratum -> complete, all four pairs accepted with no reason
def test_with_a_valid_erratum_b8_a8_is_complete_and_accepts_every_pair(corrected):
    _, doc, _ = corrected
    assert doc["status"] == "complete", {s: S.pair_of(doc, s)["reasons"][:2] for s in SESSIONS}
    for session in SESSIONS:
        pair = S.pair_of(doc, session)
        assert pair["accepted"] is True and pair["status"] == "accepted" and pair["reasons"] == [], (session, pair["reasons"][:2])


# NEW: the record reports the erratum, exactly {file_sha256, sha256, field, declared, corrected, ruling}
def test_with_a_valid_erratum_the_record_reports_it(corrected):
    w, doc, e = corrected
    assert doc["v8_erratum"] == dict(file_sha256=S.sha_file(w.erratum_path), sha256=e["sha256"], field="grader_image_id",
                                     declared=w.v8()["grader_image_id"], corrected=CORRECTED, ruling=e["ruling"])


# NEW: the erratum is the only difference: the document minus the erratum report / its input and the pairs' verdict fields
# equals the no-erratum document (every other check unchanged)
def test_the_erratum_changes_nothing_but_the_verdict_of_rule_3_6(plain, corrected):
    _, base = plain
    _, got, _ = corrected
    assert got["inputs"] == {**base["inputs"], S.ERRATUM_REL: got["inputs"].get(S.ERRATUM_REL)}
    assert got["inputs"].get(S.ERRATUM_REL)
    verdict = ("accepted", "status", "reasons")
    for session in SESSIONS:
        a, b = S.pair_of(base, session), S.pair_of(got, session)
        assert {k: v for k, v in a.items() if k not in verdict} == {k: v for k, v in b.items() if k not in verdict}, session
    for key in ("axis", "lever", "corpus", "version", "pair", "label", "generator", "sessions", "base_b8_sha256", "repo_inputs",
                "v8_base", "allowed_differences", "latency"):
        assert got[key] == base[key], key


# NEW: the designer's real erratum file, placed verbatim in the copy, is accepted (skipped when not in the material)
@pytest.mark.skipif(not S.MATERIAL_ERRATUM.is_file(), reason="the designer's erratum is not in the material")
def test_the_designers_real_erratum_makes_b8_a8_complete(world):
    S.rewrite(world.erratum_path, S.MATERIAL_ERRATUM.read_bytes())
    doc = world.build()
    assert doc["status"] == "complete"
    assert all(S.pair_of(doc, s)["accepted"] is True for s in SESSIONS)
    assert doc["v8_erratum"]["corrected"] == CORRECTED and doc["v8_erratum"]["file_sha256"] == S.sha_file(world.erratum_path)


# --------------------------------------------------------------------------- criterion 2: a leg of another image still rejects
# NEW: one leg manifest whose image differs from `corrected` -> that pair is rejected with exactly one rule 3.6 grader_image_id
# reason naming that attempt and file; the other pairs stay accepted
@pytest.mark.parametrize("session,arm", [("s1", "x"), ("reload", "n16"), ("pilot", "x")])
def test_a_leg_of_another_image_still_rejects_on_the_grader_image_id_reason(world, session, arm):
    world.put_erratum()
    victim = world.manifests(session, arm)[0]
    world.mutate_manifest(victim, S.GRADER_PATH, OTHER)
    doc = world.build()
    pair = S.pair_of(doc, session)
    assert pair["accepted"] is False
    hits = S.grader_reasons(pair)
    assert len(hits) == 1 and victim.name.replace(".manifest.json", ".jsonl") in hits[0] and f"tg2-m76-{arm}-{session}.a1" in hits[0]
    assert OTHER[:24] in hits[0]
    assert all(S.pair_of(doc, s)["accepted"] is True for s in SESSIONS if s != session)
    assert doc["status"] == ("incomplete" if session in ("s1", "s2") else "complete")


# NEW: a leg that records the DECLARED (mis-entered) id is rejected under the erratum: only `corrected` is accepted
def test_a_leg_recording_the_declared_id_is_rejected_under_the_erratum(world):
    world.put_erratum()
    victim = world.manifests("s2", "n16")[0]
    world.mutate_manifest(victim, S.GRADER_PATH, DECLARED)
    pair = S.pair_of(world.build(), "s2")
    assert pair["accepted"] is False and len(S.grader_reasons(pair)) == 1


# NEW: a leg manifest with no grader image id (key removed / null) is rejected under the erratum (a missing value is a mismatch)
@pytest.mark.parametrize("value", [DROP, None], ids=["absent", "null"])
def test_a_leg_without_a_grader_image_id_is_rejected_under_the_erratum(world, value):
    world.put_erratum()
    world.mutate_manifest(world.manifests("s1", "n16")[0], S.GRADER_PATH, value)
    pair = S.pair_of(world.build(), "s1")
    assert pair["accepted"] is False and len(S.grader_reasons(pair)) == 1


# --------------------------------------------------------------------------------- criterion 3: the erratum changes only that rule
# INVARIANT: with an erratum present, a leg whose OTHER v8 identity fields differ is still rejected on that field's rule 3.6 reason
@pytest.mark.parametrize("path", ["runtime.probe_code_sha256", "runtime.scaffold_policy_sha256",
                                  "runtime.generation_identity_sha256", "runtime.policy.corpus_identity.draw_sha256",
                                  "runtime.policy.corpus_identity.universe_sha256"])
def test_the_erratum_does_not_relax_the_other_identity_fields(world, path):
    world.put_erratum()
    victim = world.manifests("s1", "x")[0]
    world.mutate_manifest(victim, path, "0" * 64)
    pair = S.pair_of(world.build(), "s1")
    assert pair["accepted"] is False and S.r36(pair, path), pair["reasons"][:3]


# INVARIANT: `corrected` never leaks into the tg2 image comparison — a leg whose corpus_identity.image is the corrected grader id
# (v8's tg2_image_id is the other image) is rejected on the tg2 image reason, with the erratum present
def test_the_corrected_id_is_not_accepted_as_the_tg2_image(world):
    world.put_erratum()
    victim = world.manifests("s1", "x")[0]
    world.mutate_manifest(victim, "runtime.policy.corpus_identity.image", CORRECTED)
    pair = S.pair_of(world.build(), "s1")
    assert pair["accepted"] is False and S.r36(pair, "corpus_identity.image"), pair["reasons"][:3]


# INVARIANT: an edited v8 (content changed, stale self-hash) is still rejected on the v8 self-hash rule with an erratum present
def test_an_edited_v8_is_not_rescued_by_an_erratum(world):
    world.put_erratum()
    v8 = world.v8()
    v8["settle_bound_s"] = v8["settle_bound_s"] + 1.0                      # edited, the stale `sha256` kept
    S.rewrite(world.v8_path, v8)
    doc = world.build()
    assert doc["status"] == "incomplete"
    assert all(S.pair_of(doc, s)["accepted"] is False for s in SESSIONS)
    assert all(any("rule 2" in r and "self-hash" in r for r in S.pair_of(doc, s)["reasons"]) for s in SESSIONS)


# INVARIANT: a v8 re-sealed with other content has another sha256; an erratum naming the old one is refused, never applied
def test_an_erratum_naming_a_resealed_v8_is_refused(world):
    world.put_erratum()
    v8 = world.v8()
    S.rewrite(world.v8_path, ph.seal({k: v for k, v in dict(v8, settle_bound_s=v8["settle_bound_s"] + 1.0).items() if k != "sha256"}))
    with pytest.raises(V.RefusalError, match="v8_erratum"):
        world.build()


# ------------------------------------------------------------------------------------------- criterion 3: the validation matrix
# (id, override, keywords any of which must be named in the refusal; () = the file name suffices)
MATRIX = [
    # the seal
    ("no-seal", dict(sha256=DROP), ("sha256", "seal")),
    ("wrong-seal", dict(sha256="0" * 64), ("sha256", "seal")),
    ("seal-not-hex", dict(sha256="zz"), ("sha256", "seal")),
    ("seal-not-a-string", dict(sha256=7), ("sha256", "seal")),
    # missing keys (re-sealed: the only wrong thing is the missing key)
    *[(f"missing-{k}", {k: DROP}, (k,)) for k in ("kind", "v8_sha256", "field", "declared", "corrected", "reason", "ruling", "evidence")],
    # an extra key (re-sealed)
    ("extra-key", dict(note="x"), ("note",)),
    # kind / v8 sha / field
    ("kind-other", dict(kind="v8_amendment"), ("kind",)),
    ("kind-not-a-string", dict(kind=3), ("kind",)),
    ("v8-sha-other", dict(v8_sha256="1" * 64), ("v8_sha256", "v8")),
    ("v8-sha-not-hex", dict(v8_sha256="xyz"), ("v8_sha256", "v8")),
    ("field-tg2-image", dict(field="tg2_image_id"), ("field",)),
    ("field-other-key", dict(field="arms"), ("field",)),
    ("field-empty", dict(field=""), ("field",)),
    ("field-not-a-string", dict(field=["grader_image_id"]), ("field",)),
    # declared (must equal the v8's value; a full lowercase sha256:<64 hex>)
    ("declared-not-the-v8s", dict(declared=OTHER), ("declared",)),
    ("declared-no-prefix", dict(declared=DECLARED[len("sha256:"):]), ("declared",)),
    ("declared-short", dict(declared=DECLARED[:30]), ("declared",)),
    ("declared-upper", dict(declared=DECLARED.upper().replace("SHA256:", "sha256:")), ("declared",)),
    ("declared-not-a-string", dict(declared=5), ("declared",)),
    # corrected (the same format, != declared)
    ("corrected-equals-declared", dict(corrected=DECLARED), ("corrected",)),
    ("corrected-no-prefix", dict(corrected=CORRECTED[len("sha256:"):]), ("corrected",)),
    ("corrected-63-hex", dict(corrected=CORRECTED[:-1]), ("corrected",)),
    ("corrected-upper", dict(corrected=CORRECTED.replace("6ed3b12a", "6ED3B12A")), ("corrected",)),
    ("corrected-not-a-string", dict(corrected=None), ("corrected",)),
    # reason / ruling: non-empty strings
    ("reason-empty", dict(reason=""), ("reason",)),
    ("reason-not-a-string", dict(reason=5), ("reason",)),
    ("ruling-empty", dict(ruling=""), ("ruling",)),
    ("ruling-not-a-string", dict(ruling=None), ("ruling",)),
    # evidence: a non-empty list of non-empty strings
    ("evidence-empty-list", dict(evidence=[]), ("evidence",)),
    ("evidence-a-string", dict(evidence="rehearsal"), ("evidence",)),
    ("evidence-empty-item", dict(evidence=["ok", ""]), ("evidence",)),
    ("evidence-non-string-item", dict(evidence=["ok", 1]), ("evidence",)),
    ("evidence-null", dict(evidence=None), ("evidence",)),
]

@pytest.fixture(scope="module")
def mworld(tmp_path_factory):
    """One world shared by the matrix: each case rewrites only `run/v8_erratum.json` (and the case's own test sets it)."""
    return World(tmp_path_factory.mktemp("matrix"))


def _refusal(world):
    with pytest.raises(V.RefusalError) as exc:
        world.build()
    return str(exc.value)


# NEW: every invalid-erratum variant refuses (never silently ignored), naming the file and the offending key
@pytest.mark.parametrize("case,over,keywords", MATRIX, ids=[m[0] for m in MATRIX])
def test_an_invalid_erratum_refuses(mworld, case, over, keywords):
    mworld.put_erratum(**over)
    msg = _refusal(mworld)
    assert "v8_erratum" in msg, msg
    assert any(k in msg for k in keywords), (keywords, msg)


# NEW: the file is not JSON / not an object / not UTF-8 -> a refusal naming the file
@pytest.mark.parametrize("data", [b"{not json", b"", b"[]", b"null", b'"a string"', b"7", b"\xff\xfe\x00"],
                         ids=["garbage", "empty", "list", "null", "string", "number", "binary"])
def test_an_erratum_that_is_not_a_json_object_refuses(mworld, data):
    mworld.put_erratum_bytes(data)
    assert "v8_erratum" in _refusal(mworld)


# NEW: an erratum edited after sealing (content changed, the seal kept) refuses
@pytest.mark.parametrize("key,value", [("corrected", OTHER), ("reason", "edited"), ("ruling", "edited"), ("evidence", ["edited"])],
                         ids=["corrected", "reason", "ruling", "evidence"])
def test_an_erratum_edited_after_sealing_refuses(mworld, key, value):
    doc = mworld.put_erratum()
    S.rewrite(mworld.erratum_path, dict(doc, **{key: value}))
    assert "v8_erratum" in _refusal(mworld)


# INVARIANT/NEW: a refusal never leaves a partial accepted state — the same world with the bad erratum removed builds as plain
def test_removing_a_bad_erratum_restores_the_plain_outcome(world, plain):
    world.put_erratum(sha256="0" * 64)
    world.erratum_path.unlink()
    assert V.dumps(world.build()) == V.dumps(plain[1])


# ---------------------------------------------------------------------------------------- the erratum is a hashed input
# NEW: the erratum is among B8-A8's hashed inputs, keyed rows-root relative with the file's sha
def test_the_erratum_is_a_hashed_input(corrected):
    w, doc, _ = corrected
    assert doc["inputs"][S.ERRATUM_REL] == S.sha_file(w.erratum_path)


# NEW: `check_b8_a8` passes on the untouched inputs and detects an edit of the erratum after B8-A8 was written
def test_check_b8_a8_detects_an_edited_erratum(world):
    world.put_erratum()
    doc = world.build()
    assert V.check_b8_a8(world.rows, doc, world.b8_sha(), V.STACK_REPO) is doc
    S.rewrite(world.erratum_path, dict(json.loads(world.erratum_path.read_text()), reason="edited after the fact"))
    with pytest.raises(V.RefusalError, match="v8_erratum"):
        V.check_b8_a8(world.rows, doc, world.b8_sha(), V.STACK_REPO)


# NEW: ... and its removal
def test_check_b8_a8_detects_a_removed_erratum(world):
    world.put_erratum()
    doc = world.build()
    world.erratum_path.unlink()
    with pytest.raises(V.RefusalError, match="v8_erratum"):
        V.check_b8_a8(world.rows, doc, world.b8_sha(), V.STACK_REPO)


# INVARIANT: without an erratum `check_b8_a8` passes on the untouched inputs (no erratum among them)
def test_check_b8_a8_passes_without_an_erratum(plain):
    w, doc = plain
    assert V.check_b8_a8(w.rows, doc, w.b8_sha(), V.STACK_REPO) is doc


# ---------------------------------------------------------------------------------------------------------------------- the CLI
def _cli(world, monkeypatch, tmp_path):
    """`python -m bench.p426_verify --lever kv all --pair n16,x` over the world with the (slow, unrelated) B8 builder stubbed."""
    monkeypatch.setattr(V, "verify_all_kv", lambda *a, **k: {"stub": "b8"})
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    argv = ["--lever", "kv", "all", "--results-root", str(world.m76), "--rows-root", str(world.rows), "--repo", str(S.REPO),
            "--pair", "n16,x", "--out", str(out_dir / "B8.json")]
    err = io.StringIO()
    with redirect_stderr(err):
        rc = V.main(argv)
    return rc, err.getvalue(), out_dir


# NEW (success path): a valid erratum -> exit 0, B8-A8.json beside B8.json is complete and reports the erratum
def test_cli_with_a_valid_erratum_writes_a_complete_b8_a8(world, monkeypatch, tmp_path):
    world.put_erratum()
    rc, err, out = _cli(world, monkeypatch, tmp_path)
    assert rc == 0, err
    doc = json.loads((out / "B8-A8.json").read_text())
    assert doc["status"] == "complete" and doc["v8_erratum"]["corrected"] == CORRECTED


# INVARIANT (failure path of the spec's interface): without an erratum the CLI still writes B8-A8.json, every pair rejected
def test_cli_without_an_erratum_writes_an_incomplete_b8_a8(world, monkeypatch, tmp_path):
    rc, err, out = _cli(world, monkeypatch, tmp_path)
    assert rc == 0, err
    doc = json.loads((out / "B8-A8.json").read_text())
    assert doc["status"] == "incomplete" and "v8_erratum" not in doc
    assert all(p["accepted"] is False for p in doc["pairs"])


# NEW: an erratum with a broken seal / naming another field / a wrong v8 sha -> `REFUSED:` and exit 2, no B8-A8.json
@pytest.mark.parametrize("over", [dict(sha256="0" * 64), dict(field="tg2_image_id"), dict(v8_sha256="1" * 64)],
                         ids=["broken-seal", "other-field", "wrong-v8-sha"])
def test_cli_with_an_invalid_erratum_refuses(world, monkeypatch, tmp_path, over):
    world.put_erratum(**over)
    rc, err, out = _cli(world, monkeypatch, tmp_path)
    assert rc == 2 and err.startswith("REFUSED: ") and "v8_erratum" in err, err
    assert not (out / "B8-A8.json").exists()
