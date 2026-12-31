# M87 stage 3, part C 2: four chats of 255K tokens under 45 GB

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, `mlx-vlm` `229a6ea9`, one hot slot, 2026-12-27; stage 2's frozen roster (`capacity_sha256` `347e7967…`). Instrument: `benchmark/bench/m87_s2_served.py capacity`. **PASS.**

- Chats A, B and C are read once (about 15 minutes each) and each comes back with its whole history (23 to 25 s a turn, answer included). The fourth, D, displaces A; B, C and D come back whole (25 to 30 s); A is read again in full (912 s).
- Highest active peak 44.4 GB, highest upper bound of resident memory 46.7 GB of 48.3 GB (stage 2: 46.6 and 47.6).
- **What 2 GiB instead of 1 GiB of allocator allowance costs:** at the end three chats are held, where stage 2 held four. While A is read again, B is dropped; in stage 2 it stayed.

## Again at the default of 42 (45.1 GB), `mlx-vlm` `334da343`, 2026-12-28 (C511)

`capacity-h1-at42.json`. The instrument says FAIL; its rule was written for 45, so 42 could not pass formally, and one difference is real:

- **No window crosses the limit:** highest active peak 41.2 GB, highest upper bound 43.4 GB of 45.1. macOS charged the process at most 43.5 GB (its own lifetime peak, every five seconds).
- **Three chats of 255K stay, as at 45.** Every chat that was still held came back whole in the same time (23 to 30 s a turn).
- **The difference:** with three such chats open, one small request on `/v1/completions` drops the oldest, because it needs a working space of its own beside them. At 45 it fitted, and the oldest was dropped one step later, when the fourth chat came.
