# Overlapping requests with mixed sampling settings (C485), session 44

`Qwen3.8-27B-mlx-uniform-4bit`, the stack as it ships, 2026-12-23. Old: `mlx-vlm` `b96f5430`. New: the fix, commit `66a86c48` (shipped as `145533e7`, the same code plus one comment and two audit entries)
(`session-cache-on.txt` used `ab17b204`, the same change before review round 2). One run per arm: the timings are descriptive, not a comparison
with an interval.

- `session-cache-on.txt`: the shipped profile. Chat requests run one after another, each with its own sampler, on both arms: C485 does not show.
- `session-cache-off.txt` (`MLX_VLM_CACHE_SESSION_MAX=0`): chat takes the batch route. Old: overlapping requests with other settings differ from the
  same requests alone. New: the short ones are identical to them, in both orders. Two requests with equal settings share a batch on both arms
  (15.6–15.8 s for the pair); a mixed pair takes about 24 s instead of about 17 s, because each configuration has its own batch.
- `piece-size-control.txt`: the one long greedy answer that differed in the new arm. Beside a running answer a prompt is read in pieces of 256
  tokens, alone in pieces of 512. Alone with 256 it gives exactly the text it gave in the overlap: rounding, not settings. The rule is older than C485.

`ask.py <model>` and `chunk.py normal|small` are the drivers; `chunk.py` reads `ask.py` beside it.
