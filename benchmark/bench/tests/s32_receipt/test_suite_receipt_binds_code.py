"""S32-P24 acceptance 1-3 (spec .s32f-material/spec.md): `p426_freeze.suite_receipt_problems` accepts a PASS receipt for a commit C whose
harness code equals the reference head's (only the entry's arm delta, tests and docs differ), proven from git; and the v8 command
records it. See support.py for the surface assumed. [INV] passes on the baseline; [NEW] fails there (no such rule / keyword)."""
from __future__ import annotations

import json

import pytest

from bench import p426_freeze as fz
from bench.tests.s32_receipt import support as S


@pytest.fixture
def wd(tmp_path):
    return tmp_path / "wd"


def joined(got):
    return " | ".join(got)


# ------------------------------------------------------------------------------------------------ criterion 1: (a) unchanged
def test_a_receipt_for_the_reference_head_is_accepted_as_today(tmp_path, wd):
    """[INV] (a): the receipt's sha is the reference head: accepted, with no checkout at all (today's call shape)."""
    path, sha = S.receipt(wd, "a" * 40)
    assert fz.suite_receipt_problems(receipt=str(path), receipt_sha256=sha, off_head="a" * 40, wd=wd, digest_for=lambda s: S.DIGEST) == []


def test_a_receipt_for_another_commit_without_a_checkout_is_still_refused(wd):
    """[INV] (a) unchanged: no git evidence given, a receipt for another commit refuses naming the OFF arm's commit (P609 wording)."""
    path, sha = S.receipt(wd, "b" * 40)
    got = fz.suite_receipt_problems(receipt=str(path), receipt_sha256=sha, off_head="a" * 40, wd=wd, digest_for=lambda s: S.DIGEST)
    assert got and any("OFF" in p for p in got)


def test_exact_sha_receipt_is_accepted_even_when_the_checkout_has_no_such_commit(tmp_path, wd):
    """[NEW-ish] (a) never consults git: the exact-sha receipt is accepted with a `repo` that does not hold the commit."""
    repo = S.Repo(tmp_path)
    path, sha = S.receipt(wd, "c" * 40)
    got = fz.suite_receipt_problems(receipt=str(path), receipt_sha256=sha, off_head="c" * 40, wd=wd, digest_for=lambda s: S.DIGEST,
                                    repo=repo.root, arm=repo.arm, entry=S.ENTRY)
    assert got == []


# ------------------------------------------------------------------------------------------------ criterion 2: (b) accepts
@pytest.mark.parametrize("c_arm,h_arm", [("shipped", "x"), ("shipped", "v"), ("shipped", "n16"), ("n16", "x"), ("n16", "v")])
def test_b_accepts_a_receipt_when_only_the_arm_delta_tests_and_docs_differ(tmp_path, wd, c_arm, h_arm):
    """[NEW] C on main; the reference head = C + the entry's KV keys / `# PROVISIONAL M76 arm` note + a test file + a doc: accepted."""
    repo = S.Repo(tmp_path, c_arm=c_arm, h_arm=h_arm)
    assert S.problems(fz, repo, wd) == []


def test_b_accepts_when_c_is_main_itself_or_an_older_ancestor(tmp_path, wd):
    """[NEW] 'C is an ancestor of refs/heads/main or main itself': main's tip (the default Repo) and an older main commit."""
    repo = S.Repo(tmp_path)
    assert S.problems(fz, repo, wd) == []
    S.git(repo.root, "checkout", "-q", "main")
    repo.write("docs/later.md", "later\n")
    S.git(repo.root, "add", "-A")
    S.git(repo.root, "commit", "-q", "-m", "main moves on")
    assert S.problems(fz, repo, wd) == []


