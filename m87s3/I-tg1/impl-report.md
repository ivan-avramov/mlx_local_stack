# M87 stage 3 D 3, tg1 implementer report (`--cache apc|shipped`, `bench.m87_s3_tg1`)

Copy: worktree `st-tg1` (branch `m87/s3-tg1`), nothing committed. Spec: `docs/specs/s46-m87-s3-certify.md`, part D 3 and "Instruments".

## Files

| file | what |
|---|---|
| `benchmark/bench/chain_ops.py` (changed) | Adds `CACHES`, `APC_ENV` (equal to `m87_s2_served.APC_ENV`), `APC_KEYS`, `APC_FLAGS` and `cache_fact_problems`. `require_served_entries(…, cache=)` and `env_tripwires(…, cache=)` take the cache. `ChainOps(cache=)` adds the APC env in `env_base`, `require_cache_state` (worker argv + worker `/metrics`), `worker_post` and `apc_reset`. |
| `benchmark/bench/chain_core.py` (changed) | Adds the `cache` property (from `schedule.params`). On APC, `plan_tg1` runs one item per invocation, and `run_invocation` resets the APC pool before each invocation and records `apc_pool_reset`. `verify_manifest` adds `cache_problems`, so a wrong cache fact fails at the barrier. |
| `benchmark/chains/c147/run_tg1_chain.py` (changed) | Adds `--cache {shipped,apc}` (suppressed from the parsed arguments unless given) and refuses `--cache apc` with `--p426`. Writes `params.cache="apc"`. Adds the `out_family`/`cache_of` helpers and the `<base>-apc` out-root families, and `inside_other_arm` now covers all four families. `make_ops(…, cache=)` and `require_served_entries(…, cache=)` take the cache. |
| `benchmark/bench/m87_s3_tg1.py` (added) | `compare` (shipped vs APC) and `check` (dry check of one arm). |
| `benchmark/bench/tests/test_m87_s3_tg1_cache.py` (added) | Unit tests: env, tripwires, served entry, worker argv/metrics, pool reset, manifest facts, CLI families and the `--p426` refusal. |
| `benchmark/bench/tests/test_m87_s3_tg1_compare.py` (added) | End-to-end smoke of both arms on the fake probe, then `check` and `compare`. Also tests for the barrier abort, message comparison, the sign of the paired difference and C173, and the identity refusal. |

No file was deleted. `docs/`, `bench/arm_identity.py`, the probe and the agent files are untouched. The untracked `.venv-bench` was already in the copy and is not mine.

## Commands the designer needs

Each arm runs from its own arm worktree (cwd = that worktree). Its committed `main_models.yaml` is served as it is. The APC arm's entry carries `apc_max_hot` and `apc_memory_limit_gb`; the shipped arm's entry carries neither. Router start, unload and idle are as today. The chain starts the router with exactly `APC_ENV` itself, and the operator sets nothing extra.

Smoke (the dry check), one per arm, both with the same `<sha>`, `<date>` and `<tag>`:

```
.venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 --smoke \
    --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --predictor mtp --cache shipped \
    --probe-code-sha <probe sha> --frozen-prompt-date '<Www Mmm DD YYYY>' --campaign-core <new stage-3 tag>
.venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 --smoke \
    --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --predictor mtp --cache apc \
    --probe-code-sha <probe sha> --frozen-prompt-date '<Www Mmm DD YYYY>' --campaign-core <new stage-3 tag>
```

- The default out-roots are `$STACK_WORKDIR/m63-smoke` and `$STACK_WORKDIR/m63-apc-smoke`. An explicit `--out-root <dir>` also works.
- `--smoke` gives a 1-item pilot and 2-item legs: python pilot 1 + full 1, then go full 2, which is 4 items in s1. On APC that is 4 invocations of one item each.
- Add `reload` after `s1` to rehearse the same-seed control as well (1 more item).

Then, with `cwd=benchmark` or `PYTHONPATH=benchmark` and `STACK_WORKDIR` set (or pass `--workdir`):

```
.venv-bench/bin/python -m bench.m87_s3_tg1 check --root $STACK_WORKDIR/m63-smoke     --cache shipped
.venv-bench/bin/python -m bench.m87_s3_tg1 check --root $STACK_WORKDIR/m63-apc-smoke --cache apc
.venv-bench/bin/python -m bench.m87_s3_tg1 compare --shipped $STACK_WORKDIR/m63-smoke --apc $STACK_WORKDIR/m63-apc-smoke \
    --out <json> [--stack-commit <shipped sha>:<apc sha>] [--fork-commit src/mlx-vlm=<shipped sha>:<apc sha>] [--fork-commit src/mlx-serve=…]
```

