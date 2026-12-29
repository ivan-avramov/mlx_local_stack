Round 2 of 2: verify. The commit is now a8e5c9fb; the whole change is ../R7/change2.diff. Read only, as before.

Dispositions of your findings, with what was measured on this machine:
1 (blocker): the problem is adopted, the route corrected. `_mse_prefill_decomposed` runs only with `TQ_FUSED_PREFILL=1` or `fused_prefill=True` (`_fused_prefill_enabled`, off by default, not set by the server). A lone row therefore goes base.py -> prefill_attention (None) -> quantized_attention in tiles of 2048 keys x 256 queries: measured peak 175 MB for 512 rows at 8K to 262K keys, 39 MB for 3 rows, and for one row (decode_attention) 81 / 162 / 230 / 298 MB at 65K / 131K / 197K / 262K keys. The charge now follows the route, which is read from the served cache (`packed_tile_from_cache`); any other route keeps 8 bytes per score and the unpacked layer. In the real layout of the two models 15 attention layers are TurboQuant and the last one is a native bf16 KVCache: its scores (2 bytes each) are now the largest term.
   New: joined (padded) rows do unpack a layer; existing tests showed that their price had leaned on the wide workspace. `step_bytes(joined=True)` keeps the unpacked charge for them, used in apc_admission.py.
2: adopted; the test calls models.base.scaled_dot_product_attention with the cache, for 1, 3, 64 and 512 rows; the opt-in route has its own test.
3: adopted; literal bytes from the code before the change.
4: adopted; the baseline is flushed, and the nearness test no longer depends on which kernel MLX picks.
5: accepted as a residual; the whole-model peak at 255K tokens is measured next, by MLX and by macOS.

For each finding: resolved or not, and why. Then report anything else the change breaks or leaves failing, above all any supported case in which a real peak can exceed the charge: a lone row, a row joining or leaving a group, a padded survivor left alone, a paused and resumed continuation, an MTP verify block, a restored chat; and whether `packed_tile_from_cache` can claim the tiled route for a cache that takes another. Findings with file and line, how it fails, severity. If there is nothing more, say NOTHING OF SUBSTANCE. End with one word: merge or fix.
