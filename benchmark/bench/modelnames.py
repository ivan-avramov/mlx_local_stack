"""Model-reference checker: every model mention must be a COMPLETE registry name (O24).

THE RULE, STATED MECHANICALLY. AGENTS.md: when referring to a model, use its full registry name, in
prose and in writing. The mechanical core is an ALLOWLIST, not a blocklist:

    a token that looks like a model reference must EXACTLY equal a name we actually have.

WHY NOT A BLOCKLIST OF SHORTHANDS. The first version of this module was exactly that — eight regexes
for the five models in the campaign at the time. It was measured against twelve real violations and
caught ONE. It missed `the Lightning model`, `the A3B`, `the 35B`, `the uniform-4bit arm`,
`the Opus-Distill`, `the 6bit variant`, `gemma-4`, and — worst — bare `Qwen3.6-27B`, which is
AMBIGUOUS across four registry variants (`-MLX-8bit`, `-OptiQ-4bit`, `-UD-MLX-6bit`,
`-Opus-Distill-OptiQ-4bit`) and is therefore precisely the collision the rule exists to prevent. A
blocklist also gives a NEW model zero protection until someone remembers to extend it, which makes it
worthless exactly when a new candidate is under test and confusion is most likely.

HOW THE ALLOWLIST IS DERIVED (so it generalises with no edits):
  * legal names  = `main_models.yaml` model names + the task model + every `benchmark/results/*` dir
                   (result dirs are authoritative for arms we measured but never served, e.g. the
                   `-suffix` / `-kv16` variants).
  * fragments    = every hyphen-segment and every proper prefix of a legal name, computed at runtime.
                   `Qwen3.6-27B` is a proper prefix -> under-specified. `Ornith`, `Nemotron`, `OptiQ`,
                   `A3B` are segments -> shorthand. Add a model to the registry and its fragments are
                   covered on the next run.

WHAT THIS CANNOT DO, AND MUST NOT BE CLAIMED TO DO. It cannot catch a reference that shares no token
with any name: "the fast one", "the winner", "the runner-up", "the dense model", "the third
candidate". Deciding those denote a model is a semantic judgement, not a lexical one. So this hook
raises the floor; it does not implement the rule. AGENTS.md says so explicitly, and that wording
should stay.
"""
from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass
from pathlib import Path

# P437 / T3 §4: harvested Wave-1 evidence — `wave1/` (S) and `wave1.<build label>/` (e.g. `wave1.s2/`) — is data, not prose.
_P426_WAVE1 = re.compile(r"^benchmark/results/p426/wave1(\.[a-z][a-z0-9]{0,7})?/")
# P601: harvested Wave-2 records (B2 spec 11, the same P437 harvest) — attempt directories, run records, pair dossiers — in `wave2/` or a
# `wave2.<label>/` namespace (P600): data too. Prose and scripts beside them (`wave2/make_historical_walls.py`, READMEs) stay checked.
_P426_WAVE2 = re.compile(r"^benchmark/results/p426/wave2(\.[a-z0-9][a-z0-9.-]*)?/(tg1-p426-[a-z0-9-]+\.a\d+|run|pairs)/")
# S26-P16: the KV lever's Wave-2 harvest (M76 B3 / B4b-1) — `m76/wave2/` (tg1) and `m76/wave2.tg2/` — the same verbatim records.
_M76_WAVE2 = re.compile(r"^benchmark/results/m76/wave2(\.[a-z0-9][a-z0-9.-]*)?/(tg[12]-m76-[a-z0-9-]+\.a\d+|run|pairs)/")
# S28-P20 (C380): the harvested tg2 positives run records — `m76/tg2/positives-<date>[-<label>]/run/<language>/<file>.json[l]` — the
# same verbatim, sha-bound records, and the sealed record itself (`positives.json`); anything else there (prose, scripts) stays checked.
# S34-P18: the S34-P8 carry-over's frozen requests (verbatim source code) and its arm / comparison / smoke records (model output)
# are data. This rule adds no other exemption (the tree-wide result-row rules still apply; the README stays checked).
_M76_CARRY_OVER_S34 = re.compile(r"^benchmark/results/m76/carry-over-s34/(requests|old|new|smoke)\.json$|^benchmark/results/m76/carry-over-s34/compare\.txt$"
                                 r"|^benchmark/results/m76/shrink-off-s35/(capacity|old|new|proof|capacity-result|smoke)\.json$"   # S35-P14: the S35-P2 record, same data
                                 r"|^benchmark/results/m76/shrink-off-s35/compare\.txt$")
