# S30-P10 — harness test vectors in published run records (four-eyes strict)

## Goal

The harvest gate (`benchmark/bench/p426_harvest.py`, its `piicheck.violations` scans of `main`-bound files at ≈ lines 110, 1189
and 1291) keeps PII patterns off the public `main` branch. The tg2 known positives record (`positives.json`) carries, verbatim,
the carrier's own allowed-command test vectors from `benchmark/bench/tg2_testable.py` (`LOCAL_WORD_COMMANDS`), among them
`./gradlew test -Dexercism.local=true` and `ls exercism.local`. `piicheck`'s mDNS rule matches `exercism.local` and the <!-- allow-pii-pattern -->
publication of the run files refuses (2026-11-26, the stopped S29-identity run; it recurs for every tg2 identity that records
these vectors). The source line already carries the repository's reviewed exemption marker `allow-pii-pattern` and is public on
`main`. Solving it means: a pattern match whose matched text is a harness test vector already published in the reviewed source
under that marker does not refuse a `main`-bound record; every other PII match refuses exactly as today, and a vector that is
NOT in such a marked source line still refuses.

## Scope

- `benchmark/bench/p426_harvest.py` (the three `piicheck` scan sites of `main`-bound files) and, if the mechanism needs it,
  `benchmark/bench/piicheck.py`.
- New tests in `benchmark/bench/tests/s30d_frozen/`.

## Settled constraints (designer)

- The exemption is derived from recorded facts: the committed source at the harvest's `main` checkout (its git `HEAD` tree, not
  the working tree), lines carrying `allow-pii-pattern`, the string literals on those lines. A match is exempt only when its
  matched text occurs inside one of those literals AND the literal occurs verbatim in the scanned file.
- Only PII-pattern matches (`piicheck`) are affected; credential scans, exact-secret hits, the operator address / domain checks,
  the email gate (S30-P3) and the scrub are unchanged.
- The exempt set is bounded: only the files the harness owns as vector sources (`benchmark/bench/tg2_testable.py` today; a
  closed list in code), never "any marked line anywhere".
- Mechanism free otherwise.

## Supported conditions and data

- `main`-bound JSON / text records as the harvest writes them (raw serialized bytes; JSON escapes included).
- The harvest runs in a `main` checkout whose `HEAD` contains the vector source.

## Interfaces

- The run-file publication (`p426_wave2` `publish_run_files` → the harvest's gate): success path — the 2026-11-26 `positives.json`
  publishes with no `PII` problem; failure path — the same record with an added `ls my-laptop.local` (not a marked vector) <!-- allow-pii-pattern -->
  refuses `PII: mDNS hostname`.

## Acceptance criteria

1. The real 2026-11-26 `positives.json` (and the other run files of that run) pass every `main`-bound PII scan.
2. A `main`-bound file carrying a `.local` name, a home path or a secret-shaped token that is not inside a marked vector literal
   refuses exactly as today (each pattern class tested), including a file that carries both a marked vector and such a match.
3. A vector literal present on a marked line of a file outside the closed source list does not exempt.
4. A marked literal that is edited in the working tree but not committed does not exempt (HEAD tree only).
5. Every existing test of the harvest gate and `piicheck` passes unchanged; the commit hook's behaviour is unchanged.

## Non-goals

- Changing the vectors, the carrier or the positives format (identity); the commit hook; evidence-bound files.

## Open questions

None.
