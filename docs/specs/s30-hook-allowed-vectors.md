# S30-P12 — the commit hook and the marked harness vectors (four-eyes strict)

v1.1 — design review r1 (Sol, GLM) adopted, not re-reviewed: a pure per-line filter with injected vectors and real line numbers
(GLM F1, Sol P3); containment per added line (GLM F2 / F7); records under `benchmark/results/` only (Sol P1); the complete
hostname span, in both gates (Sol P2); exactly two JSON spellings (GLM F3, Sol P4); invocation root and order (GLM F5 / F6); vectors
committed before the records citing them (GLM F4); mechanism free, behavioural parity (Sol P5).

## Goal

S30-P10 made the harvest gate accept a `main`-bound record whose only mDNS-hostname matches lie inside occurrences of the
harness's own marked test vectors (string constants on `allow-pii-pattern`-commented lines of a closed source list, read from git
`HEAD`). The commit-time PII hook (`benchmark/bench/piicheck.py` `diff_violations` / `_main`, run on a staged diff's added lines)
was left unchanged, so committing those same records still refuses: on 2026-11-26 committing the stopped A8 run's `run/` files
refused on `positives.json` (`mDNS hostname`, the vector `ls exercism.local`), and every tg2 run's positives record will refuse the <!-- allow-pii-pattern -->
same way. Solving it means: the hook applies the same exemption, with the same rule, to added lines of staged files; everything
else the hook refuses today it still refuses.

## Scope

- `benchmark/bench/piicheck.py` (the hook path) and `benchmark/bench/p426_harvest.py`'s S30-P10 helpers. Mechanism free (share,
  wrap or duplicate); behavioural parity of the two gates is shown by shared conformance tests.
- New tests in `benchmark/bench/tests/s30e_frozen/`.

## Settled constraints (designer)

- **Exempt literals:** exactly S30-P10's (closed source list, comment-marked lines, evaluated single-line string constants), read
  from the repository's git `HEAD` (not the index, not the working tree); `HEAD` unreadable → no exemption.
- **The filter** (one predicate, both gates): an `mDNS hostname` match is exempt only when the COMPLETE hostname span (the match
  extended left over any preceding `label.` sequence, so `corp.exercism.local` is judged as a whole) lies inside one occurrence, <!-- allow-pii-pattern -->
  in the same scanned text, of an exempt literal's raw value or of exactly its `json.dumps(v)` or `json.dumps(v,
  ensure_ascii=False)` spelling without the quotes; any other escape spelling does not exempt. Only the mDNS class. In the harvest
  gate this tightens S30-P10 (the complete hostname span); its accepted tests keep passing.
- **The hook:** applies the filter per added line (the scanned text is that one added line; containment never crosses lines),
  reporting each remaining violation at the added line's real line number; only for staged files under `benchmark/results/`;
  vectors resolved once per hook run from `git rev-parse --show-toplevel` (with `GIT_*` stripped, as S30-P10 does). Order:
  whole-file exemptions (`EXEMPT_PATHS` and the path rules) → the `allow-pii-pattern` line marker → the pattern scan → the vector
  filter. Every existing hook exemption is unchanged.
- **Operational:** a vector must be on `HEAD` before a record citing it is committed (separate commits).

## Supported conditions and data

- Staged diffs as git produces them for the hook (added lines with their file paths), JSON records with escapes, long lines.
- The hook runs in the repository top level (as installed); a run where `HEAD` cannot be read exempts nothing.

## Interfaces

- `piicheck.diff_violations(diff)` (and the hook entry point): success path — a staged diff adding the 2026-11-26 `positives.json`
  reports no violation; failure path — the same diff with an added line `"host": "my-laptop.local"` reports exactly that line's <!-- allow-pii-pattern -->
  mDNS violation.

## Acceptance criteria

1. Committing the real 2026-11-26 run files (`positives.json` and the other five) under `benchmark/results/` passes the hook.
2. An added line with a `.local` name outside a vector occurrence (incl. `corp.exercism.local`, and a vector on line N with the <!-- allow-pii-pattern -->
   name on line N + 1), a home path, a dash-flattened home path or a secret-shaped token refuses exactly as today, reported at its
   real line number, including on the same line as a vector occurrence.
3. The vector text in a staged file outside `benchmark/results/` refuses; a vector defined only in the index or working tree, on an
   unmarked line, or in a file outside the closed list exempts nothing; an unreadable `HEAD` exempts nothing; another JSON escape
   spelling exempts nothing.
4. The harvest gate: every S30-P10 frozen test (`s30d_frozen`) passes; a `corp.`-prefixed vector hostname now refuses there too.
5. The existing hook tests (`test_pii_check` and related suites) and the harvest suites pass unchanged.

## Non-goals

- Any other hook (the naming hook); evidence-branch scrubbing; the vector source or the positives format.

## Open questions

None.
