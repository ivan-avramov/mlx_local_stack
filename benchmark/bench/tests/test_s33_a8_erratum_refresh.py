"""S33-P13: constraint 14's A8 refresh proof compares stage 3's A8 decider v8 fields with the refreshed family's. Stage 3's v8
carries a mis-entered `grader_image_id` (`98559f41…`, the tg2 grader's id) that S31-P6's sealed, committed erratum corrects to the
measured toolchain grader `6ed3b12a…`; the comparison must use the corrected value — and only through a valid erratum."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from bench import p426_hooks as ph
from bench import p426_plan

REPO = Path(__file__).resolve().parents[3]
V8_REL = p426_plan.STAGE3_A8_V8_REL
ERR_REL = p426_plan.STAGE3_A8_ERRATUM_REL
DECLARED = "sha256:98559f41e4c63683d1154253ebe09050264d35e42a8bbb3b15b2e52bea21bf44"
CORRECTED = "sha256:6ed3b12a7b96b9ba3590e073e1f156045cba35314f3fd0fb428f8376852a60b1"


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


def fake_repo(tmp_path, *, erratum=None, commit_erratum=True):
    """A git checkout holding the real stage-3 A8 v8 at its path and, optionally, an erratum document."""
    repo = tmp_path / "repo"
    (repo / V8_REL).parent.mkdir(parents=True)
    shutil.copyfile(REPO / V8_REL, repo / V8_REL)
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "v8")
    if erratum is not None:
        (repo / ERR_REL).write_text(json.dumps(erratum))
        if commit_erratum:
            git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
            git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "erratum")
    return repo


def real_erratum():
    return json.loads((REPO / ERR_REL).read_text())


def test_the_real_record_is_read_through_its_committed_erratum():
    s3, problems = p426_plan.stage3_a8_v8(REPO)
    assert problems == [], problems
    assert s3["doc"]["grader_image_id"] == DECLARED                      # the sealed record itself is never edited
    assert s3["effective"]["grader_image_id"] == CORRECTED
    assert s3["erratum"] == dict(path=ERR_REL.as_posix(), sha256=hashlib.sha256((REPO / ERR_REL).read_bytes()).hexdigest())
    assert {k: v for k, v in s3["effective"].items() if k != "grader_image_id"} == \
        {k: v for k, v in s3["doc"].items() if k != "grader_image_id"}


def test_without_an_erratum_the_record_is_read_as_is(tmp_path):
    s3, problems = p426_plan.stage3_a8_v8(fake_repo(tmp_path))
    assert problems == [] and s3["erratum"] is None and s3["effective"] == s3["doc"]


def _resealed(edit):
    body = {k: v for k, v in real_erratum().items() if k != "sha256"}
    edit(body)
    return ph.seal(body)


@pytest.mark.parametrize("why, doc", [
    ("the seal does not verify", dict(real_erratum(), corrected="sha256:" + "e" * 64)),
    ("an erratum of another v8", _resealed(lambda b: b.update(v8_sha256="a" * 64))),
    ("a field that is not correctable", _resealed(lambda b: b.update(field="tg2_image_id"))),
    ("declared is not the record's value", _resealed(lambda b: b.update(declared="sha256:" + "d" * 64))),
    ("not JSON object", ["x"]),
])
def test_an_invalid_erratum_refuses_and_corrects_nothing(tmp_path, why, doc):
    s3, problems = p426_plan.stage3_a8_v8(fake_repo(tmp_path, erratum=doc))
    assert any("erratum" in p for p in problems), (why, problems)
    assert s3["effective"]["grader_image_id"] == DECLARED, why


def test_an_uncommitted_erratum_refuses(tmp_path):
    s3, problems = p426_plan.stage3_a8_v8(fake_repo(tmp_path, erratum=real_erratum(), commit_erratum=False))
    assert any("erratum" in p and "not tracked" in p for p in problems), problems
    assert s3["effective"]["grader_image_id"] == DECLARED


def test_a_valid_erratum_in_a_fake_checkout_corrects(tmp_path):
    s3, problems = p426_plan.stage3_a8_v8(fake_repo(tmp_path, erratum=real_erratum()))
    assert problems == [] and s3["effective"]["grader_image_id"] == CORRECTED and s3["erratum"]["path"] == ERR_REL.as_posix()


# ------------------------------------------------------------------ cold read (Sol, S33-P13): P1 / P2 / P3 / P5
def _assert_corrects_nothing(s3):
    assert s3["effective"] == s3["doc"] and s3["erratum"] is None


def test_a_tracked_erratum_deleted_locally_refuses(tmp_path):
    repo = fake_repo(tmp_path, erratum=real_erratum())
    (repo / ERR_REL).unlink()
    s3, problems = p426_plan.stage3_a8_v8(repo)
    assert any("erratum" in p and "absent" in p for p in problems), problems
    _assert_corrects_nothing(s3)


def test_an_erratum_that_is_a_symlink_refuses(tmp_path):
    repo = fake_repo(tmp_path, erratum=real_erratum())
    (repo / ERR_REL).unlink()
    (repo / ERR_REL).symlink_to(tmp_path / "nowhere.json")
    s3, problems = p426_plan.stage3_a8_v8(repo)
    assert any("erratum" in p and "regular file" in p for p in problems), problems
    _assert_corrects_nothing(s3)


def test_a_resealed_erratum_naming_another_digest_refuses(tmp_path):
    """P2: a valid-looking erratum (sealed, this record, this field, declared right) with a third digest is not S31-P6's."""
    s3, problems = p426_plan.stage3_a8_v8(fake_repo(tmp_path, erratum=_resealed(lambda b: b.update(corrected="sha256:" + "c" * 64))))
    assert any("S31-P6" in p for p in problems), problems
    _assert_corrects_nothing(s3)


