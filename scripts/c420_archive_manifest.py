#!/usr/bin/env python3
"""C420 / C425 scope 10: generate the archive push manifest `benchmark/results/archive/c420-manifest.json`.

  .venv-bench/bin/python scripts/c420_archive_manifest.py [--name <oid>=<campaign>/<branch> …] [--no-preflight] [--out <path>|-]

Inventory: every full 40-hex string in the committed records (`benchmark/results/` at `--records-rev`, default `main`) that is a
commit not reachable from `refs/remotes/<remote>/*` (local refs,
including local `main`, never count as published). Each one becomes an entry (oid, destination
`refs/archive/<campaign>/<branch>`, source branch or `dangling`, the records citing it) or is withheld with its reason (shares
history with the pre-scrub anchor; no history with `main`). A commit that is no local branch's tip, or whose branch name gives no
valid destination, needs `--name`. Preflight: the pre-scrub anchor is present and every destination is absent on the remote
(`git ls-remote`, the only network call). Read-only on git; never pushes; writes nothing unless every entry resolves and the
preflight passes (or is skipped with `--no-preflight`, recorded as not run).
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "benchmark"))

from bench.local_gate import PRE_SCRUB_ANCHOR, archive_name_ok  # noqa: E402

RECORDS = "benchmark/results/"
DEFAULT_OUT = "benchmark/results/archive/c420-manifest.json"
PRE_SCRUB_BRANCH = "archive/evidence-pre-scrub-20261202"
_CAMPAIGN = re.compile(r"[a-z]+[0-9]+")


class ManifestError(RuntimeError):
    pass


def git(repo, *a, input=None, ok=(0,)):
    """git with replacement objects disabled (the object graph as sent); (rc, stdout bytes); ManifestError on other exits."""
    env = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, env=env, input=input,
                       stdin=None if input is not None else subprocess.DEVNULL)
    if r.returncode not in ok:
        raise ManifestError(f"git {' '.join(a)}: exit {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.returncode, r.stdout


def text(repo, *a):
    return git(repo, *a)[1].decode("utf-8").strip()


def cited_shas(repo, rev):
    """{sha: sorted record paths} for every full 40-hex word under `RECORDS` at `rev`."""
    rc, out = git(repo, "grep", "-z", "-o", "-I", "-w", "-E", "[0-9a-f]{40}", rev, "--", RECORDS, ok=(0, 1))
    cited, prefix = {}, f"{rev}:".encode()
    for row in out.split(b"\n"):
        if not row:
            continue
        name, _, match = row.partition(b"\0")
        if not name.startswith(prefix) or not re.fullmatch(rb"[0-9a-f]{40}", match):
            raise ManifestError(f"unreadable git grep row {row[:120]!r}")
        cited.setdefault(match.decode(), set()).add(name[len(prefix):].decode("utf-8", "surrogateescape"))
    return {sha: sorted(paths) for sha, paths in cited.items()}


def commit_shas(repo, shas):
    if not shas:
        return set()
    _rc, out = git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)", input="\n".join(sorted(shas)).encode() + b"\n")
    commits = set()
    for row in out.decode("utf-8").splitlines():
        parts = row.split()
        if len(parts) == 2 and parts[1] == "commit":
            commits.add(parts[0])
    return commits


def published(repo, remote):
    """Commits reachable from `refs/remotes/<remote>/*` only (Sol P11: local refs, including local `main`, are not published)."""
    return set(text(repo, "rev-list", f"--glob=refs/remotes/{remote}/*").split())


def merge_base_state(repo, a, b):
    """True: a common ancestor; False: none (exit 1); any other exit raises."""
    rc, out = git(repo, "merge-base", a, b, ok=(0, 1))
    if rc == 0 and not re.fullmatch(r"[0-9a-f]{40}", out.decode("utf-8", "replace").strip()):
        raise ManifestError(f"git merge-base {a[:8]} {b[:8]}: exit 0 without a sha")
    return rc == 0


def destination(branch):
    """`archive/p475-u4-x` / `m76-st4-v` → `refs/archive/<campaign>/<branch>`; None when no valid name derives."""
    name = branch[len("archive/"):] if branch.startswith("archive/") else branch
    m = _CAMPAIGN.match(name)
    if not m or "/" in name:
        return None
    ref = f"refs/archive/{m.group(0)}/{name}"
    return ref if archive_name_ok(ref) else None


def parse_names(items):
    names = {}
    for item in items or []:
        oid, sep, rest = item.partition("=")
        ref = f"refs/archive/{rest}"
        if not sep or not re.fullmatch(r"[0-9a-f]{40}", oid) or not archive_name_ok(ref):
            raise ManifestError(f"--name {item!r}: want <full oid>=<campaign>/<branch> (a valid refs/archive name)")
        if oid in names:
            raise ManifestError(f"--name {oid[:8]} given twice")
        names[oid] = ref
    return names


def inventory(repo, rev, remote, names):
    rev_sha = text(repo, "rev-parse", "--verify", f"{rev}^{{commit}}")
    cited = cited_shas(repo, rev_sha)
    commits = commit_shas(repo, set(cited))
    public = published(repo, remote)
    main_sha = text(repo, "rev-parse", "--verify", "refs/heads/main^{commit}")
    anchor = git(repo, "cat-file", "-e", f"{PRE_SCRUB_ANCHOR}^{{commit}}", ok=(0, 1, 128))[0] == 0
    if not anchor:
        raise ManifestError(f"pre-scrub anchor {PRE_SCRUB_ANCHOR[:12]} absent: cannot prove disjointness")
    entries, withheld, unresolved = [], [], []
    for oid in sorted(c for c in commits if c not in public):
        records = cited[oid]
        if merge_base_state(repo, oid, PRE_SCRUB_ANCHOR):
            withheld.append(dict(oid=oid, reason=f"shares history with the pre-scrub lineage ({PRE_SCRUB_BRANCH}; C420: never "
                                                 f"published)", records=records))
            continue
        if not merge_base_state(repo, oid, main_sha):
            withheld.append(dict(oid=oid, reason="no history with main (the archive level refuses it)", records=records))
            continue
        tips = text(repo, "for-each-ref", "--points-at", oid, "--format=%(refname:short)", "refs/heads").split()
        held = text(repo, "for-each-ref", "--contains", oid, "--format=%(refname:short)", "refs/heads").split()
        source = sorted(tips)[0] if tips else ("dangling" if not held else None)
        ref = names.get(oid) or (destination(source) if tips else None)
        if ref is None:
            unresolved.append(dict(oid=oid, tips=sorted(tips), held_by=sorted(held), records=records,
                                   need="--name <oid>=<campaign>/<branch>"))
            continue
        entry = dict(oid=oid, ref=ref, source=source if source else f"held by {', '.join(sorted(held))} (not a tip)",
                     records=records)
        if len(tips) > 1:
            entry["other_tips"] = sorted(tips)[1:]
        entries.append(entry)
    refs = [e["ref"] for e in entries]
    dupes = sorted({r for r in refs if refs.count(r) > 1})
    if dupes:
        raise ManifestError(f"destination refs collide: {dupes} (pass --name)")
    unused = sorted(set(names) - {e["oid"] for e in entries})
    if unused:
        raise ManifestError(f"--name given for commits that are not unpublished cited commits: {[u[:8] for u in unused]}")
    stats = dict(cited_full_shas=len(cited), cited_commits=len(commits), unpublished=len(entries) + len(withheld) + len(unresolved))
    return dict(records_rev=rev_sha, main=main_sha, remote=remote, pre_scrub_anchor=PRE_SCRUB_ANCHOR, inventory=stats,
                scope="full 40-hex commit ids under benchmark/results/ at records_rev, not reachable from refs/remotes/<remote>/* "
                      "(local main is not published; short shas not resolved)",
                entries=entries, withheld=withheld), unresolved


def preflight(repo, remote, refs):
    """The anchor present; every destination absent on the remote (`git ls-remote`; network)."""
    anchor = git(repo, "cat-file", "-e", f"{PRE_SCRUB_ANCHOR}^{{commit}}", ok=(0, 1, 128))[0] == 0
    rc, out = git(repo, "ls-remote", "--refs", remote, "refs/archive/*", ok=(0, 1, 2, 128))
    if rc != 0:
        return dict(ok=False, anchor_present=anchor, remote_listed=False, present=[])
    present = sorted(set(refs) & {row.split("\t")[1] for row in out.decode("utf-8").splitlines() if "\t" in row})
    return dict(ok=anchor and not present, anchor_present=anchor, remote_listed=True, present=present)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(REPO))
    ap.add_argument("--records-rev", default="main")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--name", action="append", help="<full oid>=<campaign>/<branch> for a dangling / non-tip commit")
    ap.add_argument("--no-preflight", action="store_true", help="skip the ls-remote preflight (recorded as not run)")
    ap.add_argument("--out", default=None, help=f"output path (default <repo>/{DEFAULT_OUT}); '-' prints to stdout")
    ap.add_argument("--overwrite", action="store_true", help="replace an existing manifest file")
    args = ap.parse_args(argv)
    repo = Path(args.repo)
    try:
        doc, unresolved = inventory(repo, args.records_rev, args.remote, parse_names(args.name))
        if unresolved:
            print(json.dumps(dict(unresolved=unresolved), indent=1), file=sys.stderr)
            print(f"REFUSED: {len(unresolved)} commit(s) need a destination name; nothing written", file=sys.stderr)
            return 1
        doc["preflight"] = None if args.no_preflight else preflight(repo, args.remote, [e["ref"] for e in doc["entries"]])
        if doc["entries"]:
            doc["push"] = ("git push --atomic --no-follow-tags --recurse-submodules=no " + args.remote + " "
                           + " ".join(f"{e['oid']}:{e['ref']}" for e in doc["entries"]))
        else:  # Sol P11: a refspec-less `git push` would push the configured default; emit none
            doc["push"] = None
            doc["push_omitted"] = "no entries: every cited commit is published or withheld, so there is nothing to push"
        if doc["preflight"] is not None and not doc["preflight"]["ok"]:
            print(json.dumps(doc["preflight"], indent=1), file=sys.stderr)
            print("REFUSED: preflight failed; nothing written", file=sys.stderr)
            return 1
    except (ManifestError, UnicodeDecodeError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    body = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    if args.out == "-":
        sys.stdout.write(body)
        return 0
    out = Path(args.out) if args.out else repo / DEFAULT_OUT
    if out.exists() and not args.overwrite:
        print(f"REFUSED: {out} exists (pass --overwrite)", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
