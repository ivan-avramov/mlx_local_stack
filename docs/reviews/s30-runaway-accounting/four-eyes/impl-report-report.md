# S30 / C397 implementer report: runaway accounting

Criteria 1–4 and 6 hold in my own checks against the real 2026-11-26 `rust/react` records (46/46). The criterion-5 positive is built but not run. In the 6-shard runs, two failures were new versus the baseline; I fixed their cause and reran only that one file (28 passed), not the full shards. I added no tests to the repository, committed nothing and changed nothing since the run.

## Files changed
Paths are under `benchmark/`.
- `bench/token_turn_gate.py`:
  - adds the kind names `INCOMPLETE_TOOL_CALL`, `RUNAWAY_CANDIDATE` and `TOOL_CALL_RUNAWAY`, and puts the candidate in `PRECEDENCE` just before `budget_hit`;
  - adds the registered-shape check and a snapshot / restore that removes the errored write part's charge from the tool / loop accounting;
  - `reconcile(..., runaway_candidate=False)`: off means exactly today's abort.
- `bench/arm_opencode.py`: passes `runaway_candidate=self.p426`; adds the candidate to the derived outcomes and gives it terminal shape `error`; puts the evidence in `extra["runaway_candidate"]`; `seed_overlay(max_tokens=)` for the positive.
- `bench/arm_runner.py`: puts the field `tool_call_runaway_candidate` on the row; a candidate without the item barrier raises `TransportAbort`; adds `inject_runaway_problem` and `request_max_tokens_for`, and the `inject_runaway_max_tokens` row field for the injected item.
- `bench/p426_reconcile.py`: adds `runaway_proof()`, a candidate branch in `_reconcile` (cases `tool_call_runaway` / `tool_call_runaway_unproven`) and `ItemReport.runaway`. `fault_class` gains `unproven`: on a candidate, failed checks limited to accounting, `runaway_proof`, `serial`, `worker_deltas` and `started_terminated`.
- `bench/p426_hooks.py`: `telemetry_interval(out_root)` reads `I`; candidate rows get the proof run on their window; the item record carries the `tool_call_runaway` facts; an `unproven` or accounting result returns `Disposition.harness_fault`.
- `bench/chain_rows.py`: chain-side kind names, `is_runaway_candidate`, `runaway_fact_problems`, `promoted_row`, `AttemptRow.runaway`, and the promotion / refusal in `load_slots`.
- `bench/chain_core.py`:
  - done-barrier promotion and discard, `p426_runaway_facts`, and `extra=` / `web=` on the harness-fault recorders;
  - `persisted_stop` recognises a stop at stage `runaway_candidate`, and a non-p426 chain refuses a candidate;
  - the R4 inject: `INJECT_RUNAWAY`, `INJECT_RUNAWAY_MAX_TOKENS`, `build_cmd(inject_runaway=)`, `p426_runaway_target` / `p426_inject_runaway` / `p426_runaway_overlay`, and `inject_overlay` in the validation input.
- `bench/chain_ops.py`: `seed_overlay_sha(model, seed, max_tokens=None)`; `validate_leg` expects the injected item's overlay.
- `bench/p426_signals.py`: the runaway tax counts `tool_call_runaway`; the key appears only when an item has it.
- `bench/p426_verify.py`:
  - `_a8_runaway_check`: a promoted row must stand on its sealed item record, else refuse;
  - `a8_runaway_items`: the B8-A8 session record gets `nonconv_kinds` only when a runaway exists;
  - `session_rows` (the A1–A7 reader) refuses raw candidate rows.
- `run_tg2_probe.py`: adds `--inject-runaway-item` and `--inject-runaway-max-tokens`.
- `chains/c147/run_tg2_chain.py`: adds rehearsal `r4` (inject `tool-call-runaway`, arm x) and a docstring line. `INJECT_LANGS` is unchanged; R4 falls back to R3's language.

