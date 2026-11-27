# Second delivery: S30 / C397, candidate review

**Verdict: fix then merge.** Criteria 1–4 and 6 hold by my checks, with two caveats noted below. Two findings need a fix or an explicit acceptance before merge.

## 1. Setup
- **Freeze:** my test directory is unchanged since the freeze. File mtimes are all at or before my last edit (20:26:08 local).
- **Added:** only `test_three_runaways.py`.
- **Baseline suite run:** I could not run the suites on the baseline. Reverse-applying needs a second worktree, which writes to the shared `.git`. I compare against the implementer's recorded baseline, which is their report and not my own run.

## 2. Frozen tests on the candidate: 34 failed, 71 passed (105 tests)

| | Baseline | Candidate |
|---|---|---|
| Failed | 36 | 34 |
| Passed | 69 | 71 |

The two tests that changed from fail to pass are the tax tests that read the kind or the flag.

**(a), a violation of the specification: none.**

**(b), the test only pins my invented seam; the behaviour is met another way.**

| Group | Tests | Behaviour the test meant | How the candidate meets it |
|---|---|---|---|
| Probe | 6 | The registered shape ends in a candidate, not an abort | `reconcile` has the default `runaway_candidate=False` and the arm passes `self.p426`. |
| Chain | 25 | Promotion, the T ≥ M − I boundary, criterion 2 (rerun, then `harness_fault_dnf`), DNF limit | Promotion happens at the done barrier from a sealed item record, not from my stamp-and-hooks seam. |
| Tax | 1 | The tax names the kind | `TAX_CATEGORIES` is unchanged. The key is added only when an item has it. |

- **Probe, 6 tests.** My assumption A1 was default-on acceptance. With `runaway_candidate=True` I confirmed the behaviour:
  - no abort;
  - the flag is `tool_call_runaway_candidate`, which is a kind the gate ranks and never a kill outcome;
  - usage is charged for one live message only;
  - the loop counter is 7 after seven identical `write` calls, so the errored part is not charged;
  - `tool_events` is `['read']`.

  One test, "not a scored outcome", fails even with the flag, because my set of scored outcomes is built from `PRECEDENCE`, which the candidate extended. That is also my test's assumption.
- **Chain, 25 tests.** They pin my assumptions A1 (the stamp cause) and A2 (`hooks.server_record`). I verified the behaviours another way:
  - **Ad hoc `runaway_proof` over my window variants** (not committed):
    - proven: the real fixture, T=101900 (exactly M−I), T=102400, I=2000 at T=100400, I=100 at T=102300, and M=50000 with T=49600 (M is the queued value);
    - refused: T=101899 and T=60000, a recorded I=2000 at T=100399, I=100 at T=101500, I unknown, an uncorrelated uid, two open requests, no failure line, an empty window, and a repeated failure line.
  - **`test_three_runaways.py`:** promotion at the done barrier works.
  - **Not verified by me:** the discard-and-rerun route (hook returns `harness_fault`, the second fault becomes `harness_fault_dnf`). I did not exercise it through the chain.
- **Tax, 1 test.** The tax test that fails is the one asserting `S.KIND in TAX_CATEGORIES`. The other two tax tests now pass.

**Still passing on the candidate (the non-seam tests):**
- all 13 server-record tests;
- every "deviating shape keeps today's abort" test: 8 error-event variants, 4 exit codes, 3 second error events, extra `step_finish`, a non-errored or non-empty tool part, and the export without an error;
- the 7 kill-outcome and gate-decided-looping precedence tests;
- `context_overflow` and `client_inactivity`;
- the 5 `classify_error` mappings;
- 5 systemic aborts, the typed harness-fault stamps and the generic DNF causes.

## 3. New tests: `test_three_runaways.py`, 9 passed, not run on the baseline

- **(i) Three runaways:**
  - a leg with three promoted `tool_call_runaway` items scores three rows, non-converged and kind `tool_call_runaway`, each keeping its graded `passed`;
  - there is no DNF and nothing pending;
  - `acc_strict@budget` is 2/5 and the tax counts 3;
  - three consecutive done barriers promote through `pump_barrier`, the leg continues each time, the ledger shows three rows, and there is no DNF, fault or INVALID.
- **No false credit:**
  - an unproven candidate is never scored (four fact variants);
  - a probe row that names the promoted kind itself is never scored.
- **(ii) B8 `session_rows`: it refuses a promoted row** (`p426_verify.py:224–226`). I confirmed it with an ad hoc call. The on-disk probe row is always the candidate; only `load_slots` produces the promoted view.

## 4. Existing suites (non-docker, `-m "not docker"`)

I ran every non-docker file that imports a changed module, in six shards. That is 270 files by my grep; the implementer's own list has 262.

| Shard | Result |
|---|---|
| p3–p6, p1, p2, p276 | 1225 passed |
| b2, c, chain, dsh, bootstrap, g1 | 1 failed, 2376 passed, 4 skipped |
| p371 | 917 passed, 1 skipped |
| s, t, o, r, w, proc | 1 failed, 3112 passed, 172 skipped, 51 errors |
| m* | 18 failed, 3783 passed, 106 skipped, 1 xfailed, 7 errors |
| `*_frozen` subdirectories and p613* | 2288 passed, 512 skipped, 24 deselected |