The long leg is the same CLI with `s1 s2 reload` and without `--smoke`. Default out-roots: `$STACK_WORKDIR/m63` (shipped) and `$STACK_WORKDIR/m63-apc`. `rc 0` means passed or written. `rc 2` means one `REFUSED: …` line on stderr (`check` prints a `PROBLEM …` line for each problem first).

### What the smoke's records must show for the leg to count

`check` tests all of this mechanically except the items marked (eye).

1. `chain.json`: `status finished`, `rc 0`. `chain_config.schedule.params.cache == "apc"` on the APC arm; the key is absent on shipped. `out_root_family` is `m63-apc` / `m63`.
2. APC arm: each `progress.invocations[]` record has exactly 1 `expected_slots` and `apc_pool_reset == {"enabled": true, "status": "cleared", "at": …}`. A shipped arm has no `apc_pool_reset` key.
3. Each manifest:
   - APC: `runtime.apc_enabled == "1"`, `runtime.arm_identity.apc == {"router": "1", "worker": "1"}`, both keys in `arm_identity.entry`, and both flags in `arm_identity.flags` equal to the entry.
   - Shipped: all these facts recorded as off/absent.
4. Each scored item's first assistant message (its first request), in the verified export: `tokens.cache.read == 0`. This shows that no item started from another item's state.
5. (eye) RUNLOG of the APC arm:
   - `RUN router: … APC_ENABLED=1 MLX_VLM_SERIAL_TEXT_APC=1 APC_DEFAULT_TENANT=m87s2 APC_DISK_ENABLED=0 …`
   - after each load: `worker APC pool: max_hot=<entry> memory_limit_bytes=<gb·2^30>`
   - before each invocation: `APC pool reset (<model>): cleared`
6. (eye) The A4 gate (`session_pinning_gate`) PASSED on the APC arm. That gate needs the worker's `Request completed … session=<ses_id>` line. I could not verify that the APC worker writes it (see "Not satisfied"). If it does not, the gate fails closed before item one and the long leg cannot start. That outcome is the smoke's main open question.
7. `compare` on the two smokes writes its JSON. A 4-item smoke gives `UNDECIDED`; that is expected and only shows the tool runs.

## Per point: where it is, which test covers it

| point | where | test (known failing case in the same test) |
|---|---|---|
| `--cache` default shipped: as today | `run_tg1_chain.parse_args` (SUPPRESS default), `tg1_config` | `test_m76_b4b1_impl_golden_tg1` (shipped facts byte-equal to the golden), `test_p371_chain_core`, `test_b2_s1_cli`; `test_m87_s3_tg1_cache::test_the_cli_…` |
| APC router env = exactly `APC_ENV`; shipped drops it | `ChainOps.env_base`, `start_router` | `test_the_apc_environment_is_the_stage_2_one_…` |
| Tripwires on router and worker env | `env_tripwires(…, cache)`, `worker_env_check` | `test_env_tripwires_refuse_a_wrong_cache_environment` (missing env, `APC_DISK_ENABLED=1`, extra `APC_BLOCK_SIZE`; shipped with `APC_ENABLED`) |
| Served entry: both keys on APC, neither on shipped | `require_served_entries(…, cache)` | `test_the_served_entry_must_carry_the_two_keys_…` |
| Worker argv flags = entry; worker `/metrics` show the serial pool with the same setting | `ChainOps.require_cache_state` (in `load`) | `test_an_apc_worker_must_show_…` (missing flag, pool disabled, max_hot differs, metrics unreadable); `test_a_shipped_worker_with_an_apc_flag_is_refused` |
| Recorded in chain record + arm identity; wrong facts fail at the barrier | `params.cache`; `chain_core.cache_problems` in `verify_manifest`; `cache_fact_problems` | `test_the_recorded_cache_facts_of_a_manifest`; `test_an_apc_arm_whose_manifest_shows_no_apc_is_aborted_at_the_barrier` (rc 2) |
| Two caches never share an out-root | `out_family`, `resolve_out_root`, `inside_other_arm`; `chain_config` differs (resume refuses) | `test_the_cli_keeps_the_caches_in_their_own_out_roots…`; in `test_two_smoke_arms…`, an APC chain into the shipped out-root gives rc 2 |
| Between items: no state of another item | `plan_tg1` split + `ChainOps.apc_reset` before every invocation (after the A4 gate); a transport error aborts | `test_two_smoke_arms…` (5 invocations, 1 item each, 5 resets, after `a4_gate`); `test_the_pool_reset_must_answer_cleared_and_a_transport_error_aborts` (not cleared, not JSON, transport error, shipped refused) |
| `compare` identity refusal | `m87_s3_tg1.identity`, `identity_problems` | `test_identity_refuses_any_difference_but_…`; in `test_two_smoke_arms…`, an unnamed `stack_head` difference refuses |
| Strict rate, paired delta (APC − shipped) with interval, C173 | `describe`, `paired` (`stats.paired_session_delta`, `m76_rule.verdict_of`) | `test_the_paired_difference_is_apc_minus_shipped_under_the_c173_rule` (LOSS at −25 pp; PASS at 40 concordant) |
| Runaway flags, tokens read/reused, wall time, reload control | `describe`, `compare` → `reload_control` | `test_two_smoke_arms…` |
| Equal-input messages byte by byte; number, share, first difference per item | `ordered_messages` (reuses `p426_signals_divergence._tool_state` / `_input_json`), `compare_item`, `compare_messages` | `test_messages_with_equal_visible_input_are_compared_byte_by_byte` (generation at byte 14, environment, prompt-token mismatch) |
| `check` (dry check) | `m87_s3_tg1.arm_problems` | `test_two_smoke_arms…` (a shipped root checked as APC gives rc 2) |
| No absolute path in the compare record; never overwritten | `portable`, `open(out, "x")` | `test_two_smoke_arms…` |

