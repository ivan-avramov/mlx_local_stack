# S33-P6 — a parallel stack gate (spec v1.1, 2026-12-04)

Status: DRAFT, not approved for build. Build window: the first idle slot after the end-of-stage-4 push. Never mid-stage: the gate
source is in the policy digest (`local_gate.policy_digest`), so any change makes every existing receipt non-current for later v8s.
Four-eyes light (strict if a guard's semantics change).

## Goal

The stack gate (`bench.local_gate run --repo stack`) runs `bench/tests/` in one pytest process: ≈ 20 400 tests, ≈ 2.5 h, while the
box (18 cores) idles and the GPU waits for the receipt. Cut its wall time to ≤ 45 min with the same verdict semantics.

## Measured (2026-12-04, the interrupted `37da99ce4` run, 11 062 tests / 5 027 s of test time)

| module group | s | tests |
|---|---|---|
| `s32_arm_refresh` | 1473 | 181 |
| `bench/tests` (top level) | 823 | 5513 |
| `s26_frozen` | 426 | 202 |
| `s32_part2` | 358 | 560 |
| `p613s4` / `p613s2` / `p613s3` | 329 / 316 / 260 | 112 / 389 / 140 |
| `s29c_frozen` / `s30d_frozen` / `s31d_frozen` | 264 / 245 / 179 | 720 / 755 / 187 |

The other half of the suite is unmeasured; step 0 measures it.

## Invariants

1. The receipt verdict means what it means today: PASS iff every collected test passed or is in the skips baseline, for the exact
   sha, in a disposable clone; FAIL keeps the full output and one merged JUnit file.
2. Zero flakes (memory `zero-flakes`): a test whose outcome depends on the worker it ran on, its order or its neighbours is a defect,
   root-caused and fixed; never retried, never quarantined silently.
3. Daemon-wide resources stay serialized: at most one docker-using suite at a time (the tg2 grader guard); tests sharing a
   machine-global path, port or lock run in one worker or are fixed to use their own.
4. No test writes into the repo or `$STACK_WORKDIR` outside its own tmp (module-scope hard-link worlds included: S33-P1).
5. The busy checks, the `RUNNING` lock and the box-quiet rule are unchanged: the gate still never runs beside a leg.
6. The worker count is resolved per machine (step 1) and recorded in the receipt with its source; the policy digest covers the
   rule (it is gate source), never the resolved number, so one sha gates to one digest on any box.

## Steps

0. Measure the full suite per module from one complete serial JUnit (this gate's, `71c532ca0`). Profile `s32_arm_refresh`
   (29 % of the measured half): if one fixture dominates (clone / venv build), fix it first. That fix alone may cut ≥ 20 min with
   no parallelism.
1. Add `pytest-xdist` to `benchmark/requirements-bench.lock`; the gate's pytest step gains `-n <N> --dist loadfile` (a module stays on
   one worker: module-scope fixtures keep working). `N = max(1, min(perf_cores, mem_gib // 4))` (S33-P7, operator):
   `perf_cores` = `sysctl -n hw.perflevel0.physicalcpu` (Apple silicon), else the physical core count, else 1; `mem_gib` =
   physical RAM. Unreadable values never fail the gate (the bound falls back to 1). This box: 6. A `--workers` override exists for
   the acceptance timing only and is recorded; a receipt made with it is not a PASS for push.
2. Mark the tests that must stay serial (docker, global ports / paths, the load-sensitive ones of M68 / P503 / S32-P19), and run them
   in a serial pass after the parallel pass, both into the one JUnit.
3. Collect-only parity: the parallel run collects exactly the serial run's node ids (the receipt records both counts; a mismatch
   is a FAIL).

## Acceptance (pre-registered)

1. On one sha: the serial gate and the parallel gate produce the same set of passed / failed / skipped node ids. Run the
   parallel gate 3× and the serial gate once; the passed / failed / skipped sets are identical across all four runs.
2. Parallel wall time ≤ 45 min (from the receipt's `started` / `ended`) on a quiet box, at the resolved N; N = 4 / 6 / 8 timed
   once each via the override: the resolved N is within 10 % of the fastest, else the rule is revisited.
3. Known positives: a test injected to fail fails the parallel gate (and names itself); a test that writes a shared global path,
   run on two workers, is caught by step 2's marking or by a new guard test.
4. Every flake surfaced by acceptance 1 is root-caused and fixed before the build is accepted (no rerun-to-pass).
5. The receipt records N, its source values and the distribution mode; `policy_digest` is identical for one sha across N;
   `check` refuses a receipt under the old digest exactly as today. Unit tests: resolution with each source missing, and the
   memory bound binding.

## Non-goals

Fewer tests; test selection by change; parallel `mlx-vlm` / `mlx-serve` gates (later, same method); running beside legs.
