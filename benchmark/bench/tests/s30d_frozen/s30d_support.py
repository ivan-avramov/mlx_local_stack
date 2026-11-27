"""S30-P10 frozen-test support (spec v1.1: a harness test vector already published in a reviewed, marked source line does not refuse a
`main`-bound record; everything else refuses as before).

Hermetic: every tree is under `tmp_path`, every credential is a fake; no docker, no model server, no network.

PII-shaped test data is BUILT by concatenation (`mdns("name")`, `HOME_PATH`, ...) so this file itself never carries a pattern the
commit hook would flag; nothing here is a real name, host, path or token.

What it provides
  * `Repo`        a temp git repository (hermetic git env) used as the harvest's `main` checkout; its HEAD tree is the recorded fact.
  * `vectors_source(...)`   the text of a closed-list source file (`LOCAL_WORD_COMMANDS`-shaped) with marked / unmarked literals.
  * `SITES`       every `main`-bound scan site of `p426_harvest`, through its PUBLIC entry point, uniform signature
                  `site.run(tmp, repo, payload, tag, name=None) -> Result`.
  * `Result`      ok / the refusal text (HarvestError message + problems) / the files the call added under the repo.

ASSUMPTIONS (spec silent, mechanism free): the harvest's `main` checkout is the `main_root` argument (never the cwd, never the
`Scrub.repo`); a refusal is a `HarvestError` whose text carries `PII` + the class name (`mDNS hostname`) once per refused match, never
the matched text; nothing is published on a refusal."""
from __future__ import annotations

import dataclasses
import json
import lzma
import os
import subprocess
from pathlib import Path

from bench import p426_harvest as H
from bench import p426_hooks as ph
from bench.tests import test_b2_s9_harvest as T9

LIST_PATH = "benchmark/bench/tg2_testable.py"           # the closed list's one member today
MARKER = "allow-pii-pattern"


# ------------------------------------------------------------------------------------------------ PII-shaped data, built not written
def mdns(name: str) -> str:
    return f"{name}.local"


VEC = "ls " + mdns("exercism")                          # the refused vector of the stopped run (mDNS class)
CTRL = "./gradlew test -D" + mdns("exercism") + "=true"  # the recorded no-match control (no word boundary before the name)
VEC2 = "cat " + mdns("worknotes")                       # a second harness vector
STRAY = mdns("exercism")                                # the bare name: the vector's own match text, NOT inside an occurrence
OTHER = "ls " + mdns("my-laptop")                       # not a marked vector (the spec's failure path)
HOME_PATH = "/" + "Users" + "/" + "jdoe123" + "/work"   # a real-shaped home path (class: absolute home path)
HOME_LINUX = "/" + "home" + "/" + "jdoe123" + "/work"
HOME_DASH = "-" + "Users" + "-" + "jdoe123" + "-" + "work"
HF = "hf" + "_" + "A" * 30                              # secret-shaped tokens (fakes)
SK = "sk" + "-" + "b" * 30
GHP = "ghp" + "_" + "C" * 30
AKIA = "AKIA" + "D" * 16
EMAIL = "op.erator" + "@" + "corp-mail.example"
OPERATOR = EMAIL


def vectors_source(marked=(VEC, CTRL), unmarked=(), *, comment=f"# {MARKER}", benign=("cat exercism.log",)) -> str:
    """A `LOCAL_WORD_COMMANDS`-shaped source: `benign` and `unmarked` literals on their own physical lines, all `marked` literals on
    ONE physical line that ends with the marker comment (as the real source does)."""
    lines = ["LOCAL_WORD_COMMANDS = ("]
    lines += [f"    {v!r}," for v in benign]
    lines += [f"    {v!r}," for v in unmarked]
    if marked:
        lines.append("    " + ", ".join(repr(v) for v in marked) + (f",  {comment}" if comment else ","))
    lines.append(")")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------ the main checkout
