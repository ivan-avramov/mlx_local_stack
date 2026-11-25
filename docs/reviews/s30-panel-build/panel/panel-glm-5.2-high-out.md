I have enough to report. Here are my findings.

---

## Findings

### F1 — `kv_freeze` accepts any known KV build for A8, not the one matching B8-A8
- **Location:** `p426_panel.candidate.py:1640-1645` (`kv_freeze`)
- **Severity:** minor
- **Evidence:** confirmed in source. The A8 branch checks `build not in KV_BUILDS` (any known build), not `build == kv_member_build(member, <b8_a8>)`. `kv_freeze` takes no `b8_a8` parameter, so it cannot derive the build itself; it trusts `meta["build"]`.
- **Problem:** A caller that passes `meta["build"]="s3"` for an A8 member whose B8-A8 gitlinks are the s4 pins freezes a mislabelled record (build `s3`, gitlinks `s4`). The mislabel is caught only later by `kv_check_frozen` (criterion 4), not at freeze. The spec explicitly makes the build mechanism free ("the caller may pass it through `meta`; mechanism free"), so this is per-spec, not a defect — but `kv_freeze`'s refusal message ("is not the build of its compared outputs") overstates a check it does not actually perform for A8.
- **Failure scenario:** A future caller of `kv_freeze` (not `kv_export`) passes a wrong-but-valid build for an A8 member; the frozen record is created with a false label and only refused at the next `kv_check_frozen`.
- **Proposed change:** Either soften the `kv_freeze` refusal message for A8 ("build must be one of `KV_BUILDS`; the build matching B8-A8 is checked at validation"), or have `kv_freeze` accept an optional `b8_a8` and derive/verify the build itself. The frozen tests do not cover a direct `kv_freeze` call with a mismatched A8 build (REFREEZABLE excludes A8).

### F2 — Dead fallback in `_kv_check_manifest` produces a misleading refusal for A8
- **Location:** `p426_panel.candidate.py:1705` (`_kv_check_manifest`, `build = build if build is not None else kv_member_build(name)`)
- **Severity:** minor
- **Evidence:** confirmed. `_kv_check_manifest` is only called from `kv_check_frozen` (line 1688), which always passes `build=kv_member_build(out.name, b8_a8)` (non-None). The `else` branch is unreachable in normal use. If reached directly (private function), `kv_member_build(name)` with `b8_a8=None` for an A8 member yields `got={mlx_vlm: None, mlx_serve: None}` and raises "match no KV build" — a message that reads as a gitlinks problem rather than "no B8-A8 provided."
- **Problem:** The comment "A8 without its B8-A8: refused (no build derivable)" describes the intent, but the actual error message blames the gitlinks. Confusing for anyone debugging a direct call.
- **Failure scenario:** Unreachable through public API; only matters if a future internal caller invokes `_kv_check_manifest` directly for an A8 member without a build.
- **Proposed change:** Drop the fallback (raise `build is required` if `build is None`), or leave a comment that the branch is defensive-only.

### F3 — Frozen tests miss: A8 member with B8-A8 entirely absent
- **Location:** `frozen_tests.py` (no test for the `_kv_frozen_b8_a8` missing-file path)
- **Severity:** minor
- **Evidence:** confirmed. `test_validation_refuses_a_member_whose_b8_a8_gitlinks_match_no_kv_build` rewrites the B8-A8 file but never removes it. `_kv_frozen_b8_a8` (`p426_panel.candidate.py:1283-1294`) has a distinct branch that catches `RefusalError` from `_kv_b8_a8` and re-raises "the B8-A8.json it is bound to is missing or unreadable" — untested.
- **Problem:** The "B8-A8 missing beside the panel root" refusal for an A8 member is asserted by no test.
- **Failure scenario:** An A8 member directory is copied/moved without its `B8-A8.json` beside the panel root; `kv_check_frozen` should refuse with the dedicated message, but no test pins that message.
- **Proposed change:** Add a test that deletes `B8-A8.json` (or points `b8_a8_path` at a non-existent file) and asserts the "missing or unreadable" refusal for an A8 member.

