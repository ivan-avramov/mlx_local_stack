# Slice B check report 2 (candidate-2 = candidate-1 + fix1)

Run: `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../BC/tests/test_m87s2_check_b.py` → **39 passed, 0 failed** (4.7 s). The file holds no path of my copy (grep for `/Users`, `ws/`, `../` is empty). The implementer's suites were not re-run.

## F1: holds

- `test_an_unknown_plain_list_array_is_not_ignored`, `test_an_unknown_scalar_input_is_not_ignored` and `test_a_known_media_array_held_as_a_list_is_part_of_the_identity` all failed on candidate-1 and now pass.
- Served path (new, all pass):
  - `test_served_unknown_list_or_number_makes_the_request_uncached[list|number]`: the picture request is answered 200 and the memory line holds `unknown_input:<name>`. It leaves no record. A text-only request of the same chat afterwards is served normally: its memory line is not uncached, and its next turn reuses (cached > 0).
  - `test_served_server_added_arguments_never_make_a_request_uncached`: a media chat with repetition, presence and frequency penalties, top_k, top_p, min_p, seed, logit_bias, thinking_budget and stop. Neither turn is uncached, and turn 2 reuses its record (cached > system prompt).

## Item 2: defects the fix could introduce

- Text-only request with empty list, empty string and None beside the ids: stays cached and reuses (`test_text_only_request_with_empty_extras_stays_cached`). OK.
- Text-only request with a number (3, 0, 2.5, True) beside the ids: now uncached with `unknown_input:n_tokens_hint` (`test_text_only_request_with_a_number_beside_the_ids_is_uncached`, pins the behaviour). This is what the spec says ("never ignored"), but it is a reuse loss for any text-only chat whose processor returns a number or non-empty list. The fake processor is the only evidence. **No finding**; for the designer: if a served text processor returns such a value, every text chat on it loses caching. Worth one look at the served processors' text-only output.
- Request reaching `stream_generate` without admitted inputs: `_serial_pool` and `_serial_inputs` are set in the same block (`server/generation.py:2767-2781`), so a pooled request always has them. Without `serial_inputs` (not reachable through the server) only arrays among the kwargs are judged, and a processor's list or scalar would be ignored again (`dispatch.py` `identity_inputs`). Not reachable, so not a finding.

## Item 3: cut inside a picture's span (from the code)

- Which cuts can land inside a span: `snapshot_at_offset` (legacy text offset, set when `is_asymmetric_rendering and prompt_cache_state`, `dispatch.py:2099-2105`). In `generate_step`'s chunk loop it is applied by `_adjust_chunk_for_snapshot_landing` (`ar.py:~960`), and `_can_split_prefill` is NOT consulted for it. It is consulted only for `checkpoint_lengths` (`ar.py:855`). Optional pool points are not guarded either, but they never create a cut: they are taken at stops that already exist.
- Per family:
  - **Causal, chunked families (Qwen 3.5, Qwen-VL, and others with no image-bidirectional attention):** the embeddings are computed for the whole prompt first and mrope positions are fixed up front, so a cut inside the span gives the same state as no cut, apart from the usual partition effect (A2). Harmless.
  - **Gemma 3 (`bidirectional_image_token_id`, `chunked_prefill_policy` false when the prompt has image tokens):** `prefill_step_size` is None and `checkpoint_only` holds, so the loop runs only because the guarded prompt-end cut exists. Inside it the unguarded snapshot landing shrinks the first chunk to the text offset, which can lie inside the image span. The image's tokens are then prefilled in two chunks, so they cannot attend to each other bidirectionally. The state differs from a cold single-pass prefill, and the answer of that request and the record's later states carry it. The same happens on the legacy route (same `snapshot_at_offset`). This is not a difference between the routes, so it is **not a finding** under your rule. It is a pre-existing legacy defect that APC now also stores. Not testable here without a Gemma 3 model.
  - **Gemma 4 (`use_bidirectional_attention == "vision"`):** `bidirectional_image_token_id` is not defined, so `image_spans` is empty, `chunked_prefill_policy` returns False, and the prompt is one forward pass with no cuts. Not affected.
  - **`no_chunked_prefill` models (falcon_ocr, falcon_perception):** no loop, no cut.
- Can the point stored inside a span be used? No. `media_below(items, b)` returns None for a boundary strictly inside an item, so `_holds`, `identical_below` and `_usable` refuse it, whether the picture is the same, swapped or gone. The new test `test_a_point_inside_a_medium_is_never_a_start_and_points_hold_their_own_state[same|swapped|removed]` stores an anchor point inside a picture and checks it is never chosen as the start and `identical_below` is false there. For the start that is chosen, the restored synthetic state (recurrent value) is that of its own boundary. A point at a legitimate boundary after the picture (the points between pictures and after) remains usable, as in the first delivery.
- Residual (legacy-equal): on Gemma 3 the state stored at the prompt end, and at points after the split span, is the state of the split prefill, and may differ from a cold single-pass state. Same as legacy; cannot be checked without the model.

## Tests

- **Withdrawn:** `test_the_anchor_of_a_cold_media_request_is_where_the_next_edit_needs_it` (F2 declined; I accept the reasoning: legacy-equal, and legacy reuses nothing there).
- **Replaced by:** `test_a_point_inside_a_medium_is_never_a_start_and_points_hold_their_own_state` (3 variants).
- **Added:** the two served F1 tests (3 cases), the server-arguments test, the empty-extras test, the number test (4 cases).
- **Unchanged and passing:** the first delivery's probes, the 12-seed randomised schedule, and the end-to-end tests (non-streamed path, picture in turns 1 and 3, text after media, vision cache hit, queued requests, penalty with a thinking budget).
- `../BC/tests/probe_anchor.py` (a scratch probe) is still there; it is not collected by default.

## Could not check

Gemma 3 behaviour (from code only); real processors and weights; forced tool call and structured output with penalties; cancel mid-stream on a media request end to end; the candidate's own suites; slice C.

## Verdict

**Merge.** F1 is fixed and holds on the unit and served paths. F2 is accepted as legacy parity. No new defect found. Two notes for the record: text-only chats on a processor that returns a number or non-empty list are now uncached (as specified), and the legacy text-offset cut can split a Gemma 3 image (unguarded `snapshot_at_offset`, same on both routes).
