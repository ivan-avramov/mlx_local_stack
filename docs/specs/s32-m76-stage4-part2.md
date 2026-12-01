# S32-P5 — M76 stage 4 part 2: V vs N16 on A1–A5 / A7 (four-eyes strict)

v1.0 (designer, C403 / S32-P5) — not yet reviewed. Authority: C396 (2) (V ships only if V − X AND V − N16 both PASS), C400 (2)
(V − N16 read where V − X passes, N16 rerun on that axis), C401 (1)–(2) (part 2 built on a V − X PASS trend; N16 rerun, stage-3
N16 legs not reused), C403 (part 2 the designer's, bias for quality), S32-P5 (a fresh order-balanced (N16, V) pair). Builds on
`docs/specs/s31-m76-stage4.md` (part 1) and `docs/specs/m76-tq4-certification.md` §7 / §8.

## Goal

Part 1 measures V − X. V (`tq4_attention: m72_v1`) is lossy (C319), so it can replace the shipped X only if it also holds against
the native16 incumbent: V − N16 must PASS on every axis V − X passed. Part 2 runs the pair (N16, V) — reference N16, treatment V —
on the same axes, items, seeds, blocks, tiers, looks, rules and guards as stage 3's (N16, X) and part 1's (X, V), under its own
names and namespaces, and produces a V − N16 readout beside, never over, stage 3's and part 1's records. Both arms run fresh, in
order-balanced blocks (block 1 N16 → V, block 2 V → N16), so accuracy, speed and latency are each read from matched-state pairs.

## Scope

- The modules part 1 touched (`benchmark/bench/p426_plan.py`, `p426_wave1.py`, `p426_wave2.py` (tg1 only), `p426_leg.py`,
  `p426_freeze.py`, `p426_verify.py`, `p426_signals.py`, `p426_panel.py`, `p426_harvest.py` where it derives paths, the receipt /
  dossier bindings) and whatever they import for names / namespaces.
- New tests in `benchmark/bench/tests/` (a new directory beside `s31d_frozen/`).

## Settled constraints (designer)

1. **A distinct run identity.** Part 2 is its own identity beside stage 3 and part 1, selected explicitly on every CLI (mechanism
   free: a new stage value or a part selector; absent = stage 3 as today). Its tag is `st4p2`: leg / tune names `m76-st4p2-<arm>-…`,
   attempts `tg1-m76-st4p2-<arm>-<session>.a<n>`, rows under `benchmark/results/<entry>/` by those tunes, namespaces
   `benchmark/results/m76/{wave1,wave2,panel}.st4p2/`, readout `benchmark/results/m76/st4p2/{B8.json,SIGNALS.md,SIGNALS.json}`,
   scratch `$STACK_WORKDIR/m76/p426/st4p2/…`, rehearsal scratch `$STACK_WORKDIR/m76/p426/rehearsal/st4p2/…`, review scratch, pair
   dossiers, receipts, evidence-stage dirs. One mapping (part 1's section of `p426_plan`, extended), used by every producer and
   consumer. No part-2 artifact equals or resolves into a stage-3 or part-1 path, and the reverse.
2. **Arms are part 1's.** Part 2 runs the part-1 worktrees `$STACK_WORKDIR/worktrees/m76-st4-{n16,v}` at the part-1 commits
   (N16 = the base `be4e0fffd`, V `dfe4e19e4`), build s4. The part-2 Wave 1 frozen record binds the part-1 frozen record by sha256
   and refuses unless its arm commits, worktrees, registry hashes and pins equal part 1's (the part-1 freeze already proved N16 =
   the base and V = X + `m72_v1`, X = the shipped entry); it re-runs part 1's freeze checks on the live worktrees.
3. **Pair.** Part 2 allows exactly (n16, v) at every producer and consumer; any other pair under part 2 refuses; part 1 keeps
   allowing only (x, v); stage 3 keeps refusing any pair naming V; tg2 with V keeps refusing.
4. **Axes and plan.** A1, A2, A3, A4, A5 (Wave 1) and A7 (tg1: pilot, s1 / s2 / reload) with stage 3's items, seeds, blocks,
   tiers, looks and session set, derived from the same B7 plan and code, never restated. M1 dropped (as part 1: stage 1's matrix
   certifies memory), reported `not_run`. The tg1 chain has its own rehearsal manifest, v8 (pair-shaped (n16, v), bound to the
   part-2 Wave 1 record's commits and to the reference arm's (N16 base) quiet-box suite receipt) and pilot amendment.
5. **Readout.** B8 / signals / panel compute V − N16 with the stage-3 rule (B7 `axis_verdict`, same α / looks), labelled
   "V − N16"; the reference arm's within-arm noise diagnostic (N16 s1 vs s2) under the role key; C173 loss bound reported. The
   readout also names, read-only, part 1's committed `st4/SIGNALS.json` (sha256 + per-axis V − X verdict) beside each V − N16
   verdict, so the record shows the C396 (2) condition per axis; it never recomputes or alters part 1.
6. **Stage binding.** Every consumer binds the expected identity: a stage-3 or part-1 record (B8, frozen, v8, rows, attempts)
   passed to a part-2 consumer, or the reverse, refuses; an output path resolving into another identity's namespace refuses.
7. All existing guards apply unchanged (pair gate, receipts, fingerprints, harvest, PII, the env-stripped launchers, M50).

## Assumptions

- Stage 3's rules and B7's α per axis transfer to V − N16 unchanged (pre-registered, M76 spec §7 / §8).
- Re-using part 1's worktrees is safe because rows are written under part-2 tune names (no file a part-1 leg wrote is touched).

## Supported conditions and data

- Committed stage-3 and part-1 records and readouts (must keep verifying / regenerating identically); part-2 records as its
  producers write them.

## Interfaces

- Sequencers: `p426_wave1 … --lever kv --pair n16,v <part-2 selector> --arm-root n16=… --arm-root v=…` and `p426_wave2 … --lever kv
  --corpus tg1 --pair n16,v <part-2 selector>`; freeze `p426_freeze <part-2 wave1 freeze> --part1-frozen <frozen.s4.json> …`,
  `rehearsal` / `v8` / `amend` with the selector.
- Consumers: `p426_verify --lever kv all --pair n16,v <selector>`, `p426_signals all --lever kv <selector>`, `p426_panel --lever kv
  kv-export … <selector>`; without a selector everything behaves exactly as today; `--stage 4` stays part 1.

## Acceptance criteria

1. Stage 3 and part 1 unchanged: golden tests regenerate the committed stage-3 `B8.json`, `B8-A8.json`, `SIGNALS*.{json,md}` and
   part 1's `st4/B8.json`, `st4/SIGNALS.{json,md}` byte-identically; committed panel artifacts revalidate unchanged; existing suites
   pass or fail only as on the baseline.
2. A part-2 Wave 1 + tg1 plan built end to end on fixtures yields the closed artifact list of constraint 1; none equals or resolves
   into a stage-3 or part-1 path (asserted over the full set, both directions).
3. Identity binding: every cross-identity substitution at every producer / consumer boundary refuses; every pair other than
   (n16, v) under part 2 refuses at every entry point; part 1 still refuses (n16, v); stage 3 still refuses V; tg2 with V refuses.
4. The part-2 freeze refuses a part-1 record that does not verify, any arm commit / worktree / registry hash / pin differing from
   it, a failing part-1 freeze check on the live worktrees, and a tg1 v8 naming other commits than the part-2 Wave 1 record.
5. Block order: block 1 N16 → V, block 2 V → N16 on every Wave 1 axis; tg1 sessions as stage 3's with N16 the reference.
6. B8 / signals / panel on a fixture part-2 record give a "V − N16" readout with the stage-3 rule, the A7 session set, the N16
   within-arm noise diagnostic under the role key, and part 1's per-axis V − X verdict named read-only beside it (a missing or
   changed part-1 SIGNALS is a reason, never a pass).

## Non-goals

- A8 (tg2) for V (separate call, S32-P6), M1 for V, any change to the arm builder / F45, the verdict rule or α, the chains' runtime.

## Open questions

None.
