# M86 W4 served acceptance (A1–A4) — readout

Instrument `benchmark/bench/m86_w4_served.py` (C444). Base `0e1de7e95`, forks mlx-vlm `4cd6fd40` / mlx-serve `19159d1c`, T = 65536. Three arm worktrees (X `m72_exact`, V `m72_v1`, V_T `m72_v1` + key), lean router each, every fixture in two independent worker processes; level: served-response identity (raw reasoning / content digests, completion count, finish reason). 140 W AC, battery 100 %, 0 errors.

| check | verdict |
|---|---|
| determinism | PASS |
| A1 | PASS |
| A2 | PASS |
| A3 | PASS |
| A4 | PASS |

Overall: **PASS**. Fixtures: 1.5K (X's short-block branch: `per_query:short` observed), 8K, 32K, T − 8K, T + 4K, 128K, and the A4 pair (turn 2 `cached_tokens` 69 595 > T). W4's remaining item before the adoption call: C1 (the crossing leg).

The frozen fixtures (`fixtures.json`, 1.7 MB of repository source slices) are not on `main`: they regenerate deterministically with `freeze` at the recorded base, their sha256 is pinned in `verdict.json` (`fixtures_sha256`), and the file goes to the `evidence` branch with the next harvest ($STACK_WORKDIR/m86/w4-served/fixtures.json until then).
