"""THE ONE PLACE where these tests bind to the candidate (spec `docs/specs/s35-shrink-off-carry-over.md` v1.2).

The spec fixes: the S34 subcommands `run` / `compare` / `smoke` and their flags; a `freeze-capacity --out` subcommand; the runner
`benchmark/results/m76/shrink-off-s35/run_shrink_off_s35.sh <old-wt> <new-wt>`; the exit codes (`run` 2 on a refused check, `compare`
0 / 2 / 3, runner 10 = proof refused, 14 = a `run` refused); `capacity.json`; the S34 `requests.json` pin. It leaves free the module
that holds the new code, the spelling of the capacity-run subcommand and of every flag beyond S34's, the runner's capacity exit
code, and every record field name beyond those it quotes. Everything free is a constant or a small function below; the tests call
nothing else. To point the suite at the candidate, edit this file (or set the env vars named here) and nothing else.

Bindings (default -> how to change):
  MODULE            `bench.s35_shrink_off`           env S35_MODULE (e.g. `bench.s34_carry_over` when the candidate extends S34's)
  CMD_*             run / compare / smoke / freeze-capacity / capacity   (edit CMD)
  FLAGS             S34's run flags; capacity = run's flags minus --phase (edit `capacity_args`); freeze-capacity takes
                    `--out`, `--corpus-root`, `--corpus-commit` (S34 `freeze`'s spelling; edit `freeze_capacity_args`)
  CAPACITY_FAIL_INSTRUMENT_RC   the capacity subcommand's nonzero rc on an `inconclusive` record (only the runner stub uses it)
  record shape      S34's arm file: `phases[<ph>]` with `entry` / `exit` -> `runtime_slice`, `rows`, `restore_floor_mib`
  capacity record   found through the schema-free readers below (`reported_high_water`, `status_of`)
The tokenizer seam is the fake `transformers` module in `driver.py` (AutoTokenizer / AutoProcessor `from_pretrained`).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from bench.tests.s34_carry_over import support as S34

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[2]                 # .../benchmark
REPO = BENCH.parent
MODULE = os.environ.get("S35_MODULE", "bench.s34_carry_over")      # candidate-1: the S34 instrument, profile below
PROFILE = ["--profile", "shrink-off-s35"]
MODULE_FILE = BENCH / (MODULE.replace(".", "/") + ".py")
DRIVER = HERE / "driver.py"
RECORD_DIR = BENCH / "results" / "m76" / "shrink-off-s35"
RUNNER = RECORD_DIR / "run_shrink_off_s35.sh"
S34_DIR = BENCH / "results" / "m76" / "carry-over-s34"
S34_REQUESTS = S34_DIR / "requests.json"
S34_RECORDS = (S34_DIR / "old.json", S34_DIR / "new.json")
BASELINE_SHA = "e073089ac"              # the commit this suite was written against (the S34 files must equal it)
MODEL = S34.MODEL

CMD = {"run": "run", "compare": "compare", "smoke": "smoke", "freeze_capacity": "freeze-capacity", "capacity": "capacity",
       "prove": "prove-arms"}
CAPACITY_FAIL_INSTRUMENT_RC = 4
S34_RUNNER_CODES = {0, 1, 2, 3, 10, 11, 12, 13, 14, 15, 16, 17}
CAP_LABEL = "process high-water incl. model load"
NA_RE = re.compile(r"(?i)not[ _-]?applicable|\bn/a\b")
V_SHRINK_LINES_PER_GROUP = 16           # S34's record for V: 16 per-layer lines per retire group (old.json / new.json)


# ----------------------------------------------------------------------------------------------------- running the CLI
_ROOTS: set = set()      # the roots (fake-box HOMEs) the arms ran under: where `compare` finds the worktrees to prove
_SEQ = [0]
REQ_SHA = hashlib.sha256(S34_REQUESTS.read_bytes()).hexdigest() if S34_REQUESTS.exists() else ""


class Result:
    def __init__(self, cp):
        self.rc, self.stdout, self.stderr = cp.returncode, cp.stdout, cp.stderr
        self.out = cp.stdout + "\n" + cp.stderr


def cli(args, world=None, *, timeout=900, extra_env=None, sleep_log=None, tok_log=None, check_clean=True) -> Result:
    """The candidate's CLI in a hermetic child (S34's bootstrap): sockets to :8000 / :8091 go to the world's fakes."""
    if not MODULE_FILE.exists():     # the feature is absent: a failing result (never an ERROR in a fixture)
        return Result(subprocess.CompletedProcess(args, 99, "", f"{MODULE_FILE.relative_to(REPO)} does not exist "
                                                              f"(the candidate module; env S35_MODULE)"))
    root = world.root if world else Path(tempfile.gettempdir())
    if world:
        _ROOTS.add(Path(world.root))
    env = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "PYTHONPATH": str(BENCH), "HOME": str(root), "TMPDIR": str(root),
           "S34_FAKE_ROUTER_PORT": str(world.router_port if world else 0),
           "S34_FAKE_WORKER_PORT": str(world.worker_port if world else 0),
           "S34_FACTS": str(world.facts_path) if world else "", "PYTHONDONTWRITEBYTECODE": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "S34_BENCH": str(BENCH),
           "S35_MODULE": MODULE, **(extra_env or {})}
    if sleep_log:
        env["S35_SLEEP_LOG"] = str(sleep_log)
    if tok_log:
        env["S35_TOK_LOG"] = str(tok_log)
    cp = subprocess.run([sys.executable, str(DRIVER), *map(str, args)], cwd=BENCH, env=env, capture_output=True, text=True,
                        timeout=timeout)
    r = Result(cp)
    if check_clean:
        assert "HERMETIC-GUARD" not in r.out, f"the instrument tried a non-fake connection:\n{r.out[-1500:]}"
        assert "No module named" not in r.out, r.out[-800:]
        assert "Traceback" not in r.out, f"the instrument crashed:\n{r.out[-1800:]}"
    return r


