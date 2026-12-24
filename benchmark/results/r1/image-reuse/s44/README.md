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

Second finding (`long_chat.txt`, thinking on, the deployed default): a chat that holds an image reuses 0 tokens on every
turn; the same chat without the image reuses nearly all of its history. So the wrong answer cannot occur there, and each turn of an image
chat reads its whole history again.

`short_chat.py` / `long_chat.py` are the requests; the `.txt` files are their outputs. Not covered: audio, video, a chat
matched without a chat id.
