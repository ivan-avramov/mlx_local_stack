"""P426 stack code round 1 K3 / K4: the leg planner — everything a Wave-1 leg depends on, derived from (axis, arm, block) and the
committed `benchmark/results/p426/ids.json` (`docs/specs/p426-fable-mtp-recert.md` §4–§5): the driver argv and cwd, every output
of the leg's stem (none may exist), the planned membership, the expected seeds per row and the expected request count.
"""

import difflib
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from bench import p426_ids
from bench.rowschema import sample_seed

ARMS = ("off", "on")
REQUEST_SEED_BASE = p426_ids.SEED  # A4's explicit per-draw request seeds (ids.json request_seeds)

# T3 §4: a build label names one serving build (S = `s`, historical; S′ = `s2`); every name a leg writes carries it
DEFAULT_BUILD = "s"
DEFAULT_LEVER = "mtp"  # M76 B3: `mtp` = P426 as it stands; `kv` = the M76 KV lever (the section at the end)
BUILD_LABEL = re.compile(r"^[a-z][a-z0-9]{0,7}$")
EXPECTED_BUILDS = {  # in code, not in the record: a self-consistent record of another build is still refused
    "s2": dict(mlx_vlm="1c7c8fa166582ac1a1c23ae9063527b2b5215b11", mlx_serve="1ddf6f842f159a62d240f3ac6965fc33cbdb0b0d",
               production_ref="b26fa7c9faf23bc3167db3419504ef0b2b82a8e6", mlx="0.32.4"),
    # M76 B3: the stage-3 base's gitlinks (89205085: fork 34a21208, M76 B2) and B0's production ref
    "s3": dict(mlx_vlm="34a212080d28953406ae446ab86505a964677a8d", mlx_serve="3b02e4cbd669b2f4ecb2cb8dabac4ef906e70afc",
               production_ref="f9bf743f284f45ce8d8a3c9902f0701de92c0931", mlx="0.32.4"),
    # S29 (C393): the stack after the 2026-11-20 fork sync (stack 096a41a33): the new-identity A8 rerun's build; the production
    # ref is the pinned fork commit itself (the fork sync made it the production fork)
    "s4": dict(mlx_vlm="2e374e05f86e1347b78a346b06a63db842e504c8", mlx_serve="0555b2fe9637f6b01b2bd5acc834add79841aab7",
               production_ref="2e374e05f86e1347b78a346b06a63db842e504c8", mlx="0.32.4"),
}
VENVS = (".venv", ".venv-bench")
VENV_PACKAGES = ("mlx", "mlx-metal", "transformers", "huggingface-hub", "datasets", "mlx-audio")
AMBIGUOUS = "more than one dist-info:"  # the value of a checked package with two or more dist-infos in one venv
SEEDING_TEST = "benchmark/bench/tests/test_opencode_probe_seeding.py"
REGISTRY = "main_models.yaml"
SEEDING_C177 = (  # C177's seeding hunk (`78a730fe`) as it stands in OFF, and its exact reverse
    "    # C177 / P369 interim: the daily-driver registry runs the picks MTP-OFF, so the real registry resolves the default\n"
    "    # scan; restore `joint_v1` + source \"registry\" when MTP is re-certified and switched back on.\n"
    '    assert man["runtime"]["mtp_verify_scan"] == "per_query"\n')
SEEDING_RESTORED = ('    assert man["runtime"]["mtp_verify_scan"] == "joint_v1"\n'
                    '    assert man["runtime"]["mtp_verify_scan_source"] == "registry"\n')


def check_build(build):
    if not isinstance(build, str) or not BUILD_LABEL.match(build):
        raise ValueError(f"build label {build!r} is not {BUILD_LABEL.pattern}")
    return build


def is_s(build):
    return build == DEFAULT_BUILD


def tune_prefix(build=DEFAULT_BUILD):
    return "p426" if is_s(build) else f"p426{check_build(build)}"


def leg_name(axis, arm, sel, build=DEFAULT_BUILD, lever=DEFAULT_LEVER, tier=1, stage=None, part=None):
    """`lever="kv"` (M76 B3): `kv_leg_name` on a KV build (`m76-<arm>-…`; stage 4: `m76-st4-<arm>-…`, part 2 `m76-st4p2-…`)."""
    if check_lever(lever) == "kv":
        st = identity(stage, part)
        check_kv_build(build)
        check_stage_build(st, build)
        return kv_leg_name(axis, arm, sel, tier, stage=st)
    if stage is not None or part is not None:
        raise ValueError("--stage is a lever kv (M76) parameter")
    return f"{axis}-{tune_prefix(build)}-{arm}-{'smoke' if sel == 'smoke' else f'b{sel}'}"


def frozen_path(workdir, build=DEFAULT_BUILD, lever=DEFAULT_LEVER, stage=None, part=None):
    """The one frozen-build record of a label: `frozen.json` (S) or `frozen.<label>.json`; no other path is ever read.
    `lever="kv"` (M76 B3): `$STACK_WORKDIR/m76/p426/frozen.<label>.json` (stage 4: `…/m76/p426/st4/frozen.s4.json`; part 2
    `…/m76/p426/st4p2/frozen.s4.json`)."""
    if check_lever(lever) == "kv":
        return kv_frozen_path(workdir, build, stage=identity(stage, part))
    if stage is not None or part is not None:
        raise ValueError("--stage is a lever kv (M76) parameter")
    return Path(workdir) / "p426" / ("frozen.json" if is_s(build) else f"frozen.{check_build(build)}.json")


def m1_out_dir(workdir, tune, build=DEFAULT_BUILD):
    base = Path(workdir) / "p426"
    return (base if is_s(build) else base / check_build(build)) / "m1" / tune


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def venv_versions(root, venv):
    """{package: installed version} of `<root>/<venv>` for VENV_PACKAGES, read from the dist-info directories (no process). Two or
    more dist-infos of one package (V4) give `AMBIGUOUS` + their versions: never a pick, never equal to a pinned version."""
    found = {}
    for site in sorted((Path(root) / venv / "lib").glob("python3*/site-packages")):
        for info in site.glob("*.dist-info"):
            name, _, version = info.name[: -len(".dist-info")].rpartition("-")
            name = re.sub(r"[-_.]+", "-", name).lower()
            if name in VENV_PACKAGES:
                found.setdefault(name, []).append(version)
    return {p: (found[p][0] if len(found[p]) == 1 else f"{AMBIGUOUS} {', '.join(sorted(found[p]))}") if p in found else None
            for p in VENV_PACKAGES}


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60).stdout.strip()


def arm_state(root):
    """T3 §4: what a worktree is now — both heads, tracked cleanliness, the submodules, the registry, both locks, the venvs."""
    root = Path(root)
    return dict(
        stack_head=_git(root, "rev-parse", "HEAD"),
        stack_clean=_git(root, "status", "--porcelain", "--untracked-files=no") == "",
        mlx_vlm=_git(root / "src" / "mlx-vlm", "rev-parse", "HEAD"),
        mlx_serve=_git(root / "src" / "mlx-serve", "rev-parse", "HEAD"),
        registry_sha=file_sha256(root / REGISTRY),
        uv_lock_sha256=file_sha256(root / "uv.lock"),
        bench_lock_sha256=file_sha256(root / "benchmark" / "requirements-bench.lock"),
        venvs={v: venv_versions(root, v) for v in VENVS},
    )


def build_pins(record, arm):
    """The pinned values one arm's worktree must show, from a label's frozen record."""
    return dict(stack_head=record.get(f"stack_head_{arm}"), stack_clean=record.get(f"stack_clean_{arm}") is True,
                mlx_vlm=record.get("mlx_vlm"), mlx_serve=record.get("mlx_serve"),
                registry_sha=record.get(f"registry_{arm}_sha"), uv_lock_sha256=record.get("uv_lock_sha256"),
                bench_lock_sha256=record.get("bench_lock_sha256"), venvs=(record.get("venvs") or {}).get(arm))


def record_problems(record, build):
    """The frozen record of a non-`s` label against that label's expected build (in code) and its own completeness."""
    expected = EXPECTED_BUILDS.get(build)
    if expected is None:
        return [f"build {build!r} has no expected build in code"]
    problems = []
    if record.get("build") != build:
        problems.append(f"record build {record.get('build')!r} != {build!r}")
    for key in ("mlx_vlm", "mlx_serve", "production_ref"):
        if record.get(key) != expected[key]:
            problems.append(f"{key}: record {record.get(key)!r} != expected {expected[key]!r} for build {build}")
    for arm in ARMS:
        if not re.fullmatch(r"[0-9a-f]{40}", str(record.get(f"stack_head_{arm}"))):
            problems.append(f"stack_head_{arm}: {record.get(f'stack_head_{arm}')!r} is not a commit")
        if record.get(f"stack_clean_{arm}") is not True:
            problems.append(f"stack_clean_{arm}: the {arm.upper()} tree was not recorded clean")
        for key in (f"registry_{arm}_sha",):
            if not re.fullmatch(r"[0-9a-f]{64}", str(record.get(key))):
                problems.append(f"{key} missing")
        for venv in VENVS:
            got = ((record.get("venvs") or {}).get(arm) or {}).get(venv) or {}
            for pkg in VENV_PACKAGES:
                if not got.get(pkg):
                    problems.append(f"venvs.{arm}.{venv}.{pkg} missing")
                elif str(got[pkg]).startswith(AMBIGUOUS):
                    problems.append(f"venvs.{arm}.{venv}.{pkg} {got[pkg]}")
            for pkg in ("mlx", "mlx-metal"):
                if got.get(pkg) and got[pkg] != expected["mlx"]:
                    problems.append(f"venvs.{arm}.{venv}.{pkg} {got[pkg]} != {expected['mlx']}")
    if record.get("stack_head_off") == record.get("stack_head_on"):
        problems.append("stack_head_off == stack_head_on (the arms are two commits)")
    for key in ("uv_lock_sha256", "bench_lock_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(record.get(key))):
            problems.append(f"{key} missing")
    return problems


def arm_problems(record, arm, root):
    """The live worktree of one arm against the record (the K2 comparison, at the sequencer's start)."""
    state, want = arm_state(root), build_pins(record, arm)
    return [f"{arm.upper()} worktree {k}: {state.get(k)!r} != recorded {want.get(k)!r}" for k in want if state.get(k) != want.get(k)]


def _entry_block(text, entry):
    """(first, last) 1-based line numbers of the registry entry `- name: <entry>`, through the line before the next entry."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if re.match(rf"\s*- name:\s*{re.escape(entry)}\s*$", line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"\s*- name:", lines[i]) or re.match(r"\S", lines[i])),
               len(lines))
    return start + 1, end


def _first_difference(path, got, want):
    """`<path>: line N: …` for the first line where two texts differ (1-based), else None."""
    a, b = got.split("\n"), want.split("\n")
    for i in range(max(len(a), len(b))):
        x, y = (a[i] if i < len(a) else None), (b[i] if i < len(b) else None)
        if x != y:
            return f"{path}: line {i + 1}: got {x!r}, expected {y!r} (the restore is not exactly the pinned bytes)"
    return None


def _registry_problems(off_root, off_text, on_text, entry):
    """P511: ON `main_models.yaml` = the fork's `overlay_on(OFF)` (the B4 rule, loaded from the OFF worktree's `src/mlx-vlm`) plus
    exactly one `# PROVISIONAL P426[ free text]` line as the first child of the entry's `generation_defaults:`, byte for byte."""
    from bench import p426_overlay

    try:
        rs = p426_overlay.load_registry_states(off_root)
        base, _ = rs.overlay_on(off_text, rs.fixture_text(Path(off_root) / "src" / "mlx-vlm" / "mlx_vlm" / "tests" / "fixtures"), entry)
    except (OSError, RuntimeError, ValueError) as exc:
        return [f"{REGISTRY}: the fork's overlay rule cannot derive the ON registry from OFF: {exc}"]
    block = _entry_block(base, entry)
    lines = base.split("\n")
    gds = [i for i in range(block[0] - 1, block[1]) if re.match(r"\s*generation_defaults:\s*$", lines[i])] if block else []
    if len(gds) != 1:
        return [f"{REGISTRY}: {entry} has {len(gds)} generation_defaults lines (exactly one expected)"]
    gd = gds[0]
    outer = len(lines[gd]) - len(lines[gd].lstrip())
    child = next((line for line in lines[gd + 1:] if line.strip()), "")
    indent = child[: len(child) - len(child.lstrip())]
    if len(indent) <= outer:
        return [f"{REGISTRY}: {entry} generation_defaults has no child to take the note's indentation from"]
    got = on_text.split("\n")
    pos = gd + 1
    ok = pos < len(got) and re.fullmatch(rf"{re.escape(indent)}# PROVISIONAL P426(?: [^\r]*)?", got[pos]) is not None
    want = lines[:pos] + [got[pos] if ok else f"{indent}# PROVISIONAL P426[ free text]"] + lines[pos:]
    diff = _first_difference(REGISTRY, on_text, "\n".join(want))
    if diff:
        return [diff]
    return [] if ok else [f"{REGISTRY}: line {pos + 1}: got {got[pos]!r}, expected the `# PROVISIONAL P426` note"]


def _seeding_problems(off_text, on_text):
    """P511: ON seeding test = OFF with the exact reverse of C177's seeding hunk (`78a730fe`), byte for byte."""
    if off_text.count(SEEDING_C177) != 1:
        return [f"{SEEDING_TEST}: the OFF text does not hold C177's seeding hunk exactly once"]
    return [d for d in [_first_difference(SEEDING_TEST, on_text, off_text.replace(SEEDING_C177, SEEDING_RESTORED))] if d]


def restore_diff_problems(off_root, on_root, entry):
    """T3 §4 arms as commits: the ON worktree's HEAD is the OFF worktree's HEAD plus ONE commit that changes exactly
    `main_models.yaml` and the seeding test (regular files, content only), and (P511) both files equal, byte for byte, the
    texts derived from OFF: the registry is the fork's `overlay_on(OFF)` plus one `PROVISIONAL P426` note line; the seeding
    test is OFF with the reverse of C177's seeding hunk. A refusal names the file and its first differing line."""

    off_head, on_head = _git(off_root, "rev-parse", "HEAD"), _git(on_root, "rev-parse", "HEAD")
    if not off_head or not on_head:
        return ["a worktree has no HEAD"]
    problems = []
    if _git(on_root, "rev-list", "--count", f"{off_head}..{on_head}") != "1" or _git(on_root, "rev-parse", f"{on_head}^") != off_head:
        problems.append("the ON HEAD is not the OFF HEAD plus exactly one commit")
    raw = subprocess.run(["git", "-C", str(on_root), "diff", "--raw", "--no-renames", "-z", off_head, on_head],
                         capture_output=True, text=True, timeout=60).stdout.split("\0")
    changed = {}
    for meta, path in zip(raw[0::2], raw[1::2]):
        if not meta.startswith(":"):
            continue
        old_mode, new_mode, _, _, status = meta[1:].split()
        changed[path] = (old_mode, new_mode, status)
    if set(changed) != {REGISTRY, SEEDING_TEST}:
        problems.append(f"the restore commit changes {sorted(changed)}, not exactly {[REGISTRY, SEEDING_TEST]}")
    for path, (old_mode, new_mode, status) in sorted(changed.items()):
        if status != "M" or old_mode != new_mode or new_mode != "100644":
            problems.append(f"{path}: status {status} mode {old_mode} -> {new_mode} (a content-only change of a regular file)")
    if problems:
        return problems

    def text(root, rel):  # bytes decoded, never universal-newline normalized
        return (Path(root) / rel).read_bytes().decode("utf-8")

    try:
        return (_registry_problems(off_root, text(off_root, REGISTRY), text(on_root, REGISTRY), entry)
                + _seeding_problems(text(off_root, SEEDING_TEST), text(on_root, SEEDING_TEST)))
    except (OSError, UnicodeDecodeError) as exc:
        return [f"the restore files cannot be read: {exc}"]


def load_ids(repo, text=None):
    """The committed ids.json, refused unless it equals a rebuild from the M40 sources (K3: membership comes from it)."""
    repo = Path(repo)
    doc = json.loads(text if text is not None else (repo / p426_ids.OUT).read_text())
    want = dict(p426_ids.build(repo), sources_sha256=p426_ids.source_shas(repo))
    if doc != want:
        raise ValueError(f"{p426_ids.OUT}: not the committed rebuild of its sources")
    return doc


def _tune(arm, block, smoke, build=DEFAULT_BUILD):
    if arm not in ARMS:
        raise ValueError(f"arm {arm!r} not in {ARMS}")
    prefix = tune_prefix(build)
    if smoke:
        return f"{prefix}-{arm}-smoke"
    if block not in (1, 2):
        raise ValueError(f"block {block!r} not in (1, 2)")
    return f"{prefix}-{arm}-b{block}"


def plan_leg(repo, axis, arm, block, smoke=False, results_root=None, workdir=None, reviewed_head=None, production_ref=None,
             build=DEFAULT_BUILD, lever=DEFAULT_LEVER, tier=1, certified_by=None, stage=None, part=None):
    if check_lever(lever) == "kv":  # M76 B3: the KV lever's own planner; `mtp` below is today's, unchanged
        return plan_leg_kv(repo, axis, arm, block, smoke=smoke, results_root=results_root, workdir=workdir,
                           reviewed_head=reviewed_head, production_ref=production_ref, build=build, tier=tier,
                           certified_by=certified_by, stage=identity(stage, part))
    if tier != 1 or certified_by is not None:
        raise ValueError("tier / certified_by are KV-lever (M76) leg parameters")
    if stage is not None or part is not None:
        raise ValueError("stage is a KV-lever (M76) leg parameter")
    repo = Path(repo)
    ids = load_ids(repo)
    entry = ids["entry"]
    tune = _tune(arm, block, smoke, build)
    if axis == "m1":  # K3: the in-process qualify leg (no router, directory evidence)
        if not workdir or not reviewed_head:
            raise ValueError("an m1 leg needs the workdir and the frozen build's reviewed head")
        if not production_ref:  # P452 F1: S's production tree, attested by qualify (B1's log-only counters)
            raise ValueError("an m1 leg needs the production ref (frozen.json production_ref)")
        out_dir = m1_out_dir(workdir, tune, build)
        fork = repo / "src" / "mlx-vlm"
        return dict(
            axis=axis, arm=arm, block=block, smoke=smoke, tune=tune, entry=entry, kind="qualify", cwd=str(repo),
            out_dir=out_dir, rows_path=None, planned=[], row_key=None, expected_requests=0, expected_extra=0, seeds={},
            stem=None,
            driver_argv=[str(repo / ".venv" / "bin" / "python"), str(fork / "dev" / "p369_phase2" / "qualify.py"),
                         "--stack-root", str(repo), "--fork-root", str(fork), "--out", str(out_dir),
                         "--reviewed-head", reviewed_head, "--entry", entry, "--predictor", arm,
                         "--production-ref", production_ref],
        )
    if axis not in ids["axes"]:
        raise ValueError(f"unknown axis {axis!r}")
    sel = ids["axes"][axis]["smoke" if smoke else f"block{block}"]
    results = Path(results_root) if results_root else repo / "benchmark" / "results"
    out_dir = results / entry
    py = str(repo / ".venv-bench" / "bin" / "python")
    leg = dict(axis=axis, arm=arm, block=block, smoke=smoke, tune=tune, entry=entry, cwd=str(repo), results_dir=out_dir)
    if axis in ("math500", "cjudge"):
        stem = f"{axis}.{tune}"
        leg.update(
            driver_argv=[py, str(repo / "benchmark" / "run.py"), "generate", "--models", entry, "--benches", axis,
                         "--limit", f"{axis}=0", "--ids", f"{axis}=" + ":".join(sel), "--sampling-profile", "deployed",
                         "--tune", tune, "--order", "roundrobin", "--seed", "0", "--seed-base", "0", "--samples", "1"],
            rows_path=out_dir / f"{stem}.jsonl", planned=list(sel), row_key="id", expected_requests=len(sel),
            expected_extra=0, seeds={i: {"sampler_seed": sample_seed(i, 0, base=0), "sample": 0, "seed_base": 0} for i in sel},
        )
    elif axis == "vision":
        stem = f"vision_gate.{tune}"
        leg.update(
            driver_argv=[py, str(repo / "benchmark" / "vision_gate.py"), "--model", entry, "--ids", ":".join(sel),
                         "--out", str(out_dir / f"{stem}.jsonl")],
            rows_path=out_dir / f"{stem}.jsonl", planned=list(sel), row_key="id", expected_requests=2 * len(sel),
            expected_extra=0, seeds={i: {"seed": sample_seed(i, 0), "turn2_seed": sample_seed(i, 1)} for i in sel},
        )
    elif axis == "reasoning":
        stem = f"reasoning.{tune}"
        tasks = list(sel)
        if tasks != list(range(tasks[0], tasks[0] + len(tasks))):
            raise ValueError(f"reasoning tasks {tasks} are not contiguous (--task-seed-base + trial)")
        leg.update(
            driver_argv=[py, "-m", "bench.run_reasoning", "--model", entry, "--grid", "128000", "--samples", str(len(tasks)),
                         "--chain-len", "4", "--sampling-profile", "deployed", "--out-tag", tune,
                         "--task-seed-base", str(tasks[0]), "--request-seed-base", str(REQUEST_SEED_BASE)],
            cwd=str(repo / "benchmark"), rows_path=out_dir / f"{stem}.partial.jsonl", planned=tasks, row_key="seed",
            expected_requests=len(tasks) + 1, expected_extra=1,  # + the chars-per-token calibration request
            seeds={t: {"sampler_seed": ids["axes"]["reasoning"]["request_seeds"][str(t)]} for t in tasks},
        )
    else:
        raise ValueError(f"axis {axis!r} has no Wave-1 leg")
    leg["stem"] = stem
    leg["kind"] = {"math500": "rows", "cjudge": "rows"}.get(axis, axis)
    return leg


def existing_outputs(leg):
    """Every file of the leg's stem already on disk (rows, manifest, score, summary, journal, provenance …); for an M1 leg its
    output directory."""
    if leg.get("kind") == "qualify":
        return [leg["out_dir"]] if Path(leg["out_dir"]).exists() else []
    d = Path(leg["results_dir"])
    if "stems" in leg:  # M76 A5: one stem per runner (retrieval / reasoning)
        return sorted(p for s in leg["stems"] for p in d.glob(f"{s}.*")) if d.exists() else []
    return sorted(p for p in d.glob(f"{leg['stem']}.*")) if d.exists() else []


def seed_problems(expected, rows, key):
    """K4: every row's recorded seeds equal the planned ones (vision: both turns)."""
    problems = []
    for row in rows:
        want = expected.get(row.get(key))
        if want is None:
            continue  # membership reports it
        got = {k: row.get(k) for k in want if k != "turn2_seed"}
        if "turn2_seed" in want:
            got["turn2_seed"] = (row.get("turn2") or {}).get("seed")
        if got != want:
            problems.append(f"{row.get(key)}: seeds {got} != planned {want}")
    return problems


