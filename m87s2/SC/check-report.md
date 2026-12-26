# Check report: M87 stage 2, Part S (the witness), candidate-1

Checker's copy: the worktree `m87s2/instr-check` with the candidate staged. Nothing in the candidate was changed. My only files are in `../SC/`.
Specification: `s45` v0.6 Part S; `s44` scope 1 to 6 and criterion 2.

## Verdict: FIX THEN MERGE

The instrument is sound where the copy is taken at a capture (prompt end, anchor and interval points). It cannot fail on the retained end of a turn,
which is the state most restores start from. Fixes 1 to 3 below are needed before the first served run, because that run could
answer PASS on a pool that hands out a damaged state. Fixes 4 to 6 are small.

## 1. The list, as first written (before I opened the candidate)

```
# Checker's list (written from the specification alone, before opening the candidate)

Spec: s45 v0.6 Part S; s44 scope 1-6, criterion 2.

## What I will test

L1. Independence of the witness copy of a kept state. The copy at capture must be taken from the live cache at the boundary where the
    pool keeps the state, not from state the pool has since converted (cut, compacted, moved). A fault injected in a conversion after the
    capture must show as a row difference. Damage a row / keep a later recurrent state at the moment after end_request; the instrument must FAIL.
L2. Reference: copy made by the A1 harness code, never by the code under test (`apc_serial`'s own copy/convert functions).
L3. Restore check compares handed cache vs copy for that boundary AND those tokens (key = boundary + token prefix), not only the boundary.
    Equal-if-ANY-copy: two copies for one key (different content) - a restore equal to the wrong one must not pass; two writes of the same key
    by different histories (chat A vs chat B same tokens but different write history) must be distinguished or flagged.
L4. Comparison of used rows only, bit for bit (dtype, shape, NaN handling: NaN==NaN or not?; -0 vs +0; bytes not allclose), recurrent state, metadata
    (offset, lengths, cache_position, nested caches), every layer (a layer skipped = blind spot).
L5. Continuation: chunk of own next text tokens, 16 greedy steps, one verify block with partial accept; logits and end state bit-equal.
    Continuation on COPIES; handed cache, position state (rope/delta), random state (mx.random key, numpy), mx memory limits/cache limit,
    pool memory readings left untouched; the drafter reset not touched. A raising continuation: restored state? Fail closed.
L6. Missing witness for a restore = FAIL, never skipped. A restore with no copy for its key = FAIL (not "equal" vacuously).
L7. Row fields: request, chat, route, boundary, retained end before the cut, kinds of point, how rows after boundary were written
    (`rows_after_written_by`), equal/first differences, time. Ways: live, live_cut, apc, copy, after replay, after cancel, after medium: counted only when truly happened.
L8. Known positives (later recurrent state at earlier boundary; one changed row; one changed metadata value) on copies; each detected at least once per model, else VOID.
    They must go through the same compare function as real rows, and must not be caught by a trivial difference (e.g. shape) that the real case would not hit.
    A positive that cannot be built (no recurrent layer) must be VOID, not pass.
L9. Verdict: PASS needs every warm request a row; every row equal; positives fired; all ways occur (both hot settings count); witnessed run answers
    every request as unwitnessed apc record of same build (same start, same bytes). FAIL when a row differs. VOID when way missing or start/answer differs without differing row.
    Check precedence: a differing row + missing way => FAIL not VOID. Different start => VOID or FAIL? named.
L10. Refusals: record of another build/schedule/setting/pin refused; witnessed record marked; `compare` (Part P) refuses a witnessed record as an arm.
    Unwitnessed record that itself carries a witness mark; witnessed record that has no witness rows.
L11. Environment: only `--witness` adds the witness path to worker env; the env check accepts exactly that path, nothing else; the path must not leak to the other arms;
    the path must be in-repo (no absolute home path in record).
L12. Fork unchanged; witness loaded through sitecustomize or similar: fail-closed if the hook did not load (worker without hook => no rows => FAIL/VOID, not PASS).
L13. Records: no absolute home path, user name or host name.
L14. Greedy continuation determinism: two runs of the same witness continuation give equal results (no flake); the instrument cannot report FAIL on equal good states
     because of nondeterminism (e.g. GPU nondeterminism in matmul on copies of different memory layout).
L15. Concurrency: one request at a time; a witness hook on the worker thread; a witness exception must not break the request answers silently (or must be recorded and make FAIL).
L16. Cancel: state after a cancel captured and restored, `after_cancel` counted only when the request before it was cancelled and the restore was from that kept state.
L17. Models: both hybrid models; layers non-recurrent (attention-only KV) and recurrent and nested caches (ArraysCache inside CacheList).
L18. Stack lanes registration (stack_gate_lanes.json) includes new tests; test_c432_impl_lanes adjusted properly.
```

