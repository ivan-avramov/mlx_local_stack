# 240K prefill with the animated wallpaper off (L82, first check of L81)

`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, shipped configuration, MTP on, stack `f8688bf6c` (`mlx-vlm` `c978de9a`, APC off). Instrument, seed and
prompts of `../s44/`; `leg.sh` is the launcher. 140 W, battery 100 %, idle GPU 0 % before the start.

| run | 16K prefill s | 240K prefill s | 240K tok/s | 240K decode tok/s | MLX peak GB |
|---|---|---|---|---|---|
| 2026-12-22, four runs (`../s44/`) | 21.0 to 22.4 | 863 to 879 | 273 to 278 | 15.8 to 17.3 | 26.79 |
| 2026-12-26, wallpaper off | 20.3 | 727 | 330 | 18.5 | 26.79 |
| 2026-12-26, wallpaper off, after the clean-up of the workdir and a restart | 20.0 | 688 | 349 | 18.7 | 26.79 |

Same macOS build in all; the first two rows share a boot. One run per row of 2026-12-26; the fork commit differs from the December runs; whether the wallpaper was on during the December runs is not recorded.
`WindowServer`'s share of the idle GPU, from the per-process GPU time over 21 s: 15.3 % before the operator turned the wallpaper off, 0.7 % after.

The last row is back at early December's speed (about 345 to 350 tok/s). What the last 39 s came from is not separated: the clean-up (27.3 to 8.6 million files), the
restart and quieter security agents changed together.
