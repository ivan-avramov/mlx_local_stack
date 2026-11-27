# S30-P12 the commit hook and the marked harness vectors — four-eyes record

```
[four-eyes 0.7.0] outcome: in progress (fix round 4 pending, after the A8 decider); mode: strict (the PII commit hook, a data boundary)
designer, implementer, fixes: Claude Code claude-opus-5-5 (designer); claude -p claude-opus-5-5 (implementer, fix rounds 1–3)
test-writer: claude -p claude-sonnet-5-5 (deliveries 1–3); frozen 2026-11-27T05:07:25Z; fix-round tests added (test_fix_rounds.py)
panel: design opinion r1, verify r2, verify r3 (S31-P2, the AGENTS cap) — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions; user instructions unconfirmed
shared: designer, implementer, fixes, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C394, C398); commit: none yet; push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| r1 set | design r1 | per-line filter, injected vectors, real line numbers; containment per added line; `benchmark/results/` only; complete hostname span; two JSON spellings; invocation root and order; vectors committed first | adopted (spec v1.1) |
| change round | test-writer | an added `++ b/benchmark/results/y` line parsed as a header | adopted: headers only in a file's header block |
| R2-1 (Sol P1) | verify r2 | `splitlines()` splits on form-feed / U+2028 …, synthesizing a `diff --git` that skips later lines | adopted (fix round 2): split on `"\n"` only |
| R2-2 (Sol P2) | verify r2 | ASCII-only left span extension suppresses a Unicode-prefixed vector hostname | adopted (fix round 2): Unicode label characters |
| R2-4, R2-5 | verify r2 | `<unknown>` path reset; whole-file vs per-line parity for a newline vector | ratified / accepted residuals |
| R2-6 | verify r2 | no permanent regressions for the spoofs | adopted: 193 tests (test-writer delivery 3) |
| R2-8, R2-9 | verify r2 (GLM) | headerless diff; prefix without slash | declined (git always emits a `diff ` header; the constant has the slash) |
| fix round 3 | test-writer | `violation_spans` re-split an added line, misreporting line numbers | adopted: one added line = one unit |
| Sol P2 | verify r3 | `text=True` universal newlines turn a lone CR into a line break → synthetic header skips later lines (hook `_main`, `local_gate._git`); reproduced, a regression vs `main` | adopted → fix round 4 |
| Sol P3 | verify r3 | a combining mark glued before a vector-initial hostname escapes the span; reproduced | adopted (adapted) → fix round 4 |
| Sol P4 | verify r3 | the pre-push scan's merge commits (`diff --cc`) never reset the header state → later files scanned under a stale path; reproduced, a regression vs `main` | adopted → fix round 4 |
| Sol P5 | verify r3 | `\ No newline at end of file` advances the line counter | declined here: pre-existing, line number only → phase 6 |
| GLM F1–F4 | verify r3 | quoted non-ASCII path (R2-4); newline vector, subdirectory cwd, binary line tests | declined: accepted residual / scope requests |

Tests: frozen `s30e_frozen` 607 / 607 on candidate 4; `s30e_frozen` + `s30d_frozen` + `test_pii_check` 1328 passed, 46 skipped.

Raw briefs, helper reports and panel outputs (they quote the patterns under review verbatim, so they are not committed): `$STACK_WORKDIR/fe-s30e/`.
