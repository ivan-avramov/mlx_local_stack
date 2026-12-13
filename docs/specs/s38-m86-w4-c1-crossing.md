# M86 W4 C1 — the crossing leg (the mixture): spec v0.1 (session 38, designer draft)

Parent: `docs/specs/s37-m86-w4-gated-verify.md` (W4, accepted C438; C1 owed before the adoption call). Model
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, MTP ON as shipped. Arms: X (`m72_exact`), V (`m72_v1`, shipped C412), V_T (W4 forks
`mlx-vlm` `4cd6fd40` / `mlx-serve` `19159d1`, `tq4_exact_verify_below: 65536`). T = 65 536 (S1).

## Goal

W4 makes two identity claims (below T: X's bytes; from a prompt ≥ T: V's bytes). Everything else is a mixture: a request that
crosses T, or a session whose reused prefix holds verify-written tokens below T and continues above T. The mixture inherits no
certification. C1 shows that the mixture (a) behaves as the per-block design says up to the crossing, (b) drifts no more than V
itself does, and (c) loses no exact-match quality against V or X beyond the A5 margin.

## Supported conditions and threat model

One box, one resident model, the stack as it ships (mlx-serve → mlx-vlm loading a committed `main_models.yaml`, one arm worktree per
arm), lean router, `MLX_VLM_CACHE_SESSION_MAX=1`, legs via `scripts/clean_agent_env.sh`, 140 W AC, battery ≥ 80 %. Threat model:
accidental mistakes by one developer and AI agents (wrong arm, wrong T, a non-crossing item counted as crossing, a cache reused
across arms); no adversary. Out of scope: APC (M87 stage 3 certifies V_T on APC), other models, T other than 65 536.

## What the data says before the design (A5, stage 4)

A5 items at 131K–196K: both arms 1.000 on 72 items, b = c = 0, loss bound 9.2 pp. Completion lengths (thinking ON): retrieval
156–235 tokens (median ≈ 193), chain-4 244–557 (median 295). Consequences: (1) a crossing item spends only ≈ 100–250 tokens in the
mixture; (2) an exact-match test on these items is ceiling-bound and can only bound a loss at ≈ 9 pp. It stays (the parent spec's
rule) but it is the weakest of the three parts; the mechanical identity and the teacher-forced drift carry the sensitivity.

## Parts

**C1a — served crossing items (mechanical identity + the A5 rule).**
- Items: 40 fresh C89 items (20 multi-needle retrieval, 20 chain-4), seeded, frozen in an ids file with offline token counts, each
  prompt placed at `T − g`: retrieval g = 96, chain-4 g = 128 (below each task's observed minimum completion, so every converged
  item is expected to cross; the crossing is checked per item, not assumed). Placement tolerance: prompt in `[T − g − 64, T − g]`.
- Arms X, V, V_T; paired seeds (`rowschema.sample_seed`), deployed sampling, generous fixed budget as A5. Order-balanced.
- Mechanical check M (every item, V_T vs X): with `p` = the item's prompt tokens, V_T's completion text starts with the decoded text of
  X's first `T − p − (k + 1)` completion tokens (k = the verify block length; tokenizer of the served snapshot). A served request
  that crosses T must report both an exact-route and an `mma` counter increase (`/health` deltas, the accepted served instrument).
  M fails on any item → C1 FAIL (a design defect, not a quality question).
- Crossing record: per item `p`, completion tokens, `crossed = p + completion > T`; a non-crossing item is reported and excluded
  from the A5 test (it is a below-T request, A2's claim).
- Quality: the A5 rule (`m76_rule.verdict_a5`, exact unconditional loss test, margin 10 pp, one-sided α 0.025), V_T vs V and
  V_T vs X, Holm over the two; per-task accuracy ≥ 0.85 per arm. Reported as `(acc, acc_strict@budget, conv%, nonconv_kinds)`.

**C1b — a session that grows across T (served).**
- 3 sessions × 6 turns, one per seed; turn 1 prompt ≈ 48K (a C89 retrieval document), each later turn appends ≈ 4K of new document
  text and one exact-match question; turns 4–6 cross or sit above T on a reused prefix that holds tokens written by verify below T.
- Arms X, V, V_T, the same seeds and turn texts; session reuse as shipped (the legacy session cache, `MLX_VLM_CACHE_SESSION_MAX=1`).
- Mechanical: every turn whose prompt + completion stays below T is identical to X (text level). Turns at or after the crossing:
  per-turn exact-match, descriptive (n is small; no test), plus the route counters.

**C1c — teacher-forced drift across T (W2 instrument, V_T arm added).**
- `benchmark/spikes/m86_w2_teacher_forced.py` gains a V_T arm (the W4 fork, threshold T); 4 prompts at `T − 256` (2 agentic
  transcripts, 2 long-context), 510-row X-generated continuations (crossing at row ≈ 256), all-accepted k = 3 replay as W2.
- Per row: KL(V_T‖X), KL(V_T‖V), KL(V‖X) on the arm's own trajectory.
- Gate: rows whose verify block starts below T have KL(V_T‖X) = 0 exactly (bit-identical logits); above T, each prompt's mean
  KL(V_T‖X) ≤ that prompt's mean trajectory KL(V‖X) over the same rows (the mixture drifts no more than V). Reported with W2's
  same-state envelope (2.2–4.7e-4 nats).

## Verdict (pre-registered; written before any C1 data)

- **PASS:** C1a M on every item AND C1a A5 PASS against V AND against X (after Holm) AND C1b mechanical identity on every below-T
  turn AND C1c gate on every prompt.
- **FAIL:** any mechanical identity (C1a M, C1b below-T turns, C1c below-T rows) → a design defect, back to the fork.
- **LOSS / UNDECIDED** on the A5 rule, or a C1c above-T excess → to the operator with the numbers; never a silent pass.
- C1b's above-T turns are descriptive only.

## Instruments and build (four-eyes light)

- C1a / C1b: a served instrument on the accepted `benchmark/bench/m86_w4_served.py` pattern (C444): HTTP against a lean router on
  each arm worktree, `/health` route-counter deltas, same-arm repeat control on 4 items. New: the ids file at `T − g`, the
  token-prefix check M (tokenizer read-only, offline), the session driver. Fixture generator: the C89 instruments with a filler search
  to the placement window.
- C1c: the V_T arm in the W2 spike (fork path + threshold), its readout section.
- Tests first: placement inside the window; M on a synthetic crossing pair (pass) and a pair diverging before the crossing (fail); a
  non-crossing item excluded and reported; the A5 rule wired to `verdict_a5`; the C1c below-T row equality check on a known positive
  (X vs X) and a known negative (V vs X below T).

## Cost

Build ≈ ½ day CPU + one review round. GPU: C1a ≈ 120 requests at ≈ 64K (≈ 2 min each incl. prefill) ≈ 4–5 h; C1b ≈ 1–2 h; C1c ≈
1–2 h; ≈ 7–9 GPU hours in all, within the parent's ½–1 GPU day.

## Open for the designer before the build

- D1: C1c's agentic transcripts — two existing tg1 transcripts that pass 64K (from the M76 stage-4 evidence) vs synthetic; rec:
  existing, they are the realistic crossing population.