### F4 — Frozen tests miss: `b8_a8_path` override to a non-default location
- **Location:** `frozen_tests.py` (`a8_export` always uses `a8_path = tmp_path / "B8-A8.json"`, which equals the default `<member>/../B8-A8.json`)
- **Severity:** minor
- **Evidence:** confirmed. Every `kv_check_frozen` call in the frozen tests either omits `b8_a8_path` (default) or, through `kv_export`, passes the same path the default would resolve to. The override mechanism (`b8_a8_path` pointing elsewhere than `<panel_root>/../B8-A8.json`) is never exercised.
- **Problem:** The `b8_a8_path` parameter is part of the public `kv_check_frozen` interface (spec: "an A8 member's from the B8-A8 record it is bound to (`b8_a8_path`, else `B8-A8.json` beside the panel root)") but its ability to point at a non-default location is untested.
- **Failure scenario:** A consumer validates an A8 member whose B8-A8 lives somewhere other than the default; a regression in path handling would not be caught.
- **Proposed change:** Add a test that exports A8, then validates with `kv_check_frozen(member_dir, b8_a8_path=<a different dir>/B8-A8.json)` and asserts success; and one where that path is wrong and asserts refusal.

### F5 — Frozen tests miss: `kv_ingest` / `kv_seal` / `kv_cursor` on A8 members
- **Location:** `frozen_tests.py` (only `kv_check_frozen` and `kv_export` are exercised for A8)
- **Severity:** minor
- **Evidence:** confirmed. `kv_ingest`, `kv_seal`, `kv_cursor` all call `kv_check_frozen(out_dir)` with no `b8_a8_path` (`p426_panel.candidate.py:1807, 1815, 1821`), relying on the default path resolution for A8. The frozen tests add no A8 coverage for these. The existing suite's `test_the_a8_member_is_frozen_against_b8_a8_and_selects_on_passed` does exercise `kv_panel_members` (→ `kv_ingest`) for A8, so the path is covered — but only for `kv_ingest`, and only in the existing suite, not the frozen one.
- **Problem:** `kv_seal` and `kv_cursor` for A8 are not covered by any test in the material. They delegate to `kv_check_frozen`, so they inherit its A8 behavior, but no test pins that.
- **Failure scenario:** A regression in `kv_check_frozen`'s default-path resolution for A8 would break `kv_seal`/`kv_cursor` silently for A8.
- **Proposed change:** Add A8 cases to the frozen tests covering `kv_seal`/`kv_cursor` (or note that the existing suite covers `kv_ingest` and the others are thin wrappers).

### F6 — Scope request: `kv_freeze` validates the build at all (beyond spec)
- **Location:** `p426_panel.candidate.py:1643-1645`
- **Severity:** scope request (not a defect)
- **Evidence:** confirmed. The spec's interface for `kv_freeze` says only "writes `build` = the member's derived build"; it does not require `kv_freeze` to refuse a wrong build. The candidate adds a refusal for `build` not matching the member's expected build.
- **Problem:** None — this is a reasonable defensive check, but it is beyond what the spec asks for. Worth flagging since the request asks what the candidate does beyond the specification.
- **Proposed change:** None needed; if the spec is meant to be exhaustive, note this as an added protection.

---

**Summary:** No blockers or majors. Nothing fails in use under the supported conditions: mislabelled A8 members are refused at validation (criterion 4); existing s3 members (A1–A5, A7) validate unchanged (criterion 5); the `kv_check_frozen` signature change is backward-compatible (optional `b8_a8_path`), so no caller is broken. The findings are minor gaps in test coverage (F3, F4, F5) and cosmetic issues in `kv_freeze`/`_kv_check_manifest` messages (F1, F2), plus one scope request (F6).
