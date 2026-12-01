# S32-P5 part-2 spec — verify round 2 of 3 (four-eyes strict)

Material: spec v1.2 + the v1.0 → v1.2 diff, round-1 opinions and ledger, the unchanged modules. Fresh sessions (cursor-agent
cannot resume; said so), dispatched 2026-12-01 (`$STACK_WORKDIR/fe-s32a/panel-verify/`). Members: GPT-5.6 Sol High
(`gpt-5.6-sol-high`) — returned P1–P16; GLM 5.2 High (`glm-5.2-high`) — returned F1–F12 status, N1–N5, S1. Both verifies are
checks of the v1.1 diff, plus first reviews of v1.2's new A8 text.

Round-1 F1–F12: resolved per both members, except GLM's F1 "partially" — met for tg1, not for the tg2 sites v1.2 newly
depends on (covered by N1 below).

| Finding | Raised by | Problem | Disposition |
|---|---|---|---|
| R2-1 tg2 pair contradiction | Sol P13; GLM N5 | constraint 5 / AC3 "tg2 with V keeps refusing" contradicts constraint 10; `check_tg2_pair` is unconditional | **adopted** (introduced by v1.2): tg2 pairs per identity — stage 3 (n16, x), part 1 (x, v), part 2 none; AC3 updated |
| R2-2 A7-PASS trigger unenforced | Sol P14 | nothing stops a costly A8 run while A7 is pending / LOSS | **adopted** (introduced): the part-1 tg2 v8 refuses unless the committed part-1 SIGNALS shows A7 exactly PASS (path + sha recorded); resume included; AC7 |
| R2-3 A8 absent / pending state | Sol P15 | the committed part-1 SIGNALS has no A8 section | **adopted** (introduced): four A8 states; part 2 maps the absent section to `pending` |
| R2-4 A8 never blocks V | Sol P16 | `c396 = "V − X only"` leaves V eligible with A8 LOSS | **adopted** (introduced): constraint 11 `v_eligible`; AC8 |
| R2-5 tg2 sites unlisted | GLM N1 | every tg2 site hard-codes (n16, x) / `wave2.tg2`; a literal helper is not told | **adopted** (introduced): the tg2 sites listed (non-exhaustive, as tg1's) |
| R2-6 tg2 v8 not bound to Wave 1 / X receipt | GLM N2 | `cmd_v8_tg2` never calls the Wave 1 binding | **adopted** (introduced): Bindings bullet; AC7 |
| R2-7 positives on X | GLM N3 | `check_positives_args` requires N16; transfer pins "N16's commit" | **adapted**: positives on the identity's reference arm (X); the transfer pins are code-identity pins (`CANCEL_PATH_SHA256` hashes the cancel-path source, C366), not arm commits — kept, the re-pin part declined |
| R2-8 grader image keyed? | GLM N4 (minor) | a helper might key it per identity | **adopted**: one shared pin |
| R2-9 exhaustive list or a no-literal test | GLM S1 (scope request) | the "non-exhaustive" caveat lets sites hide | **declined**: a test asserting no literal outside the descriptor constrains source structure, not behaviour (four-eyes); AC2 / AC3 / AC7 already quantify behaviour over the descriptor's enumeration in both directions |
