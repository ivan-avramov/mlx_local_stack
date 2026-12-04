"""C409 harness-deviation analysis (pre-registered 2026-12-03, before any refreshed-arm data): the same arm on the same items and
seeds, run on the refreshed harness vs the old one. Writes DEVIATION.{json,md} beside this file; never hand-edited.

usage (from the repo root): benchmark/.venv-bench/bin/python benchmark/results/m76/st4p2/make_deviation.py   (or any python3)

Section W1 (this version): part 2's V' vs part 1's V on every Wave 1 axis / block — per-item output identity (content and, where
recorded, reasoning sha256), score discordance, decode-rate ratio (descriptive). tg1 (V') and A8 (X' vs stage 3's X) are added when
those runs exist. Deviation (C409): an identity rate below the reference noise beyond its interval, or an accuracy shift >= 5 pp.
"""
from __future__ import annotations

import glob
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = HERE.parents[1] / "Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
OLD, NEW = "m76-st4-v", "m76-st4p2-v"


def _jsonl_rows(path):
    out = {}
    for line in open(path):
        r = json.loads(line)
        out[(r["id"], r.get("sampler_seed"))] = r
    return out


def _partial_rows(pattern):
    out = {}
    for f in sorted(glob.glob(str(ROWS / pattern))):
        item = Path(f).name.split(".")[2]
        for line in open(f):
            for row in json.loads(line)["record"].get("rows", []):
                out[(item, row["seed"], row["sampler_seed"])] = row
    return out


def _retrieval_rows(pattern):
    out = {}
    for f in sorted(glob.glob(str(ROWS / pattern))):
        if f.endswith(".manifest.json"):
            continue
        item = Path(f).name.split(".")[2]
        for rec in json.load(open(f)).get("records", []):
            for row in rec.get("rows", []):
                out[(item, row.get("seed"), row.get("sampler_seed"), row.get("depth"))] = row
    return out


def _score_acc(tune, bench):
    p = ROWS / f"{bench}.{tune}.score.json"
    return json.loads(p.read_text()).get("acc") if p.is_file() else None


# the fields that hold a row's model output, per row kind (every one must be present and equal for "identical")
OUTPUT_FIELDS = {"vision": ("description", "verdict", "verdict_raw")}  # turn2 is metadata (its session_id differs by design)

AXES = (  # (axis, label, loader, pattern with {t} / {b}, score bench or None)
    ("A1", "Math500", "jsonl", "math500.{t}-{b}.jsonl", "math500"),
    ("A2", "cjudge", "jsonl", "cjudge.{t}-{b}.jsonl", None),
    ("A3", "vision", "jsonl", "vision_gate.{t}-{b}.jsonl", None),
    ("A4", "reasoning", "partial", "reasoning.{t}-{b}.partial.jsonl", None),
    ("A5", "long-context reasoning", "partial", "reasoning.{t}-lc-{b}.*.partial.jsonl", None),
    ("A5", "long-context retrieval", "retrieval", "retrieval.{t}-lc-{b}.*.json", None),
)


def wave1():
    out = []
    for axis, label, kind, pat, bench in AXES:
        for b in ("b1", "b2"):
            if kind == "jsonl":
                p1, p2 = ROWS / pat.format(t=OLD, b=b), ROWS / pat.format(t=NEW, b=b)
                a, c = (_jsonl_rows(p1) if p1.is_file() else {}), (_jsonl_rows(p2) if p2.is_file() else {})
            elif kind == "partial":
                a, c = _partial_rows(pat.format(t=OLD, b=b)), _partial_rows(pat.format(t=NEW, b=b))
            else:
                a, c = _retrieval_rows(pat.format(t=OLD, b=b)), _retrieval_rows(pat.format(t=NEW, b=b))
            keys = sorted(set(a) & set(c), key=str)

            def same(k, field):
                return a[k].get(field) is not None and a[k].get(field) == c[k].get(field)
            fields = OUTPUT_FIELDS.get(label, ("content_sha256",) if kind == "jsonl" else ("content",))
            ident = sum(all(same(k, f) for f in fields) for k in keys)
            has_reason = kind == "jsonl" and any(a[k].get("reasoning_sha256") for k in keys)
            reason = sum(same(k, "reasoning_sha256") for k in keys) if has_reason else None
            disc = sum(float(a[k].get("score", 0) or 0) != float(c[k].get("score", 0) or 0) for k in keys) if kind != "jsonl" else None
            tps = [c[k]["decode_tps"] / a[k]["decode_tps"] for k in keys if a[k].get("decode_tps") and c[k].get("decode_tps")]
            acc_old, acc_new = (_score_acc(f"{OLD}-{b}", bench), _score_acc(f"{NEW}-{b}", bench)) if bench else (None, None)
            out.append(dict(axis=axis, label=label, block=b, items_old=len(a), items_new=len(c), matched=len(keys),
                            content_identical=ident, reasoning_identical=reason, score_discordant=disc,
                            acc_old=acc_old, acc_new=acc_new,
                            decode_ratio_median=round(statistics.median(tps), 4) if tps else None))
    return out


def verdict(w1):
    reasons = []
    for r in w1:
        if r["matched"] != r["items_old"] or r["matched"] != r["items_new"]:
            reasons.append(f"{r['axis']} {r['label']} {r['block']}: item sets differ ({r['items_old']} / {r['items_new']} / matched {r['matched']})")
        if r["matched"] and r["content_identical"] < r["matched"]:
            reasons.append(f"{r['axis']} {r['label']} {r['block']}: {r['matched'] - r['content_identical']} non-identical outputs")
        if r["acc_old"] is not None and r["acc_new"] is not None and abs(r["acc_new"] - r["acc_old"]) >= 0.05:
            reasons.append(f"{r['axis']} {r['block']}: accuracy shift {100 * (r['acc_new'] - r['acc_old']):+.1f} pp")
    return ("DEVIATION: " + "; ".join(reasons)) if reasons else "reproduction within noise (Wave 1: every output byte-identical)"


def main():
    w1 = wave1()
    doc = dict(generator="benchmark/results/m76/st4p2/make_deviation.py", ruling="C409", arm="v", old=OLD, new=NEW,
               wave1=w1, tg1=None, a8=None, verdict_wave1=verdict(w1))
    (HERE / "DEVIATION.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    lines = ["# M76 stage 4 — harness-deviation analysis (C409)", "",
             "Generated by `make_deviation.py`; never hand-edited. Same arm (V), same items and seeds: part 2's refreshed harness (V′)",
             "vs part 1's (V). Decode ratio is descriptive.", "",
             "| axis | rows | block | matched | content identical | reasoning identical | score discordant | acc old / new | decode V′/V |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in w1:
        acc = f"{r['acc_old']} / {r['acc_new']}" if r["acc_old"] is not None else "—"
        lines.append(f"| {r['axis']} | {r['label']} | {r['block']} | {r['matched']} | {r['content_identical']} | "
                     f"{r['reasoning_identical'] if r['reasoning_identical'] is not None else '—'} | "
                     f"{r['score_discordant'] if r['score_discordant'] is not None else '—'} | {acc} | {r['decode_ratio_median']} |")
    lines += ["", f"**Wave 1 verdict:** {doc['verdict_wave1']}", "", "tg1 (V′ vs V) and A8 (X′ vs stage 3's X): pending (not run yet)."]
    (HERE / "DEVIATION.md").write_text("\n".join(lines) + "\n")
    print(doc["verdict_wave1"])


if __name__ == "__main__":
    main()
