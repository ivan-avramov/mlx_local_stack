# Re-check report: M87 stage 3 part A, fix round (spec v0.3)

Copy at `c978de9a` plus the working-tree candidate. `import mlx_vlm` resolves to the copy. My test file: `../AC/tests/test_m87s3_check_a.py`, now 82 tests, 4.4 s, **82 passed**. Not repeated: the implementer's listed runs (credited as reported in `../A/fix-report.md`).

## 1. Scope points of the brief

| # | Scope point | Verdict | Evidence |
|---|---|---|---|
| 1 | Last layer (`BatchKVCache`) joins and leaves into exactly one floor per row; no growth after a leave (S2) | **Met, by my runs** | 16 seeded random schedules (joins, steps, leaves, 1 to 4 rows, floors 48/64/96, used at floor-2 to floor, padded rows) on a `[TurboQuant, BatchKVCache]` layout through `_extend_cache` and `GenerationBatch.filter`, against upstream's own `BatchKVCache.extend` / `filter` on identical copies: same used keys and values, offsets, padding and idx after every change, and a decode step never reallocates. Storage equals the floor after every change while the positions fit. S2 case (leave at the floor with 2 padding positions): the repaired layer stays at 64 and the next 2 steps do not grow it. Upstream's code lands at 254 and then grows, so the test can see the defect. Peak of a leave on a real-size layer: ≤ the two surviving rows' layer + one row + 64 MiB. |
| 1b | A side without storage; no rows | Met, by run | A side with no rows and no storage joins. A side with rows but no storage is refused before anything changes, and the batch is not broken. The last layer's `_kv_floor` returns 0 for it, so upstream's path runs. |
| 1c | Pure fp16 layout keeps its join, leave and charge | Met, by run and code | `_layer_by_layer` is False without a TurboQuant entry, so the donor is kept (my test passes). `_layered` needs `layer_floor_bytes`; the stage 2 formula is unchanged without it. |
| 2 | Price per row in time | **Met in the cases I ran at ledger level; the real peak is not re-measured by me** | See section 2. |
| 3 | A leave that fails while pausing ends the whole batch | Met by the code, not re-run by me | `_schedule_continuations` checks `engine.broken` at once, calls `_fail_group(drop=True)` and `break`s. `extract` refuses a broken batch (`_refuse_broken`). I credit the implementer's two-pause test, with its revert check. My worker tests (first and last layer, join and leave, idle chat, waiter) still pass on the new candidate. |
| 4 | Pause and resume through the worker, with its peak against its charge; the donor-used-up comment | Comment present (`ar.py` in `_extend_cache`). I did not re-run the worker test. Not covered by me for wide widths, see F2. |
| 5 | Driver | Not re-run (GPU trace, an implementer run). |
| 6 | Tests | Not judged beyond the above. |

## 2. The price in time (ledger-level runs, first-model sizes where noted)

