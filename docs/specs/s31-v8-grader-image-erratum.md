# S31-P6 — the v8 record's mis-entered grader image id: a sealed erratum, and a measured field from now on (four-eyes strict)

v1.0 (designer, before any A8 verdict was computed on the C397-identity data).

## Goal

B8-A8 rejects every pair of the C397-identity A8 decider (all 8 legs VALID) on one rule 3.6 reason: each leg manifest's
`runtime.policy.toolchain.grader_image_id` (`sha256:6ed3b12a…`, the `aider-benchmark` image `bench.toolchain` inspects) differs
from the v8 record's `grader_image_id` (`sha256:98559f41…`). The v8 value is wrong: `p426_freeze v8` copies it from the hand-written
box-ops input `build_inputs.json`, which since S29 carried the tg2 grader's id (a duplicate of v8's own `tg2_image_id`). The facts
agree everywhere: every leg manifest of the S28, S29 and C397 runs, both arms, the C397 rehearsal legs (bound in v8 by
`rehearsal_receipts`) and S28's v8 record `6ed3b12a…`; the image dates from 2026-08-11. Solving it means: the readout accepts the
decider on its recorded facts through an explicit, sealed, reviewable correction of the one mis-entered field, every other check
unchanged; and no later v8 can carry a typed toolchain id that differs from the measured one.

## Scope

- `benchmark/bench/p426_verify.py` (B8-A8 rule 3.6's v8 identity, and B8-A8's hashed inputs).
- `benchmark/bench/p426_freeze.py` (`v8`: the toolchain grader image id is measured).
- New tests in `benchmark/bench/tests/s31b_frozen/`.
- The erratum record itself (`benchmark/results/m76/wave2.tg2/run/v8_erratum.json`) is written by the designer after the build.

## Settled constraints (designer)

- **The erratum** (`<A8 namespace>/run/v8_erratum.json`, optional): a sealed record (`p426_hooks.seal`) with `kind: "v8_erratum"`,
  `v8_sha256` (equals the published v8 record's `sha256`), `field` (exactly `grader_image_id`; any other field refuses), `declared`
  (equals the v8 record's value of that field), `corrected` (`sha256:<64 hex>`), `reason`, `ruling`, `evidence` (a list of strings).
  B8-A8 with a valid erratum uses `corrected` for that field in rule 3.6 and in nothing else; every leg manifest is still checked
  against it (so a leg that ran another image still rejects). The erratum is a hashed B8-A8 input and is reported in B8-A8's record
  (sha, field, declared → corrected). Present but invalid (seal, kind, v8 sha, field, declared, corrected format) → B8-A8 refuses
  (never silently ignored). Absent → behaviour and output unchanged.
- **v8 freeze:** `grader_image_id` is the measured `bench.toolchain.grader_image_id()` at freeze time; a `build_inputs`
  `grader_image_id` that differs refuses the freeze (absent is fine). Docker is mocked in tests.
- No other rule, field, consumer or record changes; signals read B8-A8 as they do.

## Supported conditions and data

- The committed A8 records (`benchmark/results/m76/wave2.tg2*/`), v8 records of the S28 and C397 identities, B8-A8 as built today.

## Interfaces

- `python -m bench.p426_verify --lever kv all --pair n16,x …`: success path — the C397 records plus a valid erratum → B8-A8
  `complete`, every pair accepted, the erratum reported; failure path — the same records without the erratum → every pair rejected
  on rule 3.6 exactly as today; with an erratum naming another field, a wrong `v8_sha256` or a broken seal → a refusal.
- `python -m bench.p426_freeze v8 …`: a `build_inputs.json` whose `grader_image_id` differs from the measured id → a refusal naming both.

## Acceptance criteria

1. On the real C397 records with the designer's erratum, B8-A8 is complete and accepts all four pairs; without it, unchanged.
2. A leg manifest whose image differs from `corrected` still rejects (a mutated copy of one real manifest).
3. Every invalid-erratum variant refuses; the erratum cannot change any field but `grader_image_id` or any rule but 3.6's identity.
4. Without an erratum, rule 3.6 judges every v8 record exactly as the baseline does (the S28-identity and superseded records
   included); existing suites pass or fail only as on the baseline.
5. The freeze refuses a mismatched typed id and records the measured one.

## Non-goals

- Re-freezing the C397 v8 record; any change to the chain, the probe or the legs; the S29-identity (superseded) run's readout.

## Open questions

None.
