# Slice B check report (M87 s2: scope 5 media on the serial route, scope 10 penalties)

Candidate: `../B/candidate-1.diff` applied to `1deb9919`. `import mlx_vlm` resolves to the copy. Nothing was fixed. Nothing was committed.
Run: `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../BC/tests/test_m87s2_check_b.py` gave **4 failed, 25 passed** (3 s). The 4 failures are the reproduced defects below. I did not re-run the implementer's suites (872 / 2750 / 9) and give them credit only.

## 1. The list, as first written (before opening the candidate)

(Copied from `../BC/list.md`.)

**Criteria / behaviours**
1. Identity by content per boundary. A record matches at b only if all media wholly before b are equal: order, size, mask, video timing, positions/grids. Media after b do not count, so a text chat can start from a root an image chat left. A boundary inside a media item is unusable.
2. Cases: append media, replace by equal size, reorder, remove, change only timing, size or mask, for image, video and audio. No start above the first difference, and the longest valid boundary is used.
3. Inkling `audio_input_ids` counts in identity.
4. An unknown array from the processor (not known media, not known structure) makes the request uncached with a reason, never ignored. This includes plain list or scalar arrays and renamed keys.
5. The read part holds no media placeholder of any kind. A turn that adds media is read from the start. Media in the reused prefix are not handed over again.
6. Positions after a restore and in the replay equal a cold run's. Where they cannot be established: cold, nothing stored.
7. Media read once on the serial route. A link that answers once works. The legacy route is unchanged (C500).
8. Media chats get a plan. Thinking on: all but the last turn's new tokens are reused from turn 2. A picture in turn 1 and another in turn 3.
9. Scope 10: penalties and token-history processors see the reused tokens. Tokens equal a cold run. Thinking budget, forced tool, structured output.
10. The anchor is mapped into positions. The first turn is the same place as legacy. Forward widths of a cold media request vs legacy.
11. APC off: nothing changes.
12. Streamed and non-streamed paths. Two queued requests. Text after media and media after text (stale positions). Vision cache hit / miss / refused.
13. Records carry media; cuts drop media above them.
14. Failure paths: unprepared media, a refused request leaves the old record, cancel / error after the first write.

**Probes:** list / scalar / renamed arrays; two media with no separator; first dimension equal to the item count by accident; interleaved placeholders of two kinds; user text that spells a placeholder; a render tail that equals the admitted tail by accident.
**Randomised schedule:** chats with pictures, clips or none; append, swap, reorder, remove, edit; right, shared and missing ids; cancels; compactions.
**Threats:** T1 (first), T2, T3, T4, T5.

## 2. Tests added (`../BC/tests/test_m87s2_check_b.py`)

