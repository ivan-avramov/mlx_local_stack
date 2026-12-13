# M86 W4 C1 — the crossing leg (the mixture): spec v0.4 (session 38, after review round 3 of 3 — the cap)

Parent: `docs/specs/s37-m86-w4-gated-verify.md` (W4, accepted C438; C1 owed before the adoption call). Model
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, MTP ON as shipped. Arms: X (`m72_exact`), V (`m72_v1`, shipped C412), V_T (W4 forks
`mlx-vlm` `4cd6fd40` / `mlx-serve` `19159d1`, `tq4_exact_verify_below: 65536`). T = 65 536 (S1).

## Goal

W4 makes two identity claims (below T: X's bytes; from a prompt ≥ T: V's bytes). Everything else is a mixture: a request that
crosses T, or a session whose reused prefix holds verify-written tokens below T and continues above T. The mixture inherits no
certification. C1 shows that (a) a crossing request follows the per-block design exactly up to its first V block, (b) the mixture
loses no exact-match quality against V (what ships, and what V_T replaces) beyond the A5 margin, and (c) the second mixture case
does not arise on the shipped path, so it is left to M87 stage 3 (APC) by name rather than by omission.

## Supported conditions and threat model

One box, one resident model, the stack as it ships (mlx-serve → mlx-vlm loading a committed `main_models.yaml`, one arm worktree per
arm) for the served parts; the shipped generate path in-process (the I-series pattern) for the mechanical part; lean router,
`MLX_VLM_CACHE_SESSION_MAX=1`, legs via `scripts/clean_agent_env.sh`, 140 W AC, battery ≥ 80 %. Threat model: accidental mistakes by
one developer and AI agents (wrong arm, wrong T, an item that never reaches T counted as crossing, a cache reused across arms); no
adversary. Out of scope: APC (M87 stage 3 certifies V_T on APC), other models, T other than 65 536.

## What the data says before the design (A5, stage 4)

A5 at 131K–196K: both arms 1.000 on 72 items, b = c = 0, loss bound 9.2 pp. Completion lengths (thinking ON): retrieval 156–235
tokens, chain-4 244–557. A crossing item spends ≈ 100–250 tokens in the mixture, and the exact-match test is near its ceiling: it can
bound a loss, not find a small one. The mechanical part carries the sensitivity.

## Parts

