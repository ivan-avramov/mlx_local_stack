# S32-P5 part-2 spec — design review round 1 of 3 (four-eyes strict, opinion)

Material: `docs/specs/s32-m76-stage4-part2.md` v1.0 + part-1 spec, M76 spec, part-1 SIGNALS.json, current modules (baseline
`f20a61c77`). Context `briefed`; dispatched 2026-11-30 (`$STACK_WORKDIR/fe-s32a/panel-design/`, raw outputs kept there).

Members: GPT-5.6 Sol High (`cursor-agent --mode ask`, model `gpt-5.6-sol-high`, no session id reported, user instructions
unconfirmed) — returned P1–P7; GLM 5.2 High (`cursor-agent --mode ask`, `glm-5.2-high`, same) — returned B1–B6, M1–M8, m1–m3, S1–S2.
Shared vendor with the driver: none.

All site claims checked by grep on the baseline (`KV_ST4_A7`, `KV_ST4_ATTEMPT_RE`, `KV_ST4_FROZEN_REL_RE`, `(?:st4-)?`, `ns_stage == 4`,
`n16_within`, the `st4_v8_wave1_problems` call): confirmed.

| Finding | Raised by | Problem | Disposition |
|---|---|---|---|
| F1 hard-wired part-1 identity | Sol P4; GLM B1–B5, M2, M6 | "one mapping" is false: verify / signals / harvest / wave2 / plan hard-code `st4`, `(x, v)`, `wave*.st4`, `if stage` branches; a literal helper collides with part 1 or refuses its own records | **adopted** (original): constraint 1 — one identity descriptor; known sites listed; no `stage != 3` branching |
| F2 selector / record schema unsettled | Sol P3; GLM M7, m3 | "mechanism free" leaves records indistinguishable (part 2 writing `stage: 4`), CLIs unenumerated | **adopted** (original): `--stage 4 --part 2`, records `{stage: 4, part: 2}`, part-1 bytes kept, freeze subcommand named |
| F3 worktree reuse vs identity guard | Sol P2; GLM B8 | the worktree prefix is part of stage identity; reusing `m76-st4-*` refuses or misclassifies | **adopted** (original): constraint 3 — arm-source identity separate from artifact identity |
| F4 part-1 freeze check needs X | GLM B6 | `st4_record_problems` requires n16 / x / v roots | **adapted**: the part-2 freeze takes all three live part-1 worktrees (X still exists) and runs part 1's checks unchanged, rather than a new reduced check |
| F5 cross-identity refusal contradicts the part-1 inputs | Sol P1 | constraint 6 refuses the part-1 records constraint 2 / 5 require | **adopted** (original): constraint 7 — two typed foreign inputs only |
| F6 combined V − X / V − N16 state undefined | Sol P5; GLM M5, m2 | part-1 A7 is pending; panel-only axes; nothing says how a non-PASS sibling renders | **adopted** (original): `c396` = PASS only if both exactly PASS, else BLOCKED with reason; A1 / A5 / A7 only; fixture with A7 pending |
| F7 part-1 SIGNALS binding | Sol P6; GLM M3, S1 | "changed" has no reference; no byte-identical regeneration criterion for part 2 | **adapted**: no pin in the frozen record (part 1's readout legitimately changes when its A7 and panel land); the part-2 SIGNALS records the part-1 path / sha256, requires it tracked and unmodified, and is a pure function of its inputs; AC6 adds part-2 regeneration |
| F8 embedding schema unfixed | GLM M4 | two helpers would produce different shapes | **adopted**: `part1` / `axes.<AX>.part1` / `axes.<AX>.c396` |
| F9 noise floor under ref = n16 | GLM M1 | the role-key branch is taken only when ref ≠ n16 | **adopted** (original): role-key shape for every stage-4 identity |
| F10 closed artifact list / boundary set | Sol P7 | categories, not testable entries | **adopted**: the descriptor enumerates artifact kinds; AC2 / AC3 quantify over it |
| F11 session set restated | GLM m1 | "pilot, s1 / s2 / reload" contradicts "derived" | **adopted**: derived only |
| F12 consolidate constants | GLM S2 (scope request) | future stages pay the same cost | **adopted as part of F1** — required for part 2's correctness, so within the request |
