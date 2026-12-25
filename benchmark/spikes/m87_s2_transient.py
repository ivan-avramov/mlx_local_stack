"""M87 stage 2, criterion 4: stage 1's transient bounds on the changed conversions, in-process, with its known positive.

The instrument of stage 1 (`m87_s1_transient.py`) moved a parked store entry; stage 2 keeps records, so its calls into the
pool are replaced here and everything else is reused: the allocator calibration, the known positive (today's whole-cache
restore, which must exceed the bound by more than half its source), the layer sizes measured by the instrument, the frozen
prompts and the margin (M = 64 MiB). Not repeated: the identity after a restore (3(b)); Part S of the measuring spec shows it
on every restore of the served schedule.

Per cell (layout tq4 / fp16 x boundary 32k / 128k / 255k), one prefill that captures a rewind point CUT tokens before the
end, then each conversion of the pool on copies made outside its window:
  compact_release   `SerialSlotPool._compacted(record, release=True)`: a hot chat parked
  compact_keep      `SerialSlotPool._compacted(record, release=False)`: the old branch kept on an edit
  expand_parked     `_Route._expanded` of a parked record (moved)
  copy_whole        `prefix_layers(capacity)` at the source's boundary, from a parked record
  copy_cut          `prefix_layers(capacity)` at the rewind point, from a parked record
  copy_cut_hot      the same from a hot record
  leave_root        `SerialSlotPool._leave_root` of a hot record whose root is the rewind point

Bounds: stage 1's `trial_checks` for the first four; a cut copy keeps its source like `copy_whole`; `leave_root` stages the
cut layer once more, so its peak may pass the end by one layer's USED slice of the source plus M.

  PYTHONPATH=<the fork> <arm venv>/bin/python benchmark/spikes/m87_s2_transient.py run --fixtures <i1-fixtures.json>
      --fork-sha <sha> --out <run.json> [--layouts tq4,fp16] [--boundaries 32k,128k,255k]
Exit codes: 0 PASS; 1 aborted; 2 refused; 3 FAIL; 4 INCONCLUSIVE (a subset is never a PASS); 5 VOID.
"""
from __future__ import annotations

import argparse
import gc
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import m87_s1_transient as I1  # noqa: E402

CUT = 4096
SCHEMA = "m87-s2-transient/1"
#: this instrument's kind -> stage 1's kind whose bounds it is held to
BOUNDS_OF = {"compact_release": "compact_release", "compact_keep": "compact_keep", "expand_parked": "expand_parked",
             "copy_whole": "expand_interior", "copy_cut": "expand_interior", "copy_cut_hot": "expand_interior"}
KINDS = (*BOUNDS_OF, "leave_root")
SCRIPT_SHA256 = I1.sha256_bytes(Path(__file__).read_bytes())


def trial_checks(kind: str, t: dict) -> dict:
    """The bounds of one conversion window. `ownership` is {name: true} for every expected fact (all must hold)."""
    own = t.get("ownership") or {}
    wrong = sorted(k for k, v in own.items() if v is not True)
    base = BOUNDS_OF.get(kind, "compact_keep")
    t1 = {**t, "ownership": dict(I1.EXPECTED_OWNERSHIP[base]) if own else None, "path": I1.KIND_PATH[base]}
    r = I1.trial_checks(base, t1)
    if kind == "leave_root" and r["bounds"]:
        used = t["used_layers"]
        pk, bound = t["window"]["peak"], t["window"]["end_active"] + max(used) + I1.M
        r["fail"] = [x for x in r["fail"] if not x.startswith("peak ")]
        if pk > bound:
            r["fail"].append(f"peak {pk} > end active + largest used source layer + M = {bound}")
        r["bounds"]["peak_max"], r["margins"]["peak_max"] = bound, bound - pk
    if wrong:
        r["fail"].append(f"ownership: {wrong}")
    r["verdict"] = "FAIL" if r["fail"] else "INCONCLUSIVE" if r["inconclusive"] else "PASS"
    return r


def analyze(run: dict) -> dict:
    out = {"calibration": I1.calibration_verdict(run.get("calibration")), "cells": {}, "fail": [], "inconclusive": [], "void": []}
    if out["calibration"]["verdict"] != "PASS":
        out["void"].append("allocator calibration")
    cells = {(c["layout"], c["boundary_id"]): c for c in run.get("cells") or []}
    for key in I1.planned_cells():
        name, c = "/".join(key), cells.get(key)
        if c is None:
            out["inconclusive"].append(f"{name}: not run")
            continue
        kp = I1.known_positive_verdict(c.get("known_positive"))
        res = out["cells"][name] = {"known_positive": kp, "trials": {}}
        if kp["void"] or kp["inconclusive"]:
            out["void" if kp["void"] else "inconclusive"].append(f"{name}: known positive: {kp['reason']}")
            continue
        for kind in KINDS:
            t = (c.get("trials") or {}).get(kind)
            r = trial_checks(kind, t) if t else {"verdict": "INCONCLUSIVE", "fail": [], "inconclusive": ["not run"]}
            res["trials"][kind] = r
            out["fail"] += [f"{name} {kind}: {x}" for x in r["fail"]]
            out["inconclusive"] += [f"{name} {kind}: {x}" for x in r["inconclusive"]]
    if run.get("status") != "complete":
        out["inconclusive"].append(f"run status {run.get('status')!r}")
    out["verdict"] = "VOID" if out["void"] else "FAIL" if out["fail"] else "INCONCLUSIVE" if out["inconclusive"] else "PASS"
    return out