**C1a — mechanical identity at the crossing (in-process, token ids).**
- The shipped generate path (MTP ON, deployed sampling, the item's paired seed) on the V_T and X configurations of the W4 fork, the
  C1b items' frozen templated prompts (below), one process per arm, caches fresh per item.
- Recorded per item: generated token ids, and per verify block its first query length and the route taken (exact / `mma`).
- All 72 items, both arms; per block the emitted-token count at block entry is recorded too.
- Check M (every item): (1) every gated verify block's route is the gate's route for its first query length (< T the exact route,
  ≥ T `mma`); mode-independent routes (`native:verify` on the last layer, the short-block, k > 5 and gapped / `per_query:*`
  branches of the parent's Design 1) are exempt and listed, not checked; (2) V_T's ids equal X's through the last token emitted
  before V_T's first gated block with first query length ≥ T (from the trace, not a fixed margin); an item where V_T has no such
  block compares the complete ids and the termination reason; (3) every crossing item — X's trace holds a gated verify block whose first query length is ≥ T — has ≥ 1
  V_T `mma` block. Same-arm repeat control on 4 items (V_T twice: ids identical).
- A (1) or (3) violation on any item → FAIL (deterministic: a design defect, back to the fork). A (2) violation → that item reruns
  on both arms once: reproduced → FAIL; not reproduced → INCONCLUSIVE (unstable).

**C1b — served crossing items (quality, the A5 rule).**
- Items: 72 fresh C89 items (36 multi-needle retrieval, 36 chain-4), seeded, frozen in an ids file with their served templated
  prompt token counts, each prompt placed at `T − g`: retrieval g = 64, chain-4 g = 128 (below each task's observed minimum
  completion with headroom); placement tolerance 16 tokens below (`p ∈ [T − g − 16, T − g]`), checked on the served `prompt_tokens`
  of the first arm's request (a mismatch refuses the item before grading).
- Arms V_T, V, X on the served stack; paired seeds (`rowschema.sample_seed`), deployed sampling, A5's generous fixed budget.
  Order: 3 blocks of 24 items, one router launch per arm per block, the arm order rotated across blocks (V_T V X / V X V_T /
  X V_T V); the placement check reads the first-run arm's `prompt_tokens` per item (tokenization is arm-independent).
- Coverage: per item, V_T's `/health` route deltas (the accepted served instrument): `crossed_vt` = exact delta > 0 AND `mma` delta
  > 0. Coverage gate: ≥ 80 % of items `crossed_vt`; else INCONCLUSIVE (placement failed; fix and rerun, never regrade).
- Decision test: the A5 rule (`m76_rule.verdict_a5`, exact unconditional loss test, margin 10 pp, one-sided α 0.025) on ALL items,
  V_T vs V, strict at budget (DNF counts as a failure). Planning: PASS probability 0.825 at discordance 0.05, 1.0 at 0 (n 72).
  Per-task floor: accuracy ≥ 0.85 per task and arm (strict at budget, all items). V_T alone misses → quality non-pass, to the
  operator; V (or V and V_T) misses → INCONCLUSIVE (the instrument or the placement, not the mixture, is in question). X's floor
  is descriptive.
- Descriptive: V_T vs X (the same test, reported, not deciding — a loss to X without a loss to V would be V's own, bounded by C412);
  the `crossed_vt` subset; `(acc, acc_strict@budget, conv%, nonconv_kinds)` per arm and task.

**C1c — the second mixture case on the shipped path (served, short).**
- Mechanism (`docs/serving-path.md`, session retention, M48): with thinking ON the session cache retires at prompt end, trims the
  generated KV and prefills the canonical assistant turn prompt-only; the stored prefix holds no verify-written tokens.
- Check: 2 sessions × 2 turns on V_T, run strictly in sequence (session 2 starts after session 1's turn 2 completes; with
  `MLX_VLM_CACHE_SESSION_MAX=1` an interleave would evict); turn 1 a C1b crossing item, turn 2 the client's echo of turn 1 (the
  history form of the answer) plus a follow-up question. Expected: the worker's session record after turn 1 shows retirement at the
  retention boundary plus the canonical assistant turn (retained length = the recorded boundary + canonical length; no generated
  token retained); turn 2's `cached_tokens` ≥ that retained length − 16 (reuse shown, not a miss) and ≤ it (nothing beyond it);
  turn 2's first gated block takes the gate's route for its traced first query length (`lengths[0]`, which includes the reused
  prefix and the pending first token MTP sampled from prefill — not the served `prompt_tokens`), traced as in C1a.
- Outcome: as expected → the case is recorded "not reachable on the shipped path (thinking ON, legacy session cache)" and named in
  M87 stage 3's scope; not as expected → C1 INCONCLUSIVE and the case gets its own leg (spec amendment).

**C1d — teacher-forced drift across T (W2 instrument, descriptive).**
- `benchmark/spikes/m86_w2_teacher_forced.py` gains a V_T arm; 4 fixtures at `T − 256`, frozen templated prompts and EOS-respecting
  X continuations (≥ 400 rows each, ≥ 128 on each side of T). Below-T rows are mandatory evidence: a fixture that cannot supply
  them is replaced once, then C1 is INCONCLUSIVE. An above-T shortfall only shortens the descriptive section (reported).
- Rows partitioned by their verify block's start (not `t_eff`): below T, V_T's raw logits must equal X's bit for bit (any difference
  → FAIL, as C1a); above T, per-row paired KL(V_T‖X) − KL(V‖X) with a cluster bootstrap CI per prompt, reported with KL(V‖X) on V's
  trajectory and W2's same-state values for context. Descriptive: no gate above T.

## Verdict (pre-registered; written before any C1 data)

- **FAIL:** C1a (1) or (3) on any item; C1a (2) reproduced on the rerun; C1d below-T bit inequality — a design defect, back to the
  fork.
- **INCONCLUSIVE** (no adoption recommendation; rerun the part after the cause is fixed): any same-arm repeat-control mismatch
  (C1a or C1b: the instrument is unstable); C1a (2) not reproduced on the rerun; C1b
  coverage < 80 % or a placement refusal that leaves < 72 items; a V floor miss; C1c not as expected; C1d below-T rows missing
  after one replacement; any part's evidence incomplete (missing rows, transport errors — which abort, never grade).
- **PASS:** none of the above AND C1b's decision test PASS AND V_T's per-task floors met.
- **Quality non-pass:** C1b LOSS / UNDECIDED, or a V_T-only floor miss → to the operator with the numbers (never a silent pass).
- Descriptive only: C1b's V_T-vs-X test and X's floors, the crossing subset, C1d above T.

## Instruments and build (four-eyes light)

- C1a: an in-process identity harness on the I-series pattern (W4-IDENTITY), plus a per-block route trace in the fork's verify
  dispatch if none exists (test-only hook, off by default, no behaviour change; fork change under C438's scope → its own word if it
  touches shipped code).
- C1b / C1c: the accepted `benchmark/bench/m86_w4_served.py` pattern (C444): lean router per arm worktree, `/health` route deltas,
  same-arm repeat control on 4 items; new: the ids file at `T − g` with a filler search to the placement window, the A5 wiring, the
  session-record read for C1c.
- C1d: the V_T arm in the W2 spike, block-start partition, raw-logit comparison, the frozen fixtures.
- Tests first: placement inside the window and refusal outside; M on a synthetic trace (pass), a trace with an early `mma` block
  (fail), ids diverging before the first V block (fail); `crossed_vt` from counter deltas; the decision test wired to `verdict_a5`
  on all items with DNF as failure; C1d's partition by block start on a block that starts below T and ends above it; raw-logit
  equality on a known positive (X vs X) and a known negative (V vs X below T).

## Cost

Build ≈ ½–1 day CPU + review. GPU: C1a ≈ 72 × 2 in-process runs at ≈ 64K ≈ 3–4 h; C1b ≈ 216 served requests ≈ 7 h; C1c < ½ h; C1d ≈ 1–2 h. ≈ 1–1.5
GPU days — above the parent's ½–1 day because n rose to 72 (round 1, R2).

## Review record

Round 1 of 3 (GPT-6.2 Sol, GLM-5.2, Sonnet; `$STACK_WORKDIR/reviews/s38/c1-spec-r1/`): adopted — M on token ids from a block trace
(text-level M unsound: no served ids, BPE re-encoding, reasoning / content split); n 72 with the decision test vs V (n 40 could not
pass under Holm); all items in the test, crossing by V_T's route deltas with a coverage gate; placement tolerance 16; the second
mixture case unreachable on the shipped thinking path (verified in `serving-path.md`) → C1c check + M87 stage 3; C1d raw logits by
block start, drift descriptive; INCONCLUSIVE branches. Declined — GLM's "above-T KL is tautological (V_T = V)": V_T equals V only
from prefill-only state; above T on an X-written cache the bytes differ.

Round 2 of 3 (same panel; `$STACK_WORKDIR/reviews/s38/c1-spec-r2/`): round-1 items RESOLVED or PARTIAL; the decline confirmed by
all three. Adopted — C1a on all 72 items with complete-id comparison when no V block occurs, (1) / (3) FAIL on any item, (2)
rerun on both arms before FAIL, crossing defined by X's ids reaching `T − p`, the route check scoped to the gated verify routes
with the mode-independent routes exempt (Sonnet N2); C1c sequential sessions with a canonical echo, positive reuse
(`cached_tokens` ≥ retained − 16) and the route by turn 2's full first query length, not the reused length (Sonnet N1, Sol);
the floor branches (V miss INCONCLUSIVE, V_T-only miss quality non-pass, X descriptive); the C1b arm order (blocks of 24, rotated);
C1d's mandatory below-T rows. GLM: no new defect. Round 3 (the cap) is the final verify before the build.

Round 3 of 3, the cap (same panel; `$STACK_WORKDIR/reviews/s38/c1-spec-r3/`): round-2 items RESOLVED except three, fixed in v0.4
without a further round (both Sol and Sonnet, independently): crossing defined by X's trace holding a gated block with first query
length ≥ T (a straddling last block could FAIL a correct run under "X's ids reach `T − p`"); C1c's route keyed on the traced
`lengths[0]` (MTP's pending first token makes the served `prompt_tokens` off by one at the edge); a repeat-control mismatch →
INCONCLUSIVE (the branch v0.3's rewrite dropped). GLM: no new defects. Residual to the operator: C1c shows retention provenance by
length and the route trace, not by KV content (Sol PARTIAL; Sonnet accepts — a generated-KV retention would change the length).
