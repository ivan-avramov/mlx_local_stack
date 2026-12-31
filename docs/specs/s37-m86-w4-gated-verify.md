# M86 W4 — V gated to long context: exact MTP verify below a context threshold

Version 0.2 (2026-12-10, designer, S37; design review round 1 of 3 applied — Sol / GLM / Sonnet, ledger
`$STACK_WORKDIR/reviews/s37/w4-r1/ledger.md`; four-eyes STRICT — a fork change on the served data path and a registry key).
Authority: C433 (operator: W4 ahead of M87 stage 1, landing before M87 stage 3), C431 / S36-P40 (W2 FAIL raises W4's priority;
C412 stands), PLAN M86 (3).

## Problem

V (`tq4_attention: m72_v1`, shipped C412) verifies MTP draft blocks through the matrix-unit kernel (`mma` route), which is not
exact: same-state KL(V‖X) per-prompt means 2.2–4.7e-4 nats on all 18 W2 prompts, 8K–240K, flat with length (W2 readout,
`benchmark/results/m86/w2/W2.md`), ≈ 7 % of TurboQuant 4's own drift. V buys nothing at short / agentic context (decode V / X
0.99–1.00× on Math500 / cjudge / vision) and 1.27× at long context (131K–196K; reasoning 1.23×; README, M76 stage 4).

Benchmark agentic sessions rarely reach long context (stage-4 rows, `traffic.max_context` per item): tg1 258 sessions p50 10.5K,
p90 22.5K, p99 52.9K, max 92.8K; tg2 320 sessions p50 10.0K, p90 29.8K, p99 55.6K, max 65.8K (1 session ≥ 65 536). Benchmark
sessions, not served traffic.

## Goal

A registry setting T under which every TQ4 verify block whose first query length is below T routes exactly as `m72_exact` (X)
routes it, and every other block exactly as `m72_v1` (V) does. Consequences, and the only identity claims made:

- **Per block:** on the same cache state, a block below T gives X's bytes, at or above T V's bytes.
- **Per request, from prefill-only state** (a fresh request, or a reused prefix written by prefill only): a request whose context
  stays below T is token-identical to X under the same seed; a request whose prompt is at least T is token-identical to V.
- **Everything else is a mixture** — a request that crosses T, or a session whose reused prefix holds tokens written by verify
  below T and continues above T. A mixture is identical to neither; it is certified by its own measured leg (C1).

## Design (intent; mechanisms are the implementer's unless a consumer depends on them)

1. **Gate:** in the verify router (`Tq4Mode.verify_lengths`), per block, `lengths[0]` (the existing first-query T_eff, which
   includes any reused prefix) below T → X's routing (incl. its short-block per-query loop); else V's. Prefill, plain decode, the
   native last layer, batch caches (`fallback:batch_cache`), the left-padded helper (returns None on TurboQuant caches), k > 5 and
   gapped blocks are mode-independent today; the gate leaves them unchanged and tests show they stay mode-independent.
2. **Configuration:** one registry key on the V entry (name free; e.g. `tq4_exact_verify_below`), threaded registry → mlx-serve →
   CLI → environment like `tq4_attention`. **No runtime default:** absent = today's V byte for byte (outputs, counters, report);
   65 536 is the adoption value written in the registry. The environment variable is always written by the CLI (a neutral value
   when absent) so a stale export cannot gate a worker. Refusals at the registry **and** in the worker: bool, float, string,
   non-positive; the key with `m72_exact`, with `tq4_attention` absent, with MTP off, with `mtp_verify_ab`, or with T ≥ the entry's
   `max_kv_cache_size`. Forwarding is proven by an mlx-serve unit test (registry key → worker argv) and live by A1; run manifests
   record T from the worker's runtime report (no new runtime cross-check in mlx-serve; designer, after review round 1).
3. **Records:** the worker's runtime report (where `tq4_attention` is reported today) carries T, so run manifests distinguish V_T
   from V. New counter names appear only with the key set.
4. **Persistence:** a policy change (key added, removed, T changed) is a registry change and a worker restart, which drops every
   in-memory cache; the implementer confirms that no verify-derived state persists across a restart, or namespaces it by policy.
5. **Threshold:** chosen by S1 — the lowest grid point where V / X decode ≥ 1.05 by the pre-set noise rule; 65 536 if no point
   below it qualifies. If V / X is not ≥ 1.05 at every grid point above the chosen T, no single-threshold policy ships: the
   numbers go to the operator (step-back research, Sol P6).

