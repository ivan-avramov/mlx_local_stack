#!/usr/bin/env python3
"""Delete opencode's internal undo snapshots of harvested runs (L83): `$STACK_WORKDIR/opencode-probe-v2/run-<id>/data/opencode/snapshot`
holds hundreds of thousands of small files per campaign, no code reads them and the harvest skips them on purpose. The run's
database and logs stay. A step after harvest, never of the probe (its code hash is part of the resume identity).

  python -m bench.opencode_snapshots            lists what would go and what stays, and why
  python -m bench.opencode_snapshots --apply    deletes the snapshots of harvested runs

Harvested = the run id stands in a committed file under `benchmark/results/` on `main` or on `evidence`. With any probe or chain
process alive, --apply deletes nothing (rc 2). rc 0 = done or listed.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import paths  # noqa: E402

RUN_ID = r"run-20[0-9]{6}T[0-9]{6}-[0-9a-f]{12}"
REFS = ("main", "evidence")
ALIVE = re.compile(r"run_opencode_probe|run_tg[12]_(?:probe|chain)|opencode(?:\.exe)? run\b|opencode2 run\b")


def harvested(repo: Path) -> set:
    """Run ids in the committed results of `main` and `evidence`; a ref this clone lacks is an error, not an empty answer."""
    out = set()
    for ref in REFS:
        subprocess.run(["git", "rev-parse", "--verify", "-q", f"{ref}^{{commit}}"], cwd=repo, check=True, capture_output=True)
        r = subprocess.run(["git", "grep", "-a", "-h", "-o", "-E", RUN_ID, ref, "--", "benchmark/results"], cwd=repo,
                           capture_output=True, text=True, errors="replace")
        if r.returncode not in (0, 1):               # 1 = no match
            raise RuntimeError(f"git grep on {ref}: rc {r.returncode}")
        out |= set(re.findall(RUN_ID, r.stdout))
    return out


def live_processes() -> list:
    r = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, check=True, errors="replace")
    return [line.split(None, 1)[0] for line in r.stdout.splitlines() if ALIVE.search(line)]


def plan(workdir: Path, done: set) -> tuple[list, list]:
    """(snapshots to delete, run names that stay because no committed file names them). A linked folder is never followed."""
    go, stay = [], []
    for run in sorted((workdir / "opencode-probe-v2").glob("run-*")):
        snap = run / "data" / "opencode" / "snapshot"
        if any(p.is_symlink() for p in (run, run / "data", run / "data" / "opencode", snap)) or not snap.is_dir():
            continue
        (go if run.name in done else stay).append(snap if run.name in done else run.name)
    return go, stay


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="opencode_snapshots", description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    go, stay = plan(paths.stack_workdir(), harvested(paths.REPO_ROOT))
    for name in stay:
        print(f"stays (not harvested): {name}")
    if a.apply and (alive := live_processes()):
        print(f"REFUSED: a probe or chain process is alive (pid {', '.join(alive)}); nothing deleted", file=sys.stderr)
        return 2
    for snap in go:
        print(f"{'deleted' if a.apply else 'would delete'}: {snap.parents[2].name}")
        if a.apply:
            shutil.rmtree(snap)
    print(f"{len(go)} harvested, {len(stay)} not harvested")
    return 0


if __name__ == "__main__":
    sys.exit(main())
