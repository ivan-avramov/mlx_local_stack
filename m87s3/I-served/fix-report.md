# M87 stage 3 measuring tools — fix report

## Fix round

Round 2 of 3. The work is in the copy `st-served`, branch `m87/s3-served`, on top of the staged first candidate. Nothing is staged and nothing is committed. No router, server, model or Docker was started, and no port was touched.

### Files

| File | Status |
|---|---|
| `benchmark/bench/m87_s3_speed.py` | changed (items 1–9) |
| `benchmark/bench/tests/test_m87_s3_speed.py` | changed |
| `benchmark/bench/r1_identity.py` | changed (items 10–11) |
| `benchmark/bench/r1_prefill_cuts.py` | **new**: the cuts recorder |
| `benchmark/bench/r1_cuts_hook/sitecustomize.py` | **new**: the start-up hook that loads it into the worker |
| `benchmark/bench/tests/test_r1_identity_apc_candidate.py` | changed |
| `benchmark/bench/m87_s2_served.py` | changed (items 12–14) |
| `benchmark/bench/m87_s2_witness.py` | changed (item 14) |
| `benchmark/bench/tests/test_m87_s2_five_models.py` | changed |

The two new paths are untracked, so the gate's staging must add them.

### Where each item is, and which test covers it

Line numbers are from the copy as it is now.

**A. `m87_s3_speed.py`**

1. **Usage chunk (F1).**
   - `STREAM_OPTIONS` (`:98`) goes into every body by `body_of` (`:168`), so the frozen bodies hold it.
   - `stream_timed` (`:440`) aborts a stream that has no usage `completion_tokens`.
   - Tests: `test_freeze_writes_exact_lengths_once_and_the_same_bytes`, and the checker's `test_defect_the_timed_stream_asks_for_the_usage_chunk` and `test_defect_every_frozen_body_asks_for_usage`.

2. **What is timed (Sol 3).**
   - `stream_timed` (`:440`) sets first and last only on events that carry generated output. A chunk whose choice has a `finish_reason` never sets them, even when it carries text.
   - The times of the terminal chunk and of `[DONE]` are kept beside them as `terminal_s` and `done_s`. Without `[DONE]`, or with no output before the terminal chunk, the stream raises `Transport`.
   - Each row keeps the server's `prompt_ms` / `predicted_ms` (`RES_KEYS`, `:506`). The report gives the ratio by both clocks: `METRICS` (`:110`), `server_ratios` (`:954`), and `server_clock` per cell in `speed_report` (`:963`).
   - Tests: `test_the_timed_stream_takes_its_times_from_output_events_never_the_terminal_chunk`, plus the checker's `test_invariant_first_generated_token_is_the_first_event_with_text` and `test_new_a_stream_without_done_or_cut_short_aborts_the_run`.

3. **Pairing and looks (Sol 1, 2, F6).**
   - `pair_reps` (`:935`) pairs by (block, cell, repetition) before any ratio. A repetition missing or rejected in one arm is listed in `unpaired` with its arm and reason, and the pair is dropped in both arms.
   - `rule` (`:873`) is read only at 5 and 10 complete pairs. At any other number it returns the estimates with `NOT A DECISION LOOK`, and `cmd_report` exits 4.
   - PASS needs an upper bound strictly below 1.05, on the unrounded interval. `interval_unrounded` is in the report; rounding is for display only.
   - Tests: `test_the_rule_is_read_at_five_and_ten_pairs_only` and `test_repetitions_pair_by_block_cell_and_rep_and_a_missing_one_drops_its_pair`, plus the checker's `test_defect_an_interval_that_touches_five_percent_is_not_a_pass`, `test_defect_rounding_the_bound_must_not_turn_a_slower_interval_into_a_pass`, `test_new_the_rule_hands_over_to_the_operator_after_ten_blocks` and `test_new_one_slower_cell_makes_the_whole_part_slower`.

