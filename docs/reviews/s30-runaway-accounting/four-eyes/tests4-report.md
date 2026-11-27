I amended `session_rows_of` as asked: it now reads the leg's `chain.json` and passes it as `chain=`. `s30c_frozen` on candidate 2 is still **143 passed, 2 failed** (145 tests), and the same two F1 read tests fail, now for a different reason.

The `chain=` argument works, since the readout no longer refuses outright. It now fails with `FileNotFoundError` on `items/e1__oc__PICK__s1__python__b.json`. Candidate 2 deliberately re-verifies each promotion against the accepted attempt's sealed item record (fix report lines 10–13). The check requires that:
- the record exists;
- its facts match the attempt's, including `request_uid`;
- its sha equals the attempt's `item_record_sha256`.

My `leg_with` fixture writes no such record and uses a dummy `"0" * 64` sha, so the F1 happy-path tests can't pass as built. This is the same kind of seam mismatch as before, not a defect in candidate 2.

I did not change it, because you told me to touch only `session_rows_of`. The fix is in `leg_with`: write `S.write_item_record(ch.root, <slot of b>)` and use its `sha256` as the attempt's `item_record_sha256`. I'd also make `FakeReader.read_bytes` raise `RefusalError` for a missing file, which is what the real reader does; with that change a missing record would count as a refusal, not an error. Tell me if you want me to make that amendment.

The other 143 tests pass on candidate 2. That includes the F5 tests, the discard end-to-end tests and the unpromoted-refusal cases, which pass here because the readout still refuses. The only change since my last report is in `test_fix_round.py`, in `session_rows_of`.
