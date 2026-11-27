# S30-P12 — the commit hook and the marked harness vectors (four-eyes strict)

## Goal

S30-P10 made the harvest gate accept a `main`-bound record whose only mDNS-hostname matches lie inside occurrences of the
harness's own marked test vectors (string constants on `allow-pii-pattern`-commented lines of a closed source list, read from git
`HEAD`). The commit-time PII hook (`benchmark/bench/piicheck.py` `diff_violations` / `_main`, run on a staged diff's added lines)
was left unchanged, so committing those same records still refuses: on 2026-11-26 committing the stopped A8 run's `run/` files
refused on `positives.json` (`mDNS hostname`, the vector `ls exercism.local`), and every tg2 run's positives record will refuse the <!-- allow-pii-pattern -->
same way. Solving it means: the hook applies the same exemption, with the same rule, to added lines of staged files; everything
else the hook refuses today it still refuses.

## Scope

- `benchmark/bench/piicheck.py` (the hook path) and, so that one implementation serves both, `benchmark/bench/p426_harvest.py`'s
  S30-P10 helpers (mechanism free: move, share or wrap them; their observable behaviour stays exactly as accepted).
- New tests in `benchmark/bench/tests/s30e_frozen/`.

## Settled constraints (designer)

- **Same rule:** exempt literals are those of S30-P10 (closed source list, comment-marked lines, evaluated single-line string
  constants), read from the repository's git `HEAD` (not the index, not the working tree), failing closed; an mDNS match is exempt
  only when its exact span lies inside an occurrence (raw or JSON-escaped) of an exempt literal within the same added line's text;
  only the `mDNS hostname` class; every other class unchanged.
- The hook's existing exemptions (the `allow-pii-pattern` line marker, `EXEMPT_PATHS`, the guest-OS and model-output path rules,
  the placeholder vocabulary) are unchanged.
- The harvest gate's behaviour (S30-P10) is unchanged; its frozen tests (`s30d_frozen`) keep passing.

## Supported conditions and data

- Staged diffs as git produces them for the hook (added lines with their file paths), JSON records with escapes, long lines.
- The hook runs in the repository top level (as installed); a run where `HEAD` cannot be read exempts nothing.

## Interfaces

- `piicheck.diff_violations(diff)` (and the hook entry point): success path — a staged diff adding the 2026-11-26 `positives.json`
  reports no violation; failure path — the same diff with an added line `"host": "my-laptop.local"` reports exactly that line's <!-- allow-pii-pattern -->
  mDNS violation.

## Acceptance criteria

1. Committing the real 2026-11-26 run files (`positives.json` and the other five) passes the hook.
2. An added line with a `.local` name outside a vector occurrence, a home path, a dash-flattened home path or a secret-shaped token
   refuses exactly as today, including on the same line as a vector occurrence.
3. A vector defined only in the index or working tree (not at `HEAD`), on an unmarked line, or in a file outside the closed list,
   exempts nothing; a `HEAD` that cannot be read exempts nothing.
4. The existing hook tests (`test_pii_check` and the related suites), the S30-P10 frozen tests and the harvest suites pass
   unchanged.

## Non-goals

- Any other hook (the naming hook); evidence-branch scrubbing; the vector source or the positives format.

## Open questions

None.
