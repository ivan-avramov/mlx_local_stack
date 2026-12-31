I wrote 67 test cases in one file. On the baseline, 57 pass and 10 fail. All 10 failures are the ones I expected, each for the reason the specification fixes. The earlier 14 re-freeze failures came from my own setup, which I fixed; those cases now pass.

**Files** (only `benchmark/bench/tests/s30b_frozen/`):
- `__init__.py`
- `test_member_build.py`

**Method.** The A8 tests reuse the existing `_export_setup` / `A8World` fixtures from `test_m76_b4b2_impl_panel.py`. I rewrite only B8-A8's `v8_base.gitlinks`, and FROZEN's `build` and `b8_sha256`, on disk. Validation tests keep the committed layout: `B8-A8.json` sits beside `panel/<member>/`. I used these classes:
- **REPRODUCES:** fails on the baseline for the reason the spec fixes.
- **INVARIANT:** must not change.
- **NEW:** behaviour the baseline never had.

| Test | Class | Baseline |
|---|---|---|
| `a8_export_from_s4_pins_freezes_s4_and_validates` (criterion 1) | REPRODUCES | **FAIL** (`s3` stamped) |
| `a8_export_from_s3_pins_freezes_s3_and_validates` (criterion 2) | INVARIANT | pass |
| `build_is_the_only_thing_the_b8_a8_pins_change` (A8 s3 and s4 records differ only in `build` and `b8_sha256`) | INVARIANT | pass |
| `a8_export_refuses_gitlinks_matching_no_kv_build` ×4 (criterion 3: unknown, mixed s4 vlm with s3 serve, `{}`, one pin; nothing frozen; message names the gitlinks) | REPRODUCES | **FAIL** ×4 (the export succeeds instead of refusing) |
| `a8_export_refuses_gitlinks_matching_two_kv_builds` (s4 pins monkeypatched equal to s3's) | NEW | **FAIL** |
| `validation_refuses_a_member_whose_b8_a8_gitlinks_match_no_kv_build` ×2 (criterion 3: unknown, mixed; B8-A8 is edited and the member's `b8_sha256` follows it) | REPRODUCES | **FAIL** ×2 |
| `validation_refuses_an_s3_label_on_an_s4_a8_member` (criterion 4) | REPRODUCES | **FAIL** |
| `validation_refuses_an_s4_label_on_an_s3_a8_member` | INVARIANT | pass |
| `validation_refuses_a_build_that_is_not_the_members` ×7 (s2, s9, "", null, int, list, missing; the member is exported on s3 so the test runs on the baseline too) | INVARIANT | pass ×7 |
| `validation_accepts_the_derived_build_not_a_constant` (s4 member validates while `KV_PANEL_BUILD` is forced to `"s3"`) | REPRODUCES | **FAIL** |
| `wave1_export_freezes_s3_and_validates` (A2 and A5 through `kv_export`) | INVARIANT | pass |
| `committed_frozen_records_validate_unchanged_in_place` ×8 (A1–A5, A7-s1/s2/s3; build is `s3`, FROZEN bytes untouched; criterion 5) | INVARIANT | pass ×8 |
| `committed_member_copy_validates_with_no_b8_a8_anywhere` ×8 | INVARIANT | pass ×8 |
| `refreezing_a_committed_member_reproduces_its_frozen_record_exactly` ×14 (`kv_freeze` over each committed member's own packets and metadata, byte-identical, with and without an s4 B8-A8 beside it; A3 excluded) | INVARIANT | pass ×14 |
| `wave1_and_a7_refuse_any_build_but_s3` ×16 (A1, A4, A7-s1, A7-s3 with s4, s2, null or missing) | INVARIANT | pass ×16 |

Criterion 6 is not part of this suite. I did not run the other existing `p426_panel` test files.

**Ambiguous or untestable:**
1. **Where validation finds B8-A8.** `kv_check_frozen(out_dir)` takes only the member directory, and the spec leaves the mechanism free. My validation tests assume it can reach B8-A8 either through the FROZEN record or at `<panel>/../B8-A8.json`. If the implementer embeds the gitlinks or build in FROZEN at export, the two "validation refuses a B8-A8 with bad gitlinks" tests will not see my edit to the sibling file. They would then need a different mutation, so please settle this before the second delivery.
2. **Existing A8 tests will conflict.** The `A8World` fixture in `test_m76_b4b2_impl_panel.py` seals `v8_base.gitlinks={}`. Under the spec an empty gitlinks map matches no build and must refuse, so the existing `test_the_a8_member_is_frozen_against_b8_a8_and_selects_on_passed` will break. Its fixture needs s3 gitlinks, and that edit is outside my directory. This bears on criterion 6.
3. **Ambiguity test depends on call-time reads.** It monkeypatches `p426_plan.EXPECTED_BUILDS["s4"]` and works only if the implementation reads the dict when it runs, not a copy taken at import.
4. **Error wording.** The spec says refusals "name the gitlinks". I assert that the text contains "gitlink" (case-insensitive) and each offending pin. I assert nothing about the exact wording.
5. **A7 members under an s4 B8-A8.** `A7-*` export needs the full tg1 context, so I cover it only through re-freeze. That test puts an s4 `B8-A8.json` beside the panel and shows A7 stays `s3`. A real A7 export with an s4 B8-A8 is untested.
6. **A3.** Its committed record carries the pre-V1 rubric. I validate it but do not re-freeze it.