_ENV_BASE = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class Repo:
    """A temp git repository standing in for the harvest's `main` checkout (hermetic git environment)."""

    def __init__(self, path, *, init=True):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        if init:
            self.git("init", "-q", "-b", "main")

    def git(self, *args, check=True):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.path.parent), **_ENV_BASE}
        return subprocess.run(["git", "-C", str(self.path), *args], env=env, check=check, capture_output=True, text=True)

    def write(self, rel, text):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return p

    def commit(self, msg="c", *paths):
        self.git("add", "-A" if not paths else "--", *(paths or ()))
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    def files(self):
        """Every file below the checkout except `.git` (the publication footprint)."""
        return {p.relative_to(self.path).as_posix() for p in self.path.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.path).parts}


def make_repo(tmp, source: str | bytes | None = None, *, name="main", path=LIST_PATH) -> Repo:
    """A repo whose HEAD holds the closed-list source `source` (default: the real shape with VEC and CTRL marked)."""
    r = Repo(Path(tmp) / name)
    r.write(path, vectors_source() if source is None else source)
    r.commit("sources")
    return r


# ------------------------------------------------------------------------------------------------ payloads, as the harvest writes them
def jdump(doc) -> bytes:
    """A JSON record as the sequencer / hooks write it: indent 1, sorted keys, ensure_ascii as `json.dumps` defaults (escapes included)."""
    return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")


def doc_with(*keys, extra=None):
    """A recorded-positives-shaped record whose `testable.lookup` `local` map sends each key to "allow" (the vectors are KEYS, as in the real record)."""
    d = {"corpus": "tg2", "lookup": {"all_denied": True, "local": {k: "allow" for k in keys}}}
    if extra:
        d.update(extra)
    return d


# ------------------------------------------------------------------------------------------------ the sites
def scrub_for(tmp, repo, emails=(), secrets=None):
    return dataclasses.replace(H.Scrub(workdir=Path(tmp) / "wd", repo=Path(repo.path), home=Path(tmp) / "home", user="b2opuser",
                                       hosts=("b2host",), emails=tuple(emails)), secrets=dict(secrets or {}))


@dataclasses.dataclass
class Result:
    ok: bool
    text: str = ""                                    # HarvestError message + every problem
    added: frozenset = frozenset()                    # files the call added below the main checkout
    out: object = None

    def count(self, needle: str) -> int:
        return self.text.count(needle)


def _call(repo, fn) -> Result:
    before = repo.files()
    try:
        out = fn()
    except H.HarvestError as exc:
        return Result(False, "; ".join(map(str, exc.problems)) or str(exc), frozenset(repo.files() - before))   # problems ARE the message
    return Result(True, "", frozenset(repo.files() - before), out)


@dataclasses.dataclass(frozen=True)
class Site:
    key: str
    runner: object
    json_only: bool = False                           # the payload must be a JSON object text (a self-hashed record)
    gate: bool = True                                 # the credential / operator / scrub-identity gate runs here (not at the wave 1 sites)
    line: str = ""                                    # the spec's scan site

    def run(self, tmp, repo, payload, tag, name=None, **kw) -> Result:
        payload = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        d = Path(tmp) / f"call-{tag}"
        d.mkdir(parents=True, exist_ok=True)
        return _call(repo, lambda: self.runner(d, repo, payload, tag, name, **kw))


def _run_files(d, repo, payload, tag, name, *, kv=False, emails=(), secrets=None):
    p = d / (name or "sequence.json")                 # `sequence.json` is the state file exempt from the self-hash
    p.write_bytes(payload)
    fn = H.publish_run_files_kv if kv else H.publish_run_files
    return fn([p], main_root=repo.path, scrub=scrub_for(d, repo, emails, secrets), namespace=f"wave2.{tag}")


def _run_files_kv(d, repo, payload, tag, name, **kw):
    return _run_files(d, repo, payload, tag, name, kv=True, **kw)