def qualify_problems(report, entry, arm, production_ref=None, lever=DEFAULT_LEVER):
    """K3: the M1 leg's evidence — the planned predictor, the entry COMPLETED in the planned arm; P452: the report records
    exactly the planned production ref. M76 (lever kv): every arm runs `--predictor on`; a TQ4 arm's report names the stage-2
    record it was certified by (B2)."""
    predictor = "on" if check_lever(lever) == "kv" else arm
    want_arm = "mtp_on" if predictor == "on" else "mtp_off"
    problems = []
    if lever == "kv" and arm != KV_REF:
        cert = report.get("certified_by")
        if not (isinstance(cert, dict) and cert.get("path") and re.fullmatch(r"[0-9a-f]{64}", str(cert.get("sha256")))):
            problems.append(f"qualify certified_by {cert!r}: a TQ4 arm's M1 is bound to its stage-2 record (B2)")
    if production_ref and report.get("production") != production_ref:
        problems.append(f"qualify production {report.get('production')!r} != planned {production_ref!r}")
    if report.get("predictor") != predictor:
        problems.append(f"qualify predictor {report.get('predictor')!r} != {predictor!r}")
    state = (report.get("entries") or {}).get(entry)
    if not state:
        return problems + [f"qualify report has no {entry}"]
    if state.get("status") != "COMPLETED":
        problems.append(f"qualify status {state.get('status')!r}")
    if state.get("arm") != want_arm:
        problems.append(f"qualify arm {state.get('arm')!r} != {want_arm!r}")
    return problems


# ===================================================================================================== M76 B3: the lever
# `docs/specs/m76-b3-b5-p426-kv-lever.md`: `mtp` (default) = everything above, unchanged; `kv` = an arm pair that differs ONLY in
# `{kv_bits, tq4_attention}` (+ the arm's `# PROVISIONAL M76 arm <ARM>` note), both arms MTP ON, on build `s3`, named by the KV
# label (`n16`, `x`, `v`) under the `m76` namespace.
LEVERS = ("mtp", "kv")
MTP_KEYS = ("draft_kind", "draft_model", "mtp_verify_scan")
MTP_PINNED = {"draft_kind": "mtp", "draft_model": "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed-mtp-drafter",
              "mtp_verify_scan": "joint_v1"}
MTP_FLAGS = ("--draft-kind", "--draft-model", "--mtp-verify-scan")
KV_KEYS = ("kv_bits", "tq4_attention")
KV_FLAGS = ("--kv-bits", "--tq4-attention")
KV_ARMS = {"n16": {"kv_bits": 0, "tq4_attention": None},                 # the shipped native16 entry (the base)
           "x": {"kv_bits": 4, "tq4_attention": "m72_exact"},
           "v": {"kv_bits": 4, "tq4_attention": "m72_v1"}}
KV_ARM_NOTE = {"n16": None, "x": "# PROVISIONAL M76 arm X", "v": "# PROVISIONAL M76 arm V"}
KV_REF = "n16"
KV_PAIRS = (("n16", "x"), ("x", "v"), ("n16", "v"))                       # (reference, treatment): X − N16, V − X, V − N16
KV_BUILDS = ("s3", "s4")                                                # S29 (C393): s4 = the A8 rerun on the synced stack
KV_NS = "m76"
M76_RESULTS = Path("benchmark") / "results" / "m76"
_NOTE_RE = re.compile(r"^\s*# PROVISIONAL M76 arm \S+\s*$")
_KV_LINE_RE = re.compile(r"^\s*(?:kv_bits|tq4_attention):")


A7_SESSIONS_MAX = 3      # the tg1 chain's paired sessions: s1 (1001), s2 (2002), s3 (3003, M76 only)


def kv_a7_sessions(report=None):
    """A7's paired tg1 sessions at its final look, from B7's committed plan (`bench.m76_rule.axis_plan("A7")`, erratum v1.2): the
    look's size is the number of sessions, s1 … s<k>. ValueError when the plan is absent or names another unit / count."""
    from bench import m76_rule

    look = m76_rule.axis_plan("A7", report=report)["looks"][-1]
    k = look.get("size")
    if look.get("unit") != "sessions" or not isinstance(k, int) or not 2 <= k <= A7_SESSIONS_MAX:
        raise ValueError(f"A7's plan names {k!r} {look.get('unit')} (the tg1 chain has s1 … s{A7_SESSIONS_MAX})")
    return tuple(f"s{i}" for i in range(1, k + 1))


def check_lever(lever):
    if lever not in LEVERS:
        raise ValueError(f"lever {lever!r} not in {LEVERS}")
    return lever


def arms_of(lever):
    return ARMS if check_lever(lever) == "mtp" else tuple(KV_ARMS)


def check_arm(lever, arm):
    if arm not in arms_of(lever):
        raise ValueError(f"arm {arm!r} not in {arms_of(lever)} (lever {lever})")
    return arm


def predictor_of(lever, arm):
    """The served predictor of an arm: under `kv` every arm is MTP ON."""
    return "mtp" if check_lever(lever) == "kv" or arm == "on" else "off"


def role_of(lever, arm):
    """The engagement role the P426 checks apply (`on`: drafter counters required; `off`: none allowed)."""
    return "on" if predictor_of(lever, arm) == "mtp" else "off"


def check_kv_pair(ref, test):
    if (ref, test) not in KV_PAIRS:
        raise ValueError(f"KV pair ({ref}, {test}) not in {KV_PAIRS} (reference, treatment)")
    return ref, test


def pair_label(ref, test):
    check_kv_pair(ref, test)
    return f"{test.upper()} − {ref.upper()}"


def check_kv_build(build):
    if check_build(build) not in KV_BUILDS:
        raise ValueError(f"lever kv runs on build {KV_BUILDS} only, not {build!r}")
    if build not in EXPECTED_BUILDS:
        raise ValueError(f"build {build!r} has no expected build in code")
    return build


# C354: the Wave 1 kinds a KV build's stage planned; a dropped kind is B8 `not_run` with its ruling, never refused
KV_W1_KINDS = ("math500", "cjudge", "vision", "reasoning", "m1", "longctx")     # v1.1 F5: the one definition (B8 imports it)
KV_W1_DROPPED = {"s3": {"m1": "C352: M1 dropped from stage 3a (stage 1's matrix certifies memory)"}}


def kv_w1_dropped(build, stage=None, part=None):
    """{kind: ruling} of the Wave 1 kinds build `build` dropped (ValueError on a non-KV build). Stage 4 (S31-P13, both parts):
    the identity-keyed ruling (`Identity.w1_dropped`) on its build."""
    idn = identity(stage, part)
    if not idn.default:
        check_stage_build(idn, build)
        return dict(idn.w1_dropped)
    return dict(KV_W1_DROPPED.get(check_kv_build(build), {}))


def kv_w1_kinds(build, stage=None, part=None):
    """The Wave 1 kinds build `build` planned, in `KV_W1_KINDS` order (ValueError on a non-KV build)."""
    dropped = kv_w1_dropped(build, stage, part)
    return tuple(k for k in KV_W1_KINDS if k not in dropped)


A5_TUNE_TAG = "lc"     # erratum v1.2: A5's own tune / stems (its `reasoning.*` files never share A4's tune)
KV_TIERED_AXES = ("math500", "longctx")     # v1.4: A5 has a tier 2 (its second look), as Math500


def kv_tune(arm, block, smoke, tier=1, axis=None, stage=None, part=None):
    """`m76-<arm>-smoke` | `m76-<arm>-b<k>` | `m76-<arm>-t2-b<k>` (Math500 tier 2); A5 (`axis="longctx"`):
    `m76-<arm>-lc-smoke` | `m76-<arm>-lc-b<k>` | `m76-<arm>-lc-t2-b<k>` (A5 tier 2, v1.4). Stage 4 (S31-P13): the prefix
    `m76-st4` (`stage_tune_ns`), e.g. `m76-st4-v-b1`; part 2 (S32-P5) `m76-st4p2`, e.g. `m76-st4p2-v-b1`."""
    check_arm("kv", arm)
    ns = stage_tune_ns(stage, part)
    tag = f"{A5_TUNE_TAG}-" if axis == "longctx" else ""
    if smoke:
        if tier != 1:
            raise ValueError("a smoke has no tier")
        return f"{ns}-{arm}-{tag}smoke"
    if block not in (1, 2):
        raise ValueError(f"block {block!r} not in (1, 2)")
    if tier not in (1, 2):
        raise ValueError(f"tier {tier!r} not in (1, 2)")
    if tier == 2 and axis not in (None, *KV_TIERED_AXES):
        raise ValueError("only math500 and longctx have a tier 2")
    return f"{ns}-{arm}-{tag}{'t2-' if tier == 2 else ''}b{block}"


def kv_leg_name(axis, arm, sel, tier=1, stage=None, part=None):
    return f"{axis}-{kv_tune(arm, None if sel == 'smoke' else sel, sel == 'smoke', tier, axis=axis, stage=stage, part=part)}"


def kv_scratch(workdir, stage=None, part=None):
    """`$STACK_WORKDIR/m76/p426` (stage 3) | `…/m76/p426/st4` (stage 4, S31-P13) | `…/m76/p426/st4p2` (part 2, S32-P5)."""
    return Path(workdir) / identity(stage, part).scratch


def kv_frozen_path(workdir, build, stage=None, part=None):
    st = identity(stage, part)
    if not st.default:
        check_stage_build(st, build)
    return kv_scratch(workdir, st) / f"frozen.{check_kv_build(build)}.json"


def kv_m1_out_dir(workdir, tune, build, stage=None, part=None):
    st = identity(stage, part)
    if "m1" in st.w1_dropped:
        raise ValueError(f"{st.label} plans no M1 leg: {st.w1_dropped['m1']}")
    return kv_scratch(workdir) / check_kv_build(build) / "m1" / tune


def _kv_state(entry):
    bits = entry.get("kv_bits")
    return {"kv_bits": 0 if bits in (None, 0) else bits, "tq4_attention": entry.get("tq4_attention")}


def kv_arm_of_entry(entry):
    """The KV label of a registry entry's state (None when it is no M76 arm)."""
    st = _kv_state(entry or {})
    return next((a for a, want in KV_ARMS.items() if st == want), None)


def kv_registry_problems(text, entry, arm):
    """One arm's committed registry: its entry's KV state is the label's, the three MTP keys are ON at their pinned values, and
    the arm note is exactly the label's (N16: none) inside the entry."""
    from bench.p426_leg import _models, _same

    check_arm("kv", arm)
    try:
        models = _models(text)[0]
    except ValueError as exc:
        return [f"registry: {exc}"]
    e = models.get(entry)
    if e is None:
        return [f"{entry}: missing from the {arm} registry"]
    problems = []
    if _kv_state(e) != KV_ARMS[arm]:
        problems.append(f"{entry}: the {arm} registry's KV state {_kv_state(e)} is not {arm}'s {KV_ARMS[arm]}")
    for key, value in MTP_PINNED.items():
        if not _same(e.get(key), value):
            problems.append(f"{entry}: the {arm} registry {key} {e.get(key)!r} != MTP ON {value!r} (both arms MTP ON)")
    block = _entry_block(text, entry)
    lines = text.split("\n")
    notes = [i + 1 for i, line in enumerate(lines) if _NOTE_RE.match(line)]
    want = KV_ARM_NOTE[arm]
    inside = [n for n in notes if block and block[0] <= n <= block[1]]
    if want is None and notes:
        problems.append(f"the {arm} registry carries an M76 arm note (line {notes[0]})")
    if want is not None and (len(notes) != 1 or len(inside) != 1 or lines[inside[0] - 1].strip() != want):
        problems.append(f"the {arm} registry must carry exactly one `{want}` line inside {entry}")
    return problems


def kv_registry_delta_problems(a_text, b_text, entry, arm_a, arm_b):
    """B3: the two arms' registries are equal except that `entry` differs in `{kv_bits, tq4_attention}` (and the arm note):
    strict, type-aware; every other key (the MTP keys included) equal; the text delta is only KV key lines and arm notes."""
    from bench.p426_leg import _models, _same

    if arm_a == arm_b:
        return [f"the arms are one KV state ({arm_a})"]
    problems = [f"{arm_a}: {p}" for p in kv_registry_problems(a_text, entry, arm_a)]
    problems += [f"{arm_b}: {p}" for p in kv_registry_problems(b_text, entry, arm_b)]
    try:
        a, a_names, a_top = _models(a_text)
        b, b_names, b_top = _models(b_text)
    except ValueError as exc:
        return problems + [f"registry: {exc}"]
    if not _same(a_top, b_top):
        problems.append("top-level registry settings differ")
    if a_names != b_names:
        problems.append("the arms list different models")
    for name in sorted(set(a) | set(b), key=str):
        if name != entry and not _same(a.get(name), b.get(name)):
            problems.append(f"{name}: settings differ between the arms")
    ea, eb = a.get(entry), b.get(entry)
    if ea is None or eb is None:
        return problems + [f"{entry}: missing from an arm's registry"]
    for key in sorted(set(ea) | set(eb)):
        if key in KV_KEYS or _same(ea.get(key), eb.get(key)):
            continue
        what = "an MTP key" if key in MTP_KEYS else "a non-KV key"
        problems.append(f"{entry}: {key} differs between the arms ({what}; only {list(KV_KEYS)} may)")
    for d in difflib.ndiff(a_text.splitlines(), b_text.splitlines()):
        if d[:2] in ("- ", "+ ") and not (_KV_LINE_RE.match(d[2:]) or _NOTE_RE.match(d[2:])):
            problems.append(f"{entry}: the text delta changes a line that is neither a KV key nor the arm note: {d[2:].strip()!r}")
    return problems


def kv_argv(arm):
    """The worker flags of an arm's KV state: N16 none; a TQ4 arm `--kv-bits 4 --tq4-attention <mode>`."""
    st = KV_ARMS[check_arm("kv", arm)]
    return ((["--kv-bits", str(st["kv_bits"])] if st["kv_bits"] else [])
            + (["--tq4-attention", st["tq4_attention"]] if st["tq4_attention"] else []))


def strip_flags(tokens, flags):
    """(tokens without the `flag value` pairs of `flags`, {flag: [values]})."""
    rest, found, i = [], {f: [] for f in flags}, 0
    tokens = [str(t) for t in tokens]
    while i < len(tokens):
        if tokens[i] in flags:
            found[tokens[i]].append(tokens[i + 1] if i + 1 < len(tokens) else None)
            i += 2
        else:
            rest.append(tokens[i])
            i += 1
    return rest, found


def kv_arm_argv_problems(tokens, arm, where="worker"):
    """One arm's worker argv: its KV flags exactly the label's, each MTP flag exactly once (MTP ON, joint_v1)."""
    _, kv = strip_flags(tokens, KV_FLAGS)
    flags = kv_argv(arm)
    want = {f: [] for f in KV_FLAGS}
    for f, v in zip(flags[0::2], flags[1::2]):
        want[f] = [v]
    problems = [f"argv.{where}: {arm} {f} {kv[f]} != the arm's {want[f]}" for f in KV_FLAGS if kv[f] != want[f]]
    _, mtp = strip_flags(tokens, MTP_FLAGS)
    for f in MTP_FLAGS:
        if len(mtp[f]) != 1 or mtp[f][0] is None:
            problems.append(f"argv.{where}: {arm} carries {f} x{len(mtp[f])} (MTP ON: exactly once)")
    for f, v in (("--draft-kind", "mtp"), ("--mtp-verify-scan", "joint_v1"), ("--draft-model", MTP_PINNED["draft_model"])):
        if mtp[f] and mtp[f] != [v]:
            problems.append(f"argv.{where}: {arm} {f} {mtp[f]} != [{v!r}]")
    return problems


def kv_argv_problems(a_tokens, b_tokens, arm_a, arm_b, where="worker"):
    """B3: two arms' worker argvs differ by exactly `--kv-bits <b>` / `--tq4-attention <mode>` (present / absent), every other
    token equal in order; both MTP ON."""
    if arm_a == arm_b:
        return [f"argv.{where}: the arms are one KV state ({arm_a})"]
    problems = kv_arm_argv_problems(a_tokens, arm_a, where) + kv_arm_argv_problems(b_tokens, arm_b, where)
    if strip_flags(a_tokens, KV_FLAGS)[0] != strip_flags(b_tokens, KV_FLAGS)[0]:
        problems.append(f"argv.{where}: the arms differ beyond {list(KV_FLAGS)}")
    return problems


def kv_record_problems(record, build, arms, stage=None, part=None):
    """The KV frozen record (`$STACK_WORKDIR/m76/p426/frozen.<label>.json`) against its expected build: `lever` kv, the arm list
    (always holding the base `n16`), per arm its clean commit, registry sha and venv versions; the arms are distinct commits.
    S31-P13: the record's identity (absent `stage` = 3) is (`stage`, `part`); a stage-4 record holds all three arms on build s4.
    S32-P5: a part-2 record also names its run pair (n16, v) and the part-1 record it was frozen from (`part1`)."""
    problems = []
    try:
        st = identity(stage, part)
        check_kv_build(build)
        if not st.default:
            check_stage_build(st, build)
    except ValueError as exc:
        return [str(exc)]
    problems += record_identity_problems(record, st, "frozen record")
    if st.record_arms is not None and record.get("arms") != list(st.record_arms):
        problems.append(f"record arms {record.get('arms')!r} != the stage-{st.stage} record's {list(st.record_arms)}")
    if st.foreign.get("part1_frozen"):            # S32-P5 constraint 4: the run pair and the part-1 binding
        if record.get("pair") != list(st.pair):
            problems.append(f"record pair {record.get('pair')!r} != the {st.label} pair {list(st.pair)}")
        p1 = record.get("part1") if isinstance(record.get("part1"), dict) else {}
        if not (p1.get("path") and re.fullmatch(r"[0-9a-f]{64}", str(p1.get("sha256")))):
            problems.append(f"record part1 {record.get('part1')!r}: the part-1 Wave 1 record's path and sha256 are required")
        problems += st4p2_refresh_problems(record)    # S32-P20 constraint 14: every proof field, naming any missing one
    expected = EXPECTED_BUILDS[build]
    if record.get("build") != build:
        problems.append(f"record build {record.get('build')!r} != {build!r}")
    if record.get("lever") != "kv":
        problems.append(f"record lever {record.get('lever')!r} != 'kv'")
    have = record.get("arms")
    if not isinstance(have, list) or KV_REF not in have or not set(have) <= set(KV_ARMS) or len(set(have)) != len(have):
        return problems + [f"record arms {have!r}: a list of distinct {list(KV_ARMS)} holding {KV_REF!r}"]
    missing = [a for a in arms if a not in have]
    if missing:
        problems.append(f"record arms {have} lack {missing}")
    for key in ("mlx_vlm", "mlx_serve", "production_ref"):
        if record.get(key) != expected[key]:
            problems.append(f"{key}: record {record.get(key)!r} != expected {expected[key]!r} for build {build}")
    for arm in have:
        if not re.fullmatch(r"[0-9a-f]{40}", str(record.get(f"stack_head_{arm}"))):
            problems.append(f"stack_head_{arm}: {record.get(f'stack_head_{arm}')!r} is not a commit")
        if record.get(f"stack_clean_{arm}") is not True:
            problems.append(f"stack_clean_{arm}: the {arm} tree was not recorded clean")
        if not re.fullmatch(r"[0-9a-f]{64}", str(record.get(f"registry_{arm}_sha"))):
            problems.append(f"registry_{arm}_sha missing")
        for venv in VENVS:
            got = ((record.get("venvs") or {}).get(arm) or {}).get(venv) or {}
            for pkg in VENV_PACKAGES:
                if not got.get(pkg):
                    problems.append(f"venvs.{arm}.{venv}.{pkg} missing")
                elif str(got[pkg]).startswith(AMBIGUOUS):
                    problems.append(f"venvs.{arm}.{venv}.{pkg} {got[pkg]}")
            for pkg in ("mlx", "mlx-metal"):
                if got.get(pkg) and got[pkg] != expected["mlx"]:
                    problems.append(f"venvs.{arm}.{venv}.{pkg} {got[pkg]} != {expected['mlx']}")
    heads = [record.get(f"stack_head_{a}") for a in have]
    if len(set(heads)) != len(heads):
        problems.append("two arms share a stack head (each arm is its own commit)")
    for key in ("uv_lock_sha256", "bench_lock_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(record.get(key))):
            problems.append(f"{key} missing")
    return problems


def kv_arm_commit_problems(record, arm, root, entry):
    """The live arm worktree (T3 §4 arms as commits, C218): N16 is the recorded base; a TQ4 arm is the base plus ONE commit that
    changes exactly `main_models.yaml` (content only) whose text is the base's with the KV delta (`kv_registry_delta_problems`)."""
    root = Path(root)
    base = record.get(f"stack_head_{KV_REF}")
    try:
        own = (root / REGISTRY).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"{arm}: {REGISTRY} unreadable ({type(exc).__name__})"]
    if arm == KV_REF:
        return [f"{arm}: {p}" for p in kv_registry_problems(own, entry, arm)]
    head = _git(root, "rev-parse", "HEAD")
    problems = []
    if _git(root, "rev-parse", "HEAD^") != base or _git(root, "rev-list", "--count", f"{base}..{head}") != "1":
        problems.append(f"{arm}: HEAD is not the {KV_REF} commit {str(base)[:12]} plus exactly one commit")
    raw = subprocess.run(["git", "-C", str(root), "diff", "--raw", "--no-renames", "-z", str(base), head],
                         capture_output=True, text=True, timeout=60).stdout.split("\0")
    changed = {path: meta for meta, path in zip(raw[0::2], raw[1::2]) if meta.startswith(":")}
    if set(changed) != {REGISTRY}:
        problems.append(f"{arm}: the arm commit changes {sorted(changed)}, not exactly [{REGISTRY!r}]")
    for path, meta in changed.items():
        old_mode, new_mode, _, _, status = meta[1:].split()
        if status != "M" or old_mode != new_mode or new_mode != "100644":
            problems.append(f"{path}: status {status} mode {old_mode} -> {new_mode} (a content-only change of a regular file)")
    base_text = subprocess.run(["git", "-C", str(root), "show", f"{base}:{REGISTRY}"], capture_output=True,
                               timeout=60).stdout.decode("utf-8", errors="replace")
    return problems + kv_registry_delta_problems(base_text, own, entry, KV_REF, arm)


def kv_pair_commit_problems(ref_root, test_root, pair, entry):
    """Two KV arm worktrees without a frozen record (the Wave 2 freeze): the N16 base is the reference's HEAD (pair from N16) or
    its parent (V vs X: siblings on the base); every TQ4 arm is that base plus one registry commit with the KV delta; the two arms'
    registries differ by exactly the KV delta."""
    ref, test = check_kv_pair(*pair)
    roots = {ref: Path(ref_root), test: Path(test_root)}
    base = _git(roots[ref], "rev-parse", "HEAD" if ref == KV_REF else "HEAD^")
    problems = []
    for arm in (ref, test):
        problems += kv_arm_commit_problems({f"stack_head_{KV_REF}": base}, arm, roots[arm], entry)
    try:
        texts = {arm: (roots[arm] / REGISTRY).read_bytes().decode("utf-8") for arm in (ref, test)}
    except (OSError, UnicodeDecodeError) as exc:
        return problems + [f"{REGISTRY} unreadable ({type(exc).__name__})"]
    return problems + kv_registry_delta_problems(texts[ref], texts[test], entry, ref, test)


def kv_arm_problems(record, arm, root):
    """The live worktree of one KV arm against the record (heads, cleanliness, submodules, registry sha, locks, venvs)."""
    state, want = arm_state(root), build_pins(record, arm)
    return [f"{arm} worktree {k}: {state.get(k)!r} != recorded {want.get(k)!r}" for k in want if state.get(k) != want.get(k)]


