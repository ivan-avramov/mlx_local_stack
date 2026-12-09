# S34-P2 — W1: the A/A null panel (four-eyes light; PLAN M86 (1))

v1.3 (designer, 2026-12-08; v1.3: change review r1 (Sol, GLM) adopted for fix round 1, not re-reviewed; v1.2: test-round clarifications — items keyed in both legs, diff-text tokens, committed-record binding; v1.1 adopted the research step-back S34-P5: six cross-seed members, per-axis reading, overlap diagnostics). Descriptive only: it calibrates the V − X panel reading (S33-P23 / P25); it never changes C412, a
pick, a certification or any pre-registered readout.

## Goal

The V − X panel's agentic members lean to X (length-adjusted V share A7 0.468 / 0.446 / 0.381, A8 0.551 / 0.442; none
significant). Whether that lean is larger than the panel's own spread is unknown: the panel has never judged two outputs of the
same arm. W1 judges same-arm pairs with the stage-4 judges and protocol and reports the member-level spread under the null.

## Members (pre-registered before any A/A verdict)

Cross-seed, same arm, stage 4 part 1 legs (the runs the V − X panel judged). Sessions run the same items on different seed bases
(1001 / 2002 / 3003), so the two outputs diverge from the first token, like V vs X (median first divergence ≈ 110 tokens). The
expected share is exactly 0.5. A member covers the items B8 (A7) / B8-A8 (A8) keys in both legs; an item keyed in one leg only
is excluded and listed. "test" (pseudo-treatment) is the later session for the whole member, never randomized per item;
the slot shown to a judge is randomized per item as `kv_make_pairs` does (seed 426).

| member | axis | ref leg | test leg |
|---|---|---|---|
| `AA-A7-x-s1s2` | A7 (tg1) | `wave2.st4/tg1-m76-st4-x-s1.a1` | `wave2.st4/tg1-m76-st4-x-s2.a1` |
| `AA-A7-x-s2s3` | A7 (tg1) | `wave2.st4/tg1-m76-st4-x-s2.a1` | `wave2.st4/tg1-m76-st4-x-s3.a1` |
| `AA-A7-v-s1s2` | A7 (tg1) | `wave2.st4/tg1-m76-st4-v-s1.a1` | `wave2.st4/tg1-m76-st4-v-s2.a1` |
| `AA-A7-v-s2s3` | A7 (tg1) | `wave2.st4/tg1-m76-st4-v-s2.a1` | `wave2.st4/tg1-m76-st4-v-s3.a1` |
| `AA-A8-x-s1s2` | A8 (tg2) | `wave2.tg2.st4/tg2-m76-st4-x-s1.a1` | `wave2.tg2.st4/tg2-m76-st4-x-s2.a1` |
| `AA-A8-v-s1s2` | A8 (tg2) | `wave2.tg2.st4/tg2-m76-st4-v-s1.a1` | `wave2.tg2.st4/tg2-m76-st4-v-s2.a1` |

