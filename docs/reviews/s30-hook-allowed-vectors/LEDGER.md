# S30-P12 the commit hook and the harness's Exercism `.local` file-name vector — four-eyes record

```
[four-eyes 0.7.0] outcome: completed (v2.2); mode: strict (the PII commit hook, a data boundary)
v1 (stopped, S31-P4): implementer / fixes claude -p claude-opus-5-5; test-writer claude -p claude-sonnet-5-5; panel design r1, verify r2, verify r3
v2: designer Claude Code claude-opus-5-5; implementer claude -p claude-opus-5-5 (fix round 1: a fresh session ee52695a)
test-writer: claude -p claude-sonnet-5-5, session 8bfd9167, continued (delivery 1, two amendments before reveal, review); tests frozen 2026-11-28T19:19:16Z, candidate revealed after
panel: v2 design opinion r1 and change verify r2 — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions; user instructions unconfirmed
shared: designer, implementer, test-writer are Anthropic; not covered beyond the Sol / GLM rounds
go / accept: the designer (C394, C398; the operator: "go for another fix round … evaluate if we're ratholing", S31-P4); push: none
```

## v1 (HEAD-sourced marked-vector filter; stopped, superseded by v2 — S31-P4)

| id | source | finding | disposition |
|---|---|---|---|
| r1 set | design r1 | per-line filter, injected vectors, real line numbers; containment per added line; `benchmark/results/` only; complete hostname span; two JSON spellings; invocation root and order; vectors committed first | adopted (spec v1.1) |
| change round | test-writer | an added `++ b/benchmark/results/y` line parsed as a header | adopted: headers only in a file's header block |
| R2-1, R2-2 | verify r2 (Sol) | `splitlines()` synthesizes headers; ASCII-only span extension | adopted (fix round 2) |
| R2-4 … R2-9 | verify r2 | path reset; newline vector parity; regressions; headerless diff; prefix slash | ratified / residual / adopted / declined |
| fix round 3 | test-writer | per-line re-split misreports line numbers | adopted |
| Sol r3 P2 / P3 / P4 | verify r3 | lone CR via `text=True`; glued combining mark; combined diffs (`diff --cc`) — each a regression vs `main` | adopted, then superseded: v2 removes the parser change that caused them |

## v2 (exact-name exemption in `diff_violations`)

| id | source | finding | disposition |
|---|---|---|---|
| Sol P1, GLM F1 / F4 | design r1 | left boundary only: `exercism.local.example` would pass | adopted: both boundaries | <!-- allow-pii-pattern -->
| Sol P2, GLM F3 | design r1 | criterion 2 listed cases the baseline never matches | adopted: split by the baseline's behaviour |
| Sol P3 | design r1 | real records not pinned | adopted: path + sha256 |
| GLM F2, F5 | design r1 | residual at the constant; boundary on the scanned string | adopted |
| implementer | build | the rule in the shared scan breaks 336 accepted S30-P10 harvest tests | adopted (S31-P7, v2.2): `diff_violations` only |
| designer | build | two S30-P10 tests pinned "the hook is unchanged" | judged invalid; amended by the test-writer, intent kept (non-exempt forms still refuse; whole-file API unchanged) |
| TW F1 / F3, GLM minors | review, verify r2 | `_MDNS_WHY` in the pattern tuple; `violation_spans` routing; untested constant | declined (value identical; cosmetic) |
| TW F2, GLM minor | review, verify r2 | the docstring does not mention the exemption | adopted by the designer at apply (one sentence) |
| Sol | verify r2 | — | NOTHING OF SUBSTANCE |

Tests: frozen `s31_frozen` 436 (baseline 108 fail) → 436 / 436 on the candidate; `s30d_frozen` 709 passed, 46 skipped (the two
amended tests fail on the baseline by design); every other suite importing `piicheck` 469 passed. On `main` the real-record
tests skip (the reference copies live in the build worktree). Residual: a real host named `exercism` would pass the hook.

Raw briefs, helper reports and panel outputs (they quote the patterns under review verbatim): `$STACK_WORKDIR/fe-s30e/`, `fe-s31a/`.