def test_b_the_arm_delta_alone_is_accepted_without_any_test_or_doc_change(tmp_path, wd):
    """[NEW] the delta lists only main_models.yaml (confined): accepted."""
    repo = S.Repo(tmp_path)
    S.git(repo.root, "checkout", "-q", "main")
    S.git(repo.root, "checkout", "-q", "-b", "armonly")
    repo.write("main_models.yaml", S.registry("v"))
    S.git(repo.root, "commit", "-qam", "arm only")
    repo.head = S.git(repo.root, "rev-parse", "HEAD")
    assert S.problems(fz, repo, wd) == []


# ------------------------------------------------------------------------------------------------ criterion 3: (b) refuses, naming the path
@pytest.mark.parametrize("path", [S.HARNESS, "benchmark/bench/p426_plan.py", "benchmark/run_tg1_probe.py", "scripts/stack_stop.sh"])
def test_b_refuses_a_harness_or_other_file_naming_it(tmp_path, wd, path):
    """[NEW] a differing harness / script file refuses and names the path."""
    repo = S.Repo(tmp_path, extra={path: "changed\n"})
    got = S.problems(fz, repo, wd)
    assert got and path in joined(got), got


def test_b_names_every_other_differing_path(tmp_path, wd):
    """[NEW] 'Anything else refuses, naming every other differing path': two harness files, both named; the allowed ones are not."""
    repo = S.Repo(tmp_path, extra={S.HARNESS: "x\n", "benchmark/bench/p426_plan.py": "y\n"})
    text = joined(S.problems(fz, repo, wd))
    assert S.HARNESS in text and "benchmark/bench/p426_plan.py" in text
    assert S.TEST_PATH not in text and S.DOC_PATH not in text


@pytest.mark.parametrize("name,mutate", [("another entry", S.other_entry_changed), ("a global", S.global_changed),
                                         ("the entry beyond its KV keys", S.entry_beyond_kv)])
def test_b_refuses_registry_changes_beyond_the_arm_delta(tmp_path, wd, name, mutate):
    """[NEW] registry delta beyond the entry's `kv_bits` / `tq4_attention` lines and the arm note refuses naming main_models.yaml."""
    repo = S.Repo(tmp_path, h_text=mutate(S.registry("v")))
    got = S.problems(fz, repo, wd)
    assert got and "main_models.yaml" in joined(got), (name, got)


def test_b_refuses_a_note_that_is_not_the_arm_note(tmp_path, wd):
    """[NEW] an added comment that is not `# PROVISIONAL M76 arm <arm>` is outside the arm delta."""
    text = S.registry("v").replace("    # PROVISIONAL M76 arm V\n", "    # PROVISIONAL M76 arm V\n    # something else\n", 1)
    assert text != S.registry("v")
    got = S.problems(fz, S.Repo(tmp_path, h_text=text), wd)
    assert got and "main_models.yaml" in joined(got)


def test_b_refuses_when_c_is_not_on_main(tmp_path, wd):
    """[NEW] a PASS receipt for a commit only on a side branch (not an ancestor of main) refuses, naming the commit or main."""
    repo = S.Repo(tmp_path, c_on_main=False)
    got = S.problems(fz, repo, wd)
    text = joined(got)
    assert got and (repo.c[:12] in text or "main" in text), got


def test_b_refuses_a_fail_receipt(tmp_path, wd):
    """[NEW] a FAIL receipt for C refuses, saying FAIL (the arm delta alone must not rescue it)."""
    got = S.problems(fz, S.Repo(tmp_path), wd, verdict="FAIL")
    assert got and "FAIL" in joined(got)


def test_b_refuses_another_gate_policy(tmp_path, wd):
    """[NEW] a receipt made under another policy digest refuses, naming the policy."""
    got = S.problems(fz, S.Repo(tmp_path), wd, digest="e" * 64)
    assert got and "policy" in joined(got)


def test_b_refuses_a_wrong_sha256(tmp_path, wd):
    """[NEW] receipt bytes that do not hash to the stated sha256 refuse, naming sha256."""
    got = S.problems(fz, S.Repo(tmp_path), wd, stated_sha="0" * 64)
    assert got and "sha256" in joined(got)


