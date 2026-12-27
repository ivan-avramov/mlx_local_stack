# M87 stage 3, part C 1: one hot slot against two

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, `mlx-vlm` `229a6ea9`, APC at 45 GB, 2026-12-27; one frozen schedule of 12 requests for both, chats of 32K, 128K and 255K. Instrument: `benchmark/bench/m87_s3_speed.py run --part switch`. Diagnostic; one run per setting.

Seconds to the first token of a continued chat (1,024 new tokens):

| chat | from a hot slot | from a parked record (one slot; two slots) |
|---|---|---|
| 32K | 2.00, 2.01 (one and two slots) * | 2.37, 2.40; 2.53, 2.45 |
| 128K | 4.74 (one slot); 4.23, 3.91 (two) | 4.14, 4.15 *; 4.04 * |
| 255K | 6.09; 6.00 | 6.35, 6.36 *; 6.35, 6.38 * |

`*` a row the instrument rejected, because the answer ended by itself before its fixed 256 tokens; its first-token time is not touched by that.

- **A parked chat costs little:** compacting the chat that leaves takes 0.2 to 0.4 s, expanding the one that returns 0.13 to 0.23 s. Read cold, the same chats take 43, 290 to 305 and 804 to 864 s.
- **Two slots rarely help at 45 GB:** only one of the six returns after another chat found its chat hot (128K, about 0.2 s sooner). With three chats the memory held one hot chat in both settings.
- Every return took the intended boundary; nothing was read again. Highest active peak 44.9 GB (one slot) and 45.2 GB (two); with the 2 GiB the allocator may keep, at most 47.0 and 47.4 GB of 48.3 GB.
- Not reached: a hot return at 32K and, with two slots, a parked one at 128K (in counted rows).
