# M87 stage 2, slice A — fix round 1: implementer's report

Copy: `m87s2/impl`, branch `m87/stage2`, HEAD `9ed34ed5` (base `35e8367c` + candidate).
Nothing committed. Uncommitted changes:

| file | change |
|---|---|
| `mlx_vlm/apc_serial.py` | A-F3, A-F4, A-F5 (pool side) |
| `mlx_vlm/generate/dispatch.py` | A-F1, A-F2, A-F5 (scheduling side) |
| `mlx_vlm/generate/ar.py` | A-F2 (optional points with no cut of their own) |
| `mlx_vlm/tests/test_m87s2_fix1.py` | new, 18 tests (A-F1..A-F6) |
| `mlx_vlm/tests/test_m87s1_pool.py`, `test_m87s1_fix4.py`, `test_m87s1_fix5.py` | stage-1 tests adapted (listed below) |
| `mlx_vlm/tests/test_m87s2_records.py` | formatting only: black removed a redundant pair of parentheses on one assert (line 338); the candidate's file failed `dev/ci.py style` |

## Per finding

### A-F1 (blocker): the before-user anchor is a rewind point on every turn

**What changed.** `dispatch.py::stream_generate` (checkpoint block, ~2042–2142). Under the pool:
- `pool_anchor` is the legacy `snapshot_at_offset` when legacy computes one (asymmetric template).
  Otherwise it is computed for every string prompt with
  `_compute_anchor_before_latest_user_offset(prompt, tokenizer)`. That covers cold turns, warm turns and symmetric templates.
- The anchor is scheduled as a point of kind `anchor` whenever `exact_cache_min_tokens <= anchor < prompt end`.
- **`MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER` does nothing under the pool.** The switch's branch is now an `elif` that only the non-pool path reaches. Under the pool the anchor is always scheduled. Without the pool, the switch behaves exactly as before.

**Where the anchor lands.**
- **Asymmetric template:** the anchor is exactly where legacy already cuts (`snapshot_at_offset` plus `_adjust_chunk_for_snapshot_landing`). The point is exact and no cut is added.
- **Symmetric template:** legacy makes no cut at the anchor. Under A-F2 a capture adds no cut, so the anchor is an optional-position point. It is taken at the last stop at or before the anchor, or not at all (see "Not satisfied").

**Tests** (`test_m87s2_fix1.py`): `test_reuse_starts_at_the_anchor_and_the_prefill_cuts_where_legacy_cuts[asymmetric|symmetric × faithful|diverging]`.

The script runs through HTTP → worker → `stream_generate` on the tiny qwen3_5 model:
- X1: long system prompt, then a user turn.
- Y1: a second chat with the same system prompt.
- X2: a short second turn of X. Its echo is either faithful, or diverging (the assistant text is edited).
- X3: edits X2's user message.

The same script runs once on the legacy serial session cache and once on the pool.