def load_m76_ids(repo, text=None):
    from bench import m76_ids

    return m76_ids.load(repo, text)


def _kv_selection(ids, axis, block, smoke, tier):
    ax = ids["axes"][axis]
    if tier == 2:
        if axis not in KV_TIERED_AXES:
            raise ValueError("only math500 and longctx have a tier 2")
        if smoke or not isinstance(ax.get("tier2"), dict):
            raise ValueError(f"{axis} has no tier 2 in m76/ids.json (a one-look plan) or a tier-2 smoke was asked")
        return list(ax["tier2"][f"block{block}"])
    return list(ax["smoke" if smoke else f"block{block}"])


def plan_leg_kv(repo, axis, arm, block, smoke=False, results_root=None, workdir=None, reviewed_head=None, production_ref=None,
                build="s3", tier=1, certified_by=None, stage=None, part=None):
    """B3 / B5: one KV-lever Wave 1 leg from `benchmark/results/m76/ids.json` (the planned membership, seeds, requests).
    S31-P13 `stage=4`: the same items, seeds and argv under the stage-4 names (`m76-st4-…`); its build is s4, its arms the
    stage-4 pair; no M1 leg (the stage-keyed ruling). S32-P5 part 2: the same under `m76-st4p2-…`, the arms (n16, v)."""
    from bench import m76_ids

    repo = Path(repo)
    st = identity(stage, part)
    check_kv_build(build)
    check_arm("kv", arm)
    if not st.default:
        check_stage_build(st, build)
        if arm not in st.pair:
            raise ValueError(f"{st.label} runs the arms {list(st.pair)}, not {arm!r}")
        if axis in st.w1_dropped:
            raise ValueError(f"{st.label} plans no {axis} leg: {st.w1_dropped[axis]}")
    ids = load_m76_ids(repo)
    entry = ids["entry"]
    tune = kv_tune(arm, block, smoke, tier, axis=axis, stage=st)
    if axis == "m1":
        if tier != 1:
            raise ValueError("an m1 leg has no tier")
        if not workdir or not reviewed_head or not production_ref:
            raise ValueError("an m1 leg needs the workdir, the frozen build's reviewed head and its production ref")
        if arm != KV_REF and not certified_by:
            raise ValueError(f"the {arm} m1 leg binds qualify to its stage-2 record (--certified-by, M76 B2)")
        if arm == KV_REF and certified_by:
            raise ValueError(f"the {KV_REF} m1 leg has no KV delta to certify (no --certified-by)")
        out_dir = kv_m1_out_dir(workdir, tune, build)
        fork = repo / "src" / "mlx-vlm"
        argv = [str(repo / ".venv" / "bin" / "python"), str(fork / "dev" / "p369_phase2" / "qualify.py"),
                "--stack-root", str(repo), "--fork-root", str(fork), "--out", str(out_dir),
                "--reviewed-head", reviewed_head, "--entry", entry, "--predictor", "on", "--production-ref", production_ref]
        if arm != KV_REF:
            argv += ["--kv-arm", "--certified-by", str(certified_by)]
        return dict(axis=axis, arm=arm, block=block, smoke=smoke, tier=tier, tune=tune, entry=entry, kind="qualify",
                    cwd=str(repo), out_dir=out_dir, rows_path=None, planned=[], row_key=None, expected_requests=0,
                    expected_extra=0, seeds={}, stem=None, lever="kv", driver_argv=argv)
    if axis not in ids["axes"]:
        raise ValueError(f"unknown axis {axis!r}")
    if tier != 1 and axis not in KV_TIERED_AXES:
        raise ValueError("only math500 and longctx have a tier 2")
    results = Path(results_root) if results_root else repo / "benchmark" / "results"
    out_dir = results / entry
    py = str(repo / ".venv-bench" / "bin" / "python")
    leg = dict(axis=axis, arm=arm, block=block, smoke=smoke, tier=tier, tune=tune, entry=entry, cwd=str(repo),
               results_dir=out_dir, lever="kv", **st.fields)
    if axis == "longctx":
        lc = ids["axes"]["longctx"]
        problems = m76_ids.budget_problems(lc)
        if problems:  # B5: every item's prompt bound + resolved budget checked offline before the leg
            raise ValueError("A5 token budget: " + "; ".join(problems)[:600])
        by_id = {i["id"]: i for i in lc["items"] + lc["smoke_items"]}
        items = [by_id[i] for i in _kv_selection(ids, axis, block, smoke, tier)]
        argvs, rows = [], {}
        for it in items:
            tag = f"{tune}.{it['id']}"
            head = ["--model", entry, "--grid", str(it["rung"]), "--samples", "1"]
            # deployed sampling verbatim: the server resolves max_tokens = min(deployed, 262,144 − prompt tokens); the item's
            # frozen prompt tokens / resolved budget (`m76_ids`) are what B8 checks each row against (erratum v1.2)
            tail = ["--sampling-profile", "deployed", "--out-tag", tag, "--task-seed-base", str(it["task_seed"]),
                    "--request-seed-base", str(it["request_seed"])]
            if it["task"] == "retrieval":
                argvs.append([py, "-m", "bench.run_retrieval", *head, *tail])
                rows[it["id"]] = out_dir / f"retrieval.{tag}.json"
            else:
                argvs.append([py, "-m", "bench.run_reasoning", *head, "--chain-len", str(lc["chain_len"]), *tail])
                rows[it["id"]] = out_dir / f"reasoning.{tag}.partial.jsonl"
        leg.update(driver_argv=argvs[0] if argvs else [], driver_argvs=argvs, cwd=str(repo / "benchmark"),
                   rows_path=None, rows_paths=rows, items={i["id"]: i for i in items}, planned=[i["id"] for i in items],
                   row_key="id", expected_requests=2 * len(items), expected_extra=len(items),
                   seeds={i["id"]: {"sampler_seed": m76_ids.row_sampler_seed(i)} for i in items},
                   budget=lc["budget"], stems=[f"retrieval.{tune}", f"reasoning.{tune}"], stem=f"longctx.{tune}",
                   kind="longctx")
        return leg
    sel = _kv_selection(ids, axis, block, smoke, tier)
    if axis in ("math500", "cjudge"):
        stem = f"{axis}.{tune}"
        leg.update(
            driver_argv=[py, str(repo / "benchmark" / "run.py"), "generate", "--models", entry, "--benches", axis,
                         "--limit", f"{axis}=0", "--ids", f"{axis}=" + ":".join(sel), "--sampling-profile", "deployed",
                         "--tune", tune, "--order", "roundrobin", "--seed", "0", "--seed-base", "0", "--samples", "1"],
            rows_path=out_dir / f"{stem}.jsonl", planned=list(sel), row_key="id", expected_requests=len(sel),
            expected_extra=0, seeds={i: {"sampler_seed": sample_seed(i, 0, base=0), "sample": 0, "seed_base": 0} for i in sel},
        )
    elif axis == "vision":
        stem = f"vision_gate.{tune}"
        leg.update(
            driver_argv=[py, str(repo / "benchmark" / "vision_gate.py"), "--model", entry, "--ids", ":".join(sel),
                         "--out", str(out_dir / f"{stem}.jsonl")],
            rows_path=out_dir / f"{stem}.jsonl", planned=list(sel), row_key="id", expected_requests=2 * len(sel),
            expected_extra=0, seeds={i: {"seed": sample_seed(i, 0), "turn2_seed": sample_seed(i, 1)} for i in sel},
        )
    elif axis == "reasoning":
        stem = f"reasoning.{tune}"
        tasks = list(sel)
        if tasks != list(range(tasks[0], tasks[0] + len(tasks))):
            raise ValueError(f"reasoning tasks {tasks} are not contiguous (--task-seed-base + trial)")
        leg.update(
            driver_argv=[py, "-m", "bench.run_reasoning", "--model", entry, "--grid", "128000", "--samples", str(len(tasks)),
                         "--chain-len", "4", "--sampling-profile", "deployed", "--out-tag", tune,
                         "--task-seed-base", str(tasks[0]), "--request-seed-base", str(REQUEST_SEED_BASE)],
            cwd=str(repo / "benchmark"), rows_path=out_dir / f"{stem}.partial.jsonl", planned=tasks, row_key="seed",
            expected_requests=len(tasks) + 1, expected_extra=1,
            seeds={t: {"sampler_seed": ids["axes"]["reasoning"]["request_seeds"][str(t)]} for t in tasks},
        )
    else:
        raise ValueError(f"axis {axis!r} has no Wave-1 leg")
    leg["stem"] = stem
    leg["kind"] = {"math500": "rows", "cjudge": "rows"}.get(axis, axis)
    return leg


# ===================================================================================================== M76 stage 4: run identities
# S31-P13 / S32-P5: three run identities, ONE descriptor table (`IDENTITIES`) every producer and consumer reads — stage 3 (no
# `--stage` / `--stage 3`: byte-for-byte as before), stage 4 part 1 (`--stage 4` / `--part 1`: V − X; its A8 V − X under C404) and
# stage 4 part 2 (`--stage 4 --part 2`: V − N16). Every identity-dependent value (pair, tag, names, namespaces, scratch, build, arm
# sources, frozen record, v8 binding, shipped-entry re-check, noise-floor shape, typed foreign inputs) is a field of it; the
# per-stage dicts after it (`STAGE_*`, key 4 = part 1) are views kept for the part-1 callers.
KV_STAGES = (3, 4)
KV_PARTS = (1, 2)
DEFAULT_STAGE = 3
STAGE4_V_MODE = "m72_v1"                                  # V = X with `tq4_attention: m72_v1`
SHIPPED_BRANCH = "main"                                   # "shipped" = the commit `refs/heads/main` points to (never redefined)
KIND_ST4_WAVE1 = "m76_st4_wave1_frozen"                   # the stage-4 Wave 1 frozen record (`p426_freeze st4-wave1`, both parts)
# S32-P5 constraint 13: every identity's panel namespace, the one source the standalone hooks (`bench.modelnames`,
# `bench.piicheck`, run as `python -I <file>.py`) also read; {identity key: namespace below `m76/`}.
PANEL_NS_FILE = Path(__file__).with_name("m76_panel_ns.json")
PANEL_NS = json.loads(PANEL_NS_FILE.read_text(encoding="utf-8"))
ARM_SOURCE_PREFIX = "m76-st4"                             # `$STACK_WORKDIR/worktrees/m76-st4-<arm>`: the stage-4 arm sources


