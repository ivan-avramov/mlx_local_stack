# M87 stage 3 D 3, tg1 fix round (round 2 of 3): implementer report

Copy: worktree `st-tg1` (branch `m87/s3-tg1`). The round-1 candidate stays staged. My changes are unstaged on top of it. Nothing is staged or committed by me.

## Files changed (unstaged, on top of the staged candidate)

| file | what |
|---|---|
| `benchmark/bench/chain_ops.py` | `APC_COUNTERS`, `APC_RESTORING_ROUTES`, `ROUTE_LINE`, the poll bounds. `apc_reset` now waits for `in_flight == 0` first and opens the item's bracket. New: `apc_counters`, `apc_log_path`, `apc_after_item`. |
| `benchmark/bench/chain_core.py` | The `one_item` property drives the plan split (APC always, shipped by option). `run_invocation` closes the bracket (`rec["apc_served"]`) once the probe has exited. |
| `benchmark/chains/c147/run_tg1_chain.py` | `--one-item-per-invocation` (suppressed default; refused with `--p426`). Writes `params.one_item_per_invocation = true` on APC chains and on shipped chains given the option. |
| `benchmark/bench/m87_s3_tg1.py` | Shape check; APC-service rule in `arm_problems`; export reader (real v2 shape); `combine` / `decide` / `certification`; the message denominator and listing; registry shas plus the "not checked" note. |
| `benchmark/bench/tests/test_m87_s3_tg1_cache.py` | 3 new tests. The `_ops` helper now stubs `worker_metrics`. The reset test uses a worker log. |
| `benchmark/bench/tests/test_m87_s3_tg1_compare.py` | The end-to-end test is extended (shape, bracket, verdict, certification, registry, messages, the cold-copy and many-shape refusals). 2 new unit tests. |

`docs/`, the probe, `fake_probe.py`, `arm_identity.py`, the checker's directory and the agent files are untouched.

## Per item: where it is, which test covers it

### 1. Same shape (Sol 12)

- **Where:**
  - `run_tg1_chain.parse_args` adds `--one-item-per-invocation` (`argparse.SUPPRESS`).
  - `tg1_config` writes `params.one_item_per_invocation = true` when `--cache apc` is given (always) or when the option is given.
  - `Chain.one_item` drives the split in `plan_tg1`.
  - `m87_s3_tg1.shape_of`; `compare` refuses different shapes before anything else; `arm_problems` requires 1 item per invocation on any one-item arm.
- **Without the option, a shipped chain is unchanged:** the namespace has no new attribute, and `params` has no new key.
- **Tests:**
  - `test_the_shipped_arm_can_run_in_the_apc_arms_shape_and_is_unchanged_without_the_option`: namespace, params, APC always, refusal with `--p426`.
  - `test_two_smoke_arms_check_and_compare_and_the_tool_says_no`: the shipped chain ran with the option has 5 one-item invocations and no APC record. A copy of the shipped out-root without the param is refused: "different shapes" (the known failing case).
  - The tg1 golden (`test_m76_b4b1_impl_golden_tg1`) is in the regression set.

### 2. Nothing in flight before the reset (F3)

- **Where:** `ChainOps.apc_reset`. It polls `/metrics` `summary.in_flight` (the existing `chain_ops.in_flight`) up to 60 × 2 s. If the worker is not idle by then, it aborts and sends no reset. The poll count is recorded as `in_flight_polls`.
- **Test:** `test_the_pool_is_emptied_only_after_the_worker_reports_nothing_in_flight`. Unreadable, then 1, then 0: the reset is sent after poll 3. Always 1: ChainAbort, no POST.

### 3. Proof that APC served the scored item (F2, Sol 13)