- **Wider joiner raises peers; the raise stays theirs.** Passes. After the joiner is cancelled before its first token, the peer keeps the raise and the ledger sum equals the peer's charge alone. A stale `first_token` on the ended charge changes neither the ledger nor `version`.
- **Prompt part given back once at the first token, and waiting requests looked at again.** `first_token` zeroes `prompt` once and bumps `version` only then. `_settle_admission` calls it every pass, so it is idempotent. Waiters re-attempt on a `version` change (`held.version == admission.version` skip), so a given-back prompt part wakes them.
- **Two prompts together.** The second sees the first as a peer, is priced as joined, and the first is raised to equal it. Each prompt part is given back separately (the second one's prompt part stays until its own first token).
- **A row left alone after a leave but padded.** Its charge is never lowered when the wide peer ends: its `kv` stays at least floor + joined share.
- **Mixed group (a resumed row beside layered rows).** At first-model sizes (floor 5.32 GB, layer 1.07 GB, 2048 elements, widths 9K and 100K), the resumed row's stage 2 charge is at least the layered per-row charge. Over-charging, not under. The resumed row does not raise its layered peers, which keep their own width's share. In the ledger the resumed charge's surplus (about 5 GB) covers that difference here. Not shown to be safe at every size, see F2.
- **Floor that is the whole context.** The new price applies only then (`whole` in `_build_serial_pool`); I read it in the code, and the implementer's pool test covers short-floor / plain / mtp / suffix / dflash.
- **dflash / eagle3, chats on the serial and session routes, fp16.** By the code: `layer` stays (0, 0) for a drafter kind that is not plain, `_layered` needs an `("ordinary", …)` key and no `holds`.
- **Charge never below the real peak in a window.** Not provable by me without real weights. The candidate's GPU worker test compares peak and charge in every window with short rows beside a wide one, and I credit it. No counter-example found in my ledger runs.

## 3. Findings

| # | Sev. | File:line | Scenario | Notes |
|---|---|---|---|---|
| F1 | minor | `mlx_vlm/apc_admission.py` (`_IN_FLIGHT // 2` term in `_layered_kv`) | On a small model the joined row is charged 512 MiB regardless of size. | Safe, over-charging. The constant was calibrated only on the tiny GPU model, so a model where the in-flight term is larger than the layer term has no measurement behind it. On the first model the layer term (1.07 GB) dominates. |
| F2 | major (not a blocker) | `mlx_vlm/apc_admission.py` `_layered` (holds → stage 2) | A resumed or paused wide row joining a layered group is priced by stage 2's formula, which the implementer's own measurement showed falls short for three ordinary rows at 7000 tokens on the GPU worker (1121 MiB peak against 954 MiB charge). A resumed row is rare and its charge also carries 3N-2 floors. At first-model sizes the ledger shows no shortfall (12.8 GB against 6.4 GB per layered row). The tiny-model shortfall is not shown to carry over. | The implementer lists it as unsatisfied. No failing test of mine for it. If a pause-and-resume at a wide width has to be certified, it needs its own run. |
| F3 | minor | `mlx_vlm/apc_admission.py` (raises are never lowered) | After the wide row leaves, the remaining rows keep the raised charge until they end. | Safe. It costs admission: a later request may wait that would fit. |
| F4 | minor | my own `test_the_charge_never_below_the_layer_peak_for_n_rows` | Passes, but no longer pins the specification: it calls `_pinned_need`, the stage 2 formula, which v0.3 no longer uses for ordinary rows. | Vacuous, not wrong. Not removed, since I may not delete it; it should be dropped. |

No wrong answer, no peak above the charge, and no request that never ends was found. No blocker.

## 4. Tests

My earlier tests that pinned a figure the specification changed (all 5 failed on the new candidate; updated, each now passes):

| Test (line of the old assertion) | Change |
|---|---|
| `test_one_layer_peak_within_layer_copies_in_a_random_ordering[0..3]` (the line `assert extra <= apc_admission.LAYER_COPIES * one * rows`) | The constant `LAYER_COPIES` is retired by the A4 price. The bound is now v0.3's A1: `one * (rows + 1)`, one layer of the group's rows plus one row of it. (The 64 MiB is not added, which is stricter.) |
| `test_admission_formula_is_unchanged_without_a_layer_size` (the line `assert wa._by_layer() is False`) | `_by_layer` is gone. The gate is `_layered(key, holds, width)`, False without a layer size. |

New tests this round (all pass):

| Test | Class | Outcome |
|---|---|---|
| `test_last_layer_random_schedule_reads_as_upstream_and_never_outgrows_floor` ×16 | invariant (contents) and defect (S2 growth) | pass |
| `test_s2_leave_at_2048_with_two_padding_positions_stays_floor_for_both_layers` | reproduces the S2 defect against upstream's `BatchKVCache` (254 then growth) and shows the fix | pass on the candidate |
| `test_last_layer_side_without_storage` ×2 | invariant | pass |
| `test_last_layer_leave_peak_is_one_new_copy_plus_one_row` | new behaviour (real memory) | pass |
| `test_a_joiner_cancelled_before_its_first_token_leaves_peers_raised_and_ledger_consistent` | new behaviour | pass |
| `test_two_prompts_together_second_sees_first_and_each_prompt_given_back_once` | new behaviour | pass |
| `test_padded_lone_row_after_a_leave_keeps_its_joined_share` | new behaviour | pass |
| `test_resumed_row_charge_beside_layered_peers_is_not_below_a_layered_row` | new behaviour (mixed pricing) | pass |

The remaining 58 earlier tests (random contents schedule against the released module for 3 codecs, release of old layers, failure breaking, worker failure at first and last layer with an idle chat and a waiter) pass unchanged.

Not covered by my tests: a real-weights peak, the A3 served run, the driver's A2 verdict, and the pause-failure test and the pause-and-resume peak test (credited from the candidate).

## 5. Verdict

**Merge.** The unquantized last layer joins and leaves into one floor and reads as upstream's in every ordering I tried. The price does what the brief asks in the ledger cases I ran, and no case of a charge below the peak, a wrong answer or a hung request was found. I would not stop the merge for F1 to F4. F2 is a gap in what was measured, not a failure I could reproduce. If the operator relies on pause and resume at wide widths, it should be run on real weights before switching to APC.

Not verified by me, only by the candidate's own reports: the 168 `test_server.py` failures (attributed to transformers 5.14 from the error text; I did not run them on the released tree), `check_upstream_test_copies.py` (229 failures, the same cause), and all real-model figures, which the implementer computed, not measured.