4. **One setting per arm (GLM S12, Sol 4).**
   - `arm_settings` (`:911`) refuses records of one arm that differ in registry sha, session maximum, `apc_max_hot`, `apc_memory_limit_gb` or the APC environment (`SETTING_KEYS`, `:908`).
   - The settings are printed in the report's settings table.
   - `run --control NAME` (speed only) marks a control record. `report` refuses a control record under `--run`, a plain record under `--control`, and more than one control name. A control is reported apart, as its own comparison (`report`, `:1081`).
   - `annotate` (`:537`) records `allocator_start` = {limit, cache_bytes, active_bytes} per repetition, from the worker's first memory window. On the shipped arm the worker reports none of these, so they are null. The report names them under `allocator_not_reported` and shows the `--cache-limit-gb` flag beside them (`ALLOCATOR_NOTE`, `:116`).
   - Tests: `test_one_setting_per_arm_and_a_control_is_reported_apart` and `test_a_block_records_every_cell_with_its_evidence` (`allocator_start`).

5. **Same starting state (F7).**
   - `flush` (`:525`) runs before every repetition, cold and warm: `FLUSH_N` = 2 untimed requests of `FLUSH_TOKENS` on fresh session ids `m87s3-flush-<cell>-r<rep>-<i>`, on both arms. Then on the APC arm it empties the pool (`resets`).
   - The flush request is frozen in the inputs (`speed/flush`).
   - Test: `test_a_block_records_every_cell_with_its_evidence`, which checks the order flush, flush, reset, timed request.

6. **Power (F5).**
   - `send` (`:515`) samples power at the start and end of every request. `Box.between` records `power_samples` and `power_mv` beside the watts.
   - `box_problems` (`:887`) treats a row without a power sample as not 140 W.
   - Tests: `test_a_block_records_every_cell_with_its_evidence` and `test_the_report_excludes_a_block_without_idle_or_power_and_refuses_mixed_records`, plus the checker's `test_defect_a_row_without_any_power_sample_is_not_evidence_of_140_w`.

7. **Idle between arms (F9).**
   - `idle_problem` (`:778`) runs in `cmd_run` before a speed block. It refuses with "… X s of the 600 s idle between arms are missing", where X is measured from the other arm's newest record in the output directory.
   - The report lists blocks whose arm order does not alternate (`not_alternating`).
   - Test: `test_a_block_out_of_arm_order_is_named_and_a_late_block_is_refused`.

8. **Part C 1, hot against parked.**
   - **The class comes from the route line**, through `WAY_OF_ROUTE` (`:96`) and `switch_way` (`:657`): `live` = hot, `apc` = parked, `copy` = copy, `cold` = cold. The intended way is beside it.
   - A row that took another way stays in the table under its real way, marked. A boundary other than the intended one is also marked.
   - `switch_table` (`:1020`) lists cells nobody reached under `not_reached`.
   - `records_before` (hot and parked record counts) comes from the previous request's memory line. The first request says "the pool reset".
   - **Schedule.** `SWITCH_ORDER` (`:93`) gives each of 32K, 128K and 255K a return with 0, 1 and 2 other chats between (`others_between`, `:208`, frozen in the inputs).
   - **A row is never sent twice.** `log_text(..., patient=True)` (`:589`) waits up to `SWITCH_ROUTE_WAIT_S` = 600 s for late lines and then aborts the leg. `run_switch` (`:672`) no longer goes through `item()`, so it does not rerun.
   - **Memory limit.** Both legs must have the same `apc_memory_limit_gb`. `report` refuses switch legs at different limits, and the table prints the limit.
   - **Checker test replaced.** The brief overrules the checker's F2 rule. My test `test_switch_rows_are_classed_by_the_route_line` replaces the checker's `test_defect_a_chat_in_a_hot_slot_counts_as_hot` and its `realistic()` fake. My fake writes what the committed `capacity-hot{1,2}.json` records show: a hot return has windows admission / prefill / decode / retire; a parked return adds compact / admission / restore. The route line has the fork's shape.
   - Tests: `test_switch_rows_are_classed_by_the_route_line` (route mismatches marked, not-reached cells, `records_before`) and `test_a_late_switch_line_is_waited_for_and_never_sent_again` (a late line is waited for and sent once; a missing line aborts).

