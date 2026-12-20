"""Generate an R1 served-identity run's README.md from its verdict.json and proof.json (never hand-edited numbers).

Usage: python make_readme.py <run dir> --title T --r1-desc D --footer F [--check]
The prose fields (title, the r1 arm's description, the footer) are arguments; every table row, verdict, sha and
difference comes from the records. `--check` compares with the committed README instead of writing it (exit 1 on a
difference) -- the s42 README is the generator's known positive.
"""
import argparse
import json
import sys
from pathlib import Path


def short(sha, n):
    return str(sha)[:n]


def readme(run: Path, title: str, r1_desc: str, footer: str, spec: str, level: str) -> str:
    v = json.loads((run / "verdict.json").read_text())
    p = json.loads((run / "proof.json").read_text())
    arms = p["arms"]
    t, r = arms["today"]["gitlinks"], arms[p.get("r1_label") or "r1"]["gitlinks"]
    nc = "yes" if v.get("non_certifying") else "no"
    L = [f"# {title}", "",
         f"Generated from `verdict.json` (instrument `bench.r1_identity`, spec {spec}). Arms: `today` = mlx-vlm "
         f"`{short(t['src/mlx-vlm'], 8)}` / mlx-serve `{short(t['src/mlx-serve'], 7)}` (as shipped); `r1` = mlx-vlm "
         f"`{short(r['src/mlx-vlm'], 8)}` / mlx-serve `{short(r['src/mlx-serve'], 7)}` ({r1_desc}); APC off. "
         f"Level: {level}.", "",
         f"Overall: **{v['overall']}**; sensitivity control: **{v['sensitivity']['status']}**; missing models: "
         f"{', '.join(v.get('missing_models') or []) or 'none'}; non-certifying: {nc}.", "",
         "| model | verdict | carry-over | axes carried | to recertify | quoted fixture | tool axis |",
         "|---|---|---|---|---|---|---|"]
    for name in sorted(v["models"]):
        m = v["models"][name]
        co = m.get("carry_over") or {}
        carried = ", ".join(co.get("axes") or []) if co.get("decision") else "—"
        recert = ", ".join(m.get("recertify_axes") or []) or "—"
        q = m.get("quoted")
        qs = q.get("status") if isinstance(q, dict) else q
        L.append(f"| `{name}` | {m['verdict']} | {bool(co.get('decision'))} | {carried} | {recert} | {qs} | "
                 f"{(m.get('tool_axis') or {}).get('status')} |")
    diffs = [(name, d) for name in sorted(v["models"]) for d in v["models"][name].get("differing") or []]
    if diffs:
        L += ["", "Differences:"]
        for name, d in diffs:
            f = d.get("fields") or {}
            ct = f.get("completion_tokens") or {}
            off = next(iter((d.get("by_process") or {}).values()), {}).get("first_differing_offset")
            L.append(f"- `{name}` `{d['fixture']}` (attributed: {d.get('attributed')}): completion tokens "
                     f"{ct.get('today')} → {ct.get('r1')}; first differing offsets {off}.")
    L += ["", footer]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--title", required=True)
    ap.add_argument("--r1-desc", required=True)
    ap.add_argument("--footer", required=True)
    ap.add_argument("--spec", default="`docs/specs/s42-r1-served-identity.md` v0.4.2")
    ap.add_argument("--level", default="served response identity under the fixture caps (4096; full-length pair at "
                                        "deployed max_tokens; long ≈ 72K at 512)")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    run = Path(a.run)
    text = readme(run, a.title, a.r1_desc, a.footer, a.spec, a.level)
    if a.check:
        have = (run / "README.md").read_text()
        if have != text:
            import difflib
            sys.stdout.writelines(difflib.unified_diff(have.splitlines(True), text.splitlines(True), "committed",
                                                       "generated"))
            return 1
        print("identical")
        return 0
    (run / "README.md").write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