class Bench(I1.Bench):
    """Stage 1's bench on a pool of records."""

    def clear_store(self):
        self.pool.records.clear()
        self.settle()

    def record(self, tokens, layers, *, hot: bool, point=None, root=False):
        S = self.S
        points = {point.boundary: point} if point is not None else {}
        rec = S.ChatRecord(label=tuple(tokens), extra_hash=I1.EXTRA_HASH, points=points, chat_id="chat",
                           roots=set(points) if root else set())
        if hot:
            rec.state = self.pool._new_state()
            rec.state.update(list(tokens), layers)
            rec.state.serial_apc_hash = I1.EXTRA_HASH
        else:
            rec.compact = layers
        self.pool.records.append(rec)
        return rec

    def prefill_with_point(self, layout, tokens):
        """The served layout at len(tokens), and the rewind point CUT tokens before (one prefill, two pieces)."""
        w2, mx, cut = self.w2, self.mx, len(tokens) - CUT
        w2.reset_request_state(self.lm)
        caches = w2.served_caches(self.lm, ("tq4",) if layout == "tq4" else ("native", I1.CAP))
        w2.prefill(self.lm, caches, mx.array(tokens[:cut])[None])
        point = self.S.capture_point(caches, cut, "prompt_end")
        w2.prefill(self.lm, caches, mx.array(tokens[cut:])[None])
        if self.A.serial_cache_boundary(caches) != len(tokens):
            raise RuntimeError(f"prefill left boundary {self.A.serial_cache_boundary(caches)} != {len(tokens)}")
        return caches, point


def run_cell(b: Bench, layout: str, fx: dict) -> dict:
    n = fx["boundary"]
    tokens, cut = fx["prompt_ids"][:n], n - CUT
    t0 = time.time()
    slot, point = b.prefill_with_point(layout, tokens)
    master = b.compact_copy(slot)
    cell = {"layout": layout, "boundary_id": fx["boundary_id"], "tokens": n, "cut": cut, "point_bytes": point.nbytes,
            "prefill_s": round(time.time() - t0, 1),
            "layer_bytes": {"floor": I1.layer_bytes(slot), "compact": I1.layer_bytes(master)}, "trials": {}}
    del slot
    cell["baseline_active"] = b.settle()

    # the known positive: today's whole-cache restore, its source unlinked inside the window (stage 1's, unchanged)
    holder = {"src": b.compact_copy(master)}
    src, refs = I1.layer_bytes(holder["src"]), I1.source_refs(holder["src"])
    b.settle()

    def kp(win):
        win.begin("restore")
        out = b.floor_copy(holder["src"])
        holder["src"] = None
        gc.collect()
        holder["released"] = I1.released(refs)
        return out
    out, wins = b.window(kp)
    cell["known_positive"] = {"window": I1.pick(wins, "restore"), "windows": wins, "source_layers": src,
                              "dest_layers": I1.layer_bytes(out), "source_released": holder["released"]}
    del out
    b.settle()

    def trial(kind, run, window, source, dest, owned, **extra):
        """`run()` in a request's window; `dest()` / `owned()` read the result after it."""
        b.settle()
        result, wins = b.window(lambda win: run())
        layers = dest(result)
        t = {"window": I1.pick(wins, window), "windows": wins, "returned": bool(result) if kind != "leave_root" else None,
             "source_layers": source, "dest_layers": I1.layer_bytes(layers) if layers is not None else None, **extra}
        t["post_clear_active"] = b.settle()
        t["ownership"] = owned(result)
        cell["trials"][kind] = t
        return result

    pool, S = b.pool, b.S
    # a hot chat parked, then its parked record moved to a floor
    rec = b.record(tokens, b.floor_copy(master), hot=True)
    trial("compact_release", lambda: pool._compacted(rec, release=True), "compact", I1.layer_bytes(rec.layers),
          lambda _: rec.compact, lambda _: {"floor_gone": rec.state is None, "record_stays": rec in pool.records})
    route = S._Route(pool, None, tokens, I1.CAP, b.w2.CHUNK, lambda *a, **k: None)
    source, moved = I1.layer_bytes(rec.compact), {"layers": rec.compact}
    rec.compact = None

    def move():
        layers = moved.pop("layers")
        try:
            return pool._convert("restore", lambda: route._expanded(layers, n), n)
        finally:
            moved["left"] = len([x for x in layers if x is not None])
    trial("expand_parked", move, "restore", source, lambda r: r, lambda r: {"source_gone": moved["left"] == 0})
    del rec
    b.clear_store()
    # the old branch kept on an edit
    rec = b.record(tokens, b.floor_copy(master), hot=True)
    trial("compact_keep", lambda: pool._compacted(rec, release=False), "compact", I1.layer_bytes(rec.layers),
          lambda r: r.compact if r is not None else None,
          lambda r: {"source_hot": rec.hot, "branch_in_pool": r in pool.records and r is not rec})
    del rec
    b.clear_store()
    # copies, whole and cut, from a parked and from a hot record; the source stays as it was
    for kind, hot, at in (("copy_whole", False, n), ("copy_cut", False, cut), ("copy_cut_hot", True, cut)):
        rec = b.record(tokens, b.floor_copy(master) if hot else b.compact_copy(master), hot=hot, point=point)
        source = I1.layer_bytes(rec.layers)
        trial(kind, lambda: pool._convert("restore", lambda: S.prefix_layers(
                  rec.layers, at, rec.points.get(at), capacity=I1.CAP, windows=pool.windows), at),
              "restore", source, lambda r: r,
              lambda r: {"source_intact": I1.layer_bytes(rec.layers) == source and b.A.serial_cache_boundary(rec.layers) == n,
                         "at_the_cut": r is not None and b.A.serial_cache_boundary(r) == at})
        del rec
        b.clear_store()
    # a root left behind by its last holder
    rec = b.record(tokens, b.floor_copy(master), hot=True, point=point, root=True)
    trial("leave_root", lambda: pool._leave_root(rec), "compact", I1.layer_bytes(rec.layers),
          lambda _: next((r.compact for r in pool.records if r.root), None),
          lambda _: {"source_hot": rec.hot, "one_root": [r.boundary for r in pool.records if r.root] == [cut]},
          used_layers=I1.layer_bytes(master))
    del rec, master
    b.clear_store()
    return cell


