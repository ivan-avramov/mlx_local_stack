"""S35-P15: the shrink-OFF scan counts every line naming `shrink-on-retire` except the worker's startup banner.

The first real run (2026-12-10, NEW max1) refused on the banner `Per-chat cache: … shrink-on-retire disabled …` (the flag's
own confirmation) while the log held 0 `Session cache shrink-on-retire:` events. Provenance: `BANNER_OFF` is verbatim from that
run's NEW max1 worker log, `EVENT` verbatim from its OLD max1 worker log; `BANNER_ON` is synthetic (the OFF banner with the
flag word swapped, as OLD's own banner reads)."""
from pathlib import Path

from bench import s34_carry_over as C

BANNER_OFF = ("2026-12-09 15:28:49,829 - mlx_vlm.server - INFO - Per-chat cache: explicit-chat-id enabled, anonymous hash-chain "
              "matching enabled, shrink-on-retire disabled, headroom-eviction disabled")
BANNER_ON = BANNER_OFF.replace("shrink-on-retire disabled", "shrink-on-retire enabled")
EVENT = ("2026-12-09 14:49:27,731 - mlx_vlm.generate - INFO - Session cache shrink-on-retire: TurboQuantKVCache offset=19 "
         "reduced owned buffers by 259.75 MiB (260.00 -> 0.25 MiB)")


def _completed(sid):
    return (f"2026-12-09 15:29:00,000 - mlx_vlm.server - INFO - Request completed: endpoint=chat model=m backend=cached_session "
            f"session={sid} cached_tokens=0 prompt_tokens=13 stream=False")


def _log(tmp_path, lines):
    p = tmp_path / "worker.log"
    p.write_text("\n".join(lines) + "\n")
    return p


REQS = [{"id": "max1/warmup/warmup/t1", "headers": {C.SESSION_HEADER: "s1"}}]


def test_the_startup_banner_is_not_a_shrink_line(tmp_path):
    for banner in (BANNER_OFF, BANNER_ON):
        problems, lines = C.shrink_off_scan(_log(tmp_path, [banner, _completed("s1")]), REQS)
        assert lines == [], (banner, lines)
        assert problems == []


def test_a_real_shrink_event_is_still_counted(tmp_path):
    problems, lines = C.shrink_off_scan(_log(tmp_path, [BANNER_OFF, EVENT, _completed("s1")]), REQS)
    assert len(lines) == 1 and "Session cache shrink-on-retire:" in lines[0]


def test_a_malformed_shrink_event_line_is_still_counted(tmp_path):
    odd = "2026-12-09 15:30:00,000 - mlx_vlm.generate - INFO - Session cache shrink-on-retire: PreallocKVCache offset=? (no sizes)"
    problems, lines = C.shrink_off_scan(_log(tmp_path, [odd, _completed("s1")]), REQS)
    assert len(lines) == 1


def test_a_shrink_event_that_contains_the_banner_text_still_counts(tmp_path):
    """S35-P15 r2 (Sol P1): only the WHOLE banner message is exempt — an event whose class name carries `Per-chat cache:`
    (a custom cache), or a malformed line holding both strings, still counts."""
    custom = ("2026-12-09 14:49:27,731 - mlx_vlm.generate - INFO - Session cache shrink-on-retire: Per-chat cache: CustomKVCache "
              "offset=19 reduced owned buffers by 259.75 MiB (260.00 -> 0.25 MiB)")
    both = "2026-12-09 15:30:00,000 - mlx_vlm.server - WARNING - Per-chat cache: odd state; shrink-on-retire: forced"
    trailing = BANNER_OFF + " shrink-on-retire: forced"
    for line in (custom, both, trailing):
        problems, lines = C.shrink_off_scan(_log(tmp_path, [line, _completed("s1")]), REQS)
        assert len(lines) == 1, line


def test_the_banner_with_headroom_eviction_enabled_is_exempt_too(tmp_path):
    line = BANNER_OFF.replace("headroom-eviction disabled", "headroom-eviction enabled (0.85)")
    problems, lines = C.shrink_off_scan(_log(tmp_path, [line, _completed("s1")]), REQS)
    assert lines == []
