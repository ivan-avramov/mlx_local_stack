# S35-P4 / C425 — a push level `archive` for C420's archive refs

Version 1.1 (2026-12-09, designer; four-eyes STRICT: it changes the push gate). v1.1: the step-back research (GPT-6.2 Sol High,
`$STACK_WORKDIR/fe-s35d/research/`) — see "Step-back". Ruling: C425 (operator: "p4: sounds good -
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

1. **Level `archive`** (stack repository, the canonical stack remote — classified by the actual push URL, as today's identity
   check) for a pushed remote ref under the reserved namespace `refs/archive/`. Only `refs/archive/<campaign>/<branch>` with
   exactly two components after `archive` is valid: `<campaign>` `[a-z0-9][a-z0-9.-]*`, `<branch>` `[A-Za-z0-9][A-Za-z0-9._-]*`
   (no `..`, no trailing `.lock` / `.`); any other name in the namespace refuses. The archive path runs in `check_lines` BEFORE
   today's deletion skip and before peeling.
2. **Create-only.** The hook line's remote sha must be the zero sha and its local sha a non-zero object of type `commit`; an
   update (fast-forward or forced) and a deletion of any `refs/archive/…` ref refuse. Deletions of other refs keep today's
   behaviour. (A client hook guards against accidents; `--no-verify` bypasses it — the same as every other level.)
3. **History checks (facts from git).** The pushed commit shares history with `<remote>/main`; and it shares NO ancestor with the
   pre-scrub evidence lineage, pinned by its tip `c4291ea6630c2814d8765c5931af611e3fa3138f` (`archive/evidence-pre-scrub-20261202`;
   `git merge-base` finds none). A missing anchor or any git error refuses (never read as "disjoint").
4. **Scans.** Every introduced commit (`introduced(…, exclude_evidence=True)`: commits not reachable from the remote-tracking refs
   other than `evidence`; already public, so not newly exposed), each scanned once: the PII scan on its patch AND its message,
   blocking (the classes `main` blocks); a merge commit's patch is taken against each parent (never the combined diff). The naming
   scan (patch + message) runs and its findings print as `warning: …`, never blocking.
5. **No receipt, no pairing.** Level `archive` needs no gate receipt; the M81 pairing check is not applied. A gitlink in the
   pushed tip whose commit is not reachable from that fork's `origin` refs prints a warning.
6. **Report.** A clean archive ref prints `level: archive <remote_ref> <sha8>`; warnings after it.
7. **Everything else unchanged**: `main`, `evidence`, tags, fork repositories, other branches — same levels, scans and problems
   as today (the PII-on-message addition applies to archive refs only).
8. **The one push (procedure, not gate code).** A generated manifest `benchmark/results/archive/c420-manifest.json`
   (`scripts/c420_archive_manifest.py`): per entry the commit OID, its destination ref, the source branch (or `dangling`), and
   the committed records that cite it; the withheld pre-scrub commits listed as withheld with their reason. Before the push:
   every destination absent on the remote (`git ls-remote`). Push: `git push --atomic --no-follow-tags --recurse-submodules=no
   origin <oid>:<ref> …` with the operator's word. After: an anonymous `git ls-remote` read-back of every ref = its OID; an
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
- Success: `git push origin m76-st4-v:refs/archive/m76/m76-st4-v` — remote sha zero, the tip descends from a `main` commit, PII
  clean, one naming warning → `level: archive refs/archive/m76/m76-st4-v 9615461e`, the warning, exit 0.
- Failure: the same ref pushed again after it exists → refused (create-only); `archive/evidence-pre-scrub-20261202:refs/archive/
  ev/x` → refused (no history with `main`; pre-scrub reachable); a tip whose new commit adds `/Users/<name>/` → refused (PII);
  `git push origin :refs/archive/m76/m76-st4-v` → refused (deletion); `refs/archive/M76/x` → refused (shape).

## Acceptance criteria

Hermetic tests (temporary git repositories, no network) for every scope item's success and failure path; today's gate suites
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

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: the archive path in `check_lines` ahead of the deletion skip (a `push_level`-only change misses deletes and moves); a
commit-typed local OID; the pre-scrub ban by shared ancestry with a pinned anchor (reachability of the old tip misses earlier /
diverged commits), git errors refuse; PII on commit messages; merges scanned per parent; the manifest + atomic push + anonymous
read-back. Declined: subtracting only a pinned "clean baseline" instead of the remote-tracking refs — commits on public
`origin/*` refs are already published, so an archive does not expose them further; rescanning them adds cost, not protection.
Noted: 0 merge commits among the 24 candidates' new commits (checked).
