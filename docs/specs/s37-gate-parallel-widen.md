# C432 — widen the stack gate's parallel lane (push gate ≤ 45 min, outcomes identical to serial)

Version 0.3.1 (2026-12-10, designer, S37; v0.3 + the four-eyes step-back research's additions, marked [SB], not re-reviewed; v0.3: design review round 1 of 3 applied — Sol / GLM / Sonnet, ledger
`$STACK_WORKDIR/reviews/s37/gate-widen-r1/ledger.md`; four-eyes STRICT — it changes the push gate). Authority: C432 (operator: "yes,
lets do the widening"), S35-P5, S33-P6 (acceptance 1 identical outcomes, acceptance 2 ≤ 45 min), S34-P8 (Sol P7: the push gate runs
serial today).

## Goal

The push gate gives the same verdict, test by test, as today's serial run, in ≤ 45 min wall on this box instead of ≈ 3.3 h, and never
runs a test concurrently with another that shares host state.

## Today (measured)

- `bench/stack_suite.py`: a parallel lane only for six allowlisted files (`CPU_FILES`), `MAX_WORKERS = 4`, single-digit override,
  default 2 when `MLX_STACK_GATE_WORKERS` is unset; the gate's pytest step does not set it (the count is inherited from the caller's
  environment). Worker budget from `hw.perflevel0.physicalcpu` only (6 "Super" cores; the box has 6 Super + 12 Performance, no
  efficiency cluster, 128 GB).
- Serial suite ≈ 11 700 s of test time over ≈ 700 modules / 22 000 tests (JUnit of the failed gate `7b06ea415`); top 25 modules
  ≈ 40 %; largest 735 s. **The Docker-lane cost is not measured:** in that JUnit the daemon had stopped and the Docker modules failed
  fast. PASS gates keep no JUnit.
- The policy digest hashes `local_gate.py` for every repository (a stack-only change to it invalidates both forks' receipts); the
  failure artifacts keep worker manifests `gw0`–`gw3` only; a failing parallel lane aborts before the serial lane runs; the forwarded
  reports are compared without the skip reason.

## Step 0 — measure before building (no code change to the gate)

One serial run of the full suite at a fixed stack commit, Docker up, quiet box, in a clone like the gate's, keeping the JUnit (per
test times) and the serial manifest. From it: per-module and per-test seconds incl. the Docker modules, the gate's own overhead
(clone, venv, collection), and the candidate classification table. Budget: `overhead + serial-lane seconds + slowest worker`, with the
parallel lane at N workers and the largest unsplit module as the per-worker floor. **If the measured floor exceeds 45 min with lanes
that never overlap, the designer brings the number and the options to the operator before implementation.** This run is also AC1's
serial reference.

## Design (intent; mechanisms are the implementer's unless a consumer depends on them)

