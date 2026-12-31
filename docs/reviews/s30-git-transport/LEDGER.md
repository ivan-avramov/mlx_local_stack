# S30-P3 git transport identity in the harvest address gate — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: strict (the publication gate is a data boundary)
designer, implementer, fixes: Claude Code claude-opus-5-5 (designer); claude -p claude-opus-5-5 43e83099 (implementer); fresh claude-opus-5-5 ebb41ed7 (fix round 1)
test-writer: claude -p claude-sonnet-5-5 d3dc314f; continued (deliveries 1–3); frozen 2026-11-25T09:09:06Z, candidate revealed after; fix-round tests added in delivery 3 (frozen after)
panel: design opinion r1 + candidate verify r2 — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions (verify could not continue the r1 sessions)
shared: designer, implementer, fixes, test-writer are Anthropic; not covered: Anthropic-consistent errors outside the Sol / GLM rounds
go / accept: the designer (C394); commit: 76ba73b9b on local branch s30/harvest-git-transport; push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| Sol P1 / GLM F1 | r1 | bare `git` local part would exempt a real `git@gmail.com` | adopted (adapted): transport syntax only |
| Sol P2 | r1 | JSON escapes (`\ngit@…` scans as `ngit`) | adopted: escapes count as a boundary (backslash parity) |
| Sol P3 | r1 | box account named `git` (scrub rewrites it) | declined: residual, outside the supported conditions |
| GLM F2, F4, F5; Sol P4 / GLM F3; Sol P5 | r1 | operator-first placement; one predicate; term defined; non-reserved operator fixture; test dir / suites named | adopted |
| Sol P6 / GLM hazard | r2 | prose `git@gmail.com: thanks`, `https://git@gmail.com/x` pass | adopted: v1.2 (SSH schemes only; scp-like needs a path character); fix round 1 |
| Sol P5 | r2 | escape lookalikes in plain text (`C:\ngit@corp.io:x`) pass | declined: residual (contrived; needs a person `git@` after a literal `\n` and before `:`) |
| Sol P7 | r2 | JSON-escaped delimiters (`ssh:\/\/`, `\u003a`) still refuse | declined: fail closed; no encoder the harness uses emits them |
| GLM r2 test gaps | r2 | `\uXXXX`, backslash parity, uppercase URL userinfo, non-UTF-8 evidence untested | adopted as tests (delivery 3) |
| implementer fix note | fix 1 | `xssh://git@…` counts (no boundary before the scheme) | declined: residual |

Tests: frozen `s30a_frozen` 227 (baseline 82 fail, candidate 1 49 fail, candidate 2 227 / 227); 73 existing suite files fail only as on
the baseline (one pre-existing: `test_b2_s9_harvest::test_a_real_p426_leg_harvests_without_a_scrub_refusal`, a PII trip on the
pytest temp path). Designer acceptance: the six real run files of `m76/p426/wave2.tg2` pass the candidate's main gate; the baseline
refuses `positives.json`.