# L39: the M87 stage 1 served records — the I2 schedule and I3 capacity roster quote mlx-vlm source verbatim (the corpus),
# the I3 records hold model output, the fixture is one I3 row verbatim. Exactly these files; prose beside them stays checked.
_M87_S1_SERVED = re.compile(r"^benchmark/results/m87/s1/s40/(i2-schedule|i3-capacity|i3b-new2)\.json$"
                            r"|^benchmark/results/m87/s1/preview-s41/i3p-new2\.json$"
                            r"|^benchmark/results/m87/s1/s41/(i2-schedule|i3-capacity|i3-new1|i3-new2|i2-old|i2-new1|i2-new2|i2-new4)\.json$"  # L48
                            r"|^benchmark/bench/tests/fixtures/m87_s1_s40_capacity_two_B_t1\.json$"
                            r"|^benchmark/results/r1/identity/s4[234]/fixtures\.json$")  # L59 (s42), L66 (s43), L72 (s44): the R1 identity fixtures (corpus + source verbatim)
_M76_TG2_POSITIVES = re.compile(r"^benchmark/results/m76/tg2/positives-\d{8}(-[a-z0-9][a-z0-9.-]*)?/(positives\.json|run/[a-z0-9_+-]+/[^/]+\.jsonl?)$")
# S26-P16b: a frozen panel packet (the verbatim answers a judge sees) and a judge verdict are data; README_JUDGE.md / FROZEN.json stay checked.
# S26-P16c: a panel member's generated, sha-bound FROZEN.json (it embeds each item's task prompt verbatim) is data too.
# S32-P5 constraint 13: the same shapes under every run identity's panel namespace (`m76/panel/`, `m76/panel.st4/`,
# `m76/panel.st4p2/`), read on first use from `m76_panel_ns.json` beside this file, the one table the identity descriptor
# (`p426_plan.PANEL_NS`) also reads (no repo import: the hook runs as `python -I modelnames.py`).
@functools.lru_cache(maxsize=None)
def _m76_panel_alt() -> str:
    table = json.loads(Path(__file__).with_name("m76_panel_ns.json").read_text(encoding="utf-8"))
    return "|".join(re.escape(p) for p in sorted({f"benchmark/results/m76/{ns}" for ns in table.values()}))


# S35-P9: the A/A panel (S34-P5, `m76/panel.aa/`), exactly its six pre-registered member ids (`m76_aa_panel._MEMBERS`).
M76_AA_MEMBER_RE = r"benchmark/results/m76/panel\.aa/(?:AA-A7-[xv]-s(?:1s2|2s3)|AA-A8-[xv]-s1s2)"


@functools.lru_cache(maxsize=None)
def _panel_res() -> tuple[re.Pattern, re.Pattern]:
    alt = _m76_panel_alt()
    member = rf"(?:(?:{alt})/A[0-9](?:-s[0-9])?|{M76_AA_MEMBER_RE})"
    frozen = re.compile(rf"^{member}/(?:FROZEN\.json|manifest\.jsonl)$")   # P613: p426's stays checked
    # S35-P9 (Sol P2): ASCII digits only (`\d` matches every Unicode decimal digit), as piicheck's matcher
    packet = re.compile(rf"^(?:benchmark/results/p426/panel|{member})/[A-Za-z0-9:._-]+/batch[0-9]{{2,}}/p[0-9]{{4,}}\.(?:md|verdict\.json|failed\.txt)$")
    return frozen, packet
# P650 / C293: a panel member's or helper's raw report under `docs/reviews/<item>/` is verbatim model output — data. The designer's
# files beside it (dispositions, notes) stay checked.
_REVIEW_OUTPUT = re.compile(
    r"^docs/reviews/[a-z0-9][a-z0-9.-]*/(?:(?:change-round\d+|opinion|verify|panel)-[a-z0-9.-]+|[a-z0-9-]+-report)\.md$")
