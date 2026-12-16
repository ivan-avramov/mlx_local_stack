"""M87 stage 1 I2: the disk-tier check keys on the tier's own fields, not on the counters every APC stats block carries."""
from bench import m87_s1_served as MS

# The fork's APCStats always reports these three counters, disk configured or not (mlx_vlm/apc.py APCStats.to_dict).
COUNTERS = {"disk_hits": 0, "disk_writes": 0, "disk_write_failures": 0}
# A configured disk tier adds its own fields to the snapshot (mlx_vlm/apc.py: only when manager.disk is set).
TIER = {"disk_bytes": 0, "disk_max_bytes": 1 << 30, "disk_pending_bytes": 0}


def _metrics(extra):
    return {"server": {"apc": {"enabled": True, **COUNTERS, **extra}}}


def _disk_problems(problems):
    return [p for p in problems if "disk tier" in p]


def test_always_present_disk_counters_are_not_a_disk_tier():
    assert _disk_problems(MS.apc_problems("old", {"apc_enabled": True}, _metrics({}))) == []


def test_a_configured_disk_tier_is_refused():
    assert _disk_problems(MS.apc_problems("old", {"apc_enabled": True}, _metrics(TIER)))