class Identity:
    """One run identity (a singleton of `IDENTITIES`; compared by identity). `record` = the identity fields a new record carries;
    `pair` = the Wave 1 / tg1 pair (stage 3 (n16, x), S23-P49; S32-P5 P1: every identity's gate, `check_stage_pair`); `tg2_pair` = the
    A8 (tg2) pair (None: no tg2); `ns` = the namespaces below `benchmark/results/m76/` (`readout` "" = m76/ itself); the scratch
    roots are relative to `$STACK_WORKDIR`; `foreign` = the typed foreign inputs {role: identity key} (constraint 7)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __repr__(self):
        return f"Identity({self.key})"

    def __reduce__(self):
        return (identity_by_key, (self.key,))

    @property
    def tune_ns(self):
        """The tune / leg-name prefix: `m76` | `m76-<tag>`."""
        return KV_NS if self.tag is None else f"{KV_NS}-{self.tag}"

    @property
    def fields(self):
        return dict(self.record)

    @property
    def default(self):
        return self.tag is None


ST3 = Identity(
    key="st3", stage=3, part=None, label="stage 3", hyph="stage-3", record={}, tag=None, build=None, pair=("n16", "x"),
    tg2_pair=("n16", "x"), record_arms=None, w1_dropped={}, worktree_prefix=None,
    ns=dict(wave1="wave1", wave2="wave2", panel=PANEL_NS["st3"], readout=""), tg2_ns="wave2.tg2",
    scratch="m76/p426", wave2_scratch="m76/p426", rehearsal_scratch="m76/p426/rehearsal",
    tg2_scratch="m76/p426", tg2_rehearsal_scratch="m76/p426/rehearsal.tg2", review_scratch="m76/p426/review",
    v8_binds_wave1=False, shipped_recheck=None, noise_key="n16_within", foreign={})
ST4 = Identity(
    key="st4", stage=4, part=1, label="stage 4", hyph="stage-4", record={"stage": 4}, tag="st4", build="s4", pair=("x", "v"),
    tg2_pair=("x", "v"), record_arms=("n16", "x", "v"),
    w1_dropped={"m1": "S31-P13 (as C352): M1 dropped from stage 4 (stage 1's matrix certifies memory)"},
    worktree_prefix=ARM_SOURCE_PREFIX, ns=dict(wave1="wave1.st4", wave2="wave2.st4", panel=PANEL_NS["st4"], readout="st4"),
    tg2_ns="wave2.tg2.st4", scratch="m76/p426/st4", wave2_scratch="m76/p426/st4/wave2",
    rehearsal_scratch="m76/p426/rehearsal/st4", tg2_scratch="m76/p426/st4", tg2_rehearsal_scratch="m76/p426/rehearsal.tg2/st4",
    review_scratch="m76/p426/st4/review", v8_binds_wave1=True, shipped_recheck="x", noise_key="reference_within", foreign={})
ST4P2 = Identity(
    key="st4p2", stage=4, part=2, label="stage 4 part 2", hyph="stage-4 part-2", record={"stage": 4, "part": 2}, tag="st4p2",
    build="s4", pair=("n16", "v"), tg2_pair=None, record_arms=("n16", "x", "v"),
    w1_dropped={"m1": "S32-P5 (as part 1, C352): M1 dropped from stage 4 part 2 (stage 1's matrix certifies memory)"},
    worktree_prefix=ARM_SOURCE_PREFIX,
    ns=dict(wave1="wave1.st4p2", wave2="wave2.st4p2", panel=PANEL_NS["st4p2"], readout="st4p2"), tg2_ns=None,
    scratch="m76/p426/st4p2", wave2_scratch="m76/p426/st4p2/wave2", rehearsal_scratch="m76/p426/rehearsal/st4p2",
    tg2_scratch=None, tg2_rehearsal_scratch=None, review_scratch="m76/p426/st4p2/review", v8_binds_wave1=True,
    shipped_recheck="n16_v", noise_key="reference_within",
    foreign={"part1_frozen": "st4", "part1_signals": "st4",                 # constraint 7: the two part-1 inputs, and
             "part1_tg1_v8": "st4"})                                          # S32-P20 item 9 (D3): the tg1 v8's probe identity
IDENTITIES = {i.key: i for i in (ST3, ST4, ST4P2)}
if set(PANEL_NS) != set(IDENTITIES) or len(set(PANEL_NS.values())) != len(PANEL_NS):
    raise RuntimeError(f"{PANEL_NS_FILE.name}: {PANEL_NS!r} is not one distinct panel namespace per identity {sorted(IDENTITIES)}")
ARM_SOURCE = Identity(key="arm-source", stage=4, part=None, label="the stage-4 arm sources", hyph="stage-4", tag=None)
PART1_SIGNALS_REL = Path("benchmark") / "results" / "m76" / "st4" / "SIGNALS.json"   # constraint 8: part 2's typed foreign input


def identity_by_key(key):
    if key not in IDENTITIES:
        raise ValueError(f"identity {key!r} not in {sorted(IDENTITIES)}")
    return IDENTITIES[key]


def check_stage(stage):
    if isinstance(stage, bool) or stage not in KV_STAGES:
        raise ValueError(f"stage {stage!r} not in {KV_STAGES}")
    return stage


def check_part(stage, part):
    """`--part` (1 | 2) is valid only with `--stage 4`; None = absent (part 1 under stage 4)."""
    if part is None:
        return None
    if isinstance(part, bool) or part not in KV_PARTS:
        raise ValueError(f"part {part!r} not in {KV_PARTS}")
    if stage != 4:
        raise ValueError("--part is valid only with --stage 4 (stage 4 has parts 1 and 2)")
    return part


def identity(stage=None, part=None):
    """The run identity of (`stage`, `part`): stage absent / 3 → stage 3; stage 4 with part absent / 1 → part 1; stage 4 part 2 →
    part 2. `stage` may already be an `Identity` (then `part` is absent or the identity's own). ValueError otherwise."""
    if isinstance(stage, Identity):
        if stage not in IDENTITIES.values():
            raise ValueError(f"{stage!r} is not a run identity")
        if part is not None and not (stage.stage == 4 and check_part(4, part) == stage.part):
            raise ValueError(f"part {part!r} contradicts the identity {stage.label}")
        return stage
    st = DEFAULT_STAGE if stage is None else check_stage(stage)
    if check_part(st if stage is not None else None, part) == 2:
        return ST4P2
    return ST3 if st == DEFAULT_STAGE else ST4


def identity_args(idn):
    """The CLI flags of an identity: [] | `--stage 4` | `--stage 4 --part 2`."""
    idn = identity(idn)
    return [] if idn.default else ["--stage", str(idn.stage)] + (["--part", str(idn.part)] if idn.part != 1 else [])


def identity_kw(idn):
    """The `stage=` keyword of the stage-aware helpers: {} (stage 3, the calls exactly as before) | {"stage": <Identity>}."""
    return {} if identity(idn).default else {"stage": identity(idn)}


# the per-stage views (key 4 = part 1), unchanged for the part-1 callers
STAGE_TAG = {4: ST4.tag}
STAGE_BUILD = {4: ST4.build}
STAGE_PAIR = {4: ST4.pair}
STAGE_RECORD_ARMS = {4: ST4.record_arms}
STAGE_W1_DROPPED = {4: dict(ST4.w1_dropped)}
STAGE_WORKTREE_PREFIX = {4: ST4.worktree_prefix}
STAGE_NS = {3: dict(ST3.ns), 4: dict(ST4.ns)}


def stage_of_record(doc):
    """A record's stage: its `stage` field, absent = 3 (every record before S31-P13 is stage 3); ValueError when malformed."""
    return identity_of_record(doc).stage


def identity_of_record(doc):
    """A record's identity: no `stage` = stage 3; `stage: 4` without `part` = part 1 (its bytes as written); `{stage: 4, part: 2}`
    = part 2. ValueError when malformed (a stage other than 4, a part other than 2, a part without stage 4)."""
    if not isinstance(doc, dict) or ("stage" not in doc and "part" not in doc):
        return ST3
    if "stage" not in doc:
        raise ValueError(f"record part {doc.get('part')!r} without `stage: 4` (only a stage-4 part-2 record carries `part`)")
    st = doc["stage"]
    if isinstance(st, bool) or st not in KV_STAGES or st == DEFAULT_STAGE:
        raise ValueError(f"record stage {st!r} is not 4 (a stage-3 record carries no `stage` field)")
    if "part" not in doc:
        return ST4
    part = doc["part"]
    if isinstance(part, bool) or part != 2:
        raise ValueError(f"record part {part!r} is not 2 (a part-1 record carries no `part` field)")
    return ST4P2


def record_identity_problems(doc, idn, what="record"):
    """[] when `doc` is a record of identity `idn`; else the refusal (identities never mix)."""
    idn = identity(idn)
    try:
        got = identity_of_record(doc)
    except ValueError as exc:
        return [f"{what}: {exc}"]
    return [] if got is idn else [f"{what} is a {got.hyph} record, the consumer is {idn.label} (stages never mix)"]


def record_stage_problems(doc, stage, what="record", part=None):
    """[] when `doc` is a record of (`stage`, `part`); else the refusal (a stage-3 record in a stage-4 consumer, a part-2 record
    in a part-1 consumer, or the reverse)."""
    return record_identity_problems(doc, identity(stage, part), what)


def stage_fields(stage, part=None):
    """The fields a new record of the identity carries: none (stage 3), `{stage: 4}` (part 1), `{stage: 4, part: 2}` (part 2)."""
    return identity(stage, part).fields


def check_stage_build(stage, build, part=None):
    want = identity(stage, part).build
    if want is not None and build != want:
        raise ValueError(f"stage {identity(stage, part).stage} runs on build {want}, not {build!r}")
    return build


def check_stage_pair(stage, ref, test, part=None):
    """Stage 4 part 1: exactly (x, v); part 2: exactly (n16, v); stage 3: exactly (n16, x) (S32-P5 P1: never V)."""
    idn = identity(stage, part)
    if (ref, test) != idn.pair:
        r, t = idn.pair
        raise ValueError(f"{idn.label} runs the pair {r},{t} only (reference {r.upper()}, treatment {t.upper()}), "
                         f"not {ref},{test}")
    return check_kv_pair(ref, test)


def check_tg2_identity_pair(idn, arms):
    """The tg2 (A8) pair of an identity: stage 3 exactly (n16, x), part 1 exactly (x, v) (C404), part 2 none; ValueError else."""
    idn = identity(idn)
    if idn.tg2_pair is None:
        raise ValueError(f"{idn.label} runs no tg2 legs (C404: A8 is V − X only, under stage 4 part 1)")
    if tuple(arms or ()) != idn.tg2_pair:
        r, t = idn.tg2_pair
        raise ValueError(f"the tg2 legs of {idn.label} run the pair {r},{t} only ({r.upper()} reference, {t.upper()} "
                         f"treatment), not {','.join(arms or ()) or 'none'}")
    return idn.tg2_pair


def stage_tune_ns(stage, part=None):
    """The tune / leg-name prefix: `m76` (stage 3), `m76-st4` (part 1), `m76-st4p2` (part 2)."""
    return identity(stage, part).tune_ns


def stage_ns(stage, what, part=None):
    """The directory below `benchmark/results/m76/` of `what` (wave1 / wave2 / panel / readout / tg2) for the identity."""
    idn = identity(stage, part)
    if what == "tg2":
        if idn.tg2_ns is None:
            raise ValueError(f"{idn.label} has no tg2 namespace (C404)")
        return idn.tg2_ns
    return idn.ns[what]


def stage_results(stage, what, part=None):
    """The repo-relative path `benchmark/results/m76/<namespace>` of `what` for the identity."""
    ns = stage_ns(stage, what, part)
    return M76_RESULTS / ns if ns else M76_RESULTS


def stage_readout(stage, name, part=None):
    """`benchmark/results/m76/<name>` | `…/m76/st4/<name>` | `…/m76/st4p2/<name>`: B8.json, B8-A8.json, SIGNALS.{md,json}."""
    return stage_results(stage, "readout", part) / name


def kv_wave2_scratch(stage=None, part=None):
    """The Wave 2 (tg1) out-base root below `$STACK_WORKDIR`: `m76/p426` | `m76/p426/st4/wave2` | `m76/p426/st4p2/wave2`."""
    return identity(stage, part).wave2_scratch


def kv_rehearsal_scratch(stage=None, part=None):
    """The tg1 rehearsal scratch: `m76/p426/rehearsal` | `…/rehearsal/st4` | `…/rehearsal/st4p2` — inside the chain's own
    rehearsal root (`run_tg1_chain.py` writes a KV rehearsal only below `m76/p426/rehearsal/`), its last component the tag."""
    return identity(stage, part).rehearsal_scratch


def kv_tg2_scratch(stage=None, part=None):
    """The tg2 out-base root: `m76/p426` (stage 3) | `m76/p426/st4` (part 1, C404); ValueError for part 2 (no tg2)."""
    idn = identity(stage, part)
    if idn.tg2_scratch is None:
        raise ValueError(f"{idn.label} runs no tg2 legs (C404)")
    return idn.tg2_scratch


def kv_tg2_rehearsal_scratch(stage=None, part=None):
    """The tg2 rehearsal scratch: `m76/p426/rehearsal.tg2` | (part 1) `m76/p426/rehearsal.tg2/st4` (the tg2 chain's root)."""
    idn = identity(stage, part)
    if idn.tg2_rehearsal_scratch is None:
        raise ValueError(f"{idn.label} runs no tg2 legs (C404)")
    return idn.tg2_rehearsal_scratch


def kv_review_scratch(stage=None, part=None):
    """The harvest's local review files: `m76/p426/review` | `m76/p426/st4/review` | `m76/p426/st4p2/review`."""
    return identity(stage, part).review_scratch


def tg1_leg_name(arm, session, stage=None, part=None):
    """`tg1-m76-<arm>-<session>` | `tg1-m76-st4-<arm>-<session>` | `tg1-m76-st4p2-<arm>-<session>`."""
    return f"tg1-{stage_tune_ns(stage, part)}-{arm}-{session}"


def tg1_rehearsal_name(role, stage=None, part=None):
    """`tg1-m76-rehearsal-<role>` | `tg1-m76-st4-rehearsal-<role>` | `tg1-m76-st4p2-rehearsal-<role>`."""
    return f"tg1-{stage_tune_ns(stage, part)}-rehearsal-{role}"


def tg2_leg_name(arm, leg, stage=None, part=None):
    """`tg2-m76-<arm>-<leg>` (stage 3) | `tg2-m76-st4-<arm>-<leg>` (part 1, C404); part 2 has no tg2 legs."""
    idn = identity(stage, part)
    if idn.tg2_pair is None:
        raise ValueError(f"{idn.label} runs no tg2 legs (C404)")
    return f"tg2-{idn.tune_ns}-{arm}-{leg}"


def tg2_rehearsal_name(arm, rehearsal, stage=None, part=None):
    """`tg2-m76[-st4]-<arm>-rehearsal-<r>` (R2 on the treatment, R3 on the reference)."""
    return tg2_leg_name(arm, f"rehearsal-{rehearsal}", stage, part)


A7_ATTEMPT_LEGS = ("pilot", "s1", "s2", "s3", "reload")


def tg1_attempt_re(stage=None, part=None, arms=None):
    """The A7 attempt names of an identity's pair: `^tg1-<tune ns>-(<ref>|<test>)-(pilot|s1|s2|s3|reload)\\.a(\\d+)$`."""
    idn = identity(stage, part)
    arms = arms or idn.pair or tuple(KV_ARMS)
    return re.compile(rf"^tg1-{re.escape(idn.tune_ns)}-({'|'.join(arms)})-({'|'.join(A7_ATTEMPT_LEGS)})\.a(\d+)$")


_NAME_TAGS = sorted((i.tag for i in IDENTITIES.values() if i.tag), key=len, reverse=True)
_NAME_ID_RE = re.compile(rf"(?:^|[-_./]){KV_NS}-({'|'.join(map(re.escape, _NAME_TAGS))})-")


def identity_of_name(name):
    """The identity a leg / attempt / tune name belongs to: the `m76-<tag>-` component (whole components only: `m76-st4-`
    never matches `m76-st4p2-`, nor the reverse), else stage 3."""
    m = _NAME_ID_RE.search(str(name))
    return ST3 if m is None else next(i for i in IDENTITIES.values() if i.tag == m.group(1))


def stage_of_name(name):
    """The stage a leg / attempt / tune name belongs to (4 for both stage-4 parts; `identity_of_name` tells them apart)."""
    return identity_of_name(name).stage


RESULTS_ROOT_PARTS = ("benchmark", "results")              # a checkout's results root (rows: `<entry>/`; M76: `m76/`)
NS_IDENTITY = {ns: i for i in IDENTITIES.values() for ns in (*i.ns.values(), i.tg2_ns) if ns}   # {namespace below m76/: identity}
STAGE_NS_OF = {ns: i.stage for ns, i in NS_IDENTITY.items()}


def _workdir_root(workdir=None):
    """The resolved `$STACK_WORKDIR` (`workdir` when given, else the configured one), or None when none is configured."""
    if workdir is None:
        from bench import paths

        try:
            workdir = paths.resolve_stack_workdir(required=False)      # read-only: the value classifies, nothing is written
        except Exception:  # noqa: BLE001 — an unreadable machine config: no workdir root (the path is then unrooted)
            workdir = None
    if workdir in (None, ""):
        return None
    try:
        return Path(workdir).resolve().parts
    except (OSError, RuntimeError):
        return Path(workdir).parts


def _below_results(rest):
    """The identity of a path below a checkout's `benchmark/results/`: `m76/<ns>` by the exact mapped namespace
    (`NS_IDENTITY`; anything else below `m76/` is stage 3's); `<entry>/<name>` (rows) by the name directly below the entry."""
    if rest[:1] == (KV_NS,):
        return NS_IDENTITY.get(rest[1], ST3) if len(rest) > 1 else ST3
    return identity_of_name(rest[1]) if len(rest) > 1 else ST3


def _below_workdir(rest):
    """The identity of a path below `$STACK_WORKDIR`: `m76/p426/<tag>/…`, `m76/p426/rehearsal/<tag>/…` and
    `m76/p426/rehearsal.tg2/<tag>/…` are the tag's identity (the rest of `m76/p426/` stage 3's); `worktrees/m76-st4-<arm>/…`
    is an arm source (`ARM_SOURCE`: either stage-4 part, never an artifact identity; any other worktree stage 3's); None
    elsewhere (unrooted)."""
    if rest[:2] == (KV_NS, "p426"):
        r = rest[2:]
        for idn in IDENTITIES.values():
            if idn.tag and (r[:1] == (idn.tag,) or r[:2] in (("rehearsal", idn.tag), ("rehearsal.tg2", idn.tag))):
                return idn
        return ST3
    if rest[:1] == ("worktrees",) and len(rest) > 1:
        return ARM_SOURCE if rest[1].startswith(f"{ARM_SOURCE_PREFIX}-") else ST3
    return None


def path_identity(path, *, workdir=None, resolve=True):
    """The identity a path belongs to, classified ONLY relative to its root (resolved unless `resolve=False`, so a link cannot
    cross; nothing above a root counts): the deepest `benchmark/results/` of a checkout (`_below_results`) or the
    `$STACK_WORKDIR` (`workdir`, default the configured one; `_below_workdir`), whichever root lies deeper. A path under no
    root is stage 3's; a stage-4 worktree is `ARM_SOURCE`."""
    p = Path(path)
    if resolve:
        try:
            p = p.resolve()
        except (OSError, RuntimeError):
            pass
    parts = p.parts
    found = []                                                        # (root end index, identity)
    n = len(RESULTS_ROOT_PARTS)
    for i in range(len(parts) - n + 1):
        if parts[i:i + n] == RESULTS_ROOT_PARTS:
            found.append((i + n, _below_results(parts[i + n:])))
    wd = _workdir_root(workdir)
    if wd and parts[:len(wd)] == wd:
        idn = _below_workdir(parts[len(wd):])
        if idn is not None:
            found.append((len(wd), idn))
    return max(found, key=lambda t: t[0])[1] if found else ST3


def path_stage(path, *, workdir=None, resolve=True):
    """The stage a path belongs to (`path_identity`'s stage; an arm-source worktree is stage 4's)."""
    return path_identity(path, workdir=workdir, resolve=resolve).stage


def identity_path_problems(idn, path, what="path", *, workdir=None, resolve=True):
    """[] when `path` resolves into identity `idn`'s namespace (an arm-source worktree: into every identity whose arm sources
    they are, constraint 3); else the refusal (never an overwrite of another identity)."""
    idn = identity(idn)
    got = path_identity(path, workdir=workdir, resolve=resolve)
    if got is idn or (got is ARM_SOURCE and idn.worktree_prefix == ARM_SOURCE_PREFIX):
        return []
    return [f"{what} {Path(path).name} resolves into the {got.hyph} namespace, not {idn.label}'s (stages never mix)"]


def stage_path_problems(stage, path, what="path", *, workdir=None, resolve=True, part=None):
    """[] when `path` resolves into the identity's namespace; else the refusal (never an overwrite of another identity)."""
    return identity_path_problems(identity(stage, part), path, what, workdir=workdir, resolve=resolve)


def check_stage_path(stage, path, what="path", *, workdir=None, part=None):
    problems = stage_path_problems(stage, path, what, workdir=workdir, part=part)
    if problems:
        raise ValueError(problems[0])
    return path


def stage_worktree_name(arm, stage, part=None):
    idn = identity(stage, part)
    if idn.worktree_prefix is None:
        raise ValueError(f"{idn.label} has no canonical arm worktrees")
    return f"{idn.worktree_prefix}-{arm}"


def stage_worktree_problems(stage, roots, workdir=None, part=None):
    """A stage-4 producer's arm worktrees ({arm: root}) are exactly the descriptor's arm sources
    `$STACK_WORKDIR/worktrees/m76-st4-<arm>` (both parts, constraint 3; resolved; `workdir` default the configured one); []
    under stage 3 or when every one is."""
    idn = identity(stage, part)
    if idn.worktree_prefix is None:
        return []
    wd = _workdir_root(workdir)
    if not wd:
        return [f"stage {idn.stage}: $STACK_WORKDIR is not configured (the stage-{idn.stage} worktrees lie under "
                "$STACK_WORKDIR/worktrees/)"]
    parent = Path(*wd) / "worktrees"
    problems = []
    for arm, root in sorted(roots.items()):
        want = parent / stage_worktree_name(arm, idn)
        try:
            got = Path(root).resolve()
        except (OSError, RuntimeError):
            got = Path(root)
        if got != want:
            problems.append(f"the {arm} worktree {got.name} is not $STACK_WORKDIR/worktrees/{want.name} (the stage-{idn.stage} "
                            "worktrees; refused before any leg)")
    return problems

# ---------------------------------------------------------------------------------------- the stage-4 freeze (constraint 1)
def canonical_entry(text, entry):
    """The registry entry `entry` of `text`, parsed (comments excluded)."""
    from bench.p426_leg import _models

    e = _models(text)[0].get(entry)
    if e is None:
        raise ValueError(f"{entry}: missing from the registry")
    return e


def canonical_entry_sha256(text, entry):
    """sha256 of the parsed entry as canonical JSON (sorted keys, no whitespace): every key, the KV keys included."""
    return hashlib.sha256(json.dumps(canonical_entry(text, entry), sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def _git_bytes(root, *args):
    run = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=60)
    return run.stdout if run.returncode == 0 else None


def registry_at(root, commit):
    """`main_models.yaml` at `commit` (`git show` in `root`), None when unreadable."""
    data = _git_bytes(root, "show", f"{commit}:{REGISTRY}")
    return None if data is None else data.decode("utf-8", errors="replace")


def gitlinks_at(root, commit):
    """{mlx_vlm, mlx_serve} gitlinks of `commit` (`git ls-tree`), None values when absent."""
    out = {"mlx_vlm": None, "mlx_serve": None}
    data = _git_bytes(root, "ls-tree", str(commit), "src/mlx-vlm", "src/mlx-serve")
    for line in (data or b"").decode("utf-8", errors="replace").splitlines():
        meta, _, rel = line.partition("\t")
        key = {"src/mlx-vlm": "mlx_vlm", "src/mlx-serve": "mlx_serve"}.get(rel)
        if key and len(meta.split()) == 3:
            out[key] = meta.split()[2]
    return out


def st4_base_problems(base_text, shipped_text, entry):
    """The N16 base = the shipped `main` registry with ONLY `entry`'s `kv_bits` set to 0 and `tq4_attention` removed: parsed
    (type-aware) and as text (the delta is only those KV lines; comments untouched)."""
    from bench.p426_leg import _models, _same

    try:
        b, b_names, b_top = _models(base_text)
        s, s_names, s_top = _models(shipped_text)
    except ValueError as exc:
        return [f"base registry: {exc}"]
    problems = []
    if not _same(b_top, s_top):
        problems.append("base: top-level registry settings differ from the shipped main's")
    if b_names != s_names:
        problems.append("base: lists different models than the shipped main")
    for name in sorted(set(b) | set(s), key=str):
        if name != entry and not _same(b.get(name), s.get(name)):
            problems.append(f"base: {name} differs from the shipped main's")
    if entry not in b or entry not in s:
        return problems + [f"base: {entry} missing from the base or the shipped registry"]
    want = {k: v for k, v in s[entry].items() if k != "tq4_attention"}
    want["kv_bits"] = 0
    if not _same(b[entry], want):
        problems.append(f"base: {entry} is not the shipped entry with only kv_bits 0 and tq4_attention removed")
    for d in difflib.ndiff(shipped_text.splitlines(), base_text.splitlines()):
        if d[:2] in ("- ", "+ ") and not _KV_LINE_RE.match(d[2:]):
            problems.append(f"base: the text delta from the shipped main changes a line that is no KV key: {d[2:].strip()!r}")
    return problems


def st4_record_problems(record, roots, entry):
    """Constraint 1 against a stage-4 Wave 1 record and the live arm worktrees ({n16, x, v: root}): the recorded shipped `main`
    commit and the canonical hash of its entry; N16 IS the base commit and the base = the shipped main + one registry commit
    (only `kv_bits: 0`, `tq4_attention` removed); X = the base + one registry commit whose entry hashes equal the shipped entry
    (every key); V = the base + one registry commit differing from X only by `tq4_attention: m72_v1`; main's gitlinks are
    build s4's pins; each worktree is `m76-st4-<arm>`."""
    from bench.p426_leg import _models, _same

    st = 4
    problems = record_stage_problems(record, st, "frozen record")
    shipped = record.get("shipped") if isinstance(record.get("shipped"), dict) else {}
    main, want_sha = shipped.get("main_commit"), shipped.get("entry_sha256")
    if not re.fullmatch(r"[0-9a-f]{40}", str(main)) or not re.fullmatch(r"[0-9a-f]{64}", str(want_sha)):
        return problems + [f"frozen record shipped {shipped!r}: the shipped main commit and its entry sha256 are required"]
    if set(roots) != set(STAGE_RECORD_ARMS[st]):
        return problems + [f"stage 4 needs the worktrees of {list(STAGE_RECORD_ARMS[st])}, got {sorted(roots)}"]
    for arm, root in sorted(roots.items()):
        if Path(root).name != stage_worktree_name(arm, st):
            problems.append(f"the {arm} worktree is {Path(root).name}, not {stage_worktree_name(arm, st)} (stage-4 worktrees)")
    n16 = Path(roots["n16"])
    base = record.get(f"stack_head_{KV_REF}")
    if _git(n16, "rev-parse", "HEAD") != base:
        problems.append(f"n16: HEAD is not the recorded base {str(base)[:12]} (N16 is the base commit itself)")
    if _git(n16, "rev-parse", f"{base}^") != main or _git(n16, "rev-list", "--count", f"{main}..{base}") != "1":
        problems.append(f"the base {str(base)[:12]} is not the shipped main {str(main)[:12]} plus exactly one commit")
    raw = subprocess.run(["git", "-C", str(n16), "diff", "--raw", "--no-renames", "-z", str(main), str(base)],
                         capture_output=True, text=True, timeout=60).stdout.split("\0")
    changed = {path: meta for meta, path in zip(raw[0::2], raw[1::2]) if meta.startswith(":")}
    if set(changed) != {REGISTRY}:
        problems.append(f"the base commit changes {sorted(changed)}, not exactly [{REGISTRY!r}]")
    shipped_text, base_text = registry_at(n16, main), registry_at(n16, base)
    if shipped_text is None or base_text is None:
        return problems + ["the shipped main's or the base's main_models.yaml cannot be read"]
    try:
        if canonical_entry_sha256(shipped_text, entry) != want_sha:
            problems.append("the recorded shipped entry sha256 is not the shipped main's entry")
    except ValueError as exc:
        return problems + [f"shipped registry: {exc}"]
    problems += st4_base_problems(base_text, shipped_text, entry)
    links, want_links = gitlinks_at(n16, main), EXPECTED_BUILDS[STAGE_BUILD[st]]
    for key in ("mlx_vlm", "mlx_serve"):
        if links.get(key) != want_links[key]:
            problems.append(f"shipped main gitlink {key} {str(links.get(key))[:12]} != build s4's pin {want_links[key][:12]}")
    texts = {}
    for arm in ("x", "v"):
        problems += kv_arm_commit_problems(record, arm, roots[arm], entry)
        try:
            texts[arm] = (Path(roots[arm]) / REGISTRY).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return problems + [f"{arm}: {REGISTRY} unreadable ({type(exc).__name__})"]
    try:
        if canonical_entry_sha256(texts["x"], entry) != want_sha:
            problems.append(f"x: the {entry} entry differs from the shipped entry (every key; the shipped entry IS X)")
        x, x_names, x_top = _models(texts["x"])
        v, v_names, v_top = _models(texts["v"])
    except ValueError as exc:
        return problems + [f"arm registry: {exc}"]
    if not _same(x_top, v_top) or x_names != v_names or any(n != entry and not _same(x.get(n), v.get(n)) for n in x_names):
        problems.append("v: the registry differs from X's outside the entry")
    if entry in x and entry in v and not _same(v[entry], dict(x[entry], tq4_attention=STAGE4_V_MODE)):
        problems.append(f"v: the {entry} entry differs from X's beyond `tq4_attention: {STAGE4_V_MODE}`")
    problems += [f"x -> v: {p}" for p in kv_registry_delta_problems(texts["x"], texts["v"], entry, "x", "v")]
    return problems


def st4_frozen_record(roots, main_root, entry, shipped_ref="main"):
    """The stage-4 Wave 1 frozen record from the live arm worktrees ({n16, x, v: root}) and the shipped `main` (resolved in
    `main_root`): the stage-3 record's fields for three arms + `stage: 4` + `shipped: {ref, main_commit, entry_sha256}`; the
    build is s4 (its expected pins, in code). "Shipped" is the commit the `main` branch points to: `shipped_ref` (default
    `main`) must resolve to exactly that commit, else refused (it cannot redefine shipped); the record names `main` and that
    commit. ValueError when either does not resolve or the shipped commit's entry cannot be read."""
    st, build = 4, STAGE_BUILD[4]
    main = _git(main_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{SHIPPED_BRANCH}^{{commit}}")
    if not re.fullmatch(r"[0-9a-f]{40}", main or ""):
        raise ValueError(f"the {SHIPPED_BRANCH} branch does not resolve to a commit in the main checkout")
    given = _git(main_root, "rev-parse", "--verify", "--quiet", f"{shipped_ref}^{{commit}}")
    if given != main:
        raise ValueError(f"--shipped-ref {shipped_ref!r} resolves to {str(given)[:12] or 'nothing'}, not the commit "
                         f"{SHIPPED_BRANCH} points to ({main[:12]}): shipped is {SHIPPED_BRANCH}")
    shipped_ref = SHIPPED_BRANCH
    text = registry_at(main_root, main)
    if text is None:
        raise ValueError(f"the shipped main {main[:12]} has no readable {REGISTRY}")
    expected = EXPECTED_BUILDS[build]
    states = {arm: arm_state(roots[arm]) for arm in STAGE_RECORD_ARMS[st]}
    record = dict(kind=KIND_ST4_WAVE1, build=build, lever="kv", stage=st, arms=list(STAGE_RECORD_ARMS[st]),
                  mlx_vlm=expected["mlx_vlm"], mlx_serve=expected["mlx_serve"], production_ref=expected["production_ref"],
                  shipped=dict(ref=shipped_ref, main_commit=main, entry_sha256=canonical_entry_sha256(text, entry)),
                  uv_lock_sha256=states[KV_REF]["uv_lock_sha256"], bench_lock_sha256=states[KV_REF]["bench_lock_sha256"],
                  venvs={arm: s["venvs"] for arm, s in states.items()})
    for arm, s in states.items():
        record.update({f"stack_head_{arm}": s["stack_head"], f"stack_clean_{arm}": s["stack_clean"],
                       f"registry_{arm}_sha": s["registry_sha"]})
    return record, states


def st4_freeze_problems(record, states, roots, entry):
    """Everything the stage-4 freeze refuses on: the record rules (`kv_record_problems`), every arm's live submodules and locks
    equal to the record / build s4's pins, and constraint 1 (`st4_record_problems`)."""
    problems = kv_record_problems(record, STAGE_BUILD[4], STAGE_RECORD_ARMS[4], stage=4)
    for arm, s in sorted(states.items()):
        for key in ("mlx_vlm", "mlx_serve"):
            if s.get(key) != record.get(key):
                problems.append(f"{arm}: submodule {key} {str(s.get(key))[:12]} != build s4's pin {str(record.get(key))[:12]}")
        for key in ("uv_lock_sha256", "bench_lock_sha256"):
            if s.get(key) != record.get(key):
                problems.append(f"{arm}: {key} differs from the base's (one lock set for every arm)")
    return problems + st4_record_problems(record, roots, entry)


# ---------------------------------------------------------------------------------------- the part-2 freeze (S32-P5 constraint 4)
def _sealed_ok(doc):
    from bench.p426_hooks import sealed_ok

    return sealed_ok(doc)


ST4P2_COPIED_SKIP = ("sha256", "created")                 # the part-1 record's own seal / stamp (the part-2 record has its own)


def st4p2_frozen_record(part1, part1_path, live=None, refresh=None):
    """The part-2 Wave 1 frozen record. S32-P20 (constraint 14): from the refreshed family's live record (`live`,
    `st4_frozen_record` of the refreshed worktrees: its commits, registry hashes, pins, locks, venvs, the shipped main) + `{stage:
    4, part: 2}`, the run pair (n16, v), `part1 = {path, sha256, heads}` (part 1's record self-hash and commits) and `refresh` (the
    proof). Without `live` (S32-P5, before the refresh): every part-1 field + the same identity / pair / `part1 = {path, sha256}`."""
    if live is None:
        body = {k: v for k, v in part1.items() if k not in ST4P2_COPIED_SKIP}
        return dict(body, **ST4P2.fields, pair=list(ST4P2.pair), part1=dict(path=str(part1_path), sha256=part1.get("sha256")))
    body = {k: v for k, v in live.items() if k not in ST4P2_COPIED_SKIP}
    heads = {arm: part1.get(f"stack_head_{arm}") for arm in ST4.record_arms}
    return dict(body, **ST4P2.fields, pair=list(ST4P2.pair),
                part1=dict(path=str(part1_path), sha256=part1.get("sha256"), heads=heads), refresh=refresh)


def st4p2_refresh_problems(record):
    """S32-P20 (constraint 14): a part-2 Wave 1 record's `refresh` proof holds for every record arm and names the record's own
    commits and part-1 binding (`part1.sha256`, `part1.heads`); [] when it does."""
    p1 = record.get("part1") if isinstance(record.get("part1"), dict) else {}
    p1_heads = p1.get("heads") if isinstance(p1.get("heads"), dict) else {}
    shipped = record.get("shipped") if isinstance(record.get("shipped"), dict) else {}
    problems = [f"record part1.heads.{arm}: missing (part 1's commit)" for arm in ST4.record_arms
                if not _HEX40.fullmatch(str(p1_heads.get(arm)))]
    problems += [f"record shipped.main_commit {shipped.get('main_commit')!r}: missing"] \
        if not _HEX40.fullmatch(str(shipped.get("main_commit"))) else []
    return problems + refresh_record_problems(
        record.get("refresh"), arms=ST4P2.record_arms,
        heads={arm: record.get(f"stack_head_{arm}") for arm in ST4P2.record_arms}, part1_sha256=p1.get("sha256"),
        part1_heads=p1_heads, sections=("wave1", "tg1"),
        plan_reference=dict(commit=p1_heads.get("v"), key=ST4.key, pair=list(ST4.pair)),
        plan_refreshed=dict(commit=record.get("stack_head_v"), key=ST4P2.key, pair=list(ST4P2.pair)),
        shipped=shipped.get("main_commit") or "")


def _short(value):
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 80 else text[:77] + "..."


def st4p2_freeze_problems(part1, live, states, roots, entry):
    """Everything the part-2 freeze refuses on (constraint 4): the part-1 record's self-hash and identity (part 1, never another
    identity's); part 1's freeze checks (`st4_freeze_problems`, unchanged) on the three live part-1 worktrees; and every field
    the part-1 freeze records — arm commits, cleanliness, registry hashes, pins, locks, venvs, the shipped main — equal between
    the part-1 record and the record the live worktrees give now (`live`, `st4_frozen_record`)."""
    if not isinstance(part1, dict):
        return ["the part-1 record is not an object"]
    problems = [] if _sealed_ok(part1) else ["the part-1 record's self-hash does not verify"]
    problems += record_identity_problems(part1, ST4, "the part-1 record")
    if part1.get("kind") != KIND_ST4_WAVE1:
        problems.append(f"the part-1 record's kind {part1.get('kind')!r} is not {KIND_ST4_WAVE1!r}")
    problems += [f"part 1's freeze check: {p}" for p in st4_freeze_problems(part1, states, roots, entry)]
    for key in sorted((set(live) | set(part1)) - set(ST4P2_COPIED_SKIP)):
        if live.get(key) != part1.get(key):
            problems.append(f"{key}: the live part-1 worktrees give {_short(live.get(key))}, the part-1 record "
                            f"{_short(part1.get(key))}")
    return problems


def shipped_recheck_problems(idn, frozen, texts, entry):
    """The identity's shipped-entry re-check from the arm registries it reads ({arm: main_models.yaml text}). Part 1 (`x`):
    X's entry hashes to `shipped.entry_sha256` and V = X + `tq4_attention: m72_v1`. Part 2 (`n16_v`, no X registry): V's entry
    with `tq4_attention: m72_exact` hashes to the shipped entry (V = the shipped X + `m72_v1`) and N16's entry is that entry
    with only `kv_bits: 0` and `tq4_attention` removed (the base). Returns {entry_sha256, <arm>_entry_sha256, problems}."""
    from bench.p426_leg import _same

    idn = identity(idn)
    shipped = frozen.get("shipped") if isinstance(frozen.get("shipped"), dict) else {}
    want = shipped.get("entry_sha256")
    problems = []
    if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
        problems.append(f"the frozen record holds no shipped entry sha256 ({want!r})")
    if idn.shipped_recheck != "n16_v":
        raise ValueError(f"{idn.label} has no n16 / v shipped re-check")
    got = None
    try:
        v, n16 = canonical_entry(texts["v"], entry), canonical_entry(texts["n16"], entry)
    except (ValueError, KeyError) as exc:
        return dict(entry_sha256=want, v_as_x_entry_sha256=got, problems=problems + [f"arm registry: {exc}"])
    x = dict(v, tq4_attention=KV_ARMS["x"]["tq4_attention"])
    got = hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()
    if v.get("tq4_attention") != STAGE4_V_MODE:
        problems.append(f"v: the {entry} entry's tq4_attention {v.get('tq4_attention')!r} is not {STAGE4_V_MODE!r}")
    if got != want:
        problems.append(f"v: the {entry} entry with `tq4_attention: m72_exact` hashes {got}, not the shipped entry {want!r} "
                        "(V = the shipped X + `m72_v1`)")
    base = {k: val for k, val in x.items() if k != "tq4_attention"}
    base["kv_bits"] = 0
    if not _same(n16, base):
        problems.append(f"n16: the {entry} entry is not the shipped entry with only kv_bits 0 and tq4_attention removed")
    return dict(entry_sha256=want, v_as_x_entry_sha256=got, problems=problems)


def st4p2_arm_problems(record, roots, entry):
    """The part-2 Wave 1 / tg1 check of the live run worktrees ({n16, v: root}) against the part-2 record: each arm's pins
    (`kv_arm_problems`); N16 IS the recorded base; V is the base + one registry commit with the KV delta; and the shipped
    re-check (`shipped_recheck_problems`) from the two registries, the base's text against the shipped main's (read from the
    N16 worktree's repository at the recorded `shipped.main_commit`)."""
    if set(roots) != set(ST4P2.pair):
        return [f"{ST4P2.label} needs the worktrees of {list(ST4P2.pair)}, got {sorted(roots)}"]
    problems = []
    for arm, root in sorted(roots.items()):
        problems += kv_arm_problems(record, arm, root)
        problems += tree_clean_problems(root, ST4P2)          # S32-P20 constraint 14: the refreshed worktree, `--ignored` clean
    n16 = Path(roots["n16"])
    if _git(n16, "rev-parse", "HEAD") != record.get(f"stack_head_{KV_REF}"):
        problems.append(f"n16: HEAD is not the recorded base {str(record.get(f'stack_head_{KV_REF}'))[:12]}")
    problems += kv_arm_commit_problems(record, "v", roots["v"], entry)
    try:
        texts = {arm: (Path(roots[arm]) / REGISTRY).read_bytes().decode("utf-8") for arm in ST4P2.pair}
    except (OSError, UnicodeDecodeError) as exc:
        return problems + [f"{REGISTRY} unreadable ({type(exc).__name__})"]
    problems += shipped_recheck_problems(ST4P2, record, texts, entry)["problems"]
    main = (record.get("shipped") or {}).get("main_commit") if isinstance(record.get("shipped"), dict) else None
    shipped_text = registry_at(n16, main) if main else None
    if shipped_text is None:
        return problems + ["the shipped main's main_models.yaml cannot be read from the N16 worktree's repository"]
    return problems + st4_base_problems(texts["n16"], shipped_text, entry)


# ---------------------------------------------------------------------------------------- arm refresh (S32-P20 constraint 14)
# Part 2 and part 1's A8 run on refreshed arm commits (N16' = the run's `main` + the KV delta; X' / V' its one-edit siblings) in
# the canonical worktrees. A refreshed family is bound to part 1 by (a) the same served configuration, (b) the same
# pre-registered plan compared as data and (c) clean worktrees; part 1's sealed record is re-verified against part 1's own
# commit objects (git, never live worktrees), the refreshed family by the stage-4 rules against its own base. The proof lives in
# the record as `refresh`; `refresh_record_problems` names every missing or unequal field.
REFRESH_VENVS = (".venv", ".venv-bench", "src/mlx-vlm/.venv")          # every venv a leg executes (the fork's: the worker)
REFRESH_LOCKS = (("uv_lock_sha256", "uv.lock"), ("bench_lock_sha256", "benchmark/requirements-bench.lock"))
STARTUP_FILES = ("sitecustomize.py", "usercustomize.py")
CLEAN_ALLOW_ANY = (".venv", ".venv-bench", "__pycache__", ".pytest_cache")   # untracked / ignored, as any path component
CLEAN_ALLOW_ROOT = ("logs",)                     # untracked / ignored, as the worktree root's directory (server logs, never executed)
CLEAN_ALLOWLIST = (".venv/", ".venv-bench/", "__pycache__/", ".pytest_cache/", "logs/ (the worktree root's; server logs)",
                   "benchmark/results/<entry>/<the identity's leg rows> (untracked or ignored; the harvest moves them out)")
SERVED_FIELDS = ("entry_sha256", "globals_sha256", "gitlinks", "uv_lock_sha256", "bench_lock_sha256")
A8_IDENTITY_FIELDS = ("probe_code_sha256", "scaffold_policy_sha256", "generation_identity_sha256", "tg2_draw_sha256",
                      "tg2_universe_sha256", "tg2_image_id", "grader_image_id")
STAGE3_A8_V8_REL = Path("benchmark") / "results" / "m76" / "wave2.tg2" / "run" / "v8_base.json"   # the C397 A8 decider's v8
STAGE3_A8_ERRATUM_REL = STAGE3_A8_V8_REL.with_name("v8_erratum.json")    # S31-P6's sealed correction of that v8 (S33-P13)
STAGE3_A8_ERRATUM_SEAL = "13e226c047c3a1dade0b2baba61fd8c7c3b7ccf72fcc07f14017c4faee880502"   # S31-P6's sealed record (Sol P2)
PLAN_TIMEOUT_S = 900                                                     # one plan extraction (a subprocess, no GPU)
# what a plan extraction needs of a tree besides `benchmark/` (outside `benchmark/results/`): the committed id sets and their
# sources, B7's plan; the top-level files (the registry); never the results' evidence
PLAN_TREE_RESULTS = ("benchmark/results/m76/ids.json", "benchmark/results/m76/b7-simulation", "benchmark/results/p426/ids.json",
                     f"benchmark/results/{p426_ids.ENTRY}")
_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def canonical_sha256(obj):
    """sha256 of `obj` as canonical JSON (sorted keys, no whitespace)."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def portable_abs(path):
    """An absolute path in publishable form: `$STACK_WORKDIR/…` / `$HOME/…` for the configured workdir / the home (PII)."""
    s = str(path)
    wd = _workdir_root(None)
    roots = ([("$STACK_WORKDIR", str(Path(*wd)))] if wd else []) + [("$HOME", str(Path.home()))]
    for name, root in roots:
        if root and root != "/" and (s == root or s.startswith(root + "/")):
            return name + s[len(root):]
    return s


def _pyvenv_cfg(venv_dir):
    out = {}
    try:
        lines = (Path(venv_dir) / "pyvenv.cfg").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    for line in lines:
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip()] = value.strip()
    return out


# install-time metadata of a dist-info (location / install time, never imported): uv's `uv_cache.json` holds install timestamps
MANIFEST_INFO_SKIP = ("direct_url.json", "INSTALLER", "REQUESTED", "RECORD", "uv_cache.json")
INTERPRETER_TIMEOUT_S = 60


def _location_subs(root, venv_dir):
    """[(bytes, placeholder)] longest first: the venv root -> `<VENV>`, the worktree root -> `<WT>` (as given and resolved)."""
    pairs = set()
    for path, token in ((venv_dir, b"<VENV>"), (root, b"<WT>")):
        for form in (str(Path(path)), os.path.realpath(str(path))):
            if form and form != "/":
                pairs.add((form.encode("utf-8"), token))
    return sorted(pairs, key=lambda p: (-len(p[0]), p))


def _located_sha256(path, subs):
    """sha256 of a file's bytes with every location in `subs` replaced by its placeholder (location-independent content)."""
    data = Path(path).read_bytes()
    for old, new in subs:
        data = data.replace(old, new)
    return hashlib.sha256(data).hexdigest()


def _dist_content(info, site, subs):
    """(content sha256 | None, file count) of one installed distribution, location-independent (constraint 14): every file its
    RECORD (dist-info; egg-info: `installed-files.txt`) lists INSIDE site-packages — never `../../../bin/…` or any path outside,
    the dist-info's install metadata (`MANIFEST_INFO_SKIP`), or a `*.pyc` — as `path -> sha256` of its bytes with
    the worktree and venv roots replaced by placeholders (`MISSING` / `UNREADABLE` when the listed file is not readable)."""
    import csv

    dist = info.name.endswith(".dist-info")
    listing = info / ("RECORD" if dist else "installed-files.txt")
    try:
        text = listing.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None, 0
    listed = [row[0] for row in csv.reader(text.splitlines()) if row and row[0]] if dist else \
        [line.strip() for line in text.splitlines() if line.strip()]
    base, site_s, lines = site if dist else info, os.path.normpath(str(site)), set()
    for raw in listed:
        if os.path.isabs(raw):
            continue
        full = os.path.normpath(os.path.join(str(base), raw))
        rel = os.path.relpath(full, site_s)
        if rel == "." or rel == ".." or rel.startswith(".." + os.sep) or rel.endswith(".pyc"):
            continue
        rel = Path(rel).as_posix()
        if rel.rpartition("/")[0] == info.name and rel.rpartition("/")[2] in MANIFEST_INFO_SKIP:
            continue
        try:
            sha = _located_sha256(full, subs) if os.path.isfile(full) else "MISSING"
        except OSError:
            sha = "UNREADABLE"
        lines.add(f"{rel}\t{sha}")
    body = "\n".join(sorted(lines)).encode("utf-8")
    return hashlib.sha256(body).hexdigest(), len(lines)


def interpreter_version(py):
    """`sys.version` as the venv's interpreter reports it (run, never read from `pyvenv.cfg`), or None when it cannot run."""
    try:
        run = subprocess.run([str(py), "-I", "-S", "-c", "import sys;print(sys.version)"], capture_output=True, text=True,
                             timeout=INTERPRETER_TIMEOUT_S, stdin=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})
    except (OSError, subprocess.SubprocessError):
        return None
    out = run.stdout.strip()
    return out if run.returncode == 0 and out else None


def venv_manifest(root, venv):
    """The full, location-independent environment manifest of `<root>/<venv>` (constraint 14), or None when it is no venv: the
    interpreter (realpath of `bin/python` in publishable form, the version the interpreter itself reports, `include-system-site-
    packages`), every installed distribution (normalised name -> version, the sha256 of its RECORD-listed site-packages content
    (`_dist_content`) and its file count; two dist-infos of one name are kept, never picked) and every `.pth` / sitecustomize /
    usercustomize file in site-packages (path -> sha256 of its content with the worktree and venv roots as placeholders)."""
    d = Path(root) / venv
    cfg = _pyvenv_cfg(d)
    if cfg is None:
        return None
    py = d / "bin" / "python"
    interpreter = dict(realpath=portable_abs(os.path.realpath(py)) if os.path.lexists(py) else None,
                       version=interpreter_version(py) if os.path.lexists(py) else None,
                       include_system_site_packages=cfg.get("include-system-site-packages"))
    subs = _location_subs(root, d)
    dists, startup = {}, {}
    for site in sorted((d / "lib").glob("python*/site-packages")):
        rel = site.relative_to(d).as_posix()
        for info in sorted(site.iterdir()):
            if not info.is_dir() or not info.name.endswith((".dist-info", ".egg-info")):
                continue
            stem = info.name.rsplit(".", 1)[0]
            name, _, version = stem.rpartition("-")
            content, count = _dist_content(info, site, subs)
            dists.setdefault(re.sub(r"[-_.]+", "-", name or stem).lower(), []).append(dict(
                version=version, content_sha256=content, files=count, where=f"{rel}/{info.name}"))
        for f in sorted(site.iterdir()):
            if f.is_file() and (f.suffix == ".pth" or f.name in STARTUP_FILES):
                startup[f"{rel}/{f.name}"] = _located_sha256(f, subs)
    return dict(interpreter=interpreter, startup=startup,
                distributions={k: v[0] if len(v) == 1 else sorted(v, key=lambda e: e["where"]) for k, v in sorted(dists.items())})


def env_manifest(root):
    """{venv: `venv_manifest`} of every venv a refreshed arm executes (`REFRESH_VENVS`)."""
    return {venv: venv_manifest(root, venv) for venv in REFRESH_VENVS}


def manifest_differences(a, b, what, labels=("part 1", "the refreshed arm")):
    """Every difference between two venv manifests, naming the distribution / file / interpreter field (constraint 14); `labels`
    name the two sides (default part 1 / the refreshed arm)."""
    la, lb = labels
    if a is None or b is None:
        return [f"{what}: the venv is missing ({la if a is None else lb})"]
    out = []
    for key in ("realpath", "version", "include_system_site_packages"):
        if a["interpreter"].get(key) != b["interpreter"].get(key):
            out.append(f"{what}: interpreter {key} {a['interpreter'].get(key)!r} != {b['interpreter'].get(key)!r}")
        elif key == "version" and not a["interpreter"].get(key):
            out.append(f"{what}: interpreter version: the interpreter could not report it (on both sides)")
    da, db = a["distributions"], b["distributions"]
    for name in sorted(set(da) | set(db)):
        x, y = da.get(name), db.get(name)
        if x is None or y is None:
            out.append(f"{what}: distribution {name} only in {lb if x is None else la}")
        elif x != y:
            if isinstance(x, dict) and isinstance(y, dict) and x.get("version") != y.get("version"):
                out.append(f"{what}: distribution {name} version {x.get('version')} != {y.get('version')}")
            elif isinstance(x, dict) and isinstance(y, dict) and x.get("content_sha256") != y.get("content_sha256"):
                out.append(f"{what}: distribution {name} {x.get('version')} RECORD-listed content sha256 differs (package bytes "
                           "changed under the same version)")
            else:
                out.append(f"{what}: distribution {name} differs ({_short(x)} != {_short(y)})")
    sa, sb = a["startup"], b["startup"]
    for path in sorted(set(sa) | set(sb)):
        if sa.get(path) != sb.get(path):
            out.append(f"{what}: startup file {path} " + (f"only in {lb}" if path not in sa else f"only in {la}"
                                                           if path not in sb else "sha256 differs"))
    return out


def tree_status(root):
    """[(XY, path)] of `git status --porcelain --ignored` in `root` (untracked directories collapsed); ValueError when git fails."""
    run = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z", "--ignored", "--untracked-files=normal"],
                         capture_output=True, timeout=120)
    if run.returncode != 0:
        raise ValueError(f"git status failed in {Path(root).name}")
    tokens, out, i = run.stdout.decode("utf-8", errors="replace").split("\0"), [], 0
    while i < len(tokens):
        t = tokens[i]
        i += 1
        if len(t) < 4:
            continue
        out.append((t[:2], t[3:]))
        if t[0] in "RC":                                     # a rename / copy carries its source as the next token
            i += 1
    return out


def kv_row_dir_parts(entry=None):
    """The descriptor's Wave 1 row directory, relative to a worktree: `plan_leg_kv`'s `results_dir` (`benchmark/results/<entry>`);
    every leg row is one file `<stem>.<…>` directly in it (`p426_harvest._sources`: `<stem>.*`)."""
    return (*RESULTS_ROOT_PARTS, entry or p426_ids.ENTRY)


def clean_allowed(xy, path, idn=None, entry=None):
    """True when one `git status --ignored` entry is on the constraint-14 allowlist: an untracked / ignored path inside a
    `.venv/`, `.venv-bench/`, `__pycache__/` or `.pytest_cache/` directory (any depth, as the gitignore patterns), the worktree
    root's `logs/` (server logs the legs write, never executed; the directory or any path in it), and the
    identity's leg rows the harvest moves out — untracked (`??`) or ignored (`!!`), one file directly in the row directory the
    descriptor's row path builder gives (`kv_row_dir_parts`), named by the identity (whole components, `identity_of_name`). A
    tracked change is never allowed."""
    if xy not in ("!!", "??"):
        return False
    parts = [p for p in path.rstrip("/").split("/") if p]
    if not parts:
        return False
    if any(p in CLEAN_ALLOW_ANY for p in parts[:-1]) or (path.endswith("/") and parts[-1] in CLEAN_ALLOW_ANY):
        return True                                       # inside such a directory (never a file of that name)
    if parts[0] in CLEAN_ALLOW_ROOT and (len(parts) > 1 or path.endswith("/")):
        return True                                       # the root's `logs/` or a path in it (never a root file `logs`)
    rows = list(kv_row_dir_parts(entry))
    return (idn is not None and idn.tag is not None and not path.endswith("/") and len(parts) == len(rows) + 1
            and parts[:-1] == rows and identity_of_name(parts[-1]) is idn)


def flagged_tracked(root):
    """[(tag, path)] of every tracked file `git ls-files -v` shows with the skip-worktree (`S` / `s`) or assume-unchanged
    (lower-case tag) bit — a change git status no longer shows (D1); ValueError when git fails."""
    run = subprocess.run(["git", "-C", str(root), "ls-files", "-v", "-z"], capture_output=True, timeout=120)
    if run.returncode != 0:
        raise ValueError(f"git ls-files failed in {Path(root).name}")
    out = []
    for t in run.stdout.decode("utf-8", errors="replace").split("\0"):
        if len(t) >= 3 and t[1] == " " and (t[0] in "Ss" or t[0].islower()):
            out.append((t[0], t[2:]))
    return out


def tree_clean(root, idn=None, entry=None):
    """({allowed: [...], refused: [...]} entries, problems) of the constraint-14 clean check of one refreshed worktree:
    `git status --porcelain --ignored` but for the allowlist, and no tracked file with the skip-worktree / assume-unchanged bit
    (D1). Every entry is named (P16)."""
    try:
        entries = tree_status(root)
        flagged = flagged_tracked(root)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(allowed=[], refused=[]), [f"{Path(root).name}: the clean check could not run ({exc})"]
    allowed = sorted(f"{xy} {p}" for xy, p in entries if clean_allowed(xy, p, idn, entry))
    refused = sorted(f"{xy} {p}" for xy, p in entries if not clean_allowed(xy, p, idn, entry))
    refused += sorted(f"{tag} {p} ({'skip-worktree' if tag in 'Ss' else 'assume-unchanged'})" for tag, p in flagged)
    problems = [f"{Path(root).name}: {e!r} is outside the allowlist (constraint 14: `git status --porcelain --ignored`, "
                "`git ls-files -v`)" for e in refused]
    return dict(allowed=allowed, refused=refused), problems


def tree_clean_problems(root, idn=None, entry=None):
    """[] when the refreshed worktree `root` is clean but for the allowlist (`git status --porcelain --ignored`, no
    skip-worktree / assume-unchanged file; constraint 14: at the freeze and before every execution); else every entry."""
    return tree_clean(root, idn, entry)[1]


def _is_commit(repo, commit):
    return bool(commit) and _HEX40.fullmatch(str(commit)) is not None and \
        _git(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}") == commit


def _changed(repo, a, b):
    raw = subprocess.run(["git", "-C", str(repo), "diff", "--raw", "--no-renames", "-z", str(a), str(b)], capture_output=True,
                         text=True, timeout=60).stdout.split("\0")
    return {path: meta for meta, path in zip(raw[0::2], raw[1::2]) if meta.startswith(":")}


def _one_registry_commit_problems(repo, parent, child, what):
    """`child` = `parent` + ONE commit changing exactly `main_models.yaml` (a content-only change of a regular file)."""
    problems = []
    if _git(repo, "rev-parse", f"{child}^") != parent or _git(repo, "rev-list", "--count", f"{parent}..{child}") != "1":
        problems.append(f"{what}: {str(child)[:12]} is not {str(parent)[:12]} plus exactly one commit")
    changed = _changed(repo, parent, child)
    if set(changed) != {REGISTRY}:
        problems.append(f"{what}: the commit changes {sorted(changed)}, not exactly [{REGISTRY!r}]")
    for path, meta in changed.items():
        old_mode, new_mode, _, _, status = meta[1:].split()
        if status != "M" or old_mode != new_mode or new_mode != "100644":
            problems.append(f"{what}: {path}: status {status} mode {old_mode} -> {new_mode} (a content-only change)")
    return problems


def st4_family_commit_problems(repo, heads, shipped_main, entry, what):
    """The stage-4 base / arm rules of one arm family read from commit objects only (`git` in `repo`, never a live worktree):
    N16 = the shipped main + one registry commit (only `kv_bits: 0`, `tq4_attention` removed); X / V = N16 + one registry commit
    with the KV delta; X's entry hashes to the shipped entry (every key); V = X + `tq4_attention: m72_v1`, nothing else; the
    shipped main's and every arm's gitlinks are build s4's pins. Returns (problems, shipped entry sha256 | None)."""
    from bench.p426_leg import _models, _same

    problems = []
    for arm in ("n16", "x", "v"):
        if not _is_commit(repo, heads.get(arm)):
            problems.append(f"{what}: {arm} {str(heads.get(arm))[:12]!r} is not a commit object in the repository")
    if not _is_commit(repo, shipped_main):
        problems.append(f"{what}: the shipped main {str(shipped_main)[:12]!r} is not a commit object in the repository")
    if problems:
        return problems, None
    base = heads["n16"]
    problems += _one_registry_commit_problems(repo, shipped_main, base, f"{what} base (n16)")
    shipped_text, texts = registry_at(repo, shipped_main), {arm: registry_at(repo, heads[arm]) for arm in ("n16", "x", "v")}
    if shipped_text is None or any(t is None for t in texts.values()):
        return problems + [f"{what}: a {REGISTRY} cannot be read from the commit objects"], None
    try:
        shipped_sha = canonical_entry_sha256(shipped_text, entry)
    except ValueError as exc:
        return problems + [f"{what}: shipped registry: {exc}"], None
    problems += [f"{what}: {p}" for p in st4_base_problems(texts["n16"], shipped_text, entry)]
    want = EXPECTED_BUILDS[ST4.build]
    for name, commit in (("the shipped main", shipped_main), *((arm, heads[arm]) for arm in ("n16", "x", "v"))):
        links = gitlinks_at(repo, commit)
        for key in ("mlx_vlm", "mlx_serve"):
            if links.get(key) != want[key]:
                problems.append(f"{what}: {name} gitlink {key} {str(links.get(key))[:12]} != build s4's pin {want[key][:12]}")
    for arm in ("x", "v"):
        problems += _one_registry_commit_problems(repo, base, heads[arm], f"{what} {arm}")
        problems += [f"{what} {arm}: {p}" for p in kv_registry_delta_problems(texts["n16"], texts[arm], entry, KV_REF, arm)]
    try:
        if canonical_entry_sha256(texts["x"], entry) != shipped_sha:
            problems.append(f"{what} x: the {entry} entry differs from the shipped entry (every key; the shipped entry IS X)")
        x, x_names, x_top = _models(texts["x"])
        v, v_names, v_top = _models(texts["v"])
    except ValueError as exc:
        return problems + [f"{what}: arm registry: {exc}"], shipped_sha
    if not _same(x_top, v_top) or x_names != v_names or any(n != entry and not _same(x.get(n), v.get(n)) for n in x_names):
        problems.append(f"{what} v: the registry differs from X's outside the entry")
    if entry in x and entry in v and not _same(v[entry], dict(x[entry], tq4_attention=STAGE4_V_MODE)):
        problems.append(f"{what} v: the {entry} entry differs from X's beyond `tq4_attention: {STAGE4_V_MODE}`")
    return problems, shipped_sha


def part1_commit_problems(part1, repo, entry):
    """Part 1's sealed Wave 1 record re-verified against part 1's own commit objects (constraint 14, never its live worktrees):
    the record's shape (`kv_record_problems`), the stage-4 family rules at its commits, its shipped entry hash, every arm's
    registry sha256 and the locks at its commits."""
    problems = [f"part 1's record: {p}" for p in kv_record_problems(part1, ST4.build, ST4.record_arms, stage=ST4)]
    heads = {arm: part1.get(f"stack_head_{arm}") for arm in ST4.record_arms}
    shipped = part1.get("shipped") if isinstance(part1.get("shipped"), dict) else {}
    found, shipped_sha = st4_family_commit_problems(repo, heads, shipped.get("main_commit"), entry, "part 1")
    problems += found
    if shipped_sha is not None and shipped_sha != shipped.get("entry_sha256"):
        problems.append("part 1: the recorded shipped entry sha256 is not the shipped main's entry at its commit")
    for arm, commit in heads.items():
        if not _is_commit(repo, commit):
            continue
        data = _git_bytes(repo, "show", f"{commit}:{REGISTRY}")
        if data is None or hashlib.sha256(data).hexdigest() != part1.get(f"registry_{arm}_sha"):
            problems.append(f"part 1 {arm}: registry_{arm}_sha is not the {REGISTRY} of its commit {commit[:12]}")
        for key, rel in REFRESH_LOCKS:
            blob = _git_bytes(repo, "show", f"{commit}:{rel}")
            if blob is None or hashlib.sha256(blob).hexdigest() != part1.get(key):
                problems.append(f"part 1 {arm}: {key} is not the {rel} of its commit {commit[:12]}")
    return problems


def served_config_at(repo, commit, entry):
    """The served configuration of one arm commit, from its objects: the entry's canonical hash, every top-level registry key but
    `models` (canonical hash), the two gitlinks and both locks' sha256. A field that cannot be read is None (a missing field)."""
    from bench.p426_leg import _models

    text = registry_at(repo, commit) if _is_commit(repo, commit) else None
    out = dict(entry_sha256=None, globals_sha256=None, gitlinks=None, uv_lock_sha256=None, bench_lock_sha256=None)
    if text is None:
        return out
    try:
        out["entry_sha256"] = canonical_entry_sha256(text, entry)
        out["globals_sha256"] = canonical_sha256(_models(text)[2])
    except ValueError:
        pass
    links = gitlinks_at(repo, commit)
    out["gitlinks"] = links if all(links.values()) else None
    for key, rel in REFRESH_LOCKS:
        blob = _git_bytes(repo, "show", f"{commit}:{rel}")
        out[key] = hashlib.sha256(blob).hexdigest() if blob is not None else None
    return out


# One plan extraction: run by an arm worktree's `.venv-bench/bin/python -I` (never the host interpreter) against a tree (a commit's
# files), it imports THAT tree's `bench` code and prints
# the plan it derives as JSON: the Wave 1 legs (`plan_leg_kv`: items, seeds, driver argv, budgets), their order, the leg
# defaults and timeout constants; the tg1 / tg2 leg tables, every session leg's parsed chain arguments, chain config and frozen
# schedule (the chain's own `build_schedule`), the timeout constants and the deadline formula on a fixed probe; tg1 / tg2: the
# carrier / probe / plugin file shas; tg2: the draw / image pins. Placeholders stand in for every record-derived input, so only
# what the code and the committed plan data derive is compared. Any failure is an `error` value (a refusal, never a match).
PLAN_EXTRACTOR = r'''
import dataclasses, hashlib, importlib.util, inspect, json, sys
from pathlib import Path
from types import SimpleNamespace

tree, spec = Path(sys.argv[1]), json.loads(sys.argv[2])
sys.dont_write_bytecode = True
sys.path.insert(0, str(tree / "benchmark"))
ENTRY, STAGE, PART, BUILD = spec["entry"], spec["stage"], spec["part"], spec["build"]
REF, TEST = spec["pair"]
ROLE = {REF: "REF", TEST: "TEST"}
OUT = {}


def err(exc):
    return {"error": f"{type(exc).__name__}: {str(exc)[:400]}"}


def idkw(fn):
    params = inspect.signature(fn).parameters
    kw = {}
    if STAGE is not None:
        if "stage" not in params:
            raise TypeError(f"{fn.__name__} takes no stage")
        kw["stage"] = STAGE
    if PART is not None:
        if "part" not in params:
            raise TypeError(f"{fn.__name__} takes no part")
        kw["part"] = PART
    return kw


def consts(mod):
    return {k: v for k, v in sorted(vars(mod).items()) if k.isupper() and isinstance(v, (int, float)) and not isinstance(v, bool)
            and (k.endswith("_S") or k.endswith("_N") or any(w in k for w in ("TIMEOUT", "DEADLINE", "BUDGET", "MAX_TOKENS")))}


def chain_module(name):
    here = tree / "benchmark" / "chains" / "c147"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    if name in sys.modules:
        return sys.modules[name]
    s = importlib.util.spec_from_file_location(name, here / f"{name}.py")
    mod = importlib.util.module_from_spec(s)
    sys.modules[name] = mod
    s.loader.exec_module(mod)
    return mod


def sha(path):
    p = tree / path
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def chain_args(leg):
    return (list(leg["head"]) + ["--p426", "--models", ENTRY, "--predictor", "mtp", "--out-root", "<OUT>",
            "--probe-code-sha", "0" * 64, "--policy-sha", "0" * 64, "--frozen-prompt-date", "Thu Jan 01 2026",
            "--campaign-core", "<CORE>", "--frozen-record", "<RECORD>", "--lever", "kv", "--kv-arm", leg["arm"]]
            + list(leg["extra"]))


def jsonable(value):
    def default(o):
        if dataclasses.is_dataclass(o):
            return dataclasses.asdict(o)
        if isinstance(o, (set, frozenset)):
            return sorted(o, key=str)
        return str(o)
    return json.loads(json.dumps(value, default=default))


def leg_table(table):
    return {g: [dict(leg, arm=ROLE.get(leg["arm"], leg["arm"])) for leg in table[g]] for g in table}


try:
    from bench import p426_plan as P
except BaseException as exc:
    print(json.dumps({"error": err(exc)}))
    sys.exit(0)

if "wave1" in spec["sections"]:
    try:
        from bench import p426_leg as L, p426_wave1 as W1
        kinds = list(P.kv_w1_kinds(BUILD, **idkw(P.kv_w1_kinds)))
        legs = {}
        for axis in kinds:
            for arm in (REF, TEST):
                sels = [("smoke", 1), (1, 1), (2, 1)] + ([(1, 2), (2, 2)] if axis in P.KV_TIERED_AXES else [])
                for sel, tier in sels:
                    key = f"{axis}|{sel}|t{tier}|{ROLE[arm]}"
                    try:
                        leg = P.plan_leg_kv(tree, axis, arm, None if sel == "smoke" else sel, smoke=sel == "smoke",
                                            build=BUILD, tier=tier, **idkw(P.plan_leg_kv))
                        legs[key] = {k: v for k, v in leg.items() if k not in ("stage", "part")}     # identity fields
                    except BaseException as exc:
                        legs[key] = err(exc)
        order = {}
        for tier in (1, 2):
            axes = tuple(a for a in kinds if tier == 1 or a in P.KV_TIERED_AXES)
            try:
                order[f"t{tier}"] = [[a, ROLE[r], s, t] for a, r, s, t in W1.schedule_kv(axes, (REF, TEST), tier=tier,
                                                                                           **idkw(W1.schedule_kv))]
            except BaseException as exc:
                order[f"t{tier}"] = err(exc)
        OUT["wave1"] = dict(kinds=kinds, legs=legs, order=order,
                            leg_defaults={f.name: f.default for f in dataclasses.fields(L.LegSpec)
                                          if f.default is not dataclasses.MISSING},
                            constants={"p426_wave1": consts(W1), "p426_leg": consts(L)})
    except BaseException as exc:
        OUT["wave1"] = err(exc)

if "tg1" in spec["sections"]:
    try:
        from bench import chain_core as C, p426_freeze as F, p426_wave2 as W2
        t1 = chain_module("run_tg1_chain")
        names = t1.load_universe()
        table = W2.kv_legs(REF, TEST, **idkw(W2.kv_legs))
        legs = {}
        for leg in [*table["run"], *table["rehearsal"]]:
            try:
                a = t1.parse_args(chain_args(leg))
                cfg = t1.tg1_config(a)
                ns = SimpleNamespace(config=cfg, a=a, names=names, builder=cfg.schedule["builder"],
                                     occurrence_records=lambda: [])
                ns.tg1_schedule = lambda ns=ns: C.Chain.tg1_schedule(ns)
                legs[f"{leg['n']}|{ROLE[leg['arm']]}|{leg['kind']}"] = dict(
                    mode=a.mode, sessions=list(a.sessions), rehearsal=bool(a.rehearsal), inject=a.inject, config=cfg,
                    schedule=C.Chain.build_schedule(ns))
            except BaseException as exc:
                legs[f"{leg['n']}|{ROLE[leg['arm']]}|{leg['kind']}"] = err(exc)
        OUT["tg1"] = dict(table=leg_table(table), legs=legs, universe=names,
                          files={rel: sha(rel) for rel in (t1.CORE_SPECS["probe_entry"], *t1.CORE_SPECS["probe_data"])},
                          deadline_probe=F.deadline_formula({"python": 22, "go": 21}, {"python": 1000.0, "go": 100.0}),
                          constants={"p426_wave2": consts(W2), "chain_core": consts(C), "p426_freeze": consts(F),
                                     "run_tg1_chain": consts(t1)})
    except BaseException as exc:
        OUT["tg1"] = err(exc)

if "tg2" in spec["sections"]:
    try:
        from bench import chain_core as C, p426_freeze as F, p426_wave2 as W2, schedules as S, tg2_grade as G
        t2 = chain_module("run_tg2_chain")
        draw = json.loads((tree / "benchmark" / "m65" / "tg2_draw.json").read_text())
        table = W2.kv_tg2_legs(REF, TEST, **idkw(W2.kv_tg2_legs))
        legs = {}
        for leg in [*table["run"], *table["rehearsal"]]:
            key = f"{leg['n']}|{ROLE[leg['arm']]}|{leg['kind']}"
            try:
                which, value = leg["head"][0], leg["head"][1]
                a = SimpleNamespace(models=[ENTRY], predictor="mtp", probe=None, tg2_leg=value, rehearsal=which == "--rehearsal")
                a.mode, a.sessions = ("chain", ["s1"]) if a.rehearsal else ("pilot", []) if value == "pilot" else ("chain", [value])
                cfg = t2.tg2_config(a)
                ns = SimpleNamespace(config=cfg, a=a, builder=cfg.schedule["builder"], tg2_draw_doc=lambda: draw)
                legs[key] = dict(mode=a.mode, sessions=list(a.sessions), rehearsal=a.rehearsal, config=cfg,
                                 schedule=C.Chain.build_schedule(ns))
            except BaseException as exc:
                legs[key] = err(exc)
        OUT["tg2"] = dict(table=leg_table(table), legs=legs,
                          files={rel: sha(rel) for rel in (t2.CORE_SPECS["probe_entry"], *t2.CORE_SPECS["probe_data"])},
                          pins=dict(draw_file_sha256=sha("benchmark/m65/tg2_draw.json"), tg2_draw_sha256=S.TG2_DRAW_SHA256,
                                    tg2_universe_sha256=S.TG2_UNIVERSE_SHA256, tg2_image_id=G.pinned_image_id()),
                          constants={"p426_wave2": consts(W2), "chain_core": consts(C), "p426_freeze": consts(F),
                                     "run_tg2_chain": consts(t2), "schedules": consts(S)})
    except BaseException as exc:
        OUT["tg2"] = err(exc)

print(json.dumps(jsonable(OUT), sort_keys=True))
'''


def materialize_commit(repo, commit, dest):
    """Write the files a plan extraction needs of `commit` (its `benchmark/` outside `benchmark/results/`, the committed id sets
    and their sources `PLAN_TREE_RESULTS`, the top-level files) into the empty directory `dest`, from the commit objects
    (`git archive`; no worktree, no checkout). ValueError when git cannot."""
    import io
    import tarfile

    names = subprocess.run(["git", "-C", str(repo), "ls-tree", "--name-only", str(commit)], capture_output=True, text=True,
                           timeout=60)
    keep = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", str(commit), "--", *PLAN_TREE_RESULTS],
                          capture_output=True, text=True, timeout=120)
    if names.returncode != 0 or keep.returncode != 0:
        raise ValueError(f"the tree of {str(commit)[:12]} cannot be listed")
    top = [n for n in names.stdout.splitlines() if n and n != "benchmark"
           and _git(repo, "cat-file", "-t", f"{commit}:{n}") == "blob"]
    results = [n for n in keep.stdout.splitlines() if n and (not n.startswith(f"benchmark/results/{p426_ids.ENTRY}/")
                                                             or n.endswith(".m40on.jsonl"))]
    for spec in (["benchmark", ":(exclude)benchmark/results"], top + results):
        if not spec:
            continue
        run = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", str(commit), "--", *spec], capture_output=True,
                             timeout=300)
        if run.returncode != 0:
            raise ValueError(f"git archive of {str(commit)[:12]} failed")
        with tarfile.open(fileobj=io.BytesIO(run.stdout)) as tar:
            tar.extractall(dest, filter="data")
    return Path(dest)


