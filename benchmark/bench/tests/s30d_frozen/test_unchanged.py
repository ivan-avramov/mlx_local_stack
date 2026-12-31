"""S30-P10 acceptance 7 and the unchanged gates (spec v1.1): evidence-bound scans, the commit hook, credential / operator / scrub gates
behave exactly as before, with the vector's source committed at HEAD (so an exemption leaking past `main`-bound scans would show).

Classes: [FIX] reproduces the fixed failure; [INV] preserves an invariant; [NEW] new behaviour.
Where a test passes on the baseline it is an invariant guard for the implementation.

ASSUMPTION: evidence-bound = files the harvest tools write for the `evidence` branch (`evidence_backfill`, the `evidence` destination of
`harvest_wave2`); "every existing harvest / `piicheck` test passes unchanged" is checked by running those suites, not here."""
from __future__ import annotations

import subprocess
import sys

import pytest

from bench import evidence_backfill as EB
from bench import p426_harvest as H
from bench import piicheck
from bench.tests.s30d_frozen import s30d_support as S
from bench.tests.s30d_frozen.s30d_support import VEC, assert_published, assert_refused

FAKE = "Zk3" + "x7Pq" * 9 + "W"                                      # a fake 40-char opaque credential value
GATED = pytest.mark.parametrize("site", S.GATED_SITES, ids=S.GATED_SITE_IDS)


@pytest.fixture
def repo(tmp_path):
    return S.make_repo(tmp_path)


# ------------------------------------------------------------------------------------------------ evidence-bound scans
def _backfill_dir(tmp_path, content):
    wd = tmp_path / "bf-wd"
    (wd / "logs").mkdir(parents=True)
    (wd / "logs" / "run.log").write_text(content)
    return wd


def test_7_the_evidence_backstop_still_refuses_the_vector(tmp_path, repo):
    """[INV] `evidence_backfill` (the PII-after-scrub backstop for non-`main` files) refuses the vector although it is exempt on `main`."""
    wd = _backfill_dir(tmp_path, f"ran: {VEC}\n")
    with pytest.raises(H.HarvestError) as exc:
        EB.stage(wd, ["logs"], tmp_path / "stage", S.scrub_for(tmp_path, repo))
    assert "mDNS hostname" in "; ".join(exc.value.problems) or "mDNS hostname" in str(exc.value)
    assert not (tmp_path / "stage").exists()


def test_7_the_evidence_backstop_files_list_refuses_the_vector_too(tmp_path, repo):
    """[INV] `stage_files` (the P450 listed-files form) likewise."""
    wd = _backfill_dir(tmp_path, f"ran: {VEC}\n")
    with pytest.raises(H.HarvestError):
        EB.stage_files(wd, ["logs/run.log"], tmp_path / "stage", S.scrub_for(tmp_path, repo))


def test_7_the_evidence_backstop_still_publishes_a_clean_file(tmp_path, repo):
    """[INV] the control: a file with no PII stages as before."""
    wd = _backfill_dir(tmp_path, "nothing to see\n")
    assert EB.stage(wd, ["logs"], tmp_path / "stage", S.scrub_for(tmp_path, repo))["files"]


def test_7_the_same_vector_publishes_on_main_but_not_through_the_evidence_backstop(tmp_path, repo):
    """[FIX] one checkout, one scrub: the `main`-bound site exempts the vector; the evidence-bound one does not."""
    payload = S.jdump(S.doc_with(VEC))
    assert_published(S.SITE["publish_run_files"], repo, S.SITE["publish_run_files"].run(tmp_path, repo, payload, "t1"), payload)
    wd = _backfill_dir(tmp_path, payload.decode())
    with pytest.raises(H.HarvestError):
        EB.stage(wd, ["logs"], tmp_path / "stage", S.scrub_for(tmp_path, repo))


def test_7_a_wave2_evidence_file_is_not_scanned_and_stays_so(tmp_path, repo):
    """[INV] the Wave 2 `evidence` destination has no PII scan: a leg's RUNLOG.md holding the vector AND an unmarked name harvests, as
    before (the evidence branch is gated by the credential scan and the scrub only)."""
    site = S.SITE["wave2_harvest"]
    r = site.run(tmp_path, repo, S.jdump({"ok": 1}), "t1", evidence_payload=f"{VEC}\n{S.OTHER}\n{S.HOME_PATH}\n")
    assert r.ok, r.text


# ------------------------------------------------------------------------------------------------ the commit hook
def hook(repo, *args):
    import os
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(repo.path.parent), **S._ENV_BASE}
    return subprocess.run([sys.executable, "-I", piicheck.__file__, *args], cwd=repo.path, env=env, capture_output=True, text=True)


def test_7_the_hook_still_flags_an_unmarked_vector_in_a_staged_diff(tmp_path, repo):
    """[INV] the hook reads the staged diff with its own line marker; the HEAD-committed exempt literal does not reach it.
    Amended for S30-P12 v2.2 (the test name is historical): the hook changes by exactly the exact-name rule, so the exact complete
    name alone on a staged line passes, while every non-exempt form of the vector, in the same shape (an unmarked line in `notes.txt`),
    is still refused as an mDNS finding: a prefixed name, a longer name, another `.local` host."""
    def staged(line):
        repo.write("notes.txt", f"{line}\n")
        repo.git("add", "notes.txt")
        return hook(repo)

    r = staged(f"run {VEC}")
    assert (r.returncode, r.stderr) == (0, ""), (r.returncode, r.stderr)
    for line in (f"run ls corp.{S.STRAY}", f"run ls my-{S.STRAY}", f"run {VEC}.example", f"run ls -{S.STRAY}", f"run {S.OTHER}"):
        r = staged(line)
        assert r.returncode == 1 and "mDNS hostname" in r.stderr, (line, r.returncode, r.stderr)


