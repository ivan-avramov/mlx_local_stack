`load_attempt` and `_kv_load_attempt` now read a tg1-p426 leg holding `<slot>.accounting.json` and `<slot>.harness_dnf.json`, checked the way the A8 loader checks them. To get there I had to change `session_slots` / `_inventory_rows` as well as `load_items`, which is more than the brief named (details below). The frozen suite passes; the wider suite has 18 failures and 58 errors, all from result data missing in this copy. Nothing is committed.

## The change (only `benchmark/bench/p426_verify.py`)
1. **New `p426_sidecars`**, called by both loaders after `load_dnf`. If a leg has no sidecar files and no `p426_harness_dnf` / `p426_accounting_faults` entries, it returns None and the leg reads exactly as before. Otherwise it runs the two A8 checks unchanged:
   - `_a8_inventory`: each harness-DNF sidecar must be sealed and equal to chain.json's record.
   - `_a8_accounting`: the list entry and the sidecar must both exist or both be absent, the markers must agree, the sidecar must pass `accounting_problems`, and an orphan refuses.

   On top of that it refuses three things: rows on disk that differ from the slot inventory's rows, any rule-9.3 slot-history problem `_a8_inventory` reports, and a harness-DNF sidecar for a slot that isn't a harness DNF of this session. The A8 loader just skips such a sidecar; I made it refuse so it fails closed.
2. **Attaching to the slot.** Harness DNFs are added to `dnf`, marked `harness_dnf=True`, so `check_planned` counts them. The attempt dict gets two new keys, `harness_dnf` (ids) and `accounting` (`{id: {rerun_index, failed_checks}}`).
3. **`load_items`** takes a new `sidecars=` argument. With it, the two sidecar kinds are skipped, as `_a8_load_items` does, and an accounting-fault row may have no item record. Without it, and for any other unexpected file, behaviour is as before. I also added an `i is not None` guard on the attempt-index match.
4. **Beyond the brief (needed for the goal):** in the discard route, the slot that ends in `harness_fault_dnf` still has its candidate rows on disk. `session_slots` → `_inventory_rows` refused those ("scores no row slot of it") before `load_items` ever ran. So:
   - `_inventory_rows` now accepts an id whose scored slot is a harness DNF, but only if every row of that id belongs to one of the slot's harness-fault attempts. Anything else still refuses.
   - `session_slots` also routes ids listed in `chain.p426_harness_dnf` through the inventory, when it is given the chain, and drops those ids from `rows`.
   - Item records of the discarded attempts are read and ignored.

## Commands and results
- `bench/tests/s30c_frozen`: **174 passed**.
- Throwaway check, `.s30c-scratch/test_sidecar_legs.py` together with the frozen suite: **198 passed**. It covers:
  - a plain leg and a promoted-rerun leg, each holding an accounting sidecar (item a) and a harness-DNF sidecar (item c; pre-outcome faults in the plain leg, the discard route in the promoted leg), read through both loaders;
  - five refusal cases on each leg and loader: stray file, orphan accounting sidecar, tampered harness-DNF sidecar, stray harness-DNF sidecar, tampered accounting sidecar.

  `show_refusals.py` confirmed each case refuses for its own reason.
- The 66 non-docker test files importing `p426_verify` / `p426_panel` / `p426_signals` (I left out `test_m76_b4b1_fe_golden_tg1.py` and `test_m76_b4b1_fe_chain.py` because they mention docker): **1502 passed, 37 skipped, 18 failed, 58 errors**. All 76 are tests that read real records under `results/m76/wave2.tg2/`, which isn't in this copy (FileNotFoundError, or "B8-A8 rows_root input m76/wave2.tg2/pairs/… is missing"). I reran the signals byte-identical regeneration tests on their own and they fail for that same reason.
- For a while that run overlapped an earlier run of the pre-fix code, which was then stopped at its time limit. The only failures were the missing-data ones above.

## Could not satisfy
- **Byte-identical regeneration of the committed SIGNALS and B8-A8 outputs is unverified** here because `wave2.tg2` is missing. No committed leg in the copy has either sidecar kind or a non-empty `p426_harness_dnf` / `p426_accounting_faults`, so committed legs take the unchanged path. Whether the outputs stay byte-identical still needs a run against the real data.
- **Mislabelled harness DNFs in signals (not fixed, outside the brief):** `p426_signals.py` (lines 134 and 451) labels every id in `att["dnf"]` as `transport_dnf`. A harness DNF read through these loaders would be mislabelled, even though its record carries `harness_dnf=True`.
- `session_slots` only sees harness-DNF slots when it is given the chain; both loaders pass it.

The two scratch files and the run log are in `.s30c-scratch/` (untracked).
