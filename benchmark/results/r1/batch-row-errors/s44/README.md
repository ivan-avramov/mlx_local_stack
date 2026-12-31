# One chat's grammar fails in a shared batch (C492), session 44

`Qwen3.8-27B-mlx-uniform-4bit`, batch route, engine called directly (no router), 2026-12-24 (UTC). Old: `mlx-vlm` `3a32a0bc`. New: `3fd3d5dd`.
Three chats with a JSON schema share one batch; the grammar of chat 1 gets a token that it must refuse, at its first or its twelfth step. One run per arm.

- **New:** chat 1 ends with the grammar's error, after its valid tokens. Chats 0 and 2 give exactly the text of a run in which no chat fails, and valid
  JSON; greedy (the fused decode, three rows) and sampled with `typical_p`.
- **Old:** all three chats end with chat 1's error.
- Healthy greedy answers are identical on both arms. With `typical_p` and a seed, a repeated run gives the same text on the new arm only.
- Batched answers differ from the same chat alone on both arms, also when no chat fails: rounding in another batch shape. It is older than this change.

`rows.py <model>` is the driver, `out.txt` its output for both arms.
