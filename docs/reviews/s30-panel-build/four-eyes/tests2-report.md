**Verdict: merge.** The candidate meets criteria 1–5. The suites show the same failing set as the baseline. I found two minor items and nothing blocking.

**1. Test directory.** The files in `bench/tests/s30b_frozen/` have mtimes of 02:12 local (`__init__.py` at 02:10, `test_member_build.py` at 02:12). The box clock is now 10:42Z, so that is about 10:12Z if local is UTC−8, before your 10:14:09Z freeze. I have no recorded checksum from the freeze, so the mtime is the only evidence. I made no edits after the freeze.

**2. Results on the candidate.**
- **My frozen tests:** 67 passed in 46 s, up from 57 passed and 10 failed on the baseline.
  - All 10 former failures pass:
    - s4 export (REPRODUCES)
    - 4 no-match export refusals (REPRODUCES)
    - the two-builds ambiguity refusal (NEW)
    - 2 validation refusals for unmatched gitlinks (REPRODUCES)
    - the s3-label-on-s4 refusal (REPRODUCES)
    - the derived-build-not-a-constant test (REPRODUCES)
  - Every INVARIANT test that passed on the baseline still passes.
- **The 15 suites you listed:** `16 failed, 342 passed, 4 skipped, 7 errors in 326.42s`, verbatim. That equals the implementer's baseline.
  - All 16 failures and 7 errors are in `test_m76_b4b2_impl_golden.py` and `test_m76_b4b2_fe_real.py`, which need the committed tg2 records absent from this copy.
  - The 4 A8 export tests the implementer reported as newly failing (two in `fe_packet`, two in `impl_panel`) pass now with the s3-pinned fixtures. I did not run the pre-fixture state, so I checked this against the report only.
  - I did not save the baseline's failing ids, only the counts and file split.

**3. Ambiguity 1 (where validation finds B8-A8).** My validation tests exercise it as written. They put `B8-A8.json` beside `panel/`, and the sha binding is what the code checks.
- `test_validation_refuses_a_member_whose_b8_a8_gitlinks_match_no_kv_build` rewrites the B8-A8 file and `b8_sha256` together, so only the gitlinks are wrong, and it passes.
- Not covered by my tests: a missing B8-A8, and a B8-A8 whose sha differs from FROZEN's `b8_sha256`. The implementer's throwaway checks cover both, but I did not run them.

**4. Review against the specification.**
- **Build derivation** (`p426_panel.py:1265`): it matches the settled constraints. It selects over `KV_BUILDS`, reads `EXPECTED_BUILDS` at call time, and refuses on zero or several matches with a message naming both gitlinks.
- **`kv_freeze`** (`p426_panel.py:1639`): it refuses an A8 member with no build in `meta`, or one not in `KV_BUILDS`. It refuses a Wave 1 or A7 member whose build is not `s3`. It does not check an A8 build against B8-A8. Validation does, and `kv_export` validates immediately, so this is acceptable.
- **Export order** (`p426_panel.py:2211`): the build is derived after `kv_a8_context` verifies B8-A8 and before any packet is written. My refusal tests confirm no `A8-s1` directory or `.partial` is left behind.
- **Validation** (`p426_panel.py:1688`): it compares the frozen build with the derived build and no longer uses a constant. The frozen `A3` rubric exception is untouched. Wave 1 and A7 need no B8-A8, as my copy-without-B8-A8 tests show.
- **Fixtures:** the two fixtures now seal the s3 pins, which matches the designer's decision.

**Findings** (neither blocks the merge):
- **F1, `p426_panel.py:1677`, minor:** the default lookup `out.parent.parent / "B8-A8.json"` is not resolved. For a bare relative `out_dir` such as `A8-s1`, it gives `./B8-A8.json`, which is the panel root, not its parent (confirmed with `Path`). It fails closed ("missing or unreadable"), so no false acceptance. Using `Path(out_dir).resolve()` would fix it.
- **F2, `p426_panel.py:1806`, `1815`, `1821`, `2273`, minor and deliberate:** `kv_ingest`, `kv_seal`, `kv_cursor` and `kv_panel_members` call `kv_check_frozen(out_dir)` with no B8-A8 path. The CLI's `--b8-a8` is not passed down. An A8 member therefore validates only when B8-A8 sits beside the panel root, as in the committed layout. A B8-A8 stored anywhere else refuses at ingest, seal and cursor. This fails closed and the implementer disclosed it. Pass the path through if non-standard layouts are expected.

**Deviations from the specification:** none. `kv_check_frozen` gained an optional `b8_a8_path` argument. That is compatible with the interface, and the spec leaves the mechanism free.
