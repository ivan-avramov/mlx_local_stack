# Handoff — 2026-12-10 (session 36 → 37: gate fixed + all pushes done, W2 FAIL → W4, S35-P19 closed by regrade, M87 ruled)

THE one handoff. Read this, then `docs/PLAN.md` rows **M87** / **M86**, then `docs/open-questions.md` top entries (newest
first: S36-P40 … S36-P6, C431 … C428). Model names: FULL registry names. Review rounds: 3 per artifact. In chat use bare `P<n>`
(records keep `S37-P<n>`). Decisions: next **C432**. Standing authority C394 / C398 / C400 / C401 / C403 carries.

Operator stance: practical quality; the designer decides within its authority as recorded lead calls; the operator sees major
calls and every DECLINED blocker / major of a review (as a table, in the reply). Every push needs its own word. End every reply
with the status block (`~/.config/AGENTS.md`). Keep the GPU busy with useful work where a certified instrument exists.

## In flight

- **Fork gate on `3b604471`** (mlx-vlm, started S36): PID in `$STACK_WORKDIR/m76/p426/s30-gate/gate-vlm-3b6044711.pid`, log beside it,
  receipt under `$STACK_WORKDIR/gate/mlx-vlm-3b604471…json`. Verify it has exited before anything heavy. No router up.

## State (pushed in S36)

- `origin/main` `efe896de4` (gate PASS `44ac1cf73`, receipt `$STACK_WORKDIR/gate/stack-44ac1cf73…-eac80d490f1c.json`; then
  docs-only / data-only steps). `origin/evidence` `e8b3f9189` (S34-P8 + S35-P2 logs). 24 C420 archive refs published and read
  back anonymously (S36-P44).
- **Not pushed:** fork `../mlx-vlm` branch `fix/unload-clears-session-caches` `4b0c4c4f` (S36-P29: unload drops the legacy
  session caches; test-first, 1 891 tests, cold read) — not in the stack submodule yet.
- Daily driver: V (`cache_session_shrink: false`, C424). OWUI stock `:latest` 0.14. Web search still empty upstream (S35-P25;
  operator: wait and retest, C428).
- Box: swap ≈ 1.0 GB, pressure normal, `fseventsd` ≈ 14 MB; the host security agent holds ≈ 9.8 GB (company-managed; the operator
  cannot stop it — report to IT; a reboot resets it). **OrbStack must be up for any gate** (S36-P28: it stopped mid-gate and failed
  70 tests); agent shells need `$HOME/.orbstack/bin` on PATH to see `docker`.

## NEXT (in order)

1. **Publish the fork fix** (operator's word given, S36-P49): the fork's `main` carries an unadopted upstream 0.8.4 merge
   ("for evaluation", 93 commits since 2026-12-07), so the stack pins the fix branch itself — `3b604471` = today's pin
   `d6ed7843` + the fix `4b0c4c4f` + the fork-marker re-pin (the first fork gate FAILED its marker audit: a content-pinned
   `.fork-marker-allowlist` entry for `test_server.py` goes stale on any edit, S36-P52) — never the fork's `main`. Fork gate on
   `3b604471` (`gate-vlm-3b6044711.log`, started S36) → PASS → push the fork branch → bump `src/mlx-vlm` to `3b604471` → stack serial gate (Docker up) → push `main` (word). The merge of the fix
   into the fork's `main` (`917eb959`, scratch worktree `$STACK_WORKDIR/scratch-fork-merge`, tests pass on the 0.8.4 base) needs
   the same re-pin and its own fork gate before its push; then remove that worktree.
2. **M87 stage 1 spec** → four-eyes strict: APC lazy compaction (hot → warm only when a new cache needs room) + incremental
   layer-by-layer restore + capacity telemetry (per-request peak reset / sampled active memory, S35-P3); C429 vocabulary
   (hot / warm / cold), C430 configurable `max_hot` (default 2) and warm budget under the 45 GB total.
3. **M86 W4 spec** (priority raised by W1 and W2): V gated to long context — exact verify below a context threshold (≈ 64K–128K),
   bit-identical to X across the agentic range; a fork change + reduced certification. W2's readout
   (`benchmark/results/m86/w2/W2.md`): same-state KL(V‖X) 2.2–4.7e-4 nats on 18 prompts, flat-ish with length, ≈ 7 % of TQ4's own
   drift, rare-row effect — size the threshold with that.
4. **M86 (4) P28 follow-up (GPU):** per-position drafter acceptance on teacher-forced traces (headroom ceiling +17–23 %,
   acceptance falls along a session, S36-P24); only then decide on a head fine-tune.
5. **S35-P25** web search: retest with the OWUI e2e gate's SearXNG self-test.
6. Residuals: the smoke instrument's `IndexError` when the worker vanishes; W2 instrument residuals (in `W2.md`); the fork cold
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