# P518 / C246: the sha256-pinned verbatim copy of a committed registry + seeding test (T3's OFF fixture) — data, not prose.
_PINNED_OFF_FIXTURE = "benchmark/bench/tests/fixtures/p426_off/"
# M76 B3 (C341, as C246): the sha256-pinned verbatim copies of the four M76 arms' committed registries — data, not prose.
_M76_B3_REGISTRY_FIXTURE = re.compile(r"^benchmark/bench/tests/fixtures/m76_b3_fe/(n16|x|v|xo)_main_models\.yaml$")
# M76 B4b-2 (S28): the sha256-pinned verbatim copies of real tg2 pilot invocation manifests (the test-writer's fixture) — data.
_M76_B4B2_PILOT_FIXTURE = re.compile(r"^benchmark/bench/tests/fixtures/m76_b4b2_fe/pilot_manifests/(n16|x)/[^/]+\.manifest\.json$")

# A line that DOCUMENTS the rule must be able to name the forms it bans, or the rule could never be
# written down. Verbose so it cannot be typed by accident; greppable so misuse is auditable:
#   git grep -n allow-shorthand
ALLOW_MARKER = "allow-shorthand"

# Files whose PURPOSE is to define or test these patterns necessarily contain them: this module and
# its test. Exempting them by path beats sprinkling ~60 inline markers, which would bury the code.
# Verified the hard way — the first commit of this module was blocked by the module itself, 62 times.
EXEMPT_PATHS = (
    "benchmark/bench/modelnames.py",
    "benchmark/bench/tests/test_model_name_check.py",
)

# GENERATED configs are not prose. Their content is emitted from main_models.yaml, and their
# human-facing `display_name` labels ("NVIDIA Nemotron 3.5 Lightning 30B-A3B (candidate)") come from
# the registry's `presentation` block on purpose — they are UI labels, not identifiers, and cannot be
# "fixed" here without making the UI unreadable. Flagging them would mean no generated config could
# ever be committed. Kept in step with configgen by
# test_model_name_check.py::test_generated_paths_cover_every_configgen_target.
GENERATED_PATHS = (
    "opencode_config/opencode.json",
    "aider_config/aider.model.settings.yml",
    "aider_config/aider.model.metadata.json",
    "aider_config/aider.conf.yml",
    "vscode_config/chatLanguageModels.json",
    "zed_config/settings.snippet.jsonc",
    "openwebui-init/models_config.json",
    "benchmark/aider_bench.model.settings.yml",
    "benchmark/opencode_bench.json",
    "benchmark/opencode_bench_v2.json",
    "benchmark/opencode_bench_v2_web.json",
    "benchmark/opencode_bench_v2_web_tg1.json",
    "benchmark/opencode_bench_v2_web_tg2.json",
)

# Version/size-only fragments. `1.0` is a segment of a model name, but a bare `1.0` in a diff is
# overwhelmingly a number — `"temperature": 1.0` was flagged as a model shorthand, which would fire
# on essentially every sampling change in the repo. Sizes are still caught in PROSE by the
# attribute-for-instance rule below ("the 35B model"), where there is a determiner to disambiguate.
_VERSIONISH = re.compile(r"^\d+(?:\.\d+)*[Bb]?$", re.IGNORECASE)

# Namespaces/orgs are legal to write but are not model names; kept out of the "did you mean" list.
_NAMESPACES = {"mlx-community", "caslca", "nvidia", "google", "Qwen"}

