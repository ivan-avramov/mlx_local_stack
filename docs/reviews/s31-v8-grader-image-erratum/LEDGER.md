# S31-P6 the v8 record's mis-entered grader image id — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: strict (the readout's provenance guard, the verdict's data path)
designer: Claude Code claude-opus-5-5; implementer: claude -p claude-opus-5-5 (session 312f8ca1)
test-writer: claude -p claude-sonnet-5-5 (session 5da6f21e), continued (delivery 1, fixture amendment before reveal, review); tests frozen 2026-11-28T20:34:28Z, candidate revealed after
panel: design opinion r1 (spec v1.0) and change verify r2 — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions; user instructions unconfirmed
shared: designer, implementer, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C398); recorded before any A8 verdict on the C397 data was computed; push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| Sol P1 | design r1 | two v8 writers (`cmd_v8`, `cmd_v8_tg2`) | adopted: one measured helper |
| Sol P2, GLM F1 | design r1 | `build_problems` still required the typed id | adopted |
| Sol P3, GLM F7 | design r1 | `ToolchainError` would be a traceback | adopted: a refusal |
| Sol P4, GLM F8 | design r1 | erratum schema underspecified | adopted: full schema + validation matrix |
| Sol P5 | design r1 | criterion 2 could pass vacuously | adopted: the specific rule 3.6 reason |
| Sol P6, GLM F4 | design r1 | output key unspecified | adopted: top-level `v8_erratum`, present only with an erratum |
| GLM F3 | design r1 | not necessarily a hashed input | adopted: `Reader.try_read_bytes` |
| GLM F6 | design r1 | criterion 4 vs criterion 5 | adopted: scoped |
| Sol P7, GLM F2 | design r1 | the erratum cannot tell a typo from a uniform toolchain change | adapted: trust model stated (audited designer assertion); the pre-freeze rehearsal manifests it cites are committed on `evidence` (`f4fb16881`) |
| GLM F5 | design r1 | an erratum naming another v8 | declined: it lives beside its v8; a mismatch refuses |
| designer | build | 35 existing freeze tests typed an id different from the mocked measured one | judged invalid under criterion 5; fixtures amended by the test-writer (2 files) |
| TW 1, Sol P2, GLM F3 | review, verify r2 | "non-blank" stricter than "non-empty" | adopted: spec wording (v1.2) |
| Sol P1 | verify r2 | explicit `null` typed id treated as absent | declined: records the measured id; cannot produce a wrong v8 |
| TW 3, Sol P4, GLM F2 | review, verify r2 | duplicate JSON keys (last wins) | declined: cooperative-harness trust model |
| Sol P3 | verify r2 | regression parity by per-file counts, not node ids | residual; the pre-push gate runs the full suite |
| TW 5, GLM F8 | review, verify r2 | SIGNALS shows the erratum only through its inputs | declined in code; stated in the README and the ship recommendation |
| TW 2 / 4, GLM F1 / F4–F7 | review, verify r2 | untested symlink refusal, dead defensive check, key order, stale-erratum and all-legs cases | declined (harmless; follow from tested checks) |

Tests: `s31b_frozen` 113 (baseline 85 fail) → 113 / 113; the amended freeze files as on the baseline; 90 other importing files fail
only as on the baseline (per-file counts). Real records: without the erratum all four pairs reject exactly as before (record
byte-identical); with the designer's erratum (`13e226c0…`) B8-A8 is complete. Raw material: `$STACK_WORKDIR/fe-s31b/`.
