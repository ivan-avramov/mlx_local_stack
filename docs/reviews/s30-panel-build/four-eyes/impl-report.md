I've made the change in `benchmark/bench/p426_panel.py`, the only file I edited. Criteria 1–5 hold, but criterion 6 does not: 4 existing A8 export tests now fail. Their test fixtures record empty gitlinks (`gitlinks={}`), and the spec's settled constraint says no match must refuse. Those fixtures are outside my scope, so this needs your decision.

## What changed in `benchmark/bench/p426_panel.py`
- **New `kv_member_build(member, b8_a8=None)`:** A1–A5 and A7 members get `KV_PANEL_BUILD` (`"s3"`). An A8 member gets the one `KV_BUILDS` entry whose `EXPECTED_BUILDS` pins (mlx_vlm, mlx_serve) equal B8-A8's `v8_base.gitlinks`. No match or several refuses, and the message names the gitlinks.
- **New `_kv_frozen_b8_a8`:** finds an A8 member's B8-A8 at an explicit path, or by default at `B8-A8.json` one level above the panel root. That is the committed layout (`results/m76/panel/` next to `results/m76/B8-A8.json`). Its file sha256 must equal the frozen record's `b8_sha256`; a missing or different file refuses.
- **`kv_freeze`:** writes `build` from `meta`. A Wave 1 or A7 member with a build other than s3, or an A8 member with no valid build, is refused.
- **`kv_check_frozen(out_dir, b8_a8_path=None)`:** compares the frozen build with the member's derived build. The new argument is optional, so `kv_check_frozen(out_dir)` behaves as the spec's interface says.
- **`_kv_check_manifest`:** checks against the derived build instead of the constant, and says which build was expected.
- **`kv_export`:** derives an A8 member's build only after `kv_a8_context` has verified B8-A8, and before any packet is written. It passes the build in `meta` and the B8-A8 path to the final check.

No other field of a frozen record changes. Wave 1 and A7 records still freeze `build: "s3"`.

## Commands and results
Suites run from `benchmark/` with the brief's command (all 15 files):
- **Before:** 16 failed, 342 passed, 4 skipped, 7 errors. Every failure and error is in `test_m76_b4b2_impl_golden.py` or `test_m76_b4b2_fe_real.py`, because committed tg2 files are not in this copy (`wave2.tg2/run/v8_base.json`, pilot `HARVEST.json` / `leg.json`, `pairs/…json`).
- **After:** 20 failed, 338 passed, 4 skipped, 7 errors. The same 16 failures and 7 errors, plus these 4:
  - `test_m76_b4b2_fe_packet.py::test_a_leaking_item_refuses_the_member_export`
  - `test_m76_b4b2_fe_packet.py::test_a_clean_item_exports_a_member_frozen_against_b8_a8`
  - `test_m76_b4b2_impl_panel.py::test_the_a8_member_is_frozen_against_b8_a8_and_selects_on_passed`
  - `test_m76_b4b2_impl_panel.py::test_a_leak_refuses_the_member_per_item`

  Each fails with `A8-s1: B8-A8 v8_base.gitlinks (mlx_vlm None, mlx_serve None) match no KV build ['s3', 's4']`.
- A fifth test, `impl_panel::test_the_export_refuses_a_b8_a8_of_another_b8`, failed on my first attempt because the build was derived before B8-A8 was verified. I moved the derivation after verification and it passes again.

Throwaway checks: one scratch script, run twice and deleted after each run (nothing left in the copy). It uses the existing A8 export fixture with the gitlinks changed. All 14 checks passed on the final code:
- **C1:** with the s4 pins, export freezes `s4`; the record validates with the default lookup, with an explicit path and through `kv_panel_members`.
- **C2:** the same with the s3 pins gives `s3`.
- **C3:** export refuses gitlinks of `{}`, `None`, a foreign mlx_serve, or a match on two builds. No packet is written and no member or partial directory is left. Validating a record bound to a B8-A8 with unmatched gitlinks also refuses.
- **C4:** frozen s3 where s4 is derived is refused, and the reverse too. A missing or different B8-A8 file is also refused.
- **C5:** all 8 committed records (A1–A5, A7-s1/s2/s3) validate as `s3` with their bytes unchanged; copies relabelled `s4` are refused. `kv_freeze` still gives Wave 1 `s3` by default.

## What I could not satisfy: criterion 6 against the settled constraint
The two shared test fixtures record empty gitlinks in their `v8_base`, at `bench/tests/test_m76_b4b2_impl_world.py:114` and `bench/tests/test_m76_b4b2_fe_support.py:197`. "No match → refuse" makes every A8 export from them refuse. Both files are outside the files I'm allowed to change, so I left them alone. I also did not add a fallback for empty gitlinks, because that would weaken the guard the spec settles.

**Decision for you:** change both fixtures to record the s3 pins from `EXPECTED_BUILDS["s3"]`. I recommend that. Those worlds already label their `v8_base` as `build="s3"`, so the change makes them self-consistent, and the 4 tests should then pass unchanged. The alternative is to accept empty gitlinks as s3, which would let an unlabelled record through as s3, the kind of false label this change exists to stop.

One more dependency to know about: when `kv_check_frozen` is called without a path (by ingest, seal, cursor and `kv_panel_members`), an A8 member's B8-A8 must sit one level above the panel root. The committed layout already does this.

Nothing was committed. `git diff` also shows `src/mlx-serve` and `src/mlx-vlm` as changed; that is the symlink type-change that was already there at the start, not mine.
