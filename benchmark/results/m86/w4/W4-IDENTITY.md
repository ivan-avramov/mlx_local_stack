# M86 W4 — post-merge identity on real activations (spec I1 / I2 / I4)

Instrument `benchmark/spikes/m86_w4_identity.py` (teacher-forced through the verify path, W2's helpers; each arm on its own served TurboQuant 4 cache from prefill; all-accepted k = 3 replay of a seeded X continuation, 192 rows per context). T = 65 536. Model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`.

| check | fork | context | rows | mismatched rows | prefill identical | verify routes |
|---|---|---|---|---|---|---|
| I1 X vs V_T | `2e002372` | 8192 | 192 | 0 | True | {"X": {"d2_verify": 960, "native:verify": 64}, "VT": {"d2_verify": 960, "native:verify": 64, "gate:exact": 960}} |
| I1 X vs V_T | `2e002372` | 32768 | 192 | 0 | True | {"X": {"d2_verify": 960, "native:verify": 64}, "VT": {"d2_verify": 960, "native:verify": 64, "gate:exact": 960}} |
| I1 X vs V_T | `2e002372` | 61440 | 192 | 0 | True | {"X": {"d2_verify": 960, "native:verify": 64}, "VT": {"d2_verify": 960, "native:verify": 64, "gate:exact": 960}} |
| I2 V vs V_T | `e16f79c3` | 66048 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}, "VT": {"native:verify": 64, "mma": 960, "gate:v1": 960}} |
| I2 V vs V_T | `e16f79c3` | 131072 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}, "VT": {"native:verify": 64, "mma": 960, "gate:v1": 960}} |
| I2 V vs V_T | `e16f79c3` | 245760 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}, "VT": {"native:verify": 64, "mma": 960, "gate:v1": 960}} |
| I4 V, key absent (new fork) | `e16f79c3` | 8192 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}} |
| I4 V, key absent (new fork) | `e16f79c3` | 131072 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}} |
| I4 V (baseline fork) | `3b604471` | 8192 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}} |
| I4 V (baseline fork) | `3b604471` | 131072 | 192 | 0 | True | {"V": {"native:verify": 64, "mma": 960}} |

I4 per-row log-prob hashes, new fork (key absent) vs baseline fork `3b604471`:
- context 8192: 192 / 192 rows identical
- context 131072: 192 / 192 rows identical

Reading: I1, I2, I4 PASS on every row. The I1 run used `2e002372`, the code of `e16f79c3` before a test-file-only formatting amend (C438). Not a served-sampler or quality measurement (A1–A4, C1, S1–S3, M1 remain).