PLAN_PYTHON_REL = Path(".venv-bench") / "bin" / "python"               # the interpreter a plan extraction runs (the legs')


def plan_interpreter(worktree):
    """(the arm worktree's `.venv-bench/bin/python`, problems): the interpreter a plan extraction runs — the one the legs use;
    absent / not executable refuses (never the host interpreter, constraint 14 F3)."""
    py = Path(worktree) / PLAN_PYTHON_REL
    if not (os.path.isfile(py) and os.access(py, os.X_OK)):
        return None, [f"{Path(worktree).name}: {PLAN_PYTHON_REL.as_posix()} is missing or not executable (the plan extraction "
                      "runs the arm's own interpreter, never the host's)"]
    return py, []


def plan_extract(tree, *, stage, part, pair, sections, python, build=ST4.build, entry=None, timeout=PLAN_TIMEOUT_S):
    """The raw plan `tree`'s own code derives (`PLAN_EXTRACTOR` under `python -I`: an arm worktree's `.venv-bench`
    interpreter, `plan_interpreter`), or {"error": …}."""
    if not python:
        return {"error": "no plan interpreter (the arm worktree's .venv-bench/bin/python)"}
    spec = dict(entry=entry or p426_ids.ENTRY, stage=stage, part=part, build=build, pair=list(pair), sections=list(sections))
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "STACK_WORKDIR") if k in os.environ}
    try:
        run = subprocess.run([str(python), "-I", "-c", PLAN_EXTRACTOR, str(tree), json.dumps(spec)], cwd=str(Path(tree)),
                             capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"error": f"the plan extraction could not run ({type(exc).__name__})"}
    lines = [x for x in run.stdout.splitlines() if x.strip()]
    try:
        doc = json.loads(lines[-1]) if run.returncode == 0 and lines else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        tail = " ".join(run.stderr.split())[-300:]
        return {"error": f"the plan extraction exited {run.returncode} without a plan ({tail})"}
    return doc