1. **Lanes:** two lanes, run one after the other, never overlapping: the parallel lane (xdist, `--dist=loadfile`, a module never
   split unless it is explicitly marked splittable and binds the measured schedule) and the serial lane (one process, today's order).
   Both always run to completion; test failures are outcomes, not aborts. [SB] The lane plan is checked against the canonical
   collection (collection skips included): every selected item in exactly one lane; the order within a file and the relative order
   of the serial lane's items as in today's run. Collection itself is audited for host access (every worker collects).
2. **Membership by approval:** a module enters the parallel lane only by an explicit, current approval; everything else is serial
   (unclassified = serial, C432). An approval is bound to a content hash of the module and its transitive in-repo imports (test
   helpers, fixtures, `bench.*` modules, scripts it runs); a changed hash makes the approval stale → serial, reported. The six
   `CPU_FILES` seed the approvals. A source scan (Docker client / `docker` / `ps` / `lsof` / `pgrep` / `launchctl` / `git config
   --global` / `os.kill` / `psutil`, literal ports, `STACK_WORKDIR` / `HOME` / `XDG_*` / HF-cache paths, real-time elapsed
   assertions) proposes candidates; it never approves.
3. **Serial classes** (each serial module records its reason): (a) Docker (daemon-wide grader guard); (b) a *test* that scans or
   signals host processes (the conftest's session-end orphan sweep is not a test and is excluded by name), or starts a child in a
   new session / detached (a process group does not contain it) [SB]; (c) fixed host ports unless
   the module takes a per-worker port by a recorded allocation; (d) any access, read or write, to shared host paths — `$STACK_WORKDIR`
   outside the test's temp tree, the gate lock / `RUNNING`, global git config, the HF cache, launchd / OrbStack; (e) assertions on real
   elapsed time (not on `FrozenClock` / fake clocks); (f) a module found order- or process-state-dependent in qualification (item 7)
   until fixed.
4. **Fences (run-time isolation, inherited by children):** parallel workers run with a private per-worker `STACK_WORKDIR` under their
   basetemp, `DOCKER_HOST` pointing at a socket that refuses, a PATH shim that refuses `docker` / `ps` / `lsof` / `pgrep` with a
   recognisable error, and an in-process guard that fails a bind / connect to a fixed host port. Serial modules are excluded before
   worker import. A fence hit fails the test; it is the evidence that an approval was wrong.
5. **Workers:** the count is chosen from a measured sweep (two or three counts on one commit: wall time, box memory pressure and
   swap, not per-worker RSS alone), then fixed in configuration; the gate's step sets it explicitly; never inherited.
6. **Outcome verification:** per node: setup / call / teardown outcome, xfail, strict and non-strict XPASS kept distinct [SB],
   normalised skip reason (file:line prefix stripped).
   Crashes, collection errors, missing or duplicate reports = an incomplete-run FAIL, distinct from test failures. Diagnostics are kept
   for every worker id and every lane.
7. **Processes:** the gate runs pytest in its own process group / session; before releasing the lock it sweeps every surviving
   descendant and records it in the receipt.
8. **Receipt and policy:** a PASS keeps its evidence too (the per-module lane / worker / outcome manifest, receipt-linked) [SB]; the
   receipt records the executed runner's hash (the clone's), observed worker count, the classification
   hash (module → lane + reason), per-lane wall time, serial-lane seconds with a warning above a configured threshold (never a refusal),
   and the fence configuration. A widened PASS requires that evidence; a serial run remains a valid reference. Stack-only policy inputs
   stay out of the fork digests where the code allows; if `local_gate.py` itself must change, both forks are re-gated once at their
   current pins and the receipts recorded.
9. **Docker continuity (S36-P28):** the daemon (the grader's endpoint) is probed at the gate's start (unreachable → refuse), before and
   after each Docker-lane module, and at the end; outage windows go into the receipt; a failure is attributed to an outage only when
   the probes bracket it, else "unknown". Never a PASS, never a retry.

**Scope of "identical" (the operator's C432 constraint, as this spec reads it):** identical outcomes are proven on the
qualification commits (AC1–AC5) and kept for later commits by the content-bound approvals (Design 2: a change to a module or its
imports sends it back to serial) and the fences (Design 4). A finite comparison cannot prove it for every future commit; a change
that crosses the boundary without touching an approved module's hash (e.g. host state a test starts to need) is caught by a fence
or not at all [SB, step-back research P8 / P10].

## Acceptance (four-eyes strict)

- AC1 identical outcomes: serial reference (Step 0) vs three parallel runs at the fixed N on the same commit and inputs: same node-id
  set, same per-node outcome (setup / call / teardown, xfail, normalised skip reason), same verdict.
- AC2 wall ≤ 45 min for the push gate (`ps -o etime`), Docker up, or the Step 0 floor escalated to the operator.
- AC3 zero flakes: the three runs identical to each other; plus one order-perturbed run (module order shuffled, seed recorded) and one
  oversubscribed run (≈ 1.5 × N) identical in outcomes; any variance root-caused and fixed, never retried away.
- AC4 isolation: each fence trips on a planted violation in a parallel module (Docker socket, `ps` via a subprocess child, fixed-port
  bind, a write and a read under the real `$STACK_WORKDIR`); a stale approval (helper changed) runs serial.
- AC5 red-run parity: planted failures in both lanes and a planted skip-reason change are all reported, exactly as the serial run
  reports them; a killed worker gives an incomplete-run FAIL with its diagnostics kept and its children swept.
- AC6 Docker: unreachable at start refuses; an outage injected mid-run and recovered before the end is recorded with its window.
- AC7 timing validity: AC2 runs on a quiet box (no leg, spike or other suite beside), start state logged.

## Cost and order

Step 0 ≈ 3.5 h CPU (no build; next quiet slot). Classification + build + tests (four-eyes strict) ≈ 1 day CPU. Validation: sweep
2–3 runs + 3 + 2 runs at ≤ 45 min each. No GPU. Never beside a leg.

## Non-goals

Changing what the suite tests; parallelising Docker-grader tests; the fork repositories' gates; overlapping the two lanes (a later
step only if Step 0 shows it necessary and the operator agrees).
