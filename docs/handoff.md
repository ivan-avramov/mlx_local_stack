# Handoff — 2026-12-07 (session 34, in progress: the end-of-stage-4 gate FAILED; fixes S34-P3 / P4; re-gate; PLAN M86)

THE one handoff. Read this, then `docs/PLAN.md` row **M86** (and M85 phase 6), then `docs/open-questions.md` top entries (newest
first: S34-P4 … S34-P1, C412, S33-P28 … S33-P1, C411). Model names: FULL registry names only. Review rounds: 3 per artifact. Label points `S34-P<n>`.
Decisions: session 33 ruled C411, C412 (next **C413**). Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: bias for **practical** quality; the designer decides within its authority as recorded lead calls; the operator
sees only major calls (picks / ship, pushes, scope). Every push needs its own word.

## State

- **M76 stage 4 DONE — every pre-registered gate PASS; V shipped (C412, `c3eedcf3f`).** `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`
  now serves TQ4 KV + `tq4_attention: m72_v1` (registry entry CERTIFIED M76 stage 4 2026-12-07; X's note kept as history). The
  daily driver (`/mlx start`) serves this registry. Evidence: V − X A1 / A5 / A7 / A8 PASS, V − N16 A1 / A5 / A7 PASS, 0 flags;
  panel (10 members) none significant, a directional lean to X (S33-P23); GPT-6.2 judge sensitivity unchanged (S33-P25,
  `results/m76/st4/panel-sensitivity-gpt62/`); C409 deviation investigated, no harness defect (S33-P16 / P21).
- **Why V differs from X (S33-P26):** only the MTP verify step (k = 2…5 drafts) differs — V's matrix-unit kernel is as accurate
  as X's vs fp32 (≈ 3.8e-3 vs 3.3e-3 rel) but not bit-identical to one-token decode, so a near-threshold sample flips and the
  trajectories diverge (median ≈ 110 tokens). V's speed is kernel speed (≈ 1.9× per full-attention layer at 131K), not more
  accepted drafts (acceptance equal or slightly lower). Gain only at long context (1.27×); agentic ≈ 1.00×.
- **Nothing pushed** beyond `main` `f51ac1dc7` / `evidence` `d8e25a592`. Local `evidence` holds `3b9b4c243` (part 2 tg1) and
  `e1f0c54b9` (A8); rehearsals + positives evidence not committed yet.
- **End-of-stage-4 gate:** see "Gate" below.
- **Parallel gate (S33-P6 … P10):** write phase done — candidate `$STACK_WORKDIR/fe-s33c/impl` (uncommitted), tests frozen
  `fe-s33c/frozen-1/`, test-writer session `96a97e1b-d41d-4540-8116-892a448f2fd8`. Validation needs ≈ 3 h quiet box.

## FIRST (in order) — PLAN M86

0. Push prep: evidence for rehearsals (`rehearsal/st4p2/20261204a`, `rehearsal.tg2/st4/20261204a`) + the A8 positives records
   (incl. both FAIL records) — same procedure as session 33 (worktree of `evidence`, rsync the staged files, sha-verify against
   HARVEST.json where present, scan for username / home path / hostname / `<user>-mac-1` / security-tool names, scrub with
   `SCRUB_MANIFEST.json` entries, commit). Then a PASS gate receipt for the final `main` sha → ask the operator for the push.
1. W1 A/A null panel (no GPU). 2. W2 teacher-forced KL / entropy / acceptance (+ W3 kernel error on real activations).
3. W4 spec (V gated to long context). 4. P28 MTP-head headroom (CPU). 5. Optional: part-2 panel, exec-latency logger.
6. In the push's quiet slot: the parallel gate's validation and the S33-P17 scrub fix (four-eyes strict).

## Gate

The serial gate on `200671712` FAILED (S34-P3 / P4: 10 failed, 21 313 passed; receipt `gate/stack-200671712…-ee514674f361.json`;
nothing pushed). Fix commit: S34-P3 (tg1 campaign core held the tg2 Gradle home; the erratum validator moved to the leaf
`bench/p426_erratum.py`) + S34-P4 (8 test premises; historical pre-A8 sheet from `8fffc3df2^`); cold read Sol (`fe-s34a/`), all
three findings adopted. The evidence commit (S34-P1, stage `$STACK_WORKDIR/s34-evstage`, script
`fe-s34a/s34_evcommit.sh`; stage / scrub scripts beside it) runs BEFORE the re-gate (big git IO never beside a gate). Re-gate the fixed
`main` head with `m76/p426/s30-gate/launch_detached.sh <sha>`; on PASS push exactly that sha + `evidence`, with the operator's word.

## Rules learned (session 33)

- Launch every gate detached in its own session (`launch_detached.sh`, `setsid`): a gate attached to a session dies with it.
- A receipt commit must differ from the arms only by rule (b)'s classes: build it on C and merge it into `main` (S33-P3).
- Frozen prompt dates are part of a reproduction comparison: match the reference run's date (S33-P11 / P12).
- Read a premise from the recorded facts, not a label (`proofs: "none"` = no proof; S33-P2).
- No heavy harness CLI (v8 freeze / refresh proof / manifest builds / big git IO) beside a leg (S33-P15).
- Build test arguments as the CLI parses them: a hand-set attribute the command never sets makes the test vacuous (S33-P19).
- Panel unblinding: in BA order the pair's b is shown as "A" — use the manifest's shown order (S33-P24 erratum).
- A post-hoc classifier needs raw per-item evidence and negative controls before it explains a deviation (S33-P16 / P21).
- Keep the adapter on power for legs; queue reruns on a charged battery (operator: ≥ 80 %, S33-P20).

## Worktrees and scratch (each: resolution)

- `worktrees/m76-st4-{n16,x,v}`: stage 4 done — remove after the push (never `uv sync` before).
- `fe-s33c/{impl,tests}` (parallel gate): keep until its Accept. `fe-s33a`, `fe-s33b`, `fe-s33d`, `fe-s33e`: cold-read
  material — remove after the push.
- `m76/p426/st4/panel-sol62/` + `m76/p426/st4/st4/B8-A8.json` (GPT-6.2 sensitivity packets; the B8-A8 copy kv-cursor reads):
  keep until W1 is done (W1 may reuse the judges).
- Session 32's `fe-s32*`, `m76-g3-*`, `m76-g2-*`, `m76-w2-*`, `m76-q-*`, `m76-f45-*`, `fe-s31e/*`: superseded — remove after the push.
- `logs/vx-panel/index.html`: the examples page source (published artifact "V vs X panel examples", private) — keep.

## Pushes

The next push is the end-of-stage-4 push (`main` + `evidence`) after a gate PASS, with the operator's word.
