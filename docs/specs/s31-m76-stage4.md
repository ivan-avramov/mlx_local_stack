# S31-P13 — M76 stage 4 part 1: V vs X on A1 / A5 / A7 (four-eyes strict)

v1.0 (designer, C400). Authority: C396 (2) (stage 4 runs on build s4, X reruns beside V, trend calls at each axis boundary), C400
(build the run machinery), `docs/specs/m76-tq4-certification.md` §7 stage 4 / §8.

## Goal

M76 stage 4 measures whether `tq4_attention: m72_v1` (V: same memory as the shipped X, decode 1.36–1.41× native16 at 196K–256K vs
X's 0.97×, but not exact, C319) can replace the shipped `m72_exact` (X) for `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`. The
campaign's KV-lever machinery today runs only the pair (N16, X): the Wave 1 and Wave 2 (tg1) sequencers refuse any pair naming V
(S23-P49), the consumers read one stage per namespace, and every stage-3 name (legs, attempts, rows, run records, B8, SIGNALS, panel
members) would collide with a stage-4 run. Solving it means: the pair (X, V) runs on A1 / A5 / A7 exactly as stage 3 ran (N16, X) —
same arm model, rules, items, seeds, blocks, guards — under its own names and namespaces, and B8 / signals / panel produce a V − X
readout beside, never over, stage 3's records.

## Scope

- `benchmark/bench/p426_plan.py`, `p426_wave1.py`, `p426_wave2.py` (tg1 only), `p426_verify.py` (Wave 1 + A7 paths), `p426_signals.py`,
  `p426_panel.py`, `p426_harvest.py` where it derives paths, and whatever they import for names / namespaces.
- New tests in `benchmark/bench/tests/s31d_frozen/`.

## Settled constraints (designer)

1. **Arm model unchanged (stage 3's).** Stage 4 arms are sibling commits on an N16 base commit, as stage 3: the base is `main` with
   only this entry's KV keys restored to native16 (`kv_bits: 0`, no `tq4_attention`; the operator-facing comment block untouched);
   X and V are the F45 campaign's one-edit arms on that base. The designer creates the base and arm commits by the existing
   procedure and records, before any leg, that X's entry equals the shipped `main` entry in every non-comment key. No base-arm
   parameter, no new campaign.
2. **A stage is a first-class identity.** A KV run has a stage (`3` = every existing record, the default; `4` = new). Everything a
   stage-4 run writes or reads is distinct from stage 3 by construction: leg / tune names (e.g. `m76-st4-x-b1`; stage 3's names
   unchanged), attempt names (`tg1-m76-st4-<arm>-<session>.a<n>`), the published namespaces (`benchmark/results/m76/wave1.st4/`,
   `…/wave2.st4/`), scratch (`$STACK_WORKDIR/m76/p426/st4/…`), the frozen record, rows under `benchmark/results/<entry>/`, and the
   readout files (`benchmark/results/m76/st4/B8.json`, `SIGNALS.{md,json}`, panel members under `benchmark/results/m76/panel.st4/`).
   Mechanism free; one definition of the stage-to-name / namespace mapping, used by every producer and consumer.
3. **Stage 3 is untouched.** With the stage defaulted (or `3`), every producer and consumer behaves byte-for-byte as today; the
   committed stage-3 B8 / B8-A8 / SIGNALS / panel regenerate identically; no stage-4 code path can write into a stage-3 namespace
   (it refuses, never overwrites).
4. **Stage 4 pairs and axes:** the pair is (x, v) (reference X, treatment V); axes A1, A2, A3, A4, A5 (Wave 1) and A7 (tg1: pilot,
   s1, s2, reload), the same items, seeds, blocks (block 1 X → V, block 2 V → X), tiers and looks as stage 3; build `s4` (its pins =
   `main`'s). M1 is dropped for stage 4 (as for stage 3, C352: stage 1's matrix certifies memory), recorded as a ruling, B8 `not_run`.
   A8 (tg2) stays refused for any pair naming V (out of scope, C396).
5. **The frozen record holds three arms** (`n16`, `x`, `v`) so that a later V − N16 part (part 2: N16 legs only, on the axes where
   V − X passes) can bind to the same record; part 2 is NOT in this build. B8 / signals / panel accept the pair (x, v) on it.
6. **Readout:** B8 / signals / panel for stage 4 compute V − X with the same rule (B7 `axis_verdict`, the same α / looks per axis as
   stage 3), labelled "V − X"; descriptive columns whose meaning is N16-specific (e.g. the N16 within-arm noise floor) are relabelled
   by role (the reference arm's within-arm noise), never shown under an N16 label for X. C173 applies to V (lossy): the readout
   reports the loss bound against 10 pp as stage 3 did.
7. All existing guards apply unchanged (pair gate, receipts, fingerprints, harvest, PII, the env-stripped launchers).

## Assumptions

- Stage 3's rules and B7's α per axis transfer to V − X unchanged (pre-registered in the M76 spec §7 / §8).

## Supported conditions and data

- The committed stage-3 records and readouts (must keep verifying / regenerating identically); stage-4 records as the stage-4
  producers write them.

## Interfaces

- Sequencers: `python -m bench.p426_wave1 … --lever kv --pair x,v --stage 4` and `python -m bench.p426_wave2 … --lever kv --corpus
  tg1 --pair x,v --stage 4` run; the same without `--stage 4` (stage 3) refuse a pair naming V as today; `--corpus tg2` with V refuses.
- Consumers: `p426_verify … --lever kv all --pair x,v --stage 4`, `p426_signals all --lever kv --stage 4 …`, `p426_panel --lever kv
  kv-export … --stage 4` read and write only stage-4 paths; without `--stage` they behave exactly as today.

## Acceptance criteria

1. With no stage given, every producer and consumer behaves as today: the committed stage-3 B8 / B8-A8 / SIGNALS / panel regenerate
   byte-identically; the existing suites pass or fail only as on the baseline (tests that pin the S23-P49 refusal keep passing for
   stage 3 and are complemented, not deleted, for stage 4).
2. A stage-4 (x, v) Wave 1 and tg1 run can be planned end to end on fixtures: legs, attempts, rows, run records, frozen record,
   B8 / SIGNALS / panel paths are all stage-4 paths; none equals a stage-3 path (asserted over the full name set).
3. Any attempt by a stage-4 producer to write into a stage-3 path, or by a stage-3 producer into a stage-4 path, refuses.
4. B8 / signals / panel on a fixture stage-4 (x, v) record produce a "V − X" readout with the stage-3 rule; N16-specific descriptive
   fields are role-labelled.
5. tg2 with V refuses at every entry point (stage 3 and 4).

## Non-goals

- Part 2 (V − N16), A8 for V, M1 for V, any change to the arm builder / F45 campaign, the verdict rule or α, the chains' runtime.

## Open questions

None.
