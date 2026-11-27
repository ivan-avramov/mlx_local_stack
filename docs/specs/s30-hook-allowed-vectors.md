# S30-P12 — the commit hook and the harness's Exercism `.local` file-name vector (four-eyes strict)

v2.0 (S31-P4) — supersedes v1.1 (the HEAD-sourced marked-vector filter in the hook). v1.1's candidate 4 passed 607 frozen tests
but each of three review rounds found another way its new stateful diff parser reported less than the baseline (form-feed / lone CR
synthesized headers, combined diffs); the records need one fixed name exempted, so v2 exempts that name and leaves the parser alone.
Candidate 4 is archived unmerged (`$STACK_WORKDIR/fe-s30e/`).

## Goal

The commit-time PII hook (`benchmark/bench/piicheck.py`, `diff_violations` / `_main`) refuses committing every tg2 run's
`positives.json` under `benchmark/results/` because its mDNS rule matches `exercism.local` in the carrier's allowed-command <!-- allow-pii-pattern -->
test vector `"ls exercism.local": "allow"` (a file name in an Exercism exercise directory, never a host). It is the only PII <!-- allow-pii-pattern -->
match in the real run records (both A8 runs, all files). Solving it means: that one name, standing alone as a complete hostname, is
not an mDNS finding; everything else the scanner reports today it still reports, exactly.

## Scope

- `benchmark/bench/piicheck.py` only (the shared pattern scan, so the hook and the harvest gate's main-bound scan both see it).
- New tests in `benchmark/bench/tests/s31_frozen/`.

## Settled constraints (designer)

- **The rule:** an `mDNS hostname` match is not a violation exactly when its matched text is `exercism.local` AND the complete <!-- allow-pii-pattern -->
  hostname is that text: the character immediately before the match is none of `.`, `-`, a Unicode letter, mark or decimal digit,
  or `_` (start of the scanned line counts as a boundary). One named constant (a frozenset of exactly that one name), next to
  `PLACEHOLDER_USERS` and in the same idiom.
- Only the mDNS class; every other pattern, the `allow-pii-pattern` marker, `EXEMPT_PATHS`, the path-scoped home exemptions, the
  diff parser, line numbering and the hook's entry point are unchanged. All paths (no `benchmark/results/` scoping: the name is
  safe anywhere, and path scoping is what needed the parser changes).
- S30-P10's harvest-gate vector filter (merged) stays as is.

## Assumptions

- No box of the campaign is named `exercism` (a real mDNS host `exercism.local` would pass; residual). <!-- allow-pii-pattern -->

## Supported conditions and data

- Whatever text the scanner receives today (staged diffs via `diff_violations`, whole files via `violations` / `violation_spans`).

## Interfaces

- `piicheck.violations(text, …)` / `violation_spans` / `diff_violations(diff)`: success path — a staged diff adding the real
  `positives.json` reports no violation; failure path — the same diff plus an added line `"host": "my-laptop.local"` reports exactly <!-- allow-pii-pattern -->
  that line's mDNS violation at its real line number.

## Acceptance criteria

1. The real run files (`positives.json` and the others of `benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/run/` and of the
   C397-identity run) staged under `benchmark/results/` pass the hook (`diff_violations` on their staged diff).
2. Refused exactly as on the baseline: `corp.exercism.local`, `my-exercism.local`, `-exercism.local` preceded by a hyphen, a <!-- allow-pii-pattern -->
   combining mark or Unicode letter glued before the name, `exercism.locals`, any other `.local` name, on the same line as the <!-- allow-pii-pattern -->
   exempt name or not; home paths, dash-flattened home paths and tokens on the exempt name's line.
3. Differential invariant (seeded, reproducible): over generated inputs (lines and staged-diff shapes mixing the name in and out of
   boundary context, other `.local` names, home paths, tokens, Unicode, line separators, CR / CRLF, combined-diff headers), the
   candidate's findings equal the baseline's (`piicheck.py` at the recorded baseline commit) minus exactly the mDNS findings the rule
   exempts — for `violations`, `violation_spans` and `diff_violations`.
4. Existing suites pass unchanged: `test_pii_check`, `s30d_frozen`, and every suite importing `piicheck`.

## Non-goals

- Changing the diff parser; scoping by path; collapsing S30-P10's harvest mechanism into this rule (a possible later cleanup);
  the naming hook; evidence scrubbing; the vector source or the positives format.

## Open questions

None.