# ----------------------------------------------------------------------------------------------------- argument builders
def run_args(world, requests, out, phase, *, extra=(), layer_lines=True):
    return [CMD["run"], "--requests", requests, "--arm-worktree", world.worktree, "--registry", world.registry,
            "--phase", phase, "--out", out, "--private-dir", world.private_dir, "--worker-log", world.log_path, *PROFILE,
            "--requests-sha256", REQ_SHA, *(["--layer-lines-from", S34_RECORDS[1]] if layer_lines else []), *extra]


def _home_path(portable_path, root):
    return Path(str(portable_path).replace("$HOME", str(root), 1))


def make_proof(old_rec, new_rec):
    """`prove-arms` over the fake box's own OLD / NEW worktrees (the root the records were run under): the proof the runner
    would have written. Always the canonical pair (root/old, root/new), so a reversed or self comparison is refused by
    `compare` itself (heads / registries mismatch), never for want of a proof."""
    rels = [str(r["arm_worktree"]).replace("$HOME/", "", 1) for r in (old_rec, new_rec)]
    for root in sorted(_ROOTS, key=str):
        if (root / "old").is_dir() and (root / "new").is_dir() and any(
                rel in ("old", "new") and (root / rel).is_dir() and S34.git(["rev-parse", "HEAD"], root / rel) == rec["pins"]["head"]
                for rel, rec in zip(rels, (old_rec, new_rec))):
            _SEQ[0] += 1
            out = root / "proofs" / f"proof-{_SEQ[0]}.json"
            main = S34.git(["rev-parse", "main"], root / "R") if (root / "R").is_dir() else S34.git(["rev-parse", "HEAD"], root / "old")
            r = cli([CMD["prove"], "--old-worktree", root / "old", "--new-worktree", root / "new", "--out", out, "--main-sha", main])
            assert r.rc == 0, f"the adapter could not build the proof of {root}:\n{r.out[-800:]}"
            return out
    raise AssertionError("no fake-box root with old/new worktrees for these records")


def compare_args(old, new, requests, proof):
    return [CMD["compare"], old, new, "--requests", requests, *PROFILE, "--requests-sha256", REQ_SHA, "--proof", proof]


def capacity_args(world, capacity_json, out, *, extra=()):
    return [CMD["capacity"], "--capacity", capacity_json, "--arm-worktree", world.worktree, "--registry", world.registry,
            "--out", out, "--worker-log", world.log_path, *extra]


def tokenizer_factory(name):
    """`--tokenizer-factory` seam of the candidate: the fake tokenizer; each request is logged to $S35_TOK_LOG."""
    from bench.tests.s35_shrink_off.faketok import FakeTokenizer
    if os.environ.get("S35_TOK_LOG"):
        with open(os.environ["S35_TOK_LOG"], "a") as f:
            f.write(json.dumps({"name": str(name), "args": [], "kwargs": {}}) + "\n")
    return FakeTokenizer(str(name))


_DERIVED: dict = {}


def derived_requests(corpus_root, corpus_commit):
    """The candidate takes the corpus commit + sha from a requests.json (S34's, on the real box). The hermetic corpus has its own
    commit, so S34's `freeze` makes an S34-style requests file for it. None when that refuses (unknown commit)."""
    key = (str(corpus_root), str(corpus_commit))
    if key not in _DERIVED:
        d = Path(tempfile.mkdtemp(prefix="s35-derived-"))
        pf = d / "prompts.json"
        pf.write_text(json.dumps(S34.PROMPTS))
        out = d / "requests.json"
        r = S34.cli(["freeze", "--prompts-file", pf, "--corpus-root", corpus_root, "--corpus-commit", corpus_commit, "--out", out])
        _DERIVED[key] = out if r.rc == 0 else None
    return _DERIVED[key]