_TAG_RE = re.compile(rf"(?<![A-Za-z0-9]){KV_NS}-(?:{'|'.join(map(re.escape, _NAME_TAGS))})-")
_ROLE_NAME_RE = re.compile(rf"(?<![A-Za-z0-9])({KV_NS}-(?:rehearsal-)?)({'|'.join(KV_ARMS)})(?![A-Za-z0-9])")
# The plan schema's identity-designated fields (constraint 14: plans compare "apart from identity-named paths"; P10): only these
# are normalised, every other value is compared verbatim. NAME = a tune / stem / leg name (the identity tag dropped, the pair's
# arm label -> its role); PATH = a path (the tree -> `<WT>`, the workdir -> `<WD>`, its last component as a NAME); ARM = an arm
# label (-> its role); ARGV = a driver argv (positions 0 and 1 unless an option or `-m` are PATHs; the value after a NAME / PATH
# option is a NAME / PATH).
PLAN_WAVE1_LEG_FIELDS = dict(arm="ARM", tune="NAME", stem="NAME", stems="NAMES", cwd="PATH", results_dir="PATH",
                             rows_path="PATH", rows_paths="PATHS", out_dir="PATH", driver_argv="ARGV", driver_argvs="ARGVS")
PLAN_TABLE_FIELDS = dict(arm="ARM", name="NAME")
PLAN_ARGV_NAME_OPTS = ("--tune", "--out-tag")
PLAN_ARGV_PATH_OPTS = ("--out", "--stack-root", "--fork-root", "--certified-by")


def normalize_plan(value, *, tree, pair, workdir=None):
    """A raw plan (`PLAN_EXTRACTOR`) with its identity-designated fields normalised and nothing else (P10): every Wave 1 leg's
    `PLAN_WAVE1_LEG_FIELDS`, every tg1 / tg2 leg-table entry's `PLAN_TABLE_FIELDS`. A value outside them — an item id, a seed, an
    argv value at another position — is compared verbatim, so an `x` that became `n16` there is a plan difference."""
    roles = {pair[0]: "REF", pair[1]: "TEST"}
    subs = sorted({(str(Path(tree).resolve()), "<WT>"), (str(tree), "<WT>")} |
                  ({(str(Path(workdir).resolve()), "<WD>"), (str(workdir), "<WD>")} if workdir else set()),
                  key=lambda p: (-len(p[0]), p))

    def name(s):
        if not isinstance(s, str):
            return s
        s = _TAG_RE.sub(f"{KV_NS}-", s)
        return _ROLE_NAME_RE.sub(lambda m: m.group(1) + roles.get(m.group(2), m.group(2)), s)

    def path(s):
        if not isinstance(s, str):
            return s
        for old, new in subs:
            if old and old != "/" and (s == old or s.startswith(old + "/")):
                s = new + s[len(old):]
                break
        head, sep, last = s.rpartition("/")
        return head + sep + name(last)

    def argv(v):
        if not isinstance(v, list):
            return v
        out = list(v)
        for i, a in enumerate(v):
            if not isinstance(a, str):
                continue
            if i == 0 or (i == 1 and not a.startswith("-")):
                out[i] = path(a)
            elif i > 0 and v[i - 1] in PLAN_ARGV_NAME_OPTS:
                out[i] = name(a)
            elif i > 0 and v[i - 1] in PLAN_ARGV_PATH_OPTS:
                out[i] = path(a)
        return out

    kinds = dict(ARM=lambda v: roles.get(v, v) if isinstance(v, str) else v, NAME=name, PATH=path, ARGV=argv,
                 NAMES=lambda v: [name(x) for x in v] if isinstance(v, list) else v,
                 PATHS=lambda v: {k: path(x) for k, x in v.items()} if isinstance(v, dict) else v,
                 ARGVS=lambda v: [argv(x) for x in v] if isinstance(v, list) else v)

    def fields(doc, schema):
        if not isinstance(doc, dict) or set(doc) == {"error"}:
            return doc
        return {k: kinds[schema[k]](x) if k in schema else x for k, x in doc.items()}

    if not isinstance(value, dict):
        return value
    out = dict(value)
    w1 = out.get("wave1")
    if isinstance(w1, dict) and isinstance(w1.get("legs"), dict):
        out["wave1"] = dict(w1, legs={k: fields(leg, PLAN_WAVE1_LEG_FIELDS) for k, leg in w1["legs"].items()})
    for sec in ("tg1", "tg2"):
        tg = out.get(sec)
        if isinstance(tg, dict) and isinstance(tg.get("table"), dict):
            out[sec] = dict(tg, table={g: [fields(leg, PLAN_TABLE_FIELDS) for leg in legs] if isinstance(legs, list) else legs
                                       for g, legs in tg["table"].items()})
    return out


def plan_errors(plan, prefix="plan"):
    """Every `error` value in a raw / normalised plan (a derivation that failed: never a match)."""
    out = []
    if isinstance(plan, dict):
        if set(plan) == {"error"}:
            return [f"{prefix}: {plan['error']}"]
        for k, v in plan.items():
            out += plan_errors(v, f"{prefix}.{k}")
    elif isinstance(plan, list):
        for i, v in enumerate(plan):
            out += plan_errors(v, f"{prefix}[{i}]")
    return out


