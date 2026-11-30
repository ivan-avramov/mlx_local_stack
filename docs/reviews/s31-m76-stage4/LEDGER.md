# S31-P13 M76 stage 4 part 1 (V vs X on A1 / A5 / A7) — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: strict (the frozen campaign core and the readout's data path)
designer: Claude Code claude-opus-5-5; implementer: claude -p claude-opus-5-5 (session 4a3d446f; fix rounds 1–3 fresh: b9c5bd89, bb89d67d, fix 3)
test-writer: claude -p claude-sonnet-5-5, session 2a2c4a00, continued (deliveries 1–5); tests frozen 2026-11-29T18:25:18Z, candidate revealed after
panel: design opinion r1 (Sol, GLM), change verify r2 (Sol, GLM), verify r3 (Sol; the AGENTS cap) — cursor-agent gpt-5.6-sol-high / glm-5.2-high; briefed; fresh sessions; user instructions unconfirmed
shared: designer, implementer, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C398, C400); push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| Sol P1, GLM F1 | design r1 | build `s4` already names the A8 rerun | adopted: stage separate from build; `s4` unchanged |
| Sol P2 | design r1 | X = shipped not enforced | adopted: shipped commit + canonical entry hash at freeze (+ B8 re-check, v1.2) |
| Sol P3 | design r1 | three-arm record vs pair-shaped tg1 v8 | adopted: separate schemas, same commits |
| Sol P4–P10, GLM F2–F10, S1, S2 | design r1 | leg / freeze scope, stage binding, exact (x, v), stage-keyed M1, A7 sessions, panel check, role-keyed noise, closed artifact list, output refusals, stage-3 goldens | adopted (spec v1.1) |
| GLM F11 | design r1 | evidence-ref for reused agentic legs | declined: no reuse (C396) |
| TW delivery 2 | review | explicit `stage=3` ≠ default in two signals functions; B8 shipped re-check | adopted (fix round 1); interfaces recorded (spec v1.2) |
| TW test flaws | review | its own fixture / path assumptions | judged invalid; amended by the test-writer (delivery 3) |
| Sol r2 P3 (blocker) | verify r2 | `path_stage` classified by any `st4` ancestor | adopted (fix round 2): only below the explicit roots |
| Sol r2 P4–P8 | verify r2 | run-record stage stamps; receipt before refusal; arbitrary shipped ref; worktree names; mtp + `--stage 3` | adopted (fix round 2) |
| Sol r2 P9 | verify r2 | a whole-world stage-4 fixture | adapted: a failing-case test per finding (44); whole-world declined — readout faults fail closed after the legs and rerun without GPU, a harvest fault stops after the first leg |
| GLM r2 | verify r2 | — | NOTHING OF SUBSTANCE |
| Sol r3 P4 | verify r3 | a spoofed `--workdir` could still write a NOT_STARTED receipt into stage 3 | adopted (fix round 3, after the cap, as S30-P11): `--workdir` checked against `$STACK_WORKDIR` first; failing-case test; shown to the operator |

Tests: `s31d_frozen` (frozen 117 + amendments + fix-round tests); existing suites fail only as on the baseline (one
environment-caused failure, S30-P4); the committed stage-3 B8 / B8-A8 / SIGNALS regenerate byte-identically; the stage-3 panel
revalidates. Raw material: `$STACK_WORKDIR/fe-s31e/`.
