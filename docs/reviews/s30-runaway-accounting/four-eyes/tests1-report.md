I wrote 105 tests; 69 pass on the baseline and 36 fail. All 36 failures are the new behaviour the spec asks for. Nothing is committed, and I didn't touch `src/*`, docker or port 8000.

The command was `cd benchmark && ../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line bench/tests/s30c_frozen`, giving `36 failed, 69 passed`.

## Files
All files are in `benchmark/bench/tests/s30c_frozen/`:
- `__init__.py`
- `support.py`: fixture loaders, builders for the probe replay and the worker-log window, the chain seam, and the interface assumptions A1–A4.
- `make_fixtures.py`: provenance only, not collected. It shows how the fixtures were minimised.
- `fixtures/rust_react_events.jsonl`, `fixtures/rust_react_export.json`, `fixtures/worker_log_window.log`: the real records, minimised and scrubbed. A grep for home paths, username, hostname and email finds nothing.
- `test_probe_candidate.py`, `test_server_record.py`, `test_chain_promotion.py`, `test_consumers.py`

## Tests and baseline outcomes
**`test_probe_candidate.py`** (criteria 1, 3, 6): 6 fail, 35 pass.
- **Fail, class (a)/(c):**
  - the real events end in a candidate instead of `TransportAbort("error event / Step.Failed")`;
  - the candidate is not a scored outcome and not yet `tool_call_runaway`;
  - the candidate is marked as a runaway candidate;
  - export reconciliation accepts the failed live message without usage;
  - the errored `write {}` is not charged as an eighth identical call (baseline: `max_identical_run_live` is 8, expected 7);
  - a runaway step adds no tool call to the gate.
- **Pass, class (b), guarding against over-accepting:**
  - 8 deviating error events (other body, extra field, prefix body, non-200, status missing, other type, transport type, unknown type);
  - 4 other exit codes;
  - 3 second error events;
  - an extra `step_finish`;
  - a non-errored or non-empty tool part;
  - an export final message without an error;
  - 7 kill outcomes keeping precedence, and a gate-decided `looping` staying primary;
  - `context_overflow` and `client_inactivity` unchanged;
  - 5 `classify_error` mappings unchanged;
  - a second error still reaches the arm as `dropped_stream`.

**`test_server_record.py`**: all 13 pass, class (b). They check three things on the real window with the baseline's own parsers:
- the queued hex id equals the telemetry decimal uid (4680625152);
- there is exactly one failure line with the registered text;
- the interval is 500.
They also confirm that all 10 generated window variants parse, so a discard is never a parse error.

**`test_chain_promotion.py`** (criteria 1, 2, 3, 4, 6): 25 fail, 15 pass.
- **Fail:** these fail on the baseline only because it raises `ChainAbort` on the unknown stamp cause, so they can't yet distinguish a wrong implementation from a missing one.
  - promotion of the real window (generated and unmodified fixture);
  - persisted T, M and I are the recorded values, with M the queued value and not the 102400 policy constant;
  - the T ≥ M − I boundary, 7 cases, including a recorded interval of 100 and 2000;
  - criterion 2: 7 no-proof windows (T low, T at the boundary minus one, no correlated request, two open requests, no failure line, window withheld, empty window), each with its own test for "one item rerun" and its own test for "second fault → `harness_fault_dnf`"; <!-- allow-shorthand: "low" is the English word -->
  - a repeated failure line;
  - never a leg abort for an absent proof;
  - a promoted row does not count toward `MAX_P426_DNF`.
- **Pass, class (b):** 5 systemic aborts still abort, 3 typed harness-fault stamps keep their route, 4 generic DNF causes still go through `p426_dnf_eligible`, the DNF limit still aborts a generic DNF, and a non-p426 policy handles the candidate like `server_error`.

**`test_consumers.py`**: 3 fail, 5 pass.
- **Fail:** the tax names the kind (`TAX_CATEGORIES` has no `tool_call_runaway`), reads it by kind or by flag, and counts it in the union.
- **Pass:** the strict-fail and by-kind tests pass on the baseline because `_arm_quality` already counts any `nonconv_kind`. They are class (b) and guard the invariant.

## Ambiguous or untestable
- **P1. Chain seam is invented.** The spec names no interface for candidate → promotion, so `support.py` assumes four things:
  - A1: the stamp cause `tool_call_runaway_candidate`, carrying `candidate={slot,item,grade,client}`.
  - A2: the hooks method `server_record(slot, rindex) -> {window, env}`.
  - A3: the promoted record is found by value, a dict with `kind` or `nonconv_kind` equal to `tool_call_runaway` that holds T, M, I and the request id.
  - A4: the return values of `handle_incomplete`.
  The implementer can't edit the tests, so please confirm or rename these before handing over.
- **P2. Probe candidate is checked loosely.** I only assert that `reconcile` doesn't abort, that no scored flag is raised, and that "runaway" appears somewhere in the result or gate. A fixed candidate field name would let me tighten this.
- **P3. Criterion 5 not written.** It needs the real engine and a model server, which this brief forbids.
- **P4. Criterion 6 is only met at chain level.** The spec doesn't say how a non-p426 consumer receives the candidate, so I tested the non-p426 chain policies. The probe default accepts the candidate for every caller; if you intend opt-in, my default-argument probe tests would need adjusting.
- **P5. B8-A8 per-item kinds reader not found.** I couldn't locate it by kind name, so I covered the signals' per-item kinds and the tax instead.
- **P6. "I unknown" not tested.** It needs the unnamed receipt-env seam. I tested a recorded interval of 100 and 2000, and `env={}` falling back to the default 500.
- **P7. Two vacuous baseline passes.** The kill-precedence and gate-decided `looping` tests pass on the baseline because it aborts anyway. They only bite if the implementation accepts the candidate over a kill.
- **P8. "Exactly one error event" is stricter than the baseline's tolerance.** I treat a second error event of any kind as a deviation, including the post-signal aborted shapes. Say if you want that relaxed.
