# C397 runaway accounting — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: strict (a guard's acceptance changes; scoring of model outcomes; harness integrity)
designer, implementer, fixes: Claude Code claude-opus-5-5 (designer); claude -p claude-opus-5-5 fec0dd59 (implementer); fresh claude-opus-5-5 sessions for fix rounds 1–4
test-writer: claude -p claude-sonnet-5-5 098e6f63; continued (deliveries 1–8); frozen 2026-11-26T05:31:14Z; seam-pinned tests judged invalid and amended (refrozen 08:04:18Z, 17:56:52Z); failing-case tests added per fix round
panel: design opinion r1, verify r2, verify r3 (the AGENTS cap) — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions each round
shared: designer, implementer, fixes, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C394, C398); commit: 49a0b3c84 (main), d7e5cb266 (the N16 arm, cherry-picked onto 096a41a33); push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| GLM F1, Sol P2 / P4 | design r1 | the probe cannot see the server record | adopted: probe candidate → chain promotion |
| Sol P1, GLM F10 | design r1 | no exact count recorded on a failed request | adapted: lower bound `T ≥ M − I`, kind `tool_call_runaway`; residual: natural end in the last interval + a parser misjudgement |
| GLM F2–F9, F11, Sol P5 / P8 | design r1 | registered shape through every pipeline step | adopted |
| Sol P3 | design r1 | tg1 non-p426 policies | adopted: p426 chains only; others refuse the candidate |
| Sol P6, GLM F13 | design r1 | correlation and `max_tokens` source | adopted |
| Sol P7, GLM F14 / F15 | design r1 | systemic faults; no-false-credit and §4.3-unreachable criteria | adopted |
| (b) 32 tests | delivery 2 | frozen tests pinned the seam the test-writer had to invent | judged invalid → amended by the test-writer |
| TW F1, F5 | delivery 2 | tg1-p426 readout refused promoted rows; uid ↔ hex id re-check | adopted (fix round 1) |
| TW F2 | delivery 2 | absent / unsettled worker log invalidates | declined: systemic carve-out (spec v1.2 note) |
| TW F3 | delivery 2 | widened `unproven` class on a candidate | accepted residual (candidate-only, bounded, never a credit) |
| TW F4 | delivery 2 | promotion of a kill-kind row | declined: excluded by the registered shape |
| Sol P10 / GLM F-new-1, Sol P9, P11, P12 | verify r2 | discard + rerun duplicate rows; first-request engagement; proven + accounting; gate restore | adopted (fix round 2) |
| Sol P8 | verify r2 | `load_slots` trusts chain.json facts | declined: every consumer re-verifies the sealed record |
| TW boundary 2 | delivery 6 | A1–A7 / KV readers refused accounting / harness-DNF sidecars | adopted (fix round 3) |
| Sol P10, P11, P13, TW round-3 hash | verify r3 | unproven first-request engagement; signals harness DNF; single open request; promoted + accounting sidecar hash | adopted (fix round 4; review cap reached — shown to the operator, C398) |
| scope | GLM, Sol | R4 for the named `p475_kv` positive; stricter sidecar refusals; `request_uid` in sealed keys | accepted |

Tests: frozen `s30c_frozen` 221 (the 6 modules do not import on the baseline; delivery 1: 36 / 105 fail on the baseline, all the
fixed behaviour); suites fail only as on the baseline (the real-record tests need the rerun's data; one pre-existing pytest-temp-path
PII trip). Real-engine positive R4 and the full probe item path: the designer's run on the new identity.