What I read in the fork (`../impl/mlx_vlm`):
- `apc_serial.py` `move` (route `apc`, a parked chat restored) and `copy` (route `copy`, another record's prefix) are the only serial routes that increment `exact_hits`, `hits`, `matched_tokens` and `restored_tokens` (lines 3179–3183 and 3251–3255).
- Route `live` (around line 3094–3108: the chat continued in place, which is the normal turn of one opencode session) **moves no counter**. Nor do `cold` and `rejected`.
- `/metrics` puts these counters at `server.apc` (`app.py` `_server_runtime_snapshot` → `apc.py` `stats_snapshot`).
- `/v1/cache/reset` does not reset them, so a delta is valid.
- Every route prints `SABLE_APC request=<id> route=<r> restored_tokens=<n> …` (`dispatch.py` `_serial_route_reporter` / `_select_serial_prefix`), on `live` with the continued boundary.
- So counters alone would call almost every tg1 item "restored nothing". The route lines are the evidence for `live`, as the brief allows.

The lines go to the worker's **stderr**, not `logs/mlx_vlm.log`. mlx-serve writes that to `$SABLE_MODEL_LOG_DIR` (else `$TMPDIR/mlx-manager-logs`) / `<model>.log`. I took this rule from `m87_s1_served.worker_log_path`, which stage 1 ran on. I did not read mlx-serve itself.

The bracket:
- **Opened in `apc_reset`, after the reset:** `counters_after_reset` and `log_offset` (the worker stderr log's size).
- **Closed by `apc_after_item`:** called from `run_invocation` right after the probe exits. It records `counters_after_item`, `delta`, `log_window {start, end, sha256}` (no path), `routes` (count per route) and `route_restored_tokens` (the sum over `live`/`apc`/`copy`).
- **Both are kept in the invocation's record:** `apc_pool_reset` and `apc_served`.
- **The A4 gate runs before the reset**, so its requests lie outside the bracket.
- **Aborts:** unreadable counters (12 tries, 5 s apart), or a log that is missing, shrank or is unreadable, abort the chain.

The rule (`m87_s3_tg1.arm_problems`, used by `check` and `compare`): on APC, an item whose recorded requests number 2 or more (the export's assistant messages, or `request_usage` when it names more) must show a restore: a positive counter delta, or `route_restored_tokens > 0`. Otherwise the problem is `<slot>: not an APC item: N requests and nothing restored from the pool (…)`. A missing bracket is also a problem. `check` prints every problem; `compare` refuses and names all of them.

Tests:
- `test_the_item_bracket_reads_the_counters_and_only_the_route_lines_after_the_reset`: the gate's `live` line before the offset is not counted. Known failing cases: a shrunk log aborts; a missing log refuses at the reset.
- End to end: 5 resets and 5 brackets, each bracket right after its reset and after the A4 gate. A copy of the APC out-root whose first item shows `routes {"cold": 2}` and no counter move is refused by `check` (rc 2, `PROBLEM <slot>: not an APC item: 2 requests`) and by `compare` (the known failing case).

### 4. The verdict (F1, GLM T6, Sol 15)

- **Where:**
  - `paired(…, [s1, s2])`: the joint C173 rule as `c173`, with `per_session` beside it.
  - `combine`: a joint PASS beside a LOSS session is UNDECIDED, with the reason; a joint LOSS is LOSS.
  - `decide`: `result` = `diagnostic` for a smoke, a missing certifying session or a missing reload control.
  - `certification`: `state: pending`, and `open` lists every equal-input message difference (session, item, k, byte) and the two-judge panel. The word "certified" appears nowhere in the record (asserted).
- **Tests:**
  - The checker's `test_headline_verdict_does_not_pass_when_one_certifying_session_is_a_loss` now passes.
  - `test_the_verdict_is_pass_only_on_a_full_run_without_a_losing_session`: joint PASS + s1 LOSS → UNDECIDED; full and equal → PASS; smoke / no s2 / no reload → diagnostic; certification open list.
  - End to end: the smoke record says `diagnostic` (`a smoke; certifying session(s) ['s2'] missing`).

### 5. Messages (Sol 14, F5)

What a real export holds: `benchmark/bench/tests/fixtures/p586/export.json` is a committed, scrubbed tg1 item (`tg1-p426-off-s1`, `go/crypto-square`, run on `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`).
- Its assistant messages carry `reasoning` parts with the text (52, 69 and 226,919 characters).
- `tokens.cache.read` sits on the message, in the opencode v2 shape: `type: assistant`, `content[]`, no `info.role`.
- Tool parts carry `state.status`, `input` and `content` (the output). Per `arm_opencode.tool_bounds_rejections`, a failed call carries `state.error`.
- So reasoning **is** exported. Round 1 said it is not, and read only the events file.

**Out of the list, found while doing item 5:** round 1's `first_request_reuse` read only the `info.role` shape. On a real v2 export it returns `None`, so `check` and `compare` would have refused every item of every real arm. The message reader I needed for item 5 reads both shapes, so `first_request_reuse` now uses it. Covered in `test_messages_hold_reasoning…`: the real fixture gives `cache.read == 0`. I flag this because it was not listed.

- **Where:**
  - `export_messages`: per request, the output is reasoning text, text, tool name + input, and finish. The environment is each tool's input and result (`status` plus `output`/`content`, or `error`).
  - `ordered_messages`: reads an export, or the events file (whose tool results now include the error text; it used to compare `str(output)`, i.e. `"None"` against `"None"`).
  - `compare_messages`: requests come from the verified export, plus any `request_usage` ids the export lacks. Every request is in the denominator. Each item lists `listed[{k_from, k_to, why}]`: after a differing output or tool result, a prompt token mismatch, a cutoff, no visible output. An item that is a DNF in one arm counts the other arm's requests and lists them (`not_equal_input` total).
- **Tests:**
  - `test_messages_hold_reasoning_and_tool_errors_and_every_request_stands_in_the_denominator`: real export reasoning; equal-length differing error texts give `environment` at k 0, in both export and events forms; a request with no visible output is listed; a recorded request missing from the export counts; a DNF in one arm counts 2 requests. Known failing case: on the round-1 code the real export raises `events line 1 is not JSON`.
  - The checker's message tests pass.

### 6. Registry shas (GLM T7)

- **Where:** `compare` → `identity.registry_sha256 {shipped, apc}` and `identity.registry_diff = "not checked by this tool: … the designer keeps the diff …"`.
- **Test:** the end-to-end test.

## Tests first, and the checker's tests

- **On the round-1 sources:** I rebuilt them in a scratch copy (the staged files via `git show :<path>`). My new unit tests fail there for the defect each covers: no in-flight wait / bracket (`apc_log_path` missing), no `decide`, the real export unreadable, the option unknown.
- **End-to-end tests:** these cannot run in that copy, which lacks repo-root files (lifecycle gate, probe). Their known failing cases (the many-shape copy, the cold copy) are inside the test.
- **Checker's tests:** `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 ../C-tg1/tests/test_m87s3_check_tg1.py` → **10 passed** (F1 included). None contradicts this brief. `test_share_of_messages…` (both arms DNF → 0 messages) still holds; a DNF in one arm now counts the other arm's requests, which that test does not cover.

## Commands (each arm from its own arm worktree, cwd = that worktree)

The shipped arm's committed entry carries neither APC key; the APC arm's carries `apc_max_hot` and `apc_memory_limit_gb` at the proposed setting. Use the same `<probe sha>`, `<date>` and `<tag>` in both arms. I recommend explicit out-roots: the defaults are `m63` / `m63-smoke` for the shipped arm, and earlier M63 records may lie there.

Smoke (the dry check):

```
.venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 reload --smoke \
    --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --predictor mtp --cache shipped --one-item-per-invocation \
    --probe-code-sha <probe sha> --frozen-prompt-date '<Www Mmm DD YYYY>' --campaign-core <new stage-3 tag> \
    --out-root "$STACK_WORKDIR/m87s3/tg1-shipped-smoke"
.venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 reload --smoke \
    --models Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --predictor mtp --cache apc \
    --probe-code-sha <probe sha> --frozen-prompt-date '<Www Mmm DD YYYY>' --campaign-core <new stage-3 tag> \
    --out-root "$STACK_WORKDIR/m87s3/tg1-apc-smoke"
```

Long leg: the same, with `chain s1 s2 reload`, without `--smoke`, and out-roots `$STACK_WORKDIR/m87s3/tg1-shipped` / `$STACK_WORKDIR/m87s3/tg1-apc`.

Check and compare (with `PYTHONPATH=benchmark`; `--workdir` defaults to `$STACK_WORKDIR`):

```
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 check --root "$STACK_WORKDIR/m87s3/tg1-shipped-smoke" --cache shipped
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 check --root "$STACK_WORKDIR/m87s3/tg1-apc-smoke" --cache apc
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 compare --shipped "$STACK_WORKDIR/m87s3/tg1-shipped-smoke" \
    --apc "$STACK_WORKDIR/m87s3/tg1-apc-smoke" --out <json> [--stack-commit <shipped sha>:<apc sha>] \
    [--fork-commit src/mlx-vlm=<shipped sha>:<apc sha>] [--fork-commit src/mlx-serve=<shipped sha>:<apc sha>]
```

What the smoke must show, beyond round 1's list:
- every invocation of both arms has 1 item;
- every APC invocation has `apc_pool_reset.in_flight_polls`, `counters_after_reset`, `log_offset`, and an `apc_served` whose `routes` show `live` (or `apc` / `copy`) on every item of two or more requests;
- `check` passes on both arms;
- `compare` writes `verdict.result: diagnostic` and `certification.state: pending`.

If `apc_served.routes` is empty on every APC item, the worker stderr log path is wrong, or the route lines do not reach it; `check` then refuses. That is the first thing the smoke answers.

## Test commands and results

New and changed files plus the checker's:

```
.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 ../C-tg1/tests/test_m87s3_check_tg1.py benchmark/bench/tests/test_m87_s3_tg1_cache.py benchmark/bench/tests/test_m87_s3_tg1_compare.py
```
→ **42 passed in 30.27 s** (checker 10, cache 25, compare 7). The slowest new test is the end-to-end one, at about 14 s alone and 31 s under load. Every chain wait in it has its own 50 s limit.

Regression set: every test file that names a changed module (`git grep -l -E "chain_core|chain_ops|run_tg1_chain|m87_s3_tg1" -- benchmark/bench/tests`, 107 test files). Each file ran on its own with `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 <file>`, on the final code.
- **96 files pass.** Among them: `test_c147_chain_runner` 116, `test_chain_ops` 136, `test_p371_chain_core` 53, `test_b2_s1_cli` 78, `test_m76_b4b1_impl_golden_tg1` 2 (the tg1 golden: a shipped chain's facts unchanged), `test_m76_b4b1_fe_golden_tg1`, `test_m76_b3_fe_golden_cli`, `test_p371_closures` 12, `test_p371_baseline` 102, `test_p311_closure` 14, `test_m63_predictor` 59.
- **`test_m76_b4b1_fe_support.py`** has no tests (rc 5), as in round 1.
- **10 files fail only because `src/` is empty here:**
  - `p475s1/test_fixtures_selfcheck`
  - `test_b2_fix2`
  - `test_b2_fix_chain`
  - `test_b2_frozen_add_census`
  - `test_b2_frozen_add_support_check`
  - `test_b2_frozen_fix_cases`
  - `test_b2_frozen_s7_locks`
  - `test_b2_s7_locks`
  - `test_b2_s8c_chain`
  - `test_b2_s9_harvest` (1 error)
- **The classification:** I reran those 10 together with `--maxfail=200`: 144 failed, 3 errors, 289 passed, 1 skipped. All 147 exception lines are `FileNotFoundError` under `src/mlx-vlm/…` (140) or `src/mlx-serve/…` (7). Nothing failed for another reason.
- **Two files are new to the fork-dependent list** compared with round 1 (`test_b2_frozen_add_census`, `test_b2_frozen_add_support_check`). My wider grep picked them up; they fail on the same missing `src/mlx-vlm/dev/p369_phase2/pins.json`. I leave them for the gate.

## Pinned hashes and tags

- `chain_core.py`, `chain_ops.py` and `run_tg1_chain.py` changed again. Their chain lifecycle hashes and the campaign chain-entry closure differ from round 1's, as round 1's did from `main`.
- The stage-3 campaign-core tag must therefore be cut from the final code. No finished run is re-checked, so none is invalidated.
- `m87_s3_tg1.py` is not in the chain closure: I added no import to the chain files.
- `arm_identity.py` and the probe closure are untouched, so `probe_code_sha256` and the generation identity do not change.

## Choices taken (simpler where the spec left one)

1. **Restore evidence:** the counter delta OR the route lines (`live`/`apc`/`copy` with `restored_tokens > 0`) of the item's log window. The window, not request ids, binds the lines to the item: one item per invocation, after the gate and the reset, title agent and compaction off.
2. **Request count:** the export's assistant messages, or `request_usage` if it names more. Route-line counts are recorded but not required to equal it (a cold replay prints two lines for one request).
3. **The after-item read** happens right after the probe exits, without waiting for `in_flight == 0`. A straggler can only move counters after the bracket closes, and the next reset waits for it.
4. **Messages come from the export,** because it holds reasoning, error text and every request. The events path stays for the existing unit tests.
5. **An item absent from one arm's slot table** (as opposed to a DNF) is still refused as before ("different sessions or items"). "Missing in one arm" is taken to mean a DNF / no transcript.

## Not satisfied, unverified, or worth knowing

- **Worker stderr log path:** taken from stage 1's `worker_log_path` rule, not from mlx-serve source (not readable here). If wrong, the APC smoke's `check` refuses every multi-request item; nothing is graded falsely.
- **Port 8091 was reached by my test runs:** in my first run after the change, the 4 cases of the candidate's `test_the_pool_reset_must_answer_cleared…` reached `ChainOps.worker_metrics`, which sends `GET http://127.0.0.1:8091/metrics`. That breaks the brief's rule. The calls were read-only, and the tests then failed. Each case made up to 60 such attempts in that one run; I don't know whether anything was listening. I then stubbed `worker_metrics` in the test helper `_ops`, so no test in these files reaches a port now.
- **Round-1 defect fixed outside the list:** the export shape in `first_request_reuse`, under item 5 above.
- **Tests that need the fork:** the 10 files listed above fail here only for the empty `src/`. They run at the gate.
- **Checker F4 (no change asked):** whether the shipped worker ever reuses across sessions on an item's first request is still unverified until the shipped smoke runs through `check`.
