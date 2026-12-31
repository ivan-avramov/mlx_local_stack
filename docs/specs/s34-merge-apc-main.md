# S34-P8 — one `main`: V (C412) and the APC integration line merged, V carried over to the new forks, pushed

v1.6 (designer, 2026-12-08; v1.6: the fork logs one shrink line per cache layer (`_shrink_cache_entries`; the committed fixture: two retires of 16 lines each), so a retire is a group of lines; v1.5: the restore's size is proven from the shrink log (A2 = A1), the runner's port check counts non-empty output; v1.4: the restore evidence is what the forks record — no INFO restore line exists at either pin (source checked); v1.3: change review r2 Sol P1–P11 adopted (fix round 3), not re-reviewed; v1.2: the instrument's test round — `run --phase`, the APC prefix rule, the roster guard; v1.1 applied design review r1 (Sol P1–P9, GLM F1–F10) once, not re-reviewed; operator: "proceed as you recommend" on S34-P6 call A — (c) spec the merge, then (a)). Four-eyes
strict (the served stack and two qualified lines).

## Goal

`origin/main` (`7a153a991`) and local `main` (`8caecb90e` + docs) diverged at `f51ac1dc7`: origin carries 11 commits of the APC
integration (`docs/specs/apc-stack-main-integration.md`: forks mlx-vlm `2e374e05` → `d6ed7843`, mlx-serve `0555b2fe` → `1c3a69f5`,
`runserver.sh`, its parallel stack gate `bench/stack_suite.py`); local carries 70 commits (M76 stage 4, V shipped with
`tq4_attention: m72_v1` on the old forks, C412). Solving it means: one `main` holding both, whose served configuration —
`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` as V on the new forks, APC off on the shared / daily and benchmark profiles — is
shown to behave as the certified V, gated and pushed; every sha a record cites stays reachable.

## Settled constraints

- (designer) A merge commit of `origin/main` into local `main`, never a rebase or force push: records cite local shas (receipt
  merges, data commits, arm bases). `git merge-tree` on `main` / `origin/main`: no textual conflict.
- (designer) The registry and clients are local `main`'s (V, C412); fork pins and `runserver.sh` are origin's. APC stays off on
  the shared / daily and ordinary benchmark profiles (origin's contract), verified on the live router and worker.
- (C393 precedent, designer; r1 Sol P1–P5, GLM F1–F3, F6–F8, F10) **The V carry-over check, pre-registered here before any
  data.** Two arms, each a stack commit in its own worktree run as it ships: OLD = `8caecb90e` (forks `2e374e05` / `0555b2fe`),
  NEW = the merge commit (forks `d6ed7843` / `1c3a69f5`); quiet box, 140 W AC, order OLD → NEW. One committed script
  (`benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh`) bound to those two commits, exiting nonzero on any problem.
  - **Fixtures (frozen before any arm runs; request bodies + sha256 in `carry-over-s34/requests.json`):** A1 math, A5 long
    context at 30 000 / 120 000 / 500 000 characters (corpus fixed by commit), A7 a tg1 first turn — `--prompts 2`
    (`--max-tokens 1024`, seeded greedy) on a lean router at `MLX_VLM_CACHE_SESSION_MAX=1`; then, at `=2`, two interleaved
    sessions: a same-session continuation after the session went idle (shrink → restore of the full floor) and a streamed
    tool-call → tool-result → assistant replay (fixed messages).
  - **Rule:** for every fixture on both arms: request present (the exact roster, non-empty), decoded text, completion-token
    count and finish reason identical (token ids too when the server returns them; the record names which); repeat controls
    identical. All identical → V's M76 stage 4 certification carries to the new forks (registry note `CERTIFIED M76 stage 4
    2026-12-07; carried to forks d6ed7843 / 1c3a69f5 by S34-P8 (output-identical)`). Any difference → stop: the differing
    fixtures with their first-difference positions go to the operator (rerun the axes on the new stack, or hold the merge);
    nothing is pushed.
  - **Each arm, at entry and exit:** :8000 owned by that worktree's router (config path + sha256 = its `main_models.yaml`);
    worker cmdline `--model` / `--draft-kind` and V's structural flags (`tq4_attention m72_v1`, `attention_policy`,
    `mtp_verify_scan`, `lazy_prompt_embeddings`, `cache_session_shrink`) as the registry; the first manifest's runtime slice
    equal on OLD and NEW for those keys; every APC variable (any `APC_*`, any `*SERIAL_TEXT_APC*`) cleared after `.env` is loaded
    and absent from the router and worker environments (the router's checked before any request); TQ4-route and MTP counters positive (the `m72_13_served_smoke` reader present on both arms, preflight);
    `/health` 200 after the warm-up.
  - **v1.3 (change review r2):** the roster is exact (every registered prompt id, `--prompts` cases per A5 length, each row in its
    phase, no duplicates); `compare` reads digests of the raw response fields (the published copy alone is scrubbed); NEW is
    the approved merge sha exactly; `PYTHONPATH` is refused and each worker's imported fork packages resolve inside its own arm;
    the shrink is attributed to the continuation session, its turn 2 reports `cached_tokens > 0`, and turn 2's output is identical
    OLD vs NEW; the restore's size is proven from the shrink log: the continuation retires twice; each retire logs one
    `Session cache shrink-on-retire: <cls> offset=<n> … (A -> B MiB)` line per cache layer (a group: the lines attributed to that
    retire); the second retire's per-layer A list (in log order, and its sum) equals the first's (the full floor re-reserved on
    every layer) on each arm, and both equal OLD vs NEW; a group of zero lines refuses (the forks log no restore line; the floor is re-applied on write); the worker's effective session limit is checked; the `m72_v1` route counter itself must rise (fallback-only refuses); a stream without its terminal `[DONE]` is a
    transport failure; each phase writes an explicit worker INFO log; lean phases stop only the processes they started (full
    teardown only for the smoke stack); a port's listeners are counted from non-empty `lsof` output (never line endings); the smoke re-checks the APC rule on the launched router before any completion and
    requires a valid assistant completion on cold load and reload.
  - **NEW only, after the comparison:** one bounded daily-path smoke through `runserver.sh` (APC off): both services ready,
    V cold-loads, unloads, reloads, one request; teardown verified (`stack_stop.sh`, :8000 free).
- (designer) One parallel gate: origin's `bench/stack_suite.py` stays; S33-P6's candidate (`fe-s33c`) is retired unless origin's
  misses an S33-P6 acceptance item (identical pass / fail / skip node-id sets over 1 serial + 3 parallel runs, ≤ 45 min, every
  surfaced flake root-caused) — a missing item becomes a follow-up on origin's gate, not a second gate.
- (designer; GLM F5) The registry is the authority: a test that pins the shipped entry to X (`m72_exact`) is stale and is fixed
  test-first on the branch; the registry is never reverted to satisfy a test. (The four F45 / KV-lever tests that name
  `m72_exact` are identical on both lines and pin historical arms; not a merge conflict.)
- (designer; Sol P9) Every commit a record cites that is not an ancestor of the merge (arm commits, e.g. `9615461e4`,
  `c2dc516c0`) is inventoried in the carry-over record; their local refs are kept (never removed). Publishing them as archive
  refs is an operator question, not part of this item.
- (AGENTS) Fork changes, if any are needed, are committed and pushed in the fork before the gitlink moves (push with the
  operator's word: given for this item, "go for push as well for the forks").

## Interfaces (the carry-over instrument; mechanisms free)

- New `benchmark/bench/s34_carry_over.py` (may reuse `benchmark/spikes/m77_served_greedy.py` and `m72_13_served_smoke.py`):
  - `freeze --prompts-file <prompts.json> --corpus-root <dir> --corpus-commit <sha> --out <requests.json>`: every fixture's
    exact request body (messages, sampling, seed, session id, stream flag, turn order) and its sha256; refuses an existing out.
  - `run --requests <requests.json> --arm-worktree <dir> --registry <main_models.yaml> --phase max1|max2 --out <arm.json>` (one
    router per session-max setting; phases accumulate in one arm file): verifies the arm at
    entry (the checks above; refusal rc 2, `REFUSED:`, nothing written), sends every request in order to `127.0.0.1:8000`,
    records per request the decoded text, completion-token count, finish reason, token ids when returned, timings and route
    counters, verifies the arm at exit; transport error → rc 1 (never a partial PASS).
  - `compare <old.json> <new.json> --requests <requests.json>`: rc 0 when every fixture is present on both and identical by the
    rule; rc 3 with each differing fixture and its first-difference position; rc 2 on a roster / request-sha mismatch, an
    empty set, a roster missing any pre-registered fixture kind / length / session, or two arm files of the same stack (equal
    head or fork gitlinks). Token ids returned by one arm only count as a difference (the forks at both pins return none).
- `benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh <old-worktree> <new-worktree>`: lean router per arm (APC opt-ins
  cleared after `.env`), `run`, verified stop, then `compare`; exits with `compare`'s status (never masked).

## Steps

1. Merge in a temporary worktree branch `s34/merge-apc` (from local `main`); run the suites the merge touches (origin's new and
   changed tests, the registry-fact tests, closure / identity tests, `test_local_gate*`); a failure is judged by the rule above.
2. Pairing preflight (Sol P6): the push hook checks an introduced merge commit against its first parent, where both gitlinks
   change — it needs a current-policy mlx-vlm PASS receipt for `d6ed7843` paired with mlx-serve `1c3a69f5`. None is on this box:
   run the mlx-vlm gate (`bench.local_gate run --repo mlx-vlm`) for that pair before the GPU window.
3. Carry-over check (GPU), only after steps 1–2 are green.
4. Fast-forward local `main` to the merge (plus the registry note); the push gate runs explicitly serial (Sol P7: the merged
   gate defaults to parallel workers); push `main` (a fast-forward of `origin/main`). `evidence` pushes on its own (C417),
   never coupled to `main` (Sol P8).
5. S33-P6 retirement assessed from origin's gate with retained per-node outcomes and timings (same sha, 1 serial + 3 parallel);
   unmet S33-P6 items recorded as follow-ups on origin's gate.

## Acceptance criteria

1. The merge commit's parents are local `main` and `origin/main` `7a153a991`; its tree = `git merge-tree` result + only the
   step-1 fixes and the registry note.
2. Live check on NEW: router / worker cmdline name the merged worktree, `--model` / `--draft-kind` as the registry, APC off, KV
   TQ4 with `tq4_attention` `m72_v1`.
3. The carry-over record (`benchmark/results/m76/carry-over-s34/`) holds both arms' outputs, the comparison and the pins; the
   rule above applied as written.
4. Gate PASS on the pushed sha.

## Non-goals

APC on for any profile; W1–W4; the S33-P17 scrub fix (separate). Follow-up (GLM F9): origin's APC engagement acceptance
(its spec, validation step 3) is not run on the merged stack; no APC-on profile ships before it runs there.
