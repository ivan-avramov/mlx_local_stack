# Requests decoded together: speed and memory today (2026-12-26, diagnostics, never graded)

Asked for the scope of M87 stage 3 (C506): is it worth decoding several requests together, for example for subagents?

## Speed on the shipped stack

`client.py`, `leg.sh`, `rows-shipped.jsonl`: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, APC off, `mlx-vlm` `c978de9a`, 400 generated tokens per request, own prompts, all sent at once.
Requests on `/v1/completions` are decoded together; chats run one after the other. Seconds until the last one is done, two runs per cell:

| context | at once | decoded together | chats in turn |
|---|---|---|---|
| 2K | 1 | 17.2 / 18.6 | 14.6 / 15.9 |
| 2K | 2 | 30.2 / 32.8 | 32.5 / 33.5 |
| 2K | 3 | 38.5 / 45.9 | 46.9 / 46.1 |
| 16K | 1 | 48.2 / 51.6 | 39.4 / 39.1 |
| 16K | 2 | 119.6 / 134.7 | 79.9 / 85.9 |
| 16K | 3 | 191.7 / 194.8 | 128.6 / 121.3 |

Decoding together gains little at 2K and is about 1.5 times slower at 16K. Two causes, both read in the code, their shares not measured:
joined rows never take the fast TurboQuant kernels (`tq4_fast.supports` returns `batch_cache`), and the batch route always decodes without the MTP predictor (`mtp_batched`).

Limits: two runs per cell; prompts of one size differ in length (1.8K to 3.2K tokens at 2K, 15.2K to 18.8K at 16K), so the 2K cells are the weaker ones; one model.

## Memory of a join and a leave

`join_prototype.py`, `join_prototype.txt`: 16 synthetic layers of `BatchTurboQuantKVCache` with a full-length floor, no model. Peak in units of one full-length row; "layer by layer" evaluates each layer and
frees its old buffers before the next one. The used rows are bit-equal between the two.

The engine's own peak today is 3N - 2 rows (L79); this prototype does not reach it, so it shows the direction and the equality, not the final number.
