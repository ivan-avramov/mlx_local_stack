"""Delivery-2 adapters (designer ruling): where a failure came only from a guessed name / shape of the assumed surface (ambiguity A1)
and the candidate offers the same behaviour under another name, the call is mapped here — never an assertion. Installed by importing
`support` (which imports this module last). Each adapter applies only when `stage=4` is passed; stage 3 calls fall through untouched."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from bench import p426_freeze as fz
from bench import p426_harvest as H
from bench import p426_plan as PL
from bench.tests.s31d_frozen import support as T


def install():
    if getattr(PL, "_s31d_adapted", False):
        return
    PL._s31d_adapted = True

    # (1) `harvest.namespace_root(..., stage=)` -> the candidate's namespace label `wave2.st4`
    orig_ns = H.namespace_root

    def namespace_root(namespace="wave2", lever="mtp", stage=None):
        if stage in (None, 3):
            return orig_ns(namespace, lever)
        return orig_ns(f"{namespace}.{PL.STAGE_TAG[stage]}", lever)
    H.namespace_root = namespace_root

    # (2) `kv_pair_commit_problems / kv_arm_commit_problems(..., stage=4, main_root=)` -> `st4_record_problems(record, roots, entry)`
    def record_of(main_root, entry, heads):
        main = T.git(main_root, "rev-parse", "HEAD")
        rec = dict(kind=PL.KIND_ST4_WAVE1, stage=4, shipped=dict(main_commit=main, entry_sha256=None), **heads)
        try:
            rec["shipped"]["entry_sha256"] = PL.canonical_entry_sha256(PL.registry_at(main_root, main) or "", entry)
        except ValueError as exc:
            return rec, [f"shipped main: {exc}"]
        return rec, []

    def roots_of(anchor, **given):
        parent = Path(anchor).parent
        roots = {a: parent / f"m76-st4-{a}" for a in ("n16", "x", "v")}
        roots.update({a: Path(r) for a, r in given.items()})
        return roots

    orig_pair, orig_arm = PL.kv_pair_commit_problems, PL.kv_arm_commit_problems

    def kv_pair_commit_problems(ref_root, test_root, pair, entry, stage=None, main_root=None):
        if stage in (None, 3):
            return orig_pair(ref_root, test_root, pair, entry)
        roots = roots_of(ref_root, x=ref_root, v=test_root)
        heads = {f"stack_head_{a}": T.git(r, "rev-parse", "HEAD") for a, r in roots.items()}
        rec, early = record_of(main_root, entry, heads)
        return early or PL.st4_record_problems(rec, roots, entry)

    def kv_arm_commit_problems(record, arm, root, entry, stage=None, main_root=None):
        if stage in (None, 3):
            return orig_arm(record, arm, root, entry)
        roots = roots_of(root, **{arm: root})
        heads = {f"stack_head_{a}": T.git(r, "rev-parse", "HEAD") for a, r in roots.items() if a != arm}
        heads[f"stack_head_{arm}"] = record.get(f"stack_head_{arm}") or T.git(root, "rev-parse", "HEAD")
        heads["stack_head_n16"] = record["stack_head_n16"]
        rec, early = record_of(main_root, entry, heads)
        return early or PL.st4_record_problems(rec, roots, entry)
    PL.kv_pair_commit_problems, PL.kv_arm_commit_problems = kv_pair_commit_problems, kv_arm_commit_problems

    # (3) `freeze.stage4_v8_problems(v8, wave1_record)` -> `st4_v8_wave1_problems(base, wd)` (reads the Wave 1 record from the wd)
    def stage4_v8_problems(v8, wave1):
        with tempfile.TemporaryDirectory() as wd:
            path = PL.kv_frozen_path(wd, "s4", stage=4)
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(wave1))
            return fz.st4_v8_wave1_problems(v8, wd)
    fz.stage4_v8_problems = stage4_v8_problems
