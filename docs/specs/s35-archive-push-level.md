# S35-P4 / C425 — a push level `archive` for C420's archive refs

Version 1.1 (2026-12-09, designer; four-eyes STRICT: it changes the push gate). v1.1: the step-back research (GPT-6.2 Sol High,
`$STACK_WORKDIR/fe-s35d/research/`) — see "Step-back". v1.2: design review r1 (Sol P1–P8, GLM F1–F5) applied — see
"Design review r1"; applied once, NOT re-reviewed. Ruling: C425 (operator: "p4: sounds good -
proceed"), implementing C420.

## Goal

C420 publishes the commits that records cite outside `main` / `origin/*` (≈ 24 arm and archive branch tips) as
`refs/archive/<campaign>/<branch>`, so every sha a committed record names is reachable on the public remote. The machine-local
pre-push gate (`benchmark/bench/local_gate.py`, `check_lines` → `push_level`) refuses them: any pushed ref whose new commits
touch a non-data path is level `full` and needs a PASS gate receipt for its exact tip, and every candidate touches
`main_models.yaml` (two also `benchmark/bench/` code, one `docs/`) — ≈ 24 gates of ≈ 3 h. Solving it means the gate admits a push
to `refs/archive/…` without a gate receipt while keeping, for those refs, every protection an archive needs: no PII reaches the
remote, an archived ref is never moved or deleted, and nothing from the pre-scrub evidence history is published; every other ref's
handling is unchanged.

## Scope

1. **Routing.** In `check_lines`, for each hook line (line by line; a push may mix refs), after splitting it into its four fields
   and before every other handling (the deletion skip, peeling, the shared scan, the tag handler), a line whose remote ref starts
   with `refs/archive/` goes to the archive checks below and to nothing else (then the next line). Every other line follows
   today's flow unchanged. Archive routing also requires the push URL to be exactly the canonical stack repository: host
   `github.com` (exact, parsed) and the canonical owner / repository path, for ssh and https forms (the existing `identity()`
   stays as it is for other refs).
2. **Name.** Only `refs/archive/<campaign>/<branch>`, exactly two components after `archive`: `<campaign>` `[a-z0-9][a-z0-9.-]*`,
   `<branch>` `[A-Za-z0-9][A-Za-z0-9._-]*` (no `..`, no trailing `.lock` / `.`); any other name in the namespace refuses.
3. **Create-only.** Refuse unless the line's remote sha is the zero sha AND its raw local sha (never peeled) is a non-zero object
   whose type (`git cat-file -t`) is `commit` — a tag object, a deletion (zero local sha) and an update (non-zero remote sha,
   fast-forward or forced) refuse. The gate rejects the mutations it receives; a push of the same OID to an existing ref may reach
   the hook as no update at all (git reports it up to date and moves nothing) — allowed, nothing changes.
4. **Object graph as sent.** Every git command of the archive checks runs with replacement objects disabled
   (`GIT_NO_REPLACE_OBJECTS=1`); a repository with grafts (`info/grafts`) or shallow boundaries (`shallow`) refuses.
5. **History.** With `R` = `<remote>/main` after the fetch `check_lines` already does:
   - `git merge-base <sha> R`: exit 0 with a sha → OK; exit 1 (no common ancestor) → refuse ("no history with main"); any other
     exit → refuse.
   - the pre-scrub anchor `c4291ea6630c2814d8765c5931af611e3fa3138f` (the tip of `archive/evidence-pre-scrub-20261202`):
     `git cat-file -e <anchor>^{commit}` fails → refuse ("pre-scrub anchor absent: cannot prove disjointness");
     `git merge-base <sha> <anchor>`: exit 1 → OK; exit 0 → refuse ("shares history with the pre-scrub lineage"); any other exit →
     refuse.
6. **Scans — the commits this archive exposes:** `git rev-list <sha> --not R` (only `main` is subtracted: other tracking refs may
   be stale or narrowed; already-public commits may be re-scanned, harmless). For each commit:
   - refuse a commit that adds or modifies a binary file, or a path git would quote (`core.quotePath=true` shows it quoted), or a
     merge commit (none among the 47 C420 commits; the scanners read plain unquoted patches only);
   - refuse a commit whose author or committer email is not among the identities on `R`'s history (`git log R --format=%ae%n%ce`);
   - PII, blocking: `piicheck.diff_violations` on `git show --format= --unified=0 <c>` and `piicheck.commit_violations` on each
     line of the message (`%B`, path `COMMIT_MSG`) — the same per-line rule the patch scan applies;
   - naming: `modelnames.diff_violations` (patch) + `modelnames.message_violations` (message), printed as `warning: …`, never
     blocking.
7. **No receipt, no pairing.** No gate receipt; no M81 pairing check. Each gitlink in the pushed tip: reachable from the fork
   checkout's own `refs/remotes/origin/*` (local refs, no fetch) → silent; not reachable → `warning: <fork> gitlink <sha8> not on its
   public refs`; cannot be checked (no fork checkout, git error) → `warning: <fork> gitlink <sha8> could not be verified`. An absent
   gitlink is not a pin. Never blocking.
8. **Report.** A clean archive line prints `level: archive <remote_ref> <sha8>`; its warnings after it.
9. **Everything else unchanged**: `main`, `evidence`, tags, fork repositories, other branches — same levels, scans, problems and
   output as today.
10. **The one push (procedure, not gate code).** `scripts/c420_archive_manifest.py` generates
   `benchmark/results/archive/c420-manifest.json`: per entry the commit OID, destination ref, source branch (or `dangling`) and the
   committed records citing it; the withheld pre-scrub commits listed with their reason; preflight — the pre-scrub anchor present,
   every destination absent on the remote (`git ls-remote`). Push with the operator's word: `git push --atomic --no-follow-tags
   --recurse-submodules=no origin <oid>:<ref> …`. After: an anonymous `git ls-remote` read-back of every ref = its OID; an
   ambiguous result is read back before any retry.

## Settled constraints

- C425 (operator): the four rules — create-only, PII blocking, naming warnings, the pre-scrub refusal.
- C420 (operator): the namespace `refs/archive/<campaign>/<branch>`; the pre-scrub archive never published; one push with the
  operator's word.
- AGENTS: no PII / credentials on the public remote; a guard checks recorded facts (git), never declarations.

## Assumptions (designer)

- Git passes the remote's current sha for each pushed ref on the pre-push hook's stdin (zero when absent) — git's documented
  pre-push contract.
- `refs/archive/*` is not fetched into `refs/remotes/origin/*` by the default refspec; `introduced` therefore rescans commits
  already published under another archive ref (harmless: the scans are idempotent).

## Supported conditions

This box's hook installation (`bench.local_gate install-hooks`), the stack repository, `git push origin <src>:refs/archive/…`
(one or many refs per push).

## Interfaces (success / failure traced)

- `check_lines` routes a line whose remote ref is under `refs/archive/` to the archive checks (scope 1–5) before any other
  handling; the result is reported as level `archive` (mechanism free).
- Success: `git push origin m76-st4-v:refs/archive/m76/m76-st4-v` — canonical URL, remote sha zero, a commit object, a common
  ancestor with `main`, none with the anchor, PII clean → `level: archive refs/archive/m76/m76-st4-v 9615461e`, exit 0.
- Failure: the same ref pushed again with ANOTHER commit after it exists → refused (create-only; the same OID again is a no-op git never reports to the hook); `archive/evidence-pre-scrub-20261202:refs/archive/
  ev/x` → refused (no history with `main`; pre-scrub reachable); a tip whose new commit adds `/Users/<name>/` → refused (PII);
  `git push origin :refs/archive/m76/m76-st4-v` → refused (deletion); `refs/archive/M76/x` → refused (shape); a tag object
  `v1:refs/archive/m76/x` → refused (not a commit); a push to a mirror host → refused for archive refs; a local replacement ref
  that hides a commit's original content → the checks see the original; the anchor absent → refused.

## Acceptance criteria

Hermetic tests (temporary git repositories and a disposable bare remote driven through the real installed-style hook, no
network) for every scope item's success and failure path, incl. create / same-OID no-op / update / delete; today's gate suites
pass unchanged (every test importing `local_gate`); a dry run (`check_lines` on the real repository with the 24 C420 lines,
`--dry-run`-style, no push) reports `archive` for each, with the two naming warnings of `0f64206b`, and refuses the pre-scrub
branch.

## Non-goals

Fetching `refs/archive/*` locally; archiving fork-repository commits; changing any other level; the C420 inventory itself
(recorded in S35-P4).

## Open questions

None for Go (C425 decides the rules). Checked at the push's read-back, not before: that GitHub advertises and serves the custom
namespace (it already serves `refs/heads/archive/*` here). Editing `local_gate.py` changes the gate policy digest: the next
`main` push needs a gate under the new digest (it needs a fresh gate anyway).

## Change review (verify, fresh sessions) → fix round 1

Adopted (fail-open closed, refusals only): Sol P9 (hook rows split on ASCII space only; a malformed row naming `refs/archive/` refuses, never skipped), P10 (an archive commit touching a path with whitespace, a control character or non-ASCII refuses — 0 among the 47 commits), P11 (the manifest emits no push command for an empty list; only `<remote>/*` refs count as published); P8's contradictory example corrected. Declined (residuals): P1 (on this box the push URL is the fetch URL and the refspec is git's default; the gate fetches first), P6 (`:443` URLs over-refuse), P7 (no third gitlink path exists), P12 (`log.showSignature` unset; over-refusal only), P5 (C426). GLM: every r1 finding resolved, NOTHING OF SUBSTANCE on the gate; its manifest-parsing hypothesis refuted (`git grep -z -o` prints `<rev>:<path>\0<match>\n`).

## Design review r1 (Sol P1–P8, GLM F1–F5; designer's dispositions; applied once, not re-reviewed)

Adopted: Sol P1 (subtract only `main` for archive scans), P2 (no replacement objects; grafts / shallow refuse), P3 (adapted: binary,
quoted-path and merge commits refuse — 0 of the 47 C420 commits, checked — instead of a new lossless scanner), P4 (adapted: author /
committer emails must be identities already on `main`'s history — 0 new among the 47, checked), P6 (exact canonical host and path
for archive routing), P7 (fork-check outcomes named, warnings only), P8 (the same-OID no-op stated and tested through a real hook);
GLM F1 (exit-code semantics stated per check; both 22 branch tips and the 2 dangling commits share history with `main`, checked),
F2 (routing position stated: first, raw sha, line by line), F3 (the message scan's function named), F4 (anchor presence checked,
refuses with its reason; the manifest preflight checks it), F5 (wording). Declined → operator: Sol P5 (editing `local_gate.py`
rolls the gate policy digest for every repository, so existing fork / release receipts go stale — as every earlier `local_gate`
change did; the next fork push re-gates anyway). Scope request → operator: GLM S1 (a test pinning that the fetch refspec never maps
`refs/archive/*` into `refs/remotes/origin/*`) — rec decline: with Sol P1 the archive scan no longer depends on the tracking refs.
Dry run with v1.2's scans (designer, 47 commits): PII 0 (patches and messages), naming 2 warnings (`0f64206b`).

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: the archive path in `check_lines` ahead of the deletion skip (a `push_level`-only change misses deletes and moves); a
commit-typed local OID; the pre-scrub ban by shared ancestry with a pinned anchor (reachability of the old tip misses earlier /
diverged commits), git errors refuse; PII on commit messages; merges scanned per parent; the manifest + atomic push + anonymous
read-back. Declined: subtracting only a pinned "clean baseline" instead of the remote-tracking refs — commits on public
`origin/*` refs are already published, so an archive does not expose them further; rescanning them adds cost, not protection.
Noted: 0 merge commits among the 24 candidates' new commits (checked).