Not members: same-seed re-run pairs (PLAN M86's X vs X′, V vs V′). They diverge only after a tool printed a different byte
(83 / 129 tg1 items byte-identical; C409, S33-P16 / P21) — a determinism question already answered, not a null for V vs X.
The text axes (A1–A5) stay uncalibrated: no same-arm repeats with distinct outputs exist.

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
- The pair is two RUNS of one arm: every record names the ref and test legs (run identities), never the arm key twice; a
  scorer that keys treatment by arm is not reused unchanged.
- Reads committed rows and the local `evidence` ref only: `--results-root` is `<repo>/benchmark/results/m76` of the given `--repo`,
  and sources are the attempts the committed B8 / B8-A8 records accepted (a fixture is a git repository holding such records); no GPU, no server, no network beyond the two judge clients.

## v1.3 (change review r1)

- Ratified (beyond v1.2's letter, kept): `--out` is `<results-root>/panel.aa`; the readout needs all six members complete and
  bound to the `--vx-signals` record's B8 hashes; the judges are read from the committed V − X freezes.
- The readout takes the V − X shares of exactly the five pre-registered members (A7-s1 / s2 / s3, A8-s1 / s2) from a SIGNALS
  whose bytes equal the committed `st4/SIGNALS.json`; outputs only to `benchmark/results/m76/aa/AA.{json,md}` (staged, both or none).
- The pre-registered judge identities are re-checked at export, `cursor`, `seal` and readout (a FROZEN edit refuses).
- Blinding: judge-facing paths carry no member, arm, session or run identity (an opaque id); the leak scan covers the member's leg
  names, run ids and aliases (`x-s2` …).
- Before freezing, each packet's ordered response bodies and lengths are checked against its verified sides; identical pairs' final
  -tree manifests are verified and bound too; each member freezes only its own dependencies.
- A member with zero judged packets freezes; its inclusive mean is 0.5, its length-adjusted share unavailable, and the axis reads
  "cannot be computed under the rule".
- A8: repo inputs resolve against `--repo`; the divergence text is the judge-visible response body (binary entries as shown).
- `length_adjusted` data mirror the V − X filter (both lengths > 0). The rule compares exactly (no tolerance band).

## Interfaces

A new module `benchmark/bench/m76_aa_panel.py` (it may import `p426_panel` and reuse its packet, leak, judge and scoring code; it
changes no existing module's behaviour):

- `python -m bench.m76_aa_panel export --member <id> [--member …] --results-root <m76> --rows-root <results> --repo <repo>
  --evidence-ref <ref> --polyglot-root <dir> --universe <file> --judges <file> --out <panel.aa>`: freezes each named member
  under `<out>/<member>/` (packets in batches, `manifest.jsonl`, `README_JUDGE.md`, `FROZEN.json`, `divergence.json`). Unknown
  member, an existing member directory, an unverifiable source → rc 2, `REFUSED: <reason>` on stderr, nothing written.
- `python -m bench.m76_aa_panel cursor --out <member dir> --judge <label>` and `… seal --out <member dir> --judge <label>
  --client-version <v>`: as `p426_panel kv-cursor` / `kv-seal`, on an A/A member (verify `FROZEN.json` first; refuse otherwise).
- (S35-P1) The Claude judge's sequence is `… stage --out <member dir> --judge <label>` (prints an opaque workspace under
  `$STACK_WORKDIR/judge-ws/`; the blind-judge agent writes its verdicts beside those copies) → `… seal …`; `seal` admits only
  verdicts written there (a bare verdict in the member directory refuses) and keeps the workspace until it succeeds.
- `python -m bench.m76_aa_panel readout --panel <panel.aa> --vx-signals <m76/st4/SIGNALS.json> --out-json <AA.json> --out-md
  <AA.md>`: the readout below; refuses a member that is not complete (every packet × judge sealed) or does not verify.
- Library: `aa_members()` → the table above; `aa_rule(axis, vx_shares, aa_shares)` → (lean, drift, excess, label).

## Readout (generated, never hand-copied)

Before any judge runs (part of the export): per member, n eligible / judged / identical / excluded, and the divergence of the
judged pairs' final trees — token edit distance (normalized; tokens = word runs and single symbols of the judged diff text, what
the judges see), |log diff-length ratio| (the packet length definition), total diff
size, tool-count difference — beside the same features of the V − X pairs on the same items and sessions (by axis and
language). Descriptive; no trimming to common support.

After judging, per member: the length-adjusted test share (`length_adjusted`, the V − X members' statistic: judged verdicts
only) with its interval, the inclusive mean (identical pairs at 0.5), the share per judge, the per-verdict agreement of the two
judges, same-slot picks per judge (position bias), and the fitted length slope.

Rule, per axis (A7, A8), on length-adjusted shares; V − X lean = 0.5 − mean V − X share over the axis's members (A7 s1 / s2 /
s3: 0.432 → 6.8 pp; A8 s1 / s2: 0.497 → 0.3 pp); A/A drift = mean |share − 0.5| over the axis's A/A members; excess = lean − drift:

- excess > 0: **"the V − X lean on <axis> exceeds the same-arm drift"** (descriptive; raises W4's priority, changes no pick).
- excess ≤ 0: **"the V − X lean on <axis> is within the same-arm drift"**.

Never a p-value, never an equivalence claim; the members share items, seed blocks and judges (no independence).

## Acceptance criteria

1. Exporting a primary member from the committed rows freezes it; every packet's two responses come from the named ref / test
   legs of the same item; a packet whose two sides come from different items, arms other than named, or a leg not in the table
   refuses.
2. Identical final trees count 0.5 and produce no packet; a not-both-pass item is excluded and listed.
3. A tampered source row or evidence file (one byte) refuses the freeze and the readout.
4. The readout reproduces a hand-computed share on a fixture member, and places each case of the rule (excess > 0, = 0, < 0) on
   the right label per axis; the divergence diagnostics reproduce hand-computed values on a fixture pair.
5. The committed `panel.st4` members' validation and the existing panel tests pass or fail only as on the baseline.

## Cost

Six members × ≈ 150–290 packets × two judges (≈ 900–1 750 packets): ≈ ½ day of judge time, no GPU. Runs beside a GPU leg are allowed (no heavy harness
CLI: the export runs between legs).