# Fragments too generic to be a model reference on their own. Kept SMALL and justified: each is a
# word that occurs in ordinary technical prose about quantisation, packaging or architecture.
# NOTE these are excluded from the *fragment* rule only — a proper PREFIX of a real name is still
# flagged, because `Qwen3.6-27B` is never ordinary prose.
_GENERIC = {
    "mlx", "it", "bit", "4bit", "6bit", "8bit", "3bit", "kv", "kv3", "kv4", "kv16", "ud", "qat",
    "instruct", "base", "chat", "text", "vision", "suffix", "uniform", "mixed", "nvidia", "google",
    "qwen", "community", "mlx-community", "a", "b", "1", "0", "lite", "turbo", "v1", "v2",
}
# Architecture/quant CATEGORY words that are shorthand when used as "the X" to mean a model. This is
# a generic linguistic rule (a category standing in for an instance), not a per-model list.
#   (a) a bare category word standing in for a model: "the MoE", "the distill"
#   (b) a category ATTRIBUTE plus an instance noun: "the 6bit variant", "the qat model",
#       "the hybrid MoE candidate". This is a generic linguistic shape — an attribute used to pick
#       out an instance — so it needs no per-model list and covers models not yet registered.
# "the MoE architecture" is deliberately NOT matched: that discusses a class, not an instance.
_ATTR = r"(?:MoE|dense|hybrid|qat|optiq|distill|uniform|\d+ ?-?bit|\d+(?:\.\d+)?B|quant(?:ised|ized)?)"
_NOUN = r"(?:model|variant|arm|candidate|checkpoint|build|one)"
# A CLASS noun after the attribute means the sentence discusses the category itself, which is
# legitimate: "the MoE architecture", "the 4-bit quantization". Only an INSTANCE reading violates.
_CLASS = (r"(?:architectures?|quantis|quantiz|formats?|layers?|experts?|paths?|kernels?|schemes?|"
          r"routing|designs?|families|family|protocols?|encodings?|parameters?|params?)")
_CATEGORY_STANDINS = re.compile(
    rf"\bthe\s+(?:{_ATTR}\b(?![-/\w])(?!\s+{_CLASS})"        # (a) bare category word
    rf"|(?:\w+\s+)?{_ATTR}\s+{_NOUN}\b)", re.IGNORECASE)     # (b) attribute + instance noun

# Vendor-qualified EXTERNAL models (the C206 / C207 judges, Cursor reviewers) are not local registry names, but two of their
# words are registry segments (`Opus`, `Fable`). Masked only with the vendor word in front, so a bare segment is still flagged.
_EXTERNAL = re.compile(r"\bClaude\s+(?:Opus|Sonnet|Haiku|Fable)\b(?:\s+\d+(?:\.\d+)*)?", re.IGNORECASE)

# A git sha (7–40 lowercase hex) is never a model size: a sha ending in `b` reads like `27B` but names a commit.
_GIT_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")

# Model-name-shaped token: alphanumeric run, optionally hyphen/dot joined. Deliberately greedy on
# hyphens so `Ornith-1.0-35B` is ONE token rather than three.
_TOKEN = re.compile(r"[A-Za-z0-9][\w.]*(?:-[\w.]+)*")


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    label: str
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.label} — {self.text.strip()[:84]}"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@functools.lru_cache(maxsize=4)
def legal_names(root: str | None = None) -> frozenset[str]:
    """Full model names we actually have: the registry plus every measured result directory."""
    base = Path(root) if root else _repo_root()
    names: set[str] = set()
    reg = base / "main_models.yaml"
    if reg.exists():
        try:
            import yaml
            doc = yaml.safe_load(reg.read_text()) or {}
            for entry in doc.get("models") or []:
                if isinstance(entry, dict) and entry.get("name"):
                    names.add(str(entry["name"]))
            tm = doc.get("task_model")
            if isinstance(tm, dict) and tm.get("name"):
                names.add(str(tm["name"]))
        except Exception:
            pass                      # a broken registry must not break committing
    results = base / "benchmark" / "results"
    if results.is_dir():
        names.update(p.name for p in results.iterdir() if p.is_dir() and not p.name.startswith("_"))
    # A hub path is a legal way to write a model: `mlx-community/<name>`. Register the bare basename
    # too, and the namespace on its own, so tokenising `mlx-community/NVIDIA-...` into two tokens
    # does not flag the namespace as an under-specified name.
    for n in list(names):
        if "/" in n:
            names.add(n.split("/", 1)[1])
            names.add(n.split("/", 1)[0])
    names.update(_NAMESPACES)
    return frozenset(names)


