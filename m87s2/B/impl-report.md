# M87 stage 2, slice B — implementation report

Scope 5 (images, audio, video on the serial route) and scope 10 (penalties see the whole prompt), on top of slice A (`1deb9919`).
Nothing is committed. No checker file (`m87s1_checker/`, `m87s2_checker/`) was changed.

## Files

| file | change |
|---|---|
| `mlx_vlm/apc_serial.py` | changed: media identity (`STRUCTURE_INPUTS`, `MEDIA_INPUTS`, `MEDIA_TOKENS`, `MediaItem`, `media_items`, `media_below`). `ChatRecord.media` and `SerialLease.media`/`uncached`. Media are checked at every boundary in `_holds`, `identical_below`, `_usable`, `_candidates`, `_leave_root` (roots keep only the media below them), `_store` and `_compacted`. An uncached request is routed cold, captures nothing and stores nothing (`select`, `capture`, `end_request`). `request_report` names `uncached`. |
| `mlx_vlm/generate/dispatch.py` | changed: generates from the admitted inputs (`_serial_inputs`). Under the pool, encodes pictures only once routing leaves them to be read (`_cache_picture_features`, deferred). The pool's salt holds no media. Builds media items per request, maps the plan into positions, drops the media guard under the pool, and maps the anchor into positions. Passes the penalty history on a warm serial start. The canonical replay is primed with grids and timing. |
| `mlx_vlm/generate/common.py` | changed: `SessionRetention.text_ids` / `in_positions`; `text_offset_in_positions`. |
| `mlx_vlm/generate/ar.py` | changed: `_penalty_history` becomes the processors' token history when a processor exists. |
| `mlx_vlm/server/generation.py` | changed: `GenerationArguments.serial_prepared`. The streamed preflight's inputs are reused by the serial admission, so media are read once. `_serial_text_apc` accepts media when a pool exists. `_serial_inputs` is passed to dispatch. |
| `mlx_vlm/server/openai.py` | changed: on the serial route, media chats get a retention plan, rendered with their media counts and carrying the render's text ids. The legacy route is unchanged (C500). |
| `mlx_vlm/tests/test_m87s2_media.py` | added: 28 tests (pool level, unit, and end to end on tiny Qwen 3.5 with vision plus Inkling). |

No file was deleted.

## How identity per boundary works (ten lines)

1. On the serial route, dispatch computes `media_items(config, ids, inputs)` once per request, over the admitted (expanded) ids.
2. Each medium is a `MediaItem(kind, start, end, digest)`: its placeholder span, plus a digest of every array the forward pass reads for it (sizes, masks and video timing included).
3. A kind splits into one item per placeholder span only when every array of that kind splits with certainty (packed `pixel_values` by its grid). Otherwise the whole kind is one item, from its first placeholder to its last.
4. Placeholders without arrays are an "item of nothing". An unknown array, or media with no placeholder, makes the request uncached, with a reason.
5. A record stores the items wholly below its stored boundary (`_store`); a root keeps those below the root.
6. `media_below(items, b)` is the tuple of items wholly below b, or None when an item straddles b (that boundary is unusable).
7. A record is usable at b only if its salt and tokens match below b and `media_below(record.media, b) == media_below(request.media, b)`. The same test serves the retained boundary, every rewind point, a root and a copied prefix (`identical_below`, `_holds`).
8. Media above b do not count, so a text chat can start from a root that an image chat left.
9. Independently, the part that is read must hold no placeholder (`suffix_is_text_only`), so a turn that adds or changes media is read from the start.
10. The pool's salt holds no media: identity lives only in the items, asked at each boundary.

## Per scope line: where, and which test