def test_7_the_hook_still_passes_a_marked_line(tmp_path, repo):
    """[INV]"""
    repo.write("notes.txt", f"run {VEC}  # {S.MARKER}\n")
    repo.git("add", "notes.txt")
    assert hook(repo).returncode == 0


def test_7_the_hook_flags_a_new_unmarked_literal_added_to_the_list_file(tmp_path, repo):
    """[INV] adding another vector to the closed-list source without the marker is still caught at commit time."""
    repo.write(S.LIST_PATH, S.vectors_source(marked=(S.CTRL, VEC), unmarked=(S.VEC2,)))
    repo.git("add", S.LIST_PATH)
    r = hook(repo)
    assert r.returncode == 1 and "mDNS hostname" in r.stderr, (r.returncode, r.stderr)


def test_7_piicheck_api_is_unchanged(tmp_path):
    """[INV] the module's own scanning functions. Whole-file API (`violations`) unchanged: the vector is an mDNS match, the line marker
    suppresses it. Amended for S30-P12 v2.2 (the test name is historical): the diff scan is line-based and, by the exact-name rule only,
    does NOT report the exact complete name, while it still reports every non-exempt form (a prefixed name, another `.local` host)."""
    found = piicheck.violations(VEC, path="x.json")
    assert [v.why for v in found] == ["mDNS hostname"] and found[0].match == S.STRAY
    assert piicheck.violations(f"{VEC}  # {S.MARKER}") == []
    assert piicheck.violations(S.CTRL) == []
    prefixed, other = f"ls corp.{S.STRAY}", S.OTHER
    diff = f"+++ b/f.txt\n@@ -0,0 +1,4 @@\n+{VEC}\n+{VEC}  # {S.MARKER}\n+{prefixed}\n+{other}\n"
    assert [(v.line, v.why, v.match) for v in piicheck.diff_violations(diff)] == [
        (3, "mDNS hostname", S.STRAY), (4, "mDNS hostname", S.mdns("my-laptop"))]
    assert piicheck.diff_violations(f"+++ b/f.txt\n@@ -0,0 +1 @@\n+{VEC}\n") == []


# ------------------------------------------------------------------------------------------------ gates that stay
@GATED
def test_7_an_exact_secret_next_to_the_vector_still_refuses(tmp_path, repo, site):
    """[INV] the exact in-memory credential values are scanned as before (and never shown)."""
    payload = S.jdump(S.doc_with(VEC, extra={"note": f"pasted {FAKE} here"}))
    r = site.run(tmp_path, repo, payload, "t1", secrets={"config:MY_API_KEY": FAKE})
    assert not r.ok and not r.added and FAKE not in r.text, r.text


@GATED
def test_7_a_secret_shaped_token_next_to_the_vector_still_refuses(tmp_path, repo, site):
    payload = S.jdump(S.doc_with(VEC, extra={"t": S.HF}))
    r = site.run(tmp_path, repo, payload, "t1")
    assert not r.ok and not r.added and S.HF not in r.text, r.text


@GATED
def test_7_the_operator_address_next_to_the_vector_still_refuses(tmp_path, repo, site):
    payload = S.jdump(S.doc_with(VEC, extra={"who": S.OPERATOR}))
    r = site.run(tmp_path, repo, payload, "t1", emails=(S.OPERATOR,))
    assert not r.ok and not r.added and S.OPERATOR not in r.text, r.text


@GATED
def test_7_a_foreign_address_next_to_the_vector_still_refuses(tmp_path, repo, site):
    payload = S.jdump(S.doc_with(VEC, extra={"who": "someone.else" + "@" + "elsewhere-corp.com"}))
    r = site.run(tmp_path, repo, payload, "t1")
    assert not r.ok and not r.added, r.text


@GATED
def test_7_the_scrub_identity_check_next_to_the_vector_still_refuses(tmp_path, repo, site):
    """[INV] a record the scrub would change (here: the scrub's user name) is not portable at creation, vector or not."""
    payload = S.jdump(S.doc_with(VEC, extra={"user": "b2opuser"}))
    r = site.run(tmp_path, repo, payload, "t1")
    assert not r.ok and not r.added, r.text


@pytest.mark.parametrize("site", [S.SITE["publish_run_files"], S.SITE["wave2_harvest"]], ids=["publish_run_files", "wave2_harvest"])
def test_7_a_refusal_for_another_reason_publishes_nothing_even_with_an_exempt_vector(tmp_path, repo, site):
    """[INV] nothing is half-published: the exempt vector plus a token -> no file."""
    r = site.run(tmp_path, repo, S.jdump(S.doc_with(VEC, extra={"t": S.GHP})), "t1")
    assert_refused(r)