## Between two items: what the chain relies on, and APC

| thing | shipped arm | APC arm |
|---|---|---|
| Item boundary | Each item is a new opencode session id. With `MLX_VLM_CACHE_SESSION_MAX=1`, the legacy cache never reuses another session's prefix (C102(b): "cross-session reuse (never)"). An item starts cold. | APC shares prefixes across chats (C435), so without a fix an item could start from the previous item's or the A4 gate's state. **Made equal:** one item per probe invocation, with `POST /v1/cache/reset` on the worker before each one (the answer must be `enabled: true, status: cleared`, else ChainAbort). Check (4) shows `cache.read == 0` on every item's first request. Title agent and auto compaction are off in the tg1 carrier, so no earlier request can warm the item. |
| `session_cache_probe` / A4 gate (`session_pinning_gate`) | Runs before item one of each load. Passes when every worker `Request completed … session=<ses_id>` line names the opencode session. | Unchanged and still required. The reset that comes after it removes its state. Whether the APC worker writes that line is unverified (fork source unreadable here); the gate fails closed, and the smoke shows the answer. `session_cache_probe` is also a BUSY marker, the same for both arms. |
| `backend=cached_session` | Read only by `p426_leg` (P426 mode). | Not applicable: `--cache apc` is refused with `--p426`. |
| `cached_tokens` | Read by the A4 gate (`cross_process_reuse`, reported, not gated). | The same; not gated. |
| `retain_default` | The fork's prompt-end retention default, recorded in the fingerprint. | Equal in both arms (it is part of the identity `compare` checks). |
| Between loads | Unload, idle 600 s, fresh worker. | The same (a fresh worker also starts with an empty pool). |

## New fields and bytes on the shipped arm

- New fields, APC only: `chain_config.schedule.params.cache = "apc"` and `progress.invocations[].apc_pool_reset`. Their absence means shipped. A shipped chain's records, and its parsed argument namespace, are byte-equal to today's; the tg1 golden passes unchanged.
- New refusals on shipped (they hold for every finished shipped run, so they change no outcome):
  - an APC key on the served entry;
  - an APC flag in the worker argv;
  - a manifest whose recorded facts say APC is on (at the barrier).

## Hash impact

- `bench/arm_identity.py` and the probe closure (`run_tg1_probe.py`, 35 files) are untouched, so `probe_code_sha256` and the generation identity are unchanged. Rows still pair with earlier rows.
- `chain_core.py`, `chain_ops.py` and `run_tg1_chain.py` are in the chain lifecycle hashes and the campaign chain-entry closure. Those hashes are checked only at a chain's creation, launch, resume and exit, and against `--campaign-core <tag>`. Finished runs are not checked again, so they are not invalidated.
- What a changed hash does refuse:
  - resuming a chain that was started on the old code;
  - any launch against an existing campaign-core tag.
- So stage 3 needs a new campaign-core tag that includes this change. The pin tests (`test_p371_closures`, `test_p311_closure`, `test_p371_baseline`, `test_m76_b4b1_impl_golden_tg1`) pass.

## Panel

`compare` does not compute a panel. No existing panel command takes chain out-roots. `bench.p426_panel` and `bench.m76_aa_panel` bind their sides through committed B8 records and harvested evidence (an evidence ref), so the two out-roots must be harvested first and then given to one of those. That command still has to be chosen; `compare` writes the answer into its record as `panel`.

