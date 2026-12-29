# Implementer report — M87 stage 3 measuring tools (spec `docs/specs/s46-m87-s3-certify.md`, parts B, C, D 1, 2, 4, Instruments)

Working copy: the `st-served` worktree, branch `m87/s3-served`. Nothing committed. Nothing started: no router, server, model or Docker, and no port touched. `docs/` not changed.

## Files

| file | change |
|---|---|
| `benchmark/bench/m87_s3_speed.py` | **added**: the timing driver (freeze / run --part speed\|switch\|agents / report) for parts B, C 1, C 4 |
| `benchmark/bench/r1_identity.py` | **changed**: `--apc-candidate` (prove-arms, freeze, run), the long-128k fixture, pool reset, route and cut evidence, `compare` axes (D 1) |
| `benchmark/bench/m87_s2_served.py` | **changed**: five models, a text-only schedule, compare counts, a tool-call check for listed answers, and the witness's written-by counts (D 2, D 4) |
| `benchmark/bench/tests/test_m87_s3_speed.py` | **added**: 16 tests for the driver |
| `benchmark/bench/tests/test_r1_identity_apc_candidate.py` | **added**: 18 tests for the APC candidate |
| `benchmark/bench/tests/test_m87_s2_five_models.py` | **added**: 11 tests for the five-model change |

No file deleted. (`.venv-bench` was untracked in the copy before this work. It is not mine.)

## Commands the designer needs

All commands are run from the stack checkout. `<…>` marks placeholders.

**Part B (speed).** Freeze once. Then run one block per arm: shipped, then at least 10 minutes idle, then apc, alternating the order between blocks. Then report.
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py freeze --out <s3>/inputs.json
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm shipped --block 1 --arm-worktree <shipped-wt> --inputs <s3>/inputs.json --out <s3>/b1-shipped.json --vlm-pin <P> --serve-pin <P>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm apc --block 1 --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/b1-apc.json --vlm-pin <P> --serve-pin <P> --apc-max-hot <N> --apc-memory-limit-gb <G>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py report --run <s3>/b1-shipped.json --run <s3>/b1-apc.json ... --out <s3>/report.json
```

**Part C 1 (switch, apc only; one run per `--apc-max-hot` 1 and 2).**
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part switch --arm apc --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/switch-h1.json --vlm-pin <P> --serve-pin <P> --apc-max-hot 1 --apc-memory-limit-gb <G> --pause-s 60
```

**Part C 4 (subagents).** The shipped arm runs with session max 2 by itself.
```
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm shipped --arm-worktree <shipped-wt> --inputs <s3>/inputs.json --out <s3>/agents-shipped.json --vlm-pin <P> --serve-pin <P>
.venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm apc --arm-worktree <apc-wt> --inputs <s3>/inputs.json --out <s3>/agents-apc.json --vlm-pin <P> --serve-pin <P> --apc-max-hot <N> --apc-memory-limit-gb 45
```