9. **Part C 4, subagents (Sol 7, F8).** In `run_agents` (`:692`):
   - All requests of a turn are prepared first, then released together through a `threading.Barrier`.
   - Each request records `send_s` and `last_token_s` relative to the release. `taken` is the order of the worker's route lines (APC arm).
   - A turn's time runs from the release to its last token (`release_to_last_token_s`), with the box sampled before the release and after the turn.
   - A rejected row enters no sum and is listed. `total_s` is null when any turn is incomplete.
   - `agents_table` (`:1043`) reports `shared_prefix_taken`: for every turn and every subagent, the tokens taken from the shared prefix.
   - Test: `test_subagents_are_released_together_and_tabled`.

**B. `r1_identity.py`, the APC option**

10. **Cuts measured on both arms (Sol 8, F3).**
    - `r1_prefill_cuts.CutRecorder` has every public method of the fork's `PrefillProfiler`. It evaluates nothing, and when the chunk loop ends it writes one line: `SABLE_R1_PREFILL {"chunks","start","end","aborted","pid"}`.
    - `install` refuses a profiler class whose public methods the recorder lacks.
    - `r1_cuts_hook/sitecustomize.py` arms the recorder only in the `mlx_vlm.server` process and chains any other `sitecustomize`.
    - Under the option, **both** arms are launched with `PYTHONPATH` = exactly the hook directory (`cmd_run`, `:2221`). `pythonpath_problems` (`:296`) checks this on the router and on the worker, and `env_override_problems(hook=True)` allows exactly that value. `--apc-candidate` is now required on both arms (`preflight`, `:1880`).
    - The record carries `prefill_cuts` with both shas (`cuts_facts`, `:287`, which refuses a hook directory that holds anything else). Every row carries `prefills` (`prefill_seen`, `:1974`).
    - `prefill_splits` (`:2578`) compares each prompt prefill (start 0) as its chunk lengths plus the final step. A missing list is no evidence, and the axis does not carry.
    - The store-line captures are kept, renamed `captures` (`apc_seen`), and no longer judged. The old capture-based `extra_cuts` is gone.
    - Tests:
      - `test_both_arms_measure_the_cuts_and_the_candidate_rows_carry_the_route`;
      - `test_candidate_run_refuses_or_aborts` (worker without the hook; `today` without the option);
      - `test_the_hook_directory_holds_the_hook_alone`;
      - `test_the_recorder_replaces_from_env_and_writes_the_chunks_of_each_prefill`, whose known case is a profiler with one more method;
      - `test_the_recorder_covers_the_forks_profiler`, against the real class;
      - `test_compare_refuses_records_without_the_evidence_of_the_option` (record without the hook, row without `prefills`, different hook shas);
      - the checker's `test_defect_a_capture_at_a_chunk_stop_is_no_other_cut` and `test_invariant_a_cut_off_every_chunk_stop_still_fails_the_axis`.

11. **One verdict (Sol 9).**
    - `compare` (`:2790`) refuses under the option unless the records hold exactly one model.
    - `apc_axes` (`:2590`) carries an axis only if all of these hold:
      - every answer is equal;
      - `cached_tokens` is 0 on both arms;
      - the pool served the request: `apc_served`, route `cold`, 0 restored, after the reset;
      - the measured cuts are equal;
      - the kernel route-count deltas are equal;
      - the recorded `draft` is equal;
      - the fixture did what its axis is about, by `tool_axis` (tools) and the certified length (long context);
      - the served configuration differs in APC alone.
    - `apc_verdict` (`:2638`) gives CARRIES / DOES NOT CARRY / SMOKE. Overall is set to it, and `cmd_compare` returns 0 / 3 / 7 (`APC_VERDICT_RC`).
    - Without the option the code paths are unchanged: every pre-existing r1 suite passes.
    - Tests:
      - `test_compare_gives_one_verdict_axis_by_axis_and_allows_exactly_the_apc_difference` (CARRIES, rc 0);
      - `test_compare_names_the_axis_that_does_not_carry_and_the_verdict_follows`, with 10 known cases: route `bypass`, route `live`, tokens restored, tokens reused, cut off the grid, no prefill line, other kernel route, other predictor, a changed answer, long context below 128K. Each gives DOES NOT CARRY and rc 3;
      - `test_the_tools_axis_needs_the_tool_called_on_both_arms`;
      - `test_compare_counts_any_other_configuration_difference`.

