# Handoff — 2026-12-10 (session 36 → 37: gate fixed + all pushes done, W2 FAIL → W4, S35-P19 closed by regrade, M87 ruled)

THE one handoff. Read this (start with the problem review below), then `docs/PLAN.md` rows **M87** / **M86**, then `docs/open-questions.md` top entries (newest
first: S36-P40 … S36-P6, C431 … C428). Model names: FULL registry names. Review rounds: 3 per artifact. In chat use bare `P<n>`
(records keep `S37-P<n>`). Decisions: next **C433**. Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major
calls and every DECLINED blocker / major of a review (as a table, in the reply). Every push needs its own word. End every reply
with the status block (`~/.config/AGENTS.md`). Keep the GPU busy with useful work where a certified instrument exists.

## Start here: review the problems we are solving (before any build)

First act of session 37, in chat with the operator: restate each problem below in two or three plain sentences (what hurts,
for whom, the evidence, what "solved" looks like), say whether it is still the right problem and still worth its queue slot,
and get the operator's confirmation or re-ordering. Challenge the framing, not only the plan.

1. **The push gate takes ≈ 3 h serial** and sits on the critical path of every change (S36: three gates). Solved = identical
   outcomes in ≤ 45 min (C432). Check: is the gate the bottleneck, or the review rounds around it?
2. **One user with several chats, then several users, on one cache design** (M87). Today: the legacy per-chat session cache,
   two full 256K floors, shrink off (C424). Solved = APC serves every chat case with hot / warm / cold under a 45 GB total
   (C429, C430), then per-user isolation (C428). Check: which user-visible pain comes first — switch latency, memory, or users?
3. **V's MTP verify kernel is lossy** (shipped, certified C412). W1: an agentic-code panel lean toward X above same-arm drift;
   W2: same-state KL 2.2–4.7e-4 nats (gate 1e-4 FAIL), ≈ 7 % of TQ4's own drift, no entropy offset. The proposed fix is W4: exact
   verify below a context threshold. Check: is a 7 %-of-TQ4 drift worth a fork change and a recertification, or is W4 insurance?
4. **Decode speed headroom from the MTP drafter is moderate** (P28: ceiling +17–23 % tokens per round; acceptance falls along a
   session). Check: is long-agentic-context acceptance the real lever?
5. **Web search in the daily driver returns nothing** (S35-P25; upstream engines refuse the corporate egress; operator: wait).
6. **Housekeeping risks:** the fork's `main` holds an unadopted upstream 0.8.4 merge (adoption would be its own certification);
   box memory (host security agent ≈ 9.8 GB, swap ≈ 1 GB); OrbStack must stay up for gates.

Then work the NEXT list in the order the review settles.

## In flight

Nothing. No gate, leg or spike running; no router up.

## State (pushed in S36)

- `origin/main` `ef9dd4116` (gate PASS, receipt `$STACK_WORKDIR/gate/stack-ef9dd4116…-eac80d490f1c.json`): includes the
  `src/mlx-vlm` bump `d6ed7843` → `3b604471` (S36-P29: unload drops the legacy session caches; fork branch
  `fix/unload-clears-session-caches` pushed, fork gate PASS). Local `main` is ahead by one docs-only commit (C432 + this handoff):
  push it with the next push. `origin/evidence` `e8b3f9189`. 25 archive refs published and read back (C420 24 + `s35/
  s35-shrink-off-attempt1`).
- **Restart the daily driver** to pick up the fork fix (it runs the old worker until then).
- Daily driver: V (`cache_session_shrink: false`, C424). OWUI stock `:latest` 0.14. Web search still empty upstream (S35-P25;
  operator: wait and retest, C428).
- Box: swap ≈ 1.0 GB, pressure normal, `fseventsd` ≈ 14 MB; the host security agent holds ≈ 9.8 GB (company-managed; the operator
  cannot stop it — report to IT; a reboot resets it). **OrbStack must be up for any gate** (S36-P28: it stopped mid-gate and failed
  70 tests); agent shells need `$HOME/.orbstack/bin` on PATH to see `docker`.

