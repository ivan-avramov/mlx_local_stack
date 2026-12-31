# S35-P19 — replicate stage 4 part 2 (tg1) and the A8 block (tg2) on a clean box

**SUPERSEDED 2026-12-10 (S36-P39): not built.** A regrade bound closes S35-P19 — the blocks' only wall-clock DNFs are stalls (tg1 1 + 1, A8 0 + 3), and flipping every reference-arm stall to a pass leaves both labels unchanged. v0.2's verify round (2 of 3) found blockers in running the harness from a separate root (Wave 1 records live in the workdir, the gate refuses a clone); kept as the record of the attempt.

Version 0.2 (2026-12-10, designer, S36; four-eyes light; v0.1 → cold review round 1 of 3, ledger
`$STACK_WORKDIR/reviews/s36/p19-r1/ledger.md`). v0.2 replaces v0.1's new-identity design: every reviewer showed that the
harness binds identity by record fields, Wave 1 records, constraint-14 baselines and suite receipts that a new identity row
does not carry (Sol P1–P5, GLM F1–F3, Sonnet F1–F4). Authority: S35-P19 (designer, operator "handle as you see fit"), C412
(reopens only on this spec's rule), C370, C384 (host updates never refuse), C424.

## Goal

Two blocks ran while `fseventsd` drove 5–20 GB of swap and memory pressure `warn`. Swap cannot change what the GPU computes,
but it can move wall-clock outcomes (deadline, exec-timeout, turn time) that agentic chains score, and speed. Re-run both
blocks with the same harness, arms, plan and seeds, on a box that is clean at every launch, and read whether each block's
readout keeps its label. This tests reproducibility under clean conditions: a confirmation says the original's conclusion
does not depend on that box state; it does not attribute any difference to swap alone (OS / toolchain drift and run noise
also differ, recorded).

## What ran (from `sequence.json` and each leg's `watch.jsonl`)

| block | identity / namespace | planned legs | recorded attempts | box swap during the legs | pressure |
|---|---|---|---|---|---|
| stage 4 part 2 tg1 (N16 vs V) | ST4P2, `wave2.st4p2` | 10 (+2 make-up only if needed) | 11 (`n16-pilot.a2` rerun) | 5.2–17.0 GB, 2026-12-05 04:06 → 12-06 00:13 | `warn` on every leg |
| A8 tg2 (X vs V) | ST4, `wave2.tg2.st4` | 8 | 9 (`v-reload.a2` rerun) | 17.0–20.3 GB, 2026-12-06 00:13 → 12-07 ≈ 05:30 | `warn` on every leg |

Not replicated: **Wave 1 of part 2** (A1–A5 single-request axes, 2026-12-02 23:30 → 12-04, box swap unrecorded). Paging changes
timing, never the computed tokens; a Wave 1 outcome can move only through a wall-clock limit, and Wave 1's only one is the
21 600 s client timeout, which aborts as an error — every leg logged `errors=0`. Nonconvergence is a token-budget event, not a
time event. Its speed and latency numbers are labelled "box state unrecorded" wherever cited (Sol P12 / Sonnet F11 declined
for accuracy, with this reason).

## Design: the same identity in a separate root (no harness change)

1. **A replicate root** `R = $STACK_WORKDIR/m76/replicate-r1/`, used as `STACK_WORKDIR` for every replicate process (the harness
   resolves it from the environment first, `bench/paths.py`). Inside R: a clone of the stack at the **launch commit** of each
   block (the `main` sha its sequencer ran from, read from the block's sealed `v8_base.json` / `amendment.json` provenance),
   its results tree as of that commit (the block's own rows not yet present), its `.venv-bench` rebuilt from that commit's
   lock (`scripts/bootstrap_machine.sh`'s venv step, inside R), and the arm worktrees `R/worktrees/m76-st4-<arm>` at the
   **original arm commits** (same shas: `v_commit 9615461e4`, `x_commit c2dc516c0`, part 2's N16 arm). Same identity, same
   v8 / freeze / Wave 1 bindings, same suite-receipt binding (receipts regenerated in R for those exact commits: one serial
   gate per arm commit that lacks one, on the CPU before the legs), same seeds, same plan — the harness's own proofs apply
   unchanged, because nothing differs but the root and the box. Nothing in `$STACK_WORKDIR/m76/p426/` or
   `benchmark/results/m76/` of the live repository is read or written by a replicate process (checked: every replicate process
   runs with `STACK_WORKDIR=R` and cwd inside R; the guard below refuses otherwise).
2. **Procedure** = the original block's procedure (part 2 spec; A8's constraint 10), from its launch step: positives,
   rehearsal, v8, the legs in the recorded order, the readouts (`p426_verify`, `p426_signals`, A8's panel) — all inside R.
   Attempt policy as the harness defines it (a rerun only for a recorded harness fault, its reason recorded); the selected
   attempt is the harness's rule, fixed before the first leg.
3. **Clean-box guard: a wrapper outside the harness** (`R/guard_run.sh` + a small Python check, committed under
   `benchmark/spikes/p19_replicate_guard.py`): the sequencer is driven one leg at a time (`--through <leg>`), and before
   positives, before each leg and before each readout's GPU step the check reads, fresh: memory pressure
   (`kern.memorystatus_vm_pressure_level`), swap-outs over a 60 s idle window (`vm_stat` delta), swap used
   (`vm.swapusage`), `fseventsd` resident (`ps`, readable without root — checked 2026-12-10: 14 MB). **Refuse** when pressure is
   not normal, or swap-outs in the window > 0, or `fseventsd` > 1 GB, or swap used > 4 GB (a gross residue; 1–4 GB is recorded
   as a warning: residual swap without paging does not contend, Sol P8 / Sonnet F8). An unreadable value refuses (never read
   as zero). Each reading and decision is appended to `R/box-guard.jsonl`. Host / toolchain drift never refuses (C384): the
   wrapper records the host fingerprint at each launch beside the original's.
4. **In-leg state is recorded, not enforced:** the monitor's `watch.jsonl` already samples swap and pressure each tick. The
   comparison derives, per leg, max swap growth and the share of ticks at pressure ≠ normal; a leg with swap growth > 1 GB or
   > 10 % ticks not normal is **box-affected** (pre-registered). The monitor's alert rules are not changed (its alerts feed the
   speed verdict; GLM F5 / Sonnet F9).
5. **Harvest:** replicate rows, receipts and readouts go to `main` under `benchmark/results/m76-replicate-r1/` (outside `m76/`,
   so no live reader classifies them), raw logs to `evidence`, both scrubbed as every harvest (post-harvest scan, S33-P17). The
   originals are never touched; replicate and original are never pooled.

## Pre-registered comparison rule (refines S35-P19's sign + label, before any replicate data)

Compared quantities, by exact field (unrounded):

| block | file (original → replicate) | fields |
|---|---|---|
| tg1 part 2 (V − N16) | `m76/st4p2/SIGNALS.json` → R's same path | `axes.A7.label` class (the word before " (" : PASS / LOSS / UNDECIDED), `axes.A7.delta` |
| A8 (V − X) | `m76/st4/SIGNALS.json` `axes.A8` → R's same path | `axes.A8.verdict` (PASS / LOSS / UNDECIDED), `axes.A8.delta` |

- **Confirms** when the label class is identical AND the delta keeps its sign class; when the original delta is exactly 0 (A7's
  is 0.0), the sign is not compared and the label decides.
- **Not a confirmation** (→ the operator, both readouts side by side): a different label class, a sign flip, a missing /
  incomplete / pending replicate field, or any box-affected leg in the block (its comparison is "not shown clean").
- Reported beside, never deciding: loss bounds, per-session deltas, the tax (deadline / exec-timeout / turn-cap counts per arm,
  original vs replicate — the direct readout of what swap could move), speed. **Panel (A8 only; part 2's panel was never run):**
  the same two judge models re-judge the original and the replicate outputs in one session (judge drift held fixed); reported
  as descriptive, label "same-session re-judge".

## Acceptance (four-eyes light: the guard wrapper only; the harness is unchanged)

- AC1 (failing test first): the check refuses at pressure warn, at one swap-out in the window, at `fseventsd` 1.1 GB, at swap
  4.1 GB, and on an unreadable reading; passes at normal / 0 / 14 MB / 1.1 GB (warning recorded).
- AC2: the wrapper refuses to start when `STACK_WORKDIR` is not R or cwd is outside R; a replicate process listing shows no
  open file under the live `$STACK_WORKDIR/m76/p426/` (checked once per leg with `lsof -p`).
- AC3: R's arm worktrees' HEADs equal the original arm shas; the clone's HEAD equals the recorded launch commit.
- AC4: a rehearsal of the block's first step in R (the harness's own rehearsal) passes before the first measured leg; a host
  drift refusal there is a guard bug (C384) fixed on its own, never worked around.
- AC5: the comparison is generated by a script from the two files (no hand-copied numbers); fixtures cover confirm, label
  change, sign flip, zero-original, missing field, box-affected.

## Cost and order

CPU: the clone, venv, receipts (one ≈ 3 h serial gate per arm commit lacking a receipt in R — up to 3), the wrapper (≈ 2 h).
GPU ≈ 2 days (originals: tg1 ≈ 20 h, A8 ≈ 29 h, plus positives, rehearsal, idle gaps). After the pushes; panels only beside
legs. A reboot first if the guard refuses (today: swap 1.0 GB, pressure normal, `fseventsd` 14 MB → passes with the new rule).

## Non-goals

Replicating Wave 1; changing any original record or the harness; pooling; new identities.
