# S31-P6 — the v8 record's mis-entered grader image id: a sealed erratum, and a measured field from now on (four-eyes strict)

v1.0 (designer, before any A8 verdict was computed on the C397-identity data). v1.1 — design review r1 (Sol, GLM) adopted, not
re-reviewed: both v8 writers through one measured helper (Sol P1); `build_problems` stops requiring the typed id (Sol P2, GLM F1);
`ToolchainError` → a refusal (Sol P3, GLM F7); the erratum's full schema and validation matrix (Sol P4, GLM F8); a direct rule 3.6
assertion (Sol P5); the output key (Sol P6, GLM F4); read as a hashed input (GLM F3); criterion 4 scoped (GLM F6); the trust model
stated (Sol P7, GLM F2: an audited designer assertion, not a verification). v1.2 (change verify r2): "non-blank"
wording (Sol P2, GLM F3). Declined: GLM F5 (the erratum lives beside its v8; one
naming another v8 is a contradiction and refuses).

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

- **The erratum** (`<A8 namespace>/run/v8_erratum.json`, optional), read through B8-A8's `Reader` (`try_read_bytes`) so it is a
  hashed input that `check_b8_a8` re-hashes. A JSON object sealed by `p426_hooks.seal` with exactly these keys: `kind` =
  `"v8_erratum"`; `v8_sha256` = the published v8 record's `sha256`; `field` = `"grader_image_id"` (the only correctable field);
  `declared` = the v8 record's value of that field, a full lowercase `sha256:<64 hex>`; `corrected` = the same format and != `declared`;
  `reason`, `ruling` = non-blank strings; `evidence` = a non-empty list of non-blank strings; `sha256` (the seal). Any deviation (not
  JSON / not an object, a missing or extra key, a type or format, the seal, the v8 sha, the field, `declared` != v8, `corrected` ==
  `declared`) → B8-A8 refuses, naming it (never silently ignored). A valid erratum replaces the v8 value of `grader_image_id` in rule
  3.6's v8 identity check only; every leg manifest is still checked against `corrected`.
- **Reporting:** B8-A8's record gains a top-level `v8_erratum` = `{file_sha256, sha256, field, declared, corrected, ruling}` only when
  an erratum is present; absent → the key is absent and the record is byte-identical to today's.
- **Trust model (stated):** the erratum is an audited designer assertion, not a verification: B8-A8 constrains it mechanically (the
  v8 it names, the declared value, every leg equal to `corrected`) but cannot tell a mis-typed v8 from a uniform toolchain change
  between freeze and legs; that distinction is the erratum's `evidence` (pre-freeze measurements, e.g. the rehearsal legs v8 binds by
  `rehearsal_receipts`) and its ruling, reviewed by people. Malicious resealing is out of scope (cooperative harness).
- **v8 freeze:** one helper used by every v8 writer (`cmd_v8` and `cmd_v8_tg2`) measures `bench.toolchain.grader_image_id()` and
  writes it as the record's `grader_image_id`; a `build_inputs` `grader_image_id` that differs refuses naming both; absent is
  accepted (`build_problems` no longer requires it); a `ToolchainError` (no docker, missing image, malformed answer) is a refusal
  (the CLI's `REFUSED:` / exit 2), never a traceback. Docker is mocked in tests.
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
2. A leg manifest whose image differs from `corrected` still rejects with the specific rule 3.6 `grader_image_id` reason (asserted
   on that reason, e.g. through the identity check directly or a fixture that keeps every other invariant).
3. Every invalid-erratum variant of the validation matrix refuses; the erratum cannot change any field but `grader_image_id` or any rule but 3.6's identity.
4. Without an erratum, B8-A8 judges every v8 record exactly as the baseline does and writes the same record; the existing B8-A8 /
   signals suites pass or fail only as on the baseline (freeze suites change only as criterion 5 requires).
5. Both v8 writers record the measured id; a mismatched typed id refuses naming both; absent is accepted; a `ToolchainError` refuses.

## Non-goals

- Re-freezing the C397 v8 record; any change to the chain, the probe or the legs; the S29-identity (superseded) run's readout.

## Open questions

None.