| test | class | outcome |
|---|---|---|
| `test_an_unknown_plain_list_array_is_not_ignored` | reproduces a defect (F1) | FAILS |
| `test_an_unknown_scalar_input_is_not_ignored` | reproduces a defect (F1) | FAILS |
| `test_a_known_media_array_held_as_a_list_is_part_of_the_identity` (`image_sizes` as a list: digests of two sizes are equal) | reproduces a defect (F1) | FAILS |
| `test_the_anchor_of_a_cold_media_request_is_where_the_next_edit_needs_it` | reproduces a defect (F2) | FAILS: anchor stored at 59, latest user starts at 62 |
| `test_two_pictures_with_no_separator_are_one_item_and_a_swap_inside_it_is_seen` | preserves an invariant | pass |
| `test_a_spelled_placeholder_in_user_text_does_not_hide_a_changed_picture` | preserves an invariant | pass |
| `test_interleaved_kinds_keep_their_own_items_in_order` (image, video, image; timing only in the video's digest) | preserves an invariant | pass |
| `test_a_first_dimension_equal_to_the_item_count_by_accident` | preserves an invariant | pass |
| `test_a_render_tail_equal_to_the_admitted_tail_by_accident` | preserves an invariant | pass |
| `test_a_plan_for_two_media_text_boundary_between_them_gets_none` | preserves an invariant | pass |
| `test_randomised_schedule_never_starts_above_the_first_difference[seed 0..11]` (12 seeds, 40 requests each, four chat ids including none, append / swap / swap to another grid of equal token count / reorder / remove / edit / cancel / compaction; after every request the start is a boundary where some earlier request agrees on tokens and on the media wholly below, and the read part holds no placeholder) | preserves an invariant (T1 safety) | pass, 12 of 12 |
| `test_the_non_streamed_path_reads_media_once_and_equals_a_cold_run` (`once:` link, `stream=false`: 200, read once, 1 encode) | new behaviour | pass |
| `test_the_non_streamed_second_turn_goes_on_from_its_record` (second turn starts at the plan boundary, 0 pictures, equals cold) | new behaviour | pass |
| `test_a_picture_in_turn_one_and_another_in_turn_three` (turn 3 read from 0; one current record holding both pictures; turn 4 starts at turn 3's plan boundary, 0 pictures, equals cold) | new behaviour | pass |
| `test_text_after_media_and_media_after_text_use_their_own_positions` (tokens, positions and decode rows equal cold for T1, X2, T2) | new behaviour | pass |
| `test_the_same_picture_in_another_chat_hits_the_vision_cache_and_equals_cold` | new behaviour | pass |
| `test_two_requests_in_the_queue_each_keep_their_own_prepared_inputs` (two posts at once, pictures of 4 and 64 ids; each request's tokens and positions equal its own cold run; reads 1 + 1) | new behaviour | pass |
| `test_penalty_with_a_thinking_budget_on_a_warm_start_equals_a_cold_run` (media chat, repetition_penalty 1.8, thinking_budget 1) | new behaviour | pass |

Scratch: `../BC/tests/probe_anchor.py` is a probe that prints the spy output behind F2. It is not collected by the default pattern and is not part of the verdict. I could not delete it, because `rm` is not allowed.

## 3. Findings

**F1: minor. Plain-list and scalar processor outputs are ignored, not made uncached.**
`mlx_vlm/apc_serial.py:1556-1560`: `media_items` keeps only values for which `is_array_payload` is true (arrays, or lists made only of arrays). Everything else is dropped before the known / unknown check.
- Failure scenario: a processor returns a list or scalar the model reads. `prepare_inputs` passes `list` and `str` through unchanged (`utils.py:2426`). Examples: `image_sizes=[(336,336)]`, or an unknown list extra.
  - An unknown list or scalar does not make the request uncached. Spec scope 5: "never ignored".
  - A known name held as a list (`image_sizes`) is left out of the digest. Two pictures of equal pixels but other sizes get the same item (digest `5678552814701841026` both ways in my test), so T1 is possible at any boundary above them.
- Why only minor: the served Qwen 3.5 processors return arrays after `prepare_inputs`, and `second_per_grid_ts` as a list is covered by `video_timing_key`. I found no served model that triggers it.
- The legacy key is stricter ("every array counts, whatever its name", `dispatch.py` `_session_media_key`).
- Fix direction: judge the processor's own returned keys (the `_serial_inputs` dict), not `{**kwargs}`. Digest every non-structure value, whatever its type, and make unknown names uncached.

**F2: minor. A cold request with media before the anchor stores its anchor at the legacy text offset, not at the mapped position.**
`mlx_vlm/generate/dispatch.py:2099-2105` still passes the text-encoding offset as `snapshot_at_offset`. The mapped anchor (`dispatch.py:2137-2150`) goes into `_serial_optional_checkpoints`. Optional points are taken at the last stop at or before the wanted place, and the legacy stop at the text offset is that stop.
- Trace (tiny Qwen, thinking on, X: picture, text, then turn 3 with the picture swapped, so read from 0, with a history picture of 4 ids before the anchor):

  | | legacy-style cut (`snap`) | mapped anchor (`opt`) | final cut (`cps`) |
  |---|---|---|---|
  | turn 3 | 59 | 62 | 69 |

  - The record's anchor point is at 59, inside the previous assistant turn. The latest user starts at 62, so no anchor point exists there.
  - With real pictures the gap is (expanded ids minus 1) per history picture, which can be hundreds or thousands of tokens.
  - An edit of the latest user text after such a turn then reuses less than a correct anchor would give. Legacy has the same cut, so this is not worse than legacy (T5 holds by parity), but it is not the anchor the candidate set out to map.
- Fix direction: under the pool, pass the mapped anchor, or none, as `snapshot_at_offset`, so the stray text-offset stop does not exist.

**Answer to the designer's question (forward widths vs legacy):**
- First turn: identical. Trace: `snap=34`, `opt=[34]`, `cps=[48]`, stops 34 and 48. Media come after the anchor, so text offset and position agree.
- Warm turns: the legacy-style `snap` (48, 59) is below the reused prefix (49, 60) and is ignored. The mapped anchor is optional and is taken at the prefill's start (boundary 49), "at or before" its place 51. That is slice A's rule, not a slice B change.
- Cold media request with history media before the anchor (any swap, any turn that adds media, a record that is gone): widths are the same as legacy, stops at the text offset (59) and the prompt end (69). The only difference is the label: the point called "anchor" sits at the text offset, not at 62 (F2).
- I saw no case where the candidate's forward widths differ from legacy's.

No blocker. I found no T1, T2 or T3 reproduction on the supported conditions.

## 4. Defects I could not reproduce

- T1 by a spelled placeholder, or by a first dimension that equals the item count by accident. The split can attribute a row to the wrong span, but every boundary below an unmatched item leaves placeholders in the read part, and `suffix_is_text_only` refuses it; every boundary above compares all items. 12 randomised seeds plus the two probes did not break it.
- A different head of the render with an equal tail makes `text_offset_in_positions` map (the head before the last placeholder is not compared). The boundary is computed from the tail and the real ids are what is stored, so I found no harm. Not reported as a finding.
- Stale positions after text-after-media and media-after-text, queued requests with different pictures, vision cache hit, non-streamed path, a second picture added in turn 3: all equal a cold run (tokens, positions, decode rows).
- Penalties on a warm start with a thinking budget: tokens equal a cold run.

## 5. Not covered by me

- No randomised schedule end to end on a model. My schedule is at pool level with synthetic caches and checks the start bound, not "every reachable record's state equals a cold computation".
- Forced tool call and structured output with penalties (no structured-output backend here). Cancel mid-stream on a media request end to end. Real processors, real weights, A3. Slice C (scopes 7, 9) as instructed.
- The candidate's own suites were not re-run.

## 6. Faults in the implementer's tests

- Their end-to-end helper `_ask` is stream-only, so the non-streamed admission is untested there. I added it and it passes.
- No test has a processor output that is a plain list or scalar, which is how F1 got through. `second_per_grid_ts` is a list in their fake processor, and it is the only list.
- `test_a_context_limit_just_below_the_expanded_length_refuses_as_legacy` also passes on the base, as they say (guard only).
- No test checks where the anchor point lands (F2).

## 7. Deviations from the specification

- Scope 5 "unknown array ... never ignored": violated for non-array values (F1).
- Scope 1 "anchor ... where the legacy route cuts": the candidate keeps legacy's cut and legacy's place, but its own mapped anchor is silently not used when that cut comes first (F2).
- The implementer's own stated deviation (a turn that adds a picture is read from the start; reuse up to the first picture stays an identity) agrees with scope 5 and "Not in this stage".

## 8. Verdict

**Fix then merge.** Fixes: F1 (unknown or list values make the request uncached, and known names held as lists are digested), and F2 if the designer wants the anchor exact (otherwise accept it as legacy parity and record it). The security-relevant core (identity per boundary, routing, read-once, positions, penalties) held under every probe I ran.
