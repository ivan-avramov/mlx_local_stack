# S31-P13 — M76 stage 4 part 1: V vs X on A1 / A5 / A7 (four-eyes strict)

v1.1 (designer, C400) — design review r1 (Sol P1–P10, GLM F1–F10, S1, S2) adopted, not re-reviewed; GLM F11 declined (no reuse). v1.2 (change review, the test-writer): the interfaces the candidate needs are recorded (`--arm-root n16=<base>`, worktrees `m76-st4-<arm>`, the tg1 rehearsal scratch `m76/p426/rehearsal/st4/` inside the chain's rehearsal root); "default 3" is behavioural (an internal absent / `None` sentinel is allowed); B8 re-checks X = the shipped entry. Authority: C396 (2) (stage 4 runs on build s4, X reruns beside V, trend calls at each axis boundary), C400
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

- `benchmark/bench/p426_plan.py`, `p426_wave1.py`, `p426_wave2.py` (tg1 only), `p426_leg.py`, `p426_freeze.py` (the tg1 v8 / rehearsal
  path and the stage-4 freeze checks), `p426_verify.py` (Wave 1 + A7), `p426_signals.py`, `p426_panel.py`, `p426_harvest.py` where it
  derives paths, the receipt / dossier bindings, and whatever they import for names / namespaces.
- New tests in `benchmark/bench/tests/s31d_frozen/`.

## Settled constraints (designer)

1. **Arm model unchanged (stage 3's): X reruns beside V (C396; build-s3 legs are not reused, §7's sentinel / reuse is superseded).**
   Stage 4 arms are sibling commits on an N16 base commit: the base is `main` with only this entry's `kv_bits` set to `0` and
   `tq4_attention` removed (comments untouched); X and V are the F45 one-edit arms on it. The stage-4 freeze records the shipped
   `main` commit and a canonical hash of the shipped entry (parsed YAML, comments excluded) and refuses unless X's entry hashes equal
   (every key, KV keys included — the shipped entry IS X) and N16 is the base commit itself; V differs from X only by
   `tq4_attention: m72_v1`.
2. **Stage is an identity separate from build.** `--stage {3,4}` (default 3; the KV lever only; `--lever mtp` has none) beside the
   existing `--build`; stage 4 runs on build `s4`, unchanged (its pins equal `main`'s gitlinks, checked at freeze); `EXPECTED_BUILDS`
   and every existing build entry are untouched. New stage-4 records carry `stage: 4`; a record without `stage` is stage 3.
3. **Distinct by construction, closed list.** Every artifact a stage-4 run produces or reads differs from stage 3's: leg / tune names
   (e.g. `m76-st4-<arm>-b1`), attempt names (`tg1-m76-st4-<arm>-<session>.a<n>`), rows under `benchmark/results/<entry>/`, Wave 1
   dossiers, the published namespaces (`benchmark/results/m76/wave1.st4/`, `…/wave2.st4/`), their `run/` records (frozen, v8,
   rehearsal, amendment, sequence, re-checks, host env, latency), pair dossiers, receipts, evidence-stage dirs, scratch
   (`$STACK_WORKDIR/m76/p426/st4/…`), the readout (`benchmark/results/m76/st4/B8.json`, `SIGNALS.{md,json}`), and panel members
   (`benchmark/results/m76/panel.st4/`). One definition of the stage-to-name / namespace mapping, used by every producer and consumer.
4. **Stage 3 untouched.** Stage 3 (no `--stage` or `--stage 3`) behaves byte-for-byte as today.
5. **Pairs and axes.** Stage 4 allows exactly the pair (x, v) (reference X, treatment V) at every producer and consumer; any other
   pair under stage 4 refuses; stage 3 keeps refusing any pair naming V. Axes A1, A2, A3, A4, A5 (Wave 1) and A7 (tg1) with stage 3's
   items, seeds, blocks (block 1 X → V, block 2 V → X), tiers, looks and A7 session set — all derived from the same B7 plan and code
   stage 3 used, never restated. M1 is dropped for stage 4 by a stage-keyed ruling ("stage 1's matrix certifies memory", as C352),
   reported B8 `not_run`. A8 (tg2) keeps its existing unconditional refusal of V (no change; a test that it persists under stage 4).
6. **Records.** The stage-4 Wave 1 frozen record holds three arms (`n16`, `x`, `v`), each validated at freeze (N16 = the base); the
   stage-4 tg1 v8 record is pair-shaped (x, v) and must name the same x / v commits as the Wave 1 record (a mismatch refuses). Part 2
   (V − N16) is not in this build.
7. **Readout.** B8 / signals / panel compute V − X with the stage-3 rule (B7 `axis_verdict`, same α / looks), labelled "V − X"; the
   reference arm's within-arm noise diagnostic is present for X under a role key (no N16-labelled field for X). C173 applies (V is
   lossy): the loss bound against 10 pp is reported as stage 3 did.
8. **Stage binding.** Every consumer binds the expected stage: a stage-3 record (B8, frozen, v8, rows, attempts) passed to a stage-4
   consumer, or the reverse, refuses; any output path that resolves into the other stage's namespace refuses (never overwrites).
9. All existing guards apply unchanged (pair gate, receipts, fingerprints, harvest, PII, the env-stripped launchers).
10. **Readout re-check.** The stage-4 B8 re-checks, from the arm commits it reads, that X's entry hashes to the shipped-entry hash
    the frozen record holds (and V = X + `m72_v1`); a mismatch is a reason (never a pass).

## Assumptions

- Stage 3's rules and B7's α per axis transfer to V − X unchanged (pre-registered in the M76 spec §7 / §8).

## Supported conditions and data

- The committed stage-3 records and readouts (must keep verifying / regenerating identically); stage-4 records as the stage-4
  producers write them.

## Interfaces

- Sequencers: `python -m bench.p426_wave1 … --lever kv --pair x,v --stage 4 --arm-root n16=<base worktree>` (worktrees
  `$STACK_WORKDIR/worktrees/m76-st4-<arm>`) and `python -m bench.p426_wave2 … --lever kv --corpus
  tg1 --pair x,v --stage 4` run; the same without `--stage 4` (stage 3) refuse a pair naming V as today; `--corpus tg2` with V refuses.
- Consumers: `p426_verify … --lever kv all --pair x,v --stage 4`, `p426_signals all --lever kv --stage 4 …`, `p426_panel --lever kv
  kv-export … --stage 4` read and write only stage-4 paths; without `--stage` they behave exactly as today.

## Acceptance criteria

1. Stage 3 unchanged: golden tests regenerate the committed stage-3 `B8.json`, `B8-A8.json`, `SIGNALS*.{json,md}` byte-identically;
   the committed panel artifacts revalidate unchanged and a fresh-directory export of a stage-3 member matches a golden (no judge is
   rerun); existing suites pass or fail only as on the baseline; the tests that pin the S23-P49 refusal keep passing for stage 3 and
   are complemented for stage 4.
2. A stage-4 (x, v) Wave 1 + tg1 plan built end to end on fixtures yields the closed artifact list of constraint 3; none equals or
   resolves into a stage-3 path (asserted over the full set).
3. Stage binding (constraint 8): every cross-stage substitution at every producer / consumer boundary refuses; every pair other than
   (x, v) under stage 4 refuses at every entry point; stage 3 still refuses V; tg2 with V refuses under stage 4.
4. The stage-4 freeze refuses an X arm whose entry differs from the shipped entry, a V that differs from X beyond `tq4_attention`, an
   N16 that is not the base, and a tg1 v8 naming other commits than the Wave 1 record.
5. M1 under stage 4: no M1 leg, row, receipt or dossier is planned or produced; B8 / SIGNALS report `not_run` with the ruling.
6. B8 / signals / panel on a fixture stage-4 (x, v) record give a "V − X" readout with the stage-3 rule, the A7 session set and the
   reference within-arm noise diagnostic under a role key.

## Non-goals

- Part 2 (V − N16), A8 for V, M1 for V, any change to the arm builder / F45 campaign, the verdict rule or α, the chains' runtime.

## Open questions

None.
