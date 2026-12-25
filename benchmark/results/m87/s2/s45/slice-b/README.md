# M87 stage 2, slice B: served against the shipped cache (2026-12-25 UTC)

Slice A plus pictures, video, sound and penalties (scopes 5 and 10 of `docs/specs/s44-m87-s2-parity.md` v0.7). Two models, 47 requests each, deployed sampling, fixed seeds,
`apc_max_hot` 2, `apc_memory_limit_gb` 45. Files as in `../slice-a/`; the schedules were frozen again with one correction (a request that adds or swaps a medium is read from the start; spec v0.5),
with the same request bodies, and the shipped stack was measured again on them.

`mlx-vlm` `f9a21019` (the first candidate of slice B, not pushed). The accepted slice B differs from it in one check of unknown processor outputs, which no request here meets.

| per model (both the same) | requests |
|---|---|
| reuse less than the shipped cache | 0 |
| reuse more | 8 |
| compared (same start, same prefill cuts): same answer | 35 |
| listed (another start or cut), answers not judged | 11 |
| cancelled | 1 |

Every picture and video answer is right in both arms, also after the picture or clip was swapped for another of the same size. The known positive answers with the old picture, as it must.

Result: no failure. The verdict word is VOID only because the cold control (`apc-cold`) is missing; it runs on the final build. Raw records: the `evidence` branch, with this session's harvest.