**D 1 (r1_identity, APC candidate).**
1. Make the `today` arm with `make-arms`, or by hand.
2. Make the candidate arm `r1` by hand: one commit on the base with today's gitlinks, whose only change is `apc_max_hot` / `apc_memory_limit_gb` lines added to the first pick's registry entry. `make-arms` has no option for it.
3. Then:
```
.venv-bench/bin/python benchmark/bench/r1_identity.py prove-arms --apc-candidate --repo <stack> --today-vlm-sha <A> --today-serve-sha <B> --r1-vlm-sha <A> --r1-serve-sha <B> --arms-dir <arms> --out <d1>/proof.json
.venv-bench/bin/python benchmark/bench/r1_identity.py freeze --apc-candidate --repo <stack> --arms-dir <arms> --out <d1>/fixtures.json
.venv-bench/bin/python benchmark/bench/r1_identity.py run --arm today --arm-worktree <arms>/today --fixtures <d1>/fixtures.json --proof <d1>/proof.json --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --out <d1>/today.json
.venv-bench/bin/python benchmark/bench/r1_identity.py run --apc-candidate --arm r1 --arm-worktree <arms>/r1 --fixtures <d1>/fixtures.json --proof <d1>/proof.json --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --out <d1>/r1.json
.venv-bench/bin/python benchmark/bench/r1_identity.py compare --fixtures <d1>/fixtures.json --proof <d1>/proof.json --today <d1>/today.json --r1 <d1>/r1.json --out <d1>/verdict.json
```
(`--r1-vlm-sha` / `--r1-serve-sha` are still required arguments. Under `--apc-candidate` they are not used, because the candidate keeps today's gitlinks.)

**D 2 (stage 2 on five models).** Per model:
```
.venv-bench/bin/python benchmark/bench/m87_s2_served.py freeze --model <full registry name> --out <s2>/<model>.json
```
Then `run` with arms legacy, apc and apc-cold, plus `old` on vision models only; then `compare` and `witness-verdict`, as in stage 2.

## Where each point is, and which test covers it

### 1. `m87_s3_speed.py` (parts B, C 1, C 4)

- **Reuse.** The arm, launch, ownership, recheck and stop come through `S2.preflight` / `S2.session` / `S2.Live` (`cmd_run`, `m87_s3_speed.py:621`). The route and memory lines use `S2.log_text`, `S1.parse_routes` / `parse_memory` (`annotate`, `:460`). Corpus and tokens come from `W.git_corpus` / `W.encode`. Nothing is copied.
- **freeze.** `Cutter` (`:107`) sizes each prompt to exactly its token length through the served template, from non-overlapping windows of `benchmark/` at HEAD, and skips windows that hold added-vocabulary spellings. `Book` / `build_inputs` (`:149`, `:180`) and `cmd_freeze` (`:236`) write the seeds and fixed decode lengths. Every run record carries `inputs_sha256`, and `load_inputs` (`:269`) verifies every body sha. Test: `test_freeze_writes_exact_lengths_once_and_the_same_bytes`.
- **speed.** `run_speed` (`:540`): cold 16K and cold 240K, each with a fixed 256-token decode; the warm turn is 2K new tokens on 100K of history, with the history written untimed first (recorded under `writes`).
  - Proven cold (0 reused) or the intended boundary, else no row: `problems` (`:484`), `keep` (`:530`).
  - Tests: `test_a_block_records_every_cell_with_its_evidence`, and `test_a_request_that_is_not_what_it_claims_is_no_row` with five known faults (warm cache, wrong boundary, route disagrees, changed decode, changed prompt).
- **switch.** `run_switch` (`:559`): chats of 32K, 128K and 255K in a frozen order. The intended way (cold / hot / parked) per `--apc-max-hot` comes from `intended_ways` (`:170`). The way taken is read from the worker's route and memory lines, and a wrong way is no row. Compaction, expansion and losses are recorded apart (`annotate`). Test: `test_switch_rows_count_only_on_the_intended_way`, whose known positive is a fake that keeps everything hot.
- **agents.** `run_agents` (`:578`): a parent of about 100K, plus three subagents with a 12K shared prefix growing from 16K to 40K over 8 turns. Four threads send together, and the answers in the history are fixed. The shipped arm runs with `MLX_VLM_CACHE_SESSION_MAX=2`, every other part with 1 (`s2_args`, `:613`). Test: `test_subagents_are_sent_together_and_tabled`, which checks peak in flight 4 and session max 2.
- **Per-row fields.**
  - From the client: send, first-token and last-token times, `ttft_s`, `decode_s`, `wall_s` (`stream_timed`, `:390`).
  - From the server: rates and timings, prompt / reused / generated tokens, route, finish reason.
  - The allocator limit, where the worker reports it (`cache_limit` of its memory windows).
  - Box state over the request: power, GPU busy, memory pressure and swap (`Box.between`).
  - Test: `test_a_block_records_every_cell_with_its_evidence`.
- **Gate before the first request.** `gate` (`:371`) refuses unless the box is at 140 W, battery above 20 %, and GPU busy ≤ 5 % over 20 s; the exit is 2 and nothing is sent. It records the macOS version, build and boot time (`host_facts`, `:311`). Test: `test_a_busy_box_is_refused_before_the_first_request`, with three known cases: GPU 40 %, 96 W, battery 15 %.
- **Transport.** A transport error aborts the run (`<out>.aborted.json`) and is never reported. A missing route line reruns that one item once, then aborts. Test: `test_a_transport_error_aborts_and_a_missing_route_line_reruns_its_item_once`.
- **report.** `speed_report` / `rule` / `bootstrap` (`:707`, `:687`, `:681`):
  - Blocks are paired; per cell and metric it gives the median of the paired ratios apc/shipped, with a 2000-resample bootstrap interval over blocks.
  - PASS when the upper bound is ≤ 1.05 with at least 5 blocks; SLOWER when the lower bound is > 1.05; else MORE RUNS, or TO OPERATOR after 10 blocks.
  - A block is excluded when it has no 600 s idle gap after the other arm, when power is off 140 W during a row, or when it is unpaired. Mixed inputs, instruments, models or pins are refused.
  - Parts C 1 and C 4 are tables without a verdict.
  - Tests: `test_the_rule_says_pass_slower_or_more_runs`, `test_the_report_excludes_a_block_without_idle_or_power_and_refuses_mixed_records`.
- **Allocator limit.** Not buildable without a fork change. `ALLOCATOR_NOTE` (`:90`) names the closest existing setting, the registry key `cache_limit_gb` (worker flag `--cache-limit-gb`). `cache_limit_gb: 1` on the shipped arm caps the allocator cache at 1 GiB for the whole process, not only during a request as APC does. It would be its own arm (a stack commit). Nothing was built for it.
- **Refusals before launch** (switch not on apc, max_hot not 1/2, speed without `--block`, missing pins, busy ports): `test_run_refusals`.

### 2. `r1_identity.py`: a candidate that differs in APC alone (D 1)

- **The option.** `--apc-candidate` is on prove-arms, freeze and run (`main`).
- **Proof.** `arm_proof` / `apc_registry_change` / `prove` (`r1_identity.py:435`, `:470`, `:498`) check:
  - the candidate keeps today's gitlinks (`arm_shas`);
  - the tree diff is the registry alone, modified in place;
  - the registry differs only by added lines of the two keys, with both keys on each entry, and parses equal apart from them;
  - the base carries neither key.
  - The proof states `apc_candidate: {label, keys, env = APC_ENV}`.
  - Tests: `test_proof_states_the_candidate_and_its_keys`; `test_proof_refuses_a_registry_that_differs_beyond_the_keys`, with two known cases (an extra line, one key only). The same arms are still refused without the option.
- **Environment.** Exactly the APC environment is expected on the router and worker (`apc_env_problems`, `:1509`, applied in `execute` and `worker_problems`). The serial pool must be at the proven keys (`apc_pool_problems`, `:1515`). Test: `test_candidate_run_refuses_or_aborts`, with three cases: worker without the APC env, pool max_hot 2 ≠ 1, and the candidate run without the option.
- **Pool reset.** The pool is emptied before every request (`send_fixtures`, `:1926`). Test: `test_candidate_rows_carry_the_route_and_the_cuts_and_the_pool_is_emptied_each_time`, where resets equal requests and today's arm has no resets.
- **Per row.** The worker's route lines and the prefill cuts (store lines, phase prefill) are kept (`apc_seen`, `:1907`). A missing route line resends the item once, then aborts. Test: `test_missing_route_line_sends_again_once_then_aborts`.
- **compare.** `configuration_differences` + `without_apc_flags` (`:2386`, `:2365`) allow exactly the candidate's APC flags at the proven values, and health keys named `apc*`. Any other value or flag is still a difference. The checks:
  - `apc_record_problems` (`:2239`): the candidate's records carry the proof's APC statement and route evidence on every row, and today's carry none.
  - `apc_axes` (`:2485`), per axis: `answers_equal`, `served_by_apc` (route present, not `bypass`, restored 0, pool reset), `cuts_equal` (no cut other than before the last user turn and at the prompt end, within 8 tokens), `longest_prompt`, `certified_length`, `carries`, `why`.
  - Tests: `test_compare_gives_the_axes_and_allows_exactly_the_apc_difference`; `test_compare_names_the_axis_that_does_not_carry`, with five known cases (bypass, restored 64, an extra cut, a differing answer, long prompt below 128K); `test_compare_counts_any_other_configuration_difference` (APC flag at another value, an extra `--kv-bits`); `test_compare_refuses_a_candidate_record_without_route_evidence`.
- **Certified lengths.** The fixtures do not reach long context's certified 128K: the existing `long` fixture is 72K (`LONG_TARGET = 72*1024`). Under the option only, freeze adds `long-128k` for the first pick: a slice of 128K + 1K tokens, with `certified_length` 131072 (`build_model_fixtures`, `:816`; layout in `layout`). Test: `test_freeze_adds_long_128k_for_the_first_pick_only_under_the_option`.
  - The spec names no certified length for the other axes, so none is checked; they are reported with `certified_length: null`.
- **Without the option.** Behaviour, records and refusals are unchanged: every new key and check is behind the option, and the existing r1 suites (502 tests) pass unchanged.

### 3. `m87_s2_served.py` on all five chat models (D 2, D 4)

- **Models.** `MODELS` now lists all five (`m87_s2_served.py:62`). `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` is in `TEXT_ONLY_MODELS` (`:65`).
  - Its schedule leaves out the media kinds (`build_cases(..., text_only)`, `:245`) and has no media files.
  - It records `not_applicable: {why, kinds, controls}`, naming the `old` swapped-picture control as shown on the vision models (`build_schedule` / `not_applicable`, `:577`, `:612`).
  - `compare` names it in the verdict (`not_applicable`) and exempts only those kinds from "without a compared pair".
  - Freeze refuses when the registry's vision capability disagrees with the instrument (`cmd_freeze`, `:634`).
  - Tests: `test_five_models_and_one_text_only_schedule`; `test_freeze_refuses_when_the_registry_disagrees_on_vision` (two known cases); `test_text_only_compare_passes_and_names_what_does_not_apply`; `test_without_the_written_down_exemption_the_missing_media_kinds_are_void` (known positive).
- **The two vision models.** `Qwen3.8-27B-mlx-uniform-4bit` and `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` get the full schedule (same test).
- **Existing schedules unchanged.**
  - Proven on the fake renderer. The schedule and table sha256 of both stage-2 models were computed with the code before this change and pinned: `test_the_stage2_models_schedules_are_unchanged`.
  - The shas of the committed real-tokenizer schedules (`benchmark/results/m87/s2/s45/`) cannot be reproduced here: there are no tokenizers and no fork.
  - The default swap model for the two stage-2 models is unchanged.
- **compare counts.** Every row gets a class, and `counts` gives `compared_warm`, `compared_cold_only`, `listed` (another start or cut, or cancelled), `differs` and `skipped` (`compare`, `:1260`, counts at `:1391`). A listed answer still passes its own checks:
  - the planted code and the picture's colour were already checked on every row;
  - the tool called with its arguments is new: `called_as_asked`, `:1225`, on the turn that asks for the call, with `get_weather` and city Paris. It is FAIL when legacy makes the call and apc does not, else VOID.
  - Tests: `test_a_listed_answer_must_still_pass_its_own_check` (planted code, tool called with Rome) and `test_the_picture_check_holds_for_a_listed_answer`.
- **Witness written-by.** `witness_verdict` (`:1460`) counts the restores per way their reused rows had been written, from the witness's `rows_below_written_by`: `{prefill, replay, decode}`; a restore can count under two. It names every request that reused a generated (`decode`) row (`reused_generated_rows`). Both are printed by `witness-verdict`. Test: `test_witness_verdict_counts_how_the_reused_rows_were_written_and_names_generated_ones`, with a planted `decode` row and a case without one.

## Test commands and results

| command | result |
|---|---|
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_five_models.py benchmark/bench/tests/test_m87_s2_served.py benchmark/bench/tests/test_m87_s2_check.py benchmark/bench/tests/test_m87_s2_witness_stack.py benchmark/bench/tests/test_m87_s3_speed.py benchmark/bench/tests/test_r1_identity_apc_candidate.py` | **192 passed** in 24.6 s |
| `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_stl_recert.py benchmark/bench/tests/test_r1_identity_processor_load.py benchmark/bench/tests/test_r1_identity_one_fork.py benchmark/bench/tests/test_r1_identity_impl_v042.py benchmark/bench/tests/test_r1_identity_impl_v041.py benchmark/bench/tests/test_r1_identity_impl_v04.py benchmark/bench/tests/test_r1_identity_impl_support.py benchmark/bench/tests/test_r1_identity_impl_run.py benchmark/bench/tests/test_r1_identity_impl.py benchmark/bench/tests/test_model_name_check.py benchmark/bench/tests/r1_identity_frozen benchmark/bench/tests/checker_bump/test_argv_and_env.py` | **502 passed, 1 failed** in 189 s. The failure is `checker_bump/test_argv_and_env.py::test_p426_world_sets_its_own_token_and_restores_the_shell`, which reads `src/mlx-vlm/dev/p369_phase2/pins.json`. `src/` is empty in this copy, so it needs the fork. It failed the same way before my compare-side edits; I left it. |

New test files run in: s3 speed about 2 s, APC candidate about 15 s, five models about 3 s. Every wait has its own limit (patched route wait 0.05 s, GPU idle window 0.05 s, thread joins with timeouts). The regression set is the files `grep -l` finds for `r1_identity`, `m87_s2_served` and `m87_s3_speed` under `benchmark/bench/tests`. No linter is installed in `.venv-bench` (no ruff, no pyflakes), so no lint was run.

## What could not be satisfied, and the choices taken

1. **Equal allocator limit in both arms:** not possible without a fork change, so nothing was built. The closest existing setting is `cache_limit_gb: 1`, with the differences stated above (`ALLOCATOR_NOTE`).
2. **The committed stage-2 schedule shas** (real tokenizers) cannot be reproduced in this copy. "Unchanged" is proven on the fake renderer against the stage-2 code, and by construction: the new keys appear only on the text-only model.
3. **Simpler choices, named:**
   - (a) One frozen prompt per speed cell, with the cache reset before each cold item, rather than distinct windows per repetition.
   - (b) The C 1 way: *parked* = the request has a restore window, *hot* = route `live` with no restore window. This is an assumption about the worker's lines, to be checked on the first served smoke.
   - (c) The box gate runs after the model loads, before the first request. A refusal stops the launch and exits 2.
   - (d) D 1's shipped arm needs its own `today` run on the option's fixtures: A4's record cannot hold `long-128k`, and its fixtures sha differs. That is about 0.4 h more than the spec's plan, where D 1's shipped arm was A4's record.
   - (e) `make-arms` has no `--apc-candidate`; the candidate commit is made by hand and then proven.
   - (f) The r1 `INSTRUMENT_FILES` set is unchanged; the stage-1 and stage-2 module shas the candidate depends on are recorded in `rec["apc_candidate"]` instead.
   - (g) In r1, a missing route line resends that item once, then aborts.
   - (h) The tool-call check of a listed answer is judged against legacy (FAIL when legacy calls as asked, else VOID). The planted-code check stays judged against apc-cold, as in stage 2.
   - (i) `cuts_equal` in D 1 accepts the two cuts both routes make: before the last user turn (frozen `last_user_at`) and at the prompt end, each within 8 tokens. Any other cut fails the axis.
4. **Not covered here:** D 4's "up to 70K tokens" is a run setting, not an instrument change. The witness already counts; what it counts is now in the verdict.
