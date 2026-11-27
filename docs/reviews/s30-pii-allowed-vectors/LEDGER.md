# S30-P10 harness test vectors in published run records — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: strict (the PII publication gate, a data boundary)
designer, implementer, fixes: Claude Code claude-opus-5-5 (designer); claude -p claude-opus-5-5 (implementer); fresh claude-opus-5-5 (fix round 1)
test-writer: claude -p claude-sonnet-5-5; continued (deliveries 1–3); frozen 2026-11-26T19:20:53Z; fix-round tests added
panel: design opinion r1 + verify r2 — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions
shared: designer, implementer, fixes, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C394, C398); commit: cd4347db3; push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| GLM F1, Sol P1 | design r1 | text-based exemption would exempt a real name elsewhere in the file | adopted: span containment |
| GLM F2, Sol P3 | design r1 | literal semantics, JSON escaping, marker recognition | adopted: evaluated constants on comment-marked lines, raw / JSON-escaped occurrence, fail closed |
| GLM F3 | design r1 | scan site 1 also serves evidence files | adopted: main-bound scans only |
| GLM F4, Sol P2 | design r1 | only the `ls` vector matches the mDNS rule; the gradlew vector is a no-match control | adopted |
| GLM F5 | design r1 | a future marked secret-shaped literal | adopted, narrowed: mDNS class only |
| GLM F6, Sol P4, SR1, SR2 | design r1 | hook untouched; one helper at every site; escaped and per-run cases | adopted |
| Sol P2 | verify r2 | quadratic containment check | adopted: O(N log N) (fix round 1) |
| GLM gaps | verify r2 | f-string, multi-line string fixtures | adopted as tests |
| GLM F1 | verify r2 | `p475_kv` main-bound publish not covered | declined: it never carries tg2 vectors (test-writer, Sol); fails closed |
| GLM F2–F4 | verify r2 | new span helper, extra JSON form, silent subdirectory fail-closed | declined (harmless; refusal text unchanged) |

Tests: frozen `s30d_frozen` 660 (baseline 528 fail) + 95 fix-round tests, 755 / 755; existing suites fail only as on the baseline.
The commit hook was out of scope; its matching barrier is S30-P12.

Raw briefs, helper reports and panel outputs (they quote the patterns under review verbatim, so they are not committed): `$STACK_WORKDIR/fe-s30d/record/`.
