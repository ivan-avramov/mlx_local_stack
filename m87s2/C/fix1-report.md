# M87 stage 2, slice C — fix round 1 report

Copy: `m87s2/implc`, branch `m87/stage2-c-fix`, base `68f451f3`. Nothing is committed.
Files changed: `mlx_vlm/apc_admission.py` (+386/−…), `mlx_vlm/server/generation.py` (11 lines),
`mlx_vlm/tests/test_m87s2_admission.py` (+491/−…). 815 insertions and 73 deletions in total.

## What the real engine does (measured on the tiny Qwen3.5 model, CPU, before the rule was set)

- A lone prealloc'd row writes into its floor in place. Its peak is the floor plus a few KB, so a lone row holds one row of KV.
- `BatchKVCache.extend` (a join) makes a padded copy of the shorter side and the merged cache. On the step after a join the old buffers, the incoming buffer, the padded copy, the merged cache, the cache grown by 256 and the step's copy are all alive at once. That measured 7.9–8.35 F for a 1+1 join.
- A merged group copies its whole KV on every decode step: about 2× the group at steady state and about 3× on a growth step.
- `filter` is lazy. The step after a row leaves still holds the old group beside the gathered survivors (3.95 F for one survivor at the 8192 floor), and the leaving row's charge has already been released at that point.
- So the checker's suggested 2(N+1)F is **not** an upper bound. With that rule and no peer raises (mutation M4), all four join scenarios fail; one join peaked at 8.61 MB against 4.59 MB charged.

## Per item

### 1. The tower charge

**Changed.** `_tower_bytes` / `media_bytes`:
- **Fused or not** is decided from the tower module itself (`_tower_facts`), not from model names. The tower counts as fused only when its attention code (the `mlx_vlm` and `*Attention*` classes among its modules) has no `softmax(`, and it calls either `ensure_fused_sdpa(` with head_dim ≤ 128 or `scaled_dot_product_attention(` directly at a head_dim the kernel takes (64/80/128).
- **The device also counts.** The fused kernel runs only on the GPU, so `_fused_device()` must also hold. On the CPU the call falls back to the unfused path, and the tiny tower test measured that.
- **The safe side.** No module, unreadable source, or a direct call at another head_dim each keep the score term `2·heads·Σ nᵢ²`, per attention span.
- **Activations** count in the tower's parameter dtype (the first floating parameter), or 4 bytes when it is unknown. Input copies use the same dtype.
- **Work in flight:** `max(one layer, min(1 GB/act, all layers))`. It is about 1 GB but never more than the work itself.
- **Video and audio** go through the same formula. A clip is one attention span, which is an upper bound, not a multiple of one. The unbounded fallback (`UNBOUNDED_TOWER_FACTOR`) is unchanged.

**Tests:**
- `test_the_tower_charge_follows_the_served_towers_measured_peak` (new) **fails on the old formula**. The old charge was 3.39 GB at 1024 patches (3.7× the peak) and 11 GB at 4096. Mutation "always charge the scores" fails it at 8160 (5.94 GB > 3.5 × 1.03). It passes now.
- `test_a_tower_that_holds_the_score_matrix_is_charged_it` (new) covers manual softmax, a direct call at head_dim 72, the CPU, and an unreadable model. Mutation "never charge the scores" fails it. It is a guard against over-correcting. On base it fails only because `_fused_device` does not exist there, which is not a substantive failure.
- The implementer's real-allocator `test_the_tower_charge_bounds_the_allocators_peak` (tiny vision models) still passes. Mutation "never charge the scores" fails it (14.76 MB peak against 13.47 MB): on the CPU the tiny tower really holds the scores.

### 2. A lone batch row holds one row of KV; a join pays for its copy

**Changed** (`charge_for`, `_join_peak`, `_merged_kv`, `_lone_kv`, `decide`, `settle`, `stepped`):
- **A lone row** is charged `row_bytes(width)`, i.e. one floor. If it will grow past the capacity, it is charged `3·tok(width+256)` instead.
- **A row joining n rows** is charged the measured join peak minus what its peers already carry.
- **Peers below the merged size** are raised to it. The raise is moved onto the peer at admit and paid by the joiner, so whoever joins pays for the copy the join makes.
- **A row that leaves survivors behind** keeps its KV counted as *lingering* for 2 group steps. This covers the lazy filter, so the survivors find their copy covered.
- `generation.py`:
  - calls `admission.stepped(key)` after each group step;
  - calls `admission.clear()` at teardown.
