# Check report: `benchmark/bench/m87_s2_served.py` (candidate-1.diff) against spec s45 v0.2

Applied as given (`git apply ../I/candidate-1.diff`); no candidate code or test was changed. Not repeated: the candidate's own tests (29 passed per the brief) and the stage 1 regression set.
Ran: `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 ../IC/tests/test_m87_s2_check.py`
-> **41 tests, 30 passed, 11 failed, 1.7 s.** All 11 failures are the intended ones; I looked at each failure message (reasons below). No server, router, model, Docker or port was touched.

## 1. The list as first written (before opening the candidate)
Verbatim in `../IC/list.md` (written from spec v0.2 + s44 v0.6 alone). Headings: verdict/exit/records; Part P checks 1-6 with edges; Part C; failure paths and wrong-verdict hunting.

## 2. Tests added (`../IC/tests/test_m87_s2_check.py`)
Class: DEFECT = reproduces a defect; V02 = new behaviour of spec v0.2 (expected missing); INVAR = unasserted specified behaviour / invariant.

| test | class | outcome |
|---|---|---|
| test_DEFECT_two_losses_in_one_request_are_not_both_compared_with_the_same_lru_chat | DEFECT (designer's finding) | FAIL: "D/t1: dropped B, the least recently used chat is A" |
| test_DEFECT_the_losses_are_checked_in_the_order_of_the_pool_not_alphabetically | DEFECT (same root, plus `sorted()` of the loss list discards the pool's drop order) | FAIL, same message |
| test_DEFECT_reuse_is_not_judged_when_the_bodies_differ | DEFECT | FAIL: verdict PASS with apc 3 tokens below legacy on tool/T/t2 |
| test_V02_an_extra_prefill_cut_in_an_earlier_request_lists_a_differing_answer | V02 | FAIL: `edit/X/t2: equal start ... different answers` (false FAIL) |
| test_V02_the_row_records_the_prefill_cuts | V02 | FAIL: `store=1 boundary=777 phase=prefill` is not on the row |
| test_V02_cold_only_kinds_are_named | V02 | FAIL: verdict names nothing (`swap` is cold-only on every arm) |
| test_V02_reuse_coverage_is_shown | V02 (weakly specified: key/line name is mine) | FAIL: no reuse/coverage field |
| test_V02_an_empty_media_answer_in_apc_is_void_not_pass | V02 | FAIL: PASS |
| test_V02_an_empty_first_turn_marker_answer_in_apc_is_void | V02 | FAIL: PASS |
| test_V02_run_cases_runs_the_named_cases_as_a_smoke | V02 | FAIL: `SystemExit 2`, no `--cases` option (only `--limit-cases`) |
| test_V02_a_cancel_still_in_flight_after_the_settle_time_is_a_harness_fault | V02 | FAIL: rc 0, waits `CANCEL_SETTLE_S` then goes on silently |
| test_V02_void_never_hides_a_fail | V02-adjacent | passed |
| test_INVAR_a_cut_only_in_a_later_request_does_not_excuse_an_earlier_difference | INVAR (guards the fix of the cut handling) | passed |
| test_INVAR_reuse_one_lower_value_with_equal_bodies_fails | INVAR | passed |
| test_INVAR_start_window_edges (lo, lo-1, hi, hi+1) | INVAR | 4 passed |
| test_INVAR_every_answer_field_is_compared_at_an_equal_start (reasoning, tool calls, finish reason, completion count) | INVAR | 4 passed |
| test_INVAR_an_empty_answer_elsewhere_is_not_void | INVAR | passed |
| test_INVAR_difference_against_cold_alone_is_listed_never_a_verdict | INVAR | passed |
| test_INVAR_fail_beats_void; test_INVAR_missing_cold_control_is_void | INVAR | passed |
| test_INVAR_compare_exit_codes_fail_3_void_4 | INVAR | passed |
| test_INVAR_a_smoke_record_is_never_graded | INVAR | passed |
| test_INVAR_no_home_path_in_a_record (home path in launch and worker argv) | INVAR | passed |
| test_INVAR_resume_refuses_a_record_whose_registry_sha_differs | INVAR | passed |
| test_INVAR_capacity_base_rows_pass; _reuse_99_percent_edge; _window_exactly_at_the_limit_passes_one_byte_above_fails | INVAR | passed |
| test_INVAR_a_dropped_chat_that_still_reads_its_history_fails; _a_chat_that_stays_must_lose_nothing | INVAR | passed |
| test_INVAR_fourth_chat_displacing_nothing_is_void_not_pass; _missing_pool_facts_are_void_never_pass; _completions_window_set_must_start_at_its_charge | INVAR | passed |
| test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes | INVAR | passed |
| test_INVAR_a_wrong_second_victim_still_fails (guards the fix of the two-loss defect) | INVAR | passed |
| test_INVAR_capacity_void_exit_code_is_4 | INVAR | passed |

## 3. Findings (file:line; scenario under the supported conditions; severity)

1. **`capacity_gate` compares every loss with the same LRU chat** - `m87_s2_served.py:1228-1233`. `lru` is built once before the loop over `facts["lost"]`, and `alive.discard(name)` does not rebuild it. With a good worker that drops A then B at D t1 (LRU order A, B, C; plausible at `apc_max_hot` 1 or a tight limit) the second drop is reported "dropped B, the least recently used chat is A": a **false FAIL** of criterion 3. Also `pool_facts` sorts the losses alphabetically (`:1125`), so the pool's drop order is lost: with ids that sort against use order even a single correct pair fails. Fix by comparing the set of dropped chats with the first k of the LRU order. **Major.**
2. **Check 1 is skipped whenever the bodies differ** - `:1004-1008`. Tool-call turns carry the server's call id, so apc and legacy bodies always differ (the candidate's own test asserts it for tool/T/t2). Reuse of those turns is never compared. A worker whose reuse is lower by up to the start window (8 tokens) passes check 2 and check 1: **PASS on a bad worker** for criterion 1 on exactly the "tool-call turns lose no reuse" case. Compare reuse whenever both prompts have the same token count (the id has the same length) or compare against the schedule's expected start per arm. **Major.**
3. **Prefill cuts unknown (v0.2 check 3)** - `partition` (`:947`) is built from rids, cached counts and sent hashes, never from the worker's `store=1 ... phase=prefill` lines, and rows do not record them. A good apc worker that captures a shared prefix or interval cut gives a different answer to legacy at an equal start, as the spec says it may: the instrument reports **FAIL** (`:1026`). **Major (false FAIL on a good worker)**, expected from v0.1.
4. **An answer without content is not VOID (v0.2 check 4)** - `:1036-1047`. Empty `content` on a media request or on a first turn that asks for its marker (cut by the token limit while thinking) passes both the colour and the marker check silently: **PASS on a worker that proved nothing.** **Major**, expected.
5. **Cold-only kinds not named; reuse coverage not shown (v0.2)** - verdict dict (`:1071`). A run in which a kind was only compared cold reads as a full PASS. **Minor**, expected.
6. **`run --cases` missing (v0.2)** - parser `:1356`, `cmd_run` `:869`; only `--limit-cases N` exists. **Minor**, expected.
7. **Settle fault missing (v0.2)** - `serve` `:773-776`: after `CANCEL_SETTLE_S` the loop ends without a fault, so a cancelled request still running contaminates the next turn silently. **Minor/major**, expected.
8. **By reading only, no test (could not be tested without a real answer text):** `media_wrong` (`:931`) flags any other palette colour or shape word anywhere in `content`; an answer such as "red square, not blue" is a **false FAIL**. **Minor.**
9. **By reading only:** `expected_extra_records` is always `[]` (`:1190`), so a branch or root that the pool legitimately keeps (a shared prefix of the chats' prompts) gives FAIL "records not written down"; the spec says branches and roots are "written down before the run". **Minor**, the freeze cannot know them; a designer's call.
10. **Note for the designer (spec, not the candidate):** four 255K chats at roughly 5.3 GB each is about 21 GB of the 45 GB limit; if the worker reports no loss at D t1, the candidate returns VOID ("displaced nothing"), correctly, but every run may then VOID. Whether the limit counts the weights decides it.
11. Records scrub only the home path (`s34.scrub`), not a user name or host name (spec: none in a record). No source in the rows was found that carries either; **minor**, not reproduced.

## 4. Defects I could not reproduce
- Home path in a record (launch and worker argv carrying it): clean. - Resume with a changed registry sha: refused (rc 2). - 99 % edge, limit edge (equal passes, +1 byte fails), start-window edges, exit codes 3/4, smoke refused: all behave to the spec.

## 5. Faults in the implementer's tests
- Report says 30 tests, 29 ran (miscount, as the brief says).
- The fake server always starts exactly at the expected position and always answers identically per arm, so check 1 is never exercised on the carried-body kinds; the tool kind's differing bodies are asserted but not followed to their consequence (finding 2).
- The "no home path" assertion (`test_run_checks_and_records`) is vacuous: the fake launch argv is `["fake"]`.
- The capacity fake evicts one chat at a time, so the two-loss path is never run.
- No test of the 99 % or the 45 GB edge, nor of a missing/unreadable memory report.

## 6. Deviations from the specification
Items 3-7 above (v0.2 additions, expected). Beyond v0.2: items 1 and 2. The candidate's choice that a compared pair includes cold pairs (impl. report 7) agrees with the spec's wording and is what makes finding 5 matter.

## 7. Verdict
**Fix, then merge.** Fixes: (1) per-loss LRU in order, set-based; (2) reuse check where bodies differ only by server-generated ids; (3) read `store=1 boundary=N phase=prefill` lines, record them on the row, list differing answers with the explaining cut; (4) VOID on an empty answer for media/first-turn-marker rows in `apc`; (5) name cold-only kinds and show reuse coverage; (6) `run --cases`, status `smoke`; (7) settle fault. The 11 failing tests are the fix round's targets; the INVAR tests guard against over-fixing (a cut only in a later request must not excuse an earlier difference; a wrong second victim must still FAIL).

---

# Second delivery (fixed candidate: spec v0.3, candidate-2 plus the designer's F18 by hand)

Ran: `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 ../IC/tests/test_m87_s2_check.py`
-> **50 passed in 3.9 s** (40 carried from the first delivery after the two changes below + 10 new cases from 5 new test functions). The candidate's own 52 were not repeated. No server, router, model, Docker or port was touched. The real records were read only.

## Tests amended and removed
- **Amended:** `test_INVAR_an_unwritten_extra_record_fails_and_a_written_one_passes`. Its fixture left the root out of the `/v1/completions` row; F10 and the spec ("after each retire the pool reports ... the written-down branches and roots") check that row's pool facts, so the old fixture was wrong. It now adds the root (and the backing) to every row from the first one for the PASS half and from row 5 on for the FAIL half. Passes.
- **Removed:** `test_INVAR_resume_refuses_a_record_whose_registry_sha_differs` (retired with `resume`; `--resume` no longer exists).

## Each first-delivery finding against its fix
| # | finding | resolved? | how I know |
|---|---|---|---|
| 1 | two losses compared with the same LRU chat | **yes** (F10) | my `test_DEFECT_two_losses...` and `..._order_of_the_pool...` failed before, pass now; `test_INVAR_a_wrong_second_victim_still_fails` still passes; read `capacity_gate` `:1436-1443` (names vs `lru[:k]`, pool order kept in `pool_facts`) |
| 2 | reuse not judged when bodies differ | **yes** (F2) | `test_DEFECT_reuse_is_not_judged...` failed before, passes; read `input_sha` `:658` (call ids dropped, `tool_calls` reduced to type + function); check 1 uses `input_sha256` |
| 3 | prefill cuts | **yes** (F3) | 3 V02 tests failed before, pass; new edge tests (below): a cut at last user turn ±TOL is known, ±(TOL+1) is extra; the prompt end ±TOL is known |
| 4 | empty media / marker answer is PASS | **yes** (F4, F7) | both V02 tests pass; `media_grade` `:1066`, marker-turn VOID `:1216` |
| 5 | cold-only kinds, reuse coverage | **yes** (F4) | both V02 tests pass; `cold_only_kinds` / `reuse_coverage` in the verdict |
| 6 | `run --cases` | **yes** (F15) | V02 test passes through `main()`; status `smoke`, `compare` refuses it; new test: `old` smoke is accepted only with `cases == ["image_swap"]` and exactly that case's rows |
| 7 | settle fault | **yes** (F4) | V02 test passes (rc != 0 after two faults); `serve` `:911-915` |
| 8 | `media_wrong` false FAIL on "red square, not blue" | **changed, partly open** | `media_grade` now returns VOID (not FAIL) for an answer that names the right and a wrong one; a good worker that explains itself that way VOIDs. Inspection only |
| 9 | `expected_extra_records` always empty | **yes** (F16) | `--extra-record`; the amended test passes |
| 10 | D t1 may displace nothing at 45 GiB | open, designer's call | unchanged: VOID "displaced nothing" |
| 11 | user/host name scrub | declined by the designer | unchanged |

## Inspection of the fixes against real data (read-only, `../runs/`)
- **F1 / F18 positions.** The new schedules `p1/ornith.json` and `p1/v.json` hold exactly the trial's shapes: `tool/T/t2` prompt end `src_end k=1` (636 of 637, as served), `edit/X/t2` and `regen/X/t2` `k=1`, `regen/X/t2r` prompt end 3163 of 3164, `cancel/C/t2` window [3087, 3095] of a 3,096-token source (the trial: 3080 of 3081). `swap/X/t2` and `cancel/C/t1` are cold.
- **Token parity.** Of the 11 requests per record whose frozen body equals the new schedule's, the only text-only one, `tool/T/t1`, was served at 637 = frozen on both models, so the VOID guard does not fire on the real tokenizers. The media and carried requests differ (as designed, they use `from_end`).
- **Route line.** In `apcA-ornith.json` every `routes[].restored_tokens` equals `cached_tokens` (all 45 rows), so the F14 equality does not FAIL a real APC worker; the legacy rows have `routes: []`, which F14 allows.
- **Cancel rows.** Real `cancel` dicts are `closed_at_cut: True, ended: "cut"` on legacy and apcA; F8 does not VOID them.
- **Known positive.** `swaphist-old-*.json`: "Green square" at 340 / 325 tokens reused; `compare` would count it (old colour named, new colour absent). The record is `status: complete` without `cases`, so it is not an `old` smoke of the new kind; it was made by the first candidate and is not gradable anyway (other schedule sha).
- **Not possible:** a full `compare` on the real records. They carry the first candidate's schedule and row shape (no `input_sha256`, `cuts`), so `compare` refuses them on the schedule sha; I did not force it.

## New tests (5 functions, 10 cases) in `../IC/tests/test_m87_s2_check.py`
| test | class | outcome |
|---|---|---|
| test_INVAR_F18_the_cancelled_chats_next_turn_starts_at_its_prompt_end_not_before_user_1 (window edges, "before user 1" and cold now FAIL) | INVAR (the F18 hand change had no test) | passed |
| test_INVAR_F18_the_prompt_end_option_needs_the_common_prefix_within_tol_of_the_source (tail 3, 8 kept; 12 dropped, freeze with a custom renderer) | INVAR | 3 passed |
| test_INVAR_F3_a_cut_within_tol_of_the_last_user_turn_is_no_extra_cut (0, +TOL known; +TOL+1, -TOL-1 extra) | INVAR | 4 passed |
| test_INVAR_F3_the_prompt_end_is_a_known_cut_too | INVAR | passed |
| test_INVAR_F15_an_old_smoke_must_hold_the_swap_case_exactly | INVAR | passed |

## New findings (none is a blocker)
1. **minor, `m87_s2_served.py:1186-1196`:** the extra-cut excuse is per case, not per chat (the spec says "its case"). In `shared_system` the shared-prefix capture in `U/t1` excuses a different answer on `S/t2`, whose own history has the same partition as legacy's. Scenario: a good APC is unaffected; a bad one that contaminates `S/t2` from `U`'s root and also differs in wording escapes check 3 and is listed. The planted-code check (F6) still FAILs a wrong code, so only a contamination that keeps the code survives. Not tested (it follows the specification's wording).
2. **minor, `:1432-1434`, `:1448`:** a `/v1/completions` row without pool facts sets `blind` for the rest of the run. A worker that loses a chat on that request (scope 7's exact failure) then yields VOID, not FAIL, at D t1 and the third turns. Reasonable when the batch route publishes nothing; a worker that publishes nothing on that row can hide the loss behind a VOID. The designer's call 6 states this; reported for the record.
3. **minor, unverified, `cmd_capacity` `:1502-1503`:** the memory report is read straight after the response, with no wait like the route line's 10 s. If the retire window lags the HTTP response, a good worker VOIDs every row ("windows unreadable"). Stage 1 reads the same way; I could not check the real lag.
4. **minor, `compare` `:1255-1265`:** `instrument_sha256` is compared only between `apc` and `apc-cold`; a `legacy` or `old` record made by another instrument revision on the same schedule is accepted, and a row without the new fields would crash `compare` with a `KeyError` instead of a refusal (`cmd_compare` catches `KeyError` only around the loading). The schedule sha protects the real flow today.
5. **minor, design, `media_grade`:** the real `apcA-ornith` `video/V/t1` answered "red rectangle" for the red square: FAIL ("rectangle" is in `OTHER`). Here it also differs from legacy's "red square" at a cold first turn, so the equality check FAILs it too; but where only the wording of a good model differs (cold in both arms), a model's own wobble gives a FAIL that is not the cache's. F6 grades against `apc-cold` for exactly this reason; media does not. Designer's call.
6. **note:** the `old` arm on the frozen K/t2 is still unverified (the implementer's own caveat: the system prompt is not the trial's).

Defects introduced by the fixes that I looked for and did not find: a good APC FAILing or VOIDing on the real shapes (positions, route lines, cancel dicts, token parity above); a bad one PASSing the start, reuse, equality, wrong-picture, wrong-chat, planted-code or capacity checks (each re-traced with small invented records in the new and old tests).

## Verdict
**Merge.** All first-delivery findings that the specification supports are fixed, each shown by a test that failed before or by inspection; the amended and removed tests are as the designer ruled. The findings above are minor; items 2 to 5 are best taken at the next served trial (record whether the memory report lags, and whether apc-cold wobbles on media).