## Choices taken (the simpler where the spec left one)

1. **Isolation by one-item invocations plus a pool reset**, not the item barrier. The barrier exists only under `--evidence p426`, which also changes runaway and transport handling.
2. **The verdict pools the two certifying sessions** (s1 + s2), with items as clusters and their session vectors resampled (`paired_session_delta`, seed 426, 10,000 iterations). Each session's own paired result is written beside it. `reload` is the same-seed control: reload − s1 within each arm.
3. **"Whole visible input equal"** uses what the transcripts allow:
   - The events file gives every assistant message's text and tool calls, and the tool outputs.
   - The row's `request_usage` gives the prompt token count after rendering.
   - Message k has equal input when every earlier message is equal in output and environment, and, where both rows name the message, their prompt token counts are equal. The system prompt, task and date are covered by the identity check.
   - Reasoning is not exported, so it is not compared (the shipped template drops it from history).
   - Share = equal-input messages / the sum, over items, of the larger message count.
4. **Tokens:** read = `traffic.input_tokens_incremental`; prompt = the sum of the `request_usage` prompt tokens; reused = prompt − read.
5. **`--cache` uses `argparse.SUPPRESS`** so that the parsed namespace of a shipped chain is unchanged (the golden pins it).

## Test commands and results

New tests:

```
.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s3_tg1_cache.py benchmark/bench/tests/test_m87_s3_tg1_compare.py
```
→ 27 passed in 4.20 s (each test well under 60 s; the chain waits in the end-to-end test have their own 50 s limit).

Core files after the final fix:

```
.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_b2_s3_core.py benchmark/bench/tests/test_m76_b4b1_impl_golden_tg1.py benchmark/bench/tests/test_m87_s3_tg1_cache.py benchmark/bench/tests/test_m87_s3_tg1_compare.py benchmark/bench/tests/test_c147_chain_runner.py benchmark/bench/tests/test_chain_ops.py benchmark/bench/tests/test_p371_chain_core.py benchmark/bench/tests/test_b2_s1_cli.py
```
→ 453 passed in 153.77 s.

Regression set: the 88 test files that cover the changed modules, run one file at a time with the same command (`… --maxfail=10 <file>`), before and after the change:

- **Before:** 78 files pass, 9 fail only on the absent submodule sources (ENV), and 1 has no tests (rc 5).
- **After, final code:** exactly the same. 78 pass. The 9 ENV files have identical pass/fail counts, and the `--maxfail=10` cap hides their true failure counts. `test_m76_b4b1_fe_support.py` still has no tests (rc 5). Nothing failed that passed before.
- **The 9 ENV files:**
  - `checker_bump/test_argv_and_env`
  - `p475s1/test_fixtures_selfcheck`
  - `test_b2_fix2`
  - `test_b2_fix_chain`
  - `test_b2_frozen_fix_cases`
  - `test_b2_frozen_s7_locks`
  - `test_b2_s7_locks`
  - `test_b2_s8c_chain`
  - `test_b2_s9_harvest` (1 error)
- **Two regressions in an intermediate run, both fixed:**
  1. `test_b2_s3_core`: a stub config has no `schedule`, so `chain_core.cache` now reads it defensively.
  2. `test_m76_b4b1_impl_golden_tg1`: the golden pins the parsed namespace, and `args.cache` had appeared in it. `--cache` now uses `argparse.SUPPRESS`, and the golden needed no exemption.
- **Pin tests:** `test_p311_closure` is not in the 88 files; run on its own with the same command after the final change, it gives 14 passed in 6.23 s. The hash pins (`test_p371_closures`, `test_p371_baseline`), the goldens (`test_m76_b4b1_impl_golden_tg1`, `test_m76_b4b1_fe_golden_tg1`, `test_m76_b3_fe_golden_cli`), `test_p371_r7_consumers` and `test_m63_predictor` all pass.

## Not satisfied, and why

- **The APC worker's `Request completed … session=` line is unverified.** I could not read the fork source from this copy. If the APC path does not write the line, the A4 gate refuses before item one; it fails closed and nothing is graded. The smoke will show it.
- **9 regression files cannot run in this copy**, because the `src/mlx-vlm` / `src/mlx-serve` submodules are empty. `git submodule update` would write the main repo's `.git`, which the brief forbids. They fail the same way, with identical counts, before and after the change. They run at the gate.
- **Reasoning is not compared byte by byte**, because the transcripts do not hold it.
- **No two-judge panel**: not in scope (see Panel).
