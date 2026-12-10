# C432 — widen the stack gate's parallel lane (push gate ≤ 45 min, outcomes identical to serial)

Version 0.2 (2026-12-10, designer, S37; v0.1 S36 + the S37 problem-review amendments 3 and 6; for design review round 1 of 3; four-eyes STRICT — it changes the push gate). Authority: C432
(operator: "yes, lets do the widening"), S35-P5 (the follow-up: widen by S33-P6's method when gate wall time blocks work —
S36 ran three ≈ 3 h serial gates on the critical path), S33-P6 (acceptance 1 identical outcomes, acceptance 2 ≤ 45 min),
S34-P8 (Sol P7: the push gate runs serial today, `MLX_STACK_GATE_WORKERS=1`).

## Goal

The push gate gives the same verdict, test by test, as today's serial run, in ≤ 45 min wall on this box instead of ≈ 3 h, and
never runs two tests concurrently that share host state.

## Today (measured)

- `bench/stack_suite.py`: a parallel lane only for six allowlisted CPU-bound files (`CPU_FILES`), `MAX_WORKERS = 4`, default 2;
  the push gate forces 1 (serial). The serial suite is ≈ 10 800–11 700 s of test time (JUnit of gates `d2cdae8bb`, `7b06ea415`:
  682–708 modules, 21 657–22 260 tests); the PASS gates keep no JUnit.
- Shape: a long tail — the top 25 modules hold 40 % of the time; the largest single module 735 s
  (`s32_arm_refresh/test_refresh_freeze`), then 375 s, 378 s, ≈ 280 s ×3. Docker-grader modules (`test_tg2_grade*`,
  `s26_frozen/test_s26_gradle_home`, `s29c_frozen/test_s29c_t1_docker`, …) ≈ 1 500–2 000 s, serial by necessity (the grader
  guard is daemon-wide).
- Ceiling estimate: serial lane ≈ 2 000 s + the rest ≈ 9 000 s over N workers; at N = 8 ≈ 1 100 s + 2 000 s ≈ 52 min if the two
  lanes run one after the other, ≈ 35 min if the serial lane runs beside the parallel workers (it must then share no state with
  them either). The largest module (735 s) bounds per-module distribution; per-test distribution (`--dist load`) or splitting
  that module removes the bound.

## Design (intent; mechanisms left to the implementer unless a consumer depends on them)

1. **Invert the lane:** every test module runs in the parallel lane unless it is classified serial. Serial classes, each with
   its reason recorded where the module declares it: (a) Docker (daemon-wide grader guard, containers, images); (b) host
   process scans / `real_process_scan`, PID-ownership checks of real processes; (c) fixed host ports (e.g. fake routers on
   127.0.0.1:8000) unless the module takes a per-worker port; (d) shared host state — `$STACK_WORKDIR` outside the pytest temp
   tree, the gate lock / `RUNNING`, global git config, the HF cache in write mode, launchd / OrbStack; (e) wall-clock
   assertions sensitive to CPU contention.
2. **Fail closed:** a module with no classification is serial; a source scan (imports of the Docker client / `subprocess`
   calls to `docker`, `ps`, `lsof`, `pgrep`; literal ports; writes under `STACK_WORKDIR`) flags candidates, and a flagged module
   cannot be parallel without an explicit, reasoned exemption. The classification is data the receipt records.
3. **Workers:** today's budget reads only `hw.perflevel0.physicalcpu` (6 on this box: the "Super" cluster) and caps at
   `MAX_WORKERS = 4` with a single-digit override; the box has 6 Super + 12 Performance cores and no efficiency cluster. The
   budget counts every non-efficiency core (the levels' `hw.perflevelN.name`), capped by memory (each worker's peak RSS measured
   in the validation runs); the worker count is chosen from a measured sweep (e.g. N = 8 / 12 / 16 on one commit, wall time and
   peak RSS each), never derived from one cluster; the push gate sets its count explicitly and records it.
4. **Lanes:** the serial lane runs alone (before or after the parallel lane) unless validation shows it shares nothing with the
   parallel lane; then beside it. Never two serial-lane modules at once.
5. **Receipt:** worker count, lane membership (sha of the classification), and per-lane wall time go into the receipt; the
   policy digest changes, so old receipts do not certify the new gate.
6. **Host prerequisites recorded (S36-P28):** the Docker daemon's reachability is checked and recorded at the gate's start, at
   the start of the Docker lane and at the gate's end. Unreachable at start refuses the gate (nothing runs); lost during the run
   keeps the verdict FAIL and names the cause in the receipt ("Docker lost between t1 and t2"), so an environmental loss reads as
   one line instead of dozens of test failures. Never a PASS, never a retry.

## Acceptance (four-eyes strict)

- AC1 identical outcomes: on one stack commit, serial and parallel runs produce the same node-id set, the same outcome per node
  (pass / fail / skip with the same skip reason), and the same verdict — three parallel runs, each identical to the serial run.
- AC2 wall time ≤ 45 min for the push gate on this box (recorded from `ps -o etime`), Docker up.
- AC3 zero flakes: the three parallel runs are identical to each other; any variance is root-caused, never retried away.
- AC4 isolation proven: an instrumented run shows no two serial-class tests overlapping in time and no parallel-lane test
  touching a serial-class resource (Docker socket, fixed ports, `$STACK_WORKDIR`); a planted violation (a parallel-marked module
  that opens the Docker socket) is caught.
- AC5 a known positive: a deliberately failing test in a parallel module fails the gate exactly as in serial (no lost failure on a
  worker crash: `--max-worker-restart=0` and worker / collection errors block, as today).
- AC6 Docker loss: a planted daemon-unreachable condition at start refuses; one injected mid-run reads FAIL with the named cause.
- AC7 timing validity: the AC2 runs run on a quiet box (no leg, spike or other suite beside them; start state logged).

## Cost and order

Measure (from the next failing or instrumented run: per-test times, peak RSS per worker) and classify ≈ ½ day CPU; implement +
tests via four-eyes strict ≈ ½ day; validation: one serial + three parallel runs ≈ 3 h + 3 × ≤ 45 min. No GPU. Session 37,
first, before the M87 stage 1 spec (every later item goes through gates). Never beside a leg.

## Non-goals

Changing what the suite tests; parallelising Docker-grader tests; the fork repositories' gates (a follow-up once this lands).
