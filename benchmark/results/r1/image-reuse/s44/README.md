# The session cache does not tell two images of the same size apart (session 44)

Shipped stack `6fc1e8888` (`mlx-vlm` `24232dcb`), one router, `MLX_VLM_CACHE_SESSION_MAX=1`, 2026-12-24, greedy.

One chat id. An early message holds a red picture; the next request holds a blue one of the same size in its place and a
new last question.

| model | thinking | answer for the blue picture, same chat | reused tokens | answer in a new chat |
|---|---|---|---|---|
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | off | **Red (wrong)** | 221 of 253 | Blue |
| `Ornith-1.0-35B-mlx-uniform-4bit` | off | **Red (wrong)** | 221 of 253 | Blue |
| both | on | Blue | 0 | Blue |

Cause: `PromptCacheState.find_prefix_length` compares token ids and the video timing only. An image is a run of equal
placeholder ids, so two images of one size have the same ids. Upstream `main` has the same code.

Fixed in `mlx-vlm` `63000eb4` (C493; checked again on `c522fa28`): the same requests answer "Blue" on both models (`short_chat_fixed.txt`), and a turn with the same
picture still reuses its history (221 of 247 tokens).

Second finding (`long_chat.txt`, thinking on, the deployed default): a chat that holds an image reuses 0 tokens on every
turn; the same chat without the image reuses nearly all of its history. So the wrong answer cannot occur there, and each turn of an image
chat reads its whole history again.

Third finding (`video_chat.txt`): a video in a chat never reaches the model. A two-second all-red clip, "what single colour
fills this video?", `Ornith-1.0-35B-mlx-uniform-4bit`, thinking off:

| route | answer | prompt tokens |
|---|---|---|
| shipped server, `/v1/chat/completions`, with or without a chat id | **BLACK (wrong)** | 145 |
| direct generation, video passed (known positive) | RED | 145 |
| direct generation, video left out | BLACK | 34 |

Cause: `_process_cached_request` in `mlx_vlm/server/generation.py` receives the request's images only. A chat without an id gets
an anonymous session, so every chat takes this route. The token count is right because it is taken before that. Audio
takes the same path; that was read in the code, not run (no served model takes audio).

Fixed in `mlx-vlm` `c522fa28` (C495). `video_chat_turns.txt`, thinking off, both models, same answers:

| request | answer | reused tokens |
|---|---|---|
| red clip, with or without a chat id | Red | 0 of 145 |
| the same chat, a second question | Red | 145 of 185 |
| another chat, its red clip replaced by a blue one of the same size | Blue | 0 of 187 |
| a chat with a blue clip, a red one added, asked about the new one | Red | 0 of 324 |

On the first version of the fix the second question failed with an error 500: every message got the placeholders of every
clip. Upstream has the same code. Clips and sounds now stay on their turn, as images do. Audio is covered by tests with tiny models only.

`short_chat.py`, `long_chat.py`, `video_chat.py`, `video_chat_turns.py` and `video_direct.py` are the requests; the `.txt` files are their outputs. Not covered:
two images swapped in a chat matched without a chat id.