def test_b_refuses_another_repo_receipt(tmp_path, wd):
    """[NEW] a PASS receipt of another repo (`mlx-vlm`) for C is not the stack's."""
    assert S.problems(fz, S.Repo(tmp_path), wd, receipt_repo="mlx-vlm")


def test_b_refuses_a_receipt_for_an_unknown_commit(tmp_path, wd):
    """[NEW] a receipt for a commit the checkout does not hold refuses (never a traceback)."""
    got = S.problems(fz, S.Repo(tmp_path), wd, rec_sha="9" * 40)
    assert isinstance(got, list) and got


def test_b_without_a_checkout_cannot_prove_and_refuses(tmp_path, wd):
    """[INV on baseline, passes trivially] a receipt for another commit and no git evidence: refused (the proof is from git)."""
    repo = S.Repo(tmp_path)
    path, sha = S.receipt(wd, repo.c)
    assert fz.suite_receipt_problems(receipt=str(path), receipt_sha256=sha, off_head=repo.head, wd=wd, digest_for=lambda s: S.DIGEST)


# ------------------------------------------------------------------------------------------------ spec v1.1: README and result data
@pytest.mark.parametrize("path", ["README.md", "benchmark/results/m76/wave1.st4p2/some_row.jsonl",
                                  "benchmark/results/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed/m76-st4p2-x.jsonl"])
def test_b_accepts_readme_and_result_data(tmp_path, wd, path):
    """[NEW] v1.1: `README.md` and result data under `benchmark/results/` (not leg inputs) may differ."""
    assert S.problems(fz, S.Repo(tmp_path, extra={path: "d\n"}), wd) == []


@pytest.mark.parametrize("path", ["benchmark/results/m76/ids.json", "benchmark/results/p426/wave2/historical_walls.json"])
def test_b_refuses_a_differing_leg_input_file_naming_it(tmp_path, wd, path):
    """[NEW] v1.1: the files the legs read as inputs refuse, named, though they sit under benchmark/results/."""
    got = S.problems(fz, S.Repo(tmp_path, extra={path: "{}\n"}), wd)
    assert got and path in joined(got), got