| scope line | implemented | test (`mlx_vlm/tests/test_m87s2_media.py`) |
|---|---|---|
| 5 — the serial route accepts media | `generation.py` `_serial_text_apc` (pool present ⇒ manager); `dispatch.py` media guard off under the pool | `test_a_media_chat_with_thinking_goes_on_from_its_record_as_a_cold_run` [image, video]; `test_a_sound_chat_…` |
| 5 — identity per boundary: media below, in order, sizes, masks, timing; a boundary inside a medium is unusable; a text chat starts from an image chat's root | `apc_serial.media_items`, `media_below`, `_holds`, `identical_below`, `_leave_root`, `_store` | `test_each_change_of_a_medium_changes_its_own_digest_only` (pixels, grid at equal token count, mask, order, timing, straddling boundary); `test_a_record_matches_only_where_the_media_below_are_equal` [same, appended, reordered, second_swapped, removed]; `test_a_media_chats_record_compacted_expanded_and_copied_then_continued` (root); end to end: the text chat T in the success trace |
| 5 — what the forward reads identifies media (Inkling's `audio_input_ids`); an unknown array makes the request uncached, with a reason | `MEDIA_INPUTS` / `STRUCTURE_INPUTS`; `select(uncached=)`; `request_report` | `test_an_unknown_array_or_unplaced_media_make_the_request_uncached`; `test_a_request_served_uncached_uses_and_leaves_no_record`; `test_a_sound_chat_…` |
| 5 — the read part holds no placeholder; media in the reused prefix are not handed to the model again | `suffix_is_text_only` (existing) plus `apply_prefix`; deferred picture encoding (`dispatch.py:1505`, `:1965`) | success trace: `pictures == 0` on warm turns; `test_a_text_request_with_a_placeholder_id_matches_no_picture`; `appended` / `second_swapped` variants |
| 5 — positions after a restore and in the replay equal a cold run's | `_prime_cached_prefix_rope_state` from the full prompt (existing, via `prime_rope`); `_prefill_canonical_suffix` primed with grids and timing (`dispatch.py:2947`) | success trace [image, video]: every forward's positions equal cold positions sliced at the reused prefix, same tokens, same decode hidden rows. Control: a stale rope delta (positions primed without grids) is caught |
| 5 — where positions cannot be established, served cold and nothing stored | the uncached path (`select`, `capture`, `end_request`); `prime_rope` failure (existing) | `test_a_request_served_uncached_uses_and_leaves_no_record` |
| 5 — media read once on the serial route | `validate_context_budget` → `args.serial_prepared` → `generate()`; `_serial_inputs` → `stream_generate` | `test_a_link_that_can_be_read_once_serves_its_request` (control: legacy reads twice and fails); `reads == {link: 3}` over 3 requests in the success trace |
| 5 — chats with media get a retention plan | `openai.py:3069`, `:3170`; `SessionRetention.in_positions`; `text_offset_in_positions`; pool anchor mapped (`dispatch.py:2145`) | success trace (`plans[0]`/`[1]` not None; warm turns start at the plan boundary, thinking on); `test_text_offset_in_positions_maps_text_ids_through_expanded_media` |
| 5 — the failure trace (a medium swapped for one of equal size) | as above | `test_a_turn_whose_medium_was_swapped_is_read_from_the_start` [picture, clip timing]: cold, encodes the new medium, equals a cold run; the old record is superseded and still serves the old medium. Control: the old picture is told apart. Pool level: `test_a_turn_whose_picture_was_swapped_leaves_the_old_record_as_a_branch` |
| 1 / 2 / 6 with media (failed turn, compact / expand / copy, one id for two chats) | slice A's paths, with media carried | `test_a_media_turn_that_fails_after_its_first_write_keeps_its_prompt_end`; `test_a_media_chats_record_compacted_expanded_and_copied_then_continued`; `test_one_id_for_a_text_chat_and_an_image_chat` |
| trap: a context limit just below the expanded length | budget counts the admitted ids (existing `_count_prompt_tokens`) | `test_a_context_limit_just_below_the_expanded_length_refuses_as_legacy` (text fits, expanded = limit + 1: 400 on both routes, nothing stored, no generation) |
| 10 — penalties see the whole prompt (serial route) | `dispatch.py:2266`; `ar.py:492`, `:582` | `test_a_penalty_after_a_reused_prefix_reads_the_whole_prompt` [repetition, presence, frequency] × [plain, mtp]: logits equal a cold run. Control: without the history they differ. `test_the_serial_route_hands_a_penalty_the_whole_prompt` (HTTP: history = full prompt, tokens equal cold) |

## Processor arrays

- **Known structure** (`STRUCTURE_INPUTS`): `input_ids`, `attention_mask`, `mask`, `token_type_ids`, `mm_token_type_ids`, `images_seq_mask`, `position_ids`, `rope_deltas`.
- **Known media** (`MEDIA_INPUTS`):
  - image: `pixel_values`, `image_grid_thw`, `image_sizes`, `pixel_attention_mask`, `spatial_shapes`;
  - video: `pixel_values_videos`, `video_grid_thw`, `second_per_grid_ts`;
  - audio: `input_features`, `feature_attention_mask`, `input_features_mask`, `audio_input_ids`, `audio_input_ids_mask`.
- **Placeholders**, by config name:
  - image: `image_token_id` / `image_token_index`;
  - video: `video_token_id` / `video_token_index` / `video_context_token_id`;
  - audio: `audio_token_id` / `audio_token_index` / `audio_out_token_id` / `sound_context_token_id`.
- **What each served family returns:**
  - **Served chat models (V, Ornith; the Qwen 3.5 family, through HF's Qwen3-VL processor):**
    - with pictures: `input_ids`, `attention_mask`, `pixel_values`, `image_grid_thw`, and `mm_token_type_ids` where transformers adds it;
    - with video: also `pixel_values_videos` and `video_grid_thw`.
    - This is from the code, not measured: there are no weights or processors here. The tests use a fake processor with exactly these names.
  - **Inkling:** `input_ids`, `attention_mask`, `audio_input_ids`, `audio_input_ids_mask`.
  - **Qwen2.5-VL video:** adds `second_per_grid_ts`.

## Commands run

All commands were run from the copy.

| command | result |
|---|---|
| `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s2_media.py` (final) | 28 passed in 3.37 s |
| the same file against HEAD's six production files (my diff saved, `git checkout HEAD -- <6 files>`, then re-applied and verified byte-identical with `cmp`) | 24 failed, 1 passed (25 tests then). The one passing at base is the context-limit guard. |
| regression set (the brief's list), final tree | 872 passed, 1 xfailed in 99.5 s (base 844 + 28 new) |
| `test_server.py test_generate.py test_snapshot.py test_prompt_cache_lifetime.py test_prompt_end_retention.py test_kv_prealloc.py`, once | 2750 passed, 24 skipped in 46.1 s |
| `test_native_retention_capacity.py`, alone | 9 passed |
| `.venv/bin/python dev/ci.py style audits`, first | style FAIL (black reformatted `apc_serial.py`, `dispatch.py`, `generation.py`); the 9 audits ok |
| `.venv/bin/python dev/ci.py style audits`, final | 10 ok, 0 failed |

## What could not be satisfied, choices, contradictions

**Contradiction, reported rather than bent.** The trap "two pictures of one size, the second swapped (reuse up to the first stays)" conflicts with scope 5's rule that "the part that is read must hold no media placeholder; a turn that adds media is read from the start". That rule is also under "Not in this stage: reuse across a turn that adds an image". What I implemented:
- The identity up to the first picture holds: `identical_below` is true there and false above the second picture.
- The request itself is read from 0, because any start below the second picture leaves it in the read part.
- A later request whose read part holds no new medium does reuse up to there: the `removed` variant starts at b1.

The failure trace's "at or below the last boundary before it" is satisfied by 0.

**Simpler choices taken where the spec leaves one:**
- A kind is one item unless every one of its arrays splits per span with certainty. For Qwen video, which has several placeholder runs per clip, all clips of a request are one item. This gives less reuse between clips, never a wrong match.
- Video timing counts for every video item.
- Placeholders without media are an item that matches only the same.
- An uncached request is routed cold and leaves nothing. Its reason appears in the route line (`uncached:<reason>`) and in the memory line (`uncached`).
- The plan is mapped from text ids to positions by the tail after the last placeholder. A boundary between two media gets no plan.
- The penalty history is passed only on a warm serial start, and becomes an array only when a processor exists.

**Not satisfied, or only partly:**
- **Granite Docling.** Models with `resolve_generation_inputs` still encode their pictures before routing, because they size the prompt from the encoding. Charging that encoding is scope 7, which is slice C.
- **Processor positions.** `position_ids` and `rope_deltas` supplied by a processor are treated as structure, not identity. Qwen computes them itself from the grids, and those grids are identity.
- **The context-limit test** also passes on the base, where media never reached the pool. It guards the new route, and its only control is the legacy comparison.
- **MTP with penalties** is tested in `generate_step` with a stand-in drafter. A processor disables the drafter before the drafter is touched; the HTTP worker has no tiny MTP drafter.
- **Text serial requests changed too.** They now also generate from the admitted inputs instead of tokenizing a second time. The regression sets are green.
- **Formatting of the new test file** was not checked by the pinned hooks:
  - `uvx` needed approval;
  - `dev/ci.py style` (pre-commit `--all-files`) covers tracked files only, so it does not see the new untracked file.

  I formatted it by hand: no lines over 88 except two string literals black does not split, no statement black would join, isort order, no unused import. Running `pre-commit run --files mlx_vlm/tests/test_m87s2_media.py` once the file is tracked would confirm it.
- **Real media.** No real weights or processors were used, so the served processors' outputs and A3 (equal expansion on every turn) are unmeasured.
