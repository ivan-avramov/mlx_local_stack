# S30-P12 — the commit hook and the harness's Exercism `.local` file-name vector (four-eyes strict)

v2.0 (S31-P4) — supersedes v1.1 (the HEAD-sourced marked-vector filter in the hook). v1.1's candidate 4 passed 607 frozen tests
but each of three review rounds found another way its new stateful diff parser reported less than the baseline (form-feed / lone CR
synthesized headers, combined diffs); the records need one fixed name exempted, so v2 exempts that name and leaves the parser alone.
Candidate 4 is archived unmerged (`$STACK_WORKDIR/fe-s30e/`).

v2.2 (S31-P7) — the rule lives in `diff_violations` only (the commit hook and the pre-push scan); `violations` / `violation_spans`
(the harvest gate's whole-file scan, which keeps S30-P10's vector filter) are unchanged: applied in the shared scan, the rule made
336 of S30-P10's frozen harvest tests fail (they assert the vector refuses when unmarked) — the implementer's report, confirmed by
emptying the constant (721 / 721 pass).

v2.1 — design review r1 (Sol, GLM) adopted, not re-reviewed: a right boundary as well as the left (Sol P1, GLM F1 / F4); criterion 2
split into still-reported and still-not-reported (Sol P2, GLM F3); the real records named by path and hash (Sol P3); the boundary
is read on the scanned string (GLM F5); the residual stated at the constant (GLM F2).

## Goal

The commit-time PII hook (`benchmark/bench/piicheck.py`, `diff_violations` / `_main`) refuses committing every tg2 run's
`positives.json` under `benchmark/results/` because its mDNS rule matches `exercism.local` in the carrier's allowed-command <!-- allow-pii-pattern -->
test vector `"ls exercism.local": "allow"` (a file name in an Exercism exercise directory, never a host). It is the only PII <!-- allow-pii-pattern -->
match in the real run records (both A8 runs, all files). Solving it means: that one name, standing alone as a complete hostname, is
not an mDNS finding; everything else the scanner reports today it still reports, exactly.

## Scope

- `benchmark/bench/piicheck.py` only: `diff_violations` (the commit hook `_main` and `local_gate`'s pre-push scan call it). The
  whole-file `violations` / `violation_spans` (the harvest gate) are unchanged.
- New tests in `benchmark/bench/tests/s31_frozen/`.

## Settled constraints (designer)

- **The rule:** an `mDNS hostname` match is not a violation exactly when its matched text is `exercism.local` AND the complete <!-- allow-pii-pattern -->
  hostname is that text: neither the character immediately before the match nor the one immediately after it is `.`, `-`, `_`, a
  Unicode letter, mark or decimal digit (start / end of the scanned string counts as a boundary; any other character, e.g. a quote,
  space, `:` or `/`, is a boundary). The boundary is read on the string the pattern scan scans (for `diff_violations`, the added
  line without its leading `+`). One named constant (a frozenset of exactly that one name), next to `PLACEHOLDER_USERS` and in the
  same idiom, with a comment naming the residual (a real host of that name would pass).
- Only the mDNS class; every other pattern, the `allow-pii-pattern` marker, `EXEMPT_PATHS`, the path-scoped home exemptions, the
  diff parser, line numbering and the hook's entry point are unchanged. All paths (no `benchmark/results/` scoping: the name is
  safe anywhere, and path scoping is what needed the parser changes).
- S30-P10's harvest-gate vector filter (merged) stays as is.

## Assumptions

- No box of the campaign is named `exercism` (a real mDNS host `exercism.local` would pass; residual). <!-- allow-pii-pattern -->

## Supported conditions and data

- Whatever diff text `diff_violations` receives today (staged diffs from the hook, `git show` output from the pre-push scan).

## Interfaces

- `piicheck.diff_violations(diff)` and the hook's `_main` (`violations` / `violation_spans` unchanged): success path — a staged diff adding the real
  `positives.json` reports no violation; failure path — the same diff plus an added line `"host": "my-laptop.local"` reports exactly <!-- allow-pii-pattern -->
  that line's mDNS violation at its real line number.

## Acceptance criteria

1. The real run files pass the hook when staged under `benchmark/results/` (`diff_violations` on their staged diff): every file of
   `benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/run/` (its `positives.json` sha256 `aaba61b2577e9dc9…`) and of
   `$STACK_WORKDIR/m76/p426/wave2.tg2/run/` (the C397-identity run; its `positives.json` sha256 `e80cc8a8f61c48f4…`). On the baseline
   each `positives.json` reports exactly one finding (the mDNS match on the `ls` vector line) and every other file none
   (designer-checked on the real files); the tests use the two vector lines as fixtures.
2. Still reported (the baseline reports each): `corp.exercism.local`, `my-exercism.local`, the name preceded by `-` or a <!-- allow-pii-pattern -->
   combining mark, the name followed by `.`, `-` or a combining mark (e.g. `exercism.local.example`), every other `.local` name <!-- allow-pii-pattern -->
   the baseline reports, on the same line as the exempt name or not; home paths, dash-flattened home paths and tokens on the
   exempt name's line. Still not reported (the baseline pattern never matches them): the name with `_` or a Unicode letter glued
   on either side, `exercism.locals`, `-Dexercism.local`; and `exercism.local:8080` is exempt (`:` ends a hostname). <!-- allow-pii-pattern -->
3. Differential invariant (seeded, reproducible): over generated inputs (lines and staged-diff shapes mixing the name in and out of
   boundary context, other `.local` names, home paths, tokens, Unicode, line separators, CR / CRLF, combined-diff headers), the
   candidate's findings equal the baseline's (`piicheck.py` at the recorded baseline commit) minus exactly the mDNS findings the rule
   exempts — for `diff_violations` (and the hook's `_main`); `violations` / `violation_spans` equal the baseline's exactly.
4. Existing suites pass unchanged: `test_pii_check`, `s30d_frozen` (S30-P10's harvest gate, untouched), and every suite importing
   `piicheck`.

## Non-goals

- Changing the diff parser; scoping by path; collapsing S30-P10's harvest mechanism into this rule (a possible later cleanup);
  the naming hook; evidence scrubbing; the vector source or the positives format.

## Open questions

None.
