# M87 stage 2: the final build (2026-12-25 UTC)

Fork `mlx-vlm` `ece0a94f` (branch `m87/stage2`, not pushed); the branch head `a6d6e282` adds tests and one comment. Criteria: `docs/specs/s44-m87-s2-parity.md` v0.8; instrument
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

## Pending

Four 255K chats with two and one hot slots (criterion 3); the conversions' memory (criterion 4); the shipped route with APC off (criterion 5).

Raw records: the `evidence` branch, with this session's harvest.