@pytest.mark.parametrize("doc", [dict(real_erratum(), corrected="sha256:" + "e" * 64), ["x"]])
def test_every_rejected_erratum_corrects_nothing(tmp_path, doc):
    s3, _ = p426_plan.stage3_a8_v8(fake_repo(tmp_path, erratum=doc))
    _assert_corrects_nothing(s3)


def test_the_builder_compares_the_corrected_value_and_records_the_erratum():
    """P3: the A8 section the v8 records — stage 3's corrected value beside the live one, and the erratum's provenance."""
    from bench import p426_freeze as fz
    s3, problems = p426_plan.stage3_a8_v8(REPO)
    assert problems == []
    live = {k: s3["effective"].get(k) for k in p426_plan.A8_IDENTITY_FIELDS}
    sec = fz.a8_refresh_section(s3, live)
    assert sec["fields"]["grader_image_id"] == dict(stage3=CORRECTED, refreshed=CORRECTED)
    assert all(v["stage3"] == v["refreshed"] for v in sec["fields"].values())
    assert sec["stage3_v8"] == dict(path=V8_REL.as_posix(), sha256=hashlib.sha256((REPO / V8_REL).read_bytes()).hexdigest(),
                                    x_commit=s3["doc"]["x_commit"], erratum=s3["erratum"])
    assert s3["erratum"] is not None


def test_without_an_erratum_the_builder_records_null(tmp_path):
    from bench import p426_freeze as fz
    s3, _ = p426_plan.stage3_a8_v8(fake_repo(tmp_path))
    sec = fz.a8_refresh_section(s3, {})
    assert sec["stage3_v8"]["erratum"] is None and sec["fields"]["grader_image_id"]["stage3"] == DECLARED


def _erratum_problems(erratum):
    a8 = dict(stage3_v8=dict(path=V8_REL.as_posix(), sha256="a" * 64, x_commit="b" * 40, erratum=erratum), fields={}, files={})
    problems = p426_plan.refresh_record_problems(dict(a8=a8), arms=("x", "v"), heads={}, part1_sha256="0" * 64, part1_heads={},
                                                 sections=("tg2",), plan_reference={}, plan_refreshed={}, a8=True)
    return [p for p in problems if "stage3_v8" in p]


@pytest.mark.parametrize("erratum, ok", [
    (None, True),
    (dict(path=ERR_REL.as_posix(), sha256="f" * 64), True),
    (dict(path=ERR_REL.as_posix(), sha256=int("1" * 64)), False),              # P5: a number is not a digest
    (dict(path="elsewhere/v8_erratum.json", sha256="f" * 64), False),
    (dict(path=ERR_REL.as_posix()), False),
    (dict(path=ERR_REL.as_posix(), sha256="f" * 64, extra=1), False),
    ("13e2", False),
])
def test_the_checker_accepts_only_null_or_the_erratum_shape(erratum, ok):
    bad = [p for p in _erratum_problems(erratum) if "erratum" in p]
    assert (bad == []) is ok, bad


def test_the_checker_requires_the_erratum_key():
    a8 = dict(stage3_v8=dict(path=V8_REL.as_posix(), sha256="a" * 64, x_commit="b" * 40), fields={}, files={})
    problems = p426_plan.refresh_record_problems(dict(a8=a8), arms=("x", "v"), heads={}, part1_sha256="0" * 64, part1_heads={},
                                                 sections=("tg2",), plan_reference={}, plan_refreshed={}, a8=True)
    assert any("stage3_v8.erratum: missing" in p for p in problems), problems
