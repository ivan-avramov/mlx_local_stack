One cold read of one small change, round 1 of 1. Read only: change no file, run no test, no model, nothing on the GPU (a measurement is running).

Repository (cwd): a fork of mlx-vlm at commit cbc448a3. The change: ../R7/change.diff (mlx_vlm/apc_serial.py and one new test file).

What it is for. With the chat cache on, a request is admitted only if model weights + chats in memory + the request's largest step (`SerialStepWorkspace`) + what the allocator may keep stay under a limit. The operator requires that limit to bound the PEAK, not the average: a charge below the real peak is the failure that matters. A charge far above it is the other failure: it refused three served models at load. The change
(1) charges one attention score 2 bytes (one array) instead of 8 when the text model computes in fp16 / bf16, read from its normalisation weights and quantised scales; plus 4 bytes per row and key for the mask;
(2) charges an unpacked TurboQuant layer 11 bytes per K and V element instead of 6 (measured 10.0 to 10.1);
(3) must leave every charge of a model with the `fused_v1` policy equal to the byte.

Measured on this machine: scaled_dot_product_attention with 24 heads of width 256 holds 2.0 to 2.07 bytes per score at 32K keys (bf16 and fp16; no mask, causal, bool), 32 heads of width 128 about none.
Supported condition: one Mac, one resident model, one long request at a time through this path, a prefill step of 512; models: qwen3_5 hybrids (24 or 16 query heads, width 256; two on 4-bit TurboQuant without the m72 mode, one with native KV) and nemotron_h (32 heads of width 128, native KV); all in bf16. Requests decoded together are charged elsewhere (mlx_vlm/apc_admission.py).

Questions:
1. Is there a supported step (prefill chunk, single decode, MTP verify block, a restored chat, media) whose real peak can exceed the new charge? Follow the attention code those models really run (models/base.py, models/qwen3_5*, models/nemotron_h, turboquant.py), including any place where activations, masks or scores become fp32.
2. Does anything else depend on the old value (warm budget, admission of waiting rows, conversions, feasibility at load, joined rows), so that charge and limit no longer agree?
3. Is requirement (3) really met, and do the tests show it?
4. Is any test vacuous or dependent on the state of the machine?

Report: findings only, each with file and line, how it fails, and severity (blocker, major, minor). If there is nothing, say NOTHING OF SUBSTANCE. End with one word: merge or fix.
