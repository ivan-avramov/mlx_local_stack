# M87 stage 3, part D 1: cold requests on APC against the shipped cache

Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, `mlx-vlm` `229a6ea9` in both arms, APC at 45 GB with one hot slot, 2026-12-27. Instrument: `bench.r1_identity --apc-candidate`; the pool is emptied before every request.

**Every answer is identical** (20 fixtures, 26 requests a side: reasoning, code, judging, tools, a picture, 74K and 132K tokens). On every one APC served the request cold, reused nothing, read the prompt in the same pieces and used the same predictor.

| axis | carries over |
|---|---|
| reasoning, code, judging, tools, long context (132K) | yes |
| pictures (one fixture) | yes, by explanation: the tool says "does not carry" |

**The explanation (L90).** The tool also compares how often each kernel ran during the whole request. On the picture question APC ran one read more: 11 tokens, positions 459 to 470, after the answer had been given (`prefills` of `visionqa` in `r1.json`). It stores the finished turn as the client will send it back, so that the next turn can reuse it.
The shipped cache does this for text chats (every text fixture shows it on both arms) and not for this picture chat. The prompt's own read (0 to 459), the answer and the predictor's counts are equal; the whole difference in the counts is one read (one `native:prefill`, one `native:decode`, 15 each of `p2s` and `single_pass`). So the answer was computed the same way. The tool already leaves such later reads out when it compares the pieces, but not when it compares the kernel counts; its verdict file is kept as it is.

Whether the next turn of a picture chat is right is not shown here but in part D 2 (stage 2's picture cases).