def test_b_refuses_a_gitlink_difference(tmp_path, wd):
    """[NEW] a differing submodule pin (`src/mlx-vlm`) is harness code: refused, named."""
    repo = S.Repo(tmp_path)
    S.git(repo.root, "update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",src/mlx-vlm")
    S.git(repo.root, "commit", "-qm", "pin")
    repo.head = S.git(repo.root, "rev-parse", "HEAD")
    got = S.problems(fz, repo, wd)
    assert got and "src/mlx-vlm" in joined(got)


# ------------------------------------------------------------------------------------------------ the v8 command records (b)
# The part-1 tg2 (x, v) v8 chain of s32_part2's `Box` (real tmp git: main M = the shipped X entry, base B = N16, siblings X and V on B,
# the arm worktrees real `git worktree`s). The reference arm is X; the real case: C = `main` (M), whose registry differs from X's only
# in the `# PROVISIONAL M76 arm X` note. Box.checks is replaced by the real `suite_receipt_problems` call with the reference worktree
# (the candidate's `default_checks` does the same: repo = the reference worktree, arm = the reference arm).
from bench.tests.s32_part2.test_a8_v8_candidate import Box, sequencer  # noqa: E402


class RuleBBox(Box):
    def __init__(self, tmp_path, monkeypatch, *, receipt_sha=None, verdict="PASS"):
        super().__init__(tmp_path, monkeypatch)
        sha = receipt_sha or self.world.w.m
        self.receipt.write_text(json.dumps(dict(repo="stack", sha=sha, verdict=verdict, policy_digest=S.DIGEST)))

    def checks(self, kind, **inp):
        return [f"stack suite receipt: {p}" for p in fz.suite_receipt_problems(
            receipt=inp["suite_receipt"], receipt_sha256=inp["suite_receipt_sha256"], off_head=inp["off_head"], wd=inp["wd"],
            digest_for=lambda sha: S.DIGEST, repo=self.roots["x"], arm="x")]


def test_v8_accepts_c_equal_main_and_records_c_the_head_and_the_classified_paths(tmp_path, monkeypatch):
    """[NEW] the real case: a PASS receipt for `main` (M); the reference arm X differs from it by the arm note only: the v8 is written
    and the record holds C, X's head and the differing path `main_models.yaml` (values searched anywhere in the record)."""
    b = RuleBBox(tmp_path, monkeypatch)
    rc, _o, err = b.chain()
    assert rc == 0, err
    text = b.v8.read_text()
    assert b.world.w.m in text and b.heads["x"] in text and "main_models.yaml" in text


def test_v8_exact_sha_receipt_record_names_no_receipt_commit(tmp_path, monkeypatch):
    """[INV] (a) through the v8: a receipt for the reference head itself is accepted; the record names no other commit (C = main)."""
    b = RuleBBox(tmp_path, monkeypatch, receipt_sha=None)
    b.receipt.write_text(json.dumps(dict(repo="stack", sha=b.heads["x"], verdict="PASS", policy_digest=S.DIGEST)))
    assert b.chain()[0] == 0
    assert b.world.w.m not in b.v8.read_text()


def _main_with(box, rel, text):
    """A commit on `main` = M + one file (so main's tip carries a harness difference from X)."""
    repo = box.world.w.repo
    S.git(repo, "checkout", "-q", "--detach", box.world.w.m)
    S.P2.git(repo, "checkout", "-q", "--detach", box.world.w.m)
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    S.git(repo, "add", rel)
    S.git(repo, "commit", "-q", "-m", "harness change")
    new = S.git(repo, "rev-parse", "HEAD")
    S.git(repo, "update-ref", "refs/heads/main", new)
    return new


def test_v8_refuses_a_harness_difference_naming_it_and_writes_nothing(tmp_path, monkeypatch):
    """[NEW] a receipt for a main commit that carries `p426_leg.py` (absent from the reference arm): rc 2, the path in the refusal, no
    record."""
    b = RuleBBox(tmp_path, monkeypatch)
    c = _main_with(b, S.HARNESS, "# leg\n")
    b.receipt.write_text(json.dumps(dict(repo="stack", sha=c, verdict="PASS", policy_digest=S.DIGEST)))
    rc, _o, err = b.chain()
    assert rc == 2 and S.HARNESS in err and not b.v8.exists(), err


def test_consumers_re_derive_the_recorded_binding(tmp_path, monkeypatch):
    """[NEW] (constraint 3) the sequencer's v8 load accepts the rule-(b) v8 it was handed; `recorded_suite_receipt_problems` (candidate
    seam) accepts the record and refuses a tampered path list, another head and a missing repository; a v8 without a binding gives none."""
    b = RuleBBox(tmp_path, monkeypatch)
    assert b.chain()[0] == 0
    sequencer(b).load_records()
    v8 = json.loads(b.v8.read_text())
    key = fz.SUITE_RECEIPT_BINDING
    assert v8[key]["receipt_commit"] == b.world.w.m and v8[key]["reference_head"] == b.heads["x"]
    repo = b.roots["x"]
    assert fz.recorded_suite_receipt_problems(v8, repo=repo, arm="x") == []
    tampered = json.loads(json.dumps(v8))
    tampered[key]["paths"]["tests"] = ["benchmark/bench/tests/never_there.py"]
    assert fz.recorded_suite_receipt_problems(tampered, repo=repo, arm="x")
    assert fz.recorded_suite_receipt_problems(dict(v8, x_commit=b.heads["v"]), repo=repo, arm="x")
    assert fz.recorded_suite_receipt_problems(v8, repo=None, arm="x")
    assert fz.recorded_suite_receipt_problems({k: v for k, v in v8.items() if k != key}, repo=None, arm="x") == []