- **The wait test** uses the charge a request would carry alone, so a request that would fit alone waits rather than being refused.

**Tests:**
- The checker's `test_a_lone_row_is_charged_twice_what_it_peaks_at` **failed before and passes now** (checker file unchanged).
- New on the real allocator: `test_rows_joined_at_different_times_stay_within_their_charges[4 scenarios]`.
  - Two rows at an 8192 floor: B then A leaving, and A then B leaving.
  - Three rows at a 4096 floor: C, A, B leaving, and A, C, B leaving.
  - At every ledger step (decide, settle, release, suspend, resume) the true peak above base is ≤ Σ charges in force (plus held checkpoints and lingering KV).
  - In the two-row scenarios one joined step is within one floor of its bound, so a charge smaller by one floor fails.
  - The mutations show this: joiner kv − F (M1) fails both two-row scenarios; lone kv − F (M2) fails all four; no lingering (M3) fails "joiner leaves first" (3.93 F against 3.1 F); the checker's rule (M4) fails all four.
  - None of these ran against base, which has no `stepped` and charged a lone row 2 F. They guard against under-charging.
- `test_rows_run_within_their_charges…` (the implementer's) now uses the same meter. It asserts `max(peak/bound) > 0.5`, so it notices a charge too small by half.
- The old `test_the_serial_checks_count…` was vacuous (its ledger had floor 0). It now uses a real floor and asserts the exact lone, join, raise and settle figures.
- **Time limits.** Each join or resume scenario has its own 90 s deadline (`_SCENARIO_SECONDS`), and `drain` has an overall deadline. The "settle never releases" mutation used to hang. With the deadline it ends: 11 failed, 14 passed, 193 s.

### 3. A resumed continuation is charged what it adds

**Changed.** `_schedule_continuations` now calls `charge_for(..., holds=<checkpoint bytes>)`:
- **Work:** the step workspace only, with no prefill and no embeddings.
- **KV:** `max(0, kv − holds)`, where kv follows item 2's rule (lone, growing, or joining).
- **The checkpoint** is counted in `outstanding()` once the charge is bound, so the ledger still sees it.

**Tests:**
- The checker's `test_a_resume_is_not_charged_for_the_state_it_already_holds` **failed before and passes now**.
- New: `test_a_resumed_continuation_stays_within_what_it_is_charged[2 cases]` (resumed alone, and resumed into a running row at 3900 tokens), on the real allocator. Resumed kv − F (M5) fails both.
- `test_a_paused_continuation_resumes…` is tightened to `resident − base + row − saving // 2`.

### 4. `_serial_turn`'s bound — left, not a one-line bound

**Not changed.** A restore costs the floor + stage + chunk KV + the workspace at the boundary. A move costs up to the floor + 2·stage + chunk KV + workspace. Stage and chunk depend on each record's components, the source must be protected during the copy (`_room_feasible(..., protect=…)`), and the pool keeps no per-layer maximum to bound them ahead of time. A correct bound needs that maximum added to the pool and a walk of `_Route._copy_charge` / `move`, which is more than one line.

## The charge in five lines

```
lone    kv = tok(w)                         [ 3·tok(w+256) if w grows past capacity ]   ; resumed: max(0, kv − holds)
join n  kv = max(M, held + inc + n·r + (n+1)·r + 2(n+1)·g − holds − Σ max(peer.kv, M)),  M = 3·tok(w+256); peers raised to M, joiner pays
request = kv + raises + max(prefill, step workspace) [resumed: step only] + embeddings + towers
tower   = act·((L+2)·n·w + max(ℓ, min(1 GB/act, L·ℓ)) + [not fused: 2·h·Σnᵢ²] + 2·n·out) + 4 MB,  ℓ = n·(8w + 3·inter), act = tower dtype size
ledger  pending = Σ nbytes + bound holds + lingering KV of rows that left survivors (2 steps); admit iff resident + pending + charge fits the limit
```

(`tok(x)` = floor · round256(x) / capacity; `r` = tok(w), `g` = tok(w+256); `held` = Σ the peers' rows; `inc` = the incoming row or its checkpoint.)

## The tower charge on the measured table

Computed with no weights: width 1152, 27 layers, 16 heads, head_dim 72, bf16, MLP 4304, fused on the GPU.

| patches | measured peak (GB) | charge GB | charge GiB | × peak (GB) | × peak (GiB) | old charge GB |
|---:|---:|---:|---:|---:|---:|---:|
| 256 | 0.28 | 0.33 | 0.31 | 1.17 | 1.09 | 0.45 |
| 1024 | 0.92 | 1.15 | 1.07 | 1.25 | 1.17 | 3.39 |
| 4096 | 0.98 | 1.38 | 1.29 | 1.41 | 1.31 | 11 |
| 8160 | 1.03 | 1.68 | 1.56 | 1.63 | 1.52 | 37.6 |
| 16000 | 1.15 | 2.26 | 2.10 | 1.96 | 1.83 | 146 |
| 32640 | 2.05 | 3.86 | 3.59 | 1.88 | 1.75 | 570 |
| 65536 | 4.12 | 7.74 | 7.21 | 1.88 | 1.75 | — |

The charge is never below the peak, and at most 1.96× from 1024 patches on (the bound is 3.5×). With MLP = 4·width the charge is 0.34 / 1.15 / 1.38 / 1.68 / 2.26 / 3.92 / 7.86 GB.

## Commands run (cwd = the copy)

| command | result |
|---|---|
| `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -n 4 mlx_vlm/tests/test_m87s2_admission.py ../CC/tests/test_m87s2_check_c.py` | **83 passed** in 20 s (27 implementer + 56 checker, checker's two former failures included) |
| same, `-k tower`, with "always charge scores" mutation | 2 failed, 1 passed (restored, verified identical) |
| same, `-k tower`, with "never charge scores" mutation | 2 failed, 1 passed (restored, verified identical) |
| earlier mutations M1–M5 and "settle never releases" on the focused files | each failed as listed above; each restored and verified by `cmp` |
| `.venv/bin/python dev/ci.py style` | first run: black reformatted `test_m87s2_admission.py`; second run **ok** (black, isort, autoflake pass) |
| regression set (the brief's list, plus `../CC/tests/test_m87s2_check_c.py`), `-n 4 --maxfail=10` | **1036 passed, 1 xfailed** in 112 s |
| `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 mlx_vlm/tests/test_native_retention_capacity.py` (its own process) | **9 passed** |
| `.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 -s ../CC/tests/test_m87s2_probe_c.py` (in-process ASGI, no port) | **3 passed**; charge / measured delta: 222056 / 225788 (**1.7% under**; the probe asserts only HTTP 200, so it does not catch this; see open item 2), 680808 / 530838, 1374112 / 845500 |

No server, router, real-weights model or Docker was started, and ports 8000/8091/8092 were not touched. The checkers' directories and the spec were not changed.

## Left open

1. **Item 4** (`_serial_turn` restore/copy bound): not a one-line bound; see above.
2. **The probe's first case is under-charged.** The first case (capacity 512, floor 66848 B) charges 222056 B, and its measured prefill peak above start is 225788 B: 3.7 KB (1.7%) under. The probe asserts only the HTTP status, so nothing fails. The other two cases are over (1.28× and 1.63×). The shortfall is in the prefill-workspace estimate at this small size (likely fixed per-graph overhead). It was not chased in this round.
3. **The lone-row pause transient.** `extract` + `_clone_prompt_cache_for_apc` copy the used tokens about twice, and nothing beyond the step workspace covers that.
4. **Three-row join tightness.** The padded copy is charged as if the group were the shorter side, so the three-row scenarios are about 1.7× over (9.16 F peak against 15.39 F) and are not asserted tight.
5. **Workspace over-charge.** About 180 KB per row on the tiny model.
6. **Resume with the capacity unknown** (no workspace figure): the rule degrades to `row − holds`.
7. **Towers per medium.** A video or audio clip is treated as one attention span, which is an upper bound and not measured against a served video or audio tower.
8. **Engine finding, not fixed (outside scope).** A merged group copies its whole KV on every decode step (about 2× steady, 3× on growth). The charge covers this, but it is the main cost of joining.
9. **Unchanged, as before.** Embeddings, reranking, audio and image generation outside the worker; the declined pre-routing charge for models with `resolve_generation_inputs`.
