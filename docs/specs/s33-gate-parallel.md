# S33-P6 — a parallel stack gate (spec v1.3, 2026-12-04)

Status: four-eyes light; write phase approved (operator, S33-P8: "go ahead and write it in a worktree"). Nothing of this build
runs tests while a gate or a leg runs. Validation (acceptance 1–2) needs ≈ 3 h of quiet box: the end-of-stage-4 gate is the serial
baseline. Merge only after acceptance; never mid-stage once a stage's receipts are bound (the gate source is in the policy digest).

## Goal

The stack gate (`bench.local_gate run --repo stack`) runs `bench/tests/` in one pytest process: ≈ 20 400 tests, ≈ 2.5 h, while the
box (18 cores, 6 performance) idles and the GPU waits for the receipt. Solving it means: the stack gate's wall time on this box
is ≤ 45 min, and its PASS / FAIL means exactly what the serial gate's means.

## Scope

`benchmark/bench/local_gate.py` (the stack repo's steps, the run, the receipt, the CLI), `benchmark/bench/tests/conftest.py` (the
new marker), the serial-test markings, new tests. Not: the `mlx-vlm` / `mlx-serve` gates, `check` / pre-push logic beyond what
acceptance 5 states, any test's behaviour beyond what a marking or a shared-resource fix needs.

## Settled constraints (designer unless marked)

1. Verdict semantics unchanged (receipt PASS iff every collected test passed or is in the skips baseline, exact sha, disposable
   clone; FAIL keeps the failing step's output and ONE JUnit file holding every testcase).
2. Zero flakes: no retry, no rerun-to-pass, no silent quarantine.
3. At most one docker-using test runs at a time; docker-marked tests run in the serial pass.
4. Busy checks, the `RUNNING` lock and the box-quiet rule unchanged.
5. Worker count (operator, S33-P7): `N = max(1, min(perf_cores, mem_gib // 4))`; `perf_cores` = `sysctl -n
   hw.perflevel0.physicalcpu`, else the physical core count (`sysctl -n hw.physicalcpu` / `os.cpu_count()`), else 1; `mem_gib`
   = `sysctl -n hw.memsize` // 2**30, else unbounded. Unreadable values never fail the gate.
6. The policy digest covers the rule (gate source), never the resolved N.
7. `pytest-xdist` and its dependencies (`execnet`) are installed by the gate into the scratch venv at versions pinned in the
   gate source (as `FORK_EXTRAS` for `mlx-vlm`), never via the stack lock: a gated commit stays free of lock changes (S32-P24
   rule (b)).
8. (research P1) No worker restart (`--max-worker-restart 0`). A worker's session-level failure — a crash, or a session-end hook
   that fails the session (the conftest's leaked-shell check sets the session's exit status) — blocks PASS, whatever the
   controller's exit code; mechanism free (e.g. the hook reports an error the controller sees, or each worker records its
   session result and the gate reads them).
9. (research P1) The serial lane holds: `docker`-marked tests, `real_process_scan` tests (they scan real processes beyond their
   own family, so other workers are visible to them), and `gate_serial`-marked ones.
10. (research P4) Completeness: every node id of the full, unfiltered collection at the sha has exactly one outcome across both
   lanes; a collection error, a missing or duplicate outcome, or a failed lane / worker blocks PASS. The skip-baseline rules
   apply to the combined result unchanged.

## Supported conditions

macOS on Apple silicon (this box), Python 3.12, `uv` with network or its cache; Linux / Intel only for N's fallback. The suite
as it is at the gated sha, plus the `gate_serial` markings this build adds.

## Interfaces

- `resolve_workers(read=<sysctl reader>, cpu_count=os.cpu_count) -> (n: int, sources: dict)`; `sources` holds every value read
  (`perf_cores`, `physical_cores`, `mem_gib`, each int or None) and `rule` (the formula text).
- `GATE_XDIST = ("pytest-xdist==<x.y.z>", "execnet==<a.b.c>")`, installed by a new stack step `gate-extras` after `venv-sync`.
- Stack steps after `imports`: `collect` (`pytest --collect-only -q -p no:cacheprovider bench/tests/` → the collected node ids),
  `pytest-parallel` (`-n N --dist loadfile --max-worker-restart 0`, the non-serial lane, its own JUnit), `pytest-serial` (the
  serial lane: constraint 9, its own JUnit). The lane split is by marker and fixture use, decided at collection (a conftest
  hook may move `real_process_scan` users into the serial lane). After both: one merged `.gate-junit.xml` (every testcase of both); the existing
  skip-baseline logic reads it unchanged.
