P1  
Location: `material/p426_panel.candidate.py:1640-1647`  
Severity: major  
Evidence: confirmed (source trace)  
Problem: `kv_freeze` accepts either known A8 build without deriving it from B8-A8, contrary to its specified interface. Tests exercise A8 only through `kv_export`.  
Concrete failure scenario: An s4 A8 caller passes stale `meta["build"]="s3"`; `kv_freeze` writes a falsely labelled `FROZEN.json`.  
Proposed change: Give `kv_freeze` the B8-A8 record/path and call `kv_member_build` internally, rejecting a supplied mismatch.

P2  
Location: `material/p426_panel.candidate.py:1282-1297, 1805-1822, 2145-2262, 2271-2283`  
Severity: major  
Evidence: confirmed (source trace)  
Problem: `kv_export` supports an arbitrary `b8_a8_path` and validates successfully with it, but subsequent `kv_ingest`, `kv_cursor`, `kv_seal`, and `kv_panel_members` cannot receive that path. They silently revert to `<panel-root>/../B8-A8.json`. This breaks the existing judging workflow and is not covered because frozen tests use only the committed colocated layout.  
Concrete failure scenario: Export to `/tmp/panel` using `/records/B8-A8.json`; export succeeds, then `kv_cursor("/tmp/panel/A8-s1", ...)` refuses because `/tmp/B8-A8.json` is absent.  
Proposed change: Thread an optional B8-A8 path through all validation consumers and their CLI entry points, retaining the current inferred path as the default.
