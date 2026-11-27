All of `s30c_frozen` now passes on candidate 2: **145 passed, 0 failed**. I ran it with `cd benchmark && ../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=short bench/tests/s30c_frozen`.

All edits are in `test_fix_round.py`:
- **`FakeReader.read_bytes`:** it now raises `V.RefusalError` for a missing file, as the real reader does.
- **`leg_with`:**
  - The default "good" facts now get a sealed item record. It is written with `S.write_item_record` under the leg root, and the attempt's `item_record_sha256` is that record's `sha256`.
  - A dict of facts gets a record only with the new `sealed=True` parameter. The record then holds exactly those facts, so only the fact under test can cause a refusal.
  - The unpromoted-refusal variants (no facts, no `chain.json`, facts that don't prove the budget, facts without `max_tokens`) are unchanged and have no record. They still refuse.
- **One test beyond what you named:** I also passed `sealed=True` to the F5 readout test `test_the_readout_refuses_facts_with_a_mismatched_request_uid`. Before, it passed only because the missing record made the readout refuse. Now the record exists and is consistent with the facts, so only the `request_uid` mismatch can refuse it.

The F1 happy-path tests now run through the sealed-record re-check, so a promoted row is read through the same check `_a8_runaway_check` uses. The F5 mismatch tests (inventory, sealed record at the barrier, readout) and the end-to-end discard tests also pass. The 50 s runtime is likely a cold import, like the 67 s earlier run that dropped to 0.4 s warm.