## Commands and results
All run from `benchmark/`.
- **Suites:** I listed the 262 non-docker `test_*.py` files that import the changed modules (7,749 tests, outside `s30c_frozen`). I ran them with `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line -m "not docker" -rfE --junitxml=…` in 6 count-balanced shards (`.s30c-scratch/shard{0..5}.txt`, runner `.s30c-scratch/runtests.py`).
  - **Before (unmodified tree):** 77 failing ids, about 6 to 17 minutes per shard. They are all in these files:
    - `test_m76_b4b2_fe_real` (21)
    - `test_m76_b4b2_impl_golden` (6)
    - `test_s29_impl_a8_frozen_record` (47 errors)
    - `test_b2_s9_harvest::test_a_real_p426_leg_harvests_without_a_scrub_refusal`
    - `test_m76_b4b2_fe_r3::test_the_real_n16_s1_attempt_satisfies_every_per_attempt_binding`
    - `test_m76_b4b2_impl_r1fix::test_b10_the_real_pilot_rows_carry_the_plans_seeds`
  - **After:** the same 77, none fixed, plus two new ones:
    - `test_m76_b4b1_impl_chain::test_a_tg2_leg_starts_on_the_committed_registry_and_gates_docker_on_the_tg2_images`
    - `test_m76_b4b1_impl_chain::test_r3_kills_the_first_rust_item`
  - **The two new failures:** both pin `INJECT_LANGS == {r2, r3}`. I removed the `r4` key and reran `bench/tests/test_m76_b4b1_impl_chain.py`: 28 passed.
  - **Not rerun:** the full shards after that one-line fix.
  - **A run I discarded:** a first serial baseline was cut off at its 1-hour limit. It overlapped the edit, so I never used it.
- **`.s30c-scratch/accept_check.py` (my throwaway check, run on the worktree):** 46/46 pass. It feeds the real events, export, worker-log window, receipt and DNF item record through the classifier, the adapter, `reconcile_item`, `P426Hooks`, `Chain.pump_barrier`, `load_slots`, signals and B8-A8. The reference window starts mid-item, so the hook-level run prepends request 1's start / queued / completed lines (rebuilt from the real DNF record's request table) and request 2's start. The proof also passes on the real excerpt verbatim.
- **`.s30c-scratch/r4_check.py`:** all pass. It covers the flag refusals, that only the injected item is lowered, that the probe's and chain's overlay hashes agree, the `build_cmd` flags and the chain picking the first Rust item. It was rerun after the `INJECT_LANGS` fix.

## Mechanism

**Candidate (probe side).**
- The probe never decides `tool_call_runaway`. The shape check requires all of:
  - no kill and no own signal, exit 1;
  - exactly one error event `{type: provider.invalid-output, status: 200, response: {body: <JSON {"error": "Generation ended with an incomplete tool call."}>}, message: <string>}`;
  - an in-flight message with no `step_finish`, whose last tool event is its single errored part with input `{}`;
  - in the export, that same message last, with `finish: error`, the same error, no usage, and that part as its last content part.
- On a match, only when the adapter is `p426`:
  - the outcome becomes the kind `tool_call_runaway_candidate`, which is the row's `nonconv_kind` and is in `nonconv_flags`;
  - the client evidence (`message_id`, `tool_part_id`, `tool`, `error`, `rc`, `requests_started`) goes on the row field `tool_call_runaway_candidate`;
  - the errored write part is removed from the tool / loop accounting.
- The item then goes through the normal final grade and its row is written. That row is not scored until the chain promotes it.
- Any other shape, and any non-p426 probe, keeps today's `TransportAbort` / `TransportFailure`.

**Server record (chain side).**
- At the item's `done` barrier, `P426Hooks` reconciles the window it already reads (ready cursor to post-settle end) and calls `runaway_proof(lines, data, I)`. It requires:
  - exactly one `Request failed` line, last, with that error;
  - the window's last `Request started` before it, with no lifecycle line in between;
  - exactly one `Generation queued: request=<hex> … max_tokens=M` line in that span;
  - every `Stream Telemetry` line in the span with `uid=int(hex, 16)` and strictly increasing counts;
  - `T` (the last count) ≥ `M − I`.
- `I` comes from `<out_root>/receipt.json` `env.worker.MLX_VLM_STREAM_TELEMETRY_INTERVAL`. When the key is absent it is the fork default 500. An unreadable receipt or a bad value makes `I` unknown.
- The sealed item record `items/<slot>[.r1].json` gets `case: tool_call_runaway` and a `tool_call_runaway` dict. That dict holds `request_id`, `request_uid`, `tokens_at_last_telemetry` (T), `max_tokens` (M), `telemetry_interval` (I), `interval_source`, the offsets and `telemetry_lines`. These are recorded values; no generated-token count is inferred.

**Promotion.**
- If the hook returns accept, `Chain.pump_barrier` re-reads that sealed item record (`p426_runaway_facts`) and checks it again.
- It then stores the facts plus `item_record_sha256` on the accepted slot attempt (`progress.slot_attempts[].tool_call_runaway`) before writing `.continue`, and logs `PROMOTED …`.
- `chain_rows.load_slots` scores the promoted view (`promoted_row`): `nonconv_kind: tool_call_runaway`, `converged: false`, the flag renamed, the facts attached, and `passed` as graded.
- An accepted candidate without valid facts, or a probe row that names `tool_call_runaway` itself, is a `ChainRowsError`: never scored.
- It is neither a DNF nor part of the DNF count; the DNF reconciliation functions are never called.