@functools.lru_cache(maxsize=4)
def _index(root: str | None = None):
    """(allowed, prefixes, fragments) derived from the legal names."""
    allowed = legal_names(root)
    prefixes: set[str] = set()
    fragments: set[str] = set()
    for name in allowed:
        parts = name.replace("/", "-").split("-")
        for i in range(1, len(parts)):
            prefixes.add("-".join(parts[:i]).lower())
        # EVERY segment-aligned run, not just prefixes and single segments. A mid-name run like
        # `uniform-4bit`, `Opus-Distill`, `OptiQ-4bit` or `30B-A3B` is just as under-specified as a
        # prefix, and single-segment-only matching missed all four.
        for i in range(len(parts)):
            for j in range(i + 1, len(parts) + 1):
                run = parts[i:j]
                frag = "-".join(run).lower()
                # A single generic segment (`mlx`, `it`, `4bit`) is ordinary technical prose; a
                # MULTI-segment run is distinctive even when its pieces are generic.
                if len(run) == 1 and (frag in _GENERIC or len(frag) < 3 or frag.isdigit()
                                      or _VERSIONISH.match(frag)):
                    continue
                fragments.add(frag)
    prefixes -= {n.lower() for n in allowed}
    fragments -= {n.lower() for n in allowed}
    return allowed, frozenset(prefixes), frozenset(fragments)


def violations(text: str, *, path: str = "<text>", line: int = 0,
               root: str | None = None) -> list[Violation]:
    """Model references in one string that are not a complete registry name."""
    if ALLOW_MARKER in text:
        return []
    # C52: template-knob values are not model references; keep adjacent prose checked.
    scan_text = text
    if path == "main_models.yaml" or (path.startswith("benchmark/results/")
                                       and path.endswith(".manifest.json")):
        scan_text = re.sub(
            r'''(^\s*["']?reasoning_effort["']?\s*:\s*)["']?(?:low|medium|high|xhigh)["']?(?=\s*(?:[,}#]|$))''',
            r"\1", text)
    scan_text = _EXTERNAL.sub(" ", scan_text)
    allowed, prefixes, fragments = _index(root)
    allowed_lower = {n.lower() for n in allowed}
    out: list[Violation] = []
    seen: set[str] = set()

    unsha = _GIT_SHA.sub(" ", text)
    if _CATEGORY_STANDINS.search(unsha):
        m = _CATEGORY_STANDINS.search(unsha)
        out.append(Violation(path, line, f"category stand-in {m.group(0)!r} used for a model", text))

    for m in _TOKEN.finditer(scan_text):
        tok = m.group(0)
        low = tok.lower().strip(".")
        if low in seen or low in allowed_lower:
            continue
        # a longer allowed name containing this token as a substring means it is part of a full name
        # A single GENERIC segment is never an under-specified model name either, even when it
        # happens to prefix one: `mlx` prefixes `mlx-community`, so without this `/mlx start`,
        # `../mlx-vlm` and "mlx+pytest" are all flagged. The generic list applied only to the
        # fragment rule, which left the prefix rule firing on ordinary prose.
        if low in _GENERIC:
            continue
        if any(low in a and low != a for a in allowed_lower) and low in prefixes:
            # A prefix followed by a CLASS noun is a family reference, not an under-specified
            # instance: "the gemma-4 family" names a group of models on purpose and there is no
            # single full name to substitute. Same class-vs-instance distinction as the category
            # rule below, so it belongs here rather than being reworded around in every doc.
            rest = scan_text[m.end():]
            if re.match(rf"\s+{_CLASS}", rest, re.IGNORECASE):
                continue
            out.append(Violation(path, line, f"under-specified model name {tok!r}", text))
            seen.add(low)
        elif low in fragments:
            out.append(Violation(path, line, f"model shorthand {tok!r}", text))
            seen.add(low)
    return out