def common_constants(a, b):
    """The two plans with every `constants` table reduced to the names both sides define, and {"<path>.<module>": {"reference":
    [names only there], "refreshed": [names only there]}}: a constant on one side only is a plan difference (`plan_proof` refuses
    it, naming the module and the constant)."""
    only = {}

    def walk(x, y, path):
        if isinstance(x, dict) and isinstance(y, dict):
            if path.endswith(".constants"):
                xs, ys = {}, {}
                for mod in sorted(set(x) | set(y)):
                    mx, my = x.get(mod), y.get(mod)
                    if isinstance(mx, dict) and isinstance(my, dict):
                        ref_only, new_only = sorted(set(mx) - set(my)), sorted(set(my) - set(mx))
                        if ref_only or new_only:
                            only[f"{path}.{mod}"] = dict(reference=ref_only, refreshed=new_only)
                        keys = sorted(set(mx) & set(my))
                        xs[mod], ys[mod] = {k: mx[k] for k in keys}, {k: my[k] for k in keys}
                        continue
                    if mod in x:
                        xs[mod] = mx
                    if mod in y:
                        ys[mod] = my
                return xs, ys
            out_x, out_y = {}, {}
            for k in set(x) | set(y):
                if k in x and k in y:
                    out_x[k], out_y[k] = walk(x[k], y[k], f"{path}.{k}")
                elif k in x:
                    out_x[k] = x[k]
                else:
                    out_y[k] = y[k]
            return out_x, out_y
        return x, y
    a2, b2 = walk(a, b, "plan")
    return a2, b2, only


def one_sided_constant_problems(only):
    """Every constant one plan defines and the other lacks (`common_constants`), naming its module and name (P11 / F1 / D2)."""
    return [f"plan constant {path.rpartition('.')[2]}.{name} is only in the {side} plan ({path})"
            for path, sides in sorted(only.items()) for side in ("reference", "refreshed") for name in sides.get(side) or ()]


def plan_differences(a, b, path="plan"):
    """Every path where two normalised plans differ (a value, a missing key, a list length); none omitted (P16)."""
    out = []

    def walk(x, y, p):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y), key=str):
                if k not in x or k not in y:
                    out.append(f"{p}.{k}: only in {'the refreshed plan' if k not in x else 'the reference plan'}")
                else:
                    walk(x[k], y[k], f"{p}.{k}")
        elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            for i, (u, w) in enumerate(zip(x, y)):
                walk(u, w, f"{p}[{i}]")
        elif x != y or type(x) is not type(y):
            out.append(f"{p}: reference {_short(x)} != refreshed {_short(y)}")
    walk(a, b, path)
    return out


def plan_proof(repo, *, reference, refreshed, sections, scratch, python, interpreter, workdir=None):
    """(proof, problems) of the same pre-registered measurement: `reference` / `refreshed` = {commit, stage, part, pair, key}; each
    commit's tree is materialized below `scratch` (removed after) and its own code derives the plan under `python` (the refreshed
    arm worktree's `.venv-bench` interpreter, `plan_interpreter`; `interpreter` = its record); both are normalised (identity-
    designated fields only, `normalize_plan`) and compared as data — every differing path and every one-sided constant refuses.
    The proof holds both shas, the interpreter and the (common) normalised plan."""
    import shutil
    import tempfile

    Path(scratch).mkdir(parents=True, exist_ok=True)
    plans, problems = {}, []
    for role, side in (("reference", reference), ("refreshed", refreshed)):
        tmp = Path(tempfile.mkdtemp(prefix=f"plan-{role}-", dir=str(scratch))).resolve()
        try:
            materialize_commit(repo, side["commit"], tmp)
            raw = plan_extract(tmp, stage=side["stage"], part=side["part"], pair=side["pair"], sections=sections, python=python)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raw = {"error": f"the {role} tree of {str(side['commit'])[:12]} cannot be materialized ({exc})"}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        plans[role] = normalize_plan(raw, tree=tmp, pair=side["pair"], workdir=workdir)
        problems += [f"{role} plan derivation failed: {e}" for e in plan_errors(plans[role], "plan")]
        missing = [sec for sec in sections if sec not in plans[role]]
        if missing:
            problems.append(f"the {role} plan lacks the section(s) {missing}")
    ref, new, only = common_constants(plans["reference"], plans["refreshed"])
    problems += one_sided_constant_problems(only)
    problems += [f"plan difference: {d}" for d in plan_differences(ref, new)]
    proof = dict(sections=list(sections),
                 reference={k: reference[k] for k in ("commit", "key", "pair")},
                 refreshed={k: refreshed[k] for k in ("commit", "key", "pair")},
                 reference_sha256=canonical_sha256(ref), refreshed_sha256=canonical_sha256(new),
                 constants_one_side=only, interpreter=interpreter, data=new if not problems else None)
    return proof, problems


SHIPPED_SOURCES = ("the part-2 freeze", "the part-2 record", "X'^^")      # where a refresh proof's shipped base was taken from


def shipped_base_problems(repo, base_commit, shipped_main, what):
    """Item 5 (P14 / F6): the refreshed family's shipped base — N16'^ (`base_commit`'s parent) — equals the recorded shipped main
    and is an ancestor of `refs/heads/main` in `repo`."""
    problems = []
    parent = _git(repo, "rev-parse", "--verify", "--quiet", f"{base_commit}^") if base_commit else ""
    if not shipped_main or parent != shipped_main:
        problems.append(f"{what}: N16'^ {str(parent)[:12]!r} is not the recorded shipped main {str(shipped_main)[:12]!r}")
    main = _git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/main")
    if not main:
        problems.append(f"{what}: refs/heads/main does not resolve")
    elif parent:
        run = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", parent, main], capture_output=True,
                             timeout=60)
        if run.returncode != 0:
            problems.append(f"{what}: N16'^ {parent[:12]} is not an ancestor of refs/heads/main {main[:12]}")
    return problems


def refresh_proof(*, repo, part1_record, part1_record_sha256, part1_roots, refreshed_roots, entry, plan_reference, plan_refreshed,
                  sections, scratch, idn, shipped, workdir=None, a8=None):
    """(proof, problems) of one refreshed arm family against part 1 (constraint 14): `refreshed_roots` / `part1_roots` = {arm:
    worktree} of the arms proven (the refreshed ones canonical; part 1's = the same canonical paths, refreshed in place, taken only
    for their venv manifests — any other path refuses; part 1's commits come from commit objects, never a HEAD); the commit sets, the
    shipped base (`shipped` = {main_commit, source}), the served configuration per arm (`served_config_at`, both from commit
    objects), the venv manifests (live), the clean check of each refreshed worktree, the plan proof (`plan_proof`, under the
    refreshed V worktree's `.venv-bench` interpreter) and, for A8 (`a8` = {stage3_v8, fields}), the C397 identity fields. Part 1's
    own commit check runs separately (`part1_commit_problems`)."""
    arms = sorted(refreshed_roots)
    problems = []
    heads = {arm: _git(refreshed_roots[arm], "rev-parse", "HEAD") for arm in arms}
    p1_heads = {arm: part1_record.get(f"stack_head_{arm}") for arm in ST4.record_arms}
    served, venv, clean = {}, {}, {}
    for arm in arms:
        served[arm] = dict(part1=served_config_at(repo, p1_heads.get(arm), entry), refreshed=served_config_at(repo, heads[arm], entry))
        root = part1_roots.get(arm)
        if root is None:
            m1 = {v: None for v in REFRESH_VENVS}
            problems.append(f"{arm}: part 1's live worktree (--part1-worktree {arm}=<path>) is required for its venv manifest")
        else:                             # in place (S32-P20 r3 P13): the canonical worktree, its HEAD the refreshed commit; part 1's
            problems += [f"{arm}: --part1-worktree {p}" for p in   # commits are verified from commit objects, never this HEAD
                         stage_worktree_problems(idn, {arm: root}, workdir)]
            m1 = env_manifest(root)
        m2 = env_manifest(refreshed_roots[arm])
        for name in REFRESH_VENVS:
            problems += manifest_differences(m1[name], m2[name], f"{arm} venv {name}")
        venv[arm] = dict(part1={k: canonical_sha256(v) if v is not None else None for k, v in m1.items()},
                         refreshed={k: canonical_sha256(v) if v is not None else None for k, v in m2.items()},
                         manifest=m1 if m1 == m2 else None)
        state, found = tree_clean(refreshed_roots[arm], idn, entry)
        problems += found
        clean[arm] = dict(allowed=state["allowed"], refused=state["refused"], allowlist=list(CLEAN_ALLOWLIST))
    plan_arm = "v" if "v" in refreshed_roots else arms[-1]
    python, found = plan_interpreter(refreshed_roots[plan_arm])
    problems += found
    interpreter = dict(arm=plan_arm, python=portable_abs(python) if python else None,
                       realpath=portable_abs(os.path.realpath(python)) if python else None,
                       version=interpreter_version(python) if python else None)
    plan, found = plan_proof(repo, reference=plan_reference, refreshed=plan_refreshed, sections=sections, scratch=scratch,
                             python=python, interpreter=interpreter, workdir=workdir)
    problems += found
    proof = dict(constraint=REFRESH_CONSTRAINT, arms=arms, heads=heads,
                 part1=dict(record_sha256=part1_record_sha256, heads=p1_heads), pins=refresh_pins(), shipped=dict(shipped),
                 served=served, venv=venv, clean=clean, plan=plan)
    if a8 is not None:                    # the carrier / probe / plugin files: the refreshed plan's (equal to stage 3's as data)
        tg2 = (plan.get("data") or {}).get("tg2") if isinstance(plan.get("data"), dict) else None
        proof["a8"] = dict(a8, files=tg2.get("files") if isinstance(tg2, dict) else None)
    problems += refresh_record_problems(
        proof, arms=arms, heads=heads, part1_sha256=part1_record_sha256, part1_heads=p1_heads, sections=sections,
        plan_reference={k: plan_reference[k] for k in ("commit", "key", "pair")},
        plan_refreshed={k: plan_refreshed[k] for k in ("commit", "key", "pair")}, a8=a8 is not None,
        shipped=shipped.get("main_commit"))
    return proof, list(dict.fromkeys(problems))


REFRESH_CONSTRAINT = "S32-P20 constraint 14"
REFRESH_FIELDS = ("constraint", "arms", "heads", "part1", "pins", "shipped", "served", "venv", "clean", "plan")
REFRESH_PLAN_FIELDS = ("sections", "reference", "refreshed", "reference_sha256", "refreshed_sha256", "constants_one_side",
                       "interpreter", "data")
REFRESH_A8_FIELDS = ("stage3_v8", "fields", "files")


def refresh_pins():
    """Build s4's fork pins, the gitlinks every refreshed and part-1 arm must carry."""
    return {k: EXPECTED_BUILDS[ST4.build][k] for k in ("mlx_vlm", "mlx_serve")}


def _closed(obj, want, where):
    """Every missing field of a closed proof object and any field the schema does not name (P15)."""
    if not isinstance(obj, dict):
        return [f"{where}: missing (not an object)"]
    out = [f"{where}.{k}: missing" for k in want if k not in obj]
    extra = sorted(set(obj) - set(want), key=str)
    if extra:
        out.append(f"{where}: unexpected field(s) {extra} (the proof schema is closed)")
    return out


def refresh_record_problems(refresh, *, arms, heads, part1_sha256, part1_heads, sections, plan_reference, plan_refreshed, a8=False,
                            shipped=None):
    """Every missing, unexpected or unequal field of a record's `refresh` proof (constraint 14; a closed schema, P15), each naming
    the field, and each bound to the enclosing record: `arms` / `heads` (the record's refreshed commits), `part1_sha256` /
    `part1_heads` (part 1's Wave 1 record it names), `sections`, `plan_reference` / `plan_refreshed` ({commit, key, pair}; A8: the
    reference commit is the stage-3 v8's `x_commit` the proof names), `shipped` (the record's shipped main; None: any recorded
    one of `SHIPPED_SOURCES`). Checked: both commit sets, the pins, the served configuration (entry / globals / gitlinks / locks
    equal; both sides' gitlinks build s4's pins, F5), every venv manifest present, equal and recorded, every refreshed worktree
    clean, the plan derived on both sides, equal, no one-sided constant, under a `.venv-bench` interpreter, and (A8) every C397
    identity field equal and the files the plan's."""
    if not isinstance(refresh, dict):
        return ["refresh: the proof of the arm refresh is missing (constraint 14)"]
    arms = sorted(arms)
    problems = _closed(refresh, REFRESH_FIELDS + (("a8",) if a8 else ()), "refresh")

    def field(obj, *path):
        for key in path:
            obj = obj.get(key) if isinstance(obj, dict) else None
        return obj

    if refresh.get("constraint") != REFRESH_CONSTRAINT:
        problems.append(f"refresh.constraint {refresh.get('constraint')!r} is not {REFRESH_CONSTRAINT!r}")
    if refresh.get("arms") != arms:
        problems.append(f"refresh.arms {refresh.get('arms')!r} are not the record's arms {arms}")
    problems += _closed(refresh.get("heads"), arms, "refresh.heads") if "heads" in refresh else []
    for arm in arms:
        got = field(refresh, "heads", arm)
        if not _HEX40.fullmatch(str(got)):
            problems.append(f"refresh.heads.{arm}: missing (the refreshed commit)")
        elif got != (heads or {}).get(arm):
            problems.append(f"refresh.heads.{arm} {str(got)[:12]} is not the record's {arm} commit {str((heads or {}).get(arm))[:12]}")
    p1 = refresh.get("part1")
    if "part1" in refresh:
        problems += _closed(p1, ("record_sha256", "heads"), "refresh.part1")
        problems += _closed(field(p1, "heads"), ST4.record_arms, "refresh.part1.heads") if isinstance(p1, dict) and "heads" in p1 else []
    if not _HEX64.fullmatch(str(field(p1, "record_sha256"))):
        problems.append("refresh.part1.record_sha256: missing (part 1's record self-hash)")
    elif field(p1, "record_sha256") != part1_sha256:
        problems.append("refresh.part1.record_sha256 is not the sha256 of part 1's Wave 1 record the record names")
    for arm in ST4.record_arms:
        got = field(p1, "heads", arm)
        if not _HEX40.fullmatch(str(got)):
            problems.append(f"refresh.part1.heads.{arm}: missing (part 1's commit)")
        elif got != (part1_heads or {}).get(arm):
            problems.append(f"refresh.part1.heads.{arm} is not part 1's Wave 1 record's stack_head_{arm}")
    pins = refresh_pins()
    if refresh.get("pins") != pins:
        problems.append(f"refresh.pins {_short(refresh.get('pins'))} are not build s4's pins")
    sh = refresh.get("shipped")
    if "shipped" in refresh:
        problems += _closed(sh, ("main_commit", "source"), "refresh.shipped")
    if not _HEX40.fullmatch(str(field(sh, "main_commit"))):
        problems.append("refresh.shipped.main_commit: missing (the refreshed family's shipped base)")
    elif shipped is not None and field(sh, "main_commit") != shipped:
        problems.append(f"refresh.shipped.main_commit {str(field(sh, 'main_commit'))[:12]} is not the record's shipped main "
                        f"{str(shipped)[:12]}")
    if field(sh, "source") not in SHIPPED_SOURCES:
        problems.append(f"refresh.shipped.source {field(sh, 'source')!r} is not one of {list(SHIPPED_SOURCES)}")
    for name in ("served", "venv", "clean"):
        if name in refresh:
            problems += _closed(refresh.get(name), arms, f"refresh.{name}")
    for arm in arms:
        if isinstance(field(refresh, "served"), dict) and arm in refresh["served"]:
            problems += _closed(field(refresh, "served", arm), ("part1", "refreshed"), f"refresh.served.{arm}")
            for side in ("part1", "refreshed"):
                if isinstance(field(refresh, "served", arm, side), dict):
                    problems += _closed(field(refresh, "served", arm, side), SERVED_FIELDS, f"refresh.served.{arm}.{side}")
        for key in SERVED_FIELDS:
            a, b = field(refresh, "served", arm, "part1", key), field(refresh, "served", arm, "refreshed", key)
            if a is None or b is None:
                problems.append(f"refresh.served.{arm}.{key}: missing ({'part 1' if a is None else 'refreshed'})")
            elif a != b:
                problems.append(f"refresh.served.{arm}.{key}: part 1 {_short(a)} != refreshed {_short(b)}")
        for side, label in (("part1", "part 1"), ("refreshed", "refreshed")):
            links = field(refresh, "served", arm, side, "gitlinks")
            if isinstance(links, dict) and {k: links.get(k) for k in pins} != pins:
                problems.append(f"refresh.served.{arm}.gitlinks: {label}'s {_short(links)} are not build s4's pins")
        if isinstance(field(refresh, "venv"), dict) and arm in refresh["venv"]:
            problems += _closed(field(refresh, "venv", arm), ("part1", "refreshed", "manifest"), f"refresh.venv.{arm}")
        for venv in REFRESH_VENVS:
            a, b = field(refresh, "venv", arm, "part1", venv), field(refresh, "venv", arm, "refreshed", venv)
            if not (_HEX64.fullmatch(str(a)) and _HEX64.fullmatch(str(b))):
                problems.append(f"refresh.venv.{arm}.{venv}: missing ({'part 1' if not _HEX64.fullmatch(str(a)) else 'refreshed'}"
                                " manifest)")
            elif a != b:
                problems.append(f"refresh.venv.{arm}.{venv}: the part-1 and refreshed manifests differ")
        manifest = field(refresh, "venv", arm, "manifest")
        if not isinstance(manifest, dict):
            problems.append(f"refresh.venv.{arm}.manifest: missing (the recorded manifests)")
        else:
            problems += _closed(manifest, REFRESH_VENVS, f"refresh.venv.{arm}.manifest")
            for venv in REFRESH_VENVS:
                m = manifest.get(venv)
                if not isinstance(m, dict) or set(m) != {"interpreter", "startup", "distributions"}:
                    problems.append(f"refresh.venv.{arm}.manifest.{venv}: missing or not a venv manifest")
                elif canonical_sha256(m) != field(refresh, "venv", arm, "part1", venv):
                    problems.append(f"refresh.venv.{arm}.manifest.{venv}: not the recorded manifest (sha256)")
        cl = field(refresh, "clean", arm)
        if isinstance(field(refresh, "clean"), dict) and arm in refresh["clean"]:
            problems += _closed(cl, ("allowed", "refused", "allowlist"), f"refresh.clean.{arm}")
        refused = field(cl, "refused")
        if not isinstance(refused, list) or not isinstance(field(cl, "allowed"), list):
            problems.append(f"refresh.clean.{arm}: missing (the clean check)")
        elif refused:
            problems.append(f"refresh.clean.{arm}: entries outside the allowlist {refused}")
        if field(cl, "allowlist") != list(CLEAN_ALLOWLIST):
            problems.append(f"refresh.clean.{arm}.allowlist is not the constraint-14 allowlist")
    plan = refresh.get("plan")
    if "plan" in refresh:
        problems += _closed(plan, REFRESH_PLAN_FIELDS, "refresh.plan")
    if field(plan, "sections") != list(sections):
        problems.append(f"refresh.plan.sections {field(plan, 'sections')!r} are not {list(sections)}")
    want_ref = dict(plan_reference)
    if a8:
        x_commit = field(refresh, "a8", "stage3_v8", "x_commit")
        if want_ref.get("commit") is not None and want_ref["commit"] != x_commit:
            problems.append("refresh.a8.stage3_v8.x_commit is not the reference commit the record names")
        want_ref["commit"] = x_commit
    for side, want in (("reference", want_ref), ("refreshed", dict(plan_refreshed))):
        got, want = field(plan, side), dict(want, pair=list(want.get("pair") or ()))
        if not isinstance(got, dict):
            problems.append(f"refresh.plan.{side}: missing (the record's {_short(want)})")
            continue
        problems += _closed(got, ("commit", "key", "pair"), f"refresh.plan.{side}")
        problems += [f"refresh.plan.{side}.{k} {got.get(k)!r} is not the record's {want[k]!r}" for k in ("commit", "key", "pair")
                     if k in got and got.get(k) != want[k]]
        if not _HEX40.fullmatch(str(want.get("commit"))):
            problems.append(f"refresh.plan.{side}.commit: the record names no commit ({want.get('commit')!r})")
    a, b = field(plan, "reference_sha256"), field(plan, "refreshed_sha256")
    if _HEX64.fullmatch(str(a)) and _HEX64.fullmatch(str(b)) and a != b:
        problems.append("refresh.plan: the reference and refreshed plans differ")
    elif not (_HEX64.fullmatch(str(a)) and _HEX64.fullmatch(str(b))) or field(plan, "data") is None:
        problems.append("refresh.plan: missing (the plan derived on both sides)")
    elif canonical_sha256(field(plan, "data")) != b:
        problems.append("refresh.plan.data: not the recorded plan sha256")
    elif not isinstance(field(plan, "data"), dict) or not set(sections) <= set(field(plan, "data")):
        problems.append(f"refresh.plan.data: lacks a section of {list(sections)}")
    if field(plan, "constants_one_side") != {}:
        problems.append(f"refresh.plan.constants_one_side: {_short(field(plan, 'constants_one_side'))} (a one-sided constant "
                        "is a plan difference)")
    interp = field(plan, "interpreter")
    if not isinstance(interp, dict) or set(interp) != {"arm", "python", "realpath", "version"} or interp.get("arm") not in arms \
            or not str(interp.get("python")).endswith("/" + PLAN_PYTHON_REL.as_posix()) or not interp.get("version"):
        problems.append(f"refresh.plan.interpreter {_short(interp)} is not an arm worktree's {PLAN_PYTHON_REL.as_posix()}")
    if a8:
        a8doc = refresh.get("a8")
        if "a8" in refresh:
            problems += _closed(a8doc, REFRESH_A8_FIELDS, "refresh.a8")
            problems += _closed(field(a8doc, "stage3_v8"), ("path", "sha256", "x_commit", "erratum"), "refresh.a8.stage3_v8") \
                if isinstance(a8doc, dict) and "stage3_v8" in a8doc else []
            problems += _closed(field(a8doc, "fields"), A8_IDENTITY_FIELDS, "refresh.a8.fields") \
                if isinstance(a8doc, dict) and "fields" in a8doc else []
        fields = field(a8doc, "fields")
        for key in A8_IDENTITY_FIELDS:
            s3, new = field(fields, key, "stage3"), field(fields, key, "refreshed")
            if not s3 or not new:
                problems.append(f"refresh.a8.fields.{key}: missing ({'stage 3' if not s3 else 'refreshed'})")
            elif s3 != new:
                problems.append(f"refresh.a8.fields.{key}: stage 3's A8 decider {_short(s3)} != refreshed {_short(new)}")
        files = field(a8doc, "files")
        if not isinstance(files, dict) or not files:
            problems.append("refresh.a8.files: missing (the carrier / probe / plugin files)")
        elif files != field(plan, "data", "tg2", "files"):
            problems.append("refresh.a8.files: not the refreshed plan's tg2 files")
        if field(a8doc, "stage3_v8", "path") != STAGE3_A8_V8_REL.as_posix():
            problems.append(f"refresh.a8.stage3_v8.path is not {STAGE3_A8_V8_REL.as_posix()}")
        if not _HEX64.fullmatch(str(field(a8doc, "stage3_v8", "sha256"))):
            problems.append("refresh.a8.stage3_v8.sha256: missing (stage 3's A8 decider v8 record)")
        if not _HEX40.fullmatch(str(field(a8doc, "stage3_v8", "x_commit"))):
            problems.append("refresh.a8.stage3_v8.x_commit: missing (the reference plan's commit)")
        erratum = field(a8doc, "stage3_v8", "erratum")       # S33-P13: S31-P6's correction, when the comparison used it
        if erratum is not None and not (isinstance(erratum, dict) and set(erratum) == {"path", "sha256"}
                                        and erratum.get("path") == STAGE3_A8_ERRATUM_REL.as_posix()
                                        and isinstance(erratum.get("sha256"), str) and _HEX64.fullmatch(erratum["sha256"])):
            problems.append(f"refresh.a8.stage3_v8.erratum {_short(erratum)} is not null or {{path: "
                            f"{STAGE3_A8_ERRATUM_REL.as_posix()}, sha256}}")
    return problems