**Discard.**
- These cases record a §5.2 harness-fault attempt at stage `runaway_candidate` (`p426_barrier_harness_fault`, keeping the web-evidence record) and `.stop` the probe with `{"disposition": "harness_fault"}` after the row:
  - an unproven or accounting result from the hook (`Disposition.harness_fault`);
  - a hook infrastructure error on a candidate;
  - an item record that fails the re-check.
- The slot reruns once; a second fault becomes the existing `harness_fault_dnf`.
- Integrity faults (preconditions, settle, metrics, engagement, session/backend) still invalidate the leg as today.
- A non-p426 chain raises `ChainAbort` on a candidate row.

## Criterion 5: how to run the positive
This is a new rehearsal R4, modelled on R3's `stall-kill` because promotion needs a p426 chain. For the first Rust item of the rehearsal schedule, the chain passes `--inject-runaway-item rust/<item> --inject-runaway-max-tokens 4096`. That item's seed overlay then carries `body.max_tokens: 4096`, and the chain's row validation expects that overlay.

From the arm X worktree, with the new identity's rehearsal record:

```
.venv-bench/bin/python benchmark/chains/c147/run_tg2_chain.py --rehearsal r4 --p426 --lever kv --kv-arm x \
  --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --predictor mtp \
  --out-root $STACK_WORKDIR/m76/p426/rehearsal.tg2/tg2-m76-x-rehearsal-r4.a1 \
  --probe-code-sha <new> --policy-sha <new> --frozen-prompt-date '<Www Mmm DD YYYY>' \
  --campaign-core <commit> --frozen-record <rehearsal record>
```

It passes when `RUNLOG.md` shows `PROMOTED …|rust|<item>: tool_call_runaway (request …, T … >= M 4096 - I 500)`, the slot attempt carries `tool_call_runaway`, and the leg starts the next item. Then STOP. Two things I could not verify offline:
- that opencode 2.0.20 lets the overlay's `body.max_tokens` override the value it computes itself;
- that the worker caps thinking at 0.8 × 4096, leaving about 800 tokens so the run-out happens inside the write call and not in thinking or plain text.

If either fails, the item ends normally and no candidate appears.

## Not satisfied, or interpreted
- **Criterion 2 at hook level, "no failure line":** if the worker log never shows the failure, the done hook's settle never completes, so the leg is invalidated as an unsettled worker (a systemic fault the spec keeps). It is "unproven" only at the pure reconciliation level.
- **Criterion 2 at hook level, "window withheld":** an empty window on the ON arm fails the engagement check, which I kept as an integrity fault, so that invalidates too. The withheld case that does rerun is a window the hook cannot read (a hook infrastructure error), and `data=None` at reconciliation level.
- **"Two open requests":** I read this as two `Generation queued` lines while the request was open. A `Request started` showing `in_flight=2` fails `serial`, which on a candidate also counts as unproven, so it reruns as well.
- **Widened "unproven" class:** this is my own call, not in the spec. On a candidate, failures of `serial`, `worker_deltas` and `started_terminated` count as unproven (rerun) instead of integrity, because they read the candidate's own trailing request.
- **B8 for tg1-p426:** the A1–A7 reader (`session_rows`) refuses a candidate row instead of reading its promotion. A tg1-p426 leg with a promoted runaway would be refused there; only B8-A8 (the slot inventory) reads promotions.
- **B8-A8 per-item kinds:** B8-A8 had no per-item kinds before. I added `nonconv_kinds` per session, present only when a runaway exists, so existing records and goldens stay byte-identical. The runaway-tax key is conditional for the same reason.
- **"`bench.p475_kv` positives":** nothing there fits, so I built the positive as chain rehearsal R4.
- **Untested path:** the full probe item path that writes the candidate row after the final grade, inside `arm_runner._run_item` / `_main`, is not exercised by my checks. Only the reconcile and adapter steps are covered, plus the existing suites.
- **No new tests:** the `s30c_frozen` directory is read-only to me.
- **Not run:** docker suites, criterion 5, and a full rerun of the suites after the `INJECT_LANGS` fix.
- **Scratch:** my scripts, logs, test lists, junit files and a backup of the original files are in `.s30c-scratch/` (untracked). The staged copy there still has the `r4` key that I removed from the tree.