**C. `m87_s2_served.py`, `m87_s2_witness.py`**

12. **Sampling (Sol 10, F4).**
    - `deployed_sampling` (`:554`) takes the keys the registry deploys. It needs temperature and top_p and refuses without them.
    - `build_schedule` adds `not_deployed_sampling` only when keys are missing (`:609`), so the schedule sha is unchanged for models that deploy every key.
    - Tests: `test_the_schedule_samples_with_the_keys_the_registry_deploys_and_names_the_others`, on the real `main_models.yaml`: Nemotron gives {temperature, top_p, presence_penalty} and names `top_k`, `min_p`. Also the unchanged stage 2 fake-render sha test and the checker's `test_defect_every_model_has_a_deployed_sampling_the_instrument_can_freeze` and `test_invariant_the_stage_2_models_freeze_unchanged_on_the_fake_renderer`.

13. **Witness ways (Sol 11).**
    - `TEXT_ONLY_WITNESS_WAYS` (`:68`) and `not_applicable` (`:619`) mark `after_medium` as not applicable for the text-only schedule, and the verdict names it. The other four models still require it (`witness_verdict`, `:1468`: `ways_required` and `ways_not_applicable`).
    - Test: `test_the_witness_requires_the_ways_that_apply_to_the_frozen_schedule`.

14. **Ambiguous copies (F4).**
    - `written_by_copies` (`m87_s2_witness.py:238`) returns the union of the writers and `written_by_ambiguous` when more than one copy matches.
    - `witness_verdict` counts apart, by name, requests whose reused rows were (`reused_generated_rows`) or may have been (`maybe_reused_generated_rows`) written by decoding.
    - Test: `test_ambiguous_copies_give_the_union_of_their_writers_and_a_possible_generated_row_is_named`.

### Choices I made (the simpler option, named)

- **Flush.** N = 2 requests of 256 tokens each. With `MLX_VLM_CACHE_SESSION_MAX=1`, one fresh session already pushes the earlier one out; two leaves a margin. The flush also runs before the warm cell, because that cell starts with a cold history write.
- **Control.** A control is its own comparison, with both of its arms named by the same `--control NAME`. It is never mixed into the main verdict.
- **Bootstrap.** It resamples blocks (the cluster). Ratios are per pair.
- **Agents total.** `total_s` is null when any turn is incomplete. A partial sum is never reported as a total.
- **Switch mismatches.** A switch row whose way or boundary is not the intended one is marked and kept under its real way, not rejected.
- **"Served by the pool".** This means route `cold` with 0 restored, after the reset. `live`, `apc`, `copy`, `bypass` and `rejected` do not count.
- **Cuts compared.** All of a request's prefills that start at 0 are compared. A prefill starting later, such as a replay, is past the prompt and left out.
- **Kernels.** The delta of `/health` `tq4_attention.route_counts` over the request. A worker that reports none gives null, which is not equal. The first pick ships `tq4_attention: m72_v1`, so its worker reports the counts.
- **Predictor.** The recorded `draft` block per row (`draft_kind`, rounds, n, accepted).
- **Ambiguous copies.** "Ambiguous" means more than one matching copy.

### Commands the designer needs

All commands are run from the stack checkout, and `<…>` marks a placeholder. GPU minutes are estimates.

**D 1 smoke first (about 5 GPU min).** The hook has not been seen on the real stack. A smoke shows whether the router passes `PYTHONPATH` to the worker and whether the worker writes the `armed` line and one `SABLE_R1_PREFILL` line per request.
```
.venv-bench/bin/python benchmark/bench/r1_identity.py run --apc-candidate --arm today --arm-worktree <arms>/today --fixtures <d1>/fixtures.json --proof <d1>/proof.json --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --limit 2 --out <d1>/smoke-today.json
```