def cmd_run(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise I1.Refused(f"{out} exists")
        fdoc, fsha = I1.load_json_sha(a.fixtures)
        bad = I1.fixtures_problems(fdoc)
        fork = I1._fork_sha()
        import mlx_vlm
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], text=True, capture_output=True, check=True,
                               cwd=Path(mlx_vlm.__file__).resolve().parents[1]).stdout.strip()
        if fork != a.fork_sha or dirty:
            bad.append(f"mlx_vlm resolves to {fork} {'(changed files)' if dirty else ''}, not a clean {a.fork_sha}")
        layouts, bids = a.layouts.split(","), a.boundaries.split(",")
        if not set(layouts) <= set(I1.LAYOUTS) or not set(bids) <= set(I1.BOUNDARIES):
            bad.append(f"--layouts {layouts} / --boundaries {bids}")
        if bad:
            raise I1.Refused("; ".join(bad))
    except (I1.Refused, OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return I1.EXIT_REFUSED
    rec = {"schema": SCHEMA, "fork_sha": fork, "fixtures_sha256": fsha, "script_sha256": SCRIPT_SHA256,
           "s1_script_sha256": I1.SCRIPT_SHA256, "started": I1.now(), "layouts": layouts, "boundaries": bids,
           "margin_bytes": I1.M, "cut": CUT, "status": "running", "cells": []}
    rc = None
    try:
        rec["calibration"] = I1.calibrate()
        b = Bench()
        rec["meta"] = b.meta
        fx = {p["boundary_id"]: p for p in fdoc["prompts"]}
        for layout in layouts:
            for bid in bids:
                rec["cells"].append(run_cell(b, layout, fx[bid]))
                c = rec["cells"][-1]
                print(I1.now(), f"{layout}/{bid}", json.dumps({k: trial_checks(k, t)["verdict"] for k, t in c["trials"].items()}),
                      flush=True)
        rec["status"] = "complete"
    except Exception as e:  # noqa: BLE001 -- recorded, never a verdict
        import traceback
        traceback.print_exc()
        rec["status"], rec["abort"], rc = "aborted", f"{type(e).__name__}: {e}", I1.EXIT_ABORT
        out = out.with_name(out.name + ".aborted.json")
    rec["finished"] = I1.now()
    rec["result"] = analyze(rec)
    I1.write_new(out, rec)
    print(json.dumps({k: rec["result"][k] for k in ("verdict", "void", "fail", "inconclusive")}))
    return I1.VERDICT_RC[rec["result"]["verdict"]] if rc is None else rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s2_transient", description=__doc__.split("\n\n")[0])
    p = ap.add_subparsers(dest="cmd", required=True).add_parser("run")
    p.add_argument("--fixtures", required=True)
    p.add_argument("--fork-sha", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--layouts", default=",".join(I1.LAYOUTS))
    p.add_argument("--boundaries", default=",".join(I1.BOUNDARIES))
    return cmd_run(ap.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
