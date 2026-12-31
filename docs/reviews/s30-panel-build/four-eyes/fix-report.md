The fix for the adopted finding is in and works. A bare relative member directory such as `A8-s1`, run from inside the panel root, now finds the same B8-A8 as the absolute path. The required tests and the frozen tests pass.

## The change
One line in `_kv_frozen_b8_a8`, `benchmark/bench/p426_panel.py:1287`. The default lookup now resolves the member directory before taking its grandparent:
`Path(out).resolve().parent.parent / "B8-A8.json"` (was `out.parent.parent / "B8-A8.json"`).
An explicit `b8_a8_path` is used exactly as before. Nothing else changed.

## Commands and results
All run from `benchmark/` with `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider --tb=line`:

- **Required tests plus frozen tests:** `test_m76_b4b2_impl_panel.py`, `test_m76_b4b2_fe_packet.py`, `test_m76_b3_impl_panel.py` and the scratch copy of `.s30b-material/frozen/` gave **125 passed, 2 skipped**.
  - The first attempt put the scratch copy at `bench/_scratch_frozen/` and 46 frozen tests failed with `FileNotFoundError`. The frozen test finds the real panel via `Path(__file__).resolve().parents[3]`, so it has to sit two levels below `bench/`. Re-run from `bench/_scratch_s30p5/frozen/` (still outside `bench/tests/`), everything passed.
- **Throwaway check of the finding:** it builds an A8-s1 member with the frozen tests' `a8_export` helper (s4 pins). It then calls `kv_check_frozen` four ways: absolute path, `A8-s1` and `./A8-s1` from inside the panel root, and `<panel>/A8-s1` from the panel root's parent.
  - With the fix: 1 passed.
  - With the old line temporarily put back: it fails with `panel A8-s1: the B8-A8.json it is bound to is missing or unreadable`, which is the reported bug. The fix was then restored and the check passed again.
- Both scratch directories are deleted, and only the three files the candidate already touched are modified under `benchmark/`.

## What I could not satisfy
- **`kv_check_frozen(".")` run from inside the member directory still refuses.** It fails with `build 's4' != 's3'`, but not because of the B8-A8 lookup. `kv_check_frozen` takes the member identity from `out.name`, and that is `""` for `.`, so the member is never treated as A8. Fixing it would mean resolving `out` at the start of `kv_check_frozen`, which also changes the names in refusal messages and how symlinks are followed. That is beyond the adopted finding, so I didn't do it; it needs its own call.
- No frozen test contradicted the specification.
- Nothing was committed.