**D 1.** The proof and freeze are unchanged. **Both runs now need `--apc-candidate`**, so `today` needs its own run (about 0.4 h each, so 0.8 h). Then compare; its exit code is the verdict: 0 CARRIES, 3 DOES NOT CARRY.
```
.venv-bench/bin/python benchmark/bench/r1_identity.py prove-arms --apc-candidate --repo <stack> --today-vlm-sha <A> --today-serve-sha <B> --r1-vlm-sha <A> --r1-serve-sha <B> --arms-dir <arms> --out <d1>/proof.json
.venv-bench/bin/python benchmark/bench/r1_identity.py freeze --apc-candidate --repo <stack> --arms-dir <arms> --out <d1>/fixtures.json
.venv-bench/bin/python benchmark/bench/r1_identity.py run --apc-candidate --arm today --arm-worktree <arms>/today --fixtures <d1>/fixtures.json --proof <d1>/proof.json --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --out <d1>/today.json
.venv-bench/bin/python benchmark/bench/r1_identity.py run --apc-candidate --arm r1 --arm-worktree <arms>/r1 --fixtures <d1>/fixtures.json --proof <d1>/proof.json --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --out <d1>/r1.json
.venv-bench/bin/python benchmark/bench/r1_identity.py compare --fixtures <d1>/fixtures.json --proof <d1>/proof.json --today <d1>/today.json --r1 <d1>/r1.json --out <d1>/verdict.json
```

**Part B (speed).** Freeze once (0 GPU min; it uses the tokenizer only). Then run one block per arm, alternating which arm goes first. `run` refuses a block that starts less than 600 s after the other arm's last record.
- The rule is read at 5 blocks (about 3 h) and at 10 blocks (about 6 h), as in the specification.
- The flush adds about 1 GPU min per block.
- A control (the shipped cache with another `--cache-limit-gb`, from its own worktree) costs the same per block as an arm.
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py freeze --out <s3>/inputs.json
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm shipped --block <b> --arm-worktree <shipped-wt> --inputs <s3>/inputs.json --out <s3>/b<b>-shipped.json --vlm-pin <P> --serve-pin <P>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm apc --block <b> --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/b<b>-apc.json --vlm-pin <P> --serve-pin <P> --apc-max-hot <N> --apc-memory-limit-gb <G>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm shipped --block <b> --control <name> --arm-worktree <control-wt> --inputs <s3>/inputs.json --out <s3>/c<b>-shipped.json --vlm-pin <P> --serve-pin <P>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py report --run <s3>/b1-shipped.json --run <s3>/b1-apc.json ... [--control <s3>/c1-shipped.json --control <s3>/c1-apc.json ...] --out <s3>/report.json
```
The `report` exit code: 0 PASS, 3 SLOWER, 4 for anything else (NOT A DECISION LOOK, or the operator's call after 10 blocks).

**Part C 1 (switch, APC only).** One leg per `--apc-max-hot` (1 and 2), at the same `--apc-memory-limit-gb`. Each leg is about 47 GPU min: three cold prefills, nine returns with 256 decoded tokens each, and eleven pauses of 60 s. The two legs together are about 1.6 h.
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part switch --arm apc --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/switch-h1.json --vlm-pin <P> --serve-pin <P> --apc-max-hot 1 --apc-memory-limit-gb <G> --pause-s 60
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part switch --arm apc --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/switch-h2.json --vlm-pin <P> --serve-pin <P> --apc-max-hot 2 --apc-memory-limit-gb <G> --pause-s 60
```

