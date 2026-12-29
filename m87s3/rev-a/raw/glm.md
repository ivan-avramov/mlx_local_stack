I now have enough to write up the review.

---

## Round-1 findings

**Finding 1 (S1: a layer is not freed while others refer to it).** Resolved. `_extend_cache` (`mlx_vlm/generate/ar.py:1510-1527`) evaluates each joined layer (`_settle_layer(ca)`) before the next is copied, then clears the incoming list slot (`cache_b[i] = None`) and empties the donor (`_release_storage`). `GenerationBatch.extend` and `filter` call `self._eval_pending_state()` / `other._eval_pending_state()` before the cache change, so pending tokens and the prefill graph are drained first. Confirmed by the checker's weakref tests (`test_join_releases_old_layers_and_donor_arrays`, `test_join_with_pending_next_tokens_graph_does_not_pin_old_layers`, `test_leave_releases_old_layers_one_by_one_with_a_recurrent_layer`) and the resumed-checkpoint test.

**Finding 2 (S2: nearly full rows grow past the floor and keep the larger storage; admission prices one floor).** Resolved. `BatchTurboQuantKVCache._extend_into_floor` (`mlx_vlm/turboquant.py`) allocates exactly `max(floor, positions)` once and writes each side's used part into it; `_filter_into_floor` keeps exactly the floor while survivors fit, falling back past it. `_pinned_need` (`mlx_vlm/apc_admission.py:438-447`) returns `rows*(floor + LAYER_COPIES*layer)` for a by-layer group within the floor. Confirmed by `test_join_onto_nearly_full_rows_never_holds_more_than_a_floor_D` (fails on the released code, passes on the candidate) and the randomised capacity checks.

**Finding 3 (S3: "empty side" — rows without storage vs no rows; a lone row also uses the batch engine).** Resolved. `check_extend` (`turboquant.py`) refuses a join where one side has rows but no storage (`keys is None` with `batch_size > 0`) before anything changes; a side with no rows and no storage still joins (`_extend_into_floor` skips it). A lone row is charged one floor (`_pinned_need` with `rows==1`). Confirmed by `test_a_side_with_rows_but_no_storage_is_refused_before_anything_changes` and `test_admission_formula_is_unchanged_without_a_layer_size`.

**Finding 4 (S4: a failed join cleaned up through the damaged batch; pausing copies a row).** Resolved. `_ends_batch_on_failure` (`ar.py:1594-1614`) sets `_broken` and re-raises; `_refuse_broken` guards `extend`, `filter` and `next`. `BatchGenerator.broken` exposes it. The server's `_fail_group` (`generation.py:4509`) forces `drop=True` when `engine.broken`, so the engine is closed without `remove`/`filter`/`eval`, and `traceback.clear_frames` drops the error frames that could pin the arrays. `_step` re-raises when the batch is broken. Confirmed by the builder's `test_the_failure_trace` and the checker's `test_worker_failure_first_and_last_layer_with_an_idle_chat_and_a_waiter` (first/last layer, idle chat, waiter) and `test_isolated_row_error_leave_failing_breaks_the_batch`. Pausing keeps the row's memory counted (see the note below).

**Finding 5 (G F1/F2/SR1: every join/leave/step/just-left term re-derived, in every ordering).** Resolved. `LAYER_COPIES=2`, `_pinned_need`, `charge_for` (per-row unit, peers raised), `decide` (raise applied to `peer.pinned` for by-layer) and `settle` (no `lingering` for by-layer) are all re-derived. The four `_JOINS` orderings of stage 2 pass. The designer's addition measures `layer_floor_bytes` wherever a batch decodes plainly (no drafter, `mtp`, `suffix`), with `test_the_new_price_holds_wherever_joined_requests_decode_plainly`; `dflash`/`eagle3` keep stage 2's price. The builder's per-window table shows the charge covers the peak in every measured window.

---

## Other findings

**1. Minor — growing by-layer groups keep the old `3N-2` charge, not re-derived.**
- Location: `mlx_vlm/apc_admission.py:438-441` (`_pinned_need`), `mlx_vlm/apc_admission.py:540-549` (`charge_for` raises).
- Severity: minor.
- Evidence: confirmed in source. `_pinned_need` returns `rows*(floor + LAYER_COPIES*layer)` only when `not self._grows(width)`; past the floor it falls through to `(PINNED_COPIES*rows - 2)*scaled_floor`. The engine still joins and leaves layer-by-layer past the floor (`_extend_into_floor` allocates `max(max_idx, prealloc_tokens)`; `GenerationBatch.filter` settles each layer regardless of floor), so the past-floor peak is the layer-by-layer peak, not the old lazy peak.
- Problem: spec point 4 says "every term … is derived again, not only `PINNED_COPIES`." The past-floor term is not derived again. For typical models (`layer/floor` small — the tiny model measures `L/F ≈ 0.2`, real served models with 32+ layers are far smaller) the old formula over-charges, so the protection holds. For a hypothetical model whose largest single layer is a large fraction of the floor, the layer-by-layer peak (`3*floor + 2*layer` for a 2-row join) can exceed the old charge (`4*floor` for N=2) once `layer/floor > 0.5`. Not reproduced on a served model; the checker also flagged this as a note.
- Failure scenario: a served model with one dominant layer (e.g. a 2-layer model with a large fp16 last layer) decodes past the floor; two rows join; the charge is `4*scaled_floor` but the real peak is `3*scaled_floor + 2*layer_at_width > 4*scaled_floor`; under a tight memory limit a third request is admitted on a window the charge does not cover.
- Proposed change: either derive the past-floor by-layer charge too (`rows*scaled_floor + LAYER_COPIES*rows*layer_at_width`, with `layer` scaled by width), or add a peak test for a past-floor join/leave on a model with a large `layer/floor` and record it, as the checker asked.

