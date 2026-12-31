# S30-P5 KV panel member build from its recorded source — four-eyes record

```
[four-eyes 0.7.0] outcome: completed; mode: light
designer, implementer, fixes: Claude Code claude-opus-5-5 (designer); claude -p claude-opus-5-5 2d4578e6 (implementer); fresh claude-opus-5-5 7ef5f829 (fix round 1)
test-writer: claude -p claude-sonnet-5-5 71a41306; continued (deliveries 1–3); frozen 2026-11-25T10:14:09Z, candidate revealed after; fix-round tests added in delivery 3
panel: candidate opinion — sol: cursor-agent gpt-5.6-sol-high, glm: cursor-agent glm-5.2-high; briefed; fresh sessions
shared: designer, implementer, fixes, test-writer are Anthropic; not covered beyond the Sol / GLM opinion
go / accept: the designer (C394); commit: 6d9da5c55 on local branch s30/panel-build; push: none
```

| id | source | finding | disposition |
|---|---|---|---|
| implementer | candidate 1 | two shared A8 fixtures seal `v8_base.gitlinks={}` (labelled `build="s3"`): 4 existing tests refuse | scope call (designer): the fixtures get the s3 pins; `{}` as s3 would be the false label the change removes |
| TW F1 | delivery 2 | an unresolved relative member dir finds the wrong B8-A8 (fail-closed false refusal) | adopted: one fix round (resolve) |
| Sol P1 / GLM F1 | opinion | `kv_freeze` trusts `meta.build` for A8 | declined: `kv_export`, the only caller, validates the derived build at once |
| Sol P2 / GLM F5 / TW F2 | opinion, delivery 2 | a B8-A8 outside the committed layout refuses at ingest / seal / cursor | declined: residual, fail closed; the panel is frozen in place beside `B8-A8.json` (`5c990a3af`) |
| GLM F2 | opinion | defensive fallback in `_kv_check_manifest` with a gitlinks-shaped message | declined (unreachable, harmless) |
| GLM F3 / F4 | opinion | missing / explicit-path B8-A8 untested | adopted as tests (delivery 3) |
| GLM F6 | opinion | `kv_freeze` refuses a wrong build (beyond spec) | declined as a finding (added protection) |
| fix-round note | fix 1 | `kv_check_frozen(".")` from inside the member dir refuses (member from `out.name`) | declined: residual, pre-existing, fail closed |

Tests: frozen `s30b_frozen` 78 (baseline: 10 of the first 67 fail; candidate 2 78 / 78); the 15 panel suites fail only as on the
baseline (16 failed / 7 errors: the real-record tests that need the committed tg2 rerun records).