**Part C 4 (subagents).** One run per arm. Each run is about 0.5 GPU h, my estimate from the shape (a 100K parent, three 16K–40K subagents, eight turns); it is not measured.
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm shipped --arm-worktree <shipped-wt> --inputs <s3>/inputs.json --out <s3>/agents-shipped.json --vlm-pin <P> --serve-pin <P>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm apc --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/agents-apc.json --vlm-pin <P> --serve-pin <P> --apc-max-hot <N> --apc-memory-limit-gb <G>
```

**D 2 (stage 2 on five models).** Freeze per model (0 GPU min). Then run as in stage 2 (about 5 h in total, per the specification).
```
.venv-bench/bin/python benchmark/bench/m87_s2_served.py freeze --model <full registry name> --out <s2>/<model>.json
```

### Test commands and results

All runs used `--maxfail=10`.

| Command | Result |
|---|---|
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_r1_identity_apc_candidate.py` | **32 passed**, 21.3 s; the slowest test 3.1 s |
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_five_models.py benchmark/bench/tests/test_m87_s3_speed.py benchmark/bench/tests/test_m87_s2_served.py benchmark/bench/tests/test_m87_s2_check.py benchmark/bench/tests/test_m87_s2_witness_stack.py benchmark/bench/tests/test_m87_s2_witness_worker.py` | **217 passed**, 32.4 s |
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 ../C-served/tests/test_m87s3_check_served.py` | **22 passed, 1 failed**, 4.9 s. The failure is `test_defect_a_chat_in_a_hot_slot_counts_as_hot`: by the brief its rule is wrong, it is replaced by my test, and it fails as expected. Its fake treats S32/t2 as parked, but in the new schedule S32/t2 is an immediate return, which the worker serves hot. |
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_r1_identity_apc_candidate.py benchmark/bench/tests/test_r1_identity_processor_load.py benchmark/bench/tests/test_r1_identity_one_fork.py benchmark/bench/tests/test_r1_identity_impl_v042.py benchmark/bench/tests/test_r1_identity_impl_v041.py benchmark/bench/tests/test_r1_identity_impl_v04.py benchmark/bench/tests/test_r1_identity_impl_support.py benchmark/bench/tests/test_r1_identity_impl_run.py benchmark/bench/tests/test_r1_identity_impl.py benchmark/bench/tests/r1_identity_frozen benchmark/bench/tests/test_stl_recert.py benchmark/bench/tests/test_model_name_check.py benchmark/bench/tests/checker_bump/test_argv_and_env.py benchmark/bench/tests/test_c432_impl_lanes.py` | **626 passed, 2 failed**, 255 s. (1) `checker_bump/test_argv_and_env.py::test_p426_world_sets_its_own_token_and_restores_the_shell` reads `src/mlx-vlm/dev/p369_phase2/pins.json`, and `src/` is empty here. It needs the fork, failed the same way in round 1, and I left it. (2) `test_c432_impl_lanes.py::test_the_committed_policy_is_ready_and_carries_the_audited_classification` fails with "shared test inputs changed since their last refresh". The lane fingerprint covers every non-test `.py` under `benchmark/bench/`, so any change to these modules makes it stale, including the first candidate's. It clears when `python -m bench.stack_lanes refresh-shared` is run, reviewed and committed before the stack gate. That writes the lane policy, which is outside this brief, so I did not run it. |

The test files were found with `git grep -l` on `m87_s2_witness`, `r1_identity`, `m87_s2_served`, `m87_s3_speed` and `r1_prefill_cuts` under `benchmark/bench/tests`; all 26 ran in the commands above.

The checker's other tests (F1, F3–F6, the invariants and the new tests) all pass. None contradicts the brief except F2.

**Fork.** `.venv-bench` imports `mlx_vlm` from the main checkout's `src/mlx-vlm` through its editable install, not from this copy's empty `src/`. So `test_the_recorder_covers_the_forks_profiler` and `test_m87_s2_witness_worker.py` ran against that fork and did not skip.

### What I could not satisfy, and why

- **Allocator bytes on the shipped arm (item 4).** The shipped worker reports no allocator limit or cached and active bytes; only the start-up flag `--cache-limit-gb` is known. Those fields are null and named under `allocator_not_reported`, never guessed. Reporting them would take a fork change, which is outside this brief.
- **The hook on the real stack (item 10) is not verified.** It works only if the router passes `PYTHONPATH` to the worker and the worker runs as `python -m mlx_vlm.server` (or a script of that name). If either fails, the worker check aborts with "worker PYTHONPATH is not exactly the prefill-cuts hook directory", or the rows have empty `prefills` and no axis carries. The tools say no in both cases, but the run is wasted. Hence the 5-minute smoke above.
- **The recorder adds no synchronisation the real profiler would.** Correct, by design. It replaces `from_env` on both arms, so the chunk loop takes the `_pp is not None` branch on both. That is the same on both arms, but it is a path today's daily driver does not take. Equal answers on both arms are the evidence that it is harmless.
- **The checker's F2 test** stays failing in `../C-served/tests/`. I was not allowed to edit that directory, and the brief says the rule is wrong.
- **Lint** was not run: no linter is installed in `.venv-bench`.
- **The lane policy's shared fingerprint** is stale; see the test table. Refreshing it is gate work, outside this brief.