- Collect parity: the merged JUnit's testcase ids equal the collected ids (`nodeid_to_junit`), each exactly once; else a problem
  naming the difference.
- `--workers K` (CLI, `run` only): overrides N, recorded as `workers_override`; such a receipt's verdict is `PASS_TIMING_ONLY`
  when it would be PASS (every consumer requires `"PASS"`, so none accepts it).
- Receipt adds: `workers` (resolved or override), `workers_sources`, `dist` (`"loadfile"`), `collected` (count), and per pass
  `tests` / `seconds` in its step entry.
- Marker `gate_serial` registered in `bench/tests/conftest.py` (description: shares a machine-global resource or is
  load-sensitive; runs in the gate's serial pass).

Success path: busy-free box → clone … `imports` → `collect` (20 4xx ids) → parallel pass rc 0 → serial pass rc 0 → merged JUnit ids
== collected → skip baseline holds → PASS, `workers` 6, `workers_sources` {perf_cores 6, …}.
Failure path: a test fails on one worker → that pass rc ≠ 0 → problem `pytest-parallel: rc 1`, the merged JUnit and the pass's
output kept → FAIL; a test missing from both JUnits (e.g. a worker crash) → collect-parity problem → FAIL.

## Steps

0. From the first complete serial JUnit (the `71c532ca0` gate's), the per-module times; profile `s32_arm_refresh` (1 473 s of the
   measured 5 027 s half). A dominant fixture is fixed first if its fix is test-only and behaviour-preserving.
1. The interfaces above.
2. `gate_serial` markings: docker-marked tests (already `docker`), and every test this build's validation shows to depend on a
   machine-global resource or load; each marking carries its reason in a comment.

## Acceptance (pre-registered)

1. One sha, the same pushed base and docker setup, quiet box: 1 serial gate (today's code path) and 3 parallel gates (two at the
   resolved N, one at another N, so the order and the co-scheduling vary): identical passed / failed / skipped node-id sets
   across all four.
2. Parallel wall time ≤ 45 min at the resolved N; N = 3 / 4 / 6 / 8 timed once each via `--workers` (3: research P1's
   proposed fixed cap): the resolved N within 10 % of the fastest and its outcomes identical to the others', else the rule goes
   back to the operator.
3. Known positives: a test made to fail fails the parallel gate and is named; a worker crash (a test that kills its own worker)
   fails PASS; a test that passes but leaves a login shell for the session-end check fails PASS; a docker-marked or
   `real_process_scan` test never runs in the parallel lane; a missing or duplicated outcome fails PASS.
4. Every flake surfaced by acceptance 1 is root-caused and fixed (test or marking), then acceptance 1 re-runs.
5. `policy_digest` identical across N for one sha; `pass_receipt` / `has_pass` / the v8's receipt binding never accept a
   `PASS_TIMING_ONLY` receipt; `check` refuses a receipt under the old digest as today.
6. Unit tests (mocked, no pytest subprocess): resolution with each source missing / unreadable / zero, the memory bound binding,
   the step list, JUnit merge, collect parity (missing, extra, duplicate ids).

## Non-goals

Fewer tests; selection by change; the `mlx-vlm` / `mlx-serve` gates (later, same method); running beside legs; retry logic.

## Open questions

1. xdist's `--junitxml` under `-n` writes one file from the controller — trusted as is, or each worker's own merged by the gate?
   Rec: the controller's (xdist's documented behaviour), with collect parity as the backstop.
2. If step 0's fixture fix makes the serial gate ≤ 60 min, is the parallel build still worth its validation cost? Rec: yes, the
   ≈ 1 h → ≈ 20 min saving recurs on every gate.

## Step-back (research by GPT-6.2 Sol High, `$STACK_WORKDIR/fe-s33c/research/`; designer's dispositions at Go)

- P1 fixed cap of 3 instead of per-machine N: **declined** (operator's S33-P7 rule kept); N = 3 added to acceptance 2's timing; the
  rest of P1 **adopted** (constraints 8, 9; acceptance 3).
- P2 deterministic file shards in plain pytest processes: **declined for now**, the fallback if constraint 8 cannot be met with
  xdist.
- P3 fixture speed-ups in one serial process: kept as step 0 (≈ 18 % at most on the measured half), not instead.
- P4 completeness by node id: **adopted** (constraint 10).
