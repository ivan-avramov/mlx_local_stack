# Fix round 1: `bench.m87_s2_served` against spec s45 v0.3

Implementer's report. Copy: `instr/` (uncommitted: `benchmark/bench/m87_s2_served.py`, `benchmark/bench/tests/test_m87_s2_served.py`,
`benchmark/bench/stack_gate_lanes.json`). Spec v0.3 read from `main` (`git show d4ca88821:docs/specs/s45-m87-s2-measure.md`): the path
outside the copy could not be opened from this session. No server, router, model, Docker or port was touched.

## Result

- Candidate tests: **53 passed** (52 + F17's). Checker's tests: **39 of 40 passed** (with the candidate's 53: 93 tests). All 11 that
  failed before now pass. One checker INVAR test that passed before now fails, because F10 requires it to (see "Not satisfied").
- Both files together after F17: 93 tests, 92 passed, 9.0 s.
- Lines after F17: module **1,585** + tests **812** = **2,397** (limit 2,400).

## Per finding

| # | what changed | test (candidate module) |
|---|---|---|
| F1 | `resolve()` now writes **every** usable option. A `kept_end` option holds two positions: `at` (the kept end) and `prompt_end` (mode `src_end`: the source's served prompt_tokens − k, where k = source rendering − common prefix of the two renderings), plus `carries` (the fixed text; `null` for a carried answer). `start_window()` picks at compare time: kept end when the arm's recorded answer equals `carries` byte for byte and has no tool call, else the prompt end. It takes the largest option, capped at prompt_tokens − 1 (schedule field `min_read: 1`, stated in `rule`). Check 6 uses the chosen window. An option that cannot be written down is dropped only where another kept end's source prompt covers it (`alt/A/t3`: the kept end of t1 lies inside t2's prompt); otherwise freeze still refuses. | `test_F1_after_an_answer_the_start_follows_the_recorded_answer` (k = 1, the trial shape; tool t2 637 → 636; regen t2r reads 1 token; an apc at the kept end after a differing answer → start FAIL) |
| F2 | Each row gets `input_sha256`: the body with tool-call ids normalised (`tool_call_id` dropped, `tool_calls` reduced to type + function). Checks 1 and 3 and the partition use it; `sent_sha256` (the wire hash) is kept. | `test_F2_tool_turns_compare_inputs_with_the_call_ids_normalised` |
| F3 | `serve()` records `cuts`: `store=1 boundary=N … phase=prefill` lines of the request (`S1.STORE_RE`). The schedule records `last_user`, the start of the last user turn. `extra_cuts()`: a cut is known if it is within TOL of the last user turn or of prompt_tokens. Check 3: differing answers with an extra cut in this or an earlier request of the case are listed, with the cuts; without one, FAIL. | `test_F3_prefill_cuts_known_and_extra` |
| F4 | An apc first turn that asks for its marker and has no content → VOID. A media answer without content → VOID (through F7). The verdict has `cold_only_kinds` (kinds whose compared pairs all started at 0) and `reuse_coverage`. A cancel still in flight after `CANCEL_SETTLE_S` raises a harness fault: the case reruns once, then the run aborts. | `test_F4_cold_only_kinds_and_a_stuck_cancel`, `test_seeded_fault[F4-no-media-content]` |
| F5 | `no_call()`: when a carried tool result's source turn made no call, that request and the rest of its case are not sent. Rows are recorded with `skipped`; compare makes the kind VOID. No `call_none` is ever invented. Capacity C t3 is now `C t2 + assistant {"tool_calls": [fixed call]} + tool result`, with no `tools` list. | `test_F5_no_invented_tool_call_and_a_capacity_tool_turn` |
| F6 | `fact(case, chat)` (`KEY-xxxxxx`) is planted mid-passage in every passage chat. The warm turns of `alt`, `shared_system`, `missing_id` and `same_id` ask for it (`FACT_Q`); requests carry `fact`. An apc answer without its own code → FAIL if apc-cold gives it, VOID if not. Another chat's marker **or** code in any non-`old` arm → FAIL. | `test_F6_a_planted_code_per_chat`, `test_seeded_fault[F6-own-code-missing / F6-neither-has-it / F6-another-chats-code / foreign-code]` |
| F7 | `media_grade()`: pass only when the right colour and shape are named and no other; FAIL when a wrong one is named instead of the right one (the palette plus `OTHER` colour and shape words; white excluded); otherwise VOID, applied to `legacy`, `apc` and `apc-cold`. Known positive: `old` must name the old colour and not the new one. | `test_F7_media_answers`, `test_seeded_fault[F7-known-positive-both]` |
| F8 | A cancel row on legacy/apc/apc-cold whose cancel is not (`closed_at_cut` True, `ended` "cut") → VOID for the cancel kind. | `test_seeded_fault[F8-cancel-not-cut]` |
| F9 | `arm_set_problems()` in `cmd_compare`: `legacy` and `old` gitlinks against `DEFAULT_PINS`; `apc` and `apc-cold` must share pins, registry sha, instrument sha and arguments (`arm` aside); otherwise refused (rc 2). An apc-cold row with `cached_tokens` ≠ 0 → VOID. | `test_F9_compare_checks_pins_and_one_build`, `test_seeded_fault[F9-cold-not-cold]` |
| F10 | `pool_facts` keeps the losses in the pool's order. A request's losses must equal the first k of the LRU order. A loss before D t1 → FAIL. The three second turns (and D t2) must reach 99 % whatever is reported lost. The `/v1/completions` row's pool facts are checked when published: a loss there → FAIL, and membership, extras and backings are checked too. After any report without pool facts, a membership mismatch → VOID. | `test_F10_capacity_losses`, `test_capacity_wrong_victim_and_transport` |
| F11 | `capacity_gate(..., max_hot=2)` → VOID unless the limit is exactly 45 GiB and `apc_max_hot` is 1 or 2. Served prompt_tokens ≠ frozen → VOID (rows now carry `frozen_prompt_tokens`). `cmd_capacity` passes `a.apc_max_hot`. | `test_F11_capacity_grades_only_at_its_settings` |
| F12 | A `/v1/completions` report with no `prefill` or `decode` window → VOID. | `test_F12_completions_work_must_be_observed` |
| F13 | `--resume`, `record_key`-based resume and the `.aborted.<k>.json` series are removed. Preflight refuses if `<out>` or `<out>.aborted.json` exists. Launch and teardown are shared in `session()`. Capacity writes the record after every row; a malformed chat response aborts with the row on disk; a grading exception keeps the record (`gate.error`, rc 1). | `test_F13_no_resume`, `test_F13_capacity_grading_error_keeps_the_record` |
| F14 | `log_text()`: a missing or empty worker log is a harness fault on every arm. On `apc` **and** `apc-cold` it waits up to `ROUTE_WAIT_S` = 10 s for the request's route line, then faults. Compare: apc `cached_tokens` ≠ the route line's `restored_tokens` → FAIL (start). | `test_F14_route_line_and_worker_log` |
| F15 | `run --cases a,b,c` (unknown names refused; status `smoke`; `rec["cases"]`); `--limit-cases` is removed. `record_problems` accepts an `old` smoke whose `cases == ["image_swap"]` and that covers exactly that case. | `test_F15_old_with_the_swapped_image_only` (+ checker `test_V02_run_cases_…`) |
| F16 | `freeze-capacity --extra-record <branch\|root>:<chat_id>` (repeatable, validated) fills `expected_extra_records`, sorted. | `test_F16_freeze_capacity_extra_records` |

"Fails without the fix": I ran the 17 `test_F*` functions against the original candidate (copy kept in the scratchpad, then
restored and checked with `cmp`). 6 fail on assertions (F10, F11, F12, F13 ×2, F16). The other 11 error at fixture setup: the
rebuilt fake server calls `M.start_window`, which the original lacks. That shows they cannot pass on the original, but not which
assertion would catch each fault. The `test_seeded_fault[F*]` cases share that fixture, so they also cannot pass on the original.

## Tests that followed the spec (changed or retired)

- `test_case_table_and_expected_starts`: rewritten for the `options` structure (kept end, prompt end, `carries`).
- `test_transport_error_aborts_and_resume_reruns_the_case`: retired with F13, replaced by `test_F13_no_resume`.
- `test_run_rechecks_the_arm_at_the_end`: `limit_cases=1` → `cases="alt"`.
- The fake server (`parity_reply`) used to start at the frozen kept end (`e["hi"]`). It now uses `M.start_window` over its own
  answers and logs a route line on apc arms. Its media answers ("It is a red square.") differ from the fixed history text, so
  media t2/t3 follow the prompt-end path. `crossing/L/t1` answers exactly the fixed text, so the kept-end path is also exercised.
- The older per-fault compare tests are folded into `test_seeded_fault[...]` (same faults, same verdicts); `test_fault_lower_reuse_from_the_server` is dropped (covered by `lower-reuse` and F2).
- Checker's `test_INVAR_resume_refuses_a_record_whose_registry_sha_differs` is retired by the brief. It still passes: the second run is refused because `<out>` exists.
- Checker's `test_INVAR_no_home_path_in_a_record` passes `limit_cases=1`, which is now ignored, so it runs the whole schedule. It passes.

## Not satisfied

- **Checker `test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes` (second half) now fails.** Its fixture adds the root
  record to every row except the `/v1/completions` row. F10 says that row's pool facts are checked when it publishes them, and the
  fake publishes them, so the gate reports "records not written down" there. The spec says the same thing: "after each retire the pool
  reports … the written-down branches and roots". I did not weaken F10 to keep that test passing. The checker's fixture would need to
  give the completions row the root too.

## Calls I made (for the cold read)

1. Unwritable options are dropped only when dominated (F1 above). The alternative, refusing, made `alt/A/t3` unfreezable.
2. Media "unscorable → VOID" applies to `legacy`, `apc` and `apc-cold` ("anything else is VOID for that row"). The empty
   marker-turn VOID applies to `apc` only, as written.
3. The planted-code check grades `apc` against `apc-cold` only; legacy is not graded on it.
4. Route-line wait: both APC arms. On legacy, a request window without SABLE lines is not a fault (the trial's legacy rows have
   `routes: []`, `memory: null`); a missing or zero-size log is.
5. Capacity does not fault on missing memory lines (VOID instead). The spec's route-line rule is about the parity start, and the
   checker's `test_INVAR_capacity_void_exit_code_is_4` expects rc 4.
6. A `/v1/completions` row without pool facts is not a VOID by itself, but later membership mismatches become VOID (the run is "blind").
7. "Started cold" for apc-cold means `cached_tokens == 0`. "Cold-only kind" means every compared pair had `cached_tokens == 0`.
8. A capacity transport error is rc 3 (FAIL) only when the launch was stopped cleanly; otherwise rc 1.
9. `capacity_gate` keeps a 3-argument call working (`max_hot` defaults to 2) because the checker calls it that way.
   `cmd_capacity` always passes the real value.
10. The verdict's `records` block now holds the shas, arguments and pins of each record (`record_key` was removed with resume).

Not verified: the real Ornith/Qwen tokenizer schedule was not re-frozen (no tokenizer or model was loaded). The k = 1 prompt-end
shape comes from the trial facts, not from a freeze with the real template.

## Commands run (cwd = the copy)

1. `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=20 benchmark/bench/tests/test_m87_s2_served.py ../IC/tests/test_m87_s2_check.py`
   - before the fixes: 11 failed, 59 passed (the checker's 11).
   - final: **1 failed, 91 passed in 5.03 s** (the failure is the F10 conflict above).
2. The same command with `-k "F1_ or … F16_"` against the original module: 6 failed, 11 errors; the fixed module was then restored and checked with `cmp`.
3. `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m bench.stack_lanes refresh-shared --by implementer`
   → "1 change(s) … changed bench/m87_s2_served.py … fingerprint 22336e7f95d6 -> 101625650e72 over 289 files; wrote stack_gate_lanes.json". Run after the module's last byte.
4. `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=20 benchmark/bench/tests/test_c432_impl_lanes.py` → **93 passed in 3.05 s**.

## Final line counts

| file | lines |
|---|---|
| `benchmark/bench/m87_s2_served.py` | 1,585 (after F17; 1,580 before) |
| `benchmark/bench/tests/test_m87_s2_served.py` | 812 (after F17; 818 before) |
| total | **2,397** (< 2,400) |
| tests' wall time | 5–9 s with the checker's (5.0 s before F17, 5.4–9.0 s in the three runs after it) |

## F17

**Finding:** the known positive never fired. With the picture swapped in the first turn, `old` reuses nothing and answers right. It
shows its fault only when the picture is swapped in the history of a later turn with thinking off (spec bc18bc9f6, "The swapped image";
trial schedules `../runs/smoke/swaphist-{ornith,v}.json`: t1 = system + question with swap_a; t2 = system + question with swap_b +
"Noted." + "Look again…").

**Fix** (`build_cases`, the `image_swap` block, +5 lines): two chats of the trial's form.
- **K, thinking off:** t1 = system 13 + `MEDIA_Q` with `swap_a.png` (green square). t2 = system 13 + `MEDIA_Q` with `swap_b.png`
  (yellow circle) + the fixed answer "Noted." + `MEDIA_AGAIN`. It carries `old_answer` green square, and its expected start on `apc` is
  `("anchor", K/t1, 1)`, before user 1 as before. t3 = t2 + "Noted." + `MEDIA_AGAIN`, which continues the swapped history; its
  candidate is the kept end of K/t2, which falls back to K/t2's prompt end because the served answer is not "Noted." (F1 rule).
- **M, thinking on:** t1 and t2 the same (system 17), no `old_answer`, no third turn.
- Every turn of both chats carries `answer`, so all five are judged as media answers. The only fixed history answer is "Noted.", which
  names no colour or shape. The rid `image_swap/K/t2` stays the swapped turn (yellow circle, old answer green square), so the seeded
  faults "known-positive", "old-is-exempt" and "F7-known-positive-both" and the checker's tests that name it are unchanged.

**Test:** `test_F17_the_picture_is_swapped_in_the_history`. It asserts:
- the five rids, with K thinking off and M thinking on, and `old_answer` only on K/t2;
- one media message, at index 1, and later turns longer than two messages, so the picture sits in the history;
- no assistant message names a colour or shape (the schedule's media palette plus `OTHER`);
- both swapped turns expect "before user 1" at a fixed `abs` position > 0. This moved here from `test_case_table_and_expected_starts`;
- an `apc` "a green square" on K/t2 or M/t2 → FAIL, so both are media-judged.

With the block reduced to the old one chat (K, thinking on), the test fails at the rid list (1 failed). The fix was then restored.

**To stay under 2,400 lines**, I shortened 15 test lines without changing what the tests check: `served_tokens`, `mutate`, `write`,
`verdict`, `run_args`, `cache_reset`, `s1_file`, `cap_reply`, and one assert each in `test_run_checks_and_records`, F6 and
`test_compare_refuses_an_incomplete_record`.

**Commands (cwd = the copy):**
1. Both test files, `--maxfail=20`: **1 failed, 92 passed in 5.44 s**. The F17 test against the one-chat block: 1 failed. With the fix
   restored, before the line cuts: 1 failed, 92 passed. After the cuts: **1 failed, 92 passed in 9.03 s**. The single failure each time
   is the F10 conflict `test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes` (see "Not satisfied").
2. `stack_lanes refresh-shared --by implementer` after the module's last byte: "1 change(s) … bench/m87_s2_served.py … fingerprint
   101625650e72 -> a1cbc27e3cf4 over 289 files; wrote stack_gate_lanes.json". After the test cuts: "0 change(s) … a1cbc27e3cf4 ->
   a1cbc27e3cf4".
3. `test_c432_impl_lanes.py`: **93 passed** (4.27 s after the first refresh, 5.33 s after the second).

**FYI, `edit/X/t2` on Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed** (`stop`, 1,782 tokens, empty content): it stays unjudged as
before. The empty-content VOID applies only to `asks_marker` first turns and media rows; I made no change for it.

**Not done:** the served `old` arm was not rerun on the new schedule, because no server is allowed in this job. So it is still
unverified on the box that K/t2 reproduces the trial's "Green square" under the frozen schedule (system prompt 13 at 200 words,
not the trial's).
