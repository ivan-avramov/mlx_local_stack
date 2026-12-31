# Vision gate of `Ornith-1.0-35B-mlx-uniform-4bit`, paired today vs r1 (C474, L60)

Generated from the two row files beside this readout (`benchmark/vision_gate.py`, 20 images, explicit per-item seeds, deployed sampling; arms `today` = mlx-vlm `4cd6fd40` / mlx-serve `19159d1`, `r1` = `91c32f4b` / `1b1c4fe`; APC off).

| arm | pass | fail | null |
|---|---|---|---|
| today | 20 | 0 | 0 |
| r1 | 18 | 2 | 0 |

Paired: both pass 18, today-only 2, r1-only 0 (n 20). Exact 95 % upper bound of the today-only rate: 31.7% (a WASH: loss not ruled out above 32%, C172 / C173).

- `cocoval2017-000`: today PASS (turn 2 4751 tokens, converged True) vs r1 FAIL (turn 2 81926 tokens, converged False); seed 238915668 both.
- `cocoval2017-008`: today PASS (turn 2 2319 tokens, converged True) vs r1 FAIL (turn 2 821 tokens, converged True); seed 1230772182 both.

Every item's outputs differ between arms (20 / 20 turn token counts), as the identity run's vision difference predicts (L58).