**Failing ids against the implementer's recorded baseline:**
- `test_b2_s9_harvest::test_a_real_p426_leg_harvests_without_a_scrub_refusal`: on their list.
- `test_m76_b4b2_fe_real` (11 failed, 7 errors), `test_m76_b4b2_impl_golden` (6), `test_m76_b4b2_fe_r3` (1), `test_m76_b4b2_impl_r1fix` (1): on their list. The `fe_real` count is 18 here against their 21. The causes are missing real result data (`results/m76/wave2.tg2`) in this copy and the PII refusal.
- `test_s29_impl_a8_frozen_record`: 51 errors here against their 47, same file, same missing-data cause. I can't explain the count difference.
- `test_runserver_term::test_cleanup_exits_nonzero_when_the_port_stays_bound`: not on their list. It timed out after 60 s waiting for `runserver.sh`. It doesn't import the changed modules and entered my run only through my `test_r*` glob, so it is probably environmental, but I haven't confirmed that.
- The two new failures they found and fixed (`test_m76_b4b1_impl_chain`, the pinned `INJECT_LANGS`) did not fail in my run.

I found no failure attributable to the candidate. That rests on comparison with the implementer's baseline and is not a measured baseline of my own.

## 5. Findings

**F1 (medium-high), tg1-p426 readout refuses a promoted runaway.**
- `p426_verify.py:224–226` (`session_rows`) raises `RefusalError` for any candidate row.
- It is called from `p426_signals.py:338`, `p426_verify.py:316` and `p426_verify.py:2299` (`_kv_load_attempt`). A tg1-p426 session holding one promoted runaway therefore can't be read by the A7 kv readout or the signals.
- The implementer acknowledges this in their report. It is the same pathology the change set out to remove, one item voiding a readout.
- **Fix:** have `session_rows` read the promoted view through the slot inventory, or accept a candidate row when the chain's accepted attempt carries valid facts. Otherwise the designer should explicitly accept that tg1-p426 B8 readout refuses.

**F2 (medium), two criterion-2 cases invalidate the leg at hook level** (implementer's own account; I did not verify it through the hooks).
- **No failure line:** the settle never completes, so the leg is invalidated as an unsettled worker. That is defensible, since the spec lists an unsettled worker as systemic.
- **Window withheld, empty window:** it fails the engagement check as an integrity fault, so the leg is invalidated. Criterion 2 says rerun one item.
- **Fix:** skip or relax the engagement check for a candidate whose window is absent. Otherwise a designer ruling is needed.

**F3 (low-medium), widened "unproven" class.**
- `p426_reconcile.py` `fault_class`: on a candidate, failed `serial`, `worker_deltas` and `started_terminated` count as unproven, so the item reruns instead of the leg being invalidated as an integrity fault.
- This is the implementer's own call and is not in the spec.
- The cost is bounded: one rerun, then `harness_fault_dnf`, whose cap pauses the leg.
- The risk is that a real worker or log integrity problem gets masked as a rerun.

**F4 (low), promotion on a row that already carries an earlier kind.** <!-- allow-shorthand: "low" is the English word -->
- `chain_rows.promoted_row` keeps `nonconv_kind` when it is not null or the candidate, and appends `tool_call_runaway` to the flags.
- A looping item that also carries candidate evidence is then counted in both tax categories. The union is deduplicated.
- Precedence is preserved, which is what the spec asks.

**F5 (low), promotion re-check does not tie request id to uid.** <!-- allow-shorthand: "low" is the English word -->
- `runaway_fact_problems` does not check that `request_uid` equals `int(request_id, 16)`.
- The hook computes both from the same line, so this is defence in depth only.

**Spec deviations:**
- **D1:** criterion 5 is not run, and its mechanism is unverified. The rehearsal R4 positive replaces `bench.p475_kv` positives. Whether opencode 2.0.20 lets the overlay's `body.max_tokens` override its own value is unverified. Whether the thinking cap (0.8 × 4096) leaves room for the run-out to land inside the write call is also unverified.
- **D2:** the full probe item path that writes the candidate row after the final grade (`arm_runner._run_item` / `_main`) is not exercised offline, as the implementer states. I did not cover it either.
- **D3:** B8-A8 per-item kinds is added as `nonconv_kinds`, only when a runaway exists. This is conditional on purpose so existing records stay byte-identical.

## 6. Verdict

**Fix then merge.**
1. Resolve F1: either fix `session_rows` or record an explicit acceptance that tg1-p426 B8 readout refuses a promoted runaway.
2. Resolve F2 for the empty-window case: relax the engagement check, or the designer rules that invalidation is acceptable.
3. Before the next freeze, I amend my seam-pinned tests to the candidate's mechanism, as the brief allows. I'd rewrite the 25 chain tests against the done barrier and sealed item record, and pass `runaway_candidate=True` in the probe tests.

F3 to F5 are the designer's call. Criterion 5 stays open until R4 has been run.