## NEXT (in order)

1. **Fork `main` merge** of the fix (`917eb959` in `$STACK_WORKDIR/scratch-fork-merge`, on the unadopted upstream 0.8.4 merge):
   re-pin `test_server.py` in `.fork-marker-allowlist` there, run the four `dev/check_*` audits, fork gate, push (word); then
   remove that worktree. The stack pins the fix branch, not the fork's `main`.
2. **Gate parallel lane (C432), first:** spec `docs/specs/s37-gate-parallel-widen.md` v0.1 → design review → four-eyes strict →
   validation (1 serial + 3 parallel runs, identical outcomes, ≤ 45 min). Every later item goes through gates.
3. **M87 stage 1 spec** → four-eyes strict: APC lazy compaction (hot → warm only when a new cache needs room) + incremental
   layer-by-layer restore + capacity telemetry (per-request peak reset / sampled active memory, S35-P3); C429 vocabulary
   (hot / warm / cold), C430 configurable `max_hot` (default 2) and warm budget under the 45 GB total.
4. **M86 W4 spec** (priority raised by W1 and W2): V gated to long context — exact verify below a context threshold (≈ 64K–128K),
   bit-identical to X across the agentic range; a fork change + reduced certification. W2's readout
   (`benchmark/results/m86/w2/W2.md`): same-state KL(V‖X) 2.2–4.7e-4 nats on 18 prompts, flat-ish with length, ≈ 7 % of TQ4's own
   drift, rare-row effect — size the threshold with that.
5. **M86 (4) P28 follow-up (GPU):** per-position drafter acceptance on teacher-forced traces (headroom ceiling +17–23 %,
   acceptance falls along a session, S36-P24); only then decide on a head fine-tune.
6. **S35-P25** web search: retest with the OWUI e2e gate's SearXNG self-test.
7. Residuals: the smoke instrument's `IndexError` when the worker vanishes; W2 instrument residuals (in `W2.md`); the fork cold
   read's P1 / P3 legacy-path races → M87 stage 2 parity suite.

## Rules learned (session 36)

- A fork test edit re-pins its `.fork-marker-allowlist` entry (content-pinned) in the same change; run the four `dev/check_*` audits
  before a fork gate (S36-P52).
- A registry change runs every test package that reads the live registry before it merges (S36-P28).
- Regrade before replicate: list the outcomes the confound can move, bound them adversarially; rerun only what the bound cannot
  settle (S36-P39 replaced 2 GPU-days).
- Teacher-forced numerics of a verify-path variant must drive the verify path (`speculative_verify_logits`); a plain forward
  reads KL = 0 (S36-P15). Probe on the reference's state and roll back with `commit(0)`; X == X2 checks it.
- Pushes that mix docs and data paths need a full gate: push them commit by commit (each docs-only / data-only) or gate the tip.
- zsh: `$var:r…` is a modifier — brace variables in refspecs (`"${c}:refs/heads/main"`).
- Before removing a worktree: snapshot uncommitted state (patch + untracked tarball) and move ignored `logs/` to
  `$STACK_WORKDIR/archive-logs/`; worktrees with submodules need `--force`.

## Worktrees and scratch (each: resolution)

- Worktrees: `$STACK_WORKDIR/scratch-fork-merge` (fork, detached `917eb959`): until its gate + push (NEXT 1). Fork branch `fix/unload-clears-session-caches` in `../mlx-vlm`: until NEXT 1 (merge, then delete).
- Local branches `m76-*` / `archive/p475-*`: archived on origin (C420); keep.
- `$STACK_WORKDIR/m86/w2/`: logs of the W2 runs (results committed) — scratch. `$STACK_WORKDIR/reviews/s36/`: review material +
  ledgers — keep. `$STACK_WORKDIR/evidence-stage/s36-shrink-off-s35/`: harvested — removable. `$STACK_WORKDIR/archive-logs/`
  (incl. `worktree-m76-*` arm logs and `s35-c425-full-worktree`), `fe-*/worktree-snapshots/`: keep.