**2. Minor — `_release_storage` mutates donor objects a later reader may still hold.**
- Location: `mlx_vlm/generate/ar.py:1567-1577` (`_release_storage`), called at `ar.py:1524-1526`.
- Severity: minor.
- Evidence: confirmed in source; not reproduced. `_release_storage` sets `donor.keys = donor.values = None` (and `ArraysCache.cache = [None]*…`). The prompt-batch path is safe: `PromptProcessingBatch.generate` rebinds `self.prompt_cache = []` (`ar.py:3792`) after the join. The resumed-checkpoint path is safe when the checkpoint becomes the engine's own batch, and `discard` calls `filter([])` which only clears the list. The checker's `test_a_batch_shaped_checkpoint_resumed_into_a_group_joins_intact_and_is_released` covers resume-then-join. The checker noted it did not exhaustively check `_checkpoint_bytes` and the session code after a resume.
- Problem: a path that reads a donor cache after a successful join would see `None` keys/values.
- Failure scenario: a session or checkpoint path that inspects a resumed `GenerationBatch`'s `prompt_cache` after the engine has absorbed it (e.g. for `checkpoint_bytes` accounting) reads `None` arrays and miscounts or errors.
- Proposed change: add a test that resumes a TurboQuant checkpoint into a running group and then reads the checkpoint's cache state, or document that the donor is consumed.

**3. Minor — by-layer pausing is not exercised end-to-end and the charge mechanism differs from the spec wording.**
- Location: `mlx_vlm/apc_admission.py:709-712` (`settle` skips `lingering` for by-layer); spec point 6 / A6.
- Severity: minor.
- Evidence: confirmed in source; not reproduced. For a by-layer pool, `settle` never appends to `lingering`, so a paused row's charge is released immediately and its memory is counted via the checkpoint's resident bytes instead. The spec says "pausing a request … its present charge stays." The memory is still counted (as resident), so the protection holds; the mechanism is different. The checker noted the resume paths of a paused TurboQuant row were not exercised end to end.
- Problem: literal mismatch with "its present charge stays" for the TurboQuant layout; untested pause/resume on the repaired engine.
- Failure scenario: a paused TurboQuant continuation is resumed into a group; an accounting path that assumes `lingering` for a recently-left row sees the charge gone and double-counts or under-counts room.
- Proposed change: add a pause/resume test on the TurboQuant layout through the worker, and either align the spec wording ("its memory stays counted") or keep a one-step lingering entry for by-layer pauses.

**4. Minor — `_m87s3_tiny.py` docstring inaccuracy.**
- Location: `mlx_vlm/tests/_m87s3_tiny.py`, `released_filter`/`released_extend` docstring and the module docstring "the released commit's `filter` and `extend` verbatim".
- Severity: minor.
- Evidence: confirmed in source (the checker noted it). The functions drop the upstream comment, inline `right=0`/`lp`, and prefix calls with `tq.`. They behave identically to the released module on all 30 random schedules, so the known-positive is valid.
- Problem: the docstring claims "verbatim" when it is a behavioural copy.
- Failure scenario: a future maintainer trusts the docstring and diverges from the released code without updating the known-positive.
- Proposed change: correct the docstring to "behaviourally equal to the released commit's `filter`/`extend`" as the checker asked.

**5. Note — `check_upstream_test_copies.py` fails (229), pre-existing.**
- Location: `dev/ci.py audits` → `check_upstream_test_copies.py`.
- Severity: note (not a defect of this candidate).
- Evidence: the builder showed the same 2 failures and 229 audit failures occur on a restored released tree; the affected tests are response-template, inkling, muse and Harmony-split families the diff does not touch. The fork requires a newer `transformers` than the development environment holds.
- Problem: the audit cannot be run against the released tree in this environment, so the "not the candidate's" claim is not proven here, only strongly indicated.
- Proposed change: re-run the audit in an environment with the required `transformers` before relying on A2/A3, as the checker asked.

Nothing else broken or failing was found in the diff or the reports.
