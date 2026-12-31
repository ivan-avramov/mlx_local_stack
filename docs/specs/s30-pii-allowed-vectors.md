# S30-P10 — harness test vectors in published run records (four-eyes strict)

v1.1 — design review r1 (Sol, GLM) adopted, not re-reviewed: span containment (GLM F1, Sol P1); literal = evaluated string
constant on a comment-marked line, raw or JSON-escaped occurrence, fail closed (GLM F2, Sol P3); `main`-bound scans only (GLM F3);
the real positive named (GLM F4, Sol P2); mDNS class only (GLM F5); hook untouched, one helper at every site, escaped and
per-run cases (GLM F6, Sol P4, SR1, SR2).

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

- **Which vector:** the refused match is `ls exercism.local` (the mDNS rule needs a word boundary before the name; <!-- allow-pii-pattern -->
  `-Dexercism.local=true` does not match and is the no-match control). <!-- allow-pii-pattern -->
- **Exempt literals, from recorded facts:** recomputed for every harvest from the harvest `main` checkout's git `HEAD` tree (never
  the working tree, never cached across runs): in each file of a closed list in code (`benchmark/bench/tg2_testable.py` today),
  the evaluated values of the Python string constants whose physical line carries a comment token containing `allow-pii-pattern`
  (a marker inside a string does not count). An extraction error (file absent at HEAD, unparseable) fails closed: no exemption.
- **Span containment:** a `piicheck` match is exempt only when its exact span lies inside one occurrence, in the scanned text, of
  an exempt literal's value or of its JSON-escaped form (as `json.dumps` writes the value, without the quotes). Two matches with
  the same text are judged independently by position.
- **Class:** only the `mDNS hostname` class is exempt; every other PII class refuses as today even inside an exempt literal.
- **Where:** only scans of `main`-bound files; every evidence-bound scan (including the PII-after-scrub backstop for non-`main`
  files) is unchanged. One shared helper serves every `main`-bound scan site.
- Credential scans, exact-secret hits, the operator / email gates and the scrub are unchanged; the commit hook keeps reading the
  staged diff with its own line marker and never calls the new helper.

## Supported conditions and data

- `main`-bound JSON / text records as the harvest writes them (raw serialized bytes; JSON escapes included).
- The harvest runs in a `main` checkout whose `HEAD` contains the vector source.

## Interfaces

- The run-file publication (`p426_wave2` `publish_run_files` → the harvest's gate): success path — the 2026-11-26 `positives.json`
  publishes with no `PII` problem; failure path — the same record with an added `ls my-laptop.local` (not a marked vector) <!-- allow-pii-pattern -->
  refuses `PII: mDNS hostname`.

## Acceptance criteria

1. The real 2026-11-26 `positives.json` and the other run files of that run pass every `main`-bound PII scan.
2. At EVERY `main`-bound scan site: a file with only the vector passes; the vector plus `"host": "exercism.local"` outside it, <!-- allow-pii-pattern -->
   `foo.exercism.local` that is not inside a literal occurrence, a different `.local` name, a home path or a secret-shaped token <!-- allow-pii-pattern -->
   refuses exactly as today.
3. A literal on a marked line of a file outside the closed list, a literal on an unmarked line, and a marker inside a string do
   not exempt.
4. A marked literal edited or added in the working tree but not committed does not exempt (HEAD only); a missing or unparseable
   source fails closed.
5. A vector whose value needs JSON escaping (a quote or backslash) is exempt in its JSON-escaped occurrence (test fixture vector).
6. A non-mDNS class match inside an exempt literal still refuses.
7. Evidence-bound scans and the commit hook behave exactly as before; every existing harvest / `piicheck` test passes unchanged.

## Non-goals

- Changing the vectors, the carrier or the positives format (identity); the commit hook; evidence-bound files.

## Open questions

None.