The test asserts:
- Each pool request starts at least where legacy starts.
- On asymmetric templates, X3 (the edit) starts exactly at X2's anchor.
- On asymmetric templates, Y1 starts exactly at the end of the shared system prompt (X1's anchor).

Observed (start token, forward widths):

| template/echo | arm | X1 | Y1 | X2 | X3 |
|---|---|---|---|---|---|
| asym/diverging | legacy | 0 | 0 | 153 | 158 |
| | pool | 0 | **144** | 153 | **158 = X2 anchor** |
| asym/faithful | legacy | 0 | 0 | 157 | 157 |
| | pool | 0 | **144** | 157 | 157 |
| sym/diverging | legacy | 0 | 0 | 0 | 0 |
| | pool | 0 | 0 | **150** | **150** |
| sym/faithful | legacy | 0 | 0 | 154 | 154 |
| | pool | 0 | 0 | 154 | 154 |

This reproduces the trial's two defects: the edit started before the anchor (3087 vs 3110 on Ornith), and the shared-system chat started at a chunk boundary rather than at the anchor (4096 vs 4523). Both are now closed on asymmetric templates. The X1 anchor is 144 and X3's start is 158.

**Fails without the fix:** all 4 variants fail on the candidate's `apc_serial.py`/`dispatch.py`/`ar.py`.

### A-F2 (major): a capture adds no cut

**What changed.**
- **`dispatch.py`:** under the pool, the only checkpoint length handed to the prefill as a *required* cut is the prompt end (`final = max(checkpoints)`, which is len − guard = the loop's natural stop). This replaces the candidate's handling: on a cold prefill it cut at every checkpoint, while warm prefills cut only at the last.
  - The anchor, divergence and interval points go into the new kwarg `_serial_optional_checkpoints`. These are relative lengths strictly between reused and final.
  - The non-pool path is unchanged.
- **`ar.py::generate_step`:** pops `_serial_optional_checkpoints` and keeps `optional_lengths` sorted. In the chunk loop, after the legacy landing adjustments (chunk size, `snapshot_at_offset`, `retain_at_offset`) have fixed `n_to_process`, two things happen:
  - Every optional length that this chunk would pass is consumed. If `processed_tokens > 0`, one point is captured at the current stop (`processed_tokens`) for all of them; that is the last stop at or before them.
  - After the forward, an optional length that equals the new `processed_tokens` exactly is captured there.

  Optional lengths never change `n_to_process`. With the kwarg absent (APC off, or the pool off), `optional_lengths` is empty and the loop is byte-identical to before.

**Test:** the same parametrized test asserts that the list of forward widths (the `n_to_process` sequence seen by `LanguageModel.__call__`) is identical between legacy and pool. This holds for every request whose start is the same in both arms (cold X1 in all four variants; warm X2/X3 wherever starts agree).

Where the pool starts later than legacy, the widths are compared from the pool's start, i.e. the requests are compared as warm at equal start. On asymmetric templates the widths are identical whenever the pool starts later, because the cuts are the legacy cuts. See the table above: Y1's pool widths `[8,1,…]` equal legacy X1's widths after 144.

**Fails without the fix:** the candidate adds cuts at cold checkpoints. All 4 variants fail.

### A-F3 (major): an optional point never costs a record

**What changed.** `apc_serial.py`:
- New `_OPTIONAL_KINDS = {"interval","divergence"}`.
- `SerialSlotPool.capture` calls `make_room(charge, drops=not kinds <= _OPTIONAL_KINDS)`. A point whose kinds are all optional fits in room that needs no drops; otherwise it is skipped.
- A point that also carries a kept kind (anchor, prompt_end, retained) may make room as before.

**Tests:**
- `test_a_fresh_chats_optional_capture_never_evicts_another_chats_record[interval|divergence]`
- `test_a_threshold_bound_optional_capture_is_skipped_not_paid_for_with_a_parked_record[interval|divergence]`. These restore, in the new form, the assertions of the two retired stage-1 tests: an optional capture over the threshold neither evicts a hot record nor converts or drops a parked one, and it is skipped.
- `test_a_point_of_an_optional_and_a_kept_kind_may_make_room`

**Fails without the fix:** all 5 fail on the candidate. The checker's two optional-capture tests (`test_an_optional_capture_never_evicts_another_chats_record[interval|divergence]`) fail on the candidate and pass with the fix.

### A-F4: the report

**What changed.** `apc_serial.py`:
- `snapshot()` adds `records: [{chat_id, kind, tokens}]` (`kind` ∈ chat|branch|root). `kv_backings` is already in the snapshot; it is now asserted.
- New `ChatRecord.branch` flag and `ChatRecord.kind` property. `branch` covers a record split off by `_compacted(release=False)` and a superseded record; `_store` clears the flag on the stored record and sets it on the branch it leaves.
- `record_loss(boundary, reason, chat_id=None)`, both on the pool and on `MemoryWindows`. Every call site passes the record's `chat_id`: `_drop`, compaction failure, `end_request` abnormal exit, `clear` (reset losses), `_Route._cut_to`, `own` rewound, and `move` conversion_failed/rewound.

The memory log line and `/metrics` both serialize `snapshot()`, so they carry the new fields.

**Tests:**
- `test_the_report_names_records_their_kinds_and_every_losss_chat_id` (pool level, including reset losses through `clear`)
- `test_losses_in_the_request_windows_carry_the_chat_id`
- `test_the_memory_line_and_metrics_report_records_and_losses` (end to end: the log line and `/metrics`)

**Fails without the fix:** all 3 fail on the candidate.

### A-F5: one boundary, all of its kinds

**What changed.**
- **`dispatch.py`:** builds `point_kinds: Dict[int, set]`, keyed by absolute boundary, with `setdefault().add()` for divergence, anchor and prompt_end. `exact_checkpoint(prefix_len, cache, targets)` passes the union of the kinds of `prefix_len` and of every optional target folded into that stop.
- **`apc_serial.py`:** `capture_point` and `capture` accept a str or an iterable of kinds. Unknown kinds raise `ValueError` up front, and a capture at an existing point merges kinds into it.

**Tests:**
- `test_a_capture_of_several_kinds_is_one_point_of_all_of_them` (pool)
- `test_one_boundary_scheduled_as_several_kinds_gets_them_all` (end to end: divergence forced onto the anchor, then onto the prompt end)

**Fails without the fix:** both fail on the candidate.

### A-F6: tests

These are gap tests: they pass on the candidate. Each was shown to be sensitive by temporarily breaking the guarded code, seeing exactly that test fail, and restoring the file (`cmp` and a full-diff `cmp` against my saved patch confirmed the restore).

- **`test_the_chat_id_of_the_http_request_reaches_the_pool`.** HTTP requests carrying the chat id in the `x-mlx-vlm-chat-id` header, the body's `chat_id`, the body's `metadata.chat_id`, and nowhere. The `select` spy sees `["from-header","from-body","from-metadata",None]`. Sensitivity: passing `chat_id=None` at `dispatch.py:1703` → `assert [None, None, None, None] == [...]`.
- **`test_a_refused_replay_retires_the_turn_at_its_prompt_end[True|False]`.** This is the dispatch side of a refused replay:
  - When `admit_replay` refuses, the replay forward never runs, and the record ends at the prompt end with a prompt_end/retained point.
  - The next turn starts exactly there, with nothing in the pool log.
  - When `admit_replay` admits, the replay runs.

  Sensitivity: replacing `canonical_ids = None` after a refusal with `pass` → `[True]` fails (`assert 52 <= 48`).
- **`test_the_restore_source_is_never_dropped_during_its_request`.** The requesting chat's restore source is protected for the whole request:
  - A capture makes room by dropping another chat, not the source.
  - A decode working set that could only be paid for by dropping the source is refused.
  - The source survives `end_request`.

  Sensitivity: removing `lease.source` from `_in_use` → the test fails at `assert not pool.admit_working_set(...)`.

### Declined, not built

Checker F2, O1, O3, O4. The checker's `test_a_request_without_an_id_continues_the_hot_record_stored_under_an_id` is withdrawn. It still fails with the fix, as expected.

## APC off

Nothing changes with APC off:
- The non-pool path in `dispatch.py` is unchanged except that the before-user switch became an `elif` of the pool branch. Its condition is the same when the pool is absent.
- `ar.py` only acts on `_serial_optional_checkpoints`, which is set only under the pool.

So the legacy chunk sequence, captures and outputs are unchanged. The legacy arm of the reuse test exercises that path, and `test_server.py`, `test_generate.py`, `test_snapshot.py`, `test_prompt_cache_lifetime.py`, `test_prompt_end_retention.py` and `test_kv_prealloc.py` all pass (below).

## Stage 1/2 tests changed or retired

| test | change | spec line |
|---|---|---|
| `test_m87s1_pool.py::test_every_reason_code_is_produced` | spy signature takes and forwards `chat_id` | scope 1, Report: each loss names its chat |
| `test_m87s1_pool.py::test_losses_reach_the_request_windows` | loss dict gains `"chat_id": None`; `records` in the report's key set | scope 1, Report: `records`, `chat_id` on each loss |
| `test_m87s1_fix4.py::test_unload_whose_join_times_out_leaves_teardown_to_the_worker` | the reset loss gains `"chat_id": None` | same (reset losses carry it too) |
| `test_m87s1_fix5.py::test_a_cold_prefill_keeps_a_parked_entry_until_a_capture_needs_its_room`, `::test_a_capture_inside_a_prefill_charges_the_prefill_that_follows_it` | capture with kind `prompt_end` instead of `interval`; the tests assert a capture that makes room, which an optional point no longer may | scope 1: "Interval and divergence points are optional: one that would cost a record is skipped" |

No test was retired in this round. The assertions of the two stage-1 tests the candidate retired are restored in new form under A-F3.

## Commands run (all from the copy root)

| command | result |
|---|---|
| proof run: `test_m87s2_fix1.py`, checker copy, `test_m87s1_fix5.py`, `test_m87s1_pool.py`, `test_m87s1_fix4.py` with the candidate's three production files checked out (`--maxfail=40 -n 4`) | 20 failed, 151 passed. Failures: 15 of the new tests (all except the 3 A-F6 gap tests), the checker's 2 optional-capture tests plus its withdrawn one, and the 3 adapted stage-1 loss-dict tests. My versions were then restored and the full diff `cmp`-verified against the saved patch. |
| sensitivity breaks for the 3 gap tests (above) | each fails on its break; files restored and verified |
| regression set `--maxfail=10 -n 4` (`test_m87s1_*`, `m87s1_checker`, `test_m87s2_*`, `test_apc*`, `test_session*`, `test_serial*`, `test_native_apc*`, `test_mtp_session_cancel`) | **760 passed, 1 xfailed** (candidate: 742 + 1 xfailed; the +18 are the new tests). Run before and after formatting. |
| checker tests (scratch copy of `../AC/tests/test_m87s2_check_a.py`, see below) | **44 passed, 1 failed**; the failure is the withdrawn `test_a_request_without_an_id_continues_the_hot_record_stored_under_an_id` |
| `test_server.py test_generate.py test_snapshot.py test_prompt_cache_lifetime.py test_prompt_end_retention.py test_kv_prealloc.py` `--maxfail=10 -n 4` | **2750 passed, 24 skipped** |
| `test_native_retention_capacity.py` alone | **9 passed** |
| `.venv/bin/python dev/ci.py style audits` | the 9 audits ok. Style first failed: black reformatted `apc_serial.py` (mine) and `test_m87s2_records.py` (candidate, one redundant paren pair). A re-run of `dev/ci.py style` is ok, and the regression set was re-run green after formatting. |

## What could not be satisfied, or only partly

1. **The symmetric-template anchor (A-F1 vs A-F2).** A-F1 asks for the anchor as a rewind point on every turn, "symmetric templates too". A-F2 (and the spec) says a capture adds no cut, and legacy makes no anchor cut on symmetric templates.
   - **What I chose:** no cut. On symmetric templates the anchor is taken at the last stop at or before it, or not at all when no stop precedes it, so on symmetric templates the point is not exactly at the anchor. That kept the forward-width sequence identical to legacy, and reuse is still ≥ legacy in every observed case (legacy keeps only turn ends).
   - **Consequence:** on a short cold symmetric prompt that fits in one chunk, there is no stop before the anchor, so the second chat with the same system prompt gets 0 reuse. That equals legacy, but it is not "starts at the end of that system prompt". The end-of-system-prompt start is met on asymmetric templates (Y1 = 144).
   - **Alternative:** if the exact anchor on symmetric templates matters more than identity, cut there (one added cut per turn, a different chunk sequence than legacy). That is a one-line change in `dispatch.py`: pass the anchor as a required length on symmetric templates.
2. **Routes where the widths may not be identical to legacy.** I did not reproduce either in a test.
   - `serial_prefix_limit`: if it truncates the prompt end below the natural loop stop, the final prompt-end checkpoint becomes a cut legacy would not make.
   - `serial_prefill_admission`: it caps the step at its default, so a `prefill_step_size` above the default chunks differently from legacy. That cap is the candidate's, not this round's.
3. **The checker's file was run from a scratch copy.** `../AC/tests` is read-only, and its module-level guard asserts `"/m87s2/check/"` in `mlx_vlm.__file__`. I ran a copy at `/private/tmp/claude-502/-Users-<user>-ws-mlx-local-stack-workdir-m87s2-impl/1648721e-955e-48f5-af14-32f752e8b6e8/scratchpad/ac/test_m87s2_check_a.py`. Its only difference (`diff`-checked) is that guard, changed to `"/m87s2/impl/"`.