def diff_violations(diff: str, *, root: str | None = None) -> list[Violation]:
    """Violations on ADDED lines of a unified diff, at their NEW-file line number.

    Only `+` content is checked: a commit that REMOVES a shorthand must never be blocked, or
    cleanup is impossible. `+++` headers begin with `+` but are not content.
    """
    out: list[Violation] = []
    path, new_line = "<unknown>", 0
    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:].strip()
            continue
        if raw.startswith(("--- ", "+++ ", "diff --git", "index ", "similarity ", "rename ",
                           "new file", "deleted file", "old mode", "new mode", "Binary ")):
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_line = int(m.group(1)) if m else 0
            continue
        if raw.startswith("+"):
            # Result ROWS are model OUTPUT, not prose — a generated program may contain
            # any word ('static' blocked a real arm commit). Manifests/score .json in the
            # same tree are our own metadata and stay checked. bfcl_eval stores its rows
            # as result/**/*_result.json rather than .jsonl — same rule; so does the
            # EvalPlus grader output *_samples_eval_results.json, which embeds the
            # model's solution code ('low' blocked the S2b mbpp commit, 2026-09-07).
            # P437: harvested Wave-1 evidence is a verbatim, sha-manifested copy (registry, receipts, logs) — data too.
            is_result_rows = _P426_WAVE1.match(path) or _M76_CARRY_OVER_S34.match(path) or _M87_S1_SERVED.match(path) or _P426_WAVE2.match(path) or _M76_WAVE2.match(path) or _M76_TG2_POSITIVES.match(path) or _panel_res()[1].match(path) or _panel_res()[0].match(path) or _REVIEW_OUTPUT.match(path) or path.startswith(_PINNED_OFF_FIXTURE) or _M76_B3_REGISTRY_FIXTURE.match(path) or _M76_B4B2_PILOT_FIXTURE.match(path) or path.startswith("benchmark/results/") and (
                path.endswith(".jsonl")
                or path.endswith("_samples_eval_results.json")
                or ("/result/" in path and path.endswith("_result.json"))
                # P613 step 3: a judge verdict is verbatim model output bound to its packet (the frozen set stays checked).
                or (path.startswith("benchmark/results/p426/panel/") and path.endswith((".verdict.json", ".failed.txt")))
            )
            if not is_result_rows and not path.endswith(EXEMPT_PATHS + GENERATED_PATHS):
                out.extend(violations(raw[1:], path=path, line=new_line, root=root))
            new_line += 1
        elif raw.startswith("-"):
            continue
        else:
            new_line += 1
    return out


# Attribution trailers name a person or a tool, never a campaign model — and one such name
# COLLIDES with a registry segment: `Claude Opus 5` contains `Opus`, a segment of
# `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`. Since a `Co-Authored-By:` trailer is mandatory on every
# commit in this repo, treating it as prose blocked EVERY commit, which is how it was found.
# Only these exact trailer keys are skipped, so the exemption cannot launder a reference in the body.
_ATTRIBUTION_TRAILERS = ("co-authored-by:", "signed-off-by:", "reported-by:", "reviewed-by:",
                         "acked-by:", "tested-by:", "suggested-by:")


def message_violations(msg: str, *, root: str | None = None) -> list[Violation]:
    """Violations in a commit message, ignoring git's comments, the `git commit -v` diff, and
    attribution trailers."""
    out: list[Violation] = []
    for i, raw in enumerate(msg.splitlines(), start=1):
        if raw.startswith("#"):
            if ">8" in raw:
                break
            continue
        if raw.lower().startswith(_ATTRIBUTION_TRAILERS):
            continue
        out.extend(violations(raw, path="COMMIT_MSG", line=i, root=root))
    return out


def _main(argv: list[str]) -> int:
    import subprocess
    import sys

    if "--commit-msg" in argv:
        p = argv[argv.index("--commit-msg") + 1]
        found = message_violations(Path(p).read_text(errors="replace"))
        where = "commit message"
    else:
        diff = subprocess.run(["git", "diff", "--cached", "--unified=0"],
                              capture_output=True, text=True).stdout
        found = diff_violations(diff)
        where = "staged changes"
    if not found:
        return 0
    print(f"\nAGENTS.md: a model reference must be a COMPLETE registry name. "
          f"{len(found)} in {where}:\n", file=sys.stderr)
    for v in found:
        print(f"  {v}", file=sys.stderr)
    print("\nComplete names currently known (registry + measured result dirs):", file=sys.stderr)
    for n in sorted(n for n in legal_names() if n not in _NAMESPACES and "/" not in n):
        print(f"  {n}", file=sys.stderr)
    print(f"\n(Only ADDED lines are checked. A line that must NAME a shorthand may carry "
          f"'{ALLOW_MARKER}'. Bypass once: git commit --no-verify)\n", file=sys.stderr)
    return 1


if __name__ == "__main__":
    import sys
    raise SystemExit(_main(sys.argv[1:]))