## Acceptance (four-eyes strict; failing tests first)

Unit / harness (the W2 instrument drives the verify path):
- I1 per-block identity below T: bitwise logits equal to X on X's state at 8K, 32K, T − 4K; a test-only route trace (first-query
  length, layer, policy, actual route) shows X's route or its fallback on every layer and block.
- I2 per-block identity at or above T: bitwise logits equal to V on the same state at T, 128K, 240K; trace shows V's route.
- I3 boundary: explicit `lengths` vectors through the production length derivation, e.g. T = 65 536: `[65535, 65536, 65537]` →
  X, `[65536, 65537, 65538]` → V; deployed block sizes k 2..5; the short-block branch.
- I4 absent key: byte-identical to today's V (logits, counters, runtime report).
- I5 refusals: every case in Design 2, at the registry and at the worker.
- I6 no shared mutable scratch between the exact and inexact kernels: a straddle block after a partial-accept rollback.

Served (the stack as it ships, one router, registry-loaded worker):
- A1 the gate is live: the worker's runtime report shows the registry's T; a request at ≈ 8K shows only X's routes, a request with prompt ≥ T only `mma`.
- A2 trajectory identity below T: seeded served generations at 8K / 32K / T − 8K, MTP ON as shipped (real acceptance incl. partial
  and zero accepts): V_T token streams identical to X's.
- A3 trajectory identity above T: the same at prompts T + 4K and 128K: V_T identical to V.
- A4 reused prefix: a second request on a reused prefix longer than T routes its first block by the reused length.
- C1 crossing leg (the mixture): long-context items (A5-style retrieval / reasoning, exact-match) placed so prompt + generation
  straddle T (prompt at T − g, g sized from each item's generation length), V_T vs V and vs X, paired seeds, the A5 rule and its
  loss bound; plus a multi-turn session that grows across T. Pre-registered before data.

Speed / memory (descriptive, 140 W AC, ABBA, idle ≥ 10 min between arms):
- S1 sizing: V vs X decode at 16K / 32K / 48K / 64K / 96K / 128K, noise rule fixed before measuring (an extra point inside any
  interval where the decision turns).
- S2 above T: V_T vs V at 128K and 196K within the pre-set margin.
- S3 below T: V_T vs V and vs X at 8K / 32K / T − 4K; V_T within the pre-set margin of X (the cost of exactness where V gains < 5 %).
- M1 memory: verify / decode peaks at T − 4K (exact route active) and T + 4K vs V; the claim is limited to the measured cases.

## Status (2026-12-11, after the build; C438)

Done: I1 / I2 / I4 on real activations (bit-identical every row), S1 (T = 65 536 by the rule), S2 / S3 / M1 (within noise; decode
peak +0.03 GB at T − 4K) — `benchmark/results/m86/w4/`. Owed before the adoption call: **A1–A4** and **C1**. The S34 carry-over
instrument cannot record an X arm (it hard-checks `tq4_attention: m72_v1` and a rising `mma` counter), so A1–A4 get a small served
instrument of their own (HTTP against a lean router on X, V and V_T arm worktrees built on the W4 forks; per-request route-counter
deltas from `/health`; seeded identity with a same-arm repeat control, as the carry-over instrument does; a ≤ 2K prompt for the
short-block branch), four-eyes light. C1 needs the long-context harness with prompts placed at T − g; legs launch through
`scripts/clean_agent_env.sh` (S37-P25).

## Certification (reduced; the operator's call on adoption)

Requests below T are X's (A2), requests from a prompt at or above T are V's (A3): each carries its existing certification (X: C396 /
M76 stage 3; V: C412 / M76 stage 4). The mixture has no inherited certification: C1 measures it. No other quality legs. The adoption
commit is a served-config change, prepared off `main` until the operator approves (S31-P9). M87 stage 3 certifies V_T on APC once,
in this final form (C433).

## Cost and order

Spec review + build (fork test-first, mlx-serve key threading + startup check, stack registry key; server-side only, no client
config) ≈ 1 day CPU + review rounds; I1–I6 ≈ 1–2 GPU hours; A1–A4 ≈ 2 GPU hours; C1 ≈ ½–1 GPU day; S1–S3 + M1 ≈ 4 GPU hours. Fork
gate + mlx-serve gate + stack gate.

## Non-goals

A new kernel; changing X; tuning T by quality (the drift is flat with length); the prefill short-chunk `mma_prefill` route (shared
by X and V, unchanged); a third mode name (a key keeps T configurable).
