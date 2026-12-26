# M87 stage 2: the final build (2026-12-25 UTC)

Fork `mlx-vlm` `ece0a94f` (branch `m87/stage2`, not pushed); `a6d6e282` adds tests and one comment, `4e9f6547` and the branch head `c978de9a` change test files only. Criteria: `docs/specs/s44-m87-s2-parity.md` v0.8; instrument
`bench.m87_s2_served` at `96ae396d1`, measuring spec `docs/specs/s45-m87-s2-measure.md` v0.8. Limit 45 GB, deployed sampling, fixed seeds, the schedules and shipped-cache records of `../slice-b/`.

## Parity with the shipped cache (criterion 2): PASS on both models

`parity-<model>.json`: `apc_max_hot` 2 against the shipped cache, a cold control and the unfixed old commit; 47 requests each. The counts are the same on both models.

| | requests |
|---|---|
| reuse less than the shipped cache | 0 |
| reuse more (branch, shared system prompt, one id for two chats, pictures with thinking on, video, after a cancel) | 8 |
| compared (same start, same prefill cuts): same answer | 35 |
| listed (another start or cut), answers not judged | 11 |
| cancelled | 1 |

With one hot slot the counts are the same (no cold control was run for it, so it carries no verdict of its own).

## Restored state, bit for bit (criterion 2, within APC): PASS on both models

`restores-<model>.json`: 50 restores per model (25 with one hot slot, 25 with two) compared with the state the writing run held: all equal. Ways covered: hot, hot and cut, parked,
copied, after a replay, after a cancel, after a medium. The known positives (one KV row, one later recurrent state, metadata) are caught.

## Four 255K chats under the 45 GB limit (criterion 3): PASS with two and with one hot slot

`capacity-hot2.json`, `capacity-hot1.json`: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, chats A to D of 255 000 tokens, a request on `/v1/completions` beside the full pool. GB is GiB here, as in the registry key.

| | two hot | one hot |
|---|---|---|
| second and third turns of a kept chat | 27 to 34 s | 28 to 34 s |
| tokens read again on such a turn | 43 to 64 | 43 to 64 |
| a chat read from the start | 1035 to 1075 s | 1049 to 1111 s |
| highest total-resident bound of any window | 44.48 GB | 44.36 GB |
| chats dropped | A, once (the least recently used, as planned) | the same |
| old versions of edited chats dropped | 3, each before any chat | 3, the same |

All four chats were held at once after D's first turn; A went when B's next turn needed the room, and was read from the start on its return.

## Memory of the conversions (criterion 4): PASS

`transient.json` (`benchmark/spikes/m87_s2_transient.py` at `e375e600a`, in-process, weights of `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, TurboQuant and fp16 KV layouts, 32K, 128K and
255K tokens, stage 1's prompts and margin of 64 MiB). Parking, unparking, keeping an old branch, a whole copy, a copy cut at a rewind point (from a parked and from a hot chat) and leaving a
root: in every window at most one layer is held twice. The smallest margin left of the 64 MiB is 63 MiB. The known positive, today's whole-cache restore, exceeds its bound by 1.1 to
15.8 GB in every cell. The identity after a restore is not repeated here; the restores above show it.

## The shipped route with APC off (criterion 5): IDENTICAL on all six served models

`identity/verdict.json` (`bench.r1_identity`, `docs/specs/s42-r1-served-identity.md` v0.4.4, both arms from stack `175ace5df`): `mlx-vlm` `c522fa28` (as shipped) against `a6d6e282`,
the same `mlx-serve` `370edb48`. 143 requests per arm in full (not smoke) runs: judging, code, long context, math, tools, and pictures on the four vision models. Reasoning, answer, tool
calls, token counts and finish reason are equal in every request; every repeat is stable; the worker command lines are equal. The sensitivity control passes: the instrument sees a
changed input on both arms. Level: the served response; token ids are not observed.

| model | verdict |
|---|---|
| `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` | IDENTICAL |
| `Ornith-1.0-35B-mlx-uniform-4bit` | IDENTICAL |
| `Qwen3.8-27B-mlx-uniform-4bit` | IDENTICAL |
| `Qwen3.6-27B-Opus-Distill-OptiQ-4bit` | IDENTICAL |
| `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` | IDENTICAL |
| `mlx-community/Qwen2.5-1.5B-Instruct-4bit` (task model) | IDENTICAL |

The fixture file (sha256 `ea055946...`, bound in the verdict) quotes corpus text and source verbatim and goes to `evidence` with the raw answers.

Raw records: the `evidence` branch, with this session's harvest.
