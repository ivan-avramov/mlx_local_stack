"""S30-P10 acceptance 1 and the spec's two interfaces: the REAL run files of the stopped 2026-11-26 run, through the harvest's gates.

The real files are the designer's read-only reference copies (`.s30d-material/reference/`, untracked: they hold the run's records);
set `S30D_REFERENCE_DIR` to point elsewhere. Without them every test here SKIPS (reported as skipped, never as passed).
The `main` checkout's HEAD holds the REAL `benchmark/bench/tg2_testable.py` of this tree (no fixture source).

Classes: [FIX] reproduces the fixed failure; [INV] preserves an invariant; [NEW] new behaviour."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from bench.tests.s30d_frozen import s30d_support as S
from bench.tests.s30d_frozen.s30d_support import assert_refused

HERE = Path(__file__).resolve()
_SCRATCH_REF = HERE.parents[4] / ".s30d-material" / "reference"
_COMMITTED_REF = HERE.parents[4] / "benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/run"   # S31: the same run files, committed
REF = Path(os.environ.get("S30D_REFERENCE_DIR") or (_SCRATCH_REF if (_SCRATCH_REF / "positives.json").is_file() else _COMMITTED_REF))
REAL_SOURCE = HERE.parents[2] / "tg2_testable.py"                          # benchmark/bench/tg2_testable.py of this tree
NAMES = ["positives.json", "amendment.json", "host_env.json", "recheck-s1.json", "sequence.json", "v8_base.json"]

pytestmark = pytest.mark.skipif(not (REF / "positives.json").is_file(), reason=f"the real run files are not at {REF.name}/ (set S30D_REFERENCE_DIR)")


@pytest.fixture
def repo(tmp_path):
    src = REAL_SOURCE.read_text()
    assert S.VEC in src and S.MARKER in next(l for l in src.splitlines() if S.VEC in l), "the real source no longer carries the marked vector"
    return S.make_repo(tmp_path, src)


def real(name):
    return (REF / name).read_bytes()


def test_1_the_real_positives_record_carries_the_vector_and_the_control():
    """[INV] fixture sanity: the recorded facts the spec names are in the real record (and the control has no match)."""
    from bench import piicheck
    text = real("positives.json").decode()
    assert S.VEC in text and S.CTRL in text
    assert [v.match for v in piicheck.violations(text)] == [S.STRAY]           # exactly the one refused match today


@pytest.mark.parametrize("site", S.SITES, ids=S.SITE_IDS)
def test_1_the_real_positives_record_passes_every_main_bound_scan(tmp_path, repo, site):
    """[FIX] the stopped S29-identity run: publication of `positives.json` refused `PII: mDNS hostname`. Baseline: refuses."""
    payload = real("positives.json")
    r = site.run(tmp_path, repo, payload, "t1", name="positives.json")      # (`name` is ignored where the site names the file itself)
    assert r.ok, r.text
    assert r.added


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("site", S.SITES, ids=S.SITE_IDS)
def test_1_every_real_run_file_has_no_pii_problem_at_every_scan_site(tmp_path, repo, site, name):
    """[FIX]/[INV] the other run files of that run: no `PII` entry from any `main`-bound scan (other refusals — e.g. a self-hash the
    dossier site applies — are not this test's business and are reported by their own text)."""
    r = site.run(tmp_path, repo, real(name), "t1", name=name)
    assert "PII" not in r.text, r.text


def test_1_all_real_run_files_publish_together(tmp_path, repo):
    """[FIX] `publish_run_files` of the whole run directory in one call (as the sequencer does)."""
    from bench import p426_harvest as H
    paths = [REF / n for n in NAMES]
    out = H.publish_run_files(paths, main_root=repo.path, scrub=S.scrub_for(tmp_path, repo), namespace="wave2.real")
    assert sorted(p["source"] for p in out["published"]) == sorted(f"record:{n}" for n in NAMES)


def test_1_the_spec_failure_path_an_added_unmarked_name_refuses_the_class(tmp_path, repo):
    """[NEW] spec interface, failure path: the same record plus an unmarked `ls <name>` (`OTHER`, the spec's laptop name; not a marked vector) refuses `PII: mDNS hostname`
    — once (the vector's own match is exempt)."""
    from bench import p426_hooks as ph
    doc = json.loads(real("positives.json"))
    doc["testable"]["lookup"]["local"][S.OTHER] = "allow"
    payload = S.jdump(ph.seal(doc))
    r = S.SITE["publish_run_files"].run(tmp_path, repo, payload, "t1", name="positives.json")
    assert_refused(r, mdns=1)
    assert "positives.json: PII: mDNS hostname" in r.text
    assert S.mdns("my-laptop") not in r.text                                  # the refusal never prints the match (it is published)


def test_1_the_real_record_is_written_as_the_fixture_serialiser_writes_it(tmp_path):
    """[INV] fixture fidelity: `jdump` reproduces the real record byte for byte, so the failure-path record has the real shape."""
    doc = json.loads(real("positives.json"))
    assert S.jdump(doc) == real("positives.json")
