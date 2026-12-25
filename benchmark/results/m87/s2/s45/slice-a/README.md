# M87 stage 2, slice A: served against the shipped cache (2026-12-25 UTC)

One record per chat with rewind points (scopes 1–4, 6, 8 of `docs/specs/s44-m87-s2-parity.md` v0.7), text chats; pictures, video and penalties are slice B and are not in this build.
Two models, 47 requests each, deployed sampling, fixed seeds, `apc_max_hot` 2, `apc_memory_limit_gb` 45.

| file | what |
|---|---|
| `schedule-<model>.md` | the frozen schedule as a table: each request's expected start, written before the run |
| `compare-<model>.json` | the verdict of `bench.m87_s2_served compare`, request by request, with the start of each arm |

The arms: the shipped stack; slice A (`mlx-vlm` `1deb9919`); and the known positive, the version that mixes up two pictures of one size, `image_swap` case only. Their raw records hold the
models' full answers and go to the `evidence` branch with this session's harvest. The schedules (2.9 MB each) are not kept: `bench.m87_s2_served freeze` at stack `9ab36aa47` makes them
again; each verdict holds the `schedule_sha256`.

Result: FAIL as expected at this stage. Every failure is a picture or video request (they bypass the cache until slice B); every text request reuses at least as much as the shipped cache, and
every compared text pair has the same answer. The verdict is an interim one: the cold control (`apc-cold`) is not in it. What follows from it: L76.
