# S34-P7 — the PII scan exempts `self.local` as a complete hostname (four-eyes strict; extends S30-P12)  <!-- allow-pii-pattern -->

v1.2 (designer, 2026-12-07; v1.1 applied design review r1 (Sol, GLM) once; v1.2 applies change review r2 Sol P8 / P2, GLM F1 (fix round 1), not re-reviewed; operator: "proceed as you recommend", on S34-P6 call B). allow-pii-pattern: this file names the token.

## Goal

The pre-push scan of the `evidence` branch (`bench.local_gate check` → `piicheck.diff_violations` → `commit_violations`) refuses  <!-- allow-pii-pattern -->
the push of local `evidence` `ac1e46a3b` on one line: Python source in a recorded tool output (`self.local = local`, from  <!-- allow-pii-pattern -->
`unittest.mock`, inside `benchmark/results/m76/wave2.st4p2/tg1-m76-st4p2-v-s2.a1/evidence/20261205T054046-5cfbdeee7b28/
python__paasio.json`, commit `3b9b4c24`) matches the mDNS-hostname rule `\b[a-z0-9][a-z0-9-]{2,}\.local\b`. It is not a host and
not PII; scrubbing it would falsify the recorded tool output. Solving it means: that push passes the scan with the evidence bytes
unchanged, and no finding the baseline scan reports is lost except that exact name standing alone as a complete hostname.  <!-- allow-pii-pattern -->

## Scope

- `benchmark/bench/piicheck.py`: `EXEMPT_LOCAL_NAMES`, its comment, and the standalone check of an exempt name.
- Tests in the existing scan-exempt module `benchmark/bench/tests/test_pii_check.py` (no new test package, no new exempt path);
  gate-level tests beside the existing `bench/tests/test_local_gate*.py` check harness.

## Settled constraints (designer)

- The exemption is the S30-P12 mechanism: an exact name in `EXEMPT_LOCAL_NAMES`, exempt only standing alone as a complete
  hostname (`_is_exempt_local_name`), only in `commit_violations` / `diff_violations`; `violations` (the strict reader) still
  reports it. Amended (Sol r1 P1): an exempt name is not standing alone when a neighbour is a backslash (a JSON / string escape,
  e.g. `\u002e`) or an IDNA full stop variant (U+3002, U+FF0E, U+FF61); this applies to every exempt name. Amended (Sol r2
  P8): also a neighbour that can encode or hide a continuing label — `%` (percent-encoding), any Unicode format character
  (category Cf, e.g. U+00AD, U+200B) and the dot look-alikes U+2024, U+FE52.
- The comment states each entry's reason: `exercism.local` an Exercism exercise file name (S30-P12); the second entry the Python  <!-- allow-pii-pattern -->
  attribute of a recorded `unittest.mock` tool output (S34-P7); both: not hosts, exempt only standing alone.  <!-- allow-pii-pattern -->
- No new mechanism (no Python-attribute heuristic, no path-scoped rule): one literal for one real match (the full scan of the 171
  171 unpushed evidence files finds `exercism.local` (exempt), `self.local` (this) and `model-metadata.local` (a pre-existing  <!-- allow-pii-pattern -->
  `SCRUB_MANIFEST.json` key, not an added line)).
- No evidence bytes change; no scan run is bypassed (`--no-verify` is not a remedy).

## Acceptance criteria

1. A fixture holding the complete added line from `3b9b4c24` (its repository path and the line's sha256 recorded in the test;
   extracted from git, never retyped): `diff_violations` of a one-file diff adding that line reports nothing; `violations` of
   that line's text (not a diff) reports exactly one mDNS finding whose match is the exempt name.
2. Still reported by `diff_violations` on an added line, with the reported match: `myhost.local` → `myhost.local`;  <!-- allow-pii-pattern -->
   `xself.local` → `xself.local`; `my-self.local` → `my-self.local`; `host-self.local` → `host-self.local`; `a.self.local` →  <!-- allow-pii-pattern -->
   the exempt name (its neighbour `.` continues the hostname); `a。self.local` and the JSON-escaped `\u002elocal` continuation →  <!-- allow-pii-pattern -->
   the exempt name (the r1 amendment); `self.local%2eexample%2elocal`, `self.local` + U+00AD + `.ab.local`, `self.local` + U+2024  <!-- allow-pii-pattern -->
   / U+FE52 / U+200B neighbours → the exempt name (the r2 amendment).  <!-- allow-pii-pattern -->
3. Unchanged from baseline: `exercism.local` standing alone is not reported; every other pattern reports as on baseline.  <!-- allow-pii-pattern -->
4. Gate level, on a fixture repository with an unpushed candidate submitted as `refs/heads/evidence` for the stack repository
   (the test asserts the candidate commit is in the introduced set): the fixture line passes the PII step; the same with
   `myhost.local` added refuses with a PII finding naming `myhost.local`.  <!-- allow-pii-pattern -->
5. The real push: `bench.local_gate check` given the pre-push line for local `evidence` `ac1e46a3b` over `origin/evidence`  <!-- allow-pii-pattern -->
   `d8e25a592` (every introduced commit, no push) reports no PII finding; the evidence bytes are unchanged.
6. Every existing piicheck / hook test passes or fails only as on the baseline.

## Residual

Any added line, in any file of any branch, has that one occurrence of the exempt name standing alone suppressed (every other
finding on the line is still reported) — a
real mDNS host literally named `self` would. `model-metadata.local` (a `SCRUB_MANIFEST.json` key) is not exempt: a line that adds  <!-- allow-pii-pattern -->
it is refused. The baseline's own gaps (S34-P9) are unchanged.  <!-- allow-pii-pattern -->
