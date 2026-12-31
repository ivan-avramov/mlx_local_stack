# M87 stage 2, assumption A1 on real weights (2026-12-25 UTC)

A cache cut back from n to b, with the recurrent state kept at b, equals the checkpoint the same run stored at b: the used
rows, the recurrent state, and the logits of the same continuation (prefill chunk, decode steps, an MTP verify block), bit for bit.

| leg | model | kernels | pairs equal | controls detected | MTP rounds: all / some / no drafts accepted |
|---|---|---|---|---|---|
| `real-v.json` | `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | as served (exact verify below 65,536 tokens) | 52 / 52 | 31 / 31 | 59 / 8 / 6 |
| `real-v-mma.json` | `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | as served, but the long-context verify kernel at every length | 52 / 52 | 31 / 31 | 52 / 15 / 13 |
| `real-ornith.json` | `Ornith-1.0-35B-mlx-uniform-4bit` | as served | 52 / 52 | 31 / 31 | 43 / 21 / 28 |

Fork `mlx-vlm` `c564681c` plus the test file; mlx 0.32.4; prompt 3,000 tokens, 201 generated, capacity 4,096, greedy. In-process,
not through the server. Limit: positions up to 3,200 only; long chats are criterion 3's. The lists of differences in the
unused capacity and the counters are given as counts here. Hermetic part: `mlx_vlm/tests/test_m87s2_a1.py`, 36 tests, all layouts.
