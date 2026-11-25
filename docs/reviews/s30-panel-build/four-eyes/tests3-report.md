**Verdict: merge.** The one-line change fixes F1, and nothing else changed.

**Tests.** The new file is `benchmark/bench/tests/s30b_frozen/test_fix_round.py` with 11 cases. `test_member_build.py` is unchanged. Both files together: `78 passed in 49.97s` (67 earlier plus 11 new). I did not run the new file on the baseline: none of its tests pass there, since the baseline stamps `s3` on A8 members and has no B8-A8 lookup.

| Test | Class | Candidate 2 |
|---|---|---|
| `a_bare_relative_member_directory_finds_the_b8_a8…` (`A8-s1`, working directory inside the panel root) | REPRODUCES | pass |
| `a_dot_relative_member_directory_finds…` (`./A8-s1`, same working directory) | REPRODUCES | pass |
| `other_relative_spellings…` ×3 (`panel/A8-s1` and `./panel/A8-s1` from the parent, `../panel/A8-s1` from inside) | INVARIANT | pass ×3 |
| `a_symlinked_member_directory_still_finds…` | INVARIANT | pass |
| `the_relative_lookup_is_still_bound_by_sha` (a different record in the same place refuses with "is not the record") | INVARIANT | pass |
| `an_a8_member_without_its_b8_a8…refuses` ("missing or unreadable") | INVARIANT | pass |
| `an_explicit_b8_a8_path_elsewhere_validates` (the default place is empty first, so the path argument does the work) | INVARIANT | pass |
| `an_explicit_path_to_a_different_record_refuses` (and the bound record still validates) | INVARIANT | pass |
| `an_explicit_path_to_a_missing_file_refuses` (no fallback to the default place) | INVARIANT | pass |

I checked that the two REPRODUCES tests catch the defect. I patched the old lookup (`out.parent.parent`) into memory only and ran the file against it, since I cannot edit the source. Three tests failed: the two bare-relative cases and `the_relative_lookup_is_still_bound_by_sha`, each with "missing or unreadable (B8-A8.json beside the panel root)". The other 8 passed. The third failure is expected, because that test also spells the directory as a bare relative path.

**Suites.** The 15 panel suites give `16 failed, 342 passed, 4 skipped, 7 errors in 300.97s (0:05:00)`. This matches the earlier candidate run in counts and in the failing ids. All 16 failures and 7 errors are in `test_m76_b4b2_fe_real.py` and `test_m76_b4b2_impl_golden.py`, which need the committed tg2 records absent from this copy.

**Review of the line** (`p426_panel.py`, `_kv_frozen_b8_a8`): `Path(out).resolve().parent.parent / "B8-A8.json"`.
- **Defect fixed:** relative spellings no longer give `.`. The pin spelling of the directory no longer matters.
- **Symlinks:** a member directory reached through a link looks beside the real panel root. That is the intended meaning, and the test confirms it.
- **Binding:** the sha comparison with `b8_sha256` is unchanged, and an explicit `b8_a8_path` is unaffected.
- **Remaining behaviour:** `kv_check_frozen` still decides A8 membership from the unresolved `out.name`. I considered `.` and symlinks with other names, and every such case refuses because `member != name`, so there is no false acceptance. This existed before the change.
- **F2:** ingest, seal, cursor and `kv_panel_members` still pass no B8-A8 path. This was deliberate and is already disclosed.

No new findings.
