# S34-P7 — the PII scan exempts `self.local` as a complete hostname (four-eyes strict; extends S30-P12)  <!-- allow-pii-pattern -->

v1.0 (designer, 2026-12-07; operator: "proceed as you recommend", on S34-P6 call B). allow-pii-pattern: this file names the token.

## Goal

The pre-push scan of the `evidence` branch (`bench.local_gate check` → `piicheck.diff_violations` → `commit_violations`) refuses
the push of local `evidence` `ac1e46a3b` on one line: Python source in a recorded tool output (`self.local = local`, from  <!-- allow-pii-pattern -->
`unittest.mock`, inside `benchmark/results/m76/wave2.st4p2/tg1-m76-st4p2-v-s2.a1/evidence/20261205T054046-5cfbdeee7b28/
python__paasio.json`, commit `3b9b4c24`) matches the mDNS-hostname rule `\b[a-z0-9][a-z0-9-]{2,}\.local\b`. It is not a host and
not PII; scrubbing it would falsify the recorded tool output. Solving it means: that push passes the scan with the evidence bytes
unchanged, and every real `.local` host (any other name, or `self.local` as part of a longer hostname) is still refused.  <!-- allow-pii-pattern -->

## Scope

- `benchmark/bench/piicheck.py`: `EXEMPT_LOCAL_NAMES` and its comment.
- New tests in `benchmark/bench/tests/s34_pii_self_local/` (a package).

## Settled constraints (designer)

- The exemption is the S30-P12 mechanism, unchanged: an exact name in `EXEMPT_LOCAL_NAMES`, exempt only standing alone as a
  complete hostname (`_is_exempt_local_name`), only in `commit_violations` / `diff_violations`; `violations` (the strict reader)
  still reports it.
- No new mechanism (no Python-attribute heuristic, no path-scoped rule): one literal for one real match (the full scan of the 171
  171 unpushed evidence files finds `exercism.local` (exempt), `self.local` (this) and `model-metadata.local` (a pre-existing  <!-- allow-pii-pattern -->
  `SCRUB_MANIFEST.json` key, not an added line)).
- No evidence bytes change; no scan run is bypassed (`--no-verify` is not a remedy).

## Acceptance criteria

1. `diff_violations` of a diff adding the real line (its exact bytes from `3b9b4c24`) reports nothing; `violations` of the same
   text still reports the mDNS finding.
2. Still reported by `diff_violations` (each on an added line): `myhost.local`, `xself.local`, `my-self.local`, `a.self.local`  <!-- allow-pii-pattern -->
   (`self.local` as the tail of a longer hostname), `self.local` inside `host-self.local`; unchanged from baseline:  <!-- allow-pii-pattern -->
   `exercism.local` (exempt standing alone) and every non-`.local` pattern.  <!-- allow-pii-pattern -->
3. `bench.local_gate check` on a fixture repository whose pushed `evidence` commit adds that line passes the PII step; the same
   fixture with `myhost.local` added refuses.  <!-- allow-pii-pattern -->
4. Every existing piicheck / hook test passes or fails only as on the baseline.

## Residual

A real mDNS host literally named `self` (`self.local`) would pass the scan.  <!-- allow-pii-pattern -->
