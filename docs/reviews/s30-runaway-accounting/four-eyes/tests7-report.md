`test_fix_round3.py` is written. On candidate 4 `s30c_frozen` gives **202 passed, 2 failed** (204 tests). The 2 failures show a real defect in candidate 4: a leg whose promoted runaway also carries an accounting sidecar can't be read.

## New tests (30 in `test_fix_round3.py`, all on disk layouts the loaders read)

Four legs are built: `plain_accounting`, `plain_hdnf`, `promoted_accounting` and `discard_hdnf`. Each is read through `load_attempt` and `_kv_load_attempt`.

| Test | Class | Cand 4 | Cand 3 (my reading of `candidate3.diff`) |
|---|---|---|---|
| Plain leg with an accounting sidecar is read; `accounting` names the fault (×2 loaders) | (a) | pass | fails: `load_items` refuses the sidecar as "mis-slotted" |
| Plain leg with a harness-DNF sidecar: `b` is a planned DNF slot with `harness_dnf=True` (×2) | (a) | pass | fails, same cause |
| Discard route ending in `harness_fault_dnf`, candidate rows still on disk: rows are `[a]` only (×2) | (a) | pass | fails: the inventory scores no row slot for `b` |
| **Promoted runaway with an accounting sidecar is read as the promoted row** (×2) | (a) | **FAIL** | fails (the sidecar is refused) |
| Stray file, orphan accounting, tampered harness-DNF, stray harness-DNF, tampered accounting: each refuses for its own reason; 10 case-and-leg pairs × 2 loaders | (a)/(b) | pass | refuses, but for the wrong reason, so my message assertions fail except the stray-file cases |
| Leg without sidecars reads unchanged (×2) | (b) | pass | pass |

The orphan case on `plain_hdnf` refuses with "accounting record(s) of no accounting-fault row" and the other cases with "accounting record is incomplete". I accept either wording.

## Finding: promoted + accounting leg is unreadable (medium)

- **Symptom:** both loaders refuse with "the accounting sidecar names another row". This is the finding-3 leg: a proven candidate with an accounting-only fault, promoted with the accounting marking.
- **Cause:**
  - `P426Hooks.after_attempt` writes the sidecar from the probe's own row (`p426_hooks.py:497`, `context.get("row")`), so its `row_sha256` is that of the candidate row.
  - The readers validate it against the slot inventory's row, which for a promoted candidate is the promoted view (`chain_rows.promoted_row` adds the facts and renames the flag), so the hashes can never match.
  - The check is `_a8_accounting` → `accounting_problems`, which candidate 4 now reuses in `p426_sidecars`.
- **Diagnosis:** when I wrote the sidecar from the promoted view's hash, both loaders read the leg. The row hash is the only defect.
- **Reach:** this also affects the A8 loader's `_a8_accounting`, which candidate 4 didn't change, so a promoted-with-accounting leg is unreadable on both reader families. The chain's own check (`p426_write_accounting`, `accounting_problems`) uses the probe row, so only the readers disagree.
- **Fix, either way:** hash the probe's raw row when validating a promoted slot. Or write the sidecar from the promoted view, which is awkward because the hook runs before promotion.
- Finding 3's promotion at the chain was already tested and works. This is its readout.

## Other notes
- My fixtures follow the real hook's behaviour, and the finding reproduces with them, but I did not run a real `P426Hooks` leg end to end into a loader.
- The refusal tests on `promoted_accounting` are not included, because that leg doesn't read yet.
- I did not run the wider suites this round. The fix report states 18 failures and 58 errors, all from result data missing in this copy, and I haven't checked that.

## Verdict

**Fix then merge.** The sidecar readout the round was for works: plain and discard-route legs read, and strays, orphans and tampering refuse for their own reason. Make the row-hash check for promoted-with-accounting slots consistent (above), then rerun `test_a_promoted_runaway_with_an_accounting_sidecar_is_read`.
