# S34-P2 — W1: the A/A null panel (four-eyes light; PLAN M86 (1))

v1.0 (designer, 2026-12-07). Descriptive only: it calibrates the V − X panel reading (S33-P23 / P25); it never changes C412, a
pick, a certification or any pre-registered readout.

## Goal

The V − X panel's agentic members lean to X (length-adjusted V share A7 0.468 / 0.446 / 0.381, A8 0.551 / 0.442; none
significant). Whether that lean is larger than the panel's own spread is unknown: the panel has never judged two outputs of the
same arm. W1 judges same-arm pairs with the stage-4 judges and protocol and reports the member-level spread under the null.

## Members (pre-registered before any A/A verdict)

Primary: cross-seed, same arm, stage 4 part 1 legs (the runs the V − X panel judged). Sessions run the same items on different
seed bases (1001 / 2002 / 3003), so the two outputs diverge from the first token, like V vs X (median first divergence ≈ 110
tokens). The expected share is exactly 0.5.

| member | corpus | ref leg | test leg |
|---|---|---|---|
| `AA-A8-x` | tg2 | `wave2.tg2.st4/tg2-m76-st4-x-s1.a1` | `wave2.tg2.st4/tg2-m76-st4-x-s2.a1` |
| `AA-A8-v` | tg2 | `wave2.tg2.st4/tg2-m76-st4-v-s1.a1` | `wave2.tg2.st4/tg2-m76-st4-v-s2.a1` |
| `AA-A7-x` | tg1 | `wave2.st4/tg1-m76-st4-x-s1.a1` | `wave2.st4/tg1-m76-st4-x-s2.a1` |
| `AA-A7-v` | tg1 | `wave2.st4/tg1-m76-st4-v-s1.a1` | `wave2.st4/tg1-m76-st4-v-s2.a1` |

Secondary: same seed, the arm re-run (PLAN M86's pairs). The outputs diverge only after a tool printed a different byte
(S33-P16 / P21), so they are closer than V vs X and understate the null spread; reported, never used by the rule below.

| member | corpus | ref leg | test leg |
|---|---|---|---|
| `AA-A8-x-rerun` | tg2 | `wave2.tg2/tg2-m76-x-s1.a1` (stage 3) | `wave2.tg2.st4/tg2-m76-st4-x-s1.a1` |
| `AA-A7-v-rerun` | tg1 | `wave2.st4/tg1-m76-st4-v-s1.a1` (part 1) | `wave2.st4p2/tg1-m76-st4p2-v-s1.a1` (part 2) |

"test" is the later session or run. The slot shown to a judge is randomized per item as `kv_make_pairs` does (seed 426).

## Settled constraints

- Same protocol as the V − X agentic members: eligibility (both pass, non-identical final tree judged; identical counted 0.5,
  never judged; not-both-pass excluded and listed), the packet content and leak checks, the rubric and `README_JUDGE.md`, both
  orders, batches of 10, `length_adjusted(…, n_boot=10000, seed=426)`.
- Judges: exactly the V − X panel's pre-registered pair, `claude-opus-5-5` (blind-judge agent) and `cursor:gpt-5.6-sol-high`
  (frozen cursor runner); each verdict records model id, client version and prompt sha.
- Members freeze (`FROZEN.json` binding every packet and every source row / evidence file sha) before any judge runs; a member
  whose sources do not verify refuses, nothing written.
- Outputs under `benchmark/results/m76/panel.aa/<member>/` and the readout `benchmark/results/m76/aa/AA.{json,md}`; the
  existing panel namespaces, records and CLIs are unchanged (the committed `panel.st4` members revalidate byte-identical).
- Reads committed rows and the local `evidence` ref only; no GPU, no server, no network beyond the two judge clients.

## Readout (generated, never hand-copied)

Per member: n judged / identical / excluded, the length-adjusted test share with its interval, the share per judge and the
per-verdict agreement of the two judges. A table puts the four primary members beside the five V − X agentic members.

Rule (primary members only; d = |share − 0.5|; V − X agentic median d = 0.054):

- A/A median d ≥ 0.054: **"the V − X agentic lean is within the panel's same-arm spread"**.
- A/A median d < 0.027: **"the V − X agentic lean exceeds the panel's same-arm spread"** (still directional; it raises W4's
  priority, it changes no pick).
- otherwise: **"inconclusive at four members"**.

Also reported, unscored: the count of A/A members below 0.5, and slot-A preference per judge (a position bias check).

## Acceptance criteria

1. Exporting a primary member from the committed rows freezes it; every packet's two responses come from the named ref / test
   legs of the same item; a packet whose two sides come from different items, arms other than named, or a leg not in the table
   refuses.
2. Identical final trees count 0.5 and produce no packet; a not-both-pass item is excluded and listed.
3. A tampered source row or evidence file (one byte) refuses the freeze and the readout.
4. The readout reproduces a hand-computed share on a fixture member, and places each case of the rule (≥ 0.054, < 0.027, between)
   on the right label.
5. The committed `panel.st4` members' validation and the existing panel tests pass or fail only as on the baseline.

## Cost

Six members × ≈ 150–290 packets × two judges: ≈ ½ day of judge time, no GPU. Runs beside a GPU leg are allowed (no heavy harness
CLI: the export runs between legs).