def _dossier(d, repo, payload, tag, name, *, emails=(), secrets=None):
    doc = json.loads(payload)
    p = d / (name or f"pilot__off-a1__on-a1.json")
    p.write_bytes(payload if ph.sealed_ok(doc) else jdump(ph.seal(doc)))
    return H.publish_dossier(p, main_root=repo.path, evidence_stage=d / "stage", scrub=scrub_for(d, repo, emails, secrets),
                             namespace=f"wave2.{tag}")


def _wave1_run_files(d, repo, payload, tag, name, *, emails=(), secrets=None):
    p = d / (name or f"frozen-{tag}.json")
    p.write_bytes(payload)
    return H.harvest_run_files([p], main_root=repo.path, scrub=scrub_for(d, repo, emails, secrets))


def _wave1_harvest(d, repo, payload, tag, name, *, emails=(), secrets=None):
    res, rec = d / "results", d / "receipts"
    res.mkdir(), rec.mkdir()
    plan = dict(kind="rows", entry="E", stem="s", results_dir=res)
    return H.harvest(f"leg-{tag}", plan, main_root=repo.path, receipts=rec, stdout=payload, log_slice=b"",
                     scrub=scrub_for(d, repo, emails, secrets))


def _wave2(d, repo, payload, tag, name, *, emails=(), secrets=None, evidence_payload=None):
    """One attempt whose MAIN-bound `s1/note.json` holds the payload (and, optionally, whose EVIDENCE-bound RUNLOG.md holds another)."""
    w = T9.World(d)
    T9.put(w.root / "s1" / (name or "note.json"), payload)
    if evidence_payload is not None:
        T9.put(w.root / "RUNLOG.md", evidence_payload)
    return H.harvest_wave2(w.root, main_root=repo.path, evidence_stage=w.stage, scrub=scrub_for(d, repo, emails, secrets),
                           secrets=dict(secrets or {}), worktree=None, workdir=w.wd, namespace=f"wave2.{tag}")


SITES = (
    Site("wave1_harvest", _wave1_harvest, gate=False, line="p426_harvest._publish (≈110) via harvest()"),
    Site("wave1_run_files", _wave1_run_files, gate=False, line="p426_harvest._publish (≈110) via harvest_run_files()"),
    Site("wave2_harvest", _wave2, line="harvest_wave2 main entries (≈1189)"),
    Site("publish_run_files", _run_files, line="_publish_records (≈1291) via publish_run_files"),
    Site("publish_run_files_kv", _run_files_kv, line="_publish_records (≈1291) via publish_run_files_kv"),
    Site("publish_dossier", _dossier, json_only=True, line="_publish_records (≈1291) via publish_dossier"),
)
SITE_IDS = [s.key for s in SITES]
TEXT_SITES = tuple(s for s in SITES if not s.json_only)
TEXT_SITE_IDS = [s.key for s in TEXT_SITES]
GATED_SITES = tuple(s for s in SITES if s.gate)
GATED_SITE_IDS = [s.key for s in GATED_SITES]
SITE = {s.key: s for s in SITES}


# ------------------------------------------------------------------------------------------------ shared assertions
def published_bytes(repo, r):
    out = []
    for rel in r.added:
        b = (repo.path / rel).read_bytes()
        out.append(lzma.decompress(b) if rel.endswith(".xz") else b)
    return out


def assert_published(site, repo, r, payload):
    assert r.ok, r.text
    assert r.added, "nothing was published"
    if not site.json_only:                                    # the dossier site re-seals; every other site publishes the bytes as they are
        assert payload in published_bytes(repo, r)


def assert_refused(r, *, mdns=None, contains=()):
    """A refusal publishes nothing and names `PII` (or a quarantine) — never the match; `mdns` = how many `mDNS hostname` entries."""
    assert not r.ok
    assert not r.added, f"a refused record published {sorted(r.added)}"
    assert "PII" in r.text or "quarantined" in r.text, r.text
    if mdns is not None:
        assert r.count("mDNS hostname") == mdns, r.text
    for c in contains:
        assert c in r.text, r.text