What I did not reach from this list: L4 (NaN, -0 handling inside the A1 harness's `compare`), L13 (records are only fake here), L14 beyond the repeat runs, L17 (the tiny model has no nested cache), L18. See section 6.

## 2. Answers to the designer's questions

**a. Independence. The witness can hold the output of the code under test. Yes, for the retained end of a turn.**
- Where the copy is taken. Points made by `capture` are copied in the `capture` wrapper from the live prompt cache (`m87_s2_witness.py:590-596`). That is independent of every later conversion. The retained end of a turn (the decode end, the replay end) is copied in `on_end` (`:466-486`) from `slot.layers`, after `real end_request` has run `_store`, `_capture_retained`, `evict_for_count` and, on an unfinished turn, `cut_layers`.
- It is also not independent of `retire_turn`. The wrapper (`:611-620`) only notes the return value. The `cut_layers` that `retire_turn` does to the prompt end is never compared with the prompt-end copy. The canonical replay then runs on that cut state, and the replay-end copy inherits any fault in it.
- Reproduced with a control that the seeded fault changes the state:
  - A row damaged inside `_capture_retained` (after the write, inside `end_request`). The restore at the retained end (route `apc`, boundary 157, `copy_how: replay`) reports **equal**. The test fails on the candidate: `test_a_row_damaged_while_the_pool_stores_the_turn_is_seen`.
  - The later recurrent state kept by the cut inside `retire_turn`. The control shows the stored state differs from the clean run, and still every row is **equal**: `test_a_later_recurrent_state_kept_by_the_retire_cut_is_seen`.
- The protected cases:
  - A point made in the same request, which is the prompt end of a cancelled or retire-failed turn. Its copy comes from the capture. A faulty cut in `end_request` is therefore seen at the next restore: `test_a_cancel_cut_that_keeps_a_later_recurrent_state_is_seen` passes, class N.
  - `evict_for_count` and a hot limit of 1 never convert the record just stored (`protect=(record,)`). Parked chats are compacted after their own copy was taken, so their compact-copy restores are checked. This is also what the candidate's clean script shows.
- Where the exposed case sits: in the decode end and replay end of normal turns. Those are the starts of the usual next turn.
- I could not build a served-like path where a cancelled request adds an end copy after a faulty cut. That needs a cancel before the request's own prompt end is captured, and the tiny test server cannot cancel during prefill. By reading the code, `on_end` takes a new copy (`:476`) only when this request wrote none for the key. The old copy then also stays in the list, which is question b.

**b. Equal to ANY copy of the key. Yes, it can hide a wrong state.**
- `check` (`:339-345`) walks the copies newest first and takes the first equal one. The row records `copies_for_key`, and the verdict ignores it.
- Reproduced by injecting a second, damaged copy of the same tokens, taken like an end-of-turn copy after a faulty conversion, while the handed state is that damaged state. The restore reports **equal** even though the good capture copy disagrees. Test: `test_a_restore_equal_to_a_damaged_second_copy_still_fails`.
- Real routes to a second copy are the end copy after a conversion (answer a) and two writers of one key. Two good copies are bit-equal on one machine, so any-copy by itself hides nothing. With question a it turns "the end copy is as damaged as the state" into a PASS.
- The row names `writer` and `copy_how`, but the verdict does not use them.

**c. `rows_after_written_by`, `after_cancel`, `after_replay`: can a way be counted that did not happen? I could not reproduce one. I see two reading risks.**
- On the tiny model, a clean script with no cancel and no medium counts neither `after_cancel` nor `after_medium`: `test_ways_of_the_clean_script_match_what_the_script_did`, class N.
- The way is taken from the first equal copy, newest first. If two writers hold the same key and the equal copy belongs to a cancelled writer, `after_cancel` can be credited when the real source was the other writer. That needs two writers of one key, which the tiny scripts did not produce.
- `after_cancel` also counts a restore at an early point (an anchor) of a record whose writer was cancelled later. That is arguably correct: the record the cancel left holds the point.
- `rows_after_written_by` is derived from the source's end copy. It is `None` if the source's end copy was swept or never taken. The verdict does not require it.

**d. Does the continuation change what the real request reads afterwards? I found one real gap and one that I could not reach.**
- The handed cache is only cloned. After each check, observed against before: no difference (`test_the_check_leaves_the_handed_cache_as_it_was`, class I).
- **Random state is not saved (finding 4).** `save_state` keeps it only if `mx.random.state` is a `list` (`m87_s2_witness.py:518`). In this mlx it is a `_RandomState`, so nothing is saved and `restore_state` restores nothing. The greedy continuation draws nothing, so nothing changes today. The claim "the random state is left as it was" is dead code. Test: `test_position_and_random_state_are_put_back` fails. The attribute names of the position state are restored as claimed.
- The pool's memory readings (`resident()` is active plus allocator cache): on the tiny model the readings after each select equal those of an unwitnessed run (`test_the_check_leaves_the_pools_memory_readings_as_found` passes, class I). That is no evidence at size. The check puts a device copy and two continuation caches at the boundary on the device and calls no `clear_cache`. At 70K on the 35B model that is GBs that stay in the allocator cache until the cache limit evicts them. The pool counts the cache in `fits()`, and the peak it reports is raised. A changed room decision would show as a different start in the twin comparison, which is VOID, so it fails safe. I could not check it without a real model.
- `mx` memory limits and the cache limit are not touched by the candidate (read the code).
- Drafter or model-held caches: `_mtp_verify_target` runs on the language model. I did not trace every attribute it can set on `lm`. Not checked.

**e. Does the verdict compare each witnessed request with the unwitnessed record, and refuse other builds, schedules and settings? Yes, with one gap.**
- Start and bytes (`cached_tokens` and `identity`: reasoning, content, tool calls, finish reason, count) are compared for every non-cancelled request (`m87_s2_served.py:1427`). A difference without a differing row is VOID, named. A difference with a differing row is FAIL (the candidate's own tests).
- `twin_of` requires equal pins, registry sha, schedule sha, model and all args except `witness`. I added a test for other pins, another schedule and another model: all give no twin (class N). `record_problems` refuses another schedule or model, a status other than complete, and rows that do not cover the schedule. A witnessed record is refused as a Part P arm and an unwitnessed record as a witnessed one.
- **The cancelled request is not compared (finding 3).** Its `cached_tokens` is `None` and its answer is partial, so the verdict skips it. It is also not required to have a witness row (`:1422` needs `got > 0`), so a warm cancelled request whose restore has a select entry but no check gives PASS. Test: `test_a_warm_cancelled_request_without_a_witness_row_fails`. In practice the worker emits a check for every restore, or a fault entry that reruns the case, so this is defence in depth.

## 3. Tests added (`../SC/tests/test_m87_s2_witness_check.py`, 19 test items)

Class: D = reproduces a defect (fails on the candidate), I = preserves an invariant, N = new behaviour the candidate's tests leave unasserted.

Worker side, in the fork interpreter (`../impl/.venv`), tiny hybrid model: **7 failed, 12 passed**. The 7 failures are the defects. The 12 passes include the stack-side tests, which run in this interpreter too.
Stack side, in `.venv-bench`: **3 failed, 7 passed, 9 skipped**. The skips are the worker tests, which need the fork's interpreter.

| test | class | outcome |
|---|---|---|
| `test_control_the_script_is_clean` | I | passed |
| `test_a_row_damaged_while_the_pool_stores_the_turn_is_seen` | D (finding 1) | **failed**: no unequal row |
| `test_a_later_recurrent_state_kept_by_the_retire_cut_is_seen` | D (finding 1) | **failed**: control shows the fault is real, rows equal |
| `test_a_cancel_cut_that_keeps_a_later_recurrent_state_is_seen` | N | passed (the capture copy catches it) |
| `test_a_restore_equal_to_a_damaged_second_copy_still_fails` | D (finding 2) | **failed**: equal to the damaged copy |
| `test_the_check_leaves_the_handed_cache_as_it_was` | I | passed |
| `test_the_check_leaves_the_pools_memory_readings_as_found` | I | passed (tiny model only) |
| `test_position_and_random_state_are_put_back` | D (finding 4) | **failed** |
| `test_ways_of_the_clean_script_match_what_the_script_did` | N | passed |
| `test_a_warm_cancelled_request_without_a_witness_row_fails` | D (finding 3) | **failed** (PASS given) |
| `test_the_twin_must_be_of_the_same_pins_and_schedule` | N | passed |
| `test_an_unequal_continuation_is_a_fail_with_no_void` | N | passed |
| `test_a_witnessed_record_is_refused_as_its_own_twin` | N | passed |
| `test_the_hook_recognises_the_worker_command_line` (6 cases) | N | 4 passed; `-X dev` and `-W ignore` before `-m` **fail** (finding 5) |

Each defect test fails because the instrument says what a good run would say. Each has a control where it matters: the retire fault shows the state differs from a clean run, and the cancel fault does the same. No test of mine was written to pass.
I ran only my tests. The implementer's suites were not rerun.

## 4. Findings

| # | file:line | scenario | severity |
|---|---|---|---|
| 1 | `m87_s2_witness.py:466-486` (`on_end`), `:603-620` (`end_request`, `retire_turn` wrappers) | The retained end (decode end, replay end) is copied from `slot.layers` after `end_request` has stored it. A fault in `_store`, `_capture_retained` or the cut that `retire_turn` does before the replay is copied into the witness and then compared with itself. The retire cut is never compared with the prompt-end capture copy. Reproduced with two seeded faults, both with all rows equal. | **major** |
| 2 | `m87_s2_witness.py:339-345`, `:476` | A restore is equal if it equals any copy of its key, and an end copy is added even when another writer's capture copy exists at that key. With finding 1 a damaged end copy beside a good capture copy gives PASS. The row carries `copies_for_key` and the verdict ignores it. Reproduced by injection. | **major** (with 1) |
| 3 | `m87_s2_served.py:1422-1427` | A cancelled request is neither required to have a witness row nor compared with the twin. A warm cancelled request with a select entry and no check gives PASS. | minor |
| 4 | `m87_s2_witness.py:518` | `save_state` saves the random state only if `mx.random.state` is a `list`; here it is a `_RandomState`. Dead code. No draw happens in the greedy continuation today. | minor |
| 5 | `m87s2_witness_hook/sitecustomize.py:17-25` | `_is_worker` reads `-X dev` or `-W ignore` before `-m mlx_vlm.server` as the script `dev` or `ignore`: the witness silently stays off. The run then reports no select entry and aborts, so it fails closed. It matters only if the served worker's command line has such an option, which I could not check. | minor |
| 6 | `m87_s2_witness.py:300-310`, `:226-229` (design) | The way credited to a restore comes from the newest equal copy, not from the copy of the state's real writer. See answer c. Not reproduced. | minor, unreproduced |

## 5. Suggested fixes (for the implementer)

1. (finding 1) Take the retained-end copy before `end_request` converts anything: at the end of generation, or in the `end_request` wrapper before `real end_request`. For a replay, take it right after `canonical_prefill` returns. Add a check inside the `retire_turn` wrapper: the cut cache, before the replay, equals the prompt-end capture copy (the same compare, the same continuation).
2. (finding 2) If a key holds more than one copy, require the restore to equal the copy of its real source's writer, or require all copies of the key to be equal to each other. Make the verdict FAIL on `copies_for_key > 1` with unequal copies.
3. (finding 3) Read the select entry's `boundary` as well as `cached_tokens`: a select with `boundary > 0` and no check is FAIL, cancelled or not.
4. (finding 4) Save and restore `mx.random.state` whatever its type (for example its key array), or remove the claim.
5. (finding 5) Skip option values in `_is_worker` (`-X`, `-W`, `-c` and the like), or find the worker's real command line first.
6. Add the retire fault and the damaged-row fault of this report to the implementer's worker tests as seeded faults, with their controls.

## 6. Deviations from the specification, and what I could not check

Deviations:
- "The witness copies ... at that boundary out of the live cache": the retained end is copied after `end_request`, not at the boundary it was kept at (findings 1 and 2).
- "Answers every request as the unwitnessed record": the cancelled request is exempt (finding 3). Its answer is timing dependent, but its start is not.
- "the random state ... left as they were": not true in this mlx (finding 4).

Not checked:
- Anything at real size: the memory effect of the device copies on `resident()`, the 70K cases, the cost estimates (the candidate gives no measured numbers).
- Video and audio media, nested caches (`CacheList`), and the verify block's side effects on `lm` outside the cache.
- NaN and -0 handling in the A1 harness's `compare` (L4): the harness is the fork's test code and I did not review it.
- Records free of absolute paths, user and host names (L13): the fake server writes `portable` paths and the candidate tests assert it for the hook; I did not scan a real record.
- Whether the router-started worker's command line is `-m mlx_vlm.server` (finding 5), and the process environment of a real worker.
- `stack_gate_lanes.json` and the lane fingerprint (L18): I did not run the lane scan. The implementer's report says a reviewer must look at them before commit.
- Flakiness: I ran my worker tests three times in the fork interpreter with the same outcomes. I did not run the continuation comparison at size, where Metal kernels could differ between the two memory layouts.
- Defects I could not reproduce: a counted way that did not happen (finding 6), and a cancelled request that adds an end copy after a faulty cut (answer a). Neither could be built on the tiny server.

## 7. Verdict

**Fix then merge.** Fixes 1 to 3 are required; 4 to 6 are small and can ride with them.
After the fixes, my tests D (findings 1, 2, 3) must pass unchanged. The tests of findings 4 and 5 should pass as well, or the claims they test must be dropped from the code and the spec.
