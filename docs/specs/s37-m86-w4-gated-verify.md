# M86 W4 — V gated to long context: exact MTP verify below a context threshold

Version 0.1 (2026-12-10, designer, S37; DRAFT for design review round 1 of 3; four-eyes STRICT — a fork change on the served
data path and a registry key). Authority: C433 (operator: W4 ahead of M87 stage 1, landing before M87 stage 3), C431 / S36-P40
(W2 FAIL raises W4's priority; C412 stands), PLAN M86 (3).

## Problem

V (`tq4_attention: m72_v1`, shipped C412) verifies MTP draft blocks through the matrix-unit kernel (`mma` route), which is not
exact: same-state KL(V‖X) per-prompt means 2.2–4.7e-4 nats on all 18 W2 prompts, 8K–240K, flat with length (W2 readout,
`benchmark/results/m86/w2/W2.md`), ≈ 7 % of TurboQuant 4's own drift. V buys nothing at short / agentic context (decode V / X
0.99–1.00× on Math500 / cjudge / vision) and 1.27× at long context (131K–196K; reasoning 1.23×; README, M76 stage 4). So the
loss is paid everywhere and the gain is collected only at long context.

Agentic sessions rarely reach long context (stage-4 rows, `traffic.max_context` per item): tg1 258 sessions p50 10.5K, p90 22.5K,
p99 52.9K, max 92.8K; tg2 320 sessions p50 10.0K, p90 29.8K, max 65.8K.

## Goal

A registry setting that makes V's verify exact below a context threshold T: below T every verify block takes X's (`m72_exact`)
route and is bit-identical to X; at or above T it takes V's route and is bit-identical to V. Default T is sized so the agentic
range is exact and long context keeps V's speed.

## Design (intent; mechanisms are the implementer's unless a consumer depends on them)

1. **Gate:** in the verify router (`mlx_vlm/tq4_attention.py`, `Tq4Mode.verify_lengths`), a block whose first query length
   (`lengths[0]`, the existing T_eff convention) is below T routes exactly as `m72_exact` does (including its short-block per-query
   loop); otherwise as `m72_v1`. Nothing else changes: prefill, plain decode and the native layer stay as both modes have them.
2. **Configuration:** one new registry key on the V entry (name free; e.g. `tq4_exact_verify_below: <tokens>`), threaded through
   mlx-serve to the worker as the existing `tq4_attention` is (registry → CLI flag → environment). Absent = today's V, byte for
   byte (every existing arm and record keeps its meaning). Valid only with `tq4_attention: m72_v1`; any other combination
   refuses at startup. T is a positive integer; the worker's runtime report (`/v1/models` / health, where `tq4_attention` is
   reported today) records it.
3. **Visibility:** route counters distinguish a gated-exact block from an `mma` block and from X's own `d2_verify` (names free),
   so an instrument can prove which blocks the gate sent where.
4. **Threshold:** default T = 65 536 unless the sizing measurement (Acceptance S1) shows V's end-to-end decode gain is still
   material (≥ 5 %) below 64K, in which case the lowest T where the gain reaches 5 %. The agentic distribution above puts > 99 %
   of agentic sessions entirely below 64K.

## Acceptance (four-eyes strict; failing tests first)

- **I1 below-T identity:** with T set, on W2's teacher-forced harness (`benchmark/spikes/m86_w2_teacher_forced.py`, verify-path
  driven, X's state, `commit(0)` rollback) at 8K / 32K and at T − 1 block: KL(V_T‖X) = 0 exactly and identical logits on every
  row; route counters show no `mma` block below T.
- **I2 above-T identity:** at 128K / 240K: identical logits to V on every row; no gated-exact block at or above T.
- **I3 boundary:** a block whose lengths straddle T routes by `lengths[0]` (deterministic, tested on both sides of T); a
  generation that crosses T mid-request switches route once and never back.
- **I4 absent key:** without the key, V is byte-identical to today's V (outputs and counters) on the same harness.
- **I5 refusals:** the key with `m72_exact`, with `tq4_attention` absent, non-positive or non-integer T: startup refuses.
- **S1 sizing (GPU, descriptive):** served decode tok/s, V vs X at 32K / 64K / 96K / 128K, MTP ON as shipped, ABBA, 140 W AC,
  idle ≥ 10 min between arms; picks T by the rule in Design 4.
- **S2 speed retained:** V_T vs V at 128K and at 196K within run-to-run noise (same route; checks the gate's own overhead).

## Certification (reduced; the operator's call on adoption)

By construction V_T is X below T and V at or above T; I1 / I2 prove it mechanically on real activations. Each half then carries its
existing certification (X: C396 / M76 stage 3; V: C412 / M76 stage 4 incl. A5 long context). The only new state is a session
that crosses T: its blocks below T are X's and above T are V's; this mixture is covered by V's long-context certification (V's
certified sessions pass through the same contexts with the inexact route throughout, a superset of the loss). Memory: no
allocation changes (checked: identical prefill / decode peaks at 128K, one run each). No new quality legs. The adoption commit
(registry, the four sampling carriers unchanged, client registrations unchanged) is a served-config change: prepared off `main`
until the operator approves (S31-P9). M87 stage 3 certifies V_T on APC once, in this final form (C433).

## Cost and order

Spec review + build (fork test-first, mlx-serve key threading, stack registry key + configgen if the key reaches clients — it
should not: server-side only) ≈ 1 day CPU + review rounds; I1–I4 ≈ 1–2 GPU hours (W2 harness); S1 / S2 ≈ 3 GPU hours. Fork
gate + mlx-serve gate + stack gate (the widened gate when it lands).

## Non-goals

A new kernel; changing X; tuning T by quality (the drift is flat with length, W2: no quality reason picks T, only speed does);
the prefill short-chunk `mma_prefill` route (shared by X and V, unchanged).

## Open (for review)

- Whether the mixture argument in Certification needs a measured leg (e.g. A5 items with prompts straddling T).
- Whether T should also be exposed to clients (proposed: no; server-side only).