def stage3_a8_v8(repo=None):
    """Stage 3's A8 decider v8 record (`benchmark/results/m76/wave2.tg2/run/v8_base.json`, committed and unmodified in `repo`,
    default `STACK_REPO`): ({path, sha256, doc, effective, erratum}, problems). S33-P13: `effective` = `doc` read through S31-P6's
    sealed erratum (`v8_erratum.json` beside it) when one exists — committed, unmodified and valid for this record
    (`p426_erratum.a8_v8_erratum_problems`); `erratum` = {path, sha256} of it, or None when absent. An invalid or uncommitted
    erratum is a problem and corrects nothing (`effective` = `doc`)."""
    rel = STAGE3_A8_V8_REL.as_posix()
    repo = STACK_REPO if repo is None else repo
    data, problems = committed_file(repo, rel)
    doc = None
    if data is not None:
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            problems = problems + [f"{rel} is not JSON"]
    if isinstance(doc, dict):
        problems += record_identity_problems(doc, ST3, rel)
        if tuple(doc.get("arms") or ()) != ST3.tg2_pair or doc.get("corpus") != "tg2":
            problems.append(f"{rel} is not stage 3's tg2 v8 of the pair {list(ST3.tg2_pair)}")
    elif data is not None and not problems:
        problems.append(f"{rel} is not a v8 record")
    effective, erratum = (dict(doc) if isinstance(doc, dict) else doc), None
    err_rel = STAGE3_A8_ERRATUM_REL.as_posix()
    epath = Path(repo) / err_rel
    tracked = _git_bytes(Path(repo), "show", f"HEAD:./{err_rel}") is not None
    if isinstance(doc, dict) and (tracked or epath.exists() or epath.is_symlink()):   # Sol P1: absent only when nowhere
        from bench.p426_erratum import a8_v8_erratum_problems   # S34-P3: the leaf, never p426_verify (tg1's core)
        if epath.is_symlink() or (epath.exists() and not epath.is_file()):
            edata, eproblems = None, [f"{err_rel} is not a regular file"]
        else:
            edata, eproblems = committed_file(repo, err_rel)
        edoc = None
        if not eproblems:
            try:
                edoc = json.loads(edata.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                eproblems = [f"{err_rel} is not JSON"]
        if not eproblems:
            eproblems = [f"{err_rel}: {p}" for p in a8_v8_erratum_problems(edoc, doc)]
        if not eproblems and edoc.get("sha256") != STAGE3_A8_ERRATUM_SEAL:
            eproblems = [f"{err_rel} is not S31-P6's sealed erratum (sha256 {str(edoc.get('sha256'))[:16]}…)"]
        if eproblems:
            problems += [f"stage 3's A8 v8 erratum: {p}" for p in eproblems]
        else:
            effective[edoc["field"]] = edoc["corrected"]
            erratum = dict(path=err_rel, sha256=hashlib.sha256(edata).hexdigest())
    return dict(path=rel, sha256=None if data is None else hashlib.sha256(data).hexdigest(), doc=doc, effective=effective,
                erratum=erratum), problems


PART1_TG1_V8_REL = Path("benchmark") / "results" / KV_NS / ST4.ns["wave2"] / "run" / "v8_base.json"   # D3: part 1's tg1 v8
TG1_IDENTITY_FIELDS = ("probe_code_sha256", "scaffold_policy_sha256", "generation_identity_sha256")


def part1_tg1_v8(repo=None):
    """Part 1's tg1 v8 record (`benchmark/results/m76/wave2.st4/run/v8_base.json`, committed and unmodified in `repo`, default
    `STACK_REPO`; a part-1 tg1 v8 of the pair (x, v)): ({path, sha256, doc}, problems). Item 9 (D3): part 2's tg1 v8 binds its
    probe identity (the probe closure with its plugins and carrier, C179) against it, as A8 binds stage 3's."""
    rel = PART1_TG1_V8_REL.as_posix()
    data, problems = committed_file(STACK_REPO if repo is None else repo, rel)
    doc = None
    if data is not None:
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            problems = problems + [f"{rel} is not JSON"]
    if isinstance(doc, dict):
        problems += record_identity_problems(doc, ST4, rel)
        if tuple(doc.get("arms") or ()) != ST4.pair or doc.get("corpus", "tg1") != "tg1":
            problems.append(f"{rel} is not part 1's tg1 v8 of the pair {list(ST4.pair)}")
    elif data is not None and not problems:
        problems.append(f"{rel} is not a v8 record")
    return dict(path=rel, sha256=None if data is None else hashlib.sha256(data).hexdigest(), doc=doc), problems


def tg1_identity_problems(doc):
    """Item 9 (D3): a part-2 tg1 v8's `tg1_part1` binding — part 1's tg1 v8 {path, sha256} and every probe identity field equal
    on both sides ({part1, refreshed}) and equal to the v8's own field; a closed schema."""
    rec = doc.get("tg1_part1")
    problems = _closed(rec, ("path", "sha256", "fields"), "tg1_part1")
    if not isinstance(rec, dict):
        return problems
    if rec.get("path") != PART1_TG1_V8_REL.as_posix():
        problems.append(f"tg1_part1.path is not {PART1_TG1_V8_REL.as_posix()}")
    if not _HEX64.fullmatch(str(rec.get("sha256"))):
        problems.append("tg1_part1.sha256: missing (part 1's tg1 v8 record)")
    fields = rec.get("fields")
    problems += _closed(fields, TG1_IDENTITY_FIELDS, "tg1_part1.fields") if isinstance(fields, dict) else \
        ["tg1_part1.fields: missing"]
    for key in TG1_IDENTITY_FIELDS:
        p1 = (fields or {}).get(key, {}).get("part1") if isinstance((fields or {}).get(key), dict) else None
        new = (fields or {}).get(key, {}).get("refreshed") if isinstance((fields or {}).get(key), dict) else None
        if not p1 or not new:
            problems.append(f"tg1_part1.fields.{key}: missing ({'part 1' if not p1 else 'refreshed'})")
        elif p1 != new:
            problems.append(f"tg1_part1.fields.{key}: part 1's tg1 v8 {_short(p1)} != refreshed {_short(new)}")
        elif new != doc.get(key):
            problems.append(f"tg1_part1.fields.{key}: not the v8's own {key}")
    return problems


def part1_record_and_sha(path):
    """(part 1's Wave 1 record, its self-hash, problems): sealed, a part-1 record of the Wave 1 kind."""
    try:
        doc = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return None, None, [f"part 1's Wave 1 record {Path(path).name} is missing or unreadable"]
    if not isinstance(doc, dict):
        return None, None, ["part 1's Wave 1 record is not an object"]
    problems = [] if _sealed_ok(doc) else ["the part-1 record's self-hash does not verify"]
    problems += record_identity_problems(doc, ST4, "the part-1 record")
    if doc.get("kind") != KIND_ST4_WAVE1:
        problems.append(f"the part-1 record's kind {doc.get('kind')!r} is not {KIND_ST4_WAVE1!r}")
    return doc, doc.get("sha256"), problems


def part2_record(workdir):
    """(the part-2 Wave 1 record | None when it does not exist, problems): sealed and a part-2 record when it exists."""
    path = kv_frozen_path(Path(workdir), ST4P2.build, stage=ST4P2)
    if not Path(path).exists():
        return None, []
    try:
        doc = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return None, [f"the part-2 Wave 1 record {Path(path).name} is unreadable"]
    if not isinstance(doc, dict) or not _sealed_ok(doc):
        return None, [f"the part-2 Wave 1 record {Path(path).name}: its self-hash does not verify"]
    problems = record_identity_problems(doc, ST4P2, "the part-2 Wave 1 record")
    return (doc, problems) if not problems else (None, problems)


def st4_arms_refreshed(commits, workdir=None):
    """True unless every arm commit ({arm: commit}) is part 1's own (its Wave 1 record's `stack_head_<arm>`); an unreadable
    part-1 record counts as refreshed (the clean check then applies: fail closed)."""
    wd = _workdir_root(workdir)
    if not wd:
        return True
    try:
        part1 = json.loads(kv_frozen_path(Path(*wd), ST4.build, stage=ST4).read_bytes())
    except (OSError, ValueError):
        return True
    return not (isinstance(part1, dict) and all(c and c == part1.get(f"stack_head_{a}") for a, c in commits.items()))


def refresh_binding_problems(refresh, heads, part1, arms, a8=False):
    """Part 1's tg2 v8's refreshed commits (`heads` {arm: commit}) bound to part 1 through its `refresh` proof
    (`refresh_record_problems` with the enclosing v8's commits, part 1's Wave 1 record `part1` (sha256, commits), the tg2 plan of
    stage 3's A8 decider and the refreshed V commit)."""
    part1 = part1 if isinstance(part1, dict) else {}
    return refresh_record_problems(
        refresh, arms=arms, heads=heads, part1_sha256=part1.get("sha256"),
        part1_heads={arm: part1.get(f"stack_head_{arm}") for arm in ST4.record_arms}, sections=("tg2",),
        plan_reference=dict(commit=None, key=ST3.key, pair=list(ST3.tg2_pair)),
        plan_refreshed=dict(commit=heads.get("v"), key=ST4.key, pair=list(arms)), a8=a8)


def refresh_env_reference(record, arm):
    """The env manifests ({venv: manifest}) a refreshed arm's execution must equal, from the record it runs under: a record's
    `refresh.venv.<arm>.manifest` (the part-2 Wave 1 record, part 1's tg2 v8) or `refresh_env.<arm>` (a rehearsal manifest /
    positives record on refreshed arms); None when the record holds none."""
    if not isinstance(record, dict):
        return None
    got = (((record.get("refresh") or {}).get("venv") or {}).get(arm) or {}).get("manifest") \
        if isinstance(record.get("refresh"), dict) else None
    if got is None and isinstance(record.get("refresh_env"), dict):
        got = record["refresh_env"].get(arm)
    return got if isinstance(got, dict) else None


def env_differences(reference, got, what):
    """Every difference between two env manifests ({venv: manifest}), each named (`manifest_differences`); a missing one refuses."""
    if not isinstance(reference, dict):
        return [f"{what}: no recorded env manifest to compare with (constraint 14)"]
    if not isinstance(got, dict):
        return [f"{what}: the env manifest is missing (constraint 14)"]
    out = []
    for venv in REFRESH_VENVS:
        out += manifest_differences(reference.get(venv), got.get(venv), f"{what} venv {venv}", labels=("the record", "now"))
    return out


def refresh_env_problems(root, reference, what):
    """Item 3 (P12): the worktree's env manifests recomputed now (`env_manifest`) equal `reference` ({venv: manifest}, the record
    the execution runs under) — every difference named; a missing reference refuses."""
    if not isinstance(reference, dict):
        return [f"{what}: the record holds no env manifest of this arm (constraint 14: recomputed and compared before every "
                "execution)"]
    return env_differences(reference, env_manifest(root), f"{what} (recorded vs now)")


def refresh_execution_problems(root, idn, reference, what):
    """Item 3: before an execution on a refreshed arm worktree — the `--ignored` clean check with the skip-worktree /
    assume-unchanged check (`tree_clean_problems`) and the env manifests against the record's (`refresh_env_problems`)."""
    return tree_clean_problems(root, idn) + refresh_env_problems(root, reference, what)


# ---------------------------------------------------------------------------------------- committed readouts (constraints 8, 10)
STACK_REPO = Path(__file__).resolve().parents[2]          # the checkout this code runs from (its committed readouts)


def committed_file(repo, rel):
    """(bytes | None, problems): `rel` in the checkout `repo` is present, tracked and unmodified (its working-tree bytes equal
    the blob committed at HEAD)."""
    repo = Path(repo)
    try:
        data = (repo / rel).read_bytes()
    except OSError:
        return None, [f"{Path(rel).as_posix()} is absent"]
    head = _git_bytes(repo, "show", f"HEAD:./{Path(rel).as_posix()}")
    if head is None:
        return data, [f"{Path(rel).as_posix()} is not tracked (not committed at HEAD)"]
    if head != data:
        return data, [f"{Path(rel).as_posix()} is modified (its bytes differ from the blob committed at HEAD)"]
    return data, []


def readout_axis(sig, axis):
    """{verdict, loss_bound_pp, look} of `axis` in a SIGNALS record at its deciding look (as `p426_signals._final_of`):
    `verdict` is the B7 verdict (PASS / LOSS / UNDECIDED), else `pending` / `incomplete` (its status) or `absent`."""
    axes = sig.get("axes") if isinstance(sig, dict) and isinstance(sig.get("axes"), dict) else {}
    rec = axes.get(axis)
    if not isinstance(rec, dict):
        return dict(verdict="absent", loss_bound_pp=None, look=None)
    if axis == "A1":
        final = next((lk for lk in rec.get("looks") or [] if isinstance(lk, dict) and "verdict" in lk
                      and lk.get("look") == rec.get("final_look")), None)
    elif axis == "A5":
        final = rec.get("verdict") if isinstance(rec.get("verdict"), dict) and "verdict" in rec["verdict"] else None
    else:
        final = rec if "verdict" in rec else None
    if final is None:
        status = str(rec.get("status") or "pending")
        return dict(verdict="incomplete" if status.startswith("incomplete") else "pending", loss_bound_pp=None, look=None)
    lb = final.get("loss_bound")
    return dict(verdict=final.get("verdict"), loss_bound_pp=None if not isinstance(lb, (int, float)) else round(100 * lb, 6),
                look=final.get("look"))


def part1_signals(repo=None):
    """Part 1's committed readout (`benchmark/results/m76/st4/SIGNALS.json`, the typed foreign input of constraints 8 / 10):
    {path, sha256, doc, problems} — tracked and unmodified in `repo` (default `STACK_REPO`), a part-1 (V − X) record."""
    rel = PART1_SIGNALS_REL.as_posix()
    data, problems = committed_file(STACK_REPO if repo is None else repo, rel)
    doc = None
    if data is not None:
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            problems = problems + [f"{rel} is not JSON"]
    if isinstance(doc, dict):
        header = doc.get("header") if isinstance(doc.get("header"), dict) else {}
        problems += record_identity_problems(header, ST4, f"{rel} header")
        if header.get("pair") != list(ST4.pair):
            problems.append(f"{rel} is the pair {header.get('pair')!r}, not part 1's {list(ST4.pair)}")
    elif data is not None and not problems:
        problems.append(f"{rel} is not a SIGNALS record")
    return dict(path=rel, sha256=None if data is None else hashlib.sha256(data).hexdigest(), doc=doc, problems=problems)


def a8_trigger(repo=None):
    """C404: the part-1 tg2 v8 runs only when part 1's committed, unmodified SIGNALS.json shows A7's V − X verdict exactly PASS.
    Returns ({path, sha256, a7_verdict}, problems)."""
    got = part1_signals(repo)
    a7 = readout_axis(got["doc"], "A7")["verdict"] if isinstance(got["doc"], dict) else "absent"
    problems = list(got["problems"])
    if a7 != "PASS":
        problems.append(f"A8 trigger (C404): part 1's A7 V − X verdict is {a7!r}, not PASS ({got['path']})")
    return dict(path=got["path"], sha256=got["sha256"], a7_verdict=a7), problems


# ---------------------------------------------------------------------------------------- the artifact enumeration (S32-P5 AC2)
# Every artifact kind an identity produces or reads, its builder and whether it is a name (classified by `identity_of_name`)
# or a path (classified by `path_identity`; workdir-relative kinds below `$STACK_WORKDIR`, the others repo-relative).
ARTIFACT_KINDS = {
    "record_fields": "the identity fields a new record carries (`Identity.fields`)",
    "tune": "Wave 1 tunes (`kv_tune`: every axis × arm × block × tier, smokes)",
    "wave1_leg": "Wave 1 leg names (`kv_leg_name`)",
    "rows": "row stems below `benchmark/results/<entry>/` (`plan_leg_kv` stems)",
    "wave1_dossier": "Wave 1 dossiers `benchmark/results/m76/<wave1 ns>/<leg>/` and its `run/` records",
    "frozen": "the Wave 1 frozen record (`kv_frozen_path`)",
    "scratch": "the Wave 1 scratch / receipts root (`kv_scratch`)",
    "tg1_attempt": "tg1 attempts `<tg1 leg>.a<n>` (`tg1_leg_name`; pilot, s1–s3, reload, makeup)",
    "tg1_rehearsal": "tg1 rehearsal legs (`tg1_rehearsal_name`)",
    "wave2_ns": "the Wave 2 (tg1) namespace, its `run/` records and `pairs/` dossiers (`stage_results(…, 'wave2')`)",
    "wave2_scratch": "the tg1 out-base root (`kv_wave2_scratch`)",
    "rehearsal_scratch": "the tg1 rehearsal scratch (`kv_rehearsal_scratch`)",
    "review_scratch": "the harvest's local review files (`kv_review_scratch`)",
    "readout": "B8.json / SIGNALS.{md,json} and (only with a tg2 pair) B8-A8.json (`stage_readout`)",
    "panel_ns": "panel members (`stage_results(…, 'panel')`)",
    "tg2_attempt": "tg2 attempts (`tg2_leg_name`: pilot, s1, s2, reload; only with a tg2 pair)",
    "tg2_rehearsal": "tg2 rehearsal legs (`tg2_rehearsal_name`)",
    "tg2_ns": "the tg2 namespace, its `run/` records and `pairs/` dossiers (`stage_results(…, 'tg2')`)",
    "tg2_positives": "the tg2 positives record `<tg2 ns>/run/positives.json` (beside v8_base.json; only with a tg2 pair)",
    "tg2_scratch": "the tg2 out-base root (`kv_tg2_scratch`)",
    "tg2_rehearsal_scratch": "the tg2 rehearsal scratch (`kv_tg2_rehearsal_scratch`)",
}
NAME_KINDS = ("tune", "wave1_leg", "tg1_attempt", "tg1_rehearsal", "tg2_attempt", "tg2_rehearsal")
WORKDIR_KINDS = ("frozen", "scratch", "wave2_scratch", "rehearsal_scratch", "review_scratch", "tg2_scratch",
                 "tg2_rehearsal_scratch")


def identity_artifacts(stage=None, part=None, *, workdir=Path("$STACK_WORKDIR"), entry=None):
    """{kind: sorted [str]} of every `ARTIFACT_KINDS` artifact of an identity (`record_fields`: its JSON). Names are bare names;
    `WORKDIR_KINDS` are paths below `workdir`; the rest repo-relative. A kind the identity does not have (tg2 under part 2) is []."""
    idn = identity(stage, part)
    entry = entry or p426_ids.ENTRY
    pair = idn.pair or ST3.tg2_pair
    build = idn.build or "s3"
    kinds = [k for k in KV_W1_KINDS if k not in (idn.w1_dropped if not idn.default else KV_W1_DROPPED.get(build, {}))]
    tunes, legs = set(), set()
    for kind in kinds:
        for arm in pair:
            sels = [("smoke", 1), (1, 1), (2, 1)] + ([(1, 2), (2, 2)] if kind in KV_TIERED_AXES else [])
            for sel, tier in sels:
                legs.add(kv_leg_name(kind, arm, sel, tier, stage=idn))
                tunes.add(kv_tune(arm, None if sel == "smoke" else sel, sel == "smoke", tier, axis=kind, stage=idn))
    stems = {"math500": "math500", "cjudge": "cjudge", "vision": "vision_gate", "reasoning": "reasoning"}
    rows = {f"benchmark/results/{entry}/{stems[k]}.{t}" for k in stems for t in tunes if k in kinds and
            (k == "math500" or "-t2-" not in t) and "-lc-" not in t}
    rows |= {f"benchmark/results/{entry}/{r}.{t}" for r in ("retrieval", "reasoning") for t in tunes if "-lc-" in t}
    w1 = stage_results(idn, "wave1")
    w2 = stage_results(idn, "wave2")
    sessions = ("pilot", "s1", "s2", "s3", "reload", "makeup")
    ref, test = pair
    out = dict(
        record_fields=[json.dumps(idn.fields, sort_keys=True)],
        tune=sorted(tunes), wave1_leg=sorted(legs), rows=sorted(rows),
        wave1_dossier=sorted({(w1 / leg).as_posix() for leg in legs} | {(w1 / "run").as_posix()}),
        frozen=[kv_frozen_path(workdir, build, stage=idn).as_posix()],
        scratch=[kv_scratch(workdir, idn).as_posix()],
        tg1_attempt=sorted(f"{tg1_leg_name(arm, s, idn)}.a1" for arm in pair for s in sessions),
        tg1_rehearsal=sorted(tg1_rehearsal_name(r, idn) for r in (ref, test, "mismatch", "kill")),
        wave2_ns=sorted((w2 / sub).as_posix() for sub in ("", "run", "pairs")),
        wave2_scratch=[(Path(workdir) / idn.wave2_scratch).as_posix()],
        rehearsal_scratch=[(Path(workdir) / idn.rehearsal_scratch).as_posix()],
        review_scratch=[(Path(workdir) / idn.review_scratch).as_posix()],
        readout=sorted(stage_readout(idn, n).as_posix() for n in ("B8.json", "SIGNALS.md", "SIGNALS.json")
                       + (("B8-A8.json",) if idn.tg2_pair is not None else ())),     # S32-P5 P3: no B8-A8 without tg2
        panel_ns=[stage_results(idn, "panel").as_posix()],
        tg2_attempt=[], tg2_rehearsal=[], tg2_ns=[], tg2_positives=[], tg2_scratch=[], tg2_rehearsal_scratch=[])
    if idn.tg2_pair is not None:
        r2, t2 = idn.tg2_pair
        t2ns = stage_results(idn, "tg2")
        out.update(tg2_attempt=sorted(f"{tg2_leg_name(arm, s, idn)}.a1" for arm in idn.tg2_pair
                                      for s in ("pilot", "s1", "s2", "reload")),
                   tg2_rehearsal=sorted([tg2_rehearsal_name(t2, "r2", idn), tg2_rehearsal_name(r2, "r3", idn)]),
                   tg2_ns=sorted((t2ns / sub).as_posix() for sub in ("", "run", "pairs")),
                   tg2_positives=[(t2ns / "run" / "positives.json").as_posix()],
                   tg2_scratch=[(Path(workdir) / idn.tg2_scratch).as_posix()],
                   tg2_rehearsal_scratch=[(Path(workdir) / idn.tg2_rehearsal_scratch).as_posix()])
    assert set(out) == set(ARTIFACT_KINDS)
    return out