def requests_with_absent_commit(corpus_root, corpus_commit, absent="0" * 40):
    """A valid S34-style requests.json whose recorded corpus commit does not exist in the corpus root."""
    good = derived_requests(corpus_root, corpus_commit)
    assert good is not None, "the fixture's own requests.json could not be derived"
    doc = json.loads(Path(good).read_text())
    doc["corpus"]["commit"] = absent
    d = Path(tempfile.mkdtemp(prefix="s35-absent-"))
    out = d / "requests.json"
    out.write_text(json.dumps(doc, indent=1) + "\n")
    return out


def freeze_capacity_args(out, corpus_root, corpus_commit, extra=(), requests=None):
    req = requests or derived_requests(corpus_root, corpus_commit) or "/nonexistent/requests.json"
    return [CMD["freeze_capacity"], "--requests", req, "--out", out, "--corpus-root", corpus_root,
            "--tokenizer-factory", "bench.tests.s35_shrink_off.adapter:tokenizer_factory", "--window-chars", "1100000", *extra]


def freeze_capacity_at_args(out, corpus_root, corpus_commit, target_tokens):
    """The harness-only way to freeze an off-registry workload (a smaller / larger per-prompt target): rebind HERE if the
    production freeze stops accepting `--target-tokens`."""
    return freeze_capacity_args(out, corpus_root, corpus_commit, extra=("--target-tokens", str(target_tokens)))


def run_phase(world, requests, out, phase, *, extra=(), layer_lines=True, **kw) -> Result:
    world.set_phase(phase)
    return cli(run_args(world, requests, out, phase, extra=extra, layer_lines=layer_lines), world, **kw)


def run_arm(world, requests, out) -> list:
    res = []
    for ph in ("max1", "max2"):
        res.append(run_phase(world, requests, out, ph))
        if res[-1].rc != 0:
            break
    return res


def compare(old, new, requests=S34_REQUESTS, **kw) -> Result:
    proof = make_proof(load(old), load(new))
    return cli(compare_args(old, new, requests, proof), **kw)


# ----------------------------------------------------------------------------------------------------- record readers
def load(path):
    return json.loads(Path(path).read_text())


def phase_of(rec, ph):
    return rec["phases"][ph]


def slice_of(rec, ph, which="entry"):
    return phase_of(rec, ph)[which]["runtime_slice"]


def rows_of(rec, ph):
    return {r["id"]: r for r in phase_of(rec, ph)["rows"]}


def restore_floor_of(rec):
    return phase_of(rec, "max2").get("restore_floor_mib")


def walk(o):
    """Every (key, value) pair and every list element of a JSON document, depth first (schema-free scans)."""
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield None, v
            yield from walk(v)


def numbers_in(o):
    return [v for _, v in walk(o) if isinstance(v, (int, float)) and not isinstance(v, bool)]


def strings_in(o):
    return [v for _, v in walk(o) if isinstance(v, str)] + [k for k, _ in walk(o) if isinstance(k, str)]


def has_number(o, x, tol=1e-9) -> bool:
    return any(abs(v - x) <= tol for v in numbers_in(o))


def status_of(rec) -> str | None:
    """The attempt's status word, schema-free: the first string value under a key named `status` / `verdict` / `result`."""
    for k, v in walk(rec):
        if k in ("status", "verdict", "result", "outcome") and isinstance(v, str):
            return v
    return None


def is_inconclusive(rec) -> bool:
    return any(isinstance(v, str) and "inconclusive" in v.lower() for k, v in walk(rec) if k in ("status", "verdict", "result", "outcome"))


def reason_of(rec) -> str:
    return " ".join(str(v) for k, v in walk(rec) if k in ("reason", "reasons", "error", "problems", "why") and v)


def reported_high_water(rec):
    """The reported high-water number, schema-free: (1) a dict that holds the spec's label as a string value and a numeric sibling;
    (2) else a key whose name reads `high_water` / `highwater` / `high-water` with a numeric value. None when absent.
    Bound to the candidate's schema: its top-level `high_water_gb` is authoritative (None on an inconclusive attempt)."""
    if isinstance(rec, dict) and "high_water_gb" in rec:
        v = rec["high_water_gb"]
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    for k, v in walk(rec):
        if isinstance(k, str) and re.search(r"(?i)high[_ -]?water", k) and isinstance(v, (int, float)) and not isinstance(v, bool):
            return v

    def dicts(o):
        if isinstance(o, dict):
            yield o
            for v in o.values():
                yield from dicts(v)
        elif isinstance(o, list):
            for v in o:
                yield from dicts(v)
    for d in dicts(rec):
        if any(isinstance(v, str) and "high-water" in v.lower() for v in d.values()):
            nums = [v for v in d.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if nums:
                return nums[0]
    return None


def high_water_keys_with_numbers(rec) -> list:
    return [(k, v) for k, v in walk(rec) if isinstance(k, str) and re.search(r"(?i)high[_ -]?water", k)
            and isinstance(v, (int, float)) and not isinstance(v, bool)]


def sha256_file(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
