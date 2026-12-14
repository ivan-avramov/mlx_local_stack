import os
if os.environ.get("SCAN_CENSUS_OUT"):
    try:
        import scancensus  # noqa: F401
    except Exception:
        pass
